# Progress — 232 bcOS upchar does not convert z to Z

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Fix the `upchar` bound, docs, ROM-level boundary test | — | Low | Done | haiku; started/finished 2026-12-09; test-guard PASS; unit PASS |
| T2 | E2E: lower-case `z` program and file names reach `Z` files | T1 | Medium | Done | sonnet; started/finished 2026-12-09 (~16 min); test-guard PASS; unit + e2e --changed quick PASS (agent), 3b: unit + impacted areas (owner rule 2026-12-09) |
