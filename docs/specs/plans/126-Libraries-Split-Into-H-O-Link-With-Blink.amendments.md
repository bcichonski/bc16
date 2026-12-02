# Amendment requests — 126

## A1 — 2026-12-01 — requested by T3
test-conflict — allow `src/bc81asmc/tests/bc81asmc_bdos_headers_tests.py::TestBdosHeaders.test_every_header_is_accepted_without_diagnostics` to copy every `src/bdos/*.h` into its temp folder — evidence: D4 makes `bdosh.h` start with `#include bdioh.h` / `#include stdio.h`; the test copies only the header under test, so the bc81asmc pre-pass reports "cannot read include file 'stdio.h'" for `bdosh.h`.
contradiction — D5's new `src/bdos/bdio.h` vs `src/tests/test_bdos_headers.py::test_header_area_rule_matches_b_rule` (every `src/bdos/X.h` must map to the same areas as `X.b` and to ALL) — evidence: `bdio.b` maps to (bdos, compiler, bcc64), so `bdio.h` cannot satisfy both assertions; the plan doesn't say how `bdio.h` is classified.

## A2 — 2026-12-01 — requested by T3
wrong-fact — D4 says "BASM does not read `bdosh.h`" — evidence: `src/bdos/bdosha.basm` line 9 `#include bdosh.h`; `src/tests/test_e2e_basm_lib_5.py::test_library_modules_are_identical_to_bc81asmc_obj` copies only `bdosh.h` to the work disc and fails with `BDOSH.H:1: error: file not found: BDIOH.H` once `bdosh.h` includes `bdioh.h`/`stdio.h`; adding the headers to that test risks the PRE define-table limit (bdioh.h alone uses 3,545 B).
