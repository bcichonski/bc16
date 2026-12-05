# Progress — 166 Format -q With a Drive Leaves the Catalog Unchanged

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Fix `format`: return codes, catalog creation, quick format keeps `BDOS.SYS`; e2e tests | — | Medium | Done | sonnet, started 12:13, finished 12:28; FORMAT.PRG 7193→7514 B (+4.5 %); test-guard PASS; unit PASS, e2e quick PASS (202, 1 xfail) |
| T3 | Full format writes `BDOS.SYS` where the boot loader reads it (A1) | T1 | Medium | Done | sonnet, started 12:34, finished 12:40; FORMAT.PRG 7994 B (+801 B vs master, +11.4 %); test-guard PASS; unit PASS, e2e quick PASS |
| T2 | Docs, decision D18, size record | T1, T3 | Low | Done | haiku, started 12:44, finished 12:49; prg/format 7193→7994 B (+801 B, +11.1 %), CSV rows bdos/format + prg/format; test-guard PASS; unit PASS (agent) |
