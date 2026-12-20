# Clawmas Hearth
**Private GitHub review candidate. Not yet approved for publication.**

The power goes out. Hearth helps you decide what to keep on by estimating how long a battery will last under different loads.

One fixed synthetic example: a fully charged 512 Wh battery, 85% conversion efficiency and a 20% reserve. Running the 40 W lights is estimated at **8 h 42 min**. At 340 W, if the kettle kept drawing its full load, the estimate is **1 h 01 min**. These are calculations, not measurements or electrical advice. Hearth does not control appliances. The strict example is fixed; we do not claim broader live input support.

## Try the standalone calculator
Requires Python 3.11+; no package installation, account, internet or OpenShell is required for **this calculator check**:

```sh
python3 -I -B hearth/plan.py < examples/outage.json
```

Compare `usableWh`, `choice`, and `allLoads` with [the expected fields](examples/expected.json). The same planner and fixture reproduced those values in a separate earlier offline check. This command does not demonstrate OpenClaw or OpenShell.

## What OpenClaw and OpenShell did
In a previous run, OpenClaw invoked `hearth_plan_estimate`; a local Qwen model selected the tool, and the deterministic planner did the math. In the same admitted NVIDIA OpenShell sandbox, a scratch write/read succeeded and a harmless protected-folder write was denied with `EACCES`. The sandbox was deleted and the final list was empty. [Scope of evidence](docs/EVIDENCE.md).

The sanitized CLI source here is a separate review candidate; its live image pin is intentionally **unset**. Do not install or run it live until an approved image has been built, pinned and checked. See [live reproduction prerequisites](docs/LIVE-REPRODUCTION.md), [rights and approvals](docs/RIGHTS.md), and [manifest](CONTENTS.md).

## Contest and demo
Target track: **All I Want for Clawmas**, with **North Pole Security** opt-in after review. [Contest](https://dev.to/challenges/openclaw-2026-12-16) · [DGX survey](https://dev.to/survey/openshell-feedback-survey-9c7dbf60). The updated demo is private; no public link is assigned to it here. The earlier unlisted cut is not the corrected review cut. Do not insert a substitute URL.
