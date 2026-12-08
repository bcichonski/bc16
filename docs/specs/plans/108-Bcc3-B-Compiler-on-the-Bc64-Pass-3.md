# BCC3: B compiler on the BC64, pass 3 (code generator, `.IR` to `.o`) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A6`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Phase 4 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`, step 53). The BC64
    compiler is exactly three programs (C20): BCC (#106, merged, `.B` → `.TOK`, C26), BCC2 (#107, merged, `.TOK` → `.IR`,
    C28) and BCC3 (this story, `.IR` → `.O`). The `.IR` is fixed (C27, `docs/03-compiler.md` "Stack-machine IR") and the
    object format is BOF v1 (G15). The oracle is `bc --obj` (C13), and the host already has the exact reference of the
    expansion: `bc_ir.py --expand` turns a `.IR` into object-mode `.basm` that `bc81asmc --obj` assembles into the same `.o` as
    `bc --obj` (tested for the whole corpus by `bc_ir_corpus_tests.py`). Every prerequisite is closed: #104, #105, #107, #118,
    #121, #34, #211–#214, #216, and #247 (the delete hole that blocked running several passes in one session) is fixed on
    master (`e2dcf23`; checked 2026-12-08 on `bf2ec84`).
*   **Goal**: `BCC3.PRG` on the compiler disc `bcc.bdd`. `bcc3 [d:]name` reads `NAME.IR` and writes a `NAME.O` that is
    byte-identical to `bc --obj` for the corpus, deletes `NAME.IR` on success, and reports its own limits by function. With
    BLINK (#105) the whole chain texted → `bcc` → `bcc2` → `bcc3` → `blink` → run works on the machine within the #209
    budgets.
*   **In scope**: `src/bcc64/bcc3.b` + `bcc3.h` (and, only if the size remedy needs it, a C14 module `bcc3a.basm`);
    `buildasm` and the `bcc.bddmanifest` line; e2e tests (corpus identity, op probe, helloworld speed, link of the corpus on
    the BC64, the full machine session, errors); docs (`docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, doc 07,
    `src/bcc64/CLAUDE.md`, README lists), decision C29, the `bcc64/bcc3` size row, the recorded `texted.b` compile time;
    the file tools on the development discs (A1, D16): `CAT.PRG` on `bcc.bdd`, `LS`/`CP`/`RM`/`CAT.PRG` on `basm.bdd`.
*   **Out of scope**: chaining the passes (phase 5, `bdio_chain`); any change to `.IR`, BOF v1, `bc --obj`, `bc --ir`,
    `bc81asmc`, BOFW's record rules, BCC, BCC2 or BLINK; `bdio.b` (BDOS-internal, not on the compiler disc, as #106/#107 D4).

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/` (new `bcc3.b`, `bcc3.h`), `src/buildasm`, `src/bcc.bddmanifest`, `src/tests/` (new e2e
    modules + helper, `e2e_areas.py`), docs (see In scope), `src/bc/code_size.csv` (the new `bcc64/bcc3` row).
*   **New patterns / abstractions**: an `.IR` reader; a template expander that turns each op into the exact bytes and
    fixes `bc81asmc --obj` produces for the op's template text, one BOFW `bofw_code` unit per template **line**; two reads of
    `.IR` (read 1 lays out, read 2 writes), as BCC2 reads `.TOK` twice and BASM2 reads `.BAI` twice (#188).
*   **Infrastructure changes**: None (one more file on `bcc.bdd`).
*   **End-state observable behaviour**: with `bcc.bdd` in A and `HELLO.B` on the work disc in B, `bcc b:hello`, `bcc2 b:hello`,
    `bcc3 b:hello` each print `ok`; `HELLO.O` equals `bc --obj hello.b` and `HELLO.IR` is gone; `blink b:hello` links it and
    `hello` runs. `bcc3` with no argument prints the usage line.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bcc64` (BC64 toolchain in B) | repo owner (bcichonski) |
| `src/bc` host compiler + `src/bc81asmc` + `src/bof.py` (oracle, reference only) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  I["B: NAME.IR<br/>(BCC2 or bc --ir)"] --> R1["read 1<br/>symbols, label offsets,<br/>LABEL numbers"]
  R1 --> R2["read 2<br/>template expander<br/>(bytes + fixes per line)"]
  I --> R2
  R2 --> W["BOFW<br/>(bofw.b, #118)"]
  W --> O["B: NAME.O"]
  HOST["host bc --obj"] -. "byte-identical (e2e)" .- O
  O --> L["BLINK (#105)"] --> P["NAME.PRG"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as user: bcc3 b:hello
  participant P as BCC3.PRG
  participant D as disc B
  U->>P: argument (bdosargs)
  P->>D: open HELLO.IR, check 'I' 01
  P->>P: read 1: SYM/SYMA names, every label's offset in its section, LABEL numbers
  P->>D: reopen HELLO.IR; delete old HELLO.O; bofw_open (header, module HELLO)
  loop read 2, op by op
    P->>D: NEED/ADDR, SECTSTAT, GLOBL/LABEL, EXTRN at first use, CODE + fixes
  end
  P->>D: END (bofw_end), close, delete HELLO.IR
  P-->>U: ok
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The contracts are the repo's own formats and their host implementations:

*   **Input** `.IR` v1 (C27): `src/bc/bc_ir.py` (`OPS`, `decode`, the payload kinds) and `docs/03-compiler.md` "Stack-machine IR".
*   **Expansion reference**: `bc_ir.expand` (IR → object-mode `.basm`, labels `__irL<n>` / `__irS<n>`), the op templates in
    `bc_ir._OPS` (`_var_text`, `_move_text`, `BINARY_OPERATORS`, `AND_TEXT`, `OR_VALUE_TEXT`, `string_text`),
    `bc_ast.object_entry_text` (the `main` entry stub + `sys_stackhead`/`sys_heaphead` cells), `bc_ast.object_section`,
    `bc_ast.object_declarations` and `_runtime_defs` (today one constant: `os_metacall` = `0x0008`).
*   **Object writer reference**: `src/bc81asmc/bc81asmc_obj.py` `compile_object` (record order line by line: NEED/ADDR by line,
    SECTSTAT, GLOBL or LABEL at a label's definition, EXTRN at the first reference to a `.global`/`.extern` name, CODE + fixes
    per line; same-section relative jumps filled in place; LABEL numbers in definition order among the local labels a
    remaining fix targets; `.def` constants resolved in place); `src/bof.py` `BofWriter` (CODE record merging and the flush
    rules) and its B twin `src/bcc64/bofw.b` / `bofw.h` (`bofw_extrn` writes a record on every call: the caller dedupes).
*   **Machine code of each instruction**: `src/bc81asmc` (`bc8183_isa.FORMS` is the one ISA table) — BCC3 has no assembler;
    the bytes of each template line are constants or a payload placed in fixed positions.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Forward jumps | issue / doc 07: "resolves backward jumps itself and writes fix entries for forward ones" | `bc81asmc --obj`: a relative jump to a label of the same section is filled in place, forward or backward; no fix, no LABEL record | fix entries would break AC 1 (byte identity) | D2: read 1 lays out every label, read 2 fills every same-section jump in place |
| Symbol records | doc 07: "declares runtime helpers and function symbols at first use" | `bc81asmc --obj`: EXTRN at the first reference; a function defined in the module gets GLOBL at its definition (number from the first reference or the definition) | none (same rule, stated precisely) | mirror `compile_object` + `BofWriter` |
| Output line | doc 07 step 4: "print `ok` and the code size" | C26 / C28: `ok` | the sketch is older | D9: `ok` only, as BCC and BCC2 |
| Error positions | issue: "named by function" | `.IR` has no `LINE` markers | none | D8: `NAME.IR: error: <function>: <text>` |
| AC 2 "those objects" | AC: the BC64-written objects linked with the host-built assembly objects | BLINK searches the drive of `NAME.O` first, then A (`docs/05-bdos.md` "The linker") | none | D6: the B library objects are made by BCC3 on B in the same session, so BLINK links BCC3's objects, and the `*a.o` assembly objects come from A |
| AC 4 "10.5 KB under" | AC: "at least 10.5 KB under the hard budget of 30,640 B at the high estimate" | C20: 30,640 B is the hard budget | wording: 10.5 KB is the margin of the high estimate (20.1 KB), not a second budget | D10: hard gate 30,640 B; the size is recorded against 16.7–20.1 KB |
| AC 7 | `docs/03-compiler.md` documents the command | the `.IR` and `--obj` are already documented there | partly stale AC | T5 adds that BCC3 writes the object on the BC64 and the command entry |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/bcc3.b`, `src/bcc64/bcc3.h` | BCC3.PRG: argument, files, `.IR` reader, read 1 layout, read 2 expander, BOFW calls, errors, memory map | New |
| `src/bcc64/bcc2.b`, `bcc2.h`, `bcc.b` | model driver (argument, usage, `ok`, delete rules, two reads, buffered I/O, memory map comment, error print) | Reference |
| `src/bcc64/basm2.b` | model of a BOFW user: unit per line, fixes array, names deduped before `bofw_extrn`, LABEL records | Reference |
| `src/bcc64/bofw.b`, `bofw.h` | the object writer (#118); BCC3 calls it, does not change it | Reference |
| `src/bc/bc_ir.py`, `bc_ast.py`, `src/bc81asmc/bc81asmc_obj.py`, `src/bof.py`, `src/bc81asmc/bc8183_isa.py` | oracle (§2.2) | Reference |
| `src/bdos/bdosargs.b`, `bdosh.b`, `bdioh.h` | argument, bdio file calls | Reference |
| `src/buildasm`, `src/bcc.bddmanifest` | build `build/asm/bcc3.prg`; `BCC3.PRG` on `bcc.bdd` (RX) after `BCC2.PRG` | Change |
| `src/tests/e2e_bcc2_lib.py`, `e2e_bcc_corpus_lib.py`, `e2e_harness.py`, `e2e_count_launcher.py`, `test_e2e_bcc64_bcc2_*.py`, `test_e2e_bcc64_blink*.py`, `e2e_bcc2_probe.py`, `test_bcc2_probe_ops.py` | e2e patterns: discs, host oracle in a temp folder, `disc_put`, instruction shares, BLINK sessions, the op probe | Reference (the new helper may import them) |
| `src/tests/e2e_areas.py` | areas, `HAPPY`, `SLOW` | Change: register the new modules (area `bcc64`) |
| `src/tests/test_bcc64_headers.py`, `test_e2e_bcc_disc.py`, `test_bcc64_modules.py`, `test_no_text_asm.py` | rules and pinned lists the new program meets | Reference; two pinned lists change (T1 `Tests to modify`) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | the `bcc64/<program>` rows are found automatically | Change: the new `bcc64/bcc3` row |
| `docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/analysis/07-self-hosted-compiler.md`, `src/bcc64/CLAUDE.md`, `docs/specs/memory/design-decisions.md`, `README.md` | the command, sizes, speed, C29 | Change |

### 2.4 Key Algorithms & Behaviour

**Command** (`bcc3 [d:]name`, like `bcc2`): the argument through `bdosargs`; an extension is ignored; no argument → the usage
line `usage: bcc3 [d:]name`, nothing written. Input `NAME.IR`, output `NAME.O`, both on drive d (default the active drive). Drive
A is never written. The BOF module name is `NAME` in upper case (as `bc81asmc_obj.module_name` of the host's `name.basm`).

**Files:** open `NAME.IR` (not found → error); check the header `49 01` (else an error); read 1; delete an old `NAME.O`;
`bofw_open` creates `NAME.O` and writes the header; reopen `NAME.IR` for read 2; `bofw_end`; close; **delete `NAME.IR`**; print
`ok`. On any error: print the diagnostic, close every handle, close and delete the unfinished `NAME.O`, **keep `NAME.IR`**, stop
at the first error. Reads are buffered (as BCC2), never one bdio call per byte.

**Read 1 (layout):**
*   `SYM` / `SYMA` → the symbol table, numbered 0, 1, 2… in file order: `SYM name` is the label `F_name`, `SYMA name` the label
    `name` as written.
*   For each function `FUNC … ENDF`: the byte offset of every `LABEL n` in its section, computed with the **same** size rules
    the expander uses in read 2 (one expansion routine with a count-only mode is the way to keep the two in step). `main`'s
    section starts with the entry stub and the two cells; then the code; then the strings.
*   The **LABEL record numbers**: in definition order over the module, among the local labels that a remaining fix targets:
    every string (its `.mv` is a HILO fix to a local label) and every **local** function (`FUNC` flag bit 0 clear) that is
    referenced by a `CALL` or a raw `asm` item. A local function's label is defined at its `FUNC`, a string's label after its
    function's code, in use order. Read 1 gives each of them its number, so read 2 can name a target defined later.

**Read 2 (write):** op by op, mirroring `bc_ir.expand` + `compile_object`:
*   `LINK` → NEED (module name in upper case), `ADDR` → ADDR, in file order (they precede every `SYM`/`FUNC` in the host's IR
    and in the expanded `.basm`).
*   `FUNC` → SECTSTAT `F_name`; for `main`: the entry stub lines (their references `__end`, `__heap`, `sys_stackhead`,
    `sys_heaphead`, `F_main`, `poke16`), the cells `sys_stackhead` and `sys_heaphead` (each GLOBL then 2 bytes); then the
    function's label: GLOBL `F_name` when global, a LABEL record when it is a local function that needs one, else nothing.
*   Each op → its template text as `bc81asmc` assembles it, **one `bofw_code` unit per template line** (a CODE record is cut and
    fix records are placed by BOFW's rules, which `BofWriter` and `bofw.b` share). For each reference on the line:
    a `.global`/`.extern` name (every `F_` symbol, every runtime helper, `__end`, `__heap`, the cells, every `SYMA` label that is
    not a runtime `.def`) → the object symbol number from a name table, with the EXTRN record written at the first reference
    (BCC3 dedupes, since `bofw_extrn` writes on every call); a same-section relative jump (`jrx`) → filled in place from read 1's
    label offsets; a string or local-function label → the LABEL number target; a runtime `.def` (`os_metacall`) → its value in
    place. Fix kinds as `compile_object` maps them (`cal`/`.db :x` → ABS16, `.mv` → HILO, `hi( )` → HI8, `lo( )` → LO8).
*   Variable access and `ENTER`/`LEAVE` pick the form from the payload exactly as `_var_text` / `_move_text` (C21 entries of
    `SHORT_VAR_ENTRIES`, the 5-byte short form, the long form from 127; nothing for a move of 0).
*   `ENDF` → the function's strings, each its LABEL record then `.db 'bytes', 0x00` (one line, so one unit), in use order. The
    strings of the open function are kept in a memory pool (the only per-function buffer).
*   `END` → `bofw_end`.

**Errors** (BCC3's own limits only; BCC2 did every language check): each prints `NAME.IR: error: <function>: <text>`
(`NAME.IR: error: <text>` before the first `FUNC` or for the file), then stops: `NAME.IR` not found, not `.IR` v1, unknown op or
truncated file, a symbol or label number out of range, too many symbols / labels / names, the strings of one function over the
pool, a jump out of range, and every BOFW error. Exact wording
is the agent's, short and lower case like BCC2's.

**Memory** (G2, in `bcc3.h` as `#define`s with the header comment, like `bcc2.h`): code from `0x6000` below `#heap`; data above
it: the BOFW context, the symbol/name table (corpus max 71 IR symbols + about 30 runtime names per module, so ≥ 160 names /
≥ 2 KB), the label offset table indexed by the IR label number (corpus max 83 labels per module, so ≥ 512), the LABEL number
table, the string pool (corpus max 297 bytes / 12 strings per function, so ≥ 1 KB), I/O buffers, the CPU stack. Capacities are
measured on the corpus and recorded.

---

## 3. Key Decisions & Assumptions

*   **D1 — identity with `bc --obj` is the contract.** Every record, byte and fix follows what `bc81asmc --obj` makes of the
    `.basm` that `bc_ir.expand` writes for the IR (which is the `.o` of `bc --obj`, already tested on the host). When the issue
    text or doc 07 differs, the oracle wins (§2.2 conflict log). Any difference a test finds is fixed in BCC3, never in the
    oracle or the test.
*   **D2 — two reads of `.IR`.** Byte identity needs every same-section jump filled in place, forward ones too, and LABEL numbers
    of labels defined later (strings, local functions). Read 1 lays out every function and numbers those labels; read 2 writes.
    No function's code is held in memory, only its strings (precedent: BCC2 reads `.TOK` twice, BASM2 `.BAI`, C28, #188). The
    corpus IR is at most 5.4 KB (texted), so the second read is cheap.
*   **D3 — one unit per template line.** A CODE record's cut and its fix records depend on the line units BOFW receives;
    `bc81asmc` hands BofWriter one line at a time, so BCC3 does the same. The templates are expanded to bytes by BCC3's own
    tables (no assembler inside), from `bc_ir`'s template text.
*   **D4 — corpus** (as #106/#107 D4): programs `helloworld ls cp rm cha cat texted` and the nine compiler-disc libraries `std
    stdio strings stdmem bdostls bdosargs bdosh bdioh random`. `helloworld` is copied as `HELLO.B`. `bdio.b` is out
    (BDOS-internal), flagged in the PR as the reading of "the B parts of the libraries".
*   **D5 — the input of the identity tests is the host's `.IR`.** For each corpus file the test runs `bc --ir` and `bc --obj` on
    one temp copy of the same TextEd text (as #107 D5), puts the `.ir` bytes on the work disc as `NAME.IR` (`disc_put`), runs
    `bcc3 b:name`, and compares `NAME.O` with the host `.o`. BCC2's `.IR` identity is already proven by #107, so this tests
    BCC3 alone. The real chain on the machine is the full session (D7).
*   **D6 — AC 2: link on the BC64.** For each program of D4, one session puts the host `.IR` of the program **and of each B
    library it links** on B, runs `bcc3` for each, then `blink b:<name>` (BLINK finds the objects on B first, then the `*a.o`
    assembly objects, `RUNTIME.O` on A). `NAME.PRG` must equal the host-built `src/<…>/name.prg` byte for byte (the image the
    existing e2e scenarios of each program test, so they pass by identity). In the same sessions `hello` and `ls` are also run and
    their output checked (two live runs; the others are proven by image identity). Flagged in the PR as the reading of "pass
    their existing e2e scenarios".
*   **D7 — AC 3 + AC 6: the full session.** Type the helloworld source into TextEd on B (`texted`, insert lines, save
    `HELLO.B`), then `bcc b:hello`, `bcc2 b:hello`, `bcc3 b:hello`, `blink b:hello`, `hello`. Checks: each pass prints `ok`,
    `HELLO.O` equals the host `.o` of the same text, `blink` reports, `hello` prints its line. Budgets by counted sessions (the
    #107 D6 method, `e2e_count_launcher.py`): the compile share (session up to `bcc3` minus the session with only the TextEd
    part) ≤ 30 M; the link share (session with `blink` minus the session up to `bcc3`) ≤ 15 M. Measured on master today:
    BLINK links helloworld in about 10.2 M instructions; BCC ≈ 7.3 M and BCC2 ≈ 4.0 M, so the compile has about 10 M left for
    BCC3. The full session test is in `HAPPY` (main flow).
*   **D8 — AC 6: the BCC3 step ≤ 8 M.** The session `b:` + `bcc3 b:hello` (host `.IR` on B) minus the same session without
    `bcc3`, under `max_instructions`, asserted ≤ 8,000,000. In `HAPPY`.
*   **D9 — output:** `ok` on success (as BCC and BCC2, C26/C28; doc 07's "and the code size" is not adopted, it costs code and
    the size is in the object). Errors as §2.4: by function, no line (the IR has none).
*   **D10 — size: spike, budget, remedy.** First build the driver, read 1 and the simple ops and measure (`scripts/code_size.py`),
    then the rest. Hard budget `BCC3.PRG` ≤ 30,640 B (C20); recorded against the 16.7–20.1 KB estimate. Over budget → remedy 1:
    a C14 module `bcc3a.basm` for the template tables / byte emission. Still over → the task returns `Blocked (SPEC: …)`; the
    issue fails back to the owner (AC 4). The `.O`/code ratio (object bytes over the CODE bytes) is recorded per corpus file
    against the measured 1.35–1.45 ×.
*   **D11 — AC 5: `texted.b` compile time.** Measured once over all three passes on the machine (`bcc`, `bcc2`, `bcc3` on
    `TEXTED.B` in one counted session, minus the boot-only session), in host seconds and instructions, recorded in
    `docs/06-bcc64.md` and C29. It is a recorded number, not a budget, so it is measured by a one-off run of the harness, not
    asserted by a test (the BCC pass alone is over 200 M instructions; a test would only re-measure it). The texted `.O` from
    the real chain is checked equal to the host's in that run.
*   **D12 — op probe.** The corpus has no raw `asm`, no local function and may not reach every op or form. One e2e probe (a B
    source written for the test plus a header with a function body, compiled on the host with `--ir` and `--obj`) covers every
    op code of the C27 table, every variable-access form (each C21 entry, short, long ±), long and short `ENTER`/`LEAVE`, a
    forward and a backward jump, `ASMB` with all four item kinds including a runtime `.def` (`os_metacall`) and a local
    function, a local function called before its definition, strings in two functions, `main` and a module without `main`,
    `LINK` and all three `ADDR` kinds. A host-side unit check decodes the probe's `.ir` and asserts it contains every op name of
    `bc_ir.OPS` (the table is the input, not a count). The #107 probe (`e2e_bcc2_probe.py`) may be reused as the starting source.
*   **D13 — decision C29** in `design-decisions.md`: BCC3 (pass 3) — command, files, two reads, units per line, errors, delete
    rules, capacities, identity with `bc --obj`, size, speed, the texted compile time. (C26 is #106's, C27 #131's, C28 #107's.)
*   **D14 — code size:** BCC3 is a new program, so its row (`bcc64/bcc3`) is recorded with `scripts/code_size.py --record` (AC 4
    requires the measurement). No other program changes (estimated 0 %), so no other row is recorded.
*   **D15 — area and tiers:** new e2e modules are area `bcc64`; the helloworld speed case (D8) and the full session (D7) are in
    `HAPPY`; the corpus identity and link modules are `SLOW` and split so no module runs much over 5 minutes.
*   **D17 — a string literal is at most 254 bytes (owner, amendment A3; replaces A2's split).** The limit is part of the B
    language, the same in both compilers: 254 bytes of text, 255 with the `0x00`, so a string line is one BOF CODE unit (BOFW's
    `bofw_code` limit). The host `bc` rejects a longer literal in every mode (flat, `--obj`, `--tok`, `--ir`) with
    `<file>: error: string longer than 254 bytes` (exit 1, no output file); BCC cannot receive one: its source lines are at most
    80 characters (`RDR_MAXLINE`) and expanded lines at most 120 (`PRE_MAXLINE`), so it needs no check of its own (A5: an
    unreachable check would cost 75 B and could not be tested); BCC3 keeps its own check (a hand-made `.IR`) with
    `NAME.IR: error: <function>: string longer than 254 bytes`. The formats keep their capacity (`.TOK` `STRW`, the `.IR`
    two-byte length, BOF), so no format, BCC2 or BOFW changes; `STRW` is no longer produced from a source. The two committed
    sources with longer literals, the tables of `basm_match` (`basm.b`, 280 bytes) and `basm2_form` (`basm2.b`, 680 bytes), are
    split into literals of at most 254 bytes; BASM/BASM2 behave as before (their `.o` identity e2e tests stay green).
*   **D16 — file tools on the development discs (owner, amendment A1).** The compiler disc `bcc.bdd` and the assembler disc
    `basm.bdd` carry the file tools of the system disc, so a user can list, copy, remove and print files without a disc swap:
    `bcc.bdd` adds `CAT.PRG` after `RM.PRG` (LS, CP, RM and TEXTED are there already); `basm.bdd` adds `LS.PRG`, `CP.PRG`,
    `RM.PRG` and `CAT.PRG` (first, from `12/0`, then BASM and BASM2), with the attributes they have on `bcc.bdd` (`SRX`). TextEd is
    not added to `basm.bdd` (owner: "except texted"). `work.bdd` keeps only the system files (#129 D16: the user's files go there).
*   **Assumption A1** (low stakes, no OQ): BCC3's run time per `.IR` byte is far below BCC's per source byte (it does no
    parsing), so the corpus modules fit the #107 split; if not, the agent re-splits them (no AC impact).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Program | `BCC3.PRG`, built as `build/asm/bcc3.prg`, on `bcc.bdd` (RX) after `BCC2.PRG` | issue, C20 | `buildasm`, `bcc.bddmanifest` |
| Size budget | ≤ 30,640 B hard; estimate 16.7–20.1 KB | AC 4, C20 | docs/06, PR |
| Speed budgets | BCC3 helloworld step ≤ 8 M; compile ≤ 30 M; link ≤ 15 M | AC 6, C20 | e2e tests |
| Reads of `.IR` | 2 | D2 | `bcc3.b` |
| BOFW unit | one template line | D3 | `bcc3.b` |
| Success output | `ok` | D9 | `bcc3.b` |
| Error format | `NAME.IR: error: <function>: <text>` | D9 | `bcc3.b` |
| Corpus | 7 programs + 9 libraries | D4 | e2e tests |
| Decision id | C29 | next free | `design-decisions.md` |
| Code-size log | `bcc64/bcc3` row only | D14 | `src/bc/code_size.csv` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `BCC3.PRG` frame: driver, `.IR` reader, read 1, sections/symbols/strings, simple ops, build, disc | — | `High` |
| `T2` | `BCC3.PRG` expander: every op template, jumps, raw `asm`, local functions, errors; size | `T1` | `High` |
| `T3` | e2e: corpus identity, op probe, helloworld speed, usage and errors | `T2` | `Medium` |
| `T4` | e2e: link on the BC64 (AC 2), full machine session (AC 3, AC 6), texted compile time (AC 5) | `T2` | `Medium` |
| `T5` | Docs, C29, size row, `.O` ratio | `T3`, `T4`, `T6`, `T7`, `T8` | `Low` |
| `T6` | File tools on `bcc.bdd` and `basm.bdd` (A1, D16) | — | `Low` |
| `T7` | String literal limit 254 bytes in `bc`, BCC and BCC3 (A3, D17) | `T8` | `Medium` |
| `T8` | Split the long table literals of `basm.b` / `basm2.b` (A3, D17) | — | `Medium` |

T3 and T4 both build and boot the emulator; run them one after the other in the one worktree.

### T1 — `BCC3.PRG` frame: driver, `.IR` reader, read 1, sections/symbols/strings, simple ops, build, disc

*   **Goal**: `bcc3 [d:]name` per §2.4 "Command", "Files", "Read 1" and the record rules of "Read 2" for the ops `SYM`
    `SYMA` `LINK` `ADDR` `FUNC` `ENDF` `RET` `LDC` `LDCD` `LDS` `LDSD` `CALL` `LABEL` `END` (incl. the `main` entry stub and
    cells): for helloworld and for a source whose bodies use only these ops, `NAME.O` equals `bc --obj`.
*   **Depends on**: —
*   **Complexity**: `High` — byte identity, a new program, its memory map, the BOFW record order.
*   **Pointers**: new `src/bcc64/bcc3.b`, `bcc3.h`; `bcc2.b`/`bcc2.h` (driver, two reads), `basm2.b` (BOFW use); `bofw.h`;
    `bc_ir.py` (`decode`, `expand`, templates), `bc_ast.py` (`object_entry_text`, `object_declarations`), `bc81asmc_obj.py`,
    `bof.py`; `src/buildasm`, `src/bcc.bddmanifest`; `src/bcc64/CLAUDE.md` (naming `bcc3_`, header rules C12).
*   **Definition of Done**:
    *   Usage, header check, delete old `.O`, `ok`, delete `.IR` on success; on error delete `.O`, keep `.IR`.
    *   Read 1 layout and LABEL numbering (D2); read 2 writes NEED/ADDR, SECTSTAT, GLOBL/LABEL, deduped EXTRN, CODE per line, the
        strings at `ENDF`.
    *   Memory map in `bcc3.h`, code below `#heap`; `test_bcc64_headers.py` rules hold.
    *   `./buildasm` builds `build/asm/bcc3.prg`; `bcc.bddmanifest` has `BCC3.PRG build/asm/bcc3.prg RX` after `BCC2.PRG`;
        `./makedisc` passes. Size measured with `scripts/code_size.py` and stated in the task note (spike, D10).
    *   An emulator probe: helloworld's host `.IR` gives the host `.o`.
*   **Tests expected**: the unit rules for bcc64 headers/sources; a small e2e smoke in area `bcc64` (helloworld identity, usage).
*   **Tests to modify** (each only by inserting the one new name, nothing else):
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — add `"bcc3"` to the expected stems (sorted,
        after `"bcc2"`) — §2.3/C12: `bcc3.h` is a new bcc64 header by design.
    *   `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — add `"BCC3.PRG"`
        after `"BCC2.PRG"` — §3.1: `BCC3.PRG` goes on `bcc.bdd`.

### T2 — `BCC3.PRG` expander: every op template, jumps, raw `asm`, local functions, errors; size

*   **Goal**: read 2 complete per §2.4 and D1–D3, D10: every op of C27 with every form; the corpus `.O` equals `bc --obj`;
    every BCC3 error works; `BCC3.PRG` ≤ 30,640 B.
*   **Depends on**: `T1`
*   **Complexity**: `High` — the domain core: every byte and fix must equal the assembler's.
*   **Pointers**: `bc_ir.py` (`_OPS`, `_var_text`, `_move_text`, `SHORT_VAR_ENTRIES`, `BINARY_OPERATORS`, `AND_TEXT`,
    `OR_VALUE_TEXT`, `_asm_item`), `bc_ast._runtime_defs`, `bc81asmc_obj.py` (filled jumps, LABEL numbering, fix kinds),
    `bc8183_isa.py` (encodings); `bcc3.b`/`bcc3.h` from T1; C21–C23, C27 in `design-decisions.md`; `scripts/code_size.py`.
*   **Definition of Done**:
    *   Variable access (entry / short / long ±), `ENTER`/`LEAVE` (none / short / long), `PUSH` `POPD` `SWAP`, the 17 `BIN`, `DIVC`
        `MODC` `GEZ` `NEZ` `GTZ` `ORV` `ANDF` `DEREF` `PEEK` `NOT` `INV` `TEST` `CMP` `CMPR` `CMPK`, the jumps (filled in place),
        `ASMB` (four item kinds, runtime `.def` in place), local functions (LABEL records, numbered per read 1).
    *   Errors per §2.4.
    *   Emulator probes during development: at least one program and one library and the probe source of D12 give the host's
        `.o` (the full corpus is T3).
    *   Size: measured after T1 (spike) and at the end; ≤ 30,640 B, else remedy 1 (`bcc3a.basm`), else `Blocked (SPEC: …)`
        (D10). The note states the size, the remedy and the data capacities.
*   **Tests expected**: unit-level source rules stay green; e2e is T3/T4 (a smoke may be added here).
*   **Tests to modify**: `src/tests/test_bcc64_modules.py` `MODULES` — only if remedy 1 adds `bcc3a.basm`: add its entry so the
    module rules apply to it (D10). Otherwise None.

### T3 — e2e: corpus identity, op probe, helloworld speed, usage and errors

*   **Goal**: AC 1, the BCC3 part of AC 6 (D8), the op coverage of D12 and BCC3's own errors.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_bcc2_lib.py`, `e2e_bcc_corpus_lib.py` (reuse constants and host-oracle helpers),
    `test_e2e_bcc64_bcc2_*.py` (identity, hello + speed, probe, errors), `e2e_bcc2_probe.py`, `test_bcc2_probe_ops.py`,
    `e2e_count_launcher.py`, `e2e_areas.py`, `bc_ir.py`, `bof.py` (`dump` for a readable diff).
*   **Definition of Done**:
    *   A helper: host `--ir` and `--obj` on one temp copy of the TextEd text; `.ir` put on B as `NAME.IR`; `bcc3 b:name`;
        `NAME.O` read back equals the host `.o` (on a mismatch the message shows the first differing records); the output has
        `ok` and no `error`; `NAME.IR` is gone.
    *   All 16 corpus files (D4), split over `SLOW` modules of about 5 minutes or less, one subTest per file.
    *   helloworld speed (D8) in `HAPPY`; an old `HELLO.O` is replaced; usage with no argument.
    *   The op probe (D12) with its host-side coverage check (unit suite, `src/tests`).
    *   Errors: `NAME.IR` not found, a bad header, a truncated `.IR`, and at least one capacity limit (e.g. a function whose
        strings exceed the pool, built with `bc_ir.encode`): each prints `NAME.IR: error:` (with the function name where there is
        one), leaves no `NAME.O`, keeps `NAME.IR`.
    *   Session host seconds noted for the PR. Tests stay silent (G11).
*   **Tests expected**: the modules above.
*   **Tests to modify**: None.

### T4 — e2e: link on the BC64 (AC 2), full machine session (AC 3, AC 6), texted compile time (AC 5)

*   **Goal**: AC 2 per D6, AC 3 + the compile/link budgets of AC 6 per D7, the AC 5 measurement per D11.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `test_e2e_bcc64_blink.py`, `test_e2e_bcc64_blink_link.py` (BLINK sessions, report regex, `work_disc`),
    `test_e2e_bcc64_bcc2_hello.py` (counted sessions), TextEd e2e tests (`test_e2e_texted*.py`, `test_e2e_compile_cycles.py`)
    for typing a source, `e2e_harness.py` (`run_session`, `disc_put`, `read_file`, `read_catalog`), T3's helper.
*   **Definition of Done**:
    *   Link module(s) (`SLOW`, split ≤ ~5 min): per program of D4 the session of D6; `NAME.PRG` equals the host-built `.prg`;
        `hello` and `ls` run with their expected output.
    *   Full session (D7, `HAPPY`): TextEd → `bcc` → `bcc2` → `bcc3` → `blink` → `hello`; identity of `HELLO.O`; compile share
        ≤ 30 M; link share ≤ 15 M; both numbers noted for the PR.
    *   AC 5 (D11): the texted three-pass run measured once with the harness (not a test), host seconds and instructions, and
        its `.O` checked equal to the host's; the numbers in the task note for T5.
    *   Registered in `e2e_areas.py` (area `bcc64`). Tests stay silent (G11).
*   **Tests expected**: the modules above.
*   **Tests to modify**: None.

### T5 — Docs, C29, size row, `.O` ratio

*   **Goal**: AC 4, AC 5 and AC 7 written down, and the disc contents of D16.
*   **Depends on**: `T3`, `T4`, `T6`, `T7`, `T8`
*   **Amended in**: A1, A3 (also documents D17: the literal limit in `docs/03-compiler.md` Literals and C29; and D16: the `bcc.bdd` and `basm.bdd` tables in `docs/05-bdos.md`, `docs/06-bcc64.md`, README)
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (the `bcc3` command next to `bcc2`, its errors, the `bcc.bdd` table), `docs/03-compiler.md`
    ("Stack-machine IR" / "Object mode": BCC3 writes the object on the BC64), `docs/06-bcc64.md` (BCC3 section: size vs
    16.7–20.1 KB, remedy, capacities, speed, two reads, the texted compile time, the `.O`/code ratio per corpus file),
    `docs/analysis/07-self-hosted-compiler.md` (measured BCC3 next to BCC2's note), `src/bcc64/CLAUDE.md`, `design-decisions.md`
    (C29), `src/bc/code_size.csv` (D14), README program/disc lists.
*   **Definition of Done**: the docs above updated; C29 added; the `bcc64/bcc3` row recorded; the PR text items (size, remedy,
    capacities, speeds, texted time, `.O` ratio, the D4/D6/D11 readings) collected in the task note.
*   **Tests expected**: none new (no tests pinned to docs).
*   **Tests to modify**: None.

### T6 — File tools on `bcc.bdd` and `basm.bdd` (A1, D16)

*   **Goal**: D16: `CAT.PRG` on `bcc.bdd`; `LS.PRG`, `CP.PRG`, `RM.PRG`, `CAT.PRG` on `basm.bdd`.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Amended in**: A1
*   **Pointers**: `src/bcc.bddmanifest`, `src/basm.bddmanifest` (CRLF: keep it), `src/disc.bddmanifest` (the tools' lines and
    attributes), `src/makedisc`, `src/tests/test_e2e_bcc_disc.py`, `src/tests/test_disc_manifest_sources.py`, the basm e2e tests
    that boot `basm.bdd`.
*   **Definition of Done**: both manifests list the tools per D16; `./makedisc` builds all discs; the moved `at=12/0` start on
    `basm.bdd` breaks nothing; a booted `basm.bdd` runs `ls` and `cat` (an added e2e check, area `bcc64`, not `HAPPY`).
*   **Tests expected**: one e2e check per disc that the tools are there and run (may extend an existing module by adding a test).
*   **Tests to modify**: `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — add
    `"CAT.PRG"` after `"RM.PRG"` — D16 (owner, A1).

### T7 — String literal limit 254 bytes in `bc`, BCC and BCC3 (A3, D17)

*   **Goal**: D17 in both compilers: the host front end (every mode) rejects a literal over 254 bytes with
    `string longer than 254 bytes`; BCC3's check uses the same text; BCC gets no check (A5: its line limit already keeps
    literals far below 254, so `bcc.b` stays unchanged).
*   **Depends on**: `T8` (the build compiles `basm.b`/`basm2.b` with the host `bc`)
*   **Complexity**: `Medium`
*   **Amended in**: A6
*   **Pointers**: `src/bc/bc_grammar.py` / `bc_ast.py` (string literal), `src/bc/bc_tok.py` (`lex`), `src/bc/bc.py` (error
    reporting), `src/bcc64/bcc.b` / `bcc.h` (string token), `src/bcc64/bcc3.b`, compiler tests `src/bc/tests/`,
    `src/tests/test_e2e_bcc64_bcc_errors.py` (model for a BCC error e2e), `src/tests/e2e_bcc2_probe.py`.
*   **Definition of Done**: host: a 254-byte literal compiles, a 255-byte one is the error in flat, `--obj`, `--tok` and `--ir`
    (unit tests); `bcc.b` unchanged (A5); BCC3: the message text; the BCC2 probe's
    literal shortened to ≤ 254 bytes (its `STRW` coverage stays at the format level in `bc_tok_tests`).
*   **Tests expected**: compiler unit tests for the limit in each mode; the BCC3 errors module may gain a
    case for a hand-made `.IR` with a 255-byte string.
*   **Tests to modify**:
    *   `src/bc/tests/bc_tok_tests.py :: test_string_of_255_bytes_is_str` and `:: test_string_of_256_bytes_is_strw` — only the
        `lex(...)` line of each: lexing such a literal from source is now the error (D17, owner A3); the `stream`/`decode` asserts
        stay (format capacity).
    *   `src/tests/e2e_bcc2_probe.py` — its 272-byte literal becomes ≤ 254 bytes and the docstring's `STRW` remark is dropped
        (D17: the host `--tok` rejects it now).
    *   `src/tests/test_bcc2_probe_ops.py :: Bcc2ProbeOpsTests.test_probe_has_the_long_and_special_forms` — only its long-string
        assertion: `>= 256` becomes "an `LDS` of exactly 254 bytes" (the longest literal D17 allows, so the long string stays
        covered; owner A3/A4).
    *   `src/bc/tests/bc_ir_expand_tests.py :: IrExpandTests.test_strings_short_long_and_in_dsdi` — only its long literal: 300 →
        254 bytes (the longest D17 allows; the test keeps checking a long string; A5).
    *   `src/tests/test_e2e_bcc64_blink.py :: BlinkHelloTests.test_blink_hello_equals_blink_py_and_runs` — only its 300-byte
        literal: at most 254 bytes (D17; owner A6, cap lifted).
    *   `src/tests/test_e2e_bcc64_bcc3_errors.py` / `e2e_bcc3_probe.py` (files of this story) may change freely.

### T8 — Split the long table literals of `basm.b` / `basm2.b` (A3, D17)

*   **Goal**: no committed B source has a literal over 254 bytes; BASM and BASM2 behave exactly as before.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Amended in**: A3
*   **Pointers**: `src/bcc64/basm.b` (`basm_match`, the table of 4-character entries and its index string), `src/bcc64/basm2.b`
    (`basm2_form`, 10 characters per form), `basm.h`/`basm2.h` comments, `src/tests/test_basmi_forms.py`,
    `src/tests/test_basm2_forms.py`, `src/bcc64/CLAUDE.md` (BASM room), `scripts/code_size.py`.
*   **Definition of Done**: each table is split into literals of at most 254 bytes (a function's strings are not contiguous in
    memory: each has its own `0x00`, so the code picks the piece); the bcc64 e2e area (BASM/BASM2 identity, workflows) passes;
    BASM.PRG / BASM2.PRG sizes noted (BASM.PRG has about 7 KB of room).
*   **Tests expected**: the forms tests keep checking the whole table against `bc8183_isa.FORMS`.
*   **Tests to modify**: `src/tests/test_basm2_forms.py` — the regex that extracts `basm2_form`'s table as one literal reads the
    split pieces in order (D17, owner A3), the check itself unchanged; likewise `src/tests/test_basmi_forms.py` only if it extracts
    `basm_match`'s table literal.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` green.
*   **e2e**: `python3 run_tests.py --group e2e --area bcc64 < /dev/null` and `--changed origin/master --tier quick` during
    waves; the full `python3 run_tests.py < /dev/null` once before the PR.
*   **Observable**: `bcc3 b:hello` prints `ok`; `HELLO.O` equals `bc --obj hello.b`; `HELLO.IR` is gone; `BCC3.PRG` ≤ 30,640 B;
    the BCC3 step ≤ 8 M instructions; the full chain on the machine links and runs `hello`; errors name the function and leave
    no `.O`.

---

## 6. Fact-Integrity Checklist

| Check | Status |
| :--- | :--- |
| Every AC maps to a task (AC 1 → T2/T3; AC 2 → T4; AC 3 → T4; AC 4 → T2/T5; AC 5 → T4/T5; AC 6 → T3/T4; AC 7 → T5; roadmap checkbox → T2/T4/T5) | Yes |
| Prerequisites verified closed on master (#104 #105 #107 #118 #121 #34 #211–#214 #216 #247) | Yes |
| Oracle verified: `bc_ir.expand` + `bc81asmc --obj` = `bc --obj` (C27, `bc_ir_corpus_tests.py`); record order read in `bc81asmc_obj.compile_object` | Yes |
| Corpus facts measured on `bf2ec84` (max section 859 B, max IR per function 744 B, max strings 297 B / 12 per function, max labels 83 per module, max symbols 71; no raw `asm`, no local function in the corpus) | Yes |
| Speed facts measured on `bf2ec84` (BLINK helloworld link ≈ 10.2 M instructions; BCC ≈ 7.3 M and BCC2 ≈ 4.0 M from C26/C28) | Yes |
| `Tests to modify` searched (pinned lists naming bcc64 headers and the `bcc.bdd` catalog) | Yes |
| No Assumption blocks correctness (A1 is about test splitting only) | Yes |
| Code-size rule: new program row only, other programs 0 % | Yes |

**Self-review note**: the one real divergence from the issue text is forward jumps (fixes vs. filled in place); byte identity
(AC 1) decides it, recorded in the conflict log and D2. AC 2 and AC 5 readings (D6, D11) are flagged for the PR.

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner (in session): file tools on `bcc.bdd` and `basm.bdd` (missing-task) | accepted (owner decision) | D16; new T6; T5 amended (depends on T6, documents D16) |
| A1 | test-conflict: `test_e2e_bcc_disc` catalog list pins `bcc.bdd` | accepted: D16 deliberately adds `CAT.PRG` | T6 `Tests to modify` |
| A2 | wrong-fact: §2.4 lists a 255-byte string limit the oracle does not have | accepted (D1: identity) | §2.4 limit removed; D17 |
| A2 | missing-task: split long string lines like `BofWriter.code` | accepted | new T7 |
| A3 | contradiction: owner keeps a 254-byte limit instead of A2's split | accepted (owner decision) | D17 rewritten; A2's split dropped |
| A3 | missing-task: the limit in `bc` (all modes), BCC, BCC3 | accepted | T7 amended in place (not started) |
| A3 | missing-task: split basm/basm2 table literals | accepted | new T8; T7 depends on T8 |
| A3 | test-conflict: bc_tok lex lines, BCC2 probe literal, basm2 forms regex | accepted: D17 deliberately changes what they assert | T7/T8 `Tests to modify` |
| A4 | test-conflict: `test_bcc2_probe_ops` needs an `LDS` ≥ 256 bytes | accepted: D17 deliberately makes it impossible from source | T7 `Tests to modify` (assert a 254-byte `LDS`) |
| A5 | test-conflict: `bc_ir_expand_tests` compiles a 300-byte literal | accepted: D17 deliberately rejects it | T7 `Tests to modify` (254 bytes) |
| A5 | wrong-fact: a BCC check is unreachable (80/120-character lines) | accepted | D17: no BCC check, `bcc.b` unchanged; BCC e2e case dropped |
| A6 | test-conflict: `test_e2e_bcc64_blink` hello has a 300-byte literal | accepted (owner lifted the cap: "fix the tests and proceed") | T7 `Tests to modify` |
