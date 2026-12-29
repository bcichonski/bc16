# Runtime Checks End the Program and Return to the Shell Plan

**Plan Status**: `DRAFT - BLOCKED` *(only T3 and T4 are blocked, by OQ-1; T1 and T2 do not depend on it)*

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions, and verified facts.
> It holds no implementation code. The implementation agent discovers the **how** against live code. See §4.

Story: [#230](https://github.com/bcichonski/bc16/issues/230). Follow-up of #136 (decisions C23, D19). Related: #41/#60 (write handles), #247 (D21), #45 (D22), #301 (`xsxi`, G16).

---

## 1. Problem Statement

*   **Context**:
    *   Since #136 a fatal error in a program running under bdos ends that program and returns to the shell (D19). Proposals 1 and 2 of the issue are done.
    *   The escape leaves bdos's own state as the killed program left it. Reproduced on a build of this branch (2026-12-29):

        | Killed program | What happens next today |
        | :--- | :--- |
        | had a write handle open | every later `fbinopenw` gets `FF` (no free handle) until a restart, because there is one write handle |
        | had two read handles open, run twice | all four read handles are taken: the shell answers `error: FF unknown error` to **every** command that loads a program, `ls` included |
        | had changed the drive with `silent` = 0 | the prompt comes back as `B>` instead of `A>` |
        | had changed the drive with `silent` = 1 | the prompt says `A>`, but the drive port is on B: `ls` gives `error: E0 file not found` |

*   **Goal**: after a kill the shell is as usable as after a normal return. The owner gets the facts to decide which further runtime checks are worth their cost.
*   **In scope**: closing the killed program's handles; putting the drive back; docs and decision record; the cost study of proposal 3 (§2.5); the recommended check, once the owner confirms it.
*   **Out of scope**:
    *   handles that a program leaves open when it returns **normally** (behaviour unchanged, D-5);
    *   CPU stops that never reach `fatal` (bad opcode, broken stack frame, `KIL`), see §2.5 row 6;
    *   any change of the escape itself: the printed line, its address and the bcOS fallback stay.

### Facts taken from the AC and the comments

| # | Fact | Handling |
| :--- | :--- | :--- |
| AC 1 | The decision on proposals 1–3 is recorded in `design-decisions.md` | 1 and 2: D19 and C23, already there. The cleanup: T2. Proposal 3: T2 records it as open with the recommendation, T3 records the owner's answer |
| AC 2 | Division by zero under bdos prints the error and the prompt returns (e2e) | **Met** by `test_e2e_div_zero` and `test_e2e_bdos_fatal`. T1 adds the state after the kill |
| AC 3 | Non-bdos programs keep bcOS `fatal` | **Met**: `bc_div_check_tests` (`test_zero_divisor_stops_with_fatal_error_fd`, no bdos) and `test_e2e_bdos_fatal` (`test_fatal_without_program_reaches_bcos_fatal`). Unchanged here |
| AC 4 | `docs/03-compiler.md` and `docs/05-bdos.md` document the mechanism | The escape is documented. T2 updates 05 for the cleanup, T4 updates 03 for the new check |
| Owner, 2026-12-05 | The escape moved to #136 and may leave memory corrupted. #230 keeps proposal 3, the open handles and refinements | §2.4, §2.5 |

### 1.1 Technical Summary

*   **Touched components**: `BDOS.SYS` (`bdioa.basm`, `bdiofile.b`, `bdos.b`), docs 03/05, design decisions. T4 only: host compiler `bc` and one new link module.
*   **New pattern**: `bdio_run` tells its caller how the program ended (returned or killed). The shell does the cleanup, in B.
*   **Infrastructure changes**: `None`.
*   **End-state behaviour**: after a kill all handles are free, the prompt shows the drive the command was typed on, and the shell says so when an open output file was dropped.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos, compiler `bc`, docs | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
    prog[user program] -->|metacall 0x14| bcos[bcOS slot 0x14]
    bcos --> fatal[bdio_fatal<br/>bdioa.basm]
    fatal -->|returns as bdio_run,<br/>outcome: killed| shell[execute<br/>bdos.b]
    prog -->|normal ret,<br/>outcome: returned| shell
    shell -->|killed only| discard[discard all handles<br/>bdiofile.b]
    shell -->|killed only| drive[bdio_setdrive<br/>original drive]
    check[stack check routine<br/>T4, opt-in] -.->|fatal 0xfc| prog
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant U as User
    participant S as Shell (execute)
    participant P as Program
    participant F as bdio_fatal
    U->>S: A>prog
    S->>P: bdio_run
    P->>F: fatal (division by zero)
    F->>U: fatal error FD at AAAA
    F->>S: bdio_run returns "killed"
    S->>S: free every handle
    S->>U: error: open output file not saved (only if a write handle was open)
    S->>S: select drive A again, read its catalog
    S->>U: A>
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdioa.basm` | `F_bdio_run` and `bdio_fatal`: both end in the same return to the shell, today with the same result | Change (T1) |
| `src/bdos/bdiofile.b`, `src/bdos/bdio.h` | descriptor tables and `bdio_fclose`; home of the new shell-only discard function | Change (T1) |
| `src/bdos/bdos.b` | `execute` calls `bdio_run` and knows the original drive | Change (T1) |
| `src/bdos/bdioh.h` | descriptor table addresses, `BDIO_VAR_FATAL_*`, result constants, list of free codes | Change (T1; T4 reserves `0xfc`) |
| `src/tests/test_e2e_bdos_fatal.py`, `test_e2e_div_zero.py`, `test_bdioh_fatal_vars.py`, `test_xsxi_abi.py` | existing safety net of the escape | Reference; new tests beside them |
| `src/tests/e2e_areas.py` | registration of a new e2e module (`MODULE_AREA`, `MODULE_USES`) | Change if a module is added |
| `src/bc/bc.py`, `src/bc/bc_ast.py` | command line; function prologue | Change (T4) |
| new link module beside the bdos library modules, `src/buildos`, root `.gitignore` | the checked-build routine | New (T4) |
| `docs/05-bdos.md`, `docs/03-compiler.md`, `src/bdos/bdos.md`, `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md` | reference and decisions | Change (T2, T3, T4) |

### 2.4 Key Algorithms & Behaviour: cleanup after a kill

**Order in the shell, only when `bdio_run` reports "killed":**
1. Read whether the write descriptor is in use, then mark the write descriptor and all four read descriptors free. No disc access.
2. If a write handle was open, print one line: `error: open output file not saved`.
3. Select the drive on which the command was typed, not silently. This puts the drive port and the shell's idea of the drive back in step and reads the catalog again, so the free-sector figures are right. The result is ignored: a drive that is not ready shows up at the next command, as it does today.

After a normal return none of this runs.

**A write handle is discarded, not closed (D-1).** `bdio_fclose` flushes the buffer and writes the length into a catalog row. After a kill that is unsafe:
*   **Wrong disc.** The descriptor stores a catalog sector and row, but no drive. A program that copies between drives switches with `bdio_setdrive`. If it dies with the other drive selected, `fclose` would write into the catalog of the **other disc** and change the length of an unrelated file.
*   **Corrupted memory.** The owner accepts that memory may be corrupted after a kill. A damaged descriptor would send the write to any sector.

Losing the end of an unfinished output file is the smaller damage. The disc keeps exactly the bytes it has today after a kill.

**What the user sees on the disc:**

| Case | Result |
| :--- | :--- |
| file created by the program, never closed | listed with 1 sector (`fcreate` writes that length). It holds the first sector written, or old disc content if none was. `rm` removes it. Later sectors count as free and are reused |
| existing file opened for writing without `fcreate` | old length; the sectors written before the kill hold new data |
| files opened only for reading | unchanged |
| files closed before the kill | complete |

**Nested case: a fatal inside a bdio service call.** `bdio_fatal` already restores bdos's stacks from the values saved by `bdio_run`, whatever the depth, so the same cleanup runs on a clean shell frame. A sector write is one device command, so no sector is half written. The discard only resets descriptors, so it is safe even if the service was changing one of them.

**Bounds.** The discard must cover the write descriptor (`0x0d94`) and the four read descriptors (`0x0da4`–`0x0dcb`), and must not touch `BDIO_VAR_FATAL_SP` at `0x0dcc`.

**Explicit outcome.** The outcome is the return value of `bdio_run`, with named constants. It is not a scratch cell.

**Prototype.** All four cases of §1 behave as described. `BDOS.SYS` grows from 13,838 to 13,976 bytes (+138, +1.0 %), so 109 → 110 sectors, still far below `0x5c00`. The fullest BLINK table of the `BDOS.SYS` link goes from 53.2 % to 53.6 % (cap 80 %). The quick bdos e2e tier (146 tests) and the assembler and compiler unit suites pass unchanged.

### 2.5 Proposal 3: which other runtime checks (for the owner to decide)

> **Status: recommendations, not decisions. They await the owner's confirmation (OQ-1).**

**How the costs were obtained.** Each "measured" row is a throwaway prototype, built in full from this branch on 2026-12-29 and thrown away.
*   *Bytes*: linked images. The 16 disc programs total 167,432 bytes, 181,270 with `BDOS.SYS`.
*   *Instructions*: `scripts/measurements/baseline.py`. Base: `texted.b` compile (three passes) 84,103,765; `BDOS.SYS` link with BLINK 8,193,783.

| # | Check | Size | Guest instructions (compile / link) | Benefit | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1a | **Software stack only**, always on, in the shared frame-move routine | *measured* +19 to +29 B per program, +403 B in all (+0.22 %) | *measured* +2.4 % / +2.7 % | Partial. Misses a small-frame recursion with `#heap 0xf000`, where the CPU stack overflows first (the machine rebooted into bcOS), and functions with no frame | **No** |
| 1b | **Software and CPU stack**, always on, in the shared frame-move routine | *measured* +32 to +42 B per program, +624 B in all (+0.34 %) | *measured* +4.7 % / +5.2 % | Catches every tested recursion except functions with no frame | **No**, slowest option |
| 1c | **Software and CPU stack, opt-in**: a build option adds one check call per function of that module | shipped programs: *measured* **0 B** (images byte-identical). A checked build: *measured* +28 to +292 B per program (+1.0 %) | shipped: **0**. A checked build: *measured* +2.0 % / +2.0 % | Catches all five tested recursions, functions with no frame included | **Yes** |
| 2 | **CPU stack only** | *estimated* about +20 B per program (1b minus 1a, plus the error exit) | *estimated* about +2.5 % (1b minus 1a) | Misses recursion that fills the software stack first (large frames, or `#heap 0xa000`) | **No**, covered by 1c |
| 3 | **`poke` below `0x0d00`** (bcOS and its call table) | *measured* 0 to +43 B per program, +478 B in all (+0.26 %) | *measured* +0.7 % / +1.1 % | Catches a write through a null pointer. Covers only `poke8`/`poke16`: `memcpy`, `mfill`, `strncpy` and disc reads bypass it. Programs write bdio cells from `0x0d80` up legitimately, so the limit cannot be higher | **No** |
| 4 | **`peek` range** | none | none | None: all 64 K addresses are readable, so no address is invalid | **No** |
| 5 | **Heap against the CPU stack** in `malloc` | 0, already there | 0 | `malloc` returns 0 when a chunk would come within 64 bytes of the CPU stack | **Nothing to add** |
| 6 | **CPU stops** (bad opcode, broken stack frame, stack below `0x0000`) | not estimated: needs a trap in the CPU and a ROM handler | not estimated | Would catch wild jumps, which halt the machine today | **No** here; a machine story of its own if wanted |

BLINK's tables do not decide anything: with 1a, 1b or 3 the fullest table of the `BDOS.SYS` link stays at 53.2 %.

**Behaviour of the tested recursions** (a function that calls itself without end):

| Program | Today | 1a | 1b | 1c |
| :--- | :--- | :--- | :--- | :--- |
| 2-byte frame, `#heap 0xa000` | crash | caught | caught | caught |
| 2-byte frame, `#heap 0xf000` | crash | **reboots into bcOS** | caught | caught |
| 20-byte frame, `#heap 0xa000` | hangs | caught | caught | caught |
| 20-byte frame, `#heap 0xf000` | hangs | caught | caught | caught |
| no frame | hangs | hangs | hangs | caught |

"Hangs" = still running at the 20 M instruction limit. "Crash" = the emulator itself ended with a Python `KeyError` (see the note below).

**Why opt-in.** Shipped programs are not near their limits. In the measured `ls`, `cat`, `rm`, BLINK, BCC, BCC2 and BCC3 sessions the software stack used at most about 220 bytes and the CPU stack at most 144, while the smallest room for the software stack is 3,053 bytes (BLINK). An always-on check would slow every program to guard against an error that only appears while a program is being written. The option gives that developer the full check and costs nothing elsewhere.

**Limits of 1c**, to be documented:
*   the check compares against `#heap` in steps of 256 bytes. It does not see fixed buffers that a program places between its code and `#heap` (`cp`), nor data above `#heap` (the tables of BLINK and the BCC passes);
*   library objects are built without the option, so only the program's own functions are checked;
*   the host `bc` only. BCC on the BC64 does not get the option in this story.

**Note, not part of this story:** a runaway recursion can end the emulator with a Python `KeyError` in `bc818x_cpu.py` (`mov_other_imm`, register number 0) instead of a clean CPU stop. It deserves its own issue.

---

## 3. Key Decisions & Assumptions

These are the planner's design decisions. The owner's rules they follow are named.

*   **D-1 Discard, do not close.** A killed program's write handle is freed without a flush or a catalog write. Rationale in §2.4. Rejected: normal close (can damage another disc); storing the drive in each descriptor so that a close is safe (more state and code, and a corrupted descriptor stays a risk); deleting the unfinished file (a catalog write after a possible corruption, and bdio cannot tell a created file from an existing one).
*   **D-2 The user is told.** One line, only when a write handle was open. A kill without one prints exactly what it prints today, so the existing tests keep their expectations.
*   **D-3 The drive goes back to the one the command was typed on.** The shell already guarantees this before it starts a program (D14).
*   **D-4 The cleanup runs in the shell, in B**, driven by the return value of `bdio_run`. Rejected: doing it in `bdio_fatal`, which would call B from an assembly escape path and hide the step from the reader of `execute`.
*   **D-5 Normal return is unchanged.** The issue asks for the killed program's handles only.
*   **D-6 Size log skipped**: estimated code-length change ≤ 2 % (estimate: `BDOS.SYS` +1.0 % by prototype, every other shipped program 0 %).
*   **D-7 (T4, if confirmed) The check routine is its own link module, not a section of `runtime.basm`.** It needs the linker symbol `__heap`, which flat builds do not have. Adding that external to the runtime breaks `bc_runtime_loader_tests` (`test_both_externs_are_declared_before_the_first_section`) and would change `RUNTIME.O` on the compiler disc for nothing.
*   **Assumption**: "closing the open file handles" (owner's comment) means the handles must be free again; it does not ask for unfinished output to be saved. Most conservative reading, since the disc content after a kill stays as it is today. The owner can overrule it when reviewing; the change would stay inside T1.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Outcome of `bdio_run` | `0x00` returned, `0x01` killed, as named constants | `0x00` is what a normal return gives today | `bdioh.h` |
| Write handle after a kill | discard | D-1 | `bdiofile.b` |
| Message | `error: open output file not saved` | D-2 | `bdos.b` |
| Drive after a kill | the drive of the command line | D-3 | `bdos.b` |
| Fatal code of the stack check (T4) | `0xfc` | free today, next to `0xfd` (C23), same `0xfX` system group (G7) | check module; reserved in `bdioh.h` and docs |
| Option name (T4) | `--check-stack`, object mode (`--obj`) only | `__heap` exists only in linked programs | `bc.py` |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| **OQ-1**: Proposal 3: which further runtime checks should be added? Recommended: **1c only** (opt-in stack check, `bc --obj --check-stack`, fatal `0xfc`), and none of the others. Alternatives: the same check always on (about +1.0 % size, +2 % instructions in every program), or no check at all | T4 would build something the owner does not want, or slow every program. AC 1 cannot be ticked without the answer | AC text ("decision on 1–3 is recorded") and the comment of 2026-12-05 leave it open; no decision in `design-decisions.md`; the roadmap only lists the issue. Costs and benefits measured in §2.5 | bcichonski, at plan review. "1c" releases T3 and T4 as written; "none" releases T3 and drops T4; anything else is an amendment of T4 |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Clean up bdos after a killed program | — | `High` |
| `T2` | Document the cleanup and extend D19 | `T1` | `Low` |
| `T3` | Record the owner's decision on proposal 3 | `T2`, **OQ-1** | `Low` |
| `T4` | Opt-in stack check in the host compiler | `T3`, **OQ-1** (answer "1c") | `Medium` |

T1 and T2 can be implemented before OQ-1 is answered.

### T1 — Clean up bdos after a killed program

*   **Goal**: after a kill all file handles are free, the original drive is selected and the user knows if an output file was dropped.
*   **Depends on**: `—`
*   **Complexity**: `High`: kernel escape path, stack-exact assembly, disc safety.
*   **Pointers**: `src/bdos/bdioa.basm`, `src/bdos/bdiofile.b`, `src/bdos/bdio.h`, `src/bdos/bdioh.h`, `src/bdos/bdos.b`; §2.4.
*   **Definition of Done**:
    *   `bdio_run` returns the outcome of §3.1 on both paths; `xsxi`, `sys_stackhead`, the CPU stack and the cleared `BDIO_VAR_FATAL_SP` are as before;
    *   after a kill the shell frees the write descriptor and all four read descriptors, prints the message only if a write handle was open, and selects the original drive;
    *   no disc write happens in the cleanup; a normal return runs none of it;
    *   the discard function is shell-only: not in `bdio_dispatch`, no wrapper in `bdosh.b`;
    *   the comment of `bdio_fatal` no longer says that handles stay open;
    *   the full build passes with `#codelimit 0x5c00`, and `scripts/check_memory_map.py` passes.
*   **Tests expected** (new; own modules: `test_e2e_bdos_fatal` or a new e2e module registered in `e2e_areas.py`, and one unit module):
    *   *unit*: `bdio_run` reports "returned" after a normal return and "killed" after a fatal, with bdos's stack head and `xsxi` restored; the discarded range covers both descriptor tables and ends at or before `BDIO_VAR_FATAL_SP`;
    *   *e2e*, a program killed with a **buffered write handle** open: the message appears; a following program can create, write and close a file; the unfinished file is listed with 1 sector; the files that were there before are unchanged;
    *   *e2e*, a program killed with **read handles** open, run often enough to use up all four: `ls` still loads, and the message does not appear;
    *   *e2e*, a program killed after a **drive change**, both silent and not: the prompt shows the original drive and `ls` lists that drive;
    *   *e2e*, a write handle on one drive and the **other drive selected** at the kill: the catalogs of both discs are unchanged by the cleanup;
    *   *e2e*, a fatal **inside a bdio service** with a write handle open: same cleanup.
*   **Tests to modify**: `None`. The prototype passed the quick bdos e2e tier, `test_xsxi_abi`, `test_bdos_modules` and `test_bdioh_fatal_vars` unchanged.

### T2 — Document the cleanup and extend D19

*   **Goal**: reference docs and decisions describe the state after a kill.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` ("Fatal escape", "Boot", "Memory map", write handles), `src/bdos/bdos.md`, `src/bdos/CLAUDE.md` (fatal escape), `docs/specs/memory/design-decisions.md` (D19), `docs/analysis/01-machine.md`, `docs/analysis/03-bcos-bdos.md`.
*   **Definition of Done**:
    *   doc 05 states what is cleaned up, the message, and the "what the user sees on the disc" table of §2.4;
    *   D19 gains the cleanup, the discard rule with its rationale and rejected alternatives. Its trade-off "handles are not closed (follow-up #230)" is replaced;
    *   D19 or a neighbouring entry says that proposal 3 is **open**: recommendation of §2.5, awaiting the owner. It must not read as an owner decision;
    *   the current figures of `BDOS.SYS` (bytes, end address, sectors, last-sector byte, free bytes) are taken from the built `bdos.map` / `bdos.prg` wherever the docs state the current value. The historical figures in D22 stay.
*   **Tests expected**: none (docs only; owner rule: no tests pinned to docs).
*   **Tests to modify**: `None`

### T3 — Record the owner's decision on proposal 3

*   **Goal**: AC 1 is complete.
*   **Depends on**: `T2` and the answer to **OQ-1**. Do not start without it.
*   **Complexity**: `Low`
*   **Pointers**: `docs/specs/memory/design-decisions.md`.
*   **Definition of Done**: the entry left open by T2 states the owner's answer with its date, the checks chosen and rejected, and the cost figures of §2.5 with their basis (measured or estimated).
*   **Tests expected**: none (docs only).
*   **Tests to modify**: `None`

### T4 — Opt-in stack check in the host compiler

*   **Goal**: a developer can build a program that stops with `fatal error fc at AAAA` when either stack runs into the other's area, instead of hanging.
*   **Depends on**: `T3` and the answer "1c" to **OQ-1**. Dropped if the owner wants no check.
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc.py`, `src/bc/bc_ast.py` (function prologue), a new link module next to `src/bdos/*a.basm`, `src/buildos`, root `.gitignore`, `src/bdos/bdioh.h` (code list), `docs/03-compiler.md`, `docs/05-bdos.md` (codes), G7 and O4 in the design decisions, `src/bc/CLAUDE.md`.
*   **Definition of Done**:
    *   with `--obj --check-stack` every function of the compiled module, with or without a frame, checks both stacks once on entry, after its frame is set up. The software stack must end below the page of `#heap`, and the CPU stack must not be below that page;
    *   a failed check raises fatal `0xfc` through the runtime `fatal`. The printed address lies in the function that failed. Under bdos the shell prompt returns, with the cleanup of T1;
    *   the check keeps `csci`, `dsdi`, `xsxi` and both stacks unchanged on success;
    *   without the option the output is byte-identical to before, for every shipped program;
    *   the option without `--obj`, or with `--tok` or `--ir`, is a clear usage error;
    *   `0xfc` is marked as taken in `bdioh.h`, doc 05, G7 and O4. Doc 03 describes the option and the limits listed in §2.5.
*   **Tests expected** (new; own modules: one compiler unit module, one e2e module registered in `e2e_areas.py`, area `compiler`):
    *   *unit*: check present once per function with the option, absent without it; invalid option combinations rejected; the routine leaves the registers named above unchanged when both stacks are fine;
    *   *e2e*: endless recursion with a small frame and a high `#heap` (CPU stack first), with a large frame (software stack first) and with no frame all end in `fatal error FC` and a working prompt; a normal checked program runs to its end.
*   **Tests to modify**: `None`. With the routine in its own module (D-7) no existing runtime or codegen test changes.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, then `python3 scripts/check_memory_map.py`.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`.
*   **Impacted test scope** (run once, in `/grind2` Step 3b): the modules the task pointers select via `python3 src/tests/e2e_areas.py modules --paths <pointers>`, quick tier, plus each task's own test modules. T1 changes the kernel, so its pointers select nearly every e2e module that boots; T4's compiler paths do the same. T2 and T3 select none.
*   **Size**: no size step (D-6). If a measurement made anyway shows more than 2 %, keep it.
*   **Observable behaviour**:
    *   the four cases of §1 end with a usable prompt on the original drive;
    *   a kill without an open write handle prints the same text as today;
    *   T4 only: the five recursions of §2.5, built with the option, end in `fatal error FC` and a prompt.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; measurements name their script and base figures |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question | No | One assumption (§3, meaning of "closing") is closed with the conservative reading under the unattended rules, not left open |
| No unresolved Open Questions (for `FINAL`) | No | OQ-1 is an owner decision, hence `DRAFT - BLOCKED` |
| Each Decision states a single committed approach | Yes | §2.5 is a recommendation, marked as such |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1 and T2 do not depend on OQ-1 |
| Existing tests covering changed behaviour were searched for; `Tests to modify` is complete | Yes | T1 checked by prototype; T4 by running the compiler suite on a prototype, which led to D-7 |
| Required infra reflected (toggle, bicep) | N/A | No toggle, no cloud infrastructure |

**Self-review note**: The faults of §1 and every "measured" figure come from builds of this branch in a scratch copy; the prototypes were not kept. The T4 prototype had its routine inside `runtime.basm`; moving it to its own module (D-7) is untested, but the routine and the calls are the same. The scratch copy was not a git repository, so the tests that list tracked files could not pass there: one emulator test (`test_source_line_rules`, which fails without the change too) and 10 in the release suite. T1 is therefore not yet checked against the release suite. The implementer should take most care with the return value of `bdio_run` on the two assembly paths and with the upper bound of the discarded range (`0x0dcc`).

---

## 7. Amendment Log

*Empty.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
