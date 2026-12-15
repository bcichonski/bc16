# bc64-2: development route

Part of the [bc64-2 analysis](README.md). This page is the order of work across all the other pages. Each step names
the page that explains it; existing issues are given by number, and "new" marks a step that has no issue yet. Nothing
here is filed or started: the owner decides first ([README.md](README.md#decisions-for-the-owner)).

## The shape of the route

```
 phase 0            phase 1                          phase 2                phase 3              phase 4
 bc64 1.1     ──►   two experiments,          ──►    promote what     ──►   storage, then  ──►   links, pixels,
 (narrow)           side by side (bc64 + host)       met its budget         memory               languages
     │                   │                                │                      │                     │
 return codes,      A: frame-relative ld/st          bc8184 in BASM,       RAM disc, catalog     serial, BASIC 1.0,
 chaining,             under ABI v2 (prototype)      BCC3, runtime;        v2 (new images),      video card, sound,
 PRE hash              + profiler                    editor and game       opt-in bank window    hard disc,
                    B: screen mode, keys, tick       on the device         with one program,     self-hosting
                       + one demo on the bc8183      contracts; B 1.7      BC128
                    line-mode BASIC prototype
```

Why this order (revised after the critique, [09-critique.md](09-critique.md)):

1. **A narrow usability release first.** Return codes with fatal cleanup, then chaining (#132) and scripts (#44), and the
   PRE hash: they remove the most annoying part of using the machine today and need no new hardware. Open bugs and
   polish go on in parallel; they do not gate anything.
2. **Experiments before commitments.** The two big bets (a new CPU and a screen) are each tried as small prototypes,
   side by side, with budgets written down first. Neither waits for an emulator speed-up: the emulator work (profiler,
   profiles, the performance pass) runs alongside and is measured, not used as a gate.
3. **Promote only what met its budget.** The CPU forms that pay are ported to BASM and BCC; the screen is proven by a
   small editor and a real-time game before the bigger app list.
4. **Storage before memory, in separate steps.** A RAM disc and catalog v2 need no memory-map change; the bank window
   is opt-in and is proven by one data-heavy program before anything depends on it.
5. **Links, pixels and the easy language last**, as tracks the owner can order freely. The BASIC prototype starts early
   (phase 1) because its numbers inform the toolchain and memory work.

## Phase 0: bc64 1.1 (narrow)

No machine change. Ships as `bc64-v1.1`.

| Step | Issue | What | Page |
|---|---|---|---|
| 0.1 | new | return codes kept through `bdio_run`; success, failure and fatal cleanup defined | [03](03-bcos-bdos.md#1-process-chaining-scripts-redirection) |
| 0.2 | #132 | `bdio_chain`; `bcc NAME` runs all passes and `blink` | [03](03-bcos-bdos.md), [05](05-bcc.md) |
| 0.3 | #44 | batch files, `if errorlevel`, `autoexec.bat` | [03](03-bcos-bdos.md) |
| 0.4 | #249 | PRE `#define` hash (BCC and BASM), with the gain measured | [04](04-basm.md), [05](05-bcc.md) |

**Exit:** one command builds a program on the machine; scripts run and see return codes; `bc64-v1.1` released.

**Off the critical path, any time:** `ren` and the small utilities (#45, #46, help pages), BLINK sections and host
diagnostics (#236, #28, #230), open bugs and test hygiene (#239, #63, #70, #205), web console polish (#264–#273, #289),
the text adventure engine, B 1.6 (`break`, `continue`, `for`, escapes; #21, #22).

## Phase 1: two experiments, side by side

| Step | Issue | What | Page |
|---|---|---|---|
| 1.1 | new | emulator profiler (instructions per routine by `.map`); profile the toolchain and record where the time goes | [02](02-emulator.md#5-debugging), [01](01-machine.md#measure-first) |
| 1.2 | new | machine profiles (`--machine bc64`/`bc64-2`) and ISA feature tags; the bc64 e2e set passes on both | [02](02-emulator.md#2-machine-profiles-one-emulator-two-generations) |
| 1.3 | #215 | **experiment A**: `bsbi` mirroring the stack head, frame-relative and pair-indirect ld/st, in the ISA module, CPU, `bc81asmc` and the host `bc` templates only (no BASM/BCC yet); the budget: guest instructions and size for the `texted.b` compile and `BDOS.SYS`; tests for recursion, nested arguments, bdio calls and fatal recovery | [01](01-machine.md#the-abi-a-prototype-under-abi-v2-first-abi-v3-only-if-it-pays), [05](05-bcc.md#2-code-generation-for-the-bc8184) |
| 1.4 | new | **experiment B**: display port with explicit screen mode, keyboard port `0x9` (status, consume, extended keys), readable tick counter; both front ends; one demo on the bc8183 (a timed grid game with an assembly inner loop), with a frame budget measured on both hosts | [01](01-machine.md#devices), [02](02-emulator.md#3-host-side-of-the-new-devices) |
| 1.5 | new | line-mode integer BASIC prototype on the bc64; size, memory and speed measured | [06](06-language.md#recommendation-a-basic-written-in-b-with-an-assembly-core) |
| 1.6 | new | emulator performance pass (stretch 5–10× natively, browser measured separately), byte-identical goldens | [02](02-emulator.md#1-a-performance-pass-prerequisite) |
| 1.7 | #178 | disassembler on the ISA table | [04](04-basm.md) |

**Exit:** each experiment has its numbers against its budget, and the owner decides which to promote (M5, M4).

## Phase 2: promote what met its budget

| Step | Issue | What | Page |
|---|---|---|---|
| 2.1 | new | BOF v1.1: CPU level and ABI version in objects; both linkers refuse a mix | [04](04-basm.md#1-new-instructions-without-a-second-encoder) |
| 2.2 | new | BASM: a generated encoder table for one instruction family, both passes measured; then the promoted forms | [04](04-basm.md) |
| 2.3 | new | BCC3 templates and the runtime variant for the promoted forms; identity and execution tests | [05](05-bcc.md#2-code-generation-for-the-bc8184) |
| 2.4 | new | `term.h`; a small editor viewport, then the full-screen editor (TextEd 2.0) | [03](03-bcos-bdos.md#6-terminal-and-keyboard-for-programs), [07](07-tools-and-games.md) |
| 2.5 | new | the real-time game with cell goldens; `more` | [07](07-tools-and-games.md#games) |
| 2.6 | new | `cmp`, signed branches, `sar`/`sxt`, `cpy`/`fil` (explicit count), `brk` (one group per story, each with its measured gain) | [01](01-machine.md) |
| 2.7 | #23, #27 | B 1.7: pointer types, indexing, type checking | [06](06-language.md) |
| 2.8 | new | B 2.0 type rules written down; signed `int`/`sbyte` (#25) | [06](06-language.md) |
| 2.9 | new | `bdb`, the on-machine debugger; bcOS 1.3 version call (#35) | [07](07-tools-and-games.md), [03](03-bcos-bdos.md) |

**Exit:** the toolchain, bdos and the apps run as bc8184 code on the bc64-2 profile and as bc8183 code on the bc64
profile, from the same sources; a full-screen editor and a real-time game run in both front ends.

## Phase 3: storage, then memory

| Step | Issue | What | Page |
|---|---|---|---|
| 3.1 | new | RAM disc device (DMA) and the drive `M:`; the toolchain's `.TOK`/`.IR` on it, benchmarked | [01](01-machine.md#memory-banking), [03](03-bcos-bdos.md#2-files-and-handles) |
| 3.2 | #39, #40, #42 | bdos 2.0: catalog v2, linear sectors, the boot descriptor; converter to a new image; v1 read path | [03](03-bcos-bdos.md#3-the-format-change-catalog-v2) |
| 3.3 | new | opt-in bank window at `0x8000`: linker layout with a hole, bounded stacks, resident trampolines, bdos and DMA rules; proven with one data-heavy program | [01](01-machine.md#memory-banking) |
| 3.4 | new | BLINK overlays (disc and bank) | [05](05-bcc.md#4-blink) |
| 3.5 | new | name the machine (BC128) and release | [01](01-machine.md#name) |

**Exit:** a release of the new generation with a RAM disc, bdos 2.0 and opt-in banked memory.

## Phase 4: links, pixels and languages

Independent tracks; the owner picks the order.

| Track | Steps | Page |
|---|---|---|
| network | serial device contract and a loopback transfer first, then TCP and `BroadcastChannel`, `SER:`, `term`, `xfer`, the two-player game | [01](01-machine.md#4-serial-port-and-networking), [07](07-tools-and-games.md) |
| BASIC | bcBASIC 1.0 (from the phase 1 prototype), then its screen, key, tick and sound statements | [06](06-language.md) |
| language | B 2.0 structs (#26), globals in object mode, function pointers, `switch` | [06](06-language.md) |
| graphics | the video card: a text or tile demo sets the VRAM and bandwidth budget, then sprites; canvas in the web console, a sprite game | [01](01-machine.md#2-a-terminal-on-the-printer-port-0x1-then-a-video-card) |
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
| 0 | 4–6 (plus the off-path items, 8–12) | bdos and B; low risk |
| 1 | 8–10 | two prototypes, profiling and emulator internals; risk is behaviour drift, held by goldens and budgets |
| 2 | 12–16 | touches every toolchain component and the first full-screen programs; the most coordination |
| 3 | 8–10 | format change and memory layout; the most risk to existing discs |
| 4 | 15+ | open-ended |

## How progress is measured

- **Speed:** instructions and host seconds for the `texted.b` compile, the `BDOS.SYS` link and a boot, recorded after
  each phase as guest instructions and native and browser wall time (the profile of step 1.1 is the baseline).
- **Size:** `scripts/code_size.py` rows; `BDOS.SYS` and the toolchain passes against their budgets.
- **Compatibility:** the bc64 e2e set passes on both profiles at every step.
- **Use:** the number of things a newcomer can do in the web console without reading the docs (editor, a game, BASIC).
