// Offline draft; not registered with OpenClaw.
import { defineToolPlugin } from "openclaw/plugin-sdk/tool-plugin";
import { Params } from "./adapter.js";
import { makeContestInvoker } from "./contest-adapter.js";

// Opt-in contest profile: only when HEARTH_CONTEST_PROFILE names a profile. The tool, its
// schema and every check stay the same; only the host paths of the runner change.
const contestProfile = process.env.HEARTH_CONTEST_PROFILE;
const invoke = contestProfile ? makeContestInvoker(contestProfile) : async () => { throw new Error("A validated isolated contest profile is required"); };

export default defineToolPlugin({
  id: "hearth-plan",
  name: "Hearth Plan",
  description: "Estimate a declared emergency power plan.",
  tools: (tool) => [
    tool({
      name: "hearth_plan_estimate",
      description: "Estimate power duration from declared battery, selected and deferred loads, and checklist. Results are estimates, not measurements. No files, paths, shell commands, or external requests are accepted.",
      parameters: Params,
      execute: async (input, _config, context) => invoke(input, context?.signal),
    }),
  ],
});

