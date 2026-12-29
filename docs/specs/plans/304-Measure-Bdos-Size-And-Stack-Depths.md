# Measure BDOS.SYS Size and Stack Depths Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: BC128 (roadmap phase 2) puts bdos in one 16 KB bank and the CPU stack in a common area at the top of bank 3. The room table in
    `docs/analysis/01-machine.md` uses the size of the old bc8183 build, a "~0.8 KB left" for a variable stack nobody has measured, and a 1 KB
    placeholder for the CPU stack.
*   **Goal**: roadmap step 1.8. Measure these numbers on bc64+ and answer the two M7 points they can answer.
*   **In scope**: opt-in stack marks in the emulator; an e2e harness switch that collects them; a script in `scripts/measurements/`;
    the documents that hold the numbers.
*   **Out of scope**: any change of guest code, ROM or discs; a profiler or call graph; a proven worst case; programs' variable-stack or heap use;
    the final BC128 layout (owner, #305/#306); the size log (`code_size.py --record`).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc64/` (new marks module), `src/bc64.py` (one option), `src/tests/e2e_harness.py` (one environment switch),
    `scripts/measurements/` (new script), docs.
*   **New pattern**: an opt-in observer that wraps a few entries of the CPU's decode table. When it is off, nothing is installed.
*   **Infrastructure changes**: None. No new dependency, no CI change.
*   **End-state observable behaviour**: `python3 scripts/measurements/stack_depths.py` after a build prints the size split of `BDOS.SYS`, bdos's
    stack depths and one CPU-stack row per disc program, or "not measured". The docs hold that output and the M7 answers.

### 1.2 Facts extracted from the issue

| Ref | Fact | Task |
| :--- | :--- | :--- |
| S-1 | `BDOS.SYS` size as bc8186 code, split into the shell and bdio + libraries, from `bdos.map`, against 16 KB; about 0.5 KB of bcOS routine copies come on top | T3, T4 |
| S-2 | bdos's maximum variable-stack depth and CPU-stack depth over the e2e sessions | T1–T4 |
| S-3 | Every disc program's maximum CPU-stack depth | T1–T4 |
| S-4 | A low-water mark of `sssi` and a mark of the variable-stack head, kept by the emulator, read by the test harness; no profiler (owner) | T1, T2, D-1 |
| AC-1 | A script under `scripts/measurements/` reproduces the numbers after a build | T3 |
| AC-2 | The room table in `01-machine.md` has the measured values, and the answers: does the shell stay in bank 7, how big is the common area | T4 |

Dependencies #301 and #302 are merged. The base also has #303 (decode table, fast loop) and #318.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| Emulator, e2e harness, measurement scripts, docs | bcichonski (repo owner) |

```mermaid
flowchart LR
    S[scripts/measurements/stack_depths.py] -->|"BC64_E2E_STACK_MARKS=dir"| R[run_tests.py --group e2e --no-build]
    R --> H[e2e_harness.run_session]
    H -->|"--stack-marks FILE"| E[bc64.py]
    E --> M[StackMarks observer]
    M -->|wraps psh, cal, ret, mov xsxi| C[Bc818x decode table]
    E -->|one JSON file per session| D[(marks directory)]
    D --> S
    B[bdos.map, .o files, .prg files, disc manifests] --> S
    S --> T[Markdown tables] --> DOC[docs]
```

Happy path: the script checks that the tree is built, splits the image size, runs the measured e2e modules with marks on, matches each program
window with a built disc program, takes the maxima and prints the tables.

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_marks.py` | The observer: marks, windows, the record it returns | New |
| `src/bc64.py` | `--stack-marks FILE`; install before the run, write the file when the run ends | Change |
| `src/bc64/bc818x_cpu.py` | `handlers` (256 entries, changed in place), `cells`, `STACKFRAME` rules | Reference only |
| `src/bc64/bc64_machine.py` | `Bc64`, `STACK_TOP` | Reference only |
| `src/tests/e2e_harness.py` | `run_session` adds the option when the environment asks for it, like `machine_args` | Change |
| `src/tests/e2e_areas.py` | Registration of the new e2e module | Change |
| `scripts/measurements/stack_depths.py` | The measurement script | New |
| `scripts/check_memory_map.py`, `src/bof.py`, `src/ftool_mkdisc.py` | `read_map`, `read_records`, manifest reading | Reuse |
| `src/bdos/bdioa.basm`, `bdosha.basm`, `src/bc/runtime.basm`, `src/bc/bc_ast.py` (`object_entry_text`) | The guest facts of §2.4.1 | Reference only |
| `docs/01-emulator.md`, `docs/05-bdos.md`, `src/bdos/bdos.md`, `docs/analysis/{01-machine,03-bcos-bdos,08-roadmap,README}.md`, `docs/specs/memory/design-decisions.md`, `CLAUDE.md`, `src/bc64/CLAUDE.md` | Option, method, numbers, answers, decision | Change |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 Guest facts the marks rest on (read in the live sources)

*   `sssi` starts at `0xfffe`. Only `psh` and `cal`/`clr` lower it. `ret` and `pop` raise it. `bdio_fatal` writes `ss` and `si` directly, but only
    to raise the stack to `bdio_run`'s saved level, and it ends in `ret`.
*   ABI v2: `sys_stackhead` is the authoritative cell. The runtime's head moves (`stackheadrll8`, `stackheadroll`) and the entry stub copy each new
    head to `xsxi` with `mov xsxi, csci` (`E6`). The `bdio_call` stub, `bdio_run` and `bdio_fatal` also load `xsxi` from bdos's head. So every head
    value passes through `E6`, and the observer needs no symbol address.
*   The **first** `E6` of an image runs in its entry stub, before the stub writes the head and heap cells. At that moment the head equals the
    end of the image and the image in memory is still the file (checked in the scratch copy: end and CRC-32 equal the built `.prg` for
    bdos, `ls`, `helloworld`, `bcc` and `bcc2`).
*   bdos's variable stack starts at `__end` of `bdos.map` and must stay below `0x5c00`. Program images start at `0x6000`. So the value of a
    head tells whose it is.
*   The shell starts a program with `cal csci` to `0x6000` (`bdio_run`). A program calls bdos with `cal` to `0x0008` and `F` = `0x37` (`bdosha.basm`).
*   The boot loader **jumps** to `0x0f00`, so bdos's start is not a call.

#### 2.4.2 What the emulator keeps

The observer wraps the handlers of the first bytes of `psh`, `cal`/`clr` and `ret` and of byte `E6`, one wrapper per byte, in `handlers`. Each
wrapper runs the original handler first and then looks at `cells`. A stopped instruction changes no mark. The marks are:

*   the lowest `sssi` of the whole session;
*   bdos: known from the first `E6` that runs with PC inside `0x0f00–0x5bff`. Its image end and CRC-32 (`0x0f00` to the head), `sssi` at that
    moment, the lowest `sssi` while no window is open (the shell and the bdio code it calls directly), and the highest bdos head;
*   **windows**, a stack of open intervals. A `cal` that lands on `0x6000` after bdos has started opens a *program* window. A `cal` that lands on
    `0x0008` with `F` = `0x37` opens a *bdos call* window. The entry level is `sssi` right after that `cal`. A `ret` that leaves `sssi` above the
    entry level closes the window, and every window above it: this also covers the fatal escape. Windows still open at the end of the run are
    closed then;
*   a program window keeps the image end and CRC-32 of `0x6000` to the head (taken at its first own `E6`; absent for a program that never sets a
    head), its entry level, its lowest `sssi` with the nested bdos calls, and its lowest `sssi` without them;
*   bdos call windows are only counted and merged into maxima (depth below the entry level, highest bdos head), so memory stays constant.

A head below `0x6000` belongs to bdos, any other to the program window. A bdos head at or above `0x5c00` would be a real overflow and stays visible.
On the bc8183 there is no `E6`, so heads and images are absent. The guest cannot see the observer: no memory, register or timing changes.

#### 2.4.3 The file and the harness

*   `--stack-marks FILE` writes one JSON object when the run ends, for every way it ends (halt, end of input, instruction limit, exception). The
    option does not select the headless environment by itself (like `--random-seed`).
*   The harness adds `--stack-marks` with a new unique file name when `BC64_E2E_STACK_MARKS` names a directory. The name starts with the scenario
    (made safe for a file name), so a maximum can be traced to its session. Unset or empty: the command line is unchanged. The test launchers pass
    their arguments on, so their sessions are measured too.
*   Sessions that do not go through `run_session` are not collected: `test_bc64_smoke`, `test_e2e_machine_profiles`, `test_e2e_rom` and the in-process
    `test_e2e_web`. They run only programs that other sessions run too. The docs say so.

#### 2.4.4 The script

1.  **Size.** Read `bdos.map` (code start, `__end`). Walk the `NEED` records from `BDOS.O` to find the linked objects (plus `RUNTIME.O`), and map each
    global symbol to the object that defines it. The span from one symbol to the next belongs to that symbol's object; the bytes before the first
    function (entry stub and cells) belong to the shell. Groups: **shell** = `BDOS` + `BDOSA`, **bdio** = `BDIO` + `BDIOH` + `BDIOA`, **libraries** = the rest.
    The linker's own symbols `__end` and `__heap` belong to no object: they take no part in the ownership rule, `__end` closes the last span and
    `__heap` lies outside the image. Print the groups, the objects, and the room in 16,384 B with and without the 0.5 KB estimate. Any other
    symbol with no owner or with two, or a sum that is not the image size, is an error.
2.  **Sessions.** Run the measured set (D-4) through `run_tests.py --group e2e --no-build` with marks on, in a temporary directory. Remove inherited
    `BC64_E2E_MACHINE` and `BC64_UPDATE_GOLDEN` from the child's environment, so the run is on `bc64+` and never writes a golden.
3.  **Aggregation.** Use only sessions whose bdos image (end and CRC-32) is the built `bdos.prg`; count the others. Match each program window with the
    `.prg` files that the five disc manifests name. The program list comes from the manifests, never from the script. A window with no match is a
    test-built program: these are reported as one "other programs" row with their maximum.
4.  **Output.** Markdown on stdout: date, commit, the measured set, sessions used and left out; the size table; the bdos table; one row per disc program
    with the discs that hold it, the number of runs, the depths of §2.4.5 and the scenario of the deepest run. A program with no window prints
    `not measured`.
5.  **Failure.** A missing build output, a failing test run, an unreadable mark file or no usable session: a message on stderr, exit 1, no table.

#### 2.4.5 What each number means (the docs must say this)

| Number | Definition |
| :--- | :--- |
| Total CPU-stack depth | `0xfffe` minus the lowest `sssi`: all bytes in use, with the shell's frames below the program and every bdos call. This number sizes the common area |
| Own depth | from the program's entry level down, with the bdos calls it makes |
| Own depth without bdos | the same, without the time inside its bdos calls |
| bdos, shell | total depth while no program runs |
| bdos, in a call | from the entry level of the `cal :os_metacall` down |
| bdos variable stack | highest bdos head minus the image end. Arguments stored past the head for a routine without a frame are not in it: at most 3 bytes in the scratch check (§2.4.6) |

All depths are **the maximum the measured sessions reached, not a proven worst case**. Recursion in a program depends on its input: BCC2's
depth follows the nesting of the source it compiles.

#### 2.4.6 Scratch prototype (planner, 2026-12-29)

A throwaway prototype of this design ran in a built scratch copy of the base. It is a sanity check for the implementer, not a source for the docs and
not a value to pin in a test.

| Quantity | Prototype value |
| :--- | ---: |
| `BDOS.SYS` | 13,136 B: shell 1,966, bdio 9,805, libraries 1,365 |
| bdos variable stack | 90 B |
| bdos CPU stack | 48 B in the shell, 59 B in a call (a test program that provokes errors; 51 B elsewhere) |
| Deepest program | BCC2: 154 B total, 142 own, 112 without bdos (compiler corpus; the quick tier alone gave 124 total) |
| Other disc programs | 47–105 B total; every program of the five discs ran at least once |
| Time | about 1 minute for the quick tier and 1 minute for the 15 corpus modules, 12 CPUs |

The same module split of the old 15,168 B build gives a shell of 2,144 B. The table's "~3.3 KB" was cut in another, unrecorded way, so the docs
must not present the difference as savings of the bc8186.

---

## 3. Key Decisions & Assumptions

*   **D-1 Marks by wrapping table entries, opt-in.** The #303 decode table allows an observer with no test in the hot path. With the option off, `handlers`
    stays exactly as built, so the normal speed cannot regress. No instruction counts, no addresses per function: this is not a profiler (S-4).
*   **D-2 `xsxi` is the observed variable-stack head.** It mirrors `sys_stackhead` at every move (ABI v2), and `E6` is one table entry. Watching the memory
    cell would need a wrapper on every store and a symbol address per program.
*   **D-3 bdos and program are told apart by address.** Heads by value, CPU-stack use by windows. The addresses are the frozen memory map (G2) and the bcOS
    call ABI; they live in the marks module with a comment naming their source.
*   **D-4 The measured set** is the e2e quick tier plus, whole, the slow modules whose name contains `_corpus_` (taken from `e2e_areas.SLOW`, not listed
    by hand). The quick tier runs every disc program. The corpus modules are needed because BCC2's depth grows with its input. The owner's rule
    excludes full-tier runs in this pipeline, so "over the e2e sessions" is read as this set. `--tier full` measures everything for whoever wants it. The PR
    names this reading.
*   **D-5 Programs are identified by image, not by name.** Tests put their own programs on discs under free names, and grown images exist
    (`test_e2e_layout_shift`). End address and CRC-32 against the built `.prg` cannot confuse them.
*   **D-6 "Every disc program"** = every entry of the five `src/*.bddmanifest` files with the extension `PRG`. A program found on several discs is one row.
*   **D-7 The shell is `BDOS.O` + `BDOSA.O`.** Library code used by both sides counts as libraries. If the shell moved out of the bank it would need its own
    copies of some of it.
*   **D-8 M7, shell:** the numbers support **the shell stays in bank 7**. Expected: 13,136 B + ~0.5 KB leaves about 2.7 KB for a variable stack that used
    90 B. The rule for the final text: it stays if the measured free room is at least ten times the measured variable-stack depth; otherwise state
    the shortage. The final decision is the owner's, and the docs say so.
*   **D-9 M7, common area:** the numbers support **2 KB, `0xf800–0xffff`**: 1,199 B of data, ~200 B of code (still an estimate) and the `KIL` byte leave
    about 648 B for the CPU stack, four times the deepest session. Programs then get `0x4000–0xf7ff`, 47,104 B. If the final measurement passes
    324 B (half of that room), propose the next 256 B step that restores a factor of two. Write it as a proposal. Also name the
    open risk: nothing limits recursion, and a CPU stack that grows into bdos's data in the common area could damage a disc, so #306
    should choose the order of stack and data with that in mind.
*   **D-10 Size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %, no guest code changes). The size of `BDOS.SYS` is measured by the new
    script because it is the subject of the story. No `.sizes.md`, no `code_size.csv` row.
*   **D-11 The ~0.5 KB of routine copies and the ~200 B of stub code stay estimates**, marked as such: that code does not exist before #306.
*   **D-12 Tests** pin rules on small hand-made inputs. No test pins a measured size or depth, the number of disc programs or sessions, or docs text (owner).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| CLI option | `--stack-marks FILE` | explicit, off by default | `src/bc64.py` |
| Environment switch | `BC64_E2E_STACK_MARKS` = existing directory | follows `BC64_E2E_MACHINE` | `src/tests/e2e_harness.py` |
| File format | one JSON object per session, fields of §2.4.2; absolute `sssi` and head values, not depths | the script does the arithmetic in one place | `bc64_marks.py`, `stack_depths.py` |
| Script options | `--tier quick` (default: D-4 set) or `full`, `--jobs N`, `--keep DIR` (keep the mark files), `--from DIR` (only aggregate them), `--size-only` | enough to reproduce and re-render | `stack_depths.py` |
| Machine | `bc64+` only | the bc8183 has no `xsxi` | `stack_depths.py` |
| Unmeasured program | `not measured` | never guessed | `stack_depths.py` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Stack marks in the emulator | — | `Medium` |
| `T2` | Harness switch and booted-system test | `T1` | `Medium` |
| `T3` | Measurement script | `T1`, `T2` | `Medium` |
| `T4` | Measure and update the docs | `T3` | `Medium` |

### T1 — Stack marks in the emulator

*   **Goal**: `bc64.py --stack-marks FILE` records the marks of §2.4.2 and writes them when the run ends.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_marks.py` (new), `src/bc64.py`, `src/bc64/tests/`; read `src/bc64/bc818x_cpu.py`, `src/bc64/bc64_machine.py`.
*   **Definition of Done**:
    *   The observer follows §2.4.1–§2.4.3. `bc818x_cpu.py` is not changed.
    *   Without the option no wrapper is installed. With it, output, exit code, memory dump and instruction count of a session are the same as without it.
    *   Wrappers go on single first bytes through `handlers`, not through `instructions` (that would put one handler on all 16 bytes of an opcode).
    *   Both run loops work (fast, and traced or with a replaced step method).
    *   The file is written for all four kinds of run end.
*   **Tests expected**: unit, own module `src/bc64/tests/test_stack_marks.py`, with short hand-assembled programs: lowest `sssi` through `psh` and `cal`;
    a stopped push changes nothing; program window with and without nested bdos calls; the image end and CRC come from the first head; window closing by
    `ret` and by a restored `sssi` (the fatal escape); windows open at the end; bdos and program heads kept apart; a call to `0x0008` with another
    function opens nothing; a bc8183 machine gives no heads; the handler table is untouched without the option; the CLI writes the file on halt, end of
    input and limit.
*   **Tests to modify**: None.

### T2 — Harness switch and booted-system test

*   **Goal**: every `run_session` call leaves a mark file when `BC64_E2E_STACK_MARKS` is set, and one e2e test proves that the marks fit the real bdos.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py`, `src/tests/test_module_uses_scan.py` (rules to satisfy), new test modules below.
*   **Definition of Done**:
    *   Behaviour as in §2.4.3. The command line is unchanged when the variable is unset or empty. Two sessions with the same scenario name, also in
        parallel, get different files.
    *   The new e2e module is registered in `MODULE_AREA` (area `emulator`) and `MODULE_USES`, not in `HAPPY` or `SLOW`.
*   **Tests expected**:
    *   unit, `src/tests/test_harness_stack_marks.py`: the arguments with the variable set, unset and empty; unique and safe names;
    *   e2e, `src/tests/test_e2e_stack_marks.py`: one short session that runs `ls`. The bdos image equals the built `bdos.prg`, one program window
        equals the built `ls.prg`, at least one bdos call was seen, and the marks are ordered (program depth with bdos calls ≥ without; the bdos head
        above the image end and below `0x5c00`). No measured value is pinned.
*   **Tests to modify**: `src/tests/e2e_areas.py` :: `MODULE_AREA`, `MODULE_USES` — registration of the new e2e module (repo rule; S-2). Added entries only.

### T3 — Measurement script

*   **Goal**: `python3 scripts/measurements/stack_depths.py` reproduces all numbers after a build (AC-1).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/stack_depths.py` (new), `scripts/tests/`; read `scripts/measurements/baseline.py` (style, error handling),
    `scripts/check_memory_map.py`, `src/bof.py`, `src/ftool_mkdisc.py`, `run_tests.py`, `src/*.bddmanifest`.
*   **Definition of Done**:
    *   Behaviour of §2.4.4 and §3.1. The module docstring gives usage, prerequisites, run time and the definitions of §2.4.5.
    *   It writes nothing in the tree (mark files go to a temporary directory or to `--keep`). It needs only the standard library and repo modules.
    *   One default run on the built worktree ends with exit 0 and a row for every disc program. The results are close to §2.4.6; a difference of more
        than a few bytes is explained in the task report. This run is the measurement itself and is allowed under the "no full suite" rule (D-4).
    *   A program without a window prints `not measured`.
*   **Tests expected**: unit, `scripts/tests/test_stack_depths.py`, with small made-up maps, objects, manifests and mark files, no build and no session: size
    split with `__end` and `__heap` in the map, and its errors (unknown owner, wrong sum); image matching; foreign bdos images left out and counted; maxima over several files with the right
    scenario; `not measured`; the "other programs" row; child environment without the two inherited variables; a failing run or an empty set
    gives exit 1 and no table.
*   **Tests to modify**: None.

### T4 — Measure and update the docs

*   **Goal**: the measured numbers and the M7 answers are in the docs (AC-2).
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: the documents of §2.3; output of the default run of T3 on the final tree.
*   **Definition of Done**:
    *   `docs/analysis/01-machine.md`, Memory: BC128: the room table has the measured values with date and commit; estimates stay marked as estimates (D-11); the text
        below the table (free program room, the "~0.8 KB margin", "the shell moves out first") matches them. Both M7 answers are stated as in D-8 and D-9:
        what the numbers support, the proposal, the owner decides.
    *   The full tables, the definitions of §2.4.5, the measured set, the sessions left out and the warning "maximum reached, not a worst case" are in
        `docs/01-emulator.md`, with `--stack-marks` in its options table. Other pages link to it.
    *   `docs/analysis/README.md` (M7 row), `docs/analysis/03-bcos-bdos.md` (the ~0.8 KB margin sentence) and `docs/analysis/08-roadmap.md` (step 1.8
        done, status paragraph) agree. The port numbers and programs at `0x4000` stay open in M7.
    *   The other statements of the **current** `BDOS.SYS` size, end or free room, all stale since #301/#318, get the values of the current map:
        `docs/05-bdos.md` (boot section: bytes, sectors and the last sector that follows from them; memory map row), `docs/analysis/01-machine.md`
        (the "memory is tight in three places" point), `docs/analysis/03-bcos-bdos.md` (the overview bullet) and `src/bdos/bdos.md` (memory map). A search for
        `13,838`, `0x450d`, `0x450e`, `5,874` and `13.5 KB` then finds only history: the #45 result, the size tables of `docs/06-bcc64.md`, the changelog,
        decisions and plans, which stay as written.
    *   A new decision (next free number in the Emulator section, `E22` today) records D-1 to D-3 and D-5. `CLAUDE.md` and `src/bc64/CLAUDE.md` mention the script and
        the option in one line each.
    *   Every number comes from the script's output, not from §2.4.6. `docs/CHANGELOG.md` is not touched.
*   **Tests expected**: none; docs only. No test may read the docs (owner).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`; then `python3 scripts/check_memory_map.py`.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`. Passing tests print nothing (G11).
*   **Observable behaviour**: the default run of `stack_depths.py` prints the three tables with exit 0, and the docs hold the same numbers. A boot session with and
    without `--stack-marks` gives the same printer output.
*   **Speed**: with the option off no handler is wrapped (unit test of T1). No separate benchmark is planned.
*   **Impacted test scope**:
    *   (a) `python3 src/tests/e2e_areas.py modules --paths src/bc64.py src/bc64/bc64_marks.py src/tests/e2e_harness.py src/tests/e2e_areas.py` selects **every** e2e
        module: these are global paths. The script, unit tests and docs select none.
    *   (b) Own modules. T1: `bc64.tests.test_stack_marks`. T2: `tests.test_harness_stack_marks`, `tests.test_areas`, `tests.test_module_uses_scan`, and
        `run_tests.py --group e2e --no-build --module test_e2e_stack_marks`. T3: `tests.test_stack_depths` (from `scripts/`). T4: none.
    *   (c) One impacted run at delivery: `scripts/verify.sh` (unit + `--changed origin/master --tier quick`). `e2e_areas.py` changes, so use
        `--step-timeout 50`. Again only after rework.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal; the guest facts name their files (§2.4.1) |
| Identifier meaning evidenced separately from field shape | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | No open assumption; the readings of the issue are D-4, D-6 and D-7 |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | D-8 and D-9 give the rule if the numbers move |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: The main doubt was whether marks can be kept without slowing the emulator and without knowing each program's symbols; the scratch
prototype (§2.4.6) showed both on 226 quick-tier sessions and the 15 corpus modules, and all those tests passed. The reading of "over the e2e sessions" (D-4) is the
one deviation the PR must name. Take care with the window rules around the fatal escape, and take the image CRC at the first `E6`, not at the window's start.
Plan review (claude): 2 accepted, 0 rejected.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
