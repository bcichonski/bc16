# Interactive web console (#6): technical design, UX and delivery (analysis, 2026-12-09)

Issue #6 asks for the BC64 in a web browser: open a link, boot bdos, use the shell and run
TextEd and the game, with nothing to install. This page works out how to build it. It is based
on reading the emulator (`src/bc64.py`, `src/bc64/`), bcOS's keyboard routine and the build and
release pipeline, and on one measured headless boot (below). Nothing here is implemented yet.

**In short:** run the existing Python emulator under **Pyodide** in a **Web Worker**. Drive it
in **time slices** with `Bc64.run(N)`. When the machine reads a key and none is queued, a new
`WebEnvironment` raises `NeedInput`; the slice loop rewinds the `IN` instruction by one byte and
the worker sleeps until a key arrives. This needs no `SharedArrayBuffer` and no special HTTP
headers, so the page can be served by GitHub Pages. The terminal is **xterm.js** at 80 columns.

**Media are handled by the host, not by prompts.** The console's `Disk A name:` and tape-name
prompts are only the console's way of choosing a medium. In the web console a switch turns them
off: the page inserts and ejects discs and tapes itself (the drive panel) **without restarting
the machine**, like swapping a floppy or a cassette on real hardware, but **only while the machine
waits at a command prompt** (the bdos shell `A>` or the bcOS monitor `>`). The machine always
powers on with `os.bdd` in A. The keyboard is the only input the machine ever waits for. The discs live in the Pyodide file system
for the session, and you can download and upload them. Debug views such as a CPU window, a memory
view or an FDD view are **extensions** for later (section 4.7).

## 1. Where things stand

| Precondition from the issue | Status |
|---|---|
| #3 headless mode, `Environment` split | **done**: `ScriptedEnvironment` in `src/bc64/bc64_env.py` answers disk prompts from options and reads keys from a stream |
| #1 TextEd, #2 game | **done**: TextEd v1.2 and `theodore` v1.1 are on `utils.bdd` |

Some names in the issue have changed. The default session is now **two discs**: `os.bdd` in A
and `utils.bdd` in B (README, "Running it"). TextEd, `calc` and `theodore` are on `utils.bdd`. The
release also ships `bcc.bdd`, `basm.bdd` and `work.bdd` (D16, #129). The ROM and discs are build
outputs and are never committed (G12), so the site has to be built by CI, just as the release zip
is.

### How the emulator talks to its host

Everything the machine needs from the outside goes through one `Environment` object:

| Call | Caller | When | Blocks? |
|---|---|---|---|
| `get_char()` | `TerminalKeyboard.read_byte` (port 0x0) | every `IN` from port 0 | **yes**, until a key is pressed |
| `get_string(prompt)` | `FloppyDriveV1.check` | first access to a drive with no image: `Disk A name:` | yes, one line |
| `get_string(prompt)` | `TapeRecorder.set_state` | opening a tape: `Type name of the tape to read/write:` | yes, one line |
| `write_char(byte)` | `TerminalPrinter.write_byte` (port 0x1) | every printed byte | no |
| `open_file_*`, `read_*`, `write_*`, `move_file_handle`, `file_exists`, `close_file` | floppy, tape, ROM load | disc and tape I/O | no |
| `log(msg)` | devices | debug only | no |

The keyboard is the hard part. On the real machine (and in the emulator) `IN a, #0x0` **blocks**
until a key arrives. Port 0 has no status bit to poll. bcOS has exactly one keyboard read, in
`READSTR` (`bcos.basm`, `readstr_loop`). It treats `0x0d` as Enter and `0x08` as Backspace, and it
echoes keys itself (Backspace is echoed as `08 20 08`). A newline is printed as `0a 0d`. All bdos
programs, TextEd included, read input through `READSTR`, so the console is **line-based**. No
program reads raw keys, arrow keys or Ctrl codes.

A browser cannot block a thread inside a synchronous Python call unless it uses
`SharedArrayBuffer` + `Atomics.wait` (which needs cross-origin isolation) or JSPI (not supported
by every browser). The design below avoids both.

### Measured cost (native CPython, this sandbox)

A headless boot of `os.bdd` with the input `ls`, `exit`:

| Point | Instructions | Time |
|---|---|---|
| first keyboard read (shell prompt `A>`) | 52,743 | 0.28 s |
| after `ls` and `exit` (whole session) | 300,481 | 1.61 s |
| speed | ~187k instructions/s | (with a counting wrapper, so slightly low) |

CPython on WebAssembly is usually 1.5 to 3 times slower than native, so the boot was expected
under a second and `ls` at 1–3 s. The emulator is slow on purpose (G10, "Performance (deferred)" in
[01-emulator.md](01-emulator.md)), so this is acceptable. The spike measured it in Chrome; the
result is in the next subsection: about 2 times slower, inside the estimate.

### Measured under Pyodide (spike #263, 2026-12-10)

The spike lives on the unmerged branch `ai/spike/263-pyodide-worker` (commit b5f4eea), folder
`spike/web-console/`, with the full results in its `RESULTS.md`. Nothing from it is merged.

| Engine | Pyodide load | boot instr/s | `ls` instr/s | ratio to native (boot / `ls`) |
| :--- | ---: | ---: | ---: | ---: |
| native CPython 3.14 | – | 511,815 | 518,185 | 1.00 / 1.00 |
| Node 24 + Pyodide 314.0.8 | 1.7 s | 262,198 | 273,563 | 0.51 / 0.53 |
| Chromium 153 headless + Pyodide 314.0.8 | 1.9 s | 249,018 | 265,690 | 0.49 / 0.51 |

Same session in every engine: 52,742 instructions to `A>` (boot), 238,377 for `ls`. Medians of
3 rounds.

- Pyodide runs the emulator at about **0.5× native**: ≈265k instr/s in Chromium against ≈515k
  native on this machine. The 187k figure above was measured with a counting wrapper. The native
  baseline here uses the same slice loop, so compare the ratios, not the absolute numbers.
- In Chromium a boot takes ≈0.2 s and `ls` ≈0.9 s, after a ≈1.9 s Pyodide load.
- **The rewind works.** The spike's output is byte-equal to the headless console run (237 bytes),
  with equal instruction counts, in native CPython, Node and Chromium.
- **Costs.** The fixed cost of a slice (`step(0)`) is ≈7.5 µs in Chromium, 0.04 % of a
  5000-instruction slice. A `NeedInput` slice costs ≈12 µs from JS. A bare raise and rewind takes
  under 1 µs. Adaptive 30 ms slices settle at ≈8,000 instructions.
- **Findings that change the design.**
  - Pyodide 314 needs a **module** worker (`new Worker(url, { type: "module" })`). Classic
    workers are rejected.
  - Pyodide was vendored from npm in the spike, not loaded from a CDN.
  - The time zone needs no fix (3.6).

**Verdict: option A confirmed; option B not needed.**

## 2. Options

| Option | One emulator source (G10) | Static hosting | Effort | Verdict |
|---|---|---|---|---|
| **A. Pyodide in a Worker, sliced loop with input rewind** | yes | yes, any static host | small | **chosen** (owner, 2026-12-09) |
| B. Pyodide in a Worker, blocking `get_char` via `SharedArrayBuffer` + `Atomics.wait` | yes | needs COOP/COEP headers. GitHub Pages can't set them, so a `coi-serviceworker` hack is needed | small | not chosen; only a fallback if the spike finds a Pyodide problem with A |
| C. Pyodide + JSPI (`run_sync`) | yes | yes | small | not yet in every browser; revisit later |
| D. Port the CPU and devices to TypeScript | **no**, a second emulator to keep in sync with `bc8183_isa.py` | yes | large | rejected: two sources of truth, and the opcode agreement tests cover only Python |
| E. Rust/C emulator compiled to WASM | no | yes | large | rejected for the same reason |
| F. Emulator on a server, terminal over WebSocket | yes | **no**, needs a running server | medium | rejected: hosting and abuse handling for a hobby project |

Option A wins because the loop stays in our hands. Pause, reset, speed display and a later
step debugger all come from that loop at no extra cost. Option B's only advantage is that the
CPU loop could run as it does in the console. Its price is the header and Service Worker setup on
every host. While it waits, the worker is also blocked inside `get_char`, so swaps at the prompt,
Pause and Reset would all have to go through the shared buffer too. Since the media prompts are
gone (3.2), A only ever re-runs a keyboard `IN`, the simplest case, so the owner chose A.

## 3. Technical design

### 3.1 Components

```
 main thread (page)                             Web Worker
 ┌─────────────────────────────┐   messages    ┌──────────────────────────────────────┐
 │ xterm.js terminal (80 cols) │── keys ──────▶│ worker.js                            │
 │ toolbar: power, reset, pause│── control ───▶│  ├ loads Pyodide + bc64py.zip        │
 │ drive panel A / B, tape deck│── media ─────▶│  ├ Pyodide FS: /bc64 (code),         │
 │ status line                 │◀─ output ─────│  │   /discs, /tapes                  │
 │ disc and tape pickers       │◀─ state ──────│  └ slice loop ──▶ bc64_web.WebMachine │
 └─────────────────────────────┘◀─ disc bytes ─│        Bc64 (unchanged) + WebEnvironment
                                               └──────────────────────────────────────┘
```

### 3.2 Python changes

#### Host-managed media: a switch in the floppy and the tape recorder (`src/bc64/bc64_io.py`)

Today a device with no medium asks for one: `FloppyDriveV1.check` calls
`get_string("Disk A name:")` and `TapeRecorder.set_state(TAPE4READ/TAPE4WRITE)` calls
`get_string("Type name of the tape to ...")`. That is a console convenience, not machine
behaviour. The change adds a host side to both devices and a switch that decides who chooses the
medium:

```python
class Environment:
    media_prompts = True          # console default: ask for a disc/tape name, as today

class FloppyDriveV1:
    def insert(self, drive, path): ...   # host: close the drive's handle, set its name (None = empty)
    def eject(self, drive): ...          # same as insert(drive, None)
    # check(): when the drive has no name and env.media_prompts is False, return failure_state
    #          (STATE_READ_FAILURE / STATE_WRITE_FAILURE): the drive is empty, no prompt

class TapeRecorder:
    def insert(self, path): ...          # host: the cassette in the deck (None = no cassette)
    def eject(self): ...
    # set_state(TAPE4READ/TAPE4WRITE): with media_prompts False, use the inserted cassette;
    #          no cassette -> the existing ERROR path, no prompt
```

- **Console unchanged.** `media_prompts` is `True` there and nothing calls `insert`, so
  `bc64.py`, `--disk-a/--disk-b` and `--tape-dir` behave byte for byte as now (AC 4). Both front
  ends still share one device implementation.
- **Swapping a disc** closes the drive's handle and sets the new name; the next sector access
  opens the new image. **Swapping a tape** closes the open file; if the recorder was moving, it
  goes to end-of-tape (`enter_end_of_tape`), as pulling a cassette would.
- **Empty drive / no cassette** use the error states the devices already have, so bcOS and bdos
  see what a real machine with an empty drive would give them.

#### New module `src/bc64/bc64_web.py`

This module lives in the emulator package, so it is tested by the emulator suite on plain CPython.
It has no browser imports.

```python
class NeedInput(BaseException):          # BaseException: run_next_opcode re-raises Exception
    pass                                 # with a printed stack dump; this must pass through quietly

class WebEnvironment(Environment):       # file calls are inherited: they work on Pyodide's FS
    media_prompts = False                # the page inserts discs and tapes; the machine never asks
    def __init__(self, tape_dir):
        self.keys = collections.deque()              # type-ahead buffer, filled from JS
        self.out = bytearray()                       # printer bytes, drained per slice
    def get_char(self):
        if not self.keys: raise NeedInput()
        return chr(self.keys.popleft())
    def get_string(self, prompt):                    # unreachable with media_prompts False
        raise AssertionError(prompt)
    def write_char(self, byte): self.out.append(byte & 0xff)
    def log(self, msg): pass

class WebMachine:
    def __init__(self, rom_path, drives, tape=None, seed=None): ...  # Bc64 + import_rom + write_top_kil + insert
    def step(self, max_instructions):
        """Run one slice. Returns ("running"|"halted"|"wait", output_bytes)."""
        try:
            halted = self.computer.run(max_instructions)
        except NeedInput:
            self.computer.cpu.pc.inc(-1)      # IN advanced PC by 1 before calling the keyboard
            return ("wait", self._drain())
        return ("halted" if halted else "running", self._drain())
    def type_keys(self, data: bytes): ...      # host keys -> machine bytes (section 3.4)
    def insert_disc(self, drive, path): ...    # FloppyDriveV1.insert; path None = eject
    def insert_tape(self, path): ...           # TapeRecorder.insert; path None = eject
```

**Media change only at a command prompt.** A swap does not stop or reset the machine, but it is
allowed only while the machine waits for a key **at a command prompt**, so no program can have a
file open on the disc and no tape can be moving. `WebMachine.at_prompt()` decides it, with no
guessing from the screen:

```python
    def at_prompt(self):                       # -> "shell" | "monitor" | None
        # only in the "wait" state: PC is the `in a, #0x0` of bcOS readstr_loop (bcos.map),
        # and the buffer start READSTR saved on entry (psh ds, psh di) is
        #   BDIO_CMDPROMPTADDR 0x0dd2 -> "shell"   (bdos command line, bdioh.h, memory map)
        #   var_promptbuf (bcos.map)  -> "monitor" (bcOS monitor prompt)
```

`make_web.py` reads `readstr_loop` and `var_promptbuf` from the build's `bcos.map` into
`manifest.json`, so nothing is hard-coded twice. `insert_disc`/`insert_tape` raise if
`at_prompt()` is `None`; the page disables *Swap* and *Eject* outside a prompt anyway (4.4). The
worker is single-threaded and `step()` is synchronous, so a swap is always applied between slices.
bdos reads the catalog afresh for each command, so the next command sees the new disc. Typed but
unsent characters on the prompt line do not matter: the buffer start is still the prompt's.

**Why the rewind is safe.** Only `get_char` can raise `NeedInput`, inside `op_IN` on port 0.
`op_IN` does exactly one `inc_pc(1)` before calling the device and changes no register before it,
and `TerminalKeyboard.read_byte` is `ord(get_char())`, with no state. So re-running the
instruction when a key arrives gives exactly the same result as a blocking call. The rule "only
the keyboard may defer, and it has no state" goes into [01-emulator.md](../01-emulator.md) and is
guarded by a test (section 6). `Bc64.run` calls `cpu.inc_pc(0)` at the start of every slice, so
`nextbyte` is refreshed after the rewind.

**`Bc64` moves into `src/bc64/bc64_machine.py`** (owner, 2026-12-09). In `src/`, `import bc64`
finds the *package* `bc64/`, not `bc64.py`, so the web code cannot import the machine from the
script. `Bc64`, `import_rom` and the constants move to `bc64/bc64_machine.py`; `bc64.py` keeps only
the console front end (argument parsing, `main`) and imports them. It is a pure move: the console
behaves the same, which the existing CLI, smoke and e2e tests show.

### 3.3 Worker loop (`src/web/worker.js`)

```js
const SLICE_MS = 30;                       // target wall time per slice
let slice = 5000, state = "running";       // instructions; adapted after each slice

async function loop() {
  while (state === "running") {
    const t0 = performance.now();
    const [status, out] = machine.step(slice).toJs();
    if (out.length) postMessage({ type: "out", bytes: out }, [out.buffer]);
    slice = adapt(slice, performance.now() - t0);         // keep each slice ~30 ms
    if (status === "wait")   { state = "wait"; postMessage({ type: "wait" }); return; }
    if (status === "halted") { state = "halted"; postMessage({ type: "halted", pc }); return; }
    await yieldToMessages();                              // setTimeout 0 / MessageChannel
  }
}
onmessage = (e) => {            // keys, pause, resume, reset, insert/eject disc or tape, download
  if (e.data.type === "keys") { machine.type_keys(e.data.bytes); if (state === "wait") resume(); }
  ...
};
```

- The worker is a **module** worker (`new Worker(url, { type: "module" })`): Pyodide 314 rejects
  classic workers (spike #263).
- While the machine waits for a key, the worker **does no work**. It sleeps until a message
  arrives, so an idle tab uses no CPU.
- Slices are counted in instructions (deterministic), and their size is tuned to wall time. The
  page stays smooth in any case, because the CPU runs off the main thread. The slice length only
  sets how fast Pause and type-ahead take effect.
- Output is sent once per slice as one `Uint8Array` and written to xterm in one call.

### 3.4 Keys and output

| Browser input (xterm `onData`) | Byte to the machine |
|---|---|
| printable ASCII `0x20–0x7e` | as is |
| Enter (`\r`), and `\n` / `\r\n` in a paste | `0x0d` (one CR, like `ScriptedEnvironment`) |
| Backspace (`\x7f` or `\b`) | `0x08` |
| Tab | `0x09` (TextEd sources allow tab, #257) |
| arrows, function keys, other escape sequences, non-ASCII | dropped |

- There is **no local echo**: bcOS echoes every key, as in the console.
- Paste is supported, and pasted text goes into the type-ahead buffer. The buffer is capped
  (e.g. 16 KB) with a toast when it is full. Pasting a whole B source into TextEd is a real use.
- Output bytes go straight to `term.write()`. bcOS prints `LF CR`, which xterm shows correctly
  without `convertEol`.
- The terminal has a fixed **80 columns** (the TextEd line limit, #257) and 25 rows with 1,000
  lines of scrollback. The font is scaled to fit the width instead of reflowing columns.

### 3.5 Discs and tapes

- **Storage:** Pyodide's in-memory file system. The ROM goes in `/bc64/rom.b81`, the discs in
  `/discs/*.bdd`, the tapes in `/tapes/*.btap`. The inherited `Environment` file methods work
  there unchanged, and the floppy keeps its `r+b` handle as in the console.
- **Power-on is always `os.bdd` in A and `utils.bdd` in B** (the README's default session), so
  the page boots straight to `A>`. There are no presets. All five discs (5 × 256 KB) are fetched
  with the page, before power-on. *Reset* reboots with the discs that are in the drives, as a
  real reset would; a page reload starts again from `os.bdd`/`utils.bdd`.
- **The page owns the drives and the deck.** For each drive: a disc from the session, *Blank
  disc* (a new zeroed image), *Upload…* or *Eject*. For the recorder: a tape from the session,
  *Blank tape*, *Upload .btap* or *Eject*. A change **never restarts the machine** and is allowed
  **only at a command prompt** (3.2). The machine never shows a disc or tape prompt.
- **Other sessions are swaps.** For the compiler, at `A>` swap A to `bcc.bdd` and B to
  `work.bdd`; for the assembler, A to `basm.bdd`. bdos is already in memory, so it carries on
  with the new discs. The help panel lists these as recipes.
- **Session persistence (AC 3):** a disc keeps its writes for as long as the tab is open, across
  swaps and machine resets. **Download** reads the file from the Pyodide FS (`FS.readFile`) and
  saves it as `<name>.bdd` (or `.btap`). Download is allowed at any time: the floppy writes whole
  sectors and flushes them, so the file is always consistent between instructions.
- **Upload:** a `.bdd` must be exactly 262,144 bytes (128 × 16 × 128). Anything else is rejected
  with a message. A `.btap` is taken as is.
- **Tapes** are a rarely used path, so the tape part of the panel can come after the MVP (it is
  not in the AC). The device switch (3.2) covers them from the start, so no tape prompt can ever
  reach the web console.
- **Across reloads (later):** mount IDBFS on `/discs` and call `FS.syncfs` when the machine
  waits for a key (which happens often, and is a natural quiet point). Add a *Restore factory
  discs* action. This is not required by the AC.

### 3.6 Clock, random numbers, halts and errors

- `Clock` uses `datetime.now()`. Under Pyodide it follows the browser's time zone. The spike
  checked Europe/Warsaw, America/New_York and Asia/Kolkata (Chromium) and UTC (Node), and Python
  gave the page's hour and UTC offset each time, DST included. So **no `TZ` fix is needed**.
  `time.tzset` does not exist in Pyodide, and setting `TZ` has no effect.
- `RandomGenerator` with no seed uses `os.urandom`, which Pyodide backs with
  `crypto.getRandomValues`. `?seed=N` in the URL makes a session reproducible, as `--random-seed`
  does.
- **Halt** (`KIL`, `exit` in the shell, `q` in the monitor, `RET` on an empty stack): the status
  becomes *Halted at PC*, and the terminal shows `[machine halted — press Reset]`.
- **Emulator exception** (a bug): the worker catches it and the page shows an error panel with
  the message, PC and the Python traceback, plus *Download memory dump* (the `bc64.dmp` 64 KB
  image). This makes browser bug reports actionable.

### 3.7 Files and build

```
src/bc64/bc64_machine.py        Bc64, import_rom, constants (moved out of bc64.py)
src/bc64/bc64_web.py            WebEnvironment, NeedInput, WebMachine (pure Python, tested)
src/bc64/tests/test_web.py      unit tests (section 6)
src/web/index.html              page shell
src/web/app.js                  terminal, toolbar, drive panel, dialogs, messages
src/web/worker.js               Pyodide bootstrap + slice loop
src/web/style.css
scripts/make_web.py             stdlib only: assemble the site into dist/web/
scripts/tests/test_make_web.py
.github/workflows/pages.yml     build pipeline → make_web.py → deploy to GitHub Pages
```

`scripts/make_web.py` copies `src/web/*` and writes `bc64py.zip`, which holds `bc8183_isa.py`,
`bc64.py` and `bc64/*.py` (no tests). It also copies the ROM and the five discs and writes
`manifest.json` (commit, ROM version string, disc list, the `readstr_loop` and `var_promptbuf`
addresses from `bcos.map`, build date). The page shows the
commit in its footer.

Pyodide and xterm.js are loaded from a CDN at **pinned versions**, with SRI hashes where the CDN
allows. There is no npm, bundler or Node step in the build, and the Python toolchain keeps
`parsy` as its only dependency. Both are browser-runtime dependencies only, so G10 is not
affected. This should still be recorded as a new design decision (section 9).

**Deployment** (`pages.yml`): it builds on a pushed `bc64-v*` tag (and `workflow_dispatch`).
The web console then always matches a published release and the zip next to it. It runs the
same build as `release.yml` (`./buildos && ./buildtools && ./buildapps && ./makedisc`), then
`make_web.py`, then `actions/upload-pages-artifact` + `actions/deploy-pages`. Turning on Pages in
the repo settings is the owner's step, as publishing releases is.

## 4. UX

### 4.1 Principles

1. **It feels like the machine, not like a web app.** The terminal takes up most of the page, and
   the chrome is small and out of the way. Everything the machine does still happens in the
   terminal.
2. **First keystroke in under 10 s.** The page boots straight into `os.bdd` + `utils.bdd`. There is
   no "start" button unless the browser needs a click to focus.
3. **The host's job is to show state.** You always know whether the machine is *running*,
   *waiting for you* or *halted*. Otherwise a slow `ls` and a hang look the same.
4. **Nothing is lost silently.** Disc changes live only in the tab, and the page says so. Leaving
   the page with changed discs asks for confirmation (`beforeunload`).

### 4.2 Layout (desktop)

```
┌─ BC64 · web console ─────────────────────────────────── bc64-v0.2 · a1b2c3d · [?] ┐
│ ⏻ Reset   ⏸ Pause        ● waiting for input                     210k instr/s      │
├────────────────────────────────────────────────────────────────────────────────────┤
│ bcOS 1.2                                                                           │
│ booting from FDD...                                                                │
│ bDOS 1.1 shell                                                                     │
│ 9FF5 bytes free                                                                    │
│ reading disc...                                                                    │
│ A>█                                                                                │
│                                                                                    │
│                                   80 × 25 terminal                                 │
│                                                                                    │
├────────────────────────────────────────────────────────────────────────────────────┤
│ Discs                                    (swap at the A> or > prompt)              │
│  A: os.bdd     ● changed   ⬇ Download  ⇄ Swap…  ⏏ Eject                            │
│  B: utils.bdd             ⬇ Download  ⇄ Swap…  ⏏ Eject                            │
│ Tape  (no cassette)        ⇄ Insert…  ⬆ Upload .btap                               │
├────────────────────────────────────────────────────────────────────────────────────┤
│ Try:  ls   b:   texted   theodore   calc   help        Changes are kept until you │
│       (click to type)                                  close this tab. Download!  │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- **Status line:** `● running` (amber, pulsing), `● waiting for input` (green, with the cursor
  blinking in the terminal), `■ halted` (grey) or `✖ error` (red). The instructions-per-second
  count gives a feel for the machine's speed.
- **"Try" chips** type a command into the type-ahead buffer (followed by Enter). A newcomer can
  then explore without knowing the shell. Each chip has a tooltip ("theodore is on drive B: type
  `b:` first").
- **`?`** opens a short help panel: what the BC64 is, the keys (only Enter and Backspace matter),
  how the discs work (with the compiler and assembler swap recipes), and links to the README
  and the release zip.
- **The theme** is a dark background with phosphor-green text. An amber or paper (light) theme
  can be picked and is saved in `localStorage`. All three meet WCAG AA contrast.

### 4.3 Loading sequence

```
Loading Python runtime…  ▓▓▓▓▓▓▓░░░  6.1 / 9.8 MB        (first visit; cached after)
Loading BC64 ROM and discs (all five)…
Powering on…                                            → terminal takes over
```

Progress is shown in the terminal area itself, in the machine's font, so there is no layout
jump when it hands over to the boot output. If loading fails (offline, CDN blocked), the message
says so and offers *Retry* and the release zip link.

### 4.4 Swapping media

There are no dialogs from the machine. *Swap…* and *Eject* (a drive) and *Insert…* (the tape
deck) are **enabled only at a command prompt**: after each `wait` the worker sends
`at_prompt()` with the state, and the status line shows `● at A> prompt` or `● at monitor
prompt`. Anywhere else (a program running or waiting for its own input, TextEd, `calc`, a game,
*Pause*) the buttons are greyed out with the tooltip "Return to the A> prompt to change discs".
*Download* stays available at all times.

*Swap…* and *Insert…* open a small picker: a medium from the session, *Blank*, or *Upload…*. The
choice takes effect at once, with no restart and no confirmation. A short toast ("B: work.bdd
inserted") confirms it.

### 4.5 Keyboard focus and mobile

- Clicking anywhere on the terminal focuses it, and so does any key while the page has focus.
  The toolbar has no single-letter shortcuts, so all typing goes to the machine.
- **Touch devices:** xterm's hidden textarea and soft keyboards work poorly together. On a
  coarse pointer the page shows a **line-input bar** under the terminal (text field + *Send*,
  with Enter sending as well). It fits the machine well, because input is line-based anyway
  (`READSTR`). The terminal font then scales to 80 columns in portrait. That is small, so
  landscape is suggested.
- xterm's `screenReaderMode` is turned on when the OS reports a screen reader, or through a
  toggle in the help panel.

### 4.6 Links that do something (optional, after the MVP)

- `?type=b:%0Atheodore%0A` types the given keys after boot, so a link can open the game
  directly. The keys go through the same type-ahead buffer, so it needs no special path.
- `?seed=N` gives reproducible random numbers.

### 4.7 Tool windows (extensions, later)

The MVP is the terminal plus the drive panel. Debug views come later as **extensions**, each its
own small issue, and none of them is needed for the AC:

- **CPU window:** registers, flags, PC with the disassembled instruction (from `bc8183_isa`),
  step / run to address;
- **memory view:** a hex dump of the 64 KB with the memory map regions (bcOS, bdos, file buffers,
  user program, stack) marked, refreshed when the machine pauses or waits;
- **FDD view:** per drive the current track and sector, the last reads and writes, and the
  catalog of the disc (it complements the drive panel, which only shows what is inserted);
- later perhaps a tape view or a printer log.

The design keeps room for them without building any now. The slice loop already stops between
instructions, so the worker can answer a `snapshot` message (registers, a memory range, device
state) whenever it is not inside `step()`. `WebMachine` gets read-only `inspect_*` methods
when the first extension needs them, tested on CPython like the rest. Each view is a panel that
docks beside or under the terminal and asks for snapshots while it is open; a closed panel costs
nothing.

## 5. Acceptance criteria against this design

| AC | How it is met |
|---|---|
| Static page boots ROM + `os.bdd` to the shell prompt | power-on is always `os.bdd` in A; Pyodide + `WebMachine` on GitHub Pages |
| Typing works like the console: shell, texted, the game | xterm → key map (3.4) → type-ahead → `get_char`. TextEd and `theodore` are on `utils.bdd`, which is in B at power-on |
| Disc writes persist for the session; image can be downloaded | Pyodide FS (3.5); *Download* per drive |
| Console `bc64.py` keeps working, same CPU/device code | one device implementation for both. The floppy and the recorder gain `insert`/`eject` and the `media_prompts` switch, which is `True` in the console, so its behaviour is unchanged (the existing emulator and e2e suites prove it). `bc64_env.py` gains only the `media_prompts = True` default. The CPU is unchanged; `Bc64` moves to `bc64/bc64_machine.py` and `bc64.py` imports it (3.2) |
| "How to build and run the web console" section in `docs/01-emulator.md` | new section: run `scripts/make_web.py`, then `python3 -m http.server -d dist/web`; plus the `media_prompts` switch and the keyboard rewind rule |

One deviation to flag: the AC names only `os.bdd`. TextEd and the game are no longer on it
(they moved to `utils.bdd`). So the design mounts both discs by default, as the console session
in the README does. This doesn't reinterpret the AC; it is the only way to meet its second item.

## 6. Testing

All of these run on plain CPython in the existing suites. Neither the unit nor the e2e group
needs a browser.

- **`src/bc64/tests/test_web.py`** (emulator suite):
  - **equivalence:** run the same session (`ls`, `b:`, `texted` → `q`, `exit`) through
    `ScriptedEnvironment` (`--disk-a/--disk-b`) and through `WebMachine` (discs inserted).
    In the second run, use random slice sizes
    (from 1 instruction up) and feed the keys one at a time only when the machine reports
    `wait`. Both printer outputs and both final disc images must be identical. This one test
    covers the rewind, slicing and type-ahead together;
  - the boot with no keys stops in `wait`/`key`, and PC points at an `IN` opcode
    (`bc8183_isa`);
  - **hot swap at the prompt:** boot, run `ls b:`, at `A>` insert `work.bdd` into B without a
    reset, run `ls b:` again: the second listing shows `work.bdd`'s files. The same for A
    (`bcc.bdd`, then `ls`);
  - **`at_prompt()`:** `"shell"` at `A>`, also with typed but unsent characters; `"monitor"` at
    the bcOS `>`; `None` while running, inside TextEd's input and in `calc`; `insert_disc` and
    `insert_tape` raise when it is `None`;
  - an ejected drive gives the read-failure state, with no `get_string` call (a test
    environment whose `get_string` fails);
  - tape: with an inserted cassette, a write produces the same `.btap` as a `--tape-dir` run; with
    none, the recorder reports `ERROR`; ejecting while moving gives end-of-tape;
  - key map: CR, LF, CR LF → one `0x0d`; `0x7f` → `0x08`; escape sequences dropped;
  - halt and exception paths return the right status and drain the output.
- **Device switch, console side** (emulator suite, `test_devices.py`): with `media_prompts` `True`
  the floppy and the recorder still ask `get_string` exactly as before; `insert`/`eject` work in
  both modes.
- **The rewind guard:** with `WebEnvironment`, run a long session with random slice sizes and
  check that `get_string` is never called and that every `NeedInput` happens on an `IN` from
  port 0 with the CPU registers (minus PC) unchanged. A future device that tries to defer then
  fails a test instead of corrupting sessions in the browser.
- **`scripts/tests/test_make_web.py`** (release suite): the site layout, the zip holds no tests,
  `manifest.json` lists every disc and the two prompt addresses, and a missing build output
  gives a clear error.
- **No browser test for now** (owner, 2026-12-09). The page is checked by hand in Chrome
  at step 3. A Playwright smoke in `pages.yml` can be added later; it would stay out of
  `run_tests.py`.

## 7. Delivery plan

| Step | Scope | Exit |
|---|---|---|
| 1. Spike (throwaway), #263 | Pyodide in a worker loads `bc64py.zip`, boots `os.bdd` with a hard-coded `ls` | **Done** (branch `ai/spike/263-pyodide-worker`, `spike/web-console/`, not merged). Option A confirmed. Pyodide runs at about 0.5× native (Chromium), rewind output equal, time zone OK (no `TZ` fix), slice and `NeedInput` costs small (section 1) |
| 2. Python core, #275 #276 #277 | move `Bc64` to `bc64_machine.py` (#275); `media_prompts` switch + `insert`/`eject` in `bc64_io.py` (#276); `bc64_web.py` with `at_prompt()` (#277); `test_web.py` (equivalence, hot swap, prompt detection, rewind guard) | emulator and e2e suites green (console unchanged) |
| 3. Page MVP, #279 | xterm, key map, status line, Reset/Pause, power-on `os.bdd` + `utils.bdd`, drive panel with swap/eject at the prompt and download | AC 1–3 by hand in Chrome |
| 4. Build and deploy, #278 #6 | `make_web.py` + tests (#278), `pages.yml` (#6), `docs/01-emulator.md` section, decision record | AC 4–5; site live after the owner turns on Pages |
| 5. Polish (separate issues) | upload #264, tape deck panel #265, IDBFS persistence #266, mobile line input and screen reader #267, deep links #268, themes #269, crash panel with memory dump #270 | — |
| 6. Extensions (separate issues) | tool windows (4.7): CPU #271 (adds the snapshot mechanism), memory #272, FDD #273 | — |

#6 is the story; steps 2–4 are split into #275–#279, and #6 itself is the last one (deploy, docs, AC check). Steps 5 and 6 are small follow-ups. The order of all the issues is in [10-web-console-roadmap.md](10-web-console-roadmap.md).

## 8. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Pyodide is slower than estimated (more than 3× native) | `ls` takes over 5 s and TextEd feels sluggish | Measured in the spike (Chrome): about 0.5× native, so 2 times slower, inside the 1.5–3× estimate in section 1; `ls` takes ≈0.9 s. The deferred performance pass in [01-emulator.md](01-emulator.md) (plain-int registers, a bitfield `F`) speeds up the console as well, so a slow web console is a good trigger for it |
| ~10 MB first download | slow first visit on mobile | progress bar; the CDN caches it; the 1.3 MB of discs is small next to Pyodide |
| A future device asks the host for input | it would hang or break the rewind in the browser | the rewind guard (section 6); the rule in `docs/01-emulator.md`: only the keyboard may defer, media come from the host |
| Prompt detection misses a prompt (a future program reads into `0x0dd2`, or bcOS changes `READSTR`) | swaps allowed where they should not be, or not offered | the addresses come from `bcos.map` at build time; `at_prompt()` tests (section 6); `0x0dd2` is in the documented memory map |
| CDN outage or a blocked CDN | the page doesn't load | pinned versions + SRI; a clear error; vendoring Pyodide into the Pages artifact is a later option (larger artifact, no CDN) |
| Users lose disc work on reload | frustration | the *changed* marker, a `beforeunload` prompt, *Download*; IDBFS in step 5 |
| xterm on mobile soft keyboards | poor typing | the line-input bar (4.5) |

## 9. Decisions to record (`docs/specs/memory/design-decisions.md`)

- **New G entry: the web console runs the Python emulator under Pyodide.** It has no second
  emulator. Browser-only runtime dependencies (Pyodide, xterm.js), pinned and loaded from a CDN,
  are allowed. The Python toolchain keeps `parsy` as its only dependency (it refines G10).
- **Emulator rule: media are chosen by the host.** The floppy and the tape recorder have
  `insert`/`eject`; the `Environment.media_prompts` switch says whether an empty drive or deck
  prompts for a name (console) or reports empty (web). In the web console media are swapped
  without a reset, and only at a command prompt (bdos `A>` or bcOS `>`); power-on is always
  `os.bdd` in A.
- **Emulator rule: only the keyboard may defer host input**, and it has no device state, so
  `IN` from port 0 can be retried after `NeedInput` (it complements G8: a device is polled, and
  the host may defer).

## 10. Owner decisions (2026-12-09)

1. **Loading `Bc64`:** move it into `src/bc64/bc64_machine.py`; `bc64.py` imports it (3.2).
2. **Deploy trigger:** only on `bc64-v*` tags (and `workflow_dispatch`), so the site matches a
   release (3.7).
3. **Web files:** in `src/web/` (3.7).
4. **Browser smoke:** not now (section 6).
5. **The switch:** `Environment.media_prompts` (3.2).
6. **Media swaps:** only at a command prompt, without a restart; power-on is always `os.bdd` in A
   (3.2, 3.5, 4.4).
7. **Debug views** (CPU, memory, FDD) are extensions for later (4.7).

8. **Waiting for keys:** option A, the sliced loop with the `IN` rewind (section 2). B stays only
   as a fallback if the spike finds a Pyodide problem with A.
9. **Browsers (2026-12-10):** the web console supports only Chrome for now. Firefox and Safari
   are not measured or tested (sections 6, 7).
