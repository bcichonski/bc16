# Progress — 212 Inner-Block Locals in the Function Frame and Direct Address Loads

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Compiler: block scopes in the function frame (slot sharing, shadowing) | — | High | Done | opus, started 13:07, finished 13:23 UTC; wave 1 guard PASS, unit+e2e quick PASS (1 pre-existing xfail test_e2e_bcos:38); F of plan example is 3 (high-water rule), no program changed size |
| T2 | Compiler: constants and labels loaded straight into ds:di | T1 | Medium | Done | sonnet, started 13:30, finished 13:41 UTC; wave 2 guard PASS (ac1+pre goldens: dot line only), unit+e2e quick PASS (1 pre-existing xfail); total −7092 B |
| T3 | Docs: C2, C8, 03-compiler, src/bc/CLAUDE.md, doc 07 | T1 | Low | Done | rework r1 (G16 frame rule stale, design-decisions.md:1637), haiku, started 14:10, finished 14:12 UTC, guard PASS, unit PASS; earlier: haiku, started 13:30, finished 13:36 UTC; C2+C8 amended (#212), 03-compiler, src/bc/CLAUDE.md; doc 07 unchanged (history only) |
| T4 | Full rebuild, size record and size report | T1, T2 | Low | Done | haiku, started 13:50, finished 13:55 UTC; csv recorded, sizes.md; 0 constant copies remain (the 56/25/28/44 left are variable addresses); history line reformatted by /grind |
| T5 | Warning when an inner declaration shadows an outer name (A1) | T1 | Low | Done | added by A1 (owner); haiku, started 15:20, finished 15:28 UTC; rework r1 (earlier shadow tests printed the warning, G11) haiku 15:31–15:33; guard PASS, unit PASS, e2e quick PASS (1 pre-existing xfail) |
