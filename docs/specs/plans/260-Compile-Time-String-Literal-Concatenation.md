# Compile-Time String Literal Concatenation (both `bc` and BCC) Plan

**Plan Status**: `DRAFT - BLOCKED`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4 Task Breakdown.

**Why blocked.** The issue leaves the syntax to the owner ("Syntax (owner to pick)"). Under the owner rule from #209, a
story with an owner decision stops after the plan for review. Two open questions remain:
- **OQ-1** asks for the syntax. The recommendation is option 1, the `..` operator.
- **OQ-2** asks whether the 254-byte literal limit (D17, #108) still holds. The recommendation is to keep it, which
  makes the issue's `STRW` criterion moot.

Everything below is written for the two recommendations. If the owner confirms both, the plan can be set to `FINAL`
without other edits.

---

## 1. Problem Statement

*   **Context**: TextEd lines hold at most 80 characters (D16, #257), and BC64 RDR caps lines at 80 (`RDR_MAXLINE`).
    A B string literal must sit on one line. B has no escapes, no line continuation and no concatenation, and adjacent
    literals are a syntax error in the host grammar. The lookup-table literals in `src/bcc64/basm.b`, `basm2.b` and
    `bcc3.b` are 223–293 characters per source line, so they cannot be reflowed to 80 characters without changing the
    code that reads them. #108 (D17) already split the old 707-character tables into literals of at most 254 bytes.
    The issue text predates that split.
*   **Goal**: a **compile-time** join. Several string-literal pieces form one literal, written to the data segment
    exactly as if it had been written as one literal. There is no run-time cost and the output is byte-identical.
    Both B compilers (host `bc`, BC64 BCC) accept the join the same way, and it works across a line break.
*   **In scope**:
    *   host `bc` in every mode: flat, `--obj`, `--ir`, `--tok`;
    *   BCC (`src/bcc64/bcc.b`), the pass-1 lexer;
    *   the errors;
    *   the docs (`docs/03-compiler.md`, `docs/06-bcc64.md`, a design decision).
*   **Out of scope**:
    *   reflowing the tables in `basm.b`, `basm2.b` and `bcc3.b` (#257 does that next with this feature);
    *   joins inside the host-only `asm "…"` text form;
    *   lifting the 254-byte limit (see OQ-2);
    *   BCC2 and BCC3, which do not change because the `.TOK` stream already carries a joined literal as one `STR`.

### 1.1 Technical Summary

*   **Touched projects**:
    *   `src/bc`: `bc_grammar.py` for the flat, obj and ir modes; `bc_tok.py` and `bc.py tokenize` for `--tok`.
    *   `src/bcc64`: `bcc.b`, `bcc.h`.
    *   Docs.
*   **New patterns**: a new lexeme `..` that has **no token code**. Both lexers join the pieces before anything is
    written, so the `.TOK` format (C25), BCC2, BCC3 and the IR are unchanged.
*   **Infrastructure changes**: BCC gets a join buffer of at most 255 bytes in its data area, which changes the
    `bcc.h` memory map. Nothing else changes.
*   **End-state observable behaviour**: `P <- "abc  " ..` followed by a new line with `"def";` compiles to the same
    bytes as `P <- "abc  def";` in `bc` (every mode) and in the BC64 chain (BCC → BCC2 → BCC3). `bcc` and `bc --tok`
    write identical `.TOK` files for it. A `..` next to anything other than a string literal is a compile error
    `'..' joins string literals only`. A joined literal of more than 254 bytes gives the existing error
    `string longer than 254 bytes`.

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
  SRC[".b source<br/>&quot;a&quot; .. &quot;b&quot;"] --> PREh["bc.py preprocess / tokenize<br/>(#define substituted first)"]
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
  participant J as join state
  participant W as token writer
  L->>J: STR "abc  " followed by ".." on the same line
  J->>J: start joined literal (line = line of first piece)
  L->>J: end of line, next line: STR "def"
  J->>J: append; no ".." after it
  J->>W: one STR "abc  def" (LINE marker of the first piece)
  L->>W: ";" (LINE marker of its own line)
```

### 2.2 External Contracts & Evidence

N/A: this is an Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Joined length ≥ 256 → `STRW` | Issue AC 2: "including a joined length of 256 bytes or more (`STRW`)" | D17 (#108, merged 2026-12-08): every string literal is at most 254 bytes in `bc`, BCC and BCC3; `bc_ast.MAX_STRING_LITERAL`, `bc_tok.MAX_LITERAL`; `src/bc/tests/bc_string_limit_tests.py` pins 255 as an error in every mode | The issue predates D17 (it cites the 707-char table that #108 split). A ≥ 256-byte literal cannot exist while D17 holds | **OQ-2**, recommended: keep D17. A joined literal over 254 bytes is `string longer than 254 bytes` in both compilers. AC 2's `STRW` clause is then moot, and that is a **deviation from AC 2** to be listed in the PR. The other AC 2 parts (N pieces = one literal, byte-identical, both compilers) are kept, tested up to exactly 254 bytes |
| Syntax | Issue: "owner to pick", options 1 (`..`) and 2 (adjacent) | — | Owner decision | **OQ-1**, recommended: option 1 `..` (rationale in §3) |
| Issue's example sizes | Issue: `basm2.b:143`/`:365` 707 chars, `basm.b` 292 | Live master: the longest source lines are `basm2.b` 293, `basm.b` 283, `bcc3.b` 278, all ≤ 254-byte literals since #108 | Stale numbers only | Informational. #257 reflows the ≤ 254-byte literals into ≤ 80-char pieces |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_grammar.py` (`quotedstr`, `conststring`, `binop`, `expression_term`) | Parsy grammar for flat, `--obj` and `--ir`. `conststring` becomes one or more `quotedstr` pieces separated by `..`, with an optional single line break after `..` (the D14 rule of `binop`). A `..` that has a non-literal on either side must produce the clear error, not a generic parse failure | Change |
| `src/bc/bc_ast.py` (`EXPRESSION_CONST_STR`, `MAX_STRING_LITERAL`) | Receives the already-joined value, so the 254 check applies to the joined length unchanged. May hold the error node or message for a bad `..` if the grammar maps one | Reference / small change |
| `src/bc/bc_tok.py` (`lex`, `SYMBOLS`, docstring) | Lexes `..` (`.` alone still starts no token). The joined `STR` is checked against `MAX_LITERAL` after joining. `encode`/`decode` are unchanged because `..` never reaches the stream | Change |
| `src/bc/bc.py` (`tokenize`) | The join crosses lines, so it runs over the item list (file, line, token): `STR (.. STR)*` becomes one `STR` that keeps the first piece's (file, line). A `..` next to a non-`STR`, a LINK/ADDR item or the end of input is the error, reported with the file and line where it is detected | Change |
| `src/bc/bc.py` (`preprocess`, flat path) | Check that #define substitution happens before parsing, so `#define T "x"` then `T .. "y"` works. No change is expected | Reference |
| `src/bcc64/bcc.b` (`bcc_line`, `bcc_mark`, `bcc_symbol`, `bcc_pass`, `bcc_fail`) | BCC lexes each expanded line and writes tokens at once. It needs a join state that lives across `bcc_line` calls: a pending literal in a buffer, the "after `..`" flag, and the deferred marker. The `STR` is written once the join ends (the next token that is not `..`, end of input, or a LINK/ADDR event). It also needs the length check (> 254 → error) and the `..` error | Change |
| `src/bcc64/bcc.h` | Memory-map comment and `#define`s for the join buffer and its state bytes. `BCC_VARSEND` grows so `main` zeroes them | Change |
| `src/bcc64/pre.b` / `rdr.b` | `#define` substitution and line reading. No change is expected | Reference |
| `src/bcc64/bcc2.b`, `bcc3.b` | They read `STR`/`STRW` and must stay untouched | Reference |
| `src/bc/tests/` | New unit tests: grammar join in every mode, tok join and parity of markers, errors, `#define`, the 254 boundary | New |
| `src/tests/e2e_bcc_corpus_lib.py` (`host_tok`, `run_bcc`, `check_identity`) | The existing host/BCC parity helpers. The new BCC e2e test reuses them | Reference |
| `src/tests/test_e2e_bcc64_bcc_errors.py` | The pattern for BCC error cases (`FILE.EXT:line: error: text`, no `.TOK` left). The new BCC error cases go into a **new** module | Reference |
| `docs/03-compiler.md` (Literals, Operators line-break paragraph, Token stream `STR`/`STRW` notes, error list) | Syntax, line-break rule, errors | Change |
| `docs/06-bcc64.md` (BCC section, memory map) | BCC's join, the buffer, the errors | Change |
| `docs/specs/memory/design-decisions.md` | New decision **C30**. The last C id is C29 | Change |
| `src/bcc64/CLAUDE.md`, `src/bc/CLAUDE.md` | Update them only if they describe the lexer token set or the BCC memory map | Check |

### 2.4 Key Algorithms & Behaviour

**Join rule (both compilers, all modes).**
- A *joined literal* is a string literal, then one or more times: `..` followed by a string literal. Blanks are
  allowed around `..`.
- Its value is the concatenation of the pieces' bytes, with no separator. It is one literal everywhere downstream:
  - one data entry with one `0x00` terminator;
  - one `STR` token;
  - the expression's value is its address.
- The join is **lexical**. It binds tighter than every operator: `"ab" .. "cd" + 1` is `("abcd") + 1`. That is
  pointer arithmetic on the joined literal, as for any literal today.
- `#define` values are substituted before lexing in both compilers, so a piece may come from a define (`T .. "x"`
  where `T` is `"abc"`). A define whose value itself contains `"a" .. "b"` also works.

**Line breaks.**
- `..` may be followed by a line break and blanks, as a binary operator may (D14). A line break **before** `..`
  is not allowed: a line that starts with `..` is an error.
- In the host grammar mode (flat, obj, ir) exactly the D14 shape is accepted: `..`, optional blanks, at most one line
  break, blanks, then the next piece.
- In the token path (`bc --tok`, BCC) lines without tokens may come between the pieces: blank lines, comment-only
  lines, and directive lines such as `#define`, which give no item or event. This is the same leniency the token path
  already has for D14.
- A directive that gives an item or event (`#link`, `#include X.b`, `#code`/`#heap`/`#codelimit`) between `..` and
  the next piece is the `..` error. Host tokenize and BCC must behave the same here.

**Markers (`--tok` and BCC parity).**
- The joined `STR` token carries the file and line of its **first** piece.
- The first token after the joined literal gets the marker of its own line under the usual lazy-marker rule (C25).
  So `P <- "a" ..` on line 10 and `"b";` on line 20 give `LINE 10, P, <-, STR "ab", LINE 20, ;`.
- BCC must not write a LINE (or FILE) marker for a continuation line before the pending `STR` is written. Both
  writers must produce exactly the same bytes, and the e2e parity test proves it.

**Errors (decision lock §3.1).**
- `..` with a non-literal on either side, a `..` at the start of a line, or a `..` at the end of the input or before
  a LINK/ADDR gives `'..' joins string literals only`:
  - host `--tok`: `<path>, line <n>: '..' joins string literals only` (the `tokenize` `fail` format), exit 1, no
    output file;
  - host flat, obj and ir: the compiler's usual error format with that text, exit 1, no output;
  - BCC: `NAME.EXT:line: error: '..' joins string literals only`, no `.TOK` left.
- A joined literal of more than 254 bytes gives the existing text `string longer than 254 bytes`:
  - host: in every mode, as today for a single literal;
  - BCC: a new check, with BCC's diagnostic format.
- The line reported is the line where the lexer detects the error.
- A single `.` keeps today's error, "character starts no token" in BCC and its `bc_tok` equivalent.

**No-data and limit behaviour.**
- Empty pieces (`"" .. "x"`) are legal and contribute nothing.
- A joined literal of exactly 254 bytes compiles. At 255 bytes it is the error.
- The BCC join buffer holds 255 bytes, so it can detect the overflow before it writes past the buffer.

---

## 3. Key Decisions & Assumptions

*   **Recommended (OQ-1): option 1, the explicit `..` operator.**
    1.  It makes the line-break rule D14 itself. The break follows an operator, so the lexer knows at the end of the
        line that the literal continues. With adjacent literals, each compiler would have to hold *every* literal
        that ends a line until it sees the next line's first token. That adds lookahead across lines in BCC, which
        reads line by line through PRE, for every string in every program.
    2.  It gives the AC's "clear message" for joining a non-literal. `"a" .. x` and `x .. "a"` are recognisable
        mistakes with a precise error. With adjacency, `"a" x` is only a generic syntax error, and there is no
        "join with a non-literal" construct to report.
    3.  It avoids C's classic silent join: in `f("a" "b")` or a table, a missing comma quietly merges two strings.
    4.  The `..` token is free: `.` starts no token in either lexer today, and no source uses it outside string
        literals or directives. It is familiar from Lua.
    5.  Its cost is one lexeme in two lexers. It gets **no token code**, so the `.TOK` format and BCC2/BCC3 do not
        change. Option 2 would not change the format either.
*   **Recommended (OQ-2): keep D17.**
    - A joined literal is at most 254 bytes. The issue's "≥ 256 → `STRW`" clause is moot, a deviation from AC 2 that
      the PR lists.
    - Why: D17 exists so that "one line of the object is one unit". BCC3 and the IR reject longer strings. Lifting it
      is a separate, larger change to BCC2, BCC3, the object format and the IR.
    - #257 only needs to split the existing ≤ 254-byte table literals into ≤ 80-character pieces.
    - If the owner chooses to lift D17 instead, the plan needs an amendment: tasks for BCC3 and the object/IR line
      units, and changes to `bc_string_limit_tests.py` under Tests to modify.
*   **Decision: join in the lexers, not in the parser or the AST.**
    - The `.TOK` stream must be byte-identical between `bc --tok` and BCC (C25/C26), and BCC2 parses tokens. Joining
      before any token is written keeps one `STR` in the stream, so no format change and no BCC2/BCC3 change.
    - The host flat path has no separate lexer. There the parsy `conststring` does the same join, so the AST sees
      one `EXPRESSION_CONST_STR`.
*   **Decision: the joined token carries the first piece's line** (§2.4 Markers). This follows how a multi-line
    expression is reported today. The plan fixes it so that both writers agree.
*   **Decision: `asm "…"` (host-only text form) does not join.** It is out of the language (B 1.5) and nothing needs
    it.
*   **Decision: no language version bump.** The docs say "B 1.5". The feature is documented as "since #260". Renaming
    the language version is the owner's call, and the PR mentions it.
*   **Decision: size log skipped, estimated code-length change ≤ 2 %.**
    - Estimate: host-compiled programs are byte-identical, because no source uses `..` yet, so 0 %.
    - BCC.PRG grows by about 200–400 B on 20,836 B, about 1–2 %. BCC2 and BCC3 are unchanged.
    - No `code_size.py --record`, and `src/bc/code_size.csv` stays untouched.
    - BCC must still end below `#heap 0xc800`. The build asserts it, and BCC has about 5 KB of room.
*   **Assumption (low stakes, no OQ):** the CPU stack keeps enough room after the join buffer.
    - BCC has 1,712 B free above `BCC_VARSEND` today, so about 1,450 B are left once ~260 B are taken.
    - The agent may instead place the buffer elsewhere in BCC's data area, for example in the spare part of
      `BCC_TABLE`, which the corpus uses only 4,152 of 5,120 B of. It must keep the memory-map comment accurate.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Join lexeme | `..` (two dots, blanks allowed around) | OQ-1 recommendation | `bc_grammar.py`, `bc_tok.py`, `bcc.b` |
| Token code for `..` | none: never written to `.TOK` | format unchanged, BCC2/BCC3 untouched | — |
| Max joined length | 254 bytes (D17) | OQ-2 recommendation | `bc_ast.MAX_STRING_LITERAL`, `bc_tok.MAX_LITERAL`, BCC check |
| Bad-join error text | `'..' joins string literals only` | the AC asks for a clear message | both compilers |
| Over-length error text | `string longer than 254 bytes` (existing) | consistency with D17 | both compilers |
| Line of a joined token | line of its first piece | §2.4 Markers | `bc.py tokenize`, `bcc.b` |
| Line break after `..` | host grammar: at most one (D14). Token path: any token-less lines | mirrors today's D14 behaviour per path | grammar / tokenize / BCC |
| Decision id | C30 | next free C id (last is C29) | `docs/specs/memory/design-decisions.md` |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| **OQ-1**: which syntax, option 1 `..` (recommended) or option 2 adjacent literals? | The lexers, grammar, errors and docs all depend on it | The issue explicitly says "Syntax (owner to pick)", and no comment picks one. The owner rule (#209) is to stop after the plan for an owner decision | bcichonski: confirm `..` in an issue/PR comment, or pick option 2. Then flip the plan to `FINAL`; option 2 needs an amendment of §2.4 and T1/T2 |
| **OQ-2**: keep D17 (a joined literal ≤ 254 B, the AC's `STRW` clause moot), recommended, or lift the limit for joined literals so that `STRW` is reachable? | Lifting it means changing BCC2/BCC3, the object line unit and the IR, and `bc_string_limit_tests.py`. Keeping it is a deviation from AC 2's `STRW` clause | Checked D17 in `docs/03-compiler.md` (Literals, Token stream), `bc_ast.MAX_STRING_LITERAL`, `bc_tok.MAX_LITERAL`, `bc_string_limit_tests.py` and the #108 plan. All fix 254 in every mode, and the issue predates #108's merge | bcichonski: confirm keeping D17, or ask for the larger change (amendment) |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host `bc`: `..` join in the grammar (flat/obj/ir) and in `--tok` | — | `Medium` |
| `T2` | BCC: `..` join with a join buffer, byte-identical `.TOK` | `T1` | `High` |
| `T3` | Docs and design decision C30 | `T1`, `T2` | `Low` |

### T1 — Host `bc`: `..` join in every mode

*   **Goal**: `bc` accepts joined literals in flat, `--obj`, `--ir` and `--tok` mode, with the output identical to the
    one-literal form, and rejects bad joins and over-length joins with the locked error texts.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bc/bc_grammar.py`, `src/bc/bc_tok.py`, `src/bc/bc.py` (`tokenize`, `preprocess`),
    `src/bc/bc_ast.py` (`EXPRESSION_CONST_STR`), tests in `src/bc/tests/`. The existing models are
    `bc_line_break_tests.py` (D14), `bc_string_limit_tests.py` (every-mode check) and `bc_tok_tests.py`.
*   **Definition of Done**:
    *   A literal written as N pieces joined with `..`, on one line or split after `..` across lines, compiles to
        byte-identical output to the one-literal form:
        - flat: `.basm`;
        - `--obj`: `.obj.basm`;
        - `--ir`: `.ir`;
        - `--tok`: the decoded token list equals the one-literal form's, apart from the LINE markers of tokens after
          a line break.
    *   It works for a 254-byte joined literal, for a piece from `#define`, for empty pieces, and as a call argument.
    *   `--tok`: the joined `STR` carries its first piece's (file, line), and the next token's marker follows the C25
        lazy rule (§2.4). `..` never reaches `encode`.
    *   Bad joins exit 1 with `'..' joins string literals only` and write no output file, in every mode: non-literal on
        the left, non-literal on the right, `..` at the start of a line, `..` at end of input, and in `--tok` a
        LINK/ADDR between `..` and its piece.
    *   A 255-byte joined literal gives `string longer than 254 bytes` in every mode, with no output.
    *   A single `.` still errors as before. A host grammar line break before `..`, or two line breaks after it, is
        an error.
    *   All existing `src/bc` unit tests still pass. Run `python3 run_tests.py --group unit` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   **Tests expected**: unit tests in `src/bc/tests/`, in a new module such as `bc_string_join_tests.py`, covering:
    - each mode's byte identity, joined against one literal;
    - the 254 and 255 boundaries;
    - `#define` pieces;
    - every error case;
    - the `--tok` marker placement for a two-line join.

    Tests stay silent (G11). Do not pin docs text.
*   **Tests to modify**: None.

### T2 — BCC: `..` join, byte-identical `.TOK`

*   **Goal**: BCC.PRG on the BC64 accepts joined literals and writes the same `.TOK` bytes as `bc --tok` (T1). It
    rejects bad and over-length joins with BCC's diagnostic format and leaves no `.TOK`.
*   **Depends on**: `T1`, the oracle.
*   **Complexity**: `High`.
    - The join state crosses `bcc_line` calls.
    - Marker deferral has to match `bc --tok` byte for byte.
    - It is B code on the BC64 under a tight memory map, where a mistake corrupts every `.TOK`.
*   **Pointers**: `src/bcc64/bcc.b` (`bcc_line`, `bcc_mark`, `bcc_symbol`, `bcc_pass`, `bcc_fail`),
    `src/bcc64/bcc.h` (memory map, `BCC_VARSEND`). For tests, `src/tests/e2e_bcc_corpus_lib.py` (`host_tok`,
    `run_bcc`) and `src/tests/test_e2e_bcc64_bcc_errors.py` (pattern only). The build steps are in
    `src/bcc64/CLAUDE.md` / `docs/06-bcc64.md`; build outputs are not tracked.
*   **Definition of Done**:
    *   Joined literals, on one line and across lines with blank or comment lines in between, give a `.TOK`
        byte-identical to `bc --tok` for the same source. This includes a 254-byte joined literal, which needs at
        least 4 pieces because of the 80-character lines, a piece from `#define`, and several joins in one file.
    *   BCC prints `NAME.EXT:line: error: '..' joins string literals only` and leaves no `.TOK` for these cases:
        non-literal left, non-literal right, `..` at line start, `..` at end of input, and a `#link` between `..`
        and its piece.
    *   A joined literal over 254 bytes gives `NAME.EXT:line: error: string longer than 254 bytes` and no `.TOK`.
    *   The join buffer is in the `bcc.h` memory-map comment and its `#define`s. `main` zeroes the join state.
        BCC.PRG still builds below `#heap 0xc800`, and the existing BCC corpus parity and error e2e tests still
        pass.
    *   Rebuild the programs and discs the e2e tests need before running them. Run `python3 run_tests.py --group unit`
        and `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the new e2e module alone.
*   **Tests expected**: a **new** e2e module, e.g. `src/tests/test_e2e_bcc64_bcc_join.py`. It runs one BC64 session
    with several sources to keep the time down:
    - parity cases against `host_tok`;
    - one chain case, the joined source against its one-literal twin through BCC → BCC2 → BCC3 with equal output,
      if a cheap existing helper allows it, otherwise `.TOK` STR-payload equality;
    - error cases with "no `.TOK` left".

    Mark it SLOW if it runs over the quick-tier budget. Tests stay silent (G11).
*   **Tests to modify**: None.

### T3 — Docs and decision C30

*   **Goal**: the syntax, the line-break rule, the errors and the BCC side are documented. AC 1.
*   **Depends on**: `T1`, `T2`, so the docs describe the final behaviour and texts.
*   **Complexity**: `Low`.
*   **Pointers**:
    - `docs/03-compiler.md`:
      - Literals: a joined-literal paragraph after the D17 length bullet;
      - the line-break paragraph under Operators: add `..`;
      - Token stream: say that `..` has no code and a joined literal is one `STR`;
      - the token-mode error list.
    - `docs/06-bcc64.md`: the BCC lexer description, the memory map, the errors, and the D17 paragraph, which says
      BCC "cannot receive" a long string and is now wrong because BCC checks joins.
    - `docs/specs/memory/design-decisions.md`: new **C30**.
    - `src/bcc64/CLAUDE.md` / `src/bc/CLAUDE.md` if they list the lexemes or the BCC memory map.
*   **Definition of Done**:
    *   The docs state:
        - the `..` syntax with an example table split over lines;
        - one literal, the same bytes, no run-time cost;
        - `#define` pieces;
        - the line-break rule for each path, as in §2.4;
        - both error texts;
        - the 254 limit on the joined length;
        - the first-piece line rule for `.TOK`.
    *   C30 records the OQ-1 and OQ-2 outcomes and the "join in the lexers" decision.
    *   No test pins doc text.
*   **Tests expected**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit`, all green.
*   **Affected e2e**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the new BCC join
    module.
*   **Full suite, once before the PR (AC 5)**: `python3 run_tests.py < /dev/null` from the repo root.
*   **Observable behaviour**:
    - `bc t.b`, `bc --obj t.b`, `bc --ir t.b` and `bc --tok t.b` on a two-line joined literal give output equal to
      the one-literal twin.
    - `bcc b:t` on the BC64 writes the same `T.TOK` as `bc --tok t.b`.
    - The bad joins print `'..' joins string literals only`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | The single assumption (stack room) is low stakes, with a fallback given; it is not correctness-blocking |
| No unresolved Open Questions (for `FINAL`) | No | OQ-1 (syntax) and OQ-2 (D17 vs the `STRW` AC) wait for the owner |
| Each Decision states a single committed approach | Yes | Recommendations are committed. Alternatives appear only under the OQs |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 depends on T1 (oracle), T3 on both |
| Required infra reflected | N/A | No toggle and no Service Bus |

**Self-review note.**
- The main risk is `.TOK` parity across a line break. BCC writes the lazy LINE marker as soon as a line's first
  character is seen. A continuation line must not get a marker before the pending `STR`, and `bc --tok` must place
  markers the same way, so T2 should build its e2e cases with two- and three-line joins and blank or comment lines
  between the pieces.
- The `STRW` clause of AC 2 conflicts with D17, which merged the same day the issue was written. Keeping D17 is
  recommended, and it has to be listed as a deviation.
- The host flat grammar must produce a clear error rather than parsy's generic message. The agent may need an
  explicit error branch for a `..` that does not sit between two literals.
