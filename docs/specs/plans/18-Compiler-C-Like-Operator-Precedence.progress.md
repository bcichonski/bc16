# Progress — 18 Compiler: C-like operator precedence

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Grammar to C precedence, unary scope, `\|\|` 0/1 | — | High | Done | opus, started 2026-12-05T20:03Z, finished 20:13Z; test-guard PASS; wave 1 verify PASS (unit + e2e --changed quick, 217 OK, 1 xfail #62); size +68 B per program (basm +56, bdos +14, pre +14, calc/texted/theodore -4) |
| T2 | Precedence audit script and the scan of every B source | T1 | Medium | Done | sonnet, started 2026-12-05T20:21Z, finished 20:25Z; audit: 1 .b/.h hit (stdmem.b:98, kept D4), 14 docs hits, 0 test snippets; no source changed; wave 2 test-guard PASS, verify PASS (unit + e2e --changed quick 218 OK, 1 xfail #62) |
| T3 | Run-time e2e test of the new precedence | T1 | Medium | Done | sonnet, started 2026-12-05T20:21Z, finished 20:33Z; e2e test ~5 s, registered compiler area |
| T4 | Docs, design decision C24, version notes | T1 | Low | Done | haiku, started 2026-12-05T20:21Z, finished 20:23Z; returned Done (stale outside list: docs/analysis/03-compiler.md:38, 07:1354, 08:256); rework r1: stale analysis-doc lines (08:256, 03:38, 07:389) — haiku, started 20:58Z, finished 21:00Z (docs only, 3 lines) |
