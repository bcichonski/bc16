# Progress — 126 Libraries split into .h + .o; link with blink.py

Plan revision: A2
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Object-mode include rule in `bc` | — | Medium | Done | rework r1 done (test_bdos_modules compiles real sources), verified round 2; sonnet, started 17:37, finished 17:43; wave 1 guard PASS, unit+quick e2e PASS |
| T2 | blink `--map` and a linked `bdos.map` in `check_memory_map.py` | — | Medium | Done | sonnet, started 17:37, finished 17:42 wave 1 guard PASS, unit+quick e2e PASS |
| T3 | Libraries compile on their own | T1 | Medium | Done | sonnet, started 17:47, returned Blocked (SPEC: 2 test conflicts) 17:55; reset by A1; re-dispatched sonnet 17:58, Blocked (SPEC: D4 wrong fact) 18:03; reset by A2; re-dispatched sonnet 18:06, finished 18:20; wave 2 guard PASS (e2e_areas.py allowed per A2 note), unit+quick e2e PASS |
| T4 | Build every disc program and BDOS.SYS through blink | T1, T2, T3 | High | Done | opus, started 18:16, finished 18:34; wave 3 guard PASS, full suite PASS (1 known xfail tape #32/#62), unit PASS |
| T5 | Linked sizes recorded and compared | T4 | Medium | Done | sonnet, started 18:34, finished 18:41; wave 4 guard PASS, unit PASS |
| T6 | Docs and design decisions | T4 | Medium | Done | sonnet, started 18:34, finished 18:41; wave 4 guard PASS, unit PASS |
