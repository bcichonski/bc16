# Progress — 158 bdos: format with no drive formats the boot drive

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `format` requires a drive, refuses the current drive and asks for confirmation | — | Medium | Done | sonnet; started 09:37, finished 09:47 UTC; guard PASS; unit + e2e quick PASS (1 known xfail) |
| T2 | e2e: `format` refusals leave both discs byte-identical, confirmed formats work | T1 | Medium | Done | sonnet; started 09:53, finished 10:04 UTC; module test_e2e_bdos_format.py (~20 s); guard PASS; unit + e2e quick PASS (1 known xfail) |
| T3 | Docs, decision D17, size log | T1 | Low | Done | haiku; started 10:09, finished 10:16 UTC; FORMAT 6744→7193 B (+6.7 %, > 2 % so size rows kept per A1); guard PASS; unit PASS |
