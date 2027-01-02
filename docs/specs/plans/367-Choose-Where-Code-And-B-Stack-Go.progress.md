# Progress: 367 Choose Where Code and the B Stack Go

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Host formats and compiler: #stack and #overlay | — | Medium | Done | codex first; started 2026-12-31 13:52 UTC; finished 13:59 UTC; test-guard PASS; build PASS |
| T2 | blink.py: stack placement, overlay areas, .ovr files | T1 | High | Done | opus first; started 13:59 UTC; finished 14:03 UTC; test-guard PASS; build PASS |
| T3 | E2E: run the placed programs on bc128 | T2 | Medium | Done | codex first; started 14:03 UTC; finished 14:06 UTC; 6 e2e + 91 unit passed; test-guard PASS; build PASS |
| T4 | Machine compiler and assembler: the two directives | T3 | Medium | Done | codex first; started 14:07 UTC; finished 14:10 UTC; 8 e2e + 82 unit passed; test-guard PASS; build PASS |
| T5 | BLINK: stack placement, overlay areas, .OVR files | T4 | High | Done | opus first; started 14:10 UTC; finished 14:21 UTC; image 20903 B, ends 0x91a7, room 601 B (estimate was 1.5-2 KB growth, real 3037 B); test-guard PASS; build PASS |
| T6 | Byte-identity proof and size records | T5 | Medium | Done | sonnet first (not suitable for codex); started 14:21 UTC; finished 14:28 UTC; 880 files identical; 9 size rows; test-guard PASS |
| T7 | Docs, decisions and roadmap | T6 | Medium | Done | codex first; started 14:28 UTC; finished 21:15 UTC; docs only; test-guard PASS; rework r1: docs/07 lost two still-true statements (codex); started 21:34 UTC; rework finished 21:35 UTC; docs/07 only; test-guard PASS |
| T8 | One load dot more in the golden shared_modules_ac1_run | T4 | Low | Done | added by A1; haiku first; started 21:25 UTC; finished 21:26 UTC; one line changed; module 5/5; test-guard PASS |
