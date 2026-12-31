# Progress — 308 BC128: data banks for programs

Plan revision: A2
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | The library `bank` | — | Medium | Done | codex (first), started 11:07 UTC, finished 11:12 UTC (implemented with checks); to be reworked after A1 (owner); reset by A1; codex (first, A1), started 11:14 UTC, finished 11:17 UTC; test-guard PASS; verify.sh build PASS |
| T2 | TextEd keeps its lines in data banks | T1 | High | Done | opus, started 11:18 UTC, done in 7 min; test-guard PASS; verify.sh build PASS; TEXTED.PRG 9,693 B / 76 sectors |
| T3 | Documentation, decision and sizes | T1, T2 | Medium | Done | codex (first), started 11:26 UTC; roadmap row 2.8 added by haiku; verify.sh build PASS; rework r1 (haiku): D16 says ten headers, roadmap rows 2.8/2.9 |
