# Compiler: `--ir` writes the `.IR` stack-machine IR (test oracle for BCC2) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Phase 4 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`, step 51). BCC2 (#107) parses
    `.TOK` and writes `.IR`; BCC3 (#108) expands `.IR` into the `.o`. The `.IR` format is sketched in
    `docs/analysis/07-self-hosted-compiler.md`, "`.IR`: stack-machine IR (BCC → BCC3)", but that sketch predates ABI v2 (#211,
    G16 v2: callee moves `sys_stackhead` by its frame), block scopes (#212), constant/string operands loaded straight into `dsdi`
    (#212), the C21 short variable entries (#214), the C22 flag-based conditions (#213) and the checked `/` `%` (#136, C23). Its
    op table no longer matches the host's code templates (e.g. `JZ` = `mov a,cs`+`or ci`+`jrx z` is now three different condition
    shapes). The host compiler cannot write any IR today, so nothing can check BCC2 or feed BCC3 exact inputs.
*   **Goal**: `python3 bc/bc.py --ir file.b` writes `file.ir`. Each IR operation is exactly one code template of the host compiler,
    and the host's own `.basm` is produced from those same operations, so the IR is right by construction. Expanding the `.ir`
    through the templates gives the same `.o` bytes as `bc --obj` for the #130 corpus.
*   **In scope**: restructuring `bc_ast.py` code generation onto IR operations (output byte-identical), the `.IR` v1 format
    (writer, reader, expander, dump), the `--ir` option, unit tests, the corpus `.o`-identity test, the format in
    `docs/03-compiler.md`, the design doc's errata, decision C27, `*.ir` ignored by git.
*   **Out of scope**: BCC2/BCC3 themselves (#107/#108), any change to the generated code (every `.basm`, `.o`, `.prg`, `.btap`
    stays byte-identical), the `#optimize` directive (#172), `.ir` files on any disc, the roadmap status table (the `/cleanup`
    status PRs own it).

### 1.1 Technical Summary

*   **Touched projects**: host compiler `src/bc/` (`bc_ast.py`, `bc.py`, a new `bc_ir.py`), its tests `src/bc/tests/`, docs
    (`docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/analysis/07-self-hosted-compiler.md`, `docs/specs/memory/design-decisions.md`),
    `.gitignore`.
*   **New patterns / abstractions**: an op layer between the AST and the assembly text: `Context` records `(op, payload)` and
    appends the op's template text; the template table is shared by the host codegen and the `.ir` expander.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: `bc --ir src/bdos/ls.b` writes `src/bdos/ls.ir` (starts `49 01`, ends `00`), prints
    `bc: bdos/ls.b -> bdos/ls.ir`, exit 0; `python3 bc/bc_ir.py --dump bdos/ls.ir` lists it; every program's `.basm`/`.o` is unchanged.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bc` host compiler | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  AST["AST nodes (bc_ast.py)"] -->|"context.op(OP, payload)"| CTX["Context: ir list + basm text"]
  IRT["bc_ir.py: op table + templates"] --> CTX
  CTX --> BASM[".basm / .obj.basm (unchanged)"]
  CTX --> W[".IR writer (--ir)"] --> IRF["NAME.ir"]
  IRF --> R["reader / --dump"]
  IRF --> X["expander (templates) → object .basm"] --> A["bc81asmc --obj"] --> O["NAME.o == bc --obj's"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B as bc.py --ir ls.b
  participant C as compile (object mode)
  participant I as bc_ir
  B->>C: preprocess + parse as --obj
  C->>I: every code template via context.op → template text + recorded op
  C-->>B: recorded ops, function table, links, addr directives
  B->>I: encode → 'I' 01 … 00
  B->>B: write ls.ir (no .basm, no .o)
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The format contract is the repo's own design doc (`docs/analysis/07-self-hosted-compiler.md`, the `.IR`
section and its `HELLO` example), corrected by this story and moved into `docs/03-compiler.md` as the reference.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Op set | doc 07 table (`JZ`, `BIN`/`BINZ` 16 codes, `LDV*` long/short) | current `bc_ast.py` templates (#211–#214, #136) | doc 07 ops no longer one-to-one with templates | D2: re-derived op set (§3.1); doc 07's table replaced by a pointer + errata |
| When a function `SYM` is written | doc 07: at first call or definition, unused prototypes cost nothing | `object_basm()` writes `.extern` for **every** prototype without a body, in declaration order | the `.o` must be identical (AC1) | D3: one `SYM` per declared function, in declaration order |
| Operator codes | doc 07: `BIN` 40–4f + `BINZ` 50–5f | C25 D3: 17 binary operators, `!=` = `50` | 17 do not fit 16 codes | D2: `BIN` 40–50 in `.TOK` order; the zero forms are 3 separate ops |
| Restructure | issue: `.basm` produced from the same operations | existing tests call `emit_condition`, `emit_condition_jump`, `context.basm` directly | refactor must not break them | D1: keep those names/signatures and the `.basm` text; Tests to modify: None |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` | every `context.emit` that writes code (loads, var access `short_var_access`/long forms, `emit_stackhead_up/down`, operators in `EXPRESSION_BINARY.emit`/`logic`/`emit_and`/`emit_or_value`, unary ops, `emit_compare_condition`, `emit_condition`, `emit_condition_jump`, if/while labels and jumps, `STATEMENT_RETURN`, `EXPRESSION_CALL`, raw asm, function label/`ret`), `Context` | Change: route through ops |
| `src/bc/bc_ir.py` (new) | op table (code, name, payload), templates, encode/decode, writer from a compile, expander to object `.basm`, `--dump` CLI | New |
| `src/bc/bc.py` | CLI: `--ir`, object-mode compile without writing `.basm`/`.o` | Change |
| `src/bc/tests/` | new `bc_ir_tests.py` (format, templates, CLI) and `bc_ir_corpus_tests.py` (AC1) | New |
| `src/bc/tests/bc_tok_corpus_tests.py` | model for the corpus test (PROGRAMS/LIBRARIES lists, temp copy of `src/bdos`) | Reference |
| `src/bc/bc_tok.py`, `docs/03-compiler.md` "Token stream" | model for the format module, CLI rules and doc section | Reference |
| `docs/03-compiler.md`, `docs/specs/memory/design-decisions.md` (C27), `docs/analysis/07-self-hosted-compiler.md`, `src/bc/CLAUDE.md`, `.gitignore` | docs + ignore `*.ir` | Change |

### 2.4 Key Algorithms & Behaviour

*   **The op layer (D1).** `Context` gets one entry point that takes an op name and its payload, appends the op to the
    compile's op list and appends the op's template text to `basm` — the exact text the code writes today, so every `.basm` is
    byte-identical. Code-producing text goes only through it. Comment lines (`;FUNCTION x`, `;depth n: …`, `;//…`,
    `;END OF FUNCTION`, the long-form store's `;name offset …`) are not ops and stay plain emits; they assemble to nothing.
    Host-only text outside the IR also stays as it is: the flat entry stub, the link step, the runtime paste, the object-mode
    declarations and the `main` entry stub + cells (`object_entry`), which the expander rebuilds itself.
*   **Choosing a template is the compiler's decision, not the expander's** — except where the payload alone decides it, as
    doc 07 intended for BCC3: variable access (C21 entry when the offset is in `SHORT_VAR_ENTRIES`, 5-byte short form when
    |offset| < 127, long `stackvarget*/set*` form otherwise) and `ENTER`/`LEAVE` (short < 127, long otherwise) are one op each,
    the template picks the form from the offset. Everything else the AST decides (constant into `dsdi`, checked divide,
    comparison shape, zero forms) is a distinct op.
*   **Labels and strings.** Local jump labels get IR numbers 0, 1, 2… per module in allocation order; the host keeps its
    `LABELxxxx`/`DATAxxxx` text names (the flat-mode numbering through `nextident` must not change). A string operand carries its
    bytes (B and bc81asmc strings have no escapes; a string may exceed 255 bytes — texted's help text is 265). Strings are emitted
    after the function's code at `ENDF`, in the order they were used, as today.
*   **Symbols.** `SYM` = every declared B function in declaration order (the order `object_basm()` lists them), so prototypes
    without a body become the same `.extern`s; `SYMA` = a label named by a raw `asm` item, at its first use, same number sequence.
    Runtime helper labels (`stackvar*`, `vg16_m2`, `peek16`, `eq16`, `divc`, `stackheadrll8`, `poke16`, …), `__end`/`__heap`
    and the runtime `.def` constants are never in the IR: the expander derives them from the templates it expanded and declares
    them exactly as `object_basm()` does (`.extern` sorted, `.def` copies).
*   **Function sections.** `FUNC sym flags` opens `.sect F_name` (flag: global or local, mirroring `main_functions`); for the
    symbol `main` the expander puts the `object_entry` stub + cells at the section head. The body's ops follow (prologue `ENTER F`,
    …, `LEAVE F` + `RET`). `ENDF` closes the section and flushes its strings.
*   **`--ir` mode.** Compiles exactly as `--obj` (same preprocessing: `#include X.b` → `X.h` + `LINK X`, `#heap` required for
    `main`, same errors) but writes only `NAME.ir`. A stale `NAME.ir` is deleted first; on any error nothing is written, exit 1.
    `--ir` cannot be combined with `--obj`, `--tok` or `--btap` (argparse error, exit 2). The text form `asm "…"` has no IR form:
    with `--asm-extensions` and `--ir` it is an error (`asm "…" has no .IR form`), exit 1.
*   **The expander (AC1).** Reads `.ir` bytes and returns the object-mode `.basm` text: declarations (`#code`/`#heap`/
    `#codelimit` from `ADDR`, `#link` from `LINK`, `.global`, `.extern`, `.def`), then one `.sect` per `FUNC` with the expanded
    templates and the strings. Comments and label spellings may differ from the host's file; the assembled `.o` must not.

---

## 3. Key Decisions & Assumptions

*   **D1 — Ops are the only path for code text; comments are not ops.** Gives "IR right by construction" (the issue's
    proposal) while keeping every `.basm` byte-identical (`code_size.py --check`: delta 0 and the same `basm_sha`, because comment
    lines stay). The existing tests that call `emit_condition`, `emit_condition_jump` or read `context.basm` keep working:
    those functions keep their names, arguments and return values.
*   **D2 — Op set re-derived from the current templates** (§3.1 table). If the implementer finds a code-producing template the
    table misses, it adds an op in a free code of the same group, following "one op = one template", and the docs list it — that is
    not a plan change. Removing or merging ops is.
*   **D3 — One `SYM` per declared function in declaration order** (deviates from doc 07's "at first use"): AC1 demands the
    same `.o`, and `object_basm()` externs every bodiless prototype.
*   **D4 — The IR is of the object-mode compile.** Flat mode (`bc` without `--obj`) also generates through ops, but `--ir` always
    means the `--obj` semantics (symbols `F_name`, `LINK`, `ADDR`). BCC2/BCC3 only produce objects.
*   **D5 — Expander + dump live in `bc_ir.py`**, with a small CLI `python3 bc/bc_ir.py --dump FILE.ir` (one op per line) and `--expand FILE.ir` (writes the expanded object `.basm`), like
    `bc81asmc --dump`; it is the debugging aid for #107/#108. No `--expand` flag on `bc.py`.
*   **D6 — AC1 is proved by a compiler-suite test** that, for each corpus source, runs `bc --obj` and `bc --ir` on a temp copy,
    expands the `.ir`, assembles it with `bc81asmc --obj` under the same module name, and compares the `.o` bytes. Corpus =
    `bc_tok_corpus_tests.py`'s `PROGRAMS` (helloworld, ls, cp, rm, cha, cat, texted) and `LIBRARIES` (std, stdio, strings, stdmem,
    bdostls, bdosargs, bdosh, bdioh, bdio, random). It is a unit-suite test (no boot, no e2e area).
*   **D7 — Size log skipped**: estimated code-length change 0 % (≤ 2 %, owner rule); the output must be byte-identical.
    `code_size.py --check` is used only as the identity check; `src/bc/code_size.csv` is not touched.
*   **D8 — Decision id C27** (C26 is the last on master, no open PR claims C27 on 2026-12-07); re-check `origin/master`'s
    last `### C` id before the PR.
*   **Assumption A-1** — the `main_functions` (local function) case does not occur in the corpus since #126, but the `FUNC`
    flag keeps it exact anyway; no OQ needed.

### 3.1 Decision Lock (Constants & Policies)

`.IR` v1: header `49 01` (`'I'`, version 1). Two-byte payloads big-endian; offsets are signed 16-bit (two's complement).

| Code | Op | Payload | Template (host code today) |
| :--- | :--- | :--- | :--- |
| `00` | `END` | – | end of file |
| `01` | `SYM` | `len name` | function symbol k (0, 1, 2…, declaration order): `F_name` |
| `02` | `SYMA` | `len name` | asm label named by raw `asm`, same numbering, at first use |
| `03` | `LINK` | `len name` | `#link NAME` |
| `04` | `ADDR` | `kind(1) value(2)` | `#code` 0 / `#heap` 1 / `#codelimit` 2 (as `.TOK`) |
| `10` | `FUNC` | `sym(2) flags(1)` | `.sect F_name` + label; flag bit 0 = global; `main` gets the entry stub + cells |
| `11` | `ENDF` | – | no code; the function's strings follow |
| `12` | `RET` | – | `ret` |
| `20` / `21` | `LDC` / `LDCD` | `value(2)` | constant into `csci` / `dsdi` |
| `22` / `23` | `LDS` / `LDSD` | `len(2) bytes` | `.mv csci|dsdi, :string` (+ string pooled) |
| `24` / `25` | `LDVB` / `LDVW` | `offset(2)` | byte / word variable into `csci`: C21 entry, short `mov a,k`+`cal :stackvar8gt*`, or long `stackvarget*` — by offset |
| `26` / `27` | `STVB` / `STVW` | `offset(2)` | store `csci`: `vs*` entry, `stackvar8st*`, or long `stackvarset*` — by offset |
| `30` | `PUSH` | – | `psh cs` `psh ci` |
| `31` | `POPD` | – | `pop di` `pop ds` |
| `32` | `SWAP` | – | `mov ds,cs` `mov di,ci` `pop ci` `pop cs` |
| `40`–`50` | `BIN` | – | value-context operator, `.TOK` order `*` `/` `%` `+` `-` `&` `\|` `<<` `>>` `<=` `>=` `>` `<` `&&` `\|\|` `=` `!=` (`/` `%` = inline `div`/`mod`) |
| `51` / `52` | `DIVC` / `MODC` | – | `cal :divc` / `cal :modc` (divisor may be 0, C23) |
| `53` | `GEZ` | – | `>= 0`: `mov cs,0` `mov ci,1` |
| `54` | `NEZ` | – | `!= 0`: no code |
| `55` | `GTZ` | – | `> 0`: no code |
| `56` | `ORV` | – | value of a `\|\|` chain (`emit_or_value`) |
| `57` | `ANDF` | – | condition `&&` into A/flags (`emit_and` alone) |
| `60` | `DEREF` | – | `mov ds,cs` `mov di,ci` `cal :peek16` |
| `61` | `PEEK` | – | `cal :peek16` (address already in `dsdi`) |
| `62` | `NOT` | – | `!` value |
| `63` | `INV` | – | `not csci` |
| `64` | `TEST` | – | `mov a,cs` `or ci` |
| `65` / `66` | `CMP` / `CMPR` | – | `sub csci, dsdi` / `sub dsdi, csci` |
| `67` | `CMPK` | `k(2)` | `sub csci, 0xkkkk` |
| `70` / `71` | `ENTER` / `LEAVE` | `n(2)` | `STACKHEAD +=` / `-=` n (short < 127, long otherwise) |
| `72` | `CALL` | `sym(2)` | `cal :F_name` |
| `80` | `LABEL` | `n(2)` | local label n, no code |
| `81`–`84` | `JZ` `JNZ` `JC` `JNC` | `n(2)` | `jrx z|nz|c|nc, :n` |
| `85` | `JMP` | `n(2)` | `xor a` `jrx z, :n` |
| `90` | `ASMB` | `count(1) item…` | raw `asm` `.db`: `00 byte`, `01`/`02`/`03` + `sym(2)` for `:name`/`hi(:name)`/`lo(:name)` |

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| File | `NAME.ir` beside `NAME.b`, ignored by git | as `.tok` | `bc.py`, `.gitignore` |
| CLI conflicts | `--ir` with `--obj`/`--tok`/`--btap` → argparse error (exit 2) | one output per run, as `--tok` | `bc.py` |
| Size log | skipped (0 % change) | owner rule > 2 % | — |
| Decision id | C27 | next free | `design-decisions.md` |

### 3.2 Open Questions

No open questions. (Resolution attempts: op set from live `bc_ast.py`; symbol order from `Context.object_basm`; corpus from
`bc_tok_corpus_tests.py`; string escapes from both grammars — neither has escapes; `.TOK` operator order from C25/`docs/03`.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Op layer: `bc_ir.py` op table + templates; `bc_ast.py` code generation through ops, output byte-identical | — | `High` |
| `T2` | `.IR` encoder/decoder, writer from a compile, `bc --ir` CLI, `--dump` | `T1` | `Medium` |
| `T3` | Expander (IR → object `.basm`) and the corpus `.o`-identity test (AC1) | `T2` | `High` |
| `T4` | Docs: `docs/03-compiler.md` section, C27, doc 07 errata, `src/bc/CLAUDE.md`, `.gitignore` | `T3` | `Medium` |

### T1 — Op layer and codegen restructure

*   **Goal**: every code-producing piece of text in `bc_ast.py` is produced by one op of the §3.1 table through a single
    `Context` entry point that records `(op, payload)`; `.basm` output of every mode is byte-identical to master.
*   **Depends on**: —
*   **Complexity**: `High` (domain core: every program's code goes through it).
*   **Pointers**: `src/bc/bc_ast.py` (all `context.emit` sites listed in §2.3), new `src/bc/bc_ir.py`. Keep `emit_condition`,
    `emit_condition_jump`, `context.basm`, `short_var_access`, `SHORT_VAR_ENTRIES` usable as the existing tests use them. Keep the
    flat label numbering (`nextident`) unchanged. Do not touch `runtime.basm`.
*   **Definition of Done**: the op table (code, name, payload shape) and one template per op live in `bc_ast.py`'s new partner
    `bc_ir.py`; `Context` records the ops of each function (with the function's section/symbol, labels as IR numbers, string
    bytes); non-comment code text cannot reach `basm` except through ops (a strict switch or equivalent that a test can turn on);
    after a full build `python3 scripts/code_size.py --check` reports no change for any program (identical `basm_sha`), and the
    built `.prg`/`.btap`/`.b81` are byte-identical to master's (hash compare in a scratch copy of `origin/master`).
*   **Tests expected**: unit — each op's template text for representative payloads (both short/entry/long variable forms,
    `ENTER`/`LEAVE` short and long, each `BIN`); the strict switch compiles the whole corpus without a stray code emit; the recorded
    op list for a small function matches the expected sequence (e.g. `a - b`: …, `PUSH`, …, `SWAP`, `BIN -`). Do not run the full
    e2e suite; run `--group unit` and `--group e2e --changed origin/master --tier quick`.
*   **Tests to modify**: None.

### T2 — `.IR` format and `bc --ir`

*   **Goal**: `bc --ir file.b` writes `file.ir` (§3.1 format) from the object-mode compile; `bc_ir.py` can encode, decode and
    `--dump` it.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc.py` (`main`, the `--tok` branch as a model), `src/bc/bc_ir.py`, `src/bc/bc_tok.py` (encode/decode style).
*   **Definition of Done**: `--ir` option with the §2.4 rules (object semantics, stale file deleted, nothing written on error,
    exit codes, conflicts, text-`asm` error); `SYM` per declared function in declaration order, `SYMA` at first raw-asm use,
    `LINK`/`ADDR` in source order; encode/decode round-trip; `python3 bc/bc_ir.py --dump FILE.ir` prints one op per line with its
    payload; the summary line `bc: <in> -> <out>.ir`.
*   **Tests expected**: unit — header/END bytes, the doc's `word main() { puts("hi"); return 0; }`-style example as exact bytes
    (adapted to the v1 table), round-trip of every op, signed offsets, strings > 255 bytes, CLI: success, compile error (no file,
    exit 1), stale file removed, option conflicts (exit 2), text `asm` + `--ir` error.
*   **Tests to modify**: None.

### T3 — Expander and AC1 corpus test

*   **Goal**: `bc_ir.py` expands `.ir` bytes into an object-mode `.basm` that assembles to the same `.o` as `bc --obj` for the
    whole corpus.
*   **Depends on**: `T2`
*   **Complexity**: `High` (byte identity of objects; extern/def ordering, section layout, entry stub).
*   **Pointers**: `bc_ast.Context.object_basm` / `object_entry` / `_runtime_defs` (the declaration rules to mirror),
    `src/bc/bc.py assemble_object` (module named after the stem), `src/bc/tests/bc_tok_corpus_tests.py` (corpus lists, temp copy of
    `src/bdos` incl. `*.h`).
*   **Definition of Done**: an expand function and a `--expand FILE.ir` option of the `bc_ir.py` CLI writing the `.basm` (debug
    aid); for all 17 corpus sources the expanded `.ir` assembled with `bc81asmc --obj` equals `bc --obj`'s `.o` byte for byte;
    the expander uses the same templates as T1 (no second copy of any template).
*   **Tests expected**: unit — expansion of small programs (main with `#heap`, a library without main, a prototype-only extern,
    raw `asm` with `:name`/`hi`/`lo`, strings, a long-offset variable, nested call) compared as `.o` bytes; the corpus test
    (`src/bc/tests/bc_ir_corpus_tests.py`, compiler suite).
*   **Tests to modify**: None.

### T4 — Documentation

*   **Goal**: the format is documented (AC2) and the design docs agree with the implementation.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/03-compiler.md` (new section "Stack-machine IR: `bc --ir`" after "Token stream"; usage list), 
    `docs/specs/memory/design-decisions.md` (C27, styled like C25), `docs/analysis/07-self-hosted-compiler.md` `.IR` section (replace
    the table by a pointer + what changed and why; the "Open for #131" note closed), `src/bc/CLAUDE.md` (commands + "How it works"
    op layer), `.gitignore` (`*.ir`).
*   **Definition of Done**: the doc table matches `bc_ir.py`'s op table exactly (codes, payloads, templates), the CLI rules and
    errors are listed, the example bytes are the ones T2's test pins; C27 records D1–D6; no other decision's text is edited.
*   **Tests expected**: none (no tests that parse docs — owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — green, including the new IR and corpus tests.
*   **Identity**: after `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`,
    `python3 scripts/code_size.py --check` exits 0 (no program changed); built outputs hash-identical to `origin/master`'s.
*   **Full suite** (once, before the PR): `python3 run_tests.py < /dev/null`.
*   **Observable**: `cd src && python3 bc/bc.py --ir bdos/ls.b` writes `bdos/ls.ir` starting `49 01`, ending `00`;
    `python3 bc/bc_ir.py --dump bdos/ls.ir` lists it; `git status` shows no `.ir` file.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is non-blocking (flag kept exact either way) |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | sequential by nature (format before expander) |
| Required infra reflected | N/A | no toggle, no infra |

**Self-review note**: the op table was re-derived by reading the live templates, not by running them; the implementer of T1 may
find a template the table missed (D2 allows adding one). The riskiest part is T3's `.o` identity: extern order (prototypes first in
declaration order, then sorted referenced labels), `.def` copies and the `main` stub must mirror `object_basm()` exactly. T1 must
keep the flat-mode label numbering and the comment lines, or `code_size --check` flags a change even when bytes match.

---

## 7. Amendment Log

| Id | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
