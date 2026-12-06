# Progress — 130 Compiler: --tok writes the .TOK token stream

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | .TOK writer, decoder and bc --tok | — | High | Done | opus, started 14:38, finished 14:42 UTC; partial bc_tok.py + bc.py read_directive/--tok, no tests yet; reset by A1; opus run 2 started 14:50 UTC, finished 14:53 UTC; test-guard PASS; compiler suite 466 OK (verify.sh UNSUPPORTED → suite run) |
| T2 | Corpus test: the AC's programs and libraries round-trip | T1 | Medium | Done | sonnet, started 14:55, finished 14:57 UTC; test-guard PASS; unit group ALL PASSED |
| T3 | Document the format | T1 | Low | Done | reset by A1; haiku, started 14:55, finished 14:59 UTC; test-guard PASS; unit group ALL PASSED |
