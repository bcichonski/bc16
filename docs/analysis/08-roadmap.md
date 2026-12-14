# bc64-2: development route

Part of the [bc64-2 analysis](README.md). This page is the order of work across all the other pages. Each step names
the page that explains it; existing issues are given by number, and "new" marks a step that has no issue yet. Nothing
here is filed or started: the owner decides first ([README.md](README.md#decisions-for-the-owner)).

## The shape of the route

```
 phase 0          phase 1            phase 2              phase 3             phase 4            phase 5
 bc64 1.x   ──►   foundations  ──►   screen & keys  ──►   bc8184 CPU   ──►    memory      ──►    links, pixels,
 usability        (host only)        (first bc64-2        (+ ABI v3)          (RAM disc,         languages
                                      devices)                                 banks, BC128)
     │                 │                  │                    │                   │                  │
 chaining,         emulator ×5–10,    keyboard status,     frame-relative       bdos 2.0          serial, BASIC,
 scripts, ren,     profiles, ISA      terminal codes,      ld/st, cmp, sar,     catalog v2,       video card,
 PRE hash          tags, profiler,    tick, term.h,        cpy/fil, brk,        bcOS 2.0,         sound, hard disc,
                   disassembler       full-screen editor,  B 2.0 signed         overlays          self-hosting
                                      first real-time game
```

Why this order:

1. **Usability before hardware.** Chaining (#132) and scripts (#44) remove the most annoying part of using the machine
   today and need no new hardware. They also shape bdos's process model before bc64-2 adds to it.
2. **The emulator before the machine.** Every later phase makes the emulator do more work per second of use, and the
   toolchain on the machine is already at minutes per program. Profiles and ISA feature tags must exist before the first
   new instruction or device, or bc64 compatibility cannot be tested.
3. **Screen and keys before the CPU.** They are small, compatible, visible to every user, and they unlock the tools and
   games that later phases are measured with. The CPU work is large and invisible until the compiler uses it.
4. **The CPU before memory.** The bc8184 makes every B program faster and the runtime smaller, including the bdos 2.0
   that banking needs. Banking changes the memory map and the disc format (via bdos 2.0) and is best done once, with the
   new CPU's code already in place.
5. **Links, pixels and the easy language last**, as they build on all of the above. bcBASIC can start earlier as a
   line-mode program (after phase 2) and grow its device statements with each phase.

## Phase 0: finish bc64 1.x

No machine change. Ships as `bc64-v1.1` (or several 1.x releases).

| Step | Issue | What | Page |
|---|---|---|---|
| 0.1 | #132 | `bdio_chain`; `bcc NAME` runs all passes and `blink` | [03](03-bcos-bdos.md), [05](05-bcc.md) |
| 0.2 | #44 | batch files, return codes, `autoexec.bat` | [03](03-bcos-bdos.md) |
| 0.3 | #249 | PRE `#define` hash (BCC and BASM) | [04](04-basm.md), [05](05-bcc.md) |
| 0.4 | new | `ren` (bdio call + utility), `type`, `find`, `dump`, `mem`, help pages | [07](07-tools-and-games.md) |
| 0.5 | #236, #28, #230 | BLINK sections, host diagnostics with original lines, runtime checks to the shell | [05](05-bcc.md) |
| 0.6 | #45, #46 | kernel diet, debug-output convention | [03](03-bcos-bdos.md) |
| 0.7 | #239, #63, #70, #205 | open bugs and test hygiene | — |
| 0.8 | #264–#273, #289 | web console polish and tool windows (independent; any time) | [02](02-emulator.md) |
| 0.9 | new | the text adventure engine and one adventure | [07](07-tools-and-games.md) |
| 0.10 | #21, #22 | B 1.6 part 1: `break`, `continue`, `for` (sugar, no CPU change) | [06](06-language.md) |

**Exit:** one command builds a program on the machine; scripts run; the open bugs are closed; `bc64-v1.1` released.

## Phase 1: foundations (host only)

| Step | Issue | What | Page |
|---|---|---|---|
| 1.1 | new | emulator profiler (instructions per routine by `.map`) | [02](02-emulator.md#5-debugging) |
| 1.2 | new | profile the toolchain (`texted.b` compile, `BDOS.SYS` link, BASM on `runtime.basm`); record where the time goes | [01](01-machine.md#measure-first) |
| 1.3 | new | emulator performance pass (target 5–10×), byte-identical goldens | [02](02-emulator.md#1-a-performance-pass-prerequisite) |
| 1.4 | new | machine profiles (`--machine bc64`/`bc64-2`) and ISA feature tags | [02](02-emulator.md#2-machine-profiles-one-emulator-two-generations) |
| 1.5 | #178 | disassembler on the ISA table | [04](04-basm.md) |
| 1.6 | new | ring-buffer trace and snapshots | [02](02-emulator.md#5-debugging) |
| 1.7 | new | decision records: bc64-2 principles (superset, polled devices, port plan), name, ABI v3 outline | [01](01-machine.md) |

**Exit:** the emulator is several times faster with every golden unchanged; a profile of the toolchain is recorded; a
bc64-2 profile exists (with no new features yet) and the bc64 e2e set passes on both profiles.

## Phase 2: screen and keys (first bc64-2 devices)

| Step | Issue | What | Page |
|---|---|---|---|
| 2.1 | new | keyboard status port and extended keys (both front ends, the web console's key map) | [01](01-machine.md#1-keyboard-v2-port-0x0--a-status-port) |
| 2.2 | new | terminal control codes on port `0x1`, the status bit, the screen model and screen goldens | [01](01-machine.md#2-a-terminal-on-the-printer-port-0x1-then-a-video-card), [02](02-emulator.md#7-tests) |
| 2.3 | new | tick timer from emulated time; "wait for tick"; speed control | [01](01-machine.md#3-timer-port-0x3-extension-or-a-new-port), [02](02-emulator.md#4-speed-control) |
| 2.4 | new | `term.h` library (`cls`, `gotoxy`, `keyready`, `getkey`, `waittick`) | [03](03-bcos-bdos.md#6-terminal-and-keyboard-for-programs) |
| 2.5 | new | full-screen editor (TextEd 2.0) | [07](07-tools-and-games.md) |
| 2.6 | new | `more`, the file manager, `calc` 2.0, theodore v2 | [07](07-tools-and-games.md) |
| 2.7 | new | the turn-based grid game and the snake-style game, with screen goldens | [07](07-tools-and-games.md#games) |
| 2.8 | new | bcBASIC spike: the core loop's speed on the emulator, go / no-go | [06](06-language.md#recommendation-a-basic-written-in-b-with-an-assembly-core) |

**Exit:** the machine has a screen and a pollable keyboard; a full-screen editor and a real-time game run in the console
and the web console; release `bc64-v2.0-preview` (or keep it on master until phase 3).

## Phase 3: the bc8184 CPU and ABI v3

| Step | Issue | What | Page |
|---|---|---|---|
| 3.1 | #215 | decision record: the bc8184 instruction set (from the profile of 1.2), the `bsbi` pair, ABI v3 | [01](01-machine.md#cpu-bc8184) |
| 3.2 | new | ISA module + CPU + `bc81asmc` (`--cpu`, `.cpu`) for `bsbi`, frame-relative and pair-indirect ld/st | [01](01-machine.md), [04](04-basm.md) |
| 3.3 | new | BASM encoder tables generated from the ISA module; the same instructions in BASM | [04](04-basm.md#1-new-instructions-without-a-second-encoder) |
| 3.4 | new | `bc --cpu bc8184` templates, runtime variant, then BCC3's templates; identity tests; measure size and speed | [05](05-bcc.md#2-code-generation-for-the-bc8184-abi-v3) |
| 3.5 | new | `cmp`, `sar`/`sxt`, signed conditions, `cpy`/`fil`, `brk` (one group per story) | [01](01-machine.md) |
| 3.6 | #25 | B 2.0: signed `int`/`sbyte`, negative literals | [06](06-language.md) |
| 3.7 | #23, #27 | indexing, pointer types, type checking (B 1.7) | [06](06-language.md) |
| 3.8 | new | `bdb`, the on-machine debugger; bcOS 1.3 version call (#35) | [07](07-tools-and-games.md), [03](03-bcos-bdos.md) |
| 3.9 | new | rebuild the discs with bc8184 code; record the toolchain speed against 1.2's profile | — |

**Exit:** the toolchain, bdos and the apps run as bc8184 code on the bc64-2 profile and as bc8183 code on the bc64
profile, both from the same sources; the `texted.b` compile is measurably faster (target 2× or more).

## Phase 4: memory (RAM disc, banks, BC128)

| Step | Issue | What | Page |
|---|---|---|---|
| 4.1 | new | RAM disc device and the bdos drive `M:` | [01](01-machine.md#memory-banking), [03](03-bcos-bdos.md#2-files-and-handles) |
| 4.2 | #39, #40, #42 | bdos 2.0: catalog v2 (exact lengths, dates, load address), linear sectors, converter and v1 read path | [03](03-bcos-bdos.md#3-the-format-change-catalog-v2) |
| 4.3 | new | bank window at `0x8000`; banked data in B (a library), the full-screen editor and the compiler's tables in a bank | [01](01-machine.md#memory-banking) |
| 4.4 | new | BLINK overlays (disc and bank) | [05](05-bcc.md#4-blink) |
| 4.5 | #36 | ROM page and bcOS 2.0 (console driver, error texts, `b`, disassembler, `brk` handler) | [03](03-bcos-bdos.md#bcos-20) |
| 4.6 | new | name the machine (BC128) and release | [01](01-machine.md#name) |

**Exit:** a release of the new generation with banked memory, bdos 2.0 and bcOS 2.0.

## Phase 5: links, pixels and languages

Independent tracks; the owner picks the order.

| Track | Steps | Page |
|---|---|---|
| network | serial device (TCP, `BroadcastChannel`), `SER:`, `term`, `xfer`, the two-player game | [01](01-machine.md#4-serial-port-and-networking), [07](07-tools-and-games.md) |
| BASIC | bcBASIC 1.0 (line mode), then its screen, key, tick and sound statements | [06](06-language.md) |
| language | B 2.0 structs (#26), globals in object mode, function pointers, `switch` | [06](06-language.md) |
| graphics | the video card (text with redefinable characters, tiles and sprites), canvas in the web console, a sprite game | [01](01-machine.md#2-a-terminal-on-the-printer-port-0x1-then-a-video-card) |
| sound | tone device, Web Audio | [01](01-machine.md#5-sound-optional) |
| storage | hard disc, user areas (bdos 2.1) | [03](03-bcos-bdos.md#4-directories-or-user-areas) |
| self-hosting | the toolchain builds itself on the machine, byte-identical | [05](05-bcc.md#5-self-hosting) |

## What stays out

- interrupts (G8), a 16-bit CPU, a different emulator language (G10);
- internet access from the emulator without an owner-approved allow-list;
- a second compiled language before BASIC;
- macros in the assemblers.

## Effort, roughly

Counted in stories of the size the `/grind` workflow has delivered (one issue, one PR):

| Phase | Stories | Character |
|---|---|---|
| 0 | 10–14 | mostly bdos and B; low risk |
| 1 | 6–8 | emulator internals; risk is behaviour drift, held by goldens |
| 2 | 8–10 | new devices and the first full-screen programs; the screen model is the tricky part |
| 3 | 10–14 | touches every toolchain component; the most coordination |
| 4 | 8–10 | format change and memory map; the most risk to existing discs |
| 5 | 15+ | open-ended |

## How progress is measured

- **Speed:** instructions and host seconds for the `texted.b` compile, the `BDOS.SYS` link and a boot, recorded after
  each phase (the profile of step 1.2 is the baseline).
- **Size:** `scripts/code_size.py` rows; `BDOS.SYS` and the toolchain passes against their budgets.
- **Compatibility:** the bc64 e2e set passes on both profiles at every step.
- **Use:** the number of things a newcomer can do in the web console without reading the docs (editor, a game, BASIC).
