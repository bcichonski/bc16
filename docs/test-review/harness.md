# Review: e2e harness (T13)

| Item | Decision | Reason |
| :--- | :--- | :--- |
| `run_session` wall ceiling | `wall_ceiling(max_instructions, timeout)` = max(the call's `timeout`, budget / `FLOOR_RATE`) | The instruction budget is the only test limit; a wall stop means a hung host process, not a loaded machine. The error names the wall limit and the budget. |
| Emulator speed | measured 1,562,500 guest instructions in about 3.6 s (a `calc_ops` session, boot included): about 430,000 instructions per second | One timed session of a known length, `python3 bc64.py` headless, 12-core machine, 2026-12-23. |
| `FLOOR_RATE` | 40,000 instructions per second (one tenth of the measured speed) | The default budget (200,000,000) gets 5,000 s; the old default of 600 s stays the minimum. |
| `slow`, `SLOW_ENV` (`BC64_E2E_SLOW`), `SlowDecoratorTests` | deleted (D-10) | Dead since the `SLOW` tier: no scenario used it. Docs mentions (`docs/01-emulator.md`, `src/bc64/CLAUDE.md`) are removed by T17. |
| `GoldenTests`, `DiscMasksTests` | moved to `src/tests/test_harness_unit.py` (unit group), assertions unchanged (D-11) | Pure Python on temp files; no build output. |
| `CatalogTests`, `ManifestHelperTests`, `SessionRunnerTests` | stay in `test_e2e_harness.py` | They read `os.bdd` or the built manifest sources, or boot the emulator. |
| `HAPPY` | the three entries `test_e2e_harness.GoldenTests`, `.DiscMasksTests`, `.SlowDecoratorTests` removed | Their classes moved or were deleted; the unit module is not an e2e module, so it has no `HAPPY` id. |
| New unit tests | `WallCeilingTests` (ceiling never below the call value, scales with the budget, wall-stop message) | Pin the D-9 rule. |
