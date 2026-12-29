# Host `bc` Python API Defaults to the bc8186 (#327) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It contains no implementation code. The implementation agent discovers the **how** against live code. See §4.

---

## 1. Problem Statement

*   **Context**: Since #301 the `bc.py` CLI, `bc_ir.expand` and BCC3 emit only bc8186 code. The host Python API
    (`bc.compile`, `Context`, `bc_ir.render`, `object_entry_text`) kept the bc8183 template set as its `cpu` default
    (#301 D-6, G23). An in-process compile therefore differs from the CLI, and many compiler unit tests pin code that no
    shipped program contains.
*   **Goal**: The Python API emits the code the CLI emits, with no `cpu` argument. The compiler unit suite checks that code.
    The bc8183 template set is removed.
*   **In scope**: `src/bc/*.py`, `src/bc/tests`, the docs and design decisions that describe the reference set.
*   **Out of scope**:
    *   any change to shipped output, including `src/bc/runtime.basm`, whose text is on a source disc (F4, D-2);
    *   removing the eight C21 entries from the runtime. The existing issue #220 already proposes that (D-2);
    *   the bc8183 CPU, the `bc64` profile, the assembler's `--cpu bc8183`, the ROM and the boot loader. They stay.

### Acceptance criteria (from the issue)

| Id | Criterion | Covered by |
| :--- | :--- | :--- |
| AC-1 | The Python API default CPU is the bc8186; an in-process `bc.compile` equals the `bc.py` CLI output for the same source with no `cpu` argument | T1, T2 (D-1) |
| AC-2 | `src/bc/tests` checks bc8186 code by default; any remaining bc8183 test names its CPU explicitly and says why it stays | T1, T2 (D-3, D-4) |
| AC-3 | The bc8183 set and the C21 entries are either removed (sizes recorded if they change by more than 2 %) or kept with a recorded reason | T2, T3 (D-1, D-2, D-5) |
| AC-4 | All built images are byte-identical to master | T2, §5 (D-6) |
| AC-5 | `docs/03-compiler.md` and the design decisions (D-6 note, G23) are updated | T3 |

### 1.1 Technical Summary

*   **Touched projects**: the host compiler (`src/bc`), its unit suite, docs.
*   **New patterns / abstractions**: none. One template set and one target replace two.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: `bc.compile` and `bc.py` give the same `.basm` text. All discs, programs and objects keep
    their bytes.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Service | Technical Owner |
| :--- | :--- |
| Host compiler `src/bc` | repository owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  CLI["bc.py CLI"] --> API["bc.compile / Context"]
  Tests["src/bc/tests"] --> API
  API --> IR["bc_ir: one bc8186 template set"]
  Expand["bc_ir.expand (.IR to .basm)"] --> IR
  API --> RT["runtime.basm (unchanged)"]
  RT --> RO["RUNTIME.O on bcc.bdd"]
  RT --> SD["RUNTIME.BAS on srcbdos.bdd"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant Caller as CLI or test
  participant C as bc.compile
  participant X as Context.op
  participant T as bc_ir templates
  Caller->>C: AST (no cpu argument)
  C->>X: ops of each function
  X->>T: op and payload
  T-->>X: bc8186 text
  C-->>Caller: .basm text, the same for CLI and test
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

#### Verified repository facts

Measured on the branch base (tree of origin/master `200a1d2`) in scratch copies, 2026-12-29.

| Id | Fact | Evidence |
| :--- | :--- | :--- |
| F1 | The bc8183 default is in `bc.compile`, `Context`, `object_entry_text`, `bc_ir.is_long_offset` and `bc_ir.render`. The CLI and `expand` already pass `TARGET_CPU`. Nothing outside `src/bc` and its tests uses the API default. | search of `src/` and `scripts/` |
| F2 | With only the defaults flipped, 48 of the 656 tests in `src/bc/tests` fail: `bc_frame_tests` (22), `bc_short_var_tests` (10), `bc_codegen_tests` (9), `bc_ir_ops_tests` (4), and one each in `bc_condition_tests`, `bc_runtime_tests` and `bc_target8186_tests`. All are listed in T1. | trial run in a scratch copy |
| F3 | No generated code and no hand-written module uses a C21 entry. The shared `stackvar8*` routines are different: `stda`, `stdioa`, `stdmema`, `stringsa`, `bdosha`, `bdioa`, `basma` and `basm2a` call them, so they must stay. | search of `src/bdos/*.basm`, `src/bcc64/*.basm` |
| F4 | Removing the eight C21 entries shrinks `RUNTIME.O` from 2,052 to 1,778 B and changes `bcc.bdd`, which carries `RUNTIME.O`. No `.prg` changes, and the other discs that build keep their bytes. `srcbdos.bdd` changes too, because it stores the text of `runtime.basm`. **Even a comment edit in `runtime.basm` changes `srcbdos.bdd`.** | builds with and without the entries, and one with a comment edit, compared by SHA-256; `src/bcc.bddmanifest`; `DISCS` in `scripts/make_source_discs.py` |
| F5 | The build is deterministic. Two independent builds agreed on every output except the two files of F4. One build takes about a minute. | same comparison |
| F6 | Four suites run code on an in-process CPU without naming it, and that constructor defaults to the bc8183: `bc_compare_helpers_flags_tests`, `bc_div_check_tests`, `bc_precedence_tests`, `bc_condition_tests`. Their CPU tests pass unchanged on the bc8186. | trial run |
| F7 | A program can still reference an entry through host `asm` text (`--asm-extensions`). `blink.py` then links that one entry and its callee. | trial compile and link of a program that calls `vg8_m1` |
| F8 | `scripts/measurements/varaccess.py` recognises the entries by name pattern and does not import the compiler's table. `blinkfill.py` imports `varaccess.py`. | both scripts |
| F9 | `makesrcdisc` already fails on the base: the sources of `srcbcc.bdd` no longer fit on one disc (`RDR.H` ends past sector 2048). `srcbdos.bdd` and `srcbasm.bdd` are written before it stops. This is an existing defect outside this story. | trial build of the base |

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| C21 entries | AC-3 allows removing them | AC-4: all images byte-identical | Removal changes `bcc.bdd` and `srcbdos.bdd` (F4) | Keep the entries with a recorded reason (D-2). Both AC are met in full |
| Baseline of AC-4 | "master after #301" | #318 changed compiler output after #301 | The #301 build is no longer what master produces | The baseline is current origin/master, `200a1d2` (D-6) |
| `cpu` keyword | Scope: "flip the default" of the keyword | Scope and AC-3: the bc8183 set may be removed | A keyword with one legal value has no use | Flip first (T1), then remove the keyword with the set (T2, D-1). Mention it in the PR |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ir.py` | Target constant, both template sets, the C21 table and helpers, `render`, `is_long_offset`, `constant_store` | Change |
| `src/bc/bc_ast.py` | `Context`, `object_entry_text`, flat entry, long-offset check, re-exports of the C21 helpers, `short_var_access` | Change |
| `src/bc/bc.py` | `compile`, `assemble_object` | Change |
| `src/bc/tests/*_tests.py` | The unit suite; files listed per task | Change |
| `src/bc/runtime.basm` | Holds the C21 entries; its text and object are on discs | Reference, **do not edit** (D-2) |
| `docs/03-compiler.md`, `docs/07-toolchain-design.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md` | Describe the reference set or this step | Change |
| `docs/specs/memory/design-decisions.md` | G23, C21, G16 (short access), G25 (mention of the reference templates) | Change |
| `src/bc/CLAUDE.md`, `src/bcc64/CLAUDE.md` | Agent notes on the API default and the entries | Change |

### 2.4 Key Algorithms & Behaviour

**Target rule.** There is one code generator target, `bc_ir.TARGET_CPU` (bc8186). Every path (flat, object, `.IR` expansion, a single
rendered op) uses the same templates. The assembler still receives the target explicitly when `bc.py --obj` runs it.

**Variable access.** Short accesses reach ±127 and use one frame instruction (a byte load also clears `cs`). Larger magnitudes use the
long runtime call. An adjacent constant load and short store become one constant store (G25). The 127 limit of the bc8183
forms disappears. `ENTER` and `LEAVE` keep their own limit (short below 127) and their runtime calls.

**How a test keeps its intent.** The restated test uses the same B source and proves the same property:

| The old test proves | bc8186 form of the proof |
| :--- | :--- |
| where a variable or argument lives | the signed offset in the frame operand |
| byte or word width | `ci` or `csci` in the load or store, or the immediate width of a constant store |
| a constant reaches a slot | the constant store with that immediate, not a load into `ci` |
| short or long form | frame instruction through ±127, long runtime call from ±128 |
| frame size, moves, nesting, recursion | unchanged: the `stackheadrll8` / `stackheadroll` calls |
| offset inside or outside the C21 set | no such distinction. The same source shows a frame instruction at that offset |
| the linker keeps only the entry that is used | the entry is referenced from `asm` text (F7) |

A restated test must still fail when the property breaks. Checks that become trivially true, such as "no
`stackvar8` call", do not replace a positive check of the frame instruction and its offset.

---

## 3. Key Decisions & Assumptions

*   **D-1: the bc8183 template set is removed, together with the `cpu` keyword that selected it.** No build uses the set. The runtime
    has been bc8186 code since #301, so it is not a usable bc8183 target either. Its unit tests check code that nobody runs.
    With one set left, a `cpu` parameter would have one legal value, so the API has none, like the CLI (G23).
    "The default CPU is the bc8186" (AC-1) then holds because it is the only target. The PR names this reading.
    Removed: the bc8183 variable templates, the C21 table and its helpers and re-exports, the CPU aliases in `bc_ir` that lose
    their use, and the `cpu` parameters of `compile`, `Context`, `object_entry_text`, `render`, `is_long_offset`,
    `constant_store` and `assemble_object`. `TARGET_CPU` stays.
*   **D-2: the eight C21 entries stay in `runtime.basm`, and that file is not edited at all.** Reason to record: they are part of the
    shipped `RUNTIME.O` on `bcc.bdd` and of `RUNTIME.BAS` on `srcbdos.bdd`, and this story changes no image (AC-4, F4). They cost linked programs
    nothing, because the linkers drop unused sections. #220 already proposes taking them out of `runtime.o`; the
    orchestrator adds a comment there at finalize with F3 and F4 and the fact that no compiler emits them now. The comment in `runtime.basm`
    that names the `SHORT_VAR_ENTRIES` table becomes outdated. That is accepted and recorded in the C21 note,
    because correcting it would change `srcbdos.bdd`.
*   **D-3: the runtime entries keep a direct test, without a compiler table.** While they ship, a test checks each entry section of
    `runtime.basm`: it is global, loads the offset its name states, then repeats the body of its shared routine
    with absolute calls. The test derives the entries from the runtime text. It pins no count and no complete list (owner rule).
*   **D-4: the in-process CPU runs of the unit suite name the bc8186 (F6).** They run compiler output and the runtime, which are
    bc8186 code. bc8183 may remain only where the test is about rejecting it: the CLI has no `--cpu` option, and flat output does
    not assemble with `--cpu bc8183`. Those tests name the CPU and state the reason.
*   **D-5: size log skipped.** Estimated code-length change ≤ 2 % (estimate: 0 %; the generated code and the runtime do not change).
    No `code_size.py --record`, no sizes report.
*   **D-6: AC-4 is checked by building twice.** The base is origin/master `200a1d2`, since #318 changed output after #301. The comparison
    covers every disc that builds (F9), `.prg`, `.o`, ROM and tape image. It is a one-time check, not a new test,
    and no golden file is tracked (owner rule).
*   **D-7: tests that only compare the two template sets are deleted.** This covers "every other op keeps its bc8183 template", "the recorded
    ops do not depend on the CPU" and the equality with the reference IR. With one set they compare a value with itself.
    Coverage remains in `bc_ir_ops_tests` (fixed templates), `bc_ir_tests` (IR bytes) and `bc_ir_corpus_tests` (IR expansion
    against `bc --obj`).
*   **D-8: no version or format change.** The CLI, `.IR`, BOF and ABI v2 are untouched, so no tool version is bumped (G9).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Compiler target | `TARGET_CPU` = bc8186, the only one | D-1 | `src/bc/bc_ir.py` |
| Short frame offsets | −127 to +127 | unchanged (G23) | `src/bc/bc_ir.py` |
| Short head move | below 127 | unchanged | `src/bc/bc_ir.py` |
| `src/bc/runtime.basm`, `src/bdos`, `src/bcc64` sources | no edits, comments included | they are stored on discs (F4) | — |
| Byte-identity baseline | origin/master `200a1d2` | D-6 | verification only |
| Tests | no new skips, no golden `.basm`, no count pins, no tests that read docs | owner rules | `src/bc/tests` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Flip the API default and restate the unit tests | — | `Medium` |
| `T2` | Remove the bc8183 template set and the `cpu` keyword | `T1` | `Medium` |
| `T3` | Docs and design decisions | `T2` | `Low` |

### T1 — Flip the API default and restate the unit tests

*   **Goal**: Every Python API entry point defaults to `TARGET_CPU`. The tests that pinned bc8183 text prove the same properties on bc8186
    code. The bc8183 set still exists and can still be selected explicitly until T2.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc.py`, `src/bc/bc_ast.py`, `src/bc/bc_ir.py`, `src/bc/tests/bc_frame_tests.py`,
    `src/bc/tests/bc_short_var_tests.py`, `src/bc/tests/bc_codegen_tests.py`, `src/bc/tests/bc_ir_ops_tests.py`,
    `src/bc/tests/bc_condition_tests.py`, `src/bc/tests/bc_runtime_tests.py`, `src/bc/tests/bc_target8186_tests.py`,
    `src/bc/tests/bc_asm_extensions_tests.py`
*   **Definition of Done**:
    *   the five defaults of F1 are `TARGET_CPU`, and comments that call bc8183 the default are corrected;
    *   every listed test is restated by the table in §2.4 with its B source kept. A test may be renamed when its name describes a bc8183
        form. Tests may be merged only if they become identical and no B source is lost;
    *   the access helpers of `bc_frame_tests` read signed offsets from frame loads, frame stores and constant stores, and no longer import the
        C21 table;
    *   the full unit suite of `src/bc/tests` passes;
    *   `src/bc/runtime.basm` is unchanged.
*   **Tests expected** (unit; own modules: `bc_frame_tests`, `bc_short_var_tests`, `bc_codegen_tests`, `bc_ir_ops_tests`,
    `bc_condition_tests`, `bc_runtime_tests`, `bc_target8186_tests`, `bc_asm_extensions_tests`):
    *   new: with no `cpu` argument, an in-process compile equals the CLI's `.basm` apart from the "generated by" header line, in flat and in
        object mode, for a program with short, far, argument and constant accesses and for at least one corpus program;
    *   new or restated: compiled programs show the boundary, with a frame instruction at magnitude 127 and the long call at 128, for loads and stores.
*   **Tests to modify**:
    *   `src/bc/tests/bc_frame_tests.py` :: the module helpers `ACCESS`, `ENTRY_ACCESS`, `accesses`, `store_of` and the C21 import — they
        recognise only bc8183 access forms (AC-2, D-1).
    *   `src/bc/tests/bc_frame_tests.py` :: `TestPrologueEpilogue.test_frame_counts_locals_declared_in_nested_blocks`,
        `TestPrologueEpilogue.test_return_value_is_loaded_before_the_epilogue`, `TestPrologueEpilogue.test_large_frame_uses_long_forms`
        — pin bc8183 variable accesses (AC-2).
    *   `src/bc/tests/bc_frame_tests.py` :: `TestCallSites.test_call_site_stores_arguments_at_positive_offsets_and_does_not_move`,
        `TestCallSites.test_variadic_call_stores_the_count_word_first`, `TestCallSites.test_variadic_callee_frame_includes_the_count_word`,
        `TestCallSites.test_call_as_first_argument_is_not_wrapped`, `TestCallSites.test_nested_call_is_wrapped_by_the_bytes_already_stored`,
        `TestCallSites.test_nested_call_in_variadic_arguments_skips_count_and_format`, `TestCallSites.test_doubly_nested_calls_shift_by_both_wraps`
        — same reason (AC-2).
    *   `src/bc/tests/bc_frame_tests.py` :: `TestRecursion.test_recursive_function_moves_its_own_frame_per_activation` — same reason (AC-2).
    *   `src/bc/tests/bc_frame_tests.py` :: `TestBlockScopes.test_if_else_branches_share_a_slot`, `TestBlockScopes.test_sibling_blocks_share_a_slot`,
        `TestBlockScopes.test_local_after_a_closed_block_reuses_its_slot`, `TestBlockScopes.test_nested_blocks_get_distinct_slots`,
        `TestBlockScopes.test_block_local_does_not_overlap_live_outer_locals`, `TestBlockScopes.test_name_reused_in_sibling_blocks_compiles`,
        `TestBlockScopes.test_inner_declaration_shadows_an_outer_local`, `TestBlockScopes.test_inner_declaration_shadows_a_parameter`,
        `TestBlockScopes.test_call_inside_a_block_stores_its_arguments_past_the_whole_frame`,
        `TestBlockScopes.test_nested_call_inside_a_block_is_wrapped_as_in_the_body`,
        `TestBlockScopes.test_block_local_in_a_large_frame_uses_the_long_form` — they use those helpers or pin bc8183 accesses. Where the helpers alone
        restore the check, leave the body alone (AC-2).
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestShortForm.test_byte_read_in_the_set_is_an_entry_call`,
        `TestShortForm.test_word_argument_store_in_the_set_is_an_entry_call`, `TestShortForm.test_word_read_in_the_set_is_an_entry_call`,
        `TestShortForm.test_argument_stores_in_the_set_are_entry_calls`, `TestShortForm.test_word_access_outside_the_set_keeps_the_five_byte_form`,
        `TestShortForm.test_byte_access_outside_the_set_keeps_the_five_byte_form_for_reads_too`,
        `TestShortForm.test_argument_store_outside_the_set_keeps_the_five_byte_form`,
        `TestShortForm.test_byte_access_outside_the_set_keeps_the_five_byte_form` — pin entry calls and the 5-byte form (AC-2).
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestShortForm.test_offsets_of_127_and_more_keep_the_long_form` — still passes, but its name states the
        bc8183 limit; restate it for the 127/128 boundary (AC-2).
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestEntryDeadCodeFlat.test_one_used_entry_is_kept_with_its_callees_and_no_other_entry`,
        `TestEntryDeadCodeFlat.test_shared_routine_is_kept_when_the_five_byte_form_is_also_used` — the compiler no longer emits an entry call. Reference
        the entry and the shared routine from `asm` text and keep every assertion (AC-2, D-2).
    *   `src/bc/tests/bc_codegen_tests.py` :: `TestExpressions.test_non_constant_right_operand_saved_on_stack`,
        `TestVariables.test_assign_word_local_then_read`, `TestVariables.test_byte_local_uses_byte_accessors`,
        `TestVariables.test_second_local_has_offset_after_first`, `TestVariables.test_declared_variable_as_call_argument_through_previous_scope`,
        `TestControlFlow.test_if_without_else`, `TestControlFlow.test_if_else`, `TestFunctions.test_callee_reads_parameter_and_returns`,
        `TestFunctions.test_call_sets_up_scope_argument_and_calls_label` — pin bc8183 accesses or a constant loaded before its store (AC-2).
    *   `src/bc/tests/bc_ir_ops_tests.py` :: `TemplateTests.test_load_word_variable_forms`, `TemplateTests.test_load_byte_variable_forms`,
        `TemplateTests.test_store_variable_forms`, `TemplateTests.test_variable_text_layout_is_the_hosts` — pin the bc8183 templates (AC-2).
    *   `src/bc/tests/bc_condition_tests.py` :: `TestConditionZeroShortForms.test_greater_equal_zero_never_jumps` — looks for the constant load that is now
        part of the constant store (AC-2).
    *   `src/bc/tests/bc_runtime_tests.py` :: `RuntimeFragmentTests.test_dependency_closure_is_emitted` — a short local no longer pulls in a variable
        routine. Keep the closure check on a program that still uses runtime stack routines (AC-2).
    *   `src/bc/tests/bc_target8186_tests.py` :: `TemplateTests.test_the_api_default_is_the_bc8183_reference_set` — asserts the old default (AC-1).
    *   `src/bc/tests/bc_asm_extensions_tests.py` :: `CliTests.test_flag_output_equals_in_process_output` and the helper `compile_text` — the in-process side
        no longer needs to name the CPU; the equality stays (AC-1).

### T2 — Remove the bc8183 template set and the `cpu` keyword

*   **Goal**: `src/bc` holds one template set and no CPU selection. The unit suite has no implicit bc8183 use. All images are byte-identical to
    the baseline.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_ir.py`, `src/bc/bc_ast.py`, `src/bc/bc.py`, `src/bc/tests/bc_target8186_tests.py`,
    `src/bc/tests/bc_short_var_tests.py`, `src/bc/tests/bc_compare_helpers_flags_tests.py`, `src/bc/tests/bc_div_check_tests.py`,
    `src/bc/tests/bc_precedence_tests.py`, `src/bc/tests/bc_condition_tests.py`
*   **Definition of Done**:
    *   everything D-1 lists is gone, with no leftover imports, aliases or comments about a reference set. The variable templates are ordinary
        entries of the op table;
    *   `bc.py --obj` still passes the target CPU to the assembler explicitly;
    *   `src/bc/*.py` no longer contains a bc8183 code path or a C21 name;
    *   the four in-process CPU helpers of F6 name the bc8186 (D-4);
    *   `git diff` against the base shows no change in `src/bc/runtime.basm` or in the `.b`, `.h` and `.basm` sources of `src/bdos` and `src/bcc64`;
    *   the byte-identity check of §5 was run and its result (files compared, differences) is reported. The expected number of differences is zero;
    *   the full unit suite of `src/bc/tests` passes.
*   **Tests expected** (unit; own modules: `bc_target8186_tests`, `bc_short_var_tests`, `bc_compare_helpers_flags_tests`, `bc_div_check_tests`,
    `bc_precedence_tests`, `bc_condition_tests`):
    *   restated: the runtime entry checks of D-3, derived from the runtime text, with a guard against finding no entries;
    *   restated: the object and flat entry stubs set `xsxi` once, after the head is computed, and push nothing, stated as expected lines;
    *   kept: CLI equality from T1, `expand` against `bc --obj`, and the linked and flat runs.
*   **Tests to modify**:
    *   `src/bc/tests/bc_target8186_tests.py` :: the module docstring, the constants `BC8183` / `BC8186` and the helper `quiet_compile`, plus the `cpu` arguments at its
        call sites — the keyword and the reference set are gone (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `TemplateTests.render` (helper), `TemplateTests.test_offsets_from_128_keep_the_bc8183_long_runtime_form`,
        `TemplateTests.test_no_variable_access_calls_the_runtime_for_short_offsets`, `TemplateTests.test_enter_and_leave_keep_the_one_template` — drop
        the comparison with the other set; keep the explicit expectations (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `TemplateTests.test_the_long_form_starts_at_127_on_the_bc8183_and_128_on_the_bc8186` — keep the 127/128
        boundary, drop the bc8183 half (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `TemplateTests.test_every_other_op_keeps_its_bc8183_template`,
        `TemplateTests.test_an_unknown_cpu_is_an_error`, `ProgramTextTests.test_the_recorded_ops_do_not_depend_on_the_cpu` — delete; their only
        subject was CPU selection (D-1, D-7).
    *   `src/bc/tests/bc_target8186_tests.py` :: the T1 replacement of `TemplateTests.test_the_api_default_is_the_bc8183_reference_set` — adjust if it names the
        keyword (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `ConstantStoreTests.assert_templates` (helper),
        `ConstantStoreTests.test_comments_survive_fusion_but_host_assembly_prevents_it`,
        `ConstantStoreTests.test_assignments_variadic_count_and_arguments_keep_the_reference_ir` — drop the keyword and the bc8183 half. The last one keeps the check that
        both ops stay in the recorded IR (D-1, G25).
    *   `src/bc/tests/bc_target8186_tests.py` :: `ProgramTextTests.setUpClass`, `ProgramTextTests.test_the_object_entry_sets_xsxi_and_pushes_nothing`,
        `ProgramTextTests.test_the_flat_main_entry_sets_xsxi_after_the_head_is_computed` — they compare with the bc8183 stub; state the expected
        lines instead (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `CorpusIrTests.test_the_ir_of_every_corpus_source_is_the_reference_ir` — keep the corpus check that
        generated code names no short `stackvar8*` routine and no C21 entry; drop the IR comparison (D-7).
    *   `src/bc/tests/bc_target8186_tests.py` :: `CliTests.test_the_object_is_bc8186_code`, `CliTests.test_the_ir_is_the_reference_ir` — the in-process
        side takes no CPU; the CLI equality stays (D-1).
    *   `src/bc/tests/bc_target8186_tests.py` :: `CliTests.test_cpu_is_a_usage_error`,
        `CliTests.test_the_flat_build_is_bc8186_code_and_assembles_for_the_bc8186_only`, `RunTests.assemble`, `RunTests.run_image` — only where the CPU name comes
        from. The first two keep their explicit bc8183 case and state why it stays (AC-2, D-4).
    *   `src/bc/tests/bc_short_var_tests.py` :: the module docstring, the imports and the helper `table_entries` — the compiler's table is gone (D-1).
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestEntryTable.*` (`test_an_entry_is_named_after_its_offset`, `test_a_routine_without_a_range_has_no_entry`,
        `test_offsets_just_outside_a_range_have_no_entry`, `test_ranges_stay_in_the_short_offset_range`,
        `test_offset_encoding_sets_bit_7_for_negative_offsets`) — delete; they test the removed table and helpers (D-1).
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestRuntimeEntries.*` (`test_every_table_entry_is_a_global_section_loading_its_offset_then_the_shared_body`,
        `test_entries_call_other_sections_with_absolute_calls`, `test_no_entry_section_outside_the_table`,
        `test_no_section_copies_a_shared_body_outside_the_table`, `test_an_entry_does_not_depend_on_its_shared_routine`) — derive the entries from the
        runtime text instead of the table (D-3). `test_no_entry_section_outside_the_table` has no meaning without a table and may go.
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestEntryDeadCodeObj.link_labels_bc8183` (helper) and
        `TestEntryDeadCodeObj.test_one_used_entry_is_linked_and_no_other_entry` — the bc8183 API path is gone. Reference the entry from `asm` text (F7), keep every
        assertion (D-1, D-2).
    *   `src/bc/tests/bc_compare_helpers_flags_tests.py` :: `CompareHelpersFlagsTests.run_helper`, `src/bc/tests/bc_div_check_tests.py` ::
        `CheckedDivisionRunTests.run_entry`, `src/bc/tests/bc_precedence_tests.py` :: `CpuOrValueTests.run_image`,
        `src/bc/tests/bc_condition_tests.py` :: `CpuConditionTests.run_image` — name the bc8186; assertions unchanged (AC-2, D-4).

### T3 — Docs and design decisions

*   **Goal**: The docs describe one compiler target, and the decisions record what was removed, what was kept and why.
*   **Depends on**: `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/03-compiler.md`, `docs/07-toolchain-design.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`,
    `docs/specs/memory/design-decisions.md`, `src/bc/CLAUDE.md`, `src/bcc64/CLAUDE.md`
*   **Definition of Done**:
    *   `docs/03-compiler.md`: the Python API has no `cpu` parameter and gives the CLI's code;
    *   `design-decisions.md`: G23 records the removal and supersedes #301 D-6; C21 says that no compiler emits the entries, that they stay in
        `runtime.basm` for the reason in D-2 (with the outdated comment there), and that #220 covers their removal; the G16 "short access" rule and the
        G25 sentence about bc8183 reference templates agree with this;
    *   `docs/07-toolchain-design.md` no longer says C21 survives in a host reference set. `docs/analysis/05-bcc.md` labels its bc8183 column as the code before
        #301;
    *   `docs/analysis/08-roadmap.md`: step 1.10 is marked done with its result. The orchestrator fills in the PR number at finalize;
    *   both `CLAUDE.md` files no longer mention the reference set or the API default. `src/bc/CLAUDE.md` warns that `runtime.basm` text is
        stored on `srcbdos.bdd`, so even a comment edit changes that disc;
    *   a search of `docs/` (without `docs/specs/plans` and the changelog) and the `CLAUDE.md` files finds no text that calls the bc8183 set current.
*   **Tests expected**: none. Docs only; the owner does not want tests that read docs.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Unit tests**: `cd src/bc && python3 -m unittest discover -s tests -t . -p "*_tests.py"` (about 70 s), then `python3 run_tests.py --group unit`
    once in Step 3b. All green.
*   **Byte identity (AC-4)**: make two exports in the scratchpad, the base `200a1d2` and the branch's working tree. Each needs a throwaway git repository of its own with
    its files added, because `makesrcdisc` lists tracked files with git. Never use another worktree. In each run, in order,
    `buildos`, `buildtools`, `buildapps`, `buildasm`, `makedisc` and `makesrcdisc`. Compare SHA-256 of every `.bdd`, `.prg`, `.o`, `.b81` and
    `.btap`, and of the generated `.obj.basm`. Also compare the flat `.basm` of the bdos programs. Expected: the same file list and zero differences.
    Seven discs are present (`os`, `utils`, `bcc`, `basm`, `work`, `srcbdos`, `srcbasm`). `makesrcdisc` stops at `srcbcc.bdd` in both trees (F9), so
    for that disc compare its sources instead: `git diff` shows no change under `src/bcc64`, `*.md` aside.
*   **Impacted test scope**:
    *   (a) `e2e_areas.py modules --paths` for the task pointers selects practically every e2e area, because the compiler builds every program. The delivery run
        is therefore the quick tier: `run_tests.py --group e2e --changed origin/master --tier quick`;
    *   (b) each task's own unit modules are listed in the task;
    *   (c) `scripts/verify.sh` runs unit plus the impacted quick tier once, and again only after rework. No full suite and no full tier.
*   **Observable behaviour**: an in-process compile and the CLI give the same text, and the discs do not change.
*   **For the PR**: the reading of "default" in D-1, the kept C21 entries (D-2) with the comment on #220, the `200a1d2` baseline (D-6), the result of the byte-identity check, and
    the existing `srcbcc.bdd` failure (F9), which needs its own issue.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source — not story text | N/A | Internal |
| Evidence sources are reproducible (exact repo file path/symbol) | Yes | §2.2 F1–F9 |
| Identifier directionality / ordering / freshness meaning evidenced separately | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | No assumptions; readings of the issue are decisions D-1, D-2, D-6 |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | Sequential: T2 edits files that T1 restates |
| Existing tests covering changed behaviour were searched for; every one that must change is listed with a reason | Yes | T1 from a trial flip (F2), T2 from every use of the keyword, the table and the implicit CPU |
| Required infra reflected (toggle / bicep) | N/A | |

**Self-review note**: The two AC pull against each other only for the C21 entries, and builds show that removing them changes `bcc.bdd`; D-2 keeps
them so that both hold. The easiest mistake is a tidy-up edit in `runtime.basm`, which would change `srcbdos.bdd` even if only a comment moves. `srcbcc.bdd` does not build on
the base (F9), so its identity can only be shown through its unchanged sources. The T1 test list comes from a real run with the defaults flipped; the T2 list comes from reading the tests, since the set was not removed in a trial.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
