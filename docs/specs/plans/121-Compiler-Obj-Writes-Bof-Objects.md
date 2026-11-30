# Compiler --obj Writes BOF Objects Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A3`

> This plan captures **what** to build and **why**. It does not contain implementation code.
> Re-run 2026-11-30 after #117 merged: OQ-1/OQ-2 closed against the merged `src/blink.py` (see §3.2). The
> re-check changed D4/D5 (the entry stub lives at the head of `F_main`'s section, `runtime.basm` is untouched) and
> fixed the stub's last instruction (`ret`, since `bc.py` compiles with `hardkill=False`).

---

## 1. Problem Statement

*   **Context**: Issue #121, roadmap step 39 (phase 3, `docs/analysis/08-self-hosted-roadmap.md`), design in
    `docs/analysis/07-self-hosted-compiler.md` "Host prerequisites" item 2. The pieces it builds on are on `master`:
    BOF v1 and the ABI (#113, G15/G16), `bc81asmc --obj` (#115, A14), `runtime.basm` (#116, C11), raw `asm` and
    `#link` (#120, C10), labels without `nop` (#104, C7). Today `bc` writes one flat image per program (C5):
    function labels are generated (`FNAME0001`), the runtime is pasted in, and `#link` is recorded but changes nothing.
*   **Goal**: `bc --obj file.b` writes `file.o`, a BOF v1 module that `blink.py` (#117) links with `RUNTIME.O` and other
    modules into a program that runs.
*   **In scope**: `bc --obj` (an object-mode `.basm` plus `bc81asmc --obj`), `F_name` symbols, externals from prototypes,
    one section per function with its strings, `de`/`ad` records, the entry stub and program cells in `F_main`'s section,
    tests, and `docs/03-compiler.md`.
*   **Out of scope**: switching disc builds to linking (#122+), library split (`.h` + `.o`, roadmap item 5),
    changing `runtime.basm`, `G_name` globals (the compiler rejects globals), moving `asm "…"` (#127), #188's two-pass `--obj`.

### 1.1 Acceptance criteria (from the issue, verbatim)

*   **AC-1**: `helloworld` built by `bc --obj` + `blink.py` runs; so does a program of two modules joined by `#link`.
*   **AC-2**: Output identical across runs.
*   **AC-3**: Without `--obj` the output is unchanged.
*   **AC-4**: `docs/03-compiler.md` documents `--obj`.

Facts closed from the issue's Proposal: `.o` goes through `.basm` and `bc81asmc --obj`; `name` → global `F_name`;
a prototype without a body → external reference; one section per function, strings after its code; `#link` → `de`;
`#code`/`#heap`/`#codelimit` → `ad`; runtime helpers are external references to `RUNTIME.O`.

### 1.2 Prerequisites (re-verified on `origin/master` abd3e5c, 2026-11-30)

*   Closed: #104, #113, #115, #116, #117 (PR #189, `src/blink.py`, decision G17), #120.
*   Merged blink (`src/blink.py`): module list `RUNTIME`, `NAME`, then each `de` in order; roots = SECTABS + the
    entry (first section of RUNTIME) + the section **defining** `F_main`, which is placed right after the entry;
    `__end` = address after the last placed byte, `__heap` = the `#heap` address and **undefined without `#heap`**;
    a duplicate global (across modules) is an error; output `name.prg` beside the main object; `--lib DIR` (default `src/bc/`).
*   `runtime_entry` today is the 8-byte head only and falls through into `F_main`'s section. The #117 tests rely on
    that: `test_e2e_blink` (an asm `F_main` that ends with `ret`, no `#heap`) and `test_blink.RealRuntimeTests`
    (kept set exactly `{runtime_entry, F_main, printstr, print_newline}`). Both are protected baseline tests.
*   **Open: #188** (two-pass `--obj`). It changes `.o` bytes but not the BOF v1 layout. Tests pin structure and the
    run result, not `.o` bytes (as #116/#117 did). AC-2 compares two runs of the same build.
*   The assembler writes `de` from a `#link` line (`bc81asmc_pre.py`/`bc81asmc_obj.py`, A13/A14), but has **no
    syntax for `ad`** (`bof.BofWriter.addr` and the kinds 0/1/2 exist).
*   Decision ids on master: last are A14, C12 (#118), D12, G17. This story takes **C13** and **A15**.

### 1.3 Technical Summary

*   **Touched areas**: `src/bc/bc.py` (CLI, `--obj`), `src/bc/bc_ast.py` (object-mode emit: labels, sections,
    externs, entry stub, program cells), `src/bc81asmc/` (an `ad` source form), tests in `src/bc/tests/`,
    `src/bc81asmc/tests/` and an e2e test in `src/tests/`, `docs/03-compiler.md`, `docs/02-assembler.md`, design decisions.
    `src/bc/runtime.basm` and `src/bc/bc_stdlib.py` are **not** changed.
*   **End-state observable behaviour**: `python3 bc/bc.py --obj bdos/helloworld.b` writes `helloworld.o`. Then
    `python3 blink.py bdos/helloworld` writes `helloworld.prg`, which prints `Hello world!` and `10` on the emulator. A flat
    compile writes the same `.basm` as before.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### C2 diagram

```mermaid
flowchart LR
  b["file.b (+ #include .b/.h)"] -->|bc --obj| ob["file.obj.basm<br/>.global F_*, .extern, .sect per function, #link, #code/#heap lines"]
  ob -->|bc81asmc --obj| o["file.o (BOF v1)"]
  rt["runtime.basm"] -->|buildos: bc81asmc --obj| ro["src/bc/runtime.o"]
  o --> bl["blink.py (#117)"]
  ro --> bl
  m2["other.o (#link other)"] --> bl
  bl --> prg["file.prg at #code"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant BC as bc --obj
  participant AS as bc81asmc --obj
  participant BL as blink.py
  BC->>BC: compile as today, but label functions F_name, keep each function's strings beside it
  BC->>BC: no runtime paste, no tail; .extern for runtime + prototype names; stub + cells at the head of F_main's section
  BC->>AS: write object-mode .basm, run assembler in --obj mode
  AS-->>BC: file.o (ee/91/55/c0/fixups/de/ad)
  BL->>BL: RUNTIME first; runtime_entry falls through into F_main's section (stub: cells, cal :F_main, ret); __end/__heap
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The contracts are the repo's own: G15 (BOF v1), G16 (ABI, `F_name`), G17 (blink), C10, C11,
A13, A14.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Who holds the entry stub | C11: "the program entry stub moves into `runtime_entry` in #121" | G17 / merged blink: `runtime_entry` falls through into `F_main`'s section; #117's protected tests link a hand-written `F_main` without `#heap` against the real runtime | A stub in `runtime_entry` must name `__heap` (undefined without `#heap`) and `poke16`, which breaks `test_e2e_blink` and `RealRuntimeTests` | The stub goes at the head of `F_main`'s section, written by `bc --obj` (D4). `runtime.basm` is untouched. C11's note gets a pointer to C13 |
| `sys_stackhead`/`sys_heaphead` | C11: `.extern` in `runtime.basm`, defined per program by `bc`'s tail | Linker: no aliases in BOF v1; only blink knows the image end (`__end`) | The cell cannot be "the last byte" in a linked image | The module with `main` defines both as 2-byte global cells in `F_main`'s section; the stub stores `__end` in the stack-head cell (D5) |
| Stub end | Plan A0 draft: `kil` | `bc.py` compiles with `Context(..., hardkill=False)` → flat stub ends `ret` | — | `ret`, as flat |
| `ad` source form | Issue: `#code`/`#heap`/`#codelimit` → `ad` | `bc81asmc` has no `ad` syntax | Missing piece | D6 |
| Function labels | G16: `F_name` | `get_function_call_label` truncates to 10 chars, upper-cases and numbers | Flat output must not change | Object mode only (D2) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` | CLI (`--btap` today), `#link` collection (`linkNames`), `#code`/`#heap`/`#codelimit` parsing | Add `--obj`. Write `.obj.basm`, run the assembler in obj mode |
| `src/bc/bc_ast.py` | `Context` (labels, `link_functions` DCE, `add_stdlib`, `add_preamble`), `PROGRAM.emit` (entry stub), `FUNCTION_DECLARATION` (prototypes, labels), `EXPRESSION_CALL` | Object-mode switches |
| `src/bc81asmc/bc81asmc_pre.py`, `bc81asmc_obj.py`, `src/bof.py` | Pre-pass and obj writer, `BofWriter.addr` | Add the `ad` source form (D6) |
| `src/bc/tests/`, `src/bc81asmc/tests/` | Unit tests | Add |
| `src/tests/test_e2e_*.py`, `src/tests/e2e_areas.py` | AC-1 e2e (compiler area) | Add and register |
| `docs/03-compiler.md`, `docs/02-assembler.md`, `docs/specs/memory/design-decisions.md` | AC-4. New decisions C13 and A15; pointer from C5/C11 | Change |
| `.gitignore` | `*.obj.basm` beside a `.b` | Check / add |
| `scripts/code_size.py`, `src/bc/code_size.csv` | AC-3 proof (`--check` delta 0, no "code changed") | Run only |

### 2.4 Key Algorithms & Behaviour

*   **Object mode is a second emit mode of the same compiler.** Parsing, scopes and codegen templates are shared.
    The mode changes only labels, layout, the entry and what is pasted. `--obj` with `--btap` is a usage error.
*   **Symbols** (amended in A1): a function with a body **defined in the main source file** is the global `F_name`
    (full name, case kept, no number), and its section is named `F_name`. A function whose body comes from an
    `#include`d `.b` file is **module-private**: its own section (named `F_name` too; section names need not be unique
    across modules), its label not `.global` (a local label in BOF), so two modules that include the same library each
    carry a private copy and never clash in blink (only globals must be unique, `src/blink.py` duplicate-symbol check). A prototype without a body in this compile is `.extern F_name`. Runtime labels that generated code
    or `asm` strings reference (`poke16`, `printstr`, `stackvarget8`, `os_metacall`, …) are `.extern` (only the ones
    referenced). Jump/data labels inside a function stay local.
*   **Sections**: one `.sect F_name` per function, in source order. Its code is followed by its strings and data
    (today's per-chunk `data` slice, `Context.chunks`). Dead-code elimination is the linker's job in object mode: every
    function with a body is written (D3), including the private copies of `#include`d `.b` files (blink drops the unused sections).
*   **Declarations come first** (A14 one-pass rule): all `.global`, `.extern` and `#link` lines go before the first `.sect`.
*   **Records from directives**: each `#link NAME` → a `#link NAME` line → `de`. `#code`/`#heap`/`#codelimit` →
    `#code ADDR` / `#heap ADDR` / `#codelimit ADDR` lines → `ad` kinds 0/1/2, in source order, repeats included (G15).
*   **Entry and program cells** (D4, D5), only in the module that defines `main`: the section `F_main` starts with the
    stub (falls through from `runtime_entry`, which blink places right before it), then the two 2-byte cells
    `sys_stackhead`/`sys_heaphead` (`.global`, jumped over or after the stub's `ret`), then `F_main:` and main's code and
    strings. The stub stores `:__end` into `sys_stackhead` (the software stack grows up from the image end), stores the
    heap address into `sys_heaphead` (`:__heap` when the compile saw `#heap`, else the literal default heap address
    as flat), `cal :F_main`, `ret`. A module without `main` is fine in object mode (no stub, no cells, no error).
*   **Determinism**: no time, path or set-order dependence in the `.basm` or `.o`. Building twice gives identical bytes (AC-2).
*   **Flat mode unchanged**: `code_size.py --check` must report delta 0 and no "code changed" for every program (AC-3).

---

## 3. Key Decisions & Assumptions

*   **D1 — CLI and files**: `bc --obj file.b` writes `file.obj.basm` (generated header like every bc output, ignored by
    git) and runs `bc81asmc --obj` on it to get `file.o` beside the source. Module name = the `.obj.basm` stem as the
    assembler derives it; if the assembler would name it `FILE.OBJ`/similar, bc passes or produces the source stem so the
    module is `FILE` (blink finds `NAME.o` by `#link NAME`). *Assumption*: a separate `.obj.basm` name so a flat `.basm`
    and an object `.basm` of the same program never overwrite each other. `.gitignore` and the CI "tracked `X.basm` beside
    `X.b`" guard must cover `X.obj.basm`.
*   **D2 — `F_name` only in object mode**: flat mode keeps its generated labels (AC-3). Object mode uses the full B
    name. A name the assembler or BOF cannot hold is an error naming the function. *Assumption*: no truncation, since a
    truncated global could collide across modules.
*   **D3 — No compiler DCE in object mode**: `link_functions` is skipped. Every defined function becomes a section, and
    blink drops the unused ones (G15).
*   **D3a — Included libraries are module-private** (A1, owner choice "A"): only functions defined in the main source
    file are exported (`.global F_name`). Functions from `#include`d `.b` files get local labels in their own sections,
    so a main module and a `#link`ed module that both `#include std.b` link fine; a library function used by both is
    linked twice (one copy per module), like every flat program today. A prototype whose body is in an included `.b`
    resolves to that private copy, not to an extern. Compiling libraries once as their own objects (`#include X.b` →
    `X.h` + implicit `#link X`) is the owner's option "B", moved to #126 (roadmap step 44), which replaces D3a.
*   **D4 — Entry stub at the head of `F_main`'s section** (changed on the re-run, replaces C11's "moves into
    `runtime_entry`" note): blink already places `F_main`'s section right after `runtime_entry` and the entry falls
    through. Writing the stub there keeps `runtime.basm`, `bc_stdlib.py`, the flat paste and #117's tests unchanged.
    The stub ends with `ret` (flat uses `hardkill=False`).
*   **D5 — Program cells**: the module with `main` defines `sys_stackhead` and `sys_heaphead` as 2-byte global cells
    in `F_main`'s section; `runtime.basm` keeps its two `.extern`s. The stack-head cell holds `__end` (flat: the cell is
    the last label and holds its own address + 2; same meaning, stack area after the image). Heap: `:__heap`. **Amended in A3 (owner):** a module that defines `main`
    without `#heap` is a compile error in object mode (the old literal default 0x3000 lies inside bdos when the program
    is linked at 0x6000); modules without `main` need no `#heap`.
*   **D6 — `ad` in the assembler**: `bc81asmc`'s pre-pass accepts `#code ADDR`, `#heap ADDR`, `#codelimit ADDR` lines
    (the same spelling as B) and, in `--obj` mode, writes an `ad` record for each, in order. In flat mode the line is
    dropped (a flat program's `.org` still comes from bc). A malformed line is a positioned error. New decision A15.
*   **D7 — Two-module AC-1 program** (amended in A1): new fixtures, a main module that `#link`s a second B module and
    calls a function of it through a prototype, plus that module (no `main`). **Both modules `#include` the same `.b`
    libraries (e.g. `std.b`, `stdio.b`) and both call the same library function**, so the shared-library case (D3a) is covered.
    Each is compiled with `bc --obj`, linked by `blink.py` and run on the emulator. Kept light (G13).
*   **D8 — How AC-1 runs**: like `src/tests/test_e2e_blink.py`: in a temp dir, assemble `runtime.basm --obj`, build the
    objects, `blink.py NAME --lib <tmp>`, `h.disc_put` the `.prg` onto a copy of `os.bdd`, run it from the shell, assert
    markers and the shell prompt after the program.
*   **D9 — Decision records**: C13 (object mode of `bc`: F_name, sections, externs, stub/cells, `.obj.basm`), A15 (`ad`
    lines). C5's "superseded by G16 from phase 3" and C11's stub note get a pointer to C13.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Function symbol | `F_name`, full name | G16 | bc object mode |
| Object `.basm` name | `file.obj.basm` | D1 | bc.py |
| Section per | function (code, then its strings) | Issue, G15 | bc object mode |
| Entry stub | head of `F_main`'s section, ends `ret` | D4, flat `hardkill=False` | bc object mode |
| Program cells | `sys_stackhead`, `sys_heaphead` globals in `F_main`'s section | D5 | bc object mode |
| Included `.b` functions | module-private (local labels, own sections) | D3a, A1 | bc object mode |
| `runtime.basm` | unchanged | D4 | — |
| Flat output | byte-identical | AC-3 | `code_size.py --check` |
| New decision ids | C13, A15 | §1.2 | design-decisions.md |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| ~~OQ-1~~: `blink.py` (#117) not on `master` | — | **Closed 2026-11-30**: #117 merged (PR #189); branch merged with `origin/master` abd3e5c | — |
| ~~OQ-2~~: D5/D8 rest on #117's plan, not merged code | — | **Closed 2026-11-30**: read `src/blink.py` (`MAIN_SYMBOL`, `END_SYMBOL`, `HEAP_SYMBOL`, `_mark`, `_layout`) and its tests. `__end`/`__heap`/F_main placement match; `__heap` is undefined without `#heap` and #117's protected tests link the real runtime without `#heap`, so D4/D5 were changed to keep the stub out of `runtime.basm` (flagged in the PR as a deviation from C11's note) | Owner to confirm the stub placement in the PR |

---

## 4. Task Breakdown

### T1 — `ad` lines in bc81asmc

*   **Goal**: the assembler pre-pass accepts `#code`/`#heap`/`#codelimit ADDR`. `--obj` writes an `ad` record for each, in order, and flat mode ignores it (D6).
*   **Depends on**: —
*   **Complexity**: Low
*   **Files**: `src/bc81asmc/bc81asmc_pre.py`, `bc81asmc_obj.py`, `src/bof.py` (reference), `docs/02-assembler.md`, design decision A15.
*   **Definition of Done**: `--dump` shows `ADDR` records in order, with repeats. A malformed line is a positioned error. Flat outputs are byte-identical (`code_size.py --check`).
*   **Tests**: assembler unit tests in `src/bc81asmc/tests/`: each kind, repeats, malformed, flat no-op.
*   **Tests to modify**: None

### T2 — `bc --obj`

*   **Amended in**: A2 (Depends on now T1, T5)

*   **Goal**: object-mode emit (D1–D5) and `#link`/`#code`/`#heap`/`#codelimit` lines. `bc.py --obj` writes `file.obj.basm` and runs the assembler in obj mode to write `file.o`.
*   **Depends on**: T1
*   **Complexity**: High
*   **Files**: `src/bc/bc.py`, `src/bc/bc_ast.py`, `.gitignore`, `src/bc/tests/`.
*   **Definition of Done**: helloworld and the D7 fixtures compile to `.o` files. The dump shows one `SECTSTAT` per function, a `GLOBL F_name` for each function defined in the main source file and none for functions from `#include`d `.b` files (D3a), `GLOBL sys_stackhead`/`sys_heaphead` only in the module with `main`, an `EXTRN` per prototype and referenced runtime label, `NEED` per `#link`, and `ADDR` per directive. Linking helloworld with `blink.py` against `runtime.o` succeeds. Two runs are byte-identical. Flat `code_size.py --check` delta 0, no "code changed". `runtime.basm` unchanged.
*   **Tests**: compiler unit tests in `src/bc/tests/`: symbols, included-library functions not global (D3a), two objects that include the same `.b` link with blink without a duplicate symbol, prototype → extern, strings in their function's section, stub/cells only with `main`, module without `main`, `de`/`ad`, determinism, `--obj --btap` error, a blink link of the result (no emulator).
*   **Tests to modify**: None (flat output unchanged; the runtime is not touched)

### T5 — Leading `_` in bc81asmc identifiers

*   **Amended in**: A2
*   **Goal**: the assembler accepts identifiers starting with `_` (labels, `.extern`, `.global`, references), so object `.basm` can name the linker symbols `__end`/`__heap` (G17).
*   **Depends on**: —
*   **Complexity**: Low
*   **Files**: `src/bc81asmc/bc81asmc_grammar.py`, assembler tests, `docs/02-assembler.md`, note in A15.
*   **Definition of Done**: `.extern __end` + `.mv dsdi, :__end` assemble with `--obj` (EXTRN + fix); flat outputs byte-identical (`code_size.py --check`).
*   **Tests**: assembler unit tests: leading underscore in label/extern/global/reference.
*   **Tests to modify**: None

### T6 — Missing `#heap` is an error in object mode

*   **Amended in**: A3
*   **Goal**: `bc --obj` on a module that defines `main` and has no `#heap` line fails with an error naming `#heap` (exit 1, no `.o` written); the stub always uses `:__heap`. Modules without `main` and flat mode are unchanged.
*   **Depends on**: T2
*   **Complexity**: Low
*   **Files**: `src/bc/bc_ast.py`, `src/bc/bc.py`, `src/bc/tests/bc_obj_tests.py` (added by this story), `docs/03-compiler.md`, decision C13.
*   **Definition of Done**: the error case and the no-`main`-without-`#heap` case are tested; flat `code_size.py --check` +0; docs/C13 say so.
*   **Tests to modify**: `src/bc/tests/bc_obj_tests.py :: test_stub_without_heap_uses_the_literal_default` and any test in that file compiling a `main` module without `#heap` in object mode — reason: A3 makes that an error (the file is new in this story, not a baseline test)

### T3 — AC-1 e2e: linked helloworld and a two-module program

*   **Amended in**: A1

*   **Goal**: build with `bc --obj` + `blink.py` and run on the emulator (D7, D8).
*   **Depends on**: T2
*   **Complexity**: Medium
*   **Files**: `src/tests/test_e2e_*.py` (new module), fixtures (B sources inline in the test or under `src/bc64/testdata/e2e/`), `src/tests/e2e_areas.py` (compiler area, not HAPPY).
*   **Definition of Done**: both programs print the expected output and return to the shell; in the two-module program both modules `#include` the same `.b` libraries and call the same library function (D7, D3a); the module runs in tens of seconds.
*   **Tests to modify**: None

### T4 — Docs

*   **Goal**: `docs/03-compiler.md` documents `--obj` (AC-4), with decision C13 and pointers from C5/C11; root/`src/bc` `CLAUDE.md` line on `bc --obj` updated from "will".
*   **Depends on**: T2
*   **Complexity**: Low
*   **Files**: `docs/03-compiler.md`, `docs/specs/memory/design-decisions.md`, `CLAUDE.md`, `src/bc/CLAUDE.md` (if it lists CLI flags).
*   **Tests to modify**: None

---

## 5. Verification

*   `python3 run_tests.py --group unit`, `--group e2e --tier happy`, `--group e2e --changed origin/master`; full `python3 run_tests.py < /dev/null` before the PR.
*   `python3 scripts/code_size.py --check` (AC-3).
*   Build helloworld's object twice and `cmp` (AC-2).

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | Yes | blink symbols read from merged `src/blink.py`; decision ids from master |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | D1/D2 are low-stakes defaults; D4/D5 flagged for owner confirmation |
| No unresolved Open Questions (for `FINAL`) | Yes | OQ-1/OQ-2 closed 2026-11-30 |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the re-run moved the stub out of `runtime.basm` (D4) because a stub there must reference
`__heap` and `poke16`, which breaks #117's protected tests (`test_e2e_blink`, `RealRuntimeTests`). This is the
conservative reading; it is reversible later (#122+) without changing the `.o` contract of user modules.

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | missing-requirement (owner): included `.b` library functions module-private, only main-file functions global | Accepted — verified: blink rejects only duplicate globals (`src/blink.py` duplicate-symbol check), so D3 as written made two modules sharing `std.b` unlinkable. Owner chose option A; option B (libraries as objects) moved to #126 | New D3a, §2.4 Symbols/Sections, Decision Lock row; T2 amended (DoD, tests) |
| A3 | wrong-fact (owner): missing `#heap` → error in `--obj` | Accepted — verified: the 0x3000 fallback lies in bdos (0x0f00–0x5d00) for a program at 0x6000 | D5 amended; added T6 |
| A2 | missing-task (T2): leading `_` identifiers in bc81asmc | Accepted — verified at `bc81asmc_grammar.py:40`; without it no module can reference `__end`/`__heap` | Added T5; T2 depends on T5 |
| A1 | missing-test (owner): D7 program shares `.b` includes between both modules | Accepted — covers D3a end to end | D7 and T3 amended (DoD) |
