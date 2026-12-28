# Progress — 302 Block copy and fill instructions

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | ISA forms and CPU execution | — | High | Done | opus first; started 11:13Z; finished 11:16Z; test-guard PASS; verify build PASS; 3 named assembler tests red until T2 |
| T2 | `bc81asmc` assembles the three forms | T1 | Medium | Done | codex first; started 11:16Z; finished 11:18Z; test-guard PASS; verify build PASS |
| T3 | BASM assembles the three forms | T2 | Medium | Done | codex first; started 11:18Z; finished 11:24Z; test-guard PASS; verify build PASS; basmtab --check 0 |
| T4 | `std`'s `memcpy` and `mfill` use the instructions | T3 | Medium | Done | codex first; started 11:24Z; finished 11:28Z; test-guard PASS; verify build PASS |
| T5 | Measurements, docs and decisions | T4 | Medium | Done | codex first; started 11:28Z; baseline.py run by the orchestrator in parallel; finished 11:39Z; test-guard PASS; verify build PASS; basmtab --check 0 |
