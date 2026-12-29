# BASM: Remaining bc8186 Frame Forms, and Compiler Templates for Constant Stores (#318) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It holds no implementation code. The implementation agent finds the
> **how** in the live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: BASM (the assembler that runs on the BC64) takes only 5 of the 30 bc8186 frame forms (#300, deviation D-1).
    The host assembler `bc81asmc` and the CPU have had all of them since #215. Because BASM lacked them, #301 left the
    compilers' constant stores on a two-step sequence: load the constant into `csci`, then store it.
*   **Goal**: BASM assembles the remaining frame forms byte-identically to `bc81asmc --obj --cpu bc8186`. Then both compilers
    (host `bc` and BCC3) emit one `E5` instruction for a constant assigned to a frame variable.
*   **In scope**: BASM pass 1 and 2 with their generated table, the constant-store template in both compilers, tests, sizes,
    guest-instruction figures and docs.
*   **Out of scope**: the default CPU of the `bc` Python API (#327); compiler use of long, register and pair offsets and of
    `mov pp, xsxi` (still M5); moving BASM's bc8183 forms into the generated table (C32, D-3); an address operator in B (D-2).

### AC facts extracted from the issue

| Ref | Fact |
| :--- | :--- |
| AC-1 | BASM output is byte-identical to `bc81asmc --obj --cpu bc8186` for every added form, including offsets at the limits and the BOF record boundary. The agreement e2e of #300 is extended |
| AC-2 | Wrong operands give BASM errors (a non-`xsxi` base, bad offset kinds), with tests |
| AC-3 | BASM pass 1 still fits. The sizes of BASM.PRG and BASM2.PRG before and after are recorded (only above 2 %) |
| AC-4 | `bc` and BCC3 give the same objects with the `E5`/`E4` templates for the #301 corpus. The #301 execution tests still pass on bc64+ |
| AC-5 | Code size and guest instructions of the `texted.b` compile and the `BDOS.SYS` link are recorded against #301 (only above 2 %) |
| AC-6 | `docs/02-assembler.md`, `docs/03-compiler.md`, `docs/06-bcc64.md` and the D-1 note of #300's decision are updated |
| S-1 | Forms: `E3` pair offset, `E5` constant stores, `E4` address, `E6` `mov pp, xsxi`. They go through the generated table and the promoted-form list, with no hand encoder |
| S-2 | The `E3` long and register offsets: include them if the table makes them cheap, or say why not |
| S-3 | The compilers do not emit pair, long or register offsets, nor `mov pp, xsxi` |

### 1.1 Technical Summary

*   **Touched components**: `src/bc818x_isa.py` (the promoted list only), `src/basmtab.py`, BASM and BASM2 (`src/bcc64/`), host
    `bc` (`src/bc/bc_ir.py`, `src/bc/bc_ast.py`), BCC3 (`src/bcc64/bcc3*.b`).
*   **New patterns**: a generated table split into parts of at most 254 characters; one two-op rule in the template layer
    (`LDC` directly followed by `STVB`/`STVW`).
*   **Infrastructure changes**: None. The `.BAI`, `.IR` and BOF formats do not change, and BCC2 does not change.
*   **End-state observable behaviour**: every bc8186 form in `FORMS` assembles in BASM. All programs together are about 3.8 %
    smaller. No `LDC`-then-short-store pair remains in generated code.
*   **Flagged deviation**: B has no `&x`, so the issue's compiler template 6 has nothing to apply to (D-2).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 (assemblers, compilers) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  ISA[bc818x_isa.py<br/>FORMS + promoted list] --> GEN[basmtab.py]
  GEN --> P1T[basmtab.b] --> BASM[BASM.PRG pass 1]
  GEN --> P2T[basm2tab.b] --> BASM2[BASM2.PRG pass 2]
  BASM -- .BAI --> BASM2 -- .O --> OBJ[(object)]
  ISA --> ASMC[bc81asmc] --> OBJ
  FE[bc front end / BCC2] -- same .IR --> TPL[bc_ir templates]
  FE -- same .IR --> BCC3[BCC3.PRG]
  TPL -- text --> ASMC
  BCC3 --> OBJ
```

#### Flow diagram (constant store)

```mermaid
sequenceDiagram
  participant IR as IR ops
  participant T as Template layer (bc_ir / BCC3)
  participant O as Object
  IR->>T: LDC value
  IR->>T: STVB or STVW offset
  T->>O: one E5 line when the offset is within -127..+127
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `&x` | Issue scope item 6: "`&x`: the frame address of a variable becomes one `E4` … in place of the #301 sequence" | `src/bc/bc_grammar.py`: the unary operators are `#`, `!` and `~`. `&` is only the binary bitwise and. No IR op gives an address of a variable | No such expression and no such sequence exists | D-2: flagged deviation and a follow-up issue |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc818x_isa.py` | `PROMOTED_FORM_KEYS`, the forms BASM takes | Change (list and its comment only; no encoding) |
| `src/basmtab.py` | Writes both BASM tables; refuses unmapped forms | Change |
| `src/bcc64/basmtab.b`, `src/bcc64/basm2tab.b` | Generated tables | Regenerate, never edit |
| `src/bcc64/basm.b`, `basm.h` | Pass 1: operand parsing, shape matching, table walk | Change |
| `src/bcc64/basm2.b`, `basm2.h` | Pass 2: table walk and layout interpreter | Change |
| `src/bc/bc_ir.py` | Templates (`render`, `BC8186_TEMPLATES`) and `expand` | Change |
| `src/bc/bc_ast.py` | `Context.op` records an op and appends its text | Change |
| `src/bcc64/bcc3code.b`, `bcc3.b`, `bcc3.h` | BCC3 op expansion, run once per read of the `.IR` | Change |
| `src/tests/test_e2e_basm_bc8186_agreement.py`, `test_e2e_basm_frame.py` | BASM against the host; errors | Change |
| `src/tests/test_e2e_bcc64_bcc3_forms.py` | BCC3 against `bc_ir.expand` on synthetic IR | Add tests |
| `src/bc64/testdata/e2e/shared_modules_*_run.golden.txt` | Load-dot lines depend on image size | Regenerate |
| `src/bc81asmc/`, `src/bc64/`, `src/bcc64/bcc2*.b` | Already complete, or not affected | Reference |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 BASM operands

*   **Two operand families**: `#[xsxi…]` is memory, `[xsxi…]` (no `#`) is an address. Each has four offset kinds.

| Kind | Written | Value in the `.BAI` | Limits |
| :--- | :--- | :--- | :--- |
| short | `+0xHH` / `-0xHH`, exactly two digits | one encoded byte: `0x80` for minus, then the magnitude | magnitude up to `0x7f` |
| long | `+0xHHHH` / `-0xHHHH`, exactly four digits | a word: `0x8000` for minus, then the magnitude | magnitude up to `0x7fff` |
| register | `+r` with `r` of `a ci cs di ds ei es` | the register number | only `+` |
| pair | `+pp` with `pp` of `csci dsdi esei` | the pair value, as for other pairs | only `+` |

*   A minus zero is encoded as zero in both constant widths, as on the host.
*   **Width of a stored constant**: the written digits decide. `0xHH` is a byte and `0xHHHH` a word, so `0x0005` stores a word.
    BASM therefore has to keep the digit count, because the value alone does not tell. Decimal numbers, `'c'` and other digit
    counts are not frame constants (the host refuses them too).
*   **Defines**: PRE expands `#define`s first, so a defined offset or constant works by the digits of its text. The host refuses
    a name there (D-18 of #215). This known superset (D-10 of #300) stays.
*   **Errors** (AC-2): a base other than `xsxi`, in either family, is `only xsxi is a base: <line>`. Everything else is
    `bad operand: <line>`: a value over the limit, a wrong digit count, a minus before a register or pair, a register or pair
    that is no frame offset (`f`, `af`, `sssi`, `xsxi`), an address form into a byte register. No `.BAI` is left behind.

#### 2.4.2 Generated table

*   All bc8186 forms of `FORMS` are promoted (D-1). Each operand kind gets one shape code in pass 1. Pass 2 stays a pure layout
    interpreter. Its notation already covers four nibbles of each of two operands, so it needs **no new layout code**.
*   The longest layout is 12 nibbles (`E5`, long offset, word constant), so the pass 2 entry grows from 12 to 14 characters.
    The pass 1 entry stays 8 characters wide.
*   Both tables are then longer than one string literal may be (254, D17). The generator splits a table into parts at entry
    boundaries. Each program asks for the parts in turn until an empty one. The generator still refuses unmapped forms, and
    writes nothing in that case.
*   Form ids stay the `FORMS` indexes. The hand table of the bc8183 forms is not touched.

#### 2.4.3 Constant store in the compilers

*   **Rule**: an `LDC value` **directly** followed by `STVB offset` or `STVW offset`, with the offset within −127..+127, is one
    instruction: `mov #[xsxi±0xHH], 0xHH` with the low byte of the value for `STVB`, `mov #[xsxi±0xHH], 0xHHHH` for `STVW`.
*   Any op in between, a `LABEL` included, prevents it. From offset 128 on, the #301 sequence stays (load, then the long runtime
    store). A lone `LDC` or a lone store is unchanged.
*   The rule covers assignments, call arguments and the variadic count, because all three are the same op pair.
*   It belongs to the bc8186 **text/byte expansion**, not to the IR. The recorded ops, the `.IR` file, BCC2 and the bc8183
    reference templates of the Python API stay as they are. `BC8186_TEMPLATES` keeps its four entries.
*   The host has two expansion paths (`Context.op` and `bc_ir.expand`). Both must use one shared definition of the rule.
*   **BCC3** has to look at the op after an `LDC`, in both reads of the `.IR`, so that read 1 lays out the sizes read 2 writes.
    Its error behaviour must not change: an `.IR` that ends right after an `LDC` still reports `no ENDF` (or `truncated file`).
*   **Effect on `csci`**: after a constant store `csci` no longer holds the constant. Nothing relies on it: arguments pass
    through the frame, and every assembly routine loads its parameters from there (F-6). The value of a function that falls off
    its end is unspecified, which the docs should now say.

---

## 3. Key Decisions & Assumptions

### Verified facts

| Ref | Fact | Evidence |
| :--- | :--- | :--- |
| F-1 | The ISA table, the CPU and `bc81asmc` already have all 30 frame forms | `bc818x_isa._build_frame_forms`; `bc81asmc_ast` `FRAMEMOV`, `FRAMEADDR`, `FRAMECONST`, `FRAMEXSXI` |
| F-2 | A scratch prototype of BASM with **all** forms gave the host's bytes for every form, over all offset kinds and limits (up to 40 operand combinations per form) | throwaway build and session on df5847e |
| F-3 | Prototype sizes in bytes: BASM.PRG 26,274 now, 26,710 (+1.7 %) with the short/pair subset, 27,130 (+3.3 %) with all forms. BASM2.PRG 22,578, 22,710 (+0.6 %), 23,086 (+2.3 %). The limit is 32,640 | same, `./buildasm` |
| F-4 | Prototype of §2.4.3 in `bc`: all programs together 308,241 to 296,417 bytes (**−3.8 %**); BASM.PRG −817, BDOS.SYS −702 | `scripts/code_size.py` on both builds |
| F-5 | Same prototype with BCC3: `texted.b` compile 84.10 M to 82.79 M guest instructions (−1.6 %), `BDOS.SYS` link 8.19 M to 8.03 M (−1.9 %). `baseline.py` takes about 80 seconds | `scripts/measurements/baseline.py` on both builds |
| F-6 | No `F_*` routine of the `*a.basm` modules reads `csci` before loading it | entry code of every routine in `src/bdos/*a.basm` and `src/bcc64/*.basm` |
| F-7 | With the compiler prototype, all unit suites pass unchanged, and so do the BCC3 identity corpora and `test_e2e_bc8186_exec`. The quick-tier impacted run fails only on `test_e2e_shared_modules` goldens (`ac1`; run whole: also `rdr` and `preobj`) | scratch run |
| F-8 | With the BASM prototype, the tests listed in T1 fail and the rest of the unit suites passes | scratch run |

### Decisions

*   **D-1 (S-2: all offset kinds go in)**: `PROMOTED_FORM_KEYS` lists every bc8186 form, including the long and register offsets
    of `E3`, `E4` and `E5`. Measured cost over the smallest set the issue names: +420 bytes in BASM.PRG and +376 in BASM2.PRG,
    with more than 5,500 and 9,500 bytes left (F-3). In return BASM takes exactly the frame forms the host takes, there is no
    third class of "valid but refused" lines, and no later story is needed. The key list stays explicit, so a future form is
    still promoted on purpose.
*   **D-2 (flagged deviation from scope item 6 and AC-4's `E4` part)**: no compiler template for `&x`. The B language has no
    address operator, the `.IR` has no op for it, and #301 has no sequence to replace. Adding one means new syntax in `bc`,
    BCC and BCC2, a new IR op and a language version, which is an owner's decision and not a template. BASM's `E4` (item 3) is
    done in full. The PR states the deviation. The owner rule for scope cuts asks for a follow-up issue ("B: address operator
    `&x`, compiled to `E4`") and a roadmap row; T5 adds the row, and the orchestrator files the issue.
*   **D-3**: "promoted" now means "BASM takes it". What the compilers emit is a separate, smaller set: `E3` short, `E5` short
    and `mov xsxi, pp`. M5 stays open for the other forms in compiled code.
*   **D-4**: the constant store is a two-op rule in the template layer (§2.4.3), not a new IR op. A new op would change the
    `.IR` format, BCC2 and the bc8183 reference set for the same bytes.
*   **D-5**: hand-written `.basm` modules are not rewritten to the new forms.
*   **D-6 (size step in scope)**: the estimated change of all programs is −3.8 % (F-4), above the 2 % threshold. T4 records
    sizes and guest instructions. BASM.PRG is recorded at three points: before, with the new forms only, and final.
*   **D-7 (goldens)**: only the `shared_modules_*_run` goldens change. T4 regenerates that one module and runs it whole (about
    25 seconds). It counts as T4's own module, because T4 changes its data. No other full-tier run.
*   **D-8**: `bc` gets a new version number and date (1.8), as its output changes. `bc81asmc` and the CPU do not.
*   **Assumption A-1**: call arguments count as "a constant assigned to a frame variable". They are the same IR pair and the
    same frame slots, and they are most of the sites. The bytes agree in both compilers either way.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Promoted forms | every bc8186 form of `FORMS` | D-1 | `bc818x_isa.PROMOTED_FORM_KEYS` |
| Pass 1 entry width | 8 characters (unchanged) | existing static checks | `basmtab.py`, `basm.b` |
| Pass 2 entry width | 14 characters (2 id + 12 layout) | longest `E5` form | `basmtab.py`, `basm2.b` |
| Literal limit | 254 characters per table part | D17 | `basmtab.py` |
| Error texts | `only xsxi is a base: `, `bad operand: ` (unchanged) | C32 (D-7 of #300) | `basm.b` |
| Constant-store range | offset −127..+127 | same limit as the `E3` templates | `bc_ir.py`, `bcc3code.b` |
| Formats | `.BAI`, `.IR` v1, BOF v1 unchanged | D-4 | — |
| Python API default CPU | bc8183, unchanged | #327 owns it | `bc.py`, `bc_ir.py`, `bc_ast.py` |

### 3.2 Open Questions

No open questions. S-2 was closed by measurement (D-1). The `&x` gap was checked against the grammar, the IR table, the B
sources and docs, and the issues #300 and #301, and is handled as a flagged deviation (D-2).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | BASM takes every bc8186 frame form | — | `High` |
| `T2` | Host `bc`: constant stores as `E5` | `T1` | `Medium` |
| `T3` | BCC3: constant stores as `E5` | `T2` | `Medium` |
| `T4` | Goldens, code sizes and guest instructions | `T1`, `T2`, `T3` | `Medium` |
| `T5` | Docs, design decisions and roadmap | `T4` | `Medium` |

T2 waits for T1 although their sources do not overlap. `./buildasm` compiles BASM with the live `src/bc/bc.py`, so T1's sizes
are only valid while the compiler is unchanged, and every build wipes and refills the shared `src/build/asm`.

Coding agents run only their own modules, with `--no-build` for e2e modules on the orchestrator's build. An agent that changes a
B source needs a build of that source first. `./buildasm` and `./makedisc` are enough for T1 and T3.

### T1 — BASM takes every bc8186 frame form

*   **Goal**: BASM and BASM2 assemble all frame forms through the generated table, byte-identical to the host (AC-1, AC-2).
*   **Depends on**: —
*   **Complexity**: `High`. Two programs, their generator and a shared table format change together.
*   **Pointers**: `src/bc818x_isa.py`, `src/basmtab.py`, `src/bcc64/basm.b`, `src/bcc64/basm.h`, `src/bcc64/basm2.b`,
    `src/bcc64/basm2.h`, `src/bcc64/basmtab.b`, `src/bcc64/basm2tab.b`, and the test files below. Rules: §2.4.1, §2.4.2.
*   **Definition of Done**:
    *   the promoted list holds every bc8186 key in `FORMS` order; `python3 basmtab.py --check` exits 0;
    *   the operand rules and error texts of §2.4.1 hold; no form is encoded by hand;
    *   the comments in `basm.h`, `basm2.h`, `basmtab.py` and the ISA list describe the new shape codes, widths and parts;
    *   source rules hold (80 characters, printable ASCII); `basm.prg` and `basm2.prg` build under 32,640 bytes. Report both
        sizes, built with the unchanged `bc`, for T4;
    *   `src/tests/test_basm_pass1_tables.py` passes **unchanged**. It reads the operand classes and entry widths from the source
        text of `basm.b`, so keep its structure recognisable.
*   **Tests expected** (own modules: unit `test_basmtab`, `test_basm2_forms`, `test_basm_pass1_tables`, `test_basmi_forms`,
    `test_xsxi_abi`, `test_source_line_rules`; e2e `test_e2e_basm_frame`, `test_e2e_basm_bc8186_agreement`,
    `test_e2e_basm2_forms_generated`, `test_e2e_basm_parse`, `test_e2e_basm_errors`):
    *   unit: the generator splits a long table only between entries, keeps every literal within 254 characters, and refuses an
        unmapped operand or layout field;
    *   e2e agreement: every promoted form with each data register or pair, each offset kind and the limits (`±0x00`, `±0x7f`,
        `±0x0000`, `±0x7fff`), and byte and word constants, including a word constant below `0x100`;
    *   e2e agreement at the record boundary: units of 3 to 6 bytes placed where the open CODE record is almost full;
    *   e2e errors: every error class of §2.4.1, for memory and address operands, with no `.BAI` left.
*   **Tests to modify**:
    *   `src/tests/test_basmtab.py :: BasmTabTests.test_pass1_entry_has_the_form_id_and_one_shape_per_operand` — its `SHAPES` table must cover the new forms (AC-1 / D-1)
    *   `src/tests/test_basmtab.py :: BasmTabTests.test_pass2_layout_of_each_form_is_the_forms_layout` — its layout oracle knows only short offsets; extend it to the other offset and constant fields (AC-1 / D-1)
    *   `src/tests/test_basmtab.py :: BasmTabTests.test_generated_files_follow_the_source_rules` — the 254 limit now holds per literal, not for the whole table (D-1)
    *   `src/tests/test_basmtab.py :: BasmTabTests.test_unmappable_form_fails_loudly` — its example `mov.frame_load8.long` is mappable now; use a synthetic form and keep the refusal (D-1)
    *   `src/tests/test_basm2_forms.py :: Basm2FormsTests.test_the_generated_ids_follow_the_hand_table_and_fit` — it reads one literal and 12-character entries; the table has parts and 14 (D-1)
    *   `src/tests/test_e2e_basm_frame.py :: BasmFrameTests.test_base_error_and_unpromoted_forms_leave_no_bai` — `mov #[xsxi+0x0005], a`, `mov a, #[xsxi+dsdi]` and `mov csci, xsxi` are valid now; move them to the good lines and keep every other error (AC-1)
    *   `src/tests/test_e2e_basm_bc8186_agreement.py :: Bc8186AgreementTests.test_every_promoted_form_is_identical_to_bc81asmc_cpu_bc8186` — its operand samples cover short offsets only; extend them (AC-1)
    *   `src/tests/test_e2e_basm_bc8186_agreement.py :: Bc8186AgreementTests.test_unpromoted_and_malformed_forms_are_rejected_without_a_bai` — `mov #[xsxi+0x0005], a`, `mov a, #[xsxi+dsdi]`, `mov a, #[xsxi+ci]`, `mov #[xsxi+0x05], 0x12` and `mov csci, xsxi` are valid now; replace them with lines that stay wrong (AC-1, AC-2)
    *   `src/tests/test_e2e_basm2_forms_generated.py :: Basm2GeneratedFormsTests.test_promoted_forms_get_their_bytes_and_unknown_ids_fail` — its unknown id `mov.frame_load8.long` is promoted; use an id that is in no table (D-1)
    *   `src/tests/test_xsxi_abi.py :: PromotedFormsTests.test_an_unpromoted_form_is_rejected_by_the_check` — `mov csci, xsxi` is promoted; prove the check with a form demoted by the test itself (D-1)

### T2 — Host `bc`: constant stores as `E5`

*   **Goal**: the host compiler and `bc_ir.expand` write one instruction for a constant stored in a near frame variable.
*   **Depends on**: `T1` (no code dependency: T1 measures its sizes with the unchanged `bc`, and both build in `src/build/asm`)
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_ir.py`, `src/bc/bc_ast.py`, `src/bc/bc.py` (version), `src/bc/tests/bc_target8186_tests.py`. Rule: §2.4.3.
*   **Definition of Done**:
    *   the rule of §2.4.3 is defined once and used by both expansion paths; flat and `--obj` output both follow it;
    *   the recorded ops, the `.IR` bytes and the bc8183 output of the Python API are unchanged; the API default stays;
    *   the version text follows D-8;
    *   no existing compiler test is changed (F-7).
*   **Tests expected** (own modules, in `src/bc`: `bc_target8186_tests`, `bc_ir_expand_tests`, `bc_ir_corpus_tests`, `bc_frame_tests`,
    `bc_obj_tests`; new tests go into `bc_target8186_tests`):
    *   unit: byte and word stores at 0, ±1 and ±127; the unchanged sequence at ±128; a constant above `0xff` into a byte;
        a word constant below `0x100`; constant call arguments and the variadic count;
    *   unit: no fusion across a label or another op, nor for a computed value;
    *   unit: `expand` of the `.IR` assembles to the bytes of `bc --obj`; bc8183 text is the same as before;
    *   in-process run: a linked and a flat program that store constants compute the right result. Storing a byte must leave the
        neighbouring variable alone.
*   **Tests to modify**: `None`

### T3 — BCC3: constant stores as `E5`

*   **Goal**: BCC3 writes the same objects as the host with the new rule (AC-4).
*   **Depends on**: `T2` (its `expand` is the oracle)
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/bcc3code.b`, `src/bcc64/bcc3.b`, `src/bcc64/bcc3.h`, `src/tests/test_e2e_bcc64_bcc3_forms.py`,
    `src/tests/test_e2e_bcc64_bcc3_errors.py`. Rule: §2.4.3.
*   **Definition of Done**:
    *   both reads of the `.IR` apply the rule, so labels and jumps after a constant store are right;
    *   the error texts for a truncated or malformed `.IR` are unchanged;
    *   `bcc3.prg` stays under its 30,640-byte budget and `#heap 0xd000`; the comments in `bcc3.h` describe the rule.
*   **Tests expected** (own e2e modules, run whole: `test_e2e_bcc64_bcc3_forms`, `test_e2e_bcc64_bcc3_errors`,
    `test_e2e_bcc64_bcc3_corpus_libs`, `test_e2e_bcc64_bcc3_corpus_programs_1`, `test_e2e_bcc64_bcc3_corpus_programs_2`,
    `test_e2e_bcc64_bcc3_corpus_texted`, `test_e2e_bcc64_bcc3_smoke`, `test_e2e_bc8186_exec`):
    *   new synthetic-IR test: `LDC` + store of both widths at 0, ±1, ±127, ±128; an `LDC` followed by a label and then a store,
        by another `LDC`, and by `RET`; jumps in both directions over fused stores. Oracle: `bc_ir.expand`;
    *   new error case: an `.IR` that stops right after an `LDC`;
    *   the #301 corpora stay identical and the #301 execution tests pass, both unchanged.
*   **Tests to modify**: `None`

### T4 — Goldens, code sizes and guest instructions

*   **Goal**: the build, its goldens and the recorded numbers match the new code (AC-3, AC-5).
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/code_size.csv`, `src/bc64/testdata/e2e/shared_modules_*_run.golden.txt`,
    `docs/specs/plans/318-Basm-Remaining-Bc8186-Frame-Forms-And-Templates.sizes.md` (new), `scripts/code_size.py`,
    `scripts/measurements/baseline.py`.
*   **Definition of Done**:
    *   clean rebuild of all five discs, then `python3 scripts/code_size.py --record` and a passing `--check`;
    *   the `.sizes.md` compares sizes and guest instructions (compile per pass and total, `BDOS.SYS` link) of the #301 record,
        of `origin/master` before this story, and of the final tree. The middle column separates this story from #249, #302 and
        the kernel changes that came after #301;
    *   it gives BASM.PRG and BASM2.PRG before, with the new forms only (T1's report), and final, with the room left;
    *   the baseline of `origin/master` comes from a scratch copy outside the worktree;
    *   only `shared_modules_*_run` goldens are regenerated, for that module alone. The diff shows only load-dot lines. Any other
        golden difference is a finding to report, not to regenerate;
    *   `python3 scripts/check_memory_map.py` passes and the tree has no stray build output.
*   **Tests expected** (own module: e2e `test_e2e_shared_modules`, whole): it passes on the regenerated goldens. No new tests.
*   **Tests to modify**: `None` (golden data only: `shared_modules_ac1_run`, `shared_modules_rdr_run`, `shared_modules_preobj_run`,
    and `shared_modules_pre_run` / `shared_modules_bofw_run` if their dots change — D-7)

### T5 — Docs, design decisions and roadmap

*   **Goal**: the reference docs describe the shipped state (AC-6).
*   **Depends on**: `T4` (its numbers)
*   **Complexity**: `Medium`
*   **Pointers**: `docs/02-assembler.md`, `docs/03-compiler.md`, `docs/06-bcc64.md`, `docs/07-toolchain-design.md`,
    `docs/01-emulator.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/01-machine.md`, `docs/analysis/04-basm.md`,
    `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`, `docs/analysis/README.md` (M5 row), `README.md` (`bc` version),
    `src/bcc64/CLAUDE.md`, `src/bc/CLAUDE.md`.
*   **Definition of Done**:
    *   `02`: BASM takes every bc8186 frame form; the `#define` superset is noted. `06`: operand kinds, `.BAI` values, table parts,
        error texts, sizes and room. `03`: the constant-store row, its range, and that `csci` is unspecified after an assignment
        and at the end of a function without `return`. `07` and `01-emulator`: the pending notes and the measured figures;
    *   a new design decision (next free `G` number) records D-1 to D-4, D-7 and the measurements. C32 (the D-1, D-6, D-7 and D-10
        notes), G21 and G23 point to it and no longer say "not promoted" or "pending #318";
    *   the docs say plainly that B has no `&x`, so `E4` is for assembly only. The roadmap marks step 1.9 done and has a row for the
        address-operator follow-up (D-2), "(issue pending)" until the number is known;
    *   a search for `#318`, `unpromoted` and `pending` finds no stale statement outside plans, changelog and history;
    *   `docs/CHANGELOG.md` is not edited (the changelog step owns it).
*   **Tests expected**: none. No test may parse docs (owner rule). Run `test_source_line_rules` if a source comment changes.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`; at a wave barrier
    `scripts/verify.sh --repo . --scope build`.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`, part of the Step 3b run.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `e2e_areas.py modules --paths` for the task pointers selects every e2e module (119), because `src/bc818x_isa.py` and
        `src/bc/` reach all of them. The areas are emulator, assembler, compiler, bcos, bdos and bcc64;
    *   (b) each task's own modules, listed under `Tests expected`. The slow ones run whole only there: `test_e2e_basm_frame`,
        `test_e2e_basm_bc8186_agreement`, the four `test_e2e_bcc64_bcc3_corpus_*` and `test_e2e_shared_modules`;
    *   (c) one impacted run, `scripts/verify.sh --repo . --scope impacted` (unit + `--changed origin/master --tier quick`), again
        only after rework. No full suite and no full-tier area run.
*   **Observable behaviour**:
    *   `mov #[xsxi+dsdi], esei` assembles to `E3 6F 90`, `mov #[xsxi+dsdi], 0xffdd` to `E5 13 90 ff dd` and
        `mov dsdi, [xsxi-0x04]` to `E4 90 84`, in both assemblers;
    *   the BCC3 objects of the #301 corpus equal those of `bc --obj`;
    *   the size report shows a drop close to −3.8 % for all programs.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal; local facts are F-1 to F-8 |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 does not affect correctness, so it needs none |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | the tasks run in sequence, T1 to T5; T2 waits for T1 because of the shared compiler and build folder (§4) |
| Required infra reflected (toggle, bicep) | N/A | |

**Self-review note**: The main uncertainty was `&x`: the issue asks for a template, but B has no such expression, so D-2 flags the
gap instead of inventing syntax. The rest was prototyped in scratch copies, which is where the sizes and the `Tests to modify`
list come from. The prototype did not cover the CODE record boundary, `.IR` files cut after an `LDC`, or BASM's new error lines,
so T1 and T3 need care there. T1 also has to keep `basm.b` readable for the static checks of `test_basm_pass1_tables.py`.
Plan review (claude): 1 accepted, 0 rejected

---

## 7. Amendment Log

| Revision | Date | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
