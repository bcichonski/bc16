# Progress — 198 BASM: evaluate .assert on the BC64

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Pass 1 writes the ASSERT statement | — | Medium | Done | sonnet, started 19:38, finished 19:47 Done; wave1 guard PASS, unit+quick PASS; rework r1 (orchestrator review): BASM_STATE &&/|| precedence lets .org follow an assert → fixed 19:56 (sonnet), guard PASS, unit + basm_parse PASS |
| T2 | Pass 2 evaluates asserts; e2e tests vs the host | T1 | High | Done | opus, started 19:57, finished 20:21; guard PASS, unit PASS, quick+changed 223 OK (1 xfail: test_e2e_bcos tape #62, pre-existing); BASM2.PRG 23,790 B |
| T3 | Docs and decision C16 | — | Low | Done | haiku, started 19:38, finished 19:39; docs 02/05/06 + C16 |
| T4 | Size record and size statements | T1, T2 | Low | Done | haiku, started 20:30, finished 20:40; guard PASS, unit PASS; basm 25,606 / basm2 23,790; rework r1 (verifier round 1): C16 sizes stale, started 20:58, finished 20:59, guard PASS |
