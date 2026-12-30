# Progress — 306 BC128: bdos for the 128 layout

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | bcOS modules in sections, `blink.py --rom --gc` | — | Medium | Done | codex first, started 14:03Z, settled 14:06Z, guard PASS, build PASS |
| T2 | The 128 bdos image: layout, page 0, common code, installer, builder | T1 | High | Done | opus first, started 14:06Z, settled 14:12Z, guard PASS, build PASS |
| T3 | The 128 system disc in the standard build | T2 | Low | Done | haiku first, started 14:12Z, finished 14:15Z, 18 legacy outputs identical to master, guard PASS, build PASS |
| T4 | `check_memory_map.py` checks the 128 layout | T2 | Medium | Done | codex first, started 14:12Z, settled 14:16Z, guard PASS, build PASS |
| T5 | E2e tests of the 128 layout | T3 | Medium | Done | codex first, started 14:16Z, settled 14:22Z, 14 e2e tests pass, guard PASS, build PASS; rework r1: missing test for a chained command that runs, codex, started 14:33Z, settled 14:34Z, guard PASS |
| T6 | Documentation and decisions | T4, T5 | Medium | Done | codex first, started 14:22Z, settled 14:28Z, guard PASS, build PASS |
