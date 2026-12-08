# Amendment requests — 108 BCC3

## A1 — 2026-12-08 — requested by owner (in session)
missing-task — the development discs carry the file tools of the system disc: `bcc.bdd` gets `CAT.PRG` (it already has LS, CP, RM and TEXTED); `basm.bdd` gets `LS.PRG`, `CP.PRG`, `RM.PRG` and `CAT.PRG` (no TEXTED) — owner: "bcc and basm discs except texted should have ls, cp, rm and cat tools like bdos"; `work.bdd` stays the system files only (by design, #129 D16)
test-conflict — `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` pins the `bcc.bdd` catalog; `CAT.PRG` is added to it by the owner's decision above

## A2 — 2026-12-08 — requested by owner (in session, from a side-agent note)
wrong-fact — §2.4 Errors lists "a string longer than one CODE unit (255 bytes with its 0x00)" as a BCC3 limit, but the oracle accepts it: `bof.BofWriter.code` splits a unit longer than 255 bytes (flush, 255-byte records each flushed, the rest kept open); BCC3 rejects the BCC2 probe's 272-byte string with `string too long`, so it breaks D1 (identity with `bc --obj`) — evidence: src/bof.py `BofWriter.code`, T2/T3 notes
missing-task — BCC3 splits a string line longer than 255 bytes as BofWriter does (in bcc3.b, BOFW unchanged); the probe gets back a string longer than 255 bytes

## A3 — 2026-12-08 — requested by owner (in session), replaces A2's D17
contradiction — owner: "no string limit 254 is reasonable but make it consistent across both compilers and sources": a B string literal is at most 254 bytes (255 with its 0x00, one BOF CODE unit) in the language, so A2's split of long strings in BCC3 is dropped
missing-task — the host compiler `bc` (every mode: flat, --obj, --tok, --ir) and BCC (pass 1) reject a longer literal with the same text `string longer than 254 bytes`; BCC3 keeps its check with that text; formats (.TOK STRW, .IR two-byte length, bof) are unchanged
missing-task — sources: `src/bcc64/basm.b` (basm_match table, 280 bytes) and `src/bcc64/basm2.b` (basm2_form table, 680 bytes) are split into literals of at most 254 bytes, behaviour and BASM/BASM2 output unchanged
test-conflict — `src/bc/tests/bc_tok_tests.py :: test_string_of_255_bytes_is_str` / `test_string_of_256_bytes_is_strw` lex a 255/256-byte literal from source (now an error; their stream/decode asserts stay); `src/tests/e2e_bcc2_probe.py` has a 272-byte literal (host --tok now rejects it); `src/tests/test_basm2_forms.py` (and any forms test) extracts the table as one literal

## A4 — 2026-12-08 — requested by T7
test-conflict — `src/tests/test_bcc2_probe_ops.py :: Bcc2ProbeOpsTests.test_probe_has_the_long_and_special_forms` asserts `any(len(p[0]) >= 256 for p in by_name["LDS"])`; under D17 the probe source cannot hold a literal of 256 bytes or more (host bc --ir rejects it) — evidence: T7 Blocked (SPEC) note

## A5 — 2026-12-08 — requested by T7
test-conflict — `src/bc/tests/bc_ir_expand_tests.py :: IrExpandTests.test_strings_short_long_and_in_dsdi` compiles a 300-byte literal with `bc --obj`/`--ir` and expects exit 0; D17 rejects it — evidence: T7 Blocked (SPEC) note, unit run
wrong-fact — D17/T7 ask BCC for its own check and an e2e error case, but BCC reads source lines of at most 80 characters (`RDR_MAXLINE`) and expanded lines of at most 120 (`PRE_MAXLINE`), so a literal over 254 bytes cannot reach BCC: the check is unreachable (+75 B) and untestable — evidence: T7 note, src/bcc64/rdr.h, pre.h

## A6 — 2026-12-08 — requested by T7; cap lifted by the owner
test-conflict — `src/tests/test_e2e_bcc64_blink.py :: BlinkHelloTests.test_blink_hello_equals_blink_py_and_runs` compiles a 300-byte literal that D17 rejects; owner (in session): "fix the tests and proceed" (lifts the /grind cap of 2 Blocked(SPEC) amendments for this run; TextEd lines are at most 80 characters anyway, and a separate issue makes the compiler .b sources TextEd-compatible)
