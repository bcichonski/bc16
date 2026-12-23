# bc64+: BASM for the bc8186: generated encoder table, frame `mov` forms, `mov pp, :label` replaces `.mv` Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: Experiment A (#215, G21) added the bc8186 frame instructions (`EXT` sub-opcodes `E3`–`E6`) to the ISA
    module `src/bc818x_isa.py`, the CPU, `bc81asmc` (only with `--cpu bc8186`) and the host `bc` templates. It did not
    add them to BASM, the assembler that runs on the BC64 (`src/bcc64/basm.b` = BASM.PRG, pass 1; `basm2.b` = BASM2.PRG,
    pass 2). BASM's two tables are written by hand: the pass 1 match table (`basm_match`, mnemonic + operand shape codes
    → form id) and the pass 2 layout table (`basm2_form`, form id → byte layout in BASM2's own notation). Both cover the
    67 bc8183 forms. Unit tests check them against `FORMS` (`src/tests/test_basmi_forms.py`, `test_basm2_forms.py`), but
    nothing generates them. On M5 (owner, 2026-12-22, PR #314, G21) only some frame forms are promoted to the
    toolchain: the short-offset frame load and store forms (`E3`, kind `00`) and `mov xsxi, pp` (`E6`, `d = 0`). Both
    assemblers also still spell the 4-byte "load a label address into a pair" as the directive `.mv pair, :label`. The
    owner decided on 2026-12-15 (M17) that it is to be written `mov pp, :label` / `mov pp, 0xHHHH`.
*   **Goal**: roadmap step 1.3 (`docs/analysis/08-roadmap.md`, `docs/analysis/04-basm.md`):
    1.  a host script **generates** BASM's table for **one instruction family**, the M5 promoted frame forms, from the
        ISA module. BASM interprets the generated table in both passes. A test checks that the committed generated
        files are current;
    2.  BASM assembles the promoted forms, written `mov` with the width taken from the operands, byte-identical to
        `bc81asmc --obj --cpu bc8186`. `mov csci, #dsdi` gets its own error;
    3.  `mov pp, :label` and `mov pp, 0xHHHH` replace `.mv` in both assemblers. Every hand-written `.basm` and the
        templates of `bc` and BCC3 move to the new spelling and the build output stays byte-identical. Then `.mv` is an
        error in both assemblers;
    4.  BASM pass 1 still fits, the sizes and pass speeds before and after are recorded, and `docs/02-assembler.md` and
        `docs/06-bcc64.md` are updated.
*   **In scope**: the ISA module's promoted-form list. The generator and its two generated BASM part files. BASM pass 1
    and pass 2 for the promoted family and for `mov pp`. `bc81asmc` for `mov pp` and the removal of `.mv`. The rename
    in every hand-written `.basm`, in the `bc` templates (`src/bc/bc_ast.py`, `src/bc/bc_ir.py`) and in BCC3's comments
    (`src/bcc64/bcc3code.b`). The BASM↔`bc81asmc` agreement e2e test. A BASM measurement script, the size rows and
    the docs.
*   **Out of scope (flagged deviation from the issue body, see D-1)**: the frame forms that the issue body (filed
    2026-12-15, before M5) lists but that M5 did not promote: the pair-offset store `mov #[xsxi+dsdi], esei` (`E3`, kind
    `11`), the constant stores `mov #[xsxi+o], 0xHH|0xHHHH` (`E5`) and the address form `mov dsdi, [xsxi-0x04]` (`E4`).
    The same goes for the other unpromoted variants that the issue does not name: the long and register offsets of `E3`
    and `mov pp, xsxi` (`E6`, `d = 1`). These forms stay in the ISA, the CPU and `bc81asmc` as built. **Also out of
    scope (D-3):** moving the whole bc8183 encoder of BASM to the generated table. The bc8183 forms keep their
    hand-written, test-checked tables. BCC3 bc8186 code generation is #301. Other uses of the bc8186 names in BASM
    (`ei`, `es`, `esei` in bc8183 forms, `mov a, #esei`, …) are also out of scope (D-6).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc818x_isa.py` (promoted list), a new host generator `src/basmtab.py`, BASM
    (`src/bcc64/basm.b|h`, `basm2.b|h`, `basmi.h` comments, the two new generated parts `basmtab.b` and `basm2tab.b`),
    `bc81asmc` (`src/bc81asmc/bc81asmc_grammar.py`, `_ast.py`, `_obj.py`, `bc81asmc.py`), the `bc` templates
    (`src/bc/bc_ast.py`, `src/bc/bc_ir.py`), BCC3 comments (`src/bcc64/bcc3code.b`), 14 hand-written `.basm` files, a
    new measurement script `scripts/measurements/basm_passes.py`, and the docs.
*   **New patterns**: a *generated, committed* B source (a C31 part file with no `.h`), written by a host script from
    `FORMS` and guarded by a currency test. This is the G12 "committed and guarded by a test" case, the first one for
    BASM. BASM's pass 1 and pass 2 read their entries for the promoted family from the generated parts.
*   **Infrastructure changes**: none. BOF stays v1, the `.BAI` format keeps its record kinds, and there is no `.cpu`
    directive and no CPU level in objects.
*   **End-state observable behaviour**: on the BC64, `basm` + `basm2` assemble
    `mov a, #[xsxi+0x05]`, `mov csci, #[xsxi-0x02]`, `mov #[xsxi+0x05], a`, `mov #[xsxi-0x02], dsdi`, `mov xsxi, csci`
    (and every register/pair the forms take) into the same `.o` as `bc81asmc --obj --cpu bc8186`. `mov csci, #dsdi` is
    the error `only xsxi is a base`. Both assemblers accept `mov csci, :label` and `mov csci, 0x1234` (4 bytes, `HILO`
    for the label) and reject `.mv`. No tracked source or template contains `.mv`, and the ROM, `BDOS.SYS`, every disc
    program and every disc image are byte-identical to the build before the rename.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| ISA module `src/bc818x_isa.py` (G14) | repo owner (bcichonski) |
| BASM / BASM2 (`src/bcc64/`, C12, C16) | repo owner |
| `bc81asmc` (`src/bc81asmc/`, the reference) | repo owner |
| host `bc` templates (`src/bc/`) and BCC3 (`src/bcc64/bcc3*.b`) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
    ISA["src/bc818x_isa.py<br/>FORMS + PROMOTED_FORMS (M5)"]
    GEN["src/basmtab.py<br/>(host generator, --check)"]
    T1["src/bcc64/basmtab.b<br/>(generated part: pass-1 entries)"]
    T2["src/bcc64/basm2tab.b<br/>(generated part: pass-2 layouts)"]
    B1["BASM.PRG (basm.b)<br/>pass 1: parse + match"]
    B2["BASM2.PRG (basm2.b)<br/>pass 2: layout + BOFW"]
    ASMC["bc81asmc --obj --cpu bc8186"]
    CPU["bc8183/bc8186 CPU"]
    ISA --> GEN --> T1 & T2
    T1 -->|"#include part"| B1
    T2 -->|"#include part"| B2
    B1 -->|".BAI"| B2
    ISA --> ASMC
    ISA --> CPU
    B2 -. "byte-identical .o (new e2e)" .- ASMC
    ASMC -. "opcode agreement (existing)" .- CPU
```

#### Flow diagram (happy path, one promoted form on the BC64)

```mermaid
sequenceDiagram
    participant Src as NAME.BAS
    participant P1 as BASM (pass 1)
    participant Tab1 as basmtab.b entries
    participant BAI as NAME.BAI
    participant P2 as BASM2 (pass 2)
    participant Tab2 as basm2tab.b layouts
    participant Obj as NAME.O
    Src->>P1: mov csci, #[xsxi-0x02]
    P1->>P1: parse operands (pair csci, short frame operand: sign + 2-digit magnitude)
    P1->>Tab1: find the entry for mov + (frame data pair, short frame operand)
    Tab1-->>P1: form id = FORMS index of mov.frame_load16.short
    P1->>BAI: STMT kind = that id, operands = csci (pair value), offset byte (0x82)
    BAI->>P2: read 1 (sizes) and read 2 (bytes)
    P2->>Tab2: layout of that id
    Tab2-->>P2: "E3", data pair's segment nibble, 4, offset byte
    P2->>Obj: E3 84 82 (as bc81asmc --obj --cpu bc8186)
```

### 2.2 External Contracts & Evidence

N/A — Internal story. No external repository, service or API is involved. The "contracts" are internal and were
verified in the live tree (§2.3, §2.4):

*   `FORMS` indexes of the promoted forms (checked on `b36a91b`): `mov.frame_load8.short` 67,
    `mov.frame_load16.short` 71, `mov.frame_store8.short` 75, `mov.frame_store16.short` 79, `mov.xsxi_set` 95. The
    other bc8186 forms are 68–70, 72–74, 76–78, 80–94 and 96. There are 97 forms in all, and 67 bc8183 forms at
    indexes 0–66.
*   ISA constants: `FRAME_REGISTER_NAMES` = `a ci cs di ds ei es` (byte data), `FRAME_PAIR_NAMES` = `csci dsdi esei`
    (word data), `FRAME_XSXI_PAIR_NAMES` = `csci dsdi esei sssi` (`mov xsxi, pp`), `FRAME_BASE_PAIR_NAME` = `xsxi`,
    `FRAME_OFFSET_SHORT_MAX` = `0x7f`, `FRAME_OFFSET_SHORT_SIGN` = `0x80`.
*   `bc81asmc` rules (`bc81asmc_ast.py`, `frame_offset_kind`, `emit_frame_offset`, `FRAMEMOV`, `FRAMEXSXI`): the width
    of a frame offset is its written digits (`0xHH` short, `0xHHHH` long). The short offset is sign-magnitude, and
    `-0x00` encodes as `0x00`. A bare `#pair` or a non-`xsxi` base is the error
    `'#<pair>' is not a frame operand: only xsxi is a base, written #[xsxi+o]`. Defined names are not allowed in a
    frame constant (D-18 of #215). The default `--cpu` is `bc8183`, and the frame forms need `--cpu bc8186`.
*   `.mv` today: `bc81asmc_grammar.dMV` takes `paramreg2` and `labelarg` (`:name`, a label or `.def` name).
    `paramreg2` is any two bc8183 registers written as one name, or `esei`/`xsxi` on bc8186; it is a `RegisterPair`
    whose `.regs` holds the two parsed names. The `MV` node emits `1h` + HI8 / `1l` + LO8 as one `HILO` fix. But it
    slices the text at character two (`regs[0:2]` / `regs[2:]`), so `.mv af, :x` and `.mv aci, :x` are encode errors
    today ("operand not supported by this instruction", checked on `b36a91b`), while BASM's `.mv` accepts `af`
    (shape `Y` = `csci dsdi sssi af`). In BASM, `.mv` is mnemonic `.mv`, shapes `Y L`, `.BAI` kind `BAI_D_MV` (0x82).
    Pass 2 lays it out with the table entry that follows the 67 forms (index `BAI_FORMS`, layout `1cq1a00`).
*   Object units: `bof.Writer.code` (`src/bof.py`) and `bofw_code` (`src/bcc64/bofw.b`) keep each unit (one source
    line / one STMT) whole in one CODE record, flushing the open record first when the unit does not fit in 255 bytes.
    So a 4-byte line written as two 2-byte units can split CODE records at different places than the host's one
    4-byte unit.
*   BASM2 today (`basm2stm.b`): a STMT whose kind is `< BAI_FORMS` goes to `basm2_form`, kind `BAI_D_MV` to the `.mv`
    entry. A kind from `BAI_FORMS` to `0x7f` matches no branch and is silently given 0 bytes. `basmi_rnext` checks
    only the record kind, not the form id.
*   PRE (`src/bcc64/pre.b`, shared with BCC) substitutes `#define`d identifiers textually before BASM parses a line,
    and it accepts any name in `#define`, including register names. `bc81asmc` instead resolves a defined name in the
    grammar (`NameRef`): it rejects one in a frame constant (D-18) and rejects a `#define` of a reserved register name.
*   `scripts/code_size.py`: a flat row's `basm_sha` is the hash of the generated `.basm` text, so a template text
    change gives a "code" change (same bytes, new hash) for every flat program. `prg/` rows hash the image.
*   `scripts/measurements/generated.py` classifies listed instructions by text. `.mv` lines count as
    "constants / addresses", and `mov csci, :x` would fall into "ALU and other".
*   **Tests that read `.mv` out of BASM's sources (A1, checked in the tree after T7):** T2's static module
    `src/tests/test_basm_pass1_tables.py` takes BASM's mnemonic list from the `basm_find("nop …")` literal of
    `basm_line` and the hand table from `basm_match`. Its test of the `mov pp` entries looks up the position of `.mv`
    in that list and asserts the `.mv` mnemonic's own entry (shapes `Y L`, index `BAI_FORMS + 2`), so it cannot hold
    once `.mv` leaves the list. Its other tests (group starts point at their mnemonic, hand entries name forms of
    their mnemonic, generated shapes handled) stay true if T8 keeps the list, the group-start string and the entries
    consistent. `src/tests/test_basm2_forms.py` reads only the `P <- "…" + (index * 10)` layout literal of
    `basm2.b`, whose kind-0x82 entry stays (it is the `mov pp, :label` layout). Its `.mv` hits are a docstring and a
    comment, so it needs no change. `test_e2e_basm_parse.py` (`D_MV = 0x82`), `test_e2e_basm2_forms_generated.py`
    (`BAI_D_MV`), `test_e2e_basm_frame.py` (`.mv` only in its docstring) and `test_basmi_forms.py` name the kind, not
    the mnemonic, and stay true.
*   **`bc81asmc` after T8's first half (A1):** the `MV` AST node stays. The protected
    `bc81asmc_bc8186_tests.py :: MixedSpellingTests.test_the_guard_checks_the_parsed_registers_of_a_pair_operand`
    builds `MV(RegisterPair(…), ':x')` directly. Only the grammar's `dMV` goes, so `.mv` is no longer parsed.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc818x_isa.py` | single source of encodings (G14) | Change: add the M5 promoted-form list (form keys) |
| `src/basmtab.py` (new) | host generator: `FORMS` + promoted list → the two BASM parts; `--check` | New |
| `src/bcc64/basmtab.b`, `src/bcc64/basm2tab.b` (new, generated, committed) | pass 1 match entries / pass 2 layouts of the promoted family | New (generated) |
| `src/bcc64/basm.b`, `basm.h` | pass 1: operand parser (`basm_operand`), name list, shape codes (`basm_fits`), `basm_match`, mnemonic list, header comment | Change |
| `src/bcc64/basm2.b`, `basm2.h` | pass 2: `basm2_form` and its callers (form id → layout, sizes in read 1) | Change |
| `src/bcc64/basmi.h` | `.BAI` format comment (form ids, `BAI_D_MV` meaning) | Change (comments, maybe a define comment) |
| `src/bc81asmc/bc81asmc_grammar.py`, `_ast.py`, `_obj.py`, `bc81asmc.py` | `mov pp, :label` / `mov pp, imm16`; remove `dMV`; CPU guard; listing; comments | Change |
| `src/bc/bc_ast.py`, `src/bc/bc_ir.py` | the entry stub and `LDS`/`LDSD` templates emit `.mv` | Change (text only) |
| `src/bcc64/bcc3code.b` | BCC3 writes the bytes itself; comments say `.mv` | Change (comments) |
| 14 hand-written `.basm` (111 non-comment `.mv` lines): `src/bc/runtime.basm`, `src/bc/bc8186/{bdioa,rt8186}.basm`, `src/bdos/{bdioa,boot,stdmema}.basm`, `src/bc81asmc/bcOS/{bcos,bcoscmd,bcoslib,bcosmem,bcosmon,bcostape}.basm`, `src/bc81asmc/examples/{first,hello}.basm` | sources to rename | Change |
| `src/tests/test_e2e_basm_obj.py` (`BasmObjMixin.assemble`, `oracle`) | the BASM-vs-host harness to reuse | Reference (reuse by import; `.mv` inputs change in T8) |
| `src/tests/e2e_areas.py` (`MODULE_AREA`) | every e2e module must be mapped to an area | Change (register the new module) |
| `scripts/measurements/baseline.py` | session helpers (difference method) to reuse | Reference |
| `scripts/measurements/generated.py` | text classifier of generated code (`.mv` = constants / addresses) | Change (recognise `mov pp, :label` / `mov pp, 0xHHHH`) |
| `src/bof.py`, `src/bcc64/bofw.b` | one unit per line kept whole in a CODE record | Reference (why `mov pp, 0xHHHH` is one unit) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | size rows `bcc64/basm`, `bcc64/basm2`, `prg/basm`, `prg/basm2` | Reference / append rows |
| `docs/02-assembler.md`, `docs/06-bcc64.md` (AC), `docs/03-compiler.md`, `docs/04-bcos.md`, `docs/07-toolchain-design.md`, `src/bc81asmc/bcOS/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `src/bc/grammar.txt`, `bc/grammar.txt`, `docs/specs/memory/design-decisions.md`, `docs/analysis/08-roadmap.md` (row 1.3) | reference and design docs | Change |

### 2.4 Key Algorithms & Behaviour

**The promoted family (M5).** These are exactly the five `FORMS` entries `mov.frame_load8.short`,
`mov.frame_load16.short`, `mov.frame_store8.short`, `mov.frame_store16.short` and `mov.xsxi_set`. The list lives in
the ISA module as data (keys, in `FORMS` order). It names forms; it does not repeat encodings. #301 (BCC3) can use the
same list.

**Generator (`src/basmtab.py`).**
*   Input: `FORMS` filtered by the promoted list. Output: two B part files (C31: a `.b` with no `.h`, pasted where it is
    included), each starting with a `generated by basmtab.py from bc818x_isa.py - do not edit` comment:
    *   `basmtab.b` (pass 1): for each promoted form, its **form id = its `FORMS` index** (the `.BAI` rule of
        `basmi.h`), the mnemonic and one pass 1 shape code per operand. The ISA operand kinds map to shape codes like
        this: `reg` of a frame form → frame data register (`FRAME_REGISTER_NAMES`); `pair` of a frame load/store →
        frame data pair (`FRAME_PAIR_NAMES`); `#[xsxi+imm8]` → short frame operand; `xsxi` → the pair `xsxi`; `pair` of
        `mov.xsxi_set` → `FRAME_XSXI_PAIR_NAMES`. T1 picks the new shape letters, and T2 documents them in `basm.h`
        next to the existing alphabet. They must not clash with the existing letters or classes.
    *   `basm2tab.b` (pass 2): for each promoted form, its form id and its byte layout in BASM2's existing layout
        notation (the one described in `test_basm2_forms.py`: fixed hex nibbles, `a`–`h` operand nibbles). The
        mapping: data register `r` → that operand's low nibble; data pair `p` (written in `FORMS` as `p`/`r` in the
        `E3` byte) → the pair operand's high nibble, which is the pair's segment register number, the one the ISA
        encodes; `oo` → the two nibbles of the offset operand's value (pass 1 delivers the encoded byte, see below);
        `E6 0p` → the source pair's high nibble.
*   The text obeys the source line rules (≤ 80 characters a line, tab + printable ASCII, no lone-space line) and D17 (a
    joined string ≤ 254 bytes). Form ids above `'0' + 79` are not printable when written as one character, so ids are
    written so that they stay printable ASCII (T1 picks the notation, e.g. two hex digits).
*   `python3 basmtab.py` (from `src/`) rewrites both files. `--check` exits non-zero and names the stale file when
    either differs from what it would write.
*   A new ISA form is promoted by adding its key to the promoted list and regenerating. A form whose operand kind or
    layout field has no BASM mapping makes the generator fail loudly. It never writes a partial table.

**Pass 1 (BASM.PRG).**
*   Names: BASM learns `ei`, `es` (registers) and `esei`, `xsxi` (pairs, value `(high << 4) | low` like the others)
    **for the promoted forms only**. A bc8186 name in any other form gets the generic `bad operand` error, as today
    (D-6). BASM parses the text after PRE's substitution, and PRE stays unchanged (D-10). So BASM does not reject a
    `#define` of a bc8186 name or a defined frame offset; `bc81asmc` rejects both.
*   Frame operand: `#[xsxi+0xHH]` / `#[xsxi-0xHH]`. The offset must be written with exactly two hex digits and a
    magnitude ≤ `0x7f`. The operand reaches the `.BAI` as **one VALUE, the encoded offset byte** (sign bit `0x80` |
    magnitude, and `-0x00` → `0x00`), so pass 2 needs no sign logic. These go to `bad operand`, as they are not in the
    table: a four-digit offset (the unpromoted long form), a register or pair offset, the address form `[xsxi+o]`,
    a constant store, `mov pp, xsxi`, a decimal offset, an identifier left as offset after PRE (a `.def` name or an
    undefined name), and a magnitude above `0x7f`. A `#define` whose value is `0xHH` is already the literal when BASM
    sees the line, so it assembles like the literal (D-10).
*   Width from the operands: a register as data selects the byte form and a frame data pair selects the word form. The
    direction comes from the operand order (load `mov data, #[…]`, store `mov #[…], data`).
*   Own error: a frame data **pair** with a bare `#pair` (`mov csci, #dsdi`, `mov #dsdi, csci`), and any bracketed
    frame operand whose base is not `xsxi` (`#[dsdi+0x02]`), is `NAME.BAS:n: error: only xsxi is a base: <line>`.
    `mov a, #dsdi` and `mov #dsdi, a` stay the valid bc8183 forms.
*   Matching: `basm_match` uses the generated entries for `mov` as well as the hand-written `mov` group. The hand table
    and its encoding do not change for the bc8183 forms. `BAI_FORMS` keeps its meaning (the number of hand-tabled
    bc8183 forms), and no `BAI_F_*` define is added for the promoted forms, because the generated table carries their
    ids. This keeps `test_basmi_forms.py` true as written.
*   `mov pp, :label`: a hand-written entry in the `mov` group with the shapes `.mv` had (`Y L`: `csci dsdi sssi af`,
    a `:label` or `.def` name) → the **same `.BAI` statement `.mv` wrote** (kind `BAI_D_MV` = 0x82, same operands). So
    the `.BAI` format and pass 2 are unchanged for it. The define keeps its value; its comment says it is the kind of
    `mov pp, :label`.
*   `mov pp, 0xHHHH` (new): the same pairs, and a number up to `0xffff` (BASM's number classes, `W` fits `B`). Pass 1
    writes **one** statement of kind `BAI_D_MV` (0x82) whose second operand is a **VALUE** (the constant) where
    `mov pp, :label` has a REF. Pass 2 lays it out as **one 4-byte unit** (`1h hh 1l ll`, no fix), so the CODE record
    boundaries are the same as `bc81asmc`'s one 4-byte unit. Two separate `mov.imm8` statements would be two units and
    could split records differently near a 255-byte boundary. The `.BAI` format gains no kind; the operand type byte
    tells the two apart.
*   `.mv` is removed from the mnemonic list in T8 and is then `unknown mnemonic: .mv`. The mnemonics after it
    (`.def` … `.assert`) move up one place. The group-start string of `basm_match`, the hand entries' mnemonic letters
    and the `BASM_MN_*` defines after it follow, and the `.mv` mnemonic's own hand entry goes. The directive
    **indexes** 67–73 and their kinds 0x80–0x86 do not change, so `mov pp, :label` / `mov pp, 0xHHHH` keep the index
    of kind 0x82 (A1).

**Pass 2 (BASM2.PRG).**
*   A STMT whose kind is a form id at or above `BAI_FORMS` (and below `0x80`) is looked up in the generated layouts.
    Read 1 gets the statement size from that layout and read 2 writes its bytes. **Collision to avoid:** today
    `basm2_form` treats index `BAI_FORMS` (67) as the `.mv` entry, and 67 is also the `FORMS` id of
    `mov.frame_load8.short`. The `.mv` path (kind 0x82) and the frame ids must take separate routes. The hand-written
    layout literal (`P <- "…" + (index * 10)` pieces) keeps its 67 form entries and the `.mv` entry byte-for-byte,
    because `test_basm2_forms.py` parses it. **One entry is appended after the `.mv` entry**, the layout of
    `mov pp, 0xHHHH` in the existing notation (high register, the constant's high byte, low register, its low byte).
    Pass 2 picks it for a kind 0x82 statement whose second operand is a VALUE.
*   An id that is neither hand-tabled nor generated is an **explicit error**. Today such a STMT is silently given 0
    bytes; afterwards it gets a pass 2 diagnostic (e.g. `bad intermediate file` through BASMI's existing failure path,
    or a form-specific text). It is never silently encoded or skipped.

**`bc81asmc`.**
*   `mov pp, :label` (`pp` = the `paramreg2` operand `.mv` took, `esei`/`xsxi` only with `--cpu bc8186`, as for
    `.mv`) → the `MV` behaviour (two `mov.imm8`, one `HILO` fix in objects; listing one row of 4 bytes).
    `mov pp, 0xHHHH` (the `imm16` operand: four hex digits or a defined name) → `mov hi, 0xHH` + `mov lo, 0xLL`, the
    same 4 bytes as one unit, with no fix. Both expansions take the two registers from the **parsed components**
    (`RegisterPair.regs`), not by slicing the text. That fixes `af` (and any one-letter first register), so
    `mov af, :x` gives `mov a, hi` + `mov f, lo`, as BASM's `.mv af` does today. Both are accepted under `--cpu bc8183` (a rename, valid bc8183 code; the ROM uses it).
    The grammar order must keep `mov r, 0xHH`, `mov pp, xsxi`, `mov pp, [xsxi+o]` and the frame forms parsing as
    before. The prefix trap: `cs` vs `csci`.
*   T8 then removes `dMV`: `.mv` becomes a parse error. Comments and `__str__` texts that say `.mv` are updated.

**Byte-identity of the rename (AC 3), two comparisons.** Each one is between clean `git archive` exports built with
`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, comparing the SHA-256 of every binary output: all
`.o`, `.prg`, `.b81`, `.sector(s)`, `.btap`, `.bdd`, and `build/asm/*`. Text artefacts that carry the source text
(`.lst`, the generated `.basm` of `bc`) may differ.
1.  **Isolated (T7):** the rename task's base commit vs its result. Every binary must be identical, `BASM.PRG`
    included, because T7 does not touch BASM's code. The out-of-build sources (`src/bc/bc8186/*.basm` with
    `--cpu bc8186`, `src/bc81asmc/examples/*.basm`) are assembled before and after with `--obj` and compared too.
2.  **Against master (T8, the final code state):** `origin/master` (`b36a91b`) vs the branch. Every binary must be
    identical **except** the ones whose sources this story changes on purpose: BASM.PRG and BASM2.PRG and their
    `build/asm` objects (built from `basm*.b|h` and the generated parts), and `basm.bdd`, the disc that carries them.
    These are listed separately, by name, in the PR. This catches any host-assembler or template regression from the
    earlier tasks that the isolated compare cannot see.

**Measurement (AC 2).** A script measures, on a built tree given by a path, the linked sizes of `BASM.PRG` and
`BASM2.PRG` (and the room left to 32,640 bytes) and the guest instructions and native seconds of pass 1 and pass 2 on
that tree's own `src/bc/runtime.basm`. It uses the difference method of `baseline.py`: each pass session minus a
boot-and-`exit` session on the same discs. A session that does not finish (instruction limit, an `error` in the output,
a missing `.BAI`/`.O`) makes it exit 1 with no table. "Before" = a scratch build of `origin/master` (`b36a91b`).
"After" = the finished branch.

---

## 3. Key Decisions & Assumptions

*   **D-1 (flagged deviation, owner rule #215 / M5):** the promoted forms are **E3 with a short constant offset (load
    and store, byte and word) and `mov xsxi, pp`**, as decided in M5 (owner, 2026-12-22, recorded in commit `24e3d08`,
    G21, `docs/analysis/01-machine.md`). The issue body was filed before M5. Of its list, these are **planned**:
    `mov a, #[xsxi+0x05]`, `mov csci, #[xsxi-0x02]`, `mov xsxi, pp`, and the `mov csci, #dsdi` error. These are **not
    planned** because M5 did not promote them: `mov #[xsxi+dsdi], esei` (E3 pair offset), the constant stores (E5) and
    the address form `mov dsdi, [xsxi-0x04]` (E4). `mov pp, xsxi` (E6 `d = 1`) is not planned either: M5 names only
    `mov xsxi, pp`. The PR must state this deviation in its own section.
*   **D-2: one story.** The issue allows a split. Unattended, it ships as one story with 10 tasks. Nothing forces a
    split: the parts share BASM's source files and the rename needs BASM's `mov pp` support first.
*   **D-3: the whole encoder stays hand-written in this story.** The issue and `04-basm.md` say "one instruction family
    first … before the whole encoder moves". This story generates the table for the promoted frame family only and
    records the measurements. Moving the 67 bc8183 forms into the generated table is a follow-up, to be decided on
    these numbers. The PR names it as a follow-up. So AC 1 ("byte-identical for every form in the table") covers the
    five generated forms plus `mov pp, :label` / `mov pp, 0xHHHH`. The bc8183 forms stay covered by the existing
    `test_e2e_basm_obj_forms_all`.
*   **D-4: the generated tables are committed B part files** (`src/bcc64/basmtab.b` for pass 1, `basm2tab.b` for pass
    2), not a header. A new `.h` would break `test_bcc64_headers.py` (the exact header list, and a `.b` for every `.h`).
    Defines may not live in a `.b`. A part per pass keeps each program free of the other pass's table. Both names match
    the source-disc glob `basm*.b` (`scripts/make_source_discs.py`), and `src/buildasm` and the e2e tests copy
    `bcc64/*.b` already. G12: committed and guarded by a currency test, because BASM's sources are built on the machine
    later (self-hosting) and must be on the source disc.
*   **D-5: the frame offset reaches the `.BAI` as its encoded byte** (sign-magnitude). Pass 1 checks the width, the
    range and the sign, and pass 2 stays a pure layout interpreter. `mov pp, :label` reuses the `.BAI` statement of
    `.mv` (0x82, REF operand). `mov pp, 0xHHHH` is the same kind with a VALUE operand, laid out by one appended
    hand-table entry as **one 4-byte unit**, so its CODE record boundaries match `bc81asmc`'s. The `.BAI` format
    gains no kind, and BOF stays v1.
*   **D-6: BASM targets the bc8186 (owner, 2026-12-15), but takes the bc8186 names only in the promoted forms.** It has
    no `.cpu` directive and objects carry no CPU level. Any other use of `ei es esei xsxi` stays `bad operand`. This is
    the most conservative reading of the issue scope, which lists only the frame forms. `mov pp, :label` /
    `mov pp, 0xHHHH` in BASM take the pairs `.mv` took (`csci dsdi sssi af`).
*   **D-7: error texts.** BASM: `only xsxi is a base: <line>` for the base error. The unpromoted forms and the
    out-of-range or wrong-width offsets get the existing `bad operand: <line>` (BASM reports only the first error and has
    little room). `bc81asmc` keeps its texts. `.mv` afterwards: BASM `unknown mnemonic: .mv`; `bc81asmc` its normal
    parse error at the line.
*   **D-8: measuring.** AC 2 requires the sizes and pass speeds of BASM, so they are measured whatever the 2 % rule
    says. The table code is expected to add roughly +0.4 to +0.9 KB to `BASM.PRG` (≈ 1.5–3.5 %) and less to
    `BASM2.PRG`. For every other program the expected change is **0 %** (the rename is byte-identical), so no other size
    work is planned (owner rule, size log only above 2 %). `scripts/code_size.py --record` is run once at the end, and
    it appends every changed row (append-only CSV, no golden `.basm`). Two kinds of change are expected: a **size**
    change only in the BASM rows (`bcc64/basm`, `bcc64/basm2`, `prg/basm`, `prg/basm2`), and **hash-only** ("code")
    changes in the flat program and module rows whose generated `.basm` text contains the renamed templates (same
    bytes, new `basm_sha`). A size change in any other row is a defect. The numbers go into `docs/06-bcc64.md`, the
    room line of `src/bcc64/CLAUDE.md` and the PR (hash-only rows counted, not listed).
*   **D-10: BASM checks the expanded line; PRE is unchanged.** PRE is shared with BCC and substitutes `#define`s
    before BASM parses, so BASM cannot see the original tokens without changing PRE or keeping a second copy of the
    line. Neither fits BASM's budget or the scope. The agreement rule is therefore: **every source that
    `bc81asmc --obj --cpu bc8186` accepts gives the same bytes in BASM**. BASM may accept more, as it already does for
    other operands: a `#define`d frame offset (it is the literal by then), or a `#define` of a bc8186 name. That
    leniency is documented in `docs/06-bcc64.md`, and a test pins the first case (a `#define`d `0xHH` offset gives the
    literal's bytes).
*   **D-9: new decision records.** `A18` (`mov pp, :label` / `mov pp, 0xHHHH` replace `.mv`, M17) and `C32` (BASM for
    the bc8186: the generated table of the promoted family, D-3 to D-7) in `docs/specs/memory/design-decisions.md`. The
    last ids today are A17 and C31. G21's usage list gets a pointer that BASM now takes the promoted forms (#300).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Promoted forms | `mov.frame_load8.short`, `mov.frame_load16.short`, `mov.frame_store8.short`, `mov.frame_store16.short`, `mov.xsxi_set` | M5 (G21) | `src/bc818x_isa.py` |
| `.BAI` form id of a promoted form | its `FORMS` index (67, 71, 75, 79, 95) | `basmi.h` rule "form id = FORMS index" | generated `basmtab.b` |
| `BAI_FORMS` | unchanged (67, the hand-tabled bc8183 forms) | keeps `test_basmi_forms.py` true; the generated ids are separate | `basmi.h` |
| Short offset | written `0xHH`, magnitude ≤ `0x7f`, `+`/`-`, `-0x00` → `0x00` | `bc81asmc` rule, G5 | pass 1 |
| BASM base error | `only xsxi is a base: <line>` | issue item 2 | pass 1 |
| `mov pp, :label` `.BAI` kind | `BAI_D_MV` (0x82), operands as `.mv` | format unchanged (D-5) | pass 1 |
| `mov pp, 0xHHHH` in BASM | one STMT, kind 0x82 with a VALUE operand; one 4-byte unit from an entry appended after the `.mv` entry | same CODE record boundaries as `bc81asmc` (D-5) | pass 1 + pass 2 |
| Unknown form id in a STMT | explicit pass 2 error (never 0 bytes) | today it is silently skipped | pass 2 |
| `bc81asmc` `mov pp` expansion | registers from `RegisterPair.regs` | `af` works (text slicing broke it) | `bc81asmc_ast.py` |
| Defines in BASM operands | expanded by PRE before parsing; BASM may accept more than `bc81asmc` (D-10) | PRE shared with BCC, unchanged | pass 1 |
| Generator | `src/basmtab.py`, run from `src/`, `--check` | single source G14 | `src/` |
| Byte-identity proof | full-build SHA-256 compares: (1) rename base vs result, all identical; (2) master vs final, all identical except BASM.PRG/BASM2.PRG, their `build/asm` objects and `basm.bdd` | AC 3, /grind notes | T7 and T8 DoD, PR |
| Measurement workload | the tree's own `src/bc/runtime.basm`, difference method | the known 656-line BASM workload (`04-basm.md`) | `scripts/measurements/basm_passes.py` |

### 3.2 Open Questions

No open questions. Resolution attempts on record: the scope of the frame forms was closed by M5 (G21, `01-machine.md`
"M5, decided", commit `24e3d08`) and the owner rule on re-scoped issue bodies (D-1). Split or not, and the scope of
the whole-encoder move, were closed by the /grind notes' instruction to decide and record (D-2, D-3). The width and
offset rules and the error text come from `bc81asmc_ast.py` (`frame_offset_kind`) and `docs/02-assembler.md`'s error
table. The `.mv` pair set comes from `bc81asmc_grammar.dMV` and BASM's `Y` shape.

---

## 4. Task Breakdown

Repo for every task: `bcichonski/bc16`. Owner rules for every task: no full suite locally (unit suites + the task's
own new tests whole + `python3 run_tests.py --group e2e --changed origin/master --tier quick` where e2e is touched); no
tests that parse docs; no count-pin tests (never assert the number of promoted forms or of `.mv` sites); explicit over
hidden state; keep CRLF line endings of the files that have them (check blobs with `git show`, `core.autocrlf=true`);
never `git stash`.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Promoted-form list and the BASM table generator | — | `Medium` |
| `T2` | BASM pass 1: promoted frame forms, base error, `mov pp` | `T1` | `High` |
| `T3` | BASM pass 2: layouts of the promoted forms | `T1` | `Medium` |
| `T4` | E2E agreement: BASM vs `bc81asmc --cpu bc8186` | `T2`, `T3`, `T5` | `Medium` |
| `T5` | `bc81asmc`: `mov pp, :label` and `mov pp, 0xHHHH` | — | `Medium` |
| `T6` | BASM measurement script | — | `Medium` |
| `T7` | Rename `.mv` in every source and template (byte-identical) | `T2`, `T5` | `Medium` |
| `T8` | Remove `.mv` from both assemblers; move the tests | `T4`, `T7` | `Medium` |
| `T9` | Docs and decision records | `T8` | `Low` |
| `T10` | Record sizes and pass speeds | `T3`, `T6`, `T9` | `Low` |

### T1 — Promoted-form list and the BASM table generator

*   **Goal**: the ISA module names the M5 promoted forms. A host script writes BASM's pass 1 and pass 2 tables for
    them as two committed B part files, and a test fails when they are stale.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc818x_isa.py` (`FORMS`, `InstructionForm`, `FRAME_*` constants); `src/bcc64/basm.h` (shape
    alphabet comment), `src/bcc64/basm.b` (`basm_match`, `basm_fits`), `src/bcc64/basm2.b` (`basm2_form`) for the
    notations; `src/tests/test_basm2_forms.py` (`expected_layout`, the layout notation); `src/tests/test_basmi_forms.py`;
    `docs/03-compiler.md` (C31 parts, C30 joins, D17).
*   **Definition of Done**:
    *   the ISA module holds the promoted list (keys of the five forms of §3.1, in `FORMS` order) as plain data. It
        still imports only the standard library and has no side effects;
    *   `src/basmtab.py` writes `src/bcc64/basmtab.b` and `src/bcc64/basm2tab.b` as §2.4 describes, with the
        "generated … do not edit" header. Each is a part with no `.h`, and its functions start with `basm_` /
        `basm2_` respectively. `--check` exits 0 when current and non-zero, naming the file, when stale. It fails loudly
        on a promoted form it cannot map;
    *   both generated files are committed and pass `SourceLineRulesTests`, `test_bcc64_headers.py` and the rest of the
        `src/tests` unit suite unchanged;
    *   the new shape letters and the id notation are written down (in the generator's docstring) for T2/T3 to document
        in `basm.h`/`basm2.h`.
*   **Tests expected**: unit (`src/tests/`, new module): the committed files equal the generator's output (currency);
    each generated pass 2 layout matches its `FORMS` form's layout (derived from the ISA fields, not by repeating
    literal strings); each generated pass 1 entry names the form id = `FORMS` index and shape codes consistent with the
    form's operand kinds; every promoted key exists in `FORMS` and is tagged `bc8186`; the generator rejects an
    unmappable form (injected table). No assertion on how many forms are promoted.
*   **Tests to modify**: None.

### T2 — BASM pass 1: promoted frame forms, base error, `mov pp`

*   **Goal**: BASM.PRG parses and matches the five promoted forms through the generated entries. It gives
    `only xsxi is a base` for `mov csci, #dsdi`, and accepts `mov pp, :label` and `mov pp, 0xHHHH`. All of it still
    fits in BASM.PRG.
*   **Depends on**: `T1`
*   **Complexity**: `High` (B code on the machine under a 6,188-byte budget, shape and class interplay, every existing
    BASM e2e must keep passing)
*   **Pointers**: `src/bcc64/basm.b` (`basm_operand`, `basm_fits`, `basm_match`, `basm_line`'s mnemonic list and error
    paths), `src/bcc64/basm.h` (header comment: shapes, classes, memory), `src/bcc64/basmi.h` (comment of `BAI_D_MV`
    and of the form ids), `src/bcc64/basmtab.b` (from T1), `src/bcc64/basma.basm` (scanner, only if needed);
    `src/bc81asmc/bc81asmc_ast.py` (`frame_offset_kind`, `emit_frame_offset`) as the spec.
*   **Definition of Done**:
    *   `basm.b` includes `basmtab.b` and matches `mov` against the generated entries and the hand `mov` group. The hand
        table entries of the bc8183 forms and `BAI_FORMS` are unchanged, and no `BAI_F_*` define is added;
    *   the pass 1 rules of §2.4 hold: names only in the promoted forms; short operand written `0xHH`, ±, ≤ `0x7f`, as
        one encoded VALUE; the width from the data operand, the direction from the order; everything unpromoted →
        `bad operand`; the base error text of §3.1 for a frame data pair with a bare `#pair`, and for a non-`xsxi`
        bracketed base. `mov a, #dsdi` and `mov #dsdi, a` are unchanged;
    *   `mov pp, :label` writes the `.BAI` statement `.mv` writes (kind 0x82, same operands). `mov pp, 0xHHHH` writes
        **one** kind 0x82 statement with a VALUE second operand (D-5; T3 lays it out). `.mv` is **still accepted** (it
        is removed in T8);
    *   the D-10 rule holds: PRE is unchanged, and a `#define`d `0xHH` offset assembles like the literal;
    *   `basm.h` documents the new shapes and classes and the generated entries. `./buildasm` links BASM.PRG with the
        code ending below `#heap 0xe000`, at most 32,640 bytes, and the size is noted in the task notes;
    *   every existing BASM e2e (`--area bcc64`, quick tier) passes unchanged.
*   **Tests expected**: unit where the logic can be checked statically (a new `src/tests` module: the shape letters
    `basmtab.b` uses are all handled by `basm_fits`; the hand table still lists `mov pp, :label` with `.mv`'s shapes).
    The behaviour on the machine is covered by T4's e2e. A small e2e module of its own is allowed for the pass 1
    `.BAI` records of the new forms (the encoded offset byte; kind 0x82 with a REF for the label and with a VALUE for
    the constant), registered in `e2e_areas.py` (area `bcc64`).
*   **Tests to modify**: `src/tests/e2e_areas.py :: MODULE_AREA` — additive: register any new e2e module this task
    adds (area `bcc64`).

### T3 — BASM pass 2: layouts of the promoted forms

*   **Goal**: BASM2.PRG sizes (read 1) and writes (read 2) the promoted forms from the generated layouts, with no
    collision between the `.mv` route and the frame form ids. It lays out `mov pp, 0xHHHH` as one 4-byte unit, and
    an unknown form id is an error.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/basm2.b` (`basm2_form`, its callers in read 1 and read 2, the `.mv` handling),
    `src/bcc64/basm2stm.b` (part with statement handling), `src/bcc64/basm2.h`, `src/bcc64/basm2tab.b` (from T1),
    `src/tests/test_basm2_forms.py` (the parser of the hand literal must still find it).
*   **Definition of Done**:
    *   `basm2.b` includes `basm2tab.b`. A form id ≥ `BAI_FORMS` and < `0x80` is laid out from the generated table. The
        kind 0x82 (`mov pp, :label`) keeps the existing `HILO` entry, and the id 67 never reaches it;
    *   the hand-written layout literal (`P <- "…" + (index * 10)` pieces) keeps its 67 form entries and the `.mv`
        entry byte-for-byte. One entry is appended after the `.mv` entry for `mov pp, 0xHHHH` (D-5), and a kind 0x82
        statement with a VALUE second operand uses it. It is written as one 4-byte `bofw_code` unit with no fix;
    *   a STMT whose form id is neither hand-tabled nor generated gives an explicit pass 2 error, the run fails and no
        `.O` is left (today it is silently 0 bytes);
    *   `basm2.h` documents the generated layouts and the constant entry. BASM2.PRG links within its limits, and the
        size is noted in the task notes;
    *   every existing BASM2 e2e (quick tier) passes unchanged.
*   **Tests expected**: unit (static): every form id in `basm2tab.b` is ≥ `BAI_FORMS` and < `0x80`, and each layout
    fits the table entry width BASM2 uses; the appended constant entry decodes to the two `mov.imm8` layouts of
    `FORMS`. E2E (new module, area `bcc64`): a hand-made `.BAI` on the work disc holding a valid STMT with an
    unsupported id (e.g. the `FORMS` id of an unpromoted frame form) makes `basm2` report the error and leave no `.O`.
    The bytes of the promoted forms are covered by T4.
*   **Tests to modify**:
    *   `src/tests/test_basm2_forms.py :: Basm2FormsTests.test_mv_follows_the_forms_and_every_entry_fits` — the table
        gains the `mov pp, 0xHHHH` entry after the `.mv` entry, so its expected total length and "`.mv` is the last
        entry" change (D-5). It must still check the `.mv` entry's layout at its index, and that every entry fits.
    *   `src/tests/e2e_areas.py :: MODULE_AREA` — additive: register the new e2e module (area `bcc64`).

### T4 — E2E agreement: BASM vs `bc81asmc --cpu bc8186`

*   **Goal**: the agreement triangle is closed. CPU↔`bc81asmc` exists already (`bc81asmc_opcode_agreement_tests.py`,
    `bc8186_cases`). This task adds BASM↔`bc81asmc` for every form in the generated table and for the `mov pp` forms,
    plus BASM's rejections.
*   **Depends on**: `T2`, `T3`, `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_basm_obj.py` (`BasmObjMixin.assemble`, `up_to_end`; its `oracle` runs without
    `--cpu`), `src/tests/test_e2e_basm_obj_forms_all.py` (generated source from `FORMS`), `src/tests/test_e2e_basm_parse.py`
    (`form_line`), `src/tests/test_e2e_basm_errors.py` / `test_e2e_basm_af_pairs.py` (error-session patterns),
    `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   a new e2e module (area `bcc64`) builds its source **from `FORMS` filtered by the promoted list**, so a newly
        promoted form is covered automatically. It covers every data register and pair each form takes, offsets
        `+0x00`, `-0x00`, `+0x7f`, `-0x7f` and a mid value, and every `mov xsxi, pp` pair. It adds `mov pp, :label`
        (forward and backward label) and `mov pp, 0xHHHH` for each BASM pair (`af` included). It also adds a
        **record-boundary case**: sources where the open CODE record holds 252 and 253 bytes before a
        `mov pp, 0xHHHH` and before a `mov pp, :label`, so a 4-byte unit split differently from the host's would
        show;
    *   `basm` + `basm2` on the BC64 give the same `.o` up to END as `bc81asmc --obj --cpu bc8186` on the host. The
        module brings its own host oracle with `--cpu bc8186` (it reuses the mixin's `assemble` by import and does
        **not** edit `test_e2e_basm_obj.py`);
    *   rejections, batched into as few sessions as the harness allows: `mov csci, #dsdi` → the base error; a long
        offset `#[xsxi+0x0005]`, a pair offset `#[xsxi+dsdi]`, an address form, a constant store, `mov csci, xsxi`, a
        `+0x80` offset → `bad operand` with no `.BAI` left;
    *   the module is mapped in `MODULE_AREA` (not `HAPPY`). It runs in the quick tier in reasonable time; it is not
        added to `SLOW` unless measured at ≥ 120 s.
*   **Tests expected**: e2e as above. No count pins.
*   **Tests to modify**: `src/tests/e2e_areas.py :: MODULE_AREA` — additive: register the new e2e module (area
    `bcc64`).

### T5 — `bc81asmc`: `mov pp, :label` and `mov pp, 0xHHHH`

*   **Goal**: the reference assembler accepts the new spelling with the same bytes, fixes and listing as `.mv`, under
    both CPUs. `.mv` keeps working until T8.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bc81asmc_grammar.py` (`mnemonic` order, `dMV`, `paramreg2`, `labelarg`, `imm16`,
    `mMOVri8`, `mMOVpx`, `mMOVra`, `framemem`), `src/bc81asmc/bc81asmc_ast.py` (`MV`, `foreign_names_in`),
    `src/bc81asmc/bc81asmc_obj.py` (HILO), `src/bc81asmc/bc81asmc.py` (CPU guard, label-use counting),
    `src/bc81asmc/bc81asmc_listing.py`.
*   **Definition of Done**:
    *   `mov pp, :label` gives the `.mv` bytes, the `HILO` fix in `--obj` and one 4-byte listing row. The pairs are the
        ones `.mv` takes; `esei`/`xsxi` work only with `--cpu bc8186` and are rejected on bc8183 with the existing
        guard message;
    *   `mov pp, 0xHHHH` (the `imm16` operand) gives `mov hi, 0xHH` + `mov lo, 0xLL` as one 4-byte unit, with no fix;
    *   both expansions take the registers from the parsed `RegisterPair.regs`, so `af` (and every one-letter first
        register) encodes. The shared emitter also fixes `.mv af` for as long as `.mv` exists;
    *   both work under `--cpu bc8183`. All existing `mov` forms (register, memory, frame, `mov pp, xsxi`,
        `mov pp, [xsxi+o]`) parse and encode as before. The whole `bc81asmc` unit suite passes unchanged.
*   **Tests expected**: unit (new module in `src/bc81asmc/tests/`). The tests compare against **explicit
    `mov hi, 0xHH` / `mov lo, 0xLL` lines or expected bytes, never against `.mv` text**, so they stay valid after T8:
    each pair including `af` (= `mov a, …` + `mov f, …`), forward and backward labels, `.def` names and labels at 0;
    the object fix kind and placeholders; the listing row; the bc8183 guard for `esei`/`xsxi`; the constant form for
    every pair (and a defined name); the parse precedence of every other `mov` form (a few representative lines per
    form family).
*   **Tests to modify**: None.

### T6 — BASM measurement script

*   **Goal**: one command measures BASM's sizes and pass speeds on any built tree, so "before" (master) and "after"
    (branch) come from the same method.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/baseline.py` (sessions, the difference method, `BaselineError`, table output),
    `scripts/measurements/experiment_a.py`, `scripts/tests/test_baseline.py` (test style), `src/basm.bddmanifest`,
    `src/tests/test_e2e_basm_obj_runtime.py` (how BASM assembles `runtime.basm` on the machine).
*   **Definition of Done**:
    *   `scripts/measurements/basm_passes.py [--root PATH]` (default: this repo) needs a built tree. It reports the
        linked `BASM.PRG` / `BASM2.PRG` sizes and the room to 32,640 bytes, and the guest instructions and native
        seconds of `basm` and `basm2` on the tree's own `src/bc/runtime.basm` (each minus a boot-and-`exit` session on
        the same discs), as a Markdown table. It works on temp copies and never writes the tree;
    *   an unfinished session exits 1 with no table (§2.4). The docstring cites where the numbers are recorded
        (`docs/06-bcc64.md`);
    *   it runs on the current master tree (so it can take the "before" numbers).
*   **Tests expected**: unit (`scripts/tests/`, new module): the table formatting, the difference arithmetic, the
    failure rules on fake session results (no emulator run in the unit test).
*   **Tests to modify**: None.

### T7 — Rename `.mv` in every source and template (byte-identical)

*   **Goal**: no hand-written `.basm`, no `bc` template and no BCC3 comment uses `.mv`, and the build output is
    byte-identical.
*   **Depends on**: `T2` (BASM must accept `mov pp, :label` for the BASM e2e that assemble the renamed sources),
    `T5` (`bc81asmc` must accept it)
*   **Complexity**: `Medium`
*   **Pointers**: the 14 `.basm` files of §2.3; `src/bc/bc_ast.py` (entry stub, flat stub), `src/bc/bc_ir.py`
    (`LDS`, `LDSD`); `src/bcc64/bcc3code.b` (`bcc3_mv` comments); the test comparing `src/bc/bc8186/bdioa.basm` with
    `src/bdos/bdioa.basm` section by section (rename both alike); `scripts/measurements/generated.py` (the
    "constants / addresses" classifier).
*   **Definition of Done**:
    *   every `.mv` line (and comment) in the tracked `.basm` files becomes `mov pp, :label`, and the `bc` templates emit
        `mov csci|dsdi, :label`. BCC3's comments say `mov pp, :label`. Line lengths stay ≤ 80 and the line endings are
        kept;
    *   **isolated byte-identity proof** (§2.4, comparison 1): a full build of the task's base commit and of its
        result, from `git archive` exports, gives the same SHA-256 for every binary output, including `build/asm/*`
        and all five discs. `src/bc/bc8186/*.basm` (with `--cpu bc8186`) and `src/bc81asmc/examples/*.basm` give
        identical objects before and after. The commands and the result (file count, "0 differences") go in the task
        notes for the PR;
    *   `scripts/measurements/generated.py` counts `mov pp, :label` and `mov pp, 0xHHHH` (pair constants) as
        "constants / addresses", as it counted `.mv`;
    *   the grep is scoped to what this task migrates. `git grep -nE '\.mv\b'` over the tracked `*.basm`, `src/bc/*.py`
        and `src/bcc64/bcc3*.b` finds nothing. BASM's own `basm.b`/`basm.h` and `bc81asmc` still name `.mv` until
        T8;
    *   the bc unit suite passes with only the listed tests changed. Quick-tier e2e of the changed areas passes.
*   **Tests expected**: no new behaviour; the identity proof is the check. A unit test that the `LDS`/`LDSD` templates
    and the entry stub assemble to the same bytes as before is welcome (new test).
*   **Tests to modify** (all: the asserted text is the `bc` output, which AC 3 deliberately changes from `.mv` to
    `mov`):
    *   `src/bc/tests/bc_codegen_tests.py :: TestExpressions.test_non_commutative_string_right_operand_loads_dsdi_directly`,
        `test_const_right_operand_does_not_leak_dsdi_hint`, `test_unary_peek_of_string_loads_label_into_dsdi`,
        `test_string_constant_goes_to_data_segment` — expected `bc` output text (AC 3)
    *   `src/bc/tests/bc_condition_tests.py :: TestConditionImmediateForm.test_string_constant_loads_dsdi_and_uses_register_form`
        — expected output text (AC 3)
    *   `src/bc/tests/bc_cpu8186_tests.py :: ProgramTextTests.test_the_entry_sets_xsxi_and_pushes_nothing` — looks
        up the entry line by its `.mv` text (AC 3)
    *   `src/bc/tests/bc_ir_ops_tests.py :: TemplateTests.test_other_templates` — `LDS`/`LDSD` template text (AC 3)
    *   `src/bc/tests/bc_obj_tests.py :: ObjTests.test_stub_and_cells_head_main_section_with_heap_symbol` — entry
        stub text (AC 3)

### T8 — Remove `.mv` from both assemblers; move the tests

*   **Goal**: `.mv` is an error in BASM and in `bc81asmc`. Every test that wrote `.mv` as input writes `mov pp`, and
    each assembler has a test that `.mv` is rejected.
*   **Depends on**: `T4`, `T7`
*   **Complexity**: `Medium`
*   **Amended in**: `A1` (`Tests to modify` completed; the BASM mnemonic-list consequences spelled out). Partial
    state at A1: the `bc81asmc` half is in the tree (`dMV` removed; the `MV` node kept, §2.2). The BASM half and the
    test moves are still to do.
*   **Pointers**: `src/bc81asmc/bc81asmc_grammar.py` (`dMV`, `directive`), `bc81asmc_ast.py` (`MV.__str__` and the
    comments), `bc81asmc_obj.py`, `bc81asmc.py` (comments); `src/bcc64/basm.b` (mnemonic list of `basm_line`, the
    group-start string and hand entries of `basm_match`, the directive comment), `basm.h` (`BASM_MN_*` defines, form
    table comment), `basm2.b`, `basm2.h` (comments); the test files below.
*   **Definition of Done**:
    *   `bc81asmc` has no `.mv` directive: a `.mv` line is a parse error. `mov pp` (T5) is the only spelling. The
        `MV` node stays (a protected test builds it, §2.2), prints `MOV`, and the comments say `mov pp, :label`;
    *   BASM has no `.mv` mnemonic: `unknown mnemonic: .mv`. As §2.4 says, the later mnemonics move up one place, and
        the group-start string, the hand entries' mnemonic letters and the `BASM_MN_*` defines follow. The `.mv`
        mnemonic's hand entry goes. The directive indexes and kinds and the `mov pp` entries (index of kind 0x82,
        shapes `Y L` / `Y W`) are unchanged. The unchanged `test_basmi_forms.py`, `test_basm2_forms.py` (as T3 left
        it) and the other tests of `test_basm_pass1_tables.py` (group starts, hand entries, generated shapes) still
        pass. BASM.PRG still fits;
    *   each listed test is rewritten to the `mov pp` spelling with its intent kept. Where T5 already added the same
        check for `mov pp`, the old `.mv` test becomes the "`.mv` is an error" check rather than a duplicate. New tests:
        `.mv` rejected by `bc81asmc` (unit) and by BASM (in an existing-pattern e2e error session, or in T4's module if
        that is where error sessions live; registered in `MODULE_AREA` if new);
    *   **byte-identity against master** (§2.4, comparison 2): `origin/master` (`b36a91b`) vs this task's result. Every
        binary is identical except BASM.PRG, BASM2.PRG, their `build/asm` objects and `basm.bdd`, which are listed by
        name in the task notes for the PR;
    *   final grep: `git grep -nE '\.mv\b' -- '*.basm' '*.b' '*.h' 'src/bc/*.py' 'src/bc81asmc/*.py' ':!*/tests/*'`
        finds nothing. Only the intentional negative tests under `tests/` still write `.mv`;
    *   unit suites green; quick-tier e2e of `--changed origin/master` and all listed e2e modules whole pass.
*   **Tests expected**: as above. No test parses docs.
*   **Tests to modify** (all: the test feeds `.mv` as assembler input, which AC 3 makes an error; rewritten to
    `mov pp, :label` / `mov pp, 0xHHHH`, or turned into the `.mv`-is-an-error check):
    *   `src/bc/tests/bc_dce_tests.py :: FunctionSelectionTests.test_function_kept_via_label_defined_in_its_asm`,
        `test_function_kept_via_def_in_its_asm`, `test_output_assembles` — `asm ".mv …"` input (AC 3)
    *   `src/bc/tests/bc_runtime_tests.py :: RuntimeFragmentTests.test_data_labels_only_when_referenced`,
        `RuntimeAssemblyTests.test_outputs_assemble` — `asm ".mv …"` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py :: ReferenceBytesTests.test_mv_takes_a_bc8186_pair`,
        `RegisterGuardTests.test_each_bc8186_name_in_an_old_form_is_rejected_on_bc8183`, `MixedSpellingTests` (its
        class-level case data), `MixedSpellingTests.test_mv_with_a_mixed_spelling_is_rejected_on_both_cpus`,
        `MixedSpellingTests.test_mv_with_xsxi_is_accepted_on_bc8186_and_rejected_on_bc8183` — `.mv` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_compile_diag_tests.py :: TestUndefinedLabels.test_all_undefined_labels_reported_sorted`,
        `TestZeroAddress.test_def_zero_resolves` — `.mv` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_cpu_guard_tests.py :: TestGuard.test_mv_line_is_an_instruction_line` — `.mv` input
        (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_diag_tests.py :: TestSourcePositions.test_label_reference_columns_per_form` —
        `.mv` input and columns (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_emit_tests.py :: TestLabelsAbsolute.test_mv_expands_to_two_mov_imm8`,
        `TestLabelsAbsolute.test_mv_backward_label`, `TestAddressZeroTargets.test_def_zero_via_mv`,
        `TestAddressZeroTargets.test_label_at_zero_via_mv`, `TestDirectives.test_def_used_with_mv`,
        `TestLabelOnlyLines.test_backward_forms_equal_labelled_instruction`, `TestLabelOnlyLines.test_mv_forward_and_backward`
        — `.mv` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_leading_underscore_tests.py :: TestGrammar.test_underscore_starts_label_and_directives`,
        `TestFlatUnderscore.test_label_and_reference_same_bytes_as_plain_name`,
        `TestFlatUnderscore.test_def_and_global_and_extern_accepted_in_flat_mode`, `TestObjectUnderscore` (its
        class-level source data), `TestObjectUnderscore.test_undefined_underscore_reference_is_an_error` — `.mv` input
        (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_listing_tests.py :: TestListing.test_mv_is_one_row_of_four_bytes` — `.mv` input and
        listing source column (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_obj_cli_tests.py :: SOURCE` (module constant; every test using it) — `.mv` input
        (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: HELLO_BASM`, `MULTI` (module constants; every test using them),
        `TestFixKinds.test_mv_is_hilo`, `TestSectionsAndSymbols.test_local_def_resolved_in_place`,
        `TestTwoPass.test_label_with_an_absolute_reference_has_label_record`,
        `TestTwoPass.test_org_file_absolute_and_relative_references_filled`,
        `TestTwoPass.test_declarations_after_use_give_the_same_object` — `.mv` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_part_tests.py :: FLAT_PART`, `OBJ_PART` (module constants; every test using them) —
        `.mv` input (AC 3)
    *   `src/bc81asmc/tests/bc81asmc_tests.py :: TestGrammar.test_directive_mv` — asserts `.mv` parses; becomes `mov pp`
        parsing / `.mv` rejected (AC 3)
    *   `src/tests/test_blink.py :: HELLO_MAIN` (module constant; every test using it) — `.mv` input (AC 3)
    *   `src/tests/test_blink_rom.py :: ROM_MAIN`, `ROM_MODULE` (module constants; every test using them) — `.mv` input
        (AC 3)
    *   `src/tests/test_e2e_basm_obj.py :: RELOC`, `MOD2`, `ABSF`, `ANYORD`, `ORGL` (module constants; every test using
        them) — `.mv` input (AC 3)
    *   `src/tests/test_e2e_basm_obj_addr.py :: ADDRS` (module constant; every test using it) — `.mv` input (AC 3)
    *   `src/tests/test_e2e_basm_obj_fixkinds.py :: FIXES` (module constant, and the module docstring; every test using
        it) — `.mv` input (AC 3)
    *   `src/tests/test_e2e_basm_parse.py :: BasmParseTests.test_directives_labels_defines_includes_and_comments` —
        `.mv` input; the expected record stays kind 0x82 (D-5) (AC 3)
    *   `src/tests/test_e2e_basm_parts.py :: PART1` (module constant; every test using it) — `.mv` input (AC 3)
    *   `src/tests/test_e2e_basm_workflow.py :: HELLO_LINES` (module constant; every test using it) — `.mv` input (AC 3)
    *   `src/tests/test_e2e_blink.py :: HELLO` (module constant; every test using it) — `.mv` input (AC 3)
    *   `src/tests/e2e_areas.py :: MODULE_AREA` — additive, only if this task adds a new e2e module
    *   *(A1)* `src/tests/test_basm_pass1_tables.py :: BasmPass1TableTests.test_mov_pp_label_and_constant_are_mov_entries_with_the_mv_index`,
        plus the module docstring and the `FORMS_IN_TABLE` comment, which describe `.mv` as a mnemonic with its own
        entry. The test looks up `.mv` in BASM's mnemonic list and asserts the `.mv` entry. AC 3 removes `.mv` from that
        list (final grep over `basm.b`/`basm.h`). Its intent is kept: `mov pp, :label` and `mov pp, 0xHHHH` are
        entries of the `mov` group with the index of kind 0x82 (shapes `Y L` / `Y W`). The `.mv`-entry assertion
        becomes "`.mv` is not one of BASM's mnemonics". The other tests of the module are not changed (AC 3)
    *   *(A1)* `src/bc81asmc/tests/bc81asmc_mov_pp_tests.py :: TestOtherMovFormsUnchanged.test_mv_still_works` — T5's
        check that `.mv` (including `.mv af`) still gives the `mov pp` bytes until T8. AC 3 makes `.mv` an error, so it
        becomes the `bc81asmc` "`.mv` is rejected" check (or is removed if that check lives elsewhere). The `af` bytes
        stay covered by the module's `mov af, …` tests (AC 3)
*   **Checked at A1, not to be modified** (they keep passing as they are; any edit is a test-guard violation):
    `src/tests/test_basm2_forms.py` (it parses only the layout literal, and the kind-0x82 entry stays; its `.mv` hits
    are a docstring and a comment, and the final grep excludes `*/tests/*`); `src/tests/test_basmi_forms.py`;
    `src/tests/test_e2e_basm_frame.py` (docstring only); `src/tests/test_e2e_basm2_forms_generated.py` (`BAI_D_MV` is
    the kind); `src/tests/test_e2e_basm_parse.py` except its listed test (`D_MV = 0x82` is the kind);
    `src/bc81asmc/tests/bc81asmc_bc8186_tests.py :: MixedSpellingTests.test_the_guard_checks_the_parsed_registers_of_a_pair_operand`
    (it builds the `MV` node, which stays). Comments in `basm2.b`/`basm2.h` may be reworded freely. The layout
    literal stays byte-for-byte.

### T9 — Docs and decision records

*   **Goal**: the reference pages describe the end state. `docs/02-assembler.md` and `docs/06-bcc64.md` (AC 4)
    describe it fully, and the other pages that teach `.mv` as current syntax are updated.
*   **Depends on**: `T8`
*   **Complexity**: `Low`
*   **Pointers**: `docs/02-assembler.md` (directive table, the label-address idiom, the fix-kind tables, listing note
    "longest instruction (`.mv`)", the bc8186 section, error table, version line); `docs/06-bcc64.md` (BASM section,
    `.BAI` kinds list, a new "bc8186 forms and the generated table" subsection); `docs/03-compiler.md` (`LDS`/`LDSD`,
    references); `docs/04-bcos.md`; `docs/07-toolchain-design.md`; `src/bc81asmc/bcOS/CLAUDE.md`;
    `src/bcc64/CLAUDE.md` (the generated parts, the regenerate command); `src/bc/grammar.txt`, `bc/grammar.txt`;
    `docs/specs/memory/design-decisions.md` (A18, C32, a G21 pointer); `docs/analysis/08-roadmap.md` row 1.3 (status).
*   **Definition of Done**: `02-assembler.md` documents `mov pp, :label` / `mov pp, 0xHHHH` in place of `.mv`, says
    `.mv` was removed (#300), and updates the examples and fix-kind rows. `06-bcc64.md` documents the promoted forms
    BASM takes, the generated parts and `basmtab.py` (regenerate + `--check`), the base error, the unpromoted forms as
    `bad operand`, `mov pp` in the `.BAI` (kind 0x82, REF for the label and VALUE for the constant, one 4-byte unit)
    and the D-10 leniency (PRE expands defines before BASM parses). The other pages no longer
    teach `.mv` as current. History (CHANGELOG, plans, analysis results) is left as it is. A18 and C32 are recorded with
    Purpose/Rationale/Usage/Trade-offs, and D-1's deviation and D-3's follow-up are stated in C32. The roadmap row 1.3
    says what was done and what was not promoted. Measurement numbers are left to T10.
*   **Tests expected**: none (no doc-parsing tests, owner rule).
*   **Tests to modify**: None.

### T10 — Record sizes and pass speeds

*   **Goal**: AC 2: BASM pass 1 still fits, and the sizes and pass speeds before and after are recorded.
*   **Depends on**: `T3`, `T6`, `T9`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/measurements/basm_passes.py` (T6), `scripts/code_size.py`, `src/bc/code_size.csv`,
    `docs/06-bcc64.md` (BASM size section), `src/bcc64/CLAUDE.md` ("BASM.PRG has … bytes of room left").
*   **Definition of Done**: "before" from a scratch `git archive` build of `origin/master` (`b36a91b`) and "after" from
    the branch, both with T6's script. A table in `docs/06-bcc64.md` (sizes, room, pass 1/pass 2 instructions and
    seconds, before/after, the commits). The `src/bcc64/CLAUDE.md` room line is updated for BASM.PRG and BASM2.PRG.
    `python3 scripts/code_size.py --record` is run once and appends every changed row (D-8). Size changes are allowed
    only in the BASM rows. Hash-only ("code") rows of flat programs and modules from the renamed templates are
    expected and recorded. A size change in any other row is a defect to report. The table and the count of hash-only
    rows go in the task notes for the PR body.
*   **Tests expected**: none new.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` is green. This covers the ISA tests, the new generator
    currency test, the unchanged `test_basmi_forms.py`, `test_basm2_forms.py` (only its listed test changed by T3),
    `test_basm_pass1_tables.py` (only its listed `mov pp` test changed by T8, A1), and the `bc81asmc`, `bc` and
    `scripts/tests` suites. `cd src && python3 basmtab.py --check` exits 0.
*   **E2E (owner rule, no full suite)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`,
    plus the story's new e2e modules and every e2e module listed in T8 run whole (`--area bcc64` modules by id).
*   **Byte-identity (AC 3)**: T7's isolated compare shows 0 binary differences. T8's compare against master shows
    differences only in BASM.PRG, BASM2.PRG, their `build/asm` objects and `basm.bdd`.
    `git grep -nE '\.mv\b' -- '*.basm' '*.b' '*.h' 'src/bc/*.py' 'src/bc81asmc/*.py' ':!*/tests/*'` finds nothing. `.mv`
    is rejected by both assemblers (tests).
*   **Agreement (AC 1)**: T4's module passes. BASM's `.o` equals `bc81asmc --obj --cpu bc8186` for every generated
    form and the `mov pp` forms. CPU↔`bc81asmc` is held by the existing `bc81asmc_opcode_agreement_tests.py`.
*   **Fit and numbers (AC 2)**: `./buildasm` links BASM.PRG (code below `#heap 0xe000`, ≤ 32,640 B). T10's table is in
    `docs/06-bcc64.md` and the PR.
*   **Docs (AC 4)**: `docs/02-assembler.md` and `docs/06-bcc64.md` are updated (T9).
*   **PR**: a "Deviation from the issue body" section (D-1), a "Follow-up" line (D-3: the whole encoder), the identity
    proof and the size/speed table.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story; internal contracts (FORMS indexes, FRAME_* names, `.mv` grammar, `.BAI` kinds) checked in the tree at `b36a91b` |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal; pointers in §2.2/§2.3 name files and symbols |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | No assumption affects correctness; the conservative readings are Decisions D-1, D-3, D-6 with their sources |
| No unresolved Open Questions (for `FINAL`) | Yes | §3.2 empty |
| Each Decision states a single committed approach | Yes | D-1 to D-10 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1–T10, `Depends on` set; each has `Tests to modify` |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | No toggle, no infrastructure |

**Self-review note**: The main judgment calls are D-1 and D-3. D-1 is the M5 re-scope: E3 short and `mov xsxi, pp`
only, with `mov pp, xsxi` left out because M5 names only `mov xsxi, pp`. D-3 is the table for one family, with the
bc8183 encoder still hand-written. Both are recorded as deviations to flag in the PR. The riskiest implementation
points are BASM pass 1's 6 KB budget (T2, High) and the pass 2 id collision between `.mv`'s internal index
`BAI_FORMS` (67) and `FORMS` id 67 (`mov.frame_load8.short`) (T3). The design keeps `test_basmi_forms.py`
unmodified on purpose: there are no `BAI_F_*` defines for the promoted forms, and the generated parts carry their ids.
`test_basm2_forms.py` changes in one listed test only, because of the appended `mov pp, 0xHHHH` entry. Any other change
to those tests needs a plan amendment. The rename is proven twice: T7's base against T7's result (all identical),
and master against the final state (T8; only the BASM programs and `basm.bdd` differ).
Cross-family review: 9 accepted, 0 rejected
A1 re-check (T8 `Tests to modify`): every test line that writes `.mv` was mapped to its test (grep over `src/tests`,
`src/bc/tests`, `src/bc81asmc/tests`, `scripts/tests`, `src/bc64/tests`), along with every test that parses BASM's
sources. Two tests added by T2 and T5 were missing, and they are now listed. The tests that only name kind 0x82 or
parse the pass 2 layout literal were checked and are marked "not to be modified". No AC changes, no new open question.

---

## 7. Amendment Log

| Rev | Request (kind, from) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | test-conflict (T8): `test_basm_pass1_tables.py :: test_mov_pp_label_and_constant_are_mov_entries_with_the_mv_index` needs `.mv` in BASM's mnemonic list, which AC 3 removes | **Accepted.** Checked in the tree: the test calls `names.index(".mv")` and asserts the `.mv` mnemonic's hand entry. AC 3 (`.mv` an error, final grep over `basm.b`/`basm.h`) deliberately removes both. Keeping `.mv` in the list would contradict AC 3. The test's intent (the `mov pp` entries carry kind 0x82's index) is kept. The full re-check also found `bc81asmc_mov_pp_tests.py :: TestOtherMovFormsUnchanged.test_mv_still_works` (T5, asserts `.mv` still works), which AC 3 also changes. `test_basm2_forms.py` needs no change (layout literal only, kind-0x82 entry kept). | §2.2: two facts (tests that read `.mv` from BASM's sources; the `MV` node stays). §2.4: the mnemonic-list consequences of removing `.mv`. T8 amended: pointers, DoD, two `Tests to modify` entries, a "checked, not to be modified" list. §5 unit line. §6 note. |
