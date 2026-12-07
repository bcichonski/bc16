# BCC2: B compiler on the BC64, pass 2 (parser, `.TOK` to `.IR`) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Phase 4 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`, step 52). The BC64
    compiler is exactly three programs (C20): BCC (#106, merged, `.B` → `.TOK`), BCC2 (this story, `.TOK` → `.IR`) and
    BCC3 (#108, `.IR` → `.O`). Both formats are fixed and have host oracles: `bc --tok` (#130, C25) and `bc --ir` (#131,
    C27, `docs/03-compiler.md` "Stack-machine IR: `bc --ir`"). Every prerequisite is closed: #106, #20, #120, #131,
    #211–#214, #216 (checked 2026-12-07 on master `0e7b190`).
*   **Goal**: `BCC2.PRG` on the compiler disc `bcc.bdd`. `bcc2 [d:]name` reads `NAME.TOK` and writes a `NAME.IR` that is
    byte-identical to `bc --ir` for the corpus, deletes `NAME.TOK` on success, reports the AC's checks as
    `FILE.EXT:line`, and stays within 30,640 B and 10 M instructions for helloworld.
*   **In scope**: `src/bcc64/bcc2.b` + `bcc2.h` (and, only if the size remedy needs it, a C14 module `bcc2a.basm`);
    `buildasm` and the `bcc.bddmanifest` line; e2e tests (corpus identity, op coverage probe, helloworld chain + speed,
    errors); docs, decision C28, the code-size rows.
*   **Out of scope**: BCC3 (#108); chaining (phase 5); any change to `.TOK`, `.IR`, `bc --tok` or `bc --ir`; fixing
    #247 (the BDOS delete hole, see D11); `bdio.b` (BDOS-internal, not on the compiler disc, as #106 D3).

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/` (new `bcc2.b`, `bcc2.h`), `src/buildasm`, `src/bcc.bddmanifest`, `src/tests/`
    (new e2e modules, `e2e_areas.py`), docs (`docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`,
    `docs/analysis/07-self-hosted-compiler.md`, `src/bcc64/CLAUDE.md`, `design-decisions.md`, README program/disc lists),
    `src/bc/code_size.csv` (the new `bcc64/bcc2` row).
*   **New patterns / abstractions**: a `.TOK` reader that rebuilds the identifier table from `NEWID`; a two-read
    driver (read 1: directives, declarations, frame sizes; read 2: function bodies), as BASM2 reads `.BAI` twice (#188);
    a recursive-descent parser of the B 1.5 grammar that builds a small expression tree per statement and emits `.IR`
    ops with the host's template choices.
*   **Infrastructure changes**: None (one more file on `bcc.bdd`, which has 1,311 free sectors).
*   **End-state observable behaviour**: with `bcc.bdd` in A and `HELLO.B` on the work disc in B, `bcc b:hello` then
    `bcc2 b:hello` prints `ok` twice; `HELLO.IR` equals `bc --ir hello.b` and `HELLO.TOK` is gone. `bcc2` with no
    argument prints the usage line.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bcc64` (BC64 toolchain in B) | repo owner (bcichonski) |
| `src/bc` host compiler (oracle, reference only) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  T["B: NAME.TOK<br/>(BCC or bc --tok)"] --> R1["read 1<br/>NEWID table, LINK/ADDR,<br/>function table, frame sizes,<br/>global flags"]
  R1 --> W[".IR writer"]
  T --> R2["read 2<br/>parser: statements,<br/>expression tree, scopes,<br/>checks"]
  R1 -- "function table" --> R2
  R2 --> W
  W --> I["B: NAME.IR"]
  HOST["host bc --ir"] -. "byte-identical (e2e)" .- I
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as user: bcc2 b:hello
  participant P as BCC2.PRG
  participant D as disc B
  U->>P: argument (bdosargs)
  P->>D: open HELLO.TOK, check 'T' 01
  P->>D: delete old HELLO.IR, create HELLO.IR, write 'I' 01
  P->>P: read 1: LINK/ADDR ops written, declarations and frames collected
  P->>D: SYM per declared function
  P->>D: reopen HELLO.TOK
  loop each function body (read 2)
    P->>D: FUNC, ENTER, body ops, LEAVE, RET, ENDF
  end
  P->>D: END 00, close, delete HELLO.TOK
  P-->>U: ok
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The contracts are the repo's own formats: `.TOK` (C25, `docs/03-compiler.md` "Token stream",
`src/bc/bc_tok.py`) and `.IR` (C27, `docs/03-compiler.md` "Stack-machine IR", `src/bc/bc_ir.py`). The reference
implementation of every IR decision is the host compiler: `src/bc/bc_ast.py` (`Scope`, `Context.push_scope` /
`pop_scope` / `push_block`, `EXPRESSION_*`, `emit_condition`, `emit_compare_condition`, `EXPRESSION_CALL`,
`FUNCTION_DECLARATION.frame_size` / `frame_high_water`, `STATEMENT_*`), `src/bc/bc_grammar.py` (B 1.5 precedence and
statement forms), `src/bc/bc.py` (`find_main_functions`, the `--ir` path) and `src/bc/bc_ir.py`
(`ops_from_context`, `encode`, `decode`, `--dump`).

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Op names | issue: "constant shortcuts (`LDCD`, `BINZ`)" | C27 / `bc_ir.py`: no `BINZ`; zero forms are `GEZ` `NEZ` `GTZ`, compares `CMPK` etc. | the issue predates #131 | C27's table is the contract (identity with `bc --ir`) |
| Symbol order | doc 07 "What the compiler does": SYM when first called/defined | C27 D3: one `SYM` per declared function in declaration order, after all `LINK`/`ADDR` ops | doc 07 is older | C27 (D2: read 1 collects them) |
| Wrong argument count | issue: an error for a non-variadic function | host: too many → error; **too few → accepted silently** | BCC2 is stricter | D7: BCC2 rejects both; the corpus has no call with too few arguments (probed on `0e7b190` with an instrumented host compile of all 16 corpus files) — flagged in the PR |
| Top-level variable | issue: a BCC2 check | host: a syntax error | wording only | D7: BCC2's own message |
| Error positions | issue / doc 07: `FILE.EXT:line message` | host: semantic errors have no line (`uv.b: error: Undeclared variable x`) | BCC2 knows the line from `LINE` markers | BCC2 prints `NAME.EXT:line: error: …` like BCC (C26) |
| AC 3 remedy 2 | AC: "constant shortcuts into BCC3" does not change the `.IR` contract | C27: the constant shortcuts are ops (`LDCD`, `GEZ`, `CMPK`…); moving them changes the bytes `bc --ir` writes | the remedy breaks AC 1's identity | D9: not available without the owner; "interning and keyword lookup into BCC" is already done by #106 |
| AC 5 | `docs/03-compiler.md` documents `.IR` | #131 already documented it fully | partly stale AC | T6 only adds that BCC2 writes it on the BC64 |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/bcc2.b`, `src/bcc64/bcc2.h` | BCC2.PRG: argument, files, `.TOK` reader, two reads, parser, checks, `.IR` writer, memory map | New |
| `src/bcc64/bcc.b`, `bcc.h` | model driver (argument, usage, `ok`, delete on error, memory map comment, error format) | Reference |
| `src/bcc64/basm2.b`, `basmi.b` | model of reading an input file twice and of buffered binary writes | Reference |
| `src/bc/bc_ast.py`, `bc_grammar.py`, `bc.py`, `bc_ir.py`, `bc_tok.py` | the oracle's rules (see §2.2) | Reference |
| `src/bdos/bdosargs.b`, `bdosh.b`, `bdioh.h` | argument parsing, bdio file calls (open, read, create, delete, buffered write) | Reference |
| `src/buildasm`, `src/bcc.bddmanifest` | build `build/asm/bcc2.prg`; `BCC2.PRG` on `bcc.bdd` (RX) after `BCC.PRG` | Change |
| `src/tests/e2e_bcc_corpus_lib.py`, `e2e_harness.py` (`run_session`, `disc_put`, `read_file`, `read_catalog`), `ftool_text.py` | e2e patterns of #106: discs, TextEd sources, host oracle in a temp folder, speed share | Reference (a new helper may import it) |
| `src/tests/test_e2e_bcc64_bcc_*.py` | models for the new modules (identity, hello + speed, errors) | Reference |
| `src/tests/e2e_areas.py` | areas, `HAPPY`, `SLOW` | Change: register the new modules (area `bcc64`) |
| `src/tests/test_bcc64_headers.py`, `test_e2e_bcc_disc.py`, `test_bcc64_modules.py`, `test_no_text_asm.py` | rules and pinned lists the new program meets | Reference; two pinned lists change (T1 `Tests to modify`) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | `bcc64/<program>` rows are found automatically | Change: the new `bcc64/bcc2` row |
| `docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/analysis/07-self-hosted-compiler.md`, `src/bcc64/CLAUDE.md`, `design-decisions.md`, `README.md` | AC 3 / AC 5 records, the `bcc2` command, C28 | Change |

### 2.4 Key Algorithms & Behaviour

**Command** (`bcc2 [d:]name`, like `bcc`): the argument goes through `bdosargs` `argfile`; an extension is ignored; no
argument → the usage line, nothing written. Input `NAME.TOK`, output `NAME.IR`, both on drive d (default the active
drive). Drive A is never written.

**Files:** open `NAME.TOK` (not found → error at line 0, as BCC's main-file error); check the header `54 01` (else an
error); delete an old `NAME.IR`, create `NAME.IR`, write `49 01`; read 1; reopen `NAME.TOK` for read 2; write `00`;
close both; **delete `NAME.TOK`**; print `ok`. On any error: print the diagnostic, close every handle, close and delete
the unfinished `NAME.IR`, **keep `NAME.TOK`**, stop at the first error. Writes are buffered (as BCC's `.TOK` writer),
never one bdio call per byte.

**`.TOK` reading:** `NEWID` appends to the identifier table (numbers 0, 1, 2… over the whole stream); `80+n` and
`IDW n` are uses. `FILE` / `LINE` set the current position for diagnostics; the **first `FILE` is the main file**.
`STR` and `STRW` (a host-made `.TOK` may hold strings ≥ 256 bytes) both become string constants. Keywords and symbols
are single codes (C25 table).

**Read 1** (top level only, bodies skipped by brace depth):
*   `LINK` and `ADDR` tokens → the `LINK` / `ADDR` ops, written at once, in stream order (they are all before any
    `SYM` in the host's IR).
*   A function head `type name ( params ) [***]` followed by `;` (prototype) or a body → a function-table entry the
    first time the name is seen (declaration order = symbol number): parameter types in order, variadic flag
    (`***`), has-body. A body's opening brace in the main file (or the name `main`) → global flag (host
    `find_main_functions`).
*   For each body, the **frame size** by the host's `frame_high_water` rule: start with 2 for a variadic function plus
    the parameter sizes; a declaration `word`/`byte` adds 2/1 to the live bytes; a `{` inside the body saves the live
    bytes and its `}` restores them; the frame is the highest live value reached.
*   A top-level `word x;` / `byte x;` (a type and name not followed by `(`) → the top-level variable error.
*   At the end of read 1, one `SYM` per entry in table order.

**Read 2** (each body): `FUNC sym flags`; the frame scope (`ENTER F` when F > 0); the parameters (variadic: the hidden
count word first) and locals get the host's offsets (frame end = 0, negative offsets inside the frame); the
statements; unless the last statement is `return`, `LEAVE F` and `RET`; `ENDF`. Every op and every payload is the
host's: the agent mirrors `bc_ast.py` for

*   **Scopes:** block scopes (`{ }` inside a body) take the next free frame slots and give them back at `}` (#212);
    a call opens a scope at the frame's end, moved past bytes already stored by an enclosing call's argument
    (`pending`, D3 of #211), with `ENTER`/`LEAVE` only when the move is non-zero; inside a call's argument the callee's
    parameter names are not visible (`declaredOnly`). `return` emits the value, one `LEAVE` of the frame plus every open
    call scope, `RET`.
*   **Expressions** (B 1.5, C24 precedence, unary applies to one operand): the operand shape decides the template
    before the operand is emitted (a constant or string right operand goes straight into `dsdi` as `LDCD`/`LDSD`;
    commutative vs not: `PUSH` … `POPD` vs `PUSH` … `SWAP`; `=`/`!=` with a constant left operand is swapped; `#` of a
    constant is `LDCD`+`PEEK`; zero forms `GEZ` `NEZ` `GTZ`; `/` and `%` by a non-zero constant are `BIN`, else
    `DIVC`/`MODC`; `&&`/`||` operands are emitted for their truth; a trailing `||` value gets `ORV`). So each
    expression is parsed into a small tree in an arena (reset per statement) and then emitted.
*   **Conditions** (`if`, `while`, C22): `emit_condition` / `emit_compare_condition` — `!` flips the test, a single
    comparison becomes `TEST`, `CMPK k` (with the `k+1` rewrite of `>`/`<=`) or `CMP`/`CMPR`, an `&&`/`||` chain branches
    on its flags, anything else is the value + `TEST`; the jump op to the false label (`JZ` `JNZ` `JC` `JNC`, none for
    "always true", `JMP` for "always false"). Labels are numbered 0, 1, 2… per module in allocation order (`if`: its
    label after the condition; `else`: a second label; `while`: two labels before the condition).
*   **Calls:** the callee must be in the function table; variadic: `LDC count` stored in the hidden word first; each
    argument evaluated and stored (`STVB`/`STVW`) at the callee's parameter offset; extra arguments of a variadic
    function are words; `CALL sym`.
*   **Raw `asm`:** `asm item, …;` → `ASMB` with items `00 byte` (0–255), `01`/`02`/`03` + symbol for `:name` /
    `hi(:name)` / `lo(:name)`; a label not seen before gets the next `SYMA` number and its `SYMA` op right before that
    `ASMB`. Item errors as the host's (number above 255, unknown item).
*   **Statements:** declarations, assignments `x <- e;` (`STVB`/`STVW`), expression statements, `if`/`else` (an `else`
    may be followed by a block or a single statement, e.g. `else if`), `while`, `return e;`, raw `asm`.

**Checks** (each an error `NAME.EXT:line: error: …` at the offending token's file and line, then stop): undeclared
variable; undeclared function; duplicate parameter; duplicate local in one scope; wrong argument count for a
non-variadic function (more **or fewer** arguments, D7); top-level variable; plus a syntax error for an unexpected
token, a `.TOK` that is not version 1, raw `asm` item errors, and every table/arena/stack-depth overflow (`… table
full`). **Warning** (#212 rule, owner): a block declaration that shadows a parameter or an outer local prints
`NAME.EXT:line: warning: …` and the compile goes on (the host warns in the same cases, `Scope.warn_if_shadowing`).
Exact wording is the agent's, short and lower case like BCC's.

**Memory** (G2, in `bcc2.h` as `#define`s with the header comment, like `bcc.h`): code from `0x6000` below `#heap`;
data above it: identifier table (≥ 256 identifiers / ≥ 3 KB of names, as BCC), function table (≥ 128 functions with
their parameter types), scope/locals table (≥ 64 names), expression arena (sized for the largest corpus statement with
margin), I/O buffers, the CPU stack (recursion of the parser). Capacities are measured on the corpus and recorded.

---

## 3. Key Decisions & Assumptions

*   **D1 — identity with `bc --ir` is the contract.** Every op, payload and order follows C27 and the live host code; when
    the issue text, doc 07 and C27 differ, C27 wins (§2.2 conflict log). Any IR difference found by a test is fixed in
    BCC2, never in the oracle or the test.
*   **D2 — two reads of `.TOK`.** The host writes all `LINK`/`ADDR` ops, then a `SYM` for every declared function, before
    the first `FUNC`, and a function's `ENTER F` needs its frame size before its body. Read 1 collects both (and the
    global flags); read 2 parses the bodies and writes their ops straight to the file. This keeps no function's IR in
    memory (precedent: BASM2 reads `.BAI` twice, #188, C16). The frame size comes from the declarations and braces as in
    `frame_high_water` (B has no casts, so `word`/`byte` inside a body always start a declaration).
*   **D3 — expression trees per statement.** The template of an operator depends on the shape of operands not yet emitted
    (§2.4), so each expression is parsed into nodes in a bounded arena and emitted from the tree; the arena is reset per
    statement. Statements are parsed and emitted as they are read (no statement tree).
*   **D4 — corpus** (as #106 D3): programs `helloworld ls cp rm cha cat texted` and the nine compiler-disc libraries
    `std stdio strings stdmem bdostls bdosargs bdosh bdioh random`. `helloworld` is copied as `HELLO.B`. `bdio.b` is out
    (BDOS-internal), flagged in the PR as the reading of "the B parts of the libraries".
*   **D5 — the input of the identity tests is the host's `.TOK`.** For each corpus file the test runs `bc --tok` and
    `bc --ir` on one temp copy of the same TextEd text (as #106 D4), puts the `.tok` bytes on the work disc as
    `NAME.TOK` (`disc_put`), runs `bcc2 b:name`, and compares `NAME.IR` with the host `.ir`. BCC's `.TOK` identity is
    already proven by #106, so this tests BCC2 alone and halves the session time. The helloworld case (D6) runs the real
    chain `bcc` then `bcc2` on the BC64.
*   **D6 — speed:** the BCC2 step of helloworld runs with `max_instructions` 10,000,000 (AC 4). The session is `bcc b:hello`
    then `bcc2 b:hello`; BCC2's share is that session minus the same session without the `bcc2` command (the #106 D5
    method), both numbers recorded; the test asserts the share ≤ 10 M. The case is in `HAPPY` (main flow).
*   **D7 — checks.** The AC's checks are errors with file and line; wrong argument count covers more **and** fewer
    arguments for a non-variadic function (the issue's wording; deliberately stricter than the host, which accepts too few;
    no corpus call has too few, verified) — flagged in the PR. A top-level variable is its own error (the host gives a
    syntax error). Errors print `NAME.EXT:line: error: text` (BCC/C26 format); the shadowing case is a warning (#212 A1).
*   **D8 — op coverage probe.** The corpus has no raw `asm`, no `STRW`, and may not reach every op or the long forms (an
    offset or frame of 127 and more). One e2e probe (a B source written for the test, compiled on the host with `--tok`
    and `--ir`) covers every op code of the C27 table, `SYMA`/`ASMB` with all four item kinds, a `.TOK` `STRW`, long
    variable offsets and long `ENTER`/`LEAVE`, a variadic call, byte variables, `else if`, nested blocks with slot reuse,
    a shadowing warning, and `ADDR` kinds 0–2. A host-side unit check decodes the probe's `.ir` and asserts it contains
    every op name of `bc_ir`'s table (the table is the input, not a count).
*   **D9 — size: spike, budget, remedies.** First build the reader, read 1 and the statement skeleton and measure
    (`scripts/code_size.py`), then the expressions. Hard budget `BCC2.PRG` ≤ 30,640 B (AC 3); estimate 27.6–36.6 KB. Over
    budget → remedy 1: a C14 module `bcc2a.basm` for hot/table code (token reading, table lookups). Remedy 2 is not
    available: interning and keyword lookup are already in BCC (#106), and moving constant shortcuts into BCC3 changes the
    `.IR` bytes (AC 1, C27) — that needs the owner. Remedy 3 (#17's inline model) was not chosen (#17 closed with
    recommendation "not as a compiler-wide model"). Still over 30,640 B after remedy 1 → the task returns
    `Blocked (SPEC: …)`; the issue fails back to the owner. The PR states the size, the remedy used (or "none needed") and
    the run-time data.
*   **D10 — output:** `ok` on success; the usage line names `bcc2 [d:]name` (as BCC, C26).
*   **D11 — `.TOK` delete and #247.** BCC2 deletes `NAME.TOK` (success) and an unfinished `NAME.IR` (error) with
    `bdio_fdelete`, as BCC does. #247 (open: a delete leaves a catalog hole that hides later rows **within the
    session**) means that after `bcc2` the new `NAME.IR` (listed after `NAME.TOK`) is not found again in the same session.
    Tests read results back on the host after the session (`read_file` skips zero-length rows) and keep one compile per
    session or order the old-file cases last (#106 D15). No BDOS change here; the PR flags that #247 must be fixed before
    #108 runs `bcc3` after `bcc2` in one session.
*   **D12 — decision C28** in `design-decisions.md`: BCC2 (pass 2) — command, files, two reads, checks and the warning,
    `ok`/errors, delete rules, capacities, identity with `bc --ir`, size and the remedy used. (C26 is #106's, C27 #131's.)
*   **D13 — code size:** BCC2 is a new program, so its row (`bcc64/bcc2`) is recorded with `scripts/code_size.py --record`
    (AC 3 requires the measurement). No other program changes (estimated 0 %), so no other row is recorded.
*   **D14 — area and tiers:** new e2e modules are area `bcc64`; the helloworld chain + speed case is in `HAPPY`; corpus
    identity modules are `SLOW` and split so no module runs much over 5 minutes.
*   **Assumption A1** (low stakes, no OQ): BCC2's run time per `.TOK` byte is in BCC's range, so the corpus modules fit the
    #106 split; if not, the agent re-splits the modules (no AC impact).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Program | `BCC2.PRG`, built as `build/asm/bcc2.prg`, on `bcc.bdd` (RX) after `BCC.PRG` | issue, C20 | `buildasm`, `bcc.bddmanifest` |
| Size budget | ≤ 30,640 B hard | AC 3, C20 | docs/06, PR |
| Speed budget | ≤ 10 M instructions, helloworld BCC2 step | AC 4, C20 | e2e test |
| Identifiers | ≥ 256 / ≥ 3 KB | as BCC (D7 of #106) | `bcc2.h` |
| Functions | ≥ 128 entries | corpus max 71 symbols incl. `SYMA` | `bcc2.h` |
| Reads of `.TOK` | 2 | D2 | `bcc2.b` |
| Success output | `ok` | D10 | `bcc2.b` |
| Corpus | 7 programs + 9 libraries | D4 | e2e tests |
| Decision id | C28 | next free | `design-decisions.md` |
| Code-size log | `bcc64/bcc2` row only | D13 | `src/bc/code_size.csv` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `BCC2.PRG` frame: driver, `.TOK` reader, read 1, `.IR` writer, build, disc | — | `High` |
| `T2` | `BCC2.PRG` parser: statements, expressions, conditions, calls, raw `asm`, checks; size | `T1` | `High` |
| `T3` | e2e: corpus identity, helloworld chain + speed, usage, op probe | `T2` | `Medium` |
| `T4` | e2e: errors and the shadowing warning | `T2` | `Medium` |
| `T5` | Docs, C28, size row | `T2`, `T3` | `Low` |

T3 and T4 both build and boot the emulator; run them one after the other in the one worktree.

### T1 — `BCC2.PRG` frame: driver, `.TOK` reader, read 1, `.IR` writer, build, disc

*   **Goal**: `bcc2 [d:]name` per §2.4 "Command", "Files", "`.TOK` reading" and "Read 1": for a source whose function
    bodies hold no statements (prototypes, `LINK`, `ADDR`, empty bodies), `NAME.IR` equals `bc --ir`.
*   **Depends on**: —
*   **Complexity**: `High` — byte identity, a new program, its memory map.
*   **Pointers**: new `src/bcc64/bcc2.b`, `bcc2.h`; `bcc.b`/`bcc.h` (driver model), `basm2.b` (two reads), `bdosargs.b`,
    `bdosh.b`; `bc_tok.py` (`decode`), `bc_ir.py` (`ops_from_context`, `encode`), `bc.py` (`find_main_functions`);
    `src/buildasm`, `src/bcc.bddmanifest`; `src/bcc64/CLAUDE.md` (naming `bcc2_`, header rules C12).
*   **Definition of Done**:
    *   Usage, header check, delete old `.IR`, `ok`, delete `.TOK` on success; on error delete `.IR`, keep `.TOK`.
    *   Read 1: `LINK`/`ADDR` ops, function table in declaration order, `SYM`s, frame sizes (D2), global flags, the
        top-level variable error; read 2 skeleton writes `FUNC`, `ENTER`/`LEAVE`/`RET`, `ENDF` for empty bodies.
    *   Memory map in `bcc2.h`, code below `#heap`; `test_bcc64_headers.py` rules hold.
    *   `./buildasm` builds `build/asm/bcc2.prg`; `bcc.bddmanifest` has `BCC2.PRG build/asm/bcc2.prg RX`; `./makedisc`
        passes. Size measured with `scripts/code_size.py` and stated in the task note (spike, D9).
    *   A quick emulator probe: a prototypes-and-empty-bodies source gives the host's `.ir`.
*   **Tests expected**: the unit rules for bcc64 headers/sources; a small e2e smoke (may be the probe above) in area
    `bcc64`.
*   **Tests to modify** (each only by inserting the one new name, nothing else):
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — add `"bcc2"` to the expected stems
        (sorted) — §2.3/C12: `bcc2.h` is a new bcc64 header by design.
    *   `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — add
        `"BCC2.PRG"` after `"BCC.PRG"` — §3.1: `BCC2.PRG` goes on `bcc.bdd`.

### T2 — `BCC2.PRG` parser: statements, expressions, conditions, calls, raw `asm`, checks; size

*   **Goal**: read 2 complete per §2.4 and D3, D7, D9: the corpus `.IR` equals `bc --ir`; every check and the warning work;
    `BCC2.PRG` ≤ 30,640 B.
*   **Depends on**: `T1`
*   **Complexity**: `High` — the domain core: every template choice must equal the host's.
*   **Pointers**: `src/bc/bc_ast.py` (all classes in §2.2), `bc_grammar.py`, `bc_ir.py`; `bcc2.b`/`bcc2.h` from T1;
    C21–C24, C27 in `design-decisions.md`; `scripts/code_size.py`.
*   **Definition of Done**:
    *   Statements, scopes, expression tree + emission, conditions, labels, calls (incl. variadic), raw `asm` (`SYMA`),
        `return` anywhere, as §2.4.
    *   Checks and the shadowing warning as §2.4 / D7.
    *   Emulator probes during development: helloworld and at least one program and one library give the host's `.ir`
        (the full corpus is T3).
    *   Size: measured after statements (spike) and at the end; ≤ 30,640 B, else remedy 1 (`bcc2a.basm`), else
        `Blocked (SPEC: …)` (D9). The note states the size, the remedy and the data capacities.
*   **Tests expected**: unit-level source rules stay green; e2e is T3/T4 (a smoke may be added here).
*   **Tests to modify**: `src/tests/test_bcc64_modules.py` `MODULES` — only if remedy 1 adds `bcc2a.basm`: add its
    entry (`"bcc2a": ("bcc2", (<its routines>))`) so the module rules apply to it (D9). Otherwise None.

### T3 — e2e: corpus identity, helloworld chain + speed, usage, op probe

*   **Goal**: AC 1 and AC 4 on the booted system, plus the op coverage of D8.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_bcc_corpus_lib.py` (reuse its constants and host-oracle helpers), `e2e_harness.py`,
    `test_e2e_bcc64_bcc_hello.py`, `test_e2e_bcc64_bcc_corpus_*.py`, `e2e_areas.py`, `bc_ir.py` (`decode`, op table).
*   **Definition of Done**:
    *   A helper: host `--tok` and `--ir` on one temp copy of the TextEd text; `.tok` put on B as `NAME.TOK`; `bcc2
        b:name`; `NAME.IR` read back equals the host `.ir`; the output has `ok` and no `error`; `NAME.TOK` is gone.
    *   All 16 corpus files (D4), split over `SLOW` modules of about 5 minutes or less, one subTest per file.
    *   helloworld chain (`bcc` then `bcc2` in one session): identity, BCC2 share ≤ 10 M instructions (D6), in `HAPPY`;
        usage with no argument; an old `HELLO.IR` is replaced; a missing `NAME.TOK` is an error (may live in T4).
    *   The op probe (D8) with its host-side coverage check (unit suite, src/tests).
    *   Session host seconds noted for the PR. Tests stay silent (G11).
*   **Tests expected**: the modules above.
*   **Tests to modify**: None.

### T4 — e2e: errors and the shadowing warning

*   **Goal**: AC 2.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `test_e2e_bcc64_bcc_errors.py` (model, incl. the #247 ordering), T3's helper.
*   **Definition of Done**: one case each — undeclared variable, undeclared function, duplicate parameter, duplicate local,
    too many and too few arguments, top-level variable, a syntax error, `NAME.TOK` not found — each prints
    `NAME.EXT:<texted line>: error:` of the offending line, leaves no `NAME.IR` and keeps `NAME.TOK`; at least one error
    in a header file (its `FILE` name in the message). The shadowing source compiles with the warning and `ok`. The
    `.TOK` inputs come from host `bc --tok` (it only lexes, D5). Old-file cases ordered for #247 (D11). Registered in
    `e2e_areas.py` (area `bcc64`), not `SLOW` unless it must be.
*   **Tests expected**: the module above.
*   **Tests to modify**: None.

### T5 — Docs, C28, size row

*   **Goal**: AC 3 and AC 5 written down.
*   **Depends on**: `T2`, `T3`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (`bcc2` command next to `bcc`, the `bcc.bdd` table), `docs/03-compiler.md` "Stack-machine
    IR" (BCC2 writes it on the BC64), `docs/06-bcc64.md` (BCC2 section: size vs 27.6–36.6 KB, remedy, run-time data, speed,
    two reads), `docs/analysis/07-self-hosted-compiler.md` (measured BCC2 next to BCC's "Measured" note),
    `src/bcc64/CLAUDE.md`, `design-decisions.md` (C28), `src/bc/code_size.csv` (D13), README program/disc lists.
*   **Definition of Done**: the docs above updated; C28 added; the `bcc64/bcc2` row recorded; the PR text items (size,
    remedy, data, speed, D4/D7/D11 flags) collected in the task note.
*   **Tests expected**: none new (no tests pinned to docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` green.
*   **e2e**: `python3 run_tests.py --group e2e --area bcc64 < /dev/null` and `--changed origin/master --tier quick` during
    waves; the full `python3 run_tests.py < /dev/null` once before the PR.
*   **Observable**: `bcc b:hello` + `bcc2 b:hello` print `ok`; `HELLO.IR` equals `bc --ir hello.b`; `HELLO.TOK` is gone;
    `BCC2.PRG` ≤ 30,640 B; the BCC2 step ≤ 10 M instructions; errors name file and line and leave no `.IR`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low stakes (test split only) |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggle, no infra |

**Self-review note**: The riskiest parts are the template choices of expressions and conditions (operand-shape rules,
swaps, zero forms, `k+1` compares) and the call-scope offsets (`pending`, `declaredOnly`); the corpus identity and the op
probe catch any drift, and the host code is the spec. The size is the second risk: the estimate straddles the budget, and
the only in-scope remedy is a C14 module (D9); failing that the task blocks to the owner by design. Corpus facts
(no fewer-argument calls, no raw `asm`, at most 71 symbols, largest function IR 969 B, `texted.ir` 5,423 B) were measured
with the host on master `0e7b190`. D7's stricter argument check and D4's library reading are deviations to flag in the PR.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
