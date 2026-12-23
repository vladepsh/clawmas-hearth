# Clawmas Hearth

The power goes out. Hearth helps you decide what to keep on by estimating how long a battery will last under different loads.

[**Current live source bundle**](Hearth-R16-live-source-review.zip) · [Contest entry](https://dev.to/vlad_epshtein/clawmas-hearth-keep-the-lights-skip-the-kettle-342o)

## Try the live demo

[**Watch the 30-second video**](https://www.youtube.com/watch?v=z1Qif3MgcuU) — actual UI capture and redacted evidence from a separate real security run. Holiday scenes and synthetic narration were generated with Google Flow; Flow is not needed to run Hearth.

[**Open Hearth (HTTPS)**](https://boating-fda-snowboard-net.trycloudflare.com/) — no account or installation. Change the battery capacity, compare loads and run the plan. This is a temporary, capacity-limited public demo (20 total calculations, 5 per rolling hour, one calculation at a time); allow around a minute for a real calculation. If it is unavailable, use the standalone calculator below.

In a verified external run with a fully charged 1024 Wh battery, 85% conversion efficiency and a 20% reserve, Hearth returned **696.32 Wh usable**, **17 h 24 min at 40 W**, and **2 h 03 min at 340 W**, with sandbox cleanup confirmed. The reserve applies to currently charged energy, not a fixed minimum state of charge. The kettle comparison assumes continuous draw rather than a normal boil cycle. These are planning estimates, not measurements or electrical advice. Hearth does not control appliances.

## How it works

The form routes a request to OpenClaw 2026.12.14. A local Qwen model selects `hearth_plan_estimate`; the deterministic Python planner calculates inside NVIDIA OpenShell 0.1.11. The verified answer is returned to the browser. The model and administrative gateway are not exposed by the public web entry point.

OpenClaw is responsible for the bounded tool workflow, not multiplication: the model selects the schema-constrained planner, the tool validates declared inputs and runs a fixed operation under a dedicated sandbox policy, and the verified response is returned after cleanup evidence. User-supplied commands and file paths are not accepted. The deterministic offline calculator is intentionally separate.

In a separate real security demonstration using strict Landlock policy, we observed:
- **ALLOW:** permitted scratch write/read succeeded.
- **DENY:** a benign protected-directory write failed with `EACCES`.
- **CLEANUP:** sandbox deletion confirmed by an empty dedicated gateway sandbox list.

The public estimate and security demonstration are distinct real runs. The live deployment uses a separately built and verified official Python ARM64-based image, not the original contest-pinned image. The pinned planner source has SHA-256 `41721bf51d17d9098b8af494df43421548aa485d9050d811b3fb3bd0f1d9b4eb`.

**Evidence and scope:** The separate ALLOW/DENY/CLEANUP security test was observed before the temporary tunnel was restored. On December 23 at 05:25 UTC, an independent external end-to-end calculation on the restored HTTPS site returned HTTP 200 in 69.7 seconds: 696.32 Wh usable, 17.408 h at 40 W and 2.048 h at 340 W. A second client saw the running status but no other user’s result; the dedicated gateway and runner journal were empty after cleanup. The eight evidence files matched their manifest (SHA-256 `f9d4114f13a845a7e6227c82ac395c62227f9582e4c3a3e9bdfc3dac67d871a9`). The security test was not repeated in this estimate. This demonstrates one specific protected-write restriction, not universal network/host isolation or a physical deletion attestation. The source bundle includes the redacted run IDs, manifest digests and exact runtime prerequisites in `docs/EVIDENCE-SUMMARY.md` and `docs/RELEASE.md`. After extracting it, run `shasum -a 256 -c SHA256SUMS` from the bundle root to verify the files; the offline calculator and fixture tests do not prove fresh OpenShell execution.

## Try the standalone calculator

[Browser fallback](https://onecompiler.com/python/45cqwfehh), or run locally with Python 3.11+ (no packages, account, network or OpenShell needed for **this calculator check**):

```sh
python3 -I -B hearth/plan.py < examples/outage.json
```

The fixed 512 Wh fixture yields 348.16 Wh usable, 8.704 h at 40 W and 1.024 h at 340 W. Compare [expected fields](examples/expected.json). This fallback does not demonstrate OpenClaw or OpenShell.

## Source and release scope

**Current R16-derived live source:** [Download the source review bundle](Hearth-R16-live-source-review.zip) (SHA-256 `51f04fbae987914705b8398e1e084a40bdb27a8c5603b0d6f304677988dc3c2a`). Includes the deployed planner, OpenClaw plugin, OpenShell bridge, public web UI and ingress, quota recovery, test suite, and reproduction/evidence notes. The bundle is source-only: runtime images, model weights, credentials and private configuration are not included. Read its README, docs/RELEASE.md, docs/EVIDENCE-SUMMARY.md and docs/QA.md. Verify SHA256SUMS before using it. Independent source/fixture QA: 372 passed, 6 skipped out of 378 distinct checks; the fixture checks are not fresh live proof. The source archive records four verified runs before temporary tunnel restoration; the later independent estimate and cleanup verification are described above, with no change to the source bundle.

The older loose files in the repository are the historical sanitized calculator and CLI review snapshot, **not the current live source**. Their live image pin is unset. See [earlier evidence scope](docs/EVIDENCE.md), [reproduction prerequisites](docs/LIVE-REPRODUCTION.md), [rights and approvals](docs/RIGHTS.md) and [contents](CONTENTS.md).

## Contest and demo

[Updated DEV entry](https://dev.to/vlad_epshtein/clawmas-hearth-keep-the-lights-skip-the-kettle-342o) · [OpenClaw Challenge Round 2](https://dev.to/challenges/openclaw-2026-12-16)

All I Want for Clawmas and North Pole Security. Vlad, Skydive and Jarvis worked on the project. AI tools assisted development, review, writing and visualisation.
