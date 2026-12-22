# Progress — 70 ftool: importing ftool.py runs main() (no __main__ guard)

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `__main__` guard + `main(argv)` in ftool, tests without the import workaround | — | Medium | Done | sonnet, started 13:38Z, finished 14:02Z; test-guard PASS; agent: unit+e2e quick pass, rebuild sha256 identical (25 files); barrier unit+e2e quick PASS; rework r1: assert import stderr empty (Codex); sonnet, started 14:19Z, finished 14:29Z; test-guard PASS; unit PASS |
