# Amendment requests — 216 Logically double-sided discs

## A1 — 2026-12-05 — requested by T1 (and the wave-1 test guard)
- test-conflict — add `src/tests/test_ftool.py :: MkdiscErrorTests.test_explicit_start_outside_geometry` to T1 Tests to modify (its `64/0` subTest must become `128/0`; `12/16` stays) — evidence: with 128 tracks `at=64/0` is the first sector of the second side, so mkdisc no longer reports "outside the disc"; the leftover out.bdd then also fails the `12/16` subTest.
- test-conflict — add `src/tests/test_ftool_mkdisc_text.py :: FreeSectorsTest.test_gap_from_at_is_free` to T1 Tests to modify — evidence: it pins `free_sectors(entries) == 830` (= 1024 − 194); with 2,048 disc sectors it is 1,854 (`1854 != 830`); the line above uses `DISC_SECTORS - 194` and adapts.
- contradiction — T1's Definition of Done requires `src/tests/e2e_harness.py` `TRACKS` derived from `FloppyDriveV1.TRACKS`, but the file is not in T1's Tests to modify, so test-guard reverted the change (`TRACKS = 64` → `bc64_io.FloppyDriveV1.TRACKS`, 1 line) — evidence: test-guard VIOLATION on wave 1.
