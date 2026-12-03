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
| Can a simple B compiler fit in user memory? | **Yes, as six programs** (`BCC` … `BCC6`, proposed in #209, decision C20; the owner confirms). n passes are fine (decided 2026-11-09), so the compiler is split until each program's high estimate is at most 30,640 B, 2 KB under the 32,640 B file limit. At the density measured on BASM and BLINK (about 17 B per source line) the whole compiler is 126.8–151.0 KB of code. The three passes planned before 2026-12-02 don't fit: BCC would be 32.0–35.5 KB and BCC2 40.7–50.8 KB. Six programs are 18.6–27.4 KB each, each with at least 13 KB of user memory left for data and stacks. See the [memory budget](#memory-budget-of-the-compiler). |
| Is `#include` feasible? | **Yes.** bdos has 3 buffered read handles, so the main file plus two nested levels can be open at once. The real problem is that today's `#include` pastes whole library *bodies*. On the machine that means compiling about 6 KB of library code and about 200 `#define`s for every program. Split them: headers (`.h`, declarations and `#define`s) are included as text; bodies are compiled once to `.o` files and linked. |
| Can programs be longer than user memory? | **Not today, and not by much without work.** The catalog stores a file's length in one byte, so a `.PRG` is at most 255 sectors (32,640 bytes): *less* than user memory. Plan A keeps the file system as it is: bigger programs use overlays (the linker writes extra files, each under 32 KB, that the runtime loads into a fixed area) or chaining (one program asks the shell to run the next). Both work with today's file API plus one small bdos addition. Plan B, only if plan A isn't enough, is a 2-byte file length in catalog v2. |
| What about linking? | **It is the easiest part, and the most useful.** A two-pass linker over object files needs a few KB of tables. It can also drop unused functions, which is roadmap item 5a ("drop unused code", #16), and that shrinks every program on the disc, not only the compiled ones. Build it on the host first (Python), then port it to B. |
| Does the "reads lines, emits tokens to disc" model work? | **Yes, it's plan A.** bdos has only **one write handle**, so the rule is: each pass reads one intermediate file and writes exactly one. The cost is disc space for intermediate files. Deleted space isn't reused today, so reuse of freed space (#41) becomes part of the plan; see [disc prerequisites](#disc-and-bdos-prerequisites). |
| Should the compiler write assembly text, like the host one? | **No.** `texted.basm` is 208 KB and `bdos.basm` 256 KB, both bigger than a whole disc (128 KB). The compiler writes machine code for its own templates directly: it uses only about 30 fixed instruction templates. An assembler still runs on the machine, as a separate tool (next row). |
| How is assembly code handled, and is there an assembler on the BC64? | **Assembly lives in its own modules** (decided 2026-11-11). `.basm` → assembler → `.o` and `.b` → compiler → `.o` write the same object format, and the linker joins them. Assembly routines follow the B calling convention, so B calls them like B functions, and they can call B. The compiler keeps only a **raw-byte `asm`** statement for a few inline instructions (`asm 0xa8, :poke16;`), so it contains no assembler. `BASM` runs on the BC64 as its own tool, **before** the linker and the compiler (order changed 2026-11-19). See [mixing B and assembly](#mixing-b-and-assembly) and [the assembler](#the-assembler-basm). |

**Verdict:** a B compiler and linker on the BC64 are feasible on today's machine, without
hardware or file-system changes, as a compiler of six programs on two compiler discs (re-planned in #209 from
measured sizes; the three passes planned before don't fit), a 2-pass linker and an assembler. A compile of
`helloworld` has a budget of 30 M emulator instructions, about a minute. The order that makes it work (changed on
2026-11-19) is: fixes in the emulator, assembler, compiler and bdos → object files from the
host assembler and a reference linker → assembler on the BC64 → B objects and split
libraries on the host, then the linker on the BC64 → compiler on the BC64. The step-by-step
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
Agreed. It's the plan: a compiler of six passes, where each pass is its own program, reads one
file and writes one file. See [the compiler](#the-compiler-bcc-to-bcc6). Two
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
 drive A while compiling: front-end disc   drive B: work disc (always)
 ┌──────────────────────────────────┐        ┌──────────────────────────────┐
 │ BDOS.SYS                         │        │ HELLO.B   (texted)           │
 │ BCC.PRG     reader + #include    │──────► │ HELLO.I   (BCC, temporary)   │
 │ BCC2.PRG    lexer                │        │ HELLO.TOK (BCC2, temporary)  │
 │ BCC3.PRG    statements           │        │ HELLO.STM (BCC3, temporary)  │
 │ STD.H STDIO.H BDIOH.H …          │        │ HELLO.EXP (BCC4, temporary)  │
 └──────────────────────────────────┘        │ HELLO.IR  (BCC5, temporary)  │
 drive A while compiling: back-end disc      │ HELLO.O   (BCC6 output)      │
 ┌──────────────────────────────────┐        │ HELLO.PRG (BLINK output)     │
 │ BDOS.SYS                         │        │ UTIL.B UTIL.H UTIL.O  (more) │
 │ BCC4.PRG    expressions          │        │ FAST.BAS → FAST.O  (BASM)    │
 │ BCC5.PRG    resolver             │        └──────────────────────────────┘
 │ BCC6.PRG    code generator       │
 └──────────────────────────────────┘
 drive A while linking and editing: bcc.bdd
 ┌──────────────────────────────────┐
 │ BDOS.SYS, LS, CP, RM, TEXTED     │
 │ BLINK.PRG   linker               │
 │ RUNTIME.O STD.O STDIO.O … (.O)   │
 │ STD.H STDIO.H BDIOH.H … (.H)     │
 └──────────────────────────────────┘

 A>b:                     (bcc.bdd in A)
 B>texted                 (write HELLO.B)
                          (front-end disc into A)
 B>bcc hello              HELLO.B (+ #include *.H) ──► HELLO.I
 B>bcc2 hello             HELLO.I   ──► HELLO.TOK  (deletes .I)
 B>bcc3 hello             HELLO.TOK ──► HELLO.STM  (deletes .TOK)
                          (back-end disc into A)
 B>bcc4 hello             HELLO.STM ──► HELLO.EXP  (deletes .STM)
 B>bcc5 hello             HELLO.EXP ──► HELLO.IR   (deletes .EXP)
 B>bcc6 hello             HELLO.IR  ──► HELLO.O    (deletes .IR)
                          (bcc.bdd into A)
 B>blink hello            HELLO.O + A:RUNTIME.O + A:STD.O … ──► HELLO.PRG
 B>hello                  shell loads HELLO.PRG to 0x6000 and runs it
```

This is the plan proposed in #209 (decision C20, the owner confirms): six programs on two
compiler discs, because together they need 993–1,183 sectors and a disc has 832 for files
(see [which disc holds what](#which-disc-holds-what)). The disc names are chosen in #106
and #107. With `bdio_chain` (phase 5), `bcc hello` starts the chain and each pass chains to
the next when it succeeds; the user still changes the disc in A between BCC3 and BCC4.

- The tools live on drive A and the work on drive B. No disc has room for the tools *and*
  their output. Repeated compiles also eat space unless deleted space is reused (see
  [disc prerequisites](#disc-and-bdos-prerequisites)).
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
| `BASM.PRG` | B, built on the host | BC64 | the assembler: one assembly file in (texted format, extension `.BAS` because names are 8+3), one `.o` out. Not needed to compile B programs |
| shared modules: `RDR` (texted-format reader), `PRE` (`#include`/`#define`), `BOFW` (object writer) | B | BC64 | written once for BASM (phase 2) and reused by the compiler passes. The instruction encoder `ENC` belongs to BASM alone |
| `BCC.PRG` … `BCC6.PRG` | B, built on the host | BC64 | the compiler, in six passes (proposed in #209, C20): `.b` → `.I` → `.TOK` → `.STM` → `.EXP` → `.IR` → `.o`. The last pass writes machine code for its templates directly and copies raw `asm` bytes. It contains no assembler |
| `ftool importtext` / `exporttext` | Python | host | move text files between the host and texted format on a `.bdd` |

### The compiler (BCC to BCC6)

Six passes, each its own `.PRG`, each reading one file and writing one file (proposed in
#209, decision C20; the owner confirms). The first pass is named `BCC`, not `BCC1`: it's
the command the user types, and with chaining (phase 5) it starts the others. Until
2026-12-02 this page planned three passes (lexer, parser, code generator); at the measured
density two of them don't fit in a file (see the [memory budget](#memory-budget-of-the-compiler)).
The old lexer is now BCC and BCC2, the old parser BCC3 to BCC5, the old code generator BCC6.

| Pass | Reads | Writes | Holds in memory | Does |
|---|---|---|---|---|
| **BCC** reader + preprocessor | `NAME.B` + `#include`d `.H` files (texted format) | `NAME.I` | `#define` table, include stack, one line | parses texted records (shared `RDR`), handles `#include`/`#define`/`#link`/`#code`/`#heap`/`#codelimit` (shared `PRE`), writes the expanded lines with file and line markers |
| **BCC2** lexer | `NAME.I` | `NAME.TOK` | identifier table, one line | turns the text into tokens, drops `//` comments, interns identifiers |
| **BCC3** statements | `NAME.TOK` | `NAME.STM` | block stack, one statement | parses declarations, functions, blocks and statements; passes each expression on as a bracket-matched token run |
| **BCC4** expressions | `NAME.STM` | `NAME.EXP` | operator stack, one expression | turns each expression into postfix, with the host's precedence and unary quirks |
| **BCC5** resolver | `NAME.EXP` | `NAME.IR` | function table (names, parameter types), locals of the current function | scopes and frame offsets, checks declarations and calls, spells out calls, decides the constant shortcuts, writes stack-machine IR |
| **BCC6** code generator | `NAME.IR` | `NAME.O` | external symbol list, local label counter, one function's strings | expands each IR operation into the host compiler's code template, copies raw `asm` bytes and their fixups, writes the object records (shared `BOFW`) |

`.TOK` and `.IR` keep the formats below, so the planned host oracles `bc --tok` (#130) and
`bc --ir` (#131) stay valid. `.I`, `.STM` and `.EXP` are new boundaries: this page says what
they carry; their byte formats are designed in #106 (`.I`) and #107 (`.STM`, `.EXP`).

#### `.I`: expanded source (BCC → BCC2)

The source after the preprocessor, still as text. The texted record framing is gone,
`#include` files are pasted in where they are included, `#define` lines are gone and every
defined name is replaced by its value (whole identifiers, not inside strings, #19). Lines
keep their text, so BCC2 lexes them as it would lex the source.

- **File and line markers**, so later passes report an error in a header by its own file
  name and texted line number. They become the `FILE` and `LINE` tokens of `.TOK`.
- **`#link`, `#code`, `#heap` and `#codelimit` are passed through**, to become `LINK` and
  `ADDR` tokens.
- **BCC's own errors:** an `#include` that isn't found or is nested too deep, a full
  `#define` table.
- Expected size: about the source plus the text of the headers it includes.

#### `.TOK`: token stream (BCC2 → BCC3)

The source with everything the parser doesn't need removed: no comments, no blanks, no
`#define`s, no `#include` lines, no texted record framing (BCC already removed the last three). What is left is one byte per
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

- **Identifiers are interned inside the stream.** A later pass rebuilds the same name table
  from the `NEWID` tokens as it reads. This puts the name table into the one file BCC2 is
  allowed to write. Function names, parameters and locals are all just identifiers here:
  BCC2 doesn't know which is which.
- **`#define` values are already replaced** (by BCC, in `.I`). BCC2 never sees a defined
  name, so those names get no `NEWID`. The replacement is lexed like source text, so it can
  be any token.
- **Prototypes from headers are in the stream** as ordinary tokens, with `FILE` and `LINE`
  markers, so later passes report an error in a header by its own file name and line.
- **Raw `asm` needs no token of its own:** the keyword, numbers, `:` + identifier, `hi` /
  `lo` (ordinary identifiers) and commas.
- **`#code`, `#heap` and `#codelimit` are passed through** as `ADDR` tokens, like `#link`.
  They describe the finished program, so only the linker can apply them.
- **BCC2's own errors:** a character that starts no token, an unterminated string or
  `'c'`, a full identifier table.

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

#### `.STM`: statements (BCC3 → BCC4)

The program's structure with the expressions left as tokens. BCC3 parses declarations,
prototypes, function bodies, blocks, `if`/`else`, `while`, `return` and raw `asm`, and
checks the syntax around them. Each expression (a condition, a `return` value, an
assignment, a call standing as a statement, an argument list) is copied on as the run of
`.TOK` tokens it was made of, with its brackets matched, so BCC4 never has to find where an
expression ends.

- Identifiers stay `.TOK` identifier numbers; the `NEWID` tokens, `LINE`, `FILE`, `LINK`
  and `ADDR` travel on, so later passes keep the names and the line numbers.
- **BCC3's errors** are syntax errors outside expressions: a missing `;`, `)` or `}`, a
  statement or declaration in the wrong place, an unsupported feature (a global).
- Expected size: about the size of `.TOK`.

#### `.EXP`: postfix expressions (BCC4 → BCC5)

`.STM` with every expression turned into postfix: operands and operators in the order
they are evaluated, with the host's precedence quirks (#18, kept in B 1.4) and its unary
scope already applied. Calls are marked with their argument count. Everything else is
copied from `.STM` unchanged.

- **BCC4's errors** are syntax errors inside an expression: a missing operand or bracket,
  an operator in the wrong place.
- Expected size: about the size of `.TOK`.

#### `.IR`: stack-machine IR (BCC5 → BCC6)

The program after parsing: no names of variables, no types, no syntax. What is left is a
list of operations, **each of which is exactly one code template of the host compiler**
(`bc_ast.py`). BCC3–BCC5 make every decision; BCC6 only looks up a template, fills in a number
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

What BCC3–BCC5 have already done, so BCC6 doesn't have to (BCC4 the order of the operators, BCC5 the rest):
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
- **All checks are done:** undeclared names, wrong argument counts, duplicate locals. BCC6
  reports only its own limits.

What is left for BCC6:
- **Choosing the short or long form** of a variable access and of `ENTER` / `LEAVE`, from
  the number in the payload.
- **Jump offsets.** A `JMP` or `JZ` to a label already seen gets its final `jrx` offset; a
  forward one gets a placeholder and a fix entry.
- **Runtime helpers.** `stackvar8gt16`, `peek16`, `eq16` and the others aren't in the IR.
  BCC6 knows which helper each template calls and writes an `ee` record at its first use.
- **Strings.** BCC6 keeps the strings of the current function in memory and writes them at
  `ENDF`, each with a local label. The limit is one function's strings, not the file's.
- **Symbol numbers.** IR symbol numbers aren't object symbol numbers, because the object
  also has the helpers. BCC6 keeps a small table from one to the other.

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

Expected size: 0.5–1 × the source text. The IR has no `LINE` markers: BCC6's few errors
name the function.

- BCC6 is almost table-driven: a template per operation, plus the object writer. That's
  the reason to split BCC5 from BCC6. The resolver needs the symbol tables, the template
  expander doesn't, and the expander is where the byte-identical test is decided.
- Instruction templates have fixed lengths, so BCC6 always knows its code offset without
  an assembler.

#### Rules shared by the passes

- **Byte-identical output as the main test.** With the host's templates and constant
  shortcuts, BCC–BCC6 on the emulator and `bc --obj` on the host should give the **same `.o`
  bytes** for the same source. That's a much stronger test than comparing program output.
  It needs the host compiler's quirks fixed or frozen first; see
  [host prerequisites](#host-prerequisites). Each intermediate format can also be tested on
  its own: write `.TOK` and `.IR` from Python too (`bc --tok` #130, `bc --ir` #131) and
  compare. Whether `.I`, `.STM` and `.EXP` get host oracles too is decided in #106 and #107.
- **Jumps.** A backward jump (`while`) targets a label BCC6 has already seen, so it writes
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
- **Errors:** every pass up to BCC5 prints `file:line message` from the markers, stops at the
  first error, and doesn't chain to the next pass. Don't try to recover: on this machine
  the second error message is rarely worth the code.
- **Clean-up:** each pass deletes its input when it succeeds (BCC2 deletes `.I`, BCC3
  `.TOK`, …, BCC6 `.IR`; BCC leaves the source alone). A failed pass leaves its input in
  place for inspection. So at most one pass's input and output exist at a time.
- **Merging is allowed, on measurement.** Two neighbouring passes may become one program
  once a spike measures that the merged program's code is at most 30,640 B. The formats are
  the contract, so a merge only drops one writer and one reader (5–7 KB). The likeliest is
  BCC2 + BCC3 (28.8–35.9 KB: it fits only if the lexer and the statement code come in
  about 23 % under their high estimates). No cut into five programs fits at the high
  estimates, which is why six are planned. A pass that grows past 30,640 B is split again.

### Memory budget of the compiler

Re-planned on 2026-12-02/03 in #209 (decision C20, proposed; the owner confirms). The
estimates use the planning rule of [code density](#code-density-of-the-current-compiler):
this page's old line estimate × 2.0–2.5 at 17 B per line, measured modules at their measured
size (RDR 6.6 KB, PRE 9.3 KB, BOFW 8.4 KB), plus per program the base (3.4 KB of runtime and
libraries), a driver (1.7–2.1 KB) and 2.5–3.5 KB for each format reader and writer. KB here
is 1,000 B. A program is planned when its **high** estimate is at most **30,640 B**, 2 KB
under the 32,640 B file limit. These are estimates, not measurements; the spikes of #106–#108
replace them.

**Components** (own code, estimate):

| Component | Old estimate (lines) | Estimate |
|---|---|---|
| lexer | 250 | 8.5–10.6 KB |
| statements | 300 | 10.2–12.8 KB |
| expressions | 350 | 11.9–14.9 KB |
| symbols, scopes, frames, checks | 250 | 8.5–10.6 KB |
| code templates | 200 | 6.8–8.5 KB |
| raw `asm` | 30 | 1.0–1.3 KB |

**The three passes planned before 2026-12-02, at this rule** (history: they were planned at
12 B per line, without the base and the format readers and writers). Only the last fits:

| Program | Estimate | Against 30,640 B |
|---|---|---|
| BCC (RDR + PRE + lexer + `.TOK` writer) | 32.0–35.5 KB | over the file limit: it is BASM's first pass plus a lexer, and `BASM.PRG` is already 32,371 B |
| BCC2 (reader + expressions + statements + symbols + `.IR` writer) | 40.7–50.8 KB | over the file limit |
| BCC3 (reader + templates + raw `asm` + BOFW) | 23.8–27.2 KB | fits |
| total | 96.5–113.5 KB | |

**The six programs (the plan):**

| Program | Content | Reads → writes | Estimate | Sectors | Headroom (at the high estimate) | Data at run time |
|---|---|---|---|---|---|---|
| BCC | RDR + PRE (texted records, `#include`, `#define`, `#link`, `#code`/`#heap`/`#codelimit`) | `NAME.B` + `.H` → `NAME.I` | 23.5–24.9 KB | 184–195 | ≥ 5.7 KB | `#define` table 3–5 KB, include stack, stacks 2 KB |
| BCC2 | lexer, identifiers interned | `.I` → `.TOK` | 18.6–23.1 KB | 146–181 | ≥ 7.5 KB | identifier table 1–2 KB, one line |
| BCC3 | statements, declarations, blocks; each expression passed on as a token run | `.TOK` → `.STM` | 20.3–25.3 KB | 159–198 | ≥ 5.3 KB | block stack, stacks 2 KB |
| BCC4 | expressions to postfix, host precedence and unary quirks | `.STM` → `.EXP` | 22.0–27.4 KB | 172–215 | ≥ 3.2 KB | operator stack, stacks 2–3 KB (recursion) |
| BCC5 | function table, scopes, frame offsets, checks, calls spelled out, constant shortcuts | `.EXP` → `.IR` | 18.6–23.1 KB | 146–181 | ≥ 7.5 KB | function table about 2.5 KB (126 functions in `src/bdos`, names 11 characters on average), identifier table 1–2 KB, locals 0.5 KB, stacks 2 KB |
| BCC6 | code templates as bytes, raw `asm`, BOFW | `.IR` → `NAME.O` | 23.8–27.2 KB | 186–213 | ≥ 3.4 KB | symbol list 1 KB, one function's strings, stacks 1 KB |
| total | | | 126.8–151.0 KB | 993–1,183 | | |

Every program also has at least 13 KB of the 40,958 B of user memory for its data and
stacks (the largest code is 27.4 KB), and no program needs more than about 9 KB of data.

- **Merging:** two neighbours may be merged once spikes measure that the merged program is
  at most 30,640 B; see the [rules shared by the passes](#rules-shared-by-the-passes). The
  likeliest is BCC2 + BCC3. No five-program cut fits at the high estimates.
- **Smaller tables** if needed: names in one string pool on the heap with no fixed-size
  slots, and optionally precompiled headers (`bcc -h BDIOH.H` writes `BDIOH.HP`, a binary
  `#define` table that loads with no parsing).

**Levers**, and how they move the numbers:

- **#17, inline variable access (roadmap step 48b).** Today a variable access is 5 bytes
  (`mov a, off` + `cal`), and an inline sequence can't be that short. For size it counts as
  **0** until the spike of step 48b measures otherwise; it is a [speed](#speed) lever. If the
  spike shows a saving of X % of generated code, every own-code figure above scales by
  (1 − X); about 23 % would allow the BCC2 + BCC3 merge.
- **Assembly modules for hot loops (C14).** Hand-written assembly for character
  classification, name hashing and table scans: at most about 0.5–1.5 KB per program (an
  estimate, not measured). Mainly a speed lever.
- **More passes (C16-style).** Each extra program costs about 10–12 KB of disc (base, driver
  and a writer/reader pair, about 80–95 sectors), one more program load and one more
  temporary file.
- **#188** shrinks assembly objects (the library `*a.o` modules, `RUNTIME.O`), not the
  passes: B objects are already 1.35–1.45 × their code.

### Disc cost of a compile

The temporary files are on the work disc in B. Each pass deletes its input when it
succeeds, so the peak is one pass's input and output, plus the source and the `.O` files
of earlier compiles. Sizes, against the source size S (estimates; #106 measures `.I` and
`.TOK`, #107 `.STM`, `.EXP` and `.IR`):

| File | Size |
|---|---|
| `.I` | about S plus the text of the included headers |
| `.TOK` | about 0.5 × `.I` |
| `.STM`, `.EXP` | about the size of `.TOK` |
| `.IR` | about 0.5–1 S |
| `.O` | about 1.4 × the code: 1.35–1.45 for B objects (measured, see [code density](#code-density-of-the-current-compiler)); 1.7–1.9 for assembly objects (#115, see [object format](#object-file-format)) |

For `texted.b` (S = 18.8 KB, 8.3 KB of code) the peak is S + `.I` + `.TOK` ≈ 19 + 25 +
13 KB ≈ 57 KB, about 450 of the work disc's 832 sectors, and `TEXTED.O` is about 12 KB
(measured with `bc --obj`: 12,077 B).

Freed space must be reused, or a work disc is full after a few compiles. Phase 0 therefore
makes bdos reuse freed space (#41: a new file goes into the largest free gap). Deleting the
*last* file on a disc already frees its space (the free pointer is computed from the live
files, once the allocation bug is fixed). That doesn't help here: `.O` is written after the
temporary files, so deleting them leaves a hole in front of it. With #41 the next compile's
temporary files go into that hole.

### Speed

A budget, in emulator instructions so it doesn't depend on the host (proposed in #209,
decision C20; the owner confirms):

| Step | Budget | Host time at 0.49 M instructions/s |
|---|---|---|
| compile `helloworld.b` (17 lines, plus `std.h` 11 and `stdio.h` 21) through all six programs, program loads included | **≤ 30 M instructions** | about 60 s |
| link it with BLINK | **≤ 15 M instructions** | about 30 s |

- **What is counted:** from the first command (`bcc hello`) to the prompt after BCC6, with
  the six program loads and runs but without the disc swaps (an e2e session per disc); for
  the link, from `blink hello` to the prompt.
- **Where it comes from:** BASM's first pass costs 100–140 k instructions per code line
  ([../06-bcc64.md](../06-bcc64.md)), BASM2 about 100 k per statement. About 35 code lines
  in BCC and about 30 statements in each later pass give about 4–5 M + 5 × about 3 M, plus
  the loads. The link budget is above the measured HELLO link session (28.5 s, about 14 M,
  boot and run included).
- **How it is measured:** each pass's e2e test runs with `max_instructions` set to its
  share of the budget (BCC and BCC2 in #106, BCC3–BCC5 in #107, BCC6 and the whole session
  in #108), so going over the budget fails the test. The PR records the host seconds of the
  session run alone (`--jobs 1`).
- **`texted.b`** (709 lines) is a recorded number in #108, not a budget.
- The passes, compiled by today's `bc`, spend most of their time in runtime helper calls
  (every variable access is a call): #17 and assembly modules for hot loops (C14) are the
  speed levers. Headers add to every compile (`bdioh.h` alone is 180 lines), which is a reason
  for precompiled headers. Disc I/O is cheap (DMA, 128 B per command).
- The estimate used before 2026-12-02 (1,000–3,000 instructions per source line, so 5–16 s
  for `texted.b` at 130k instructions/s) is replaced by this budget.

## Working with the tools: discs, commands and steps

### Which disc holds what

There are two drives. **Drive A holds a tools disc and is only read. Drive B holds the work
disc, and everything a project reads or writes is on it:** sources, headers of the project,
temporary files, `.O` files and the `.PRG`. The compiler needs two tools discs of its own
(proposed in #209, decision C20; the owner confirms): its six programs need 993–1,183
sectors, and a disc gives 832 sectors to files (sectors 0–191 are the system area on every
disc, D12). So they don't fit on one disc, with or without anything else.

| Disc | Drive | Holds | Used (estimate) | Free (estimate) |
|---|---|---|---|---|
| compiler front end (new; named in #106) | A while compiling | `BCC`, `BCC2`, `BCC3` and the nine library `.H` files (about 95 sectors) | 584–669 | 163–248 |
| compiler back end (new; named in #107) | A while compiling | `BCC4`, `BCC5`, `BCC6` | 504–609 | 223–328 |
| `bcc.bdd` (as today, D16) | A while linking and editing | `LS`, `CP`, `RM`, `TEXTED`, `BLINK`, the library `.O` and `.H` files | 653 | 179 (measured) |
| work disc (`work.bdd`, D16) | B always | `*.B`, the project's own `*.H`, the temporary files (`.I`, `.TOK`, `.STM`, `.EXP`, `.IR`), `*.O`, `*.PRG` | – | 832 at the start |

The tools discs are never written during a build; the work disc always is. `BASM` stays on
its own disc (`basm.bdd`, D16), used in drive A when assembly modules are built.

A compile runs BCC–BCC3 with the front-end disc in A, then BCC4–BCC6 with the back-end disc
in A, then BLINK with `bcc.bdd` in A. Drive B never changes. In the e2e tests that is one
emulator session per disc, with the work disc carried from one session to the next. The
bigger discs of #40 (80 × 32, roadmap item 7) would put every tool on one development disc
and remove the swaps; they are the way to one disc later, not a prerequisite.

Why this way, and not sources on the compiler discs or objects on a third disc:
- **Space.** No tools disc has room for a project: the peak of a compile of `texted.b` is
  about 450 sectors of temporary files (see [disc cost](#disc-cost-of-a-compile)).
- **Builds create and delete files all the time.** With #41 freed space is reused, but it
  leaves gaps; they belong on a work disc, and A stays as it was shipped.
- **One write handle** means one output file at a time, but it can be on either drive. So
  nothing forces the output onto a different disc than the input.
- **The program runs where it is built:** `B>hello`.
- **The linker needs no disc of its own.** `BLINK` and the libraries are on `bcc.bdd`, with
  the editor.
- **A finished program** is copied with `cp` to whatever disc should carry it.

The rule the tools follow: **an output file goes to the drive of the main input file**. A
file named without a drive is looked up on the active drive. `#include` files and library
objects are searched on the main file's drive first, then on A.

With the shell search path (#128, phase 3) the user works on B and the tools are found on A:
`B>bcc hello`. Without it the same works from A with a prefix: `A>bcc b:hello`.

A project of two source files, start to finish:

```
B>texted                    write HELLO.B and UTIL.B (and UTIL.H)       bcc.bdd in A
                            front-end disc into A
B>bcc util                  UTIL.B ──► UTIL.I
B>bcc2 util                 UTIL.I ──► UTIL.TOK
B>bcc3 util                 UTIL.TOK ──► UTIL.STM
B>bcc hello                 … BCC to BCC3 again ──► HELLO.STM
B>bcc2 hello
B>bcc3 hello
                            back-end disc into A
B>bcc4 util                 UTIL.STM ──► UTIL.EXP
B>bcc5 util                 UTIL.EXP ──► UTIL.IR
B>bcc6 util                 UTIL.IR ──► UTIL.O
B>bcc4 hello                … BCC4 to BCC6 again ──► HELLO.O
B>bcc5 hello
B>bcc6 hello
                            bcc.bdd into A
B>blink hello               HELLO.O + what it needs (UTIL.O, libraries from A) ──► HELLO.PRG
B>hello
```

Running the front-end passes for every file before the disc swap saves swaps. From phase 5,
`bcc hello` alone runs the passes on the disc in A (`bcc4 hello` starts the second disc).

### What the compiler does

**Command line:** `bcc [drive:]name`, then `bcc2` … `bcc6` with the same argument. The
name has no extension. One call compiles **one main file**, `NAME.B`. A project with
several source files compiles each one separately and links the `.O` files.

**Input:** `NAME.B` and the `.H` files it includes, all in texted format. Including is
nested at most 3 levels deep, the main file counted (3 read handles).

**Output:** `NAME.O` on the drive of `NAME.B`. `NAME.I`, `NAME.TOK`, `NAME.STM`, `NAME.EXP`
and `NAME.IR` exist only during the compile; each pass deletes its input when it succeeds.

BCC (reader and preprocessor):
1. Read the name from the command line. No name: print the usage line and stop.
2. Open `NAME.B` for reading. Not found: error.
3. Delete an old `NAME.I`, then create `NAME.I`.
4. Read the source record by record. Keep the texted line number of each record.
5. For `#include file.h`: open the file (main file's drive, then A), push it on the
   include stack and continue reading from it. At its end, close it and continue the file
   below. A fourth level is the error `include too deep`.
6. For `#define NAME value`: store it in the table. Elsewhere, replace whole identifiers
   that are in the table.
   For `#link name`: pass it on. BCC2 makes it a `LINK` token, BCC3–BCC5 copy it into
   the IR and BCC6 writes it as a `de` record. `#code`, `#heap` and `#codelimit` travel the
   same way, as `ADDR` tokens and `ad` records.
7. Write every other line, with a file and line marker when the line or file changes.
8. At the end of the main file: close, print `ok`.

BCC2 (lexer):
1. Open `NAME.I`; delete an old `NAME.TOK` and create `NAME.TOK`.
2. Turn each line into tokens, with a `LINE` token when the line changes and a `FILE`
   token when the file changes. A new identifier is written as `NEWID`, a known one by its
   number.
3. At the end: write the end token, close both files, delete `NAME.I`, print `ok`.

BCC3 (statements):
1. Open `NAME.TOK`; delete an old `NAME.STM` and create `NAME.STM`.
2. Parse prototypes, functions, blocks and statements; copy each expression on as a
   bracket-matched token run.
3. At the end: close both files, delete `NAME.TOK`, print `ok`.

BCC4 (expressions):
1. Open `NAME.STM`; delete an old `NAME.EXP` and create `NAME.EXP`.
2. Turn each expression into postfix, with the host's precedence; copy the rest.
3. At the end: close both files, delete `NAME.STM`, print `ok`.

BCC5 (resolver):
1. Open `NAME.EXP`; delete an old `NAME.IR` and create `NAME.IR`.
2. Rebuild the identifier table from the `NEWID` tokens.
3. For a prototype: store the function's name and parameter sizes.
4. For a function: give every local its frame offset, check that every called function is
   declared, spell out the calls, and write its IR.
5. At the end: close both files, delete `NAME.EXP`, print `ok`.

BCC6 (code generator):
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
.b    ──BCC–BCC6 (bc --obj on the host)────► .o ─┼──BLINK (blink.py)──► .PRG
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
- **The code generator (then BCC3) needed the full encoder:** about 400 lines, 5 KB, which
  made it 16–18 KB instead of the 11–13 KB planned at the time (history: both at the old
  12 B per line; see the [memory budget](#memory-budget-of-the-compiler) for today's plan).
- **`#define` had to be replaced inside `asm` text** but not inside other strings: a
  special case in both preprocessors (#19).
- **`asm` text depends on compiler internals** (the `dsdi` side effect above), and the
  byte-identical test would have frozen those internals for good.
- **BASM had to exist on the BC64 before the compiler,** and it had to be on the
  compiler's disc, which is the tightest space number in this plan.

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
with a size spike. BASM still doesn't have to be on a compiler disc for B work: it has its
own disc (`basm.bdd`, D16).

**Why not inside the compiler's pipeline.** The compiler doesn't write assembly text for
BASM to read. Its own code is about 30 fixed templates that BCC6 writes as bytes, and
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
- **Libraries.** First version: plain `.o` files on `bcc.bdd`, found through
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
works (BCC to BCC6, then BLINK, then the program). Data passes between them in disc files.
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
   - #20, `return` anywhere: simpler for the compiler (BCC3 and BCC5) to implement correctly than to copy the bug;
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
| 4 | first a spike: BCC built and measured. Then `BCC`–`BCC3`: the B 1.4 language with raw `asm`, without globals; host `bc --tok`/`--ir` to test each format | e2e: `.TOK`, `.IR` and `.o` byte-identical to the host's for `helloworld`, `ls`, `cp`, `rm`, `cha`, `cat`, `texted` and the B parts of the libraries; linked, the programs run |
| 5 | `bdio_chain` + chained commands in the shell, `bcc NAME` chains through `bcc2`, `bcc3` and the linker | one command from source to a running program |
| 6 (optional) | self-hosting: BASM, BCC–BCC3 and BLINK build their own sources on the BC64; overlays in the linker | the tools built on the BC64 are byte-identical to the host-built ones |

Phases 0 and 1 are worth doing even if the BC64 tools are never finished. They fix a
data-loss bug, deliver roadmap item 5a (#16) and make disc space reusable; linking in phase
3 frees about 20 KB more on the system disc.

The phases were reordered on 2026-11-19 (BASM moved from last to phase 2, `blink.py` into
phase 1, #16 and #41 into phase 0). The issue for each step is in
[08-self-hosted-roadmap.md](08-self-hosted-roadmap.md).

## Risks and open questions

- **The pass sizes are estimates.** BASM (phase 2) is the first real measurement of a B
  tool's size, and it starts with a spike. **Measured (2026-12-02):** BASM and BLINK are
  2–3× over their estimates, so the passes are re-planned in #209 before phase 4. The first step of phase 4 is a spike too: BCC (reader, lexer and `#define`
  table) built and measured, before the parser is written. If it's far
  over 8 KB of own code, BCC2's estimate is wrong too: plan a fourth pass from the start.
- **Byte-identical output** means BCC3 and BASM must copy every host code-generation and
  encoding quirk (the
  constant shortcuts, the order of operands for commutative operators). If that proves too
  costly, fall back to comparing program output, which is a weaker test.
- **Disc space for the development disc.** Boot, catalog and `BDOS.SYS` take 184 sectors;
  `LS`, `CP`, `RM`, `TEXTED` and `CAT` 358 more; BCC–BCC3 about 335 (about 42 KB of code
  with today's libraries); BASM about 165; BLINK about 110; libraries and headers about
  150. That's about 1,300 sectors: **well over** a 1,024-sector disc. After #16 (phase 0) and linking (phase 3),
  dead-code elimination removes about 4 KB of libraries from each tool and about 20 KB from
  the utilities, giving about 980 sectors: it **only just fits**. BASM isn't needed to
  compile B, so it can go on a separate assembler disc: the development disc is then about
  850 sectors after dead-code elimination, with room to spare. Leaving `CAT` off (62
  sectors) gives a little more. The bigger discs of roadmap item 7 would remove the problem.
  Each tool and pass carries its own copy of the libraries, so dead-code elimination matters a lot here.
- **Decided (2026-11-09):**
  - the compiler may have 2 or more passes, whatever keeps each one well under 32 KB;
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
