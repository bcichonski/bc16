# The BC64 toolchain on the BC64: design

This page explains **why** the tools that build programs on the BC64 itself (the assembler BASM, the linker BLINK and
the compiler passes BCC, BCC2 and BCC3) are shaped the way they are: the disc and memory limits they live in, the
intermediate formats between them, how B and assembly are mixed, the object format and the linker algorithm. How to
*use* and *build* each tool is in the reference pages: [03-compiler.md](03-compiler.md) (the host `bc`, `.TOK`, `.IR`,
`blink.py`), [02-assembler.md](02-assembler.md) (`bc81asmc`, object files), [05-bdos.md](05-bdos.md) (the commands on the
machine) and [06-bcc64.md](06-bcc64.md) (the B sources of the tools, their sizes, memory maps and tests). The standing
rules are design decisions G15 (object format), G16 (ABI), C16, C19, C20 and C25–C29 in
[specs/memory/design-decisions.md](specs/memory/design-decisions.md).

Everything on this page is delivered in `bc64-v1.0`. It was first written as the feasibility study
`docs/analysis/07-self-hosted-compiler.md` (2026-11-09 to 2026-12-09) and moved here when that analysis was retired on
2026-12-14; the plan, the estimates that measurements replaced and the risk list are left out, and are in git history.
"Phase" and "step" numbers in the text refer to the self-hosting roadmap of that time (phase 2 = BASM, 3 = B objects and
BLINK, 3.1 = the code-size step #211–#214 and double-sided discs #216, 4 = the compiler, 5 = chaining #132); the issue
numbers next to them are the stories in [CHANGELOG.md](CHANGELOG.md).

## At a glance

| Question | Answer |
|---|---|
| How is a program built on the machine? | `bcc`, `bcc2`, `bcc3` and `blink` (one command each until chaining, #132): `.B` → `.TOK` → `.IR` → `.O` → `.PRG`, each pass a separate program that reads one file and writes one file |
| Why three compiler programs? | a file holds at most 255 sectors (32,640 B), and user memory is 40,958 B shared with the stacks. Each pass has a hard budget of 30,640 B (C20); measured: BCC 20,836 B, BCC2 20,095 B, BCC3 20,390 B |
| Why no assembly text between compiler and assembler? | generated assembly is bigger than a disc (`texted.basm` was 208 KB); BCC3 writes machine code from about 30 fixed templates |
| How are B and assembly mixed? | assembly lives in `.basm` modules that follow the frozen B ABI (G16) and export `F_name`; B keeps only a raw-byte `asm` statement; both compile to BOF v1 objects that BLINK joins |
| How does the linker find the libraries? | from `#link` lines, carried in the objects as `NEED` records; `RUNTIME.O` is always linked first |
| How fast? | budgets in emulator instructions: compiling `helloworld` ≤ 30 M, linking it ≤ 15 M (about a minute and 30 s at 0.5 M instructions/s); compiling `texted.b` is 362 M instructions (about 15 minutes) |

## Architecture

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
  unless deleted space is reused, which bdos does since #41 (a new file goes into the largest free gap, D12).
- The shell searches the active drive, then the other one (#128, D14), so `B>bcc hello` finds the tools on A.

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
program has a hard budget of 30,640 B (see the [memory budget](#sizes)).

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
| `02` | `FILE` | `len name` | the tokens that follow are from this file. Written lazily, before the next token, when its file differs from the last `FILE` written (entering or leaving an `#include`); always followed by a `LINE`. A header with only `#define`s writes none (#130, D4) |
| `03` | `LINK` | `len name` | a `#link name` line |
| `08` | `ADDR` | `kind(1) value(2)` | a `#code` (kind 0), `#heap` (1) or `#codelimit` (2) line |
| `04` | `NEWID` | `len text` | an identifier seen for the first time. It gets the next number (0, 1, 2…) and counts as a use |
| `05` | `IDW` | `n(2)` | identifier number n, for n ≥ 128 |
| `06` | `NUM` | `value(2)` | a number: decimal, hex or `'c'`. All constants are 16-bit in B, so the spelling isn't kept |
| `07` | `STR` | `len bytes` | a string literal, without the quotes (B strings have no escapes), of 0 to 255 bytes |
| `09` | `STRW` | `len(2) bytes` | a string literal of 256 bytes or more, the length big-endian (#130, D11). `texted.b` has one such string |
| `10`–`16` | keywords | – | `word` `byte` `if` `else` `while` `return` `asm` |
| `20`–`28` | punctuation | – | `(` `)` `{` `}` `,` `;` `:` `<-` `***` |
| `30`–`32` | unary operators | – | `#` `!` `~` |
| `40`–`4f` | binary operators | – | the first 16 in this order: `*` `/` `%` `+` `-` `&` `\|` `<<` `>>` `<=` `>=` `>` `<` `&&` `\|\|` `=`; `!=` is `50` (#130, D3) |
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

The host writes this stream as `bc --tok` (#130). The reference for the byte codes, the marker rule, the
file names and the include rule is [docs/03-compiler.md](03-compiler.md#token-stream-bc---tok); the decision
is [C25](specs/memory/design-decisions.md#c25-the-tok-token-stream-of-bc---tok-130).

The IR's binary operators use the same 17 numbers (`BIN` `40`–`50`, #131, [C27](specs/memory/design-decisions.md#c27-the-ir-stack-machine-ir-of-bc---ir-131)).

#### `.IR`: stack-machine IR (BCC2 → BCC3)

The program after parsing: no names of variables, no types, no syntax. What is left is a
list of operations, **each of which is exactly one code template of the host compiler**
(`bc_ast.py`). BCC2 makes every decision; BCC3 only looks up a template, fills in a number
and writes bytes. The file starts with `'I'` and a version byte, then one byte per
operation plus a fixed payload.

The host writes this stream as `bc --ir` (#131). The reference for the byte codes, the
payloads, the templates, the symbol and label rules is
[docs/03-compiler.md](03-compiler.md#stack-machine-ir-bc---ir); the decision is
[C27](specs/memory/design-decisions.md#c27-the-ir-stack-machine-ir-of-bc---ir-131). The table of this sketch was
replaced by the real one. What changed against the sketch, and why:

- **ABI v2 (#211):** the frame is addressed from `sys_stackhead` with negative offsets, so `ENTER F` / `LEAVE F` are the
  prologue and the epilogue and `ENDF` writes no `ret`: a separate `RET` does.
- **Blocks (#212):** declarations leave nothing in the IR; scopes are only offsets.
- **`dsdi` loads:** `LDCD` and `LDSD` load a constant or a string into `dsdi` (constant right operand of a commutative operator).
- **Variable access (#301):** `LDVB`, `LDVW`, `STVB` and `STVW` keep their offsets. Both compilers select a
  short `E3` frame move through ±127 and a long runtime call beyond it. For an adjacent `LDC` and short
  store they select one `E5` instead (#318). The C21 entries are not used by any compiler since #327; they remain in `runtime.basm`.
- **Compare with zero (C22, #213):** the sketch's `BINZ` (`50`–`5f`) is gone. The zero forms are separate ops: `GEZ`, `NEZ`,
  `GTZ`, and `TEST` / `CMP` / `CMPR` / `CMPK` for conditions.
- **Checked divide (C23, #136):** `DIVC` and `MODC` call `:divc` / `:modc` (divisor 0 allowed); the inline `/` and `%` are `BIN`.
- **17 `BIN` codes:** `40`–`50`, in the `.TOK` order, with `!=` as `50` (C25).
- **Conditions and jumps:** there is no `JZ` that tests the value (`mov a, cs` / `or ci` / `jrx z`). The test is `TEST` and the
  jump is `JZ` `JNZ` `JC` `JNC` (just `jrx`) or `JMP` (`xor a` / `jrx z`).
- **`FUNC`** has a flags byte (global or local) and `main`'s section gets the entry stub and the cells; `ORV` and `ANDF` are
  the `||` and `&&` chains; `DEREF` and `PEEK` are `peek16`.
- **Symbol order:** `SYM` is written for every declared function in declaration order, not at the first call, because the object
  lists the `.extern` of each prototype the same way (D3 of C27). An unused prototype therefore does cost a `SYM`.

What BCC2 has already done, so BCC3 doesn't have to:
- **Variables are offsets.** Every local and parameter is an offset from `sys_stackhead`,
  with its size in the operation (`LDVB` / `LDVW`). Under ABI version 2 it is negative
  (`offset - F`, F the function's frame size), and shifted further by k while a nested call
  is wrapped. Declarations leave nothing in the IR.
- **A call is spelled out.** `f(a, b)` is, for each argument, its expression and a store
  into the callee's parameter slot at `+n`, then `CALL`. There is no `ENTER` / `LEAVE`
  around it; they wrap only a call nested in an argument list (n is the bytes already
  stored for the enclosing call, 0 means none) and appear in the function's prologue and
  before its `ret` (n is the frame size, 0 means none).
  For a variadic function the argument count is stored first, as a constant.
- **Operators are sequenced.** `a + b` is: a, `PUSH`, b, `POPD`, `BIN +`. `a - b` is: a,
  `PUSH`, b, `SWAP`, `BIN -`. `a + 5` is: a, `LDCD 5`, `BIN +`. This is where the host's
  constant shortcuts are decided, and where B 1.5's C precedence (#18) fixes the order of the
  operations.
- **Control flow is labels and jumps.** `if` is the condition (`TEST`, or a comparison op that sets the flags), `JZ n` (or the
  jump the comparison needs), the block, `LABEL n`; with `else` a `JMP` and a second label. `while` is `LABEL a`, the condition,
  `JZ b`, the block, `JMP a`, `LABEL b`. Labels are numbered per module.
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

The example `word main() { puts("hi"); return 0; }` (with `#heap` and a prototype of `puts`), byte for byte, is in
[docs/03-compiler.md](03-compiler.md#stack-machine-ir-bc---ir). The call is not wrapped in `ENTER` / `LEAVE`: main has no frame,
and the call is not nested.

Expected size: 0.5–1 × the source text. The IR has no `LINE` markers: BCC3's few errors
name the function.

- BCC3 is almost table-driven: a template per operation or constant-store pair, plus the object writer. That's
  the reason to split BCC2 from BCC3. The parser needs the symbol tables, the template
  expander doesn't, and the expander is where the byte-identical test is decided.
- Instruction templates have fixed lengths, so BCC3 always knows its code offset without
  an assembler.

#### Rules shared by the passes

- **Byte-identical output as the main test.** With the host's templates and constant
  shortcuts, BCC–BCC3 on the emulator and `bc --obj` on the host should give the **same `.o`
  bytes** for the same source. That's a much stronger test than comparing program output.
  It needed the host compiler's quirks fixed or frozen first (`#define` by whole identifiers #19, `return` anywhere #20,
  no label `nop`s #104, C precedence #18). Each intermediate format can also be tested on
  its own: write `.TOK` and `.IR` from Python too (`bc --tok` #130, `bc --ir` #131) and compare.
- **Jumps.** A backward jump (`while`) targets a label BCC3 has already seen, so it writes
  the final `jrx` offset itself. A forward jump writes a placeholder plus a *local fixup*
  record, and the linker patches it. There's no back-patching, because a file can't be
  rewritten.
- **Strings** go into the current function's section, after its code. Their addresses
  (`mov pp, :label` = two `mov`s) get an absolute relocation.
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
  (see [BCC2](#sizes)); if that fails, the issue that writes the program
  fails and goes back to the owner. A fourth program is not an option.

### Sizes

The budget rule (C20, owner 2026-12-03): each compiler program is at most **30,640 B**, 2 KB under the 32,640-byte file
limit, and the compiler is **exactly three programs**. Measured after the code-size step #211–#214:

| Program | Linked size | Under the budget by | Data at run time |
|---|---|---|---|
| BCC | 20,836 B (#106) | 9,804 B | `#define` table 3–5 KB (`bdioh.h` alone has 132 defines), include stack, stacks 2 KB |
| BCC2 | 20,095 B (#107) | 10,545 B | function table about 2.5 KB, identifier table 1–2 KB, locals 0.5 KB, stacks 2–3 KB (recursion) |
| BCC3 | 20,390 B (#108) | 10,250 B | symbol list 1 KB, one function's strings, stacks 1 KB |

Before the code-size step the same programs were estimated at 32–51 KB each, and no three-program cut fitted; the
step's code-model changes (callee moves the frame, block locals, branch on compare flags, short variable access) cut the
generated code by about 30 %. The measurements that drove it are in [Measurements behind the design](#measurements-behind-the-design).
If a program outgrows its budget, the levers in order are: hand-written `.basm` modules for hot and table code (C14),
moving work that does not change the `.IR` contract to a neighbouring pass, and smaller tables (one string pool,
precompiled headers). A fourth program is not an option.

### Disc cost of a compile

The temporary files are on the work disc in B. Each pass deletes its input when it
succeeds, so the peak is during BCC2: the source, `.TOK` and `.IR`, plus the `.O` files of
earlier compiles. Sizes, against the source size S (estimates; #106 measures `.TOK`, #107
`.IR`):

| File | Size |
|---|---|
| `.TOK` | about 0.5 × (S plus the text of the included headers) |
| `.IR` | about 0.5–1 S |
| `.O` | about 1.4 × the code: 1.35–1.45 for B objects (measured, see [code density](#code-density)); after #188 also 1.4–1.7 of the `CODE` bytes for the objects measured in [Size](#object-file-format) (1.6–1.8 before), and 1.0–1.15 for `.org` assembly files such as `bcos` and `boot` (1.8–1.9 before, #115) |

For `texted.b` (S = 18.8 KB, 8.3 KB of code) the peak is S + `.TOK` + `.IR` ≈ 19 + 13 +
19 KB ≈ 51 KB, about 400 of the double-sided work disc's 1,856 sectors, and `TEXTED.O` is
about 12 KB (measured with `bc --obj`: 12,077 B).

Freed space must be reused, or a work disc is full after a few compiles: `.O` is written after `.TOK` and `.IR`, so
deleting them leaves a hole in front of it. bdos puts a new file into the largest free gap (#41, D12), so the next
compile's temporary files go into that hole. Gaps still fragment a disc over time; a `defrag` utility is open.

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
  ([../06-bcc64.md](06-bcc64.md)), BASM2 about 100 k per statement. About 35 code lines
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
[../03-compiler.md](03-compiler.md)). Assembly modules depend on it, so it becomes a
frozen ABI. It is recorded as design decision [G16](specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names-abi-version-2-211) (#113):

- **Frame (ABI version 2, #211).** Version 1 had the caller move `sys_stackhead` past its own
  locals around every call; since #211 the callee moves its own frame. A function with a frame of
  F bytes does `STACKHEAD += F` in its prologue and `STACKHEAD -= F` before every `ret`
  (`csci` preserved); F = 0 has neither. Its own variables are encoded at `offset - F`: the
  layout is positive from the frame base, but a callee cannot know its caller's frame size, so
  the encoded offsets are negative.
- **Arguments.** The caller stores them at `sys_stackhead` +n (past its own frame) and `cal`s,
  with no move. An argument's offset is the sum of the sizes of the arguments before it (byte 1,
  word 2): `poke8(word Paddr, byte value)` finds `Paddr` at 0 and `value` at 2. An assembly
  routine can still read them with the runtime: `mov a, 0x02` + `cal :stackvar8gt8`. A call nested
  in an argument list is wrapped in `STACKHEAD += k` / `-= k` for the k bytes already stored.
- **Variadic functions** (`printf(word PformatStr)***`): a hidden word with the number of
  arguments comes first (offset 0), then the fixed arguments, then the extra ones as
  words. For `printf`: the count at 0, `PformatStr` at 2, the extra arguments at 4, 6, …
- **Return value** in `csci`, which callers use whole (C3). A routine declared `byte` must return it with `cs` = 0,
  so a caller can treat the result as a word. The host compiler doesn't truncate today (`byte f() { return 300; }`
  returns 300): a known quirk, recorded in G16, and outside the rule.
- **Registers:** the callee restores `xsxi`, the mirror of `sys_stackhead` (#301). Other registers, including `esei`, may change. Callers keep live
  values on the CPU stack, as generated code already does. The CPU stack is balanced on
  return.
- **Calling B from assembly:** store the arguments at +n past the routine's own frame and
  `cal`, with no move. A routine that keeps its own software-stack frame moves past it first
  (`stackheadrll8`, as in generated code). A leaf routine that keeps nothing on the software
  stack doesn't touch `sys_stackhead`.
- **Entry from outside B.** Code entered by something other than a B call is an assembly
  stub that stores the arguments and calls B. Examples: bcOS calling `bdio_call` through slot
  `0x37`, and the compiler-generated program entry point.

Roadmap item 5b (#17, inline variable access) changes how generated code *reads*
variables, not where they are, so it stays compatible with this ABI.

### Symbol names

These rules are recorded in [G16](specs/memory/design-decisions.md#g16-the-b-calling-convention-is-a-frozen-abi-with-fixed-symbol-names-abi-version-2-211) too.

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
asm 0x18, hi(:bdio_call), 0x14, lo(:bdio_call);  // mov csci, :bdio_call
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
  become part of B 1.4 ([C18](specs/memory/design-decisions.md)). The issue body's "drop it (recommended)"
  was replaced by this comment. Without the flag, `asm "…"` is a compile error.

<a id="why-not-inline-asm-text"></a>
### Why not inline `asm "…"` text

That was the 2026-11-10 plan. Compared with it:
- **BCC3 needed the full encoder:** about 400 lines, 5 KB, which made it 16–18 KB instead of
  the 11–13 KB planned at the time (history: both at the old 12 B per line; see the
  [memory budget](#sizes) for today's plan).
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

- **Two reads of the `.BAI`** (#188; one pass in #115). Read 1 lays the source out: it sizes
  every statement and gives every name its class, so `.global`, `.extern` and `.def` may
  stand anywhere. Read 2 writes the object. A reference to a local label whose value is
  final gets it straight away (a relative jump inside its section; any reference in an
  `.org` file). Every other reference writes a placeholder plus a fix entry, and the
  linker patches it. The assembler needs a label name table with section and offset.
- **The syntax is easy to parse in B:** lowercase mnemonics, hex-only immediates with a
  fixed number of digits, `:label` references, `;` comments, the directives (`.org`,
  `.db`, `.def`, `.assert`) and `mov pp, :label`. See [../02-assembler.md](02-assembler.md).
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
assembly text for a whole program is far bigger than the disc (see [At a glance](#at-a-glance)). Raw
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
- **Headers, not bodies.** A program includes `.H` files (`#define`s and prototypes); the library bodies are compiled once
  to `.O` files and linked (C13, #126). Pasting the 6 KB of library bodies into every compile would not fit in memory.
- **`#define` semantics.** BCC replaces whole identifiers only (#19), in code but not
  inside string literals. That's simpler to write in B than substring replacement. With no
  `asm` text left, there's no exception to make. BASM applies the same rule to its operands,
  and so does the host preprocessor, so both compilers stay identical.

## Linking

### Object file format

The object format is "BOF v1", and it is decided: design decision
[G15](specs/memory/design-decisions.md#g15-object-files-are-bof-v1-a-record-stream-whose-layout-is-frozen)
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
| `fb` | fix `HILO` | `(offset(1) target(2))…` | high byte at `offset`, low byte at `offset + 2`: the two `mov`s of `mov csci, :x` (`18 hh 14 ll`) in one entry |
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
  so the entry carries it. `fb` does a `mov pp, :x` in 3 bytes instead of 6. `f8` and `f9` remain for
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
c0 06 18 00 14 00 11 00          CODE, offsets 0-5: mov csci, <string> (18 hh 14 ll); mov a, 0x00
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

The same bytes come out of the two-pass assembler (#188), so the example is still valid:
its only local label, `DATA0020`, is reached by an absolute reference (`mov pp, :x`) from a relocatable
section, so it keeps its fix and its `LABEL`, and the code has no relative jump to fill.

How the bytes were derived: the instructions are what the host compiler writes for this `main`
today. `bc` compiles it (built textually with `stdio.b`) to `mov csci, :DATA0020`,
`mov a, 0x00`, `cal :stackvar8st16`, `cal :FPUTS0013`, `mov cs, 0x00`, `mov ci, 0x00`, `ret`
and `DATA0020: .db 'hi', 0x00`, which `bc81asmc` assembles at `0x602e` to
`18 60 14 3f 11 00 a8 60 94 a8 60 21 18 00 14 00 b0 68 69 00`. In the object every address
becomes a placeholder: `FPUTS0013` is the symbol `F_puts`, the runtime helper keeps its name
`stackvar8st16`, and the string label `DATA0020` is local label 0. The 16-bit placeholders
hold the target (`00 00`, `00 01`), the two 1-byte placeholders of the `mov csci, :x` are `00`, and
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
with `bc81asmc --obj` in #115 (one pass) it was **1.7–1.9 ×** for assembly sources:
`bcos.basm` 3435 → 6082 bytes (1.77), `boot.basm` 128 → 242 (1.89), the compiler output of
`helloworld` 500 → 834 (1.67). Most of the overhead was labels, not fixes: every local label
was a 4-byte `LABEL` record and split the `CODE` record (2 more bytes), about 6 bytes a label
(1,380 bytes in bcOS), and every `jmr` was a 3-byte `REL7` entry.

#188 made `--obj` two-pass (A14): a relative jump to a label of its own section is filled in
place, every reference in an `.org` file is filled in place, and only a label that a remaining
fix targets gets a `LABEL`. Measured on 2026-12-05 with `scripts/measurements/objsize.py`
(code = bytes of the `CODE` records, the same before and after; before = `bc81asmc_obj.py` of
`origin/master` before #188, after = this change; BASM2 writes the same bytes as the host):

| Object | Code | `.o` before | `.o` after | Ratio before | Ratio after | `LABEL` / fixes after |
|---|---:|---:|---:|---:|---:|---:|
| `bcos.basm` (`.org`) | 3,435 | 6,082 | 3,480 | 1.77 | 1.01 | 0 / 0 |
| `boot.basm` (`.org`) | 128 | 242 | 147 | 1.89 | 1.15 | 0 / 0 |
| `helloworld` (`bc --obj`) | 82 | 384 | 384 | 4.68 | 4.68 | 1 / 16 |
| `bdos` (B, `bdos.b`) | 2,086 | 3,839 | 3,499 | 1.84 | 1.68 | 17 / 284 |
| `strings` (B library) | 1,268 | 1,978 | 1,769 | 1.56 | 1.40 | 0 / 142 |
| `bdio` (B library) | 9,959 | 15,489 | 14,150 | 1.56 | 1.42 | 1 / 1,461 |
| `texted` (B) | 6,351 | 9,972 | 9,193 | 1.57 | 1.45 | 21 / 890 |
| `runtime.basm` (relocatable) | 628 | 2,062 | 1,973 | 3.28 | 3.14 | 0 / 45 |

The two `helloworld` numbers are different compiles. The 500 B code and 834 B `.o` (1.67) of #115 is the flat compile
with the library code pasted in, before #126 split the libraries. Today's `bc --obj` object holds only `main` and its
string (82 B of code); the library code is in separate objects that blink links. So 4.68 is not a regression from 1.67.
The ratio is high because the `.o` is mostly `NEED`, `GLOBL` and `EXTRN` records and call fixes for only 82 B of code.

The `.org` files lose nearly everything: bcos is now 45 bytes over its code (headers and the
`SECTABS` record), 1.01 ×. The B objects gain about 8–11 %. `helloworld` does not change: it is 82
bytes of code, and its `.o` is made of the `NEED` and `GLOBL` records, 9 `EXTRN` symbols and 16
fixes of calls to library functions (references to `.extern` names stay `EXTRN` fixes by
design), one `LABEL` for the string, and no relative jump inside its section. The same holds
for the other B objects: their size is mostly `EXTRN` and fix records (`strings` has 142 fixes
and no `LABEL`), which two passes cannot remove. `runtime.basm` is mostly exported names (`GLOBL`,
one section per routine). So the estimate of 1.4–1.5 × is beaten by the `.org` files (1.0–1.15 ×),
and the B objects stay at 1.4–1.7 × of their `CODE` bytes (the 1.35–1.45 above divides by the
linked code, which leaves out unreferenced sections, so the two ratios differ in what they
divide by). The cost: BASM2 reads the `.BAI` twice, `bcc64/basm2` grew from 21,505 to
22,038 bytes, its name table holds 142 names of 8 characters (153 before), and pass 2 of
`runtime.basm` takes 66.3 s on the emulator of 2026-12-05 (the fast emulator since #200,
pass 1 185.9 s).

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
would remove the development-disc squeeze (the compiler disc `bcc.bdd` has 787 sectors free).

## Measurements behind the design

These numbers were measured while the tools were planned. They explain the code-model changes of #211–#214 and are the
baseline for any next-generation CPU or compiler work. The scripts are in `scripts/measurements/` (see the
[appendix](#appendix-measurements)).

### Code density

Measured on 2026-12-02 (`8b362b4`) by `scripts/measurements/density.py` (see the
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
   about 1.4 times its code. #188 (two-pass `--obj`) cut the assembly case to 1.0-1.15 for `.org`
   files and the B library objects by about 8–11 % (table in [Size](#object-file-format)).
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

Measured on 2026-12-03 by `scripts/measurements/generated.py` (see the [appendix](#appendix-measurements)).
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

[Experiment A](analysis/01-machine.md#experiment-a-results-215) measured frame-relative access on the host.
Since #301 BCC3 and host `bc` use short frame loads and stores and `mov xsxi, pp` under ABI v2.
The [templates and bdio boundary rules](03-compiler.md#bc8186-code-generation-301) keep BCC2, the IR
and BOF v1 unchanged. In #318, both compilers combine `LDC` immediately followed by `STVB` or `STVW`
at offsets −127 through +127 into a single `E5`. The same rule covers locals, arguments and the variadic
count. BASM accepts every frame form. B has no `&x`, so `E4` is assembly only (#341).

Against master `df5847e`, [total program size](06-bcc64.md#linked-images-and-room-318) fell from
308,241 to 299,161 bytes (−2.95 %), including the larger assembler tables. On bc64+ the
[`texted.b` compile](01-emulator.md#performance) fell from 84,103,765 to 82,824,659 guest instructions
(−1.52 %) and the `BDOS.SYS` link from 8,193,783 to 8,034,212 (−1.95 %).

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
- **Code density and `.o` ratios (2026-12-02, `8b362b4`):** on a fully built tree
  (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`), run
  `python3 scripts/measurements/density.py src`. The script links each of `bdos`,
  `texted`, `ls`, `cp`, `format`, `cat`, `basm`, `basm2` and `blink` with `blink.link_program`
  and, per module, sums the sizes of the sections (kept, and all). It pairs each B module with its
  source (`src/bdos/X.b` or `src/bcc64/X.b`; the staged copies are in `src/build/asm/`) and
  counts all lines, code lines (not blank, not only a `//` comment) and statements (`;` plus
  `if`, `while`, `else`, outside strings and comments). The `.o` / code ratio is the size of the
  module's `.o` file over its total section size.
- **Where the generated code goes (2026-12-03):** on the same built tree, run
  `python3 scripts/measurements/generated.py src`. In a temporary folder (nothing is written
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
- **Workloads (#299, #301, #318):** `scripts/measurements/baseline.py` (default `bc64+` since #301) runs three workloads in one
  process on temp copies of the discs: a boot to `A>`, the `texted.b` compile as three chained passes (BCC, BCC2, BCC3)
  and the `BDOS.SYS` link with BLINK. Each share is its session minus a boot-and-`exit` session on the same discs (the
  D6 difference method); the guest instructions come from the counted run loop, the seconds are the wall time of the
  session. A session that did not finish its work gives no number. The recorded table is in
  [01-emulator.md](01-emulator.md#performance).
- **Experiment A (#215)** used a separate build, retired when the runtime became bc8186 code.
  Its [original measurements](analysis/01-machine.md#experiment-a-results-215) remain available.
