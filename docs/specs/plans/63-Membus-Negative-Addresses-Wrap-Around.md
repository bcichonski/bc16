# MemBus: one rule for addresses and values outside memory (clean CPU stop) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It has no implementation code, pseudocode or line numbers; the
> implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `MemBus.read_byte` / `write_byte` (`src/bc64/bc64_mem.py`) index a `bytearray` directly. A negative
    address silently reads or writes from the **end** of memory (Python negative indexing), an address past the end
    raises a bare `IndexError`, and a value outside `0x00–0xff` raises a bare `ValueError`. Each either corrupts memory
    silently or ends the emulator with a Python traceback (`run_next_opcode` prints `exception at XXXX`, dumps the CPU
    stack and re-raises). The issue was filed (2026-11-09) before #7 (PR #80, 2026-11-10), which made memory the full
    64 KB, added the `stack_fault` clean stop for `PSH`/`POP`/`CAL`/`RET`, wrapped PC and the FDD DMA at `0xffff`, and
    deliberately left `MemBus` a plain bytearray ("the CPU and DMA handle bounds and wrap").
*   **Goal**: one consistent rule, decided in line with #7: an address outside `0 … size-1` or a value outside
    `0x00–0xff` is **refused by the bus** with one dedicated, readable error, and when the CPU makes such an access it
    **stops cleanly** (one stderr line and debug-trace line, `kill`, exit 0, `bc64.dmp`), like the #7 stack fault and
    the E10 unknown-EXT stop. No silent wrap, no traceback.
*   **In scope**: the bus check and its error type; the CPU's clean stop for it; changing the pinned tests the issue
    names; new unit tests; decision record **E20** (owner to confirm); `docs/01-emulator.md`.
*   **Out of scope**: wrapping or masking in the bus (rejected, see §3); rewinding PC or undoing partial effects of the
    faulting instruction (see Decision 4); a ROM-size pre-check in `import_rom` (an oversized ROM now fails with the new
    error's clear message instead of a bare `IndexError`; still a host-side exception, exit 1, as `bc64.py main`
    documents); the unused `dumpmem` debug helper; any change to bcOS, bdos, the apps, the compiler runtime or the
    assembler (no tracked source uses the only reachable forms, see §2.4 "Reachability" and T4); code-size work
    (emulator only).

### 1.1 Technical Summary

*   **Touched projects**: emulator only: `src/bc64/bc64_mem.py`, `src/bc64/bc8183_cpu.py`, their tests in
    `src/bc64/tests/`, plus `docs/01-emulator.md` and `docs/specs/memory/design-decisions.md`.
*   **New patterns / abstractions**: one exception type owned by the bus module (address/kind/value carried as
    attributes); the CPU recognises it on its existing exception (miss) path, so a valid instruction does no extra work
    in the CPU.
*   **Infrastructure changes**: None.
*   **End-state observable behavior**: on the 64 KB machine no address fault is reachable, and the only reachable
    value faults are `psh pc` and `mov #pair, pc` executed with PC above `0xff` (§2.4): today they end the run with a
    `ValueError` traceback (exit 1), afterwards with a clean stop `MEM at XXXX: …, CPU stopped` (exit 0, `bc64.dmp`).
    No tracked source uses either form, so no booted program changes. On a smaller bus (unit tests, any future machine)
    or after a future emulator bug, a bad access stops the CPU the same way; a direct host call to the bus with a bad
    address or value raises the new error with a message naming the access.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| Emulator (`src/bc64/`) | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    CPU["Bc8183 CPU<br/>(bc8183_cpu.py)"] -->|read_byte / write_byte| BUS["MemBus<br/>(bc64_mem.py)"]
    FDD["FloppyDriveV1 DMA<br/>(bc64_io.py)"] -->|masked addr/value| BUS
    HOST["Host side: import_rom, dump_mem,<br/>WebMachine.at_prompt / _rewind_to_in"] -->|direct calls| BUS
    BUS -.->|MemoryAccessError<br/>(bad address / value)| CPU
    CPU -->|clean stop: stderr line, kill| MACHINE["Bc64 / WebMachine<br/>(halted, exit 0, bc64.dmp)"]
```

#### Flow diagram (the fault path; the normal path is unchanged)

```mermaid
sequenceDiagram
    participant M as Bc64.run / WebMachine.step
    participant C as Bc8183.run_next_opcode
    participant I as instruction handler
    participant B as MemBus
    M->>C: next instruction
    C->>I: dispatch
    I->>B: read_byte(addr) / write_byte(addr, value)
    B-->>I: raises the bus error (address outside 0..size-1, or value not a byte)
    I-->>C: error propagates
    C->>C: recognise the bus error: one stderr + debug line, kill = True
    C-->>M: returns normally; loop sees kill → halted (exit 0, dump written)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Who owns bounds | #7 changelog (`docs/CHANGELOG.md` `## [7]`, "Key decisions"): "`MemBus` stays a plain sized bytearray. The CPU and DMA handle bounds and wrap." | Issue #63: "nothing validates addresses or values"; expects one consistent rule | #63 asks the bus to validate, #7 kept it plain | The bus **refuses** (validates) but never wraps; the CPU's and the DMA's own wraps and the `stack_fault` pre-checks stay exactly as #7 left them. #7's "the stack is the one place that fails" stays true for every reachable **address** on the 64 KB machine; the only reachable bus fault there is a non-byte value from `psh pc` / `mov #pair, pc` (§2.4). Recorded in E20. |
| Wrap vs stop | Issue: "wrap at 16 bits, or stop the CPU … mask to 8 bits, or stop the CPU" (no choice) | #7 / E4 / E10 precedent: bad stack access, bad `RET` frame, unknown EXT all stop the CPU cleanly | AC leaves the choice open | Stop for both addresses and values (Decision 1), **owner to confirm** in the PR. |
| Issue's verification checklist | Issue: search every `.basm`, runtime and `asm` block for dependent code; rebuild, smoke-test bcOS/os.bdd/ls/cat/texted/apps; check the assembler side; run the full suite | Owner rule (all /grind runs): never the full suite; unit + `--changed origin/master --tier quick` | Scope of the test run | The source audit and the assembler-side check are a task (T4) with a recorded result. For the test run the owner rule wins (§5): the quick e2e tier boots bcOS/bdos and runs the shell/app scenarios, which covers the smoke intent. |
| "Stop changes nothing" | E10 / #7 docs: a stop changes nothing, PC stays on the instruction | A bus fault is found only inside the access, mid-instruction | Cannot rewind without per-instruction work | Decision 4: the memory stop cuts the instruction short at the faulting access; documented as its stated limit. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_mem.py` (`MemBus`) | The bus. Gains the bounds/value rule and the error type. | Change |
| `src/bc64/bc8183_cpu.py` (`run_next_opcode` exception path, next to `foreign_register_stop`; `stack_fault`, `ret_stop`, the EXT stops as message-format precedents; the version-comment header) | Turns the bus error into a clean stop. | Change |
| `src/bc64/bc64_io.py` (`FloppyDriveV1` DMA read/write) | Already masks address `& 0xffff` and value `& 0xff` (#7). | Reference (no change) |
| `src/bc64/bc64_machine.py` (`Bc64.run`, `write_top_kil`, `import_rom`), `src/bc64.py` (`main`, `dump_mem`) | Machine loop sees `kill` → halted, exit 0, dump. `import_rom`/`dump_mem` call the bus directly (host side). | Reference (no change) |
| `src/bc64/bc64_web.py` (`WebMachine.step`, `at_prompt`, `_rewind_to_in`) | Halted status on `kill`; its own reads are masked or range-guarded already. | Reference (no change) |
| `src/bc64/tests/test_membus.py` | Pins today's behaviour (the issue names these tests); gets the new rule. | Change (listed tests) + new tests |
| `src/bc64/tests/` (new CPU-level test module or new class, e.g. next to `test_cpu_stack_bounds.py`) | CPU stop on a small bus. | New |
| `src/bc/tests/bc_*_tests.py` (use `bc64_mem.MemBus` with small `MEMSIZE`) | Callers of the bus in the compiler suite; must keep passing. | Reference |
| `docs/01-emulator.md` (Running it halt list, Exit codes row 0, Memory, Known quirks stated limits, Performance if a number is recorded) | User-facing rule. | Change |
| `docs/specs/memory/design-decisions.md` (Emulator section, after E19) | New decision E20. | Change |

### 2.4 Key Algorithms & Behaviour

**The bus rule (both methods, every caller).**
*   An address is valid when `0 <= addr < size` (the bus's own size, so a `0x100` test bus refuses `0x100`). Any other
    integer, negative included, is refused. The bus never wraps or masks.
*   A written value is valid when `0x00 <= value <= 0xff`. Any other integer is refused. The bus never masks.
*   When both the address and the value are bad, the address is reported.
*   A refusal raises **one** dedicated exception type defined in `bc64_mem.py` (name locked in §3.1). It always carries
    the access kind (`read` / `write`), the address and, for a write, the value as attributes. Its message names the
    kind and the address, and names the value only for a value fault (format locked in §3.1). It is a plain `Exception` subclass, not an `IndexError`/`ValueError`, so the CPU can recognise it without
    catching unrelated host errors.
*   Valid accesses behave exactly as today (same values, same memory, no logging).
*   Non-integer arguments are out of scope (whatever the bytearray does today).

**The CPU stop.**
*   The CPU recognises the bus error on the exception path it already has in `run_next_opcode` (the "miss path",
    #215 D-10): a valid instruction pays nothing in the CPU. It is handled before the foreign-register check and before
    the generic `exception at` / stack dump / re-raise branch, which stays for every other exception.
*   On it: one line to stderr and the same line to the debug trace (format locked in §3.1, same shape as
    `stack_fault` / E10: `<what> at XXXX: <reason>, CPU stopped`), then `kill = True`; no traceback, no CPU stack dump,
    nothing re-raised. The machine loops (`Bc8183.run`, `Bc64.run`, `WebMachine.step`) then end as on `KIL`: headless
    exit 0 with `bc64.dmp`, web status `halted`.
*   `XXXX` is the PC at the moment of the fault (4 hex digits), not rewound (Decision 4).
*   A bus error raised **while the miss path itself runs** (e.g. `foreign_register_stop` finishing a not-taken JMP
    with `inc_pc(1)`, or its look-back read, on a small bus where that fetch is past the end) ends in the same memory
    stop, not in a traceback.
*   A fault outside `run_next_opcode` (e.g. the initial `inc_pc(0)` of `run`, a test or host calling `inc_pc`
    directly, `import_rom`) is not converted: the bus error propagates to that caller with its readable message.

**Reachability on master b36a91b (verified by reading the code, by a probe run and by the trial run, §5).**
*   All CPU registers are `Register` objects masked to 8 bits, except PC (16 bits); negatives are normalised in
    `Register.set`. Every address built by `get_addr` / the bc8186 pairs is `0x0000–0xffff`.
*   **PC is register number `0xF` in `self.regs`** (`REG_PC` in `src/bc818x_isa.py`), so the two instructions that
    write a register's raw value to memory can write a non-byte value: `psh pc` (`8F`, `op_PSH` → `_PSH`) and
    `mov #pair, pc` (`4p F0`, `op_MOV_mem_reg`), whenever PC is above `0xff`. A probe on the 64 KB bus at `0x0100`
    gave `ValueError: byte must be in range(0, 256)` and the `exception at` traceback for both. These are the
    **reachable value faults**; afterwards they are memory stops:
    *   `psh pc`: `_PSH` writes the push tag at `SS:SI - 1` before the value fails, so the tag byte stays written;
        `SS:SI` is not moved and PC is still on the `PSH` (fault PC = the instruction's address);
    *   `mov #pair, pc`: PC has advanced past the 2-byte instruction before the write, so the fault PC is the next
        instruction's address and memory is unchanged.
    Register-to-register moves, `mov r, 0xHH`, the ALU and `OUT` with `pc` do not reach the bus with a bad value
    (destinations are masked registers; `OUT` goes to the I/O bus, out of scope).
*   PC fetches go through `inc_pc` on the 16-bit PC; JMP/JMR/CAL (relative too) set PC through `Register.set`, so a
    negative or `>0xffff` target wraps there before the bus sees it.
*   The bc8186 frame forms and the unknown-ALU16 stop mask `& 0xffff` at the call site; `feature_stop` and
    `print_cpu_stack` range-check against `membus.size`.
*   `_PSH`/`_POP`/`CAL`/`RET` do raw `addr ± n` arithmetic, but every public path runs `stack_fault` first, which
    already stops on any byte outside `0 … size-1`.
*   FDD DMA masks address and value (#7). `WebMachine.at_prompt` guards `sp + 6 > 0xffff`; `_rewind_to_in` masks.
*   Hence on the 64 KB machine no program can reach a bad **address**, and the only reachable bad **value** comes
    from `psh pc` / `mov #pair, pc` with PC above `0xff`, which today crashes the emulator. A planning search of every
    tracked `.basm`, `.b` and `.h` (line-start `psh pc` or `mov #<pair>, pc`, any case) and of the compiler and bcc64
    code generators found no use, so no program can depend on the old behaviour; T4 repeats the audit on the final
    branch. Other producers: a CPU on a bus smaller than 64 KB (unit tests; PC or a pair beyond `size`), the unused
    `dumpmem` helper (negative offsets), `import_rom` with a ROM over 64 KB, and future emulator bugs.

**Hot path.** `read_byte`/`write_byte` run several times per instruction (every fetch). The check must be one cheap
comparison for the negative case plus the bytearray's own bounds/value check turned into the bus error (an exception
handler costs nothing on the valid path on CPython 3.11+, the repo runs 3.14). A trial implementation of exactly this
measured, on an idle machine (CPython 3.14.4), `read_byte` 59 → 70 ns and `write_byte` 62 → 70 ns per call in a
micro-benchmark (≈ +10 ns each), and a whole CPU run of 65,535 NOPs took 0.023–0.025 s both before and after (within
noise) (§5). T4 repeats this measurement on the final code for the PR, as an interleaved, load-logged series,
because the shared sandbox cannot give an idle machine (A1). A full `0 <= addr < size` chained comparison per call is not the
intended shape.

---

## 3. Key Decisions & Assumptions

*   **Decision 1 — Stop, not wrap/mask (E20, owner to confirm).** Out-of-range addresses and non-byte values are refused
    by the bus and stop the CPU cleanly. Rationale: (a) #7, E4 and E10 already chose a clean stop for every bad
    access/encoding found so far; (b) the CPU and DMA already wrap explicitly where wrapping is the architecture's rule
    (PC, pairs, frame forms, DMA), so a bus-level wrap would only ever act on a bug and hide it; (c) a 16-bit wrap is
    meaningless for a bus whose size is not `0x10000` (the `0x100` test buses), and a value mask would hide a corrupted
    register and would silently give `psh pc` / `mov #pair, pc` a new meaning (store PC's low byte) that no ISA
    decision defines; (d) on the 64 KB machine the only reachable change is that those two forms, unused by any tracked
    source, stop cleanly (exit 0) where they crash today (exit 1). That makes this the change with the least risk to
    bcOS, bdos, the apps and the compiler runtime. Not an owner-decision roadmap row (roadmap row 1.7 lists #63 under
    "open bugs and test hygiene"), so the planner chose; the PR must flag E20 as **owner to confirm**.
*   **Decision 2 — One dedicated bus error, raised by the bus for every caller.** Host callers (import_rom, tests,
    the web machine) get a readable error instead of a bare `IndexError`/`ValueError` or a silent negative-index access.
    The bus does not know the CPU; the CPU maps the error to its stop.
*   **Decision 3 — Recognised on the CPU's miss path only.** Keeps the D-10 rule "no per-instruction work" for valid
    instructions; the only hot-path cost is in the bus itself.
*   **Decision 4 — The memory stop does not rewind PC or undo partial effects.** The fault is detected inside the access,
    possibly after earlier effects of the same instruction: on the 64 KB machine `psh pc` leaves its push tag written
    at `SS:SI - 1` (SS:SI not moved, PC on the instruction), and `mov #pair, pc` stops with PC on the next instruction;
    on a small bus a `CAL` may already have written its frame before it fetches past the end. Rewinding would need
    per-instruction state. Because the only reachable cases are two forms no tracked source uses, this is stated as the
    memory stop's limit in `docs/01-emulator.md` and E20 (with these two cases named) instead of being engineered away. The #7 stack stops and the E10 stops keep their "nothing changed, PC on the instruction" guarantee unchanged.
*   **Decision 5 — The pinned tests are changed, as the issue instructs.** The issue says: "when you fix this, change that
    test to assert the correct behaviour" for the negative-address test "plus the out-of-range and value tests next to
    it"; the #7 round-trip test that asserts `IndexError` past `0xffff` changes for the same reason (Decision 2 changes
    the error type). See T1 `Tests to modify`.
*   **Decision 6 — Size log skipped: estimated code-length change ≤ 2 %** (estimate: 0 % — emulator-only; no ROM, disc
    program, compiler or assembler output changes).
*   **Decision 7 — Verification is impacted areas only** (owner rule): `python3 run_tests.py --group unit`,
    `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the story's new test modules whole.
    A change under `src/bc64/*` selects every e2e area, so the quick tier still boots bcOS and bdos and runs the shell,
    toolchain and app scenarios.
*   **Assumption A1 (no correctness impact)**: the CPU version-comment header in `bc8183_cpu.py` gets a new line for this
    behaviour change, following the file's convention (1.3, 1.4 …). Purely documentary.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Error type name | `MemoryAccessError` (subclass of `Exception`), attributes `kind` (`'read'`/`'write'`), `addr`, `value` (`None` for a read) | One type for host callers and the CPU; not an `IndexError`/`ValueError` so it is unambiguous | `src/bc64/bc64_mem.py` |
| Valid address | `0 <= addr < size` of that bus | Bus size, not 16 bits: test buses are `0x100` | `MemBus` |
| Valid value | `0x00 … 0xff` | A byte | `MemBus.write_byte` |
| Both bad | report the address | Address is the more fundamental fault | `MemBus.write_byte` |
| Error message | read: `read outside memory at <addr>`; write to a bad address: `write outside memory at <addr>` (the value is kept as an attribute only); value fault: `write of <value> at <addr> is not a byte`, with `<addr>`/`<value>` in Python `hex()` form (`0x10000`, `-0x1`, `0x100`) | Readable, shows the sign of a negative address; the value is named only when it is the fault | `MemoryAccessError` |
| CPU stop line | `MEM at XXXX: <error message>, CPU stopped` (XXXX = PC at the fault, 4 lower-case hex digits), to stderr and the debug trace | Same shape as `stack_fault` / E10 / #299 stops | `Bc8183` miss path |
| PC after the stop | as at the fault (not rewound) | Decision 4 | `Bc8183` |
| Wrap / mask in the bus | never | Decision 1 | `MemBus` |
| Exit code of a headless run ending in the memory stop | 0, `bc64.dmp` written (like every CPU stop) | Consistent with #7/E10 | `bc64.py` (unchanged) |
| Decision record | **E20**, marked "owner to confirm" | E19 is the last emulator decision on master b36a91b | `docs/specs/memory/design-decisions.md` |

### 3.2 Open Questions

No open questions. The wrap-vs-stop choice (the only AC gap) is closed by Decision 1 on the #7/E10 precedent per the
/grind rule for non-owner-decision rows (story file notes), and is flagged "owner to confirm" in E20 and the PR rather
than blocking the plan.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Bus rule and `MemoryAccessError` (+ unit tests, pinned tests changed) | — | `Low` |
| `T2` | CPU clean stop on a bus error (+ unit tests) | `T1` | `Medium` |
| `T3` | Decision E20 and emulator docs | `T1`, `T2` | `Low` |
| `T4` | Source audit and final overhead measurement (results for the PR) | `T1`, `T2` | `Low` |

### T1 — Bus rule and `MemoryAccessError`

*   **Goal**: `MemBus` refuses any address outside `0 … size-1` and any written value outside `0x00–0xff` with
    `MemoryAccessError` (§2.4, §3.1); valid accesses unchanged; hot-path cost kept to one comparison plus the
    bytearray's own check.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bc64/bc64_mem.py`; `src/bc64/tests/test_membus.py` (`MemBusTests`, `EmulatorMemorySizeTests`).
*   **Definition of Done**: the §3.1 rows for the error type, valid address, valid value, both-bad and message are
    implemented; no wrap or mask anywhere in the bus; the four pinned `MemBusTests` tests and the one
    `EmulatorMemorySizeTests` test below assert the new rule; `python3 run_tests.py --group unit` passes (emulator,
    ftool, assembler, compiler, release); the commented-out log lines may stay or go.
*   **Tests expected** (unit, `test_membus.py`, new methods only besides the listed changes): a negative read and a
    negative write raise the error and the write leaves the top byte untouched; read/write at `size` raise it; values
    `0x100` and `-1` raise it and leave memory unchanged; both-bad reports the address; `kind`/`addr`/`value` attributes
    and the message (as fixed in §3.1, pinned in test code) for read, write and value faults; the error is not an
    `IndexError`/`ValueError`; boundary addresses `0` and `size-1` and values `0x00`/`0xff` still work (largely
    covered).
*   **Tests to modify**:
    *   `src/bc64/tests/test_membus.py :: MemBusTests.test_negative_address_wraps_from_the_end` — pins the silent wrap
        the issue fixes; becomes "a negative address is refused" (issue Test section; Decision 1/5).
    *   `src/bc64/tests/test_membus.py :: MemBusTests.test_read_past_end_raises_index_error` — asserts bare
        `IndexError`; becomes `MemoryAccessError` (Decision 2/5).
    *   `src/bc64/tests/test_membus.py :: MemBusTests.test_write_past_end_raises_index_error` — same (Decision 2/5).
    *   `src/bc64/tests/test_membus.py :: MemBusTests.test_write_value_over_a_byte_raises_value_error` — asserts bare
        `ValueError`; becomes `MemoryAccessError` (Decision 1/2/5).
    *   `src/bc64/tests/test_membus.py :: EmulatorMemorySizeTests.test_round_trip_at_both_ends_and_below_top` — its last
        assertion expects `IndexError` for `0x10000`; only that assertion changes to `MemoryAccessError`, the round trips
        stay (Decision 2/5).
    *   The trial run (§5) showed these five are the only existing tests that fail under the new rule; renaming the four
        `MemBusTests` methods to match their new assertion is allowed.

### T2 — CPU clean stop on a bus error

*   **Goal**: an instruction whose memory access raises `MemoryAccessError` stops the CPU cleanly (§2.4 "The CPU stop",
    §3.1 stop line / PC rows) instead of the `exception at` traceback; everything else on the exception path is unchanged.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc8183_cpu.py` (`run_next_opcode` and its miss path, `foreign_register_stop`, `stack_fault`,
    `ret_stop`, the version-comment header); `src/bc64/bc64_machine.py` (`Bc64.run`); `src/bc64/bc64_web.py`
    (`WebMachine.step`) for the halted status; existing CPU test modules in `src/bc64/tests/` (e.g.
    `test_cpu_stack_bounds.py`) for how stderr and small buses are tested.
*   **Definition of Done**: the stop line goes to stderr and the debug trace; `kill` is set; nothing is re-raised and no
    CPU stack dump is printed for this error; a bus error raised inside the miss path itself (`foreign_register_stop`)
    ends in the same stop; other exceptions still take the old branch (and a foreign register still
    stops as #215 defines); no new work on the valid-instruction path in the CPU; the import of the error does not break
    the flat-import contexts the suites use (all unit suites pass, the web bundle in `scripts/make_web.py` already ships
    every `src/bc64/*.py`); `python3 run_tests.py --group unit` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick` pass; the new test module(s) pass whole.
*   **Tests expected** (unit, new tests only): on a `0x100` bus, a load and a store through a pair that points at or past
    `0x100` stop the CPU (`kill` set, `run()` returns, stderr carries the §3.1 line with the PC and the address,
    destination register unchanged for the load, memory unchanged for the store); running PC off the end of a small bus
    (fetch past `size-1`) stops the same way; a `Bc64`-level or `WebMachine`-level check that the run ends as halted
    (e.g. via a CPU on a small bus driven by the machine loop, or the machine's own run returning `True`) if practical;
    an unrelated exception from an instruction still propagates (old branch kept); on a `0x100` bus, a not-taken JMP
    naming pair index 2 or 3 in the last two bytes (so `foreign_register_stop`'s fall-through fetch is past the end)
    ends in the memory stop with no traceback. **Value faults on the full 64 KB bus** (the reachable ones): `psh pc` and
    `mov #pair, pc` placed at `0x0100` or above stop with the §3.1 value line naming the PC value, the fault PC as in
    §2.4, the partial effects as in §2.4 (push tag at `SS:SI - 1` written, `SS:SI` unchanged; memory unchanged for the
    `mov`) and `kill` set; a headless CLI run (`test_bc64_cli.py` style: a temp ROM whose code reaches `psh pc` above
    `0xff`, then a would-be-reached `KIL` it never gets to) exits 0, prints the line on stderr, no traceback, and writes
    `bc64.dmp`. Pin expected values in test code, never in docs text; no count-pin tests.
*   **Tests to modify**: None

### T3 — Decision E20 and emulator docs

*   **Goal**: the rule is recorded as decision E20 (marked **owner to confirm**) and described in the emulator reference.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/specs/memory/design-decisions.md` (Emulator section, after E19; follow the E10/E19 entry shape:
    Purpose, Rationale, Usage, Trade-offs; link E4/E10 and #7); `docs/01-emulator.md` (Running it: the halt list;
    Exit codes: row 0; Memory: the bus rule and the memory stop; Known quirks: the stated limit of Decision 4).
*   **Definition of Done**: E20 states Decision 1–4 and the §3.1 rules (error type, stop line, no wrap/mask, no rewind,
    no address fault reachable on the 64 KB machine, the reachable value faults `psh pc` / `mov #pair, pc` with PC above
    `0xff` and their partial effects as in §2.4, safety net otherwise), says "owner to confirm" and builds on
    #7/E4/E10; `docs/01-emulator.md`
    lists the memory stop among the CPU halts and exit-code-0 causes and explains the rule in Memory; no test reads these
    docs; the owner-confirmation flag is also called out in the PR body (orchestrator).
*   **Tests expected**: none (docs only).
*   **Tests to modify**: None

### T4 — Source audit and final overhead measurement (results for the PR)

*   **Goal**: the issue's "be careful" audit is done on the final branch with a recorded result, and the hot-path
    overhead of the final code is measured, so the PR can quote both.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: every tracked `.basm`, `.b` and `.h` (`git ls-files`), the `asm` blocks in `.b` sources, the code
    generators in `src/bc/` and `src/bcc64/`, `src/bc/runtime.basm`, the bcOS modules; `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py`;
    `docs/02-assembler.md`; `src/bc64/bc64_mem.py` and `src/bc64/bc8183_cpu.py` at the base commit (`git show origin/master:…`)
    for the "before" numbers.
*   **Definition of Done**:
    *   audit: a search for the forms that can reach the changed behaviour (`psh pc`, `mov #<pair>, pc`, any case and
        spacing, including generated code paths in the compilers) over the sources above gives a recorded result
        (expected: no use, as at planning). Any use found is reported as a blocker with its file, not silently
        adjusted; the opcode-agreement tests pass unchanged (no opcode or encoding changes) and `docs/02-assembler.md`
        is confirmed to need no change (it documents encodings, not bus behaviour);
    *   measurement (plan-level and informational only; the issue's AC asks for no benchmark): before (base commit) and
        after (branch): `read_byte` and `write_byte` per-call time and a whole CPU run of 65,535 NOPs on a 64 KB bus.
        The sbx host is shared with other sessions and cannot be made idle, so an idle machine is **not** required.
        The numbers must instead be taken so that load hits both trees alike: an **interleaved series** (base and after
        alternate, round by round, several rounds), each invocation taking the best of several repeats, the host load
        (`/proc/loadavg`) recorded before and after each invocation, every sample reported (none dropped), and a summary
        of min / median / max per tree with the median delta. The report states the load conditions plainly
        (the machine was not idle) and does not claim more precision than the overlap of the ranges allows. Any result
        is acceptable: the numbers are reported, never a pass/fail gate, and a cost found is quoted in the PR, not
        engineered away in this story. They are in the task report for the PR body. Benchmark scripts stay in the
        scratchpad (not committed). No test pins them.
*   **Tests expected**: none new.
*   **Tests to modify**: None
*   **Amended in**: `A1` (the measurement no longer requires an idle machine, which the shared sandbox cannot give; it
    requires an interleaved, load-logged series with all samples reported instead).

---

## 5. Verification

*   **Trial run (planning, on master b36a91b, reverted afterwards)**: a trial of exactly the §2.4 rule (bus check +
    miss-path stop) gave `--group unit`: emulator 1156 tests, 5 errors — exactly the five tests in T1 `Tests to modify`;
    ftool, assembler, compiler, release all PASS. `--group e2e --changed origin/master --tier quick`: areas bcc64,
    bcos, bdos, compiler, emulator selected, build PASS, e2e PASS (266 tests, OK, 8 min 19 s), so no booted program,
    golden or transcript depends on the old bus behaviour. Overhead: read/write ≈ +10 ns per call, whole CPU run within
    noise (§2.4).
*   **Unit**: `python3 run_tests.py --group unit` — all suites PASS.
*   **E2E (impacted areas only)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick` — PASS (a
    change under `src/bc64/*` selects every area). Never the full suite or a full tier.
*   **New tests**: the story's new test module(s) whole, e.g. `cd src && python3 -m unittest bc64.tests.test_membus`
    and the new CPU-stop module.
*   **Observable behaviour**: unchanged boot/shell/app sessions (goldens unchanged); `psh pc` above `0xff` on the 64 KB
    machine and any bad access on a small bus end with `MEM at XXXX: …, CPU stopped` on stderr, exit 0 and no
    traceback; a direct bad bus call raises `MemoryAccessError`.
*   **PR notes**: T4's audit result and before/after overhead numbers (interleaved series on the shared host, load
    conditions stated, A1); E20 flagged "owner to confirm".

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 has no correctness impact (doc comment only) |
| No unresolved Open Questions (for `FINAL`) | Yes | Wrap-vs-stop closed by Decision 1, flagged owner-to-confirm |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 needs T1's error type; T3 documents both; T4 audits and measures the final code |
| Required infra reflected (toggle / bicep) | N/A | No toggle key, no infrastructure |

**Self-review note**: The only AC gap (wrap vs stop) is closed on the #7/E10 precedent and must be flagged "owner to
confirm" in E20 and the PR. Reachability was checked by reading every bus caller on master b36a91b, a probe run and a
trial run: no address fault is reachable on the 64 KB machine; `psh pc` / `mov #pair, pc` with PC above `0xff` are
reachable value faults (crash today, clean stop afterwards) that no tracked source uses; exactly five existing tests
change. Take extra care in T2 to keep the valid-instruction path untouched (miss path
only), to keep the foreign-register and generic exception branches as they are, and in T1 to keep the bus check to one
comparison plus the bytearray's own check (MemBus is the hottest path).
Cross-family review: 6 accepted, 0 rejected.
A1 re-check: only T4's measurement DoD changed (no AC touched: the issue asks for no benchmark; no size task added,
Decision 6 stands; no test pins the numbers; `Tests to modify` unchanged). The shared host was confirmed when the
amendment was judged (12 cores, `/proc/loadavg` 5/15-min averages 8.1 / 9.0), so "idle machine" was an unachievable
requirement, not a code defect. No new open question; the plan stays `FINAL`.

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | unachievable-requirement (verifier): T4 DoD requires the measurement "on an otherwise idle machine"; the sbx sandbox is shared with other sessions (load 1.47–2.08 during the interleaved series B), so an idle machine cannot be guaranteed and no rework can meet it | accepted: re-checked live, the host is shared (12 cores, 15-min load ≈ 9 when judged); the measurement is plan-level only (the issue's AC asks for no benchmark), so relaxing it weakens no AC; the plan's intent (a fair before/after figure for the PR) is kept by asking for an interleaved, load-logged series instead | T4 measurement DoD rewritten (interleaved base/after rounds, best of several repeats per invocation, `/proc/loadavg` before/after each, all samples, min/median/max and median delta, load conditions stated, results informational, never a gate); T4 `Amended in: A1`, `Tests to modify` stays None; §2.4 Hot path and §5 PR notes point at it; §6 A1 re-check note. Owner rules kept: no size task (Decision 6), no test pins the numbers. |
