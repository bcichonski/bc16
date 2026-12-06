# Compiler: `--tok` writes the `.TOK` token stream (test oracle for BCC) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Phase 4 of the self-hosting roadmap (`docs/analysis/08-self-hosted-roadmap.md`, step 49) builds BCC, the
    BC64-side lexer/preprocessor that turns `NAME.B` (+ `#include`d `.H`) into `NAME.TOK` (#106). The `.TOK` format is
    designed in `docs/analysis/07-self-hosted-compiler.md`, "`.TOK`: token stream (BCC → BCC2)". Today the host compiler
    `src/bc/bc.py` has no way to write that format, so nothing can check BCC byte for byte.
*   **Goal**: `python3 bc/bc.py --tok file.b` writes `file.tok` in that format; it is the oracle #106's e2e tests compare BCC with.
    Tests decode the `.tok` of every program and library named in the AC back to tokens.
*   **In scope**: the `--tok` option, a `.TOK` writer and reader (decoder) in Python, unit tests, a corpus test over the
    AC's sources, the format documented in `docs/03-compiler.md`, the design doc's errata (see Decisions), `*.tok` ignored by git.
*   **Out of scope**: BCC itself (#106), `--ir` (#131), any change to code generation (the `.basm`/`.o` output of every
    program stays identical), putting `.tok` files on any disc.

### 1.1 Technical Summary

*   **Touched projects**: the host compiler `src/bc/` (`bc.py` CLI and preprocessor helpers, a new `.TOK` module), its tests
    `src/bc/tests/`, docs (`docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/analysis/07-self-hosted-compiler.md`,
    `docs/specs/memory/design-decisions.md`), `.gitignore`.
*   **New patterns / abstractions**: a line-and-file-aware preprocessing walk for token mode (the existing `preprocess()`
    flattens includes and loses where a line came from) and a small hand-written lexer (the parsy grammar has no token stream).
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: `bc --tok src/bdos/ls.b` writes `src/bdos/ls.tok` (starts `54 01`, ends `00`), prints
    the usual one summary line, exit 0; lexical errors go to stderr as `<file>: error: …`, exit 1, no `.tok` written.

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
  SRC["NAME.b + #include'd .h"] --> CLI["bc.py --tok"]
  CLI --> PRE["token-mode preprocessing<br/>(defines, includes, #link/#code/#heap/#codelimit,<br/>file + line of every line)"]
  PRE --> LEX["lexer + .TOK writer"]
  LEX --> TOK["NAME.tok"]
  TOK --> DEC["decoder (tests; later #106 e2e)"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as bc.py --tok ls.b
  participant P as token-mode preprocessing
  participant W as .TOK writer
  U->>P: ls.b (main file dir = include dir)
  P->>W: per source line: (file, texted line no., text after #define substitution) or a LINK / ADDR directive
  W->>W: lex text into tokens, intern identifiers, emit FILE/LINE markers on change
  W-->>U: bytes 'T' 01 … 00
  U->>U: write ls.tok next to ls.b
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The format contract is the repo's own design doc,
`docs/analysis/07-self-hosted-compiler.md` section "`.TOK`: token stream (BCC → BCC2)" (table of token bytes, the
`HELLO.B` example). This story turns that design into the implemented, documented format.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Binary operator codes | design doc table: range `40`–`4f` | the same table lists 17 operators | 17 operators don't fit 16 codes | Decision D3: `40`–`4f` in the listed order for the first 16, `!=` = `50`. The design doc table is corrected in the same change; the IR's `BIN`/`BINZ` clash is flagged for #131 |
| `FILE` marker timing | design doc: "written at the start, when an `#include` is entered and when it ends; always followed by a `LINE`" | headers such as `bdioh.h` hold only `#define`s (no tokens); a file ending right after an `#include` has no token to put a `LINE` before | eager markers would break "always followed by a `LINE`" | Decision D4: markers are written lazily, before the next token, only when its file / line differs from the last one written |
| Include rule | issue: "sources include `.h` files" (#126) | programs still write `#include std.b`; `--obj` reads `std.h` for it (C13) | which file a `#include X.b` reads in token mode | Decision D2: token mode follows object mode (C13) |
| File names | design doc example: `FILE 'HELLO.B'` (disc name) | host files are lower case, `helloworld.b` is 10 characters (not 8.3) | what `FILE` holds on the host | Decision D5: the base name as opened, upper-cased; no 8.3 check |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` `main()` | CLI: argparse options, output file naming, summary line via `bc_log.info` | Change: add `--tok` |
| `src/bc/bc.py` `preprocess()`, `parse_define`, `apply_defines`, `IDENTIFIER`, object-mode `#include` rule | today's preprocessing; token mode must apply the **same** rules (define substitution, `#link` validation, object-mode include, `#code`/`#heap`/`#codelimit` parsing) while keeping file + line per line | Reference / reuse; refactor only if needed to share, never copy the rules (`bc_dbg.py`'s stale `preprocess()` copy shows why) |
| new `src/bc/bc_tok.py` (name is a suggestion) | lexer, `.TOK` encoder, `.TOK` decoder, token-code constants | New |
| `src/bc/bc_log.py` | the only output channel (errors `<file>: error: …`, exit 1 by the caller) | Reference |
| `src/bc/bc_grammar.py` | the language's lexical rules the lexer must agree with: identifiers (letter first, then letters/digits/`_`), decimal `[1-9][0-9]*|0`, hex `0x…`, `'c'`, `"…"` without escapes, operators, `<-`, `***` | Reference |
| `src/bc/tests/` (`bc_obj_include_tests.py`, `bc_define_tests.py` as models) | unittest suite, pattern `*_tests.py`, run from `src/bc` | New test files only |
| `src/bdos/{helloworld,ls,cp,rm,cha,cat,texted}.b`, libraries `src/bdos/{std,stdio,strings,stdmem,bdostls,bdosargs,bdosh,bdioh,bdio,random}.b`, headers `src/bdos/*.h` | the AC's corpus | Reference (read only) |
| `docs/03-compiler.md` | compiler reference; AC2 wants the format here | Change: new section + `Usage` entry |
| `docs/analysis/07-self-hosted-compiler.md` "`.TOK`" | design of the format | Change: `!=` code, lazy markers, host file names (D3–D5) |
| `src/bc/CLAUDE.md` | commands list | Change: add the `--tok` command |
| `docs/specs/memory/design-decisions.md` | standing decisions, compiler ids `C…` (last: C24) | Change: add **C25** for the `.TOK` format rules decided here |
| `.gitignore` | build outputs are ignored (G12) | Change: add `*.tok` |

### 2.4 Key Algorithms & Behaviour

**Token-mode preprocessing (per line of the main file, includes walked recursively):**
*   Lines are numbered per file: host line i (1-based, blank lines counted) is texted line `10 × i`, the numbering
    `ftool importtext` gives a host file (`src/ftool_text.py`, `LINE_STEP = 10`, blank lines stored as one space).
*   Directives, recognised on the stripped line exactly as `preprocess()` does: `#define` (same parse, same redefinition
    warning, last wins), `#link NAME` (same validation; a `LINK` token, first-seen order, each name once per compile like
    `linkNames`), `#include X` (object-mode rule, D2: `X.b` reads `X.h` from the main file's folder and counts as a
    `#link X`, error when `X.h` is missing; any other name is read as given), `#code`/`#heap`/`#codelimit` (same hex parse,
    an `ADDR` token, kind 0/1/2, repeats kept), a line starting `//` is dropped.
*   Every other line gets `#define` substitution exactly as `apply_defines` does, then is lexed. Because the substituted
    text is lexed, a define's value can be any tokens, and the defined name never reaches the stream (no `NEWID` for it).
*   An `#include` of a file already on the include stack is an error (today's `preprocess()` would loop forever).

**Lexer (on substituted text):** blanks/tabs skipped; `//` outside a string or char starts a comment to the end of the
line (`poke8(X, 0xff);//force` occurs in `rm.b`, `cha.b`, `cat.b`); keywords `word byte if else while return asm` only as
whole identifiers; identifiers otherwise (`hi`, `lo` included); numbers: decimal, `0x` hex, `'c'` → `NUM` with the 16-bit
value; strings `"…"` (no escapes) → `STR`, or `STRW` when longer than 255 bytes (D11); operators by longest match (`<-` before `<=`/`<<`/`<`, `&&` before `&`, `||`
before `|`, `!=` before `!`, `***` before `*`). Raw `asm` items need nothing special (`:` + identifier, numbers, commas,
`hi`/`lo` + parentheses). The host-only `asm "…"` text form simply lexes as `asm` + `STR` + `;`.

**Errors** (each `bc_log.error`, exit 1, no `.tok` file left behind): a character that starts no token, an unterminated
string or char literal, a malformed number (e.g. `0x` with no digits, `12ab`) or one above `0xffff`, a string longer than
65535 bytes, an identifier longer than 255 bytes, an `#include` not found or cyclic, a malformed `#define`/`#link`.

**Writer:** `'T'`, version `01`; then tokens; `00` (`EOF`) at the end. Payload integers are 2 bytes **big-endian** (the
doc's example: `LINE 10` = `01 00 0a`, `NUM 0` = `06 00 00`). `len` is one byte. Identifiers are numbered 0, 1, 2… in
order of first appearance across the whole stream (headers included): first appearance `NEWID len text` (counts as a use),
later uses `80+n` for n < 128, `05 n(2)` (`IDW`) for n ≥ 128. Markers (D4): before a token, if its file differs from the
last `FILE` written → `FILE` then `LINE`; else if its line differs from the last `LINE` → `LINE`. `LINK` and `ADDR` are
tokens of their directive's line, so they get markers too. The doc's `HELLO.B` example must come out byte for byte.

**Decoder:** reads a `.tok` back into a token list (kind + value, identifiers resolved to their text by rebuilding the
name table from `NEWID`, as BCC2 will), rejecting a bad header, an unknown byte, a truncated payload or a missing `EOF`.

**Equivalence oracle for the corpus test:** decoding a `.tok` and re-spelling the tokens as B text (one line per `LINE`,
any canonical spacing) must give a program that the existing compiler compiles (object mode) to the same `.obj.basm` as
the original source. This ties the stream to the compiler's real reading of the language without pinning byte dumps.

---

## 3. Key Decisions & Assumptions

*   **D1 — `--tok` only lexes.** `bc --tok f.b` writes `f.tok` next to `f.b` and stops: no parse, no `.basm`, no `.o`. It
    reports only the lexical errors BCC would. It can't be combined with `--obj` or `--btap` (argparse error, exit 2);
    `--verbose` and `--asm-extensions` are accepted (the latter changes `#define` substitution inside `asm "…"` exactly as today).
*   **D2 — object-mode include rule.** In token mode `#include X.b` reads `X.h` and counts as `#link X` (C13), because BCC
    compiles one source to one `.o`, and its `.H` headers are what the BC64 disc holds (#126). The implicit link becomes a
    `LINK` token on the include line, deduplicated with explicit `#link`s (first-seen order), so each `LINK` is one `de` record later.
*   **D3 — operator codes.** `*` `/` `%` `+` `-` `&` `|` `<<` `>>` `<=` `>=` `>` `<` `&&` `||` `=` → `40`…`4f`; `!=` → `50`.
    The design table claims 17 operators in 16 codes; this fixes the TOK numbering with the smallest change and notes in the
    design doc that #131 must lay out the IR `BIN`/`BINZ` codes for 17 operators. **Deviation from the doc, flagged in the PR.**
*   **D4 — lazy `FILE`/`LINE` markers** (see Source Conflict Log). Keeps "always followed by a `LINE`" true and costs no
    bytes for headers that only `#define`. The doc's sentence is corrected.
*   **D5 — `FILE` name** = the base name of the file as opened (the main file as given, headers as resolved), upper-cased,
    1–255 bytes, no 8.3 check. #106's e2e copies a source to an 8.3 name (e.g. `HELLO.B`) before running the oracle.
*   **D6 — line numbers** = 10 × host line (texted numbering of `ftool importtext`), per file; a line number above 65535 is an error.
*   **D7 — the format is a standing decision**: recorded as **C25** in `design-decisions.md` and as the reference section
    in `docs/03-compiler.md` (AC2); `docs/analysis/07` keeps the design rationale and points to the reference.
*   **D8 — corpus** ("library `.b` files" in AC1) = the ten bdos libraries `./buildos` builds: `std stdio strings stdmem
    bdostls bdosargs bdosh bdioh bdio random`, plus the seven programs. The bcc64 sources (`src/bcc64`) are not in the AC.
*   **D9 — no committed `.tok` files.** They are build outputs (G12): ignored via `.gitignore`, generated by the tests in a
    temp folder (copying the source and its headers), never in `src/bdos`.
*   **D10 — Size log skipped**: estimated code-length change of every program is 0 % (≤ 2 %): no code generation changes;
    `code_size.py` is not run and `code_size.csv` is untouched.
*   **D11 — long strings (A1)**: a string literal of 0–255 bytes is `07 len bytes` (`STR`, as designed); one of 256 bytes
    or more is `09 len(2) bytes` (`STRW`, new code `09`, length big-endian). Reason: `src/bdos/texted.b` has a 265-byte
    help string, AC1 requires `texted` to tokenize, and changing `texted.b` would change its generated code (out of scope).
    The common case and the doc's example keep their bytes. A texted line holds at most 80 characters, so BCC itself never
    meets a string over 255 bytes; BCC2 must still read `STRW` because it reads host-made `.tok` files in #106/#107 tests.
*   **Assumption A1** (low stakes, no OQ): identifiers start with a letter, as in `bc_grammar.py`; a `_` that starts a token
    is "a character that starts no token". No corpus source has one outside `#define` names (checked with grep).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Header | `54 01` (`'T'`, version 1) | design doc | `.TOK` module |
| Integer payloads | 2 bytes big-endian | design doc example | `.TOK` module |
| Token codes | as the design table; `!=` = `50` | D3 | `.TOK` module constants, C25, `docs/03-compiler.md` |
| One-byte identifier limit | n < 128 → `80+n`; else `05 n(2)` | design doc | `.TOK` module |
| Strings | `07 len(1)` for 0–255 bytes, `09 len(2)` for 256+ | D11 (A1) | `.TOK` module, C25, `docs/03-compiler.md` |
| ADDR kinds | `#code` 0, `#heap` 1, `#codelimit` 2 | design doc | `.TOK` module |
| Line numbering | 10 × host line, per file | D6 | token-mode preprocessing |
| Output | `<source stem>.tok` beside the source | issue text | `bc.py main()` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `.TOK` writer, decoder and `bc --tok` | — | `High` |
| `T2` | Corpus test: the AC's programs and libraries round-trip | `T1` | `Medium` |
| `T3` | Document the format (`docs/03-compiler.md`, C25, design-doc errata, CLAUDE.md) | `T1` | `Low` |

### T1 — `.TOK` writer, decoder and `bc --tok`

*   **Amended in**: `A1` (long strings, D11)
*   **Goal**: `bc --tok f.b` writes `f.tok` per §2.4 and D1–D6; a decoder reads it back.
*   **Depends on**: —
*   **Complexity**: `High` — it is the byte-exact oracle BCC is measured against; preprocessing must match the compiler's own rules exactly.
*   **Pointers**: `src/bc/bc.py` (`main`, `preprocess`, `parse_define`, `apply_defines`, `IDENTIFIER`), new `src/bc/bc_tok.py`,
    `src/bc/bc_log.py`, `src/bc/bc_grammar.py` (lexical rules), `.gitignore`.
*   **Definition of Done**:
    *   `--tok` in `bc.py` with D1's exclusivity; summary line `bc: f.b -> f.tok` like the other modes; exit 1 + stderr error
        for every error in §2.4 and no `.tok` file written on error.
    *   Token-mode preprocessing reuses the existing define / link / address / include rules (no second copy of a rule);
        the normal and `--obj` compiles are unchanged (their tests stay green, untouched).
    *   Writer and decoder per §2.4 and §3.1; the decoder is importable by tests (and later #106).
    *   `*.tok` added to `.gitignore`.
*   **Tests expected** (unit, new file in `src/bc/tests/`, `*_tests.py`): the doc's `HELLO.B` example byte for byte (bytes
    pinned in the test, not read from the doc); each keyword, punctuation and operator code incl. `!=` = `50` and longest-match
    pairs (`<-`/`<`, `&&`/`&`, `***`/`*`); `NUM` from decimal, hex and `'c'`; `STR` at 255 bytes and `STRW` at 256 bytes (both decode back); interning (`NEWID` once, `80+n`, `IDW` at
    n = 128 and above); `#define` replaced by its value's tokens (name gets no `NEWID`); `//` lines and trailing `//` comments
    dropped; `FILE`/`LINE` markers when entering and leaving an include, lazily (a defines-only header writes no `FILE`),
    line numbers 10 × host line with blank lines counted; `LINK` from `#link` and from `#include X.b` (deduplicated);
    `ADDR` kinds 0/1/2; every error case; CLI: output name, exit codes, `--tok` with `--obj` rejected; decoder round-trip
    and its rejections (bad header, unknown byte, truncated, no `EOF`).
*   **Tests to modify**: None.

### T2 — Corpus test: the AC's programs and libraries round-trip

*   **Goal**: AC1 — `.tok` files for `helloworld`, `ls`, `cp`, `rm`, `cha`, `cat`, `texted` and the ten libraries (D8) are
    generated and decoded back to tokens by the tests.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/*.b`, `src/bdos/*.h`, T1's decoder, the compiler's object mode (`preprocess(..., obj=True)`,
    `program.parse`, `compile(..., obj=True)` or the CLI), `src/bc/tests/bc_obj_include_tests.py` for temp-dir patterns.
*   **Definition of Done**: one new test module that, for each of the 17 sources, runs `bc --tok` on a temp copy (source +
    headers, D9), decodes the result and checks: header and final `EOF`; the first token is `FILE` with the source's name
    followed by `LINE`; every `LINE` value is a multiple of 10 that exists in its file; every `FILE` names the main file or
    a header it includes; and the equivalence oracle of §2.4 (re-spelled tokens compile in object mode to the same
    `.obj.basm` as the original). Runs in the compiler suite (`run_tests.py --group unit`), within a few seconds per file.
*   **Tests expected**: the module above (one subTest per source so a failure names the file). No counts of sources pinned
    as a separate assertion (owner rule: no count-pin tests); the list of 17 names is the test's input, not an assertion.
*   **Tests to modify**: None.

### T3 — Document the format

*   **Amended in**: `A1` (document `STRW`, D11)
*   **Goal**: AC2 — the format is documented in `docs/03-compiler.md`, and every other doc agrees with it.
*   **Depends on**: `T1` (document what was built).
*   **Complexity**: `Low`
*   **Pointers**: `docs/03-compiler.md` (`## Usage`, a new `## Token stream: bc --tok` section near `## Object mode: bc --obj`),
    `docs/analysis/07-self-hosted-compiler.md` "`.TOK`" section, `docs/specs/memory/design-decisions.md` (append **C25**),
    `src/bc/CLAUDE.md` (Commands; one line in "How it works" on token mode).
*   **Definition of Done**: `docs/03-compiler.md` has the full token table (codes incl. `!=` = `50` and `STRW` = `09`, D11), header, big-endian
    payloads, interning, marker rule (D4), line numbering (D6), `FILE` names (D5), include/link rule (D2), the errors, the
    `HELLO` example and the CLI; `07-…` corrects the operator range and the marker sentence, adds `STRW`, notes the IR operator-count
    issue for #131 and links to the reference; C25 records D2–D6 and D11 with #130; `CLAUDE.md` lists the command. No test reads
    any doc (owner rule).
*   **Tests expected**: none (docs only).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit tests**: `cd src/bc && python3 -m unittest discover -s tests -t . -p "*_tests.py"` — all green.
*   **Dev loop**: `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Before the PR**: the full `python3 run_tests.py < /dev/null` once (owner rule).
*   **Observable behaviour**: `cd src && python3 bc/bc.py --tok bdos/ls.b` → `bdos/ls.tok` exists, starts `54 01 02`, ends
    `00`; `git status` shows it ignored; `python3 bc/bc.py --obj bdos/ls.b` output unchanged versus master.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal; the format is the repo's own design doc |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low stakes (grep-checked), no OQ needed |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggle, no infra |

**Self-review note**: The design doc had two defects found while planning (17 operators in 16 codes; eager `FILE`
markers that can't always be followed by a `LINE`); D3 and D4 fix them and the PR must flag D3 as a deviation from the
doc. Take extra care that token-mode preprocessing shares the compiler's rules (define substitution quirks: char literals,
strings, the `asm "…"` exception) rather than re-implementing them, and that `FILE`/`LINE` follow D4 exactly — #106 will
be compared byte for byte against this.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | T1: contradiction — `STR` length is one byte and >255 is an error, but `texted.b` (AC1) has a 265-byte string | accepted — verified: `src/bdos/texted.b` help `printf`, the only string over 255 bytes in `src/bdos`; AC1 must not be weakened and editing `texted.b` changes codegen | D11 added (`STRW` = `09 len(2) bytes` for 256+ bytes); §2.4 lexer/errors, §3.1 row; T1 and T3 amended |
