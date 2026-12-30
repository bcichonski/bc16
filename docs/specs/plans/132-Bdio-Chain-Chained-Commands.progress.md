# Progress — 132 `bdio_chain` and chained commands

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `bdio_chain` and the shell's next command | — | Medium | Done | codex (first), started 19:34 UTC, finished 19:38 UTC; guard PASS, build PASS |
| T2 | The passes chain on success; `-c` and `-s` | T1 | High | Done | opus (first), started 19:38 UTC, finished 19:42 UTC; guard PASS, build PASS; rework r1: unknown -c.../-s... switch must be ignored, opus, started 19:58 UTC, finished 20:00 UTC; guard PASS, build PASS; rework r2: getexactswitch over-read, opus, started 20:10 UTC, finished 20:13 UTC; guard PASS, build PASS |
| T3 | E2E: what stops the chain | T2 | Medium | Done | codex (first), started 19:42 UTC, finished 19:45 UTC; guard PASS, build PASS |
| T4 | Baseline script and web help text | T2 | Low | Done | haiku (first), started 19:42 UTC, finished 19:43 UTC; guard PASS, build PASS |
| T5 | Docs, decision record, size log | T1, T2, T3, T4 | Medium | Done | codex (first), started 19:45 UTC, finished 19:56 UTC; guard PASS, build PASS; rework r1: sizes after the T2 rework, codex, started 20:00 UTC, finished 20:05 UTC; guard PASS, build PASS; rework r2: occupied-sector figure and sizes, codex, started 20:13 UTC, finished 08:39 UTC; guard PASS |
