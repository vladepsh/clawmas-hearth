import { isDeepStrictEqual } from "node:util";
import { encodeInput, validateResult } from "./adapter.js";

// Post-execution consistency check only; not a pre-call guard or sandbox attestation.
export function verifyReceipt(events, input) {
    encodeInput(input);
    if (!Array.isArray(events)) throw new Error("invalid events");
    const runtime = events.filter(e => e && e.source === "runtime");
    const ended = runtime.filter(e => e.type === "session.ended");
    if (ended.length !== 1) throw new Error("expected one completed run");
    const end = ended[0];
    const flags = ["aborted", "externalAbort", "timedOut", "idleTimedOut", "timedOutDuringCompaction", "timedOutDuringToolExecution", "timedOutByRunBudget"];
    if (end.data?.status !== "success" || flags.some(k => end.data?.[k] !== false) || typeof end.runId !== "string" || !end.runId) throw new Error("run not successful");
    const calls = runtime.filter(e => e.type === "tool.call");
    const results = runtime.filter(e => e.type === "tool.result");
    if (calls.length !== 1 || results.length !== 1) throw new Error("unexpected tool count");
    const [call] = calls;
    const [result] = results;
    if (call.runId !== end.runId || result.runId !== end.runId || runtime.indexOf(call) >= runtime.indexOf(result) || runtime.indexOf(result) >= runtime.indexOf(end)) throw new Error("run order mismatch");
    const c = call.data, r = result.data;
    if (c?.name !== "hearth_plan_estimate" || r?.name !== c.name || typeof c.toolCallId !== "string" || !c.toolCallId || r.toolCallId !== c.toolCallId || r.success !== true || !isDeepStrictEqual(c.args, input)) throw new Error("tool receipt mismatch");
    const output = r.result;
    if (!output || !Array.isArray(output.content) || output.content.length !== 1 || output.content[0]?.type !== "text" || typeof output.content[0].text !== "string") throw new Error("invalid tool content");
    let fromText;
    try { fromText = JSON.parse(output.content[0].text); } catch { throw new Error("invalid tool JSON"); }
    if (!isDeepStrictEqual(fromText, output.details)) throw new Error("tool representations differ");
    const details = validateResult(output.details, input);
    // Approximate independent arithmetic check; fail closed on non-finite values.
    const near = (actual, expected, floor = 1e-9) => Number.isFinite(expected) && Number.isFinite(Number(actual)) && Math.abs(Number(actual) - expected) <= Math.max(floor, Math.abs(expected) * 1e-12);
    const sum = xs => xs.reduce((n, x) => n + x.watts * x.dutyFactor, 0);
    const b = input.battery;
    const usable = b.ratedWh * (b.chargePct / 100) * (1 - b.reservePct / 100) * (b.efficiencyPct / 100);
    const choiceW = sum(input.selectedLoads), allW = choiceW + sum(input.deferredLoads);
    const scenario = (s, w) => near(s.averageW, w) && (w === 0 ? s.hoursRounded3 === null : s.hoursRounded3 !== null && near(s.hoursRounded3, usable / w, 0.00050001));
    if (!near(details.usableWh, usable) || !scenario(details.choice, choiceW) || !scenario(details.allLoads, allW)) throw new Error("arithmetic mismatch");
    const next = choiceW === 0 ? "choose_loads" : input.checklist.some(x => !x.done) ? "confirm_checklist" : "review_plan";
    if (details.nextStep !== next) throw new Error("next step mismatch");

    return { runId: end.runId, details };

}
// Post-execution catalogue check; this cannot prevent a call that already ran.
export function verifyExport(events, tools, input) { if (!Array.isArray(tools) || tools.length !== 1 || tools[0]?.name !== "hearth_plan_estimate") throw new Error("unexpected compiled catalogue"); return verifyReceipt(events, input); }
