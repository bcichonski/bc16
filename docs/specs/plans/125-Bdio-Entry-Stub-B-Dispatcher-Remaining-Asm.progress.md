# Progress — 125 bdio entry stub calling a B dispatcher, and the remaining asm

Plan revision: A0
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Compiler: modules call B functions as `F_name` in flat builds (C17) | — | Medium | Done | wave 1 PASS (guard PASS; unit, happy, --changed e2e green); sonnet, started 09:18 UTC, finished 09:20 UTC: F_name labels + DCE keep via module refs, 8 tests (bc_module_call_b_tests.py) |
| T2 | bcc64: move `basm_scan`, `basm_strip`, `basm2_look` into modules | — | Medium | Done | sonnet, started 09:18 UTC, overrun at 09:48 (active: e2e running), finished 09:55 UTC: modules basma/basm2a, sizes +0, buildasm +x, code_size.py copies bcc64 modules |
| T3 | bdos: bdio entry stub + B dispatcher, port/run/install/halt helpers, `putdecwnl` | T1, T2 | High | Done | wave 2 PASS (guard PASS; unit 38 s, happy 62 s, --changed 1188 s); opus, started 10:18 UTC, finished 10:37 UTC: stub+dispatcher, fddout/run/install/halt, BDOS.SYS 17966->18114 B, helloworld/texted +14 B (putdecwnl->putnl) |
| T4 | Guard test, docs and decisions | T1, T2, T3 | Medium | Done | wave 3 PASS (guard PASS; unit green); sonnet, started 11:02 UTC, finished 11:06 UTC: test_no_text_asm.py, C17 + D13, docs/CLAUDE updates |
