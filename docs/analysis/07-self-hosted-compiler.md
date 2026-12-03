# A B compiler running on the BC64: feasibility and design (analysis, 2026-11-09, updated 2026-11-19; compiler re-planned 2026-12-03 in #209)

Roadmap item 9 is "compiler running on the BC64". This page checks how realistic that is on
the machine as it is today (bcOS 1.2, bdos 1.1, 64 KB RAM, 128 KB discs), and proposes a
design: a disc-based compiler that writes object files, a separate linker that writes the
executable, and `#include`. Every number here was measured on the `bc64` branch on
2026-11-09, except the code density, the emulator speed and the compiler's sizes, discs and
speed budget, which were measured and re-planned on 2026-12-02/03 (#209); the
[appendix](#appendix-measurements) says how.

Related pages: [03-compiler.md](03-compiler.md) (host compiler analysis),
[05-bdos.md](05-bdos.md), and the references [../03-compiler.md](../03-compiler.md) and
[../05-bdos.md](../05-bdos.md).

## Short answers

| Question | Answer |
|---|---|
| Can a simple B compiler fit in user memory? | **Yes, as exactly three programs** (`BCC`, `BCC2`, `BCC3`; decided by the owner 2026-12-03, decision C20), **after the code-size step** #211–#214. Each program has a hard budget of 30,640 B, 2 KB under the 32,640 B file limit, and more than three programs is a failure of the plan, not an option. At the density measured on BASM and BLINK (about 17 B per source line) the three programs are 32.0–35.5, 40.7–50.8 and 23.8–27.2 KB of code today, so before the step no three-program cut fits. The step's code-model levers cut generated code by an estimated 30–35 %, which makes them 22.0–25.9, 27.6–36.6 and 16.7–20.1 KB: BCC and BCC3 fit with room, BCC2 is the tight one and is brought under its budget inside the three. See the [memory budget](#memory-budget-of-the-compiler). |
| Is `#include` feasible? | **Yes.** bdos has 3 buffered read handles, so the main file plus two nested levels can be open at once. The real problem is that today's `#include` pastes whole library *bodies*. On the machine that means compiling about 6 KB of library code and about 200 `#define`s for every program. Split them: headers (`.h`, declarations and `#define`s) are included as text; bodies are compiled once to `.o` files and linked. |
| Can programs be longer than user memory? | **Not today, and not by much without work.** The catalog stores a file's length in one byte, so a `.PRG` is at most 255 sectors (32,640 bytes): *less* than user memory. Plan A keeps the file system as it is: bigger programs use overlays (the linker writes extra files, each under 32 KB, that the runtime loads into a fixed area) or chaining (one program asks the shell to run the next). Both work with today's file API plus one small bdos addition. Plan B, only if plan A isn't enough, is a 2-byte file length in catalog v2. |
| What about linking? | **It is the easiest part, and the most useful.** A two-pass linker over object files needs a few KB of tables. It can also drop unused functions, which is roadmap item 5a ("drop unused code", #16), and that shrinks every program on the disc, not only the compiled ones. Build it on the host first (Python), then port it to B. |
| Does the "reads lines, emits tokens to disc" model work? | **Yes, it's plan A.** bdos has only **one write handle**, so the rule is: each pass reads one intermediate file and writes exactly one. The cost is disc space for intermediate files. Deleted space isn't reused today, so reuse of freed space (#41) becomes part of the plan; see [disc prerequisites](#disc-and-bdos-prerequisites). |
| Should the compiler write assembly text, like the host one? | **No.** `texted.basm` is 208 KB and `bdos.basm` 256 KB, both bigger than a whole disc (128 KB). The compiler writes machine code for its own templates directly: it uses only about 30 fixed instruction templates. An assembler still runs on the machine, as a separate tool (next row). |
| How is assembly code handled, and is there an assembler on the BC64? | **Assembly lives in its own modules** (decided 2026-11-11). `.basm` → assembler → `.o` and `.b` → compiler → `.o` write the same object format, and the linker joins them. Assembly routines follow the B calling convention, so B calls them like B functions, and they can call B. The compiler keeps only a **raw-byte `asm`** statement for a few inline instructions (`asm 0xa8, :poke16;`), so it contains no assembler. `BASM` runs on the BC64 as its own tool, **before** the linker and the compiler (order changed 2026-11-19). See [mixing B and assembly](#mixing-b-and-assembly) and [the assembler](#the-assembler-basm). |

**Verdict:** a B compiler and linker on the BC64 are feasible on today's machine, with no
hardware or file-system change other than logically double-sided discs (#216: 128 tracks, the same catalog), as a compiler of exactly three programs
(re-planned in #209 from measured sizes, after the code-size step #211–#214), a 2-pass linker and an assembler, all
on one development disc. A compile of `helloworld` has a budget of 30 M emulator instructions (about a minute), its
link 15 M. The order that makes it work (changed on
2026-11-19) is: fixes in the emulator, assembler, compiler and bdos → object files from the
host assembler and a reference linker → assembler on the BC64 → B objects and split
libraries on the host, then the linker on the BC64 → the code-size step (#211–#214) and
double-sided discs (#216) → compiler on the BC64. The step-by-step
list with issue numbers is [08-self-hosted-roadmap.md](08-self-hosted-roadmap.md). The
[phases](#phased-plan) below have exit criteria for each step. Self-hosting (the compiler
compiling its own source on the BC64) is a later, optional step.

## What the machine gives us today

| Resource | Value | Consequence |
|---|---|---|
| User memory | `0x6000–0xfffe` = 40,958 bytes (the shell prints `9FF5 bytes free`) | the CPU stack (from `0xfffe` down) and the B variable stack (after the program image, up) share it with the program |
| Largest file | 255 sectors × 128 B = 32,640 bytes (1-byte length in the catalog) | a `.PRG` can never fill user memory; the same limit applies to sources and objects |
| Disc | 64 × 16 × 128 B = 128 KB, 1,024 sectors | the system disc uses 834; **190 sectors (23.75 KB) are free** |
| File handles | 1 write handle, 3 read handles (`BDIO_FDESCRIPTOR_*_MAX`) | each program writes one file at a time; at most 3 inputs open at once |
| Allocation | contiguous files; new data always goes after the last used sector; no seek; no rewrite | outputs are written strictly sequentially, so there is no back-patching in a file |
| Program start | the shell loads `NAME.PRG` to `0x6000` and `cal`s it; the program `ret`s to the shell | "loading a program destroys the previous one" is already how it works |
| Running another program from a program | not possible: `bdio_execute` is shell-only, and it `cal`s the new program, which would return into overwritten code | chaining needs a new bdos call (see [chaining](#chaining)) |
| Emulator speed | about 0.49 M instructions per host second (measured 2026-12-02; this page said about 130k until then) | a compile of `helloworld` is about a minute, a link about 30 s; see [speed](#speed) |
| Inline `asm` in B sources | 347 `asm "…"` lines in 41 functions, **all** in libraries and bdos (`stdio.b` 135, `stdmem.b` 72, `bdio.b` 48, `strings.b` 43, `std.b` 31, `bdosh.b` 9, `bdos.b` 9); none in the apps (`texted`, `ls`, `cp`, …) | 30 of the 41 functions are assembly routines with a B header and move to `.basm` modules as they are; 11 mix assembly with B control flow and are rewritten (see [moving today's `asm`](#moving-todays-asm)) |

### Code density of the current compiler

Measured on 2026-12-02 (`8b362b4`) by `docs/analysis/07-measurements/density.py` (see the
[appendix](#appendix-measurements)). Each program is linked with BLINK's own linker code; the sizes below
are the bytes of the module's sections, so they are the real size in the `.prg`. "Own code" is the
main module of the program, without the libraries.

| Program / module | Own code (B) | Lines | Code lines | Statements | B/line | B/code line | B/statement | `.o` / code |
|---|---|---|---|---|---|---|---|---|
| `blink` | 24,832 | 1,460 | 1,329 | 855 | 17.0 | 18.7 | 29.0 | 1.35 |
| `basm2` | 13,830 | 814 | 749 | 441 | 17.0 | 18.5 | 31.4 | 1.35 |
| `basm` | 9,094 | 540 | 484 | 291 | 16.8 | 18.8 | 31.3 | 1.42 |
| shared `pre` | 9,307 | 691 | 614 | 336 | 13.5 | 15.2 | 27.7 | 1.44 |
| shared `rdr` | 6,588 | 511 | 458 | 262 | 12.9 | 14.4 | 25.1 | 1.43 |
| shared `bofw` | 8,365 | 578 | 513 | 305 | 14.5 | 16.3 | 27.4 | 1.40 |
| shared `basmi` | 5,771 | 431 | 368 | 206 | 13.4 | 15.7 | 28.0 | 1.53 |
| `texted` | 8,318 | 709 | 572 | 367 | 11.7 | 14.5 | 22.7 | 1.45 |
| `format` | 5,154 | 400 | 331 | 200 | 12.9 | 15.6 | 25.8 | 1.51 |
| `cat` | 2,117 | 223 | 187 | 101 | 9.5 | 11.3 | 21.0 | 1.77 |
| `ls` | 2,103 | 175 | 139 | 80 | 12.0 | 15.1 | 26.3 | 1.63 |
| `cp` | 1,657 | 134 | 110 | 64 | 12.4 | 15.1 | 25.9 | 1.71 |
| `bdio` (in `BDOS.SYS`) | 13,723 | 1,388 | 1,050 | 666 | 9.9 | 13.1 | 20.6 | 1.43 |

The libraries are small next to that. The whole-program view (linked size, bytes of the main module, the rest):

| Program | `.prg` size | Own code | Everything else |
|---|---|---|---|
| `BDOS.SYS` | 19,009 | 2,874 (`bdos`) | 16,135 (`bdio` is 13,723 of it) |
| `texted` | 12,869 | 8,318 | 4,551 |
| `format` | 8,681 | 5,154 | 3,527 |
| `cat` / `cp` / `ls` | 6,174 / 5,814 / 5,145 | 2,117 / 1,657 / 2,103 | 4,057 / 4,157 / 3,042 |
| `basm` | 32,371 | 9,094 | 23,277 (`pre` 9,307, `rdr` 6,588, `basmi` 3,841 kept) |
| `basm2` | 28,745 | 13,830 | 14,915 (`bofw` 8,365, `basmi` 3,099 kept) |
| `blink` | 27,211 | 24,832 | 2,379 |

What the numbers say:

1. **The "~27-30 B per line" of #118 is per statement.** Per source line (the unit of this document:
   comments and blank lines included) tool code is **about 17 B/line** (BASM, BASM2, BLINK) and 13-15 for
   the shared modules. `texted` is 11.7. So the old 12 held for app-style code, but the new tools
   are about 1.4 times denser per line.
2. **The bigger miss was the line count.** This document estimated BASM's own parts (operand
   parser, encoder, label table, driver) at about 800 lines. `basm` + `basm2` + `basmi` are 1,785
   (2.2 times). BLINK: 600-900 lines planned, 1,460 written (1.6-2.4 times). The shared modules:
   RDR + PRE 350 planned, 1,202 written (3.4 times); BOFW 150 planned, 578 written (3.9 times). A
   second calibration agrees: B is 2-2.4 times the line count of the host Python doing the same job
   (`blink.py` 547 code lines became `blink.b` 1,329; `bc81asmc` at about 1,600 became BASM's
   about 3,200).
3. **Every program pays a base cost.** The runtime and the libraries that BASM, BASM2 and BLINK keep
   cost **2.4-3.4 KB**. A binary intermediate format costs **3.1-3.8 KB on each side** that reads or
   writes it (`basmi` kept 3,841 B in BASM and 3,099 B in BASM2).
4. **`.o` / code is 1.35-1.45 for B modules** compiled with `bc --obj` (blink, basm2, texted, pre,
   rdr, bofw), 1.5-1.8 for the small apps (a larger share of data and fix records), and about
   1.7-1.9 for assembly sources (#115). The ratio decides disc space: a program's `.o` files take
   about 1.4 times its code. #188 targets the assembly case.
5. **The emulator runs about 0.49 million instructions per second**, not the 130k this page used before 2026-12-02.
   Headless run of `basm.bdd` with `--max-instructions` 5 M and 20 M: 9.95 s and 40.9 s. BLINK
   linking a HELLO in its e2e test takes 28.5 s for the whole session (boot, link, run).

**Planning rule** (for code not written yet):

- Take this document's old line estimate for the part, multiply by **2.0-2.5**, and use **17 B per line**.
- Take a measured module at its measured size (RDR 6.6 KB, PRE 9.3 KB, BOFW 8.4 KB).
- Add per program the base (3.4 KB) and a driver (the old 50 lines: 1.7-2.1 KB), and 2.5-3.5 KB per
  format reader and per format writer.
- A program is planned when its **high** estimate is at most 30,640 B (2 KB under the 32,640 B file limit).

The "12 bytes per line" used before 2026-12-02 was measured on `texted` in 2026-11 (about 12 B/line, 14,310 B
for 702 lines with libraries) and is still right for app-style code, not for tools.

### Where the generated code goes

Measured on 2026-12-03 by `docs/analysis/07-measurements/generated.py` (see the [appendix](#appendix-measurements)).
The script compiles BLINK, BASM, BASM2 and `texted` flat (`bc.py NAME.b`, then `bc81asmc.py NAME.basm --lst NAME.lst`,
in a temporary folder) and classifies every listed byte inside the program's own functions by instruction pattern.
Library functions are left out, so the totals (BLINK 23,596 B, BASM 27,485 B, BASM2 23,147 B, `texted` 7,686 B; BASM
includes RDR, PRE and BASMI) are the own code of the flat build, a little different from the linked sizes above. The
four programs have the same shape; the table gives BLINK's share (BASM, BASM2 and `texted` within a few points):

| Construct | BLINK | Note |
|---|---|---|
| variable write / argument store (`mov a, off` + `cal :stackvar8st*`, 5 B) | 21.2 % | 1,001 stores |
| `STACKHEAD +=` / `-=` (`mov a, n` + `cal :stackheadrll8`, 5 B) | 18.6 % | 426 of the 464 `+=` wrap a call (the caller moves the frame, 10 B per call); 38 open a `{ }` scope (about 1.5 %). BASM 492 / 31, BASM2 430 / 20, `texted` 161 / 0 |
| constants and addresses | 14.6 % | the address of a `peek` goes into `cs:ci` and is copied to `ds:di`: 97 times in BLINK (+4 B each); a byte store of a word constant: 101 times (+2 B each; not addressed, owner decision) |
| variable read (`mov a, off` + `cal :stackvar8gt*`, 5 B) | 14.5 % | 682 reads; 61 % of the offsets are below 8 in absolute value, 57 % are negative (bit 7 of the offset byte) |
| compare → word → test | 3.8 % + 1.9 % helper calls | the `eq16` flag is turned into a word and tested again (8 B per `if` on a compare); a plain word zero test is another 1.1 % |
| `psh` / `pop` expression temporaries | 3.6 % | |
| calls to B functions, jumps, register moves, ALU, `ret` | the rest | calls 5.6 %, ALU 5.6 %, register moves 4.3 %, jumps 3.7 % |
| switch-shaped `if` chains (`x = CONST`) | | about 32 in BLINK and 24 in BASM2, counted by hand (not in the script); a `switch` statement would save about 0.3-0.5 KB per tool (about 2 %) and is **not planned** |

Four constructs (variable access 36 %, frame moves 19 %, compare and test about 7 %, address copies and constants)
make most of the generated code, so the levers are about the code model, not about the source. They belong to roadmap
phase 3.1 (steps 48g-48j) and are listed with their estimates on BLINK's own code (not additive):

| Step | Issue | Lever | Estimate |
|---|---|---|---|
| 48g | #211 | the callee moves the frame (change of the G16 ABI) | -15 % (-4,260 B of wrappers, +about 690 B of prologues and epilogues) |
| 48h | #212 | block locals in the function frame; addresses straight into `ds:di` | -2 to -3 % |
| 48i | #213 | branch on the compare flags; compare with an immediate without `psh` / `pop` | -5 to -6 % |
| 48j | #214 | short variable access through runtime entries with the offset built in (3 B instead of 5) | -12 % |
| | | **together** | **-30 to -35 % of the generated code** |

#215 (a 2-byte frame-relative load and store) is an idea for a next-generation CPU and is only recorded. #17 (48b)
stays the decision on an inline register code model; #214 is the runtime-call answer to its size question. Byte
constants for byte stores are not done (owner decision).

### Code model (#17)

Spike for roadmap step 48b (PR #218), measured on 2026-12-03 on today's frame layout. Two scripts in
`docs/analysis/07-measurements/` do the work and write nothing under `src/`: `codemodel.py` (static: the bytes of
every prototype sequence come from `bc81asmc`, the access census from the listings of the flat builds) and
`codemodel_dyn.py` (speed: the prototypes run in the emulator, and real workloads count the executed accesses).
The ABI inventory is in [`codemodel-abi.md`](07-measurements/codemodel-abi.md). This section gives the results and a
recommendation. **The decision is the owner's**; nothing here changes the code model, the goldens or a design decision.

**The four models** (one 16-bit read at a short offset; the other kinds differ by 1–9 B):

| Model | Idea | Read 16, bytes | Instructions per access (read 16 / write 16) |
|---|---|---:|---|
| T0, today | `mov a, off` + `cal :stackvar8gt16` | 5 | 31 / 35 |
| R1, #214 | `cal :sv_gt16_<off>`, the offset is built into the entry (offsets 0–7, either sign; longer ones stay T0) | 3 | 32 / 36 (trampoline, +1) |
| I1, inline, base from memory | `.mv csci, :sys_stackhead`, load the pointer, `add dsdi, off`, load the word. No reserved register | 23 | 9 / 10 |
| I2, inline, base in `dsdi` | `dsdi` is the frame base; build `off` in `csci`, `add csci, dsdi`, load. Reload after calls | 16 | 7 / 8 |

Sequences as assembled (I1 and I2 read 16, offset +5; the cases `0`, `±1` are 2–3 B shorter):

```
I1  .mv csci, :sys_stackhead; mov ds, #csci; inc csci; mov di, #csci;     23 B
    add dsdi, 0x0005; mov cs, #dsdi; inc dsdi; mov ci, #dsdi
I2  mov cs, 0x00; mov ci, 0x05; add csci, dsdi;                           16 B
    mov a, #csci; inc csci; mov ci, #csci; mov cs, a
```

An access is 11–25 B inline, because the ISA has no displacement addressing: a memory access is only `mov r, #pair`,
and `add pair, imm16` is 5 B. I1 and I2 write 16 are 25 B and 16 B. I2 has two variants: *eager* reloads the base
after every call (6 instructions, 13 B), *lazy* only before the next access (needs flow tracking in the compiler).
I2 adds a prologue (about 11 B per function that has an access) and a save/restore of `dsdi` (4 B) wherever
generated code uses `dsdi` as an operand and no call follows. No long offsets occur in any program.

**Size.** Whole program, own and linked library B code (flat build, bytes; T0 equals the latest `code_size.csv` rows):

| Program | T0 | R1 | I1 | I2 eager | I2 lazy |
|---|---:|---:|---:|---:|---:|
| BDOS.SYS | 19,015 | 16,671 (−12.3 %) | 42,259 (+122 %) | 43,196 (+127 %) | 40,168 (+111 %) |
| BASM | 32,377 | 28,665 (−11.5 %) | 70,606 (+118 %) | 77,807 (+140 %) | 68,283 (+111 %) |
| BASM2 | 28,751 | 25,565 (−11.1 %) | 61,378 (+114 %) | 67,534 (+135 %) | 59,635 (+107 %) |
| BLINK | 27,217 | 24,305 (−10.7 %) | 57,112 (+110 %) | 64,671 (+138 %) | 55,158 (+103 %) |
| texted | 12,875 | 11,375 (−11.7 %) | 29,583 (+130 %) | 29,956 (+133 %) | 27,821 (+116 %) |

Variable access is 36–39 % of each program today (5 B per access, 1,494 accesses in BDOS.SYS, 2,336 in BASM), and
78–79 % of the accesses use an offset of 0–7. R1 limited to positive offsets saves −8.7 to −10.5 % (the script's
`R1p`). An inline access is 2–5 times today's 5 B (4–8 times R1's 3 B), so inline more than doubles every program. The issue's premise
("programs are smaller and faster") holds for speed only.

**Speed.** Instructions executed in the BC64 emulator, on workloads that are *not* C20's helloworld compile (that is a
run over BCC, BCC2 and BCC3, which do not exist yet; C20's budget is ≤ 30 M instructions in total):

| Workload | Instructions today | Variable access today | R1 | I1 | I2 eager | I2 lazy |
|---|---:|---:|---:|---:|---:|---:|
| `blink hello` | 13,552,586 | 58.6 % | +1.5 % | −42.1 % | −38.3 % | −40.6 % |
| `basm hello` | 3,091,692 | 58.3 % | +1.5 % | −41.9 % | −37.7 % | −40.5 % |
| `texted` (6 lines, save, quit) | 1,196,590 | 60.5 % | +1.6 % | −43.4 % | −40.1 % | −42.1 % |
| `ls` under bdos | 411,127 | 61.0 % | +1.6 % | −43.7 % | −40.4 % | −42.9 % |

Today a variable access costs 27–35 instructions (`stackoffsclc8` and `peek16`/`poke16` inside the call), and
about 60 % of everything the emulator executes is variable access. Inline cuts the total by about 38–44 %. R1 is a
little slower (+1.5 %, one extra jump in the entry). For the compiler this is the useful number: BLINK's 13.6 M
instructions for linking HELLO show that variable access takes about 60 % of the time of existing B tools, so
about 40 % faster code would be real headroom against C20's 30 M. The three compiler passes are not written yet, so
their share is an assumption carried over from these tools.

**ABI** (details in [`codemodel-abi.md`](07-measurements/codemodel-abi.md), facts from the sources):

| | I1 | I2 |
|---|---|---|
| G4 (`dsdi` is the operand register) | unchanged | needs a B-code exception: inside a B function `dsdi` is the base |
| G16 (callee may change every register) | unchanged | unchanged: the caller reloads the base from `sys_stackhead` after a call; callees need no change |
| Hand-written `.basm` modules | none affected | none rewritten; the callers reload (most `stackvar*` users and `bdos/*a.basm` clobber `dsdi`) |
| BASM, BASM2, BLINK | recompiled only | recompiled only |
| BOF (G15) | not affected | not affected (the same absolute 16-bit fix as `stackoffsclc8`) |

Two cases need a reload without a static list: dynamic bcOS entries through `F_bdio_call`, and `F_bdio_run`.

**Baseline caveat.** All numbers are on today's frame layout. #211 (the callee moves the frame) turns the negative
offsets of arguments into positive ones, and #212 (block locals in the function frame) moves more locals to short
positive offsets. That changes the offset histogram (today 19–21 % of the accesses are negative), not the size of
the sequences: inline sequences are the same size for either sign, and R1 only gets a higher share of its 3 B form.
It cannot flip the result: inline is larger by a factor of 2 in every program, and R1 saves 9–12 % by the same
amount before and after. It was not re-measured after #211/#212.

**Re-running.** On a fully built tree (`cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm &&
./makedisc`): `python3 docs/analysis/07-measurements/codemodel.py src` (about a minute) and
`python3 docs/analysis/07-measurements/codemodel_dyn.py src` (about a minute). Both use a temporary folder.

**Recommendation (for the owner, not a decision).** The options are:

- (a) **Record #17 as not done; #214 stays the size lever.** Speed goes to hand-written `.basm` hot loops (C14).
- (b) **A selective inline model later**: inline only in loops or hot functions, or a compiler switch per function. Its
  size cost is bounded by how much code is inline, so it needs its own measurement on a hot-spot profile.
- (c) **The next-generation CPU (#215)**: a 2-byte frame-relative load and store would give both size and speed.

I recommend (a), with (b) and (c) noted as the follow-ups. A compiler-wide inline model roughly doubles every
program (+103 to +140 %), which breaks C20: exactly three programs, and BCC2 at ≤ 30,640 B is already the tight one,
while #214 shrinks the same programs by 11–12 %. The speed gain (about 40 %) is real, but it is bought with bytes the
disc plan doesn't have; if speed turns out to be the limit once #107–#109 exist, (b) is the way to get it for
the hot code only.

## The proposed model, checked point by point

**1. "`.b` text files on the disc, created with texted."** Feasible, but texted files are not
plain text. A texted file is a list of records, `<decimal line number> <text>` ending in
`0x13`, then a `0x00` and zero padding (see `docs/05-bdos.md`, TextEd file format). The
compiler's reader must parse that format. This is an advantage: errors can be reported
with **texted's own line numbers**, so `p 120 130` in texted shows the failing line. The
reader should also accept plain lines ending in `0x0a`, `0x0d` or `0x13`, for files put on
the disc from the host. The host needs a matching `ftool importtext` that writes a text
file in texted format.

texted keeps the whole file in its heap (`#heap 0xa000`, lines of at most 80 characters),
so one source file is limited to roughly 15–20 KB of text. Bigger programs are split into several files and compiled separately.
Separate compilation is needed anyway.

**2. "One or more files, with `#include` semantics."** Feasible; see
[`#include` on the machine](#include-on-the-machine). The change is to include
*declarations*, not *code*.

**3. "The compiler reads some lines, emits tokens, stores metadata into `.o` files."**
Agreed. It's the plan: a compiler of exactly three passes, where each pass is its own program, reads one
file and writes one file. See [the compiler](#the-compiler-bcc-bcc2-bcc3). Two
constraints shape it:
- **One write handle.** Each pass writes exactly one file, so all the "metadata" a later
  pass needs must travel *inside* that file. For example, identifier names go into the
  token stream the first time they appear, not into a separate name file.
- **Disc space.** Intermediate files cost space while the compile runs. Freed space isn't
  reused today, so reusing it (#41) is part of phase 0.

**4. "A separate linker assembles the full executable straight on the disc."** Yes. Use a
two-pass design: read all objects once for symbols, then read them again and stream the
patched code to the single write handle. See [linking](#linking).

**5. "Running the program loads it from the disc and destroys what was running."** That
is exactly what the shell does today. Two things are missing for comfortable use:
- **chaining**, so `bc hello` can run the compiler, then the linker, then the program,
  without typing three commands;
- **no-return programs**: a program can't start another program itself.

See [chaining](#chaining).

**6. "Follow the current compiler, or something even cruder."** Agreed for the
*language*. The compiler on the BC64 should accept the **same language as the host `bc`**,
quirks included (precedence, `=` for equality, unary scope). Then the same sources and
libraries work in both, and the host compiler is a test oracle. The *output* should not
follow the host compiler: assembly text is impossible on a 128 KB disc (see the short
answers).

## Proposed architecture

```
 drive A: development disc (always)          drive B: work disc (always)
 double-sided, #216
 ┌──────────────────────────────────┐        ┌──────────────────────────────┐
 │ BDOS.SYS, LS, CP, RM, TEXTED     │        │ HELLO.B   (texted)           │
 │ BCC.PRG     lexer                │──────► │ HELLO.TOK (BCC, temporary)   │
 │ BCC2.PRG    parser               │        │ HELLO.IR  (BCC2, temporary)  │
 │ BCC3.PRG    code generator       │        │ HELLO.O   (BCC3 output)      │
 │ BLINK.PRG   linker               │        │ HELLO.PRG (BLINK output)     │
 │ RUNTIME.O STD.O STDIO.O STRINGS.O│        │ UTIL.B UTIL.H UTIL.O  (more) │
 │ STDMEM.O BDOSH.O …               │        │ FAST.BAS → FAST.O  (BASM)    │
 │ STD.H STDIO.H BDIOH.H …          │        └──────────────────────────────┘
 └──────────────────────────────────┘

 A>b:
 B>texted                 (write HELLO.B)
 B>bcc hello              HELLO.B (+ #include *.H) ──► HELLO.TOK
 B>bcc2 hello             HELLO.TOK ──► HELLO.IR    (deletes .TOK)
 B>bcc3 hello             HELLO.IR  ──► HELLO.O     (deletes .IR)
 B>blink hello            HELLO.O + A:RUNTIME.O + A:STD.O … ──► HELLO.PRG
 B>hello                  shell loads HELLO.PRG to 0x6000 and runs it
```

This is the plan of #209 (decision C20, decided by the owner 2026-12-03): exactly three
compiler programs, every one of them on the development disc with BLINK, the libraries and
the headers, and **no disc swap** during a compile or a link. The development disc is
`bcc.bdd` (D16) made double-sided by #216 (1,856 allocatable sectors instead of 832; see
[which disc holds what](#which-disc-holds-what)). With `bdio_chain` (phase 5), `bcc hello` is
the only command: each pass chains to the next when it succeeds.

- The tools live on drive A and the work on drive B. The development disc has no room for
  the tools *and* a project's temporary files and output. Repeated compiles also eat space
  unless deleted space is reused (see [disc prerequisites](#disc-and-bdos-prerequisites)).
- The shell finds programs only on the active drive. Either add a search path (active
  drive, then A), or work from A with `b:` prefixes on the file names, which every
  utility already accepts. A search path is a small change in `bdos.b` and much nicer to use.

### Components

| Component | Written in | Runs on | Role |
|---|---|---|---|
| object format "BOF" | – | – | the contract between all the tools below; see [object format](#object-file-format) |
| `bc81asmc --obj` | Python | host | assembles `.basm` to `.o`; new directives `.global`, `.extern` and `.sect`; reads `#include`d `.h` files for their `#define`s |
| `bc --obj` | Python | host | compiles one `.b` to `.o` (through `.basm` and the assembler); a declaration without a body becomes an external reference; functions get stable `F_name` symbols; raw-byte `asm` |
| `blink.py` | Python | host | the reference linker: the same algorithm as BLINK, used to test the format, the libraries and dead-code elimination |
| `RUNTIME.O`, `STD.O`, `STDIO.O`, `STRINGS.O`, `STDMEM.O`, `BDOSH.O`, `BDOSTOOLS.O` | B for the B parts, `.basm` modules for the assembly parts (`runtime.basm` from `bc_stdlib.py`, `printf` and the `peek`/`poke`/`put*` routines, …) | – | the libraries: built on the host first. On the BC64 the B parts can be rebuilt from phase 4 (compiler), the assembly parts from phase 2 (BASM) |
| `*.H` | B | – | declarations (`#define`s and prototypes) split out of the library sources; read by the compiler and by the assembler |
| `BLINK.PRG` | B, built on the host | BC64 | the linker |
| `BASM.PRG` | B, built on the host | BC64 | the assembler: one assembly file in (texted format, extension `.BAS` because names are 8+3), one `.o` out (with `BASM2.PRG`, C16). Not needed to compile B programs; it has its own disc, `basm.bdd` (D16) |
| shared modules: `RDR` (texted-format reader), `PRE` (`#include`/`#define`), `BOFW` (object writer) | B | BC64 | written once for BASM (phase 2) and reused by the compiler passes. The instruction encoder `ENC` belongs to BASM alone |
| `BCC.PRG`, `BCC2.PRG`, `BCC3.PRG` | B, built on the host | BC64 | the compiler, in exactly three programs (C20): `.b` → `.TOK` → `.IR` → `.o`, each with a hard budget of 30,640 B. The last pass writes machine code for its templates directly and copies raw `asm` bytes. It contains no assembler |
| `ftool importtext` / `exporttext` | Python | host | move text files between the host and texted format on a `.bdd` |

### The compiler (BCC, BCC2, BCC3)

Exactly three passes, each its own `.PRG`, each reading one file and writing one file
(decision C20, decided by the owner 2026-12-03). The first pass is named `BCC`, not `BCC1`:
it's the command the user types, and with chaining (phase 5) it starts the other two. Each
program has a hard budget of 30,640 B (see the [memory budget](#memory-budget-of-the-compiler)).

| Pass | Reads | Writes | Holds in memory | Does |
|---|---|---|---|---|
| **BCC** lexer | `NAME.B` + `#include`d `.H` files (texted format) | `NAME.TOK` | `#define` table, include stack, one line | parses texted records, handles `#include`/`#define`/`//`, turns the text into tokens |
| **BCC2** parser | `NAME.TOK` | `NAME.IR` | function table (names, parameter types), locals of the current function | recursive-descent parsing, scopes and frame offsets, checks declarations, writes stack-machine IR |
| **BCC3** code generator | `NAME.IR` | `NAME.O` | external symbol list, local label counter | expands each IR operation into the host compiler's code template, copies raw `asm` bytes and their fixups, writes the object records |

#### `.TOK`: token stream (BCC → BCC2)

The source with everything the parser doesn't need removed: no comments, no blanks, no
`#define`s, no `#include` lines, no texted record framing. What is left is one byte per
token, and a few tokens with a payload. The file starts with `'T'` and a version byte.

| Byte | Token | Payload | Notes |
|---|---|---|---|
| `00` | `EOF` | – | end of the stream |
| `01` | `LINE` | `n(2)` | the tokens that follow are from texted line n. Written before the first token of every line that has tokens |
| `02` | `FILE` | `len name` | the tokens that follow are from this file. Written at the start, when an `#include` is entered and when it ends; always followed by a `LINE` |
| `03` | `LINK` | `len name` | a `#link name` line |
| `08` | `ADDR` | `kind(1) value(2)` | a `#code` (kind 0), `#heap` (1) or `#codelimit` (2) line |
| `04` | `NEWID` | `len text` | an identifier seen for the first time. It gets the next number (0, 1, 2…) and counts as a use |
| `05` | `IDW` | `n(2)` | identifier number n, for n ≥ 128 |
| `06` | `NUM` | `value(2)` | a number: decimal, hex or `'c'`. All constants are 16-bit in B, so the spelling isn't kept |
| `07` | `STR` | `len bytes` | a string literal, without the quotes (B strings have no escapes) |
| `10`–`16` | keywords | – | `word` `byte` `if` `else` `while` `return` `asm` |
| `20`–`28` | punctuation | – | `(` `)` `{` `}` `,` `;` `:` `<-` `***` |
| `30`–`32` | unary operators | – | `#` `!` `~` |
| `40`–`4f` | binary operators | – | `*` `/` `%` `+` `-` `&` `\|` `<<` `>>` `<=` `>=` `>` `<` `&&` `\|\|` `=` `!=` |
| `80`–`ff` | `ID` | – | identifier number (byte − `0x80`): the first 128 names take one byte per use |

- **Identifiers are interned inside the stream.** BCC2 rebuilds the same name table from
  the `NEWID` tokens as it reads. This puts the name table into the one file BCC is
  allowed to write. Function names, parameters and locals are all just identifiers here:
  BCC doesn't know which is which.
- **`#define` values are already replaced.** BCC2 never sees a defined name, so those names
  get no `NEWID`. The replacement is lexed like source text, so it can be any token.
- **Prototypes from headers are in the stream** as ordinary tokens, with `FILE` and `LINE`
  markers, so BCC2 reports an error in a header by its own file name and line.
- **Raw `asm` needs no token of its own:** the keyword, numbers, `:` + identifier, `hi` /
  `lo` (ordinary identifiers) and commas.
- **`#code`, `#heap` and `#codelimit` are passed through** as `ADDR` tokens, like `#link`.
  They describe the finished program, so only the linker can apply them.
- **BCC's own errors:** a character that starts no token, an unterminated string or
  `'c'`, an `#include` that isn't found or is nested too deep, a full `#define` table.

`word main() { puts("hi"); return 0; }` on texted line 10 of `HELLO.B`:

```
54 01                   'T', version 1
02 07 'HELLO.B'         FILE
01 00 0a                LINE 10
10                      word
04 04 'main'            NEWID: identifier 0
20 21 22                ( ) {
04 04 'puts'            NEWID: identifier 1
20 07 02 'hi' 21 25     ( "hi" ) ;
15 06 00 00 25          return 0 ;
23                      }
00                      EOF
```

That is 44 bytes against 41 for the texted record: a one-line file gains nothing, because
of the header, the file name and two new names. A later `puts` in the same file is the
single byte `81`. Expected size for real sources: about half of the source text, because
comments, indentation and repeated names go away.

#### `.IR`: stack-machine IR (BCC2 → BCC3)

The program after parsing: no names of variables, no types, no syntax. What is left is a
list of operations, **each of which is exactly one code template of the host compiler**
(`bc_ast.py`). BCC2 makes every decision; BCC3 only looks up a template, fills in a number
and writes bytes. The file starts with `'I'` and a version byte, then one byte per
operation plus a fixed payload.

| Byte | Operation | Payload | Code it becomes (host template) |
|---|---|---|---|
| `00` | `END` | – | end of the file |
| `01` | `SYM` | `len name` | no code. Declares B function symbol number k (0, 1, 2… in order): the object symbol `F_name`. Written when a function is first called or defined, so an unused prototype costs nothing |
| `02` | `SYMA` | `len name` | no code. Declares an assembly label used by raw `asm` (`:poke16`), numbered in the same sequence |
| `03` | `LINK` | `len name` | no code: becomes a `de` record |
| `04` | `ADDR` | `kind(1) value(2)` | no code: becomes an `ad` record |
| `10` | `FUNC` | `sym(2)` | starts a section with its global symbol; no code (0 bytes) |
| `11` | `ENDF` | – | `ret`, then the function's strings |
| `12` | `RET` | – | `ret` |
| `20` | `LDC` | `value(2)` | `mov cs, hi` + `mov ci, lo` |
| `21` | `LDCD` | `value(2)` | the same into `dsdi`: a constant right operand of a commutative operator |
| `22` | `LDS` | `len bytes` | `.mv csci, :string`; the bytes go to the string pool |
| `23` | `LDSD` | `len bytes` | the same into `dsdi` |
| `24` / `25` | `LDVB` / `LDVW` | `offset(2)` | load a byte / word variable: `mov a, off` + `cal :stackvar8gt8` / `…gt16`, or the long form through `stackvarget8` / `…16` when the offset is ±127 or more |
| `26` / `27` | `STVB` / `STVW` | `offset(2)` | store `csci` into a byte / word variable (`stackvar8st*`, `stackvarset*`) |
| `30` | `PUSH` | – | `psh cs` + `psh ci`: keep the left operand |
| `31` | `POPD` | – | `pop di` + `pop ds`: left operand into `dsdi` (commutative operators) |
| `32` | `SWAP` | – | `mov ds, cs` + `mov di, ci` + `pop ci` + `pop cs`: right operand into `dsdi`, left back into `csci` (the others) |
| `40`–`4f` | `BIN` | – | the operator's code; the low digit is the operator, as in `.TOK` (`add csci, dsdi`, `cal :eq16` + …, …) |
| `50`–`5f` | `BINZ` | – | the same operator when the right operand is the constant 0. The host has shorter code for `>= 0`, `!= 0` and `> 0` |
| `60` | `DEREF` | – | `#`: `mov ds, cs` + `mov di, ci` + `cal :peek16` |
| `61` | `NOT` | – | `!` |
| `62` | `INV` | – | `~`: `not csci` |
| `70` | `ENTER` | `n(2)` | before a call: move `sys_stackhead` forward by n (`stackheadrll8`, or the long form from 127) |
| `71` | `LEAVE` | `n(2)` | after a call: move it back |
| `72` | `CALL` | `sym(2)` | `cal :F_name` |
| `80` | `LABEL` | `n(2)` | local label n is here; no code (0 bytes) |
| `81` | `JZ` | `n(2)` | `mov a, cs` + `or ci` + `jrx z, :n` |
| `82` | `JMP` | `n(2)` | `xor a` + `jrx z, :n` |
| `90` | `ASMB` | `count item…` | raw `asm`. An item is `00 byte`, or `01` / `02` / `03` + `sym(2)` for `:name` / `hi(:name)` / `lo(:name)` |

What BCC2 has already done, so BCC3 doesn't have to:
- **Variables are offsets.** Every local and parameter is an offset from `sys_stackhead`,
  with its size in the operation (`LDVB` / `LDVW`). The offset is negative while the
  arguments of a call are being evaluated, because `sys_stackhead` has moved by then.
  Declarations leave nothing in the IR.
- **A call is spelled out.** `f(a, b)` is `ENTER n`, then for each argument its expression
  and a store into the callee's parameter slot, then `CALL`, then `LEAVE n`. n is the size
  of the caller's locals declared so far; if it is 0, `ENTER` and `LEAVE` aren't written.
  For a variadic function the argument count is stored first, as a constant.
- **Operators are sequenced.** `a + b` is: a, `PUSH`, b, `POPD`, `BIN +`. `a - b` is: a,
  `PUSH`, b, `SWAP`, `BIN -`. `a + 5` is: a, `LDCD 5`, `BIN +`. This is where the host's
  constant shortcuts are decided, and the precedence quirks are in the order of the
  operations.
- **Control flow is labels and jumps.** `if` is the condition, `JZ n`, the block, `LABEL n`;
  with `else` a `JMP` and a second label. `while` is `LABEL a`, the condition, `JZ b`, the
  block, `JMP a`, `LABEL b`. Labels are numbered per module.
- **All checks are done:** undeclared names, wrong argument counts, duplicate locals. BCC3
  reports only its own limits.

What is left for BCC3:
- **Choosing the short or long form** of a variable access and of `ENTER` / `LEAVE`, from
  the number in the payload.
- **Jump offsets.** A `JMP` or `JZ` to a label already seen gets its final `jrx` offset; a
  forward one gets a placeholder and a fix entry.
- **Runtime helpers.** `stackvar8gt16`, `peek16`, `eq16` and the others aren't in the IR.
  BCC3 knows which helper each template calls and writes an `ee` record at its first use.
- **Strings.** BCC3 keeps the strings of the current function in memory and writes them at
  `ENDF`, each with a local label. The limit is one function's strings, not the file's.
- **Symbol numbers.** IR symbol numbers aren't object symbol numbers, because the object
  also has the helpers. BCC3 keeps a small table from one to the other.

`word main() { puts("hi"); return 0; }`:

```
49 01              'I', version 1
03 05 'STDIO'      LINK, from STDIO.H
01 04 'main'       SYM 0
10 00 00           FUNC 0
01 04 'puts'       SYM 1, at its first call
22 02 'hi'         LDS "hi"
27 00 00           STVW 0        the string's address into puts' first parameter
72 00 01           CALL 1        (no ENTER / LEAVE: main has no locals)
20 00 00           LDC 0
12                 RET
11                 ENDF
00                 END
```

Expected size: 0.5–1 × the source text. The IR has no `LINE` markers: BCC3's few errors
name the function.

- BCC3 is almost table-driven: a template per operation, plus the object writer. That's
  the reason to split BCC2 from BCC3. The parser needs the symbol tables, the template
  expander doesn't, and the expander is where the byte-identical test is decided.
- Instruction templates have fixed lengths, so BCC3 always knows its code offset without
  an assembler.

#### Rules shared by the passes

- **Byte-identical output as the main test.** With the host's templates and constant
  shortcuts, BCC–BCC3 on the emulator and `bc --obj` on the host should give the **same `.o`
  bytes** for the same source. That's a much stronger test than comparing program output.
  It needs the host compiler's quirks fixed or frozen first; see
  [host prerequisites](#host-prerequisites). Each intermediate format can also be tested on
  its own: write `.TOK` and `.IR` from Python too (`bc --tok` #130, `bc --ir` #131) and compare.
- **Jumps.** A backward jump (`while`) targets a label BCC3 has already seen, so it writes
  the final `jrx` offset itself. A forward jump writes a placeholder plus a *local fixup*
  record, and the linker patches it. There's no back-patching, because a file can't be
  rewritten.
- **Strings** go into the current function's section, after its code. Their addresses
  (`.mv` = two `mov`s) get an absolute relocation.
- **Calls** to another function get a symbol relocation, so the callee can be in any
  object. The caller needs the callee's parameter types (byte parameters take 1 byte of the
  frame, word parameters 2), so every function must be declared before it's called. That's
  the rule today already. Prototypes come from the `.H` files.
- **Assembly:** only the raw-byte `asm` statement. Real assembly code lives in `.basm`
  modules; see [mixing B and assembly](#mixing-b-and-assembly).
- **No globals in phase 4**, unless they turn out to be cheap. A top-level `word x;` is an
  error, like any unsupported feature.
- **Errors:** every pass prints `file:line message` from the `LINE` markers, stops at the
  first error, and doesn't chain to the next pass. Don't try to recover: on this machine
  the second error message is rarely worth the code.
- **Clean-up:** each pass deletes its input when it succeeds: BCC2 deletes `.TOK`, BCC3
  `.IR` (BCC leaves the source alone). A failed pass leaves its input in place for
  inspection. So at most one pass's input and output exist at a time.
- **Exactly three programs.** The compiler is BCC, BCC2 and BCC3 and nothing more (owner,
  2026-12-03, C20). A program over its 30,640 B budget is brought under it inside the three
  (see [BCC2](#bcc2-the-tight-program)); if that fails, the issue that writes the program
  fails and goes back to the owner. A fourth program is not an option.

### Memory budget of the compiler

Re-planned on 2026-12-02/03 in #209 (decision C20, decided by the owner 2026-12-03). The
estimates use the planning rule of [code density](#code-density-of-the-current-compiler):
this page's old line estimate × 2.0–2.5 at 17 B per line, measured modules at their measured
size (RDR 6.6 KB, PRE 9.3 KB, BOFW 8.4 KB), plus per program the base (3.4 KB of runtime and
libraries), a driver (1.7–2.1 KB) and 2.5–3.5 KB for each format reader and writer. That
gives the size **before** the code-size step. **After** the step (#211–#214, see
[where the generated code goes](#where-the-generated-code-goes)) every part except the base
scales by 0.65–0.70 (the low estimate × 0.65, the high × 0.70); the base stays 3.4 KB,
because it is runtime and hand-written library code. KB here is 1,000 B, sectors are
⌈bytes / 128⌉. A program is planned when its **high estimate after the step** is at most
**30,640 B**, 2 KB under the 32,640 B file limit. These are estimates, not measurements; the
spikes of #106–#108, after #211–#214, replace them.

**Components** (own code, estimate):

| Component | Old estimate (lines) | Before the step | After #211–#214 |
|---|---|---|---|
| lexer | 250 | 8.5–10.6 KB | 5.5–7.4 KB |
| statements | 300 | 10.2–12.8 KB | 6.6–9.0 KB |
| expressions | 350 | 11.9–14.9 KB | 7.7–10.4 KB |
| symbols, scopes, frames, checks | 250 | 8.5–10.6 KB | 5.5–7.4 KB |
| code templates | 200 | 6.8–8.5 KB | 4.4–6.0 KB |
| raw `asm` | 30 | 1.0–1.3 KB | 0.7–0.9 KB |

**The three programs:**

| Program | Content | Reads → writes | Before the step | **After #211–#214** | Sectors (after) | Headroom (after, high) | Data at run time |
|---|---|---|---|---|---|---|---|
| BCC | RDR + PRE (texted records, `#include`, `#define`, `#link`, `#code`/`#heap`/`#codelimit`) + lexer + `.TOK` writer | `NAME.B` + `.H` → `NAME.TOK` | 32.0–35.5 KB | **22.0–25.9 KB** | 172–203 | ≥ 4.7 KB | `#define` table 3–5 KB (`bdioh.h` alone has 132 defines; on 2026-11-09 all sources had 198, 26 B each on average), include stack, stacks 2 KB |
| BCC2 | `.TOK` reader, statements, expressions, symbols / scopes / frames / checks, `.IR` writer | `.TOK` → `.IR` | 40.7–50.8 KB | **27.6–36.6 KB** | 216–286 | fits at the low estimate; **up to 6.0 KB over** at the high one | function table about 2.5 KB (126 functions in `src/bdos`, names 11 characters on average), identifier table 1–2 KB, locals 0.5 KB, stacks 2–3 KB (recursion) |
| BCC3 | `.IR` reader, code templates, raw `asm`, BOFW | `.IR` → `NAME.O` | 23.8–27.2 KB | **16.7–20.1 KB** | 131–158 | ≥ 10.5 KB | symbol list 1 KB, one function's strings, stacks 1 KB |
| total | | | 96.5–113.5 KB | **66.3–82.6 KB** | 519–647 | | |

Before the step **no three-program cut fits**: BCC alone is 32.0–35.5 KB, BASM's first
pass plus a lexer (`BASM.PRG` is already 32,371 B), and BCC2 is far over the file limit. So
the code-size step is a prerequisite of phase 4 (the exit of phase 3.1). BCC still fits
down to a lever saving of about 17 %. User memory is 40,958 B: BCC and BCC3 keep at least
15 KB for data and stacks at their high estimates, BCC2 at its budget keeps 10.3 KB, more
than the 5–8 KB its tables and stacks need.

<a id="bcc2-the-tight-program"></a>
**BCC2 is the tight program; three is a hard limit.** The high estimates of the three
programs add up to 82.6 KB against 3 × 30,640 B = 91.9 KB, so three programs always fit **in
total**, with about 9 KB to spare; only BCC2 can be over on its own. Its spike (#107,
measured after #211–#214) decides. If BCC2 is over 30,640 B, #107 brings it under within the
three programs, in this order:

1. **Hand-written `.basm` modules** for its hot and table code (C14): about 0.5–1.5 KB.
2. **Move work that doesn't change the `.IR` contract to a neighbour with room**: identifier
   interning and keyword lookup into BCC (at least 4.7 KB of room), constant shortcuts into
   BCC3 (at least 10.5 KB of room).
3. **The #17 inline code model**, if roadmap step 48b chose it.

Moving name resolution or frame layout into BCC3 would change the `.IR` ("BCC2 makes every
decision") and the `bc --ir` oracle (#131), so it needs the owner. **A fourth program is not
an option:** if none of these brings BCC2 under its budget, #107 fails and goes back to the
owner.

**Levers**, and how they move the numbers:

- **The code-size step #211–#214** (roadmap phase 3.1, steps 48g–48j): −30–35 % of generated
  code, estimated on BLINK's own code; the step-by-step estimates are in
  [where the generated code goes](#where-the-generated-code-goes). The "after" columns above
  are built on it; each step records its measured saving in `src/bc/code_size.csv`.
- **#17, inline variable access (step 48b):** the decision on an inline register code model.
  It would be BCC2's third remedy, but the spike (PR #218, [code model](#code-model-17))
  measured the inline models (I1/I2) at +103 to +140 % program size for about −40 % instructions,
  so they do not fit C20's three programs; the owner decides. #214 (R1, the runtime-call
  answer to the size question) is a separate, smaller change: it measured −11 to −12 % size
  (and about +1.5 % instructions).
- **Assembly modules for hot loops (C14):** at most about 0.5–1.5 KB per program (an estimate);
  BCC2's first remedy and a [speed](#speed) lever.
- **#188** shrinks assembly objects (the library `*a.o` modules, `RUNTIME.O`), not the
  passes: B objects are already 1.35–1.45 × their code.
- **Smaller tables** if needed: names in one string pool on the heap with no fixed-size
  slots, and optionally precompiled headers (`bcc -h BDIOH.H` writes `BDIOH.HP`, a binary
  `#define` table that loads with no parsing).

History: until 2026-12-02 this page planned BCC at 17–21 KB, BCC2 at 23–27 KB and BCC3 at
11–13 KB, from 12 bytes per source line, with the libraries but without the base, the
format readers and writers, and with line estimates that proved 2–2.4 times low.

### Disc cost of a compile

The temporary files are on the work disc in B. Each pass deletes its input when it
succeeds, so the peak is during BCC2: the source, `.TOK` and `.IR`, plus the `.O` files of
earlier compiles. Sizes, against the source size S (estimates; #106 measures `.TOK`, #107
`.IR`):

| File | Size |
|---|---|
| `.TOK` | about 0.5 × (S plus the text of the included headers) |
| `.IR` | about 0.5–1 S |
| `.O` | about 1.4 × the code: 1.35–1.45 for B objects (measured, see [code density](#code-density-of-the-current-compiler)); 1.7–1.9 for assembly objects (#115, see [object format](#object-file-format)) |

For `texted.b` (S = 18.8 KB, 8.3 KB of code) the peak is S + `.TOK` + `.IR` ≈ 19 + 13 +
19 KB ≈ 51 KB, about 400 of the double-sided work disc's 1,856 sectors, and `TEXTED.O` is
about 12 KB (measured with `bc --obj`: 12,077 B).

Freed space must be reused, or a work disc is full after a few compiles. Phase 0 therefore
makes bdos reuse freed space (#41: a new file goes into the largest free gap). Deleting the
*last* file on a disc already frees its space (the free pointer is computed from the live
files, once the allocation bug is fixed). That doesn't help here: `.O` is written after
`.TOK` and `.IR`, so deleting them leaves a hole in front of it. With #41 the next compile's
temporary files go into that hole.

### Speed

A budget, in emulator instructions so it doesn't depend on the host (decision C20,
**confirmed by the owner 2026-12-03**):

| Step | Budget | Host time at 0.49 M instructions/s |
|---|---|---|
| compile `helloworld.b` (17 lines, plus `std.h` 11 and `stdio.h` 21) through BCC, BCC2 and BCC3, program loads included | **≤ 30 M instructions**: BCC ≤ 12 M, BCC2 ≤ 10 M, BCC3 ≤ 8 M | about 60 s |
| link it with BLINK | **≤ 15 M instructions** | about 30 s |

- **What is counted:** from the first command (`bcc hello`) to the prompt after BCC3, with
  the three program loads and runs; for the link, from `blink hello` to the prompt. There is
  no disc swap to leave out.
- **Where it comes from:** BASM's first pass costs 100–140 k instructions per code line
  ([../06-bcc64.md](../06-bcc64.md)), BASM2 about 100 k per statement. About 35 code lines
  in BCC and about 30 statements in each later pass give about 4–5 M + 2 × about 3 M, plus
  the loads. #211–#213 also make the generated code faster, so the budget has a margin of at
  least 2×. The link budget is above the measured HELLO link session (28.5 s, about 14 M,
  boot and run included).
- **How it is measured:** each program's e2e test runs with `max_instructions` set to its
  share (BCC in #106, BCC2 in #107, BCC3 and the whole session in #108), so going over the
  budget fails the test. The PR records the host seconds of the session run alone
  (`--jobs 1`).
- **`texted.b`** (709 lines) is a recorded number in #108, not a budget.
- The passes spend most of their time in runtime helper calls (every variable access is a
  call): #211–#214, #17 and assembly modules for hot loops (C14) are the speed levers.
  Headers add to every compile (`bdioh.h` alone is 180 lines), which is a reason for
  precompiled headers. Disc I/O is cheap (DMA, 128 B per command).
- History: the estimate used before 2026-12-02 (1,000–3,000 instructions per source line,
  so 5–16 s for `texted.b` at 130k instructions/s) is replaced by this budget.

## Working with the tools: discs, commands and steps

### Which disc holds what

There are two drives. **Drive A holds the development disc and is only read. Drive B holds
the work disc, and everything a project reads or writes is on it:** sources, headers of
the project, temporary files, `.O` files and the `.PRG`. Both stay in their drives for a
whole compile and link: **no disc swap** (decision C20, decided by the owner 2026-12-03).
That needs logically double-sided discs (#216: 128 tracks, 1,856 allocatable sectors
instead of 832); the compiler programs and the rest of the development disc don't fit on
today's 832 sectors.

| Disc | Drive | Holds | Used (estimate) | Free (estimate) |
|---|---|---|---|---|
| development disc (`bcc.bdd`, D16; double-sided with #216) | A, always | boot, `BDOS.SYS`, `LS`, `CP`, `RM`, `TEXTED`, `BLINK`, the library `.O` and `.H` files (653 sectors today, measured) + `BCC`, `BCC2`, `BCC3` (519–647 sectors after #211–#214) | 1,172–1,300 of 1,856 | 556–684 |
| work disc (`work.bdd`, D16; double-sided) | B, always | `*.B`, the project's own `*.H`, `*.TOK` and `*.IR` (temporary), `*.O`, `*.PRG` | – | 1,856 at the start |

The "used" column counts today's files at their size before the code-size step, so it is
conservative. The development disc is never written during a build; the work disc always is.
`BASM` (`BASM.PRG` and `BASM2.PRG`, about 480 sectors today) stays on its own disc,
`basm.bdd` (D16), used in drive A when assembly modules are built: on the development disc
it would not fit at the high estimate. Until #216 lands, the compiler's e2e tests may stage
the programs on a scratch disc; #216 is in the exit of phase 3.1, before phase 4 ends.

Why this way, and not sources on the development disc or objects on a third disc:
- **Space.** The development disc has room for the tools, not for a project: the peak of a
  compile of `texted.b` is about 400 sectors of temporary files (see
  [disc cost](#disc-cost-of-a-compile)).
- **Builds create and delete files all the time.** With #41 freed space is reused, but it
  leaves gaps; they belong on a work disc, and A stays as it was shipped.
- **One write handle** means one output file at a time, but it can be on either drive. So
  nothing forces the output onto a different disc than the input.
- **The program runs where it is built:** `B>hello`.
- **The linker needs no disc of its own.** `BLINK` and the libraries are on the development
  disc, with the compiler and the editor.
- **A finished program** is copied with `cp` to whatever disc should carry it.

The rule the tools follow: **an output file goes to the drive of the main input file**. A
file named without a drive is looked up on the active drive. `#include` files and library
objects are searched on the main file's drive first, then on A.

With the shell search path (#128, phase 3) the user works on B and the tools are found on A:
`B>bcc hello`. Without it the same works from A with a prefix: `A>bcc b:hello`.

A project of two source files, start to finish:

```
B>texted                    write HELLO.B and UTIL.B (and UTIL.H)
B>bcc util                  UTIL.B ──► UTIL.TOK
B>bcc2 util                 UTIL.TOK ──► UTIL.IR
B>bcc3 util                 UTIL.IR ──► UTIL.O
B>bcc hello                 … the same three passes ──► HELLO.O
B>bcc2 hello
B>bcc3 hello
B>blink hello               HELLO.O + what it needs (UTIL.O, libraries from A) ──► HELLO.PRG
B>hello
```

From phase 5, `bcc hello` alone runs the three passes. The development disc stays in A and
the work disc in B from the first command to the last.

A very small program can be built on the development disc alone, in its free space. It's
a fallback, not the way to work.

### What the compiler does

**Command line:** `bcc [drive:]name`, then `bcc2` and `bcc3` with the same argument. The
name has no extension. One call compiles **one main file**, `NAME.B`. A project with
several source files compiles each one separately and links the `.O` files.

**Input:** `NAME.B` and the `.H` files it includes, all in texted format. Including is
nested at most 3 levels deep, the main file counted (3 read handles).

**Output:** `NAME.O` on the drive of `NAME.B`. `NAME.TOK` and `NAME.IR` exist only during
the compile: each pass deletes its input when it succeeds.

BCC (lexer):
1. Read the name from the command line. No name: print the usage line and stop.
2. Open `NAME.B` for reading. Not found: error.
3. Delete an old `NAME.TOK`, then create `NAME.TOK`.
4. Read the source record by record. Keep the texted line number of each record.
5. For `#include file.h`: open the file (main file's drive, then A), push it on the
   include stack and continue reading from it. At its end, close it and continue the file
   below. A fourth level is the error `include too deep`.
6. For `#define NAME value`: store it in the table. Elsewhere, replace whole identifiers
   that are in the table.
   For `#link name`: write a `LINK name` token. BCC2 copies it into the IR and BCC3
   writes it as a `de` record. `#code`, `#heap` and `#codelimit` travel the same way, as
   `ADDR` tokens and `ad` records.
7. Write every other line as tokens, with a `LINE` marker when the line or file changes.
8. At the end of the main file: write the end token, close, print `ok`.

BCC2 (parser):
1. Open `NAME.TOK`; delete an old `NAME.IR` and create `NAME.IR`.
2. Read tokens and rebuild the identifier table from the `NEWID` tokens.
3. For a prototype: store the function's name and parameter sizes.
4. For a function: parse it, give every local its frame offset, check that every called
   function is declared, and write its IR.
5. At the end: close both files, delete `NAME.TOK`, print `ok`.

BCC3 (code generator):
1. Open `NAME.IR`; delete an old `NAME.O` and create `NAME.O`; write the header record.
2. For each function: write `SECTSTAT` and `GLOBL`, then expand each IR operation into its
   template in the code buffer, with fix entries. A symbol used for the first time gets
   its `ee` record then. Flush by the [writing rules](#object-file-format).
3. Write the function's strings after its code, each with its local label.
4. At the end: write `ed 00`, close, delete `NAME.IR`, print `ok` and the code size.

On an error, every pass prints `FILE.EXT:line message`, closes and deletes its unfinished
output, leaves its input in place, and stops. Nothing is chained after an error.

### What the linker does

**Command line:** `blink [drive:]name`. One name, without the extension: the main object,
which also names the program. There are no address options: `#code`, `#heap` and
`#codelimit` stay in the source and reach the linker inside the objects.
The command line is too short for a list of objects, so **the linker finds the other
objects from the content of the ones it reads.**

**How it finds them: `#link`.** A source line `#link util` means "a program that contains
this module also needs `UTIL.O`". The compiler and the assembler copy it into the object as
a `de` (`NEED`) record. The line sits in the header, next to the prototypes it belongs to.
**Every object is named by a `#link`; nothing is derived from a header's file name.**

```
// UTIL.H                         // STD.H
#link util                        #link std        (the B bodies)
word util_sum(word a, word b);    #link stda       (the assembly routines)
                                  byte peek8(word Paddr);
```

- A program that includes `UTIL.H` gets the `NEED` without knowing which objects implement
  the header. A header with only `#define`s (`BDIOH.H`) has no `#link`.
- One header can name several objects (`STD.H`: a B module and an assembly module).
- Needs are followed through: if `UTIL.O` needs `STRINGS.O`, the program gets it too.
- A needed object that is missing is an error. One that is linked but not used costs only
  link time: dead-code elimination drops its sections.
- `RUNTIME.O` is always linked, first, without a `#link`.

**Input:** `NAME.O`, `RUNTIME.O`, and every object reached through `NEED` records. Each is
searched on the main object's drive, then on A.

**Output:** one file, `NAME.PRG`, on the main object's drive. It is a raw image for
`0x6000`, as today.

1. Read the name from the command line. Start the module list with `RUNTIME` and `NAME`.
2. **Pass 1.** Take the next module from the list that hasn't been read. Open its object
   (not found: error naming the module that needs it), check the `b0` record and the
   version, and read the records:
   - `de`: add the module to the end of the list, unless it's there already;
   - `ad`: store the address. A different value for one already stored is an error;
   - store every section (size), every global (section, offset) and which symbols each
     section refers to. Skip `CODE` contents.

   Close it. Repeat until every module in the list has been read.
3. Report a symbol defined twice, naming both modules.
4. Mark the sections reachable from the roots (every `SECTABS` section, and the entry: the first
   section of the first linked object, the runtime entry stub, which reaches `F_main`). Report every
   undefined symbol that a marked section uses, with the module that uses it.
5. Give each marked section its address, from the `#code` address (default `0x6000`), in
   list order. The runtime entry
   section is first.
6. **Check the size before writing anything:**
   - the image is over 32,640 bytes (255 sectors, the file-system limit): error
     `program too big`, with the size;
   - the image reaches the `#heap` or `#codelimit` address, or leaves too little room for
     the stacks: error;
   - the output disc has fewer free sectors than the image needs: error `disc full`.
7. Delete an old `NAME.PRG` and create `NAME.PRG`.
8. **Pass 2.** For each module in the list again, for each marked section: read each
   `CODE` record into the buffer, apply the fix records that follow it, and write the bytes.
9. Close. Print the program size and how many sections were kept and dropped.

All errors are found in steps 1–6, so a failed link never leaves a partial `.PRG`, and
never deletes the old one. The module list costs 8 bytes per module.

## Mixing B and assembly

```
.basm ──BASM (bc81asmc --obj on the host)──► .o ─┐
.b    ──BCC–BCC3 (bc --obj on the host)────► .o ─┼──BLINK (blink.py)──► .PRG
library .o files ────────────────────────────────┘
```

The assembler and the compiler write the same object format ([BOF](#object-file-format)),
and the linker doesn't know or care which language a module came from. Assembly code goes
into `.basm` modules, as whole routines that follow the B calling convention. B calls them
through prototypes like any B function, and they can call B. There's no assembly text
inside B sources any more, only a [raw-byte `asm`](#raw-asm-in-b) for a few inline
instructions. This replaces the 2026-11-10 plan (inline `asm "…"` text assembled by the
compiler); see [why](#why-not-inline-asm-text).

### The calling convention becomes an ABI

Today it's written down only as how the compiler happens to work (design decision C2,
[../03-compiler.md](../03-compiler.md)). Assembly modules depend on it, so it becomes a
frozen ABI. It is recorded as design decision [G16](../specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names) (#113):

- **Arguments.** The caller moves `sys_stackhead` forward by the size of the locals it has
  declared so far (`Context.push_scope` in `bc_ast.py`), stores the
  arguments as the callee's first locals, `cal`s, then moves `sys_stackhead` back. In the
  callee, an argument's offset is the sum of the sizes of the arguments before it (byte 1,
  word 2): `poke8(word Paddr, byte value)` finds `Paddr` at 0 and `value` at 2. An assembly
  routine reads them as the compiler does: `mov a, 0x02` + `cal :stackvar8gt8`.
- **Variadic functions** (`printf(word PformatStr)***`): a hidden word with the number of
  arguments comes first (offset 0), then the fixed arguments, then the extra ones as
  words. For `printf`: the count at 0, `PformatStr` at 2, the extra arguments at 4, 6, …
- **Return value** in `csci`, which callers use whole (C3). A routine declared `byte` must return it with `cs` = 0,
  so a caller can treat the result as a word. The host compiler doesn't truncate today (`byte f() { return 300; }`
  returns 300): a known quirk, recorded in G16, and outside the rule.
- **Registers:** the callee may change all of them, `A` and `F` included. Callers keep live
  values on the CPU stack, as generated code already does. The CPU stack is balanced on
  return.
- **Calling B from assembly:** move `sys_stackhead` forward past the routine's own frame
  (`stackheadrll8`, as in generated code), store the arguments, `cal`, move it back. A leaf
  routine that keeps nothing on the software stack doesn't touch `sys_stackhead`.
- **Entry from outside B.** Code entered by something other than a B call is an assembly
  stub that builds a frame and calls B. Examples: bcOS calling `bdio_call` through slot
  `0x37`, and the program entry point in `runtime.basm`.

Roadmap item 5b (#17, inline variable access) changes how generated code *reads*
variables, not where they are, so it stays compatible with this ABI.

### Symbol names

These rules are recorded in [G16](../specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names) too.

- **A B function `name` is the global symbol `F_name`.** Today the host makes numbered
  labels (`FPOKE80003`), which another module can't know. The prefix is needed because
  there is one namespace: today B's `peek16` (`std.b`) and the runtime's `peek16` both
  exist, and so do bdosh's B function `bdio_call` and bdio's assembly label `bdio_call`.
- **An assembly routine callable from B** defines `F_name` and exports it with
  `.global F_name`. B sees it through a prototype in a `.h` file, which gives the
  argument sizes the caller needs: `byte poke8(word Paddr, byte value);`.
- **Other assembly labels** (`poke16`, `os_metacall`, `sys_stackhead`) aren't callable from
  B by name. B reaches them through an `F_` routine or raw `asm`.
- **B globals**, if they come, would be `G_name`. Jump and string labels inside a B
  function stay local to the module and never reach the symbol table.
- Assembler identifiers are a letter, then letters, digits and `_` (`bc81asmc_grammar.py`),
  so `F_name` is valid as it is.

### Shared constants

Assembly needs the same constants as B: `bdioh.b` alone has 116 `#define`s. To keep one
source of truth, BASM (and `bc81asmc`) accept `#include file.h` and `#define NAME value`
lines with the same meaning as in B, and skip a header's prototype lines. A defined name
can be used wherever an operand takes a number (`mov a, BDIO_FREAD`); the value is written
in any form B accepts and sized by the operand. Without this, the constants would be
copied by hand into `.def` lines and drift. BCC and BASM share this code (`PRE`).

<a id="raw-asm-in-b"></a>
### Raw `asm` in B

For the few places where a call costs too much, or one or two instructions sit between B
statements:

```
asm 0xd8, 0x81;                                  // out #cs, a
asm 0xa8, :poke16;                               // cal :poke16
asm 0x18, hi(:bdio_call), 0x14, lo(:bdio_call);  // .mv csci, :bdio_call
```

- **Items:** a number 0–255 or a `#define` name (1 byte); `:name` (2 bytes, high byte
  first, `ABS16` fixup); `hi(:name)` / `lo(:name)` (1 byte, `HI8` / `LO8` fixup). Nothing
  else: no mnemonics, no labels, no relative jumps to symbols.
- **Context:** as with today's `asm`, a B statement before it leaves its value in `csci`,
  and the bytes run in order with the generated code.
- **Relative jumps** inside the bytes are encoded by hand (sign-magnitude, design decision
  G5) and must stay inside the statement.
- **Cost in the compiler:** about 30 lines per pass, and no encoder.
- **Use it rarely.** Anything with a label, or more than a few instructions, belongs in a
  `.basm` module. The bytes come from the assembler's output, not from memory: the encodings
  above were checked with `bc81asmc` (`cal :x` = `a8 hh ll`, `mov cs, n` = `18 n`,
  `mov ci, n` = `14 n`, `out #cs, a` = `d8 81`).
- **Decided (2026-11-30, owner, #127):** the host `bc` keeps `asm "…"` only as a host-only extension behind the
  `--asm-extensions` flag. It cannot be used in any shared code between the host and BC64, so it does not
  become part of B 1.4 ([C18](../specs/memory/design-decisions.md)). The issue body's "drop it (recommended)"
  was replaced by this comment. Without the flag, `asm "…"` is a compile error.

<a id="moving-todays-asm"></a>
### Moving today's `asm`

41 functions in `src/bdos` contain `asm "…"`, with 347 lines in all:

| Group | Functions | `asm` lines | After the move |
|---|---|---|---|
| assembly with a B header: the body is only "load a parameter into `csci`" statements, declarations and `asm` | 30, for example `peek8`, `poke16`, `memcpy` (`std`), `putc`, `puts`, `readsn` (`stdio`), `strcpy`, `upchar` (`strings`), `bdio_call` (`bdosh`), `bdio_getstate` (`bdio`), `eject` (`bdos`) | 127 | `.basm` modules, almost line for line. Each parameter statement becomes the `mov a, off` + `cal :stackvar8gt*` pair the compiler emits for it today, so sizes stay the same |
| `printf` (`stdio`) | 1 | 111 | all assembly. 111 of its 122 lines are already `asm`, and its `while` loop and pointer increment are a few instructions. It reads its extra arguments by the variadic rule, instead of from the address that reading `PformatStr` leaves in `dsdi` |
| allocator: `malloc`, `mfree`, `mcompact`, `mtotal` (`stdmem`) | 4 | 70 | B plus small assembly helpers that return one value each. Today `asm` stores the two results of the runtime's `mseek` into locals through a side effect: reading a local leaves its address + 1 in `dsdi`. That depends on compiler internals and breaks with any change to the helpers |
| bdio entry: `bdio_call` (`bdio`) | 1 | 17 | an assembly stub `bdio_call:` saves A, CSCI and DSDI, builds a frame and calls B's `bdio_dispatch(regA, regCSCI, regDSDI)`. The dispatcher is plain B |
| device and program control: `bdio_iosec`, `bdio_setdrive`, `bdio_execute`, the shell `main`, `putdecwnl` | 5 | 22 | small assembly helpers, or raw `asm` for one or two instructions (for example the shell installing `bdio_call` in slot `0x37`) |

The move is done on the host in phase 3, with the host tools, and the e2e scenarios must
pass unchanged. The linker's dead-code elimination works per section, so splitting the
routines into sections costs nothing in the programs that don't use them.

### What it costs

- **A call where inline code used to be:** `cal`/`ret` plus storing the arguments. Only the
  last group in the table has `asm` inside B control flow, and none of it is on a hot path.
- **The calling convention is frozen.** Changing argument offsets or the stack discipline
  later means changing every assembly module.
- **The host language changes:** `bc` keeps `asm "…"` until the libraries are moved, then
  drops it, so B 1.4 has only raw `asm`. Keeping it as a host-only extension would mean the
  byte-identical test never covers it.
- **Design decisions:** [G16](../specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names) records the ABI and symbol names, and [G15](../specs/memory/design-decisions.md#g15-object-files-are-bof-v1-a-record-stream-whose-layout-is-frozen) the object
  format. C5 ("modularity is textual: `#include`/`#define`, one image, no linker") is superseded by G16
  from phase 3, when programs are linked. It isn't deleted now, because it still describes how today's host
  builds work.

<a id="why-not-inline-asm-text"></a>
### Why not inline `asm "…"` text

That was the 2026-11-10 plan. Compared with it:
- **BCC3 needed the full encoder:** about 400 lines, 5 KB, which made it 16–18 KB instead of
  the 11–13 KB planned at the time (history: both at the old 12 B per line; see the
  [memory budget](#memory-budget-of-the-compiler) for today's plan).
- **`#define` had to be replaced inside `asm` text** but not inside other strings: a
  special case in both preprocessors (#19).
- **`asm` text depends on compiler internals** (the `dsdi` side effect above), and the
  byte-identical test would have frozen those internals for good.
- **BASM had to exist on the BC64 before the compiler,** and it had to be on the
  development disc, which is the tightest space number in this plan.

## The assembler (BASM)

A separate program, roadmap item 8, and a phase of its own (phase 2), **before** the linker
and the compiler on the BC64. It reads
one assembly source and writes one `.o`, in the same object format as the compiler, so
assembly and B modules link together.

- **One pass.** A reference to a label already defined (behind) gets its final value
  straight away. A forward reference writes a placeholder plus a fix entry, and the
  linker patches it. The assembler needs a label name table, but no second read of the
  source.
- **The syntax is easy to parse in B:** lowercase mnemonics, hex-only immediates with a
  fixed number of digits, `:label` references, `;` comments, four directives (`.org`,
  `.db`, `.mv`, `.def`). See [../02-assembler.md](../02-assembler.md).
- **New directives** for object output (the host `bc81asmc --obj` gets the same ones, see
  A14 in `docs/specs/memory/design-decisions.md`):
  - `.global name` / `.extern name`: export and import symbols. Without `.global`, labels
    stay local to the module;
  - `.sect name`: start a new section. It lets the runtime be split per routine so the
    linker drops what's unused (part 3 of #16). Routines that fall through into the next
    one stay in one section.
- **`#include` and `#define`** from `.h` files, as described under
  [shared constants](#shared-constants).
- **`.org`** is accepted only as the first line, and makes the whole file an absolute
  section at that address (the boot sector, `0x0e00`). Elsewhere it's an error.
- **Known quirks:** `out #r, imm` was broken on the host and unused. **Done in #11:** the host
  encoder emits `Dr HH` for the port registers `a`, `ci` and `di`, and BASM encodes it the same way.
- **Size estimate:** reader 200 (shared `RDR`) + `#include`/`#define` 150 (shared `PRE`) +
  operand parser 250 + encoder 400 (`ENC`) + label table 100 + object writer 150 (shared
  `BOFW`) + driver 50 = about **1,300 lines**, 15.5 KB of code + 4–6 KB of libraries +
  2–3 KB of label names (`bdos.basm` has about 300 labels) + 3–5 KB of `#define` table.
  That's **25–30 KB**: it fits as one program. If the measurement says otherwise, the
  levers are precompiled headers (see the [memory budget](#memory-budget-of-the-compiler))
  or a split into a parser pass and an encoder pass.
- **Test:** for the same source, `BASM` on the emulator gives `.o` bytes identical to
  `bc81asmc --obj` on the host. The inputs are `runtime.basm` (phase 1) and, once they
  exist, the library `.basm` modules (phase 3).

**Why before the linker and the compiler** (decided 2026-11-19; the earlier plan had it
last). BASM needs only the object format and `runtime.basm`, both from phase 1, and its
byte-exact reference `bc81asmc --obj` exists by then. Building it first tests the shared
modules (`RDR`, `PRE`, `BOFW`) on the simplest tool, and assembly programs can be built on
the machine before any B object exists. The cost: BASM becomes the first B tool to be
measured, and it's the biggest (25–30 KB against the 32,640-byte file limit). That's why
dead-code elimination in the host `bc` (#16) is a phase 0 prerequisite, and why BASM starts
with a size spike. BASM still doesn't have to be on the development disc for B work: it has
its own disc (`basm.bdd`, D16).

**Why not inside the compiler's pipeline.** The compiler doesn't write assembly text for
BASM to read. Its own code is about 30 fixed templates that BCC3 writes as bytes, and
assembly text for a whole program is far bigger than the disc (see the short answers). Raw
`asm` bytes are copied as they are, so the compiler has no encoder at all.

## `#include` on the machine

- **Handles.** The main file takes one read handle, so at most two nested levels of
  `#include` can be open at the same time. Headers rarely nest (`bdosh` includes `bdioh`,
  and that's all). Allow depth 3 in total and report `include too deep` beyond that. The
  write handle is the `.o` file and isn't affected.
- **Semantics.** Keep textual inclusion, as on the host: the reader keeps a stack of
  (handle, file name, line number) and switches handles. Error messages name the file.
- **File names.** `#include stdio.h` searches the drive of the main source first, then A.
  An explicit `a:stdio.h` works too. Today the host resolves paths relative to the main
  file's directory, so this is the same rule.
- **What changes in the sources.** Today `#include stdio.b` pastes the whole library body
  into every program. That's 6 KB of code compiled again and again: on the machine it
  multiplies compile time and doesn't fit in memory. The split:

  | Today | After the split |
  |---|---|
  | `bdioh.b` (only `#define`s) | `BDIOH.H`, unchanged content |
  | `std.b`, `stdio.b`, `strings.b`, `stdmem.b`, `bdostools.b` | `X.H` (`#define`s + prototypes) + `X.B` (B bodies) + `X.BAS` (assembly routines, where it has any) → `.O` files, built on the host first and on the BC64 from phases 2 and 4 |
  | `bdosh.b` (`#include bdioh.b` + wrappers) | `BDOSH.H`; `bdio_call` moves to an assembly module and the B wrappers stay B; both are linked in |
  | a program `#include`s the `.b` files | the program `#include`s the `.h` files; the linker adds the `.o` files |

  The host build keeps working during the transition: `bc` without `--obj` can still paste
  bodies until the assembly parts move to `.basm` modules. From then on, every program is
  linked.
- **`#define` semantics.** BCC replaces whole identifiers only (#19), in code but not
  inside string literals. That's simpler to write in B than substring replacement. With no
  `asm` text left, there's no exception to make. BASM applies the same rule to its operands.
  The host preprocessor must change to the same rule first, so both compilers stay
  identical.

## Linking

### Object file format

The object format is "BOF v1", and it is decided: design decision
[G15](../specs/memory/design-decisions.md#g15-object-files-are-bof-v1-a-record-stream-whose-layout-is-frozen)
records it (record layout decided 2026-11-13, `SECTSTAT`/`SECTABS` in #113). It is a record stream in a normal
BFS file, written through the buffered write call and read strictly in order: there is no
index, because bdos has no seek and the writer can't know sizes before it writes. All
16-bit values are big-endian (design decision G6).

**Every record is `tag(1) length(1) content[length]`**, so the content is at most 255
bytes. A reader that doesn't need a record skips it by its length.

| Tag | Record | Content | Meaning |
|---|---|---|---|
| `b0` | header | `version(1) module-name` | always the first record, so the tag is also the magic number |
| `ee` | `EXTRN` | `name` | declares symbol number k (k = 0, 1, 2… in order of the `ee` records). The symbol may be defined in another module or in this one |
| `de` | `NEED` | `module-name` | from `#link module-name`: `module-name.O` must be linked too; missing is an error |
| `ad` | `ADDR` | `kind(1) value(2)` | from `#code` (kind 0), `#heap` (1) or `#codelimit` (2): an address of the finished program |
| `55` | `SECTSTAT` | `name` | starts a relocatable section: one function, plus its strings. The section offset starts at 0. The linker keeps it only if something kept refers to it |
| `5a` | `SECTABS` | `address(2) name` | starts a section placed at `address`: never moved, always kept. The section offset starts at 0 |
| `91` | `GLOBL` | `name` | the global symbol `name` is at the current section offset |
| `c0` | `CODE` | `bytes` | code/data bytes appended to the current section, placeholders included |
| `1a` | `LABEL` | `n(2)` | local label n is at the current section offset |
| `ab` | `ABS` | `value(2) name` | an absolute global symbol (from `.def`) |
| `f1` | fix `ABS16` | `offset(1)…` | 16-bit absolute address at each offset; the target is in the placeholder |
| `f2` | fix `REL15` | `offset(1)…` | 15-bit relative offset (`jrx`, `clr`); the target is in the placeholder |
| `f8` | fix `HI8` | `(offset(1) target(2))…` | high byte of the target's address |
| `f9` | fix `LO8` | `(offset(1) target(2))…` | low byte of the target's address |
| `fa` | fix `REL7` | `(offset(1) target(2))…` | 7-bit relative offset (`jmr`) |
| `fb` | fix `HILO` | `(offset(1) target(2))…` | high byte at `offset`, low byte at `offset + 2`: the two `mov`s of `.mv csci, :x` (`18 hh 14 ll`) in one entry |
| `ed` | `END` | – | end of the module: `ed 00` |

A name is the rest of its record, so it carries no length of its own.

**Fix records.** They don't interrupt the code. A `CODE` record holds up to 255 bytes, and
the fix records that follow it patch bytes inside it; each `offset` is a position in that
`CODE` record.
- **Target encoding:** a 16-bit value. Top bit clear = symbol number k (from an `ee`
  record); top bit set = local label n in the low 15 bits.
- **16-bit kinds** (`f1`, `f2`) keep the target in the two placeholder bytes, so an entry is
  only the offset: 1 byte per call or jump.
- **8-bit kinds** (`f8`, `f9`, `fa`) have a 1-byte placeholder, which can't hold a target,
  so the entry carries it. `fb` does a `.mv` in 3 bytes instead of 6. `f8` and `f9` remain for
  a lone `hi(:name)` or `lo(:name)` in raw `asm`.
- There is no addend: the assembler has no `:label+n` expressions.

**Writing rules.** They make the output deterministic, which the byte-identical test needs.
- The writer flushes the `CODE` record when it is full, before a `LABEL`, `GLOBL`, `SECTSTAT`,
  `SECTABS` or `END`, and before a template (or raw `asm` item) that wouldn't fit whole. A
  placeholder never straddles two records.
- The fix records follow their `CODE` record directly, in tag order (`f1`, `f2`, `f8`,
  `f9`, `fa`, `fb`), with offsets ascending. Empty lists aren't written. A list longer than
  255 bytes continues in another record with the same tag.
- Every symbol a fix refers to is declared by an `ee` record before the `CODE` record that
  uses it. `91` only defines a name; it doesn't allocate a number. A call to a function in
  the same module therefore also goes through an `ee` record, and the linker resolves it by
  name like any other.

- A `de` record is written for every `#link` line and an `ad` record for every `#code`,
  `#heap` or `#codelimit` line, where they appear, repeats included. The linker ignores a
  module it already has.
- An `ee` record also flushes the `CODE` record, so symbols can be declared at their
  first use. So do `de`, `ad` and `ab` records: bytes written before them are in a `CODE`
  record that is already out.

**Worked example: `HELLO.O`.** `word main() { puts("hi"); return 0; }` with `#include stdio.h`
gives exactly these 99 bytes, one record per line (`'…'` is the ASCII of the hex before it):

```
b0 06 01 48 45 4c 4c 4f          header: version 01, module 'HELLO'
de 05 53 54 44 49 4f             NEED 'STDIO', from '#link stdio' in STDIO.H
55 06 46 5f 6d 61 69 6e          SECTSTAT: relocatable section 'F_main'
91 06 46 5f 6d 61 69 6e          GLOBL 'F_main' at offset 0
c0 06 18 00 14 00 11 00          CODE, offsets 0-5: .mv csci, <string> (18 hh 14 ll); mov a, 0x00
fb 03 01 80 00                   HILO at offset 1 (low byte at 3), target 8000 = local label 0
ee 0d 73 74 61 63 6b 76 61 72 38 73 74 31 36
                                 EXTRN 'stackvar8st16' = symbol 0, at its first use
c0 03 a8 00 00                   CODE, offsets 6-8: cal stackvar8st16 (placeholder 0000 = symbol 0)
f1 01 01                         ABS16 at offset 1 of that CODE record
ee 06 46 5f 70 75 74 73          EXTRN 'F_puts' = symbol 1, at its first use
c0 08 a8 00 01 18 00 14 00 b0    CODE, offsets 9-16: cal F_puts (placeholder 0001 = symbol 1);
                                   mov cs, 0x00; mov ci, 0x00; ret
f1 01 01                         ABS16 at offset 1 of that CODE record
1a 02 00 00                      LABEL: local label 0 is at offset 17 (0x11)
c0 03 68 69 00                   CODE, offsets 17-19: 'hi', 0
ed 00                            END
```

How the bytes were derived: the instructions are what the host compiler writes for this `main`
today. `bc` compiles it (built textually with `stdio.b`) to `.mv csci, :DATA0020`,
`mov a, 0x00`, `cal :stackvar8st16`, `cal :FPUTS0013`, `mov cs, 0x00`, `mov ci, 0x00`, `ret`
and `DATA0020: .db 'hi', 0x00`, which `bc81asmc` assembles at `0x602e` to
`18 60 14 3f 11 00 a8 60 94 a8 60 21 18 00 14 00 b0 68 69 00`. In the object every address
becomes a placeholder: `FPUTS0013` is the symbol `F_puts`, the runtime helper keeps its name
`stackvar8st16`, and the string label `DATA0020` is local label 0. The 16-bit placeholders
hold the target (`00 00`, `00 01`), the two 1-byte placeholders of the `.mv` are `00`, and
`fb` carries the target `80 00`. The records follow the writing rules: the `de` is written
where `#link` appears, before the section; each `ee` is written at its first use and
flushes the `CODE` record before it, whose fix record follows it directly; the strings come
after the function's code, behind their `LABEL`, which flushes the last `CODE` record. The
source has no `#code` or `#heap` line, so there is no `ad` record. The section is
`SECTSTAT`, so it has no address: the runtime entry stub (the first section of the first linked
object, a dead-code root) reaches `F_main`, which keeps it. Linked at
`0x602e`, local label 0 is `0x603f`, the address of `DATA0020` in the host build.

**Size.** A variable access is 5 bytes of code (`mov a, off` + `cal`) plus 1 fix byte. With
one fix record per patch it would be 11–12 bytes, because each fix would also split the
`CODE` record. The estimate for a whole `.o` was about 1.2–1.3 × the code size. Measured
with `bc81asmc --obj` in #115 it is **1.7–1.9 ×**: `bcos.basm` 3435 → 6082 bytes (1.77),
`boot.basm` 128 → 242 (1.89), the compiler output of `helloworld` 500 → 834 (1.67). Most of
the overhead is labels, not fixes: every local label is a 4-byte `LABEL` record and splits
the `CODE` record (2 more bytes), about 6 bytes a label (1,380 bytes in bcOS), and every
`jmr` is a 3-byte `REL7` entry. Filling backward relative jumps in place would save about 1%.
A two-pass BASM (reading the source twice) could fill every relative jump inside a section
and leave out the `LABEL`s nothing else uses, for about 1.4–1.5 ×, with no format change.
Kept one-pass in #115 (A14); the two-pass design is open for the owner to choose.

**Section records** (decided in #113, G15). There are two kinds, and no flags byte:
- `55` `SECTSTAT`, content `name`: a relocatable section. The linker places it after the
  sections before it and keeps it only if something it keeps refers to it.
- `5a` `SECTABS`, content `address(2) name`: a section placed at the absolute `address`
  instead of being appended to the image. It is not moved and it is always kept.
  Overlapping another section is a link error naming both. An `.org` file assembled with
  `--obj` (the boot sector) is one `SECTABS` section at its `.org` address (design decision
  A10 allows one `.org`, before any code or label).

The dead-code roots are every `SECTABS` section plus the first section of the first linked
object: the entry, which is the runtime entry stub, or the entry of an assembly-only
program. The entry is placed at `#code`.

A section's offsets start at 0 either way, and fix-ups in a `SECTABS` section resolve like
any other.

- **One section per function.** That makes dead-code elimination exact: the linker keeps a
  section only if something it keeps refers to it, starting from the roots (every `SECTABS`
  section and the entry, the first section of the first linked object). A B program's runtime
  entry stub reaches `F_main`.
- **`REL15`** is the sign-magnitude 15-bit encoding used by `jrx` and `clr`, and **`REL7`**
  the 7-bit one used by `jmr` (design decision G5). The linker must encode them the same way
  the assembler does, and reports a target out of range by the symbol's name.
- **Local labels** are numbered per module (a module like `bdos` has 181). The linker keeps
  them in an array of `2 × n` bytes while it handles that module.
- **Symbols the linker defines:** `__end` (the end of the image: today's `sys_stackhead`
  sits there and the variable stack grows from it) and `__heap` (the `#heap` address).
- **Program addresses** come from the `ad` records of all linked objects: `#code` is the
  base address (default `0x6000`), `#heap` the heap address, `#codelimit` an upper limit
  for the end of the image. Two objects that give different values for the same one are a
  link error naming both modules.
- **Libraries.** First version: plain `.o` files on the development disc, found through
  `NEED` records. Later: `LIBB.L`, the concatenated objects with an index of their
  global names at the start, so the linker reads only the members it needs.

### Linker algorithm (BLINK)

1. **Pass 1, symbols.** For each object in order, read the records. Note every section's
   size, its globals and what it refers to. Build:
   - a global symbol table (name in a string pool → section, offset);
   - a reference list per section: each external symbol it uses. Today's whole system has
     only a few hundred of these, at 2 bytes each.
2. **Mark** the sections reachable from the roots: every `SECTABS` section and the entry, the first
   section of the first linked object (for a B program: the runtime entry stub, which
   reaches `F_main`), following the reference lists. Report undefined symbols that are reachable.
3. **Lay out** the live sections from `0x6000` in order. Each one gets its address.
4. **Pass 2, emit.** For each object, read it again. For each live section, keep its local
   label offsets (the module's array from pass 1), apply the fix records, and write the bytes to
   the single write handle. The output is today's `.PRG` format: a raw image loaded at
   `0x6000`. The shell needs no change.

Memory: about 3 KB of tables for a program the size of `BDOS.SYS`. The linker itself is
estimated at 600–900 lines of B, about 8–11 KB plus libraries. **It fits easily.** It
reads one object at a time (one read handle) and writes one file (the one write handle).

A two-pass design is needed because the output can't be patched afterwards: all addresses
must be known before the first byte is written.

### What the linker gives the rest of the project

- **Roadmap item 5a / #16 (drop unused code) on the host:** link every disc program with
  `blink.py`. Each of the 8 programs on the disc carries most of the 6 KB of libraries, so
  dead-code elimination should save 2–4 KB per program, about **20 KB on the system disc**.
  That space is what the development disc needs.
- **Smaller `BDOS.SYS`**, which leaves more room before the file buffers at `0x5d00`. Today
  the margin is 1.5 KB.
- **The relocatable executables** from the bdos roadmap become a linker option: link at
  another base address.

## Programs bigger than memory

The limits are 32,640 bytes per file and about 38 KB of usable memory (40.9 KB minus the
stacks). Three ways past them, from simplest:

<a id="chaining"></a>
**1. Chaining: several programs, run one after another.** This is how the toolchain itself
works (BCC, BCC2, BCC3, then BLINK, then the program). Data passes between them in disc files.
- **What's missing:** a program can't start another one. The proposal is a new bdio call,
  `bdio_chain(Pcmdline)` (`0x1b`; `0x1a` is `random` now). It copies a command line into a small *next command*
  buffer and returns. When the current program returns to the shell, the shell runs that
  command line as if it had been typed.
- No stack tricks are needed: the program ends normally, and only the shell loop changes.
  The program loader (`bdio_execute`) stays shell-only.
- **Extensions:** the buffer can hold several commands (`bcc hello; blink hello; hello`),
  and a batch file with one command per line is the "script execution" item on the bdos
  roadmap.
- The shell command line (`0x0dd2`, 45 bytes) must survive until the next program reads
  it. It already does.

**2. Overlays: one program, with parts loaded on demand.** This is the classic CP/M and
Turbo Pascal technique.
- The program is split into a **root**, which is always loaded at `0x6000`, and
  **overlays**, which share one region after the root. Each overlay is its own file
  (`PROG.OV1`, `PROG.OV2`, …), linked at the overlay region's base address.
- The linker generates a stub for each overlay entry point. The stub loads the overlay if
  it isn't the current one, then jumps.
- Loading needs **no new bdos call**: `bdio_fbinopenr` + `bdio_fbinread` already read
  whole sectors to any address.
- **Rules:**
  - overlays call only the root, or their own functions;
  - data shared between overlays lives in the root;
  - the user picks the overlay groups (`blink -o parse.o,expr.o -o gen.o`).
- Program size is then limited by the disc, not by memory. An overlay switch costs one
  file open plus a few KB of DMA: cheap.
- For the compiler, adding a pass is simpler than overlays. Overlays are for programs that
  can't be split into steps with a file between them, like an editor or a game.

**3. Data in files, not in memory.** For the data side: a compiler keeps its symbol tables
in memory but streams everything else, and texted could page its buffer. This is a
per-program design choice, not infrastructure.

**4. Plan B: extend the file system.** Use a 2-byte file length in catalog v2 (bdos 1.1b,
already on the bdos roadmap). It removes the 32 KB file limit, but not the 40 KB memory
limit, so overlays are still needed above that. It changes the catalog format, which
touches `bdio.b`, `ls`, `cp`, `rm`, `cha`, `format`, `makedisc` and the e2e catalog reader.
That's why it's plan B: worth it only if plan A turns out not to be enough.

**5. Hardware options** (not part of either plan; they change the machine): bank-switched
memory behind an I/O port, or the bigger 80 × 32 discs of roadmap item 7. The bigger discs
would remove the development-disc squeeze described under [risks](#risks-and-open-questions).

## Disc and bdos prerequisites

Found while preparing this page. These are real problems today, and a compiler that
creates and deletes files on every run makes them much worse.

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | **A new file overwrites an existing file after `rm`** | Reproduced on a copy of `os.bdd`: `rm hellowrd.prg`, then texted `s new.txt`. `NEW.TXT` is allocated at 34/00, the start of `TEST.B`, and `cat -c test.b` then shows the new text. `rm` moves the last catalog entry into the hole, and `bdio_fcat_scanmem` then computes a free pointer that goes *backwards*. One cause found by reading the code: the free position is read back as `(freetrack << 4) \| freesector` (`bdio.b:192`), while `bdio_tracksector_add` uses `track << 8 \| sector`. From the second catalog sector on, the comparison uses mixed encodings. | Fixed by #111: the free-pointer computation is corrected and covered by e2e tests (rm, then create, then cat the old file). It blocked everything else here |
| 2 | `ls` reports 4 sectors too many free | `(FDD_TRACKS - freeTrack) * FDD_SECTORS + freeSector` (`ls.b:186`) adds the sector; it should subtract it. 52/02 shows `00C2` (194) free; 190 is right | Fixed by #111: free sectors are `1024 - (track × 16 + sector)` |
| 3 | Deleted space is never reused | allocation always continues after the last file | #41: first-fit allocation. A new file goes into the largest free gap, and writing past its end is `disc full` (decided 2026-11-19; it replaces a `pack` utility). A defragmenting utility is a later option |
| 4 | Only one write handle, and only one growing file at a time | `BDIO_FDESCRIPTOR_WRITE_MAX 0x00` | **keep it**: the design above writes one file per program. Raise it only if a later tool truly needs two |
| 5 | A program can't start another program | `bdio_execute` is shell-only and uses `cal` | the `bdio_chain` call ([chaining](#chaining)), #132 |
| 6 | Programs run only from the active drive | the shell looks up `NAME.PRG` in the current catalog | a search path: active drive, then A (#128) |
| 7 | The `CP.PRG` catalog entry is 56 sectors, the build 57 | known since #47 | fix it with the cp bug #73 |

## Host prerequisites

The BC64 compiler must match the host compiler, and the host compiler is the test oracle.
So these host changes come first. The full ordered list, with the emulator, assembler and
bdos fixes, is in [08-self-hosted-roadmap.md](08-self-hosted-roadmap.md).

0. **Golden tests (#15), then dead-code elimination in `bc` (#16).** BASM and BLINK are built
   by `bc`, and BASM's estimate is close to the file limit.
1. **Freeze the language as "B 1.4" for both compilers.** Fix the issues that would
   otherwise be implemented twice, or implemented differently on the BC64:
   - #19, token-based `#define`: whole identifiers, not inside strings;
   - #20, `return` anywhere: simpler for BCC2 to implement correctly than to copy the bug;
   - #18, precedence: **don't** change it before BCC. Keeping today's quirks is cheaper
     than migrating all the sources;
   - raw-byte `asm` added; `asm "…"` removed once the libraries are moved;
   - `#link name` added, in `bc` and in `bc81asmc`;
   - the `nop` the host writes at every label and function start removed (done in #104;
     measured on a trial build: `texted` −209 bytes, `bdos` −264, about −1.6 KB over all 18
     programs). The assembler first had to accept a label on a line of its own (#103). BCC3
     and `bc --obj` start without that `nop` too, so their `LABEL` and `FUNC` templates emit
     no bytes and the outputs stay byte-identical with the host.
2. **Object output on the host:** `.global` / `.extern` / `.sect`, `#include` / `#define`
   and `--obj` in `bc81asmc`; external references for prototypes and `F_name` symbols in
   `bc`. Move the runtime from `bc_stdlib.py` into `runtime.basm`, so the host and BASM
   assemble the same file.
3. **`blink.py`**, then link all disc programs with it: the size win and the test of the
   format.
4. **The ABI and symbol names** written down as a design decision (done in #113: [G16](../specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names)), then
   [today's `asm` moved](#moving-todays-asm) into `.basm` modules.
5. **Split the libraries** into `.h` + `.b` / `.basm` → `.o`.
6. **`ftool importtext` / `exporttext`** (#112), so tests can put B sources on a disc in texted
   format.

## Phased plan

| Phase | Content | Exit criterion |
|---|---|---|
| 0 | fixes: the allocation bug (#111), reuse of freed space (#41), emulator flags and encodings, assembler bugs (#64, #65, #103, …), `#define` (#19), `return` (#20), label `nop`s (#104), golden tests (#15) and dead-code elimination in `bc` (#16), `ftool importtext` (#112) | e2e: `rm` then create keeps other files intact and reuses the space; every program smaller after #16, sizes recorded |
| 1 | BOF format and the ABI as design decisions (G15 and G16, decided in #113), `bc81asmc --obj` with `.global`/`.extern`/`.sect` and `#include`/`#define`, `runtime.basm`, `blink.py` | an assembly-only program assembled with `--obj` and linked by `blink.py` runs |
| 2 | `BASM.PRG` and the shared modules `RDR`, `PRE`, `BOFW` | e2e: `runtime.basm` assembled **on the BC64** is byte-identical to `bc81asmc --obj`; an assembly program goes texted → `basm` → `blink.py` → run |
| 3 | raw `asm` and `#link` in `bc`, `bc --obj` with `F_name` symbols, today's `asm` moved into `.basm` modules, library split, every disc program linked through `blink.py`, no `asm "…"` left; shell search path, development disc; `BLINK.PRG` | every disc program runs its e2e scenarios unchanged when linked; e2e: host-built `HELLO.O` + libraries linked **on the BC64** give the same bytes as `blink.py` |
| 3.1 | re-plan from measured sizes (#209, C20); the code-size step #211–#214 (callee moves the frame, block locals, branch on compare flags, short variable access); logically double-sided discs (#216) | doc 07's size table re-measured after #211–#214, each step with its `code_size.csv` row; every disc has 1,856 allocatable sectors and the development disc holds BLINK, the libraries and room for BCC–BCC3 |
| 4 | prerequisites: #211–#214 and #216 (phase 3.1) done. First a spike: BCC built and measured. Then `BCC`–`BCC3`, exactly three programs, each at most 30,640 B: the B 1.4 language with raw `asm`, without globals; host `bc --tok`/`--ir` to test each format | e2e: `.TOK`, `.IR` and `.o` byte-identical to the host's for `helloworld`, `ls`, `cp`, `rm`, `cha`, `cat`, `texted` and the B parts of the libraries; linked, the programs run; compiling `helloworld` within 30 M instructions (BCC 12 M, BCC2 10 M, BCC3 8 M), linking it within 15 M |
| 5 | `bdio_chain` + chained commands in the shell, `bcc NAME` chains through `bcc2`, `bcc3` and the linker | one command from source to a running program |
| 6 (optional) | self-hosting: BASM, BCC–BCC3 and BLINK build their own sources on the BC64; overlays in the linker | the tools built on the BC64 are byte-identical to the host-built ones |

Phases 0 and 1 are worth doing even if the BC64 tools are never finished. They fix a
data-loss bug, deliver roadmap item 5a (#16) and make disc space reusable; linking in phase
3 frees about 20 KB more on the system disc.

The phases were reordered on 2026-11-19 (BASM moved from last to phase 2, `blink.py` into
phase 1, #16 and #41 into phase 0). The issue for each step is in
[08-self-hosted-roadmap.md](08-self-hosted-roadmap.md).

## Risks and open questions

- **The pass sizes are estimates.** BASM (phase 2) was the first real measurement of a B
  tool's size. **Measured (2026-12-02):** BASM and BLINK are 2–3× over their estimates, so
  the passes were re-planned in #209 (see the [memory budget](#memory-budget-of-the-compiler)).
  The "after" sizes rest on the estimated −30–35 % of the code-size step #211–#214; each
  step measures its real saving. The first step of phase 4 is a spike too: BCC built and
  measured, before the parser is written.
- **BCC2 over its budget.** BCC2 is 27.6–36.6 KB after the step against a hard 30,640 B.
  If its spike (#107) is over, #107 brings it under inside the three programs, in order:
  hand-written `.basm` modules for hot and table code (C14), moving work that doesn't
  change the `.IR` contract into BCC or BCC3, the #17 inline code model if 48b chose it
  (see [BCC2](#bcc2-the-tight-program)). If none of them is enough, #107 fails and goes back
  to the owner: a fourth program is not an option.
- **The code-size step comes first.** Before #211–#214, BCC (32.0–35.5 KB) and BCC2 don't
  fit in a file at all, so no compiler program is written before the step is done (the exit
  of phase 3.1).
- **Byte-identical output** means BCC3 and BASM must copy every host code-generation and
  encoding quirk (the
  constant shortcuts, the order of operands for commutative operators). If that proves too
  costly, fall back to comparing program output, which is a weaker test.
- **Disc space for the development disc.** Today `bcc.bdd` uses 653 of its 832 sectors
  (boot, `BDOS.SYS`, `LS`, `CP`, `RM`, `TEXTED`, `BLINK`, the library objects and headers),
  and BCC–BCC3 add 519–647 sectors after the code-size step: 1,172–1,300 sectors, which
  don't fit on a 832-sector disc. Logically double-sided discs (#216, 1,856 allocatable
  sectors) make it fit with 556–684 sectors free, so a compile and a link need no disc swap.
  #216 is a prerequisite of phase 4; until it lands, the compiler's e2e tests may stage the
  programs on a scratch disc. BASM stays on its own disc (`basm.bdd`). The bigger discs of
  #40 (80 × 32) are not needed for this.
- **Decided (2026-11-09):**
  - the compiler may have 2 or more passes, whatever keeps each one well under 32 KB
    (replaced on 2026-12-03: exactly three, below);
  - the file system isn't extended for this plan. A 2-byte file length (catalog v2) is
    plan B, not plan A.
- **Decided (2026-11-10), replaced on 2026-11-11:** the compiler handles `asm "…"` text
  with an encoder it shares with BASM, and BASM comes before the compiler.
- **Decided (2026-11-11):**
  - assembly code lives in `.basm` modules. The assembler and the compiler write the same
    object format, and the linker joins them;
  - assembly routines follow the B calling convention, which becomes a frozen ABI, with
    `F_name` symbols for B functions (recorded as [G16](../specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names) in #113);
  - the compiler keeps only a raw-byte `asm` statement and contains no assembler;
  - BASM runs on the BC64 as its own phase, after the compiler (replaced on 2026-11-19, below).
- **Decided (2026-11-13):** the object format is a stream of `tag, length, content`
  records of at most 255 content bytes, with no index. Fixes are offset lists after each
  `CODE` record, one tag per kind, with 16-bit targets kept in the placeholder and a
  combined `HILO` kind for `.mv`. See [object format](#object-file-format). Recorded as
  [G15](../specs/memory/design-decisions.md#g15-object-files-are-bof-v1-a-record-stream-whose-layout-is-frozen) in #113, with the `SECTSTAT`/`SECTABS` section records.
- **Decided (2026-11-13):** work discs: drive A holds the tools and libraries and is only
  read; sources, objects and the program are all on drive B. `blink` takes one name; the
  other objects come from `#link` lines, stored as `NEED` records. Every object needs a
  `#link`; a header's name implies nothing.
- **Decided (2026-11-13):** `#code`, `#heap` and `#codelimit` stay in the source and are
  passed through the compiler to the linker (`ad` records). `blink` has no address options.
- **Decided (2026-11-19):** the order of delivery is fixes → host assembler writes `.o` (with
  `blink.py`) → BASM on the BC64 → B objects on the host and BLINK on the BC64 → compiler
  passes. Dead-code elimination in the host `bc` (#16) is a prerequisite. Freed disc space
  is reused by bdos (#41, largest gap first) instead of a `pack` utility. `out #r, imm` is
  fixed (**done in #11**). The list is
  [08-self-hosted-roadmap.md](08-self-hosted-roadmap.md).
- **Decided (2026-12-03, #209, [C20](../specs/memory/design-decisions.md)):** the compiler is
  **exactly three programs** (BCC, BCC2, BCC3), each with a hard budget of 30,640 B; more
  than three is a failure of the plan, not an option, and BCC2's remedies stay inside the
  three. The sizes are planned after the code-size step #211–#214 (byte constants for byte
  stores are not done; #215 is a next-generation CPU idea only). All compiler programs,
  BLINK, the libraries and the headers are on one double-sided development disc (#216) in
  A, the work disc is in B, and a compile needs no disc swap. Speed budget: compiling
  `helloworld` ≤ 30 M instructions (BCC 12 M, BCC2 10 M, BCC3 8 M), linking it ≤ 15 M.
- **Decisions still open for the owner:**
  1. Is texted's record format the official source format (recommended: yes, and the
     reader also accepts plain lines)? **Decided in #129 (D16):** yes, TextEd records are the official source format; the host
     reader still accepts plain lines.
  2. Keep today's precedence quirks in B 1.4 (recommended)?
  3. Is self-hosting (phase 6) a goal, or is compiling user programs and libraries enough?
  4. ~~Does the host `bc` drop `asm "…"` once the libraries are moved (recommended), or keep
     it as a host-only extension?~~ **Decided (2026-11-30, #127):** keep it as a host-only extension
     behind `--asm-extensions`, not usable in shared code ([C18](../specs/memory/design-decisions.md)).

## Appendix: measurements

All on the `bc64` branch at `c433c1e`, 2026-11-09, from `src/`:

- **Program sizes:** sizes of the committed `src/bdos/*.sector(s)`. The empty program and
  the library-only program were compiled with `bc.py`, assembled with `bc81asmc.py`, and
  converted with `ftool.py btap2bin`.
- **Assembly sizes:** `wc -c src/bdos/texted.basm src/bdos/bdos.basm`.
- **Labels and functions:** counted in `src/bdos/bdos.basm` (`F…`, `LABEL…`, `DATA…`).
- **`asm` lines:** `grep -c 'asm "' src/bdos/*.b`. The functions were classified by a
  script: a function counts as "assembly with a B header" when every statement that isn't
  `asm` is a bare variable, a declaration or a `return`.
- **Raw `asm` encodings:** a test file assembled with `bc81asmc.py --btap` and converted with
  `ftool.py btap2bin`.
- **`#define`s and function names:** `grep` over `src/bdos/*.b`.
- **Allocation bug:** reproduced on a copy of `os.bdd`. Run `cat -c test.b`, then
  `rm hellowrd.prg`, then texted (`i 10 10`, `hello`, an empty line, `s new.txt`, `q`),
  then `ls -a` and `cat -c test.b` on the headless emulator. `NEW.TXT` is at 34/00, the
  first sector of `TEST.B`, and `TEST.B` starts with the record `10 hello`.
- **Emulator speed:** from [README.md](README.md) (key numbers).
- **Code density and `.o` ratios (2026-12-02, `8b362b4`):** on a fully built tree
  (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`), run
  `python3 docs/analysis/07-measurements/density.py src`. The script links each of `bdos`,
  `texted`, `ls`, `cp`, `format`, `cat`, `basm`, `basm2` and `blink` with `blink.link_program`
  and, per module, sums the sizes of the sections (kept, and all). It pairs each B module with its
  source (`src/bdos/X.b` or `src/bcc64/X.b`; the staged copies are in `src/build/asm/`) and
  counts all lines, code lines (not blank, not only a `//` comment) and statements (`;` plus
  `if`, `while`, `else`, outside strings and comments). The `.o` / code ratio is the size of the
  module's `.o` file over its total section size.
- **Where the generated code goes (2026-12-03):** on the same built tree, run
  `python3 docs/analysis/07-measurements/generated.py src`. In a temporary folder (nothing is written
  into `src/`) it copies `src/build/asm/*.b`, `*.h`, `*a.basm` and `src/bdos/*a.basm`, compiles `blink`,
  `basm`, `basm2` and `texted` flat with `python3 src/bc/bc.py NAME.b` and assembles with
  `python3 src/bc81asmc/bc81asmc.py NAME.basm --lst NAME.lst`. From the listing it counts, per program,
  the bytes of the own functions by construct (variable read / write, `STACKHEAD` moves, constants and
  addresses, compares, jumps, ...), the `STACKHEAD +=` that wrap a call against those that open a scope,
  the `cs:ci` to `ds:di` copies before `peek`, the byte stores of a word constant, and the offset
  distribution of variable reads. The lever estimates are not script output.
- **Emulator speed (2026-12-02):** a headless run of `basm.bdd` with `--max-instructions`
  5,000,000 and 20,000,000, timed on the host: 9.95 s and 40.9 s, so about 0.49 million instructions
  per second. The BLINK link time is the wall time of its e2e test (boot, link, run a HELLO).
