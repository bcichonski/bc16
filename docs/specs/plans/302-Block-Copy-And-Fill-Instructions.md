# bc64+: Block Copy and Fill Instructions `cpl`, `cpr`, `fil` Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: a block copy or fill is a loop today. `std`'s `memcpy` and `mfill` (`src/bdos/stda.basm`) call the runtime
    wrappers `mem_cpy` / `mfill`, which go through `os_metacall` into the bcOS ROM loops: about 28 guest instructions per copied
    byte and 10 per filled byte (`docs/analysis/01-machine.md`). `memcpy` always copies upwards, so it smears a block that
    moves to a higher overlapping address. The bc8186 (the default CPU since #301) has the pair `esei` and the frame forms, but
    no block instruction.
*   **Goal**: roadmap step 1.5 (owner decision M16). Three bc8186 instructions, `cpl esei`, `cpr esei`, `fil esei`, that do one
    byte per execution, known to the ISA table, the CPU, `bc81asmc` and BASM, and used by `std`'s copy and fill routines.
*   **In scope**: ISA table, CPU execution, both assemblers, `F_memcpy` and `F_mfill` in `stda.basm`, agreement tests, measured
    guest instructions, docs and decisions.
*   **Out of scope**:
    *   the bcOS ROM: it stays bc8183 code and keeps its loops (issue text, G20);
    *   `E7`, the `5F D_` group (reserved for signed support) and `5F C_` (kept free): documented, not built;
    *   bdos's **own copies of the bcOS routines**: they do not exist yet and belong to #306 (D-7, flagged deviation);
    *   other count pairs than `esei`; compiler templates that emit the new forms; new library functions.

### 1.1 Technical Summary

*   **Touched projects**: `src/bc818x_isa.py`; emulator `src/bc64/bc8183_cpu.py`; assembler `src/bc81asmc/` (AST, grammar);
    BASM pass 1 `src/bcc64/basm.b`, `basm.h`; the generator `src/basmtab.py` and its two generated tables; the library module
    `src/bdos/stda.basm`; docs.
*   **New patterns**: an instruction that keeps `PC` on itself while its count is not 0. `memcpy` becomes safe for overlapping
    blocks in both directions, within the limits of §2.4.3.
*   **Infrastructure changes**: None (no CI, disc-layout, `.BAI` or BOF format change).
*   **End-state observable behaviour**: copying n bytes takes n guest instructions plus a short fixed part; the bc64 profile
    stops cleanly on the three instructions; BASM and `bc81asmc` write the same bytes for them.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| ISA table, emulator, `bc81asmc` | repo owner (bcichonski) |
| BASM and its generated tables (`src/basmtab.py`, `src/bcc64/`) | repo owner |
| B libraries (`src/bdos/stda.basm`) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  ISA[bc818x_isa.py<br/>forms cpl, cpr, fil<br/>promoted list] --> CPU[bc8183_cpu.py<br/>bc8186 only]
  ISA --> ASM[bc81asmc<br/>AST + grammar]
  ISA --> GEN[basmtab.py]
  GEN --> TAB[basmtab.b / basm2tab.b<br/>generated, committed]
  TAB --> BASM[BASM.PRG / BASM2.PRG]
  STDA[stda.basm<br/>F_memcpy, F_mfill] --> ASM
  STDA --> BASM
  STDA --> USERS[BDOS.SYS, utilities, TextEd,<br/>BCC, BCC2, BCC3, BLINK, BASM]
  USERS --> CPU
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B as B code
  participant M as F_memcpy (std)
  participant C as bc8186 CPU
  B->>M: memcpy(source, target, length)
  M->>M: choose the direction from the addresses and the length
  M->>C: cpl esei or cpr esei
  loop until esei = 0
    C->>C: move one byte, count down, PC stays
  end
  C->>M: next instruction
  M->>B: return
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `memset` | issue: `std`'s `memcpy`/`memset` | `std.b` / `std.h`: only `mfill`, `mzero`, `memcpy` | `std` has no `memset` | A-1: the fill is `mfill` (and `mzero`, which calls it) |
| "bdos's own copies" | issue scope | live code; roadmap row 2.2; #306 scope | bdos has no own copies of the bcOS copy and fill routines today | D-7 |

#### Verified repository facts

*   **F1 — ISA table.** 67 bc8183 forms, then 30 bc8186 frame forms. A form's index is its `.BAI` kind, so new forms are
    appended after the last one and get `0x61`–`0x63`, below the statement kinds that start at `0x80`. `test_isa_bc8186`
    pins the frame sub-opcodes as `E3`–`E6`.
*   **F2 — unknown and foreign codes.** On a bc8183 a byte sequence that matches a bc8186 form stops with
    `<form> at XXXX is a bc8186 instruction; bc8183 CPU stopped`, from the table alone. The emulator tests use
    sub-opcodes 0, 7, B and F as unknown codes. `test_isa_bc8186.test_unused_ext_sub_opcodes_match_no_form` also uses 8, with
    the bytes `E8 00`. They still match no form, because the new form needs `60` as its second byte, so that test stays as it is.
*   **F3 — consumers of the ISA table.** The CPU, `bc81asmc`, `basmtab.py`, and tests. No change is needed in BLINK and BOF v1
    (they see bytes and fixups), host `bc` and BCC3 (they emit text or fixed templates and none uses a block form), BASM2
    (a layout interpreter over the generated table), or the web bundle (`scripts/make_web.py` packs the same Python files).
    The repo has no debugger or disassembler.
*   **F4 — ABI (gap 3).** ABI v2 keeps only `xsxi` across a call. `esei`, `csci`, `dsdi`, `a` and `f` are caller-saved.
    Compiled code and the runtime hold no value in `esei` across a call, so a library routine may clobber it freely.
*   **F5 — callers (gap 2).** In bdos: `memcpy` in `bdiorw.b`, `bdiofile.b` and `bdos.b`; `mfill` or `mzero` in `bdiofile.b`,
    `bdiocat.b`, `bdostls.b`, `ls.b` and `texted.b`. In `src/bcc64/`: the BCC passes, BASM, BASM2, BLINK and their shared
    modules. Every call is a plain statement, so each discards the returned word. None relies on smearing: `pre.b` moves table entries to a
    lower overlapping address (`cpl` is right), `bofw.b` and `blinklay.b` move single table entries without partial overlap,
    the others copy between separate buffers.
    *   Not every copy goes through these functions. `strncpy` (`bdos.b`, `bdiocat.b`, `bdostls.b`, `ls.b`, `format.b`) and
        `strcpy` (`texted.b`) stop at the end of the string and keep the ROM routines, and a few short byte loops written in B
        remain, such as the padding of a program name in `bdos.b`.
*   **F6 — wrappers.** Only `stda.basm` calls the runtime wrappers `mfill` and `mem_cpy`.
*   **F7 — resuming (gap 6).** `Bc64.run(max_instructions)` returns False at the limit with the machine intact; calling `run`
    again on the same object continues. The CLI passes `--max-instructions` to it (then exits with code 3), and
    `WebMachine.step(n)` uses the same path.
*   **F8 — `sub`.** The 16-bit register form works only on the pair `csci`/`dsdi`, and `C` is the unsigned borrow. A form with
    `esei` first is broken (#315, open), so the library code must not use it. Pair loads from the frame change no flags.
*   **F9 — prototype.** A throwaway prototype of this whole design was built and run outside the repo. Results: emulator suite
    and compiler suite green; assembler suite and `src/tests` unit modules red only in the tests listed under
    `Tests to modify`, plus `test_source_line_rules`, which names a generated file and fails the same way in an unchanged
    copy (neither copy is a git clone); 400 random `memcpy` calls with overlaps in both directions and wraps at `0xffff` were
    correct; the golden e2e modules (with `test_e2e_shared_modules` whole) and `test_e2e_basm_lib_1` passed with unchanged
    goldens.
*   **F10 — sizes.** Linked images change by -37 bytes (bdos, BCC, BCC2, BCC3, BLINK), -19 (cat, cha, cp, ls, rm, TextEd),
    +20 (BASM, 26,035 bytes, cap 32,640), -1 (BASM2), 0 for the rest: at most 0.6 %. No program changes its sector count.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc818x_isa.py` | Single source of the encodings; the promoted list for BASM | Change (T1 forms, T3 promoted list) |
| `src/bc64/bc8183_cpu.py` | EXT dispatch, clean stops, frame helpers | Change |
| `src/bc81asmc/bc81asmc_ast.py`, `bc81asmc_grammar.py`, `bc81asmc.py` | Statement nodes, parsers, version string | Change |
| `src/basmtab.py` | Maps ISA operands to BASM shape codes | Change |
| `src/bcc64/basmtab.b`, `basm2tab.b` | Generated tables, tracked in git | Regenerate and commit |
| `src/bcc64/basm.b`, `basm.h` | Mnemonic list, routing to the hand or generated table, comments | Change |
| `src/bcc64/basm2.b`, `basm2stm.b` | Interpret the generated layouts | Reference |
| `src/bdos/stda.basm` | `F_memcpy`, `F_mfill` | Change |
| `src/bc/runtime.basm` | Wrappers to the ROM loops | Reference (kept, D-6) |
| `src/tests/test_xsxi_abi.py` | Pattern for running module routines headless on a bc8186 | Reference |
| `docs/`, `README.md`, `src/*/CLAUDE.md` | Descriptions listed in T5 | Change |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 The instructions

| Form | Bytes | One execution with `esei` ≠ 0 | At the end |
| :--- | :--- | :--- | :--- |
| `cpl esei` | `E8 60` | the byte at `csci` goes to `dsdi`; both go up by 1; `esei` goes down by 1 | `csci`, `dsdi` just past the blocks |
| `cpr esei` | `E9 60` | `esei` goes down by 1; the byte at `csci+esei` goes to `dsdi+esei` | `csci`, `dsdi` unchanged |
| `fil esei` | `EA 60` | `a` goes to `dsdi`; `dsdi` goes up by 1; `esei` goes down by 1 | `dsdi` just past the block, `a` unchanged |

*   **PC rule**: after an execution PC stays on the instruction when the new count is not 0, otherwise it moves past the two
    bytes. So n bytes are exactly n executions, and a count of 0 is one execution that changes nothing but PC.
*   All address arithmetic is modulo 64 K. No flag changes.
*   **Self-overwrite**: the instruction is fetched again for each execution, so a block that overwrites the instruction itself
    acts on the new bytes, as for any other code.
*   **Refused memory access** (`MemoryAccessError`): the existing clean memory stop. The pairs change only after the byte is
    written, so they still describe the rest of the block.
*   **Wrong operand byte** (`E8`–`EA` not followed by `60`) on a bc8186: a clean stop that names the sub-opcode and the byte,
    in the style of the frame stops. The wording of the `E3`–`E6` stops does not change.
*   **On a bc8183**: the existing "is a bc8186 instruction" stop, PC on the instruction, exit 0, `bc64.dmp` written. The
    bc8183 hot path gets no new check.

#### 2.4.2 Assemblers

*   The only operand is `esei`. In `bc81asmc` another or missing operand is a positioned error that names `esei`; with
    `--cpu bc8183` the line gives the normal form-guard message. Flat and object mode write the same two bytes, no fixup.
*   In BASM the three mnemonics go after the last existing one, so existing mnemonic indexes stay. They have no hand-tabled
    group: the hand table must be skipped for them (its group index is not defined there) and only the generated table is
    searched. Wrong operands give `bad operand: <line>`. The existing shape code for `esei` is reused; the generator learns to
    map the literal operand `esei` to it.

#### 2.4.3 `memcpy` and `mfill`

*   **Direction rule**: take target minus source, modulo 64 K, unsigned. If it is less than the length, use `cpr`; otherwise
    `cpl`.
    *   "Above" and "below" are counted around the 64 K ring, not by comparing the two addresses as numbers. For a block that
        does not wrap, both readings are the same.
    *   target above an overlapping source: the difference is below the length, so `cpr` (AC scope). Example with a wrap: source
        `0xfffe`, target `0x0000`, length 4 has the difference 2, so `cpr`, although the target is the lower number;
    *   target below an overlapping source: the difference is not below the length, so `cpl`;
    *   no overlap: `cpl`;
    *   equal addresses: `cpr` rewrites the same bytes, harmless;
    *   length 0: never below 0, so `cpl` with count 0, nothing happens.
*   **Supported overlap**: every pair of blocks except one that overlaps at both ends around the ring. That needs a block longer
    than 32 K, and no single direction can move it in place; the result is then unspecified. "Overlap-safe" in this plan and in the
    docs means this domain.
*   `mfill` fills the length with the value byte; length 0 writes nothing. `mzero` keeps calling `mfill`.
*   `mfill`, `mzero` and `memcpy` keep their `word` prototypes, and the ABI returns `csci`. The returned word is **unspecified**:
    its value may differ from today's. All existing callers discard it (F5).
*   Both read their arguments through `xsxi`, use only promoted forms, and leave `xsxi` and the stack head unchanged.

---

## 3. Key Decisions & Assumptions

*   **D-1 Separate block group in the ISA table.** The block sub-opcodes are their own named group, not part of the frame
    group, because the frame group is pinned as `E3`–`E6` and has other operands. The forms have the fixed bytes `60` and the
    literal operand `esei`, as `xsxi` is a literal in the `E6` forms. Encoding numbers stay only in the ISA module (G14).
*   **D-2 One iteration per execution** (owner, M16). Every place that counts instructions stays correct with no special case.
*   **D-3 A wrong operand byte stops the CPU**; it is not taken as another pair. This keeps the other pair nibbles free.
*   **D-4 All three forms are promoted for BASM.** `stda.basm` must assemble with BASM on the machine, and the AC asks for
    BASM agreement.
*   **D-5 `memcpy` is overlap-safe with the modulo rule, in the domain of §2.4.3** (all but blocks over 32 K that overlap at both
    ends). One unsigned comparison is enough, and no caller depends on the old smearing (F5).
*   **D-6 The runtime wrappers `mfill` and `mem_cpy` stay.** They are the documented route to the ROM loops for raw assembly
    and are checked by the bcOS contract test. Unused sections are not linked, so they cost nothing.
*   **D-7 Deviation, "bdos's own copies".** bdos has no own copies of the bcOS copy and fill routines today. Its
    block operations through `memcpy`, `mfill` and `mzero` get the new instructions from `stda.basm`. Its `strncpy` calls keep the
    ROM routine and its short B loops stay (F5). Own copies of the bcOS routines bdos uses are in the scope of the open issue
    **#306** (roadmap 2.2), so no new issue is needed. The PR text must state this. T5 adds to roadmap row 2.2 that those
    copies use `cpl`/`cpr`/`fil`.
*   **D-8 Size log skipped**: estimated code-length change ≤ 2 % (F10). No `code_size.py --record`. Guest instruction counts
    are an AC and are measured anyway.
*   **D-9 No golden changes.** No image changes its sector count, and the prototype passed the golden modules unchanged
    (F9). A golden that differs is a defect to investigate, not a file to regenerate.
*   **D-10 Versions** (G9): CPU 1.6 and `bc81asmc` 1.6, with the implementation date.
*   **A-1 (Assumption)** `memset` in the issue means `mfill` and `mzero`: they are the only fill functions in `std`, and a
    second name for the same function is not asked for as a feature. Closed by reading `std.b`; affects no other requirement.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Encodings | `E8 60`, `E9 60`, `EA 60` | issue | `src/bc818x_isa.py` |
| Form order and ids | `cpl`, `cpr`, `fil` = `0x61`, `0x62`, `0x63`, appended | F1 | `src/bc818x_isa.py` |
| CPU tag | bc8186 | issue: bc64+ only | `src/bc818x_isa.py` |
| Accepted operand | `esei` only | issue | both assemblers, CPU |
| BASM mnemonic order | `cpl`, `cpr`, `fil` after `.assert` | keeps existing indexes | `src/bcc64/basm.b` |
| Direction | (target - source) mod 64 K < length → `cpr`, else `cpl` | D-5 | `src/bdos/stda.basm` |
| Reserved | `E7`, `5F D_`; free: `5F C_` | issue | ISA comments, docs |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

The tasks form a chain: each one uses the result of the one before. **New test files are preferred** over changes in existing
ones. An existing test may be changed only where `Tests to modify` names it. Rules for all tasks: no tests that parse docs, no
pinned counts or exact lists of growing sets, no tracked golden `.basm`, no `git stash`, never the full suite.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | ISA forms and CPU execution | — | `High` |
| `T2` | `bc81asmc` assembles the three forms | `T1` | `Medium` |
| `T3` | BASM assembles the three forms | `T2` | `Medium` |
| `T4` | `std`'s `memcpy` and `mfill` use the instructions | `T3` | `Medium` |
| `T5` | Measurements, docs and decisions | `T4` | `Medium` |

### T1 — ISA forms and CPU execution

*   **Goal**: the table knows the three forms and the bc8186 executes them as in §2.4.1; a bc8183 stops cleanly.
*   **Depends on**: `—`.
*   **Complexity**: `High` (CPU core, PC and resume semantics).
*   **Pointers**: `src/bc818x_isa.py`, `src/bc64/bc8183_cpu.py`, `src/bc64/bc64_machine.py` (reference),
    `src/bc64/tests/test_cpu_frame.py` (pattern).
*   **Definition of Done**:
    *   the forms are appended with the ids of §3.1 and tagged bc8186; the module comments describe `E8`–`EA` and name `E7`
        and `5F D_` as reserved and `5F C_` as free;
    *   the promoted list is **not** changed here (T3 does it together with the tables);
    *   the CPU follows every rule of §2.4.1, with no encoding number in the CPU file (`test_isa_single_source` stays green);
    *   the CPU version line is added (D-10);
    *   the emulator suite is green. Three assembler tests are **expected to be red** until T2, because they go
        through every emitted ISA form: `IsaFormTableTests.test_every_emitted_form_has_a_representative_line`,
        `test_every_emitted_form_assembles_to_its_record` and `test_the_cpu_consumes_the_length_of_every_emitted_form` in
        `bc81asmc_isa_forms_tests.py`. Report them, do not touch them. Any other red assembler test is a defect.
*   **Tests expected** (unit, a new module in `src/bc64/tests/`): `cpl` and `cpr` with no overlap and with overlap in their
    right direction; the smear when the wrong one is used; `fil`; count 0 as one execution; count 1; wrap of source, target
    and fill at `0xffff`; final registers, `a` and all flags; one instruction counted per byte; a run stopped by the
    instruction limit in the middle of each instruction, with the registers describing the rest, then continued on the same
    machine to the same result as an uninterrupted run, and the same in slices through `WebMachine.step`; a wrong operand
    byte stops cleanly; a refused memory access leaves the pairs at the failed byte; the bc64 profile stops on each of the
    three with the feature message, exit 0 and a dump; `E7` is still unknown on both CPUs.
*   **Tests to modify**:
    *   `src/tests/test_isa_bc8186.py` :: `FrameFormTableTests.test_every_frame_form_is_bc8186_emitted_and_on_ext` — it treats
        every bc8186 form as a frame `mov` on `E3`–`E6`; limit it to the frame forms.
    *   `src/tests/test_isa_cpu_tags.py` :: `CpuTagTests.test_every_current_form_is_bc8183` and its helper `is_frame_form` — the
        exception for bc8186 forms must include the block forms.

### T2 — `bc81asmc` assembles the three forms

*   **Goal**: `cpl esei`, `cpr esei` and `fil esei` assemble in flat and object mode; every mistake gives a clear error.
*   **Depends on**: `T1`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bc81asmc/bc81asmc_ast.py`, `src/bc81asmc/bc81asmc_grammar.py`, `src/bc81asmc/bc81asmc.py`.
*   **Definition of Done**: §2.4.2 for `bc81asmc`; version string per D-10; the assembler suite is green.
*   **Tests expected** (unit, a new module in `src/bc81asmc/tests/`): the bytes in flat and object mode; label and comment on the
    line; a wrong pair, a register, an extra operand and a missing operand each give a positioned error that names `esei`;
    `--cpu bc8183` rejects each form. The CPU and assembler agreement comes from the tables below; their CPU run uses a small
    count so one execution finishes the instruction.
*   **Tests to modify** (the three forms are added to the shared case tables; the assertions stay):
    *   `src/bc81asmc/tests/bc81asmc_isa_forms_tests.py` :: the table `specs()`, used by
        `IsaFormTableTests.test_every_emitted_form_has_a_representative_line`, `test_every_emitted_form_assembles_to_its_record`,
        `test_the_cpu_consumes_the_length_of_every_emitted_form` and `test_every_grammar_form_parser_maps_to_an_isa_form`.
    *   `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` :: the table `bc8186_cases()`, used by
        `GrammarCoverageGuardTests.test_every_grammar_mnemonic_form_is_in_the_table`, `test_every_ast_instruction_class_is_assembled`
        and `OpcodeAgreementTests.test_every_form_agrees_between_assembler_and_cpu`.

### T3 — BASM assembles the three forms

*   **Goal**: BASM on the machine writes the same object bytes as `bc81asmc --obj` for the three forms and rejects other operands.
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bc818x_isa.py` (`PROMOTED_FORM_KEYS`), `src/basmtab.py`, `src/bcc64/basm.b`, `src/bcc64/basm.h`,
    `src/bcc64/basmtab.b` and `src/bcc64/basm2tab.b` (generated: run `python3 basmtab.py` from `src/`, never edit by hand).
*   **Definition of Done**:
    *   the three forms are promoted; both generated tables are regenerated, and `python3 basmtab.py --check` exits 0;
    *   BASM follows §2.4.2; the hand table and its group index string are unchanged; `basm2.b` and `basm2stm.b` are unchanged;
    *   the comments in `basm.h` and the docstring of `basmtab.py` name the block forms;
    *   the 80-character source rule holds, and the linked BASM stays below its 32,640-byte cap;
    *   the tools and discs are rebuilt before the e2e tests (§5).
*   **Tests expected**: a new test method in `test_e2e_basm_bc8186_agreement.py` for the rejected block forms (another pair, a
    register, no operand, an extra operand; no `.BAI` is written); the agreement of the three forms comes from the promoted list. Own modules:
    unit `test_basmtab`, `test_basm_pass1_tables`, `test_xsxi_abi`; e2e `test_e2e_basm_bc8186_agreement`,
    `test_e2e_basm2_forms_generated`, `test_e2e_basm_frame`, `test_e2e_basm_parse`.
*   **Tests to modify**:
    *   `src/tests/test_basmtab.py` :: `BasmTabTests.test_pass1_entry_has_the_form_id_and_one_shape_per_operand` — its operand-to-shape
        table `SHAPES` needs the operand `esei`.
    *   `src/tests/test_basmtab.py` :: `BasmTabTests.test_many_promoted_forms_wrap_within_the_source_rules` — it repeats the promoted list
        three times, which now goes over the string limit; repeat it twice, still enough to wrap.
    *   `src/tests/test_e2e_basm_bc8186_agreement.py` :: `Bc8186AgreementTests.test_every_promoted_form_is_identical_to_bc81asmc_cpu_bc8186`
        with its helpers `promoted_lines` / `operand_names` — they need sample text for the operand `esei`.

### T4 — `std`'s `memcpy` and `mfill` use the instructions

*   **Goal**: every copy and fill through `memcpy`, `mfill` and `mzero` takes one instruction per byte plus a short fixed part, and
    `memcpy` is overlap-safe in the domain of §2.4.3.
*   **Depends on**: `T3`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bdos/stda.basm`; `src/tests/test_xsxi_abi.py` (pattern, reference); `src/bdos/std.b`, `std.h` (reference).
*   **Definition of Done**:
    *   `F_memcpy` and `F_mfill` follow §2.4.3 and no longer call the runtime wrappers; unused `.extern` lines are gone; the
        header comments state the direction rule and the clobbered registers;
    *   the comparison uses only the working `csci`/`dsdi` form of `sub` (F8);
    *   `src/bc/runtime.basm` and the B callers are unchanged (D-6, F5);
    *   the whole pipeline builds, and `stda.basm` assembles identically with BASM (`test_e2e_basm_lib_1`);
    *   no golden file changes (D-9).
*   **Tests expected** (unit, a new module in `src/tests/` that runs the real module routines on a bc8186): `memcpy` with no
    overlap, overlap upwards, overlap downwards, equal addresses, adjacent blocks, length 0 and 1, blocks that wrap at
    `0xffff` (with the example of §2.4.3), and bytes next to the target untouched; `mfill` with length 0, 1 and more, and a wrap; `xsxi`, the stack head
    and the CPU stack unchanged; the copy of n bytes grows by one guest instruction per byte. Own e2e modules:
    `test_e2e_basm_lib_1`, `test_e2e_bdos`, `test_e2e_bdio_buffered`, `test_e2e_disc`, `test_e2e_texted`.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` :: `RealSourceTests.test_runtime_and_the_bdos_modules_are_identical_under_both_cpus`
        — `stda.basm` is bc8186 code now, so it joins the list `XSXI_SOURCES` of modules a bc8183 must reject.

### T5 — Measurements, docs and decisions

*   **Goal**: the gain is recorded against the baseline and the docs describe the new state.
*   **Depends on**: `T4`.
*   **Complexity**: `Medium`.
*   **Pointers**: `scripts/measurements/baseline.py`; `docs/01-emulator.md`, `docs/02-assembler.md`, `docs/03-compiler.md`,
    `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/analysis/01-machine.md`, `docs/analysis/03-bcos-bdos.md`,
    `docs/analysis/08-roadmap.md`, `docs/specs/memory/design-decisions.md`, `README.md`,
    `src/bc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `src/bdos/CLAUDE.md`.
*   **Definition of Done**:
    *   `baseline.py` is run on a freshly built tree on the default profile (it takes several minutes, so give it a long
        timeout), and `docs/01-emulator.md#performance` holds the boot, the three passes and total of the `texted.b`
        compile, and the `BDOS.SYS` link next to both references:

        | Workload | #299 (bc64) | #301 (bc64+) | Prototype of this design, for plausibility only |
        | :--- | ---: | ---: | ---: |
        | Boot to `A>` | 52,742 | 24,349 | 24,349 |
        | `texted.b` compile, total | 368,865,750 | 135,471,402 | 129,777,412 |
        | `BDOS.SYS` link | 42,028,346 | 12,102,977 | 8,107,193 |

        The recorded numbers are the measured ones, not the prototype's. The boot copies no blocks, so no gain is expected
        there; the text says so;
    *   `01-emulator.md`: the instructions, PC rule, counting, wrong-operand stop, bc64 stop, CPU version;
    *   `02-assembler.md`: the "Instruction set" chapter (this is the ISA reference), the error table, the reserved codes, the version;
    *   `06-bcc64.md`: the promoted forms are no longer only frame forms; `03-compiler.md` and `05-bdos.md`: the overlap
        rule of `memcpy` with its limit, and that the word returned by the three functions is unspecified;
    *   analysis: the `EXT` table rows `E8`–`EA` implemented; roadmap row 1.5 done, the "Next" line, and row 2.2 per D-7;
    *   decisions: a new **G24** (block instructions, iteration rule, only `esei`, direction rule and its limit, reserved codes); G21 and
        C32 updated where they say that the promoted or bc8186 forms are only frame forms;
    *   the README CPU row and the `CLAUDE.md` files are current; `docs/CHANGELOG.md` is left to the changelog step;
    *   no row is added to `src/bc/code_size.csv` (D-8).
*   **Tests expected**: none new (docs only). `python3 basmtab.py --check` still exits 0.
*   **Tests to modify**: none.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`. A fresh worktree must do this before any e2e
    run, and again after T3 and T4. Build outputs and discs are ignored by git. The only generated files to commit are
    `src/bcc64/basmtab.b` and `src/bcc64/basm2tab.b`. No tracked disc image or web bundle needs a rebuild.
*   **Unit Tests**: `python3 run_tests.py --group unit < /dev/null` (part of the impacted run).
*   **Impacted test scope**:
    *   (a) `e2e_areas.py modules --paths` selects every e2e module for the ISA, CPU, assembler and `basmtab.py` paths, nearly
        every one for `stda.basm`, and the BASM group for `basm.b`, `basm.h` and the generated tables;
    *   (b) each task's own modules as listed in §4, run whole;
    *   (c) one impacted run for the delivery, in Step 3b: `scripts/verify.sh --repo . --scope impacted --step-timeout 50`
        (unit + `--group e2e --changed origin/master --tier quick`), plus the story's new tests whole; again only after rework.
        In it, `test_e2e_basm_lib_1` runs whole because `stda.basm` is its source pin, and `test_e2e_basm_bc8186_agreement`
        because its own file changes. No new e2e module is added, so `src/tests/e2e_areas.py` does not change.
    *   Never the full suite and never a full-tier area run. The exception that #301 had for goldens does not apply.
*   **Goldens**: none changes (D-9). The golden modules `test_bc64_smoke`, `test_e2e_bcos`, `test_e2e_bdio_buffered`,
    `test_e2e_bdos`, `test_e2e_bdos_cmdtable`, `test_e2e_disc`, `test_e2e_layout_shift`, `test_e2e_texted` and
    `test_e2e_toolchain` run whole in the quick tier. `test_e2e_shared_modules` runs only its happy-path test there; its other
    golden tests run only in the full tier on master. They passed on the prototype.
*   **Observable behaviour**: the discs boot to `A>` on the default profile; `--machine bc64` still stops cleanly; the
    `texted.b` compile and the `BDOS.SYS` link take fewer guest instructions than after #301.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; F1–F8 name files or symbols, F9 and F10 are prototype results |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is closed from `std.b` and `std.h`, so no question is left open |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | a real dependency chain; the red tests between T1 and T2 are named |
| Existing tests that must change were searched for and listed | Yes | found by running the suites on the prototype (F9); `scripts/tests` ran only in part there |
| Required infra reflected (toggle / bicep) | N/A | no toggle, no infrastructure |

**Self-review note**: the design was built and run as a prototype, so the list of conflicting tests and the size, golden and
instruction figures are observations. Two gaps remain: the `scripts/tests` cases that need a git
clone (release, web bundle and web site modules, part of the source-disc module) could not run on the prototype copy, and the
new error texts are not fixed here. Take care with the PC rule when the count reaches 0 and with the order of write and register update (T1),
and with the BASM hand table, which must not be indexed for the new mnemonics (T3). The issue's "bdos's own copies" is a flagged
deviation (D-7) and must be repeated in the PR.
Plan review (codex): 6 accepted, 0 rejected.
