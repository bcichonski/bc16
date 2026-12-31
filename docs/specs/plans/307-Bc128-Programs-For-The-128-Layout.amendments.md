# Amendments — 307 BC128: programs for the 128 layout

## A1 — 2026-12-30 15:35 UTC — requested by T2

*   `scripts/tests/test_tests_workflow.py::Bc128WorkflowTests` requires the nightly `e2e-bc128` job that T2's Definition of Done says to remove, and it is not in T2's `Tests to modify`. Evidence: `test_only_nightly_and_manual_runs`, `test_independent_matrix_after_unit_for_every_selected_area`, `test_full_tier_on_bc128_without_golden_regeneration` and `test_clean_tree_and_debug_log_guards_always_run` read that job from `.github/workflows/tests.yml`. `test_default_runs_leave_machine_unspecified` in the same class does not depend on the job.
*   (requested by T1) `src/tests/test_e2e_shared_modules.py::SharedModulesTests.test_bofw_records_flush_rules_and_disc_full` asserts that native BOFW writes `b"\xb0\x04\x01err..."`, a version 01 header. T1's Definition of Done and Decision 6 require every writer to emit 02. T5 lists the file only for `#code` and addresses.

## A2 — 2026-12-30 16:07 UTC — requested by T3

*   T3's Pointers name `src/bc64/testdata/e2e/*.b` and its goal needs them at `#code 0x4000`, but its `Tests to modify` does not list them, and they are protected test files. Evidence: the test guard reported `bdio_buffered_prog.b`, `random_prog.b`, `return_prog.b`, `shared_modules_ac1_prog.b`, `shared_modules_bofw_prog.b`, `shared_modules_pre_prog.b`, `shared_modules_preobj_prog.b`, `shared_modules_rdr_prog.b`, `stdmem_prog.b` and `toolchain_prog.b`. T3 changed only `#code`, `#heap` and the fixed buffer addresses in them, each lowered by 0x2000. Both linkers now refuse `#code 0x6000`. The files were restored.

## A3 — 2026-12-30 18:00 UTC — requested by T4 (owner decision)

*   Owner, PR #361 comment 2026-12-30 17:59 UTC: "can it be 0xfb ?" - the error code of "not a bc128 program" is to be 0xfb instead of 0xf5
*   src/tests/test_bdioh_disc_full.py::test_header_comment_lists_disc_full_and_free_range requires the bdioh.h comment line "0xf5..0xfe free"; the T4 code changed it to 0xf6..0xfe. Evidence: the header already lists 0xfd as taken inside that range ("Of these, 0xfd is taken"), so with 0xfb the same form needs no change to this test

## A4 — 2026-12-30 18:03 UTC — requested by the merge of origin/master e425a3d

*   (merge) src/tests/test_e2e_basm_prea.py::BasmPreaTests.test_bdiosect_is_identical_to_bc81asmc_obj, new on master with #356, reads src/bdos/bc128/bdiosect.basm and layout.h, which T3 deleted (their content is in src/bdos/bdioa.basm and bdioh.h)
*   (merge) src/tests/test_bdio_frame_args.py::BdioRunTests, new on master with #356, tests two variants of F_bdio_run. test_the_bdiosect_variant_... reads the deleted bdiosect.basm (FileNotFoundError). test_the_legacy_variant_... runs bdioa's F_bdio_run, which since T3 calls com_run (AssertionError 0 != 36861). The one remaining F_bdio_run in bdioa.basm has the behaviour of the former bdiosect variant. The module docstring names bdiosect too
*   (merge) src/tests/e2e_areas.py, entry test_e2e_basm_prea, lists src/bdos/bc128/bdiosect.basm and layout.h as builds; test_areas.py::DeclarationTests.test_every_declared_program_disc_build_and_pin_exists fails on them
*   (merge) docs changed on master by #356 and #354 (docs/01, 05, 06, 07, analysis/01 and 03, design-decisions, CLAUDE.md files, bdos.md) may describe the bdiosect/legacy variants or take decision numbers the plan reserved; T7 must be checked against them

## A5 — 2026-12-31 10:02 UTC — requested by the Step 3b test run

*   T5 lists `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt` as "18 dots instead of 17". After the merge of #356 the test program is 142 sectors (was 143), so the run prints 17 dots, as on master. The golden was restored to the file on master. Evidence: `test_e2e_shared_modules` failed with 18 dots three times out of three and passes with the restored file.
