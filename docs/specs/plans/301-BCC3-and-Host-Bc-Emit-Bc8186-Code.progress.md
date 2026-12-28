# Progress — 301 BCC3 and host bc emit bc8186 code

Plan revision: A3
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Default target and profile: emulator bc64+, assembler bc8186, goldens follow the default | — | Medium | Done | codex first; started 09:25 finished 09:32 UTC; own modules + web e2e passed, 123 build hashes matched; test-guard PASS; work left in tree ; reset by A1; codex first (re-dispatch after A1); started 2026-12-28 07:08 UTC; timer: b9tk35g3u; codex asked a question instead of a status → failure retry 07:10 UTC, timer: btqs872ck ; codex retry Done 07:11 UTC; test-guard PASS; verify build PASS |
| T2 | The runtime and the bdos modules keep xsxi; retire the experiment-A build | T1 | High | Done | opus first; started 2026-12-28 07:12 finished 07:36 UTC; timer: b991fa762 (stopped); test-guard PASS; verify build PASS; docs naming deleted files left to T7 |
| T3 | Host bc: bc8186-only CLI and expand, frame templates, entry stubs | T2 | High | Done | opus first; started 07:37 finished 07:45 UTC; timer stopped; implementation complete in tree, 591/593 compiler unit + own e2e pass; test-guard PASS (base 6c80f77) ; reset by A3; opus re-dispatch started 07:52 UTC; timer: bvp24wozz (stopped); Done 07:55 UTC; test-guard PASS; verify build PASS |
| T4 | BCC3: the bc8186 template set, byte-identical to bc --obj | T3 | High | Done | opus first; started 07:57 UTC; owns the build this wave; timer: br2384s34 (stopped); Done 08:01 UTC; wave test-guard PASS; verify build PASS |
| T5 | AC 2 execution tests on the normal build (test_e2e_bc8186_exec) | T3 | Medium | Done | codex first; started 07:57 finished 07:59 UTC; --no-build; job: bm7lgj5b1; timer: bdy7ncq3a (stopped); 3 e2e + 79 unit pass (self-check); wave test-guard PASS; verify build PASS |
| T6 | Profile identity re-scope, goldens and smoke transcript | T4, T5 | Medium | Done | codex first; started 08:04 UTC; job: b4mewh0rr; timer: b3wq3vyqa (stopped); Done 08:07 UTC; goldens regenerated (load-dot line only): shared_modules_ac1 20→18, bofw 9→8, pre/preobj 14→13; rdr + bdio_buffered + smoke transcript unchanged; test-guard PASS; verify build PASS |
| T7 | Measurements (sizes, guest instructions, BLINK fill) and docs/decisions | T6 | Medium | Done | codex first; started 08:09 UTC; job: byciy3hmw; timer: bscy2egm2 (stopped); Done 08:16 UTC; test-guard PASS; verify build PASS; note: also edited historical CHANGELOG #215 entry and docs/test-review records (deleted-file names) |
