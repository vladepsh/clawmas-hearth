// Opt-in contest invoker: the same input schema, the same guard and the same result
// validation as adapter.js, with the runner script and environment of a contest profile.
// Nothing here runs unless a caller asks for it by name.
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { makePlanInvoker, runProcess } from "./adapter.js";

const contestRunner = fileURLToPath(new URL("../contest/runner_contest.py", import.meta.url));

/** The run function of the contest profile: same bounds, same guards, other host paths. */
export function contestRun(profilePath, spawnFn = spawn) {
  if (typeof profilePath !== "string" || !profilePath) throw new Error("contest profile path required");
  return (payload, _spawn, timeoutMs, graceMs, signal) =>
    runProcess(payload, spawnFn, timeoutMs, graceMs, signal, {
      runnerPath: contestRunner,
      env: { PATH: "/usr/bin:/bin", LANG: "C", HEARTH_CONTEST_PROFILE: profilePath }
    });
}

/** An invoker with the guard of adapter.js and the runner of the contest profile. */
export function makeContestInvoker(profilePath, spawnFn = spawn) {
  return makePlanInvoker(contestRun(profilePath, spawnFn));
}
