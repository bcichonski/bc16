# Progress — 60 FDD: a host write error returns status 0xe3

Plan revision: A3
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | FDD write failures set `0xe3` instead of raising | — | Medium | Done | sonnet, started 09:13Z, finished 09:14Z; code change in bc64_io.py left in tree, tests untouched; reset by A1; sonnet, started 09:14Z, finished 09:18Z; test-guard PASS; wave verified PASS (unit) |
| T2 | Document the FDD write failure status (emulator docs, README, design decision E17) | T1 | Low | Done | haiku, started 09:19Z, finished 09:21Z; test-guard PASS; unit PASS |
| T3 | bdos: a failed data-sector write stops the write and fclose returns `BDIO_FILE_WRITEERR` (`0xf4`) | T1 | Medium | Done | added by A2; sonnet, started 09:21Z, Blocked (SPEC: test-conflict test_bdioh_codes + test_bdioh_disc_full) 09:30Z; reset by A3 (partial code kept); sonnet, started 09:30Z, finished 09:39Z; test-guard PASS; build + unit + quick e2e PASS |
