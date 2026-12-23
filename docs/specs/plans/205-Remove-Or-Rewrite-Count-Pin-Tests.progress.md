# Progress — #205 Remove or rewrite count-pin tests

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
|---|---|---|---|---|---|
| T1 | Unit suites: rewrite the count and inventory pins, comment the kept contracts, run the AC 2 probe | — | Medium | Done | sonnet; started 12:43Z; finished 12:54Z; 11 pins rewritten as rules, contract comments, AC 2 probe OK (117 tests); wave 1 PASS (unit + e2e quick 143 + 3 modules 29); rework r1 (Codex round 1, 4 findings): sonnet started 13:08Z, finished 13:18Z (4 findings fixed, mutations fail as expected); rework wave PASS; rework r2 (2 findings): sonnet started 13:32Z, finished 13:41Z (.b suffix + no-separator decl; both mutations fail); rework wave PASS |
| T2 | e2e disc suites: delete the duplicate exact-catalog tests, rewrite the utils rule, comment the kept layouts | — | Low | Done | haiku; started 12:43Z; finished 12:53Z; deleted 2 duplicate catalog tests, utils rule rewritten, 2 contract comments; wave 1 PASS (unit + e2e quick 143 + 3 modules 29); rework r1 (one-line comment): haiku started 13:08Z, finished 13:08Z (comment one line; test_e2e_bcc_disc 11 OK); rework wave PASS; reset by A1: haiku started 13:32Z, finished 13:39Z (A1 uniqueness tests on bcc/utils/os.bdd; mutation: duplicate passes check_disc_structure, fails new rule; 32 OK); rework wave PASS |
