# Progress — 63 MemBus: one rule for addresses and values outside memory

Plan revision: A1
Wave snapshot: —

| Task | Title | Depends on | Complexity | Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | Bus rule and `MemoryAccessError` (+ unit tests, pinned tests changed) | — | Low | Done | haiku, started 2026-12-22T10:06Z, finished 10:14Z; test-guard PASS; unit ALL PASSED; rework r1: assert memory unchanged after write -1 — haiku, started 11:09Z, finished 11:19Z; test-guard PASS; unit ALL PASSED |
| T2 | CPU clean stop on a bus error (+ unit tests) | T1 | Medium | Done | sonnet, started 2026-12-22T10:17Z, finished 10:38Z; test-guard PASS; unit ALL PASSED; agent quick e2e 266 PASS; rework r1: assert actual PC after full-bus stops — sonnet, started 11:19Z, finished 11:24Z; test-guard PASS; unit ALL PASSED |
| T3 | Decision E20 and emulator docs | T1, T2 | Low | Done | haiku, started 2026-12-22T10:41Z, finished 10:48Z; test-guard PASS; unit ALL PASSED (agent run on final docs); rework r1: E20 links anchor; Decision 3 exception path + hex example — haiku, started 11:23Z, finished 11:34Z; test-guard PASS; unit ALL PASSED |
| T4 | Source audit and final overhead measurement (results for the PR) | T1, T2 | Low | Done | haiku, started 2026-12-22T10:41Z, finished 10:55Z; no tracked change; audit 0 hits; results in scratchpad t4-results.md; rework r1: benchmark idle-machine requirement, overlap claim, omitted sample — haiku, started 11:23Z, finished 11:27Z; no tracked change; ABAB series, median +3.8 % NOP run; reset by A1 — haiku, started 11:47Z, finished 11:48Z; A1 DoD met by series B; no tracked change |
