# bc81asmc: assembler for the bc8186 and bc8183 CPUs

`src/bc81asmc/` is a two-pass assembler written with the
[parsy](https://pypi.org/project/parsy/) parser-combinator library. The current version is
**v1.6 (261228)**, for the bc8186 (default) and bc8183 CPUs, both described in
[01-emulator.md](01-emulator.md).

| File | Contents |
|---|---|
| `bc81asmc.py` | CLI, the two passes (emit + label fix-ups), `.btap`, `.lst` and `.map` writers |
| `bc81asmc_grammar.py` | the parsy grammar (the real syntax reference) |
| `bc81asmc_ast.py` | one dataclass per instruction/directive, each with its own `emit()`; opcodes and encodings come from `src/bc818x_isa.py` |
| `bc81asmc_pre.py` | the pre-pass: `#include`, `#define` and `#link` lines, the header reader, assembler parts (`#include X.basm`, the line map, `expand_source`) and the define table (see [`#include`, `#define` and `#link`](#include-define-and-link)) |
| `bc81asmc_diag.py` | error records (`Diagnostic`, `AssemblerError`), the `file:line:col` formatter, parsy `ParseError` conversion |
| `bc81asmc_obj.py` | object mode: `--obj` turns one parsed program into a BOF v2 module (see [Object files](#object-files---obj)); the BOF writer, reader and dump are in the shared `src/bof.py` |
| `bc81asmc_listing.py` | the `.lst` listing and `.map` symbol map text (no I/O); `read_map` parses a map for other tools |
| `tests/bc81asmc_tests.py` | unit tests (need `parsy`) |
| `grammar.txt` | early informal grammar sketch |
| `examples/` | `hello.basm`, `first.basm` |
| `bcOS/` | the bcOS source, see [04-bcos.md](04-bcos.md) |

## Usage

```bash
pip install -e .                                  # once, from the repo root: parsy + the console commands
bc81asmc [--verbose] path/to/file.basm           # from any directory
python bc81asmc/bc81asmc.py [--verbose] path/to/file.basm   # the same, from src/
bc81asmc --obj path/to/file.basm                  # write path/to/file.o (BOF v2) instead of the .btap
bc81asmc --dump path/to/file.o                    # print the records of an object file
bc81asmc --cpu bc8183 path/to/file.basm           # check for compatibility with the bc8183
```

- The output is always `path/to/file.btap`, a tape image. The `--btap` flag is accepted but
  has no effect.
- `--verbose` prints every line with its address in pass 1, plus the relative-jump
  fix-ups.
- `--lst FILE` writes a listing (every source line with its address and bytes) and `--map FILE`
  writes a symbol map (labels and `.def` constants with their values). Both are optional and
  are described in [`.lst` and `.map` output formats](#lst-and-map-output-formats). They are
  written only when assembly succeeds, after the `.btap`. The `.btap` is the same with or
  without them. The build scripts write `<name>.lst` and `<name>.map` next to each `.btap`. The ROM is the exception
  (G18): it is linked from objects, so `bcos.map` comes from `blink.py --rom --map` and `bcos.lst` is the listing of the
  joined flat text of `bcos.basm` and its modules (`src/bcos_rom.py`).
- `--obj` writes a BOF v2 object file `path/to/file.o` **instead of** the `.btap` (no `.btap` is written). See
  [Object files](#object-files---obj). `--obj` cannot be combined with `--lst` or `--map` (usage error, exit status 2).
- `--dump FILE.o` reads an object file and prints one line per record on stdout (exit `0`). It takes the `.o` as
  the one input file and cannot be combined with `--obj`, `--lst` or `--map` (usage error, exit status 2). A file
  that is not valid BOF v2 gives one error line on stderr and exit status `1`. See [the dump format](#the-dump-format).
- `--cpu NAME` (`bc8186`, the CLI and API default, or `bc8183`) is the CPU to assemble for. Each instruction form of the table
  in `src/bc818x_isa.py` is tagged with the CPU that has it, and `bc8186` is a superset of `bc8183`. A line that emits
  a form the chosen CPU does not have is an error, reported at the line's position (see [Errors](#errors)): the line emits
  no bytes, and no output is written. The bcOS ROM (`src/bcos_rom.py`) and boot sector (`src/buildos`) explicitly
  use `--cpu bc8183` so both profiles can load them. The bc8186 adds the registers `ei xi es xs`,
  the pairs `esei xsxi`, [frame forms](#the-bc8186-frame-forms) and [block forms](#the-bc8186-block-forms). On `--cpu bc8183` a line that names
  one of those registers or pairs is an error too, one diagnostic per line.
- To get a raw binary (ROM image or disk sectors), run `./ftool btap2bin file.btap file.bin`.

### `.btap` output format

The file holds a 24-byte preamble followed by the code, **one byte per bit, LSB first**
(the format the tape recorder uses):

```
00 ff 00 ff  bc 05  ADDR-hi ADDR-lo  LEN-hi LEN-lo  00  name[13, zero padded]
```

`ADDR` is the `.org` address and `name` is the source file name without its extension.

### `.lst` and `.map` output formats

Both files are UTF-8 with `\n` line endings.

**The listing (`--lst`)** has one row per source line, in source order. Blank and comment-only
lines are kept, so the listing reads like the source. A row is:

```
HHHH  HH HH HH HH  source line
```

- `HHHH` is the address in lowercase hex, without `0x`. It is shown when the line emits bytes,
  carries a label, or is an `.org`. Otherwise the column is blank: comments, blank lines and
  `.def` and `.assert` lines have no location of their own.
- The bytes are the final values, read after pass 2, so a forward reference shows its real
  address and not `fa`. The bytes column holds up to 4 bytes and is padded to a fixed width.
- A `.db` longer than 4 bytes goes on in extra rows that hold only an address and bytes. The
  longest bc8183 instruction (`mov pp, :label`, `mov pp, 0xHHHH`) is 4 bytes, so only `.db` wraps.
- Trailing spaces are removed from the source text.

An excerpt of `src/bdos/boot.lst`:

```
                   #include bdioh.h
0e00                                  .org 0x0e00
                                      .def bd_shell, 0x0f00
                                      .def os_metacall, 0x0008
0e00  11 02        bd_bootstrap:      mov a, 0x02
0e02  19 0e 15 4b                     mov dsdi, :bd_boot_loadmsg
0e06  a8 0e 51                        cal :bd_boot_oscall
0e09  18 00 14 20                     mov csci, BDIO_DISC_BDOSFIRSTSECT
0e0d  19 0f 15 00                     mov dsdi, :bd_shell
0e11  11 08        bd_loop:           mov a, FDD_PORT
...
0e3c  11 bf        bd_dend:           mov a, 0xbf
                                      .assert :bd_dend = 0x0e3c
...
0e47  65 72 72 00  bd_boot_errmsg:    .db 'err', 0x00
0e4b  6c 64 69 6e  bd_boot_loadmsg:   .db 'lding', 0x00
0e4f  67 00
...
0e7c  bd 05 01 01  bd_diskver:        .db 0xbd, 0x05, 0x01, 0x01
0e80               bd_end:            .assert :bd_end <= 0x0e80
```

**The map (`--map`)** has two header lines and then one line per symbol:

```
; bc81asmc map <source file name>
; org 0xHHHH end 0xHHHH
0xHHHH <kind> <name>
```

- `org` is the `.org` address. `end` is the first address past the image (org plus the code
  length). A label-only line at the end of the file gets this address.
- `kind` is `label` for a label and `def` for a `.def` constant. A `.def` is listed at its
  value even when that value is not an address in the image (for example `os_metacall`).
- The symbols are sorted by value, then by name. Labels and `.def`s share one namespace, so
  each name appears once. There is no by-name section.

The full `src/bdos/boot.map`:

```
; bc81asmc map boot.basm
; org 0x0e00 end 0x0e80
0x0008 def os_metacall
0x0e00 label bd_bootstrap
0x0e11 label bd_loop
0x0e13 label bd_dmaconfig
0x0e1e label bd_readsect
0x0e3c label bd_dend
0x0e47 label bd_boot_errmsg
0x0e4b label bd_boot_loadmsg
0x0e51 label bd_boot_oscall
0x0e57 label bd_boot_run
0x0e5f label bd_boot_error
0x0e7c label bd_diskver
0x0e80 label bd_end
0x0f00 def bd_shell
```

`read_map(text)` in `src/bc81asmc/bc81asmc_listing.py` is the reader for other tools. It returns
a `SymbolMap` (`source`, `org`, `end` and `symbols`, each with `name`, `value` and `kind`), and
raises `ValueError` on a malformed line or a missing header.

## Source syntax

## Source syntax

```
label:   mnemonic operands   ; comment
```

- **Mnemonics and register names must be lowercase.**
- A label is an identifier followed by `:` at the start of a line. To refer to a label,
  prefix it with a colon: `:label`. A label or `.def` may resolve to 0x0000.
- An identifier starts with a letter or `_` and continues with letters, digits or `_` (T5, A2). A leading `_` is
  allowed in labels, `.def`, `.global`, `.extern` and `:references`, so an object `.basm` can name the linker symbols
  `__end`, `__heap` and `__stack` (`.extern __end` then `mov dsdi, :__end`, see G17). Flat output is unchanged, since no build used such a name before.
- A label may also stand alone on a line, optionally followed by a `; comment`. Such a line
  emits no bytes. The label gets the address of the next emitted byte. Several label-only lines
  in a row share that address. A label-only line at the end of the file gets the end address
  (org + code length). This lets generated code skip a filler `nop` at every label (the
  compiler change is #104).

  ```
  loop:
  done:          ; both labels = address of the kil
          kil
  end:           ; end address
  ```

- Immediates are **hex only** and the digit count is fixed (a wider value is a syntax error, see [Errors](#errors)):
  - `0xHH`: 8-bit
  - `0xHHHH`: 16-bit
  - `#0xH`: 4-bit (only as the `IN` port)
- Strings use single quotes: `'text'`. There are no escapes.
- `;` starts a comment, which can sit on its own line or after an instruction.
- Every line, including the last, must end with a newline.
- Registers: `a f ci cs di ds si ss pc`. Pairs: `csci dsdi sssi` (memory addressing) and
  `csci dsdi` (16-bit ALU). The bc8186 adds the registers `ei xi es xs` and the pairs `esei xsxi`; these six names
  are reserved on both CPUs, so `#define xsxi 1` is an error with either `--cpu`.
  `jrx t, r` names a bc8186 pair by one of its registers or by the whole pair (`jrx z, esei`, `jrx z, xsxi`):
  the whole pair encodes its segment register, the same bytes as `jrx t, es` / `jrx t, xs`: `jrx z, esei` is `E2 86`,
  `jrx nz, xsxi` is `E2 c7` (`E2 (t+8)p` with `p` = 6 or 7; the high bit of `(t+8)` is the register-mode bit).
- A register operand is a whole name. A bc8186 register written together with another register (`esci`, `esa`) is a
  name, not a pair: `esci` is a constant (`#define esci 0x1234`) and `mov esa, :label` is a syntax error. The
  two-register operand (also of `mov pp, :label`) is two bc8183 registers or `esei`/`xsxi`.

### Directives

| Directive | Effect |
|---|---|
| `.org 0xHHHH` | set the load/start address. Use it once, before any code or label (comments and `.def` may come first). A second `.org`, or a `.org` after code or a label, is an error (see [Errors](#errors)) |
| `.db v, v, …` | emit bytes. Each `v` is `0xHH`, `'string'` (raw chars, add `0x00` yourself), `:label` (2 bytes, big-endian address), or `hi(:label)` / `lo(:label)` (1 byte: the high / low byte of the label's address; blanks inside the parentheses are allowed). A `.def` name works as a label, forward and backward, and an unknown label is the same positioned `undefined label` error as for `:label` |
| `.def name, 0xHHHH` | define a constant, used like a label (`:name`). Good for fixed addresses such as `bdos_bootaddr` |
| `.global name` | export `name`, a label or a `.def` constant of this module, to the linker. Only with `--obj`: without it the line emits nothing (a label on the line gets the current address, like on `.def`). See [Object files](#object-files---obj) |
| `.extern name` | import `name`, a label that another module defines. Only with `--obj`; without it the line emits nothing, so a name that is not defined in the file is the usual `undefined label` error |
| `.sect name` | start the section `name` (code and labels after it belong to it). Only with `--obj`; without it a no-op, so a source with `.sect` lines still assembles flat, in file order |
| `.assert :a OP :b` or `.assert :a OP 0xHHHH` (also `0xHH`) | check a comparison at build time. `OP` is one of `=`, `!=`, `<`, `<=`, `>`, `>=`; an operand is a `:name` (label or `.def`) or a literal. Emits no bytes; a label on the line gets the current address. A failure stops the build (see [Errors](#errors)) |

### `#include`, `#define` and `#link`

Three line kinds are handled by a pre-pass (`bc81asmc_pre.py`) before the parser runs:

```
#include NAME          ; the B header NAME (see below)
#include NAME.basm     ; an assembler part: the lines of NAME.basm are pasted here (see below)
#define NAME value     ; NAME stands for value
#link NAME             ; the module NAME this file links to (recorded for --obj)
```

A directive line is a line whose first non-blank text is `#include`, `#define` or `#link`, followed by a blank or the
end of the line. Any other `#word` at the start of a line is still a syntax error.

- A directive line emits nothing and has no address. It is listed in the `.lst` with no address, and it is not in the
  `.map`. Line numbers do not change, so every diagnostic keeps its position in the main file (in a part: in the part,
  see below).
- `#include NAME.basm` is an **assembler part** (#252,
  [A17](specs/memory/design-decisions.md#a17-include-xbasm-pastes-the-assembler-lines-of-a-part-252)): the lines of
  `NAME.basm` are pasted right after the include line and assembled exactly as if they were written there, in a flat
  build and with `--obj`. Labels, `.def`, `.assert`, `#define`, `#link` and `#code` work across the files. A part may
  include headers and other parts. A diagnostic in a part names the part and its own line
  (`bcosp1.basm:12:9: error: ...`, with the part's line printed), a message that names another line says
  `line 12 of bcosp1.basm`, and the `.lst` lists each line once, in reading order: the include line, then the part's
  lines. A missing part (`cannot read include file`) and an include cycle are errors at the include line. Only the
  `.basm` extension pastes: any other included file is a B header, and a `.basm` included from a header is read as a
  header. `bc81asmc_pre.expand_source(path)` returns the whole source with every part in place of its include line
  (it assembles to the same bytes), for tools and tests that need the program as one text.
- Any other included file is a **B header**. Its lines may be blank, `//` comments, `#define`, `#include`, `#link`, or
  one-line prototypes (`byte` or `word`, a name, a parenthesised parameter list), which are skipped. Any other line is
  an error, reported in the header's own file at its own line. A header contributes no code and no listing rows.
  The real headers are the `src/bdos/*.h` files of the shared B libraries (for example `#include bdioh.h` gives the
  bdio call numbers and error codes).
- The include path is relative to the directory of the **main** source file, at every level of nesting, and there is
  no depth limit. A file that is already open in the include chain is an `include cycle` error. Including the same
  header twice in a row is allowed.
- A `#define` takes effect from the next line in reading order, as in B. A name used before its define is
  `undefined name`. A define in a header takes effect from the line after the `#include` line.
- A defined name may stand wherever an operand takes a number. The name is replaced by its value with the width of
  the literal it stands for:
  - 4 bits: the `in` port (`in r, #NAME`);
  - 8 bits: 8-bit immediates (`mov a, NAME`), the count of `shl` and `shr` on a pair, and `.db` items;
  - 16 bits: 16-bit immediates (`add csci, NAME`), `.org`, the value of `.def`, and the literal of `.assert`.
- A value is one B number: decimal (`0` or a number without a leading zero), hex `0x` followed by one or more hex
  digits (any count, either case), or a character in single quotes (`'A'`). The size comes from the value, not from
  the digit count: `0x0f1` is 0xf1 and fits 8 bits. A value that is not a single number, or does not fit the operand,
  is an error at each use. Values are checked only where they are used, so a header may hold defines that the
  assembly never uses.
- Only whole identifiers are replaced. `BDIO` does not change `BDIO_FCAT`. Labels and `:references` are never
  replaced, even `:BDIO`, and nothing inside `'strings'` or `;` comments changes.
- Register and pair names (`a`, `ci`, `csci`, `af`, ...) cannot be defined: `'ci' is a register name and cannot be #defined`.
- Redefining a name with the same value is silent (a header included twice). With a different value it is a warning,
  and the new value applies from the next line.
- `#link NAME` is recorded in the order first seen, without duplicates. It changes no output until `--obj` (#115).

For example, a header and a `.basm` that uses it:

```
// device.h
#define LED 0x2a
#define BASE 0x1234
#link bdioh
```

```
#include device.h
.org BASE
mov a, LED
.db LED, 0xff
kil
```

The listing is:

```
                   #include device.h
1234               .org BASE
1234  11 2a        mov a, LED
1236  2a ff        .db LED, 0xff
1238  f0           kil
```

so the image is `11 2a 2a ff f0`, at 0x1234.

### Address directives

The assembler accepts the same five address lines as B in a main file or part.

```
#code ADDR             ; the code segment of the B program
#heap ADDR             ; the heap segment
#codelimit ADDR        ; the image must end below this address
#stack ADDR            ; B stack start in the module that defines F_main
#overlay ADDR          ; load address for this module in its own .ovr file
```

`ADDR` is one hex number, `0x` optional, one or more hex digits in either case (`0x4000`, `0X4000`, `4000`), with a
value up to `0xffff`. A trailing `;` comment is allowed. The rules of a directive line (blank or end of line after the
word, no address, no bytes, line numbers kept) are the same as for `#include`, `#define` and `#link` above.

- In a flat build (no `--obj`) the line does nothing: it is listed as a `;` line and emits no bytes, so the `.btap` is
  the same as without it. The flat program's `.org` still gives its start address.
- With `--obj` each line writes one `ad` record (`ADDR` in `--dump`), in source order, repeats included: `#code 0x4000`
  gives `ad` kind 0 (code), `#heap` kind 1 (heap), `#codelimit` kind 2,
  `#stack` kind 3 and `#overlay` kind 4. See
  [A15](specs/memory/design-decisions.md#a15-code-heap-and-codelimit-lines-write-ad-records-with---obj-and-do-nothing-in-a-flat-build).
  The records are placed by line with the `NEED` records (see [Record order](#record-order-and-flushing)).
- A malformed line (no value, a non-hex or extra operand, or a value above `0xffff`) is a positioned error in both
  modes, reported like a bad `#link`, for example `prog.basm:3:1: error: malformed #heap (expected: #heap 0xHHHH, an address up to 0xffff)`.
  A header may not hold one (`unexpected line in a header`).

### How the two passes work

Pass 1 emits code and writes placeholder bytes (`0xfa`) wherever a label address is needed.
Pass 2 patches the placeholders with the high byte, low byte, 7-bit relative or 15-bit
relative value. If a `jmr` target is more than ±127 bytes away, or a `jrx`/`clr` target is
more than ±32767 bytes away, the assembler reports an error at that reference. Pass 1 and
pass 2 keep going after such an error, so every problem is reported in one run (see [Errors](#errors)).
Pass 2 then evaluates every `.assert` line, after all placeholders are patched, so an assert may
name a label defined later in the file. Asserts emit nothing, so they never move an address.

Relative offsets are stored as **sign-magnitude**: bit 7 (or bit 15) is the sign and the
other bits are the magnitude. They are not two's complement.

## Errors

A user error is reported as one block per diagnostic on **stderr**, and the run exits with
status `1`:

```
two.basm:1:8: error: label ':far' too far away for relative 7bit jump (207 bytes)
jmr z, :far
       ^
two.basm:2:5: error: undefined label ':nowhere'
cal :nowhere
    ^
```

- The header is `<file>:<line>:<col>: error: <message>`. `<file>` is the path as given on the
  command line. Lines and columns are **1-based**; a tab counts as one column.
- The next line is the source line as written. The caret line puts `^` under the column
  (tabs are kept, so the caret lines up).
- Exit status `0` means success, `1` any error. Progress lines (`Reading input file`,
  `Code length`, ...) still go to stdout; only the diagnostics go to stderr.
- On error no `.btap` is written, so an old output file is never mistaken for a new one.
- No Python traceback is printed for a user error. `--verbose` prints the traceback of the
  exception that ended the run, after the diagnostics, for debugging the assembler itself.
  `bcc` and `buildos` always pass `--verbose`, so their builds show that traceback too.

| Class | Message (abridged) | Column points at | Notes |
| :--- | :--- | :--- | :--- |
| syntax | `syntax error: expected ...` or `syntax error: unexpected '...'` | the first character the parser cannot accept | only the first syntax error is reported; parsing stops and nothing is assembled |
| undefined label | `undefined label ':name'` | the `:` of the reference | every use is reported, not every name. Only a name defined neither as a label nor as a `.def` is undefined; a label or `.def` at 0x0000 is defined |
| duplicate label | `duplicate label 'name' (first defined at line n)` | the first character of the repeated name | one per repeated definition; the first definition is not reported |
| duplicate symbol | `duplicate symbol 'name' (first defined at line n)` | the first character of the repeated name | `.def` names and labels share one namespace, so a `.def` and a label with the same name clash |
| `.org` placement | `duplicate .org (first .org at line n); use .org once, at the top`, or `.org must come before any code or label` | the start of the `.org` line (column 1 when a label is on that line) | a rejected `.org` has no effect, so later diagnostics are still reported. A source with no `.org` starts at 0x0000 |
| relative range, 7-bit | `label ':name' too far away for relative 7bit jump (n bytes)` | the `:` of the target | `jmr` only (±127 bytes) |
| relative range, 15-bit | `label ':name' too far away for relative 15bit jump (n bytes)` | the `:` of the target | `jrx` and `clr` (±32767 bytes) |
| overflow | `code exceeds the 64 KB address space (past 0xffff)` | the first non-blank character of the line that crosses the limit | reported once per run |
| unencodable line | `cannot encode 'line': reason` | the first non-blank character of the line | the line contributes no bytes and assembly goes on |
| `inc af` / `dec af` | `cannot encode 'inc af': inc af is not allowed: the 16-bit result would overwrite the flags in f (use inc a, or a pair csci or dsdi)` | the first non-blank character of the line | an unencodable line, with `dec` for `dec af`. No bytes are emitted. See [A8](specs/memory/design-decisions.md#a8-every-16-bit-alu-op-on-af-is-rejected-the-assembler-says-why) |
| `out #cs, 0x41` (port register other than `a`, `ci`, `di`) | `cannot encode 'out #cs, 0x41': out #cs, 0xHH takes the port in a, ci or di; load the value into a register and use out #cs, <reg>` | the first non-blank character of the line | an unencodable line, for `out #r, 0xHH` with `r` one of `cs`, `ds`, `f`, `si`, `ss`, `pc`. No bytes are emitted. See [A11](specs/memory/design-decisions.md#a11-out-r-imm-encodes-dr-hh-the-port-register-must-be-a-ci-or-di) |
| `cal af` / `jmp t, af` / `jrx t, a` / `jrx t, f` / other non-pair `cal`, `jmp`, `jrx` | `cannot encode 'cal af': cal af is not allowed: the call address would be read from a:f, and f holds the flags (use a pair csci, dsdi or sssi)`; `cannot encode 'jmp z, aci': 'aci' is not a pair for jmp (use csci, dsdi or sssi)`; `cannot encode 'jrx z, a': jrx a is not allowed: the relative offset would be read from a:f, and f holds the flags (use a register of a pair: cs, ds or ss, or ci, di or si)`; `cannot encode 'jrx z, pc': 'pc' is not a register of a pair for jrx (use cs, ds or ss, or ci, di or si)` | the first non-blank character of the line | an unencodable line, for a register operand of `cal`, `jmp` or `jrx` that is not a pair `csci`, `dsdi`, `sssi` (for `jrx`: one of its registers). No bytes are emitted. See [A16](specs/memory/design-decisions.md#a16-cal-jmp-and-jrx-take-no-af-target) |
| `clr af` / other non-pair `clr` | `cannot encode 'clr af': clr af is not allowed: the call offset would be read from a:f, and f holds the flags (use a pair csci, dsdi or sssi)`; `cannot encode 'clr aci': 'aci' is not a pair for clr (use csci, dsdi or sssi)` | the first non-blank character of the line | an unencodable line, for a register operand of `clr` that is not one of the pairs `csci`, `dsdi`, `sssi`. No bytes are emitted. See [A9](specs/memory/design-decisions.md#a9-clr-af-is-rejected-the-call-offset-would-include-the-flags) |
| other 16-bit ALU op on `af` | `cannot encode 'add af, csci': add af is not allowed: the 16-bit result would overwrite the flags in f (use a pair csci or dsdi)` | the first non-blank character of the line | an unencodable line, for `add sub mul div mod and or xor shl shr not` (the mnemonic as written, immediate or register form). No bytes are emitted. See [A8](specs/memory/design-decisions.md#a8-every-16-bit-alu-op-on-af-is-rejected-the-assembler-says-why) |
| implied pair | `cannot encode 'line': second operand must be dsdi when the first is csci`, or `cannot encode 'line': 'sssi' is not a 16-bit pair (use csci or dsdi)` | the first non-blank character of the line | 16-bit ops only (`add`, `sub`, `mul`, `div`, `mod`, `and`, `or`, `xor`, `shl`, `shr` in register form, and `inc`, `dec`, `not`). The second operand of the register form must be the implied pair. No bytes are emitted |
| assertion failed | `assertion failed: <left> <op> <right> (0xLLLL <op> 0xRRRR)`, e.g. `assertion failed: :os_metacall = 0x0008 (0x0009 = 0x0008)` | the first non-blank character of the `.assert` line | the operands as written, then their resolved values. Every failed assert is reported. An undefined operand gives `undefined label` at its `:` instead, and that assert is not evaluated |
| pre-pass: malformed directive | `malformed #define (expected: #define NAME value)`, `malformed #include (expected: #include NAME)`, `malformed #link (expected: #link NAME)` | the `#` of the directive line | pre-pass errors are all reported, then the run stops before parsing, like a syntax error |
| pre-pass: register name | `'ci' is a register name and cannot be #defined` | the name in the `#define` line | see the register rule above |
| bc8186 name on a bc8183 | `'esei' is a bc8186 register pair, not available on the bc8183; assembling with --cpu bc8183` (`register` for `ei xi es xs`) | the first non-blank character of the line | one diagnostic per line; the line emits no bytes |
| frame form on a bc8183 | `'mov r, #[xsxi+0xHH]' is not available on the bc8183 (it needs the bc8186); assembling with --cpu bc8183` | the first non-blank character of the line | the form guard, as for every tagged form |
| block form on a bc8183 | `'cpl esei' is not available on the bc8183 (it needs the bc8186); assembling with --cpu bc8183` | the first non-blank character of the line | also for `cpr` and `fil` |
| missing, wrong or extra block operand | `syntax error: expected esei`, `expected space and esei` or `expected end of instruction after esei` | where the operand was expected or the extra text starts | all three require exactly `esei` |
| frame base | `'#dsdi' is not a frame operand: only xsxi is a base, written #[xsxi+o]` | the line | `mov csci, #dsdi` and the other pairs |
| frame constant name | `a defined name is not allowed in a frame constant 'NAME': write the constant as 0xHH or 0xHHHH` | the line | D-18 |
| frame offset range | `frame offset +0x80 is out of range (-0x7f..+0x7f)` | the line | the short form takes `0xHH` up to `0x7f`, the long `0xHHHH` up to `0x7fff` (the limits are written with 2 or 4 digits) |
| pre-pass: include cycle | `include cycle: 'device.h' includes itself` | the file name in the `#include` line | a file already open in the include chain is not read again |
| pre-pass: unreadable include | `cannot read include file 'device.h': No such file or directory` | the file name in the `#include` line | the reason is the OS error text |
| pre-pass: header line | `unexpected line in a header (only #define, #include, #link and prototypes are allowed)` | the first non-blank character of the line, in the header | the block names the header file and prints the header's line |
| undefined name | `undefined name 'NAME'` | the name in the operand | every use is reported; the line contributes no bytes and assembly goes on |
| name not a number | `'NAME' is not a number: 'value'` | the name in the operand | the value is not one B number literal |
| name too wide | `value of 'NAME' (0xNNNN) does not fit in N bits` | the name in the operand | N is 4, 8 or 16 (the width of the operand); the line contributes no bytes |
| redefinition (warning) | `'NAME' redefined: 'new' replaces 'old'` | the name in the redefining `#define` | a warning: the run does not fail and the new value applies from the next line |
| `--obj`: `.org` order | `.org must come before .sect, .global and .extern with --obj (first one at line n)` | the start of the `.org` line | |
| `--obj`: `.sect` in an `.org` file | `.sect is not allowed in an .org file with --obj (the file is one absolute section)` | the `.sect` line | |
| `--obj`: duplicate section | `duplicate section 'x' (first started at line n)` | the section name | |
| `--obj`: `.global` never defined | `'.global x' is never defined` | the name in the `.global` line | neither a label nor a `.def` has that name |
| `--obj`: `.extern` defined | `'x' is declared .extern (line n) and must not be defined in this module` | the name in the definition | a label or a `.def` |
| `--obj`: `.global` and `.extern` | `'x' is declared both .global and .extern (other declaration at line n)` | the name in the second declaration | the name keeps its first class |
| `--obj`: relative jump out of range | the flat messages (`label ':x' too far away for relative 7bit jump (n bytes)`, 15bit) | the `:` of the reference | a `jmr`, `jrx` or `clr` to a local label of the same section, which is filled in place (see [References and fix kinds](#references-and-fix-kinds)) |
| `--obj`: relative jump to a constant | `relative jump to the constant ':x' needs an .org file with --obj` | the `:` of the reference | a `jmr`, `jrx` or `clr` to a local `.def` in a relocatable module |
| `--obj`: `.assert` (warning) | `.assert not checked with --obj: ':x' is relocatable` | the `:` of the operand | a warning: exit status `0`, the `.o` is written |

Warnings are printed to stderr as `file:line:col: warning: <message>` blocks in the same three-line format. They
do not fail the run and do not suppress the output. A diagnostic in a header names the header file (its path as
resolved from the main file's directory) and prints that file's line, not the main file's.

Pass 1 and pass 2 keep going after an error and report every problem they find, sorted by
position. The syntax error is the exception: parsing is all-or-nothing, so only the first one
is shown.

Over-wide immediates are syntax errors, not range errors, because the grammar is fixed-width.
For example, `mov a, 0x100` gives `syntax error: expected comment or new line`, with the column
on the first extra digit. The same goes for `0x10000` and `#0x10`. `jmp cond, :label` is not
range-checked either: it encodes only the low byte, and `CS` supplies the page at run time.

## Instruction set

The encoding below is defined once, in `src/bc818x_isa.py`, which the assembler and the CPU both import (G14).
The module also holds a table of every form listed here; the disassembler that will decode with it is #178.

Condition codes `t` for `jmp`/`jmr`/`jrx`:

| `z` | `c` | `n` | `o` | `nz` | `nc` | `nn` | `no` |
|---|---|---|---|---|---|---|---|
| 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |

They test zero, carry, negative and overflow (or their negation). There is no "always"
condition. Unconditional jumps are written as `xor a` followed by `jmp z, …` or `jmr z, …`.

The encoding column uses nibbles: `r`/`p` is a register number, `t` a condition code,
`ii` an 8-bit immediate and `hhll` a 16-bit immediate.

### Data movement

| Syntax | Encoding | Bytes | Effect |
|---|---|---|---|
| `nop` | `00` | 1 | nothing |
| `mov r, 0xHH` | `1r ii` | 2 | r = imm8 |
| `mov r1, r2` | `2r1 r20` | 2 | r1 = r2 |
| `mov r, #pair` | `3r p0` | 2 | r = mem[pair] |
| `mov #pair, r` | `4p r0` | 2 | mem[pair] = r |
| `psh r` | `8r` | 1 | push r (2-byte tagged frame) |
| `pop r` | `9r` | 1 | pop into r |
| `mov pp, :label` | `1h 00 1l 00` | 4 | pp = the 16-bit address of `label` (`hi` byte, then `lo` byte; the `HILO` fix below) |
| `mov pp, 0xHHHH` | `1h hh 1l ll` | 4 | pp = a 16-bit constant (the same bytes as `mov hi, 0xHH` + `mov lo, 0xLL`) |

`pp` is a register pair: `csci dsdi sssi af` on bc8183. `bc81asmc --cpu bc8186` and BASM also take `esei` and `xsxi`
(the same bytes, see 06-bcc64.md). Both forms replace the old `.mv pair, :label` directive, which the
assembler no longer accepts (removed in #300; `.mv` now gives the ordinary parse error at its line).

### The bc8186 frame forms

Both `bc81asmc` (default target `bc8186`) and [BASM](06-bcc64.md#bc8186-forms-and-the-generated-table-300) accept
all 30 frame forms (#318). `xsxi` is the only base, written `#[xsxi+o]` or `#[xsxi-o]` with the offset inside
the brackets. `#` marks memory, as in the forms above. The width comes from the operands: an 8-bit register or `0xHH`
moves a byte, a pair or `0xHHHH` moves a word (big-endian). `r` is a byte register of `a ci cs di ds ei es`, `pp` a
pair of `csci dsdi esei` (also `sssi` in either direction of `E6`).

| Syntax | Encoding | Bytes | Effect |
|---|---|---|---|
| `mov r, #[xsxi+0xHH]` | `E3 r0 oo` | 3 | load a byte, short offset (`oo` sign-magnitude, -127..+127) |
| `mov r, #[xsxi+0xHHHH]` | `E3 r1 mm nn` | 4 | long offset (16-bit sign-magnitude) |
| `mov r, #[xsxi+r2]` | `E3 r2 s0` | 3 | offset in an 8-bit register, zero-extended |
| `mov r, #[xsxi+pair2]` | `E3 r3 q0` | 3 | offset in a pair, modulo 64 K |
| `mov pp, #[xsxi+o]` | `E3 p4`..`p7` + offset | 3-4 | load a word; the same four offset kinds |
| `mov #[xsxi+o], r` | `E3 r8`..`rB` + offset | 3-4 | store a byte |
| `mov #[xsxi+o], pp` | `E3 pC`..`pF` + offset | 3-4 | store a word |
| `mov pp, [xsxi+o]` | `E4 pk` + offset | 3-4 | no `#`: `pp` = `xsxi` + `o` (the address) |
| `mov #[xsxi+o], 0xHH` | `E5 0k` + offset + `ii` | 4-5 | store a byte constant |
| `mov #[xsxi+o], 0xHHHH` | `E5 1k` + offset + `hh ll` | 5-6 | store a word constant |
| `mov xsxi, pp` | `E6 0p` | 2 | `xsxi` = `pp` (`csci dsdi esei sssi`) |
| `mov pp, xsxi` | `E6 1p` | 2 | `pp` = `xsxi` |

The offset kind `k` (the low two bits of the low nibble of the second byte of `E3`) is 0 short, 1 long, 2 register, 3 pair. The
width of a constant offset follows the hex rule: `0xHH` is short, `0xHHHH` long. Use only `+` for register and pair offsets.
On the host, constant offsets and stored constants must be literal hex (D-18). A `#define`d name is an error
there. BASM accepts a superset because PRE expands names first. The expanded digits determine the width in
both positions. For example, `mov #[xsxi-0x02], 0x05` stores a byte and `mov #[xsxi-0x02], 0x0005` stores a word.

`mov csci, #dsdi` has its own error (only `xsxi` is a base). On the host the store direction `mov #dsdi, csci` is a plain syntax
error, because only the load direction looked like a natural 16-bit load. `mov a, #csci` (8-bit) is unchanged. The
bc8183 register and pair stop of the CPU is in [01-emulator.md](01-emulator.md#feature-sets-and-the-guard).

### The bc8186 block forms

Both assemblers take exactly one operand, the count pair `esei` (#302). Flat and object output use
the same two bytes with no fixup. Put the source start in `csci` for either copy and the target start
in `dsdi` for all three forms.

| Syntax | Encoding | Bytes | One execution with `esei` nonzero |
|---|---|---|---|
| `cpl esei` | `E8 60` | 2 | Copy the byte at `csci` to `dsdi`, increment both pointers and decrement `esei`. |
| `cpr esei` | `E9 60` | 2 | Decrement `esei`, then copy `#(csci + esei)` to `#(dsdi + esei)`. Both pointers stay fixed. |
| `fil esei` | `EA 60` | 2 | Store `a` at `dsdi`, increment `dsdi` and decrement `esei`. |

`cpl` copies first byte first and `cpr` last byte first. For overlap, choose the direction that reads each
source byte before overwriting it (see [the library rule](05-bdos.md#library-modules)). Addresses wrap at
64 K. Flags and `a` are unchanged. PC stays on the instruction until the count reaches zero, then advances
by two. A zero count on entry only advances PC. See [execution and stops](01-emulator.md#block-copy-and-fill-302).

`E7` and the `5F D_` group are reserved for signed operations. The `5F C_` group remains free.
None of these encodings has an instruction on either CPU.

### 8-bit ALU (always on `A`)

| Syntax | Encoding | Bytes | Effect |
|---|---|---|---|
| `add 0xHH` / `sub` / `and` / `or` / `xor` / `shl` / `shr` | `5o ii` (o = 0…6) | 2 | A = A op imm |
| `add r` / `sub r` / … / `shr r` | `58 ro` | 2 | A = A op r |
| `not a` | `57` | 1 | A = ~A |
| `inc a` | `5D` | 1 | A = A + 1 |
| `dec a` | `5E` | 1 | A = A − 1 |

Operation numbers `o`: add 0, sub 1, and 2, or 3, xor 4, shl 5, shr 6. `xor a` is the usual
way to clear `A` and set `Z`.

The register form `58 ro` is the encoding of every 8-bit op, including `shl r` and `shr r`, which are `58 r5` and `58 r6`. There is no `5(o|8)` short form for `shl`, `shr` or `not`: that nibble is `inc`, `dec` or EXT. See [E15](specs/memory/design-decisions.md#e15-register-count-shifts-use-the-long-register-form-58-ro).

### 16-bit ALU (bc8183 extension, on `csci` or `dsdi`)

| Syntax | Encoding | Bytes |
|---|---|---|
| `add pair, 0xHHHH` (`sub mul div mod and or xor`) | `5F kk p0 hh ll` | 5 |
| `shl pair, 0xHH` / `shr pair, 0xHH` | `5F kk p0 00 ii` | 5 |
| `add pair, pair2` (same set plus `shl`/`shr`) | `5F k8 pq` | 3 |
| `inc pair` / `dec pair` / `not pair` | `5F kk p0` | 3 |

`kk` is a group nibble followed by an operation nibble:
- **arithmetic group `A`**: add 0, sub 1, mul 2, div 3 (integer), mod 4, inc D, dec E
- **binary group `B`**: and 2, or 3, xor 4, shl 5, shr 6, not 7

The register form sets bit 3 of the operation nibble.

Results are truncated to 16 bits and set `Z/N/C/O` from the 16-bit value. A zero divisor in `div` or
`mod` leaves the destination unchanged and sets `O` = 1 (`Z/N/C` unchanged), and the CPU goes on; see
[01-emulator.md](01-emulator.md).

With destination `af`, the 16-bit input is `A:F` (`F` is the low byte). The result's high byte goes to `A`
and the low byte is dropped: `F` gets the `Z/N/C/O` flags of the op. `af` is accepted, but it is not
meant for 16-bit arithmetic; use `csci` or `dsdi` ([E14](specs/memory/design-decisions.md)).

The register form has an implied second pair. The CPU reads only the first pair and derives the
second one from it, so the second operand must be written as the implied pair:

| First operand | Second operand (the only one accepted) |
|---|---|
| `csci` | `dsdi` |
| `dsdi` | `csci` |

So `add csci, dsdi` and `sub dsdi, csci` are the valid forms. Any other second
operand (`add csci, csci`, `add csci, af`) is an assembler error and no bytes are emitted; see
the `implied pair` row in [Errors](#errors). An unknown pair name in any 16-bit form
(`add csci, sssi`, `inc sssi`) is an error too.

`af` is not a valid operand of any 16-bit ALU instruction. Every 16-bit ALU op with destination
`af` is an assembler error and no bytes are emitted: `add`, `sub`, `mul`, `div`, `mod`, `and`, `or`,
`xor`, `shl`, `shr`, `not`, `inc` and `dec`, in immediate and register forms. The 16-bit result would
overwrite the flags in `F`. Write `inc a` / `dec a` for the 8-bit form, or a pair `csci` or `dsdi`. The
decision is [A8](specs/memory/design-decisions.md#a8-every-16-bit-alu-op-on-af-is-rejected-the-assembler-says-why).
The CPU still executes a hand-encoded 16-bit op on `af` (for example `5F AD 10`, pair nibble 1); only
the assembler refuses to produce it.

### Jumps and calls

| Syntax | Encoding | Bytes | Effect |
|---|---|---|---|
| `jmp t, pair` | `6t 0p` | 2 | if t: PC = pair; the pair is csci, dsdi or sssi, or on the bc8186 esei or xsxi (see Errors) |
| `jmp t, :label` | `6(t+8) ll` | 2 | if t: PC = `CS:ll`. Only the low byte is encoded, so `CS` must already hold the target's high byte |
| `jmr t, :label` | `7t dd` | 2 | if t: relative jump, 7-bit sign-magnitude |
| `jmr t, r` | `7(t+8) r0` | 2 | if t: relative jump by the value in r |
| `jrx t, :label` | `E1 t0 hh ll` | 4 | if t: relative jump, 15-bit sign-magnitude (bc8183) |
| `jrx t, pair` | `E2 (t+8)p` | 2 | if t: relative jump by the pair value; the register is one of cs, ci, ds, di, ss, si, or on the bc8186 es, ei, xs, xi or the whole pair esei / xsxi (see Errors) |
| `cal :label` | `A8 hh ll` | 3 | call an absolute address |
| `cal pair` | `A0 p0` | 2 | call the address in the pair: csci, dsdi or sssi, or on the bc8186 esei or xsxi (see Errors) |
| `clr :label` | `A9 hh ll` | 3 | relative call, 15-bit sign-magnitude (bc8183) |
| `clr pair` | `A1 pq` | 2 | relative call by the pair value: the pair is csci, dsdi or sssi; `clr esei` and `clr xsxi` are errors (see Errors) |
| `ret` | `B0` | 1 | return (see the stack frames section in [01-emulator.md](01-emulator.md)) |
| `kil` | `F0` | 1 | halt the CPU (the emulator then dumps memory) |

The usual long-jump idiom is `mov csci, :target` then `xor a` then `jmp z, csci`.

### I/O

| Syntax | Encoding | Bytes | Effect |
|---|---|---|---|
| `in r, #0xH` | `C0 rH` | 2 | r = port H |
| `in r, #r2` | `C8 r r2` | 2 | r = port[r2] |
| `out #r, r2` | `D8 r r2` | 2 | port[r] = r2 |
| `out #r, 0xHH` | `Dr HH` | 2 | port[r] = HH. `r` must be `a`, `ci` or `di` (the 3-bit field can name only those; see [Errors](#errors)). No flags change. See [A11](specs/memory/design-decisions.md#a11-out-r-imm-encodes-dr-hh-the-port-register-must-be-a-ci-or-di) |

## Example

```asm
                .org 0x0000
start:          mov dsdi, :msg
                mov ci, 0x01        ; printer port
loop:           mov a, #dsdi
                jmr z, :done
                out #ci, a
                inc dsdi
                xor a
                jmr z, :loop
done:           kil
msg:            .db 'Hello!', 0x0a, 0x0d, 0x00
```

## Object files (`--obj`)

`bc81asmc --obj file.basm` writes a relocatable object file `file.o` (beside the source) **instead of** the `.btap`.
The format is BOF v2, a stream of `tag, length, content` records, frozen in design decision
[G15](specs/memory/design-decisions.md#g15-object-files-are-bof-v2-a-record-stream-whose-layout-is-frozen). The worked
byte-exact example `HELLO.O` is in [the design page](07-toolchain-design.md#object-file-format); the
assembler produces exactly those 99 bytes from the matching source. The decisions behind this mode are in
[A14](specs/memory/design-decisions.md#a14---obj-writes-bof-v2-object-files-names-are-classified-after-a-layout-pass-declarations-in-any-order). The records are written by `src/bof.py`, the module that `blink.py` (#117)
and `bc --obj` (#121) share. Any error means no `.o` is written (exit status `1`). Without `--obj` nothing changes: every
source assembles to the same `.btap` as before. To link the objects into a `.prg`, see [the linker section](03-compiler.md#linker-blinkpy).

### Names and sections

- The **module name** in the header is the source file stem in upper case (`hello.basm` gives `HELLO`). A `NEED`
  record (`de`) is written for each `#link` occurrence, with the name in upper case (`#link stdio` gives `STDIO`),
  repeats included, at the line where the `#link` stands. A `#link` inside a header belongs to the `#include` line.
  Symbol and section names keep their case.
- An **`.org` file is one `SECTABS` section** at the `.org` address, named after the module. `.sect` in an `.org`
  file is an error.
- Any other file is made of **`SECTSTAT` sections**. Each `.sect name` starts one. Code, data and labels before the
  first `.sect` go into an implicit section named after the module (a file that starts with `.sect` has none). A
  section name may be used once per module. A section may be empty. Every section starts at offset 0, and a label on
  a `.sect` line belongs to the new section.
- `.org` keeps its flat rules (once, before any code or label). With `--obj` it also has to come before any `.sect`,
  `.global` and `.extern`.

### Symbol classes

Every name is in exactly one class, decided after the whole source is read, so the declarations can stand anywhere.

| Class | How it is made | Record |
|---|---|---|
| global label | `.global x`, and `x:` defined in this module | `GLOBL` (`91`) at the definition, with the offset in its section |
| external | `.extern x`; it must not be defined here | `EXTRN` (`ee`) at the first use |
| exported constant | `.global x` and `.def x, value` | `ABS` (`ab`) at the `.def` line |
| local constant | `.def` without `.global` | none; every use is resolved in place by its value, like in a flat build |
| local label | any other label | `LABEL` (`1a`) at the definition, with its number, only when a fix refers to it |

- Symbol numbers (for `EXTRN`) count from 0 in order of first use. A call to a global of the same module also goes
  through an `EXTRN`.
- Only a local label that a fix refers to gets a `LABEL` record. They are numbered per module (0, 1, 2, ...) in order of
  **definition** among those labels. A fix entry names a local label as `0x8000 | n`, a symbol as `k`.
- **Declarations in any order** (#188). `.global x`, `.extern x` and `.def x` may stand before or after the first use or
  definition of `x`. Declaring a name twice the same way is harmless; `.global` and `.extern` on one name is an
  error. *Why:* the assembler classifies the names after it has read the whole source, in a layout pass (BASM, the
  self-hosted assembler, reads the `.BAI` file twice for the same reason), so a forward reference no longer has to commit
  to a class. Before #188 the declarations had to come first.

### References and fix kinds

With `--obj` a reference to a `.global` or `.extern` name always becomes a fix entry. A reference to a **local label**
is filled in place when its value is final, and becomes a fix entry otherwise (#188):

| Reference | Same section as the label | Another section | `.org` file |
|---|---|---|---|
| relative (`jmr`, `jrx`, `clr`) | filled in place | fix and `LABEL` | filled in place |
| absolute (`cal`, `.db :x`, `hi()`, `lo()`, `jmp t, :x`, `mov pp, :x`) | fix and `LABEL` (the section moves) | fix and `LABEL` | filled in place |

A relocatable section moves as a whole, so a relative offset inside it is final. The value of a local `.def` is also
filled in place. The filled bytes are the ones a flat build (or the linker) would produce.

| Source form | Placeholder bytes | Fix | Entry offset |
|---|---|---|---|
| `cal :x`, `.db :x` | 2 bytes: the target, big-endian | `f1` `ABS16` | the high byte |
| `jrx t, :x`, `clr :x` | 2 bytes: the target, big-endian | `f2` `REL15` | the first placeholder byte |
| `.db hi(:x)` | `00` | `f8` `HI8` | the byte |
| `.db lo(:x)`, `jmp t, :x` | `00` | `f9` `LO8` | the byte |
| `jmr t, :x` | `00` | `fa` `REL7` | the byte |
| `mov pp, :x` | `00` and `00` (the `hi` byte at +1, the `lo` byte at +3 of the 4 bytes) | `fb` `HILO` | the `hi` byte (the `lo` byte is at offset + 2) |

The 16-bit placeholders hold the target as the entry names it (`k` or `0x8000 | n`). The entry offset is relative to
the start of the `CODE` record. A relative jump to a **local `.def`** is not allowed in a relocatable module
(the constant has no address to be relative to); it works in an `.org` file, where it is resolved in place.

**Arithmetic for the linker.** Let `p` be the address of the placeholder (its first byte) and `t` the target address,
both after linking. `REL7` and `REL15` use the arithmetic of a flat build (sign-magnitude, [G5](specs/memory/design-decisions.md)):

- `REL7`: `d = t - p + 1`. It must be in `-127..127`. A negative `d` is stored as `(-d) | 0x80`. One byte.
- `REL15`: `d = t - p - 1`. It must be in `-32767..32767`. A negative `d` is stored as `(-d) | 0x8000`. Two bytes,
  high byte first, at `p` and `p + 1`.
- `ABS16` stores `t` big-endian; `HI8` the high byte of `t`; `LO8` the low byte; `HILO` the high byte at `p` and the
  low byte at `p + 2`.

A relative jump that is filled in place is range checked by the assembler, with the message of a flat build, at the
reference. A fix to another section is checked by the linker.

### Record order and flushing

The records follow the source lines in order. For each line:

1. a `NEED` for each `#link` that belongs to the line, and an `ADDR` for each `#code`, `#heap`, `#codelimit`, `#stack` or `#overlay` line
   (in source order, the two kinds interleaved by line);
2. the section: `SECTSTAT` for a `.sect`, or for the implicit first section; `SECTABS` for an `.org` file (address and
   module name), written at the first line that needs a section;
3. `GLOBL` for a global label defined on the line, or `LABEL` for a local label that a fix refers to;
4. `ABS` for a `.global` `.def`;
5. `EXTRN` for each global or external name first used on the line, in reference order;
6. the line's bytes, into the open `CODE` record, with their fix entries.

A local label without a `LABEL` record does not split the `CODE` record. The open `CODE` record is written when it holds 255 bytes, before a line whose bytes would not fit whole, and before
every other record (`NEED`, `ADDR`, `ABS`, `LABEL`, `GLOBL`, `EXTRN`, `SECTSTAT`, `SECTABS`, `END`). A line longer
than 255 bytes (only a long `.db`) starts a new record and is split at 255-byte boundaries, moving a split back so that
a 2-byte `.db :x` item is never cut. The fix records of a `CODE` record follow it directly, in the order `f1 f2 f8 f9 fa
fb`, offsets ascending, empty lists not written. A list that does not fit one record continues in another record of the
same tag (85 three-byte entries or 255 one-byte entries at most). The output is deterministic: the same source gives
the same bytes.

`ad` (`ADDR`) records, for `#code`, `#heap`, `#codelimit`, `#stack` and `#overlay` lines (see above), come from the lines themselves: each
one is written with the `NEED` records, in source order, so an `ADDR` record follows the `NEED` of the `#link` lines
before it. They are not tied to a section.

### `.assert` and `.org` files

- In an `.org` file every address is known, so absolute references to local labels are filled in place (no fix, no
  `LABEL`) and `.assert` is evaluated as in a flat build (`bdos/boot.basm` assembles
  with `--obj` into one `SECTABS` section at `0x0e00`, its asserts checked).
- In a relocatable module an `.assert` that names a label cannot be evaluated (the address exists only after
  linking). It is skipped with a warning, `.assert not checked with --obj: ':x' is relocatable`; the `.o` is still
  written and the exit status is `0`. An `.assert` of `.def`s and literals is evaluated.
- The same holds in an `.org` file for an `.assert` that names an `.extern` label. The bcOS ROM uses this (G18): `bcos.basm`
  is an `.org` file whose contract asserts on its own labels are checked by `--obj`, while `.assert :user_mem <= 0x0d80`
  (a label of a module) is checked at link by `blink.py --rom --assert-file bcos.basm` ([the linker section](03-compiler.md#linker-blinkpy)).

### The dump format

`bc81asmc --dump file.o` prints one line per record: the file offset (hex), the tag, the record name and the content.
The reader stops at `END` and ignores any bytes after it (zero padding from a bdos sector is accepted), so `--dump` prints the same text for a padded file.
Names are text, `GLOBL`, `LABEL` and `CODE` show their offset in the section (`@n`), `CODE` bytes are in hex, fix
entries show the offset and the target as `symbol k 'name'` or `label n`. Example (the `HELLO.O` source of doc 07):

```
0000  b0 HEADER   version 02 module 'HELLO'
0008  de NEED     'STDIO'
000f  55 SECTSTAT 'F_main'
0017  91 GLOBL    'F_main' @0000
001f  c0 CODE     @0000 6 bytes: 18 00 14 00 11 00
0027  fb HILO     offset 01 -> label 0
002c  ee EXTRN    symbol 0 'stackvar8st16'
003b  c0 CODE     @0006 3 bytes: a8 00 00
0040  f1 ABS16    offset 01 -> symbol 0 'stackvar8st16'
0043  ee EXTRN    symbol 1 'F_puts'
004b  c0 CODE     @0009 8 bytes: a8 00 01 18 00 14 00 b0
0055  f1 ABS16    offset 01 -> symbol 1 'F_puts'
0058  1a LABEL    label 0 @0011
005c  c0 CODE     @0011 3 bytes: 68 69 00
0061  ed END
```

A file that is not BOF v2 (wrong first tag, version other than `02`, a truncated record, an unknown tag, `END` not last)
gives one line on stderr, `FILE: error: at byte offset N: <message>`, and exit status `1`. A file that cannot be read
gives `FILE: error: cannot read the file: <reason>`, also exit status `1`.

## The assembler on the BC64 (BASM)

`basm` and `basm2` on the assembler disc (`basm.bdd`) assemble a `.BAS` source on the BC64 itself and write the same `.o` as
`bc81asmc --obj` for a source that this assembler accepts. Commands, errors and limits are in [05-bdos.md](05-bdos.md), the
design and the sizes in [06-bcc64.md](06-bcc64.md). BASM2 reads the `.BAI` twice (a layout read, then the write read), so
it follows the same two-pass rules as this page. The differences from this page: blank lines are accepted, and only the
first error is reported.

## Known quirks

- `CLC_A_IMM` has a leftover branch for 16-bit opcodes that the grammar never reaches.
