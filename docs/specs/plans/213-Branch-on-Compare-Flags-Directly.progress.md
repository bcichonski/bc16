# Progress — 213 Branch on Compare Flags Directly

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Condition emitter for `if`/`while` + constant-left swap | — | High | Done | reset by A1; run 2 opus 23:24–00:37 UTC (overrun, quick e2e); run 1: opus 23:07–23:24, SPEC block (bdio_buffered golden) → A1; sizes −18,226 B total; wave verify: test-guard PASS, unit PASS (verify.sh UNSUPPORTED) |
| T2 | Compare helper contract (A and `Z`): docs, comments, test | — | Medium | Done | sonnet, started 23:07, finished 23:14; unit PASS (agent); test-guard PASS |
| T3 | E2E truth table of conditions on the booted system | T1 | Medium | Done | sonnet, started 00:39, finished 00:46; test_e2e_conditions 3 tests ~33 s; test-guard PASS, unit PASS |
| T4 | Docs, decision C22, size record and size report | T1, T2, T3 | Medium | Done | sonnet, started 00:46, finished 00:58; total −18,226 B (−6.7 %); BLINK tables ≤ 76 %; blink_bdos PASS; test-guard PASS, unit PASS |
