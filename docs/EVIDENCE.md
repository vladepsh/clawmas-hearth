# Evidence and test scope

| Evidence | What is established | What is not established |
|---|---|---|
| One historical live run | OpenClaw invoked the named tool; the deterministic outputs matched the synthetic fixture; one strict OpenShell sandbox recorded scratch allowed, protected write denied with EACCES, and deletion, with an empty final list. | No second live run, judge's replay, hardware battery measurement, production UI, or separately preserved before/after planner hashes. |
| Offline planner | The exact planner and fixed fixture reproduced 348.16 Wh, 8.704 h at 40 W and 1.024 h at 340 W in an earlier fresh extraction without network. | No OpenClaw, OpenShell, or sandbox execution is established by that check. |
| Historical producer tests | 123 JS assertions; baseline 69 Python passes and 6 SDK skips; diagnostic 75 Python passes and 6 SDK skips, including 6 additional mock-backed tests; 6 separate calculator checks. | Not results for the sanitized source tree in this archive. |
| This repository candidate | Static file-set, dependency lock, license notes, protected material exclusions, and pinned-source consistency checked. | No package install, build, candidate code execution, sign-in or live replay was done for this archive. |

The earlier observed run used OpenClaw 2026.12.14 and OpenShell 0.1.11 with native MicroVM, local llama.cpp/Qwen, and an existing private ARM64 image that is intentionally **not included**. No raw traces, machine paths or private evidence files are published in this candidate. The corrected private demo is a visual reconstruction based on observed results, not a screen recording.
