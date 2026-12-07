# BCC: B compiler on the BC64, pass 1 (lexer and preprocessor, `.b` to `.TOK`) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A5`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Phase 4 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`, step 50) starts the
    compiler that runs on the BC64. It is exactly three programs (C20): BCC (this story), BCC2 (#107) and BCC3 (#108).
    BCC reads `NAME.B` and the headers it includes, all TextEd files (D16), and writes the token stream `NAME.TOK`. The
    format is fixed: host `bc --tok` (#130, C25, `docs/03-compiler.md` "Token stream: `bc --tok`") is the byte-exact
    oracle. Every prerequisite is merged: #19, #130, #120, #112, #126, #118 (RDR, PRE), #211–#214, #216, #209.
*   **Goal**: `BCC.PRG` on the compiler disc `bcc.bdd`. `bcc [d:]name` on the BC64 writes a `NAME.TOK` that is
    byte-identical to `bc --tok` for the AC's programs and libraries. It stays within the size, data and speed budget of
    #209 and reports the AC's errors as `FILE.EXT:line` with no `.TOK` left behind.
*   **In scope**: `src/bcc64/bcc.b` + `bcc.h` (driver, lexer, `.TOK` writer); an opt-in object-mode `#include` rule in the
    shared PRE; the build (`buildasm`) and the `bcc.bddmanifest` line; reflowing the corpus sources so each fits TextEd
    (≤ 80 characters a line), with the host grammar accepting a line break after a binary operator (A1, D14); e2e tests
    (identity corpus, errors, speed); docs and decision C26.
*   **Out of scope**: BCC2/BCC3, chaining (phase 5), `bdio.b` (BDOS-internal, see D3), changes to the `.TOK` format or to
    `bc --tok`, linking BCC with BLINK on the BC64 (so #236's section-number limit doesn't apply), precompiled headers.

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/` (new `bcc.b`, `bcc.h`; `pre.b`/`pre.h`), `src/buildasm`, `src/bcc.bddmanifest`,
    the corpus sources in `src/bdos/` (formatting only, plus the texted help text split), `src/tests/` (new e2e modules,
    `e2e_areas.py`), docs (`docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/03-compiler.md`, `src/bcc64/CLAUDE.md`,
    `design-decisions.md`), `src/bc/code_size.csv` (new BCC rows).
*   **New patterns / abstractions**: a B lexer that mirrors `bc_tok.lex`, an interned identifier table, a lazy
    `FILE`/`LINE` marker writer; PRE's opt-in object-mode include (C13 rule on the BC64).
*   **Infrastructure changes**: None. (One more file on `bcc.bdd`.)
*   **End-state observable behaviour**: with `bcc.bdd` in A and a work disc holding `HELLO.B` in B, `bcc b:hello` writes
    `B:HELLO.TOK` and prints `ok`; that file equals `bc --tok hello.b`. `bcc` with no argument prints the usage line.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bcc64` (BC64 toolchain in B) | repo owner (bcichonski) |
| `src/bdos` sources (corpus, formatting only) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  B["B: NAME.B + .H<br/>(TextEd)"] --> RDR["RDR<br/>(records, include stack, 3 levels)"]
  A["A: bcc.bdd .H files<br/>(read only)"] --> RDR
  RDR --> PRE["PRE<br/>(#define, #include, #link/#code/#heap/#codelimit;<br/>object-mode include: X.B → X.H + LINK)"]
  PRE --> LEX["BCC lexer"]
  LEX --> W[".TOK writer<br/>(interning, lazy FILE/LINE, LINK dedup)"]
  W --> T["B: NAME.TOK"]
  HOST["host bc --tok"] -. "byte-identical (e2e)" .- T
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as user: bcc b:hello
  participant BCC as BCC.PRG
  participant PRE as PRE/RDR
  participant D as disc B
  U->>BCC: argument (bdosargs)
  BCC->>D: delete old HELLO.TOK, create HELLO.TOK
  BCC->>D: write 'T' 01
  loop pre_next until PRE_EOF
    PRE-->>BCC: expanded line (file, line) / LINK / ADDR event
    BCC->>BCC: lex line, intern ids, markers
    BCC->>D: token bytes (buffered)
  end
  BCC->>D: EOF 00, close
  BCC-->>U: ok
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The contract is the repo's own `.TOK` format (C25, `docs/03-compiler.md` "Token stream") and its
reference implementation `src/bc/bc_tok.py` (`lex`, `encode`) + `src/bc/bc.py` `tokenize()` / `read_directive()`.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `#include X.b` | host token mode: reads `X.h`, emits `LINK X` before the header's tokens (C13) | PRE (#118): reads the file as named, no event | BCC must equal the host | D1: opt-in PRE object-mode include |
| Line length | corpus sources: 77 lines > 80 characters in the 16 AC files (only `bdio.b` has more), texted's help `printf` is 289 characters | TextEd/`ftool importtext`/RDR: ≤ 80 characters (D16, `RDR_MAXLINE`) | the sources can't go on a disc as they are | D2: reflow the sources |
| "B parts of the libraries" | #130 D8: ten libraries incl. `bdio` | `bcc.bddmanifest`: `bdio` is BDOS-internal, not on the compiler disc | which libraries BCC must reproduce | D3: the nine compiler-disc libraries |
| Output on success | doc 07 "What the compiler does" step 8: print `ok` | BASM prints nothing | | D6: `ok` (doc 07 is BCC's design) |
| Directive matching | host `read_directive`: `startswith('#define')` etc. | PRE: the word must end at a blank or the line end | differs only on malformed input (`#defineX`) | D9: PRE's rule; no corpus line differs; identity is only claimed for the corpus |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/bcc.b`, `src/bcc64/bcc.h` | BCC.PRG: argument, files, lexer, `.TOK` writer, memory map, errors | New |
| `src/bcc64/pre.b`, `pre.h` | shared preprocessor; object-mode include option (D1) | Change (opt-in, BASM unchanged) |
| `src/bcc64/rdr.h` | reader API (`rdr_lineno`, `rdr_catname`, `rdr_error`, 80-char lines, 3 levels) | Reference |
| `src/bcc64/basm.b`, `basm.h` | model driver: `argfile`, output name, PRE context, define table, delete on error, memory map in the header | Reference |
| `src/bc/bc_tok.py`, `src/bc/bc.py` `tokenize`/`read_directive` | the oracle's rules (lexing, markers, interning, LINK dedup, ADDR) | Reference |
| `src/bdos/bdosargs.b`, `bdosh.b` | argument parsing (`argfile`), bdio file calls (delete, create, buffered write) | Reference |
| `src/buildasm`, `src/bcc.bddmanifest` | build `build/asm/bcc.prg`; put `BCC.PRG` on `bcc.bdd` (RX) | Change |
| `src/bdos/{ls,cp,rm,cha,cat,texted}.b`, `src/bdos/{strings,stdmem,bdostls,bdosargs,bdioh}.b` | lines > 80 characters | Change: formatting only (D2) |
| `src/tests/e2e_harness.py`, `src/ftool_text.py` (`encode_text`), `src/tests/e2e_basm_lib.py`, `test_e2e_bcc64_blink*.py` | e2e patterns: discs, `disc_put`, TextEd files, `run_session(max_instructions=…)`, `inspect` | Reference |
| `src/tests/e2e_areas.py` | areas, `HAPPY`, `SLOW` | Change: register new modules (area `bcc64`) |
| `src/tests/test_bcc64_headers.py`, `test_bcc64_modules.py`, `test_bdos_modules.py`, `test_bdioh_codes.py` | source rules the new and reflowed files must keep | Reference (must stay green, untouched) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | `bcc64/<program>` rows are found automatically | Change: new rows for BCC |
| `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/03-compiler.md`, `src/bcc64/CLAUDE.md`, `docs/specs/memory/design-decisions.md` | AC 5, the size/data/speed record (AC 3/4), decision C26 | Change |

### 2.4 Key Algorithms & Behaviour

**Command** (`bcc [d:]name`, like `basm`): the argument goes through `bdosargs` `argfile`; an extension is ignored; no
argument → the usage line, exit, nothing written. The source is `NAME.B` on drive d (default the active drive), the output
`NAME.TOK` on the same drive.

**Files:** delete an old `NAME.TOK`, create `NAME.TOK`, write `54 01`, tokens, `00`, close, print `ok`. On any error:
print the diagnostic, close every handle (`pre_close`), close and **delete** the unfinished `NAME.TOK`, stop. Only one write
handle is used. Writes are buffered through bdio (as the `.BAI` writer does), never byte by byte per call.

**Reading:** PRE in BCC's mode (D1) gives lines, `LINK` events and `ADDR` events; `rdr_lineno` / `rdr_catname` give the
file and line of each. Header search is PRE's rule: the main file's drive, then A.

**Lexer** (mirror of `bc_tok.lex`, on the expanded line): blanks/tabs skipped; `//` ends the line; an identifier is a
letter then letters/digits/`_`, a keyword (`word byte if else while return asm`) only as a whole word; a number token is a
digit then letters/digits/`_`, valid only as decimal (`0` or no leading zero) or `0x` + hex digits, ≤ `0xffff`; `'c'` is
`NUM` of the character code; `"…"` (no escapes) is `STR`; symbols by longest match (`<-` before `<=`/`<<`/`<`, `&&`,
`||`, `!=`, `***` before `*`). Codes are C25's (`!=` = `50`). BCC never writes `STRW`: an expanded line is at most
`PRE_MAXLINE` characters.

**Writer** (mirror of `bc_tok.encode`): identifiers are numbered 0, 1, 2… in order of first appearance over the whole
compile (headers included): first use `04 len text`, later uses `80+n` (n < 128) or `05 n(2)`; integers big-endian.
Markers are lazy (C25, #130 D4): before a token, a different file → `FILE` (the catalog name as `NAME.EXT`, upper case,
as RDR prints it) then `LINE`; else a different line → `LINE`. `LINK` and `ADDR` tokens get markers like any token,
from the line of their directive. `LINK name`: once per compile in first-seen order, across explicit `#link` and
object-mode includes (later duplicates write nothing); the name is spelled as in the source (`std`, not `STD`).
`ADDR kind value`: kind 0 `#code`, 1 `#heap`, 2 `#codelimit`, every occurrence kept.

**PRE object-mode include (D1):** with the option on, `#include X.b` (extension `B`) opens `X.H` instead (same search) and
reports a LINK event for `X` **before** any line of `X.H`, with the include line's file and line still current. Other
names are read as given. With the option off (BASM) nothing changes.

**Errors** (each `FILE.EXT:line: error: …` via RDR/PRE's diagnostics, file and line of the offending line; for a main file
that isn't found, line 0 as RDR does): main file not found; include not found; include too deep (a 4th level); unterminated
string; unterminated char literal; a character that starts no token; malformed number / number above `0xffff`; `#define`
table full; identifier table full; LINK table full; line or expanded line too long (RDR/PRE's existing errors). Exact
wording is the agent's, short and lower case like BASM's.

**Memory** (G2, in `bcc.h` as `#define`s with the header comment, like `basm.h`): code from `0x6000`, below `#heap`; data
above it: PRE context (`PRE_CTX_LEN`), the define table, the identifier table, the LINK list, the output buffer/handle
state, the CPU stack. Capacities from the measured corpus (D7).

---

## 3. Key Decisions & Assumptions

*   **D1 — object-mode include in PRE, opt-in.** BCC turns it on, BASM keeps today's rule. It lives in PRE (not in BCC)
    because PRE consumes `#include` lines itself; it's the C13 rule of `bc --obj`/`--tok` on the BC64. The LINK carries the
    include line's position (the host emits it before the header's tokens). BASM's size grows by the new PRE code only
    (measured +420 B, BASM.PRG 25,662 → 26,082 B; A2) and its behaviour and outputs don't change (its e2e stays green,
    untouched). Every program that includes `pre.b` grows the same way, so a golden that pins such a program's load
    progress dots changes by design (A2: the shared-modules probe, 19 → 20 dots).
*   **D2 — reflow the corpus to TextEd lines.** Every line of the 16 AC sources (D3) and the headers they include is at
    most 80 characters, so `ftool importtext`/`encode_text` take them unchanged and RDR reads them. Comments are rewrapped;
    long code lines are broken where the grammar allows a line break (inside call parentheses, and after a binary operator
    once D14 is in) or locals are renamed, **without changing the generated code**: every
    rebuilt `.o`/`.prg` is byte-identical to before except `texted`. Texted's 289-character help `printf` becomes several
    `printf` calls with the same output (≤ 2 % of texted's code). Owner precedent: BASM's inputs were rewrapped the same way
    (#119). A unit test pins the rule (D10).
*   **D3 — corpus** = programs `helloworld ls cp rm cha cat texted` and the nine libraries whose `.O` is on the compiler
    disc: `std stdio strings stdmem bdostls bdosargs bdosh bdioh random`. `bdio.b` is BDOS-internal (not on `bcc.bdd`, 1,119
    token lines, 49 over-long lines) and is not compiled on the BC64; flagged in the PR as the reading of "the B parts of
    the libraries". `helloworld` (10 characters) is copied as `HELLO.B` on both sides (C25 D5: host `FILE` = upper-cased
    base name).
*   **D4 — the oracle input** is the same TextEd text on both sides: the test writes each source/header with
    `ftool_text.encode_text` to disc B (line n → texted line 10 n, as host `--tok` numbers lines) and runs `bc --tok` on a
    temp copy of the same files (`hello.b` for `helloworld`). Headers are on B; one helloworld case reads them from A
    (`bcc.bdd`'s `kind=text` copies) to cover the second drive.
*   **D5 — speed:** the BCC step of `helloworld` runs in a session with `max_instructions` = 12,000,000 (AC 4). If boot
    and shell alone make the session exceed it, BCC's share is measured as that session minus the same session without the
    `bcc` command, and both numbers are recorded; the test asserts the share ≤ 12 M.
*   **D6 — output:** `ok` on success (doc 07 "What the compiler does" step 8); the usage line names `bcc [d:]name`.
*   **D7 — capacities:** define table ≥ 0x1400 (5,120 B; the corpus needs at most 4,152 B, 165 defines, `texted`);
    identifier table for ≥ 256 identifiers / ≥ 3 KB of names (corpus max 160 identifiers, 1,696 B); LINK list ≥ 16 names.
    All chosen within the data budget and recorded in `bcc.h` and docs/06.
*   **D8 — size and spike:** first build the reader + lexer + define table and measure (`scripts/code_size.py`). Budget:
    `BCC.PRG` ≤ 25,940 B (30,640 B − 4.7 KB, AC 3); estimate 22.0–25.9 KB. Over 25,940 B: apply levers in BCC (a C14
    `bcca.basm` module for the lexer's hot loop, smaller code) before finishing; over 30,640 B after that → the task returns
    `Blocked (SPEC: …)` (the issue fails back to the owner). Size and run-time data are recorded in docs/06 and the PR.
*   **D9 — directive matching** follows PRE (word ends at a blank/line end). Identity with the host is claimed for the
    corpus, which has no `#defineX`-style lines.
*   **D10 — guard test:** a unit test (src/tests) checks that every corpus source and header encodes with
    `ftool_text.encode_text` (≤ 80 characters a line). The list of names is the test's input, not a count pin.
*   **D11 — decision C26** in `design-decisions.md`: BCC (pass 1) — command, files, PRE's object-mode include, `ok`/errors,
    delete on error, capacities, identity with `bc --tok`. (C25 is #130's.)
*   **D12 — code size:** BCC is a new program, so its rows (`bcc64/bcc`, and the `prg/` row if `code_size.py` makes one) are
    recorded with `--record` (AC 3 requires the measurement). Texted's help split and BASM's PRE growth are ≤ 2 % (owner
    rule): their rows are not recorded; drop them from the appended rows.
*   **D13 — area and tiers:** new e2e modules are area `bcc64`. The helloworld identity + speed case goes into `HAPPY`
    (a main flow, about 30 s); the corpus identity modules are `SLOW` and split so no module runs much over 5 minutes
    (texted, 611 token lines, is about 2–3 minutes alone at BASM-like 100–140 k instructions per line).
*   **D14 — line break after a binary operator (A1).** The host grammar (`bc_grammar.py`) accepts an optional line break
    (plus blanks) right after any binary operator token (`*` … `||`, `=`/`!=`), anywhere an expression is parsed (incl.
    `if`/`while` conditions and assignments). Nothing else changes: the AST, the generated code and `bc --tok` (which lexes
    per line and never sees line ends) are identical for every existing source. Reason: B allowed `nl` only in call
    argument lists and after statements, so 7 corpus lines (`ls.b`, `cp.b`, `rm.b`, two in `cha.b`, `texted.b`,
    `strings.b`; 81–118 characters) could not fit TextEd's 80 characters without changing code. Splitting the statements
    instead would change the code of five programs and the strings library. BCC/BCC2 work on tokens, so the BC64 compiler
    has the same freedom for free. Documented in `docs/03-compiler.md` (language) and flagged in the PR as a small
    language extension.
*   **D15 — BDOS delete leaves a catalog hole; split to #247 (A4, owner decision).** `bdio_fdelete` (`bdio_finternal`
    delete mode, `src/bdos/bdio.b`) sets the entry's length to 0 without compacting, and every catalog scan ends at the
    first length-0 entry, so after BCC deletes an unfinished `NAME.TOK` that is not the last catalog entry, files listed
    after it are not found until `rm`-style compaction. Pre-existing (BASM/BLINK error paths do the same). The owner chose
    to file it as #247 and not fix BDOS in #106; BCC keeps using `bdio_fdelete` as it is. Error tests that start with an
    old `NAME.TOK` run that compile as the last one of their session (or keep the old `.TOK` as the last catalog entry).
    Flagged in the PR.
*   **Assumption A1** (low stakes, no OQ): PRE's `#define` parsing and replacement equal the host's for the corpus (#118
    was written to the #19 rule); any difference shows up as an identity failure and is fixed in PRE/BCC, not in the test.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Program | `BCC.PRG`, built as `build/asm/bcc.prg`, on `bcc.bdd` (RX) | issue, C20 | `buildasm`, `bcc.bddmanifest` |
| Size budget | ≤ 25,940 B (hard 30,640 B) | AC 3, C20 | docs/06, PR |
| Speed budget | ≤ 12 M instructions, helloworld BCC step | AC 4, C20 | e2e test |
| Define table | ≥ 0x1400 B | D7 | `bcc.h` |
| Identifiers | ≥ 256 / ≥ 3 KB | D7 | `bcc.h` |
| Success output | `ok` | D6 | `bcc.b` |
| Corpus | 7 programs + 9 libraries | D3 | e2e tests |
| Decision id | C26 | next free | `design-decisions.md` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Reflow the corpus to TextEd lines (≤ 80), guard test | — | `Medium` |
| `T2` | PRE: opt-in object-mode `#include` | — | `Medium` |
| `T3` | `BCC.PRG`: driver, lexer, `.TOK` writer, build, disc | `T2` | `High` |
| `T4` | e2e: identity corpus, helloworld speed, usage | `T1`, `T3` | `Medium` |
| `T5` | e2e: errors | `T3` | `Medium` |
| `T6` | Docs, C26, sizes | `T3`, `T4` | `Low` |
| `T7` | Host grammar: line break after a binary operator | — | `Medium` |

T1 and T2 can run in parallel with no build conflict only if T1 doesn't run builds while T2 does; both build. Run build-using
tasks one after the other (one bc16 worktree).

### T1 — Reflow the corpus to TextEd lines (≤ 80), guard test

*   **Amended in**: `A1` (the 7 remaining lines use D14's line break; depends on T7)
*   **Goal**: every line of the D3 sources and their headers is ≤ 80 characters, the generated code is unchanged (texted:
    same help output).
*   **Depends on**: `T7`
*   **Complexity**: `Medium`
*   **Pointers**: the long lines (`awk 'length > 80'` over `src/bdos/{ls,cp,rm,cha,cat,texted,strings,stdmem,bdostls,
    bdosargs,bdioh}.b`); `src/ftool_text.py` `encode_text`; tests that parse these sources (`test_bdos_modules.py`,
    `test_bdioh_codes.py`, `test_bcc64_headers.py`, `test_disc_layout_reserved.py`, `test_bdioh_disc_full.py`).
*   **Definition of Done**:
    *   No line over 80 characters in the 16 sources (D3) and every header they include; `bdio.b`/`bdio.h` untouched.
    *   Before/after check: build the pipeline on the base and on the change; every `.o` and `.prg` is byte-identical
        except texted's; texted's help (`h`) prints the same text (an existing or new e2e check).
    *   The first T1 run already reflowed every other line (working tree); this run finishes the 7 lines of A1 with D14's
        line break after a binary operator and re-runs the before/after comparison and the guard test (now green).
    *   Function signature lines stay parseable by the source-parsing tests above (they pass untouched).
    *   Guard test (D10) in `src/tests/`, unit suite.
*   **Tests expected**: the guard test; the existing suites green.
*   **Tests to modify**: None.

### T2 — PRE: opt-in object-mode `#include`

*   **Goal**: with the option on, `#include X.b` reads `X.H` (same drive search) and PRE first returns a LINK event `X`
    (source spelling) with the include line as the current position; off by default.
*   **Depends on**: —
*   **Complexity**: `Medium` — shared module, BASM must not change.
*   **Pointers**: `src/bcc64/pre.b` (`pre_include`, `pre_next`, `pre_link`), `pre.h` (API comment, context offsets,
    `PRE_CTX_LEN`), `rdr.h`; `test_e2e_shared_modules.py` and its programs in `src/bc64/testdata/e2e/shared_modules_*`;
    `test_bcc64_headers.py`; `docs/06-bcc64.md` "PRE".
*   **Amended in**: `A2` (one golden's dot line may change)
*   **Definition of Done**:
    *   An API to turn the option on (a setter or a context flag set after `pre_open`; the existing `pre_open` callers
        unchanged); documented in `pre.h` and docs/06.
    *   On: `#include std.b` → LINK event `std` reported at the include line, then `STD.H`'s lines; a missing `X.H` →
        `file not found: X.H` at the include line; non-`.b` includes unchanged. Off: behaviour as today.
    *   BASM/BASM2 outputs unchanged (their e2e pass untouched); BASM's growth measured and stated in the task note.
*   **Tests expected**: e2e in the shared-modules style (a small B probe with the option on: LINK event, its position,
    the header's lines next, missing header error; option off: unchanged).
*   **Tests to modify**: `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt` (used by
    `src/tests/test_e2e_shared_modules.py :: test_ac1_texted_plain_includes_defines_to_object_file`) — only its line of load
    progress dots, regenerated with `BC64_UPDATE_GOLDEN=1` (D1, A2: the probe includes `pre.b`, which grows). Every other
    line of the golden must stay as it is.

### T3 — `BCC.PRG`: driver, lexer, `.TOK` writer, build, disc

*   **Amended in**: `A3` (two list-pinning tests get the new name)
*   **Goal**: `bcc [d:]name` per §2.4 and D1, D5–D8; `BCC.PRG` on `bcc.bdd`.
*   **Depends on**: `T2`
*   **Complexity**: `High` — byte-exact with the oracle, tight size budget.
*   **Pointers**: new `src/bcc64/bcc.b`, `bcc.h`; `basm.b`/`basm.h` (driver model), `pre.h`, `rdr.h`, `bdosargs.b`,
    `bdosh.b` (file calls); `src/bc/bc_tok.py` and `bc.py` `tokenize` (rules); `src/buildasm`, `src/bcc.bddmanifest`;
    `src/bcc64/CLAUDE.md` (naming `bcc_`, header rules C12, no globals in shared modules); `scripts/code_size.py`.
*   **Definition of Done**:
    *   Spike first (D8): reader + lexer + define table measured; the note records the number; over 30,640 B projected →
        `Blocked (SPEC: …)`.
    *   §2.4 behaviour: usage, delete old `.TOK`, `ok`, every listed error with file and line and no `.TOK` left, buffered
        writes, lazy markers, interning incl. `IDW`, LINK dedup in source spelling, ADDR kinds.
    *   Memory map in `bcc.h` (D7 capacities), code below `#heap`; `test_bcc64_headers.py` rules hold for `bcc.h`.
    *   `./buildasm` builds `build/asm/bcc.prg`; `bcc.bddmanifest` has `BCC.PRG build/asm/bcc.prg RX`; `./makedisc` passes.
    *   `BCC.PRG` ≤ 25,940 B (D8), measured with `scripts/code_size.py`.
    *   A quick probe on the emulator: helloworld `.TOK` equals `bc --tok` (full tests are T4).
*   **Tests expected**: unit-level checks where they exist for bcc64 programs (headers, sources, no text `asm`); a
    smoke e2e for helloworld may be added here or left to T4.
*   **Tests to modify** (A3; each only by inserting the one new name, nothing else):
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — add `"bcc"` to the expected stems
        (sorted) — §2.3/C12: `bcc.h` is a new bcc64 header by design.
    *   `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — add
        `"BCC.PRG"` after `"BLINK.PRG"` — §3.1: `BCC.PRG` goes on `bcc.bdd` next to BLINK.
    *   `src/tests/test_bcc64_modules.py` `MODULES` — only if T3 adds a C14 module `bcca.basm` (D8 lever): add its entry
        (`"bcca": ("bcc", (<its routines>))`), so the module rules apply to it.

### T4 — e2e: identity corpus, helloworld speed, usage

*   **Amended in**: `A5` (SLOW count-pin test removed, owner)
*   **Goal**: AC 1 and AC 4 on the booted system.
*   **Depends on**: `T1`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py` (`run_session`, `disc_put`, `read_file`, `read_catalog`, `UTILS_DISK`/work
    disc), `src/ftool_text.py` `encode_text`, `src/tests/e2e_basm_lib.py` (shared helper + several modules),
    `src/tests/e2e_areas.py` (`HAPPY`, `SLOW`), `src/bc/bc.py --tok`.
*   **Definition of Done**:
    *   A shared helper: write sources/headers as TextEd to a work disc in B, run `bcc b:<name>` with `bcc.bdd` in A,
        read `NAME.TOK` back, compare bytes with `bc --tok` on a temp copy of the same files (D4); the output has no
        `error`.
    *   All 16 corpus files covered (D3), split over modules so each runs in about 5 minutes or less; `SLOW` entries.
    *   helloworld case: identity, `max_instructions` 12 M for the BCC step (D5), in `HAPPY`; a second helloworld case
        with the headers only on A; usage with no argument; an old `HELLO.TOK` is replaced.
    *   Session host seconds of helloworld (`--jobs 1`) noted for the PR.
*   **Tests expected**: the modules above, one subTest per source.
*   **Tests to modify** (A5): `src/tests/test_areas.py :: SlowTests.test_slow_holds_the_eight_retimed_modules` — remove
    its `len(areas.SLOW) == 11` count assertion (owner: no tests that pin the number of tests, #205; D13 adds 7 SLOW
    modules). Its other assertion (`test_e2e_basm_errors` is not slow) may stay, in a test whose name no longer claims a
    count. Nothing else in the file changes.

### T5 — e2e: errors

*   **Amended in**: `A4` (old-`.TOK` case runs last in its session, D15)
*   **Goal**: AC 2.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: as T4; `test_e2e_bcc64_blink_errors.py`, `test_e2e_basm_errors.py` (models).
*   **Definition of Done**: one case each — main file not found, include not found, include too deep (4 levels),
    unterminated string, a character that starts no token, `#define` table full — each prints the file name and line
    (`NAME.EXT:<line>`) of the offending line and leaves no `NAME.TOK` in the catalog (also when an old one existed for at
    least one case). Sources as TextEd, lines ≤ 80. The old-`.TOK` case is the last compile of its session, or its old
    `.TOK` is the last catalog entry (D15, #247), with a comment naming #247; no BDOS change. The module is registered in
    `e2e_areas.py` (area `bcc64`).
*   **Tests expected**: the module above; not `SLOW` unless it must be.
*   **Tests to modify**: None.

### T6 — Docs, C26, sizes

*   **Goal**: AC 3 and AC 5 written down.
*   **Depends on**: `T3`, `T4`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (programs and discs, a `bcc` command section next to `basm`/`blink`), `docs/03-compiler.md`
    "Token stream" (BCC writes it on the BC64), `docs/06-bcc64.md` (BCC section: size vs 22.0–25.9 KB, run-time data,
    speed, PRE option), `src/bcc64/CLAUDE.md`, `design-decisions.md` (C26), `src/bc/code_size.csv` (D12),
    `docs/analysis/07-self-hosted-compiler.md` (measured BCC size replaces the estimate where it states one).
*   **Definition of Done**: the docs above updated; C26 added; the BCC rows recorded (texted/BASM rows not, D12); README
    disc/program lists mention BCC where they list BLINK.
*   **Tests expected**: none new (no tests pinned to docs).
*   **Tests to modify**: None.

### T7 — Host grammar: line break after a binary operator

*   **Amended in**: `A1`
*   **Goal**: D14 — `bc` accepts a line break (and blanks) right after any binary operator; nothing else changes.
*   **Depends on**: —
*   **Complexity**: `Medium` — the parsy grammar is shared by every compile; a mistake changes parsing everywhere.
*   **Pointers**: `src/bc/bc_grammar.py` (the `binary_*` lexemes, `nl`, `ignore`), `src/bc/bc.py` (`preprocess` joins the
    stripped lines with `\n`; error positions via `line_info_at`), `src/bc/tests/` (grammar/precedence tests as models),
    `docs/03-compiler.md` (language section), `src/bc/CLAUDE.md`.
*   **Definition of Done**:
    *   A binary operator followed by a line end parses as if the next line continued the expression, in plain
        expressions, assignments, `return`, call arguments and `if`/`while` conditions, in flat, `--obj` and `--tok` modes.
    *   Every existing program's generated code is unchanged (compiler suite green, untouched; `code_size.py` shows no
        change for the built programs).
    *   A line break anywhere else inside an expression (e.g. before an operator) is still a syntax error.
    *   Documented in `docs/03-compiler.md` and `src/bc/CLAUDE.md`.
*   **Tests expected**: unit (compiler suite): each operator group with a break after it gives the same `.basm` as the
    one-line form; a condition and an assignment split over lines; a break before an operator still fails.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` green.
*   **e2e**: `python3 run_tests.py --group e2e --area bcc64 < /dev/null` and `--changed origin/master` during waves; the full
    `python3 run_tests.py < /dev/null` once before the PR.
*   **Observable**: `bcc b:hello` prints `ok`; `HELLO.TOK` equals `bc --tok hello.b`; `BCC.PRG` size ≤ 25,940 B;
    helloworld's BCC step ≤ 12 M instructions; errors leave no `.TOK`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low stakes, checked by the identity tests |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggle, no infra |

**Self-review note**: The riskiest points are the byte identity (marker positions of LINK events from object-mode
includes, the source spelling of LINK names, identifier numbering across headers) and the size budget; the spike in T3
measures the second early. D2 changes many sources for formatting only; the before/after `.o` comparison is the safety net,
and texted's help split is the one intended code change. D3 leaves `bdio.b` out, which is a reading of the AC and is
flagged in the PR. Corpus numbers (defines, identifiers, lines) were measured with `bc --tok` on master `1f0b30c`.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | wrong-fact (T1): B newlines aren't whitespace; `nl` only in call args and after statements; 7 lines stay > 80 | accepted — verified in `bc_grammar.py` | D2 corrected; D14 added |
| A1 | missing-task (T1): a code-neutral way to break those lines — grammar line break after a binary operator, or split statements | accepted, option (a): keeps every program's code identical (the plan's D2 invariant); (b) changes five programs and `strings` | T7 added; T1 amended (depends on T7) |
| A2 | test-conflict (T2): `shared_modules_ac1_run.golden.txt` pins the probe's load dots; PRE +420 B → 19 → 20 dots | accepted — D1 deliberately adds PRE code, the probe includes `pre.b`, and the line is load progress, not behaviour; checked: the golden's first line is the dots line, not masked | T2 amended: `Tests to modify` lists that golden (dots line only); D1's size figure corrected |
| A3 | test-conflict (T3): `test_bcc64_headers.py :: test_modules_exist` pins the bcc64 header stems | accepted — `bcc.h` is required by §2.3/C12 | T3 `Tests to modify`: insert `"bcc"` |
| A3 | test-conflict (T3): `test_e2e_bcc_disc.py :: test_catalog_is_exactly_the_planned_list` pins the `bcc.bdd` catalog | accepted — `BCC.PRG` on `bcc.bdd` is the issue's disc plan (§3.1); also pre-allowed: a `MODULES` entry in `test_bcc64_modules.py` if D8's `bcca.basm` lever is used | T3 `Tests to modify`: insert `"BCC.PRG"`; optional `MODULES` entry |
| A4 | wrong-fact (T5): an error compile with an old `NAME.TOK` hides later catalog files — `bdio_fdelete` zeroes the entry without compacting | accepted — verified in `src/bdos/bdio.b` (`bdio_finternal` delete mode writes length 0 only; scans stop at the first length-0 entry, `docs/05-bdos.md`); pre-existing BDOS bug, not BCC | D15 added |
| A4 | owner-decision (T5): split the BDOS bug into #247, no BDOS fix in #106; run the old-`.TOK` case last in its session | accepted — AC 2 (file and line, no `.TOK` left) unchanged, only the test's session order | T5 amended (DoD) |
| A5 | test-conflict (T4): `test_areas.py :: test_slow_holds_the_eight_retimed_modules` pins `len(SLOW) == 11`; D13 adds 7 corpus modules | accepted — owner decision: remove the count pin rather than bump it (no count-pin tests, #205) | T4 `Tests to modify`: that test's count assertion removed |
