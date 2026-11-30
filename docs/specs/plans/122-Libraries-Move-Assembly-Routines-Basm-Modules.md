# Libraries: Move the Assembly Routines with a B Header into .basm Modules Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code.
> The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: 42 functions in `src/bdos/*.b` contain `asm "…"` text. 30 of them are "assembly with a B header":
    their body is only parameter/constant loads, declarations and `asm "…"` lines. Roadmap step 40
    (`docs/analysis/08-self-hosted-roadmap.md`), design `docs/analysis/07-self-hosted-compiler.md` → "Moving today's
    `asm`" (first row) and "Mixing B and assembly": assembly lives in `.basm` modules that follow the frozen ABI (G16),
    B sees them through prototypes. Today every disc program is still built **flat** (`bc` → one `.basm` →
    `bc81asmc`); linking every program through `blink.py` is #126 (step 44), which depends on this story.
*   **Goal**: the 30 routines live in `.basm` modules, one `.sect F_name` + `.global F_name` per routine, written
    almost line for line from today's compiled body, so every program keeps its size; the B side keeps only a
    prototype. Both builds keep working: the flat build (every disc program, BDOS.SYS, e2e) and `bc --obj` +
    `blink.py` (#121).
*   **In scope**: the 30 functions listed in §2.4; flat-mode loading of `#link`ed `.basm` modules in `bc`; assembling
    the modules to `.o` in `./buildos`; tests, size record, docs, design decision.
*   **Out of scope**: `printf` (#123), the allocator `malloc`/`mfree`/`mcompact`/`mtotal` (#124), bdio's `bdio_call`,
    `bdio_iosec`, `bdio_setdrive`, `bdio_execute`, `bdio_configure`, shell `main`, `putdecwnl` (#125 — its AC "no
    `asm "…"` left in `src/bdos`" covers `bdio_configure`, which 07's table doesn't list), linking every program with
    blink and the `.h` + `.o` library split (#126), removing `asm "…"` from `bc` (#127), `src/bc/code/*.b` samples.

### 1.1 Technical Summary

*   **Touched areas**: `src/bc/` (compiler: flat-mode module loading, `F_name` labels for module routines),
    `src/bdos/` (new `*a.basm` modules, `.b` bodies → prototypes + `#link`), `src/buildos`, `scripts/code_size.py`,
    tests, docs.
*   **New pattern**: `#link NAME` gains a flat-mode meaning: `bc` reads `NAME.basm` and pastes the sections the
    program uses, exactly as it already does for `runtime.basm` (C9/C11 fragments + dead-code closure).
*   **Infrastructure changes**: none (build outputs `*.o` are already ignored).
*   **End state**: no `asm "…"` in the 30 functions; every program is the same size as before (only label names and
    the position of the moved routines change); `bc --obj helloworld.b` + `blink.py` still links, now pulling the
    assembly routines from the module objects.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

Owner of everything: the repository owner (bcichonski).

```mermaid
flowchart LR
  subgraph src/bdos
    LIBB[std.b / stdio.b / strings.b / stdmem.b / bdosh.b / bdio.b / bdos.b / fddtest.b<br/>B bodies + prototypes + #link]
    LIBA[stda.basm / stdioa.basm / stringsa.basm / stdmema.basm / bdosha.basm / bdioa.basm / bdosa.basm / fddtesta.basm<br/>.sect F_name + .global F_name]
  end
  BC[bc.py flat] -->|#link NAME → NAME.basm sections used| FLAT[program.basm → bc81asmc → .btap]
  LIBB --> BC
  LIBA --> BC
  BCO[bc.py --obj] -->|.extern F_name, #link NAME| OBJ[program.o]
  ASM[bc81asmc --obj] -->|buildos| AO[stda.o …]
  OBJ --> BLINK[blink.py] 
  AO --> BLINK
```

Flat happy path: `bc ls.b` → preprocess collects `#link stda`, `#link stringsa`, … → each `NAME.basm` is found and
parsed into fragments → functions without a B body whose `F_name` a loaded module exports get the label `F_name` →
all B functions emitted, B dead-code elimination (C9) → runtime **and module** fragments referenced by the kept code
(plus their dependency closure) appended → `bc81asmc` assembles one image.

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| How programs get the moved routines before #126 | 07 "`#include` on the machine": "`bc` without `--obj` can still paste bodies until the assembly parts move to `.basm` modules. From then on, every program is linked." | Roadmap 08 / #126: linking every program is step 44, after #122–#125 | Read literally, #122 would have to switch every program to blink (= #126's scope, which needs #123–#125 first) | Flat `bc` pastes the used sections of `#link`ed modules (D1). Programs stay flat until #126. Flagged in the PR |
| Function count | Issue/07: 30 functions, 127 `asm` lines; 07 says 41 functions with `asm` | Live code: 42 functions with `asm`; exactly 30 match the rule (27 asm-only + 3 that load a `#define` constant) | 07's totals are off by one (`bdio_configure` isn't in any of 07's groups) | Use the live list in §2.4; `bdio_configure` stays for #125 |
| Where the prototype lives | Issue: "the B side keeps a prototype in the `.h` file" | `bdio.b`, `bdos.b`, `fddtest.b` have no `.h` | — | Libraries with a `.h` (std, stdio, strings, stdmem, bdosh): the existing `.h` prototype. `bdio.b`, `bdos.b`, `fddtest.b`: a prototype stays in the `.b` (creating new headers is #126's split). Flagged |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` (`preprocess`, `linkNames`) | `#link NAME` today is recorded and has no flat effect | Change: flat mode resolves each name to a module file |
| `src/bc/bc_stdlib.py` (`parse_runtime`, `Fragment`) | Parses `runtime.basm` into fragments with derived deps | Change: reuse/generalise for library modules (no entry section) |
| `src/bc/bc_ast.py` (`Context.get_function_call_label`, `link_functions`, `add_stdlib`, `object_basm`) | Function labels (`FNAMEnnnn` flat, `F_name` obj), DCE, runtime closure | Change: `F_name` for module routines in flat mode; module fragments join the closure |
| `src/bc/bc_labels.py` (`asm_labels`) | Label defs/refs of a text | Reference |
| `src/bdos/std.b`, `stdio.b`, `strings.b`, `stdmem.b`, `bdosh.b`, `bdio.b`, `bdos.b`, `fddtest.b` | Hold the 30 bodies | Change: body removed, prototype kept, `#link` added |
| `src/bdos/*a.basm` (8 new files) | The modules | New |
| `src/bdos/*.h` | Prototypes and `#define`s (#114) | Reference (unchanged; modules may `#include` them) |
| `src/bc81asmc/bc81asmc_pre.py`, `bc81asmc_obj.py` | `--obj` of a module: `#include`/`#define`, `.global/.extern/.sect`, module name = stem upper | Reference |
| `src/blink.py` (`find_object`, `#link` NEED) | Finds `name.lower() + '.o'` in the main folder, then `--lib` | Reference |
| `src/buildos` | Builds `bc/runtime.o` | Change: also assembles the library modules to `.o` |
| `.gitignore` | `src/bdos/*.basm` is ignored as compiler output (`!src/bdos/boot.basm` the only exception) | Change: explicit exceptions for the 8 modules |
| `scripts/code_size.py` | Measures programs in a temp copy that holds only `.b`/`.h` | Change: copy the `.basm` modules too; `--record` the new rows |
| `src/tests/e2e_areas.py` | e2e area triggers; shared libs trigger ALL | Change: the library modules trigger ALL too |
| `src/tests/test_e2e_bc_obj.py`, `src/bc/tests/bc_obj_tests.py` | `bc --obj helloworld` + blink with only `.b`/`.h` copied | Change (listed in Tests to modify) |
| `docs/03-compiler.md`, `docs/05-bdos.md`, `src/bc/CLAUDE.md`, `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md` | Compiler/library docs, decisions | Change; new decision **C14** |

### 2.4 Key Algorithms & Behaviour

**The 30 functions** (verified by scanning `src/bdos/*.b`, 2026-11-30):

| Source | Module (new) | Functions |
| :--- | :--- | :--- |
| `std.b` | `stda.basm` | `peek8`, `peek16`, `poke8`, `poke16`, `mfill`, `memcpy` |
| `stdio.b` | `stdioa.basm` | `putdigit`, `putb`, `putc`, `putw`, `putwnl`, `putnl`, `puts`, `putsnl`, `readsn` |
| `strings.b` | `stringsa.basm` | `strpeek8`, `strpoke8`, `strnlen8`, `strcpy`, `strncpy`, `upchar`, `strnextword` |
| `stdmem.b` | `stdmema.basm` | `mhead` |
| `bdosh.b` | `bdosha.basm` | `bdio_call` (the program-side wrapper; loads `BCOSMETA_BDOSCALLNO`) |
| `bdio.b` | `bdioa.basm` | `bdio_getstate` (loads `FDD_PORT`), `bdio_rngbyte` (loads `BDIO_RNG_PORT`), `bdio_get_procstackhead`, `bdio_get_sysstackhead` |
| `bdos.b` | `bdosa.basm` | `eject` |
| `fddtest.b` | `fddtesta.basm` | `getFddPing` |

**Module rules**
*   One `.sect F_name` per routine, its label `F_name:`, exported with `.global F_name`. Runtime routines and program
    cells it uses are `.extern` (`sys_heaphead` for `mhead`); runtime `.def` constants (`os_metacall`) are `.def`'d
    with the runtime's value, as #121 does for B objects. Names from the headers (`FDD_PORT`, `BDIO_RNG_PORT`,
    `BCOSMETA_BDOSCALLNO`) are used through `#include X.h`, not as literals.
*   The routine's instructions are today's compiled body of the function (`bc` output) — each parameter statement
    becomes the same `mov a, off` + `cal :stackvar…` pair, each constant load the same `mov` pair, then the asm lines,
    then the same `ret`. The bytes of each routine stay identical, so every program keeps its size.
*   Every module assembles on its own with `bc81asmc --obj` (module name = stem upper: `STDA`, `STDIOA`, `STRINGSA`,
    `STDMEMA`, `BDOSHA`, `BDIOA`, `BDOSA`, `FDDTESTA`; all ≤ 8 characters for 8+3 names on the BC64).
*   Labels inside a routine other than `F_name` must be unique image-wide (flat paste), so prefix them with the
    routine name. No blank lines (bc81asmc rejects them).

**B side**: the function's body is removed; its prototype stays (`.h` for the libraries, in the `.b` for `bdio.b`,
`bdos.b`, `fddtest.b`); the `.b` that held it gets one `#link NAME` line for its module.

**Flat mode (`bc` without `--obj`)**
1.  Every `#link NAME` collected by `preprocess` (main file and includes) is looked up as `NAME.basm`: first in the
    folder of the main source, then in the library folder `src/bdos` (found relative to `bc.py`). Not found → no
    effect (today's behaviour; `--verbose` trace line). That keeps `#link other` of a B object and the #120 `#link`
    tests working.
2.  A found module is parsed into fragments like `runtime.basm` (one per `.sect`, deps derived from `:label` refs;
    the preamble — `.global`, `.extern`, `.def`, comments, `#include`, `#define` — is never emitted). `#define` names
    from the module's own `#include`/`#define` lines are substituted in its text with the whole-identifier rule (#19,
    A13), so the flat output contains values, not names. A malformed module is a compiler error naming the file.
3.  A function declared without a B body whose `F_name` is a `.global` of a loaded module gets the call label
    `F_name` (not `FNAMEnnnn`). A function with a B body whose `F_name` a loaded module also exports is a compiler
    error (two definitions). Two loaded modules exporting the same `F_name` is an error.
4.  After B dead-code elimination (C9), the module fragments and the runtime fragments form one closure: a fragment
    is emitted when kept text references a label it defines, plus the closure of its deps (a module routine pulls in
    the runtime routines it calls). Module fragments are emitted after the runtime fragments, in link order then file
    order. Unused routines are dropped, as today.

**Object mode (`--obj`)**: unchanged code path. The prototypes become `.extern F_name` (C13 already does this) and the
`#link` lines go into the object (#121), so `blink.py` pulls in `stda.o` etc. from the main folder or `--lib`.
`./buildos` assembles the 8 modules to `src/bdos/*.o` (ignored) next to `bc/runtime.o`.

**Sizes**: per program identical to the latest `src/bc/code_size.csv` row (delta 0 B); the generated `.basm` text
changes (labels, routine position), so `code_size.py --record` appends one row per program.

---

## 3. Key Decisions & Assumptions

*   **D1 — Flat `bc` pastes the used sections of `#link`ed `.basm` modules** (new design decision **C14**). It reuses
    the runtime mechanism (C9/C11), keeps every program flat and byte-for-byte the same size until #126 links them,
    and needs no new directive: the same `#link` line names the module for blink. Rejected: linking every program
    now (that is #126 and needs #123–#125); a separate "asm include" directive (two ways to name one module).
*   **D2 — Module file names `<lib>a.basm`** (`stda`, `stdioa`, …). **Assumption (flagged for the owner)**: #126 will
    build `std.o` from `std.b`, so `std.basm` → `STD.O` would collide; the `a` suffix keeps every name ≤ 8 characters
    (`STRINGSA`). The owner may prefer another scheme; renaming later is mechanical.
*   **D3 — `#link` goes in the `.b` that held the bodies**, not in the `.h`. `bdos.b` includes `bdosh.h` but defines its
    own `bdio_call` in `bdio.b`; a `#link bdosha` in the header would make the two definitions clash (rule 3). #126
    moves `#link` lines into the headers as part of its split.
*   **D4 — Library folder fallback** (main folder, then `src/bdos`): matches 07's "drive of the main source first,
    then A" and keeps the tests that copy only `.b`/`.h` into a temp folder working unchanged.
*   **D5 — Not-found module = no effect in flat mode**: `#link` of a B object (`#link other`) has no `.basm`; a call
    to a routine whose module is missing fails in the assembler with the undefined `F_name`, which names the routine.
*   **D6 — Prototypes for `bdio.b`, `bdos.b`, `fddtest.b` stay in the `.b`** (no new headers; that's #126). Deviates
    from the issue's wording "a prototype in the `.h` file" for these 3 sources only — flagged in the PR.
*   **D7 — `fddtest.b` counts** (it builds on demand with `./bcc bdos/fddtest`); it brings the count to the issue's 30.
*   **Assumption A-1**: the routine bytes copied from today's compiled bodies keep program sizes identical; checked by
    `code_size.py --check` (delta 0 per program) before `--record`.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Module names | `stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha`, `bdioa`, `bdosa`, `fddtesta` (`.basm`, `src/bdos/`) | D2 | `src/bdos/` |
| Section/symbol per routine | `.sect F_name`, `.global F_name` | G16, issue | modules |
| Module lookup | main-source folder, then `src/bdos` | D4 | `bc.py` |
| Missing module (flat) | no effect | D5 | `bc.py` |
| Size change per program | 0 bytes | issue ("sizes stay the same") | `code_size.csv` |
| New decision id | C14 | next free compiler id (C13 = #121) | design-decisions.md |

### 3.2 Open Questions

No open questions. (D2 and D6 are reversible choices flagged for the owner in the PR, not blockers.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Flat `bc` loads `#link`ed `.basm` modules | — | `High` |
| `T2` | Move the 30 routines into 8 modules; build their objects | `T1` | `Medium` |
| `T3` | Object-mode links, guards, sizes, tooling | `T2` | `Medium` |
| `T4` | Docs and decision C14 | `T2` | `Low` |

### T1 — Flat `bc` loads `#link`ed `.basm` modules

*   **Goal**: §2.4 "Flat mode" rules 1–4 work in `bc` without `--obj`; `--obj` output unchanged.
*   **Depends on**: —
*   **Complexity**: `High` (compiler core: labels, DCE closure, every program's output).
*   **Pointers**: `src/bc/bc.py`, `bc_stdlib.py`, `bc_ast.py`, `bc_labels.py`; existing tests `src/bc/tests/bc_rawasm_tests.py` (`#link`), `bc_obj_tests.py`, `bc_dce_tests`-style tests in `src/bc/tests/`.
*   **Definition of Done**: rules 1–4 implemented; with no `#link`ed module found, the generated `.basm` of every program is unchanged (`python3 scripts/code_size.py --check` passes before T2 lands); `--obj` output for a program with no modules unchanged; errors are `<file>: error: …` exit 1 via `bc_log`.
*   **Tests expected**: unit tests in `src/bc/tests/` with temp modules: module found in main folder / in the library folder / not found (no effect); prototype-only function gets `F_name` and its section is emitted; unused module routine dropped; module routine pulls in the runtime routine it calls; a module `#define`/`#include`d header name is substituted; B body + module export → error; two modules exporting one name → error; malformed module → error naming the file.
*   **Tests to modify**: None.

### T2 — Move the 30 routines into 8 modules; build their objects

*   **Goal**: the 8 modules of §2.4 exist and the 30 bodies are gone from the `.b` files; `./buildos` also assembles the modules with `bc81asmc --obj` into `src/bdos/*.o`.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: §2.4 tables and module rules; `src/bdos/*.b`, `*.h`; `src/bc/runtime.basm` (style: preamble, `.sect`, no blank lines); today's compiled bodies (`cd src && python3 bc/bc.py bdos/<prog>.b`, before editing); `src/buildos`.
*   **Definition of Done**: `.gitignore` ignores `src/bdos/*.basm` (compiler output) except `boot.basm`: add one explicit `!src/bdos/<name>.basm` exception per module (no wildcard, so compiler output stays ignored) and `git status` shows the 8 modules as untracked-to-add; no `asm "…"` in the 30 functions (each is a prototype only); every module assembles with `bc81asmc --obj`; full build `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` works; `./bcc bdos/fddtest` works; `python3 scripts/code_size.py` shows every program's size equal to its latest CSV row (copy the modules in the temp tree if T3's script change isn't in yet — or make that `code_size.py` change here); unit + happy + `--changed origin/master` e2e pass.
*   **Tests expected**: none new beyond what the existing e2e suite covers (T3 adds the guards).
*   **Tests to modify**: None.

### T3 — Object-mode links, guards, sizes, tooling

*   **Goal**: `bc --obj` + blink keeps linking the bdos programs with the module objects; guards keep the move in place; sizes recorded.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_bc_obj.py`, `src/bc/tests/bc_obj_tests.py`, `scripts/code_size.py` (temp copy holds only `.b`/`.h`), `scripts/tests/test_code_size.py`, `src/tests/e2e_areas.py` (`_SHARED_BDOS_LIBS` rule), `src/tests/test_bdos_headers.py` (existing header guard, style reference).
*   **Definition of Done**: the two listed tests copy and assemble the needed `*a.basm` modules before linking (their assertions unchanged) and pass; `code_size.py` copies the modules in its temp tree; `python3 scripts/code_size.py --record` appended one row per changed program with **unchanged sizes** (if any size differs, the module text differs from the compiled body — fix the module, don't record); the library modules (`stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha`) trigger ALL e2e areas like the `.b`/`.h` libs; a before/after size table (from the CSV rows) is ready for the PR body.
*   **Tests expected**: a unit guard (in `src/tests/`, not parsing docs) that, for each of the 30 names, the B sources hold only a prototype (no body, no `asm "`) and exactly one module holds `.global F_name` with its own `.sect F_name`; each module assembles with `bc81asmc --obj` and every section is a global `F_name`; a flat-vs-object check that `bc --obj` of a program using module routines + blink links without unresolved symbols.
*   **Tests to modify**:
    *   `src/tests/test_e2e_bc_obj.py :: BcObjE2ETests.test_helloworld_and_two_module_program_run_from_shell` — must also copy and `--obj`-assemble the `*a.basm` modules the programs `#link` (D1: the routines are now separate objects); markers unchanged.
    *   `src/bc/tests/bc_obj_tests.py :: ObjTests.test_helloworld_object_links_with_blink` — same reason; also copy/assemble the modules before `link`.
    *   `src/tests/e2e_areas.py :: RULES (_SHARED_BDOS_LIBS trigger)` — add the library `.basm` modules to the ALL trigger (D1: they are shared library code); not a test, but it lives in `src/tests/`.

### T4 — Docs and decision C14

*   **Goal**: the docs describe the modules and flat-mode `#link`.
*   **Depends on**: `T2`
*   **Complexity**: `Low`
*   **Pointers**: root `CLAUDE.md` ("Committed:" source list), `docs/03-compiler.md` (`#link`, libraries, `asm`), `docs/05-bdos.md` (library list/files), `src/bc/CLAUDE.md` (`#link` "without effect … until --obj" sentence, link step), `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md` (C13 style; add **C14**: D1–D5 as one decision; G16 cross-link).
*   **Definition of Done**: every statement that `#link` has no flat effect is updated; the 8 modules and their routines are listed; C14 recorded; no edits to other stories' decisions; no tests parse the docs.
*   **Tests expected**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit`.
*   **e2e during development**: `python3 run_tests.py --group e2e --tier happy` and `--group e2e --changed origin/master`.
*   **Full suite once before the PR**: `python3 run_tests.py < /dev/null` (builds first).
*   **No asm left**: none of the 30 names has a body in `src/bdos/*.b` (T3 guard).
*   **Sizes**: `python3 scripts/code_size.py` → every program's bytes equal its previous row; `code_size.csv` rows appended.
*   **Object mode**: `cd src && python3 bc/bc.py --obj bdos/helloworld.b && python3 blink.py helloworld …` links (covered by the two modified tests).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from source | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question | Yes | A-1 is checked mechanically (T2/T3 DoD); D2/D6 are reversible owner-confirmation flags, not correctness blockers |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the main judgment call is D1 (flat paste instead of linking every program now); it follows the
existing runtime mechanism and keeps #126's scope intact. Take care in T1 with label assignment: prototypes are seen
before `#link` lines are known only if labels are fixed at parse time — the module set is known after `preprocess`,
before any emit. In T2, copy each routine from the compiled output of the unchanged sources, not by hand-translating
the B lines; sizes must not move.

---

## 7. Amendment Log

| Id | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
