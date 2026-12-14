# bc64-2: usability tools and games

Part of the [bc64-2 analysis](README.md). What a person using the machine (in the console or the web console) gets on
top of bdos and the toolchain: tools for working with files and code, and games. Most of it depends on two hardware
items of [01-machine.md](01-machine.md): the keyboard status with extended keys, and the terminal control codes on the
printer port. Those two come first for that reason.

## Where things stand

| Program | Kind | Interaction |
|---|---|---|
| `ls`, `cp`, `rm`, `cat`, `cha`, `format` | system utilities | command line, `-h` help |
| `texted` (TextEd v1.2) | line editor: `i`, `p`, `d`, `l`, `s`, `m`, `h`, `q` | line commands, line numbers |
| `calc` v1.1 | calculator: two operands | prompts |
| `theodore` v1.1 | guessing game (find uncle Theodore among train stops 0–99 with hints) | prompts |
| `hellowrd` | sample | — |
| `basm`/`basm2`, `bcc`/`bcc2`/`bcc3`, `blink` | toolchain | command line |
| web console | the machine in Chrome, drive panel, download/upload of discs | browser |

Everything reads a line at a time through bcOS `READSTR` and prints a stream: there is no cursor, no full screen and no
key you can test without waiting for it. Programs are run one command at a time (no chaining, no scripts), and there is
no rename, pager, search or debugger on the machine.

## Tools

Grouped by what they need. "Terminal" means the control-code set on port `0x1` and the `term.h` library; "keys" means the
keyboard status and extended keys.

### Needs nothing new (bc64 1.x)

| Tool | What | Notes |
|---|---|---|
| `ren` / `mv` | rename a file | a bdio call (catalog edit, [03-bcos-bdos.md](03-bcos-bdos.md#2-files-and-handles)) |
| batch files | `.BAT` scripts, `autoexec.bat` | #44, with chaining #132 |
| `type` | print a TextEd file as plain text (no line numbers) | complements `cat -c` |
| `find` | search a text in files (`find "word" *.b`) | wildcards in `bdosargs.b` are a small addition |
| `dump` | hex and ASCII dump of a file with offsets (like `cat -b`, paged) | |
| `diff` | line differences of two TextEd files | a simple LCS on short files; long files compare by hash |
| `defrag`, `chkdsk`, `diskcopy`, `sys` | disc maintenance | `defrag` closes the gaps D12 leaves; `chkdsk` checks the catalog against the used-sector map |
| `mem` | free memory (and banks later) | |
| `help` pages | `help ls` prints `LS.HLP` from the disc | text files instead of code: smaller programs |
| `bcc` chaining | one command per build | #132 |

### Needs the terminal and keys

| Tool | What | Why it matters |
|---|---|---|
| **a full-screen editor** (TextEd 2.0 or a new `edit`) | 80 × 25 view, cursor keys, insert/overwrite, search, block copy/move, go to line, the TextEd file format unchanged | the single biggest usability step: TextEd's line commands are the main pain of working on the machine. With banking, files bigger than one memory buffer |
| `more` | pager for any text output | with redirection (`ls > tmp`, or `more file`) |
| a **file manager** | two panes, cursor keys, copy/rename/delete/view with function keys (in the style of the period's two-pane file commanders) | makes two drives and the RAM disc easy to use |
| `bdb`, a **debugger on the machine** | load a program, breakpoints with the bc8184 `brk`, step, registers, memory, disassembly, the `.MAP` for names | today a crash on the machine shows only a `fatal error` line; with `brk` and the disassembler from [04-basm.md](04-basm.md) this becomes possible |
| `calc` 2.0 | expression calculator with memory, hex/dec/bin, signed | small, uses the screen for history |
| a **monitor/hex editor** for discs | view and edit sectors with the cursor | recovery and learning the disc format |
| `term` | a terminal program for the serial port | the first network program ([01-machine.md](01-machine.md#4-serial-port-and-networking)) |
| `xfer` | send and receive files over the serial port (XMODEM-like) | moving files between two machines, or between the machine and a host program |

### Host-side tools

They live in the repository, not on the discs:

- the **web console tool windows** (#271–#273: CPU, memory, FDD) and the crash panel (#270) as the front end of the
  emulator debugger ([02-emulator.md](02-emulator.md#5-debugging));
- the **disassembler** #178 (`bc81dasm`);
- **snapshots** for the web console ("save machine") and for fast tests;
- `ftool` already moves files between host and discs; a `ftool sync` (copy changed host sources to a disc image) would make
  "edit on the host, build on the machine" smoother.

## Games

### What a game needs, and when it gets it

| Game kind | Needs | Available |
|---|---|---|
| guessing and quiz games, text adventures | line input, printing | **now** |
| turn-based board and puzzle games (minesweeper-style grid, reversi-style board, battleships, chess-like) | redraw a board: works now by reprinting, much better with the terminal | now / terminal |
| real-time character-cell games (snake-style, a falling-block puzzle, a breakout-style bat and ball, a maze chase, a shoot-'em-up with characters) | **non-blocking keys**, the **terminal** (cursor, clear), a **tick** for steady speed | bc64-2 step 1 |
| games with pixel graphics and sprites (platform, scrolling shooter) | the video card | bc64-2, late |
| two-player games over a link | the serial port | bc64-2 |
| games with sound | the sound device | optional |

At about 0.5 M instructions/s, a game running at 20 frames per second has about 25,000 instructions per frame. That is
plenty for a character-cell game that redraws only what changed, if the inner loop is assembly (on the bc8183) or
bc8184-compiled B; it is
not enough to redraw 2,000 characters every frame through the printer port byte by byte (each byte is an `OUT` plus
escape sequences). The first real-time game (phase 2) is therefore written with an assembly inner loop on the bc8183,
and it publishes a measured frame budget on both hosts. Games move only what moves, and the video card (with its own memory and DMA) is the answer
for anything busier.

### Proposed games, in order

1. **A text adventure engine** (needs nothing new): a data-driven interpreter (rooms, objects, verbs, conditions) in B,
   with the adventure itself as a data file written in TextEd and compiled by a small host or BC64 tool. One engine,
   many adventures, and a good showcase for the disc format and `#include`d data. (An original adventure, not a copy of
   a known one.)
2. **A turn-based grid game** that works on the printer and gets better with the terminal (a minesweeper-style or
   reversi-style game): the first user of `term.h` with a fallback.
3. **The first real-time game** with keys, terminal and tick: a snake-style game. Small, and it tests the whole chain
   (keyboard status in both front ends, the tick, the web console's rewind rules, screen goldens in tests).
4. **A falling-block puzzle or a bat-and-ball game**, written partly in assembly to measure what the machine can do.
5. **A two-player game over the serial link** (two tabs of the web console, or two console emulators): a battleships-style
   game is the natural first one, since it is turn-based and its protocol is tiny.
6. **theodore v2**: the existing game with a screen, as a tutorial program for `term.h`.
7. **Graphics games** after the video card: a sprite demo first, then one game that uses scrolling and sprites.

Every game is original: same genres and mechanics as the period's games, no copied names, characters, levels or art.

### Games as tests

A game is a demanding test of the machine: timing, keyboard, screen, memory. Each one gets an e2e scenario with a fixed
random seed (`--random-seed`), scripted keys with timing markers, and a screen golden at the end, so a regression in the
CPU, the devices or the compiler shows up as a different screen.

## Order

1. With bdos 1.2 (no hardware): `ren`, batch files, `type`, `find`, `dump`, `mem`, `help` pages, `defrag`, `chkdsk`; the
   text adventure engine.
2. With the terminal and keys: the full-screen editor first, then `more`, the file manager, the turn-based game, the
   snake-style game, `calc` 2.0, theodore v2.
3. With the bc8184: `bdb`, the faster real-time games.
4. With the serial port: `term`, `xfer`, the two-player game.
5. With the video card and sound: the graphics games.
6. bcBASIC ([06-language.md](06-language.md#part-2-an-easier-language)) gets its device statements at each step.

## Risks

| Risk | Mitigation |
|---|---|
| tools outgrow 40 KB (the full-screen editor with a large buffer) | banks for buffers; overlays for rarely used commands |
| the terminal looks different in the console and the web console | the machine's contract is the small control-code set; the emulator translates it; screen goldens test the model, not the host |
| real-time games are flaky in tests | ticks from emulated time, scripted keys with tick markers, fixed seeds |
| too many small programs fill the system disc | a separate tools disc, as the toolchain has its own discs (D16) |
