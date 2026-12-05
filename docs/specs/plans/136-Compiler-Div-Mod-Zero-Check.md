# Compiler: B `/` and `%` Check the Division-by-Zero `O` Flag Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: E10 (#4): a 16-bit `div`/`mod` by zero leaves the destination unchanged, sets `O` = 1 and the CPU goes on; a non-zero divisor clears `O`. The B compiler maps `/` → `div csci, dsdi` and `%` → `mod csci, dsdi` (`oper2lib` in `src/bc/bc_ast.py`) and never tests `O`, so `x / 0` and `x % 0` silently give `x`.
*   **Owner answers (issue comment 2026-12-05 + messages during this run)**:
    1. `/` and `%` raise a **runtime error** on a zero divisor;
    2. the CPU behaviour "destination unchanged" is **confirmed** ("whatever requires less work and is compatible with what was before");
    3. code size: "now we have reclaimed some space" (a per-site cost is acceptable);
    4. "let it be consistent": the error goes through the compiler runtime's existing `fatal` routine;
    5. "can we make existing fatal compiler routine to escape to bdos, we are aware it may have memory corrupted": under bdos, `fatal` ends the running program and returns to the shell instead of halting the machine;
    6. "create new issue to have runtime checks": done, **#230** (other runtime checks, and anything beyond this story's escape).
*   **Goal**: a B program that divides by zero prints a fatal error with the site address and, under bdos, the shell prompt comes back. Outside bdos (or when no program is running) `fatal` halts as before.
*   **In scope**: codegen for `/` and `%`; a runtime division routine; bdos redirect of the bcOS `fatal` metacall slot (`0x14`) while a program runs; docs and decisions.
*   **Out of scope** (#230): other runtime checks (stack overflow, bounds), closing a killed program's open file handles, a B-level `exit()`; bcOS's own direct `cal :fatal` (monitor `q`, `os12_comperror`, `os_end`) keeps halting.

### 1.1 Technical Summary

*   **Touched**: compiler (`src/bc/bc_ast.py`, `src/bc/runtime.basm`), bdos (`src/bdos/bdioa.basm`, `src/bdos/bdos.b`, `src/bdos/bdioh.h`/`bdioh.b`), docs (`docs/03-compiler.md`, `docs/04-bcos.md`, `docs/05-bdos.md`, `docs/specs/memory/design-decisions.md`).
*   **New patterns**: one checked-division runtime section; bdos's fatal escape (save the CPU stack pointer and bdos's software stack head at program start, redirect metacall `0x14` to a bdos handler).
*   **Infrastructure changes**: a few bytes in the free tail of the bdio variable area (`0x0d80–0x0dd1`).
*   **End-state behaviour**: `x / 0` / `x % 0` in a disc program → `fatal error fd at AAAA` and the shell prompt; the next command works.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

```mermaid
flowchart LR
  B["B program: a / b"] -->|cal| RT["runtime: checked div/mod section"]
  RT -->|O=1: a=0xfd| F["runtime fatal (metacall F=0x14)"]
  F --> OS["bcOS os_metacall / os_call"]
  OS -->|slot 0x14| H["bdos fatal handler (bdioa)"]
  H -->|program running| SH["print fatal line, restore SP + stackhead, return from bdio_run -> shell prompt"]
  H -->|no program| BF["original bcOS fatal: print + kil"]
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Size log | Issue AC 2: "`src/bc/code_size.csv` records the size change" | Owner rule #158 (permanent, all /grind): measure only when the estimated code-length change is > 2 % | Estimate is far below 2 % (§3) | Follow the owner rule: no `--record`; flagged as an AC deviation in the PR. |
| `fatal` halts | `docs/04-bcos.md` / O4: `fatal` prints and halts | Owner message 5: escape to bdos | — | Under bdos while a program runs the slot-`0x14` metacall escapes to the shell; bcOS's direct `cal :fatal` and every non-bdos context still halt. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` (`oper2lib`, `EXPRESSION_BINARY.emit`, `isTermWithConst`/`isTermWithConstNumber`) | emits `div`/`mod` | Change: checked call for a divisor that may be 0 |
| `src/bc/runtime.basm` (`.sect fatal`, header `.global` list) | runtime routines; `fatal` = metacall `0x14` | New section (checked div + mod entries) |
| `src/bc/bc_stdlib.py` | loads runtime fragments; deps derived from text | Reference (no list to edit) |
| `src/bdos/bdioa.basm` (`F_bdio_run`, `F_bdio_install` + its `bdio_call` stub) | starts programs; installs the slot-`0x37` hook | Change: save state in `bdio_run`, install the slot-`0x14` handler from `bdio_install` |
| `src/bdos/bdioh.h` / `bdioh.b` (`BDIO_VAR_*`, error-code comment block) | fixed bdio addresses, code ranges | Change: new variables; mark `0xfd` as taken |
| `src/bdos/bdos.b` (`main`, the `bcos` command path) | shell; leaves to bcOS | Change: restore the original slot `0x14` when leaving to bcOS |
| `src/bc81asmc/bcOS/bcos.basm` (`fatal`, `os_call`, `os_metatab`) | the original fatal and the dispatch the handler sits behind | Reference only — **bcOS is not changed** |
| `src/tests/test_bdos_modules.py` (`MODULES`) | pins the exact sections of every `*a.basm` | Reference: add **no new section** to `bdioa.basm` (put the handler inside an existing section, as `bdio_call` sits in `F_bdio_install`) |
| `src/bc/tests/bc_codegen_tests.py` | asserts `div csci, dsdi` / `mod csci, dsdi` for constant / string divisors | Reference: constant non-zero divisors keep the inline form, so these stay valid |
| `src/tests/test_e2e_frame.py` | model for an e2e test that builds a B program (flat + obj/blink) and runs it from the shell | Reference |
| `src/tests/e2e_areas.py` | registers e2e modules to areas; `HAPPY` tier | Change: register the new e2e module |
| `docs/06-bcc64.md` "The BDOS.SYS link and the tables" | BLINK table fill (≤ 80 % cap) | Check / update the numbers if they move |

### 2.4 Key Algorithms & Behaviour

**Codegen (compiler).**
*   Divisor that is a numeric constant ≠ 0, a char constant ≠ 0, or a string label (never 0): unchanged, inline `div`/`mod csci, dsdi` — it cannot fault, and it keeps every existing codegen test and most program sites (`/ 10`, `% 16`, …) at their current size.
*   Any other divisor (variable, expression, call, constant `0`): the right operand is loaded into `dsdi` exactly as today, then the operation is a `cal` of the runtime checked-division routine (one entry for `/`, one for `%`). Result in `csci`, as before; flags/other registers after the call need not be preserved beyond what the code model already assumes after a `div`.
*   The routine does the `div`/`mod`; when `O` = 1 it raises fatal error **`0xfd`** through the runtime `fatal` path. The address printed must identify the **division site**: the return address of the routine's caller (the instruction after the site's `cal`). The routine must arrange the stack so the fatal path prints that address, whatever `os_call`'s own return addresses are (see below).
*   The runtime `fatal` section's existing contract ("stack - as error address") is kept for any other caller.

**Fatal escape (bdos).**
*   `bdio_run`, before it calls the program: records the CPU stack pointer (`ss:si`) and bdos's own `sys_stackhead` value in new bdio variables; "a program is running" = the saved stack pointer is non-zero. After the program returns normally it clears the record.
*   `bdio_install` (shell start-up): saves the original bcOS slot `0x14` address (from `os_metatab`, table base `0x000c`, entry `0x14` → `0x0034`) in a bdio variable and writes the bdos handler's address into the slot, like the slot-`0x37` install.
*   The handler (entered through `os_metacall` → `os_call` → trampoline, with `A` = code):
    *   no program running → continue into the saved original bcOS `fatal` with the same registers/stack, so the output and the halt are exactly as today (bdos's own faults still halt);
    *   program running → print the same line the bcOS `fatal` prints (`fatal error XX at AAAA`, through bcOS print metacalls), with `AAAA` = the address that the runtime `fatal`'s caller would have shown (the error address one level above the metacall/trampoline frames — derive it from the stack layout of `os_metacall`/`os_call`/`var_oscall`); then restore bdos's `sys_stackhead` and the CPU stack pointer, clear the record, and return as `bdio_run` returns, so `execute` and the shell loop go on and the prompt comes back.
*   The shell's `bcos` command (leave to the monitor) restores the original slot `0x14` before leaving, so a later metacall `0x14` never jumps into an abandoned bdos image. `exit` halts anyway.
*   Memory may be corrupted after an escape (owner accepted this); open file handles of the killed program are not closed (#230).

---

## 3. Key Decisions & Assumptions

*   **Decision (owner, messages 1, 4, 5)**: division by zero in B → runtime `fatal` code `0xfd`; under bdos `fatal` (metacall `0x14`) ends the running program and returns to the shell; elsewhere it halts as before.
*   **Decision (owner, message 2)**: E10 "destination unchanged" is confirmed and frozen; the "provisional" note in E10 goes.
*   **Decision**: the check is a shared runtime routine per call site (`cal`, +1 byte over the 2-byte register `div`) instead of inline `jrx o` (+4 bytes per site); constant non-zero divisors and string-label divisors stay unchecked inline.
*   **Decision**: error code `0xfd` in the `fX` (system) range of G7. It is free in bcOS (`docs/04-bcos.md` table) and in bdio (`bdioh.h` says `0xf4..0xfe` free); it is marked taken in the `bdioh.h`/`bdioh.b` code comment so G7's "one value per meaning" holds across both lists.
*   **Decision**: the escape state lives in the free tail of the bdio variable area (`0x0d80–0x0dd1`; the read descriptor table starts at `0x0da4` — the implementer confirms the end of the descriptor tables before picking addresses) and is documented in `docs/05-bdos.md`'s memory map.
*   **Decision**: no new section in `bdioa.basm` (the module routine list is pinned by `test_bdos_modules.py` and every section costs BLINK table space); the handler is a local label inside an existing section, as `bdio_call` is.
*   **Decision (BLINK headroom, owner rule from #214)**: the runtime gains one section. Before: `BL_SECS` 129/170 (76 %). The BDOS.SYS link must stay ≤ 80 % in every table; `test_e2e_bcc64_blink_bdos` (slow) runs before finalize.
*   **Decision — Size log skipped**: estimated code-length change ≤ 2 % (estimate: +1 B per variable-divisor site plus one ~15–25 B runtime section in programs that use it; bdos +~60 B for the handler; well under 1 % of all programs together). No `code_size.py --record`, AC 2's CSV clause is a flagged deviation (owner rule #158).
*   **Decision**: the e2e test is light (tens of seconds): one B program built and run from the shell divides a variable by zero, the fatal line appears, the shell prompt comes back and a second command runs.
*   **Assumption**: none open.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Division-by-zero fatal code | `0xfd` | free in bcOS and bdio lists, `fX` = system | runtime section; docs 03/04/05; `bdioh` comment |
| Checked operands | divisor not a non-zero numeric/char constant and not a string label | constant non-zero cannot fault | `bc_ast.py` |
| bcOS slot redirected | `0x14` (`fatal`, table address `0x0034`) | the runtime `fatal` goes through it; bcOS's own direct calls do not | `bdioa.basm` |
| Escape when no program runs | fall through to the original bcOS `fatal` (halt) | bdos's own faults keep the old behaviour | bdos handler |
| bcOS ROM | unchanged | no ROM rebuild/version change needed | — |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | bdos: `fatal` escapes to the shell while a program runs | — | `High` |
| `T2` | Compiler: checked `/` and `%` through a runtime routine | — | `Medium` |
| `T3` | e2e: division by zero under bdos returns to the shell | `T1`, `T2` | `Medium` |
| `T4` | Docs and design decisions | `T1`, `T2` | `Low` |

### T1 — bdos: `fatal` escapes to the shell while a program runs

*   **Goal**: under bdos, a metacall `0x14` (`fatal`) from a running program prints the fatal line and returns to the shell prompt; with no program running it halts exactly as today.
*   **Depends on**: —
*   **Complexity**: `High` (stack-level glue between bcOS dispatch, bdos and the program; a mistake hangs the machine).
*   **Pointers**: `src/bdos/bdioa.basm` (`F_bdio_run`, `F_bdio_install`, `bdio_call`), `src/bdos/bdioh.h` + `bdioh.b` (new `BDIO_VAR_*`, `0xfd` taken in the code comment), `src/bdos/bdos.b` (`bcos` path), `src/bc81asmc/bcOS/bcos.basm` (`os_metacall`, `os_call`, `var_oscall`, `fatal` — read only), `src/tests/test_bdos_modules.py` (no new section), `docs/06-bcc64.md` BLINK tables.
*   **Definition of Done**:
    *   §2.4 "Fatal escape" behaviour exists; no new `.sect`/`.global` in `bdioa.basm`; bcOS source unchanged;
    *   a program that triggers metacall `0x14` with code `XX` prints the bcOS-identical `fatal error XX at AAAA` line with `AAAA` = the runtime-`fatal` caller's site, then the shell prompt; a following command (e.g. `ls`) works;
    *   bdos's own `fatal` (no program running) and the monitor's `q` still halt with the old output (existing tests keep passing);
    *   `bcos` restores slot `0x14`;
    *   the flat and the obj/blink builds of bdos both work; `python3 scripts/check_memory_map.py` passes; BDOS.SYS link ≤ 80 % per BLINK table.
*   **Tests expected**: an e2e test (area bdos) with a small B program that calls the runtime `fatal` with a code (raw `asm` items, no text `asm`) from inside a nested call, checks the fatal line and the address, the prompt, and a second command; a unit-level test of the new bdio variables staying inside `0x0d80–0x0dd1` without overlapping the descriptor tables if a natural place exists (`src/tests/`). Register the e2e module in `e2e_areas.py` (not `HAPPY`).
*   **Tests to modify**: None

### T2 — Compiler: checked `/` and `%` through a runtime routine

*   **Goal**: `/` and `%` with a divisor that may be zero call a runtime routine that raises fatal `0xfd` on `O` = 1, reporting the division site; other divisors are unchanged.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_ast.py` (`oper2lib`, `EXPRESSION_BINARY.emit`, `emit_right_operand`, `isTermWithConst*`, `const_number`), `src/bc/runtime.basm` (`.sect fatal`, header globals), `src/bc/bc_stdlib.py`, `src/bc/tests/`.
*   **Definition of Done**:
    *   §2.4 "Codegen" holds in flat and `--obj` mode; `runtime.o` builds (`./buildos`), and `test_e2e_basm_obj_runtime` (BC64 assembles `runtime.basm` identically) still passes;
    *   the routine returns the `div`/`mod` result in `csci` for a non-zero divisor (same value as before) and, on zero, never returns to the site: it goes into the `fatal` path with `A` = `0xfd` and the site address as the error address;
    *   the routine's section is pulled in only by programs that use it (link step DCE);
    *   full rebuild (`./buildos && ./buildtools && ./buildapps && ./makedisc`) works, every program stays under its `#heap`/`#codelimit`/manifest `max=`; e2e goldens unchanged (no program output changes).
*   **Tests expected**: compiler unit tests — variable divisor → `cal` to the routine for `/` and `%`; constant non-zero, char and string divisors → inline instruction; constant `0` → checked; the runtime section exists, exports its entries and calls the `fatal` path with `0xfd`; an emulator-level unit test (assemble a tiny program with the runtime, run it headless with the real ROM or the CPU) showing `x / y` and `x % y` results for non-zero `y` and the fatal stop with code `fd` for `y` = 0 when no bdos is present (halts).
*   **Tests to modify**: None

### T3 — e2e: division by zero under bdos returns to the shell

*   **Goal**: the user-visible AC: a B program run from the shell that divides (and, separately, takes `%`) by a zero variable prints `fatal error fd at AAAA` and the prompt returns; a non-zero divisor gives the right result.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_frame.py` (build flat + obj/blink, put on a disc, run), `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py`.
*   **Definition of Done**: one light e2e module (tens of seconds) in area compiler (and bdos if the area map needs both), registered in `e2e_areas.py`; the printed address is checked against the program's symbol map (or the site computed from the `.map`), not a magic number; after the fatal, a second command runs.
*   **Tests expected**: as the goal; `/` and `%` both covered; one non-zero case prints the correct quotient/remainder.
*   **Tests to modify**: None

### T4 — Docs and design decisions

*   **Goal**: AC 1 and AC 3: the decisions and the B behaviour are documented.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/specs/memory/design-decisions.md` (E10; new C23 for checked division; new D19 for the fatal escape; G7 if the code list is named there; O4 note), `docs/03-compiler.md` (operators: what `x / 0` and `x % 0` do; runtime routine list near the `fatal` row), `docs/04-bcos.md` (error code `fd`; note that bdos redirects slot `0x14` while it runs), `docs/05-bdos.md` (memory map of the new variables; the fatal escape), `src/bc/CLAUDE.md` (code model note), `src/bdos/CLAUDE.md` (structure note on the slot-`0x14` hook), `docs/06-bcc64.md` (BLINK table numbers if they changed).
*   **Definition of Done**: E10 no longer says "provisional"/"do not check it today"; C23 and D19 record purpose, rationale (owner answers 1–5 above), usage and trade-offs (memory may be corrupted; handles not closed; #230 follow-up); each listed doc states the behaviour; no test parses doc text.
*   **Tests expected**: none (docs only).
*   **Tests to modify**: None

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`; `python3 scripts/check_memory_map.py`.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null`.
*   **e2e (dev)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, plus the new modules and the slow `test_e2e_bcc64_blink_bdos` (`BC64_E2E_SLOW=1`) (BLINK headroom) before finalize.
*   **Full**: `python3 run_tests.py < /dev/null` once before the PR.
*   **Observable**: boot `os.bdd`, run the test program: `fatal error fd at AAAA`, prompt back, `ls` works; `q` in the monitor still halts.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | none |
| No unresolved Open Questions (for `FINAL`) | Yes | owner answered 1–5 in the issue and in this run |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1/T2 parallel; T3/T4 after |
| Required infra reflected | N/A | |

**Self-review note**: The risky part is T1: the handler runs behind bcOS's `os_metacall` → `os_call` → `var_oscall` trampoline, so the error address and the stack to unwind must be derived from that exact layout, and the restore must also cover a fatal raised while bdos itself is servicing a program's bdio call (hence restoring bdos's `sys_stackhead`, not only `ss:si`). `test_bdos_modules.py` pins the `bdioa` sections, so no new section. The AC's code-size CSV clause is deliberately not followed (owner rule #158) and must be flagged in the PR.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
