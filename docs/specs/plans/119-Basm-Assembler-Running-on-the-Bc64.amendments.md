# Amendment requests — 119 BASM

## A1 — 2026-11-30 — requested by T1
test-conflict — allow T1 to change `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — it asserts the bcc64 headers are exactly ["bofw","pre","rdr"]; any new BASM header breaks it.
test-conflict — the shared .BAI format header has no .b — `test_each_module_starts_by_including_its_header` requires every bcc64 X.h to have an X.b starting with `#include X.h`.
wrong-fact — D7 says `code_size.py --check` proves runtime.basm comment rewrap leaves program text unchanged — bc pastes runtime comments into every program's .basm, so --check reports "code changed" (sha only, sizes equal) for every program; RUNTIME.O verified byte-identical.
missing-task — `scripts/code_size.py` SOURCE_DIRS/MODULES do not cover programs in src/bcc64; the two program rows need a code_size.py change.

## A2 — 2026-11-30 — requested by T1
test-conflict — allow T1 to change `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_no_function_name_clashes_with_a_bdos_library` to ignore `main` — every bdos program defines `byte main()`, and basm.b/basm2.b must define `main` (bc's entry point), so any bcc64 program fails it.
