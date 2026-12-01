# BASM: Assembler Running on the BC64 (.BAS to .o) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A5`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: Phases 0 and 1 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`) are done. The host
    assembler writes BOF v1 objects (`bc81asmc --obj`, A14, #115), the runtime is one assembly module
    (`src/bc/runtime.basm`, C11, #116), `blink.py` links objects (G17, #117), and the shared B modules RDR, PRE and BOFW
    exist in `src/bcc64/` (C12, #118). Nothing assembles on the BC64 itself yet. Roadmap step 37 is this issue.
*   **Goal**: an assembler written in B that runs on the BC64, reads an assembly source `NAME.BAS` (texted or plain) and
    writes `NAME.O` with exactly the bytes `bc81asmc --obj` writes for the same source.
*   **In scope**: the BASM programs, their build, a disc that carries them, e2e tests for every AC, the size and memory
    measurements, the user docs (`docs/05-bdos.md`) and the internals (`docs/06-bcc64.md`), one design decision.
*   **Out of scope**: BLINK on the BC64, the compiler passes, `bdio_chain` (phase 5: one command running both passes),
    adding the new disc to the release zip, `.assert` evaluation (see D4).

### 1.1 Technical Summary

*   **Touched areas**: `src/bcc64/` (new programs `basm.b`, `basm2.b` and their headers), the build scripts
    (`src/buildapps` or a new step called by it, `src/makedisc`), a new disc manifest `src/asm.bddmanifest`,
    `src/bc/runtime.basm` (comment lines only), `src/tests/` (new e2e modules, area `bcc64`), `scripts/code_size.py`
    (if programs in `src/bcc64` are not picked up already), docs.
*   **New patterns**: the first multi-pass BC64 tool. Pass 1 writes a binary intermediate file that pass 2 reads, the
    same shape as the planned `bcc`/`bcc2`/`bcc3` (doc 07 "Which disc holds what").
*   **Infrastructure changes**: a third disc image `asm.bdd` built by `./makedisc` (ignored like the others).
*   **End-state observable behaviour**: on the emulator, `basm b:prog` then `basm2 b:prog` turn `PROG.BAS` into
    `PROG.O`; `blink.py` links it on the host and the program runs. Errors print `NAME.EXT:line: error: text`, stop at
    the first, and leave no unfinished output file.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bcc64/` BC64 toolchain (C12) | repo owner (bcichonski) |
| `bc81asmc --obj` (oracle, A14) | repo owner |
| bdos / disc manifests | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  SRC["NAME.BAS (+ .H headers)"] --> P1
  subgraph P1["BASM.PRG (pass 1: parse)"]
    RDR --> PRE --> PARSE["line parser + form table"]
  end
  P1 -->|"NAME.BAI (intermediate)"| P2
  subgraph P2["BASM2.PRG (pass 2: encode)"]
    IRR["BAI reader"] --> ENC["encoder + name table"] --> BOFW
  end
  P2 --> OBJ["NAME.O (BOF v1)"]
  OBJ --> BLINK["blink.py (host)"] --> PRG["NAME.PRG"]
  ORACLE["bc81asmc --obj (host)"] -. "byte-identical" .- OBJ
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as user (B>)
  participant B1 as BASM.PRG
  participant B2 as BASM2.PRG
  U->>B1: basm b:prog
  B1->>B1: PRE lines (includes, defines, #link) → parse each line → choose form
  B1->>U: PROG.BAI written on B
  U->>B2: basm2 b:prog
  B2->>B2: read records → classify names, number labels → encode bytes + fixes → BOFW records
  B2->>U: PROG.O written on B, PROG.BAI deleted
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

**Source Conflict Log**

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Back references | Issue: "backward references get final values" | A14 / `bc81asmc_obj.py`: with `--obj` **every** label reference is a fix, only a local `.def` is patched in place | Following the issue text breaks AC 1 (byte identity) | Follow A14 (AC 1 wins). Only local `.def` values are resolved in place. Flag in the PR as a deviation from the issue's design text, not from an AC. |
| One program | Issue/doc 07: one program of 25–30 KB, split "if it doesn't fit" | Measured 2026-11-30: `std`+`bdosh`+RDR+PRE+BOFW alone (`shared_modules_ac1_prog.b`) is 26,677 bytes; RDR+PRE program 18,664; BOFW program 13,467 | One program cannot fit 32,640 bytes once parser and encoder are added | Two programs, D1. This is the issue's own fallback. |
| Error format | Issue: `FILE.EXT:line message` | C12 modules print `NAME.EXT:line: error: text` | Format detail | Use the C12 format (already printed by RDR/PRE/BOFW; one format for the whole tool). |
| Long lines | RDR: a line over 80 characters is an error | `src/bc/runtime.basm` has comment lines up to 126 characters (all code parts ≤ 80) | runtime.basm cannot be read on the BC64 as it is | Rewrap the long comment lines of `runtime.basm` (comments only, D7). |
| Directive list | Issue lists `.org .db .mv .def .global .extern .sect` | bc81asmc also has `.assert` | — | `.assert` is skipped with a warning (D4); bytes are unaffected, asserts emit nothing. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bc81asmc_obj.py`, `src/bof.py` | The oracle: name classes, local label numbering, record order, fix kinds, placeholder bytes. BASM must reproduce it. | Reference |
| `src/bc81asmc/bc81asmc_grammar.py`, `bc81asmc_ast.py`, `src/bc8183_isa.py` (`FORMS`, 67 forms) | The syntax and the encodings BASM copies (operand shapes, pair rules A7/A8, `out #r` A11, register numbers E15, shift forms). | Reference |
| `docs/02-assembler.md` (syntax, `--obj` sections) | User-level statement of the rules above. | Reference |
| `src/bcc64/rdr.b`, `pre.b`, `bofw.b` + headers, `src/bcc64/CLAUDE.md`, `docs/06-bcc64.md` | Shared modules BASM uses; contracts and include order. | Reference (fix a module only if a real bug is found, with a test) |
| `src/bdos/bdosargs.b`, `bdostools.b`, `bdosh.h` (`bdio_fdelete`) | `[d:]name` argument parsing, catalog names, deleting a file. | Reference |
| `src/bcc64/basm.b` (+ `basm.h`) | Pass 1 program. | New |
| `src/bcc64/basm2.b` (+ `basm2.h`) | Pass 2 program. | New |
| `src/bcc64/basmi.b` + `basmi.h` (shared module, A1) | The `.BAI` format: record kinds, layout and form ids in `basmi.h`, and the record write/read helpers both programs use in `basmi.b` (a real module, so the C12 header rules of `src/tests/test_bcc64_headers.py` hold). | New |
| `src/buildapps` / `src/makedisc` / new `src/asm.bddmanifest` | Build BASM.PRG / BASM2.PRG (host `bc` resolves includes relative to the main file, so the bdos and bcc64 sources must be compiled from one folder, as the e2e tests do) and make `asm.bdd`. | Change / New |
| `src/bc/runtime.basm` | Long comment lines rewrapped to ≤ 80 characters. | Change (comments only) |
| `src/tests/e2e_areas.py` | Register every new e2e module in area `bcc64`; pick one happy-tier test. | Change |
| `src/tests/test_e2e_basm_*.py` (new), goldens in `src/bc64/testdata/e2e/` | The AC e2e tests. | New |
| `scripts/code_size.py`, `src/bc/code_size.csv` | Size rows for the two programs (append-only, metrics only). | Change if needed / record |
| `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/specs/memory/design-decisions.md`, `src/bcc64/CLAUDE.md` | Command docs, internals, sizes, decision C13. | Change |

### 2.4 Key Algorithms & Behaviour

**Commands.** `basm [d:]name` reads `NAME.BAS` from drive `d` (default: the active drive) and writes `NAME.BAI` on the
same drive. `basm2 [d:]name` reads `NAME.BAI` and writes `NAME.O` on the same drive, then deletes `NAME.BAI`. An
extension given by the user is ignored/replaced the way other bdos tools do it (agent: follow `bdosargs.b` conventions).
No argument prints a usage text. Both are silent on success apart from warnings.

**Pass 1 (BASM.PRG) — parse.** Drives PRE line by line (`pre_next`), so `#include`, `#define` and `#link` behave exactly
as documented for PRE (search drive of the main file, then A; 3 levels). For each line:
*   `PRE_EV_LINK` → a NEED record for the name (upper case) at that position.
*   `#code`/`#heap`/`#codelimit` events → an ADDR record (kind and value) at that position (Amended in: A3: since #121,
    A15, `bc81asmc --obj` writes them as `ad` records).
*   In an included file (depth > 1) the line is a B-header line: blank, `//` comment, or a `byte`/`word` prototype is
    skipped; anything else is an error in that file at that line (02-assembler rule).
*   In the main file: strip the `;` comment (not inside `'...'`), skip a blank/comment-only line (D6), split an optional
    `label:`, then the mnemonic or directive and its operands. Operands are parsed into typed items: 8-bit register,
    pair, 8-bit / 16-bit / 4-bit immediate (fixed digit counts as in 02-assembler; after PRE a defined name has already
    become its value and is sized by the operand, per A13), condition, `#r` port register, `:name` reference,
    `hi(:x)`/`lo(:x)`, string. The (mnemonic, operand shape) pair is looked up in BASM's form table, which yields the form
    id; no matching form → `bad operand` style error; unknown word → unknown mnemonic error.
*   Directives: `.org` (only before any code/label/`.sect`/`.global`/`.extern`, otherwise error, A9/A14), `.db`, `.mv`,
    `.def`, `.global`, `.extern`, `.sect`; `.assert` → warning, nothing written (D4).
*   Each statement becomes one `.BAI` record carrying its source position (file + line), the optional label, the form id
    or directive kind, and the operand values with names as text. The exact binary layout is the agent's (T1), fixed in
    one shared header.

**Pass 2 (BASM2.PRG) — encode, in one read of `.BAI`.** It reproduces `bc81asmc_obj.compile_object` for a valid source:
*   **Name classes** fixed at first sight (A14): `.global` → global label (GLOBL at definition) or exported constant
    (ABS at the `.def`); `.extern` → EXTRN at first use; `.def` without `.global` → local constant, resolved in place;
    any other name → local label, numbered 0, 1, 2 … per module in order of first appearance (reference or definition).
    EXTRN symbol numbers count from 0 in order of first use; BOFW does not deduplicate, so pass 2 keeps the number per
    name. A global label used in its own module also goes through an EXTRN.
*   **Records per line, in the oracle's order**: NEED and ADDR records of that line in source order (A3), the section (`SECTSTAT` at `.sect` or the implicit
    module-named section at the first line with a label or bytes; `SECTABS` at the `.org` address for an `.org` file,
    named after the module), GLOBL/LABEL, ABS, EXTRN(s) in reference order, then the line's bytes as one BOFW unit with
    its fixes. An `.org` file with no labels/bytes still gets its `SECTABS` before END.
*   **Placeholders and fixes**: `cal :x`/`.db :x` → ABS16 with the 2-byte target (`k` or `0x8000|n`) in place;
    `jrx`/`clr` → REL15 likewise; `hi()` → HI8 `00`; `lo()`/`jmp t,:x` → LO8 `00`; `jmr` → REL7 `00`; `.mv` → HILO
    `00 .. 00` (02-assembler "References and fix kinds"). A local `.def` is patched in place exactly as the flat build
    does; a relative jump to a local `.def` is an error unless the file is an `.org` file.
*   **Module name**: the catalog name of the source without extension, trimmed (equals the host's upper-cased stem).
*   **End-of-file checks** (errors known only at the end, reported at the line of the first occurrence): a local label
    referenced but never defined → `undefined label ':x'`; `.global x` never defined; also the A14 order checks that the
    oracle makes (declaration after first use, `.global`+`.extern` on one name, defining an `.extern`, `.def` used before
    its `.def`, duplicate `.sect`, `.sect` in an `.org` file) — each error where it can be detected, first one stops.
*   **Errors**: the first error prints `NAME.EXT:line: error: text` (the file and line carried by the record), closes
    every handle and deletes the unfinished output file (`.BAI` in pass 1, `.O` in pass 2). Pass 2 then leaves `.BAI`
    in place (rerunnable). Message wording copies the bc81asmc message where one exists.

**Byte identity (AC 1)** is only promised for sources that `bc81asmc --obj` accepts and that fit BASM's limits
(lines ≤ 80 characters, include depth 3, 8+3 names). For an invalid source BASM reports the first error;
bc81asmc may report more.

**Memory.** Each program loads at `0x6000` (G2); code + its tables + contexts + data (PRE define table in pass 1,
name table in pass 2, BOFW context) + the CPU stack from `0xfffe` must fit. The agent places the data after the code
using `#heap`, and records the actual numbers (AC 4).

---

## 3. Key Decisions & Assumptions

*   **D1 — Two programs, split between parsing and encoding.** `BASM.PRG` = RDR + PRE + line/operand parser + form
    table; `BASM2.PRG` = `.BAI` reader + encoder + name table + BOFW. *Why*: measured on 2026-11-30, the libraries plus
    RDR+PRE+BOFW are already 26,677 of 32,640 bytes; split this way each pass starts from ~18.7 KB (RDR+PRE program) and
    ~13.5 KB (BOFW program). It is the issue's named fallback and matches the doc 07 pass model (`bcc`, `bcc2`, `bcc3`
    with the same argument). Overlays are rejected: blink has no overlay support. Recorded as decision **C16** (#121, #122 and #124 took C13–C15 on master; A3, A5).
*   **D2 — Choosing the form is pass 1's job; bytes are pass 2's.** All syntax errors (unknown mnemonic, bad operand,
    include not found) surface in pass 1, so the user fixes the source before running pass 2; pass 2 needs no text
    parser. The form table lives only in pass 1, the encoding (opcode byte(s) per form id + where each operand goes)
    only in pass 2.
*   **D3 — Coverage of every form by a generated all-forms source.** BASM's B tables are a necessary copy of the
    encoding (the issue: "BASM copies the final encoder"); G14's single source stays the Python ISA. The e2e test that
    proves byte identity generates its sample source from `bc8183_isa.FORMS` (one line per emitted form), so a form
    added on the host without BASM support fails the test.
*   **D4 — `.assert` is skipped with a warning in BASM** (`.assert not checked by basm`, wording the agent's). It emits
    no bytes, so `.o` identity holds; evaluating it would need the second read that A14 avoids. Not in the issue's
    directive list.
*   **D5 — `.BAI` lives next to the source and is deleted by a successful `basm2`.** The work disc is the space-critical
    one (doc 07).
*   **D6 — Blank lines are accepted** by BASM (texted produces them easily). They emit nothing, so they never change the
    `.o`. bc81asmc still rejects them; the byte-identity tests use sources without blank lines.
*   **D7 — `runtime.basm` comments are rewrapped to ≤ 80 characters** so that AC 1 can use the real file. Comment-only
    change: RUNTIME.O and every built `.btap` must be byte-identical to a build of the base commit.
    `code_size.py --check` cannot prove it: bc pastes the runtime comments into every program's `.basm`, so every sha
    changes while sizes stay equal; those sha-only rows are appended with `--record` (Amended in: A1).
*   **D8 — A new disc `asm.bdd`** (`src/asm.bddmanifest`: boot, catalog, `BDOS.SYS`, `BASM.PRG`, `BASM2.PRG`; it may
    also carry the shared `.h` headers that assembly sources include, e.g. `bdioh.h`), built by `./makedisc`, not
    committed (`*.bdd` ignored), not in the release zip (follow-up). Doc 07: "Only BASM goes on a separate assembler
    disc, used in drive A". The work disc is drive B.
*   **D9 — e2e cost.** New e2e modules are split so `--jobs` can run them in parallel, each module aiming at under ~2
    minutes, with one happy-tier test in `e2e_areas.py`. Emulator time per source line is measured in T1 and recorded.
*   **Assumption A1** — `bdio_fdelete` works on the drive the file is on when used through the same silent drive switch
    the modules use; T1 verifies it on the emulator. Low stakes: it is an existing bdos call used by `rm`.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Source extension | `.BAS` | issue | basm.b |
| Intermediate file | `NAME.BAI`, same drive as the source | D5 | basm.b / basm2.b |
| Object file | `NAME.O`, same drive as the source | issue, doc 07 | basm2.b |
| Program names | `BASM.PRG` (pass 1), `BASM2.PRG` (pass 2) | D1, doc 07 pass naming | asm.bddmanifest |
| Error line format | `NAME.EXT:line: error: text` / `warning:` | C12 modules | both programs |
| Error policy | stop at the first error, delete the unfinished output file | issue | both programs |
| Max source line | 80 characters (RDR), expanded 120 (PRE) | C12 | modules |
| Include depth | 3 (RDR) | C12 | modules |
| Byte identity reference | `bc81asmc --obj` | issue, A14 | e2e tests |
| Design decision id | **C16** | next free C id after #121 (C13), #122 (C14) and #124 (C15) merged (A3, A5) | design-decisions.md |
| e2e area | `bcc64` | C12 | e2e_areas.py |

### 3.2 Open Questions

No open questions. (Resolution attempts: the split is the issue's own fallback, now forced by measurement; error
format, directives, disc and pass naming resolved from C12, A14, doc 07 and 02-assembler; see §2.2 conflict log.)

---

## 4. Task Breakdown

Builds share the worktree's `os.bdd`/intermediates: tasks that build or run e2e must run one after another.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Skeletons, intermediate format, build and `asm.bdd` | — | `Medium` |
| `T2` | Pass 1: BASM.PRG parser | `T1` | `High` |
| `T3` | Pass 2: BASM2.PRG encoder and object writer | `T2` | `High` |
| `T4` | Byte-identity e2e: runtime.basm, sample modules, all forms | `T3` | `Medium` |
| `T5` | Workflow and error e2e: texted → basm → blink.py → run | `T3` | `Medium` |
| `T6` | Docs, decision C13, sizes and memory | `T4`, `T5` | `Low` |
| `T7` | `ad` records and `_` identifiers in BASM/BASM2 (A3) | `T6` | `High` |
| `T8` | Byte identity of the library `.basm` modules (A3) | `T7` | `Medium` |
| `T9` | Docs for A3 | `T8` | `Low` |
| `T10` | Library e2e after #123 and under load (A4) | `T9` | `Medium` |

### T1 — Skeletons, intermediate format, build and `asm.bdd`

*   **Goal**: both programs exist, build on the host, sit on `asm.bdd`, parse `[d:]name`, open/create/delete their
    files, and the `.BAI` format is fixed in one shared header. Sizes and the run-time cost per line are measured.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/*`, `src/bdos/bdosargs.b`, `src/buildapps`, `src/makedisc`, `src/utils.bddmanifest` (model
    for `asm.bddmanifest`), `src/ftool_mkdisc.py`, `scripts/code_size.py`, `src/tests/test_bcc64_headers.py`,
    `src/tests/e2e_areas.py`, `src/bc/runtime.basm` (D7).
*   **Definition of Done**:
    *   `src/bcc64/basm.b`, `src/bcc64/basm2.b` (+ `basm.h`, `basm2.h` per the C12 header rules) and the shared module
        `src/bcc64/basmi.b`/`basmi.h` that holds the `.BAI` format and its write/read helpers (A1); `./buildapps` (or a step it calls) builds `BASM.PRG`/`BASM2.PRG` from one staging folder; outputs
        ignored, `git status` clean after a build.
    *   `./makedisc` also builds `asm.bdd` from `src/asm.bddmanifest` (D8).
    *   No argument → usage; missing source → `file not found`-style error naming the file; `basm` on a trivial
        source writes a `.BAI`, `basm2` reads it and writes a valid empty-module `.O` (header, implicit section rules,
        END) and deletes the `.BAI` — enough to prove the plumbing; error path deletes the unfinished output (A1).
    *   `runtime.basm` long comment lines rewrapped (D7): RUNTIME.O and every built `.btap` byte-identical to the base
        build; the sha-only code_size rows appended with `--record` (A1).
    *   `scripts/code_size.py` measures the programs in `src/bcc64` (rows `bcc64/basm`, `bcc64/basm2`) (A1).
    *   Size of both programs recorded (code_size rows), with the remaining budget for T2/T3 stated in the progress
        notes. If either skeleton+libraries leaves less than ~8 KB for its own code, report it (that is a SPEC issue).
*   **Tests expected**: e2e (new module, area `bcc64`): usage text, missing-file error, trivial source round trip
    (`.O` read with `bof.read_records`). Unit: header rules still pass; e2e area map test passes; code_size tests pass.
*   **Tests to modify**: `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — the pinned module
    list grows by design with `basm`, `basm2` and `basmi` (D1, A1);
    `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_no_function_name_clashes_with_a_bdos_library` — exclude
    `main` from the comparison: it is every program's entry point, not a library function, and the bcc64 programs define
    it by design (D1, A2). The test keeps checking every other name.
*   **Note (A2)**: the other header rules apply to the programs too: `basm.b`/`basm2.b` start with `#include basm.h` /
    `#include basm2.h` as their first non-blank line (put `#code`/`#heap` after it), and hold no `#define`.
*   **Amended in**: A2

### T2 — Pass 1: BASM.PRG parser

*   **Goal**: `basm` turns any source that bc81asmc accepts (within BASM's limits) into a correct `.BAI`, and reports the
    first syntax error with file and line.
*   **Depends on**: `T1`
*   **Complexity**: `High`
*   **Pointers**: §2.4 Pass 1; `bc81asmc_grammar.py`, `bc81asmc_ast.py`, `bc8183_isa.py` `FORMS`, `bc81asmc_pre.py`
    (header-line rules), `docs/02-assembler.md` (syntax, directives, `#include`/`#define`/`#link`, Errors), PRE/RDR API in
    `docs/06-bcc64.md`.
*   **Definition of Done**:
    *   Every emitted form of `FORMS` is recognised with its exact operand shapes and widths, including the pair rules
        (A7/A8), `out #r, 0xHH` (A11), `in r, #0xH`, shift forms (E15), condition codes, `.mv`.
    *   All directives of §2.4, `.org` placement rules, `.assert` warning (D4), header-line skipping in includes,
        `#link` → NEED record, `#code`/`#heap`/`#codelimit` → error, blank lines skipped (D6).
    *   Errors: unknown mnemonic, bad operand, include not found (from PRE), malformed directive; first error stops,
        `.BAI` deleted.
    *   Size: BASM.PRG within 32,640 bytes with its data fitting in memory (measured).
*   **Tests expected**: e2e: a source using every statement kind produces a `.BAI` whose records decode (by a small
    test-side reader of the format) to the expected statements; each pass-1 error case prints the expected line and
    leaves no `.BAI`.
*   **Tests to modify**: None.

### T3 — Pass 2: BASM2.PRG encoder and object writer

*   **Goal**: `basm2` turns a `.BAI` into the `.O` that `bc81asmc --obj` writes for the same source.
*   **Depends on**: `T2`
*   **Complexity**: `High`
*   **Pointers**: §2.4 Pass 2; `bc81asmc_obj.py` (the oracle, line by line), `bof.py`, `bofw.b`/`bofw.h`,
    `bc8183_isa.py` (encodings), 02-assembler "Object files".
*   **Definition of Done**:
    *   Name classes, local label numbering, EXTRN numbering, record order, placeholders and fix kinds exactly as the
        oracle; local `.def` patched in place (incl. relative jumps in `.org` files); `.org` files as one SECTABS.
    *   End-of-file and A14 order errors of §2.4; undefined label reported at its first reference line; first error
        stops and deletes the unfinished `.O`; success deletes `.BAI`.
    *   Size: BASM2.PRG within 32,640 bytes with its name table and BOFW context fitting in memory; name-table capacity
        stated (at least what `runtime.basm` needs, with margin) and a full table is a clear error.
*   **Tests expected**: e2e: a handful of small modules (relocatable with globals/externs/locals/defs/sections, an
    `.org` file) assembled by `basm`+`basm2` and by `bc81asmc --obj` give identical bytes (compare up to END, since
    BOFW pads to a sector); the pass-2 error cases (undefined label, `.global` never defined, extern defined here)
    print the expected line and leave no `.O`.
*   **Tests to modify**: None.

### T4 — Byte-identity e2e: runtime.basm, sample modules, all forms

*   **Goal**: AC 1 is proven on the real inputs.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/runtime.basm`, `bc8183_isa.FORMS`, the T1–T3 e2e modules, `e2e_harness` (disc import/read).
*   **Definition of Done**: e2e tests where `runtime.basm` (copied to the work disc as `RUNTIME.BAS`), the sample
    modules, and a source generated from `FORMS` (every emitted form at least once, with label references of every fix
    kind, D3) assemble on the BC64 to bytes identical to `bc81asmc --obj` (up to END). Run time per test recorded.
*   **Tests expected**: e2e as above, split across modules per D9.
*   **Tests to modify**: None.

### T5 — Workflow and error e2e: texted → basm → blink.py → run

*   **Goal**: AC 2 and AC 3 as user-level scenarios.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: texted e2e tests (`test_e2e_utils_disc.py`, `test_e2e_texted*.py`) for typing a file, `blink.py`
    and `test_e2e_blink.py` for linking an assembly program and running the `.PRG`, `e2e_harness`.
*   **Definition of Done**:
    *   An assembly program is typed in texted and saved as `.BAS` on the work disc, assembled with `basm`/`basm2` on the
        BC64 (asm.bdd in A), its `.O` linked by `blink.py` on the host, and the `.PRG` runs on the BC64 with the expected
        output.
    *   Error e2e (one session where possible): unknown mnemonic, bad operand, undefined label, include not found — each
        prints `NAME.EXT:line: error: …` and leaves no output file.
*   **Tests expected**: e2e as above; one happy-tier test registered.
*   **Tests to modify**: None.

### T6 — Docs, decision C13, sizes and memory

*   **Goal**: AC 4 and AC 5, and the design record.
*   **Depends on**: `T4`, `T5`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (commands), `docs/06-bcc64.md`, `docs/specs/memory/design-decisions.md`,
    `src/bcc64/CLAUDE.md`, `docs/02-assembler.md` (a short pointer that BASM exists and its differences: D4, D6, limits),
    `src/bc/code_size.csv`.
*   **Definition of Done**: 05-bdos documents `basm`/`basm2` (usage, files, the disc, error format, limits);
    06-bcc64 documents the two-pass design, the `.BAI` format, name-table capacity, and the measured sizes and run-time
    memory of both programs **against the 25–30 KB estimate** (AC 4) and the emulator time per line; decision **C13**
    added (D1–D8 summary); code_size rows recorded. No test parses docs (owner rule).
*   **Tests expected**: none beyond the existing suite.
*   **Tests to modify**: None.


### T7 — `ad` records and `_` identifiers in BASM/BASM2 (A3)

*   **Goal**: BASM/BASM2 match the `bc81asmc --obj` that master has since #121: `#code X`, `#heap X`, `#codelimit X` in
    an assembly source give `ad` records (kinds code 0, heap 1, codelimit 2) in source order together with the NEED records,
    exactly where the oracle writes them; identifiers (labels, `:refs`, `.def`/`.global`/`.extern`/`.sect` names) may start
    with `_`.
*   **Depends on**: `T6`
*   **Complexity**: `High` (BASM.PRG has ~457 bytes left; the change must fit)
*   **Pointers**: `src/bc81asmc/bc81asmc_obj.py` (`write_events`), `bc81asmc_pre.py` (`AddrDirective`), `bc81asmc_grammar.py`
    (`ident`), tests `bc81asmc_addr_directives_tests.py`, `bc81asmc_leading_underscore_tests.py`; `src/bcc64/basm.b|h`,
    `basm2.b|h`, `basmi.b|h` (a new ADDR record kind may be added to the `.BAI` format), `bofw_addr`, PRE events.
*   **Definition of Done**: byte identity with the oracle for sources with `#code`/`#heap`/`#codelimit` (incl. between
    `#link`s and inside an included header, as the oracle orders them) and with `_`-leading names; both programs still within
    32,640 bytes; sizes recorded.
*   **Tests expected**: new e2e module(s) in area `bcc64` comparing basm+basm2 with `bc81asmc --obj` for those sources; a
    unit check of any new `.BAI` record kind if the format grows.
*   **Tests to modify**: `src/tests/test_e2e_basm_cli.py :: BasmCliTests.test_usage_and_errors_leave_no_output_file` —
    only its `BADCODE.BAS` case, which expects `#code` to be the error `#code, #heap and #codelimit are not supported`
    (A3: by the A15 oracle `#code` is valid; replace the case with another pass-1 error or drop it). None other.
*   **Amended in**: A3

### T8 — Byte identity of the library `.basm` modules (A3)

*   **Goal**: AC 1's "sample modules" include the real library modules of #122.
*   **Depends on**: `T7`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/{bdio,bdos,bdosh,fddtest,std,stdio,stdmem,strings}a.basm`, their `#include`d headers
    (`src/bdos/*.h`, which go on the work disc or asm.bdd), `src/tests/test_bdos_modules.py`, `test_e2e_basm_obj_runtime.py`.
*   **Definition of Done**: the header comment lines over 80 characters in those 8 files are rewrapped (comments only; every
    built output byte-identical, `code_size.py --record` for sha-only rows); an e2e test assembles each module on the BC64 and
    compares with `bc81asmc --obj` up to END; run time recorded (keep each module under ~2 minutes, split if needed).
*   **Tests expected**: e2e as above.
*   **Tests to modify**: None.
*   **Amended in**: A3

### T9 — Docs for A3

*   **Goal**: docs match: BASM supports `#code`/`#heap`/`#codelimit` (`ad` records) and `_` names; sizes updated; decision C15.
*   **Depends on**: `T8`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/specs/memory/design-decisions.md` (C15), `src/bcc64/CLAUDE.md`.
*   **Definition of Done**: no doc still says these directives are errors in BASM; new sizes; the library-module identity
    test listed.
*   **Tests expected**: none.
*   **Tests to modify**: None.
*   **Amended in**: A3


### T10 — Library e2e after #123 and under load (A4)

*   **Goal**: the library byte-identity e2e pass in the full parallel run again: `stdioa` now includes `stdio.h` (#123), and a
    long library session must not hit the harness's fixed 600 s session timeout.
*   **Depends on**: `T9`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_basm_lib.py`, `src/tests/test_e2e_basm_lib_2.py`, `src/tests/test_e2e_basm_lib_6.py`,
    `src/tests/e2e_harness.py` (`run_session`), `src/tests/test_e2e_basm_obj_runtime.py` (how it splits pass 1 and pass 2
    into two sessions with a longer timeout).
*   **Definition of Done**: `test_e2e_basm_lib_2` puts `stdio.h` on the work disc and passes; every library module's session
    has enough time under a loaded parallel full run (run pass 1 and pass 2 as two sessions and/or a longer timeout, given to
    the harness as an optional `run_session` parameter with the 600 s default unchanged, not by patching `subprocess.run`);
    the byte-identity assertions unchanged.
*   **Tests expected**: the library e2e modules pass alone and in `run_tests.py --no-build --group e2e --area bcc64`.
*   **Tests to modify**: `src/tests/test_e2e_basm_lib_2.py :: BasmLib2Tests.test_library_modules_are_identical_to_bc81asmc_obj`
    — add `stdio.h` to its headers (#123 changed its input); `src/tests/e2e_basm_lib.py` — session split/timeout only, no
    assertion weakened (A4). `src/tests/e2e_harness.py` may gain an optional parameter (default behaviour unchanged).
*   **Amended in**: A4

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors, `asm.bdd` built, `git status`
    clean afterwards.
*   **During development**: `python3 run_tests.py --group unit`, `--group e2e --tier happy`, `--group e2e --changed origin/master`.
*   **Before the PR**: `python3 run_tests.py < /dev/null` (full suite) and `python3 scripts/code_size.py --check`.
*   **Observable behaviour**: on the emulator, `basm b:prog` + `basm2 b:prog` give `PROG.O` byte-identical (up to END) to
    `bc81asmc --obj prog.basm`; the linked program runs; each error prints one positioned line and leaves no output file.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low-stakes and verified in T1, not correctness-blocking |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | sequential by build constraint |
| Required infra reflected | N/A | no toggles / bicep in this repo |

**Self-review note**: the size split (D1) rests on measured module sizes, not on estimates of BASM's own code; T1
re-measures and must report a SPEC problem if a pass has under ~8 KB left. The hardest part is T3's exact reproduction of
`bc81asmc_obj.py` (record order, EXTRN numbering, local `.def` patching); the agent should read the oracle line by line
rather than 02-assembler alone. Deviations to flag in the PR: every label reference is a fix (issue text said backward
references get final values; A14/AC 1 win), two commands instead of one (`basm` + `basm2`), `.assert` skipped, blank
lines accepted.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | test-conflict: `test_modules_exist` pins the bcc64 module list | accepted — new modules are by design (D1) | T1 `Tests to modify` lists it |
| A1 | test-conflict: a shared format header without `.b` fails `test_each_module_starts_by_including_its_header` | accepted as a design change, test stays — the format becomes a real shared module `basmi.b`/`basmi.h` with the record helpers | §2.3 row, T1 DoD |
| A1 | wrong-fact: D7's `code_size.py --check` proof does not work | accepted — bc pastes runtime comments into every `.basm` | D7 proof = RUNTIME.O + `.btap` byte identity; `--record` the sha-only rows; T1 DoD |
| A1 | missing-task: code_size.py does not cover `src/bcc64` programs | accepted — folded into T1 (already a pointer) | T1 DoD |
| A2 | test-conflict: `test_no_function_name_clashes_with_a_bdos_library` matches every program's `main` | accepted — `main` is the entry point of every bdos and bcc64 program, not a library function (D1) | T1 `Tests to modify` lists it, with the change limited to excluding `main`; note on the other header rules |
| A3 | wrong-fact: `#code`/`#heap`/`#codelimit` are now `ad` records in the oracle (#121, A15) | accepted — byte identity (AC 1) follows the live oracle | §1, §2.4; new T7 |
| A3 | wrong-fact: identifiers may start with `_` (#121) | accepted — same reason | T7 |
| A3 | uncovered-AC: library `.basm` modules (#122) are AC 1's sample modules | accepted — doc 07 names them as BASM's inputs | new T8 |
| A3 | wrong-fact: decision id C13 taken by #121 | accepted — renumbered C15 | §3, §3.1; T9 |

| A4 | test-conflict: `test_e2e_basm_lib_2` lacks `stdio.h` since #123 | accepted — the module's input changed on master | new T10 |
| A4 | test-conflict: library session hits the 600 s harness timeout under load | accepted — time limit, not an assertion; the runtime test needed the same | new T10 |
| A5 | wrong-fact: decision id C15 taken by #124 | accepted — renumbered C16; stdmema.basm comments rewrapped at merge | §3, §3.1 |
