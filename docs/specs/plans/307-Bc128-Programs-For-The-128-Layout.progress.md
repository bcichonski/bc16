# Progress — 307 BC128: programs for the 128 layout

Plan revision: A5
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | BOF version 2 | — | Medium | Done | codex first failed (usage limit, no changes) -> sonnet; started 15:33 UTC; all else in T1 done; reset by A1, remaining edits on sonnet; finished 15:49 UTC; test-guard PASS, build PASS, 19 e2e PASS |
| T2 | bc128 as the default profile, legacy disc as test data | — | Medium | Done | codex first failed (usage limit, no changes) -> sonnet; started 15:33 UTC; all else in T2 done; reset by A1, remaining edits on sonnet; finished 15:49 UTC; test-guard PASS, build PASS, 19 e2e PASS |
| T3 | Sources, linkers and discs on the 128 layout, bdos 1.5 | T1, T2 | High | Done | opus, started 15:49 UTC; test-guard: 10 _prog.b files restored, all else in T3 done; A2 listed them, restored from T3 tree e84bb77; finished 16:24 UTC; test-guard PASS, build PASS, ROM identical, T3 modules PASS |
| T4 | Start-up check, program descriptor, refusal both ways | T3 | High | Done | opus, started 16:24 UTC; finished 16:35 UTC; test-guard PASS, build PASS, own unit + e2e modules PASS; code is complete; reset by A3 (0xfb), opus, started 18:06 UTC; finished 18:09 UTC, test-guard PASS, build PASS, 5 own modules PASS |
| T5 | Existing e2e tests and goldens on the 128 layout | T4 | Medium | Done | sonnet (codex over its usage limit), started 16:35 UTC; came back Blocked (SPEC): 2 test_areas tests solved inside the plan by converting instead of deleting the two bdos_fatal tests (sonnet rework); open: test_bdioh_disc_full.py::test_header_comment_lists_disc_full_and_free_range pins 0xf5 as free, belongs to T4, needs a third amendment; finished 16:57 UTC; test-guard PASS, build PASS, 93 e2e PASS |
| T6 | Web prompt detection and stack marks | T3 | Medium | Done | sonnet (codex over its usage limit), started 16:24 UTC; finished 16:28 UTC, test-guard PASS, build PASS, own unit + e2e modules PASS |
| T7 | Documentation and decisions | T4, T5, T6, T8 | Medium | Done | codex first, started 18:09 UTC; codex finished 18:18 UTC, test-guard PASS, docs only |
| T8 | Tests of #356 on the single bdio_run | T3 | Medium | Done | added by A4; codex first, started 18:06 UTC; codex finished 18:07 UTC, 94 unit tests PASS, test-guard PASS, build PASS |
