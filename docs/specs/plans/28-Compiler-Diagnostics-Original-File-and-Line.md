# Compiler Diagnostics with the Original File and Line Plan (#28)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It contains no implementation code, pseudocode, line numbers, mock setups or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: The host compiler `src/bc` flattens the main file and its `#include`s into one preprocessed text and
    then forgets where each line came from. A syntax error says `prog.b: error: syntax error at preprocessed line N,
    column M`. A semantic error has no location at all (`prog.b: error: Undeclared variable x`). Both name the main file
    even when the mistake is in an included one.
*   **A second problem, found while planning**: the parser reports the wrong place even in the preprocessed text. A missing
    `;` inside a function is reported at the function's opening `{`. The grammar labels composite rules with parsy's
    `.desc()`, which on failure throws away the deepest failure position and reports the start of the rule. Mapping
    lines alone would therefore give the right file and the wrong line, and AC 1 would not be met.
*   **Goal**: every compiler error about a source line names the original file, line and column, prints that line with a `^`,
    and uses the assembler's format (decision A6). An optional flag writes `; file:line` comments into the `.basm`.
*   **Acceptance criteria**:
    *   AC-1: a syntax error in an included file reports that file and its line (test).
    *   AC-2: semantic errors (unknown function, scope errors, checks from #27) use the same format.
    *   AC-3: optional source comments in the `.basm` behind a flag; the default output does not change.
    *   AC-4: `docs/03-compiler.md` has an "Errors" section.
*   **In scope**: the host `bc` in all modes (flat, `--obj`, `--ir`, `--tok`), its warnings, its preprocessor errors, docs.
*   **Out of scope**: the checks of #27 (still open); the BC64 programs BCC, BCC2 and BCC3 (D-1); errors inside
    `#link`ed `.basm` modules, which are not B source (D-8); reporting more than one syntax error per run.

### 1.1 Technical Summary

*   **Touched**: `src/bc/` (preprocessor, grammar, AST, log), one new module `src/bc/bc_source.py`, docs.
*   **New abstraction**: a source map from a position in the preprocessed text to (file, line, column, original line text).
*   **New CLI flag**: `bc.py --source-comments`, off by default.
*   **Infrastructure changes**: `None`.
*   **End state**: `lib.b:6:11: error: syntax error: ...`, then the line as written in `lib.b`, then a caret line. Exit code 1.
    What a failing run leaves on disk does not change (§2.4). Every generated `.basm`, `.o`, `.ir` and `.tok` stays byte-identical without the flag.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| Host compiler `src/bc` | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
    B[main .b and its #includes] --> P[bc.py preprocessor]
    P -->|preprocessed text| G[bc_grammar]
    P -->|source map| M[bc_source SourceMap]
    G -->|AST nodes with a text position| A[bc_ast emit / Context]
    G -->|parse error position| R[error reporting in bc.py]
    M --> R
    M --> A
    R --> L[bc_log]
    A -->|errors, warnings| L
    A -->|.basm, optional file:line comments| O[output]
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant CLI as bc.py main
    participant Pre as preprocessor
    participant Par as grammar
    participant Ctx as Context (emit)
    CLI->>Pre: main file text and path
    Pre-->>CLI: preprocessed text + source map
    CLI->>Par: parse preprocessed text
    Par-->>CLI: AST, each reporting node knows its position
    CLI->>Ctx: compile(AST, source map, source_comments)
    Ctx-->>CLI: .basm text, errors already reported at file:line:col
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `~20 lines printed on a parse error` | Issue, "Problem" | `report_parse_error` in `bc.py` | Since #14 the lines are printed only with `--verbose` | Keep the `--verbose` dump, it refers to the `.genb` (D-9) |
| "golden outputs (#15)" | AC-3 | Owner decision in #15 / PR #135 | There are no tracked golden `.basm` files | AC-3 is read as "the default output is byte-identical" (D-7) |
| BC64 side | Owner comment allows cutting BC64 scope | `bcc.b`, `bcc2.b`, `docs/06-bcc64.md` | BCC and BCC2 already report the original file and line | No BC64 change (D-1) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_source.py` | The source map and the syntax-error wording | New |
| `src/bc/bc.py` | `preprocess`, `read_directive`, `apply_defines`, `tokenize`, `report_parse_error`, `compile`, CLI flags | Change |
| `src/bc/bc_log.py` | Only output channel; prints header, source line, caret | Change |
| `src/bc/bc_grammar.py` | Rule labels hide the deepest failure; nodes need positions | Change |
| `src/bc/bc_ast.py` | `Context.add_error`, `Scope`, the nodes that report errors, statement emission | Change |
| `src/bc81asmc/bc81asmc_diag.py`, `bc81asmc_pre.py` | The format and wording to match, and a similar line map | Reference |
| `src/bc/bc_dbg.py` | Dead debug helper with its own old preprocessor | Untouched |
| `scripts/measurements/precedence_audit.py` | Loads a fixed list of compiler modules from an older git ref | Reference (constraint, §2.4) |
| `docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/specs/memory/design-decisions.md`, `docs/06-bcc64.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md` | Documentation | Change |

### 2.4 Key Algorithms & Behaviour

**Diagnostic format (as A6).** Three lines on stderr: `<file>:<line>:<col>: error: <message>` (or `warning:`), the original
source line as written, and a caret line that keeps tabs. Lines and columns are 1-based and a tab is one column. `<file>` is
the path as given on the command line for the main file, and the path the preprocessor opened for an included file (main
file's folder joined with the include name). Whole-file errors and API calls without a source map keep today's one-line
`<file>: error: <message>`.

**Source map.** One entry per preprocessed line: file, original line number, original text, and how columns map.
*   Included files, nested includes and parts (C31) keep their own file and their own numbering. Dropped lines (blank,
    comment, directive) still count.
*   Leading blanks removed by the preprocessor are added back, so a column is a column of the original line.
*   After a `#define` substitution, a position in unchanged text maps to its exact original column. A position inside a
    substituted value maps to the first character of the define's name in the original line.
*   A position at the end of a preprocessed line, or at the end of the text, maps to one past the last non-blank character of
    that original line. It never maps to the next line and never fails.

**Position of a syntax error.** The reported position is the deepest place the parser reached. A rule label may replace the
expected-items list only when the rule failed at its own first character; when it got further, the deeper failure is kept.
The #260 rule (`only string literals can be joined`) is still raised at once, but its position moves from the end of the first
token to the second token, after the blanks, comments and line breaks between them. That token can stand in another file: for
`puts("a"`, then an `#include` whose first token is `b`, `--tok` already blames the included file, and the other modes must agree.

A number `0x` with no digits is a syntax error like any other. Today it ends in a `ValueError` traceback, because the grammar
accepts zero hexadecimal digits. The rule must need at least one digit, which places the error right after the `0x`.

Verified with a scratch prototype of that one change: a missing `;` moves from the function's `{` to the end of the right
line, and a bad `if (`, a missing `)` and an unclosed block are placed correctly too. All existing compiler tests still pass
with it (the one failure was a file missing from the scratch copy).

**Wording of a syntax error** (the assembler's rule): with at most five expected items, `syntax error: expected a, b or c`;
with more, `syntax error: unexpected 'token'`, `unexpected end of line` or `unexpected end of file`. The join error is printed
as its own text, `only string literals can be joined`, as `--tok` and BCC do.

**Positions of semantic diagnostics.**

| Diagnostic | Position |
| :--- | :--- |
| Undeclared variable (read, assignment target, call argument) | the name |
| Undeclared function | the function name in the call |
| Unrecognized function parameter (too many arguments) | the first character of that argument |
| Already defined variable or parameter; shadowing warnings; unknown type (the grammar cannot produce one) | the declaration |
| `asm "…"` without the flag, raw `asm` item errors | the `asm` statement |
| String longer than 254 bytes | the opening quote of the first piece |
| Function with a body also defined by a module (flat mode only); function symbol too long (object mode only) | the function declaration |
| `Main entry point not found`, `#heap` missing in object mode, `internal error`, `.IR` format limits, `bc81asmc --obj` failures | no location: about the whole file or about the compiler |

Nodes the compiler creates itself (the hidden argument assignments of a call) have no position of their own; errors in an
argument come from the argument's own node. A duplicate parameter of a function with no body is found only when a call lays out
its arguments, so the function's stored data must keep where each parameter was declared; the error is at that declaration (in
the header, for a prototype there), not at the call. Function data built without positions (as some tests do) still works. An error whose node has no position falls back to the unlocated form.

**Preprocessor diagnostics.** Malformed `#define` and `#link`, include cycles, the object-mode "neither X.h nor X.b" error and
the redefinition warning are located at the `#` of the directive line, in the file that holds it. Two cases that end in a
Python traceback today become located errors: an `#include` file that cannot be found or read, and a malformed `#code`,
`#heap` or `#codelimit` address.

The main file counts as the first file of every include chain, as it already does with `--tok`. For A → B → A the error is then at
the directive in B that closes the cycle. Today the other modes read A a second time and blame its `#include` of B.

**`--tok`.** Its errors use the same format in place of `file: error: file, line N: message`. The lexer gives no column, so the
column is the first non-blank character of the line (A6 does the same for `.assert`). This includes the errors found while the
token bytes are written (an identifier or `#link` name over 255 bytes, a line number above 65535, too many identifiers): today
they name only the main file, so the origin of each item must be kept until then.

**Files after an error (unchanged by this story).** A run that ends in a source error writes no `.basm`, `.obj.basm`, `.o`,
`.ir` or `.tok`. Existing behaviour that stays: `--tok` and `--ir` delete their old output first, while flat and `--obj` runs
leave an older output in place; `--verbose` has already written the `.genb` when parsing fails; a failure of `bc81asmc --obj`
leaves the new `.obj.basm`, which its message names.

**One path for #27.** `Context.add_error` and a matching warning call take the node (or its position). #27 adds checks by
calling them and gets the format for free. `Context.errors` keeps the bare message texts, as existing tests expect.

**Source comments (`--source-comments`).** A comment line `; <file>:<line>` is written before the code of each function and
of each statement that can emit code (not for declarations or comments). The same location is not repeated on consecutive
comments. Comments go through `Context.emit`, never through an op, so the recorded IR is unchanged and `strict_ops` accepts
them. They sit inside the function's chunk, so dead-code elimination drops them with the function. They work in flat mode and
with `--obj` (in `NAME.obj.basm`). `--tok` and `--ir` write no `.basm`, so combining them with the flag is a usage error
(exit code 2), like the existing exclusive flags. Verified by experiment: adding comment lines to an `.obj.basm` gives a
byte-identical `.o`.

**Constraints on the implementation.**
*   AST nodes are dataclasses that tests build positionally and compare by value. The position must not be a constructor
    argument, take part in equality or appear in `str()`.
*   The parser recurses deeply. Today 22 nested parentheses parse within `sys.setrecursionlimit(2000)`. Recording positions must
    not lower that depth; raising the limit is allowed if needed.
*   `bc_ast`, `bc_grammar`, `bc_log`, `bc_labels` and `bc_stdlib` must not import `bc_source`: `precedence_audit.py` loads
    those five from an older git ref, and only `bc.py` needs the map's module.
*   `preprocess()` keeps its signature and still returns a string, and `compile()` keeps its positional arguments: many tests
    call both.

---

## 3. Key Decisions & Assumptions

*   **D-1 (scope, flagged deviation): no BC64 code changes.** BCC (through RDR/PRE) and BCC2 (through the `FILE`/`LINE` markers of
    the `.TOK`) already print `NAME.EXT:line: error: text` for the original file. The e2e tests `test_e2e_bcc64_bcc_errors` and
    `test_e2e_bcc64_bcc2_errors` cover main files and headers. No test covers an error in a part; that case rests on the code
    (a part gets its own file name and `FILE` marker, like a header). What the two passes do not have is the column and the
    caret line. BCC3 is different: it reads the `.IR`, which holds no lines, and prints `NAME.IR: error: function: text`; its
    errors are format and capacity errors. Adding
    columns would change the `.TOK` format and grow the programs, and the owner allows cutting this ("can be reduced if takes
    too much code in the bc64+").
*   **D-2: the source map is passed explicitly.** A new preprocessing entry point returns the text and the map; `preprocess()`
    stays as a thin wrapper that returns the text. `compile()` gets optional keyword arguments for the map and for source
    comments. No new module-level state. Rationale: the owner prefers explicit values over hidden state.
*   **D-3: the grammar labels are fixed as part of this story.** AC-1 asks for the line of the error, and without this the line is
    the function's first line.
*   **D-4: format and wording follow A6**, including the source line and caret for semantic errors and warnings.
*   **D-5: `bc` gets its own small copy of the wording rule** in `bc_source.py` and does not import `bc81asmc_diag`. The two
    tools are separate programs with flat imports.
*   **D-6: the flag is `--source-comments`**, on `bc.py` only. The build scripts and the `bcc` command do not pass it.
*   **D-7: default output is byte-identical**, checked by comparing builds of the base and the branch (§5), not by tracked golden
    files.
*   **D-8: errors in a `#link`ed `.basm` module keep their form** (`<main>: error: <module path>: …`).
*   **D-9: `--verbose` keeps its extra output** on a syntax error (the numbered preprocessed lines and the traceback).
*   **D-10: size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %, no generated byte changes).
*   **D-11: the compiler version string does not change**: neither the language nor the generated code changes.
*   **Assumption** (safe, no open question): "checks from #27" means "#27 can report through the same path". #27 is open and
    its body says "Report with source positions (#28)".

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Located header | `<file>:<line>:<col>: error: <message>` | A6 | `bc_log.py` |
| Unlocated header | `<file>: error: <message>` | today's form | `bc_log.py` |
| Flag | `--source-comments`, default off | AC-3 | `bc.py` |
| Comment text | `; <file>:<line>` | issue text | `bc_ast.py` |
| Expected-items limit | 5 | assembler's rule | `bc_source.py` |
| Exit codes | 1 error, 2 usage | unchanged | `bc.py` |
| New design decision | C34 | next free id after C33 | `design-decisions.md` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

T1 to T4 edit the same files (`bc.py`, `bc_grammar.py`, `bc_ast.py`), so they run one after another. All test commands run from
`src/bc`: `python3 -m unittest tests.<module>`.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Source map and located preprocessor and `--tok` errors | — | `Medium` |
| `T2` | Syntax errors at the original file, line and column | `T1` | `Medium` |
| `T3` | Semantic errors and warnings at the original position | `T2` | `High` |
| `T4` | `--source-comments` | `T3` | `Medium` |
| `T5` | Documentation | `T4` | `Low` |

### T1 — Source map and located preprocessor and `--tok` errors

*   **Goal**: The preprocessor returns a source map with its text, and every directive or `--tok` error is printed in the
    three-line format at its own file and line.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_source.py` (new), `src/bc/bc.py` (`preprocess`, `read_directive`, `apply_defines`, `tokenize`),
    `src/bc/bc_log.py`; reference `src/bc81asmc/bc81asmc_pre.py`, `src/bc81asmc/bc81asmc_diag.py`.
*   **Definition of Done**:
    *   The source map follows every rule of §2.4 "Source map".
    *   `preprocess()` keeps its signature and returns the same text as before for every input.
    *   `bc_log` can print a located error or warning with its own file, source line and caret; the unlocated form is unchanged.
    *   All directive diagnostics of §2.4 are located, in flat, `--obj` and `--ir` modes. A missing or unreadable `#include` and
        a malformed address give a located error and exit code 1, with no traceback.
    *   `--tok` errors, those found while encoding included, use the located format, and the `.tok` bytes do not change.
    *   An include cycle through the main file is reported at the closing directive, at the same place in all modes.
*   **Tests expected**: unit, new module `src/bc/tests/bc_source_map_tests.py`. Line mapping through nested includes, parts, blank,
    comment and directive lines; column mapping with indentation, tabs, a define before, at and after the position, and
    end of line and end of text; each directive error in the main file and in an included file; the two former
    tracebacks; an A → B → A cycle, with and without `--tok`; in an included file, one `--tok` lexer error and one encoding error
    (an identifier over 255 bytes).
*   **Tests to modify**:
    *   `src/bc/tests/bc_define_tests.py` :: `TestDefineCli.test_malformed_define_has_no_traceback` — expects `prog.b: error:`; the error now has a line and column (AC-2 format, D-4)
    *   `src/bc/tests/bc_tok_tests.py` :: `test_error_exit_1_and_no_tok` — expects `bad.b: error:`; same reason (D-4)
    *   `src/bc/tests/bc_string_join_tests.py` :: `test_tok_the_error_line_is_the_line_that_breaks_the_rule` — expects the old `lit.b, line 3: ` text; the line is now in the header (D-4)

### T2 — Syntax errors at the original file, line and column

*   **Goal**: A syntax error names the file, line and column where parsing really stopped (AC-1).
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_grammar.py` (the `.desc()` labels, the #260 join check), `src/bc/bc.py` (`report_parse_error`, `main`),
    `src/bc/bc_source.py`.
*   **Definition of Done**:
    *   A label no longer hides a deeper failure (§2.4 "Position of a syntax error"), for every labelled rule.
    *   The message follows the wording rule, and the location comes from the source map.
    *   The accepted language is unchanged: the same programs parse to the same trees.
    *   A bare `0x` and a join error are located as in §2.4, with no traceback.
    *   `--verbose` still adds the numbered preprocessed lines and the traceback.
    *   From the repo root, `PYTHONPATH=src/bc:src python3 scripts/measurements/precedence_audit.py --files src/bdos/ls.b` reports
        no differences. The path is needed: without it the script already fails on master (`No module named 'bc_ir'`).
        Repairing the script is not part of this story.
*   **Tests expected**: unit, new module `src/bc/tests/bc_syntax_error_tests.py`. A missing `;` in the middle of a function of an
    included file reports that file, that line, the original text and the caret (AC-1), in flat and `--obj` mode; the same in a
    nested include and in a part; an error after a substituted define; a missing `)`, an unclosed block at end of file and
    garbage at top level; both wordings; a bare `0x` in an included file; the join error's text and
    position, on one line, across a line break and comment, and across an include boundary (same file and line as `--tok`).
*   **Tests to modify**:
    *   `src/bc/tests/bc_output_tests.py` :: `test_syntax_error_reports_position_source_line_and_caret` — pins `preprocessed line 2, column N`; the location moves into the header (AC-1)
    *   `src/bc/tests/bc_output_tests.py` :: `test_syntax_error_on_first_line` — pins `preprocessed line 1, column 1`; same reason (AC-1)

### T3 — Semantic errors and warnings at the original position

*   **Goal**: Every semantic error and warning uses the located three-line format (AC-2), through one path #27 can reuse.
*   **Depends on**: `T2`
*   **Complexity**: `High` (the AST and code generation are the compiler's core; output bytes and parser recursion must not move)
*   **Pointers**: `src/bc/bc_ast.py` (`Context.add_error`, `Scope.add_variable`, `Scope.get_variable`, `warn_if_shadowing`, the nodes of the
    §2.4 table), `src/bc/bc_grammar.py`, `src/bc/bc.py` (`compile`, `main`).
*   **Definition of Done**:
    *   Each row of the §2.4 position table behaves as stated in every mode where it can occur. Files are resolved by the source
        map alone, so main file, included file and part (object mode only) need no special cases in the AST.
    *   The constraints of §2.4 hold: node construction, equality and text unchanged, the parenthesis depth not lower, no import
        of `bc_source` from the five listed modules, `Context.errors` holds bare messages.
    *   Without a source map (`Context` used alone, `compile()` called as today) errors keep the unlocated form.
    *   An undeclared variable is still reported once and still stops the compile.
    *   `.basm`, `.obj.basm`, `.o` and `.ir` are byte-identical to the base for the programs in §5.
*   **Tests expected**: unit, new module `src/bc/tests/bc_semantic_error_tests.py`. One case per row of the position table, in a mode
    where it can occur, checking file, line, column, source line and caret; the unknown type with a node built by hand; an unknown
    function and a scope error inside an included file (flat) and one of them inside a part (`--obj`); a prototype with a
    duplicate parameter in an included header, followed by a call; two errors
    in one run, each with its own block; a shadowing warning that leaves exit code 0; the unlocated whole-file errors; a node
    compared equal to one built by hand; nested parentheses at today's depth.
*   **Tests to modify**:
    *   `src/bc/tests/bc_output_tests.py` :: `test_undeclared_variable_reported_once_on_stderr` — expects `prog.b: error: Undeclared variable x`; the header now has a line and column (AC-2)
    *   `src/bc/tests/bc_output_tests.py` :: `test_undeclared_variable_verbose_keeps_traceback` — same expectation, same reason (AC-2)
    *   `src/bc/tests/bc_asm_extensions_tests.py` :: `CliTests.assert_error` (helper of `test_main_file_flat_is_an_error`, `test_main_file_btap_is_an_error`, `test_main_file_obj_is_an_error`, `test_included_file_is_an_error`) — expects `m.b: error: `; the header now has a position (AC-2)
    *   `src/bc/tests/bc_asm_extensions_tests.py` :: `test_included_file_is_an_error` — the error now names `inc.b`, not `m.b` (AC-1, AC-2)
    *   `src/bc/tests/bc_asm_extensions_tests.py` :: `test_included_file_obj_is_an_error` — expects `inc.b: error: `; the header now has a position (AC-2)

### T4 — `--source-comments`

*   **Goal**: With the flag, the `.basm` says which B line each piece of code comes from; without it nothing changes (AC-3).
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc.py` (CLI, `compile`), `src/bc/bc_ast.py` (statement and function emission, `Context.emit`).
*   **Definition of Done**:
    *   Behaviour as in §2.4 "Source comments", in flat and `--obj` modes; `--help` describes the flag.
    *   With `--tok` or `--ir` the flag is a usage error (exit code 2).
    *   The flag does not change the `.o` or `.btap`, nor the recorded IR.
    *   Without the flag, the output is byte-identical to the base for the programs in §5.
*   **Tests expected**: unit, new module `src/bc/tests/bc_source_comments_tests.py`. Comments name the main file and an included
    file with the right lines; no comments without the flag; removing the added lines from the flagged output gives the default output;
    assembled bytes equal with and without the flag, flat and `--obj`; `if`/`else`/`while` bodies; a dropped function leaves no
    comments; the usage errors.
*   **Tests to modify**: `None`

### T5 — Documentation

*   **Goal**: The docs describe the new behaviour (AC-4).
*   **Depends on**: `T4`
*   **Complexity**: `Low`
*   **Pointers**: `docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/specs/memory/design-decisions.md`, `docs/06-bcc64.md`,
    `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`; style reference: the "Errors" section of `docs/02-assembler.md`.
*   **Definition of Done**:
    *   `docs/03-compiler.md` has an `## Errors` section: the format with a real example from an included file, file and column
        rules (defines, tabs, end of line), a table of error classes and positions, what stays unlocated, warnings, `--verbose`,
        and exit codes. "Usage" links to it and no longer says "until #28". `--source-comments` is described with an example.
    *   The other places in that page that show the old form match the new output (`asm "…"`, string length, raw `asm`, `--tok`, `--ir`).
    *   `src/bc/CLAUDE.md` covers `bc_source.py`, positions on nodes, how a new check reports, and the flag.
    *   `design-decisions.md`: new C34 (source map, deepest failure, positions, the flag, and D-1); C6 updated where it says that
        mapping is #28.
    *   `docs/06-bcc64.md`, "Drives, diagnostics": BCC and BCC2 give file and line, without the host's column and caret; BCC3
        names the `.IR` file and the function, with no line (D-1).
    *   `docs/analysis/05-bcc.md` and roadmap row 1.7 show the host part of #28 as done.
*   **Tests expected**: none (owner rule: no tests that parse docs). Examples in the docs are copied from real runs.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` finishes without errors.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`, all green.
*   **Impacted test scope** (run once, in `/grind2` Step 3b): `python3 run_tests.py --group e2e --changed origin/master --tier quick
    < /dev/null`. `e2e_areas.py modules --paths` with the task pointers in `src/bc/` selects **every** e2e module, because
    `src/bc/*` maps to all areas. The tasks' own modules are `bc_source_map_tests`, `bc_syntax_error_tests`,
    `bc_semantic_error_tests`, `bc_source_comments_tests`, plus the modified `bc_define_tests`, `bc_tok_tests`,
    `bc_string_join_tests`, `bc_output_tests` and `bc_asm_extensions_tests`.
*   **Byte identity (D-7)**, for T3 and T4 and once at the end: compile every program and library of `src/bdos/`, `src/bcc64/` and
    `src/bc/code/` with `origin/master` and with the branch, each from a scratch copy, in the modes each file supports (flat,
    `--obj`, `--ir`, `--tok`), and compare the outputs. Expect no difference. A file that fails to compile on the base must
    fail on the branch too. Do not use `code_size.py --check` for this: on the base it already differs from the CSV.
*   **Observable behaviour**: a two-file program with a missing `;` in the included file prints that file, the right line, the
    line's text and a caret; the same for an undeclared function there; exit code 1 and no `.basm`.

**Handover to finalize (orchestrator, not a coding task)**: state D-1 in the PR as a deviation. The scope left out (column and
caret line in BCC and BCC2) goes to a follow-up issue with a roadmap row, unless an open issue already covers it. State too that
the PR changes the grammar's error labels (D-3).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced separately | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | One assumption, closed by the text of #27 |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | Sequential, because they share files |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed | Yes | Searched `src/bc/tests`, `src/tests`, `scripts/tests` for error texts and callers |
| Required infra reflected | N/A | No toggle, no infrastructure |

**Self-review note**: The main trap is the parser's error position, not the line mapping. Current behaviour, the label fix, the
parenthesis depth and the neutrality of comments were checked by running code; the position plumbing of T3 was not prototyped, so
its recursion depth and byte identity need care. The BC64 side is left out on evidence that it already reports file and line, and
that cut must be visible in the PR.
Plan review (codex): 9 accepted, 0 rejected. An unclosed block in an included file is reported where parsing stops, which can be in the
including file.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
