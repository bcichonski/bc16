# bc64-2: the language

Part of the [bc64-2 analysis](README.md). Two questions: how B should grow, and whether a second, easier language would be
useful on the machine. The compilers that implement it are [05-bcc.md](05-bcc.md).

## Where B stands (B 1.5)

- Types `word` (16-bit unsigned) and `byte` (8-bit unsigned); every expression is 16-bit; types only set storage (C3).
- Statements: declaration, `<-` assignment, `if`/`else`, `while`, `return` anywhere, raw-byte `asm`, blocks with their own
  scope (shadowing warns, #212).
- Operators with C precedence since B 1.5 (C24); `=` is equality; `#p` reads a word; `!` `~`; `/` and `%` check for zero
  (C23); `||` and `&&` give 0/1 and do not short-circuit.
- Literals: decimal, hex, `'c'`; strings with no escapes, adjacent literals join (C30); no negative literals.
- Functions with `byte`/`word` parameters, variadic `***`, recursion; `#include`, `#define`, `#link`, `#code`, `#heap`,
  `#codelimit`.
- **Missing:** `for`, `break`/`continue` (#21, #22), arrays and indexing (#23), signed numbers and negative literals (#25),
  structs (#26), type and call checking (#27), escapes in strings, `switch`, constants, function pointers. Memory is reached
  through `peek8`/`peek16`/`poke8`/`poke16`, and globals work only in a host flat build (BCC and object mode have none).

All of it is implemented twice (host `bc`, BC64 BCC/BCC2/BCC3) with byte-identical output, so every feature has a real
cost, and BCC2 has about 10 KB of room for all of them.

## Part 1: B 1.6 and 2.0

### What the code base says

The B sources of the project (bdos, utilities, TextEd, the toolchain: about 16,500 lines of `.b` and `.h`) show which features would
have paid off:

| Pattern today | How often | Feature that removes it |
|---|---|---|
| `while` with a counter set before and incremented at the end | in almost every loop | `for` (#22) |
| a `done` or `result` flag to leave a loop early | common in the toolchain | `break` / `continue` (#21) |
| `peek8(base + i)` / `poke16(base + 2 * i, v)` | everywhere in tables and buffers | indexing `p[i]` on byte and word pointers (#23) |
| groups of offsets (`#define CTX_POS 4`, `peek16(ctx + CTX_POS)`) | every context struct in RDR, PRE, BOFW, BLINK | `struct` with named offsets and `sizeof` (#26) |
| `if (x = A) {…} else if (x = B) {…}` chains | about 32 in BLINK, 24 in BASM2 | `switch` (measured: 0.3–0.5 KB per tool, about 2 %) |
| two's-complement tricks for "below zero" | game and calc code | signed `int` (#25) |
| magic numbers through `#define` | everywhere | it works; `const` is not needed |

### Proposed order

| Version | Feature | Why in this place | Cost (both compilers) |
|---|---|---|---|
| **B 1.6** | `break`, `continue` | trivial in the IR (jumps to the loop's labels); needed by everything after | small |
| | `for (init; cond; step)` | sugar over `while`; no new IR op | small |
| | escapes in strings and chars: `\n` (the machine's newline, LF CR as bcOS prints it), `\t`, `\\`, `\"`, `\0`, `\xHH` | a newline, a tab or a quote inside a string needs a separate call or a byte table today | small, but the `.TOK` gains nothing new (the bytes are already the bytes) |
| **B 1.7** | pointer types: `byte*`, `word*` (and `T*` for structs later) | indexing and type checking need to know the element size | medium: types travel in BCC2's tables |
| | indexing `p[i]` | byte pointers read a byte, word pointers a word; sugar for `peek`/`poke` with the scale | medium |
| | type and call checking (#27): argument counts and sizes, returning a value from a `byte` function, assigning a pointer to a byte | catches the bugs the toolchain authors hit | medium; BCC2's room |
| | `switch` with `case` constants (a jump chain, no table at first) | 2 % size, readable dispatchers | medium |
| **B 2.0** | first the **type rules**: promotions, mixed signed/unsigned compares, signed `/` and `%`, signed byte returns (G16 zero-extends today), variadics and indirect-call signatures; then signed `int` and `sbyte`, negative literals, signed compare, `>>` as arithmetic shift on signed (#25) | runtime routines on both CPUs; the bc8186 keeps encodings reserved for `sar`, `sxt` and signed branches (owner, 2026-12-15), so a later CPU can make it cheap | medium-large |
| | `struct` with fields, `sizeof`, `p->field`, `.` on a struct variable (#26) | contexts and records everywhere | large |
| | globals in object mode (`G_name`, in a data section) | today a library passes contexts around because it has no globals | medium; BOF already reserves `G_name` |
| | function pointers (`word f; f <- &name; f(x);` as an indirect `cal`) | dispatch tables, callbacks in a UI or game loop | medium |
| later | `enum`, `const` data in a section (tables in ROM-like data), short-circuit `&&`/`||` (a semantic change: needs a version flag), inline functions | | |

Principles:

- **Sugar first.** `for`, `break`, `continue` and `switch` need no new IR op or a very small one, so BCC3 and the
  object format do not move. Types and structs are mostly BCC2 work.
- **Keep B small.** No floating point (a library if ever), no preprocessor macros with arguments, no heap in the
  language (the library's `malloc` is enough), no exceptions.
- **One language for host and machine.** Every feature lands in `bc` and BCC* together, with identity tests, as today.
- **Migrate the sources.** Each version runs a scan of all sources (like the precedence audit of #18) and converts the
  patterns above where it shrinks code; `scripts/code_size.py` records the effect.

## Part 2: an easier language?

B is a systems language: unsigned words, manual memory, a compile-link cycle of minutes. It is the right tool for
bdos and the toolchain, and the wrong one for a newcomer who wants to draw a box or write a game in an evening. Every
home computer of the period answered this with an interactive language in ROM or on disc. The candidates:

| Language | What it gives | Size and speed (estimates) | Fit |
|---|---|---|---|
| **BASIC** (line-numbered, interactive) | immediate mode (`PRINT 2+2`), `LIST`/`RUN`/`LOAD`/`SAVE`, `INPUT`, `FOR`/`NEXT`, `GOSUB`, `IF … THEN`, integer variables and strings; later `LOCATE`, `INKEY$`, `SOUND`, `PLOT` for the bc64-2 devices | a classic integer BASIC is 4–8 KB of 8-bit assembly; written in B a useful one is **an estimate of 15–25 KB** plus the 2.4–3.4 KB runtime and library base every B program carries, leaving 12–23 KB for programs (more with a bank). Early estimates of the toolchain's size missed widely, so a prototype decides (below). Speed: an interpreter on a 0.5 M instructions/s machine (the speed before #303) runs a few hundred to a few thousand simple statements per second | **best fit**: period-authentic, interactive, the natural home for games and teaching; TextEd's line-numbered records are already BASIC-shaped |
| **Forth** | interactive, extensible, compiles to threaded code, very small (a core in 2–4 KB), fast for an interpreter, easy to self-host | small | elegant and fast, but not "easier" for most people; a good second project or a game-scripting core |
| **Pascal subset** (compiled to p-code + an interpreter) | structured, typed, readable; the UCSD model | compiler 20–30 KB in passes like BCC; p-code interpreter 4–8 KB | the most "teachable" structured language, but a second full compiler next to BCC: a large project |
| **Logo** (turtle graphics) | very easy, visual | needs the video card's bitmap mode | a fun extension of BASIC (`DRAW`) rather than its own language |
| **"Easy B"**: B 1.6–2.0 plus a REPL | `for`, arrays, strings with escapes; an interactive front end that compiles one statement at a time | the compilers' speed rules out a fast REPL | makes B nicer, does not make it easy |

### Recommendation: a BASIC, written in B with an assembly core

- **Name:** bcBASIC (working name). Integer (16-bit signed, so it waits for signed support in B or does its own),
  strings, one-dimensional arrays, `FOR`/`NEXT`, `GOSUB`/`RETURN`, `IF … THEN … ELSE`, `INPUT`, `PRINT` with `;` and `,`,
  `RND`, `PEEK`/`POKE`/`CALL` for the curious, `LOAD`/`SAVE` as TextEd files (the line numbers are the file's records),
  `DIR`.
- **bc64-2 statements** when the devices exist: `CLS`, `LOCATE r, c`, `INKEY$` (non-blocking key), `WAIT TICK`,
  `COLOR`, later `SPRITE`/`PLOT`/`SOUND`, `OPEN "SER:"`.
- **Structure:** tokenised program lines in memory (keywords as one byte, like most period BASICs), an expression
  evaluator and a statement dispatcher in B, the hot paths (tokenizer, line search, variable lookup) in a `.basm` module.
  With BLINK overlays, rarely used statements (`SAVE`, `DIR`, file I/O) live in an overlay.
- **Where it runs:** a program on its own disc (`basic.bdd`), started from bdos; with banking, the program text lives in
  a bank page. A ROM BASIC (as most home computers had) would need bcOS's ROM page and is not worth the coupling.
- **A prototype first**, on the bc64 as it is: a line-mode integer BASIC (expressions, `FOR`, `GOTO`, `PRINT`, line
  editing, `LOAD`/`SAVE` as TextEd files). Measure the linked image, the peak memory and the guest instructions for an
  arithmetic loop, line lookup, string operations and `LOAD`/`SAVE`. The numbers decide the assembly split and whether
  overlays or a bank are needed.
- **Speed check:** within the prototype, the core loop (`FOR I=1 TO 1000: X=X+I: NEXT`) on the emulator decides whether the
  interpreter is pleasant at 0.5 M instructions/s (the speed before #303), and what the bc8186 and the emulator performance pass buy.
- **Testing:** BASIC programs as e2e scenarios (type the program, `RUN`, compare the screen); the interpreter's parts as
  B unit programs on the host.

It is also a good test of B 1.6/1.7 and of the toolchain: a large B program that people actually use. (A 2,000-line
interpreter at the toolchain's density would be over 30 KB, near the 32,640-byte file limit of catalog v1: one more reason
to measure the prototype before planning the full one.)

### Not recommended

- A second compiled language (Pascal) before BASIC: it doubles the compiler work for less user value.
- Making B "easy" by loosening it (untyped by default, implicit declarations): it would hurt the systems code.

## Risks

| Risk | Mitigation |
|---|---|
| language features fill BCC2 | measure each version; types and structs are the big ones; BCC2 has 10 KB; the C20 remedies (hand-written modules, moving work to BCC/BCC3) apply |
| byte-identity doubles every feature | sugar-first order keeps BCC3 and the IR stable; see [05-bcc.md](05-bcc.md#the-constraint-that-shapes-everything-two-compilers-one-output) |
| BASIC is too slow on the machine | spike first; hot paths in assembly; the emulator performance pass and the bc8186 help it like everything else |
| signed numbers break existing unsigned code | new types (`int`, `sbyte`), existing `word`/`byte` unchanged |
