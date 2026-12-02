# Amendment requests — 105 BLINK: linker running on the BC64

## A1 — 2026-12-02 — requested by T1
test-conflict — add `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` to T1's Tests to modify (add `blink` to the expected header list) — the test asserts the bcc64 headers are exactly ["basm","basm2","basmi","bofw","pre","rdr"]; the plan's Decision 1/§2.4 require a new `src/bcc64/blink.h`, and the alternative (defines in blink.b) breaks `test_defines_live_only_in_headers` (C12 rule: #define only in headers)
wrong-fact — §2.4 output: bdio `bdio_fbin_internal` prints `.` every 8 sectors read or written (buffered too), so BLINK's console output carries progress dots before the report line; e2e tests must find the report line by pattern, not compare whole output — evidence: src/bdos/bdio.b bdio_fbin_internal (#89 load progress dots)
