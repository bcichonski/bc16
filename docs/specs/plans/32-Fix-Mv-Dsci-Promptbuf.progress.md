# Progress — 32 bcOS: fix .mv dsci, :var_promptbuf

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Fix the four register loads, check the ROM diff, update docs | — | Low | Done | haiku, started 12:15Z, finished 12:21Z; test-guard PASS; unit PASS; quick e2e: 2 bcc64 BLINK tests killed by SIGTERM (exit -15, load avg ~11) — re-run alone: OK, ENV flake; wave PASS; ROM diff = 4 bytes; reset by A1; haiku, started 12:48Z, finished 12:48Z; docs/04-bcos.md Known quirks removed; test-guard PASS |
| T2 | e2e scenario: r, e, s, l with arguments | T1 | Medium | Done | sonnet, started 12:29Z, finished 12:34Z; test-guard PASS; agent: unit + e2e bcos area PASS; l left out (#62); wave verify = full suite run |
