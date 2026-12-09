# Reflow Every BC64 Source to at Most 80 Characters per Line — Plan

**Plan Status**: `FINAL` (OQ-1 resolved by the owner on 2026-12-09: option 2, shipped as #260 / PR #262, decision C30)

**Story Type**: `Internal`

**Plan Revision**: `A4`

> This plan captures **what** to build and **why**. It does not contain implementation code. The implementation agent
> discovers the **how** against live code.

---

## 1. Problem Statement

TextEd lines hold at most 80 characters (`MAXLINELENGTH` in `src/bdos/texted.b`, `MAX_LINE_LENGTH` in `src/ftool_text.py`),
and since D16 (#129) TextEd records are the official source format on the BC64. The BC64 line reader has the same limit
(`RDR_MAXLINE 80` in `src/bcc64/rdr.h`, error `line too long`). So a source with a longer line cannot go on a source disc
(`scripts/make_source_discs.py` skips it), cannot be edited on the BC64, and cannot be read by the BC64 toolchain at all.

The issue asks to reflow every BC64-side source so that every line fits, to keep the build outputs byte-identical where
only the layout changes, to add a rule check so the limit cannot regress, and to write the rule into the source-style notes.
It leaves one decision to the owner: how to fit string-literal tables that are longer than a line.

### 1.1 Technical Summary

Measured on master `ca0d274` (2026-12-08; the issue counted 684 lines in 25 files on `bf2ec84`, before #108 added
`bcc3.b` / `bcc3.h`): **765 lines over 80 characters in 26 files** (counted without CR).

| Area | Files with long lines | Long lines | What they are |
|---|---|---:|---|
| bcOS | `src/bc81asmc/bcOS/bcos.basm` | 31 | long `.db` lists (`os_metatab` …) and `;` comments |
| bdos | `bdio.b`, `bdio.h`, `bdos.b`, `calc.b`, `format.b` | 92 | comments, long calls / `printf` argument lists, expressions, **3 long function headers** (`bdio_new_fdesc`, `bdio_getfree_fdesc_internal`, `copy`) |
| bcc64 headers | `basm.h`, `basm2.h`, `basmi.h`, `bcc.h`, `bcc2.h`, `bcc3.h`, `blink.h`, `bofw.h`, `pre.h`, `rdr.h` | 391 | doc comments only |
| bcc64 sources | `basm.b`, `basm2.b`, `basmi.b`, `bcc.b`, `bcc2.b`, `bcc3.b`, `blink.b`, `bofw.b`, `pre.b`, `rdr.b` | 251 | comments, long calls and conditions, and **string literals that cannot fit on one line** |

Re-measured on master `a85dc29` (2026-12-09, A1): still **765 lines in 26 files** (#260 left `bcc.b` at 8 and `bcc.h` at 26).

`src/bc/runtime.basm` already fits. Every other `.b`, `.h`, `.basm` in `src/bdos` and `src/bcc64` already fits.

String literals of 66 characters or more in code (after the indent they cannot fit on one line, or barely):

| Literal | Length | Use |
|---|---:|---|
| `basm.b` `basm_match` opcode table | 252 | table indexed by offset |
| `basm.b` mnemonic list for `basm_find` | 149 | word list searched |
| `basm2.b` `basm2_form` tables (3 literals, already split by D17) | 250 / 250 / 180 | fixed 10-character records indexed by form |
| `bcc3.b` runtime-name list | 236 | word list |
| `bcc3.b` BIN-op templates / DIVC… templates | 214 / 201 | `|`-separated templates walked by `bcc3_skip` |
| `bcc.b` symbol table `T` | 97 | records walked by the tokenizer |
| `basm2.b` error message (`.sect is not allowed …`) | 82 | message text |
| `basm2.b`, `bcc2.b`, `blink.b` messages | 66–71 | message text (fit once the call is wrapped) |

### Verified facts (from the code, 2026-12-08)

- **Host `bc`** (`src/bc/bc_grammar.py`): whitespace is `[ \t]` only, but an expression, a call's argument list and an `if`
  condition **may already continue on the next line** (probed: `a +` / `b;`, `f(1,` / `2);`, `(a = 1) &&` / `(b = 2)` all
  parse). A **function header / prototype parameter list may not** span lines (`byte f(byte a,` / `byte b);` is a syntax
  error). Adjacent string literals were a syntax error on `ca0d274`; **since #260 (A1) they are joined** (C30, below). `bc_tok.py` (the `bc --tok` lexer, the BCC oracle) lexes
  each literal as its own `STR` token and rejects a literal over `MAX_LITERAL` (254, D17).
- **BC64 `BCC`** (`src/bcc64/bcc.b`): tokenizes line by line (`rdr`, 80 characters) and writes one `STR` token per
  literal into `.TOK`. **`BCC2`** (`src/bcc64/bcc2.b`): a primary `STR` copies its bytes into the per-expression string area
  (`BCC2_STOP`), so a second, adjacent `STR` could be appended in place. BCC3 sees only the `.IR` that BCC2 writes.
- **D17 (#108)**: a string is at most 254 bytes in `bc`, BCC and BCC3. #108 already split the `basm`/`basm2` tables into
  literals of at most 254 bytes with changed lookup code, which cost ≈56 B (BASM) and ≈112 B (BASM2)
  (`docs/06-bcc64.md`, "Since #108 (D17)…").
- **#260 / PR #262 (master `a85dc29`, decision C30, A1)**: adjacent string literals are joined C-style at compile time in
  host `bc` (grammar `conststring`, `bc.py` tokenizer join) and in BC64 `BCC`'s lexer (`bcc.b`, `BCC_JBUF`), so `.TOK`
  carries one joined `STR` and `BCC2`/`BCC3` are unchanged. Pieces may be separated by whitespace, line breaks, blank,
  comment and `#define` lines; a joined literal is at most 254 bytes (D17); joining a non-literal is an error
  (`only string literals can be joined`). Probed: `P <- "abc"` / `"def";` → `.db 'abcdef', 0x00`.
- `src/tests/test_bdos_corpus_textlines.py` already checks the ≤ 80 rule for the bdos corpus BCC reads (programs +
  libraries + their headers). It is not touched; the new rule check covers the whole scope.
- `scripts/make_source_discs.py` excludes `bdos/bdio.b` and `bcc64/blink.b` on purpose (over 255 sectors, #252) and only
  covers some bcc64 files on `srcbcc` (`bcc.*`, `blink.*`, `rdr.*`, `pre.*`): `bcc2.*`/`bcc3.*` are not on a source disc
  yet. Adding them is out of scope (source-disc issue / #252).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Role in this story |
|---|---|
| `src/bc81asmc/bcOS/bcos.basm` | reflowed (layout only) |
| `src/bdos/*.b`, `*.h` | reflowed (layout only) |
| `src/bcc64/*.b`, `*.h` | reflowed; string tables per OQ-1 |
| host `bc` (`src/bc/`) and BC64 `BCC`/`BCC2` | **not changed** — the join shipped in #260 (A1) |
| `src/tests/` | new rule-check test |
| `CLAUDE.md`, `src/*/CLAUDE.md` | the 80-character rule |

#### Flow diagram

```
source (.b/.h/.basm, ≤ 80 chars/line) ──► host bc / bc81asmc ──► .basm/.o/.prg ── byte-identical to master (layout-only)
        │                                                                     (only OQ-1's choice may change bytes)
        └─► ftool_text.encode_text ──► TextEd file ──► make_source_discs (no "line over 80" skip)
                                         └─► BC64 rdr/pre/BCC/BCC2/BCC3, BASM, BLINK (can read every line)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

- `src/bc81asmc/bcOS/bcos.basm`
- `src/bdos/bdio.b`, `bdio.h`, `bdos.b`, `calc.b`, `format.b`
- `src/bcc64/` — all `.b` / `.h` listed in §1.1
- (A1) No compiler change for the join (on master since #260). (A3) No compiler change at all (owner); T9 superseded.
- New test under `src/tests/` (rule check).
- `CLAUDE.md` (root) and `src/bcc64/CLAUDE.md`, `src/bdos/CLAUDE.md` (source-style notes).

### 2.4 Key Algorithms & Behaviour

**Reflow rules (all files).**
- Every line ≤ 80 characters counted without the line ending; tab and printable ASCII only; no line that is exactly one
  space (`ftool_text.encode_text` rules). A tab counts as one byte, as `ftool_text` counts it.
- Keep each file's line endings (CRLF files stay CRLF, LF files stay LF; check blobs with `git show`, the sandbox has
  `core.autocrlf=true`).
- Comments: rewrap. Calls, conditions and expressions: break after a comma or a binary operator (supported by host `bc`;
  the BC64 BCC tokenizes across lines). `.db` lists: split into several `.db` lines (same bytes). `;` comments: rewrap.
- **Function headers/prototypes** may not span lines in host `bc`. The three long ones (`bdio_new_fdesc`,
  `bdio_getfree_fdesc_internal`, `copy`) fit by **shortening parameter names** in the header and the matching prototype
  (Decision 3), which changes no output byte.
- No change in behaviour: layout-only edits must leave every build output byte-identical (AC 2).

**String tables (OQ-1 — option 2, chosen by the owner; built by #260, A1).** The bullets below were the design proposal; the
shipped behaviour is C30 (§1.1 facts): the join happens in the lexers (host `bc`, BCC), not in BCC2. What this story uses:
- B gets the C rule: two or more string literals separated only by whitespace, newlines or comments form **one** literal,
  the bytes joined in order, with one terminating zero. No `\` continuation.
- The joined literal is subject to the D17 limit (≤ 254 bytes); a longer join is an error in `bc` (every mode) and BCC2.
- Host `bc`: the parser joins adjacent literals in an expression term and in `asm "…"` too only if trivially shared (not
  required). `bc --tok` stays lexical: adjacent literals stay separate `STR` tokens, so BCC's `.TOK` keeps matching the
  oracle with no BCC change. `bc --ir` and the normal compile both see the joined literal.
- BC64: `BCC` is unchanged (one `STR` per literal). `BCC2` joins adjacent `STR` tokens into one string node (appending in
  the string area) and writes one literal into `.IR`, identical to what `bc --ir` writes. BCC3 is unchanged.
- The tables are then written as one literal per line, ≤ 80 characters; the program bytes of BASM, BASM2, BCC, BCC3 are
  unchanged. (A1) Since the join is already on master, **no output changes at all** in this story.

---

## 3. Key Decisions & Assumptions

1. **Scope** (AC): every tracked `.b`, `.h`, `.basm` in `src/bdos`, `src/bcc64`, `src/bc/runtime.basm` and
   `src/bc81asmc/bcOS/bcos.basm`, including `bcc3.b`/`bcc3.h` (added after the issue was written; the issue says "any new
   one added before this is done"). Out of scope: host Python, tests, `src/bc/code/*`, test data.
2. **One PR** for all areas. The issue allows one per area; a single branch keeps the rule check (which needs every area
   done) in the same PR as the reflow. The commits are split per area so review can go area by area.
3. **Long function headers** (amended in A2, A3): shorten parameter names where that is enough (`bdio_getfree_fdesc_internal`,
   `copy`; byte-identical). `bdio_new_fdesc` has 10 parameters and cannot fit even with 1-character names (≥ 86
   characters). **Owner (A3, 2026-12-09): no compiler change** — alter the code: "simulate a struct", i.e. the caller puts the
   values into a block of memory and `bdio_new_fdesc` reads them from there, so its header fits on one line. The natural
   block is the file descriptor itself (`Pfdesc` already points at it, with the `BDIO_FDESCRIPTOROFF_*` fields); the coding
   agent picks the block and documents it in the function's comment (no new fixed memory: the bdio variable area is full,
   D19). This changes BDOS.SYS (and the discs that carry it); list it in the PR with the reason (AC 2 allows it). Every
   other output stays byte-identical.
4. **Rule check** is a plain file scan test (no docs parsing, per owner rule): it lists the in-scope files with `git ls-files`
   patterns and runs `ftool_text.encode_text` (or the same rules) on each; the failure message names file, line, length.
   It does not pin a file count or a file list (owner rule: no count-pin tests).
5. **Byte-identical check**: build the outputs named in AC 2 at the base commit and at the branch head in temp copies
   (`buildos`, `buildtools`, `buildapps`, `makedisc`, `buildasm`, `bcl`, and the `utils`/`bcc`/`basm` discs as the
   repo builds them) and compare. `bcos.btap` drift and gitignored `*.genb` files are not outputs to compare. The
   comparison is a manual verification step, not a committed test (the owner rejected an automated rebuild-vs-committed
   test in #1).
6. **Size log skipped**: estimated code-length change 0 % — layout only; the join shipped in #260 (A1), so every program
   is byte-identical to master `a85dc29`.
   (A3) BDOS.SYS changes by a few dozen bytes at most for `bdio_new_fdesc` (≪ 2 %): still skipped.
7. **`basm2.b` 82-character message** (`.sect is not allowed in an .org file with --obj …`): under option 2 it is written
   as two adjacent literals (bytes unchanged); under option 1 the wording is shortened and the change listed in the PR.
8. **Assumption**: BC64 `BCC` already tokenizes a call or condition that continues on the next line (it keeps no line
   state between tokens); the BCC/BCC2/BCC3 identity e2e tests (`test_e2e_bcc64_*_corpus_texted.py`) confirm it for the
   reflowed corpus. If one fails on a wrapped construct, it is a SPEC finding, not a reason to edit those tests.

### 3.1 Decision Lock (Constants & Policies)

| Item | Value |
|---|---|
| Max line length | 80 bytes, without the line ending (`ftool_text.MAX_LINE_LENGTH`, `RDR_MAXLINE`) |
| Allowed bytes | tab, 0x20–0x7e |
| Max literal (D17) | 254 bytes, also for a joined literal (option 2) |
| Line endings | unchanged per file |

### 3.2 Open Questions

| ID | Question | Options | Recommendation | Owner |
|---|---|---|---|---|
| OQ-1 — **resolved 2026-12-09: option 2** (owner; built as #260 / PR #262, decision C30, D17's 254-byte limit applies to the joined literal) | How do string-literal tables over 80 characters fit? (issue "To decide") | 1. split into short literals and change the lookups; 2. adjacent-literal concatenation in **both** B compilers (host `bc` and BC64 `BCC2`); 3. tables in a data file read at run time | **Option 2.** It keeps BASM, BASM2, BCC and BCC3 byte-identical and the tables readable; the change is small and local (host grammar + BCC2 string node, `bc --tok`/BCC untouched); it is the familiar C rule; and BCC2 grows by tens of bytes while option 1 would grow three or four tools that are tight on memory and BLINK headroom by hundreds (D17's 2–3-way split already cost 56 + 112 B; a split to ≤ 76 characters is ≈ 10 pieces per table) and rewrite table lookups in the assembler, the riskiest code. Option 3 adds disc I/O, a new file per tool on the discs and slow start-up: rejected. | bcichonski |

The plan's tasks below assume option 2. If the owner picks option 1, T1 and T2 are superseded by an amendment that adds
per-tool table-split tasks, and T6/T7 change accordingly.

---

## 4. Task Breakdown

**The implementation agent owns the *how*** — it reads live code, designs the implementation, and writes the code and the
tests. This breakdown gives it the *what* and the done-criteria, not the code.

Development test loop (owner rule): `python3 run_tests.py --group unit` and
`python3 run_tests.py --group e2e --changed origin/master --tier quick`; the full suite runs once at finalize.

### T1 — Host `bc`: adjacent string literals are joined (Superseded by A1)
- **Superseded**: done on master by #260 / PR #262 (C30).
- **Depends on**: —
- **Complexity**: Medium
- **Files**: `src/bc/bc_grammar.py` (string constant term), where the AST/IR builds string constants, `src/bc/CLAUDE.md`,
  the B language reference in `docs/` (where literals are described), `src/bc/tests/`.
- **Goal**: two or more literals separated by whitespace / newlines / comments are one literal in every compile mode
  except `--tok` (which stays lexical: one `STR` per literal). A joined literal over 254 bytes is an error with the D17
  message style.
- **Definition of Done**: existing programs compile to the same bytes; a joined literal compiles to the same `.basm`/`.IR`
  as the equivalent single literal; documented.
- **Tests**: unit — join of two and of three literals across lines, with a comment between, equivalence with a single
  literal in normal and `--ir` output, `--tok` keeps separate tokens, over-254 join rejected, a lone literal unchanged.
- **Tests to modify**: None

### T2 — BC64 `BCC2`: adjacent `STR` tokens are joined (Superseded by A1)
- **Superseded**: done on master by #260 / PR #262 in BCC's lexer (C30); BCC2 unchanged.
- **Depends on**: T1
- **Complexity**: High (self-hosted compiler core; `.IR` must equal `bc --ir`)
- **Files**: `src/bcc64/bcc2.b`, `src/bcc64/bcc2.h`, `docs/06-bcc64.md` (BCC2 / Literals), e2e tests for BCC2.
- **Goal**: in an expression, a `STR` token followed by `STR` tokens forms one string node with the joined bytes; over
  254 bytes → BCC2 error (`string longer than 254 bytes` style). `BCC` and `BCC3` unchanged.
- **Definition of Done**: BCC2's `.IR` for a source with joined literals equals `bc --ir`; BCC2.PRG rebuilt and the
  discs that carry it updated as the repo's build does; the existing BCC2 identity corpus still passes.
- **Tests**: e2e (BC64) — a small program with joined literals (two lines, three pieces) compiled by BCC → BCC2 gives the
  same `.IR` as `bc --ir`; an over-254 join fails with the message. Keep new e2e tests short (tens of seconds).
- **Tests to modify**: None

### T3 — Reflow bcOS (`bcos.basm`)
- **Depends on**: —
- **Complexity**: Low
- **Files**: `src/bc81asmc/bcOS/bcos.basm`
- **Goal**: every line ≤ 80 (split `.db` lists, rewrap `;` comments). `bcos_v1_2_0.b81` byte-identical.
- **Definition of Done**: rule holds for the file; rebuilt ROM identical to master's; CRLF/LF kept.
- **Tests**: none new (T8 covers the rule); existing unit + e2e quick pass.
- **Tests to modify**: None

### T4 — Reflow bdos (`bdio.b`, `bdio.h`, `bdos.b`, `calc.b`, `format.b`)
- **Amended in**: A3
- **Depends on**: —
- **Complexity**: Medium (A3: a small code change in bdio, BDOS.SYS changes)
- **Files**: those five files.
- **Goal**: every line ≤ 80: rewrap comments, wrap long calls/`printf` lists/expressions after a comma or operator,
  shorten parameter names of the long function headers and their prototypes where that fits; `bdio_new_fdesc` takes its
  values through a struct-like block in memory (the caller writes them, the function reads them) so its header and
  prototype fit on one line (Decision 3, owner A3). Behaviour unchanged.
- **Definition of Done**: rule holds; every bdos `.o` and `.prg` except `bdio.o`/`BDOS.SYS` (and the discs that carry
  BDOS.SYS) byte-identical to master's build (A3); the bdos e2e tests (`--changed` quick) pass; the changed outputs and
  their size delta are reported in the task status for the PR.
- **Tests**: none new; existing unit + e2e quick pass.
- **Tests to modify**: None

### T5 — Reflow bcc64 headers (`*.h`)
- **Depends on**: —
- **Complexity**: Low
- **Files**: `basm.h`, `basm2.h`, `basmi.h`, `bcc.h`, `bcc2.h`, `bcc3.h`, `blink.h`, `bofw.h`, `pre.h`, `rdr.h`
- **Goal**: rewrap the doc comments to ≤ 80 (content unchanged). No define/prototype change. `test_bcc64_headers.py` rules
  stay met.
- **Definition of Done**: rule holds for every bcc64 header; outputs byte-identical.
- **Tests**: none new.
- **Tests to modify**: None

### T6 — Reflow the assembler sources (`basm.b`, `basm2.b`, `basmi.b`)
- **Amended in**: A4 (earlier: A1)
- **Depends on**: —
- **Complexity**: Medium
- **Files**: `src/bcc64/basm.b`, `basm2.b`, `basmi.b`
- **Goal**: every line ≤ 80. The tables (`basm_match`, the mnemonic list, the three `basm2_form` literals) and the
  82-character message are written as adjacent literals, one ≤ 80-character line each, so the bytes do not change. For
  the `basm2_form` records, break at record boundaries so the table stays readable.
- **Definition of Done**: rule holds; `basm.prg`/`basm2.prg`, their `.o`, `basm.bdd` byte-identical to master's build;
  the BASM e2e tests pass.
- **Tests**: none new; existing unit + BASM e2e (`--changed`) pass.
- **Tests to modify**: `src/tests/test_basm2_forms.py :: table()` (helper used by `test_every_form_has_its_layout_at_its_id`
  and `test_mv_follows_the_forms_and_every_entry_fits`) — it reads `basm2_form`'s table from the source as one literal per
  branch; AC 1 / C30 write each branch as adjacent literals over several lines, so the helper must join the pieces of a
  branch. Only the parsing changes; the assertions and the expected table stay as they are (A4).

### T7 — Reflow the compiler, linker and library sources (`bcc.b`, `bcc2.b`, `bcc3.b`, `blink.b`, `bofw.b`, `pre.b`, `rdr.b`)
- **Amended in**: A1
- **Depends on**: —
- **Complexity**: Medium
- **Files**: those seven files.
- **Goal**: every line ≤ 80; the long literals (`bcc.b` symbol table, `bcc3.b` runtime-name list and template strings)
  as adjacent literals (C30, #260), breaking at word / `|` template boundaries. Layout only in every file.
- **Definition of Done**: rule holds; `bcc.prg`, `bcc2.prg`, `bcc3.prg`, `blink.prg`, every `.o`, `bcc.bdd` byte-identical
  to master `a85dc29`'s build (A1). BCC/BCC2/BCC3 identity e2e tests pass.
- **Tests**: none new; existing unit + bcc64 e2e (`--changed`) pass.
- **Tests to modify**: None

### T9 — Host `bc`: a parameter list may break after a comma (Superseded by A3)
- **Superseded**: owner A3 — no compiler change; `bdio_new_fdesc` takes its values through memory instead (T4).
- **Amended in**: A2
- **Depends on**: —
- **Complexity**: Medium
- **Files**: `src/bc/bc_grammar.py` (`function_params` / function declaration), `src/bc/tests/`, `docs/03-compiler.md`
  (grammar / line-break rule next to D14), `src/bc/CLAUDE.md` (Rules: line breaks), `docs/specs/memory/design-decisions.md`
  (new **C31**; check master's last C id right before the PR), an e2e test under `src/tests/` for the BC64 side
  (registered in `src/tests/e2e_areas.py`).
- **Goal**: in a function header and a prototype, a line break (plus blanks) may follow the `,` between two parameters,
  as in a call's argument list. Nowhere else in the header (not before `(`, not before `,`). Every compile mode accepts it
  (normal, `--obj`, `--ir`, `--tok` — `--tok` is lexical and needs no change). Existing sources compile byte-identically.
- **Definition of Done**: a header/prototype wrapped after commas compiles to the same `.basm` / `.o` / `.IR` as the
  one-line form; BC64 BCC → BCC2 accepts the wrapped form and its `.IR` equals `bc --ir` (short e2e, tens of seconds,
  modelled on `test_e2e_bcc64_bcc_join.py`); documented as C31.
- **Tests**: unit — wrapped header and wrapped prototype equal the one-line form (normal and `--ir`), break before a comma
  or before `(` still a syntax error; e2e — BCC/BCC2 on a wrapped header.
- **Tests to modify**: `src/tests/e2e_areas.py` — registering the new e2e module (repo rule: every e2e module is listed
  there).

### T8 — Rule check test and source-style notes
- **Depends on**: T3, T4, T5, T6, T7
- **Complexity**: Low
- **Files**: new test in `src/tests/` (e.g. a source-line-rules test), `CLAUDE.md`, `src/bcc64/CLAUDE.md`,
  `src/bdos/CLAUDE.md` (and `src/bc81asmc/CLAUDE.md` if bcOS style is described there).
- **Goal**: a test fails when any tracked in-scope source breaks an `ftool_text` line rule (over 80, a byte that is not
  tab/printable, a one-space line), naming file, line and length. In-scope files are found by pattern (`git ls-files` or a
  directory walk restricted to tracked files), not by a fixed list or count. The 80-character rule (and the joined-literal
  way to write long tables) is written in the style notes.
- **Definition of Done**: the test passes on the reflowed tree and fails on a temp copy with an 81-character line (shown
  in the test itself with a tmp file, or by a helper unit test); `./makesrcdisc` prints no `skipped` line for a
  line-length error.
- **Tests**: unit — the rule check over the tree; a helper test that an over-long line in a temp file is reported.
- **Tests to modify**: None

---

## 5. Verification

1. `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick` per wave.
2. Byte-identity (Decision 5): build all outputs of AC 2 at `origin/master` and at the head in temp copies and compare
   `bcos_v1_2_0.b81`, `BDOS.SYS`, every `.o`/`.prg` on `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`. (A1) **No output may
   differ** — the base is master `a85dc29`, which already has #260's join. (A3) Exception: `bdio.o`, `BDOS.SYS` and the discs that
   carry it, from `bdio_new_fdesc`'s struct-in-memory change; list them in the PR.
3. `cd src && ./buildos && ./makedisc && ./makesrcdisc` — no `skipped` line naming a line-length error (the two #252
   exclusions and over-255-sector skips remain).
4. Full `python3 run_tests.py < /dev/null` once before the push.

---

## 6. Fact-Integrity Checklist

| Check | Status |
|---|---|
| Every AC mapped to a task (AC1 → T3–T7, AC2 → T3–T7 + §5.2, AC3 → T8, AC4 → T8, AC5 → §5.4) | Yes |
| Counts and limits verified against live code (`ca0d274`) | Yes |
| Compiler capabilities probed (multi-line expressions yes, multi-line parameter lists no, adjacent literals no) | Yes |
| External contracts | N/A |
| Open questions empty | Yes (OQ-1 resolved by the owner, option 2 via #260) |
| Tests to modify present on every task | Yes |
| Code-size threshold judged | Yes (Decision 6) |

**Self-review note**: The decision (OQ-1) is the owner's; the plan recommends option 2 and is written against it. The main
risks are (a) BC64 BCC tokenizing a construct wrapped across lines differently from host `bc` — caught by the identity
e2e tests, Assumption 8; (b) line-ending churn on CRLF files in this sandbox (`core.autocrlf=true`); (c) T2 touching the
self-hosted compiler core, where `.IR` identity with `bc --ir` is the safety net.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
|---|---|---|---|
| A1 | missing-fact — host `bc` join already on master (#260, C30) | accepted (probed; commit 0b318e5) | T1 superseded; §1.1 fact, §2.1/§2.3/§2.4 updated |
| A1 | missing-fact — BC64 join shipped in BCC's lexer, not BCC2 | accepted (commit 0b318e5, `test_e2e_bcc64_bcc_join.py`) | T2 superseded; T6/T7 `Depends on` → — |
| A1 | task-change — every output byte-identical to master `a85dc29` (BCC2 included) | accepted | Decision 6, §5.2, T7 DoD amended |
| A1 | missing-fact — re-count on `a85dc29` | accepted (765 lines / 26 files, re-measured) | §1.1 note |
| A2 | wrong-fact / missing-task — `bdio_new_fdesc` header cannot fit by renaming (≥ 86 chars), host `bc` forbids a wrapped parameter list | accepted (counted: `byte f(` + 10 one-letter params = 86; grammar `function_params = variable_declaration.sep_by(comma)`; BCC2 skips LINE markers) | Decision 3 amended; new T9 (C31); T4 amended, depends on T9 |
| A3 | task-change — owner: no compiler change; pass `bdio_new_fdesc`'s values through memory ("simulate a struct") | accepted (owner instruction) | T9 superseded; Decision 3, §2.3, T4 amended (Medium; BDOS.SYS may change) |
| A4 | test-conflict — `test_basm2_forms.py` `table()` parses the form table as one literal per branch | accepted (AC 1 + Decision: tables as adjacent literals deliberately change the source layout the helper reads; table bytes unchanged) | T6 `Tests to modify` amended (helper only, assertions unchanged) |
