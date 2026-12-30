# bc64-2: the emulator

Part of the [bc64-2 analysis](README.md). The machine it has to emulate is [01-machine.md](01-machine.md); this page is
about the Python program: speed, how one emulator runs two machine generations, the new devices' host side,
debugging, the web console and the tests.

## Where it stands

- `src/bc64.py` (console front end) and the package `src/bc64/`: `bc64_machine.py` (the machine), `bc818x_cpu.py` (the
  CPU), `bc64_mem.py`, `bc64_io.py` (six devices), `bc64_env.py` (host abstraction: console, scripted, files) and
  `bc64_web.py` (the browser machine: slices, the keyboard rewind, media at a prompt). The encoding lives once in
  `src/bc818x_isa.py` (G14). Reference: [01-emulator.md](../01-emulator.md).
- It is pure Python with no dependency (G10), and runs unchanged under Pyodide in a module Web Worker (G19,
  [08-web-console.md](../08-web-console.md)).
- **Speed: about 1.3 M instructions/s natively and 0.6–0.65 M in Chrome**
  since the performance pass (#303); the same runs gave about 0.25–0.27 M natively and 0.13 M in Chrome before it. The design and the measurements are in [01-emulator.md, Performance](../01-emulator.md#performance).
- **Tests:** the emulator suite (`src/bc64/tests/`, `src/tests/`), byte-exact e2e goldens of booted sessions in six areas,
  happy / quick / full tiers (G13). A full e2e run is about 8 minutes on 12 CPUs, the full suite about 50 minutes when every
  area runs.
- **Host interaction rules:** every host access goes through `Environment` (E2); media are chosen by the host (E18); only
  the keyboard may defer, and the web machine rewinds the `IN` (E19).

## Why the emulator is the first thing bc64-2 touches

Everything else in bc64-2 is built and tested *on* this emulator, and three of the proposals make it slower:

- new devices that do work per instruction or per frame (a timer driven by emulated time, a video card that renders,
  a serial FIFO);
- longer sessions: full-screen programs redraw the screen, games run continuously instead of waiting at `READSTR`;
- the toolchain on the machine is already at its limit: compiling `texted.b` was 362 M instructions, 880 s natively
  (measured in #108, before the bc8186 and #303) and about twice that in the browser.

So the deferred performance pass stopped being optional; it is done (#303). The *feel* of the machine does not need a slow
emulator: it can run the machine at a fixed emulated speed when the user wants (see [Speed control](#4-speed-control)).

## Proposals

### 1. A performance pass (prerequisite)

**Done (#303, PR #336).** All six rows below are built, in one PR (a flagged deviation from "one change per PR"), each
measured alone; what each gave and what the story gave in total is in
[01-emulator.md](../01-emulator.md#performance). The proposal as written:

Target: **a stretch goal of 5–10× natively** (2.5–5 M instructions/s), without changing the public classes the tests
use. The browser (Pyodide, about half the native speed) is measured separately, and neither number gates any later phase:
the screen and the CPU work start without it. Every measurement records, for the same workloads (the `texted.b`
compile, the `BDOS.SYS` link, a game loop), the **guest instructions**, the native and browser **wall time** and the
input latency, so that a gain in the emulator is never confused with a gain from the bc8186 (which saves guest
instructions). Changes to the fetch path are tested against PC wrap at `0xffff`, faults and the keyboard rewind, not only
the transcripts.

| Change | Expected gain | Risk |
|---|---|---|
| registers as plain ints in one list; `Register` objects become thin views for the tests | large: removes most method calls | the tests that poke `Register` objects need the view to stay |
| `F` as one int with bit operations (the flag objects become properties) | medium; #200 did part of it | none beyond the above |
| decode by the **full first byte**: a 256-entry table of bound handlers, built from `bc818x_isa.py` | medium | table built at start-up; one source of truth stays |
| `fetch` inlined into the handlers (read `mem[pc]` directly, `pc += n` once) | medium | every handler touched once |
| tracing out of the hot loop: a separate `run_traced` loop | small natively, large when tracing | two loops to keep in step (share the handlers) |
| device dispatch by a 16-entry list instead of a lookup | small | none |

Method: profile first (`cProfile` on a `texted` compile and on an e2e session), change one row at a time, keep the
emulator suite and the e2e goldens green after each (the output must be byte-identical), and record instructions/s
before and after in `docs/01-emulator.md`. A JIT, Cython or a rewrite in another language are **out** (G10): the
emulator must stay one readable Python source that runs in Pyodide.

A faster emulator also pays back immediately: the e2e tiers get shorter, and the web console feels better.

### 2. Machine profiles: one emulator, two generations

G9 freezes each generation as a release. bc64-2 is a superset (see [01-machine.md](01-machine.md#principles-for-bc64-2)),
so one emulator runs all three [profiles](../01-emulator.md#machine-profiles):

- `MACHINES` specifies the CPU and bank count. `--machine bc64` (bc8183) and `--machine bc64+`
  (bc8186, default since #301) use flat RAM. `--machine bc128` (#305) pairs the bc8186 with eight
  16 KB banks. The [chip](../01-emulator.md#memory-bus-chip) on ports `0x6` and `0x4` remaps the
  same 64 KB window used by the CPU and floppy DMA.
- The ISA module gains feature tags per instruction form (`bc8183`, `bc8186`), so the CPU's decode table, the assembler
  (`--cpu bc8186`) and BASM's encoder table all filter by the same tags.
- `WebMachine` accepts a profile in Python. A web console selector remains a proposal.
- Since #301 the web console and e2e suite follow the default profile, which owns the goldens.
  All three run the ROM and boot loader. The current system disc needs a bc8186 (`bc64+` or `bc128`).

### 3. Host side of the new devices

Each new device follows E2 (host access only through `Environment`) and E5 (explicit state machines):

| Device | Console front end | Scripted / headless (tests) | Web console |
|---|---|---|---|
| keyboard status, extended keys (port `0x9`) | raw `getch` + a non-blocking check (`select` on POSIX, `msvcrt.kbhit` on Windows); escape sequences decoded to `0x80`–`0x9f`, including fragmented ones | keys from the script with **timestamps in emulated instructions**, so a timed test is reproducible; "no key" between them | xterm `onData`; arrows mapped instead of dropped; paste and key repeat feed the same queue |
| screen mode (display port `0xa`) and its control codes | one guest screen model (80 × 25 cells and attributes) rendered as ANSI | in paper mode `--output` is the raw machine bytes as today; in screen mode a `--screen` dump renders the cells and attributes for cell goldens | the paper view (with its own scrollback) switches to a fixed 80 × 25 screen and back; a browser test covers both switches |
| tick timer | a readable counter from emulated instructions, never from the host clock | same: deterministic | same: identical under any slice size |
| serial port | TCP (listen/connect), a named pipe, or a file | an in-process loopback and replay of a recorded session | `BroadcastChannel` between tabs, or a WebSocket relay; incoming bytes are timestamped in emulated time, so slice sizes do not change what the guest sees |
| RAM disc / banks | memory only | memory only; an option to load and dump images | memory; download like a disc |
| video card | text mode in the terminal; graphics modes not shown (or a PNG screenshot option) | `--screen` dump and PNG snapshots for golden tests | `<canvas>` next to or instead of xterm |
| sound | bell or silent | silent; the tone commands can be logged | Web Audio |

Two rules keep the web console working (E19): only the blocking keyboard `IN` may defer; every new device must answer
synchronously. Hence no "wait for tick" instruction in the first step: a program polls the counter. The serial port's
receive side is a FIFO filled by the host, each byte released at its emulated arrival time, never a blocking read.

### 4. Speed control

With a faster emulator the machine can run too fast to feel like an 8-bit machine, and games written on one
host behave differently on another. Proposal:

- an emulated clock rate (for example 0.5 M "instructions per emulated second") that drives the tick timer and the
  serial baud rate, independent of the host;
- a `--speed` option (`max` or a factor) for the console, and a speed menu in the web console; `max` for tests and
  compiles;
- the web worker sizes its slices from the emulated rate instead of only from wall time.

This keeps E6's intent ("feels like a slow 8-bit machine") as a setting rather than as a property of slow code.

### 5. Debugging

**Owner, 2026-12-15: not planned.** No disassembler, monitor, debugger or profiler is built in bc64+ or BC128;
the items below are kept as a description only. Snapshots (5) can return on their own if the e2e time asks for them.

Exception (owner, 2026-12-29): #271, the CPU window of the web console, is built for this one issue, because the owner asked for its delivery after the cut. It shows the registers, the flags and one decoded instruction, and has Step and Run to address. The cut itself stands for everything else.

The debugging story is scattered today: an all-or-nothing `cpudebug.log`, `bc64.dmp` on exit, the planned web tool
windows (#270–#273) and the planned disassembler (#178). bc64-2 adds `brk` and banked memory, which make it worse
without a debugger. Proposal, in order:

1. **The disassembler #178**, built on the ISA table, used by everything below.
2. **A ring-buffer trace**: the last N instructions (default 10,000), dumped with labels from the `.map` files on a
   fault, a `KIL`, a `brk` with no handler or on request. It replaces the gigabyte `cpudebug.log`.
3. **A monitor in the emulator** (console: a hotkey or `--debug`; web: the tool windows): registers, memory with the
   memory-map regions marked, breakpoints at addresses or labels, single step, step over a `cal`, run to `ret`, watch a
   memory cell, and the bank mapping. One Python implementation, two front ends.
4. **A profiler**: instructions per routine (by the `.map`), the basis of the "measure first" step of the CPU work
   ([01-machine.md](01-machine.md#measure-first)) and of the compiler speed work.
5. **Snapshots**: save and restore the whole machine state (memory, registers, devices, media names) to a file. It gives
   fast e2e tests (boot once, snapshot at `A>`, start every test from it), "save state" in the web console, and
   reproducible bug reports.

### 6. Web console

The web console is delivered (#6, #295). bc64-2 adds:

- the device rows of the table above (a canvas for the video card, the keyboard mapping, the serial link between tabs);
- the machine selector (bc64 / bc64-2);
- snapshots as "save / restore machine" and in IDBFS (#266);
- the open polish issues (#264–#269, #289) stay as they are; they do not depend on bc64-2.

Only Chrome is supported (owner, 2026-12-10). Nothing in bc64-2 needs more than the APIs already used, plus `<canvas>`,
Web Audio and `BroadcastChannel`, which Chrome has.

### 7. Tests

- **Golden screens.** Terminal-mode and video programs need goldens of what the *screen* shows, not only of the byte
  stream: a screen model in the emulator (80 × 25 cells and attributes) that applies the control codes, with a
  text dump. The byte-stream goldens stay for everything else.
- **Snapshots** (5 above, if they return) cut the e2e time: today every e2e module boots the machine.
- **ISA agreement tests** extend to the new forms with their feature tags: CPU, `bc81asmc` and BASM's encoder all use
  the same table.
- **Profile tests**: the happy tier checks the clean stop on a bc8186 instruction on `bc64`. It compares
  printer bytes and memory dumps on `bc64+` and `bc128` for the monitor and smoke sessions, and
  checks that boot through `exit` takes the same instruction count.

## Order

1. Machine profiles and ISA feature tags (before the first new instruction or device lands).
2. The performance pass (it does not change behaviour and every later step benefits).
3. The host side of each device, in the order [01-machine.md](01-machine.md#summary-what-to-build-in-order) lists them.
4. Speed control, when the first real-time game exists.

## Risks

| Risk | Mitigation |
|---|---|
| The performance pass changes behaviour subtly (flags, wrap-around) | byte-identical e2e goldens and the CPU unit tests after every step; one change per PR |
| Extra profiles increase CI time | PRs run the profile comparisons in the happy tier. Only nightly and manual runs add the full `bc128` matrix alongside `bc64+` |
| New devices break the web console's single-threaded model | the E19 rule: only the keyboard defers; review every device against it |
| Determinism lost to host time (timers, serial) | ticks and baud rate from emulated instructions; host time only for the RTC |
| Pyodide gets slower relative to native with bigger code | measure in Chrome after each step, as the spike #263 did |
