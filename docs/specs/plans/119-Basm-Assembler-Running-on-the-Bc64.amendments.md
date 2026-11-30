# Amendment requests — 119 BASM

## A1 — 2026-11-30 — requested by T1
test-conflict — allow T1 to change `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — it asserts the bcc64 headers are exactly ["bofw","pre","rdr"]; any new BASM header breaks it.
test-conflict — the shared .BAI format header has no .b — `test_each_module_starts_by_including_its_header` requires every bcc64 X.h to have an X.b starting with `#include X.h`.
wrong-fact — D7 says `code_size.py --check` proves runtime.basm comment rewrap leaves program text unchanged — bc pastes runtime comments into every program's .basm, so --check reports "code changed" (sha only, sizes equal) for every program; RUNTIME.O verified byte-identical.
missing-task — `scripts/code_size.py` SOURCE_DIRS/MODULES do not cover programs in src/bcc64; the two program rows need a code_size.py change.

## A2 — 2026-11-30 — requested by T1
test-conflict — allow T1 to change `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_no_function_name_clashes_with_a_bdos_library` to ignore `main` — every bdos program defines `byte main()`, and basm.b/basm2.b must define `main` (bc's entry point), so any bcc64 program fails it.

## A3 — 2026-11-30 — requested by verifier (merge of origin/master: #121 PR #191, #122 PR #194)
wrong-fact — §1 Out of scope / §2.4 say `#code`/`#heap`/`#codelimit` have no .basm syntax and BASM rejects them — since #121 (A15) `bc81asmc --obj` writes them as `ad` (ADDR) records in source order together with the NEED records (src/bc81asmc/bc81asmc_obj.py `write_events`, tests src/bc81asmc/tests/bc81asmc_addr_directives_tests.py); BASM must write the same records for byte identity.
wrong-fact — identifiers: since #121 `bc81asmc_grammar.ident` is `(letter | underscore)` then letters/digits/underscores (tests bc81asmc_leading_underscore_tests.py); BASM must accept labels, references and names starting with `_`.
uncovered-AC — AC 1 "sample modules": the library assembly modules now exist (`src/bdos/{bdio,bdos,bdosh,fddtest,std,stdio,stdmem,strings}a.basm`, #122, doc 07 "library .basm modules (phase 3)"); add byte-identity e2e for them; each has 4 header comment lines over 80 characters (RDR limit), to be rewrapped like runtime.basm (comments only).
wrong-fact — decision id: #121 took C13 and #122 C14 on master; this story's decision is now C15 (renumbered at merge in design-decisions.md, 06-bcc64.md, src/bcc64/CLAUDE.md).
