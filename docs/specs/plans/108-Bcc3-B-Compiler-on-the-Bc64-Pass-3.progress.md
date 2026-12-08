# Progress — 108 BCC3: B compiler on the BC64, pass 3

Plan revision: A6
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `BCC3.PRG` frame: driver, `.IR` reader, read 1, sections/symbols/strings, simple ops, build, disc | — | High | Done | opus, started 10:38, finished 10:54 UTC; test-guard PASS; unit + e2e changed quick PASS (244); BCC3.PRG 17,269 B linked; also did ENTER/LEAVE/LDV*/STV* |
| T2 | `BCC3.PRG` expander: every op template, jumps, raw `asm`, local functions, errors; size | T1 | High | Done | opus, finished 11:35 UTC; test-guard PASS; unit + e2e quick PASS (245); BCC3.PRG 20,377 B; corpus 16/16 identical; hello BCC3 3.43 M instr |
| T3 | e2e: corpus identity, op probe, helloworld speed, usage and errors | T2 | Medium | Done | sonnet, 11:35–12:08 UTC (overrun, active); test-guard PASS; unit + e2e quick PASS (253); 7 e2e modules + unit probe check |
| T4 | e2e: link on the BC64 (AC 2), full machine session (AC 3, AC 6), texted compile time (AC 5) | T2 | Medium | Done | sonnet, started 14:25, finished 15:04 UTC (overrun, active); test-guard PASS; unit + e2e quick PASS (260); compile share 14.86 M, link 10.43 M; texted 3 passes 362.3 M instr / 880 s |
| T5 | Docs, C29, size row, `.O` ratio | T3, T4, T6, T7, T8 | Low | Done | reset by A1; haiku, started 15:04 UTC; docs + C29 + bcc64/bcc3 row (20,396 flat / 20,390 linked); .O ratio 1.41–4.83 (texted 1.45); unit PASS; test-guard PASS ; rework r1 (verifier round 1: 03-compiler string error text; BASM room figures), haiku, started 15:15 UTC; r1 done (03 error text; BASM room 6,502/8,724, split +56/+112 B); unit PASS |
| T6 | File tools on `bcc.bdd` and `basm.bdd` (A1, D16) | — | Low | Done | added by A1; haiku, 12:18–12:23 UTC; bcc.bdd 797 free, basm.bdd 1229 free; new test_e2e_basm_disc_tools ; test-guard PASS; unit + e2e quick PASS (254) |
| T7 | String literal limit 254 bytes in `bc`, BCC and BCC3 (A3, D17) | T8 | Medium | Done | added by A2; reset by A3; sonnet, started 12:38 UTC; Blocked (SPEC: test-conflict test_bcc2_probe_ops ≥256 LDS) → A4; reset by A4, continued; Blocked (SPEC: test-conflict bc_ir_expand_tests 300-byte literal; BCC check unreachable) → A5, continued; code done (host limit in bc_tok.lex + EXPRESSION_CONST_STR.emit, BCC3 text, bcc.b unchanged), test-guard PASS; third SPEC block → cap; A6 (owner lifted cap), resumed; blink literal 254 B; test-guard PASS; e2e quick PASS (254) |
| T8 | Split the long table literals of `basm.b` / `basm2.b` (A3, D17) | — | Medium | Done | added by A3; sonnet, 12:18–12:28 UTC; basm 252+28, basm2 250+250+180; test-guard PASS; unit + e2e quick PASS (254) |
