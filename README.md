# Clawmas Hearth

The power goes out. Hearth helps you decide what to keep on by estimating how long a battery will last under different loads.

## Try the live demo

[**Open Hearth (HTTPS)**](https://districts-seller-entity-causes.trycloudflare.com/) — no account or installation. Change the battery capacity, compare loads and run the plan. This is a temporary, capacity-limited public demo; allow around a minute for a real calculation. If it is unavailable, use the standalone calculator below.

In a verified external run with a fully charged 1024 Wh battery, 85% conversion efficiency and a 20% reserve, Hearth returned **696.32 Wh usable**, **17 h 24 min at 40 W**, and **2 h 03 min at 340 W**, with sandbox cleanup confirmed. The reserve applies to currently charged energy, not a fixed minimum state of charge. The kettle comparison assumes continuous draw rather than a normal boil cycle. These are planning estimates, not measurements or electrical advice. Hearth does not control appliances.

## How it works

The form routes a request to OpenClaw 2026.12.14. A local Qwen model selects `hearth_plan_estimate`; the deterministic Python planner calculates inside NVIDIA OpenShell 0.1.11. The verified answer is returned to the browser. The model and administrative gateway are not exposed by the public web entry point.

In a separate real security demonstration using strict Landlock policy, we observed:
- **ALLOW:** permitted scratch write/read succeeded.
- **DENY:** a benign protected-directory write failed with `EACCES`.
- **CLEANUP:** sandbox deletion confirmed by an empty dedicated gateway sandbox list.

The public estimate and security demonstration are distinct real runs. The live deployment uses a separately built and verified official Python ARM64-based image, not the original contest-pinned image. The pinned planner source has SHA-256 `41721bf51d17d9098b8af494df43421548aa485d9050d811b3fb3bd0f1d9b4eb`.

## Try the standalone calculator

[Browser fallback](https://onecompiler.com/python/45cqwfehh), or run locally with Python 3.11+ (no packages, account, network or OpenShell needed for **this calculator check**):

```sh
python3 -I -B hearth/plan.py < examples/outage.json
```

The fixed 512 Wh fixture yields 348.16 Wh usable, 8.704 h at 40 W and 1.024 h at 340 W. Compare [expected fields](examples/expected.json). This fallback does not demonstrate OpenClaw or OpenShell.

## Source and release scope

The public source snapshot is a sanitized calculator and CLI review candidate, **not the exact current live deployment package**. Its live image pin is intentionally unset; do not run the CLI live until an approved image has been built, pinned and checked. See [earlier evidence scope](docs/EVIDENCE.md), [reproduction prerequisites](docs/LIVE-REPRODUCTION.md), [rights and approvals](docs/RIGHTS.md) and [contents](CONTENTS.md).

## Contest and demo

[Updated DEV entry](https://dev.to/vlad_epshtein/clawmas-hearth-keep-the-lights-skip-the-kettle-342o) · [OpenClaw Challenge Round 2](https://dev.to/challenges/openclaw-2026-12-16)

All I Want for Clawmas and North Pole Security. Vlad, Skydive and Jarvis worked on the project. AI tools assisted development, review, writing and visualisation.
