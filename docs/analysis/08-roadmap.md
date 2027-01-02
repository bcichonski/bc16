# bc64-2: development route

Part of the [bc64-2 analysis](README.md). This page is the order of work across all the other pages. Each step names
the page that explains it and links its issue. The issues of phases 1 and 2 were filed on 2026-12-15
([#299](https://github.com/bcichonski/bc16/issues/299)–[#311](https://github.com/bcichonski/bc16/issues/311)). The owner's decisions are in [README.md](README.md#decisions-for-the-owner).

**Status on 2026-12-30:** phases 1 (bc64+) and 2 (BC128) are under way. Phases 3 and 4 are not started. ✅ marks a delivered story.
All steps of phase 1 except 1.7 are done: 1.1 ✅ #299, 1.2 ✅ #215, 1.3 ✅ #300, 1.4 ✅ #301, 1.5 ✅ #302, 1.6 ✅ #303, 1.8 ✅ #304,
1.9 ✅ #318, 1.10 ✅ #327. In step 1.7, 14 stories are done and the open ones are listed in its row. Phase 2 now has the memory bus chip (#305) and [bc128 discs](../05-bdos.md#bc128-layout) (#306, #307).

**M7 — decided (owner, 2026-12-30).** The shell stays in bank 7 to share libraries and keep its
buffers visible to bdio. Bank 0 is the fallback if bdos outgrows bank 7. The common area takes
2 KB at `0xf800–0xffff` in bank 3. Programs start at `0x4000` (#307).
The bc64+ release is `bc64-v2.0`.

## The shape of the route

The owner's order (2026-12-14): **first bc64+**, the same 64 KB machine with the bc8186 CPU, BASM and BCC for it, and
improvements and bug fixes; **then BC128**, the banked memory, designed with bc64+'s measured sizes. The owner's cut
(2026-12-15): no separate bc64 1.1 release before bc64+, no profiler, no disassembler or debugger; the new compiler and
assembler versions are for the bc8186 only; the emulator speed-up stays. One exception (owner, 2026-12-29): the web console CPU window #271 is built (✅ PR #343).

```
 phase 1                           phase 2                    phase 3          phase 4
 bc64+                      ──►    BC128               ──►    storage    ──►   links, pixels,
 CPU bc8186, 64 KB                 banked memory              bdos 2.0         languages
     │                                 │                          │                │
 experiment A (host only),     memory bus chip, 8 banks;   catalog v2,      serial, video,
 then BASM, BCC3, runtime      bdos in bank 7, common      new images       sound, hard disc,
 for the bc8186; the other     area in bank 3, programs                     self-hosting
 groups; emulator speed-up;    at 0x4000 now, RAM disc
 bug fixes; sizes for BC128

 parallel tracks from phase 1: screen, keys and tick (experiment B → editor → game) · BASIC prototype · B 1.7 / 2.0
```

Why this order:

1. **The CPU before the memory.** bc64+ changes every program's code, so `BDOS.SYS`, the toolchain passes and the apps
   get new sizes. BC128's layout (what fits in bdos's bank, how big the common area is) depends on those sizes and on
   the stack depths measured on bc64+ in step 1.8.
2. **Experiments before commitments.** The frame instructions are tried on the host first (experiment A) with budgets
   written down; only what met its budget goes into BASM and BCC. The numbers are the emulator's total guest
   instructions and the code sizes, which exist today; no profiler is built. The emulator speed-up runs alongside and
   is measured, not used as a gate.
3. **One target per toolchain version.** Current tools build for bc128. Use the released tools for legacy discs.
4. **Memory.** The [bc128 layout](01-machine.md#memory-bc128) keeps bdos in bank 7. Released discs
   still run with the reset mapping.
5. **Screen, BASIC and the language** run as parallel tracks: they need neither the new CPU nor banking.

## Phase 1: bc64+ (the bc8186 CPU and its toolchain)

Same memory map, new CPU. Every bc64 program runs unchanged (M2).

| Step | Issue | What | Page |
|---|---|---|---|
| 1.1 ✅ | [#299](https://github.com/bcichonski/bc16/issues/299) | machine profiles (`--machine bc64` / `bc64+`, later `bc128`) and ISA feature tags, so the bc64 profile stops on a bc8186 instruction; the bc64 e2e set passes on both; the bc64 baseline numbers (total guest instructions for the `texted.b` compile, the `BDOS.SYS` link and a boot; the sizes) recorded. **Done (PR #313, 2026-12-21):** `--machine bc64` / `bc64+`, `bc81asmc --cpu`, CPU feature tags with a clean stop; baseline in [01-emulator.md](../01-emulator.md#performance): boot 52,742, `texted.b` compile 368,865,750, `BDOS.SYS` link 42,028,346 guest instructions. The #299 pipeline did not run the full e2e set on bc64+ (D-6). Since #301 all tiers default to bc64+ | [02](02-emulator.md#2-machine-profiles-one-emulator-two-generations) |
| 1.2 ✅ | [#215](https://github.com/bcichonski/bc16/issues/215) | **experiment A**: the pairs `esei` and `xsxi`, `xsxi` mirroring the stack head, the frame instructions, written `mov` (`#[xsxi+o]`, constant, register or pair offset; constant stores; the address form; `mov xsxi, pp`), in the ISA module, CPU, `bc81asmc` and the host `bc` templates only (no BASM/BCC yet); the budget: total guest instructions and size for the `texted.b` compile and `BDOS.SYS`; tests for recursion, nested arguments, bdio calls and fatal recovery. **Done (PR #314, 2026-12-22):** guest instructions -61 % for the `texted.b` compile, images -6 to -9 %; known limit for step 1.4: the 16-bit register-register ALU form with `esei`/`xsxi` as its first pair crashed instead of stopping cleanly ([#315](https://github.com/bcichonski/bc16/issues/315), fixed since: ✅ PR #335); **M5 decided (owner, 2026-12-22):** the initial compiler forms were the short-offset frame load/store (`E3`) and `mov xsxi, pp` (`E6`) | [01](01-machine.md#frame-instructions), [results](01-machine.md#experiment-a-results-215), [05](05-bcc.md#2-code-generation-for-the-bc8186) |
| 1.3 ✅ | [#300](https://github.com/bcichonski/bc16/issues/300) | **Done (PR #320, 2026-12-23).** BASM gained generated tables for short `E3` and `mov xsxi, pp` (C32). Step 1.9 completed the frame forms. Both assemblers and compilers switched from `.mv` to `mov pp, :label`. Both assemblers also accept `mov pp, 0xHHHH`. The bc8183 tables remain hand-written. | [04](04-basm.md), [measurements](../06-bcc64.md#bc8186-forms-and-the-generated-table-300) |
| 1.4 ✅ | [#301](https://github.com/bcichonski/bc16/issues/301) | BCC3 and host `bc` emit bc8186 code only: templates and runtime for short `E3` and `mov xsxi, pp`; identity and execution tests. ✅ PR #328 (2026-12-28). Step 1.9 added `E5`. Its follow-ups are done: the Python API default ✅ [#327](https://github.com/bcichonski/bc16/issues/327) (step 1.10), the ALU crash ✅ [#315](https://github.com/bcichonski/bc16/issues/315) (PR #335) | [05](05-bcc.md#2-code-generation-for-the-bc8186) |
| 1.5 ✅ | [#302](https://github.com/bcichonski/bc16/issues/302) | **Done (PR #330, 2026-12-28).** The bc8186 and both assemblers support `cpl esei`, `cpr esei` and `fil esei`. Each byte takes one execution. `std` uses them for `memcpy`, `mfill` and hence `mzero`. The bcOS ROM keeps its loops. `E7` and `5F D_` remain reserved for signed support. | [01](01-machine.md#block-copy-and-fill), [measurements](../01-emulator.md#performance) |
| 1.6 ✅ | [#303](https://github.com/bcichonski/bc16/issues/303) | emulator performance pass (stretch 5–10× natively, browser measured separately), byte-identical goldens. **Done (PR #336, 2026-12-29):** registers and flags as ints, a 256-entry decode table, inline fetch, a fast loop without tracing, 16-entry port lists; about 1.3 M instructions/s natively and 0.6–0.65 M in Chrome, [measurements](../01-emulator.md#performance) | [02](02-emulator.md#1-a-performance-pass-prerequisite) |
| 1.7 | — | improvements and bug fixes. **Done:** #63 ✅ PR #316 (memory bus checks), #70 ✅ PR #317 (`ftool` import), #205 ✅ PR #321 (count pins in tests), #319 ✅ PR #324 (test review), #239 ✅ PR #326 (tape load address), #249 ✅ PR #331 (PRE `#define` hash in BCC and BASM, [measurements](../06-bcc64.md#pre-lookup-measurements-249)), #35 ✅ PR #332 (bcOS 1.3 version call), #45 ✅ PR #333 (boot loader reads the real length, D22), #46 ✅ PR #334 (debug leftovers), #315 ✅ PR #335 (16-bit ALU stop), #28 ✅ PR #338 (host diagnostics with file, line, column and caret), #36 ✅ PR #346 (`--protect-rom`), #264 ✅ PR #296 (`.bdd` upload, came with #295; `.btap` dropped by the owner). Outside the original list: #271 ✅ PR #343 (web console CPU window, owner exception), #132 ✅ (the owner reopened chaining on 2026-12-29, and `bcc hello` now builds through BLINK). **Open:** #230 (runtime checks; draft PR #340, blocked), #236 (BLINK section numbers), #337 (BCC and BCC2 column and caret, left out of #28, D-1), #347 (`srcbcc.bdd` overflows: `makesrcdisc` fails and blocks the Pages deployment), #322 (deferred rows of the #319 test review), #323 (runtime trace of `MODULE_USES`), web console polish (#265–#269, #289), `ren` and the small utilities, help pages | |
| 1.8 ✅ | [#304](https://github.com/bcichonski/bc16/issues/304) | **Done (PR #344, 2026-12-29).** [bc64+ measurements](../01-emulator.md#bdos-size-and-stack-depths) cover the 13,136 B `BDOS.SYS` image, both bdos stacks and every disc program's CPU stack. The observed peaks of 90 B for bdos variables and 154 B for the session CPU stack informed the M7 decisions | [01](01-machine.md#memory-bc128) |
| 1.9 ✅ | [#318](https://github.com/bcichonski/bc16/issues/318) | **Done (PR #342, 2026-12-29, G25).** BASM matches the host on all 30 frame forms, including all four offsets for `E3`–`E5` and both directions of `E6`. Host `bc` and BCC3 emit short `E5` constant stores. B has no `&x`, so `E4` is assembly only. Compiler use of long, register and pair offsets and `mov pp, xsxi` still needs M5 measurements. | [04](04-basm.md), [05](05-bcc.md#2-code-generation-for-the-bc8186), [measurements](../01-emulator.md#performance) |
| 1.10 ✅ | [#327](https://github.com/bcichonski/bc16/issues/327) | **Done (PR #345, 2026-12-29, G23).** The host `bc` Python API has no `cpu` parameter and gives the CLI's bc8186 code. The compiler unit tests that pinned the bc8183 templates and the C21 entries now check the bc8186 forms. The bc8183 template set is removed; the eight C21 entries stay in `runtime.basm` (#220 covers their removal). 138 built files and the flat `.basm` of 13 bdos programs are byte-identical to origin/master `200a1d2` (follow-up of #301 D-6, owner, 2026-12-28) | [05](05-bcc.md#2-code-generation-for-the-bc8186) |

**Exit:** the toolchain, bdos and the apps are rebuilt as bc8186 code and run on the bc64+ profile; the bc64 profile
keeps running the bc64 release's binaries; the sizes of step 1.8 are recorded; bc64+ is released.

## Phase 2: BC128 (banked memory)

The design is in [01-machine.md](01-machine.md#memory-bc128); phase 1's numbers fix its sizes.

| Step | Issue | What | Page |
|---|---|---|---|
| 2.1 ✅ | [#305](https://github.com/bcichonski/bc16/issues/305) | **Implemented (#305, E23).** `bc128` maps eight 16 KB banks into four slots through [ports `0x6` and `0x4`](../01-emulator.md#memory-bus-chip). The legacy disc boots with banks 0–3. | [01](01-machine.md#memory-bc128), [02](02-emulator.md) |
| 2.2 ✅ | [#306](https://github.com/bcichonski/bc16/issues/306) | The installer copies page 0 and the kernel to bank 7. The common area in bank 3 holds the CPU stack, shared data and bank switching code (D24). | [01](01-machine.md#memory-bc128), [03](03-bcos-bdos.md) |
| 2.3 ✅ | [#307](https://github.com/bcichonski/bc16/issues/307) | bdos 1.5 loads programs at `0x4000`. The shell checks the descriptor and programs check the layout at start-up. The tools build only for bc128 (D25). | [bdos](../05-bdos.md#bc128-layout), [compiler](../03-compiler.md#program-start-on-bc128) |
| 2.4 ✅ | [#308](https://github.com/bcichonski/bc16/issues/308) | The B library `bank` maps data banks 4–6. TextEd holds 48 KB of line records in them (D26). | [bdos](../05-bdos.md#data-banks), [TextEd](../05-bdos.md#texted-memory-map) |
| 2.5 | [#309](https://github.com/bcichonski/bc16/issues/309) | Settle how the RAM disc `M:` and programs share banks 4–6. Benchmark the toolchain with `.TOK` and `.IR` on `M:`. | [03](03-bcos-bdos.md#2-files-and-handles) |
| 2.6 | [#310](https://github.com/bcichonski/bc16/issues/310) | Loader library and loading overlays on demand. The owner left call stubs out of the toolchain. | [05](05-bcc.md#4-blink) |
| 2.7 | [#311](https://github.com/bcichonski/bc16/issues/311) | name the machine (BC128) and release | [01](01-machine.md#name) |
| 2.8 ✅ | [#367](https://github.com/bcichonski/bc16/issues/367) | **Done (C35, G27).** `#stack` places the B stack. `#overlay` places code in fixed or banked memory on bc128. Both linkers write a separate `.OVR` file for each overlay with kept bytes. | [compiler](../03-compiler.md), [07](../07-toolchain-design.md#programs-bigger-than-memory) |
| 2.9 | [#364](https://github.com/bcichonski/bc16/issues/364), [#365](https://github.com/bcichonski/bc16/issues/365), [#366](https://github.com/bcichonski/bc16/issues/366) | #364–#366 can use `#stack` and `#overlay` for one assembler, fewer compiler passes and a single linker with tables in data banks. **#366 must make room first.** BLINK is 20,843 bytes and ends at `0x916b`. Only 661 bytes of code room remain below `#heap 0x9400`, down from 3,638. The owner sets the order. The release (2.7) does not wait for it. | [06-bcc64](../06-bcc64.md) |

**Exit:** BC128 boots both layouts: the legacy disc runs every bc64 and bc64+ program unchanged, and the 128 system disc
runs programs built for its layout with access to data banks.

## Phase 3: storage

| Step | Issue | What | Page |
|---|---|---|---|
| 3.1 | [#39](https://github.com/bcichonski/bc16/issues/39), [#40](https://github.com/bcichonski/bc16/issues/40), [#42](https://github.com/bcichonski/bc16/issues/42) | bdos 2.0: catalog v2, linear sectors (**done** in bdio and the loader on v1, #40), the boot descriptor; converter to a new image; v1 read path. **Open** #39 (catalog v2 and boot descriptor) and #42 (load addresses). | [03](03-bcos-bdos.md#3-the-format-change-catalog-v2) |
| 3.2 | [#362](https://github.com/bcichonski/bc16/issues/362) | Stop a bdio write past 255 sectors with an error. The sector count wraps and the write reports success. | [bdio](../05-bdos.md#buffered-io) |
| 3.3 | [#363](https://github.com/bcichonski/bc16/issues/363) | Save texts over 32 KB in TextEd with catalog v2. Depends on #39 in step 3.1. | [TextEd](../05-bdos.md#texted-file-format) |

**Exit:** a release with bdos 2.0.

## Parallel tracks (from phase 1)

They need neither the bc8186 nor banking; the owner orders them freely.

| Track | Steps | Page |
|---|---|---|
| screen, keys, tick | **experiment B**: display port with explicit screen mode, keyboard port `0x9` (status, consume, extended keys), readable tick counter; both front ends; one demo on the bc8183 (a timed grid game with an assembly inner loop), with a frame budget measured on both hosts; then `term.h`, a small editor viewport, the full-screen editor (TextEd 2.0), the real-time game with cell goldens, `more` | [01](01-machine.md#devices), [02](02-emulator.md#3-host-side-of-the-new-devices), [07](07-tools-and-games.md) |
| BASIC | line-mode integer BASIC prototype on the bc64; size, memory and speed measured | [06](06-language.md#recommendation-a-basic-written-in-b-with-an-assembly-core) |
| language | B 1.6 (`break`, `continue`, `for`, escapes; #21, #22), B 1.7 (pointer types, indexing, type checking; #23, #27), B 2.0 type rules and signed `int`/`sbyte` (#25, as runtime routines; the CPU keeps encodings reserved for signed support) | [06](06-language.md) |
| B address operator | [#341](https://github.com/bcichonski/bc16/issues/341) (follow-up to step 1.9, D-2). Define unary `&x` for a frame variable, add the syntax and IR operation, and compile it to `E4` in host `bc` and BCC3. | [06](06-language.md), [05](05-bcc.md#2-code-generation-for-the-bc8186) |
| content | the text adventure engine | [07](07-tools-and-games.md) |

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
- macros in the assemblers;
- by the owner's cut (2026-12-15): the bc64 1.1 release of the earlier draft (return codes and batch files
  #44; the PRE hash #249 was completed in step 1.7), the emulator profiler, the disassembler #178, the debuggers (the emulator monitor and `bdb`)
  and with them the `brk` instruction, and bc8183 output from the new BASM, BCC and host `bc`. The analysis pages keep
  their descriptions in case they come back.

## Effort, roughly

Counted in stories of the size the `/grind` workflow has delivered (one issue, one PR):

| Phase | Stories | Character |
|---|---|---|
| 1 (bc64+) | 14–18, with the fixes of step 1.7 | touches every toolchain component; the most coordination; risk is behaviour drift, held by goldens and budgets |
| 2 (BC128) | 8–10 | a second memory layout and a split bdos; the most risk to the system software, none to legacy discs |
| 3 | 3–4 | format change; the most risk to existing discs |
| parallel tracks | 10–14 | screen and games, BASIC prototype, B 1.6–2.0 |
| 4 | 15+ | open-ended |

## How progress is measured

- **Speed:** instructions and host seconds for the `texted.b` compile, the `BDOS.SYS` link and a boot, recorded after
  each phase as guest instructions and native and browser wall time (the bc64 numbers of step 1.1 are the baseline; the recorded table is in [01-emulator.md](../01-emulator.md#performance)).
- **Memory:** `BDOS.SYS` and its stack depths (step 1.8) against bank 7's 16 KB; every program's CPU-stack depth
  against the common area.
- **Size:** `scripts/code_size.py` rows; `BDOS.SYS` and the toolchain passes against their budgets.
- **Compatibility:** the bc64 e2e set passes on both profiles at every step.
- **Use:** the number of things a newcomer can do in the web console without reading the docs (editor, a game, BASIC).
