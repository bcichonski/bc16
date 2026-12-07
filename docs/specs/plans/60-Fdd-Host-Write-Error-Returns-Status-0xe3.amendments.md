# Amendment requests — 60 FDD: a host write error returns status 0xe3

## A1 — 2026-12-07 — requested by T1
test-conflict — add `src/bc64/tests/test_devices.py :: test_write_with_out_of_range_sector_reports_read_failure` to T1 Tests to modify (rename) — it asserts `STATE_READ_FAILURE` (0xe2) for a write with sector 0xff; Decision D2 makes an out-of-range write `0xe3`.
test-conflict — add `src/bc64/tests/test_devices.py :: test_command_valued_track_or_sector_is_data_and_out_of_range` to T1 Tests to modify — its subTest loop covers `CMD_WRITESECT` with an out-of-range track/sector and asserts `STATE_READ_FAILURE`; under D2 the write cases must assert `STATE_WRITE_FAILURE`, the read cases keep `0xe2` (found by the orchestrator while checking T1's block).

## A2 — 2026-12-07 — requested by owner (via side-agent note, "fix that")
missing-task — bdos must not let an FDD write failure pass unmapped or unreported: the FDD status `0xe3` shares its value with the bdio result `BDIO_FOPEN_ATTR_NOREAD` ("reading not allowed"), against G7 "one value per meaning" (#38). Orchestrator check: fclose/fcreate/delete/setattr already map a failed catalog write to their own codes (`0xef`/`0xec`/`0xf0`), and raw `bdio_writesect` results are printed with `%x`, not `bdio_printexecres`. But `bdio_fbin_internal` (fbinwrite and the buffered write path) ignores the `bdio_iosec(FDD_CMD_WRITE, …)` status, so a failed sector write counts as written, fclose reports success, and `cp`/`format` print nothing. Map that failure to a bdio code of its own and report it.

## A3 — 2026-12-07 — requested by T3
test-conflict — add `src/tests/test_bdioh_codes.py :: test_retired_and_free_values_are_not_used` to T3 Tests to modify — it asserts no bdio code lies in `0xf4..0xfe`; D8 assigns `BDIO_FILE_WRITEERR = 0xf4`, so the free range becomes `0xf5..0xfe` (the retired-`0xe5` check stays).
test-conflict — add `src/tests/test_bdioh_disc_full.py :: test_header_comment_lists_disc_full_and_free_range` to T3 Tests to modify — it requires the `bdioh.h` comment to say `0xf4..0xfe free`; T3's DoD changes that comment (0xf4 is write error, free starts at 0xf5).
test-conflict — add `src/tests/e2e_harness.py` (run_session: optional `launcher`, `extra_env`) to T3 Tests to modify — T3 Tests expected asks for a test-only seam in the harness to inject a host write failure; the change is additive and backward-compatible (defaults keep today's behaviour). Found by the orchestrator's wave check.
