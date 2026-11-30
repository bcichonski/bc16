# Progress — 121 Compiler --obj writes BOF objects

Plan revision: A3
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `ad` lines in bc81asmc | — | Low | Done | haiku, started 2026-11-30 12:06Z, finished 2026-11-30 12:14Z; test-guard PASS; verify unit+happy+changed PASS (1 pre-existing xfail) |
| T2 | `bc --obj` | T1, T5 | High | Done | finished 14:13Z; test-guard PASS; unit+happy+changed+code_size PASS (agent run); .def copy of runtime constants (os_metacall) instead of extern; re-dispatched opus 14:03Z (finish tests/checks); first run opus, started 2026-11-30 12:20Z, returned Blocked (SPEC: missing-dependency — bc81asmc rejects `__end`); code left in tree, tests/checks pending; reset by A2 |
| T3 | AC-1 e2e: linked helloworld and a two-module program | T2 | Medium | Done | A1 amended before start; finished 14:19Z; test-guard PASS; unit+changed+module PASS (agent run, ~3 s); sonnet, started 14:13Z |
| T4 | Docs | T2 | Low | Done | haiku, started 14:13Z, finished 14:16Z; diff reviewed (no out-of-scope edits); unit PASS (agent run) |
| T5 | Leading `_` in bc81asmc identifiers | — | Low | Done | added by A2; haiku, started 2026-11-30 14:01Z, finished 14:04Z; test-guard PASS; unit + code_size --check PASS (agent run) |
| T6 | Missing `#heap` is an error in object mode | T2 | Low | Done | added by A3 (owner, after PR); haiku, started 14:42Z, finished 14:47Z; test-guard PASS; unit+compiler area+code_size PASS (agent run) |
