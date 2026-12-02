# Progress — 200 Tests: e2e checks take ~20 min

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | SLOW list and the `quick` tier, with unit tests | — | Medium | Done | sonnet, started 16:37, finished 16:39; unit + quick compiler ok; wave 1 verified (test-guard PASS, all 50 e2e modules pass, unit ok); reset by A1; sonnet, started 17:58, finished 18:03; test-guard PASS; quick --changed all areas 2m12s (1 xfail: test_tape_round_trip #32/#62, pre-existing) |
| T2 | Docs: README Testing, CLAUDE.md, G13 | T1, T3, T4 | Low | Done | haiku, started 18:05, finished 18:08; test-guard PASS; unit ok |
| T3 | CI e2e area job timeout 60 minutes | — | Low | Done | haiku, started 16:37, finished 16:37; actionlint ok |
| T4 | Emulator speed-up: no per-instruction debug work when debug is off (+ measured micro-optimizations) | — | High | Done | added on resume (OQ-1 answer); opus, started 16:37, finished 16:44; 2.7x (4.24→1.55 s); kept debug skip + flag writes, inc_pc reverted (7%) |
