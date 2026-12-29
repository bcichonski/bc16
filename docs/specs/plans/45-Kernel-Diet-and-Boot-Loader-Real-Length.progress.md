# Progress — 45 Kernel diet and boot loader real length

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `mkdisc` writes the real last sector into the boot sector | — | Medium | Done | codex (first); started 18:47 UTC; finished 18:49 UTC, test-guard PASS, build PASS |
| T2 | E2E test that counts the loader's reads | T1 | Medium | Done | codex (first); started 18:50 UTC; finished 18:52 UTC, test-guard PASS, build PASS |
| T3 | Remove the unused bdio code | — | Low | Done | haiku; started 18:47 UTC; finished 18:49 UTC, test-guard PASS, build PASS |
| T4 | Docs, manifest comments and decision D22 | T1, T3 | Low | Done | haiku; started 18:50 UTC; finished 18:56 UTC, test-guard PASS, build PASS; rework r1 (haiku): 2 docs findings, started 19:06 UTC, finished 19:07 UTC, test-guard PASS |
