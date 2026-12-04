# Amendment requests — #211

## A1 — 2026-12-04 — requested by T1
test-conflict — add `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt` to T1's Tests to modify (regenerated, not hand-edited) — `src/tests/test_e2e_shared_modules.py::SharedModulesTests::test_ac1_texted_plain_includes_defines_to_object_file` compares an unmasked session golden whose first line is the loader's progress dots (26, one per 8 sectors); with the smaller generated code the program loads in fewer sectors and prints 23 dots; the rest of the session matches.

## A2 — 2026-12-04 — requested by T1
test-conflict — add `src/bc64/testdata/e2e/shared_modules_{rdr,pre,bofw}_run.golden.txt` to T1's Tests to modify (regenerate) — the same `test_e2e_shared_modules` run with `BC64_UPDATE_GOLDEN=1` rewrote them with only the progress-dot line changed (rdr 8→7, pre 18→16, bofw 13→11 dots); they are the only other goldens in `src/bc64/testdata` with an unmasked dot line (grep `\.{5,}`), and the module is SLOW so the quick tier runs only ac1.
