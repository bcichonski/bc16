# Progress — 257 Reflow Every BC64 Source to 80 Characters

Plan revision: A4
Wave snapshot: 8e3c75fda538b6a92e3c6904b7582e1fb4e77e2e bc16

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Host bc: adjacent string literals are joined | — | Medium | Superseded | A1: done by #260 |
| T2 | BC64 BCC2: adjacent STR tokens are joined | T1 | High | Superseded | A1: done by #260 (in BCC lexer) |
| T3 | Reflow bcOS (bcos.basm) | — | Low | Done | haiku, started 07:06, finished 07:11; 31 lines split, bytecheck IDENTICAL |
| T4 | Reflow bdos (bdio.b, bdio.h, bdos.b, calc.b, format.b) | — | Medium | Done | sonnet (A3 Medium), started 07:40; haiku, started 2026-12-09 07:06, finished 07:08; no worktree changes; Blocked (SPEC: bdio_new_fdesc has 10 params; even 1-char names give an 86-char header, and host bc forbids a parameter list over lines — Decision 3 infeasible); reset by A2; reset by A3; finished 07:51; bdos quick e2e 140 OK; BDOS.SYS 15238→15168 B (−70), only bdio.o/BDOS.SYS/discs differ; test-guard PASS |
| T5 | Reflow bcc64 headers | — | Low | Done | haiku, started 07:06, finished 07:10; 391 comment lines rewrapped, bytecheck IDENTICAL, test_bcc64_headers 6/6 |
| T6 | Reflow the assembler sources | — | Medium | Done | sonnet, started 07:06, finished 07:13; reset by A1 (deps); bytecheck IDENTICAL; reset by A4 (test_basm2_forms table() helper); A4 dispatch sonnet 07:45; A4 helper fixed 07:47, test-guard PASS, test_basm2_forms OK |
| T7 | Reflow the compiler, linker and library sources | — | Medium | Done | sonnet, started 07:06, finished 07:12; reset by A1 (deps); bytecheck IDENTICAL |
| T8 | Rule check test and source-style notes | T3, T4, T5, T6, T7 | Low | Done | haiku, started 07:53, finished 07:56; unit OK; test-guard PASS |
| T9 | Host bc: a parameter list may break after a comma | — | Medium | Superseded | added by A2; superseded by A3 (owner) |
