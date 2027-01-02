# bcc64 (the BC64 toolchain written in B)

Reference: `docs/06-bcc64.md`. Decisions C12, C16, C17, C19 and C33 in `docs/specs/memory/design-decisions.md`.

This folder holds the B sources of the tools that run on the BC64 itself: the assembler (#119: `basm`, which is BASM.PRG, pass 1, and `basm2`, which is BASM2.PRG, pass 2), the linker (#105: `blink`, BLINK.PRG, C19), and the
compiler passes BCC, BCC2 and BCC3 (#106–#108; design in `docs/07-toolchain-design.md`). They are **not part of bdos**. They are
ordinary bdos programs, and they include the bdos libraries (`std.b`, `bdosh.b`, …) from `src/bdos/`. Nothing in
`src/bdos/` may include a file from here. Since #126 they are linked with blink: `./buildasm` copies the bdos sources and the library
objects (`bdos/*.o`, built by `./buildos`) with the bcc64 sources into `build/asm/`, builds `rdr pre bofw basmi` with `bc --obj` and
`basma basm2a prea` with `bc81asmc --obj` there, and `./bcl` links `basm` and `basm2` into `build/asm/basm.prg` and `basm2.prg` (the sources of `basm.bddmanifest`); it also links `blink` into `build/asm/blink.prg` (on `bcc.bddmanifest`).

## Shared modules

`rdr.b` (line reader), `pre.b` (preprocessor) and `bofw.b` (BOF v2 object writer) are include libraries; `basmi.b` is built the same way. Include them after
`std.b` and `bdosh.b`, and include `rdr.b` before `pre.b`. In an object build each is a library object (`rdr.o`, `pre.o`, `bofw.o`, `basmi.o`).
- PRE (#249, C33) reserves the first 128 bytes of the caller's define table for 64 chain heads. Keep the entry layout in
  `pre.h`, `pre.b` and `prea.basm` in sync. Only `pre_bucket` computes the hash (sum all name bytes, keep six low bits).
  `pre_find` walks one chain. B handles insertion and rebuilds the chains after removing a changed definition.
  `pre.b` has `#link prea` for these routines and `pre_same`, also used by BCC and BASM.
- Each `X.b` starts with `#include X.h`, and every `#define` and prototype is in the header (`src/tests/test_bcc64_headers.py`). Its dependency lines follow
  (`#include Y.h` + `#link Y`, for example `rdr.b`: `std`, `bdosh`, `stdio`; `pre.b` links `std`, `rdr`, `prea`), so the library compiles alone (D15).
- They have no globals and no fixed addresses: the caller provides the context blocks (`X_CTX_LEN`).
- Function names start with `rdr_`, `pre_` or `bofw_`, and must not clash with a bdos library function (the build fails on a duplicate).

## The assembler programs

- `basm.b` and `basm.h`: BASM.PRG (pass 1). Include `std.b`, `bdosh.b`, `rdr.b`, `pre.b` and `basmi.b`. Reads `NAME.BAS`,
  writes `NAME.BAI`.
  Part rule (#252, A17): an included `X.BAS` is pasted as assembler lines (as `bc81asmc` pastes `X.basm`); every other include
  is a header (`unexpected line in a header` for a body line), and so is a part included from a header (`basm_inhdr` walks the
  RDR include stack, depth 3).
- Part files (#252, C31): `basm2.b` pastes `basm2stm.b`, `blink.b` pastes `blinklay.b`, `bcc2.b` pastes `bcc2expr.b` and `bcc2stmt.b`, `bcc3.b` pastes `bcc3code.b` by `#include <part>.b` (no `.h`), so each source is at most 255 TextEd sectors and the module is unchanged. `main` stays in the main file.
- `basm2.b` and `basm2.h`: BASM2.PRG (pass 2). Include `std.b`, `bdosh.b`, `bofw.b` and `basmi.b`. Reads `NAME.BAI` twice
  (read 1 lays out and classifies, read 2 writes; #188), writes the object `NAME.O`, then deletes `NAME.BAI`.
- `basmi.b` and `basmi.h`: the `.BAI` format, the only code the two passes share. Its `BAI_*` defines are the record kinds and
  the form ids of `bc818x_isa.FORMS`.
- `basmtab.b` (pass 1) and `basm2tab.b` (pass 2): the generated tables of the promoted bc8186 forms (#300, C32), pasted
  by `basm.b` and `basm2.b`. They cover all 30 bc8186 frame forms (#318, G25) and the block forms
  `cpl esei`, `cpr esei`, `fil esei` (#302, G24). Read `basm_ptab(part)` and `basm2_ptab(part)` from 0 to the empty string.
  Entries are 8 and 14 characters respectively. Parts split between entries at the 254-character limit.
  The block mnemonics have no hand-table group. Pass 1 must
  skip the hand table for them. Do not edit the generated parts: `src/basmtab.py` writes them from `bc818x_isa.py` (`PROMOTED_FORM_KEYS`).
  Regenerate from `src/` with `python3 basmtab.py`; `python3 basmtab.py --check` must exit 0 (`src/tests/test_basmtab.py`).
- Each program's memory map is in its header as `#define`s. Keep the header comment and the addresses together, and the code
  must end below `#heap 0xc000`.
- The form table of pass 1 (`basm_match`) and the encoding table of pass 2 (`basm2_form`) are both checked against
  `bc818x_isa.FORMS` by `src/tests/test_basmi_forms.py` and `src/tests/test_basm2_forms.py`. A change to the ISA forms needs both.
- `basma.basm` (`basm_scan`, `basm_strip`) and `basm2a.basm` (`basm2_look`) are the assembly modules of the hot loops (#125, C14). The
  `.h` keeps the prototypes, `basm.b` has `#link basma` and `basm2.b` has `#link basm2a`; flat `bc` finds the module next to the `.b`.
  `src/buildasm` copies both and `prea.basm` into `build/asm/` and assembles them with `bc81asmc --obj`. There is no text `asm "…"` in this folder (`src/tests/test_no_text_asm.py`).
  Use only instruction forms BASM accepts in a bcc64 module. Check the object from BASM + BASM2 against `bc81asmc --obj`
  (for PRE, `test_e2e_basm_prea`). A module section that calls a B function names it `F_name` (C17).
- Function names start with `basm_`, `basm2_` or `basmi_`. `main` is the entry point of each program and is not a library function.
- Each compiler pass calls `argchain` after closing files and printing `ok` (D23). The shell runs
  `bcc2`, `bcc3` and finally `blink` with an explicit input drive. Use `-c` after the name to skip
  linking, or `-s` to isolate one pass for byte comparisons and measurements.
- `bcc.b` and `bcc.h`: BCC.PRG (#106, C26), pass 1 of the compiler. Includes `std.b`, `bdosh.b`, `strings.b`, `bdostls.b`,
  `bdosargs.b`, `rdr.b` and `pre.b` (`pre_objmode` on: `#include X.b` is a `LINK`); `#link stdio`. Writes `NAME.TOK` (the `bc --tok` format, C25). Its memory map is in `bcc.h` and the code
  must end below `#heap 0xa800`. Function names start with `bcc_`. Its size is `bcc64/bcc` in `src/bc/code_size.csv`.
  Part rule (C31): with no `X.H`, PRE reads `X.B` as a part (no `LINK`, its own `FILE` marker); neither: `file not found: X.H`.
- `bcc2.b` and `bcc2.h`: BCC2.PRG (#107, C28), pass 2 of the compiler. A bdos program (no RDR or PRE): reads `NAME.TOK` twice and
  writes `NAME.IR` (the `bc --ir` format, C27). Its memory map is in `bcc2.h` and the code must end below `#heap 0xb800`. Function
  names start with `bcc2_`. Its size is `bcc64/bcc2` in `src/bc/code_size.csv`.
  Global rule (C31): a function with its body in any `.B` file (the main file or a part) is global, as on the host.
- `bcc3.b` and `bcc3.h`: BCC3.PRG (#108, C29), pass 3 of the compiler. A bdos program with BOFW (`bofw.b`), no RDR or PRE: reads
  `NAME.IR` twice and writes the object `NAME.O`, byte-identical to `bc --obj`, then deletes `NAME.IR`. Its memory map is in
  `bcc3.h` and the code must end below `#heap 0xb000`. Function names start with `bcc3_`. Its size is `bcc64/bcc3` in `src/bc/code_size.csv`.
  On both reads, `bcc3_op` looks ahead after `LDC`. An adjacent `STVB` or `STVW` through ±127 becomes one
  `E5` (low byte or full word, G25). Larger offsets keep the load and long store. Put back any other
  opcode, including `END`. Keep both reads in step with `bc_ir.constant_store`.
  For individual ops use the bc8186 templates of the host (#301): a variable access up to |offset| 127 is one `E3` short frame line (`LDVB` adds `mov cs, 0x00`), from 128 on the long `stackvar*` runtime form; the entry stub sets `xsxi` (`E6`) after the head. No C21 entries or `stackvar8*` short forms (the host API has no bc8183 reference set since #327).

## Source style

- Every line of a `.b` or `.h` here is at most 80 characters, with tab and printable ASCII only and no line that is
  exactly one space (TextEd limit, D16; `RDR_MAXLINE` in `rdr.h`). The rule is checked for every tracked source by
  `src/tests/test_source_line_rules.py` (`SourceLineRulesTests`), which needs no file list.
- Wrap a long call, condition or expression after a comma or an operator. A function header or prototype cannot span
  lines in the host `bc`, so shorten its parameter names or pass the values through memory.
- A string table longer than a line is written as adjacent string literals, one per line, each at most 80 characters.
  The host `bc` and BCC join them at compile time (C30), at most 254 bytes in all (D17).
- This markdown file is not a source and is outside the rule.

## Tests and size

- The e2e tests are the area `bcc64`: `src/tests/test_e2e_shared_modules.py` and `src/tests/test_e2e_basm*.py` (BASM, BASM2 and
  the `.o` identity with `bc81asmc --obj`), with programs and goldens in
  `src/bc64/testdata/e2e/shared_modules_*`. A test copies `src/bdos/*.b|h` and `src/bcc64/*.b|h` with the `*a.basm` modules into one temp folder and
  compiles there.
- Since #307 the missing `bdos128.map` blocks `scripts/code_size.py`, including `--record`.
  See the [#367 size log](../../docs/specs/plans/367-Choose-Where-Code-And-B-Stack-Go.sizes.md#size-log).
- PRE events 8 and 9 carry `#stack` and `#overlay`. Keep `ADDR` kinds 3 and 4 in sync across
  `.TOK`, `.IR`, `.BAI` and BOF v2. With `#stack` the BCC3 stub loads `__stack` (C35).
- A single `.PRG` is at most 32,640 bytes (255 sectors), and B code costs about 27–30 bytes per code line here.
  Measure before adding.
- BASM and BASM2 use 26,228 and 22,207 bytes. BCC, BCC2 and BCC3 use 20,338, 18,858 and 19,030
  bytes against a 30,640-byte budget each. See [linked sizes](../../docs/06-bcc64.md#linked-images-on-bc128-367).
  Measure every change to `basm.b` before merging. If it does not fit, move the code to `basm2` or to a shared module.
- `blink.b` and `blink.h`: BLINK.PRG (#105, C19). Includes only the bdos libraries (no RDR, PRE or BOFW). `src/blink.py` is its spec. The memory map
  is in `blink.h`; the code must end below `#heap 0x9400`. BLINK ends at `0x916b`, only 661 bytes below that limit.
  Measure changes against the linked image. BLINK writes the root first, then each nonempty overlay
  (G27). On failure delete only files created by this run.
