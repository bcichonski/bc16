# Hand-Written Asm Modules: bc8186 Frame Instructions Instead of the `stackvar8*` Calls Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: since #301 compiled B code reads and writes variables with one frame instruction (`#[xsxi+o]`). The
    hand-written assembly modules still load the offset into `a` and call `stackvar8gt16`, `gt8`, `st16` or `st8`. Each call
    computes the address from the `sys_stackhead` cell and then reads or writes memory, about 30 guest instructions.
*   **Goal**: replace these calls with frame loads and stores, so the libraries linked into almost every program are
    smaller and faster, with unchanged behaviour.
*   **In scope**: 51 calls in 9 files. Counted on this branch: `stdioa` 18, `stringsa` 12, `stda` 6, `bdioa` 5, `bdosha` 3,
    `basma` 3, `basm2a` 2, `stdmema` 1 (the 50 of the issue), plus `bc128/bdiosect.basm` 1 (#306 is merged, PR #358).
*   **Out of scope**: bcOS and the boot loader (bc8183 code on purpose), the runtime helpers in `src/bc/runtime.basm`
    (they stay, unchanged), compiler changes, inlining other runtime routines such as `peek16` (#172).

### 1.1 Technical Summary

*   **Touched components**: bdos library modules, the bdio kernel boundary (legacy and 128), two BASM modules, tests, docs.
*   **New patterns / abstractions**: none. `stda` (`memcpy`, `mfill`) and `prea.basm` already use the frame forms and are the models.
*   **Infrastructure changes**: none. No new build step, opcode, header or disc file.
*   **End-state observable behaviour**: the same output of every program. `BDOS.SYS` and all disc programs shrink; no linked
    map holds a `stackvar8*` label any more (`stackoffsclc8` stays: `stackheadrll8` of every compiled frame calls it). Print-heavy and string-heavy runs need roughly 25 to 40 % fewer instructions.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos libraries and kernel (`src/bdos/`), BASM modules (`src/bcc64/`) | bcichonski |

#### C2 diagram

```mermaid
graph LR
  B[compiled B code] -->|args at sys_stackhead +n, cal F_name| M[asm modules *a.basm]
  M -->|now: frame load/store| F["#[xsxi+n]"]
  M -.->|calls removed| H[runtime stackvar8*]
  M -->|unchanged| R[runtime wrappers, bcOS metacalls]
  P[program: F_bdio_call in bdosha] -->|metacall 0x37| S[bdio_call stub in bdioa]
  S -->|sets xsxi to the bdos head, then stores args| D[bdio_dispatch]
  X[bdosha/bdioa run in different programs] --- S
```

#### Flow diagram: one bdio call, the only place where `xsxi` changes sides

```mermaid
sequenceDiagram
  participant Prog as program (xsxi = program head)
  participant W as F_bdio_call
  participant Stub as bdio_call stub (xsxi = still program head)
  participant K as bdio_dispatch
  Prog->>W: cal, arguments at +0, +1, +3
  W->>W: frame loads (own head, safe)
  W->>Stub: metacall 0x37, arguments in a, csci, dsdi
  Stub->>Stub: set xsxi from the bdos sys_stackhead
  Stub->>Stub: frame stores at +0, +1, +3 (only after the set)
  Stub->>K: cal
  K-->>W: result in csci, xsxi = bdos head
  W->>W: reload xsxi from the program's sys_stackhead
  W-->>Prog: result in csci
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/stdioa.basm`, `stringsa.basm`, `stda.basm`, `stdmema.basm` | library routines, 37 calls | Change |
| `src/bdos/bdioa.basm`, `src/bdos/bc128/bdiosect.basm` | kernel side of the program boundary, 6 calls | Change |
| `src/bdos/bdosha.basm` | program side of the boundary, 3 calls | Change |
| `src/bcc64/basma.basm`, `src/bcc64/basm2a.basm` | hot loops of BASM and BASM2, 5 calls | Change |
| `src/bcc64/prea.basm`, `F_memcpy` in `stda.basm` | models | Reference |
| `src/bc/runtime.basm` | the helpers and what registers they leave | Reference |
| `src/bdos128.py` | puts the sections of `bdiosect.basm` into `bdioa.basm`; finds the stub by the labels `bdio_call:` and `bdio_fatal:` | Reference |
| `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` | `RealSourceTests` lists which modules are bc8186 code | Change (see T1) |
| `src/tests/test_xsxi_abi.py`, `test_stda_block.py`, `test_prea_module.py` | headless harness (`Run`, `closure`, `module_fragments`, `assemble`) that runs a routine on a bc8186 | Reference, import |
| `src/tests/test_e2e_basm_prea.py`, `src/tests/e2e_areas.py` | assembler agreement test of `prea` and its declaration | Change (add) |
| `src/bc/code_size.csv`, docs listed in T4 | sizes and figures | Change |

### 2.4 Key Algorithms & Behaviour

**When a frame access is safe.** `xsxi` mirrors `sys_stackhead` in every routine entered by a B call (G16). An argument at
`+n` is then `#[xsxi+n]`. Checked per group:

*   **Libraries and BASM modules**: all are entered by B calls and never move the head. The bcOS metacalls they make run
    bc8183 code, which cannot change `xsxi`. Safe everywhere, also after a print call inside `printf`.
*   **`F_bdio_call` (bdosha)**: its three loads come before the metacall, while `xsxi` is still the program's head. Safe. The
    reload of `xsxi` after the metacall stays as it is.
*   **`F_bdio_run` (bdioa and bdiosect)**: called by the kernel; the load of the program address comes before the program
    starts. Safe. The two return paths differ and both stay as they are: the legacy one only reloads `xsxi` from the current
    `sys_stackhead` cell, the 128 one first writes the saved head back to the cell and then sets `xsxi`.
*   **`F_bdio_fddout`**: a plain kernel B call. Safe.
*   **`bdio_call` stub (bdioa)**: entered with the *program's* `xsxi`, or with any value when the caller is a bc8183 binary of
    the bc64 release. The three stores must target the bdos head. So `xsxi` must be set from the bdos `sys_stackhead`
    **before** the stores. Today it is set after them; the order changes. The arguments in `a`, `csci` and `dsdi` must
    survive that set, which itself uses `csci` and `dsdi` (keep them on the CPU stack).
*   **`bdio_fatal`**: has no `stackvar8*` call and `xsxi` may be rubbish there. Not touched.

**What the helpers leave behind.** `gt8` returns the value in `ci` **and** clears `cs`; it leaves the value in `a`. `gt16` leaves
`dsdi` = variable address + 1. A frame load changes only its target; only a load into `a` sets `Z`/`N`. Each site must be
read for uses of the lost side effects before it is changed.

**Register contract after the change (the rule for every routine).**

| Register | Rule |
| :--- | :--- |
| `csci` on return | the same value as before for the same input, in every routine, also where no result is documented |
| `xsxi`, `sys_stackhead`, `sssi` | unchanged on return (balanced) |
| registers passed to runtime wrappers | the same meaningful inputs, e.g. `cs` = 0 with `ci` = length for `readstr` |
| `a`, `dsdi`, `esei`, flags on return | unspecified (caller-saved, G16), except where the module header documents them |

The routines where the obvious shorter form would change the returned `csci`, with the value they return today:

| Routine | `csci` on return | Why |
| :--- | :--- | :--- |
| `putb`, `bdio_fddout` | `cs` = 0, `ci` = the byte | `printhex8` preserves `csci`; `bdio_fddout` calls nothing |
| `putdigit` | `cs` = 1, `ci` = the digit | bcOS `printhex4` sets `cs` to 1, the runtime wrapper keeps `ci` |
| `puts`, `putsnl` | `cs` = high byte of the string address, `ci` = 1 | bcOS `printstr` sets `ci` to 1 and keeps `cs`; `print_newline` keeps both |

(Sources: `src/bc81asmc/bcOS/bcoslib.basm` and the wrappers in `src/bc/runtime.basm`.) `poke8` must keep returning the address (`blink.b` and
`bcc3code.b` return it).

**`printf` state.** `F_printf` has no frame and keeps its state in its own argument words: offset 0 holds the next
argument offset (high byte) and the arguments left (low byte), offset 2 the format pointer. That stays. The value argument sits at
a run-time offset; the frame form with an 8-bit register offset (zero-extended) replaces `stackvar8gt16` with a computed `a`. Both give the
same address up to offset 0x7e (the 62nd extra argument). From 0x80 (the 63rd) on they differ, see D-10.

**Assembler limits.** Frame offsets and constants must be literal hex on the host; a `#define` name is an error there. No
blank lines, at most 80 characters per line, existing line endings kept. In `bdioa.basm` the labels `bdio_call:` and
`bdio_fatal:` stay at a line start, once each, in this order, with their comment block directly above (`bdos128.py` cuts there).

---

## 3. Key Decisions & Assumptions

*   **D-1 (all calls go)**: every one of the 51 calls is converted and none is kept, by the analysis in §2.4 and the trial. AC 1's
    exception (a kept call with a comment) is not used. A site found unsafe after all is reported as a plan amendment, not kept on the spot.
*   **D-2 (`csci` stays the same)**: the contract table in §2.4. The issue asks for "same results", so the few bytes that a
    changed return value would save (10 bytes in `BDOS.SYS`) are not taken.
*   **D-3 (combine, not only replace)**: where the CPU-stack traffic existed only because the helper destroyed registers, load
    straight into the target pair and drop the `psh`/`pop`. Other code of the routines, including `peek16`/`poke16` calls, is not touched (#172).
*   **D-4 (clean externs and comments)**: `.extern stackvar8*` lines without a use are removed. Header comments that say the
    bytes equal the compiled bodies, or that parameter loads are `mov a, off` + `cal :stackvar8gt16`, are corrected.
*   **D-5 (assembler agreement)**: AC 3 is proven per module by comparing BASM's object with `bc81asmc --obj`. Existing tests cover the six
    library modules: `test_e2e_basm_lib_1` (`stda`), `_2` (`stdioa`), `_3` (`stringsa`), `_4` (`stdmema`), `_5` (`bdosha`), `_6` (`bdioa`).
    Nothing covers `basma`, `basm2a` and `bdiosect`, so T3 adds them to `test_e2e_basm_prea.py`. `bdiosect.basm` is a fragment, so its
    test supplies the missing declarations and the layout constants.
*   **D-6 (size step is planned)**: the owner rule wants a size step only above 2 %. A trial conversion in a scratch copy of the
    whole tree shows more than 2 % for `helloworld` (−5.2 %), `rm`, `theodore`, `cha`, `ls`, `cp` and `cat` (about −3 %). `BDOS.SYS` is at −1.1 %. So
    `code_size.py --record` and a `.sizes.md` report are planned, and the AC is met in full.
*   **D-7 (instruction counts)**: string-heavy = the `texted.b` compile of `scripts/measurements/baseline.py`. Print-heavy = one
    session with `ls -a b:` (the switch comes before the drive) and one with `cat -c` on a text file, each minus a boot-and-`exit` session on the same discs, driven through the
    `Measure` class of `baseline.py` from a scratch script. No new option in the script. **Both sides must get the same input files**, so the
    B disc of the print sessions is made once, from the reference tree. The `BDOS.SYS` link and BASM on `bdioa.basm` are
    no fair comparison: their inputs change with this story. If reported, say so.
*   **D-8 (no source-scan test)**: "no call left" is checked by a search in §5, not by a new test that reads sources.
*   **D-9 (record the rule)**: a new decision G26 says that hand-written bc8186 modules use frame instructions, with the kernel-boundary rule
    and the register rule. G16's "assembly can also use the runtime" stays true and points to G26.
*   **D-10 (`printf` from the 63rd extra argument, a deliberate deviation from "behaves as before")**: the old helper reads the offset as sign-magnitude,
    so 0x80 gave offset 0 (the state word) and 0x82 gave −2: garbage was printed. The new form reads the argument at `4 + 2·i`, as `docs/05-bdos.md`
    and G16 define it, up to offset 0xfe. Copying the defect would need extra code or a kept call, for output nobody can want. The longest
    `printf` call in the repo passes 6 extra arguments. A test pins offsets 0x7e and 0x80, and T4 names the change in the `.sizes.md` report so that the PR text can flag it.
*   **Assumption A-1**: "register contract where one is documented" is read in the strictest way (D-2). Rationale: stricter than the AC, cheap,
    and it removes any question about undocumented callers. No open question follows from it.
*   **Assumption A-2**: "the disc programs" of AC 4 are the `prg/` rows of `code_size.py` plus the `BCC*`, `BLINK` and `os128.bdd` images.
    Rationale: this is the set that earlier size reports used (#318, #132).

**Reference figures from the trial conversion** (scratch copy, 2026-12-30, base `7c95a47`; the real numbers are measured in T4):

| Image | Before | Trial | Δ | | Run (net guest instructions) | Before | Trial | Δ |
| :--- | ---: | ---: | ---: | :--- | :--- | ---: | ---: | ---: |
| `BDOS.SYS` | 13,359 | 13,215 | −1.08 % | | `ls` of drive B, without `-a` | 123,170 | 73,882 | −40 % |
| 128 `BDOS.SYS` | 14,579 | 14,435 | −0.99 % | | `cat -c` of a text file | 572,594 | 420,507 | −27 % |
| `HELLOWRD` | 459 | 435 | −5.23 % | | `texted.b` compile, total | 83,203,726 | 55,191,031 | −34 % |
| `BASM` / `BASM2` | 26,186 / 22,257 | 26,077 / 22,150 | −0.4 / −0.5 % | | | | | |

The trial typed `ls b: /a`, whose `/a` is ignored, so T4 gets other numbers for `ls -a b:` on both sides.

With the trial all e2e quick-tier tests, the six `basm_lib` modules and `test_e2e_shared_modules` (whole) passed with **unchanged
goldens**, on the legacy discs and on `os128.bdd`. In the unit suites exactly one test failed because of the change (T1, `Tests to modify`).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Frame form | short constant offset; 8-bit register offset only in `printf` | all other offsets are constants of 0 to 4 | modules |
| Returned `csci` | same as before, everywhere | D-2 | modules, G26 |
| Order in the `bdio_call` stub | set `xsxi`, then store | §2.4 | `bdioa.basm` |
| Goldens | not regenerated | the trial changed none; a golden diff means a defect | `src/bc64/testdata/` |
| Runtime helpers | unchanged | out of scope | `runtime.basm` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Library modules: `stdioa`, `stringsa`, `stda`, `stdmema` | — | `Medium` |
| `T2` | Program boundary: `bdioa`, `bdosha`, `bdiosect` | — | `High` |
| `T3` | BASM modules `basma`, `basm2a` and the missing agreement tests | — | `Medium` |
| `T4` | Measurements, documentation, decision | `T1`, `T2`, `T3` | `Medium` |

T1 to T3 touch disjoint files and can run in parallel. They need no pipeline build for their unit tests.

### T1 — Library modules: `stdioa`, `stringsa`, `stda`, `stdmema`

*   **Goal**: the 37 calls in the four library modules become frame accesses, with the register contract of §2.4.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/stdioa.basm`, `src/bdos/stringsa.basm`, `src/bdos/stda.basm`, `src/bdos/stdmema.basm`,
    `src/bc81asmc/tests/bc81asmc_bc8186_tests.py`. Reference: `src/bc/runtime.basm` (register comments of the wrappers),
    `src/tests/test_xsxi_abi.py`, `src/tests/test_stda_block.py`.
*   **Definition of Done**:
    *   no `stackvar8*` name is left in the four files, neither call nor `.extern` (D-1, D-4);
    *   the returned `csci` of every routine is unchanged (D-2), with care for `putdigit`, `putb`, `puts`, `putsnl`, `poke8`, `strpoke8`;
    *   `printf` keeps its state words and handles every directive, missing arguments and a trailing `%` as before;
    *   header comments are correct again; the source line rules hold (80 characters, no blank line, line endings kept);
    *   the four modules assemble with `bc81asmc --obj`.
*   **Tests expected** (unit, new module, suggested `src/tests/test_library_frame_args.py`, reusing the harness of `test_xsxi_abi.py`): run each
    converted routine on a bc8186 with arguments whose high and low bytes differ and are not zero. Use a recording stand-in at the metacall
    address for the wrappers. Cover: the registers that reach the wrapper, the memory effect of `poke8`, `poke16` and `strpoke8`, the returned `csci`,
    `xsxi`, `sys_stackhead` and `sssi` unchanged. For `printf`: each directive, several arguments in order, too few arguments, a trailing `%`,
    and the arguments at offsets 0x7e and 0x80 (D-10). Write the expected values from the old code: they must also hold on the unchanged modules, except the 0x80 case.
    *Harness*: `Run` has no I/O bus (`None`), so direct output (`putc`, `printf`) needs a bus that records port and byte, installed by the test on the
    CPU. The metacall stand-in must copy the register effects of bcOS (§2.4 table: `printhex4` sets `cs` = 1, `printstr` sets `ci` = 1 and moves
    `dsdi`), or the check of the returned `csci` proves nothing.
    *Own modules*: the new one, `test_stda_block`, `test_xsxi_abi`, `test_bdos_modules`, `test_source_line_rules`, and `bc81asmc_bc8186_tests` in the assembler suite.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` :: `RealSourceTests.test_runtime_and_the_bdos_modules_are_identical_under_both_cpus` (its class list
        `XSXI_SOURCES`) — add `stdioa`, `stringsa` and `stdmema` to the modules that are bc8186 code. The test asserts that they give the same object with
        `--cpu bc8183`, which the Goal and AC 1 deliberately end. The assertions themselves stay.

### T2 — Program boundary: `bdioa`, `bdosha`, `bdiosect`

*   **Goal**: the 9 calls at the boundary between programs and bdos become frame accesses, each using the right side's head.
*   **Depends on**: `—`
*   **Complexity**: `High` (kernel entry of every bdos call; a wrong head corrupts memory silently)
*   **Pointers**: `src/bdos/bdioa.basm`, `src/bdos/bdosha.basm`, `src/bdos/bc128/bdiosect.basm`. Reference: `src/bdos128.py`,
    `src/bdos/bc128/bdoscom.basm`, `src/tests/test_xsxi_abi.py`, `src/tests/test_bdos128_build.py`, decisions G16, G23, D19, D24.
*   **Definition of Done**:
    *   no `stackvar8*` name is left in the three files, neither call nor `.extern` (D-1, D-4);
    *   the `bdio_call` stub sets `xsxi` from the bdos head before its first store, never uses the caller's `xsxi`, and enters
        `bdio_dispatch` with the arguments at +0, +1, +3, a balanced CPU stack and `xsxi` = bdos head;
    *   `F_bdio_call` passes the same `f`, `a`, `csci`, `dsdi` to the metacall, returns its `csci`, and restores `xsxi` from its own head as today;
    *   `F_bdio_run` in both variants starts the program at the given address and keeps its own return path (§2.4: legacy reloads `xsxi` from the cell and does not write
        the cell; 128 writes the saved head back first); `bdio_fatal` is untouched;
    *   `F_bdio_fddout` still returns the byte with `cs` = 0;
    *   the label and comment layout that `bdos128.py` relies on is intact, and the comments describe the new order.
*   **Tests expected** (unit, new module, suggested `src/tests/test_bdio_frame_args.py`): `bdio_call` entered with a foreign `xsxi` writes only the five
    argument bytes at the bdos head and nothing at the foreign head; two calls in a row give the same result; `F_bdio_call` hands over
    the call number and all three arguments with distinct bytes and keeps the CPU stack balanced; `bdio_fddout` sends its byte to the
    FDD port and returns it; the `bdiosect` variant of `bdio_run` passes the address to a stand-in for the common code and restores the head and `xsxi`; the
    legacy variant leaves the head cell alone. `Run` has no I/O bus, so the `bdio_fddout` case installs one that records port and byte.
    *Own modules*: the new one, `test_xsxi_abi`, `test_bdos128_build`, `test_bdos_modules`, `test_source_line_rules`.
*   **Tests to modify**: `None` (`test_xsxi_abi` and `test_e2e_bdos128` hold unchanged; the latter's own test program keeps using the runtime helpers on purpose).

### T3 — BASM modules `basma`, `basm2a` and the missing agreement tests

*   **Goal**: the 5 calls in BASM's hot loops become frame loads, and all three modules without an agreement test get one.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/basma.basm`, `src/bcc64/basm2a.basm`, `src/tests/test_e2e_basm_prea.py`, `src/tests/e2e_areas.py` (the `MODULE_USES` entry of
    `test_e2e_basm_prea`). Reference: `src/tests/test_e2e_basm_obj.py` (`BasmObjMixin`), `src/tests/test_prea_module.py`, `src/bdos/bc128/layout.h`.
*   **Definition of Done**:
    *   no `stackvar8*` name is left in the two files, neither call nor `.extern` (D-1, D-4); the loops after the parameter loads are unchanged; header comments are correct;
    *   BASM and `bc81asmc --obj` give identical objects for `basma`, `basm2a` and `bdiosect` (D-5). The `bdiosect` test reads the live file, so it
        holds before and after T2;
    *   the declaration of `test_e2e_basm_prea` names every source the module now reads.
*   **Tests expected**:
    *   unit, new module (suggested `src/tests/test_basm_asm_modules.py`): `basm_scan` finds the first, a middle and the last word, rejects a
        prefix and a missing word (0xff); `basm_strip` cuts a comment and trailing blanks and keeps a `;` inside quotes; `basm2_look` finds an entry, reports the
        end of the table, and tells names with a common start apart. Each also checks `csci`, `xsxi` and `sssi`;
    *   e2e: the three agreement cases above, added to `test_e2e_basm_prea.py` beside the existing one.
    *   *Own modules*: the new unit module, `test_bcc64_modules`, `test_module_uses_scan`, `test_areas`, `test_source_line_rules`; e2e `test_e2e_basm_prea`.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` :: `MODULE_USES["test_e2e_basm_prea"]` — the declaration must name the sources the module newly reads (AC 3 / D-5). No other
        entry changes. The file is the runner's table, but it lies in a `tests/` folder, so the test guard protects it.

### T4 — Measurements, documentation, decision

*   **Goal**: the before/after figures of AC 4 are recorded, and no page describes the old state as current.
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/code_size.csv` (through `scripts/code_size.py --record`), `docs/specs/plans/356-Asm-Modules-Bc8186-Frame-Instructions.sizes.md` (new),
    `CLAUDE.md` (memory map), `docs/01-emulator.md` (Performance), `docs/03-compiler.md` (library modules), `docs/05-bdos.md` (boot loader sectors, memory map, library
    modules, BC128 layout), `docs/06-bcc64.md` (linked images; tests of the BASM modules), `docs/07-toolchain-design.md` (arguments in assembly),
    `docs/analysis/01-machine.md` and `docs/analysis/03-bcos-bdos.md` (current `BDOS.SYS` and 128 kernel sizes), `src/bdos/CLAUDE.md` (size, and the "New assembly
    routine" recipe that still teaches the runtime call), `src/bdos/bdos.md`, `docs/specs/memory/design-decisions.md` (G2 size, G16 pointer, C14 trade-off, new G26).
*   **Definition of Done**:
    *   measured on a clean build of this branch against a clean build of `origin/master` in a scratch folder (the recipe is in `docs/01-emulator.md`, "Emulator performance pass");
    *   changed rows are appended to `code_size.csv` with `--record`; older rows stay;
    *   the `.sizes.md` report holds before, after and Δ for `BDOS.SYS`, the 128 `BDOS.SYS`, every disc program, BASM, BASM2, BLINK, BCC, BCC2 and BCC3, and the
        instruction counts of D-7 with the exact commands or keys, discs and the difference method; `docs/01-emulator.md` has the instruction table and
        `docs/06-bcc64.md` the size table; the report also names the `printf` change of D-10;
    *   every page that states the current size, end address or sector count of `BDOS.SYS` agrees with the new maps (`bdos.map`, `boot.sector` rule D22, `build/bdos128/`).
        Dated history tables (#304, #306, #318, #132) keep their numbers;
    *   G26 is written (D-9); `python3 scripts/check_memory_map.py` passes;
    *   goldens are untouched (§3.1). A golden difference goes back as a code defect.
*   **Tests expected**: none new (docs and data; the owner wants no tests pinned to docs). *Own modules*: e2e `test_e2e_shared_modules` whole, once (its goldens hold
    load dots that depend on image size, and the quick tier runs only one case of it); unit `test_code_size` in `scripts/tests`.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (also builds `os128.bdd`); `python3 scripts/check_memory_map.py` exits 0.
*   **No call left (AC 1)**: a search for `stackvar8` in `src/bdos/*.basm`, `src/bdos/bc128/*.basm` and `src/bcc64/*.basm` finds nothing (D-1).
    The linked maps of the disc programs, of `build/asm/` and `build/bdos128/`, and `bdos.map` hold no `stackvar8*` label.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `python3 src/tests/e2e_areas.py modules --paths <the pointers of T1–T3>` selects nearly every e2e module (122 of 124 for the nine sources alone, areas bdos, bcc64,
        compiler, bcos and emulator; `e2e_areas.py` itself selects all). The changed module sources pin the slow agreement modules `test_e2e_basm_lib_1`, `_2`, `_3`, `_4`
        and `_6`, so the quick tier runs them whole (checked with `run_tests.changed_pinned_modules`). `_5` is not slow and runs anyway;
    *   (b) the tasks' own modules, listed under `Tests expected`;
    *   (c) the run of the delivery: `scripts/verify.sh --repo . --step-timeout 50` from the repo root (unit + `--group e2e --changed origin/master --tier quick`), once, again only after rework. The longer
        timeout is needed because `e2e_areas.py` changes. No full suite and no tier run per wave.
*   **Observable behaviour**: unchanged goldens on the legacy discs; `test_e2e_printf`, `test_e2e_bc8186_exec`, `test_e2e_bdos128` and the smoke transcript pass unchanged.
*   **AC 4**: the `.sizes.md` report and the PR text hold the size and instruction tables.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 and A-2 are closed with the strictest reading; nothing is left to ask |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1–T3 have disjoint files |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed in `Tests to modify` | Yes | Searched for `stackvar8` and the module names; the trial tree ran the unit suites and the e2e quick tier |
| Required infra reflected (toggle, bicep) | N/A | |

**Self-review note**: the call counts, the register effects of the helpers and the `xsxi` rules were read from the live sources. Sizes, instruction counts, the
unchanged goldens and the single failing test come from a trial conversion in a scratch copy, not from this branch, so T4 measures again. The release suite could not
run fully in that copy (it needs a git clone); no test in it is expected to change. Take most care with the `bdio_call` stub: `xsxi` belongs to
the program until the stub sets it. The second trap is a changed `csci` on return, which no existing test would notice.

Plan review (codex): 8 accepted, 1 accepted in part (`printf`: made an explicit, tested deviation D-10 instead of keeping the old defect), 0 rejected.

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
