# Amendments — 307 BC128: programs for the 128 layout

## A1 — 2026-12-30 15:35 UTC — requested by T2

*   `scripts/tests/test_tests_workflow.py::Bc128WorkflowTests` requires the nightly `e2e-bc128` job that T2's Definition of Done says to remove, and it is not in T2's `Tests to modify`. Evidence: `test_only_nightly_and_manual_runs`, `test_independent_matrix_after_unit_for_every_selected_area`, `test_full_tier_on_bc128_without_golden_regeneration` and `test_clean_tree_and_debug_log_guards_always_run` read that job from `.github/workflows/tests.yml`. `test_default_runs_leave_machine_unspecified` in the same class does not depend on the job.
*   (requested by T1) `src/tests/test_e2e_shared_modules.py::SharedModulesTests.test_bofw_records_flush_rules_and_disc_full` asserts that native BOFW writes `b"\xb0\x04\x01err..."`, a version 01 header. T1's Definition of Done and Decision 6 require every writer to emit 02. T5 lists the file only for `#code` and addresses.

## A2 — 2026-12-30 16:07 UTC — requested by T3

*   T3's Pointers name `src/bc64/testdata/e2e/*.b` and its goal needs them at `#code 0x4000`, but its `Tests to modify` does not list them, and they are protected test files. Evidence: the test guard reported `bdio_buffered_prog.b`, `random_prog.b`, `return_prog.b`, `shared_modules_ac1_prog.b`, `shared_modules_bofw_prog.b`, `shared_modules_pre_prog.b`, `shared_modules_preobj_prog.b`, `shared_modules_rdr_prog.b`, `stdmem_prog.b` and `toolchain_prog.b`. T3 changed only `#code`, `#heap` and the fixed buffer addresses in them, each lowered by 0x2000. Both linkers now refuse `#code 0x6000`. The files were restored.
