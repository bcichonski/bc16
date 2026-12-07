# Amendment requests — 106

## A1 — 2026-12-06 — requested by T1
wrong-fact — D2/T1 assume "B treats newlines as whitespace" so long code lines can be broken at any token boundary — src/bc/bc_grammar.py allows `nl` only inside call parentheses (after `(`, around `,`, before `)`) and after statements; a break inside a binary expression, an if/while condition or an assignment is a syntax error. 7 lines stay over 80 characters after every code-neutral reflow: ls.b:48 (92), cp.b:31 (92), rm.b:87 (81), cha.b:33 (105), cha.b:80 (118), texted.b:580 (96), strings.b:41 (91); the cha.b lines don't fit even with every local renamed, and `#define` values aren't rescanned, so a macro can't shorten them.
missing-task — a way to break those lines without changing generated code: either (a) the host grammar accepts a line break after a binary operator (tokens and code identical; BCC/BCC2 work on tokens, so they are unaffected), or (b) split the statements (changes code of ls, cp, rm, cha, texted and the strings library).

## A2 — 2026-12-06 — requested by T2
test-conflict — src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt (used by src/tests/test_e2e_shared_modules.py :: test_ac1_texted_plain_includes_defines_to_object_file) pins the loader's progress dots of the E2EPROG probe, which includes pre.b; D1's PRE object-mode include adds 420 B of PRE code (BASM.PRG 25,662 → 26,082), so the probe loads with 20 dots instead of 19; nothing else in the session differs (the golden isn't stored masked). T2 asks to allow regenerating that golden's dot line (BC64_UPDATE_GOLDEN=1); also D1's estimate "≈ 100–300 B" is low (measured +420 B).

## A3 — 2026-12-06 — requested by T3
test-conflict — src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist pins the exact list of src/bcc64/*.h stems (basm basm2 basmi blink bofw pre rdr); T3 requires a new src/bcc64/bcc.h (§2.3, C12 header rules), so "bcc" must be inserted in that list.
test-conflict — src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list pins the exact bcc.bdd catalog; T3/§3.1 put `BCC.PRG build/asm/bcc.prg RX` on bcc.bddmanifest next to BLINK.PRG, so "BCC.PRG" must be inserted after "BLINK.PRG".

## A4 — 2026-12-07 — requested by T5 (owner decision: option 2)
wrong-fact — T5 DoD "also when an old one existed for at least one case" cannot be followed by more compiles in the same session: BDOS bdio_fdelete (src/bdos/bdio.b bdio_finternal DELETE) zeroes the entry without compacting, every catalog scan stops at the first length-0 entry, so after BCC deletes an unfinished NAME.TOK that is not the last catalog entry, later files are not found (repro: STR.B, STR.TOK(old), CHR.B → `bcc b:str` error, then `bcc b:chr` → `CHR.B:0: error: file not found`). Pre-existing BDOS bug, also in BASM/BLINK error paths.
owner-decision — the owner chose to split the BDOS bug into its own issue (#247) and not fix it in #106: T5 keeps the old-TOK case but runs it as the last compile of its session (or with the old TOK as the last catalog entry), names #247 in a comment, and asserts no NAME.TOK is left; no BDOS change in #106.

## A5 — 2026-12-07 — requested by T4 (owner decision: allow A5, remove the count test)
test-conflict — src/tests/test_areas.py::SlowTests::test_slow_holds_the_eight_retimed_modules pins len(areas.SLOW) == 11; D13 deliberately adds the 7 corpus modules to SLOW (18). Owner: remove the test that checks the number of tests (no count-pin tests, #205).
