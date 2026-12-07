# Progress — 247 bdio_fdelete leaves a catalog hole

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | bdio delete compacts the catalog + BDOS-level e2e regression test | — | Medium | Done | sonnet, started 16:58, finished 17:08 UTC; test-guard PASS; unit + e2e changed quick PASS (241) |
| T2 | rm deletes through bdio_fdelete | T1 | Medium | Done | sonnet, started 17:16, finished 17:26 UTC; RM.PRG 5,258 -> 4,067 B; test-guard PASS; unit + e2e changed quick PASS (241) |
| T3 | Docs, decision D21 and size log | T2 | Low | Done | haiku, started 17:35, finished 17:39 UTC; orchestrator trimmed code_size.csv to bdos/rm rows (other 27 rows = pre-existing master drift); test-guard PASS; unit PASS |
