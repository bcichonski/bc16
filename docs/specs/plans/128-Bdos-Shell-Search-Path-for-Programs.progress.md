# Progress — 128 bdos Shell Search Path for Programs

Plan revision: A2
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Shell search path + drive-prefixed program names, with e2e tests | — | Medium | Done | sonnet, started 2026-12-01 19:00 UTC; Blocked (SPEC: A1 empty-drive prompt) 19:14 → A2; resumed; Done 19:25 UTC (sys_codeend 0x59dc); wave PASS; rework r1 (haiku): stale docstring, Done; round 2 PASS |
| T2 | Document the rule (05-bdos, notes, D14) | — | Low | Done | haiku, started 2026-12-01 19:00 UTC, finished 19:01 UTC; reset by A1; rework (haiku) Done 19:10 UTC; reset by A2 (after T1, bdio_execute rename); rework 2 Done 19:28 UTC; wave PASS (test-guard PASS, full suite PASS) |
