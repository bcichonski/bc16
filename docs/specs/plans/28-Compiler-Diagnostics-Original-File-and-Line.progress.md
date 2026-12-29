# Progress — 28 Compiler Diagnostics with the Original File and Line

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Source map and located preprocessor and `--tok` errors | — | Medium | Done | codex first, started 09:15Z; finished 09:19Z, 99 unit tests pass, test-guard PASS, verify build PASS |
| T2 | Syntax errors at the original file, line and column | T1 | Medium | Done | codex first, started 09:20Z; finished 09:23Z, 219 unit tests pass, precedence audit 0 differences, test-guard PASS, verify build PASS |
| T3 | Semantic errors and warnings at the original position | T2 | High | Done | opus first, started 09:24Z; finished 09:37Z, byte identity IDENTICAL (51 sources, 5 modes, 210 files), test-guard PASS, verify build PASS |
| T4 | `--source-comments` | T3 | Medium | Done | codex first, started 09:38Z; finished 09:40Z, 295 unit tests pass, byte identity IDENTICAL, test-guard PASS, verify build PASS |
| T5 | Documentation | T4 | Low | Done | haiku first, started 09:45Z; finished 09:49Z, docs only, test-guard PASS, verify build PASS |
