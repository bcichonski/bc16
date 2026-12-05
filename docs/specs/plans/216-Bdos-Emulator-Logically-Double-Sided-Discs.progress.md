# Progress — 216 Logically double-sided discs

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Geometry: bdos constants, memory-map move, emulator, host tools, unit tests | — | Medium | Done | sonnet, started 18:36Z, finished 18:41Z; test-guard: src/tests/e2e_harness.py (TRACKS line, not in Tests to modify) restored; production + listed tests done, unit had 3 fails from the 2 unlisted tests; reset by A1; re-dispatch sonnet started 18:43Z, finished 18:55Z; guard PASS; unit ALL PASSED; e2e changed quick PASS (1 xfail #62); rework r1: stale 0..1023 comments in ftool_mkdisc/ftool_text; done, unit PASS; sonnet started 19:13Z |
| T2 | Docs and design decisions (D20, D12, G2) | — | Low | Done | haiku, started 18:36Z, finished 18:42Z; docs only, verified with the next wave; rework r1: README geometry + per-disc free counts (measured: os 1,599 utils 1,728 bcc 1,311 basm 1,401 work 1,856); haiku started 19:13Z |
| T3 | e2e: files on the second side and the free count on an empty disc | T1 | Medium | Done | sonnet, started 18:55Z, finished 19:03Z; new test_e2e_double_sided.py (4.6 s) + e2e_areas entry; guard PASS; unit PASS; e2e changed quick PASS (1 xfail #62) |
