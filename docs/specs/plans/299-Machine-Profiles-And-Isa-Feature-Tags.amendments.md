# Amendments — 299

## A1 — 2026-12-21 — requested by T5

- test-conflict — src/tests/test_e2e_harness.py::GoldenTests.test_update_mode_writes_golden_silently_on_stdout fails when the e2e set runs with --machine bc64+ (BC64_E2E_MACHINE=bc64+): it sets BC64_UPDATE_GOLDEN=1 and calls h.check_golden expecting a write, but does not clear BC64_E2E_MACHINE, so it hits the golden refusal that §2.4/T5 require (AssertionError: refusing to write a golden on machine bc64+). It is not in T5 Tests to modify. Evidence: T5 agent run of `run_tests.py --group e2e --tier happy --no-build --machine bc64+`: 66 tests, this one the only failure; on bc64 it passes. Agent options: pin the profile in that test (mock.patch.dict(os.environ, {BC64_E2E_MACHINE: bc64})), or move the refusal out of check_golden.
