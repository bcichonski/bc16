# Timings before (#319)

Module names are historical. See [the #301 changes](README.md#reading-the-historical-timings)
for the replacement coverage of experiment A.

Measured locally on the base commit `5308883` in a detached worktree with full history, T1's `run_tests.py`
copied over it, `--jobs 1`, 12 CPUs. The machine was shared with other sessions: read each time next to its
load columns (1-minute `/proc/loadavg` at the start and end of the unit). Method and sources: [README](README.md).

Wrapper log of the runs (UTC, full `/proc/loadavg` line):

```text
unit:      start 2026-12-23T15:14:49Z load 1.96 6.81 5.15 2/416 323350; end 2026-12-23T15:17:49Z load 3.15 5.01 4.72 2/419 328925
e2e quick: start 2026-12-23T15:18:00Z load 2.97 4.91 4.69 1/419 329024; end 2026-12-23T15:53:51Z load 1.00 1.02 1.40 1/401 332784
```

## Summary

| Run | Run units | Total wall | Result | Load (1-min) per unit |
| :--- | :--- | ---: | :--- | :--- |
| (a) `--group unit --jobs 1` | 142 modules, one process each | 179.0 s | 141 PASS, 1 FAIL (`tests.bc81asmc_isa_tests` fails alone, README "Flaky tests") | 1.96 to 3.48 |
| (b) `--group e2e --tier quick --jobs 1` | build + 85 non-slow modules whole + 1 slow module's happy ids (`test_e2e_shared_modules`; the other 30 `SLOW` modules have no happy id, so the quick tier drops them) | 2145.3 s (build 30.9 s) | all PASS, 270 tests | 1.00 to 2.97 |

The slow modules whole and the full suite are not measured locally (owner rule); their "before" is the CI nightly
per-area table in the README.

## (a) Unit modules: `run_tests.py --group unit --jobs 1 --timings`

- time (UTC): 2026-12-23 15:14:49
- commit: 5308883ac536ba7215359caf06c273ba02ffbf50
- CPUs: 12
- jobs: 1
- command: run_tests.py --group unit --jobs 1 --timings /tmp/claude-1000/s/928454084874/scratchpad/timings-unit.md
- total wall: 179.0 s

| Suite | Run unit | Kind | Seconds | Result | Load at start | Load at end |
|---|---|---|---|---|---|---|
| compiler | tests.bc_string_join_tests | whole | 20.6 | PASS | 2.44 | 2.39 |
| emulator | tests.test_bc8186_build | whole | 18.6 | PASS | 1.97 | 1.98 |
| compiler | tests.bc_cpu8186_tests | whole | 9.5 | PASS | 2.18 | 2.23 |
| emulator | tests.test_library_needs | whole | 9.0 | PASS | 2.39 | 2.33 |
| assembler | tests.bc81asmc_obj_tests | whole | 8.7 | PASS | 2.25 | 2.21 |
| release | tests.test_code_size | whole | 8.4 | PASS | 3.48 | 3.25 |
| compiler | tests.bc_ir_corpus_tests | whole | 6.7 | PASS | 2.23 | 2.28 |
| compiler | tests.bc_condition_tests | whole | 6.3 | PASS | 2.20 | 2.18 |
| emulator | tests.test_ftool_text | whole | 6.0 | PASS | 1.98 | 2.39 |
| emulator | tests.test_bcos_rom | whole | 5.9 | PASS | 1.98 | 1.98 |
| compiler | tests.bc_obj_tests | whole | 5.5 | PASS | 2.47 | 2.43 |
| compiler | tests.bc_tok_corpus_tests | whole | 5.1 | PASS | 2.39 | 3.00 |
| release | tests.test_check_memory_map | whole | 4.7 | PASS | 3.00 | 3.48 |
| compiler | tests.bc_ir_ops_tests | whole | 3.5 | PASS | 2.33 | 2.33 |
| compiler | tests.bc_ir_expand_tests | whole | 3.5 | PASS | 2.28 | 2.33 |
| emulator | tests.test_bdos_modules | whole | 3.5 | PASS | 1.98 | 1.98 |
| assembler | tests.bc81asmc_listing_tests | whole | 2.6 | PASS | 2.27 | 2.25 |
| compiler | tests.bc_part_include_tests | whole | 2.2 | PASS | 2.43 | 2.48 |
| compiler | tests.bc_obj_include_tests | whole | 2.2 | PASS | 2.47 | 2.47 |
| emulator | tests.test_bc64_toolchain | whole | 2.1 | PASS | 1.97 | 1.97 |
| assembler | tests.bc81asmc_bcos_asserts_tests | whole | 2.1 | PASS | 2.30 | 2.30 |
| release | tests.test_make_release | whole | 1.9 | PASS | 3.25 | 3.25 |
| compiler | tests.bc_runtime_bcos_tests | whole | 1.8 | PASS | 2.48 | 2.44 |
| emulator | tests.test_bcos_rom_cpu | whole | 1.7 | PASS | 1.98 | 1.98 |
| assembler | tests.bc81asmc_contract_tests | whole | 1.7 | PASS | 2.30 | 2.27 |
| assembler | tests.bc81asmc_part_tests | whole | 1.4 | PASS | 2.21 | 2.21 |
| emulator | tests.test_blink | whole | 1.4 | PASS | 1.98 | 1.98 |
| compiler | tests.bc_ir_tests | whole | 1.3 | PASS | 2.33 | 2.33 |
| assembler | tests.bc81asmc_bc8186_tests | whole | 1.3 | PASS | 2.33 | 2.30 |
| compiler | tests.bc_precedence_tests | whole | 1.2 | PASS | 2.48 | 2.48 |
| compiler | tests.bc_asm_extensions_tests | whole | 1.2 | PASS | 2.21 | 2.20 |
| assembler | tests.bc81asmc_obj_cli_tests | whole | 1.2 | PASS | 2.25 | 2.25 |
| emulator | bc64.tests.test_bc64_cli | whole | 1.1 | PASS | 1.96 | 1.96 |
| release | tests.test_make_web | whole | 1.0 | PASS | 3.25 | 3.15 |
| compiler | tests.bc_div_check_tests | whole | 1.0 | PASS | 2.23 | 2.23 |
| assembler | tests.bc81asmc_cli_tests | whole | 0.9 | PASS | 2.30 | 2.30 |
| compiler | tests.bc_output_tests | whole | 0.9 | PASS | 2.43 | 2.43 |
| compiler | tests.bc_short_var_tests | whole | 0.9 | PASS | 2.44 | 2.44 |
| compiler | tests.bc_string_limit_tests | whole | 0.8 | PASS | 2.39 | 2.39 |
| assembler | tests.bc81asmc_opcode_agreement_tests | whole | 0.8 | PASS | 2.21 | 2.21 |
| assembler | tests.bcos_upchar_tests | whole | 0.8 | PASS | 2.21 | 2.21 |
| compiler | tests.bc_compare_helpers_flags_tests | whole | 0.7 | PASS | 2.20 | 2.20 |
| ftool | tests.test_ftool | whole | 0.7 | PASS | 2.33 | 2.33 |
| emulator | tests.test_blink_rom | whole | 0.7 | PASS | 1.98 | 1.98 |
| compiler | tests.bc_tok_tests | whole | 0.7 | PASS | 3.00 | 3.00 |
| emulator | tests.test_areas | whole | 0.6 | PASS | 1.97 | 1.97 |
| compiler | tests.bc_runtime_tests | whole | 0.5 | PASS | 2.44 | 2.44 |
| release | tests.test_web_site | whole | 0.5 | PASS | 3.15 | 3.15 |
| compiler | tests.bc_label_nop_tests | whole | 0.5 | PASS | 2.33 | 2.47 |
| assembler | tests.bc81asmc_cpu_guard_tests | whole | 0.5 | PASS | 2.27 | 2.27 |
| assembler | tests.bc81asmc_pre_cli_tests | whole | 0.5 | PASS | 2.21 | 2.21 |
| compiler | tests.bc_dce_tests | whole | 0.4 | PASS | 2.23 | 2.23 |
| compiler | tests.bc_header_tests | whole | 0.4 | PASS | 2.23 | 2.23 |
| compiler | tests.bc_assert_tests | whole | 0.4 | PASS | 2.20 | 2.20 |
| compiler | tests.bc_define_tests | whole | 0.3 | PASS | 2.23 | 2.23 |
| compiler | tests.bc_runtime_loader_tests | whole | 0.3 | PASS | 2.44 | 2.44 |
| compiler | tests.bc_rawasm_tests | whole | 0.3 | PASS | 2.48 | 2.48 |
| compiler | tests.bc_frame_tests | whole | 0.3 | PASS | 2.23 | 2.23 |
| assembler | tests.bc81asmc_assert_tests | whole | 0.3 | PASS | 2.33 | 2.33 |
| emulator | tests.test_bcc2_probe_ops | whole | 0.3 | PASS | 1.98 | 1.98 |
| emulator | tests.test_bcc3_probe_ops | whole | 0.3 | PASS | 1.98 | 1.98 |
| assembler | tests.bc81asmc_define_operand_tests | whole | 0.3 | PASS | 2.27 | 2.27 |
| assembler | tests.bc81asmc_emit_tests | whole | 0.3 | PASS | 2.27 | 2.27 |
| emulator | tests.test_bcc64_modules | whole | 0.3 | PASS | 1.98 | 1.98 |
| assembler | tests.bc81asmc_isa_forms_tests | whole | 0.3 | PASS | 2.27 | 2.27 |
| compiler | tests.bc_codegen_tests | whole | 0.3 | PASS | 2.20 | 2.20 |
| emulator | bc64.tests.test_cpu_alu | whole | 0.2 | PASS | 1.96 | 1.96 |
| release | tests.test_make_source_discs | whole | 0.2 | PASS | 3.25 | 3.25 |
| compiler | tests.bc_line_break_tests | whole | 0.2 | PASS | 2.47 | 2.47 |
| assembler | tests.bc81asmc_compile_diag_tests | whole | 0.2 | PASS | 2.30 | 2.30 |
| emulator | bc64.tests.test_machine_profiles | whole | 0.2 | PASS | 1.97 | 1.97 |
| compiler | tests.bc_module_tests | whole | 0.2 | PASS | 2.47 | 2.47 |
| assembler | tests.bc81asmc_mov_pp_tests | whole | 0.2 | PASS | 2.25 | 2.25 |
| compiler | tests.bc_module_call_b_tests | whole | 0.2 | PASS | 2.47 | 2.47 |
| emulator | tests.test_run_tests_changed | whole | 0.2 | PASS | 2.33 | 2.33 |
| emulator | bc64.tests.test_devices | whole | 0.2 | PASS | 1.97 | 1.97 |
| emulator | bc64.tests.test_cpu_bc8186_registers | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_bc818x_isa | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | bc64.tests.test_cpu_frame_stop | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_run_tests | whole | 0.1 | PASS | 2.33 | 2.33 |
| emulator | bc64.tests.test_cpu_features | whole | 0.1 | PASS | 1.96 | 1.96 |
| assembler | tests.bc81asmc_pair_target_tests | whole | 0.1 | PASS | 2.21 | 2.21 |
| emulator | bc64.tests.test_cpu_ret_frames | whole | 0.1 | PASS | 1.96 | 1.97 |
| release | tests.test_web_worker_glue | whole | 0.1 | PASS | 3.15 | 3.15 |
| emulator | tests.test_run_tests_e2e_options | whole | 0.1 | PASS | 2.33 | 2.33 |
| assembler | tests.bc81asmc_object_directives_tests | whole | 0.1 | PASS | 2.21 | 2.21 |
| assembler | tests.bc81asmc_addr_directives_tests | whole | 0.1 | PASS | 2.33 | 2.33 |
| emulator | tests.test_ftool_mkdisc_text | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_machine_profile_option | whole | 0.1 | PASS | 2.33 | 2.33 |
| emulator | bc64.tests.test_membus | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | bc64.tests.test_env | whole | 0.1 | PASS | 1.97 | 1.97 |
| assembler | tests.bc81asmc_leading_underscore_tests | whole | 0.1 | PASS | 2.27 | 2.27 |
| emulator | tests.test_ftool_text_gap | whole | 0.1 | PASS | 2.39 | 2.39 |
| assembler | tests.bc81asmc_pre_tests | whole | 0.1 | PASS | 2.21 | 2.21 |
| assembler | tests.bc81asmc_db_hilo_tests | whole | 0.1 | PASS | 2.27 | 2.27 |
| release | tests.test_basm_passes | whole | 0.1 | PASS | 3.00 | 3.00 |
| emulator | bc64.tests.test_cpu_fast_path | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | bc64.tests.test_cpu_stack_bounds | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | bc64.tests.test_dma_wrap | whole | 0.1 | PASS | 1.97 | 1.97 |
| compiler | tests.bc_return_tests | whole | 0.1 | PASS | 2.48 | 2.48 |
| assembler | tests.bc81asmc_bdos_headers_tests | whole | 0.1 | PASS | 2.30 | 2.30 |
| emulator | bc64.tests.test_io | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | tests.test_isa_single_source | whole | 0.1 | PASS | 2.39 | 2.39 |
| assembler | tests.bc81asmc_tests | whole | 0.1 | PASS | 2.21 | 2.21 |
| emulator | bc64.tests.test_cpu_frame | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_source_line_rules | whole | 0.1 | PASS | 2.33 | 2.33 |
| assembler | tests.bc81asmc_diag_tests | whole | 0.1 | PASS | 2.27 | 2.27 |
| emulator | bc64.tests.test_web | whole | 0.1 | PASS | 1.97 | 1.97 |
| compiler | tests.bc_tests | whole | 0.1 | PASS | 2.39 | 2.39 |
| emulator | bc64.tests.test_cpu_control | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | bc64.tests.test_cpu_bc8186_stop_gaps | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_run_script | whole | 0.1 | PASS | 2.33 | 2.33 |
| emulator | tests.test_bcc64_headers | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_bdioh_codes | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_disc_manifest_sources | whole | 0.1 | PASS | 1.98 | 1.98 |
| release | tests.test_experiment_a | whole | 0.1 | PASS | 3.25 | 3.25 |
| release | tests.test_baseline | whole | 0.1 | PASS | 3.00 | 3.00 |
| emulator | tests.test_disc_layout_reserved | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_bdos_corpus_textlines | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_bof | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | bc64.tests.test_registers | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | tests.test_bdos_headers | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_basmi_records | whole | 0.1 | PASS | 1.97 | 1.97 |
| release | tests.test_pages_workflow | whole | 0.1 | PASS | 3.15 | 3.15 |
| emulator | bc64.tests.test_cpu_membus_stop | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | bc64.tests.test_mem | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | bc64.tests.test_cpu_isa | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_disc_text_files | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_basmtab | whole | 0.1 | PASS | 1.97 | 1.97 |
| assembler | tests.bc81asmc_isa_tests | whole | 0.1 | FAIL | 2.27 | 2.27 |
| emulator | tests.test_basm_pass1_tables | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | tests.test_no_text_asm | whole | 0.1 | PASS | 2.33 | 2.33 |
| emulator | tests.test_isa_bc8186 | whole | 0.1 | PASS | 2.39 | 2.39 |
| emulator | bc64.tests.test_bc64_machine | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_bdioh_disc_full | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_basm2_forms | whole | 0.1 | PASS | 1.97 | 1.97 |
| emulator | bc64.tests.test_cpu | whole | 0.1 | PASS | 1.96 | 1.96 |
| emulator | tests.test_basmi_forms | whole | 0.1 | PASS | 1.97 | 1.97 |
| compiler | tests.bc_runtime_line_length_tests | whole | 0.1 | PASS | 2.44 | 2.44 |
| emulator | tests.test_bcc64_blink_map | whole | 0.1 | PASS | 1.98 | 1.98 |
| emulator | tests.test_isa_cpu_tags | whole | 0.1 | PASS | 2.39 | 2.39 |
| emulator | tests.test_bdioh_fatal_vars | whole | 0.1 | PASS | 1.98 | 1.98 |

| Suite | Total seconds | Result |
|---|---|---|
| emulator | 56.0 | PASS |
| ftool | 0.7 | PASS |
| assembler | 24.9 | FAIL |
| compiler | 80.2 | PASS |
| release | 17.1 | PASS |

## (b) Quick-tier run units: `run_tests.py --group e2e --tier quick --jobs 1 --timings`

- time (UTC): 2026-12-23 15:18:00
- commit: 5308883ac536ba7215359caf06c273ba02ffbf50
- CPUs: 12
- jobs: 1
- command: run_tests.py --group e2e --tier quick --jobs 1 --timings /tmp/claude-1000/s/928454084874/scratchpad/timings-e2e.md
- total wall: 2145.3 s

| Suite | Run unit | Kind | Seconds | Result | Load at start | Load at end |
|---|---|---|---|---|---|---|
| e2e | tests.test_e2e_basm_frame | whole | 137.3 | PASS | 1.05 | 1.67 |
| e2e | tests.test_e2e_bcc64_bcc3_session | whole | 109.5 | PASS | 1.04 | 1.00 |
| e2e | tests.test_e2e_basm_parse | whole | 105.2 | PASS | 1.70 | 1.12 |
| e2e | tests.test_e2e_bcc64_blink_errors | whole | 104.5 | PASS | 1.00 | 1.05 |
| e2e | tests.test_e2e_basm_assert | whole | 104.0 | PASS | 1.25 | 1.11 |
| e2e | tests.test_e2e_bcc64_blink_link | whole | 85.0 | PASS | 1.05 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc_errors | whole | 64.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc_join | whole | 63.0 | PASS | 1.04 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc3_probe | whole | 60.6 | PASS | 1.00 | 1.04 |
| e2e | tests.test_e2e_bcc64_bcc_parts | whole | 58.3 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc2_hello | whole | 57.1 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_bcc64_bcc_hello | whole | 54.9 | PASS | 1.00 | 1.04 |
| e2e | tests.test_e2e_bcc64_bcc3_forms | whole | 48.5 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos_format_quick | whole | 47.0 | PASS | 1.01 | 1.00 |
| e2e | tests.test_e2e_basm_af_pairs | whole | 40.3 | PASS | 1.38 | 1.25 |
| e2e | tests.test_e2e_basm_errors | whole | 40.1 | PASS | 1.11 | 1.05 |
| e2e | tests.test_e2e_basm_obj_addr | whole | 39.8 | PASS | 1.82 | 2.41 |
| e2e | tests.test_e2e_bcc64_bcc2_errors | whole | 38.6 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_conditions | whole | 38.5 | PASS | 1.07 | 1.03 |
| e2e | tests.test_e2e_basm2_errors | whole | 36.6 | PASS | 1.94 | 1.53 |
| e2e | tests.test_e2e_basm_obj_forms_all | whole | 34.7 | PASS | 2.16 | 1.70 |
| e2e | tests.test_e2e_basm_lib_5 | whole | 33.5 | PASS | 1.67 | 1.82 |
| e2e | tests.test_e2e_bcc64_blink | whole | 33.4 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos | whole | 32.3 | PASS | 1.07 | 1.04 |
| e2e | tests.test_e2e_basm_obj_fixkinds | whole | 31.6 | PASS | 2.41 | 2.24 |
| build | build | whole | 30.9 | PASS | 2.97 | 2.43 |
| e2e | tests.test_e2e_bdos_cmdtable | whole | 30.6 | PASS | 1.03 | 1.02 |
| e2e | tests.test_e2e_basm_parts | whole | 30.0 | PASS | 1.12 | 1.07 |
| e2e | tests.test_e2e_bc8186_frame | whole | 29.4 | PASS | 1.04 | 1.02 |
| e2e | tests.test_e2e_bcc64_bcc2_probe | whole | 26.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bdos_format | whole | 25.4 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_basm_cli | whole | 25.3 | PASS | 1.11 | 1.15 |
| e2e | tests.test_e2e_basm_obj_forms | whole | 24.9 | PASS | 2.24 | 2.16 |
| e2e | tests.test_e2e_basm2_order | whole | 23.7 | PASS | 1.44 | 1.38 |
| e2e | tests.test_e2e_bcc64_bcc2_smoke | whole | 23.3 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_texted_flows | whole | 22.6 | PASS | 1.06 | 1.04 |
| e2e | tests.test_e2e_basm_user_errors | whole | 21.0 | PASS | 1.07 | 1.05 |
| e2e | tests.test_e2e_texted | whole | 20.1 | PASS | 1.01 | 1.08 |
| e2e | tests.test_e2e_rm_alloc | whole | 19.2 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_bcc64_bcc3_hello | whole | 19.2 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_alloc_gap | whole | 19.1 | PASS | 2.32 | 1.94 |
| e2e | tests.test_e2e_bcc64_bcc_smoke | whole | 17.7 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm2_forms_generated | whole | 17.3 | PASS | 1.53 | 1.44 |
| e2e | tests.test_e2e_bcc64_bcc3_smoke | whole | 17.1 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_basm_disc_headers | whole | 14.8 | PASS | 1.15 | 1.12 |
| e2e | tests.test_e2e_basm_workflow | whole | 14.3 | PASS | 1.05 | 1.04 |
| e2e | tests.test_e2e_bcc64_bcc3_errors | whole | 13.2 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_shared_modules | happy ids | 10.3 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_ls_free | whole | 10.1 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_web | whole | 9.6 | PASS | 1.11 | 1.09 |
| e2e | tests.test_e2e_texted_disc_full | whole | 8.1 | PASS | 1.07 | 1.06 |
| e2e | tests.test_e2e_search_path | whole | 8.1 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_compile_cycles | whole | 6.9 | PASS | 1.08 | 1.07 |
| e2e | tests.test_e2e_bdos_args | whole | 6.6 | PASS | 1.04 | 1.03 |
| e2e | tests.test_e2e_bcc_work | whole | 6.3 | PASS | 1.09 | 1.08 |
| e2e | tests.test_e2e_ftool_text | whole | 6.2 | PASS | 1.03 | 1.02 |
| e2e | tests.test_e2e_texted_commands | whole | 6.0 | PASS | 1.08 | 1.07 |
| e2e | tests.test_e2e_double_sided | whole | 5.7 | PASS | 1.03 | 1.03 |
| e2e | tests.test_e2e_calc | whole | 5.5 | PASS | 1.08 | 1.08 |
| e2e | tests.test_e2e_write_error | whole | 5.0 | PASS | 1.09 | 1.08 |
| e2e | tests.test_e2e_machine_profiles | whole | 4.7 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_layout_shift | whole | 4.7 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_bdos_fatal | whole | 4.5 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_bdio_buffered | whole | 4.0 | PASS | 1.08 | 1.08 |
| e2e | tests.test_e2e_bdio_fdelete | whole | 3.9 | PASS | 1.08 | 1.07 |
| e2e | tests.test_e2e_theodore | whole | 3.8 | PASS | 1.04 | 1.12 |
| e2e | tests.test_e2e_disc | whole | 3.7 | PASS | 1.03 | 1.03 |
| e2e | tests.test_bc64_smoke | whole | 3.5 | PASS | 2.43 | 2.32 |
| e2e | tests.test_e2e_precedence | whole | 3.3 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_bdio_errors | whole | 2.9 | PASS | 1.08 | 1.08 |
| e2e | tests.test_e2e_harness | whole | 2.9 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_random | whole | 2.8 | PASS | 1.02 | 1.01 |
| e2e | tests.test_e2e_basm_disc_tools | whole | 2.7 | PASS | 1.12 | 1.11 |
| e2e | tests.test_e2e_div_zero | whole | 2.3 | PASS | 1.03 | 1.03 |
| e2e | tests.test_e2e_bc_obj | whole | 2.2 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_stdmem | whole | 1.8 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_upchar_z | whole | 1.8 | PASS | 1.12 | 1.11 |
| e2e | tests.test_e2e_bcc_disc | whole | 1.7 | PASS | 1.01 | 1.09 |
| e2e | tests.test_e2e_frame | whole | 1.7 | PASS | 1.03 | 1.03 |
| e2e | tests.test_e2e_blocks | whole | 1.6 | PASS | 1.00 | 1.08 |
| e2e | tests.test_e2e_toolchain | whole | 1.4 | PASS | 1.12 | 1.12 |
| e2e | tests.test_e2e_utils_disc | whole | 1.4 | PASS | 1.11 | 1.11 |
| e2e | tests.test_e2e_return | whole | 1.2 | PASS | 1.01 | 1.01 |
| e2e | tests.test_e2e_printf | whole | 1.0 | PASS | 1.02 | 1.02 |
| e2e | tests.test_e2e_blink | whole | 0.8 | PASS | 1.00 | 1.00 |
| e2e | tests.test_e2e_bcos | whole | 0.5 | PASS | 1.08 | 1.08 |
| e2e | tests.test_e2e_rom | whole | 0.2 | PASS | 1.01 | 1.01 |

| Suite | Total seconds | Result |
|---|---|---|
| e2e | 2114.4 | PASS |
