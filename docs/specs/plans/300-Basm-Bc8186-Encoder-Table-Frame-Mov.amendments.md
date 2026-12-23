# Amendments — #300

## A1 — 2026-12-22 — requested by T8

T8 test-conflict — src/tests/test_basm_pass1_tables.py::test_mov_pp_label_and_constant_are_mov_entries_with_the_mv_index (a test T2 added, not in T8 Tests to modify) parses basm.b basm_find("nop mov … .org .db .mv …"), runs names.index(".mv") and asserts the hand table holds the `.mv`-index entries (mv + mv_index + "YL"/"YW"); removing `.mv` from the mnemonic list (AC 3: `.mv` is an error, final grep clean over src/bcc64/basm.b, basm.h) raises ValueError there, and keeping it in the list contradicts the final grep. The agent also notes test_basm2_forms.py parses the BASM2 layout literal, whose `.mv` entry is kept (two `.mv` hits, likely comments). Partial state: the bc81asmc half of T8 is already applied in the tree (dMV removed from the grammar, MV kept because protected bc81asmc_bc8186_tests.py:303 builds it; MOVPL now subclasses MV); BASM half not started.
