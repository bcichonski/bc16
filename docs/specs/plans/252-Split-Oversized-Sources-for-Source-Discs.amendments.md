# Amendment requests — 252 Split the Oversized Sources so Every Source Fits One Disc File

## A1 — 2026-12-09 — requested by T2
test-conflict — T2's DoD/§2.4/C31 say that on the BC64, when neither X.H nor X.B exists for an object-mode `#include X.b`, the not-found error names X.B; either add src/tests/test_e2e_shared_modules.py (PRE object-mode test, fixture OERR.TXT `#include nohdr.b`) and src/bc64/testdata/e2e/shared_modules_preobj_run.golden.txt to T2's Tests to modify (expected line NOHDR.H → NOHDR.B), or decide that the error keeps naming X.H — evidence: that test and golden expect `OERR.TXT:2: error: file not found: NOHDR.H` with pre_objmode on.
wrong-fact — D-3's rationale says "BASM on the BC64 already pastes any include"; it does not: `basm_header` (src/bcc64/basm.b) allows only blank, `//` and byte/word prototype lines in an included file, else `unexpected line in a header` (docs/06-bcc64.md "Pass 1") — correct the rationale; BASM parity for `#include X.basm` is an open owner choice asked in the session (BASM parity / host-only / .o modules for bcos), not decided by this amendment.

## A2 — 2026-12-09 — requested by T4
test-conflict — add src/bc/tests/bc_tok_corpus_tests.py :: TokCorpusTests.test_sources_round_trip (with its helper `respell`) to T4's Tests to modify — evidence: after the split `bc --tok bdio.b` carries FILE `BDIOP1.B`/`BDIOP2.B` (C31: a part keeps its own FILE marker); the test asserts every non-main FILE ends in `.H` (line ~114) and `respell` marks only the main file's lines as main origins (line ~35), both wrong by C31 for part files.

## A3 — 2026-12-09 — requested by the owner (mid-run: "can the split be logical not p1 p2?")
wrong-fact — D-4 names parts `<stem>p<N>`; the owner wants logical names and logical cuts: each part named for its content (bdiocat.b, bdiofile.b, blinklay.b, bcc2expr.b, bcc2stmt.b, bcc3code.b, basm2stm.b; bcos parts likewise), cut at the nearest logical boundary in the existing function order (order kept so outputs stay byte-identical).

## A4 — 2026-12-09 — requested by T4 (third block in a row; the owner lifted the 2-amendment limit for this run: "lift")
test-conflict — add src/tests/test_library_needs.py :: LibraryNeedsTests (setUpClass) to T4's Tests to modify, only so it also copies each library's part files into its temp folder — evidence: setUpClass copies only <lib>.b/.h for BDOS_LIBS/BCC64_LIBS; `bc --obj bdio.b` then fails "#include bdiop1.b: neither bdiop1.h nor bdiop1.b found".

## A5 — 2026-12-09 — requested by the owner (session: "yes, parity recommended, omodules for bcos - confirmed")
missing-task — BASM parity: BASM on the BC64 pastes `#include X.BAS` lines as assembler lines like the host's A17 (headers keep the header rule); prove with an e2e probe.
wrong-fact — T5 splits bcos.basm into `#include`d parts; the owner chose `.o` modules for bcos: bcos.basm (absolute `.org 0x0000` main: vectors, os_metacall, os_metatab, os_vartab, contract asserts) + relocatable modules assembled with `bc81asmc --obj`, linked into the ROM; the ROM stays byte-identical.
missing-task — blink.py has no ROM link: it always starts with RUNTIME, lays out from `#code`, drops unreferenced sections, and rejects a SECTABS section with bytes (blink.py docstring); the ROM needs a link mode with no runtime, the image starting at the absolute main object's org, every section kept in module order.

## A6 — 2026-12-09 — requested by T5
test-conflict — src/bc81asmc/tests/bc81asmc_part_tests.py::TestPartFiles::test_real_bcos_split_in_three_files_equals_rom (T3, new in this story, not in T5's Tests to modify) reads the real bcos.basm as one text, assembles it flat (bc81asmc.assemble_text) and checks a three-way #include split gives the same bytes/map and that expand_source returns the original text; under D-12 bcos.basm alone is the absolute main object whose os_metatab/os_vartab name labels moved to bcos<word>.basm modules (.extern/#link), and a flat assembly of it fails with `undefined label ':print_newline'` — no D-12 split keeps it green. Agent proposes: add it to T5's Tests to modify, changed only in how it gets the bcOS text (the shared helper's joined text: main + modules in #link order, which assembles flat to the same bytes since .global/.extern/#link are no-ops flat); assertions unchanged.
wrong-fact — D-12/T5 do not say what happens to the whole-ROM listing bcos.lst: `bc81asmc --obj` cannot be combined with `--lst`, so the ROM build through modules produces no bcos.lst. Agent asks whether dropping it is acceptable or a listing of the joined flat text is still wanted.

## A7 — 2026-12-09 — requested by T5
test-conflict — src/bc/tests/bc_div_check_tests.py :: CheckedDivisionRunTests (setUpClass) reads bcos.basm alone and flat-assembles it (`assemble_image`); under D-12 the main file names labels in modules → `undefined label ':os_init'`. Same one-line change as the listed bc_compare_helpers_flags_tests: `assemble_image(bcos_rom.joined_text())`; assertions unchanged.
test-conflict — src/bc81asmc/tests/bc81asmc_listing_tests.py :: TestCli.test_bcos_btap_identical_with_flags copies bcos.basm alone into a temp dir and runs bc81asmc on it; fails the same way. Plan lists only TestRealImages from this file. Fix: write `bcos_rom.joined_text()` into the temp bcos.basm instead of read(BCOS); assertions unchanged.

## A8 — 2026-12-09 — requested by /grind (merge of origin/master d53c287)
missing-task — master gained #232 (PR #280, f3e2f94): bcOS `upchar` bound `sub 0x7a` → `sub 0x7b` plus its header comment, in the old single bcos.basm; on this branch `upchar` lives in src/bc81asmc/bcOS/bcoslib.basm (still `sub 0x7a`). The merge kept the branch's split bcos.basm; the fix must be ported to bcoslib.basm. AC "bcos_v1_2_0.b81 byte-identical" now means identical to the new master's ROM (with the #232 byte).
test-conflict — master's new src/bc81asmc/tests/bcos_upchar_tests.py reads bcos.basm alone and flat-assembles it with a `cal :upchar` driver appended; under D-12 bcos.basm alone has undefined module labels. Same cause as A6/A7: change only the ROM text source to the helper's joined text (bcos_rom.joined_text()), assertions unchanged.
