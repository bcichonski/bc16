# Progress — 249 Speed up the PRE `#define` lookup

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Script that measures the lookup cost | — | Medium | Done | codex first; started 14:06Z; agent Done 14:11Z, test-guard PASS, build PASS |
| T4 | Hash over all characters for the define table (B) | — | Medium | Done | codex first; started 14:06Z; agent Done 14:09Z, test-guard PASS (e2e_areas.py allowed as task pointer), build PASS |
| T2 | Hash, chain walk and compare as the module `prea.basm` | T4 | Medium | Done | codex first; started 14:12Z; agent Done 14:16Z, test-guard PASS, build PASS |
| T3 | Before/after numbers, re-timing, docs and decision | T1, T2, T4 | Medium | Done | codex first; started 14:17Z; agent Done 14:46Z, test-guard PASS, build PASS |
