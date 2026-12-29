# Progress — 318 BASM remaining bc8186 frame forms and constant-store templates

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | BASM takes every bc8186 frame form | — | High | Done | opus first; started 2026-12-29 12:26 UTC; finished 12:38 UTC; test-guard PASS, build PASS; BASM.PRG 26274→27017, BASM2.PRG 22578→23086 with unchanged bc |
| T2 | Host `bc`: constant stores as `E5` | T1 | Medium | Done | codex first; started 2026-12-29 12:38 UTC; finished 12:43 UTC; test-guard PASS, build PASS; own modules 108 pass |
| T3 | BCC3: constant stores as `E5` | T2 | Medium | Done | codex first; started 2026-12-29 12:43 UTC; finished 12:47 UTC; test-guard PASS, build PASS; 14 tests in 8 own modules pass; bcc3.prg 18078 |
| T4 | Goldens, code sizes and guest instructions | T1, T2, T3 | Medium | Done | sonnet first (codex: not buildable, needs a scratch copy outside the repo); started 2026-12-29 12:47 UTC; finished 12:53 UTC; test-guard PASS, build PASS; all programs -2.95 %, texted compile -1.52 %, BDOS.SYS link -1.95 % vs master |
| T5 | Docs, design decisions and roadmap | T4 | Medium | Done | codex first; started 2026-12-29 12:53 UTC; finished 12:59 UTC; test-guard PASS, build PASS |
