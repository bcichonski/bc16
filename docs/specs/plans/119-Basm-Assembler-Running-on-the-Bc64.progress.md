# Progress — 119 BASM: assembler running on the BC64

Plan revision: A5
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Skeletons, intermediate format, build and `asm.bdd` | — | Medium | Done | reset by A2; sonnet r3 12:26–14:10 UTC (paused by API rate limit ~12:35–14:01, resumed same agent); guard: e2e_areas.py config change accepted (plan §2.3 'Change'); unit PASS, happy 54 OK, bcc64 7 OK; BASM.PRG 24,060 B (8,580 left), BASM2.PRG 12,378 B (20,262 left). r2: sonnet 12:20–12:24 Blocked SPEC test-conflict main (base build in scratchpad/base). r1: sonnet 12:13–12:16 Blocked SPEC test-conflict; runtime.basm D7 rewrap done; probe sizes pass1 19,094 B, pass2 (overestimate) 24,019 B |
| T2 | Pass 1: BASM.PRG parser | T1 | High | Done | rework r1 opus 20:59–21:19: define table 0x800→0x1100 (bdioh.h uses 3,545 B), data moved up, CPU stack 1,022 B (88 used); BASM.PRG unchanged 32,377 B; opus 14:11–14:56 UTC; guard PASS, unit PASS, happy 54 OK, bcc64 10 OK; BASM.PRG 32,183 B (457 left); ~0.8 s/code line on emulator (runtime.basm est. 5–7 min); two inner loops in inline asm |
| T3 | Pass 2: BASM2.PRG encoder and object writer | T2 | High | Done | opus 14:56–15:30 UTC; guard PASS, unit PASS, happy 54 OK, bcc64 16 OK; BASM2.PRG 28,228 B (4,412 left); name table 3,840 B (~153 names); ~0.6 s/stmt |
| T4 | Byte-identity e2e: runtime.basm, sample modules, all forms | T3 | Medium | Done | sonnet 15:31 UTC, paused by API rate limit, resumed 19:01, finished 19:27; forms_all 124 s, fixkinds 97 s, runtime.basm 749 s (pass1 610 s + pass2 139 s, session timeout raised via mock in the test); tests.yml e2e timeout 10→20 min; wave guard PASS, unit PASS |
| T5 | Workflow and error e2e: texted → basm → blink.py → run | T3 | Medium | Done | sonnet 15:31 UTC, paused by API rate limit, resumed 19:01, finished 19:14; workflow 51 s (happy), user errors 72 s; happy 55 OK, unit PASS |
| T6 | Docs, decision C13, sizes and memory | T4, T5 | Low | Done | haiku, started 19:28 UTC, finished 19:45 (fix-up: C13 plan-letter refs removed); guard PASS, unit PASS |
| T7 | `ad` records and `_` identifiers in BASM/BASM2 (A3) | T6 | High | Done | added by A3; opus 19:56–20:36 UTC; .BAI ADDR kind 5; #code in a header = error (as the oracle); guard PASS; unit, happy 55, bcc64 22 OK; BASM.PRG 32,377 B (263 left), BASM2.PRG 28,751 B |
| T8 | Byte identity of the library `.basm` modules (A3) | T7 | Medium | Done | added by A3; bdioa covered by test_e2e_basm_lib_6 (4 min 36 s) after the T2 rework; sonnet 20:36–20:59: 7 of 8 modules byte-identical (committed 5d56e1a); bdioa blocked: BDIOH.H:103 define table full (BASM_TABLELEN 0x800) |
| T9 | Docs for A3 | T8 | Low | Done | added by A3; haiku 21:19–21:26 UTC; unit PASS |
| T10 | Library e2e after #123 and under load (A4) | T9 | Medium | Done | added by A4; sonnet 07:23–08:03 UTC; guard PASS; unit, happy 55, bcc64 28 OK |
