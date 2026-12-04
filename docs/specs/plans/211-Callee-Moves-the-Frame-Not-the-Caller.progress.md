# Progress — 211 The callee moves the frame, not the caller

Plan revision: A2
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Compiler: callee-owned frames (prologue, epilogue, call sites, nested calls, return) | — | High | Done | opus, started 10:51, finished 11:05; guard PASS; build+unit green; quick e2e 1 fail (this golden); sizes bdos −2210, blink −3665, basm −3745, basm2 −3405, texted −1250; reset by A1; opus (A1), started 11:08, finished 11:15: ac1 golden regenerated, Blocked (SPEC: rdr/pre/bofw goldens also pin dots); unit + quick e2e green; reset by A2; sonnet (A2), started 11:17, finished 11:21: rdr/pre/bofw goldens regenerated (dots only); guard PASS vs base; unit + quick e2e + shared_modules whole green; verified PASS; local commit |
| T2 | Assembly modules and runtime audited for ABI v2; full rebuild green | T1 | Medium | Done | sonnet, started 11:23, finished 11:31; comments only (bdioa bdio_call, stdioa printf), no code change; build + unit + bcc64/bdos quick e2e green; guard PASS (wave snapshot vanished, checked vs base) |
| T3 | Docs: G16 v2, C2, 03-compiler, src/bc/CLAUDE.md, doc 07, 05-bdos | T1 | Medium | Done | sonnet, started 11:23, finished 11:26; docs: design-decisions G16 v2 + C2, 03-compiler, src/bc/CLAUDE.md, 07, 05-bdos; unit green |
| T4 | Size record and size report | T1, T2 | Low | Done | haiku, started 11:33, finished 11:37; 37 CSV rows; BDOS.SYS −11.6 %, BLINK −13.5 %, BASM −11.6 %, BASM2 −11.8 %, texted −9.7 %; total −10.6 %; unit green |
