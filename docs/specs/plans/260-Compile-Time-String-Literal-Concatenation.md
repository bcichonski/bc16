# Compile-Time String Literal Concatenation (both `bc` and BCC) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

**Owner decisions (2026-12-08, in session, resolving the draft's OQ-1 / OQ-2):**
- "lets do it c style so adjacent "" "" are concatenated": the syntax is **adjacent literals** (the issue's option 2),
  not the `..` the draft recommended.
- "yes we support up to 254 characters": **D17 stays**, so a joined literal is at most 254 bytes. The `STRW` clause of
  AC 2 is moot, a deviation the owner accepted.

---

## 1. Problem Statement

*   **Context**: TextEd lines hold at most 80 characters (D16, #257), and BC64 RDR caps lines at 80 (`RDR_MAXLINE`).
    A B string literal must sit on one line. B has no escapes, no line continuation and no concatenation, and adjacent
    literals are a syntax error in the host grammar today. The lookup-table literals in `src/bcc64/basm.b`, `basm2.b`
    and `bcc3.b` sit on source lines of 223–293 characters, so they cannot be reflowed to 80 characters. #108 (D17)
    already split the old 707-character tables into literals of at most 254 bytes. The issue text predates that split.
*   **Goal**: a **compile-time** join in C style. Two or more string literals written next to each other (blanks
    and/or a line break between them) form one literal. That literal goes to the data segment exactly as if it had
    been written once, with no run-time cost and byte-identical output. Both B compilers (host `bc`, BC64 BCC) accept
    it the same way.
*   **In scope**:
    *   host `bc` in every mode (flat, `--obj`, `--ir`, `--tok`);
    *   BCC (`src/bcc64/bcc.b`), the pass-1 lexer;
    *   the errors;
    *   the docs (`docs/03-compiler.md`, `docs/06-bcc64.md`, a design decision).
*   **Out of scope**:
    *   reflowing the tables in `basm.b`, `basm2.b` and `bcc3.b` (#257 does that next);
    *   joins inside the host-only `asm "…"` text form in the host grammar;
    *   lifting the 254-byte limit (owner: no);
    *   BCC2 and BCC3, which do not change because the `.TOK` stream carries a joined literal as one `STR`.

### 1.1 Technical Summary

*   **Touched projects**:
    *   `src/bc`: `bc_grammar.py` for flat, obj and ir; `bc_tok.py` and `bc.py tokenize` for `--tok`.
    *   `src/bcc64`: `bcc.b`, `bcc.h`.
    *   Docs.
*   **New patterns**: the lexer joins the pieces before anything is written. No new token, no token code, and the
    `.TOK` format (C25), BCC2, BCC3 and the IR are unchanged.
*   **Infrastructure changes**: BCC gets a join buffer of at most 255 bytes plus a little state in its data area, which
    changes the `bcc.h` memory map.
*   **End-state observable behaviour**:
    - `P <- "abc  "` followed by a new line with `"def";` compiles to the same bytes as `P <- "abc  def";`, in `bc`
      (every mode) and in the BC64 chain (BCC → BCC2 → BCC3).
    - `bcc` and `bc --tok` write identical `.TOK` files for it.
    - A string literal written next to an identifier, a number or a character literal is a compile error,
      `only string literals can be joined`.
    - A joined literal over 254 bytes gives the existing error `string longer than 254 bytes`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| host compiler `src/bc` (grammar, `--tok`) | bcichonski |
| BC64 compiler pass 1 BCC (`src/bcc64/bcc.b`) | bcichonski |
| BCC2 / BCC3 (unchanged, read `STR`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  SRC[".b source<br/>&quot;a&quot; &quot;b&quot;"] --> PREh["bc.py preprocess / tokenize<br/>(#define substituted first)"]
  PREh --> G["bc_grammar: joined conststring<br/>(flat / --obj / --ir)"]
  PREh --> T["bc_tok.lex + join pass<br/>(--tok)"]
  T --> TOK[".TOK: one STR"]
  SRC --> PRE64["PRE (BC64) #define substitution"]
  PRE64 --> BCC["BCC lexer + join buffer"]
  BCC --> TOK64[".TOK: one STR (byte-identical)"]
  TOK64 --> BCC2["BCC2 (unchanged)"] --> BCC3["BCC3 (unchanged)"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant L as lexer (bc_tok / BCC)
  participant J as pending literal
  participant W as token writer
  L->>J: STR "abc  " (line 10): hold it, do not write yet
  L->>J: next line, first token STR "def": append (no marker for line 20 yet)
  L->>J: next token ";" is not a string
  J->>W: one STR "abc  def" (under the LINE 10 marker)
  L->>W: LINE 20, ";"
```

### 2.2 External Contracts & Evidence

N/A: this is an Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Joined length ≥ 256 → `STRW` | Issue AC 2: "including a joined length of 256 bytes or more (`STRW`)" | D17 (#108): every string literal is at most 254 bytes in `bc`, BCC and BCC3; `bc_ast.MAX_STRING_LITERAL`, `bc_tok.MAX_LITERAL`, `bc_string_limit_tests.py` | A ≥ 256-byte literal cannot exist while D17 holds | **Owner, 2026-12-08: keep 254.** A joined literal over 254 bytes is `string longer than 254 bytes` in both compilers. AC 2's `STRW` clause is moot, an owner-accepted **deviation from AC 2** that goes in the PR. The other AC 2 parts are kept and tested up to exactly 254 bytes |
| Syntax | Issue: "owner to pick", options 1 (`..`) and 2 (adjacent) | Draft plan recommended `..` | — | **Owner: option 2, C-style adjacent literals** |
| "Joining a non-literal is a compile error" (AC 3) with adjacency | Issue: "joining a string and anything else is a compile error with a clear message" | With adjacency there is no join operator. A non-literal "joined" to a literal is one written next to it with no operator between | Needs a concrete definition | §2.4 *Errors* defines it: a string literal directly next to an identifier, a number or a character literal (either order) gives `only string literals can be joined` in both compilers |
| Issue's example sizes | 707 chars (`basm2.b:143`) | Live master: the longest source lines are 293 (`basm2.b`), 283 (`basm.b`), 278 (`bcc3.b`); every literal is ≤ 254 bytes since #108 | Stale numbers only | Informational |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_grammar.py` (`quotedstr`, `conststring`, `binop`, `expression_term`) | Parsy grammar for flat, `--obj` and `--ir`. `conststring` becomes one or more `quotedstr` pieces. Between two pieces there are blanks and at most one line break (the D14 shape), and the pieces map to one `EXPRESSION_CONST_STR`. A literal directly next to an identifier, number or char literal must give the clear error, not a generic parse failure | Change |
| `src/bc/bc_ast.py` (`EXPRESSION_CONST_STR`, `MAX_STRING_LITERAL`) | Receives the joined value, so the 254 check applies to the joined length unchanged. May hold the error node or message | Reference / small change |
| `src/bc/bc_tok.py` (`lex`, docstring) | Lexes per line, so it cannot see a join across lines by itself. The join and its length check (`MAX_LITERAL`) happen over the item list in `tokenize`, or in a helper in `bc_tok` that `tokenize` calls. `encode`/`decode` are unchanged | Change |
| `src/bc/bc.py` (`tokenize`) | Joins consecutive `STR` items across lines into one, keeping the first piece's (file, line). Checks the joined length (> 254 → error) and the adjacency errors (§2.4). Reports with the existing `fail(path, number, …)` format | Change |
| `src/bc/bc.py` (`preprocess`, flat path) | Check that #define substitution happens before parsing, so `#define T "x"` then `T "y"` joins. No change is expected | Reference |
| `src/bcc64/bcc.b` (`bcc_line`, `bcc_mark`, `bcc_pass`, `bcc_fail`) | BCC lexes each expanded line and writes each token at once. It needs a pending literal: a join buffer, a "pending" flag and the pending literal's marker state, kept across `bcc_line` calls. A `STR` is held, not written. A following `STR` appends to it, even on a later line, without a marker. Anything else (another token, a LINK/ADDR event, end of input) first writes the pending `STR`, then is handled as today. Also: the length check (> 254 → error) and the adjacency error | Change |
| `src/bcc64/bcc.h` | Memory-map comment and `#define`s for the join buffer and state. `BCC_VARSEND` grows so `main` zeroes them, and the stack-room note is updated | Change |
| `src/bcc64/pre.b` / `rdr.b` | `#define` substitution and line reading. No change is expected | Reference |
| `src/bcc64/bcc2.b`, `bcc3.b` | They read `STR`/`STRW` and must stay untouched | Reference |
| `src/bc/tests/` | New unit tests | New |
| `src/tests/e2e_bcc_corpus_lib.py` (`host_tok`, `run_bcc`, `check_identity`) | The existing host/BCC parity helpers to reuse | Reference |
| `src/tests/test_e2e_bcc64_bcc_errors.py` | The pattern for BCC error cases. New cases go into a **new** module | Reference |
| `src/tests/e2e_areas.py` | Register the new e2e module (area `bcc64`) | Change |
| `docs/03-compiler.md` | Literals (joined-literal paragraph near the D17 bullet), the line-break paragraph under Operators, Token stream notes (a joined literal is one `STR`), errors | Change |
| `docs/06-bcc64.md` | BCC lexer description, memory map, errors. The D17 note says BCC "cannot receive" a long string and becomes wrong: BCC now checks joined literals | Change |
| `docs/specs/memory/design-decisions.md` | New decision **C30**. The last C id is C29 | Change |
| `src/bcc64/CLAUDE.md`, `src/bc/CLAUDE.md` | Update them only if they describe the lexer token set or the BCC memory map | Check |

### 2.4 Key Algorithms & Behaviour

**Join rule (both compilers, all modes).**
- Two or more string literals with nothing but blanks (and line breaks, see below) between them form one *joined
  literal*.
- Its value is the concatenation of the pieces' bytes. It is one literal everywhere downstream:
  - one data entry with one `0x00` terminator;
  - one `STR` token;
  - the expression's value is its address.
- The join is lexical, so it binds tighter than every operator: `"ab" "cd" + 1` is `("abcd") + 1`.
- Empty pieces (`"" "x"`) are legal and contribute nothing.
- `#define` values are substituted before lexing in both compilers, so a piece may come from a define: `T "x"` with
  `T` defined as `"abc"`.

**Line breaks.**
- A string literal may be followed by a line break and blanks when the next line continues with another string
  literal. This mirrors D14.
- **Every path accepts the same thing (A1, owner):** host grammar mode (flat, obj, ir), `bc --tok` and BCC all allow
  any number of lines that give no tokens between two pieces: blank lines, comment-only lines, and directive lines
  that give no item or event, such as `#define`. A comment after a piece on the same line is allowed too. A source
  that joins in one compiler joins in the other. (The D14 rule for binary operators is unchanged; only joins get
  this leniency.)
- A LINK/ADDR item or event (`#link`, `#include X.b`, `#code`/`#heap`/`#codelimit`) ends a pending literal: it is
  written first, then the item. Host tokenize and BCC must agree.

**Markers (`--tok` and BCC parity).**
- The joined `STR` carries the file and line of its **first** piece.
- No LINE (or FILE) marker is written for a continuation piece.
- The first token after the joined literal gets the marker of its own line under the usual lazy-marker rule (C25).
  So `P <- "a"` on line 10 and `"b";` on line 20 give `LINE 10, P, <-, STR "ab", LINE 20, ;`.
- In BCC this means a pending literal is written **before** the marker of the token that ends it.

**Errors (decision lock §3.1).**
- A string literal directly next to an identifier, a number or a character literal (either order, blanks or a line
  break between, no operator or punctuation) gives `only string literals can be joined`:
  - host `--tok`: `<path>, line <n>: only string literals can be joined`, exit 1, no output file;
  - host flat, obj and ir: the compiler's usual error output with that text, exit 1, no output file;
  - BCC: `NAME.EXT:line: error: only string literals can be joined`, no `.TOK` left.
- A keyword next to a literal is not this error. `return "a";` is valid, and `asm "x"` is the host-only text form,
  which is left to the existing rules.
- `)` next to a literal is a plain syntax error as today, not this error, so the check stays small.
- A joined literal of more than 254 bytes gives the existing text `string longer than 254 bytes`:
  - host: in every mode, as today;
  - BCC: a new check, with BCC's diagnostic format.
- The line reported is the line where the lexer detects the error.

**Limits.**
- A joined literal of exactly 254 bytes compiles. At 255 bytes it is the error.
- The BCC join buffer holds at least 255 bytes, so it detects the overflow before writing past the buffer.

---

## 3. Key Decisions & Assumptions

*   **Decision (owner): C-style adjacent literals.** No join operator. The draft recommended `..`, and the owner chose
    C style.
*   **Decision (owner): D17 stays, so a joined literal is at most 254 bytes.** The `STRW` clause of AC 2 is moot, an
    owner-accepted deviation that goes in the PR.
*   **Decision: join in the lexers, not in the parser or the AST.**
    - The `.TOK` stream must be byte-identical between `bc --tok` and BCC (C25/C26), and BCC2 parses tokens. Joining
      before a token is written keeps one `STR`, so no format change and no BCC2/BCC3 change.
    - The host flat path has no separate lexer. There the parsy `conststring` does the same join.
*   **Decision: the joined token carries the first piece's line** (§2.4 Markers), fixed so that both writers agree.
*   **Decision: AC 3's "joining a non-literal" means a string literal written directly next to an identifier, number
    or character literal** (§2.4 Errors). It has one clear message in both compilers.
*   **Decision: the host grammar's `asm "…"` text form does not join.** It is out of the language (B 1.5), and
    nothing needs it.
*   **Decision: no language version bump.** The docs say "B 1.5". The feature is documented as "since #260".
*   **Decision (A2): the size log records BCC.** The A0 estimate below was too low. T2 measured BCC.PRG at 20,836 → 21,393 B (+557 B, +2.7 %), and a measured change over 2 % is recorded (owner rule). T3 records the BCC rows only.
*   **Superseded by A2, the original estimate: size log skipped, estimated code-length change ≤ 2 %.**
    - Host-compiled programs are byte-identical, because no source has adjacent literals yet, so 0 %.
    - BCC.PRG grows by about 200–400 B on 20,836 B, about 1–2 %. BCC2 and BCC3 are unchanged.
    - No `code_size.py --record`, and `src/bc/code_size.csv` stays untouched.
    - BCC must still end below `#heap 0xc800`. The build asserts it.
*   **Assumption (low stakes):** the CPU stack keeps enough room. BCC has 1,712 B above `BCC_VARSEND` today, so about
    1,450 B remain after ~260 B. The agent may place the buffer elsewhere in BCC's data area, for example in the spare
    part of `BCC_TABLE`, which the corpus uses only 4,152 of 5,120 B of. It must keep the memory-map comment accurate.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Join syntax | adjacent string literals (C style) | owner | `bc_grammar.py`, `bc.py tokenize`/`bc_tok.py`, `bcc.b` |
| Token code | none new: a joined literal is one `STR` | format unchanged | — |
| Max joined length | 254 bytes (D17) | owner | `bc_ast.MAX_STRING_LITERAL`, `bc_tok.MAX_LITERAL`, BCC check |
| Non-literal join error text | `only string literals can be joined` | AC 3, clear message | both compilers |
| Over-length error text | `string longer than 254 bytes` (existing) | D17 consistency | both compilers |
| Line of a joined token | line of its first piece | §2.4 Markers | `bc.py tokenize`, `bcc.b` |
| Line break between pieces | any number of token-less lines (blank, comment-only, token-less directive), in **every** path | A1, owner: consistent across compilers | grammar / tokenize / BCC |
| Decision id | C30 | next free C id | `docs/specs/memory/design-decisions.md` |

### 3.2 Open Questions

No open questions. OQ-1 (syntax) and OQ-2 (D17) were resolved by the owner on 2026-12-08 (see the top of the plan).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host `bc`: adjacent-literal join in the grammar (flat/obj/ir) and in `--tok` | — | `Medium` |
| `T2` | BCC: adjacent-literal join with a join buffer, byte-identical `.TOK` | `T1` | `High` |
| `T3` | Docs and design decision C30 | `T1`, `T2` | `Low` |

### T1 — Host `bc`: adjacent-literal join in every mode

*   **Amended in**: `A1`.
*   **Goal**: `bc` joins adjacent string literals in flat, `--obj`, `--ir` and `--tok` mode, with output identical to
    the one-literal form. It rejects non-literal joins and over-length joins with the locked texts.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bc/bc_grammar.py`, `src/bc/bc_tok.py`, `src/bc/bc.py` (`tokenize`, `preprocess`),
    `src/bc/bc_ast.py` (`EXPRESSION_CONST_STR`), tests in `src/bc/tests/`. The existing models are
    `bc_line_break_tests.py` (D14), `bc_string_limit_tests.py` (every-mode check) and `bc_tok_tests.py`.
*   **Definition of Done**:
    *   A literal written as N adjacent pieces, on one line or split between pieces across lines, compiles to output
        byte-identical to the one-literal form:
        - flat: `.basm`;
        - `--obj`: `.obj.basm`;
        - `--ir`: `.ir`;
        - `--tok`: the decoded token list equals the one-literal form's, apart from the LINE markers of tokens after
          a line break.
    *   It works for a 254-byte joined literal, for a piece from `#define`, for empty pieces, and as a call argument
        (`f("a" "b", x)`).
    *   `--tok`: the joined `STR` carries its first piece's (file, line), and the next token's marker follows the C25
        lazy rule (§2.4). A LINK/ADDR item between two literals ends the join.
    *   A literal next to an identifier, a number or a char literal (either order, same line or across one line
        break) exits 1 with `only string literals can be joined` and writes no output file, in every mode.
    *   A 255-byte joined literal gives `string longer than 254 bytes` in every mode, with no output.
    *   (A1) In every mode, the pieces may be separated by any number of blank lines, comment-only lines and
        `#define` lines, and a piece may be followed by a `// comment` on its line. All modes join the same sources.
        The D14 operator rule itself is unchanged.
    *   All existing `src/bc` tests still pass. Run `python3 run_tests.py --group unit`.
*   **Tests expected**: unit tests in a new module such as `src/bc/tests/bc_string_join_tests.py`, covering:
    - each mode's byte identity, joined against one literal;
    - the 254 and 255 boundaries;
    - `#define` pieces;
    - every error case;
    - the `--tok` marker placement for a two-line join;
    - (A1) blank, comment-only and `#define` lines between pieces, in every mode.

    Tests stay silent (G11). Do not pin docs text.
*   **Tests to modify**: None.

### T2 — BCC: adjacent-literal join, byte-identical `.TOK`

*   **Goal**: BCC.PRG on the BC64 joins adjacent literals and writes the same `.TOK` bytes as `bc --tok` (T1). It
    rejects non-literal and over-length joins with BCC's diagnostic format and leaves no `.TOK`.
*   **Depends on**: `T1`, the oracle.
*   **Complexity**: `High`.
    - The pending literal crosses `bcc_line` calls.
    - Writing markers late has to match `bc --tok` byte for byte.
    - It is B code on the BC64 under a tight memory map, where a mistake corrupts every `.TOK`.
*   **Pointers**: `src/bcc64/bcc.b` (`bcc_line`, `bcc_mark`, `bcc_pass`, `bcc_fail`), `src/bcc64/bcc.h` (memory
    map, `BCC_VARSEND`). For tests, `src/tests/e2e_bcc_corpus_lib.py` (`host_tok`, `run_bcc`),
    `src/tests/test_e2e_bcc64_bcc_errors.py` (pattern only) and `src/tests/e2e_areas.py`. The build steps are in
    `src/bcc64/CLAUDE.md` / `docs/06-bcc64.md`; build outputs are not tracked.
*   **Definition of Done**:
    *   Adjacent literals give a `.TOK` byte-identical to `bc --tok` for the same source, both on one line and across
        lines with blank or comment lines in between. This includes a 254-byte joined literal, which needs at least
        4 pieces because of the 80-character lines, a piece from `#define`, several joins in one file, a join that is
        the last token before a `#link`, and one at the end of the file.
    *   BCC prints `NAME.EXT:line: error: only string literals can be joined` (literal next to an identifier, a number
        or a char literal, either order) and leaves no `.TOK`.
    *   A joined literal over 254 bytes gives `NAME.EXT:line: error: string longer than 254 bytes` and no `.TOK`.
    *   The join buffer is in the `bcc.h` memory-map comment and its `#define`s, and `main` zeroes the join state.
    *   BCC.PRG still builds below `#heap 0xc800`, and the existing BCC corpus parity and error e2e tests still pass.
    *   Rebuild what the e2e tests need. Run `python3 run_tests.py --group unit` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the new e2e module alone.
*   **Tests expected**: a **new** e2e module, e.g. `src/tests/test_e2e_bcc64_bcc_join.py`, registered in
    `src/tests/e2e_areas.py`. It runs as few BC64 sessions as possible:
    - parity cases against `host_tok`;
    - error cases with "no `.TOK` left".

    Mark it slow if it runs over the quick-tier budget. Do not add it to `HAPPY`. Tests stay silent (G11).
*   **Tests to modify**: None.

### T3 — Docs and decision C30

*   **Amended in**: `A2`.
*   **Goal**: the syntax, the line-break rule, the errors and the BCC side are documented. AC 1.
*   **Depends on**: `T1`, `T2`, so the docs describe the final behaviour and texts.
*   **Complexity**: `Low`.
*   **Pointers**: see §2.3, the docs rows.
*   **Definition of Done**:
    *   `docs/03-compiler.md` and `docs/06-bcc64.md` state:
        - adjacent literals join, with an example table split over lines;
        - one literal, the same bytes, no run-time cost;
        - `#define` pieces;
        - the line-break rule, the same in every path (A1), as in §2.4;
        - both error texts;
        - the 254 limit on the joined length;
        - the first-piece line rule for `.TOK`;
        - BCC's join buffer in the memory map.
    *   The outdated "BCC cannot receive a longer string" wording is fixed.
    *   C30 in `docs/specs/memory/design-decisions.md` records the owner's choices (C style, D17 kept) and "join in
        the lexers".
    *   No test pins doc text.
    *   (A2) Size log: build the pipeline and run `python3 scripts/code_size.py --record`.
        - Keep **only** this story's rows in `src/bc/code_size.csv`: `bcc64/bcc` and its `prg/` row, if there is
          one. Host-compiled programs must be unchanged.
        - Master's CSV may carry pre-existing drift from other stories. To check it, compare a
          `git archive origin/master` build with master's CSV (`--check --root <dir> --csv <master csv>`), then drop
          every appended row that is not the story's own.
        - Do not rewrite earlier rows.
        - Put the BCC size before and after in `docs/06-bcc64.md` where it lists program sizes, if it does.
*   **Tests expected**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit`, all green.
*   **Affected e2e**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the new BCC join
    module.
*   **Full suite, once before the PR (AC 5)**: `python3 run_tests.py < /dev/null` from the repo root.
*   **Observable behaviour**:
    - `bc`, `bc --obj`, `bc --ir` and `bc --tok` on a two-line joined literal give output equal to the one-literal
      twin.
    - `bcc b:t` on the BC64 writes the same `T.TOK` as `bc --tok t.b`.
    - `"a" x` prints `only string literals can be joined`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | The single assumption (stack room) is low stakes, with a fallback given |
| No unresolved Open Questions (for `FINAL`) | Yes | OQ-1 and OQ-2 were resolved by the owner |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 depends on T1 (oracle), T3 on both |
| Required infra reflected | N/A | No toggle and no Service Bus |

**Self-review note.**
- The main risk is `.TOK` parity across a line break. BCC writes the lazy LINE marker when a line's first token
  appears. With a pending literal it must write the pending `STR` before that marker, or append without one when the
  token is another literal. `bc --tok` must place markers the same way, so T2 should build its e2e cases with two-
  and three-line joins and blank or comment lines between the pieces.
- The host grammar must produce the clear error for a literal next to an identifier, number or char literal, rather
  than parsy's generic message.
- The `STRW` clause of AC 2 is moot by the owner's decision.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 (owner, 2026-12-08) | contradiction: host grammar allowed one line break between pieces, while the token path and BCC allowed blank and comment lines | accepted: "it need to be consistent, make host compiler more forgiving" | §2.4 Line breaks, §3.1 row, T1 DoD and tests amended (Amended in A1), T3 docs wording |
