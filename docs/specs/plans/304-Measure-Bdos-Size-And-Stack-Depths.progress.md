# Progress — 304 Measure BDOS.SYS size and stack depths

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Stack marks in the emulator | — | Medium | Done | codex first; started 2026-12-29 13:57 UTC; finished 2026-12-29 14:01 UTC; test-guard PASS; build PASS |
| T2 | Harness switch and booted-system test | T1 | Medium | Done | codex first; started 2026-12-29 14:01 UTC; finished 2026-12-29 14:03 UTC; test-guard PASS; build PASS |
| T3 | Measurement script | T1, T2 | Medium | Done | codex first; started 2026-12-29 14:03 UTC; codex first: Blocked 14:09 UTC (harness leaves an empty mark file when the emulator never starts, missing-ROM scenario); test-guard PASS; build PASS; escalation to opus started 14:11 UTC; opus Done, finished 2026-12-29 14:14 UTC; test-guard PASS; build PASS |
| T4 | Measure and update the docs | T3 | Medium | Done | codex first; started 2026-12-29 14:14 UTC; finished 2026-12-29 14:18 UTC; test-guard PASS; build PASS |
