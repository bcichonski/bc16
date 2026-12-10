# Emulator: `bc64_web.py` with `WebEnvironment`, `WebMachine`, the keyboard rewind and `at_prompt()` Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It deliberately does not contain implementation
> code, pseudocode, line numbers or test bodies. The implementation agent discovers the **how**
> against live code.

---

## 1. Problem Statement

*   **Context**: The web console (#6, design `docs/analysis/09-web-console.md` §3.2, §3.4, §6; roadmap
    `docs/analysis/10-web-console-roadmap.md` step 4) runs the Python emulator under Pyodide in a Web Worker.
    A browser thread cannot block inside `get_char()`, so the machine has to run in slices and stop
    when it needs a key. The two prerequisites are merged: #275 moved `Bc64`/`import_rom` into
    `src/bc64/bc64_machine.py` (PR #288), and #276 added `Environment.media_prompts` and
    `insert`/`eject` on `FloppyDriveV1` and `TapeRecorder` (PR #290, decision E18). Nothing yet provides
    the browser-side machine.
*   **Goal**: a new pure-Python module `src/bc64/bc64_web.py` (stdlib only, no browser imports), tested
    on CPython: `NeedInput`, `WebEnvironment`, `WebMachine` (`step`, the `IN` rewind, `type_keys` with
    the key map, `insert_disc`, `insert_tape`, `at_prompt()`), plus the rule "only the keyboard may defer
    host input" recorded as a design decision and in `docs/01-emulator.md`.
*   **In scope**: `bc64_web.py`; unit tests `src/bc64/tests/test_web.py`; an e2e module for the
    booted-system checks (Decision D-2); exporting bcOS's `readstr_loop` label so it appears in
    `bcos.map` (Decision D-3, ROM bytes unchanged); decision E19; docs.
*   **Out of scope**: the page, worker and xterm (#279); `scripts/make_web.py` and `manifest.json`
    (#278); the type-ahead cap and its toast (page, #279); the reaction to a software `EJECT` emptying a
    drive (#289; bdos issues it on the `bcos` return to the monitor — `exit` halts before it); any change to `bc64.py`, `ScriptedEnvironment`, the devices or the CPU.

### 1.1 Technical Summary

*   **Touched modules**: new `src/bc64/bc64_web.py`; new `src/bc64/tests/test_web.py`; new
    `src/tests/test_e2e_web.py` + its row in `src/tests/e2e_areas.py` (`MODULE_AREA`, area `bdos`);
    `src/bc81asmc/bcOS/bcoslib.basm` (one `.global` line, no byte change); docs
    (`design-decisions.md` E19, `docs/01-emulator.md`, `docs/04-bcos.md`, `src/bc64/CLAUDE.md`).
*   **New patterns / abstractions**: a sliced run loop that turns the blocking keyboard read into a
    resumable "wait" (raise `NeedInput`, rewind `PC` to the `IN`, re-execute when a key arrives);
    prompt detection from CPU state (PC + the buffer address `READSTR` saved on the stack).
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: a session driven through `WebMachine` in random slices, one
    key per `wait`, prints exactly what the same session prints through `ScriptedEnvironment` and leaves
    identical disc images; discs can be swapped at `A>` without a reset; `at_prompt()` tells shell /
    monitor / neither; media changes outside a prompt raise.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Module | Owner |
| :--- | :--- |
| `src/bc64` emulator, `src/bc81asmc/bcOS` | bcichonski |

```mermaid
flowchart LR
  Host[host: worker.js later / tests now] -- step n, type_keys, insert_*, at_prompt --> WM[WebMachine]
  WM --> B64[Bc64 unchanged]
  B64 --> KB[TerminalKeyboard] -- get_char --> WE[WebEnvironment]
  B64 --> PR[TerminalPrinter] -- write_char --> WE
  B64 --> FDD[FloppyDriveV1] -- media_prompts False --> WE
  B64 --> TR[TapeRecorder] -- media_prompts False --> WE
  WE -- key deque / output buffer --> WM
  Map[bcos.map: readstr_loop, var_promptbuf] -. addresses passed in .-> WM
```

```mermaid
sequenceDiagram
  participant H as Host
  participant W as WebMachine
  participant C as Bc64/CPU
  participant E as WebEnvironment
  H->>W: step(n)
  W->>C: run(n)
  C->>E: IN a,#0 -> get_char()
  E-->>C: NeedInput (queue empty)
  W->>W: rewind PC to the IN
  W-->>H: ("wait", output)
  H->>W: at_prompt() -> "shell"
  H->>W: insert_disc('B', work.bdd)
  H->>W: type_keys(b"ls b:\r")
  H->>W: step(n)
  W->>C: run(n): the IN re-executes and reads 'l'
  W-->>H: ("wait", listing of the new disc + "A>")
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| AC 6 "the full `run_tests.py` passes" | issue AC 6 | owner rule 2026-12-09 (no full suite in /grind) | the run may not execute the full suite | unit group + `--group e2e --changed origin/master --tier quick` + the new modules whole; flag the deviation in the PR (D-9) |
| AC 6 "Tests in `src/bc64/tests/test_web.py` (emulator suite)" | issue AC 6, doc 09 §6 | repo: `--group unit` never builds; CI job `unit` has no ROM/discs; no test in `src/bc64/tests/` boots the ROM; README "Testing": an e2e test for what a booted system shows | equivalence, hot swap and real `at_prompt` need the built ROM + discs, so in `test_web.py` they would fail (or be skipped) in CI | D-2: `test_web.py` holds every check that needs no build; the booted checks go into `src/tests/test_e2e_web.py` (e2e suite, area `bdos`). Flag in the PR. Plan review: a test-local build in `test_web.py` was weighed and rejected (D-2) |
| Address source for `readstr_loop` | doc 09 §3.2/§3.7, issue: "addresses ... from `bcos.map`" | live build: `bcos.map` lists globals only; `readstr_loop` (0x042e) is a local label, absent | the address cannot be read from the map today | D-3: add `.global readstr_loop` in `bcoslib.basm`; verified on a temp copy: ROM byte-identical, map gains `0x042e label readstr_loop` |
| Session for AC 1 (`texted`) | issue AC 1 | discs today (owner #129) | TextEd is on `utils.bdd` (B), not `os.bdd` | session runs on `os.bdd` in A + `utils.bdd` in B (the README default): `ls`, `b:`, `texted`, `q`, `exit` (D-6) |
| `WebEnvironment(tape_dir)` in doc 09 §3.2 sketch | doc 09 | E18 / #276 D-2: host paths are used as given | a tape dir has no use with host-managed media | D-7: no `tape_dir` parameter |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_web.py` | the browser-side machine: `NeedInput`, `WebEnvironment`, `WebMachine`, the not-at-prompt exception, the `bcos.map` address reader | New |
| `src/bc64/bc64_machine.py` — `Bc64` (`run(max_instructions)`, `write_top_kil`, `floppydrive`, `taperecorder`, `cpu`), `import_rom` | reused unchanged; `run(n)` re-primes the fetch byte at the start of each slice | Reference |
| `src/bc64/bc64_env.py` — `Environment` (file calls, `media_prompts`), `ScriptedEnvironment` (CR/LF folding, the equivalence reference) | base class / comparison | Reference |
| `src/bc64/bc8183_cpu.py` — `op_IN` (one PC advance before the device read, no register written before it), `run_next_opcode` (catches `Exception` only), `inc_pc`, `_PSH` (stack layout: tag `0x10` at SP-1, value at SP, SP -= 2), registers `pc/a/f/ss/si/ds/di/cs/ci` | rewind safety and prompt detection rely on these | Reference |
| `src/bc8183_isa.py` — `OP_IN`, `IN_REGISTER` | identify an `IN` and its port form (immediate `#0xH` / register) | Reference |
| `src/bc64/bc64_io.py` — `TerminalKeyboard.read_byte` (stateless `ord(get_char())`), `FloppyDriveV1.insert/eject`, `TapeRecorder.insert/eject` | device side used by `insert_*` | Reference |
| `src/bc81asmc/bcOS/bcoslib.basm` — `readstr` / `readstr_loop` (`psh ds`, `psh di`, `psh ci`, then `in a, #0x0`) | the only keyboard read in the system; export `readstr_loop` | Change (one `.global`, CRLF, ≤ 80 chars) |
| `src/bc81asmc/bcOS/bcoscmd.basm`, `bcosmon.basm` — `os_prompt`, `exec_write`, `exec_xwrite` read into `var_promptbuf` | what "monitor" means | Reference |
| `src/bdos/bdioh.h` — `BDIO_CMDPROMPTADDR 0x0dd2` | shell command-line buffer (documented memory map) | Reference |
| `src/bc64/tests/test_web.py` | unit tests with synthetic programs, no build needed | New |
| `src/tests/test_e2e_web.py`, `src/tests/e2e_areas.py` (`MODULE_AREA`) | booted-system tests (equivalence, hot swap, real prompts, rewind guard) | New / Change (one mapping row) |
| `src/tests/test_bcos_rom.py` | ROM tests (build a temp copy); may gain a new test that `readstr_loop` is in the map | Add test only |
| `src/tests/e2e_harness.py` (`ROM`, `OS_DISK`, `UTILS_DISK`, `SRC`) | paths and temp-copy helpers for the e2e module | Reference |
| `docs/specs/memory/design-decisions.md` | last emulator id on origin/master (ccab269) is **E18** | New **E19** |
| `docs/01-emulator.md` — "Port 0x0: terminal keyboard", "End-to-end tests" module table | reference page | Change |
| `docs/04-bcos.md`, `src/bc64/CLAUDE.md` | bcOS reference (exported label), emulator component notes | Change |

### 2.4 Key Algorithms & Behaviour

**Verified facts (spike on the built tree, ccab269).**
*   Every keyboard wait in a bdos/bcOS session is at `readstr_loop` = `0x042e` (`IN a, #0x0`, bytes
    `c0 10`). On entry `READSTR` pushes `DS`, `DI`, `CI`; at `readstr_loop` the stack pointer `SS:SI`
    = SP, and the saved buffer start is `DS` at SP+6 / `DI` at SP+4 (push-frame tags `0x10` at SP+5,
    SP+3, SP+1). Live `DS:DI` advances with every typed character; the saved one does not.
*   Saved buffer: shell `A>`/`B>` → `0x0dd2` (also with `ab` typed and unsent); bcOS monitor `>` →
    `0x0d13` = `var_promptbuf` (reached by the shell command `bcos`, or by powering on with drive A
    empty); TextEd input → `0xa010`; calc input → `0xf004`.
*   The session `ls`, `b:`, `texted`, `q`, `calc`, `1+2`, `q`, `exit` through a minimal
    `NeedInput` environment with 5,000-instruction slices took ≈ 2 s; `exit` halts (`KIL`).
*   Hot swap at `A>`: `ls b:` (utils: `TEXTED  .PRG` …) → insert `work.bdd` in B → `ls b:` prints
    `listing files of drive B:` and its free line with no `TEXTED  .PRG` → insert `bcc.bdd` in A → `ls`
    lists `BCC     .PRG`, `BLINK   .PRG`. No reset needed. (`ls` pads names to 8 characters,
    `e2e_harness.ls_line`; `ls -a` also shows system files such as `BDOS    .SYS`.)
*   bdos `exit` halts (`bdos_halt`, `KIL`) before reaching `eject()`; only the `bcos` command path
    (return to the monitor) issues the software `EJECT`.
*   Adding `.global readstr_loop` to `bcoslib.basm` (temp copy, `bcos_rom.build`): `bcos_v1_2_0.b81`
    is byte-identical; `bcos.map` gains `0x042e label readstr_loop`.

**`WebEnvironment`** (subclass of `Environment`, file calls inherited): `media_prompts = False`;
debug off, `log` silent; a type-ahead queue of machine bytes; an output byte buffer. `get_char`:
pops the next byte (as a one-character string, as the keyboard expects) or raises `NeedInput` when the
queue is empty. `get_string` raises `AssertionError` with the prompt (unreachable in host mode).
`write_char` appends the byte (`& 0xff`). `NeedInput` derives from `BaseException` so
`run_next_opcode` (which catches `Exception`, prints a stack dump and re-raises) lets it pass silently.

**`WebMachine` construction (power-on)**: builds `Bc64` with the `WebEnvironment` (no trace, the
optional random seed), loads the ROM, writes the top `KIL`, inserts the given discs (A, B; each
optional) and the optional cassette. Takes the two bcOS addresses — `readstr_loop` and the monitor
buffer `var_promptbuf` — as required arguments; the shell buffer `0x0dd2` is a module constant
(`BDIO_CMDPROMPTADDR`, documented memory map). Exposes the `Bc64` and the environment as attributes
(tests, later tool windows). A module-level helper reads both addresses from a `bcos.map` file and
fails with a clear error naming a missing label; tests and later `make_web.py` (#278) use it, so
nothing is hard-coded twice.

**`step(n)`** (`n` ≥ 1, else `ValueError`): runs `Bc64.run(n)`.
*   returns `("halted", out)` on every clean CPU stop — `KIL`, and the stops that set the same CPU
    stop flag without `KIL` (empty-stack `RET`, a stack access outside memory), i.e. whenever
    `Bc64.run` reports a halt — and again, with no new output, on every later call;
*   `("running", out)` when the slice ended without a halt;
*   on `NeedInput`: check that the instruction at `PC` − 1 is an `IN` whose port, **as that `IN`
    resolved it**, is `0` — immediate form: its 4-bit port; register form: the register's value with
    the registers as the `IN` saw them, so the check is made before the rewind (with `PC` as the port
    register, the `IN` used the advanced `PC`, not the rewound one); then rewind `PC` by one byte
    through the CPU's own PC adjust so the fetch byte is consistent. If the check fails raise a `RuntimeError` naming the PC (a device broke the rule; fail loudly, D-5);
    otherwise return `("wait", out)`;
*   `out` is the drained output buffer (bytes) of the slice. Any other exception propagates unchanged
    (the worker's crash panel, #270); the bytes printed before it stay in the buffer and a public
    `drain()` returns them.
*   The machine remembers the last status; it is the input of `at_prompt()`.

**Why the rewind is exact** (record in E19): `op_IN` advances PC once before calling the device and
writes no register before the read; `TerminalKeyboard.read_byte` has no state; `NeedInput` is raised
only by `get_char`. Re-executing the `IN` when a key is queued therefore equals a blocking read.
Any future device that asks the host for input breaks this and must not exist.

**`type_keys(data)`** (bytes-like; host keys → machine bytes appended to the type-ahead):
*   `0x20–0x7e` as is; Tab `0x09` as is;
*   CR → `0x0d`; LF → `0x0d` unless the previous host byte was CR (CR LF = one `0x0d`); the
    "previous was CR" state carries across calls, so keys fed one byte per call fold like a paste;
*   `0x7f` and `0x08` → `0x08`;
*   escape sequences dropped: `ESC [` + parameter/intermediate bytes (`0x20–0x3f`) + one final byte
    (`0x40–0x7e`); `ESC O` + one byte; string sequences — `ESC ]` (OSC), `ESC P` (DCS), `ESC X`,
    `ESC ^`, `ESC _` — up to and including their terminator `BEL` (`0x07`) or `ESC \` (ST), or to the end
    of the data when unterminated; `ESC` + any other byte; a lone `ESC` at the end of the data.
    Printable text before and after a sequence passes unchanged.
    Escape parsing does not carry across calls (xterm delivers a sequence in one event);
*   every other control byte (`0x00–0x1f` not listed above) and every byte ≥ `0x80` is dropped.

**`at_prompt()`** → `"shell"` / `"monitor"` / `None`. Non-`None` only when all hold: the last
`step` returned `"wait"` (no step since; `type_keys` does not change it), `PC` equals the passed-in
`readstr_loop`, the two stack frames above `READSTR`'s `CI` frame are push frames (tag `0x10`) inside
memory, and the saved buffer start (`DS`:`DI` from those frames) is `0x0dd2` → `"shell"`, or
`var_promptbuf` → `"monitor"`. Anything else → `None` (running, halted, TextEd, calc, any program
input). The monitor's `w`/`x` data lines also read into `var_promptbuf` and count as `"monitor"`
(no disc or tape operation is in progress there; accepted, D-4).

**`insert_disc(drive, path)` / `insert_tape(path)`**: raise the module's not-at-prompt exception (a
`RuntimeError` subclass) when `at_prompt()` is `None`; otherwise delegate to
`FloppyDriveV1.insert(drive, path)` / `TapeRecorder.insert(path)` (`None` = eject; a bad drive letter
keeps the device's `ValueError`). Power-on media in the constructor do not go through this check.

---

## 3. Key Decisions & Assumptions

*   **D-1 (module shape)**: everything lives in `src/bc64/bc64_web.py`, stdlib only, importable as
    `from bc64 import bc64_web` from `src/` (flat imports) and under Pyodide. `Bc64`, the devices and the
    CPU are not changed.
*   **D-2 (test placement; AC 6 deviation, flagged in the PR)**: `src/bc64/tests/test_web.py`
    (emulator suite, `--group unit`) holds every check that needs no build: key map, step statuses,
    the rewind and its guard on small hand-made programs (both `IN` forms), `at_prompt` on a synthetic
    `READSTR`-shaped routine at passed-in addresses, `insert_*` raising/allowed, the map reader, `get_string`
    never reached, `NeedInput` passing through quietly. The checks that boot the real ROM and discs
    (AC 1, AC 2, AC 3 in TextEd/calc/monitor, AC 4 over a long session) go into
    `src/tests/test_e2e_web.py`, registered in `MODULE_AREA` as area `bdos` (its fixtures are TextEd, calc and the
    disc manifests, which trigger `bdos`; every rule that triggers `emulator` triggers all areas); not added to
    `HAPPY` or `SLOW`. Reason: the unit group never builds and CI's `unit` job has no ROM or discs, so a
    booting test in `test_web.py` would fail or be skipped there. A test-local build inside `test_web.py` (plan review) was weighed and rejected: unlike
    `test_bcos_rom.py`, which builds only the ROM, these checks need `os.bdd`, `utils.bdd`, `work.bdd`
    and `bcc.bdd`, i.e. the whole pipeline including the bdos programs and the BCC/BLINK toolchain
    (≈ 28 s measured for `buildos`+`buildtools`+`buildapps`+`makedisc`), which would duplicate the
    pipeline inside a unit test and slow the CI `unit` job that must stay fast. The AC text is therefore
    not met literally; this stays an explicit AC 6 deviation for the owner, reported in the PR.
*   **D-3 (`readstr_loop` exported)**: add `.global readstr_loop` next to `.global readstr` in
    `bcoslib.basm` (CRLF, ≤ 80 chars), so the address comes from `bcos.map` as doc 09 and the issue
    require. The ROM bytes must stay identical (check with `cmp` before/after).
*   **D-4 (monitor sub-prompts)**: `w`/`x` data entry in the monitor reports `"monitor"`; it is a
    safe point (no file or tape open). Not distinguished.
*   **D-5 (runtime guard)**: besides the AC 4 test, `step` checks on every `NeedInput` that the
    rewound instruction is an `IN` from port 0 and raises otherwise. Cheap (only on waits) and turns a
    future rule break into a visible error instead of a corrupted session.
*   **D-6 (AC 1 session)**: `os.bdd` in A, `utils.bdd` in B, keys `ls`, `b:`, `texted`, `q`, `exit`
    (LF line endings in the scripted input); the same random seed in both runs; each run on its own
    temp copies; the scripted run in-process through `Bc64` + `ScriptedEnvironment` (`disk_a`/`disk_b`,
    a byte stream as input, console echo suppressed), not through `bc64.py` (no `bc64.dmp`).
*   **D-7 (no `tape_dir`)**: `WebEnvironment` takes no tape directory; media paths are used as given
    (E18).
*   **D-8 (type-ahead cap)**: not in `WebMachine`; the page caps pastes (#279).
*   **D-9 (AC 6 suite)**: per the owner rule (2026-12-09) verification runs `--group unit`,
    `--group e2e --changed origin/master --tier quick` and the two new modules whole — never the full
    suite. Flagged in the PR together with D-2.
*   **D-10 (decision id)**: record as **E19** "Only the keyboard may defer host input; the web machine
    re-executes the `IN`" (last id on origin/master ccab269 is E18). If master gains E19 first,
    renumber.
*   **D-11**: Size log skipped: estimated code-length change ≤ 2 % (estimate: 0 % — host-side Python
    only; the bcOS edit adds a symbol, ROM bytes identical; no BC64 program changes).
*   **Assumption A-1 (closed, conservative)**: control bytes not named in doc 09 §3.4 (e.g. Ctrl-C
    `0x03`) are dropped rather than passed; doc 09 lists only printable ASCII, Enter, Backspace and Tab
    as passing, and `READSTR` would otherwise store them as characters.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `step` statuses | `"running"`, `"halted"`, `"wait"` + output bytes | doc 09 §3.2/§3.3 | `WebMachine.step` |
| Rewind | PC − 1 via the CPU's PC adjust (fetch byte refreshed) | `op_IN` advances PC once before the read | `WebMachine.step` |
| `NeedInput` base | `BaseException` | passes `run_next_opcode`'s `except Exception` quietly | `bc64_web.py` |
| Shell buffer | `0x0dd2` module constant | `BDIO_CMDPROMPTADDR`, documented memory map | `bc64_web.py` |
| `readstr_loop`, monitor buffer | required constructor arguments, values from `bcos.map` (today `0x042e`, `0x0d13`; never hard-coded) | issue scope; #278 reads the same map | `WebMachine.__init__`, map reader |
| Media change outside a prompt | not-at-prompt exception (`RuntimeError` subclass) | doc 09 §3.2 | `insert_disc`, `insert_tape` |
| Key map | §2.4 table; CR state across calls, escape state per call | doc 09 §3.4, A-1 | `type_keys` |
| Decision id | E19 | next free on master | `design-decisions.md` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `bc64_web.py` core: `NeedInput`, `WebEnvironment`, `WebMachine.step` with rewind and guard, `type_keys` (+ unit tests) | — | `Medium` |
| `T2` | `at_prompt()`, `insert_disc`/`insert_tape`, map reader, export `readstr_loop` (+ unit tests) | `T1` | `Medium` |
| `T3` | e2e module `test_e2e_web.py`: equivalence, hot swap, real prompts, rewind guard | `T2` | `Medium` |
| `T4` | Decision E19 and docs | `T3` | `Low` |

**Commands every coding agent runs** (from the repo root, never `git stash`, never the full suite):
*   `python3 run_tests.py --group unit < /dev/null` (includes `bc64/tests/test_web.py`, `src/tests/test_bcos_rom.py`, `src/tests/test_areas.py`);
*   the new modules whole: `cd src && python3 -m unittest bc64.tests.test_web -v` and (T3 on) `cd src && python3 -m unittest tests.test_e2e_web -v` — the e2e one needs the built outputs: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` first (a fresh worktree has no ROM or discs);
*   at the end of T3: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` (it builds first; `src/bc64/*` selects every area).

### T1 — `bc64_web.py` core: environment, step, rewind, key map

*   **Goal**: a `WebMachine` that runs in slices, stops in `"wait"` with PC on the keyboard `IN` when no
    key is queued, resumes exactly when keys are typed, and maps host keys to machine bytes.
*   **Depends on**: —
*   **Complexity**: Medium
*   **Pointers**: new `src/bc64/bc64_web.py`; `src/bc64/bc64_machine.py` (`Bc64`, `import_rom`);
    `src/bc64/bc64_env.py`; `src/bc64/bc8183_cpu.py` (`op_IN`, `run_next_opcode`, `inc_pc`);
    `src/bc8183_isa.py` (`OP_IN`, `IN_REGISTER`); new `src/bc64/tests/test_web.py`.
*   **Definition of Done**: §2.4 `WebEnvironment`, construction (power-on with discs/cassette/seed and
    the two addresses stored), `step` (all three statuses, halted is sticky, `n` < 1 → `ValueError`,
    exceptions propagate with output kept for `drain()`), the rewind and the D-5 guard, and `type_keys`
    are implemented; stdlib only; no change to any existing module; unit group passes.
*   **Tests expected** (unit, `test_web.py`, no ROM/disc needed — tiny programs written into memory
    or a temp ROM file):
    *   a program that reads the keyboard with no key queued stops in `"wait"`, PC on the `IN`
        (immediate and register-port forms, including the register form with `PC` as the port register —
        the guard must use the port the `IN` actually read), registers other than PC unchanged; typing a key and
        stepping again stores that key as a blocking read would; output drained per slice;
    *   a `KIL` gives `"halted"`, and so does an empty-stack `RET` (no `KIL` executed); halted repeats on
        the next call; a slice limit gives `"running"`;
    *   results are independent of slice sizes (same output and registers for slice size 1 and large);
    *   `get_string` is never called in host mode; `NeedInput` produces no "exception at" print;
    *   the guard: a fake device on another port that raises `NeedInput` makes `step` raise;
    *   key map: CR, LF, CR LF (also split across two calls) → one `0x0d`; `0x7f`/`0x08` → `0x08`; Tab kept;
        arrow/function-key sequences (`ESC [ A`, `ESC [ 1 5 ~`, `ESC O P`), OSC/DCS strings ending in `BEL`
        or `ESC \` (printable text around them kept), Alt+key, lone ESC,
        other control bytes and bytes ≥ `0x80` dropped; printable text unchanged.
*   **Tests to modify**: None

### T2 — `at_prompt()`, media changes at the prompt, `readstr_loop` in `bcos.map`

*   **Goal**: the machine reports whether it waits at the shell or monitor command prompt, and
    disc/tape changes are allowed only then; the bcOS label it relies on is in `bcos.map`.
*   **Depends on**: T1
*   **Complexity**: Medium
*   **Pointers**: `src/bc64/bc64_web.py`; `src/bc81asmc/bcOS/bcoslib.basm` (`readstr`, `.global`
    block; CRLF; ≤ 80 chars); `src/bcos_rom.py` (build to a temp copy); `src/tests/test_bcos_rom.py`
    (`test_map_has_the_labels_tests_read` shows the pattern); `src/bdos/bdioh.h`
    (`BDIO_CMDPROMPTADDR`); `src/bc64/tests/test_web.py`.
*   **Definition of Done**: §2.4 `at_prompt`, `insert_disc`, `insert_tape`, the not-at-prompt
    exception and the map reader implemented; `.global readstr_loop` added and the ROM is
    byte-identical before/after (`cmp` of `bcos_v1_2_0.b81` after `python3 bcos_rom.py` in `src/`),
    `bcos.map` lists `readstr_loop`; unit group passes.
*   **Tests expected**:
    *   unit (`test_web.py`, synthetic): a small routine shaped like `READSTR` (three pushes, then the
        `IN`) at chosen addresses, called with a buffer equal to the shell constant → `"shell"`, also
        after some keys were consumed (live DS:DI moved); with the monitor buffer → `"monitor"`; another
        buffer → `None`; not waiting (after a `"running"` or `"halted"` step, before the first step)
        → `None`; PC elsewhere → `None`; damaged frame tags → `None`; `insert_disc`/`insert_tape` raise
        when `None` and reach the floppy/tape (`None` ejects) at a prompt; map reader returns both
        addresses from a sample map text/file and names a missing label in its error;
    *   unit (`src/tests/test_bcos_rom.py`, new test method only): the built map has `readstr_loop`,
        and it addresses an `IN` from port 0 inside `readstr`.
*   **Tests to modify**: None

### T3 — e2e: equivalence, hot swap, real prompts, rewind guard

*   **Goal**: prove on the booted system (built ROM + discs) every AC that needs it.
*   **Depends on**: T2
*   **Complexity**: Medium
*   **Pointers**: new `src/tests/test_e2e_web.py`; `src/tests/e2e_areas.py` (`MODULE_AREA` row
    `"test_e2e_web": "bdos"`; not in `HAPPY`/`SLOW`); `src/tests/e2e_harness.py` (`ROM`,
    `OS_DISK`, `UTILS_DISK`, `SRC`); built `src/bcc.bdd`, `src/work.bdd`; `bcos.map` via the T2 reader.
*   **Definition of Done**: the module passes on a fresh build; total runtime in the tens of seconds;
    `src/tests/test_areas.py` passes with the new mapping; every disc used is a temp copy (no file in
    `src/` changes, no `cpudebug.log`, no `bc64.dmp`).
*   **Tests expected** (e2e, marker checks — no goldens, no count pins, no doc parsing):
    *   **AC 1 equivalence** (D-6): the scripted run and the `WebMachine` run (seeded random slice sizes
        from 1 instruction up, one key per `"wait"`) give identical printer output and identical final
        A and B images; the slice-size seed is in the failure message;
    *   **AC 2 hot swap**: boot, `ls b:` shows the `TEXTED  .PRG` row; at `A>` insert `work.bdd` in B:
        `ls -a b:` lists drive B successfully with a positive marker from `work.bdd` (its `BDOS    .SYS`
        row) and no `TEXTED  .PRG`; insert `bcc.bdd` in A, `ls` shows `BCC     .PRG`; no reset between.
        Markers are written as `ls` prints them (names padded to 8, or built with `e2e_harness.ls_line`);
    *   **AC 3 `at_prompt`**: `"shell"` at `A>` and at `A>` with unsent typed characters; `"monitor"`
        at the bcOS `>` (via the `bcos` command, or power-on with A empty); `None` during a
        `"running"` slice of `ls`, at TextEd's prompt and at calc's prompt; `insert_disc` raises there;
    *   **AC 4 rewind guard**: over a long session (the AC 1 session plus `calc`) with random slices,
        an instrumented `WebEnvironment` records no `get_string` call, and at every `NeedInput` the
        instruction is an `IN` from port 0 and all registers except PC equal their values before that
        instruction.
*   **Tests to modify**: None

### T4 — Decision E19 and docs

*   **Goal**: the "only the keyboard may defer" rule and the web machine are documented.
*   **Depends on**: T3
*   **Complexity**: Low
*   **Pointers**: `docs/specs/memory/design-decisions.md` (after E18, same Purpose / Rationale / Usage /
    Trade-offs format; link G8 and E18); `docs/01-emulator.md` ("Port 0x0: terminal keyboard"; a short
    "Web machine (`bc64_web.py`)" subsection; the e2e module table row for `test_e2e_web.py`);
    `docs/04-bcos.md` (`readstr_loop` exported for host prompt detection); `src/bc64/CLAUDE.md`
    (file list + the rule).
*   **Definition of Done**: E19 states: only the keyboard may defer host input, by raising
    `NeedInput` from `get_char`; it has no device state and `IN` writes no register before the read, so
    the web machine rewinds PC and re-executes the `IN`; every other host interaction must complete
    synchronously (media come from the host, E18); the guard (test + runtime check); prompt detection
    (PC = `readstr_loop`, saved buffer `0x0dd2` / `var_promptbuf`, addresses from `bcos.map`); media
    changes only at a prompt. `docs/01-emulator.md` carries the rule and the `WebMachine` API (statuses,
    key map, `at_prompt`, `insert_*`); no other decision edited; the "How to build and run the web
    console" section stays for #6.
*   **Tests expected**: none (docs only; no tests pinned to docs).
*   **Tests to modify**: None

---

## 5. Verification

*   `python3 run_tests.py --group unit < /dev/null` — green (includes `test_web.py`, `test_bcos_rom.py`, `test_areas.py`).
*   `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, then `cd src && python3 -m unittest bc64.tests.test_web tests.test_e2e_web -v` — green, the e2e module in tens of seconds.
*   `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` — green (console unchanged: goldens and smoke transcript untouched).
*   ROM unchanged: `bcos_v1_2_0.b81` equal before and after the `.global` edit; `bcos.map` has `readstr_loop`.
*   `git status` clean after the build and the tests; no existing test changed (`test-guard.sh`).
*   PR text flags D-2 and D-9 (AC 6 deviations).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer source | N/A | Internal story |
| Evidence sources reproducible | N/A | Internal story |
| Directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 closed conservatively (unattended rule), not a correctness blocker |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1→T2→T3→T4 sequential (same module; T4 documents T3's module) |
| Required infra reflected (toggle, bicep) | N/A | no toggle, no infrastructure |
| AC mapped | Yes | AC1 → T3; AC2 → T3; AC3 → T2 (unit) + T3; AC4 → T1 (unit) + T3; AC5 → T1; AC6 → D-2/D-9 + §5; decision/doc scope → T4 |
| Decision id checked on origin/master | Yes | ccab269: last E18 → E19 |
| Tests to modify searched | Yes | grep of `src/bc64/tests`, `src/tests` (`test_bcos_rom`, `test_areas`, `test_check_memory_map`): nothing asserts the absence of `readstr_loop` or a fixed `MODULE_AREA` size; None listed |

**Self-review note**: The spike confirmed the prompt-detection model (PC 0x042e, saved buffers
0x0dd2 / 0x0d13 / 0xa010 / 0xf004) and the hot swap on the real build, so the e2e checks are on known
ground. Two gaps between the issue and the repo were closed by decisions rather than left open:
`readstr_loop` is not in `bcos.map` today (D-3: export it, ROM byte-identical, verified), and booting
tests cannot run in the unit suite (D-2: they go to an e2e module) — both must be flagged in the PR as
AC 6 / scope deviations. Cross-family review: 8 accepted, 1 rejected. Take extra care with the rewind (use the CPU's PC adjust so the fetch byte is
refreshed), with the stack-frame reading at the top of memory, and with keeping the e2e module fast.

A1 (verifier, AC 6 test placement) re-judged against the live code and rejected: D-2 already routes the split to the owner through the PR; no cheap literal placement exists (see §7). Status stays `FINAL`.

---

## 7. Amendment Log

| Rev | Request (kind) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | Resolve AC 6 test placement: owner approval for the split, or the booted checks in `src/bc64/tests/test_web.py` (uncovered-AC, verifier) | **Rejected** — the plan already handles it: D-2 is an explicit AC 6 deviation reported in the PR (§5), which is the route for owner sign-off; an unattended run cannot obtain it earlier. It is a test-placement wording gap, not a behaviour gap: every AC 1–5 behaviour is tested (`test_web.py` unit checks + `src/tests/test_e2e_web.py`, 4 tests, ≈ 8 s). Re-checked live: the CI `unit` job (`.github/workflows/tests.yml`) has no build step and `run_tests.py --group unit` never builds; the booted checks need the ROM plus `os.bdd`/`utils.bdd`/`work.bdd`/`bcc.bdd`, i.e. the whole pipeline (≈ 28 s), unlike `test_bcos_rom.py` which builds only the ROM. Cheap alternatives weighed: booted tests in `test_web.py` skipped when unbuilt would always skip in the `unit` job and never run in the e2e job (it collects only `tests/test_e2e_*.py`), losing coverage; a ROM-only boot in `test_web.py` would cover at most the monitor prompt and leave AC 1/2/3 (TextEd, calc) out, so the deviation would remain. | Plan Revision A0 → A1; §6 self-review note; this row. No task, decision or `Tests to modify` change. |

