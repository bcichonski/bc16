# Web Console Tool Window: CPU Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: the web console (`src/web/`) shows a terminal and a drive panel. It has *Pause* and *Reset*, but no view of the
    CPU. `docs/08-web-console.md` §4.7 reserves room for tool windows and describes a `snapshot` message and `inspect_*` methods;
    none of that exists on `df5847e`.
*   **Goal**: a CPU window with the registers, the flags, PC and the disassembled instruction, plus *Step* and *Run to address*.
    As the first tool window it also adds the shared snapshot mechanism, which a later tool window could reuse.
*   **In scope**: the snapshot message, `WebMachine.inspect_cpu`, a one-instruction decoder built on the ISA table, a stop address
    for runs, the window itself, docs.
*   **Out of scope**: memory view (#272), FDD view (#273), crash panel (#270); a disassembler tool or listing (#178); breakpoints that
    stay set, step over, step out, labels from `.map` files, editing registers or memory; any browser other than Chrome.

### 1.1 Technical Summary

*   **Touched projects**: `src/bc64/` (CPU run loops, `bc64_machine.py`, `bc64_web.py`, one new module), `src/web/`, tests, docs.
*   **New patterns**: a read-only `inspect_<view>()` method per tool window; a pull-only `snapshot` message; a stop address passed
    explicitly to a slice.
*   **Infrastructure changes**: None. No new dependency, no CI change, no change to the ROM, the discs or guest code.
*   **End-state observable behaviour**: a *CPU* button in the toolbar opens a panel. Paused at `A>`, it shows PC at `readstr_loop`
    and `in a, #0x0`. *Step* runs one instruction and *Run to* stops at the address given.

### 1.2 Facts extracted from the AC

| AC | Fact | Tasks |
| :--- | :--- | :--- |
| AC-1 | With the window closed, instr/s is unchanged. No tolerance is given: see D-9 for the measurable reading | T1, T4, T5, T6 |
| AC-2 | Paused at `A>`, the window shows PC = bcOS `readstr_loop` and the right disassembly | T2, T3, T5, T6 |
| AC-3 | *Step* runs exactly one instruction; *Run to address* stops there | T1, T4, T5, T6 |
| AC-4 | `inspect_*` has unit tests in the emulator suite (`src/bc64/tests/`) | T3 |
| Proposal | The worker answers `snapshot` between slices; the panel asks only while open; it docks beside or under the terminal | T4, T5 |
| Proposal | *Step* and *Run to* are available while paused or waiting | T4, T5 |

### 1.3 Verified facts (`df5847e`)

*   **Pause exists already.** The page has a *Pause*/*Resume* button; the worker keeps a `paused` flag beside its status
    (`running`, `wait`, `halted`, `error`) and also accepts *Pause* while waiting. No new pause concept is needed.
*   Keys typed **while paused** are queued and not run. Keys typed in `wait` while not paused start the machine at once.
*   `readstr_loop` is the instruction `in a, #0x0` (`src/bc81asmc/bcOS/bcoslib.basm`), bytes `C0 10`. Its address reaches the page's
    worker through `manifest.json` and tests through `bc64_web.read_map_addresses`, so nothing has to be hard-coded.
*   When no key is queued, that `IN` raises `NeedInput` and `WebMachine.step` rewinds PC to it (E19). A slice of one instruction there
    executes nothing.
*   `bc818x_isa.FORMS` describes every instruction form, and `form_for_bytes` finds the form of a byte sequence. The longest form is
    6 bytes. There is no code yet that renders operands.
*   The CPU also runs some first bytes that are in no form (for example `0x03` acts like `nop`); `form_for_bytes` returns nothing there.
*   Each slice starts by fetching the byte at PC again. So the bytes in memory at PC are always what the next slice executes.
*   Running the machine one instruction per call costs about 15 times more than a slice (probe on this branch: 0.16 M against
    1.9–2.9 M instructions/s), while a loop inside the CPU that also compares PC keeps about 60–90 % of the speed.
*   `scripts/make_web.py` puts every top-level `src/bc64/*.py` in the site's zip, and copies only **git-tracked** files of `src/web/`.
*   The site tests resolve every local script tag of `index.html`; `test_web_worker_glue.py` runs the worker's Python glue on CPython.

---

## 2. Architecture & Design

### 2.1 Overview

#### C2 diagram

```mermaid
flowchart LR
  subgraph Page [main thread]
    APP[app.js<br/>toolbar, state, terminal]
    CPUW[cpu.js<br/>CPU window]
  end
  subgraph Worker [worker.js]
    PROTO[message handlers<br/>and slice loop]
    GLUE[Python glue]
  end
  subgraph Py [src/bc64 under Pyodide]
    WEB[WebMachine<br/>step, inspect_cpu]
    DIS[bc818x_disasm]
    CPU[Bc818x]
    ISA[bc818x_isa FORMS]
  end
  APP <-->|state| CPUW
  CPUW -->|snapshot, step, run_to| PROTO
  PROTO -->|snapshot data, state| APP
  PROTO --> GLUE --> WEB
  WEB --> CPU
  WEB --> DIS --> ISA
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as User
  participant W as CPU window
  participant K as Worker
  participant M as WebMachine
  U->>W: open (machine paused at A>)
  W->>K: snapshot, view cpu
  K->>M: inspect_cpu
  M-->>W: registers, flags, instruction at PC
  U->>W: Step
  W->>K: step
  K->>M: one instruction
  K-->>W: state (paused)
  W->>K: snapshot, view cpu
  M-->>W: new values
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Whether to build it at all | Issue #271 (2026-12-09), `docs/08-web-console.md` §4.7, `docs/01-emulator.md` | Owner cut of 2026-12-15 in `docs/analysis/` | the cut says no debugger or disassembler, and names #270–#273 | D-0: this one issue is built |
| ISA module name | Issue: `bc8183_isa` | Code: `bc818x_isa` (#303) | renamed | use `bc818x_isa` |
| Design page | Issue: `docs/analysis/09-web-console.md` | `docs/08-web-console.md` | moved on 2026-12-14 | use the current page |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc818x_cpu.py` | run loops; gains a run with a stop address beside the fast and traced loops | Change (additive) |
| `src/bc64/bc64_machine.py` | passes the optional stop address to the CPU | Change |
| `src/bc64/bc64_web.py` | `step` with a stop address, a new status, `inspect_cpu` | Change |
| `src/bc64/bc818x_disasm.py` | decodes one instruction to text from the ISA table | New |
| `src/bc818x_isa.py` | the form table and the register and pair names | Reference |
| `src/web/worker.js` | the three new messages, the run-to target, the Python glue | Change |
| `src/web/app.js` | routes `snapshot` answers and state changes to an open tool window; the toolbar button | Change |
| `src/web/cpu.js` | the CPU window | New |
| `src/web/index.html`, `src/web/style.css` | the button, the panel, its look, a help line | Change |
| `src/bc64/tests/`, `src/bc81asmc/tests/`, `src/tests/test_e2e_web.py`, `scripts/tests/test_web_worker_glue.py` | new tests | Change (add only) |
| `docs/01-emulator.md`, `docs/08-web-console.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/` | see T6 | Change |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 Run with a stop address

*   A run or slice may carry a stop address. It ends **after** the instruction that brings PC to that address, so the instruction at the
    address has not run yet.
*   At least one instruction runs before the comparison. *Run to* the current PC therefore means "until it comes back here".
*   The comparison is made after every executed instruction, so a stop on the last instruction of a slice is still reported, and the
    next slice needs no check at its start.
*   Precedence when several things happen on one instruction: halt, then stop, then the instruction limit. A `NeedInput` is a wait, never a
    stop.
*   It works in both loops (fast and traced or replaced step method). Faults, the clean CPU stops and the executed count behave as in a
    normal run.
*   A block instruction (`cpl`, `cpr`, `fil`) moves one byte per execution, and PC stays on it while bytes are left (#302, M16). *Step* runs
    one such execution. A stop address on the block instruction itself is hit again after each byte **except the last**: that
    execution moves PC past the instruction (+2). With a count of 0 at the start, one execution moves no byte and PC goes past it, so there is no
    hit.
*   Without a stop address, the loop that runs is the present fast loop, unchanged.
*   `WebMachine.step` takes the stop address as an optional argument and returns one more status for "stopped at the address". An address
    outside `0x0000`–`0xffff` is a `ValueError`. The machine stores no target: the caller passes it on each slice.

#### 2.4.2 Decoding one instruction

*   Input: the bytes at an address (wrapping modulo 64 K, as the CPU fetches), the address, and the CPU name.
*   Only forms the CPU's feature set runs are candidates. A form matches when its fixed nibbles match **and** every operand field is valid
    **for that form**. The sets come from the ISA module:
    *   a register field names a register of that CPU; a pair field names a pair of that CPU by its **high** register;
    *   **frame forms** (`E3`–`E6`) take only the registers and pairs the ISA module lists for them, for the data and for the offset. For example
        `E3 B0 05` names F, on which the CPU stops, so it is not decoded;
    *   **`jrx t, r`** (`E2`) names its pair by **either** register, and the text shows the register that is encoded (`jrx z, ci`, `jrx z, cs`),
        never the pair name: the assembler rejects `jrx z, csci`, and the pair name would lose which register was encoded;
    *   **16-bit ALU, register form** (`5F k8 pq`): the CPU ignores the second nibble and always uses the pair implied by the first
        (`ALU16_IMPLIED_PAIR`). The form matches only when the second nibble names that implied pair. A mismatch, or a first pair with no implied
        pair (`sssi`, `esei`, `xsxi`), is not decoded, so the window never names a pair the CPU does not use;
    *   `clr pair` matches only when its low nibble is the low register of the pair.
*   Output: the length, the bytes used, the text, and whether it was decoded.
*   **Text** follows the assembler's syntax, lower case, numbers as `0x…`. For every form the assembler emits and that has no label
    operand, a text the assembler accepts assembles back to the same bytes. A few operands run on the CPU but are refused by the assembler
    (for example `jmp z, af`, `jmr z, ei`); they are shown in the same syntax.
*   **Label operands** show the absolute target as a number, worked out with the CPU's own base for each form: `jmr` counts from the
    instruction's address, `clr` from that address + 2, `jrx` from that address + 3, and `cal` is absolute. Sign-magnitude
    distances are decoded as such, and the result wraps modulo 64 K.
*   The short `jmp t, :label` jumps to `CS:ll`, where CS is known only at run time. It shows as `cs:0xll`, not as a guessed address.
*   The constant frame offsets are signed: a negative one shows as `#[xsxi-0x05]`, also the long ones. A negative zero (`80`, `80 00`)
    shows as `+0x00` or `+0x0000`; it is the one operand whose text assembles to other bytes with the same meaning.
*   **No match**: one byte, shown as `.db 0xHH` and marked as not decoded. The window does not claim that the CPU would stop there, or that
    the instruction is one byte long, because the CPU accepts some bytes that match no form (§1.3 and the 16-bit ALU rule above).

#### 2.4.3 `inspect_cpu`

*   Returns plain numbers, strings, booleans and lists only: the CPU name; every register that CPU has, by name, PC included; the
    flags Z, C, N, O; the instruction at PC (address, bytes, text, decoded or not).
*   The flags are the **flag bits** the conditional jumps test, not the bits of the F register's value, because the two can differ after
    a program writes F. F itself is among the registers.
*   **Read-only**: it changes no register, no prefetched byte, no memory, no queued key, no buffered output and no status, and it can be
    called in every state, also before the first step, after a halt and after an emulator error.

#### 2.4.4 Messages

| Message | Direction | Meaning |
| :--- | :--- | :--- |
| `snapshot` with `view: "cpu"` | page → worker | ask for one snapshot; an unknown view is ignored |
| `snapshot` with `view`, `data` | worker → page | the answer |
| `step` | page → worker | run one instruction |
| `run_to` with `address` (integer, or `null` to cancel) | page → worker | run until PC is at the address |
| `state`, one more field `run_to` | worker → page | the armed address, or `null` |

*   The data crosses the Python border as one JSON string, so no Python proxy is created (the rule of the present glue).
*   The message handlers already run only between slices, which is what "answered between slices" needs.
*   A snapshot that fails gives a notice. It must **not** go down the present path that turns any handler failure during a run into a
    machine error, because looking at the machine must not stop it.
*   An exception of the emulator during *Step* is a run error, shown like one in a slice, with its output flushed first.

#### 2.4.5 Worker state rules

*Step* and *Run to* **with an address** are accepted only when no slice loop is active and the machine is paused or waiting. Otherwise they are
ignored. The cancel (`run_to` with `null`) is accepted **in every state, also between the slices of a running machine**: the machine keeps its status
and goes on, from the next slice without a stop address. It posts a state, so the page sees that nothing is armed. With nothing armed it does nothing.

| Event | Result |
| :--- | :--- |
| *Step*, paused or waiting | the machine becomes (or stays) paused, any armed address is cleared, one instruction runs, output is flushed, the drives and the changed discs are read back (see below), the state is posted |
| *Step* on a keyboard `IN` with no key queued | nothing executes, PC stays, the machine is paused, a notice says to type a key and step again |
| *Step* on `KIL` | halted, as in a normal run |
| *Run to* | the address is armed, the machine is no longer paused, slices run with the address |
| The address is reached | the address is cleared, the machine is **paused**, the drives and the changed discs are read back, a notice names the address, the state is posted |
| The machine waits for a key while armed | normal waiting state; the address **stays armed**, and typing goes on with it |
| *Pause*, *Resume*, *Reset*, halt, run error, `run_to` with `null`, a new *Run to* | the old address is cleared |

*   Keeping the address across a wait is what makes *Run to* useful at `A>`: arm an address, type `ls`, and the run stops in `ls`.
*   Pausing on *Step* from a waiting machine is needed so that the next typed key is queued for the next *Step* and does not start the
    machine.
*   One `OUT` can write a sector or eject a disc. So after a *Step* and after an address stop the worker reads the drives back and
    checks the changed discs **before** it posts the state, as it does when a run pauses or waits. Otherwise the drive panel and the warning on leaving the page
    would be stale.
*   A swap, eject or upload at a prompt is not affected by an armed address, and stays refused while paused, as today.

#### 2.4.6 The window

*   A *CPU* toggle button in the toolbar; closed at page load. The panel is in the side column, above the drives, so it is beside the
    terminal on wide windows and under it at 960 px or less. No horizontal scrolling at 432 px.
*   **When it asks**: once when it opens, and once for each `state` message that is not `running`. No timer and no polling.
*   **Closed**: it sends nothing and does no work on a state message. Closing it with an address armed sends the cancel, also while the machine
    runs, so a closed window never leaves the slower loop on.
*   **While running**: the values stay, dimmed, with a line that says the machine is running; *Step* and *Run to* are disabled.
*   **Halted or error**: the values are shown, the two actions are disabled.
*   **Address field**: 1 to 4 hex digits, with or without `0x`. Anything else shows a message in the window and sends nothing. Enter in the
    field equals the *Run to* button.
*   **Armed**: the window shows the address and a *Cancel* action, which is enabled while the machine runs too.
*   The instruction is shown with its address, its bytes and its text.
*   The focus stays on the control after *Step* and *Run to*, so *Step* can be repeated from the keyboard. (The other toolbar buttons give
    the focus back to the terminal.) The button carries `aria-expanded`, and the panel has a label.

---

## 3. Key Decisions & Assumptions

*   **D-0 Decision — #271 is built.** The owner requested delivery of #271 on 2026-12-29, which takes precedence over the 2026-12-15 cut for this
    one issue. (Source: the owner's start of this run, as given by its orchestrator.) The cut (`docs/analysis/02-emulator.md` §5,
    `07-tools-and-games.md`, M15, the roadmap's "What stays out") says that no disassembler, monitor, debugger or profiler is built, and it is newer
    than the issue. The owner did not comment on the cut itself, so it stays as written, and #178, #270, #272, #273, `brk`, the
    emulator monitor and `bdb` keep their current status. **The PR must list this under deviations / decisions for the owner.**
*   **D-1 Decision — the stop address is a separate run loop inside the CPU.** One call per instruction from `WebMachine` is about 15 times
    slower (§1.3), and a comparison in the present fast loop would slow every run and break AC-1. Writing a stop byte into guest
    memory is rejected, because the guest could read or overwrite it.
*   **D-2 Decision — the decoder is a small module in `src/bc64/`, driven by `FORMS`.** It decodes one instruction for the window. It is not
    the tool of #178: no listing, no labels, no command line. It writes no encoding number of its own (G14).
*   **D-3 Decision — snapshots are pulled, never pushed.** The worker keeps no list of open windows, so a closed window costs nothing by
    construction. A later tool window would add a view name and an `inspect_*` method.
*   **D-4 Decision — each tool window has its own page script** (`src/web/cpu.js` here). `app.js` holds only the shared part: routing
    `snapshot` answers and state changes to a window that is open.
*   **D-5 Decision — the caller passes the stop address on every slice.** `WebMachine` holds no hidden target (owner's
    rule: explicit over hidden state). The worker owns the armed address, beside its `paused` flag.
*   **D-6 Decision — size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %, no guest code changes).
*   **D-7 Decision — no committed browser test.** The page is checked by hand in Chrome (owner, 2026-12-09; G19). T6 runs an uncommitted
    Playwright smoke. All Python logic has tests.
*   **D-8 Decision — a new design decision `E21`** records the tool-window rules (§2.4.3–2.4.5), so that a later tool window can follow them.
*   **D-9 Assumption — what "speed is unchanged" means (AC-1).** The AC gives no tolerance, and Chrome runs vary by several percent. It is met when
    both hold:
    1.  *by construction*: with the window closed the page sends no `snapshot`, `step` or `run_to`, and the fast loop of the CPU has no
        changed line;
    2.  *by measurement* in Chrome, on the built sites of `df5847e` and of this branch, window never opened: the median instr/s of the branch
        divided by the median instr/s of the base is at least 0.97. The method is in §5. If the base runs alone spread by more than 3 %
        (interquartile range over median), the number of pairs is doubled once. If they still do, the limit is 1 minus that measured spread,
        and the PR says so.

    A ratio under the limit means AC-1 is **not** met: the cause is found and fixed, and the measurement repeated. It is not waived in the PR.
*   **D-10 Assumption — a *Step* on a keyboard `IN` with no key executes nothing** and says so. The `IN` cannot complete without a key (E19),
    and inventing one would change the program's input. AC-3 is tested with a key queued.
*   **D-11 Assumption — while the machine runs the window does not refresh.** The issue asks for the actions "while paused or waiting", and the
    design page has the memory view refresh "when the machine pauses or waits". Live values would need polling, which the page avoids.
*   **D-12 Assumption — PC is shown as an address, not as the name `readstr_loop`.** The site carries no symbol map. AC-2 is checked by
    comparing with the address in the manifest.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Status when the stop address is reached | `"stopped"` | a fourth value beside `running`, `wait`, `halted` | `bc64_web.py` |
| Message types | `snapshot`, `step`, `run_to` | §2.4.4 | `worker.js`, `app.js`, `cpu.js` |
| View name | `cpu` | one name per `inspect_*` method | worker and page |
| Undecoded byte | `.db 0xHH`, length 1 | valid assembler text, no claim about the CPU | `bc818x_disasm.py` |
| Flags shown | Z, C, N, O | the ones conditions can test | `inspect_cpu`, `cpu.js` |
| Speed limit (AC-1) | median instr/s, branch ÷ base, ≥ 0.97; ≥ 1 − spread only when the base's spread is still over 3 % after doubling the pairs | D-9 | §5, PR text |
| Smallest window width | 432 px | owner, #295 | `style.css` |
| Browser | Chrome only | owner, 2026-12-10 | — |

### 3.2 Open Questions

No open questions. (OQ-1, whether to build #271 in spite of the 2026-12-15 cut, is closed by D-0.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Run with a stop address in the CPU and `WebMachine` | — | `Medium` |
| `T2` | One-instruction decoder from the ISA table | — | `Medium` |
| `T3` | `WebMachine.inspect_cpu` and its tests on the real system | T1, T2 | `Medium` |
| `T4` | Worker: `snapshot`, `step`, `run_to` | T3 | `Medium` |
| `T5` | The CPU window in the page | T4 | `Medium` |
| `T6` | Chrome smoke, speed measurement, docs | T5 | `Medium` |

All paths are in the repository bcichonski/bc16.

### T1 — Run with a stop address in the CPU and `WebMachine`

*   **Goal**: a run or slice can end when PC reaches a given address, following §2.4.1, and `WebMachine.step` offers it.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc818x_cpu.py` (`run_slice`, `run_fast`, `run_traced`), `src/bc64/bc64_machine.py` (`Bc64.run`),
    `src/bc64/bc64_web.py` (`WebMachine.step`)
*   **Definition of Done**:
    *   all rules of §2.4.1 hold, in the fast and the traced loop;
    *   a call without a stop address behaves as before, and `run_fast` has no changed line in the diff;
    *   the wait and rewind path, the sticky halt and the "a failed call clears an old wait" rule of `step` hold with a stop address too;
    *   `at_prompt` is `None` after a stop.
*   **Tests expected**: unit, new modules `src/bc64/tests/test_cpu_run_to.py` and `src/bc64/tests/test_web_run_to.py`. Stop before the instruction at the
    address; an address equal to the start PC in a loop; stop on the last instruction of a slice; the address reached in a later slice, for
    several slice sizes; an address never reached; halt beats stop; a wait at the address is a wait; a stop address on a block
    instruction with a count of 0, 1 and more than 1; the traced
    loop gives the same result as the fast one; the executed count; an address out of range.
*   **Tests to modify**: `None`

### T2 — One-instruction decoder from the ISA table

*   **Goal**: turn the bytes at an address into the instruction text of §2.4.2.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: new `src/bc64/bc818x_disasm.py`; `src/bc818x_isa.py` (reference); `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` (how a test
    assembles text and runs it on the CPU in one process)
*   **Definition of Done**:
    *   every rule of §2.4.2 holds, and every form of the table decodes on a CPU that has it; the module holds no opcode, register or mode number of its own;
    *   the site zip contains the module and `bc64_web` can import it there (no change to `make_web.py` is expected);
    *   no import beyond the standard library, `bc818x_isa` and the `bc64` package.
*   **Tests expected**: unit. In `src/bc64/tests/test_disasm.py`: undecoded bytes, a register number the CPU lacks, a bc8186 form on the bc8183, wrap at
    `0xffff`, negative offsets, the short jump; operand bytes a frame form rejects (data register, data pair, offset register, offset pair, the `mov xsxi`
    pair); `jrx` with segment and with index registers; the 16-bit register form with the implied second pair, with another one, and with
    a first pair that has none. In `src/bc81asmc/tests/bc81asmc_disasm_tests.py`: (a) for every emitted form without a label operand and
    every operand the assembler accepts for it, assembling, decoding and assembling again gives the same bytes, and the decoder reports the
    instruction as decoded; (b) for every form with a label operand, except the short jump, the shown target equals PC after the CPU runs the
    taken jump or call. Both loop over `FORMS`; no count of forms is pinned.
*   **Tests to modify**: `None`

### T3 — `WebMachine.inspect_cpu` and its tests on the real system

*   **Goal**: the read-only CPU snapshot of §2.4.3, proven on the built ROM and discs.
*   **Depends on**: T1, T2
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_web.py`, `src/bc64/tests/test_web.py` (helpers for a small machine), `src/tests/test_e2e_web.py` (boots the
    real system in slices)
*   **Definition of Done**: the content and the read-only rule of §2.4.3 hold; the result converts to JSON without a custom encoder.
*   **Tests expected**:
    *   unit, new module `src/bc64/tests/test_web_inspect.py` (AC-4): values after known instructions; both CPUs; flag bits against a written F; each machine
        state; the complete machine state (registers, prefetched byte, memory, key queue, output, status) is equal before and after;
    *   e2e, a new test class in `src/tests/test_e2e_web.py` (AC-2, AC-3): boot to `A>`, PC equals `readstr_loop` from `bcos.map` and the text is the
        keyboard `IN`; with a key queued one step moves to the next instruction; a run to an address taken from the map or from
        an earlier step stops there. No address is written as a number.
*   **Tests to modify**: `None`

### T4 — Worker: `snapshot`, `step`, `run_to`

*   **Goal**: the worker speaks the messages of §2.4.4 and follows the state table of §2.4.5.
*   **Depends on**: T3
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/worker.js` (protocol comment, `PY_GLUE`, the list of glue functions, `runLoop`, `pause`, `resume`, `reset`, `keys`,
    `syncDrives`, `checkChanged`, `runError`, `handlers`, `onmessage`), `scripts/tests/test_web_worker_glue.py`
*   **Definition of Done**:
    *   every row of the table in §2.4.5 is implemented, and the protocol comment at the top of the file describes the new messages and the new
        `state` field;
    *   the worker checks the address itself (an integer in `0x0000`–`0xffff`) and does not trust the page;
    *   a failing snapshot never stops or changes the machine;
    *   the cancel works while slices run;
    *   the state posted after a *Step* or an address stop has the current drives and changed discs;
    *   with no address armed, the slice loop calls the same glue function with the same arguments as today;
    *   an idle worker still runs no timer and no loop.
*   **Tests expected**: release suite, new test classes in `scripts/tests/test_web_worker_glue.py`: the snapshot glue returns JSON with the same content as
    `inspect_cpu`; an unknown view; the slice glue with an address reports the stop and keeps the output for `take_out`. The JavaScript state
    rules are covered by smoke steps 1–6 and 8–10 of §5, run in T6 (D-7).
*   **Tests to modify**: `None`

### T5 — The CPU window in the page

*   **Goal**: the window of §2.4.6 and the shared part in `app.js` that later tool windows reuse.
*   **Depends on**: T4
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/index.html`, `src/web/app.js` (`handlers`, `onState`, `updateButtons`, `fitRows`), new `src/web/cpu.js`,
    `src/web/style.css`, `scripts/make_web.py` (reference)
*   **Definition of Done**:
    *   every rule of §2.4.6 holds, and closed windows send no message;
    *   `cpu.js` is known to git (`git add -N` is enough before a commit), otherwise `make_web.py` leaves it out of the site;
    *   the terminal still fits its rows and 80 columns with the new button, at 432 px, 960 px and a wide window;
    *   text meets WCAG AA contrast on the paper background, dimmed state included; no new external URL;
    *   the help panel has a short entry about the window.
*   **Tests expected**: the present site tests cover the new script tag (`scripts/tests/test_web_site.py`); no new test, and none pinned to UI text.
*   **Tests to modify**: `None`

### T6 — Chrome smoke, speed measurement, docs

*   **Goal**: evidence for AC-1 to AC-3 in Chrome, and docs that match the code.
*   **Depends on**: T5
*   **Complexity**: `Medium`
*   **Pointers**: `docs/01-emulator.md` (module table, "Web machine", test table, "How to build and run the web console", "Performance", the "Tracing and debugging ideas"
    paragraph), `docs/08-web-console.md` (§3.3, §4.7), `docs/specs/memory/design-decisions.md` (E21 after E20), `src/bc64/CLAUDE.md`,
    `docs/analysis/02-emulator.md` §5, `docs/analysis/07-tools-and-games.md`, `docs/analysis/08-roadmap.md`, `docs/analysis/README.md` (M15)
*   **Definition of Done**:
    *   the smoke of §5 passed; its script stays in the scratchpad and is not committed;
    *   the measurement of §5 is done **and its ratio meets the limit of D-9**; its table (each run, medians, ratio, spread, the limit used) is
        ready for the PR text; `docs/01-emulator.md` gets one line
        with the result;
    *   `docs/01-emulator.md` describes the stop address, the new status, `inspect_cpu`, the decoder and the window; §4.7 of the design page says what
        was built and which shared part (the snapshot message) a later tool window can reuse; E21 is written;
    *   `docs/analysis/` changes only where the text names #270–#273 or says that no debugger or disassembler is built, **and** would
        otherwise be false. There it gets a short note of the #271 exception, in the words of D-0. The dated owner decisions stay as they
        are, and nothing new is said about #178, #270, #272, #273, `brk`, the emulator monitor or `bdb`;
    *   the D-0 entry for the PR's deviations / decisions for the owner is ready, beside the AC-1 reading (D-9);
    *   no other GitHub issue is edited.
*   **Tests expected**: none (docs and manual evidence). No test may read the docs.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build** (needed for the e2e tests and the site): from the repo root, in a subshell so that the second command runs there too:
    `(cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && ./makesrcdisc)`, then `python3 scripts/make_web.py`.
*   **Impacted test scope**:
    *   (a) *areas*: `e2e_areas.py modules --paths <pointers>` selects **every** e2e module, because any path in `src/bc64/` outside its tests maps to all areas.
        This is so for `bc64_web.py` alone, so avoiding the CPU file would not make it smaller. The `quick` tier keeps the run short.
    *   (b) *each task's own modules*: T1 `test_cpu_run_to`, `test_web_run_to`, plus the present `test_cpu_run_loops` and `test_web`; T2 `test_disasm`,
        `bc81asmc_disasm_tests`; T3 `test_web_inspect`, and `python3 run_tests.py --group e2e --module test_e2e_web --no-build < /dev/null` on
        the orchestrator's build; T4 `test_web_worker_glue`; T5 `test_web_site`,
        `test_make_web`; T6 none.
    *   (c) *delivery*: `scripts/verify.sh --repo . --step-timeout 50` once (unit, then `--changed origin/master --tier quick`; the default 25 minutes per
        step is too short when every module is selected), and `test_e2e_web` whole. Again only after rework. No full
        suite.
*   **Chrome smoke** (Playwright Chromium on the locally served site, uncommitted; Playwright is in the global npm folder, and jsDelivr is reachable):
    1.  wait for `A>`, press *Pause*, open the window: PC equals `readstr_loop` of the served `manifest.json`, the text is `in a, #0x0`;
    2.  *Step* with no key: PC does not move, the notice appears; type a key, *Step*: PC moves to the next instruction and one more *Step* moves on;
    3.  *Run to* an address inside the read loop from a waiting machine, type a key: the machine pauses with PC there; *Resume* works, and `ls` still
        lists the disc;
    4.  an armed address survives a wait, and is cleared by *Pause*, *Reset*, *Cancel* and closing the window;
    5.  a bad address sends nothing; the actions are disabled while running and after a halt; *Reset* from a paused, stepped machine boots;
    6.  with the window closed, a recorder on the page's worker messages sees no `snapshot`, `step` or `run_to` during a boot and an `ls`;
    7.  no horizontal overflow at 432 px; the window is below the terminal at 960 px and beside it above that;
    8.  *cancel while running*: arm an address that is never reached, start a long command, close the window: the command goes on to its normal end and the
        state shows nothing armed; the same with *Cancel*;
    9.  *failing snapshot while running*: with a snapshot made to raise, open the window during a run: a notice appears, no error panel, and the command goes on to
        its normal end;
    10. *emulator exception during Step*: with one instruction made to print and then raise, *Step* delivers the printed bytes first and then the run error, and
        *Reset* recovers. Also, a *Step* or an address stop over a disc write or eject updates the drive panel.

    The faults of steps 9 and 10 are put in by the smoke itself, by changing the served worker text or Python in the browser's request handler. Nothing for them is
    added to `src/`.
*   **Speed (AC-1, D-9)**: build one site from `df5847e` and one from the branch, on the same ROM and discs. In a fresh page per run, wait for `A>`, send ten `ls`
    commands as one paste, and take the time until the machine waits at the prompt again with no keys left. The guest work is the same in both: count its
    instructions once on CPython with the same ROM, discs and keys. Then instr/s = that count ÷ elapsed seconds for each run, and the ratio is
    the branch's median instr/s ÷ the base's (higher is better). Alternate the two sites for 6 pairs after one warm-up each, with nothing else running, and note the host
    load.
*   **Observable behaviour**: AC-2 and AC-3 are shown by the e2e tests of T3 on CPython and by smoke steps 1–3 in Chrome.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal; local facts in §1.3 name their file |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Unattended run: D-9 to D-12 are conservative readings with a reason, and none blocks |
| No unresolved Open Questions (for `FINAL`) | Yes | OQ-1 closed by D-0 |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T3 to T6 build on each other; T1 and T2 can run in parallel |
| Required infra reflected (feature toggle, bicep) | N/A | The issue has no toggle key, and the repo has no such infrastructure |

**Self-review note**: Plan review (codex): 9 accepted, 0 rejected. The scope conflict with the owner's cut of 2026-12-15 is settled by D-0 for this issue only; the docs and the PR must not present it as a
general reversal. Extra care is needed for the worker's state
rules (§2.4.5), which only the Chrome smoke covers, and for the handler-failure path, where a failing snapshot during a run would today stop the
machine. The figures in §1.3 for one call per instruction come from a short probe on this branch, not from a full measurement.

---

## 7. Amendment Log

| Amendment | Kind | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- |
| — | — | — | — | — |
