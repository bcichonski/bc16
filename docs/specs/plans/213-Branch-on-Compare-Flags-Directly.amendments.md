# Amendments — #213

## A1 — 2026-12-04 — requested by T1

- test-conflict — src/bc64/testdata/e2e/bdio_buffered_run.golden.txt (src/tests/test_e2e_bdio_buffered.py::BdioBufferedTests::test_buffered_write_read_round_trip) — the program shrinks by design (AC 4) and its unmasked size-derived progress-dot line changes `...` → `..`; the only diff. Same class as the shared_modules goldens already in T1's Tests to modify (#214 A2 precedent).
