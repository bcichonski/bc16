# #125 bdio entry stub calling a B dispatcher, and the remaining asm in bdio/bdos/shell (+ bcc64) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: #122 moved the 30 asm-only library routines into `src/bdos/*a.basm` modules, #123 moved `printf` and #124 cleaned
    the allocator. What is left of `asm "…"` text is 48 lines in `src/bdos` (`bdio.b` 42, `bdos.b` 5, `stdio.b` 1) and, since #119,
    105 lines in `src/bcc64` (`basm.b`: `basm_scan`, `basm_strip`; `basm2.b`: `basm2_look`). #127 removes `asm "…"` from shared
    code (owner decision: host-only behind `--asm-extensions`), so it needs all of them gone.
*   **Goal**: no `asm "…"` line in any `.b`/`.h` under `src/bdos` **and `src/bcc64`**; every assembly routine lives in a `.basm`
    module and follows G16; boot, the shell, every utility and BASM/BASM2 pass the e2e suite; BDOS.SYS size is recorded before
    and after and stays below `#codelimit 0x5d00`.
*   **In scope**:
    *   the bdio entry: an assembly stub `bdio_call:` (entered by bcOS through slot `0x37`) that saves A, CSCI, DSDI, builds a frame
        and calls the plain-B dispatcher `bdio_dispatch(regA, regCSCI, regDSDI)`;
    *   small assembly helpers for `bdio_configure`, `bdio_iosec`, `bdio_setdrive`, `bdio_execute`, the shell `main`
        (slot install, `kil`) and `putdecwnl`;
    *   **scope extension by the owner (2026-12-01, mid-run: "extend the scope")**: the three asm functions of `src/bcc64`
        (`basm_scan`, `basm_strip` in `basm.b`; `basm2_look` in `basm2.b`) move to modules too. The issue's AC names only
        `src/bdos`; this deviation is deliberate and is flagged in the PR;
    *   the compiler support the stub needs: in a flat build, an assembly module must be able to call a B function by its G16
        name `F_name` (today only the reverse direction exists, C14);
    *   docs and design decisions.
*   **Out of scope**: removing `asm "…"` from the compiler (#127); linking programs with blink (#126); raw-byte `asm` items (#120)
    are not used (see D-2); the `src/bc/code/*` samples (outside both folders).

### 1.1 Technical Summary

*   **Touched**: `src/bc/bc_ast.py` (+ `bc.py` as needed), `src/bdos/bdio.b`, `bdos.b`, `stdio.b`, `bdioa.basm`, `bdosa.basm`,
    `src/bcc64/basm.b`, `basm2.b`, new `src/bcc64/basma.basm`, `basm2a.basm`, `src/buildasm`, root `.gitignore`, tests, docs.
*   **New patterns**: flat `bc` gives a B function the label `F_name` when a loaded module references it (assembly → B calls in
    flat builds); an "entry from outside B" stub in a library module (G16's last-but-one rule, made real).
*   **Infrastructure changes**: none. Memory map unchanged.
*   **End-state observable behaviour**: identical sessions (all e2e goldens unchanged); `grep 'asm "' src/bdos src/bcc64` finds
    nothing in `.b`/`.h`; BASM.PRG/BASM2.PRG sizes unchanged (+0); BDOS.SYS grows by a small amount, recorded.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `bc` compiler (flat module paste, C14) | repo owner |
| bdos (`bdio.b`, `bdos.b`, library modules) | repo owner |
| bcc64 (BASM, BASM2) | repo owner |

#### Flow diagram (bdio call from a user program)

```mermaid
sequenceDiagram
    participant Shell as bdos main (B)
    participant Exec as bdio_execute (B)
    participant Run as F_bdio_run (bdioa)
    participant Prog as user program
    participant Bcos as bcOS os_metacall, slot 0x37
    participant Stub as bdio_call stub (bdioa)
    participant Disp as bdio_dispatch (B)
    Shell->>Shell: bdio_install() writes :bdio_call into slot 0x37
    Shell->>Exec: run NAME.PRG
    Exec->>Run: bdio_run(BDIO_USERMEM)  (B call: stackhead moves past Exec's frame)
    Run->>Prog: cal csci
    Prog->>Bcos: F=0x37, A, CSCI, DSDI (bdosh F_bdio_call)
    Bcos->>Stub: jump through slot
    Stub->>Disp: args regA/regCSCI/regDSDI at stackhead+0/+1/+3, cal F_bdio_dispatch
    Disp-->>Stub: result in csci
    Stub-->>Prog: ret (result in csci)
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Scope | Issue AC: "No `asm "…"` left in `src/bdos`" | Owner mid-run: "extend the scope" (to `src/bcc64`) | AC narrower than the owner's request | Do both; AC-1 is met as written and extended to `src/bcc64` (AC-3). Flagged in PR. |
| Helpers vs raw asm | Issue: "small assembly helpers, or raw-byte `asm` (#120)" | — | Either is allowed | Assembly helpers only (Decision D-2). |
| Calling B from a module | G16: an assembly routine calls B as `F_name` | Flat `bc` labels B functions `FNAMEnnnn` (only prototype-only functions exported by a module get `F_name`, C14) | The stub cannot call the dispatcher in today's flat build | New compiler rule (Decision D-1, decision **C17**). |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` (`get_function_call_label`, function-definition label, `module_labels`, `link_functions`/DCE closure of module fragments), `src/bc/bc.py` | Flat paste of `#link`ed modules (C14) and DCE (C9). | Change: a B function with a body that a loaded module references as `F_name` is labelled `F_name`; DCE keeps it when the referencing module fragment is kept. |
| `src/bc/tests/` (C14 module tests, e.g. the module-paste / DCE test files) | Compiler unit tests. | Add tests. |
| `src/bdos/bdio.b` | `bdio_configure`, `bdio_iosec`, `bdio_setdrive` (FDD port `out`s), `bdio_execute` (`cal csci`), `bdio_call` (entry + dispatcher). | Change: plain B, prototypes for new module routines; `bdio_call` becomes `bdio_dispatch(byte regA, word regCSCI, word regDSDI)`. |
| `src/bdos/bdioa.basm` | bdio's assembly module (`#link bdioa` already in `bdio.b`). | Change: add `F_bdio_fddout`, `F_bdio_run`, `F_bdio_install` (+ the `bdio_call:` stub inside the install section). |
| `src/bdos/bdos.b`, `src/bdos/bdosa.basm` | Shell `main`: slot install and `kil`. | Change: call `bdio_install()`; new `F_bdos_halt` in bdosa (`kil`). |
| `src/bdos/stdio.b` | `putdecwnl`'s `cal :print_newline`. | Change: call `putnl()` (existing `F_putnl`). |
| `src/bcc64/basm.b`, `basm2.b`; new `src/bcc64/basma.basm`, `basm2a.basm` | The three hot-loop asm functions of BASM/BASM2. | Move bodies into modules (#122 method, bytes identical), `.b` keeps prototype + `#link`. |
| `src/buildasm` | Stages `src/bdos` + `src/bcc64` sources in `build/asm` and builds BASM/BASM2. | Change: also stage `src/bcc64/*.basm`; fix its file mode (committed 100644 by #119, so `./buildapps` fails with "Permission denied" in a fresh worktree). |
| root `.gitignore` | `src/bdos/*.basm` exceptions; bcc64 `.basm` next to a `.b` is compiler output. | Add `!src/bcc64/basma.basm`, `!src/bcc64/basm2a.basm` (check that `basm.basm`/`basm2.basm` outputs stay ignored). |
| `scripts/code_size.py`, `src/bc/code_size.csv` | Size record; already copies hand-written `.basm` modules of `src/bcc64`. | `--record` after the change (append-only). |
| `src/tests/test_bdos_modules.py` | Pins the module routine set (`MODULES`, the 33-routine count). | Modify (see Tests to modify). |
| `src/tests/test_e2e_basm_lib_4.py` (bdosa), `test_e2e_basm_lib_6.py` (bdioa) | BASM on the BC64 assembles bdosa/bdioa and must match `bc81asmc --obj`. | Unchanged tests; must keep passing with the bigger modules (BASM table limits, ~1.9 s/line). |
| `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/03-compiler.md`, `docs/specs/memory/design-decisions.md`, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bcc64/CLAUDE.md` | Reference + rules ("bdio_call in bdio.b dispatches on A", "New bdio call" rule, module list, C14). | Update; new decisions C17, D13. |

Note: `src/bc/code/*` and `src/bdos/debug.b` — `debug.b` is in `src/bdos`; the agent of T2 must grep all `src/bdos/*.b|*.h`
(not only the files listed) and remove every `asm "…"` there (AC-1 is folder-wide). At planning time the grep found asm only in
`bdio.b`, `bdos.b`, `stdio.b`.

### 2.4 Key Algorithms & Behaviour

*   **Stub contract (bdio entry, D13).** bcOS jumps to `bdio_call` with A = call number, CSCI = param1, DSDI = param2 and a return
    address on the CPU stack. The stub has no frame of its own, so per G16 it does not move `sys_stackhead`: it stores
    `regA` (byte, offset 0), `regCSCI` (word, offset 1) and `regDSDI` (word, offset 3) at the current `sys_stackhead` with the
    runtime store helpers (the same helpers generated code uses for call arguments), calls `F_bdio_dispatch`, and returns with
    the dispatcher's result in CSCI. The CPU stack is balanced on return. Argument layout mirrors the program side
    (`bdosha.basm`'s `F_bdio_call(byte subCode, word param1, word param2)`).
*   **Why the frame is safe.** Today the B `bdio_call` puts its locals at the current `sys_stackhead`, which during a program run is
    the frame base of `bdio_execute` — the program's bdio calls overwrite `bdio_execute`'s locals (e.g. `fclosed`, `fhandle`).
    After the change, `bdio_execute` starts the program through the B call `bdio_run(addr)`; a B call moves `sys_stackhead`
    past the caller's declared locals, so the dispatcher's frame lies above `bdio_execute`'s. `F_bdio_run` is a leaf: it reads
    its argument, `cal`s it, returns. Any other entry into the stub happens only from a program started this way.
*   **Dispatcher.** `bdio_dispatch` is the current `bdio_call` body without the asm prologue, with the three registers as parameters
    instead of locals filled by asm. Branches, call numbers and results are unchanged. `byte regA` (A is 8-bit); comparisons
    against the `BDIO_*` call numbers behave the same.
*   **FDD port output.** One leaf routine `bdio_fddout(byte value)` writes `value` to `FDD_PORT` (`0x…` from `bdioh.h`). The B code
    sequences the bytes exactly as the asm did: configure = `FDD_CMD_CONFIG`, high byte of `Pmembuf`, low byte; iosec = `fddcmd`,
    `track`, `sector`; setdrive = `FDD_CMD_SETDRVA + drive`. Same port, same byte order ⇒ same device protocol.
*   **Slot install.** `bdio_install()` (bdioa) writes the address of `bdio_call` into `BCOSMETA_BDOSCALLADDR` (slot `0x37`,
    `0x007a`), as the four asm lines of `main` did. The stub code lives in the same `.sect F_bdio_install` (after its `ret`), so
    the section that installs the stub always brings the stub along, and every module section stays a global `F_name` section.
*   **Halt.** `bdos_halt()` (bdosa) executes `kil`; `main` calls it where `asm "kil"` was.
*   **Flat label rule (C17).** In a flat build, when a pasted module section references `F_name` (`:F_name` operand, declared
    `.extern F_name`) and the program defines a B function `name` with a body, that function's label is `F_name` (not
    `FNAMEnnnn`), and the C9/C14 closure keeps the function whenever the referencing fragment is kept. Programs whose modules
    reference no B function produce byte-identical and text-identical `.basm` (code_size `--check` delta 0 for all of them
    except bdos). A module referencing `F_name` that is neither a module export nor a B function with a body stays an
    unresolved-label error at assembly time (no new error path needed unless the agent finds one cheap). `--obj` mode already
    uses `F_name` and is unchanged.
*   **bcc64 modules.** `basm_scan`, `basm_strip` → `src/bcc64/basma.basm`; `basm2_look` → `src/bcc64/basm2a.basm`, written from
    the compiled bodies (CLAUDE.md "New assembly routine" method: parameter load = `mov a, off` + `cal :stackvar8gt16`, then the
    asm lines, then `ret`), internal labels keep their routine-name prefix. `basm.b`/`basm2.b` keep the prototype and a `#link`
    line. Flat `#link` finds the module in the main source's folder (C14), which is `build/asm` for `buildasm` and the temp copy
    for `code_size.py` (already copies standalone `.basm`). BASM.PRG has 263 B left: the move must be **+0 B** for both programs.

---

## 3. Key Decisions & Assumptions

*   **D-1 (C17)**: assembly modules call B functions as `F_name` in flat builds too, by relabelling only the B functions a loaded
    module references. Rejected: a fixed-address jump table, or giving every B function `F_name` (churns every program's `.basm`
    text). Bridge until #126 like C14.
*   **D-2**: assembly helpers in modules, no raw-byte `asm` items. Raw bytes would hard-code opcodes and addresses in B source
    (`.mv` to a label needs a label anyway), and #127 is moving the language away from inline assembly.
*   **D-3 (D13)**: the bdio entry is an assembly stub + B dispatcher with the frame rule of §2.4; program launch goes through
    the B call `bdio_run` so the dispatcher's frame never overlaps `bdio_execute`'s. Record as decision **D13** (bdos series; the
    last D id is D12). C17 is the next free C id (C16 by #119). Check `origin/master`'s last ids right before the PR (parallel
    stories collide on ids).
*   **D-4**: one generic `bdio_fddout(byte)` instead of three special-purpose port routines: fewer module lines (BASM e2e cost
    ~1.9 s/line) at the price of a few B call bytes in BDOS.SYS (17,966 B before; ~10 KB headroom to `0x5d00`).
*   **D-5**: `putdecwnl` calls `putnl()` (existing module routine), not a new helper.
*   **D-6 (owner)**: scope extended to `src/bcc64` (AC-3/AC-4 below). Flag in PR and post on the issue.
*   **D-7**: fix `src/buildasm`'s missing exec bit (pre-existing #119 defect, needed to build in a fresh worktree). Flag in PR.
*   **Assumption (non-blocking)**: no code other than programs started by `bdio_execute` calls bdio through slot `0x37`
    (grep: bcOS doesn't use slot `0x37` itself; bdos calls bdio functions directly). If the agent finds otherwise, the stub rule
    still holds as long as the caller's frame is below `sys_stackhead`.

### Acceptance criteria (as planned)

| AC | Text | Verified by |
| :--- | :--- | :--- |
| AC-1 | No `asm "…"` left in `src/bdos` (`.b`/`.h`); boot, the shell and every utility pass the e2e suite. | guard unit test (T4) + full `run_tests.py` |
| AC-2 | `BDOS.SYS` size before (17,966 B, `bdos/bdos` row 2026-12-01) and after recorded; stays below `#codelimit 0x5d00`. | build `.assert` + `code_size.py --record`, PR text |
| AC-3 (owner extension) | No `asm "…"` left in `src/bcc64` (`.b`/`.h`). | guard unit test (T4) |
| AC-4 (owner extension) | BASM.PRG and BASM2.PRG sizes unchanged; bcc64 e2e area passes. | `code_size.py --check` (+0 B) + `run_tests.py --area bcc64` |

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Dispatcher signature | `word bdio_dispatch(byte regA, word regCSCI, word regDSDI)` | issue text; mirrors program side | `bdio.b` |
| Stub label | `bdio_call` (module-local, inside `.sect F_bdio_install`) | slot install refers to it; not callable from B | `bdioa.basm` |
| New module routines | `F_bdio_fddout(byte value)`, `F_bdio_run(word Paddr)`, `F_bdio_install()` (bdioa); `F_bdos_halt()` (bdosa); `F_basm_scan`, `F_basm_strip` (basma); `F_basm2_look` (basm2a) | §2.4 | modules |
| Module line length | ≤ 80 characters, no blank lines | BASM RDR limit (#119), bc81asmc rejects blank lines | all `.basm` modules |
| Decision ids | C17 (flat module → B calls), D13 (bdio entry) | next free ids | design-decisions.md |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Compiler: modules call B functions as `F_name` in flat builds (C17) | — | `Medium` |
| `T2` | bcc64: move `basm_scan`, `basm_strip`, `basm2_look` into modules | — | `Medium` |
| `T3` | bdos: bdio entry stub + B dispatcher, port/run/install/halt helpers, `putdecwnl` | `T1`, `T2` | `High` |
| `T4` | Guard test, docs and decisions | `T1`, `T2`, `T3` | `Medium` |

(T2 runs builds; T1 only compiler unit tests, so T1 ∥ T2 is safe. T3 waits for T2 so two full builds never run at once in the
worktree.)

### T1 — Compiler: modules call B functions as `F_name` in flat builds (C17)

*   **Goal**: in a flat `bc` build, a `#link`ed module section that references `F_name` of a B function defined (with a body) in
    the program assembles and links: the B function is emitted under the label `F_name` and kept by DCE when the module
    fragment is kept.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_ast.py` (`get_function_call_label`, the function-definition label, `module_labels`, module
    parsing/closure from #122 C14, DCE `link_functions` C9), `src/bc/tests/` (existing C14/DCE tests as models),
    `docs/specs/memory/design-decisions.md` C14.
*   **Definition of Done**: the rule of §2.4 "Flat label rule" holds; calls from B to such a function use the same `F_name`
    label; a function referenced only from a kept module fragment is not dropped by DCE; a function not referenced by any
    module keeps its `FNAMEnnnn` label (all current programs' `.basm` text unchanged: `scripts/code_size.py --check` exit 0 on
    a full build of the unchanged sources); `--obj` output unchanged; the compiler suite passes.
*   **Tests expected**: compiler unit tests: module referencing a B function → label `F_name` at the definition and at B call
    sites, image assembles; DCE keeps a function reachable only through a module fragment and drops it when the fragment is
    unused; unrelated functions keep numbered labels.
*   **Tests to modify**: None.

### T2 — bcc64: move `basm_scan`, `basm_strip`, `basm2_look` into modules

*   **Goal**: `src/bcc64/basm.b` and `basm2.b` contain no `asm "…"`; the three routines live in `src/bcc64/basma.basm` and
    `src/bcc64/basm2a.basm` with byte-identical code.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/basm.b`, `basm2.b`, `basm.h`/`basm2.h` (prototype placement must satisfy
    `src/tests/test_bcc64_headers.py`), `src/bdos/stdmema.basm` / `bdioa.basm` as module models, `src/bdos/CLAUDE.md`
    "New assembly routine", `src/buildasm`, root `.gitignore`, `scripts/code_size.py`, `src/bc/code_size.csv`,
    `src/bcc64/CLAUDE.md`.
*   **Definition of Done**: modules exist with `.global F_name` + one `.sect F_name` per routine, lines ≤ 80 chars, no blank
    lines; `basm.b`/`basm2.b` keep only the prototypes and one `#link` line each; `buildasm` stages the modules and is
    committed executable (`git update-index --chmod=+x`); `.gitignore` tracks the two new modules and still ignores generated
    `basm.basm`/`basm2.basm`; full build passes; `code_size.py --check` shows `bcc64/basm` 32,377 B and `bcc64/basm2`
    28,751 B (if only the text changed, `--record` the rows); each module assembles with `bc81asmc --obj`;
    `python3 run_tests.py --group e2e --area bcc64` passes.
*   **Tests expected**: unit test (new file, e.g. `src/tests/test_bcc64_modules.py`): each module exports exactly its routines
    in their own sections and assembles to an object; `basm.b`/`basm2.b` define no body for those routines.
*   **Tests to modify**: None.

### T3 — bdos: bdio entry stub + B dispatcher, port/run/install/halt helpers, `putdecwnl`

*   **Goal**: no `asm "…"` in any `src/bdos` `.b`/`.h`; bdos behaves exactly as before (every e2e golden and the smoke
    transcript unchanged).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `High` (the system's entry point; a wrong frame or register corrupts every program's disc I/O)
*   **Pointers**: `src/bdos/bdio.b` (`bdio_configure`, `bdio_iosec`, `bdio_setdrive`, `bdio_execute`, `bdio_call`),
    `src/bdos/bdos.b` (`main`), `src/bdos/stdio.b` (`putdecwnl`), `src/bdos/bdioa.basm`, `src/bdos/bdosa.basm`,
    `src/bdos/bdosha.basm` (program-side layout to mirror), `src/bc/runtime.basm` (`stackvar8st8`/`stackvar8st16`,
    `poke16`), `src/bdos/bdioh.h` (`FDD_PORT`, `FDD_CMD_*`, `BDIO_USERMEM`), `src/bdos/bdosh.h` (`BCOSMETA_BDOSCALLADDR`),
    `src/tests/test_bdos_modules.py`, §2.4.
*   **Definition of Done**: §2.4 implemented (stub, dispatcher, `bdio_fddout`, `bdio_run`, `bdio_install`, `bdos_halt`,
    `putdecwnl` via `putnl`); grep of `asm "` in `src/bdos/*.b|*.h` is empty; module lines ≤ 80 chars; BDOS.SYS size before
    (17,966 B) and after noted in the task notes and `code_size.py --record`ed; the build's `#codelimit` assert passes; the
    full `python3 run_tests.py < /dev/null` passes, including `test_e2e_basm_lib_4` (bdosa) and `test_e2e_basm_lib_6` (bdioa) —
    if BASM hits a table limit on the bigger modules, report `Blocked (SPEC: …)` with the limit, do not change BASM limits.
*   **Tests expected**: existing e2e suite unchanged and green (it is the behavioural check of boot, shell, every utility and
    bdio call); unit: `test_bdos_modules` extended to the new routines; a focused e2e test only if a behaviour is not already
    covered (e.g. a program doing several bdio calls followed by a second program run in the same session, which exercises the
    `bdio_execute` frame — check the existing bdos/toolchain e2e first; register any new e2e module in
    `src/tests/e2e_areas.py`).
*   **Tests to modify**:
    *   `src/tests/test_bdos_modules.py :: MODULES (module-level table used by test_each_routine_is_exported_by_exactly_one_module_with_its_own_section, test_every_module_assembles_to_an_object_of_global_f_sections, test_no_b_source_defines_a_body_for_a_module_routine)` — new routines in `bdioa` (`bdio_fddout`, `bdio_run`, `bdio_install`) and `bdosa` (`bdos_halt`) by design (AC-1, D-3).
    *   `src/tests/test_bdos_modules.py :: BdosModulesTests.test_there_are_30_routines` — the routine count grows from 33 to 37 by design (AC-1, D-3).

### T4 — Guard test, docs and decisions

*   **Goal**: the "no `asm "…"`" rule is enforced by a test, and docs/decisions describe the new structure.
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/specs/memory/design-decisions.md` (C14, new **C17**, new **D13**, G16 "entry from outside B" bullet may
    reference D13), `docs/03-compiler.md` (module paste section), `docs/05-bdos.md` (bdio API entry, "Library modules" list),
    `docs/06-bcc64.md`, `CLAUDE.md` ("The bdio hook"), `src/bdos/CLAUDE.md` (Structure: "`bdio_call` in `bdio.b` dispatches
    on `A`"; Rules: "New bdio call" step 2 → branch in `bdio_dispatch`), `src/bcc64/CLAUDE.md` (modules `basma`/`basm2a`).
*   **Definition of Done**: new unit test fails if any `.b`/`.h` under `src/bdos` or `src/bcc64` contains an `asm "` statement
    (text asm; it must not flag raw `asm item, …;` statements nor the word "asm" in comments/strings unrelated to a statement);
    docs and CLAUDE files updated; decision ids checked against `origin/master` (renumber if taken); no test parses docs text.
*   **Tests expected**: the guard test (unit, emulator suite `src/tests/`).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors (bdos `#codelimit` assert).
*   **Size**: `python3 scripts/code_size.py --check` — only `bdos/bdos` (and possibly text-only changes) differ; BASM/BASM2 +0 B.
*   **Tests**: `python3 run_tests.py < /dev/null` — all suites green (full tier, before the PR), incl. bcc64 `basm_lib_4/6`.
*   **Guard**: `grep -rn 'asm "' src/bdos/*.b src/bdos/*.h src/bcc64/*.b src/bcc64/*.h` — empty.

---

## 6. Fact-Integrity Checklist

| Check | Result |
| :--- | :--- |
| Every AC mapped to a task / verification | Yes (AC-1 T3+T4, AC-2 T3, AC-3 T2+T4, AC-4 T2) |
| External contracts verified | N/A — Internal |
| Existing tests that pin changed behaviour listed in Tests to modify | Yes (`test_bdos_modules` routine table + count; goldens unaffected by design) |
| Decisions unhedged | Yes |
| Open questions empty | Yes |

Self-review: the stub frame rule was checked against today's code (B `bdio_call` locals at offset 0..8 overlap `bdio_execute`'s
locals while a program runs); `F_bdio_run` called from B fixes that overlap, so behaviour stays the same or safer. The flat
label gap was verified in `bc_ast.get_function_call_label` (only module-exported prototype functions get `F_name`).

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A0 | — | — | initial plan; owner scope extension to `src/bcc64` included from the start (D-6) |
