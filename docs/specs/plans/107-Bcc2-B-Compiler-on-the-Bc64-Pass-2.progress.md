# Progress — 107 BCC2: B compiler on the BC64, pass 2

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `BCC2.PRG` frame: driver, `.TOK` reader, read 1, `.IR` writer, build, disc | — | High | Done | opus, started 10:54 UTC, paused by usage limit, resumed 11:50, finished 12:20 UTC; BCC2.PRG 9,830 B; deviation: main file = last FILE marker; wave PASS (guard PASS, unit + e2e quick changed 235 OK) |
| T2 | `BCC2.PRG` parser: statements, expressions, conditions, calls, raw `asm`, checks; size | T1 | High | Done | opus, started 12:21, finished 12:47 UTC; BCC2.PRG 20,023 B, no remedy; all 16 corpus files identical on the emulator; test-guard flagged a docstring-only line in this story's own new smoke test (not on master) — accepted; deviations: last-FILE main rule, dup params checked in read 1, char item in raw asm accepted, main without #heap writes .IR; wave PASS (unit + e2e quick changed 236 OK); rework r1 (from T4): duplicate parameter error must report the parameter's line, not the lookahead token's (bcc2.b ~1414-1420) — queued until T3 finishes (rebuild would disturb its sessions); r1 opus 13:20–13:26 UTC Done: head checks moved before the lookahead (dup param, param/function table full); BCC2.PRG 20,101 B; returned SPEC but the cause is T4's own test (ok substring count) → T4 rework |
| T3 | e2e: corpus identity, helloworld chain + speed, usage, op probe | T2 | Medium | Done | sonnet, started 12:54, finished 13:20 UTC; all 16 corpus + hello chain + op probe identical; BCC2 hello share 4,029,569 instr (session 11.47 M − 7.44 M); hello chain ~22.7 s; corpus modules ~190 s + ~176 s; guard PASS |
| T4 | e2e: errors and the shadowing warning | T2 | Medium | Done | sonnet, started 12:54, returned 12:56 UTC: bcc2 defect — duplicate parameter reported at the next token's line (DUPP.B:20 for line 10); module written, every other case passes (~31 s); waits for T2 rework r1; rework r1 sonnet 13:26 UTC: count only whole ok lines ("unexpected token" contains ok); r1 finished 13:29 UTC, module passes (1 test) |
| T5 | Docs, C28, size row | T2, T3 | Low | Done | haiku, started 13:27 UTC, finished; rework r1 (orchestrator-measured figures: 20,095 linked, 157 sectors, 987 free) finished 13:38 UTC; unit PASS |
