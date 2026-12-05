# Progress — 159 bdos: ls reports one catalog entry free too few

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Correct the free-entry figure in `ls` and update pinned tests/goldens | — | Low | Done | haiku, started 2026-12-05 14:3x, stopped at 3x budget (45 min) while running a last area e2e; work complete; overrun; test-guard PASS; wave verify PASS (unit + e2e changed quick 206 OK, 1 pre-existing xfail) |
| T2 | e2e tests: derived free-entry figure and full catalog | T1 | Medium | Done | sonnet, ~10 min; LsFreeEntriesTests (2 tests, ~6 s/session); mutation check failed as expected; test-guard PASS; wave verify PASS (full suite: 220 e2e OK, 1 pre-existing xfail test_tape_round_trip #62) |
