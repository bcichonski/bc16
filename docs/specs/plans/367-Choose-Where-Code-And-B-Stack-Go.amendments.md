# Amendment requests: 367 Choose Where Code and the B Stack Go

## A1 — 2026-12-31 — requested by verifier

- SPEC test-conflict — src/tests/test_e2e_shared_modules.py::SharedModulesTests::test_ac1_texted_plain_includes_defines_to_object_file compares the whole session with src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt, whose first line has 17 progress dots; the run now prints 18. Every other line is equal. The test's program contains PRE and BOFW; with the T4 directives in PRE it grew from 18,137 to 18,231 bytes (142 to 143 sectors, measured by building it from d5c4432 and from the branch), and bdio prints a dot for every 8 sectors (docs/05-bdos.md:880, src/bdos/bdiofile.b:268). T4's Tests to modify says None.
