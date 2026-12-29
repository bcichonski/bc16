# bc64-2: the assemblers (BASM and bc81asmc)

Part of the [bc64-2 analysis](README.md). Two assemblers write the same objects: the host `bc81asmc` (Python, the
reference, [02-assembler.md](../02-assembler.md)) and BASM on the BC64 (B: `BASM.PRG` + `BASM2.PRG`,
[06-bcc64.md](../06-bcc64.md#the-assembler-basm-and-basm2-basmb-basm2b-basmib)). Every change below lands in both, and
BASM's output stays byte-identical to `bc81asmc --obj` (the test that holds the toolchain together).

## Where they stand

- **Language:** deliberately minimal (A3): lowercase mnemonics, hex immediates of fixed width, `:label` references, `;`
  comments, `.org .db .mv .def .assert`, the object directives `.global .extern .sect`, `#include`/`#define`/`#link` from
  `.h` files (A13), `hi(:x)`/`lo(:x)` in `.db` (A12), `#include X.basm` parts (A17). No expressions, no macros, no
  conditional assembly.
- **Output:** `.btap` (flat), `.o` (BOF v1, two-pass since #188, A14), `.lst` and `.map` on the host.
- **BASM on the BC64:** two programs, because the shared modules (RDR, PRE, BOFW) and the runtime alone are 26.7 KB of the
  32,640-byte file limit (C16). `BASM.PRG` is 26,274 B (6,366 B of room) after #249, `BASM2.PRG` 22,578 B. Pass 2 holds about
  150 names; only the first error is reported.
- **Earlier bc64 timings:** pass 1 cost **100,000–140,000 instructions per code line** (about 0.25 s natively), pass 2
  about 100,000 per statement, 70 % of it bdos file I/O. Assembling `runtime.basm` (656 lines) took 186 s + 66 s.

## What bc64-2 asks of the assemblers

1. **The bc8186 instructions** ([01-machine.md](01-machine.md#cpu-bc8186)): the new pairs `esei` and `xsxi`, the frame
   instructions, written `mov` with the width from the operands (`#[xsxi+o]`: constant, register or pair offset;
   constant stores; `mov xsxi, pp`), `cpl`/`cpr`/`fil`, `enter`/`leave` (only with ABI v3).
2. **One target per version** (owner, 2026-12-15): the new BASM assembles for the bc8186 only. Only the host
   `bc81asmc` still needs a guard, for the bcOS ROM, which stays bc8183 code shared by every machine.
3. **Better ergonomics** for the larger assembly that bc64-2 brings: device drivers, a ROM page for bcOS 2.0, the hot loops
   of games, a BASIC interpreter's inner loop.
4. **Speed on the machine.** 0.25 s per line is acceptable for a 600-line module, not for an assembler people use
   interactively.

## Proposals

### 1. New instructions without a second encoder

Today the encoding is written once in `src/bc818x_isa.py` (G14) and imported by the CPU and `bc81asmc`. BASM's encoder
(`ENC`, in B) is the one copy that is written by hand: the agreement is held by the byte-identical e2e tests, not by
construction.

- **Generate BASM's encoder tables from the ISA module.** A host script writes `basmenc.h` (or a `.basm` data module) with
  the mnemonic → form → bytes tables, and BASM's code becomes a table interpreter. The ISA forms describe byte layouts;
  BASM uses its encoder for pass 1's sizes as well as pass 2's bytes, so the table schema must also carry the CPU level
  of each form, the legal operands (which registers and pairs a form accepts), symbolic operands and the fixup each one
  needs. Pass 1 has a 6,188-byte margin, so the first step is a compact table for **one** instruction family, with both
  passes measured (size and speed), before the whole encoder moves. A new instruction is then one row in
  the ISA module plus the regenerated table; a unit test checks the generated file is current (like the other generated
  artefacts, it is a build output, or committed and guarded by a test, by G12's rule for each case).
- **Feature tags** in the ISA table (`bc8183`, `bc8186`), used by the emulator's machine profiles (the bc64 profile
  stops on a bc8186 form) and by `bc81asmc --cpu bc8183`, which the ROM build passes so bcOS never uses a new form.
  The new BASM, BCC and host `bc` produce bc8186 code only (owner, 2026-12-15), so there is no `.cpu` directive and no
  CPU level in the objects: BOF stays v1. A bc8183 object is still valid bc8186 code; the toolchain and the apps are
  rebuilt from source for bc64+ anyway.
- The disassembler #178 is not planned (owner, 2026-12-15); the agreement tests are the CPU, `bc81asmc` and BASM.

### `mov` replaces `.mv` (owner, 2026-12-15)

`mov pp, :label` and `mov pp, 0xHHHH` take the place of `.mv pair, :label`. It is a rename only: both assemblers
expand it to the same `mov hi, imm8` + `mov lo, imm8` (4 bytes, the BOF `HILO` fixup), so it is valid bc8183 code and
the ROM can use it too. The constant form is new (`.mv` took only a label). In the same story every hand-written
`.basm` (about 84 `.mv` lines) and the templates of `bc` and BCC3 move to `mov`, the output is checked byte-identical,
and `.mv` is then removed from both assemblers and the reference ([02-assembler.md](../02-assembler.md)).

### 2. Expressions, carefully

A3 ("no expressions") kept the assembler small enough to port. BASM now exists, and the missing pieces cost the hand-written
code real workarounds (`.mv` + `inc` for `:label+1`, constants copied by hand). Proposal: **constant expressions only**,
evaluated by the assembler, never by the linker:

- `+ - * / & | << >>` and parentheses on numbers and `#define`d names (`mov a, BDIO_FREAD + 1`);
- `:label + n` and `:label - n` where the label is in the same section or an `.org` file (resolved in pass 2), and as a
  BOF fix with an **addend** otherwise. BOF v1 has no addend (G15: "there is no addend"), so this one needs a BOF v1.1
  record (`ABS16A` with a 2-byte addend) and a BLINK change; it can be left out at first;
- `sizeof`-style helpers are not needed: `.def` + expressions do it.

Cost in BASM: an expression evaluator of perhaps 150–250 lines of B (3–4 KB), in pass 1, which has 6 KB of room. That is
tight; it may have to move to a shared module or to pass 2.

### 3. Conditional assembly and macros

- **`.if` / `.else` / `.endif`** on a constant expression: one source for bc64 and bc64-2 (`.if CPU >= 8184`), debug
  code behind a define (#46 rejects debug code in committed sources, so this use is dropped). Small in both assemblers.
- **Macros: still no.** The compiler is the place for higher-level code (A3's reasoning holds), and a macro processor in
  BASM costs memory it does not have. Repeated sequences go into routines; generated tables come from host scripts.

### 4. Ergonomics for larger assembly

- **Local labels** (`.loop` scoped to the last global label): fewer unique names in the tables (BASM2 holds about 150),
  and shorter, clearer sources.
- **`.ds n`** (reserve n zero bytes) and **`.dw`** (16-bit big-endian words): today `.db` with many zeros or pairs of bytes.
- **`.incbin file`** for fonts, sprites and level data of the video card and games.
- **All errors, not only the first** on the BC64 (up to a limit such as 10): the host already sorts and reports all.
- **A listing on the BC64** (`basm2 -l` writes `NAME.LST` with address, bytes and source line). It needs a second write
  handle (bdos 1.3, [03-bcos-bdos.md](03-bcos-bdos.md#2-files-and-handles)) or a third pass.

### 5. Speed on the machine

Pass 1 reads TextEd records, preprocesses the source and calls bdos. Before #249, looking up names in the
137 definitions from `bdioh.h` took 25.36 M of the 46.57 M net instructions for `bdioa` on bc64+.

1. **Measure** BASM's total instructions on `runtime.basm` before and after each change (no profiler).
2. **PRE hash (done in #249, bc64+ step 1.7).** BASM and BCC sum all name bytes and use the low six bits to select
   one of 64 chains. With the lookup in assembly, [BASM on `bdioa`](../06-bcc64.md#pre-lookup-measurements-249)
   takes 21.00 M net instructions, including 0.17 M for lookup.
3. **Precompiled headers**: `bdioh.h` parsed once into a binary `BDIOH.HP` that PRE loads with one read; most sources
   include it.
4. **Bigger reads**: RDR reads one sector at a time through the buffered calls; reading whole files into a bank (when
   banking exists) or several sectors per call cuts bdos overhead.
5. **The bc8186 itself**: BASM is compiled B, so frame-relative access speeds it up with no source change.

A realistic target is 3–5× faster before the bc8186 and another 2× with it.

### 6. One program again?

With banking, BASM's tables (the define table, the name table) can live in a bank page, and the two programs could
become one: no `.BAI` file, half the disc I/O. It is worth doing only if the `.BAI` round trip shows up as a large share in
the profile; otherwise the two-program design (C16) stays, as it is tested and byte-identical.

## Host assembler (`bc81asmc`)

Everything above lands here first (it is the reference). Host-only extras that cost BASM nothing:

- `--bin` output with padding (ROM pages for bcOS 2.0, the boot sector) instead of `ftool btap2bin`;
- `--cpu bc8183` for the ROM, and profile-aware `.assert`s (the legacy and the 128 memory layouts);
- a `--strict` mode that rejects what BASM rejects, so a source that builds on the host builds on the machine.

## Order

1. Feature tags in the ISA module and `bc81asmc --cpu bc8183` for the ROM (before any new instruction).
2. Generated encoder tables for BASM, one family first with both passes measured (the same story as the first new
   instruction, so the generator is proven on it). This comes before expressions, `.if` and listings.
3. The bc8186 instructions, group by group, in the order of [01-machine.md](01-machine.md#proposed-instructions-by-measured-payoff).
4. Speed: measured totals, the PRE hash (done in #249, bc64+ step 1.7), precompiled headers.
5. `.if`, local labels, `.ds`/`.dw`/`.incbin`, all errors.
6. Expressions (constant first, label + n with a BOF addend only if needed).

## Risks

| Risk | Mitigation |
|---|---|
| BASM pass 1 runs out of its 6 KB of room | measure every change with `scripts/code_size.py`; move code to a shared module or to pass 2; precompiled headers shrink PRE's work, not its code |
| the generated encoder disagrees with the CPU | the agreement tests run CPU, `bc81asmc` and BASM over every form in the table |
| BOF changes ripple to BLINK, `blink.py`, `bof.py` and G15 | avoid them where possible (expressions resolved in pass 2 need none); no BOF change is planned for the bc8186 |
