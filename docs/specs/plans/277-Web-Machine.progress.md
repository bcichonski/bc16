# Progress — 277 Web Machine

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `bc64_web.py` core: `NeedInput`, `WebEnvironment`, `WebMachine.step` with rewind and guard, `type_keys` (+ unit tests) | — | Medium | Done | sonnet, started 09:26Z, finished 09:30Z; test-guard PASS; unit PASS; rework r1: 5 Codex findings; rework sonnet started 10:16Z, finished 10:23Z, test-guard+unit PASS; rework r2: 1 Codex findings; r2 sonnet started 10:51Z, finished 10:53Z, base-ref guard PASS |
| T2 | `at_prompt()`, `insert_disc`/`insert_tape`, map reader, export `readstr_loop` (+ unit tests) | T1 | Medium | Done | sonnet, started 09:31Z, finished 09:46Z; test-guard PASS; unit PASS; e2e quick PASS (agent); rework r1: 1 Codex findings; rework sonnet started 10:23Z, finished 10:27Z, wave test-guard flagged test_web.py (story's own new file, rework required by finding) — base-ref check PASS; unit PASS; rework r2: 2 Codex findings; r2 sonnet started 10:53Z, finished 10:55Z, base-ref guard PASS |
| T3 | e2e module `test_e2e_web.py`: equivalence, hot swap, real prompts, rewind guard | T2 | Medium | Done | sonnet, started 09:48Z, finished 10:00Z; test-guard PASS; unit PASS; e2e quick + test_e2e_web (8.2 s) PASS (agent); note: rewind-guard register check compares at NeedInput vs after rewind, not before IN; rework r1: 5 Codex findings; rework sonnet started 10:27Z, finished 10:37Z, base-ref test-guard PASS; unit+e2e quick PASS (agent); test_e2e_web 7.96 s no ResourceWarning; rework r2: 5 Codex findings; r2 sonnet started 10:55Z, finished 11:11Z, base-ref guard PASS; e2e quick PASS (agent); module 22 s |
| T4 | Decision E19 and docs | T3 | Low | Done | haiku, started 10:01Z, finished 10:04Z; test-guard PASS; unit PASS (agent); E19; rework r1: 2 Codex findings; rework haiku started 10:37Z, finished 10:40Z, unit PASS (agent); rework r2: 2 Codex findings; r2 haiku started 11:11Z, finished 11:13Z, diff --check clean; unit PASS (agent) |
