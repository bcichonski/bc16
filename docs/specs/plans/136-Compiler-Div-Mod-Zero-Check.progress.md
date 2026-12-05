# Progress — 136 Compiler: B `/` and `%` check the division-by-zero `O` flag

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | bdos: `fatal` escapes to the shell while a program runs | — | High | Done | opus, started 13:56 UTC, finished 14:10 UTC; vars 0x0dcc-0x0dd1, handler in F_bdio_install; wave1 PASS; rework r1: fallback + fatal-in-bdio-call tests (opus, 15:09 UTC); r1 done 15:13 UTC (2 tests added, no code change) |
| T2 | Compiler: checked `/` and `%` through a runtime routine | — | Medium | Done | sonnet, started 13:56 UTC, finished 14:05 UTC; divc/modc sections (+1 B/site); wave1 FAIL(tests): test_e2e_basm_obj_runtime RUNTIME.BAS:87 line too long; escalated to opus 14:19 UTC; opus retry done (comment wrap + line-length test); wave1 PASS |
| T3 | e2e: division by zero under bdos returns to the shell | T1, T2 | Medium | Done | sonnet, started 14:38 UTC, finished 14:42 UTC; test_e2e_div_zero.py; wave2 PASS |
| T4 | Docs and design decisions | T1, T2 | Low | Done | haiku, started 14:38 UTC, finished 14:42 UTC; wave2 PASS; rework r1: docs/06 BLINK numbers (haiku, 15:09 UTC); r1 done 15:11 UTC (BL_SYMS 408/512 79.7 %) |
