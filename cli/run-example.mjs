import { readFile } from "node:fs/promises";
import { isAbsolute } from "node:path";
import { loadDriverProfile, loadRunnerProfile, requestContestPlan } from "./plugin/src/contest-driver.js";

const [driverFile, ...extra] = process.argv.slice(2);
if (!driverFile || extra.length || !isAbsolute(driverFile)) throw new Error("Use exactly one absolute path to the validated disposable driver profile");
const driver = loadDriverProfile(await readFile(driverFile, "utf8"));
const runner = loadRunnerProfile(await readFile(driver.runner_profile, "utf8"));
if (runner.same_sandbox_proof !== true) throw new Error("The fixed demo requires the strict same-sandbox proof");
const fixed = JSON.parse(await readFile(new URL("../examples/outage.json", import.meta.url), "utf8"));
process.stdout.write(JSON.stringify(await requestContestPlan(fixed, driver), null, 2) + "\n");
