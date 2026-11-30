# Libraries: printf as an Assembly Module Following the Variadic ABI Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code.
> The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `printf(word PformatStr)***` in `src/bdos/stdio.b` is a B function whose body is almost all
    `asm "…"` (111 of 122 lines). It finds its extra arguments through a compiler side effect: the statement
    `PformatStr;` leaves the slot address + 1 in `dsdi`, `printf` increments it and saves it in the runtime cell
    `sys_stdprntf`, then walks that pointer with `peek16`/`poke16`. Roadmap step 41 (`docs/analysis/08-self-hosted-roadmap.md`),
    design `docs/analysis/07-self-hosted-compiler.md` → "Moving today's `asm`" (the `printf` row) and "The calling
    convention becomes an ABI" (variadic rule, G16). #122 (merged, PR #194) moved the other 30 asm-with-B-header
    routines into `src/bdos/*a.basm` modules (C14) and explicitly left `printf` to this story.
*   **Goal**: `printf` is a whole assembly routine `F_printf` in a `.basm` module. It reads its arguments by the
    variadic rule of G16 — argument count at offset 0, `PformatStr` at 2, the extra arguments at 4, 6, … — and no
    longer depends on what reading a local leaves in a register. B keeps only the prototype.
*   **In scope**: the `printf` routine (module section, removal of the B body), tests for every directive and for
    0/1/several extra arguments, guard update, size record, docs.
*   **Out of scope**: the allocator (#124), bdio entry/device control and `putdecwnl` (#125), linking every program
    with blink and the `.h` + `.o` split (#126), removing `asm "…"` from `bc` (#127), new format directives, the
    commented-out `printf` debug lines in `bdio.b`/`cha.b`/`rm.b`/`texted.b`, the runtime cell `sys_stdprntf` in
    `src/bc/runtime.basm` (stays; see D5).

### 1.1 Technical Summary

*   **Touched areas**: `src/bdos/stdioa.basm` (new section), `src/bdos/stdio.b` (body removed), tests in
    `src/tests/`, `src/bc/code_size.csv`, docs.
*   **New pattern**: none — first module routine of the variadic kind; the module mechanism (C14) is reused as is.
*   **Infrastructure changes**: none.
*   **End state**: no `asm "…"` left in `printf`; every program that uses `printf` behaves the same on every e2e
    scenario; a new e2e test pins each directive.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 repo (libraries, compiler, tests) | repository owner (bcichonski) |

#### Flow diagram

```mermaid
flowchart LR
  CALL["caller (B): count=n at 0, PformatStr at 2, extras at 4,6,…<br/>then cal F_printf"] --> P[F_printf in stdioa.basm]
  P -->|"%x"| H8[printhex8 low byte of next word]
  P -->|"%w"| H16[printhex16 next word]
  P -->|"%s"| S[printstr at next word]
  P -->|"%n"| NL[print_newline]
  P -->|"%%"| PC[print '%']
  P -->|other char| OUT[out #0x01, char]
```

Flat build: `stdio.b` already has `#link stdioa`; with the body gone, the prototype `byte printf(word PformatStr)***`
in `stdio.h` gets the call label `F_printf` (C14 rule: prototype-only function whose `F_name` a loaded module
exports) and `bc` pastes the `F_printf` section into every program that calls it. Object build: `bc --obj` emits
`.extern F_printf` and blink pulls the section from `STDIOA.O`.

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| What the count at offset 0 counts | 07/G16: "a hidden word with the number of arguments" | `bc_ast.py` call emission: `len(self.params)` — all arguments **including** `PformatStr` (`printf("a%x", 1)` stores 2) | none, but easy to misread as "extra arguments" | Count = total arguments; extras = count − 1 (verified by compiling a probe program, 2026-11-30) |
| Module for `printf` | 07 table lists `printf` as its own group | C14 / #122: one `<lib>a.basm` per library, `stdioa.basm` holds stdio's routines | — | Section in `stdioa.basm` (D1) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/stdio.b` (`printf`) | Today's B+asm body | Change: body removed (prototype in `stdio.h` stays, `#link stdioa` stays) |
| `src/bdos/stdio.h` | `PRINTF_*` `#define`s and the variadic prototype | Reference (module `#include`s it for the directive characters) |
| `src/bdos/stdioa.basm` | stdio's assembly module (#122) | Change: `.global F_printf`, `.sect F_printf`, needed `.extern`s |
| `src/bc/runtime.basm` | `printhex8`, `printhex16`, `printstr`, `print_newline`, `stackvar8gt16`, `sys_stdprntf` | Reference (unchanged) |
| `src/bc/bc_ast.py` (function call emission, `paramstar`) | Writes the count word and the arguments | Reference |
| `src/bdos/*.b` callers (`bdos.b`, `bdioh.b`, `ls.b`, `cat.b`, `cp.b`, `rm.b`, `format.b`, `texted.b`) | Every `printf` user | Reference (unchanged; behaviour must stay identical) |
| `src/tests/test_bdos_modules.py` | #122 guard: module ↔ routine table, 30-routine count | Change (Tests to modify) |
| `src/tests/e2e_areas.py` (`MODULE_AREA`) | e2e module → area map; `stdioa.basm` already triggers ALL | Change: register the new e2e module |
| `src/tests/test_e2e_printf.py` | New e2e test | New |
| `src/bc/code_size.csv` | Size log | Append rows (`code_size.py --record`) |
| `docs/05-bdos.md`, `docs/03-compiler.md`, `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md` (C14), root `CLAUDE.md` ("8 library module objects" is unchanged — check only) | Library and module docs | Change |

### 2.4 Key Algorithms & Behaviour

**Argument access (G16 variadic rule)**: on entry, the callee frame at `sys_stackhead` holds the count word at
offset 0, `PformatStr` at 2 and extra argument *i* (0-based) at `4 + 2·i`, each a word (byte arguments are stored
as words by the caller). The routine reads them with the runtime frame helpers (`stackvar8gt16` with the offset in
`a`), as the compiler would; it never relies on a register value left by an earlier frame access. Which state it
keeps between directives (the next-argument index, the format pointer) — on the CPU stack, in a module cell or in
`sys_stdprntf` — is the implementer's choice; registers are clobbered by the runtime print helpers.

**Format behaviour** (today's behaviour, kept; characters from `stdio.h`):

| Format text | Output | Consumes an extra argument |
| :--- | :--- | :--- |
| any char other than `%` | the char (`out #0x01`) | no |
| `%%` | `%` | no |
| `%n` | newline (`print_newline`) | no |
| `%x` | low byte of the argument, 2 hex digits (`printhex8`) | yes |
| `%w` | the argument word, 4 hex digits (`printhex16`) | yes |
| `%s` | the NUL-terminated string the argument points to (`printstr`) | yes |
| `%` + any other char | nothing | no |

Two edge cases where today's code reads past its data are made safe (D3, D4) — no caller in `src/bdos` hits them:
*   a value directive (`%x`/`%w`/`%s`) with no extra argument left (index ≥ count − 1) prints nothing and consumes nothing;
*   a `%` that is the last character of the format ends the output (today it skips the NUL and runs on).

**Return**: `csci` = 0 (`return 0;` today; G16: byte result with `cs` = 0).

**Module rules (C14)**: one `.sect F_printf` with label `F_printf:` and `.global F_printf`; runtime routines it calls
are `.extern`; directive characters come from `#include stdio.h` names, not literals; every other label in the
section is prefixed so it is unique image-wide (e.g. `printf_…`); no blank lines; relative jumps stay in range.
The module still assembles alone with `bc81asmc --obj`.

**Sizes**: may change (the side-effect pointer walk is replaced). Every program must still build within its limits
(`#codelimit` of `bdos.b`, the `.assert`s, disc `max=`); the new sizes are recorded with `code_size.py --record`.

---

## 3. Key Decisions & Assumptions

*   **D1 — `F_printf` is a section of `stdioa.basm`**, not a new module. C14's rule is one assembly module per
    library; `stdio.b` already `#link`s it, so no new `#link`, no new `.o` in `./buildos`, no `.gitignore` change.
    Consequence: #122's guard table must list `printf` under `stdioa` (Tests to modify).
*   **D2 — Arguments are read by offset from the frame** (count 0, format 2, extras 4 + 2·i), per G16 — the issue's
    whole point. No `dsdi` side effect, no `peek16`/`poke16` pointer walk.
*   **D3 — The count bounds the extras**: a value directive with no argument left prints nothing and consumes
    nothing. The issue says `printf` "reads the argument count at offset 0"; using it as a bound is the only use it
    has, and it stops `%s` from printing from a garbage pointer. No current caller has fewer arguments than value
    directives (the unchanged e2e suite is the check). Behaviour change for malformed calls only — flagged in the PR.
*   **D4 — A trailing lone `%` ends the output** instead of reading past the NUL. Malformed formats only; no current
    format string ends in `%` (grep, 2026-11-30). Flagged in the PR.
*   **D5 — `sys_stdprntf` stays in `runtime.basm`** whether or not `printf` keeps using it: removing it would change
    runtime tests (`bc_runtime_tests.py`, `bc_runtime_loader_tests.py` pin it) and the runtime is out of scope; an
    unused cell is dropped by dead-code elimination anyway.
*   **D6 — Coverage is an e2e test** (`src/tests/test_e2e_printf.py`, area `bdos`, not in `HAPPY`): `printf` prints
    through bcOS metacalls, so only a booted system shows its output. It uses the B-program probe pattern of
    `test_e2e_return.py` (compile a test program with `bc`, assemble, `disc_put` onto a temp `os.bdd`, run a session,
    compare the output lines) with the expected text in the test code (no golden file, no docs parsing).
*   **D7 — No new design-decision id**: G16 already states the variadic rule and C14 the module rule; C14 gets one
    line that `printf` joined `stdioa` (#123) and the D3/D4 contract goes into `docs/05-bdos.md`.
*   **Assumption A-1**: every current caller passes at least as many extra arguments as value directives, so D3/D4
    change no visible output. Checked mechanically by the full e2e suite passing with no golden or test change
    (AC 1).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Module / section | `stdioa.basm`, `.sect F_printf`, `.global F_printf` | D1, C14, G16 | `src/bdos/stdioa.basm` |
| Argument offsets | count 0, `PformatStr` 2, extra *i* at 4 + 2·i | G16, verified in `bc_ast.py` | module |
| Count meaning | all arguments incl. `PformatStr` | `bc_ast.py` `len(self.params)` | module |
| Missing argument | prints nothing, consumes nothing | D3 | module, `docs/05-bdos.md` |
| Trailing `%` | ends output | D4 | module, `docs/05-bdos.md` |
| Return value | 0 in `csci` | today + G16 | module |
| e2e area | `bdos`, not happy tier | D6 | `src/tests/e2e_areas.py` |

### 3.2 Open Questions

No open questions. D3/D4 are behaviour choices for malformed calls only, flagged for the owner in the PR.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `printf` as `F_printf` in `stdioa.basm`, reading by the variadic rule | — | `High` |
| `T2` | Tests: directive e2e test, module guard, area registration | `T1` | `Medium` |
| `T3` | Docs | `T1` | `Low` |

### T1 — `printf` as `F_printf` in `stdioa.basm`, reading by the variadic rule

*   **Goal**: §2.4 implemented: the `printf` body is gone from `stdio.b`, `F_printf` in `stdioa.basm` reads its
    arguments by offset and behaves per the format table, D3 and D4.
*   **Depends on**: —
*   **Complexity**: `High` (hand-written assembly used by every disc program and BDOS.SYS; registers clobbered by
    the runtime helpers, relative-jump ranges, image-wide label uniqueness).
*   **Pointers**: `src/bdos/stdio.b` (`printf`, today's logic to preserve), `src/bdos/stdio.h`,
    `src/bdos/stdioa.basm` (style of #122's sections), `src/bc/runtime.basm` (helpers' register contracts:
    `stackvar8gt16`, `printhex8`, `printhex16`, `printstr`, `print_newline`), `docs/specs/memory/design-decisions.md`
    G16/C14, `docs/02-assembler.md` (syntax). Compile a probe program (`cd src && python3 bc/bc.py <probe>.b`) to see
    the call-site layout and today's compiled `printf` body before editing.
*   **Definition of Done**: no `printf` body in any `src/bdos/*.b`; `stdioa.basm` exports `F_printf` in its own
    section and assembles with `bc81asmc --obj`; the flat build of every program calls `F_printf`; full build
    `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` passes (all `.assert`s, `#codelimit`, disc
    `max=`); `./bcc bdos/fddtest` and `./bcc bdos/debug` still build if they use `printf`; `python3 scripts/code_size.py --record`
    appended the changed rows; `python3 run_tests.py --group unit`, `--group e2e --tier happy` and
    `--group e2e --changed origin/master` pass with **no golden or existing test changed**. (The changed set includes
    `stdioa.basm`, which triggers every e2e area.)
*   **Tests expected**: none new here (T2); the existing e2e suite is the regression net for AC 1.
*   **Tests to modify**: None. (`test_bdos_modules.py` fails until T2 updates its table — that test is T2's; T1 may
    leave only that module's `test_every_module_assembles_to_an_object_of_global_f_sections` red and must say so.)

### T2 — Tests: directive e2e test, module guard, area registration

*   **Goal**: AC 2 covered; #122's guard knows `printf` is a module routine.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_return.py` (probe-program pattern), `src/tests/e2e_harness.py`
    (`disc_put`, `run_session`, `assert_markers`), `src/tests/e2e_areas.py`, `src/tests/test_areas.py` (rules every
    e2e module must satisfy), `src/tests/test_bdos_modules.py`.
*   **Definition of Done**: new `src/tests/test_e2e_printf.py` passes and runs in tens of seconds; it is registered
    in `MODULE_AREA` as `bdos` (not `HAPPY`); `test_bdos_modules.py` lists `printf` under `stdioa` and its count is
    31; unit + happy + `--changed origin/master` pass.
*   **Tests expected**:
    *   e2e (one booted session, several `printf` calls, expected text in the test): plain text with 0 extra
        arguments; each directive `%x`, `%w`, `%s`, `%n`, `%%` on its own; an unknown directive (`%q`) printing
        nothing; 1 extra argument; several (≥ 4) extra arguments mixing `%x`/`%w`/`%s`; a byte value passed to `%x`
        and to `%w`; D3 (more value directives than arguments → the extra directives print nothing); D4 (format
        ending in `%`); return value 0.
    *   unit guard (in `test_bdos_modules.py` or a new test in `src/tests/`, not parsing docs): no `src/bdos/*.b`
        defines a body for `printf` — note #122's body regex does not match a `***` signature, so check it
        explicitly; `stdioa.basm` exports `F_printf` in its own section.
*   **Tests to modify**:
    *   `src/tests/test_bdos_modules.py :: MODULES` (the `stdioa` entry gains `printf`) — D1: `printf` is now a
        section of `stdioa`, so `test_every_module_assembles_to_an_object_of_global_f_sections` and
        `test_each_routine_is_exported_by_exactly_one_module_with_its_own_section` must see it.
    *   `src/tests/test_bdos_modules.py :: BdosModulesTests.test_there_are_30_routines` — 30 → 31 (D1); the module
        docstring's "30" may follow.
    *   `src/tests/e2e_areas.py :: MODULE_AREA` — add `test_e2e_printf: bdos` (D6); not a test, but it lives in
        `src/tests/`.

### T3 — Docs

*   **Goal**: docs describe `printf` as a module routine and its contract.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (stdio library, `printf` directives), `docs/03-compiler.md` (variadic functions,
    library modules list), `src/bdos/CLAUDE.md` (module list), `docs/specs/memory/design-decisions.md` (C14: one line
    "`printf` joined `stdioa` in #123, reading its arguments by the G16 variadic rule"), root `CLAUDE.md` (check the
    module count statement only), `docs/analysis/07-self-hosted-compiler.md` (no edit unless a statement is now false).
*   **Definition of Done**: the directive table, D3 and D4 are documented in `05-bdos.md`; every list of module
    routines includes `printf`; no statement says `printf` reads arguments through `dsdi`; no edits to other
    stories' decisions beyond the C14 line; no tests parse the docs.
*   **Tests expected**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null`.
*   **e2e during development**: `python3 run_tests.py --group e2e --tier happy < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master < /dev/null`.
*   **Full suite once before the PR**: `python3 run_tests.py < /dev/null` (builds first) — AC 1: no golden, no
    transcript, no existing test changed (`git diff origin/master -- src/bc64/testdata` empty).
*   **No asm left in `printf`**: `grep -n "printf" src/bdos/stdio.b` shows no body (T2 guard).
*   **Object mode**: `bc81asmc --obj src/bdos/stdioa.basm` succeeds and lists `F_printf` (T2 guard).
*   **Sizes**: `code_size.csv` rows appended; before/after table for the PR.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from source | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is checked mechanically by the full e2e suite (AC 1), not a stakeholder question |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the count at offset 0 includes `PformatStr` — verified in `bc_ast.py` and a compiled probe;
getting it wrong makes D3 drop the last argument, which the e2e suite would show. The riskiest part is T1's
register handling around the runtime helpers (`printhex8` returns with `a` changed, `printstr` uses `dsdi`), hence
`High`. `test_bdos_modules.py` will be red between T1 and T2 by design; T2 is the only task touching it.

---

## 7. Amendment Log

| Id | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
