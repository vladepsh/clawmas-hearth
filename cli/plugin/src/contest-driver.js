// Opt-in contest driver: the same sequence and the same checks as src/isolated-driver.js,
// with host paths from a driver profile. No mock, no fallback, and no gateway other than
// the one the operator names in the profile: every CLI call is bound to it, the profile
// never selects the active gateway, and the declared identity is checked before the first
// change. The legacy REAL pin is not touched.
import { createHash, randomBytes } from "node:crypto";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { lstat } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { verifySandboxExplain } from "./preflight.js";
import { encodeInput } from "./adapter.js";
import { parseEvents, readBounded } from "./trajectory-io.js";
import { requestPlan } from "./plan-request.js";

const PIN = "d5b94d2a54084ebb5b37ce893db137070e9a1e6c5324a89e40e5d159748f3206";

// The files the contest profile pins. The driver itself is not in the list, exactly as the
// legacy pin leaves out src/isolated-driver.js.
export const CONTEST_FILES = Object.freeze([
  "contest/runner_contest.py",
  "src/contest-adapter.js",
  "src/plan-entry.js",
  "src/adapter.js",
  "src/plan-request.js",
  "src/preflight.js",
  "src/trajectory-io.js",
  "src/receipt.js",
  "runner.py",
  "sandbox_journal.py",
  "openclaw.plugin.json",
  "package.json"
]);

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const execute = promisify(execFile);
const sha = data => createHash("sha256").update(data).digest("hex");

const PROFILE_KEYS = Object.freeze([
  "openclaw_cli", "state_dir", "config_path", "home", "path", "model", "gateway", "gateway_endpoint", "runner_profile"
]);

// The runner profile of the shim, and the short environment of its CLI calls: no provider
// key, token or endpoint override may be carried into a CLI call.
const RUNNER_PROFILE_KEYS = Object.freeze(["cli", "journal_dir", "image", "script", "env", "gateway", "gateway_endpoint", "gateway_auth", "landlock", "same_sandbox_proof"]);
const RUNNER_ENV_KEYS = Object.freeze(["PATH", "LANG", "HOME", "OPENSHELL_GATEWAY"]);
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);

/** A dedicated local gateway: http(s) on a loopback host, without credentials in the URL. */
export function isLocalEndpoint(url) {
  let parts;
  try { parts = new URL(url); } catch { return false; }
  const host = parts.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  return (parts.protocol === "http:" || parts.protocol === "https:") && LOOPBACK_HOSTS.has(host) &&
    !parts.username && !parts.password;
}

/** The runner profile of the shim; the same white list as contest/runner_contest.py. */
export function loadRunnerProfile(text) {
  const profile = JSON.parse(text);
  if (!profile || typeof profile !== "object" || Array.isArray(profile)) throw new Error("invalid runner profile");
  const unknown = Object.keys(profile).filter(key => !RUNNER_PROFILE_KEYS.includes(key));
  if (unknown.length) throw new Error("runner profile key not allowed: " + unknown.sort().join(", "));
  for (const key of ["gateway", "gateway_endpoint", "gateway_auth"]) {
    const value = profile[key];
    if (typeof value !== "string" || !value || /\s/.test(value)) throw new Error("runner profile field invalid: " + key);
  }
  const env = profile.env;
  if (!env || typeof env !== "object" || Array.isArray(env)) throw new Error("runner profile field invalid: env");
  const extra = Object.keys(env).filter(key => !RUNNER_ENV_KEYS.includes(key));
  if (extra.length) throw new Error("runner profile env key not allowed: " + extra.sort().join(", "));
  if (typeof env.PATH !== "string" || typeof env.LANG !== "string") throw new Error("runner profile env needs PATH and LANG");
  if (env.OPENSHELL_GATEWAY !== undefined && env.OPENSHELL_GATEWAY !== profile.gateway) {
    throw new Error("runner profile env OPENSHELL_GATEWAY does not match the declared gateway");
  }
  if (profile.landlock !== "hard_requirement") throw new Error("runner profile must declare landlock: hard_requirement");
  if (profile.same_sandbox_proof !== undefined && typeof profile.same_sandbox_proof !== "boolean") {
    throw new Error("same_sandbox_proof must be boolean");
  }
  if (profile.same_sandbox_proof && (!profile.gateway_endpoint.startsWith("https://") ||
      profile.script !== "/usr/local/lib/hearth/plan.py")) throw new Error("proof requires the pinned planner path and local HTTPS");
  return profile;
}

/**
 * The declared identity must be the same on both sides and must be local. The live identity
 * is verified by the runner shim with read-only commands before it can create a sandbox.
 */
export function verifyGatewayBinding(profile, runnerProfile) {
  if (runnerProfile.gateway !== profile.gateway) throw new Error("contest gateway mismatch between the profiles");
  if (runnerProfile.gateway_endpoint !== profile.gateway_endpoint) throw new Error("contest gateway endpoint mismatch between the profiles");
  if (!isLocalEndpoint(profile.gateway_endpoint)) throw new Error("contest gateway endpoint is not a local loopback endpoint");
}

/** The environment of every CLI call: short, and bound to the declared gateway. */
export function contestEnv(profile) {
  return {
    HOME: profile.home,
    PATH: profile.path,
    LANG: "en_US.UTF-8",
    OPENCLAW_STATE_DIR: profile.state_dir,
    OPENCLAW_CONFIG_PATH: profile.config_path,
    HEARTH_CONTEST_PROFILE: profile.runner_profile,
    OPENSHELL_GATEWAY: profile.gateway
  };
}

/** A driver profile may only name host paths, the model and the gateway; nothing else. */
export function loadDriverProfile(text) {
  const profile = JSON.parse(text);
  if (!profile || typeof profile !== "object" || Array.isArray(profile)) throw new Error("invalid driver profile");
  const unknown = Object.keys(profile).filter(key => !PROFILE_KEYS.includes(key));
  if (unknown.length) throw new Error("driver profile key not allowed: " + unknown.sort().join(", "));
  for (const key of PROFILE_KEYS) {
    const value = profile[key];
    if (typeof value !== "string" || !value || /\s/.test(value)) throw new Error("driver profile field invalid: " + key);
  }
  return profile;
}

function validSession(session) {
  if (typeof session !== "string" || !/^hearth-ui-[a-f0-9]{24}$/.test(session)) throw new Error("invalid session");
  return session;
}

/** The same single-call instruction as the legacy driver, with the model of the profile. */
export function contestAgentArgs(session, input, model) {
  validSession(session);
  if (typeof model !== "string" || !model) throw new Error("invalid model");
  const payload = encodeInput(input);
  return ["agent", "--agent", "main", "--session-id", session, "--model", model, "--local",
    "--thinking", "off", "--timeout", "480", "--json", "--message",
    `Call hearth_plan_estimate exactly once with this JSON and report its result. Do not call any other tool: ${payload}`];
}

export async function checkContestPins(root = ROOT) {
  let manifest = "";
  for (const file of CONTEST_FILES) manifest += `${sha(await readBounded(join(root, file), 1000000))}  ${file}\n`;
  if (sha(manifest) !== PIN) throw new Error("contest profile drift");
}

async function ensureAbsent(path) {
  try { await lstat(path); } catch (error) { if (error.code === "ENOENT") return; throw error; }
  throw new Error("export already exists");
}

function callCli(profile, args, timeout) {
  const env = contestEnv(profile);
  return execute(profile.openclaw_cli, args, { cwd: ROOT, env, timeout, maxBuffer: 2000000, encoding: "utf8", killSignal: "SIGTERM" })
    .then(({ stdout }) => stdout);
}

// Dependency injection is for tests, not external input.
export function makeContestDeps(profile, io = {}) {
  const invoke = io.invoke ?? ((args, timeout) => callCli(profile, args, timeout));
  const read = io.read ?? readBounded;
  const check = io.check ?? (() => checkContestPins());
  const absent = io.absent ?? ensureAbsent;
  const readProfile = io.readProfile ?? readBounded;
  const newSession = io.newSession ?? (() => `hearth-ui-${randomBytes(12).toString("hex")}`);
  return {
    newSession,
    preflight: async session => {
      validSession(session);
      await check();
      // before the first change: the declared gateway must be the same on both sides and local
      verifyGatewayBinding(profile, loadRunnerProfile((await readProfile(profile.runner_profile, 100000)).toString("utf8")));
      const report = JSON.parse(await invoke(["sandbox", "explain", "--agent", "main", "--session", `agent:main:explicit:${session}`, "--json"], 60000));
      verifySandboxExplain(report, session);
      await check();
    },
    run: async (session, input) => {
      const args = contestAgentArgs(session, input, profile.model);
      const out = join(profile.state_dir, ".openclaw/trajectory-exports", session);
      await check();
      await absent(out);
      await invoke(args, 510000);
      await invoke(["sessions", "export-trajectory", "--agent", "main", "--session-key", `agent:main:explicit:${session}`, "--workspace", profile.state_dir, "--output", session, "--json"], 60000);
      await check();
      const events = parseEvents(await read(join(out, "events.jsonl"), 2000000));
      const tools = JSON.parse((await read(join(out, "tools.json"), 100000)).toString("utf8"));
      return { events, tools };
    }
  };
}

/** The verified plan of the contest profile; `gateway` is what the operator declared. */
const REVIEW_CANDIDATE_LIVE_ENABLED = false;

export async function requestContestPlan(input, profile, io = {}) {
  if (!REVIEW_CANDIDATE_LIVE_ENABLED) throw new Error("Live dispatch is disabled in the private review candidate");
  const result = await requestPlan(input, makeContestDeps(profile, io));
  return { ...result, gateway: profile.gateway, gatewayEndpoint: profile.gateway_endpoint };
}
