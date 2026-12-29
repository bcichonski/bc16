# bc64-2: development route

Part of the [bc64-2 analysis](README.md). This page is the order of work across all the other pages. Each step names
the page that explains it and links its issue. The issues of phases 1 and 2 were filed on 2026-12-15
([#299](https://github.com/bcichonski/bc16/issues/299)–[#311](https://github.com/bcichonski/bc16/issues/311)). The owner's decisions are in [README.md](README.md#decisions-for-the-owner).

**Status on 2026-12-28:** phase 1 is under way. Steps 1.1–1.6 are done ✅ (#299 PR #313, #215 PR #314, #300 PR #320,
#301 PR #328, #302, #303 PR #336). In step 1.7 #63 (PR #316), #70 (PR #317), #205 (PR #321), #319 (PR #324), #239 (PR #326), #45 (D22) and #46 are done.
Next: the rest of step 1.7, then step 1.8 ([#304](https://github.com/bcichonski/bc16/issues/304)). Phases 2–4 are not started.

## The shape of the route

The owner's order (2026-12-14): **first bc64+**, the same 64 KB machine with the bc8186 CPU, BASM and BCC for it, and
improvements and bug fixes; **then BC128**, the banked memory, designed with bc64+'s measured sizes. The owner's cut
(2026-12-15): no separate bc64 1.1 release before bc64+, no profiler, no disassembler or debugger; the new compiler and
assembler versions are for the bc8186 only; the emulator speed-up stays. One exception (owner, 2026-12-29): the web console CPU window #271 is built.

```
 phase 1                           phase 2                    phase 3          phase 4
 bc64+                      ──►    BC128               ──►    storage    ──►   links, pixels,
 CPU bc8186, 64 KB                 banked memory              bdos 2.0         languages
     │                                 │                          │                │
 experiment A (host only),     memory bus chip, 8 banks;   catalog v2,      serial, video,
 then BASM, BCC3, runtime      bdos in bank 7, common      new images       sound, hard disc,
 for the bc8186; the other     area in bank 3, programs                     self-hosting
 groups; emulator speed-up;    at 0x4000; RAM disc
 bug fixes; sizes for BC128

 parallel tracks from phase 1: screen, keys and tick (experiment B → editor → game) · BASIC prototype · B 1.7 / 2.0
```

Why this order:

1. **The CPU before the memory.** bc64+ changes every program's code, so `BDOS.SYS`, the toolchain passes and the apps
   get new sizes. BC128's layout (what fits in bdos's bank, how big the common area is) depends on those sizes and on
   stack depths nobody has measured yet. Doing the CPU first turns those guesses into numbers.
2. **Experiments before commitments.** The frame instructions are tried on the host first (experiment A) with budgets
   written down; only what met its budget goes into BASM and BCC. The numbers are the emulator's total guest
   instructions and the code sizes, which exist today; no profiler is built. The emulator speed-up runs alongside and
   is measured, not used as a gate.
3. **One target per toolchain version.** The new BASM, BCC and host `bc` emit bc8186 code only; bc8183 programs are the
   ones the bc64 releases already built, and they keep running on every later machine (the bc8186 is a superset).
4. **Memory as one designed step, not an opt-in window.** BC128 is a second memory layout next to the frozen legacy one
   (see [01-machine.md](01-machine.md#memory-bc128)), so no bc64 program is affected.
5. **Screen, BASIC and the language** run as parallel tracks: they need neither the new CPU nor banking.

## Phase 1: bc64+ (the bc8186 CPU and its toolchain)

Same memory map, new CPU. Every bc64 program runs unchanged (M2).

| Step | Issue | What | Page |
|---|---|---|---|
| 1.1 ✅ | [#299](https://github.com/bcichonski/bc16/issues/299) | machine profiles (`--machine bc64` / `bc64+`, later `bc128`) and ISA feature tags, so the bc64 profile stops on a bc8186 instruction; the bc64 e2e set passes on both; the bc64 baseline numbers (total guest instructions for the `texted.b` compile, the `BDOS.SYS` link and a boot; the sizes) recorded. **Done (PR #313, 2026-12-21):** `--machine bc64` / `bc64+`, `bc81asmc --cpu`, CPU feature tags with a clean stop; baseline in [01-emulator.md](../01-emulator.md#performance): boot 52,742, `texted.b` compile 368,865,750, `BDOS.SYS` link 42,028,346 guest instructions. The #299 pipeline did not run the full e2e set on bc64+ (D-6). Since #301 all tiers default to bc64+ | [02](02-emulator.md#2-machine-profiles-one-emulator-two-generations) |
| 1.2 ✅ | [#215](https://github.com/bcichonski/bc16/issues/215) | **experiment A**: the pairs `esei` and `xsxi`, `xsxi` mirroring the stack head, the frame instructions, written `mov` (`#[xsxi+o]`, constant, register or pair offset; constant stores; the address form; `mov xsxi, pp`), in the ISA module, CPU, `bc81asmc` and the host `bc` templates only (no BASM/BCC yet); the budget: total guest instructions and size for the `texted.b` compile and `BDOS.SYS`; tests for recursion, nested arguments, bdio calls and fatal recovery. **Done (PR #314, 2026-12-22):** guest instructions -61 % for the `texted.b` compile, images -6 to -9 %; known limit for step 1.4: the 16-bit register-register ALU form with `esei`/`xsxi` as its first pair still crashes instead of stopping cleanly ([#315](https://github.com/bcichonski/bc16/issues/315)); **M5 decided (owner, 2026-12-22):** the promoted forms are the short-offset frame load/store (`E3`) and `mov xsxi, pp` (`E6`) | [01](01-machine.md#frame-instructions), [results](01-machine.md#experiment-a-results-215), [05](05-bcc.md#2-code-generation-for-the-bc8186) |
| 1.3 ✅ | [#300](https://github.com/bcichonski/bc16/issues/300) | BASM for the bc8186: a generated encoder table for one instruction family, both passes measured; then the promoted forms, all written `mov` (width from the operands); `mov pp, :label` / `mov pp, 0xHHHH` replace `.mv` in both assemblers, every source and both compilers' output (same bytes) | [04](04-basm.md). **Done (PR #320, 2026-12-23):** BASM takes the promoted forms (M5: `E3` short-offset load and store, `mov xsxi, pp`) from a generated table (`src/basmtab.py`, C32); `mov pp, :label` / `mov pp, 0xHHHH` replace `.mv` in both assemblers, every source and the compilers' output (byte-identical). **Not promoted** (D-1, a flagged deviation from the issue body): the pair offset, the constant stores, the address form and `mov pp, xsxi`; they moved to step 1.9 ([#318](https://github.com/bcichonski/bc16/issues/318)). The bc8183 forms stay hand-written in BASM (D-3, a follow-up decided on the measurements in [06-bcc64](../06-bcc64.md)). **Size finding for step 1.9:** `BASM.PRG` grew to 28,297 B (+1,845, ~7 %), leaving 4,343 B of room; `BASM2.PRG` 24,503 B (room 8,137); passes +0.8 % / +0.9 % guest instructions |
| 1.4 ✅ | [#301](https://github.com/bcichonski/bc16/issues/301) | BCC3 and host `bc` emit bc8186 code only: templates and the runtime for the promoted forms; identity and execution tests. ✅ PR #328 (2026-12-28). Open: `E5`/`E4` templates → [#318](https://github.com/bcichonski/bc16/issues/318), Python API default → [#327](https://github.com/bcichonski/bc16/issues/327), ALU crash → [#315](https://github.com/bcichonski/bc16/issues/315) | [05](05-bcc.md#2-code-generation-for-the-bc8186) |
| 1.5 ✅ | [#302](https://github.com/bcichonski/bc16/issues/302) | **Done (2026-12-28).** The bc8186 and both assemblers support `cpl esei`, `cpr esei` and `fil esei`. Each byte takes one execution. `std` uses them for `memcpy`, `mfill` and hence `mzero`. The bcOS ROM keeps its loops. `E7` and `5F D_` remain reserved for signed support. | [01](01-machine.md#block-copy-and-fill), [measurements](../01-emulator.md#performance) |
| 1.6 ✅ | [#303](https://github.com/bcichonski/bc16/issues/303) | emulator performance pass (stretch 5–10× natively, browser measured separately), byte-identical goldens. **Done (PR #336):** registers and flags as ints, a 256-entry decode table, inline fetch, a fast loop without tracing, 16-entry port lists; about 1.3 M instructions/s natively and 0.6–0.65 M in Chrome, [measurements](../01-emulator.md#performance) | [02](02-emulator.md#1-a-performance-pass-prerequisite) |
| 1.7 | — | improvements and bug fixes: the PRE `#define` hash (#249 ✅ BCC and BASM, sum of all name bytes, [measurements](../06-bcc64.md#pre-lookup-measurements-249)), `ren` and the small utilities (#45 ✅ D22, #46 ✅, help pages), the bcOS version call (#35, done in bcOS 1.3), BLINK sections and host diagnostics (#236, #28 ✅ host part: the original file, line, column and caret; the BC64 column and caret are left out of #28, D-1, follow-up #337; #230), open bugs and test hygiene (#239 ✅ PR #326, #63 ✅ PR #316, #70 ✅ PR #317, #205 ✅ PR #321, #319 ✅ PR #324; the deferred rows of the #319 test review: #322, the runtime trace of `MODULE_USES` uses: #323), web console polish (#264–#269, #289; the `.bdd` part of #264 came with #295, PR #296) | |
| 1.8 | [#304](https://github.com/bcichonski/bc16/issues/304) | **measurements for BC128**: `BDOS.SYS` size as bc8186 code (shell and bdio separately), bdos's variable-stack and CPU-stack depth, every program's CPU-stack depth (a low-water mark of `sssi` kept by the test harness, not a profiler) | [01](01-machine.md#memory-bc128) |
| 1.9 | [#318](https://github.com/bcichonski/bc16/issues/318) | BASM for the remaining bc8186 frame forms that #300 left out (D-1): the `E3` pair offset (`mov #[xsxi+dsdi], esei`), the constant stores (`E5`), the address form (`E4`, `mov dsdi, [xsxi-0x04]`) and `mov pp, xsxi`, through the generated table of #300; byte-identical to `bc81asmc --cpu bc8186`. Also includes the host `bc` and BCC3 templates for constant stores (`E5`) and `&x` (`E4`), deferred from #301 (owner, 2026-12-26). Compiler use of pair offsets, long offsets and `mov pp, xsxi` still depends on M5 measurements. | [01](01-machine.md#encoding-sketch), [04](04-basm.md) |
| 1.10 | [#327](https://github.com/bcichonski/bc16/issues/327) | the host `bc` Python API defaults to the bc8186 like its CLI, and the compiler unit tests that still pin the bc8183 templates and the C21 entries move to the bc8186 forms; the bc8183 set is removed or kept with a reason; images byte-identical (follow-up of #301 D-6, owner, 2026-12-28) | [05](05-bcc.md#2-code-generation-for-the-bc8186) |

**Exit:** the toolchain, bdos and the apps are rebuilt as bc8186 code and run on the bc64+ profile; the bc64 profile
keeps running the bc64 release's binaries; the sizes of step 1.8 are recorded; bc64+ is released.

## Phase 2: BC128 (banked memory)

The design is in [01-machine.md](01-machine.md#memory-bc128); phase 1's numbers fix its sizes.

| Step | Issue | What | Page |
|---|---|---|---|
| 2.1 | [#305](https://github.com/bcichonski/bc16/issues/305) | the memory bus chip: 8 banks of 16 KB, four slots, two readable ports (a nibble per slot, `F` = keep), reset to banks 0–3; the `bc128` profile; legacy boot unchanged | [01](01-machine.md#memory-bc128), [02](02-emulator.md) |
| 2.2 | [#306](https://github.com/bcichonski/bc16/issues/306) | bdos for the 128 layout: its own copies of the bcOS routines it uses (use `cpl`/`cpr`/`fil` for copy and fill, #302); bdos in bank 7, switched into slot 0 per call; the common area at the top of bank 3 (stub, fatal escape, run and eject trampolines, bdos data, command line, CPU stack); the install done from bank 0 at boot | [01](01-machine.md#memory-bc128), [03](03-bcos-bdos.md) |
| 2.3 | [#307](https://github.com/bcichonski/bc16/issues/307) | programs for the 128 layout: `#code 0x4000`, a BOF/descriptor flag for the layout, the shell refuses a 128 program on the legacy layout and the reverse | [04](04-basm.md), [05](05-bcc.md) |
| 2.4 | [#308](https://github.com/bcichonski/bc16/issues/308) | data banks for programs (4–6): a B library to map a bank into slot 1 or 2; one data-heavy program proves it | [01](01-machine.md#memory-bc128) |
| 2.5 | [#309](https://github.com/bcichonski/bc16/issues/309) | RAM disc `M:` on free banks; the toolchain's `.TOK`/`.IR` on it, benchmarked | [03](03-bcos-bdos.md#2-files-and-handles) |
| 2.6 | [#310](https://github.com/bcichonski/bc16/issues/310) | BLINK overlays (disc and bank) | [05](05-bcc.md#4-blink) |
| 2.7 | [#311](https://github.com/bcichonski/bc16/issues/311) | name the machine (BC128) and release | [01](01-machine.md#name) |

**Exit:** BC128 boots both layouts: the legacy disc runs every bc64 and bc64+ program unchanged, and the 128 system disc
runs 128 programs with about 45 KB contiguous plus data banks.

## Phase 3: storage

| Step | Issue | What | Page |
|---|---|---|---|
| 3.1 | [#39](https://github.com/bcichonski/bc16/issues/39), [#40](https://github.com/bcichonski/bc16/issues/40), [#42](https://github.com/bcichonski/bc16/issues/42) | bdos 2.0: catalog v2, linear sectors, the boot descriptor; converter to a new image; v1 read path | [03](03-bcos-bdos.md#3-the-format-change-catalog-v2) |

**Exit:** a release with bdos 2.0.

## Parallel tracks (from phase 1)

They need neither the bc8186 nor banking; the owner orders them freely.

| Track | Steps | Page |
|---|---|---|
| screen, keys, tick | **experiment B**: display port with explicit screen mode, keyboard port `0x9` (status, consume, extended keys), readable tick counter; both front ends; one demo on the bc8183 (a timed grid game with an assembly inner loop), with a frame budget measured on both hosts; then `term.h`, a small editor viewport, the full-screen editor (TextEd 2.0), the real-time game with cell goldens, `more` | [01](01-machine.md#devices), [02](02-emulator.md#3-host-side-of-the-new-devices), [07](07-tools-and-games.md) |
| BASIC | line-mode integer BASIC prototype on the bc64; size, memory and speed measured | [06](06-language.md#recommendation-a-basic-written-in-b-with-an-assembly-core) |
| language | B 1.6 (`break`, `continue`, `for`, escapes; #21, #22), B 1.7 (pointer types, indexing, type checking; #23, #27), B 2.0 type rules and signed `int`/`sbyte` (#25, as runtime routines; the CPU keeps encodings reserved for signed support) | [06](06-language.md) |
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
- by the owner's cut (2026-12-15): the bc64 1.1 release of the earlier draft (return codes, chaining #132, batch files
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
