import { encodeInput } from "./adapter.js";
import { verifyExport } from "./receipt.js";
// Orchestration core; the caller must supply a fail-closed preflight and isolated runner.
export async function requestPlan(input, deps) {
    const payload = encodeInput(input);
    const session = deps.newSession();
    if (typeof session !== "string" || !/^hearth-ui-[a-f0-9]{24}$/.test(session)) throw new Error("invalid session");
    await deps.preflight(session);
    const proof = await deps.run(session, JSON.parse(payload));
    if (!proof || typeof proof !== "object") throw new Error("missing proof");
    return verifyExport(proof.events, proof.tools, JSON.parse(payload));
}