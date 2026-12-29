# Emulator Performance Pass Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: the Python emulator runs about 0.3–0.5 M guest instructions/s natively and about half of that in Chrome. A
    `texted.b` compile (84.3 M guest instructions on this master) takes minutes. #200 removed the worst waste (trace formatting with tracing
    off, the flag rebuild). What is left is structure: registers and flags are objects, every fetched byte is several
    method calls, decoding starts from the high nibble only.
*   **Goal**: roadmap step 1.6. The six changes the issue names, applied one at a time, each measured, with byte-identical
    behaviour. 5–10× natively is a **stretch goal**, not a gate. Chrome is measured separately.
*   **In scope**: the six rows of the issue in `src/bc64/`; a byte-identity tool; native and Chrome measurements before and after;
    `docs/01-emulator.md` and the decisions that describe the old design.
*   **Out of scope**: a JIT, Cython, another language, a dependency (G10); any change of guest-visible behaviour, including the
    odd cases of §2.4.1; guest programs, ROM, discs, ISA table; the page in `src/web/`; an emulated clock rate (speed control is
    a separate proposal in `docs/analysis/02-emulator.md`).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc64/bc8183_cpu.py` (rows 1–5), `src/bc64/bc64_machine.py` (row 5), `src/bc64/bc64_io.py` (row 6),
    `scripts/measurements/` (tools), docs.
*   **New patterns**: CPU state in one list of plain ints, with `Register` / `FlagsRegister` as thin views of it; a 256-entry table
    of handlers specialised on the first byte; separate fast and traced run loops.
*   **Infrastructure changes**: None. No new dependency, no CI change.
*   **End-state observable behaviour**: the same output, goldens, messages, traces, exit codes and instruction counts, in less
    wall time. The measured before and after figures are in `docs/01-emulator.md`.

### 1.2 Facts extracted from the AC

| AC | Fact | Task |
| :--- | :--- | :--- |
| AC-1 | The emulator suite and e2e goldens are byte-identical after **each** change | T3–T8 (gate in §5), D-2 |
| AC-1 | The fetch path is tested against PC wrap at `0xffff`, faults and the keyboard rewind | T6, T7 |
| AC-2 | Guest instructions, native wall time and Chrome wall time, before and after, for the `texted.b` compile, the `BDOS.SYS` link and a boot, in `docs/01-emulator.md` | T2, T9 |
| AC-3 | The public classes the tests use keep working | §2.4.2, every task has `Tests to modify: None` |
| Method | Profile first, one row at a time, instructions/s before and after each row | §1.3, T3–T8 |

### 1.3 Profile (measured for this plan, 2026-12-28)

`cProfile` of the two workloads the issue names, on `bc64+`, on a built scratch copy of `580a1b2` (origin/master):

*   **compile**: the first 1 M instructions of a boot plus `bcc b:texted`. An unprofiled run of 3 M instructions gave 0.29 M instructions/s;
*   **e2e session**: the whole key script of `test_e2e_web`'s calc session (boot, `ls`, `b:`, TextEd, `calc`, `exit`; `os.bdd` and `utils.bdd`), 281,763
    instructions to the halt. Unprofiled: 0.26 M instructions/s.

Shares are cumulative time of the group in the profiled run unless "own time" is said, so they overlap and are only a guide.

| Cost | Compile | e2e session | Row that removes it |
| :--- | ---: | ---: | :--- |
| `inc_pc` (2 fetches per instruction, each with `Register.inc`, `set`, `get` and a bus call) | 27 % | 26 % | 1, 4 |
| `Register.get` / `set`, own time only (about 8 calls per instruction) | 9 % + call overhead | 9 % + call overhead | 1 |
| own time of `run_next_opcode` and of the machine loop | 10 % | 10 % | 5, 3 |
| `get_addr` | 8 % | 7 % | 1, 4 |
| `stack_fault` (a generator over the stack addresses) | 6 % | 6 % | 4 (D-9) |
| `set_flag` with its rebuild of `F` | 6 % + the flag helpers above it | 6 % + the flag helpers above it | 2 |
| `hi` / `lo` nibble helpers | about 3 % | about 3 % | 3 |
| `IN` and `OUT`, share of the **instructions** | about 0.1 % | 1.0 % | 6 |

Both workloads have the same hot spots and nearly the same instruction mix, so the order of the rows (D-3) holds for both. The e2e session does ten times
more port traffic, which is still 1 % of its instructions.

Instruction mix of the compile over 3 M instructions: `mov r, imm` 20 %, ALU 15 %, `cal`/`clr` 10 %, `ret` 10 %, `psh` 9 %, `pop` 9 %, frame and `jrx`
9 %, `mov r, #pair` 6 %, `mov r, r2` 5 %, `jmr` 4 %. Ten first-byte (or first two-byte) codes are 51 % of all instructions, 40 are
95 %. So first-byte specialisation pays where it is applied to `mov`, `psh`, `pop`, `cal`, `ret`, `jmr` and the ALU; row 6 is not expected to
show on these workloads.

A throw-away micro-prototype (three specialised handlers over a list of ints and the memory `bytearray`) ran at 1.8–2.9 M
instructions/s. Handlers as closures and as bound methods did not differ beyond the noise of this host (about ±30 % between
repeats). It shows the design can pay; it is **not** a forecast.

### 1.4 State of the six rows today

| Row | Already done | Remains |
| :--- | :--- | :--- |
| 1. registers as ints | nothing | all of it: 9 (bc8183) or 13 (bc8186) `Register` objects in a dict |
| 2. `F` as one int | #200: `F` is computed from the bits, `set_flag` changes one bit | eight one-bit `Register` objects behind `FlagsRegister`; one method call and one rebuild per flag |
| 3. first-byte decode | a table built from `bc818x_isa.OPCODE_NAMES`, but by the high nibble (16 entries) | the 256-entry table; the low-nibble decoding inside handlers |
| 4. inlined fetch | nothing | all handlers go through `inc_pc` / `nextbyte` |
| 5. tracing out of the loop | #200: the context is formatted only when `debug` is on | the per-instruction `debug` test and the method call around every instruction; `run` and `Bc64.run` have their own loops |
| 6. device list | `IOBus` looks up bound methods in two dicts | the 16-entry lists |

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| Emulator (`src/bc64/`), measurement scripts, docs | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  ISA[bc818x_isa.py<br/>opcodes, forms] --> DEC[decode table<br/>256 handlers]
  subgraph CPU[bc8183_cpu.py]
    DEC --> ST[state: one list of ints<br/>registers, F, flag bits]
    VIEW[Register / FlagsRegister<br/>thin views] --> ST
    FAST[fast loop] --> DEC
    TRACE[traced / stepping loop<br/>run_next_opcode] --> DEC
  end
  MACH[bc64_machine.Bc64.run] --> FAST
  MACH --> TRACE
  WEB[bc64_web.WebMachine.step] --> MACH
  DEC --> MEM[MemBus bytearray]
  DEC --> IO[IOBus<br/>16-entry port lists]
  TESTS[tests, measurement scripts] --> VIEW
  TESTS --> TRACE
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant M as Bc64.run / WebMachine.step
  participant L as CPU run loop
  participant H as handler (first byte)
  participant S as state + memory
  M->>L: run, optional instruction limit
  loop until KIL or the limit
    L->>H: call the handler of the prefetched byte
    H->>S: read operands, do the work, store PC and prefetch the next byte
  end
  L-->>M: halted or limit reached, instructions counted
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc8183_cpu.py` | registers, flags, decode, handlers, run loops, stop paths | Change (T3–T7) |
| `src/bc64/bc64_machine.py` | `Bc64.run`: limit, instruction count | Change (T7) |
| `src/bc64/bc64_io.py` | `IOBus`; `TapeRecorder` uses a stand-alone `FlagsRegister` | Change (`IOBus`, T8); reference (tape) |
| `src/bc64/bc64_web.py` | keyboard rewind and `at_prompt` through the public registers | Reference; expected unchanged |
| `src/bc64/bc64_mem.py` | `MemBus.mem` bytearray, `MemoryAccessError` | Reference; expected unchanged |
| `src/bc818x_isa.py` | the only source of encodings (G14) | Reference; unchanged |
| `scripts/measurements/baseline.py` | the three workloads with their own completion checks | Change (T2: options) |
| `scripts/measurements/cpu_digest.py` | byte-identity check of two trees | New (T1) |
| `scripts/measurements/web_baseline.mjs` | the same workloads in Chrome under Pyodide | New (T2) |
| `scripts/measurements/pre_lookup.py`, `src/tests/e2e_count_launcher.py`, `src/tests/test_e2e_web.py` | replace `run_next_opcode` on the class or the instance | Reference: must keep working unmodified |
| `docs/01-emulator.md`, `docs/specs/memory/design-decisions.md` (E3, E6), `src/bc64/CLAUDE.md`, `README.md`, `docs/analysis/02-emulator.md`, `docs/analysis/README.md`, `docs/analysis/08-roadmap.md` | figures and the description of the old design | Change (T2–T9) |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 Behaviour that must not change

"Byte-identical" covers the odd cases below. All were read from the code or run on it for this plan. A faster design breaks each of
them easily, and the goldens would not show most of them. The digest tool (T1) checks them against a scratch copy of origin/master.

1.  **`F` has two values.** The four condition flags are read from the flag bits. A guest write to register `F` (`mov f, …`, `pop f`)
    changes only the value of `F`, not the bits, so it does not affect a jump. The next flag update replaces `F` with the bits
    (`test_cpu_fast_path` pins this). Bits 4–7 can be set only by a direct `set_flag` and survive ALU flag updates.
2.  **Prefetch.** The byte after an instruction is fetched when the PC moves onto it. `mov #pair, r` moves the PC **before** it
    writes, so a store onto the first byte of the next instruction still executes the **old** byte. `psh`, `cal`, the frame and block
    forms and `out` (floppy DMA) fetch **after** their writes and see the new byte. `cpu.nextbyte` holds the prefetched byte at
    every instruction boundary. Changing `cpu.pc` alone does not refetch; `inc_pc(0)` does, and every run or web slice starts with it. So
    a slice that ends right after such a `mov #pair, r` makes the next slice execute the **new** byte, while an unsliced run executes the old
    one. This stays: the reference is master **with the same slice boundaries**.
3.  **PC as an operand.** Register 15 is a legal data register. The instruction sees the PC of that moment (for example `mov a, pc` at 0 loads
    1), a write to it is followed by the normal advance (`mov pc, 0x10` continues at `0x11`), it is 16 bits wide, and an 8-bit
    target keeps the low byte. `psh pc` and `mov #pair, pc` above `0xff` are value faults, with the partial effects of E20.
4.  **PC wraps** at `0xffff` between and inside instructions.
5.  **Missing registers and missing pairs are two cases.** A plain list would read both silently.
    *   **Register** numbers 0, 10 and 14 (and 2, 3, 6, 7 on a bc8183) are holes. Using one raises `KeyError(number)`: a foreign register becomes the clean
        stop of #215 (message, PC on the instruction, nothing else changed), any other number prints `exception at …` and the CPU stack, and propagates.
        An unknown 8-bit ALU code in `58 ro` (`KeyError(8)` and others) propagates in the same way.
    *   **Pair** numbers 0, 10, 14 and 15 name no pair on either CPU. `get_addr` returns `None` for them and raises nothing. What follows depends on the instruction:
        `mov r, #pair` and `mov #pair, r` **halt the CPU** like `KIL`, with the PC after the instruction and nothing on stderr (`test_cpu_control` pins it); a `jmp` that is not taken goes on, and so does a 16-bit `div`
        or `mod` by zero, which only sets `O`; a taken `jmp`, `cal`, `clr`, `jrx` (taken or not) and the other 16-bit ALU operations end in a `TypeError` with the `exception at …` report. `cal` and `clr` have
        pushed their call frame by then. A **foreign** pair (2, 3, 6, 7 on a bc8183) is the clean stop of #215 instead.
    *   For such a `TypeError`, the type, the report, the PC and the state must stay. Its message text is only Python's wording for the failed expression and may change.
    *   The frame and block instructions have their own operand checks and their own clean stop.
6.  **A foreign pair in a not-taken `jmp`** (index number 2 or 3) is no stop on a bc8183: the miss path finishes the jump and the machine
    **continues**. So the fast loop must resume after the miss path, and count that instruction.
7.  **Unmapped ports.** `KeyError(port)` from `IOBus` propagates. It must not be taken for a missing register, although the numbers overlap
    (port 6 on a bc8183): today it is told apart by the module that raised it. Ports 16–255, and larger values when the PC is
    the port register, are also `KeyError`.
8.  **Devices see the PC one past the opcode.** The rewind in `bc64_web` and its port check need it. The destination register is
    resolved before the port is read. `NeedInput` and `EndOfInput` are `BaseException` and pass through every CPU handler.
9.  **Faults.** Messages (`MEM at`, `EXT at`, `RET at`, …), their streams, the PC and the state left behind stay as today, also on the small
    buses (`0x100`, `0x400`) of the unit tests, where a **fetch** can fault. The error type is `MemoryAccessError`; negative
    addresses must not wrap around the bytearray.
10. **Counts.** In a limited run `instructions_executed` counts every step that returns: completed instructions, `KIL`, the resumed `jmp` of point 6 **and every
    clean stop**, including a bus fault and a foreign register or pair, which `run_next_opcode` handles itself. Only an instruction whose exception
    leaves the step is not counted (`NeedInput`, `EndOfInput`, an unmapped port, a missing register). It is `None` for an unlimited run.
11. **Trace.** The same lines in the same order, one flush per instruction, the start context and the final `KILL` line.
    `cpu.debug` may be switched on after construction.
12. **Both CPUs.** bc8183 and bc8186, including the frame (#215) and block (#302) instructions. A block instruction moves one byte per
    execution and stays at its PC until the count is 0.

#### 2.4.2 The interface that tests and tools use

Found by a sweep of all files under `src/` and `scripts/` that build or touch a CPU, bus or machine. All of it stays:

*   **Registers**: `cpu.pc`, `cpu.a`, … as stable objects with `get`, `set`, `inc`, `val`, `max_value`; `cpu.regs` as a mapping
    number → the **same** object (`is` comparisons), with absent numbers absent; stand-alone `Register(max)` and
    `FlagsRegister(max)` (the tape recorder and unit tests build them without a CPU).
*   **Flags**: `cpu.f.get_flag`, `set_flag`, `get`, `set`, and `cpu.f.flags` as a mapping flag → object with `get()`.
*   **Decode**: `cpu.instructions` as a 16-entry mapping nibble → handler, equal to `cpu.op_<NAME>` and with that `__name__`, unless
    the feature guard wrapped it. **An entry assigned after construction must take effect** (`test_cpu_membus_stop` does this).
    `cpu.alu` and `cpu.alu16` keep their keys, `alu16` its `alu_<name>16` names.
*   **Stepping**: `cpu.nextbyte`, `cpu.kill`, `cpu.inc_pc(n)` with `n` negative, zero or positive, `cpu.get_addr`, `cpu.SI` and the other class constants,
    `cpu.run_next_opcode()`, `cpu.run()`.
*   **Replacement**: `run_next_opcode` replaced on an instance (`test_e2e_web`, `e2e_count_launcher`) or on the class (`pre_lookup.py`) is
    called for **every** instruction of `Bc64.run` and `Bc8183.run`. `print_context`, `filelog`, `flush_debug` are patched too.
*   **Late or partial wiring**: `iobus` may be `None`, or assigned after construction. The bus may be any object with `size`,
    `read_byte` and `write_byte` (`test_cpu_isa` has one with no `mem`).
*   **Source guard**: `test_isa_single_source` forbids integer literals as class or module constants and as dict keys in
    `bc8183_cpu.py` and `bc64_machine.py`. Derive extra state indexes from ISA names, or set them inside functions.

#### 2.4.3 State (rows 1 and 2)

*   One Python list holds the register values as plain ints, indexed by register number. The flag bits, as **one int**, are a second
    value next to `F` (point 1 above): conditions test the bits, a flag update computes the new bits with bit operations and stores
    them in both places.
*   `Register` is a view: it reads and writes one position of a list. A stand-alone `Register` owns its own small list, so there is
    one class for both uses. `FlagsRegister` is the same kind of view over `F` and the bits, and the objects in `flags` are one-bit views.
*   CPU code works on the ints. Only tests, tools, `bc64_web` and the tape recorder use the views.

#### 2.4.4 Decode and handlers (rows 3 and 4)

*   Two tables. The **base table** has 256 handlers, built once per CPU from `OPCODE_NAMES` and the ISA's mode bits, each specialised on what
    the first byte already says (register number, condition, short or long mode, ALU operation, `EXT` sub-opcode). The **active table**
    is what the loops use; it starts equal to the base table.
*   `cpu.instructions` stays the nibble-level view: assigning an entry replaces the 16 active entries of that nibble. The feature guard
    keeps working through it. `op_<NAME>` runs the base handler of the current byte, **never** the active one: a guard wraps `op_CLC`, so going
    through the active table would recurse for ever.
*   Invalid first bytes (`mov` to register 0, `psh` of a foreign register, unknown `EXT`) get a handler that ends as in
    §2.4.1. Building the table must not raise for them. **All of `F0`–`FF` are valid `KIL` encodings**: each halts with the PC on itself. `FF` is
    the byte the machine keeps at `0xffff`.
*   After row 4 a handler reads its operand bytes directly from memory at PC + n, moves the PC once, and prefetches the next byte.
    On the 64 KB `MemBus` it indexes the bytearray. For any other bus the same handlers use an adapter that goes through
    `read_byte` / `write_byte`, so there is one set of handlers and small buses keep exact faults.
*   The order inside a handler follows §2.4.1: operand PC visible where point 3 needs it, prefetch before the store only for
    `mov #pair, r`, the PC at one past the opcode during a device call.
*   Two kinds of stop differ in what they leave behind, and the order of checks, fetches and writes stays as today for both:
    *   **stops that preserve state**: stack bounds, `RET` without a frame, unknown codes, rejected frame and block operands, foreign registers and pairs. They
        change nothing but the PC where §2.4.1 says so, so their check comes before any write (`pop` of a foreign register puts `SS:SI` back);
    *   **memory faults**, which are found inside the access and keep the earlier effects of the instruction (E20). `psh` writes its tag before the
        value that may fault; `cal` fetches the byte after itself before it writes the call frame, so on a small bus that fetch faults with the stack untouched; a
        `mov` into a register keeps the new value when the following fetch faults.
*   The miss paths (foreign register, bus fault, unknown code, stack stop) stay separate methods. No check for them is added to the
    path of a valid instruction beyond what finding the miss needs.

#### 2.4.5 Run loops (row 5)

*   The CPU owns the loops, `Bc64.run` and `Bc8183.run` use them. Which loop runs is decided once, at the start of a run or slice:
    *   **stepping loop** (`run_traced`): when `debug` is on, or when `run_next_opcode` is not the original method. It calls
        `run_next_opcode` once per instruction, which keeps the trace and every replacement working;
    *   **fast loop**: otherwise. It takes handlers from the active table directly, without a `debug` test.
*   Both share the handlers and the miss path, and both follow points 6, 8, 10 and 11 of §2.4.1.

#### 2.4.6 Ports (row 6)

`IOBus` keeps two 16-entry lists, for reading and writing. `add_device` fills the entry of the device's port and may replace
a device. An empty entry and any port outside 0–15 give `KeyError(port)` as today, raised in `bc64_io`.

---

## 3. Key Decisions & Assumptions

*   **D-1 (flagged deviation) — one PR for the story.** The issue says "one change per PR". The pipeline delivers one PR per story, and the
    owner's rule is that grind rules win over a clashing AC (#299). The intent is kept: each row is its own task, done in sequence,
    checked and measured alone. The PR description names the deviation and shows the per-row table.
*   **D-2 (flagged deviation) — goldens after each change.** The owner's rule is no full suite locally. After each row: the emulator
    suite, the digest comparison of T1, and three e2e modules whose goldens or byte comparisons cover boot, shell and web
    machine (about 10 s together, after about 70 s for the suite). The quick tier runs once for the story, CI covers the PR. The PR says so.
*   **D-3 — order.** Registers, flags, decode, fetch, loops, devices: the issue's order. The profile agrees: the biggest costs (fetch, register
    objects) need rows 1 and 3 before row 4 can remove them.
*   **D-4 — every row is built as named**, also row 6, which the profile says cannot show on these workloads. "No measurable gain" is
    recorded as such. A row counts as **slower** when its median native speed on the link workload is below 0.97 × the state before it, over at least
    five interleaved pairs. The task then first looks for a cheaper form of the same design. If it stays slower:
    *   **rows 1–4 are kept.** They are steps of one structure, each needs the one before it, and a step may cost something that the next one earns back. The task is
        `Done` with its figures in the row table;
    *   **row 5 or row 6 is not kept.** Nothing after them needs their code (T8 and T9 only wait for them). The task is `Done` with the figures in the row table, the
        row marked "measured, not kept", and its new tests kept where they describe behaviour that holds either way;
    *   the PR names every slower row with its numbers. After T6 rows 1–4 are also measured together against the reference tree. If that total is slower than
        the reference, the task returns `Blocked (SPEC)`, because the design has then failed as a whole.
*   **D-5 — `F` stays two values** (bits and register value). One shared int would make `mov f, …` change jumps. That contradicts AC-1 and a pinned test.
*   **D-6 — the prefetch rule stays**, although reading the opcode at dispatch would be simpler: it would change what a program does
    that overwrites its next instruction.
*   **D-7 — everything stays in `bc8183_cpu.py`**, in plain Python. Handlers are made by small factory functions, one per instruction family,
    with the repeated parts named and explained. No generated source, no `exec`: the emulator must stay one readable source (G10).
*   **D-8 — `run_next_opcode` stays the public step** and is honoured when replaced (§2.4.5). No test or tool has to change.
*   **D-9 — the stack bounds check moves inline with row 4.** The rule is the same; `stack_fault` is called only when a bound is
    broken, to report it.
*   **D-10 — before and after use the same guest binaries.** Both sides run in scratch copies of one built origin/master tree. "After" gets only
    the emulator files (`src/bc64/*.py`, `src/bc64.py`) of the branch. No guest program changes, so guest instruction counts must be
    **equal**; a difference is a defect, not a result.
*   **D-11 — Chrome runs the same script.** `baseline.py` itself runs under Pyodide in a module worker, in the Chromium that Playwright provides. So the
    workloads and completion checks are the native ones. Tried for this plan: Chromium 153 loads Pyodide 314.0.8 (the version of `src/web/worker.js`)
    from jsDelivr in this sandbox, and all three workloads finish with their completion checks, in under 12 minutes on the
    reference tree. Those seconds were taken beside other work and are not results. It measures the emulator in
    Chrome, not the page's drawing or input latency; the page's 30 ms slices cost under 0.1 % (spike #263).
*   **D-12 — nothing is estimated.** If Chrome, or one workload in it, cannot be measured, the table says `not measured` with the reason, and the PR lists that part
    of AC-2 as open. No figure is derived from the native ratio or from the spike.
*   **D-13 — no test on wall time**, no test that parses the docs, no test that pins the size of a growing set.
*   **D-14 — decisions E3 and E6 are updated.** E3 describes nibble dispatch and `inc_pc` per byte; E6 says speed is not a goal. After this story
    the emulator is fast where that keeps the source readable. The "feel" of a slow machine becomes the later speed setting.
*   **D-15 — size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %, no guest program changes).
*   **Assumption**: "a boot" is the boot workload of `baseline.py` (to `A>`, no keys). It is the one #299, #301 and #302 recorded.
*   **Assumption**: the reference for "before" is origin/master at `580a1b2`, the merge base of the branch. If master moves, the reference stays this
    commit unless the branch is rebased.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Decode table | 256 entries, from `bc818x_isa.py` names | issue row 3, G14 | `bc8183_cpu.py` |
| Port lists | 16 entries each | issue row 6 | `bc64_io.py` |
| A row counts as slower | below 0.97 × on the link workload, median of ≥ 5 interleaved pairs; what follows is in D-4 | above the noise of a median here | T3–T8 |
| Per-row measurement | boot and `BDOS.SYS` link, native, ≥ 3 interleaved pairs; one Chrome link before and after | short enough for each row (about 28 s per link run at today's speed) | row table in `docs/01-emulator.md` |
| Story measurement | boot and link ≥ 3 pairs, `texted.b` compile ≥ 2 pairs, natively and in Chrome; medians | AC-2 | `docs/01-emulator.md` |
| Measuring conditions | one run at a time, no tests or builds beside it, load average recorded | the host is noisy | T2–T9 |
| Pyodide version | read from `src/web/worker.js` | one pin | `web_baseline.mjs` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Byte-identity tool for two emulator trees | — | `Medium` |
| `T2` | Native and Chrome measurement tools | — | `Medium` |
| `T3` | Row 1: registers as plain ints with thin views | `T1`, `T2` | `High` |
| `T4` | Row 2: flags as one int | `T3` | `Medium` |
| `T5` | Row 3: 256-entry decode table | `T4` | `High` |
| `T6` | Row 4: fetch inlined into the handlers | `T5` | `High` |
| `T7` | Row 5: fast loop and `run_traced` | `T6` | `Medium` |
| `T8` | Row 6: device dispatch by 16-entry lists | `T7` | `Low` |
| `T9` | Before/after measurements and docs | `T8` | `Medium` |

T3 to T8 run strictly one after another: T3–T7 edit the same file, and each row is measured against the state before it.

**Row routine**, part of the Definition of Done of T3–T8:

1.  Before editing, copy the current `src/bc64/*.py` and `src/bc64.py` over a copy of the built reference tree: the "before" tree. Keep the
    trees in the session scratch directory, never in the repo. Do not use `git stash`.
2.  After the change, `cpu_digest.py` gives the same report for the reference tree (origin/master) and the changed emulator.
3.  The emulator suite passes (the command in §5: `src/bc64/tests/` **and** the non-e2e modules of `src/tests/`), and `test_bc64_smoke`, `test_e2e_bcos` and `test_e2e_web` pass with no golden changed.
4.  Measure "before" and "after" as in §3.1 and add one line to the per-row table in `docs/01-emulator.md`: median instructions/s before and after, the ratio,
    Chrome link seconds before and after, load average. D-4 decides what happens with a slower row.

### T1 — Byte-identity tool for two emulator trees

*   **Goal**: a script that runs one tree's emulator over deterministic workloads and prints a text report, so that a plain `diff` of
    the reports of two trees proves or refutes equal behaviour.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/cpu_digest.py` (new), `scripts/tests/test_cpu_digest.py` (new); reference: `scripts/measurements/pre_lookup.py`
    (`--root`, reuse of `baseline.Measure`), `src/bc818x_isa.py` (`FORMS` layouts), §2.4.1.
*   **Definition of Done**:
    *   `--root PATH` selects the tree whose emulator is imported. It uses only the interface of §2.4.2, so it runs on origin/master and on every
        later state of the branch. The report holds no path, date or timing.
    *   **Random programs** from a fixed seed (the seed and the number of programs are options): instruction streams built from the ISA forms plus raw random bytes, on both CPUs, on a
        64 KB bus and a small bus, starting also near `0xffff`, with random registers and flags. They include register 15 and the missing register and pair numbers as
        operands, writes to `F` followed by jumps, stores onto the next instruction, block instructions, mapped and unmapped ports, a device that raises `NeedInput`.
    *   Each program runs stepped through `run_next_opcode`, with every step in the digest (registers, `F`, flag bits, `nextbyte`, `kill`; memory at the end), and again
        through a limited run in uneven slices, with the final state and the instruction count. The slice sizes come from the seed, so two trees get the same boundaries (§2.4.1 point 2). Port traffic, stdout, stderr and the type and arguments of
        an exception are part of the digest (for a `TypeError` the type only, §2.4.1 point 5). Some programs run with the trace on and digest its lines.
    *   **Real sessions**, when the tree is built: a boot with `ls`, TextEd, `calc` and `exit`, and the first 2 M instructions of `bcc b:texted`. The digest holds printer bytes, instruction
        count, final registers and memory, and the disc images.
    *   One report line per program or session. An option prints the per-step state of one program, to find the first difference.
    *   The default run takes at most about two minutes on origin/master. Two runs on the same tree give the same report. A deliberately changed copy of the
        emulator (for example without the prefetch rule, or with `mov f` changing the flag bits) gives a different report; the task reports this check.
*   **Tests expected**: unit, in the new module, no build needed: the same seed gives the same report; a stub CPU difference in one step changes the line; the
    generator reaches every form of both CPUs; a missing tree or an unbuilt tree with sessions requested fails with a clear message.
*   **Own test modules**: `scripts/tests/test_cpu_digest.py`
*   **Tests to modify**: `None`

### T2 — Native and Chrome measurement tools

*   **Goal**: the three workloads can be measured for any tree, singly and repeatedly, natively and in Chrome, with one command each.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/baseline.py`, `scripts/measurements/web_baseline.mjs` (new), `scripts/tests/test_baseline_options.py` (new),
    `docs/01-emulator.md` (Performance); reference: `scripts/tests/test_baseline.py`, `src/web/worker.js` (Pyodide pin, module worker), the unmerged spike in
    `docs/08-web-console.md` (its runner idea).
*   **Definition of Done**:
    *   `baseline.py` gains options for the tree to measure (`--root`), the workloads to run (boot, compile, link; default all three) and the number of repeats. With repeats it prints every
        value and the median, and it adds instructions/s and the load average. Without the new options the output keeps its present form, so the documented command still holds. The completion checks are unchanged.
    *   Seconds stay those of the whole session, and guest instructions stay net of the boot session, as documented since #299. Instructions/s divides the instructions the session **executed** by its seconds; the doc
        says this, because the net count over whole-session seconds would be wrong.
    *   `web_baseline.mjs` packs a built tree and runs `baseline.py` on it in a module worker under Pyodide, in Playwright's Chromium, with the same options. It prints the Chromium and Pyodide versions and the script's own
        output, and exits non-zero on any failure or timeout. It needs no committed `node_modules`: Playwright comes from the global npm folder or from `NODE_PATH`. It leaves no server or browser behind.
    *   `docs/01-emulator.md` gets a section for this story: how to make the reference tree (`git archive origin/master` into a scratch directory, then the four build scripts), how to run both tools, and an empty per-row
        table with its column heads.
    *   Both tools are run on the reference tree: natively boot and link, in Chrome boot and link. The guest counts equal those measured for this plan (boot 24,349; link 8,106,787). The task reports the figures. If Chrome fails here, the task
        reports the exact error, the tool stays, and D-12 applies.
*   **Tests expected**: unit, in the new module: option defaults equal today's behaviour, workload selection, repeat count and median, unknown workload is a usage error, output with and without repeats. No test starts a browser or needs the network.
*   **Own test modules**: `scripts/tests/test_baseline_options.py`, `scripts/tests/test_baseline.py`, `scripts/tests/test_pre_lookup.py`
*   **Tests to modify**: `None`

### T3 — Row 1: registers as plain ints with thin views

*   **Goal**: the CPU works on ints in one list. `Register` objects remain as views for tests, tools and the web machine.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `High`
*   **Pointers**: `src/bc64/bc8183_cpu.py`, `src/bc64/tests/test_cpu_register_cells.py` (new), `docs/01-emulator.md` (row table); reference: §2.4.1 points 3, 5 and 9, §2.4.2, §2.4.3.
*   **Definition of Done**:
    *   All register state of a CPU is in one list. The handlers, the ALU, the frame and block instructions, the stack code and the stop paths read and write ints there. They call no `Register` method on the path of a valid instruction, with one exception until T4: the flag operations (`set_flag`, `get_flag` and the one-bit objects behind them).
    *   The views behave as in §2.4.2, in both directions: a write through a view is seen by the CPU, and the reverse. The PC view is 16 bits wide.
    *   Missing and foreign registers and pairs behave as in §2.4.1 point 5, on both CPUs. The foreign-register stop still restores `SS:SI` for `pop`.
    *   Stand-alone `Register` and `FlagsRegister` still work; the flags keep their present inner design until T4.
    *   Row routine done.
*   **Tests expected**: unit, new module: view and CPU agreement for every register of both CPUs, wrap and width of the views, identity of `cpu.regs[n]` and the attribute, missing register numbers in every register position (first and second byte), missing pair numbers in every instruction that names a pair, each with its own ending from §2.4.1 point 5; the PC as source and as target.
*   **Own test modules**: `test_cpu_register_cells` and the emulator suite; e2e `test_bc64_smoke`, `test_e2e_bcos`, `test_e2e_web`
*   **Tests to modify**: `None`

### T4 — Row 2: flags as one int

*   **Goal**: the flag bits are one int, updated with bit operations in one step per instruction.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc8183_cpu.py`, `src/bc64/tests/test_cpu_flag_bits.py` (new), `docs/01-emulator.md` (row table); reference: `src/bc64/bc64_io.py` (`TapeRecorder`), `test_cpu_fast_path.py`, `test_registers.py`, D-5.
*   **Definition of Done**:
    *   No `Register` object per flag is needed to compute or test a flag. An instruction that sets several flags stores the result once. Conditions test the int.
    *   `F` and the bits follow §2.4.1 point 1, also for 16-bit operations with destination `af`, where `F` is both the low byte of the result and the flags.
    *   `FlagsRegister` alone (tape recorder) and as the CPU's `F` passes the existing semantics tests. `flags` still maps each of the eight flags to an object with `get()`.
    *   Row routine done.
*   **Tests expected**: unit, new module: for each instruction family, the flags it changes and those it keeps, starting from all sixteen combinations of the four flags and with bits 4–7 set; `F` as source and target of `mov`, `psh`, `pop` and the ALU; division by zero.
*   **Own test modules**: `test_cpu_flag_bits` and the emulator suite; e2e as in T3
*   **Tests to modify**: `None`

### T5 — Row 3: 256-entry decode table

*   **Goal**: the full first byte selects a handler already specialised on it.
*   **Depends on**: `T4`
*   **Complexity**: `High`
*   **Pointers**: `src/bc64/bc8183_cpu.py`, `src/bc64/tests/test_cpu_decode_table.py` (new), `docs/01-emulator.md` (row table); reference: `src/bc818x_isa.py`, `test_cpu_features.py`, `test_cpu_isa.py`, `test_cpu_frame_stop.py`, §2.4.4, D-7.
*   **Definition of Done**:
    *   The table has an entry for each of the 256 bytes, built per CPU from ISA names. It has no opcode number of its own.
    *   What the first byte says is resolved when the table is built, at least for `mov`, `psh`, `pop`, the ALU, `jmp`, `jmr`, `cal`/`clr` and `EXT`.
    *   `instructions`, `op_<NAME>` and the feature guard work as in §2.4.4. An assignment to `instructions` takes effect in stepped and in continuous runs. The guard still wraps only the opcodes with a lacking form.
    *   The handlers still use the present fetch; inlining it is T6, so that each row can be measured alone.
    *   Row routine done.
*   **Tests expected**: unit, new module: every first byte has a handler on both CPUs, and building never raises; each invalid first byte ends as today; each of `F0`–`FF` halts with the PC on it; missing pair numbers still end as in §2.4.1 point 5; an assigned `instructions` entry covers all 16 bytes of its nibble; a guarded opcode runs its other forms without recursion; every form of the ISA table reaches a handler of its opcode.
*   **Own test modules**: `test_cpu_decode_table` and the emulator suite; also `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` and `src/tests/test_isa_single_source.py`; e2e as in T3
*   **Tests to modify**: `None`

### T6 — Row 4: fetch inlined into the handlers

*   **Goal**: a handler reads its bytes directly from memory and moves the PC once.
*   **Depends on**: `T5`
*   **Complexity**: `High`
*   **Pointers**: `src/bc64/bc8183_cpu.py`, `src/bc64/tests/test_cpu_fetch_path.py` (new), `docs/01-emulator.md` (row table); reference: `src/bc64/bc64_mem.py`, `src/bc64/bc64_web.py` (rewind), `test_cpu_membus_stop.py`, `test_cpu_stack_bounds.py`, `test_web.py`, §2.4.1, D-6, D-9.
*   **Definition of Done**:
    *   On the 64 KB machine the CPU's own operand fetches, loads and stores call neither `inc_pc` nor `membus.read_byte` / `write_byte`, except where a value fault needs the bus to report it. Devices are not concerned: the floppy DMA that an `OUT` starts still goes through `MemBus`. `inc_pc` stays for tests and for the rewind.
    *   Every point of §2.4.1 holds, most of all 2, 3, 4, 8 and 9. Small and foreign buses use the same handlers through the adapter of §2.4.4.
    *   The stack instructions check their bounds inline and report through `stack_fault`.
    *   Row routine done. Rows 1–4 together are also measured against the reference tree (D-4).
*   **Tests expected**: unit, new module, on both CPUs where it applies:
    *   **PC wrap**: instructions of each length (1 to 6 bytes) placed so that they end at, start at and cross `0xffff`; jumps, calls and returns to and from it;
    *   **faults**: a fetch that leaves a small bus at each byte of an instruction, load and store faults, both value faults of the PC register, with message, PC, registers and memory checked;
    *   **prefetch**: the store onto the next instruction, against the same store made by `psh`, by a frame store and by floppy DMA;
    *   **keyboard rewind**: both `IN` forms, at `0xffff` and `0xfffe` as well, waiting several times, then running on with a key; registers, flags and `nextbyte` unchanged by the wait.
*   **Own test modules**: `test_cpu_fetch_path` and the emulator suite; also `bc81asmc_opcode_agreement_tests.py`; e2e as in T3
*   **Tests to modify**: `None`

### T7 — Row 5: fast loop and `run_traced`

*   **Goal**: a run without a trace pays nothing for tracing. The traced run has its own loop over the same handlers.
*   **Depends on**: `T6`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc8183_cpu.py`, `src/bc64/bc64_machine.py`, `src/bc64/tests/test_cpu_run_loops.py` (new), `docs/01-emulator.md` (row table); reference: `test_cpu_fast_path.py`, `test_machine_profiles.py`, `src/tests/e2e_count_launcher.py`, `src/tests/test_e2e_web.py`, `scripts/measurements/pre_lookup.py`, §2.4.5, D-8.
*   **Definition of Done**:
    *   `Bc64.run` (limited and unlimited) and `Bc8183.run` use the CPU's loops. The loop is chosen as in §2.4.5. Counting, limits, `KILL` line and trace flush are as today.
    *   `pre_lookup.py` still counts correctly: a run on one small workload gives the same lookup figures on the reference tree and on the changed one.
    *   The traced speed is measured too, on a short run: before and after, one line under the row table.
    *   Row routine done.
*   **Tests expected**: unit, new module: fast, stepped and traced runs of the same programs end in the same state and count; a replaced `run_next_opcode` (instance and class) sees every instruction; `debug` switched on after construction gives the full trace; limits of 0 remaining, 1 and exactly up to the `KIL`; the count when a device raises `NeedInput` or `EndOfInput`; the resumed not-taken `jmp` of §2.4.1 point 6 in a continuous run; an unrelated exception still prints the report and propagates; for programs that do not store onto their next instruction, slices of any size give the same result, also inside a block instruction; for the store onto the next instruction, both sides of the difference in §2.4.1 point 2 are pinned (a boundary right after the `mov` runs the new byte, any other slicing the old one); a handled `MEM` stop and a foreign-register stop are counted (§2.4.1 point 10).
*   **Own test modules**: `test_cpu_run_loops` and the emulator suite; `scripts/tests/test_pre_lookup.py`; e2e as in T3
*   **Tests to modify**: `None`

### T8 — Row 6: device dispatch by 16-entry lists

*   **Goal**: the port number indexes a list of bound methods.
*   **Depends on**: `T7`
*   **Complexity**: `Low`
*   **Pointers**: `src/bc64/bc64_io.py` (`IOBus`), `src/bc64/tests/test_io_ports.py` (new), `docs/01-emulator.md` (row table); reference: `test_io.py`, `test_web.py`, `test_cpu_control.py`, §2.4.1 point 7, §2.4.6.
*   **Definition of Done**:
    *   `IOBus` follows §2.4.6. `add_device`, `read_byte` and `write_byte` keep their signatures. A device whose port is outside 0–15 is refused with a clear error when it is added.
    *   Row routine done. No visible gain is expected on the workloads, and the row table says what was measured.
*   **Tests expected**: unit, new module: each of the 16 ports selects its device; adding a device again replaces the earlier one; unmapped ports, 16, 255 and a PC-sized port number raise `KeyError` with the port; on a bc8183 an unmapped port 2, 3, 6 or 7 propagates and is no foreign-register stop.
*   **Own test modules**: `test_io_ports` and the emulator suite; e2e as in T3
*   **Tests to modify**: `None`

### T9 — Before/after measurements and docs

*   **Goal**: AC-2 is recorded, and the docs describe the new design.
*   **Depends on**: `T8`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/01-emulator.md` (Performance), `docs/specs/memory/design-decisions.md` (E3, E6), `src/bc64/CLAUDE.md`, `README.md` (Emulator row), `docs/analysis/02-emulator.md`, `docs/analysis/README.md`, `docs/analysis/08-roadmap.md` (step 1.6), `docs/08-web-console.md` (pointer to the new Chrome figures); tools of T1 and T2.
*   **Definition of Done**:
    *   Measured in two scratch trees (D-10), interleaved before, after, before, after…, one engine at a time, in the numbers of §3.1. No other work runs on the host meanwhile. At today's speed one run of all three workloads takes some minutes natively and up to about 12 minutes in Chrome, so long runs go in the background.
    *   One table in `docs/01-emulator.md`: for the `texted.b` compile (with its three passes), the `BDOS.SYS` link and the boot: guest instructions, native seconds before and after, Chrome seconds before and after, and the ratios. Next to it: date, commits, Python, Chromium and Pyodide versions, number of runs, spread, load. Guest instructions are equal before and after.
    *   The total is stated against the 5–10× stretch goal as measured, also when it is missed. A figure that was not measured follows D-12.
    *   The final digest comparison against the reference tree is run once more on the finished state, with a larger number of random programs, and reported.
    *   "Performance" no longer lists the finished ideas as open: the measured-speed table, "Where the time goes" (from a new profile of the finished emulator) and "A performance pass" are rewritten. The older baseline tables stay as history.
    *   E3 and E6 describe the new design and its reasons (D-5 to D-8, D-14), with the prefetch rule and the two values of `F`. `src/bc64/CLAUDE.md` ("How it works", the trace-cost sentence) follows. The other files get their speed figures updated. The roadmap row is marked done; the PR number is filled in by the pipeline.
    *   The changelog is **not** edited (it is written after the merge).
*   **Tests expected**: none new; this task changes docs only.
*   **Own test modules**: `None`
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`. No build output may differ from the reference tree's, because no guest source changes.
*   **Emulator suite, after each row**: `run_tests.py` counts `src/bc64/tests/` and every `src/tests/test_*.py` that is neither e2e nor `test_ftool` as this suite. It has no option for one unit suite, so take the list from it:
    `cd src && python3 -m unittest $(python3 -c "import sys; sys.path.insert(0, '..'); import run_tests; print(*run_tests.select_src_modules('.')['emulator'])") < /dev/null` (about 70 s; the full unit group takes over three minutes and runs in Step 3b).
*   **Script tests (T1, T2, T7)**: `cd scripts && python3 -m unittest discover -s tests -t . -p "test_*.py"`.
*   **Byte identity after each row** (D-2): the same `cpu_digest.py` report for the reference tree and the branch; `python3 run_tests.py --group e2e --module test_bc64_smoke --module test_e2e_bcos --module test_e2e_web`; no diff under `src/bc64/testdata/`.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `python3 src/tests/e2e_areas.py modules --paths src/bc64/bc8183_cpu.py src/bc64/bc64_io.py src/bc64/bc64_machine.py` selects **every** e2e module (all areas), as for any emulator change. They run in the quick tier only;
    *   (b) the own test modules of each task, listed in §4;
    *   (c) one impacted run for the delivery: `scripts/verify.sh --repo . --scope impacted --step-timeout 50` (every module is selected, which can exceed the default 25 minutes; unit plus `--changed origin/master --tier quick`), again only after rework. No full run and no tier run per task.
*   **Observable behaviour**: the before/after table in `docs/01-emulator.md`; equal guest instruction counts. Measured on the reference tree `580a1b2` for this plan: boot 24,349; compile 84,252,728 (BCC 43,578,863, BCC2 19,147,480, BCC3 21,526,385); link 8,106,787. The compile is below the 129,777,300 that `docs/01-emulator.md` records for #302; only the BCC pass differs, and #249 made its define lookup faster afterwards. So the "before" column comes from a fresh run, never from the #302 table.
*   **PR**: names the deviations D-1 and D-2, shows the per-row table, and lists any row without gain and any figure not measured.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; the local evidence names files and commands |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | The two assumptions of §3 only fix which boot and which commit is meant; neither affects correctness, so neither needs one |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T3–T8 are sequential on purpose (same file, one row at a time) |
| Every task has a `Tests to modify` list, checked against the existing tests of the behaviour it changes | Yes | `None` everywhere: the sweep of §2.4.2 found no test whose expectation becomes wrong by design |
| Required infra reflected | N/A | No toggle, no messaging |

**Self-review note**: The odd cases of §2.4.1 come from reading the CPU, and the less obvious ones (prefetch, PC as operand, missing registers, unmapped ports) were also
run on the current code. The Chrome path was tried in this sandbox with all three workloads. Take most care with T6, where the PC at a fault and at a device call
is easy to change unnoticed, and with the `op_<NAME>` recursion trap in T5. Speed on this host varies by about ±30 % between repeats, so only interleaved medians count.
Plan review (codex): 10 accepted, 0 rejected.

---

## 7. Amendment Log

| Revision | Request (kind) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
