# Progress — 40 Linear sector addressing in bdio and the boot loader

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Drive and `ftool` geometry on the host | — | Medium | Done | codex first; started 13:31 UTC, finished 13:35 UTC; wave 1 PASS (guard, build, boot test) |
| T2 | Geometry block and linear boot loader | — | Medium | Done | codex first; started 13:31 UTC, finished 13:35 UTC; wave 1 PASS (guard, build, boot test) |
| T3 | Linear sectors in bdio, `format` and BLINK | T2 | High | Done | opus first; started 13:36 UTC, finished 13:43 UTC; wave 2 PASS (guard, build, memory map) |
| T4 | 80 × 32 end-to-end proof | T1, T2, T3 | Medium | Done | codex first; started 13:44 UTC, finished 13:49 UTC; wave 3 PASS (guard, build, own module) |
| T5 | Docs, decisions and size log | T1–T4, T6 | Medium | Done | codex first; started 13:49 UTC; docs and sizes.md done, only the size log is open; returned as ENV, reproduced on clean master; reset by A1; codex first (A1), started 21:20 UTC, finished 21:24 UTC; wave 6 PASS (guard; docs and CSV only, build unchanged); rework r2: restore the #39 recommendations; codex, started 21:49 UTC, finished 21:50 UTC; rework r3: restore the 05-bdos roadmap text and D20's owner decision; codex, started 22:00 UTC, finished 22:07 UTC, not re-reviewed (round cap) |
| T6 | Size tool measures the composed BDOS.SYS | — | Low | Done | added by A1; haiku; started 21:16 UTC, finished 21:20 UTC; wave 5 PASS (guard, build); rework r1: missing-binary test repeats the missing-map case; haiku, started 21:34 UTC, finished 21:35 UTC |
