// Checks a trusted CLI report; this is not isolation attestation or policy enforcement.
const same = (x, y) => Array.isArray(x) && x.length === y.length && x.every((v, i) => v === y[i]);
export function verifySandboxExplain(report, session) {
    if (typeof session !== "string" || !/^hearth-ui-[a-f0-9]{24}$/.test(session)) throw new Error("invalid session");
    const s = report?.sandbox, e = report?.elevated;
    if (report?.agentId !== "main" || report?.sessionKey !== `agent:main:explicit:${session}`) throw new Error("unexpected session");
    if (s?.mode !== "all" || s?.scope !== "session" || s?.backend !== "openshell" || s?.workspaceAccess !== "none" || s?.sessionIsSandboxed !== true) throw new Error("unexpected sandbox");
    if (s?.runtimeWorkdir !== "/sandbox" || s?.workspaceSource !== "sandbox" || !same(s?.workspaceMounts, [])) throw new Error("unexpected workspace");
    if (!same(s?.tools?.allow, ["hearth-plan"]) || !same(s?.tools?.deny, ["exec", "process", "view_image"])) throw new Error("unexpected tools");
    if (e?.enabled !== false || e?.allowedByConfig !== false || e?.alwaysAllowedByConfig !== false) throw new Error("elevated access");
    return true;
}