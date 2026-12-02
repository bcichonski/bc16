# Amendment requests — 105 BLINK: linker running on the BC64

## A1 — 2026-12-02 — requested by T1
test-conflict — add `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` to T1's Tests to modify (add `blink` to the expected header list) — the test asserts the bcc64 headers are exactly ["basm","basm2","basmi","bofw","pre","rdr"]; the plan's Decision 1/§2.4 require a new `src/bcc64/blink.h`, and the alternative (defines in blink.b) breaks `test_defines_live_only_in_headers` (C12 rule: #define only in headers)
wrong-fact — §2.4 output: bdio `bdio_fbin_internal` prints `.` every 8 sectors read or written (buffered too), so BLINK's console output carries progress dots before the report line; e2e tests must find the report line by pattern, not compare whole output — evidence: src/bdos/bdio.b bdio_fbin_internal (#89 load progress dots)

## A2 — 2026-12-02 — requested by owner (mid-run note)
contradiction — owner: "we can relax this requirement, we can error where there is old .PRG with the same name, we expect it to be removed first" — replace Decision 5 (BLINK's own copy of bdio's largest-gap rule, old NAME.PRG counted free) with: an existing NAME.PRG on the output drive is a pre-write error (`NAME.PRG exists`, the user deletes it first); disc full is then checked from the gap bdio_fcreate itself chose (BDIO_VAR_FCAT_FREETRACK/FREESECT .. BDIO_VAR_FCAT_GAPEND) right after creating NAME.PRG, and on a too-small gap BLINK deletes the new empty file, so no partial .PRG is left and no free-space rule is duplicated in BLINK — evidence: owner note on the side-agent heads-up about duplicating the #41 rule; src/bdos/bdio.b fcreate sets FREETRACK/FREESECT and GAPEND

## A3 — 2026-12-02 — requested by T3
test-conflict — add `src/tests/test_areas.py :: SlowTests.test_slow_holds_the_eight_retimed_modules` to T3's Tests to modify (expected SLOW count 8 → 9) — the plan (Decision 8d, T3 DoD) puts the BDOS.SYS link module `test_e2e_bcc64_blink_bdos` (~133 s alone, above the ≥120 s SLOW rule of e2e_areas.py) in SLOW; the test asserts `len(areas.SLOW) == 8`, so `run_tests.py --group unit` fails `9 != 8`
