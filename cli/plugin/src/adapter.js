// Offline prototype; not registered with OpenClaw.
import { Type } from "typebox";
import { Value } from "typebox/value";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";

const id = Type.String({ pattern: "^[A-Za-z0-9_-]{1,64}$" });
const load = Type.Object({ id, watts: Type.Number({ minimum: 0, maximum: 1e7 }), dutyFactor: Type.Number({ minimum: 0, maximum: 1 }) }, { additionalProperties: false });
const check = Type.Object({ id, done: Type.Boolean() }, { additionalProperties: false });
export const Params = Type.Object({
  battery: Type.Object({
    ratedWh: Type.Number({ exclusiveMinimum: 0, maximum: 1e9 }),
    chargePct: Type.Number({ minimum: 0, maximum: 100 }),
    reservePct: Type.Number({ minimum: 0, maximum: 100 }),
    efficiencyPct: Type.Number({ exclusiveMinimum: 0, maximum: 100 }),
  }, { additionalProperties: false }),
  selectedLoads: Type.Array(load, { maxItems: 64 }),
  deferredLoads: Type.Array(load, { maxItems: 64 }),
  checklist: Type.Array(check, { maxItems: 64 }),
}, { additionalProperties: false });

export function encodeInput(input) {
  if (!Value.Check(Params, input)) throw new Error("invalid plan input");
  const loads = [...input.selectedLoads, ...input.deferredLoads];
  const numbers = [...Object.values(input.battery), ...loads.flatMap(x => [x.watts, x.dutyFactor])];
  if (!numbers.every(Number.isFinite) || loads.length > 64 ||
      new Set(loads.map(x => x.id)).size !== loads.length ||
      new Set(input.checklist.map(x => x.id)).size !== input.checklist.length) {
    throw new Error("invalid plan input");
  }
  const payload = JSON.stringify(input);
  if (Buffer.byteLength(payload, "utf8") > 16384) throw new Error("plan input too large");
  return payload;
}

const decimal = Type.String({ pattern: "^(0|[1-9][0-9]*)(\\.[0-9]+)?$" });
const snapLoad = Type.Object({ id, watts: decimal, dutyFactor: decimal }, { additionalProperties: false });
const snapBattery = Type.Object({ ratedWh: decimal, chargePct: decimal, reservePct: decimal, efficiencyPct: decimal }, { additionalProperties: false });
const snapshot = Type.Object({
  battery: snapBattery,
  selectedLoads: Type.Array(snapLoad, { maxItems: 64 }),
  deferredLoads: Type.Array(snapLoad, { maxItems: 64 }),
  checklist: Type.Array(check, { maxItems: 64 }),
}, { additionalProperties: false });
const scenario = Type.Object({ averageW: decimal, hoursRounded3: Type.Union([decimal, Type.Null()]) }, { additionalProperties: false });
const resultSchema = Type.Object({
  version: Type.Literal(1), snapshot, snapshotEncoding: Type.Literal("json-ascii-sorted-compact-v1"),
  snapshotSha256: Type.String({ pattern: "^[a-f0-9]{64}$" }), usableWh: decimal,
  choice: scenario, allLoads: scenario,
  selectedIds: Type.Array(id, { maxItems: 64 }), deferredIds: Type.Array(id, { maxItems: 64 }),
  unconfirmedChecklistIds: Type.Array(id, { maxItems: 64 }),
  nextStep: Type.Union([Type.Literal("choose_loads"), Type.Literal("confirm_checklist"), Type.Literal("review_plan")]),
  disclaimer: Type.Literal("Estimate from declared values, not a promise of real autonomy or temperature."),
}, { additionalProperties: false });

function canonical(value) {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value !== null && typeof value === "object") {
    return "{" + Object.keys(value).sort().map(k => JSON.stringify(k) + ":" + canonical(value[k])).join(",") + "}";
  }
  return JSON.stringify(value);
}

export function validateResult(result, input) {
  if (!Value.Check(resultSchema, result)) throw new Error("invalid runner result");
  const s = result.snapshot;
  const digest = createHash("sha256").update(canonical(s), "ascii").digest("hex");
  const sameLoads = (a, b) => a.length === b.length && a.every((x, i) =>
    x.id === b[i].id && Number(x.watts) === b[i].watts && Number(x.dutyFactor) === b[i].dutyFactor);
  if (digest !== result.snapshotSha256 ||
      !Object.keys(input.battery).every(k => Number(s.battery[k]) === input.battery[k]) ||
      !sameLoads(s.selectedLoads, input.selectedLoads) || !sameLoads(s.deferredLoads, input.deferredLoads) ||
      canonical(s.checklist) !== canonical(input.checklist) ||
      canonical(result.selectedIds) !== canonical(input.selectedLoads.map(x => x.id)) ||
      canonical(result.deferredIds) !== canonical(input.deferredLoads.map(x => x.id)) ||
      canonical(result.unconfirmedChecklistIds) !== canonical(input.checklist.filter(x => !x.done).map(x => x.id))) {
    throw new Error("runner snapshot mismatch");
  }
  return result;
}

const runnerPath = fileURLToPath(new URL("../runner.py", import.meta.url));
const maxOutput = 65536;
/**
 * The optional `options` carry the host paths of the opt-in contest profile
 * (`runnerPath`, `env`). Without them the pinned runner and its fixed environment are
 * used, exactly as before; every bound, guard and error message stays the same.
 */
export function runProcess(payload, spawnFn = spawn, timeoutMs = 360000, graceMs = 90000, signal = undefined, options = undefined) {
  const script = options?.runnerPath ?? runnerPath;
  const env = options?.env ?? { PATH: "/usr/bin:/bin", LANG: "C" };
  if (typeof script !== "string" || !script || typeof env !== "object" || env === null) {
    return Promise.reject(new Error("invalid runner options"));
  }
  if (signal?.aborted) return Promise.reject(new Error("runner cancelled before start"));
  return new Promise((resolve, reject) => {
    let child, timer, hardTimer, cause, settled = false, total = 0;
    const out = [], err = [];
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      clearTimeout(hardTimer);
      signal?.removeEventListener("abort", onAbort);
      if (error) reject(error); else resolve(value);
    };
    const abort = reason => {
      if (cause || settled) return;
      cause = reason;
      hardTimer = setTimeout(() => { try { child.kill("SIGKILL"); } catch {} }, graceMs);
      try { child.kill("SIGTERM"); } catch {}
    };
    const onAbort = () => abort("runner cancelled; cleanup may be unresolved");
    try {
      child = spawnFn("/usr/bin/python3", [script], {
        shell: false, stdio: ["pipe", "pipe", "pipe"], env
      });
      timer = setTimeout(() => abort("runner timed out; cleanup may be unresolved"), timeoutMs);
      const collect = target => chunk => {
        total += chunk.length;
        if (total > maxOutput) { abort("runner output limit; cleanup may be unresolved"); return; }
        target.push(chunk);
      };
      child.stdout.on("data", collect(out));
      child.stderr.on("data", collect(err));
      child.stdin.on("error", () => {});
      child.on("error", () => finish(new Error("runner could not start")));
      child.on("close", code => {
        if (cause) {
          let detail = "";
          try {
            const value = JSON.parse(Buffer.concat(err).toString("utf8")).error;
            if (typeof value === "string" && /^(creation uncertain|creation failed|cleanup unresolved); inspect hp-[a-f0-9]{16}$/.test(value)) detail = "; " + value;
          } catch {}
          return finish(new Error(cause + detail));
        }
        if (code !== 0) {
          let message = "runner failed";
          try {
            const detail = JSON.parse(Buffer.concat(err).toString("utf8")).error;
            if (typeof detail === "string" && /^(creation uncertain|creation failed|cleanup unresolved); inspect hp-[a-f0-9]{16}$/.test(detail)) message = detail;
          } catch {}
          return finish(new Error(message));
        }
        finish(null, Buffer.concat(out).toString("utf8"));
      });
      signal?.addEventListener("abort", onAbort, { once: true });
      if (signal?.aborted) onAbort();
      else child.stdin.end(payload);
    } catch {
      finish(new Error("runner could not start"));
    }
  });
}

// Process-local guard only; a restart requires independent recovery checks.
const COMPLETED_LIMIT = 32;
export function makePlanInvoker(run = runProcess) {
  let busy = false;
  let unresolved = false;
  // A repeated request for the same declared input replays the validated result instead of
  // starting a second run. The estimate is a pure function of the declared values, so the
  // replay is the same answer, and no second sandbox is created for the same request.
  const completed = new Map();
  return async function(input, signal = undefined) {
    const payload = encodeInput(input);
    const captured = JSON.parse(payload);
    encodeInput(captured);
    if (signal?.aborted) throw new Error('runner cancelled before start');
    if (unresolved) throw new Error('previous runner outcome unresolved; inspect before retry');
    const key = canonical(captured);
    const known = completed.get(key);
    if (known) return structuredClone(known);
    if (busy) throw new Error('plan tool busy');
    busy = true;
    try {
      const output = await run(payload, spawn, 360000, 90000, signal);
      const result = validateResult(JSON.parse(output), captured);
      if (completed.size >= COMPLETED_LIMIT) completed.delete(completed.keys().next().value);
      completed.set(key, result);
      return structuredClone(result);
    } catch (error) {
      unresolved = true;
      throw error;
    } finally {
      busy = false;
    }
  };
}
export const invokePlan = makePlanInvoker();

