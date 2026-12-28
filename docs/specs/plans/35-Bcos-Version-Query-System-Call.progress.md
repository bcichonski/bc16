# Progress: 35 bcOS version query system call

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | bcOS 1.3: `os_version` in slot `0x34`, banner and ROM file name | — | Medium | Done | codex (first), started 17:29 UTC; finished 17:33 UTC; test-guard PASS; verify build PASS |
| T2 | bdos checks the ROM version at start-up | T1 | Medium | Done | codex (first), started 17:33 UTC; finished 17:37 UTC; test-guard PASS; verify build PASS; real 1.2 ROM boot: message once, exit 0 |
| T3 | Docs, run commands and decision O6 | T1, T2 | Low | Done | haiku, started 17:37 UTC; finished 17:41 UTC; test-guard PASS; build covered by the 3b run; rework r1: ROM range end is exclusive in the memory maps, haiku, started 17:52 UTC; rework finished 17:52 UTC; test-guard PASS; rework r2: stale limits in docs/analysis, haiku, started 18:02 UTC; rework r2 finished 18:02 UTC; test-guard PASS |
