# Progress — 305 BC128 memory bus chip and the `bc128` profile

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | The banked memory bus and its direct CPU access | — | High | Done | opus, started 12:21Z; finished 12:26Z; test-guard PASS, build PASS |
| T2 | The chip's two ports and the `bc128` profile | T1 | Medium | Done | codex (first), started 12:27Z; finished 12:30Z; test-guard PASS, build PASS |
| T3 | E2E: the legacy system on `bc128` | T2 | Medium | Done | codex (first), started 12:31Z; finished 12:33Z; test-guard: src/tests/test_e2e_machine_profiles.py (existing docstring line replaced), restored; escalated to opus, started 12:34Z; opus finished, test-guard PASS, build PASS (12:36Z) |
| T4 | Docs and decision record | T1, T2, T3, T5 | Medium | Done | codex (first), started 12:36Z; finished, test-guard PASS, build PASS (12:51Z) |
| T5 | Nightly full e2e tier on `bc128` | T2 | Medium | Done | codex (first), started 12:31Z; finished 12:32Z; test-guard PASS, build PASS |
