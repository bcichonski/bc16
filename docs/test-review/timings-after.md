# Timings after (#319)

Module names are historical. See [the #301 changes](README.md#reading-the-historical-timings)
for the replacement coverage of experiment A.

Measured locally on the final tree of the story (the working tree of the story worktree on top of `5308883`, every
task T1 to T15 applied, not yet committed, so the header shows the base commit), `--jobs 1`, 12 CPUs, with the
story's own `run_tests.py`. The quick-tier run built the pipeline outputs first. The machine was shared with other
sessions: read each time next to its load columns (1-minute `/proc/loadavg` at the start and end of the unit). Same
method and format as [timings-before.md](timings-before.md); the before/after comparison per module is in the
[README](README.md#timing-after).

Wrapper log of the runs (UTC, full `/proc/loadavg` line):

```text
unit: start 2026-12-23T18:51:33Z load 0.47 3.35 7.42 1/410 405518
unit: end 2026-12-23T18:54:24Z load 1.13 2.40 6.37 1/402 407628
e2e quick: start 2026-12-23T18:54:29Z load 1.04 2.36 6.33 3/410 407654
e2e quick: end 2026-12-23T19:29:45Z load 1.00 1.00 1.52 1/406 409465
```

The map was reconciled around these runs (T16, README "Timing after"): `test_e2e_bcc64_bcc3_link_4` left `SLOW` before
the quick run (93 s alone, T10), so it ran whole here; `test_e2e_basm_frame` (130.1 s below) joined `SLOW` after it, so
the quick tier of the final map leaves it out.

## Summary

| Run | Run units | Total wall | Result | Load (1-min) per unit |
| :--- | :--- | ---: | :--- | :--- |
| (a) `--group unit --jobs 1` | 146 modules, one process each | 170.8 s | all PASS | 0.47 to 1.19 |
| (b) `--group e2e --tier quick --jobs 1` | build + 86 non-slow modules whole + 1 slow module's happy ids (`test_e2e_shared_modules`; the other 29 `SLOW` modules of that run have no happy id) | 2115.1 s (build 30.1 s) | all PASS, 245 tests | 1.00 to 1.09 |
| (b) with the final `SLOW` (derived: minus `test_e2e_basm_frame`, 130.1 s) | build + 85 non-slow modules whole + 1 slow module's happy ids | 1985.0 s | | |

The slow modules whole and the full suite are not measured locally (owner rule); their "after" is the first master CI
run after the merge (README).

## (a) Unit modules: `run_tests.py --group unit --jobs 1 --timings`

- time (UTC): 2026-12-23 18:51:33
- commit: 5308883ac536ba7215359caf06c273ba02ffbf50
- CPUs: 12
- jobs: 1
- command: run_tests.py --group unit --jobs 1 --timings /tmp/claude-1000/s/928454084874/scratchpad/after-unit.md
- total wall: 170.8 s

| Suite | Run unit | Kind | Seconds | Result | Load at start | Load at end |
|---|---|---|---|---|---|---|
| compiler | tests.bc_string_join_tests | whole | 18.9 | PASS | 1.15 | 1.19 |
| emulator | tests.test_bc8186_build | whole | 16.7 | PASS | 0.55 | 0.65 |
| emulator | tests.test_library_needs | whole | 8.0 | PASS | 0.84 | 0.86 |
| compiler | tests.bc_cpu8186_tests | whole | 7.8 | PASS | 0.98 | 1.06 |
| release | tests.test_code_size | whole | 7.6 | PASS | 1.17 | 1.15 |
| assembler | tests.bc81asmc_obj_tests | whole | 7.1 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_ir_corpus_tests | whole | 5.9 | PASS | 1.06 | 1.14 |
| compiler | tests.bc_condition_tests | whole | 5.6 | PASS | 0.97 | 0.98 |
| emulator | tests.test_bcos_rom | whole | 5.5 | PASS | 0.68 | 0.70 |
| emulator | tests.test_ftool_text | whole | 5.2 | PASS | 0.82 | 0.84 |
| compiler | tests.bc_obj_tests | whole | 5.0 | PASS | 1.19 | 1.18 |
| emulator | tests.test_areas | whole | 4.5 | PASS | 0.47 | 0.51 |
| release | tests.test_check_memory_map | whole | 3.9 | PASS | 1.19 | 1.17 |
| emulator | tests.test_bcc64_headers | whole | 3.5 | PASS | 0.65 | 0.68 |
| compiler | tests.bc_tok_corpus_tests | whole | 3.3 | PASS | 1.19 | 1.19 |
| emulator | tests.test_bdos_modules | whole | 3.3 | PASS | 0.81 | 0.81 |
| compiler | tests.bc_ir_expand_tests | whole | 3.2 | PASS | 1.14 | 1.12 |
| compiler | tests.bc_ir_ops_tests | whole | 3.1 | PASS | 1.12 | 1.12 |
| assembler | tests.bc81asmc_listing_tests | whole | 2.3 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_obj_include_tests | whole | 2.0 | PASS | 1.19 | 1.19 |
| compiler | tests.bc_part_include_tests | whole | 2.0 | PASS | 1.18 | 1.16 |
| emulator | tests.test_bc64_toolchain | whole | 1.9 | PASS | 0.51 | 0.55 |
| assembler | tests.bc81asmc_bcos_asserts_tests | whole | 1.9 | PASS | 0.86 | 0.87 |
| release | tests.test_make_release | whole | 1.8 | PASS | 1.15 | 1.15 |
| release | tests.test_verify_sh | whole | 1.7 | PASS | 1.15 | 1.13 |
| compiler | tests.bc_runtime_bcos_tests | whole | 1.6 | PASS | 1.16 | 1.16 |
| emulator | tests.test_bcos_rom_cpu | whole | 1.5 | PASS | 0.70 | 0.70 |
| assembler | tests.bc81asmc_contract_tests | whole | 1.5 | PASS | 0.87 | 0.87 |
| emulator | tests.test_blink | whole | 1.3 | PASS | 0.81 | 0.82 |
| assembler | tests.bc81asmc_part_tests | whole | 1.3 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_ir_tests | whole | 1.3 | PASS | 1.12 | 1.19 |
| assembler | tests.bc81asmc_bc8186_tests | whole | 1.2 | PASS | 0.86 | 0.86 |
| assembler | tests.bc81asmc_obj_cli_tests | whole | 1.2 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_precedence_tests | whole | 1.2 | PASS | 1.16 | 1.16 |
| emulator | tests.test_bdos_headers | whole | 1.1 | PASS | 0.70 | 0.81 |
| compiler | tests.bc_asm_extensions_tests | whole | 1.1 | PASS | 0.97 | 0.97 |
| emulator | bc64.tests.test_bc64_cli | whole | 1.1 | PASS | 0.47 | 0.47 |
| release | tests.test_make_web | whole | 1.1 | PASS | 1.15 | 1.15 |
| compiler | tests.bc_output_tests | whole | 0.8 | PASS | 1.18 | 1.18 |
| assembler | tests.bc81asmc_cli_tests | whole | 0.8 | PASS | 0.87 | 0.87 |
| compiler | tests.bc_string_limit_tests | whole | 0.8 | PASS | 1.19 | 1.19 |
| assembler | tests.bc81asmc_opcode_agreement_tests | whole | 0.8 | PASS | 0.97 | 0.97 |
| emulator | tests.test_run_tests_slots | whole | 0.8 | PASS | 0.86 | 0.86 |
| compiler | tests.bc_short_var_tests | whole | 0.8 | PASS | 1.15 | 1.15 |
| compiler | tests.bc_div_check_tests | whole | 0.7 | PASS | 1.06 | 1.06 |
| compiler | tests.bc_compare_helpers_flags_tests | whole | 0.7 | PASS | 0.97 | 0.97 |
| assembler | tests.bcos_upchar_tests | whole | 0.7 | PASS | 0.97 | 0.97 |
| emulator | tests.test_blink_rom | whole | 0.6 | PASS | 0.82 | 0.82 |
| ftool | tests.test_ftool | whole | 0.6 | PASS | 0.86 | 0.86 |
| compiler | tests.bc_tok_tests | whole | 0.6 | PASS | 1.19 | 1.19 |
| release | tests.test_web_site | whole | 0.5 | PASS | 1.13 | 1.13 |
| compiler | tests.bc_runtime_tests | whole | 0.5 | PASS | 1.16 | 1.15 |
| compiler | tests.bc_label_nop_tests | whole | 0.5 | PASS | 1.19 | 1.19 |
| assembler | tests.bc81asmc_cpu_guard_tests | whole | 0.5 | PASS | 0.87 | 0.87 |
| assembler | tests.bc81asmc_pre_cli_tests | whole | 0.4 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_header_tests | whole | 0.4 | PASS | 1.06 | 1.06 |
| compiler | tests.bc_assert_tests | whole | 0.3 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_rawasm_tests | whole | 0.3 | PASS | 1.16 | 1.16 |
| compiler | tests.bc_runtime_loader_tests | whole | 0.3 | PASS | 1.16 | 1.16 |
| emulator | tests.test_bcc3_probe_ops | whole | 0.3 | PASS | 0.65 | 0.65 |
| compiler | tests.bc_frame_tests | whole | 0.3 | PASS | 1.06 | 1.06 |
| emulator | tests.test_bcc64_modules | whole | 0.3 | PASS | 0.68 | 0.68 |
| assembler | tests.bc81asmc_assert_tests | whole | 0.3 | PASS | 0.86 | 0.86 |
| emulator | tests.test_bcc2_probe_ops | whole | 0.3 | PASS | 0.65 | 0.65 |
| emulator | tests.test_run_tests_changed | whole | 0.3 | PASS | 0.86 | 0.86 |
| assembler | tests.bc81asmc_define_operand_tests | whole | 0.3 | PASS | 0.87 | 0.87 |
| release | tests.test_make_source_discs | whole | 0.3 | PASS | 1.15 | 1.15 |
| assembler | tests.bc81asmc_emit_tests | whole | 0.3 | PASS | 0.87 | 0.87 |
| assembler | tests.bc81asmc_isa_forms_tests | whole | 0.2 | PASS | 0.87 | 0.97 |
| compiler | tests.bc_codegen_tests | whole | 0.2 | PASS | 0.97 | 0.97 |
| compiler | tests.bc_line_break_tests | whole | 0.2 | PASS | 1.19 | 1.19 |
| compiler | tests.bc_dce_tests | whole | 0.2 | PASS | 1.06 | 1.06 |
| emulator | bc64.tests.test_cpu_alu | whole | 0.2 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_machine_profiles | whole | 0.2 | PASS | 0.47 | 0.47 |
| assembler | tests.bc81asmc_compile_diag_tests | whole | 0.2 | PASS | 0.87 | 0.87 |
| compiler | tests.bc_module_tests | whole | 0.2 | PASS | 1.19 | 1.19 |
| compiler | tests.bc_module_call_b_tests | whole | 0.2 | PASS | 1.19 | 1.19 |
| assembler | tests.bc81asmc_mov_pp_tests | whole | 0.2 | PASS | 0.97 | 0.97 |
| emulator | bc64.tests.test_cpu_bc8186_registers | whole | 0.2 | PASS | 0.47 | 0.47 |
| compiler | tests.bc_define_tests | whole | 0.2 | PASS | 1.06 | 1.06 |
| emulator | tests.test_run_tests_timings | whole | 0.1 | PASS | 0.86 | 0.86 |
| emulator | tests.test_run_tests | whole | 0.1 | PASS | 0.86 | 0.86 |
| emulator | tests.test_bc818x_isa | whole | 0.1 | PASS | 0.65 | 0.65 |
| emulator | tests.test_run_tests_e2e_options | whole | 0.1 | PASS | 0.86 | 0.86 |
| emulator | bc64.tests.test_cpu_frame_stop | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_cpu_features | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_cpu_ret_frames | whole | 0.1 | PASS | 0.47 | 0.47 |
| release | tests.test_web_worker_glue | whole | 0.1 | PASS | 1.13 | 1.13 |
| emulator | tests.test_machine_profile_option | whole | 0.1 | PASS | 0.86 | 0.86 |
| emulator | tests.test_ftool_text_gap | whole | 0.1 | PASS | 0.84 | 0.84 |
| assembler | tests.bc81asmc_pair_target_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| emulator | tests.test_source_line_rules | whole | 0.1 | PASS | 0.86 | 0.86 |
| assembler | tests.bc81asmc_addr_directives_tests | whole | 0.1 | PASS | 0.86 | 0.86 |
| emulator | tests.test_harness_unit | whole | 0.1 | PASS | 0.84 | 0.84 |
| emulator | bc64.tests.test_cpu_fast_path | whole | 0.1 | PASS | 0.47 | 0.47 |
| assembler | tests.bc81asmc_object_directives_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| emulator | tests.test_ftool_mkdisc_text | whole | 0.1 | PASS | 0.82 | 0.82 |
| assembler | tests.bc81asmc_pre_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| assembler | tests.bc81asmc_leading_underscore_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| assembler | tests.bc81asmc_db_hilo_tests | whole | 0.1 | PASS | 0.87 | 0.87 |
| emulator | tests.test_isa_single_source | whole | 0.1 | PASS | 0.84 | 0.84 |
| emulator | bc64.tests.test_env | whole | 0.1 | PASS | 0.47 | 0.47 |
| compiler | tests.bc_return_tests | whole | 0.1 | PASS | 1.16 | 1.16 |
| emulator | bc64.tests.test_devices | whole | 0.1 | PASS | 0.47 | 0.47 |
| assembler | tests.bc81asmc_bdos_headers_tests | whole | 0.1 | PASS | 0.87 | 0.87 |
| emulator | tests.test_disc_manifest_sources | whole | 0.1 | PASS | 0.82 | 0.82 |
| release | tests.test_basm_passes | whole | 0.1 | PASS | 1.19 | 1.19 |
| emulator | bc64.tests.test_membus | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_bdos_corpus_textlines | whole | 0.1 | PASS | 0.70 | 0.70 |
| emulator | tests.test_run_script | whole | 0.1 | PASS | 0.86 | 0.86 |
| assembler | tests.bc81asmc_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| assembler | tests.bc81asmc_isa_tests | whole | 0.1 | PASS | 0.97 | 0.97 |
| emulator | bc64.tests.test_io | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_no_text_asm | whole | 0.1 | PASS | 0.86 | 0.86 |
| compiler | tests.bc_tests | whole | 0.1 | PASS | 1.19 | 1.19 |
| assembler | tests.bc81asmc_diag_tests | whole | 0.1 | PASS | 0.87 | 0.87 |
| emulator | bc64.tests.test_cpu_control | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_cpu_frame | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_cpu_bc8186_stop_gaps | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_basm_pass1_tables | whole | 0.1 | PASS | 0.51 | 0.51 |
| emulator | tests.test_disc_layout_reserved | whole | 0.1 | PASS | 0.82 | 0.82 |
| emulator | tests.test_isa_bc8186 | whole | 0.1 | PASS | 0.84 | 0.84 |
| emulator | bc64.tests.test_web | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_cpu | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_basm2_forms | whole | 0.1 | PASS | 0.51 | 0.51 |
| release | tests.test_baseline | whole | 0.1 | PASS | 1.19 | 1.19 |
| emulator | tests.test_basmi_forms | whole | 0.1 | PASS | 0.51 | 0.51 |
| emulator | tests.test_basmtab | whole | 0.1 | PASS | 0.51 | 0.51 |
| emulator | tests.test_bof | whole | 0.1 | PASS | 0.82 | 0.82 |
| emulator | tests.test_bdioh_codes | whole | 0.1 | PASS | 0.70 | 0.70 |
| emulator | bc64.tests.test_cpu_stack_bounds | whole | 0.1 | PASS | 0.47 | 0.47 |
| release | tests.test_experiment_a | whole | 0.1 | PASS | 1.15 | 1.15 |
| emulator | tests.test_bdioh_disc_full | whole | 0.1 | PASS | 0.70 | 0.70 |
| emulator | bc64.tests.test_bc64_machine | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_disc_text_files | whole | 0.1 | PASS | 0.82 | 0.82 |
| emulator | tests.test_basmi_records | whole | 0.1 | PASS | 0.51 | 0.51 |
| emulator | tests.test_bdioh_fatal_vars | whole | 0.1 | PASS | 0.70 | 0.70 |
| emulator | tests.test_bcc64_blink_map | whole | 0.1 | PASS | 0.65 | 0.65 |
| emulator | bc64.tests.test_cpu_isa | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | tests.test_isa_cpu_tags | whole | 0.1 | PASS | 0.84 | 0.84 |
| emulator | bc64.tests.test_cpu_membus_stop | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_dma_wrap | whole | 0.1 | PASS | 0.47 | 0.47 |
| release | tests.test_pages_workflow | whole | 0.1 | PASS | 1.15 | 1.15 |
| emulator | bc64.tests.test_registers | whole | 0.1 | PASS | 0.47 | 0.47 |
| emulator | bc64.tests.test_mem | whole | 0.0 | PASS | 0.47 | 0.47 |
| compiler | tests.bc_runtime_line_length_tests | whole | 0.0 | PASS | 1.16 | 1.16 |

| Suite | Total seconds | Result |
|---|---|---|
| emulator | 60.7 | PASS |
| ftool | 0.6 | PASS |
| assembler | 21.9 | PASS |
| compiler | 70.2 | PASS |
| release | 17.3 | PASS |

## (b) Quick-tier run units: `run_tests.py --group e2e --tier quick --jobs 1 --timings`

- time (UTC): 2026-12-23 18:54:29
- commit: 5308883ac536ba7215359caf06c273ba02ffbf50
- CPUs: 12
- jobs: 1
- command: run_tests.py --group e2e --tier quick --jobs 1 --timings /tmp/claude-1000/s/928454084874/scratchpad/after-quick.md
- total wall: 2115.1 s

| Suite | Run unit | Kind | Seconds | Result | Load at start | Load at end |
|---|---|---|---|---|---|---|
| e2e | tests.test_e2e_basm_frame | whole | 130.1 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc3_session | whole | 106.9 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_bcc64_blink_errors | whole | 101.6 | PASS | 1.02 | 1.00 |
| e2e | tests.test_e2e_basm_parse | whole | 101.4 | PASS | 1.00 | 1.01 |
| e2e | tests.test_e2e_basm_assert | whole | 100.1 | PASS | 1.01 | 1.03 |
| e2e | tests.test_e2e_bcc64_blink_link | whole | 83.6 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc3_link_4 | whole | 82.1 | PASS | 1.00 | 1.02 |
| e2e | tests.test_e2e_bcc64_bcc_errors | whole | 62.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc_join | whole | 61.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc3_probe | whole | 60.3 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc_parts | whole | 58.2 | PASS | 1.00 | 1.04 |
| e2e | tests.test_e2e_bcc64_bcc3_forms | whole | 47.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc2_hello | whole | 46.9 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_bdos_format_quick | whole | 45.9 | PASS | 1.04 | 1.02 |
| e2e | tests.test_e2e_basm_errors | whole | 39.2 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_basm_af_pairs | whole | 38.7 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_conditions | whole | 38.0 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc2_errors | whole | 37.8 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc_hello | whole | 36.5 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm2_errors | whole | 35.7 | PASS | 1.07 | 1.04 |
| e2e | tests.test_e2e_basm_obj_addr | whole | 34.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_blink | whole | 33.3 | PASS | 1.03 | 1.02 |
| e2e | tests.test_e2e_basm_obj_forms_all | whole | 32.1 | PASS | 1.00 | 1.00 |
| build | build | whole | 30.1 | PASS | 1.04 | 1.09 |
| e2e | tests.test_e2e_basm_lib_5 | whole | 30.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos_cmdtable | whole | 30.0 | PASS | 1.00 | 1.07 |
| e2e | tests.test_e2e_basm_parts | whole | 29.2 | PASS | 1.01 | 1.06 |
| e2e | tests.test_e2e_bc8186_frame | whole | 28.9 | PASS | 1.03 | 1.02 |
| e2e | tests.test_e2e_bdos | whole | 28.1 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_obj_fixkinds | whole | 27.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc2_probe | whole | 26.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos_format | whole | 24.7 | PASS | 1.07 | 1.04 |
| e2e | tests.test_e2e_basm_cli | whole | 24.4 | PASS | 1.03 | 1.02 |
| e2e | tests.test_e2e_basm2_order | whole | 22.8 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_bcc64_bcc2_smoke | whole | 22.7 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_texted_flows | whole | 22.6 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_obj_forms | whole | 20.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_user_errors | whole | 20.3 | PASS | 1.06 | 1.04 |
| e2e | tests.test_e2e_rm_alloc | whole | 19.6 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_alloc_gap | whole | 17.9 | PASS | 1.08 | 1.07 |
| e2e | tests.test_e2e_bcc64_bcc_smoke | whole | 17.2 | PASS | 1.04 | 1.03 |
| e2e | tests.test_e2e_basm2_forms_generated | whole | 16.8 | PASS | 1.04 | 1.02 |
| e2e | tests.test_e2e_bcc64_bcc3_smoke | whole | 16.5 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_workflow | whole | 14.1 | PASS | 1.04 | 1.03 |
| e2e | tests.test_e2e_basm_disc_headers | whole | 14.0 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_texted | whole | 13.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc3_errors | whole | 12.5 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_shared_modules | happy ids | 9.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_web | whole | 9.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc3_hello | whole | 9.6 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_ls_free | whole | 9.6 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_texted_disc_full | whole | 8.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_search_path | whole | 7.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_compile_cycles | whole | 6.7 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_bdos_args | whole | 6.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc_work | whole | 6.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_ftool_text | whole | 6.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_texted_commands | whole | 6.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_double_sided | whole | 5.6 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_calc | whole | 5.2 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_write_error | whole | 5.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_machine_profiles | whole | 4.7 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos_fatal | whole | 4.5 | PASS | 1.07 | 1.07 |
| e2e | tests.test_e2e_layout_shift | whole | 4.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdio_buffered | whole | 4.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_theodore | whole | 3.9 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_disc | whole | 3.8 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_bdio_fdelete | whole | 3.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_bc64_smoke | whole | 3.4 | PASS | 1.09 | 1.08 |
| e2e | tests.test_e2e_precedence | whole | 3.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdio_errors | whole | 3.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_harness | whole | 2.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_random | whole | 2.7 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_disc_tools | whole | 2.5 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_div_zero | whole | 2.4 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_bc_obj | whole | 2.3 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_stdmem | whole | 1.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc_disc | whole | 1.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_upchar_z | whole | 1.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_frame | whole | 1.7 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_blocks | whole | 1.6 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_utils_disc | whole | 1.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_toolchain | whole | 1.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_return | whole | 1.2 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_printf | whole | 1.0 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_blink | whole | 0.8 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_bcos | whole | 0.5 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_rom | whole | 0.3 | PASS | 1.00 | 1.00 |

| Suite | Total seconds | Result |
|---|---|---|
| e2e | 2085.0 | PASS |
