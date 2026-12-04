# #212 — Inner-Block Locals in the Function Frame and Direct Address Loads (code size)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: lever 2 of the code-size step (phase 3.1, step 48h of `docs/analysis/08-self-hosted-roadmap.md`), after #211
    (G16 ABI v2, merged in PR #219: the callee moves `sys_stackhead` by its frame F, own variables at `offset − F`).
    The issue names two leaks found in the #209 analysis:
    1.  **Inner-block frames.** Measured on master after #211 (`docs/analysis/07-measurements/generated.py src`): inner `{ }`
        blocks emit **no** `STACKHEAD` move today — `CODE_BLOCK.emit` opens no scope (its `push_scope('BLOCK')` is commented out),
        and every local of a function is a function-wide slot (`FUNCTION_DECLARATION.frame_size` sums every declaration in every
        nested block). The "scope +=" column of the script (4/11/2/1 for BLINK/BASM/BASM2/texted) now counts function prologues
        that are not followed by a call, not block moves. So the first half of AC 1 already holds; what does not hold is
        **slot sharing**: locals of disjoint blocks each get their own slot, so F is the sum of all locals, and a name can't be
        reused (`Variable x was already defined in this scope`).
    2.  **Addresses through `cs:ci`.** When the value that must end in `ds:di` is a constant (number or string label), it is
        loaded into `cs:ci` and copied: (a) `#CONST` (peek) emits `mov cs, hi / mov ci, lo / mov ds, cs / mov di, ci / cal :peek16`
        (+4 B); (b) a **non-commutative** binary operator (`-`, `/`, `%`, `<`, `<=`, `>`, `>=`, `<<`, `>>`) with a constant right
        operand emits `psh cs / psh ci / mov cs, hi / mov ci, lo / mov ds, cs / mov di, ci / pop ci / pop cs` (the issue's
        "`mov cs, hi` / `mov ci, lo` / `psh` / `pop`" pattern). Commutative operators already load a constant right operand straight
        into `dsdi` (`context.hint_loaddsdi`). Counted on master (flat compile, own functions):

        | program | `#CONST` copies | const right operand, non-commutative | other copies (variable/expression, out of scope) |
        | :--- | ---: | ---: | ---: |
        | BLINK | 41 | 70 | 108 |
        | BASM | 0 | 88 | 76 |
        | BASM2 | 29 | 69 | 67 |
        | texted | 0 | 28 | 73 |

*   **Goal**: (1) every `{ }` block is a compile-time scope whose locals live in the enclosing function's frame; blocks that don't
    overlap share slots, so F is the deepest nesting, not the sum; entering/leaving a block emits no code. (2) a constant or label
    that ends in `ds:di` is loaded there directly. Estimated −2–3 % of generated code (issue); most of it comes from (2).
*   **In scope**: `src/bc/bc_ast.py` (scopes, frame size, peek, binary operators), compiler unit tests, one e2e module that runs block
    scopes on the booted system, docs (C2, C8, `docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/analysis/07-self-hosted-compiler.md`
    where it restates the rules), `src/bc/code_size.csv` rows and the size report.
*   **Out of scope**: byte constants for byte stores (owner 2026-12-03: not worth it); variable/expression addresses (the value is
    computed into `csci` by a runtime helper; no constant to load); compare/branch (#213); short variable access (#214); the BC64
    compiler (#106–#108).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc` (compiler), `src/bc/tests`, `src/tests` (new e2e module + `e2e_areas.py`), docs.
*   **New patterns**: a block scope that allocates from the enclosing frame and gives its slots back on exit.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: every program is a bit smaller and behaves as before; B source may now reuse a local name
    in sibling blocks and shadow an outer name in an inner block.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `src/bc` compiler | repo owner (bcichonski) |

```mermaid
flowchart LR
  ast[bc_ast.py: Scope / CODE_BLOCK / frame_size / EXPRESSION_UNARY # / EXPRESSION_BINARY] --> basm[".basm / .o of every B program"]
  basm --> link[blink.py / BLINK] --> prg[".prg, BDOS.SYS on the discs"]
```

Frame of `f(byte a) { if (a) { word w; … } else { byte c; … } byte d; … }` — today F = 1 + 2 + 1 + 1 = 5; after: F = 1 + max(2, 1) + 1 = 4
(w and c share bytes; d is declared after both blocks closed, so it may reuse their bytes too — F is the high-water mark of the
in-order allocation, see §2.4).

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Block moves today | Issue Problem 1: each `{ }` block with locals moves `STACKHEAD` on entry and exit (20–38 per tool) | Live code + measurement on master: `CODE_BLOCK` opens no scope and emits nothing; no block move exists | The first half of AC 1 is already true | Keep AC 1 as a guarded property (unit tests assert no move for blocks); the work is slot sharing. Flag in the PR that the block-move saving was already realised by #211/the existing code, so the size gain comes from part 2 and smaller frames. |
| Scope rules | Issue Proposal: "Scope rules (visibility, shadowing, C-level errors) don't change" | AC 1 ("locals of disjoint blocks share frame slots") + AC 3 ("tests cover shadowing"), docs today: "blocks don't open a scope, names must be unique within a function" | Slot sharing and shadowing need block scopes, which change today's rule | D1: blocks become scopes (C-like). Programs valid today keep compiling and behaving the same, except one that uses a block's local after the block ends (now an error; see D4). Flagged in the PR; overlaps open issue #24 ("block scopes"), which the PR references but does not close. |
| Which copies | Issue Problem 2: "an address argument of `peek`/`poke`-like builtins", 97 in BLINK | Issue Proposal + AC 2: "the operand that ends in `ds:di` is a constant address or a label" | B has no poke operator; 97 counts every `#expr` copy (41 constant); the psh/pop pattern of the problem text is the non-commutative constant operand | D2: both constant cases (peek operand and non-commutative right operand), constants and string labels; variable/expression addresses stay. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` — `Scope`, `Context.push_scope`/`pop_scope`, `CODE_BLOCK.emit`, `local_declarations`, `FUNCTION_DECLARATION.frame_size`/`add_code` (frame-size check), `STATEMENT_RETURN`, `EXPRESSION_CALL` (call scopes inside a block) | Block scopes and the frame high-water mark | Change |
| `src/bc/bc_ast.py` — `EXPRESSION_UNARY.emit` (`#`), `EXPRESSION_BINARY.emit` (non-commutative branch), `isTermWithConst`, `EXPRESSION_CONSTANT`/`EXPRESSION_CONST_STR` (`hint_loaddsdi`) | Direct `ds:di` loads | Change |
| `src/bc/tests/bc_frame_tests.py`, `bc_codegen_tests.py`, `bc_return_tests.py` | Pin today's sequences | Add tests; change only those in Tests to modify |
| `src/tests/test_e2e_frame.py` (model), `src/tests/e2e_areas.py` | Runtime check on the booted system | New module + registration |
| `src/bdos/*.b`, `src/bcc64/*.b`, `src/bc/code/*.b` | B sources; may use a block local after its block (would become an error) | Rebuild; fix such a source by moving the declaration out (D4) |
| `docs/specs/memory/design-decisions.md` C2, C8; `docs/03-compiler.md` (Variables/scope bullets, `return` paragraph); `src/bc/CLAUDE.md` ("`CODE_BLOCK` doesn't open a scope"); `docs/analysis/07-self-hosted-compiler.md` where it restates block rules | Rule text | Change |
| `src/bc/code_size.csv`, `src/bc/history.txt` | Size log | Append (`scripts/code_size.py --record`), one history line |

### 2.4 Key Algorithms & Behaviour

*   **Block scope**: every `CODE_BLOCK` except the function body itself opens a compile-time scope (the function body stays the frame
    scope holding the parameters and its top-level locals). A local declared in a block gets the next free slot of the frame (after
    every slot live at that point in the enclosing scopes), is visible from its declaration to the end of its block (and in inner
    blocks unless shadowed), and its slot is free again when the block closes. Opening or closing a block emits **no** code.
*   **Frame size F** = the high-water mark of that in-order allocation (parameters + hidden variadic count word + the deepest live set of
    locals), computed before the body is emitted (all offsets encode `offset − F`). The existing "frame size error" consistency
    check in `add_code` must compare against the same high-water mark, so a mismatch between the pre-walk and the emission is
    still an internal error. `frame_size(function_data)` keeps its call shape (used by tests).
*   **Lookup / shadowing**: name lookup walks block scopes innermost first, then the frame scope (parameters, then locals as today),
    then globals. A name declared again in the **same** block is still an error (`Variable x was already defined in this scope`).
    A use after the block ends is `Undeclared variable x`.
*   **Calls, returns and nested calls inside blocks** behave exactly as in a function body: a call stores its arguments at
    `STACKHEAD + n` (past the whole frame F, not past the block's live slots), the nested-call shift k (G16 v2, D3 of #211) is
    unchanged, `return` emits `STACKHEAD -= F` only (block scopes add nothing), and a variable read inside a nested-call wrap is
    shifted by k as today. Block locals have negative offsets like every own variable.
*   **Direct `ds:di` loads**: when the operand whose value must end in `dsdi` is a constant (number, char constant) or a string
    constant (label), emit it straight into `dsdi` (`mov ds, hi / mov di, lo` or `.mv dsdi, :label`) instead of `csci` + copy:
    *   `#operand` with a constant operand → load `dsdi`, `cal :peek16`;
    *   non-commutative binary operator with a constant right operand → the left value stays in `csci`, the right one is loaded into
        `dsdi`, no `psh`/`pop`. The constant-0 short-circuits in `logic()` keep working.
    Detection reuses the existing constant test (`isTermWithConst`), so only a bare constant/string operand qualifies.

---

## 3. Key Decisions & Assumptions

*   **D1 (block scopes)**: blocks become C-like compile-time scopes with shadowing allowed in inner blocks and same-block redeclaration
    an error; the function body is the frame scope. Rationale: AC 1 (slot sharing) and AC 3 (shadowing tests) need it; issue #24 asked
    for the same rules ("names declared in it shadow or are unique within it, … slots reused after the block; allocate at function
    entry"). Recorded by amending C2 and C8 in place ("#212") — no new decision id (avoids collisions with parallel stories).
*   **D6 (shadowing warning, A1, owner)**: a declaration in an inner block that shadows an outer local or a parameter compiles as D1 says,
    and the compiler prints a warning on stderr (`bc_log.warning`, like a `#define` redefinition) naming the variable; exit code and
    output unchanged. Rationale: the inner variable silently hides the outer one; the warning makes it visible at host build time
    (and flags B code the future BC64 compiler must handle the same way).
*   **D2 (direct loads)**: both constant patterns of §2.4, numbers and string labels; variable/expression operands keep today's code.
*   **D3 (no block code)**: entering/leaving a block never emits a `STACKHEAD` move; F covers the deepest nesting (the issue's proposal,
    #24's preferred option).
*   **D4 (sources)**: if the rebuild shows a B source that uses a block's local after the block (now an error), move that declaration
    to the enclosing scope in the source; no compatibility mode.
*   **D5 (size record)**: one `code_size.py --record` after the final clean rebuild; the PR body carries old → new bytes for BDOS.SYS
    (`prg/bdos`), BLINK, BASM, BASM2 and texted (AC 4).
*   **Assumption A1**: shadowing a **parameter** in an inner block is allowed (C rule); a top-level local with a parameter's name keeps
    today's behaviour (unchanged, not in scope). Low stakes: it only accepts programs that are errors today.
*   **Assumption A2**: no test outside the Tests to modify lists pins block-local offsets or the copy sequences; anything else found goes
    through an amendment (`Blocked (SPEC: test-conflict …)`).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Block entry/exit code | none | AC 1 | `bc_ast.py` |
| F | high-water mark of in-order slot allocation | AC 1 slot sharing | `bc_ast.py` |
| Shadowing | allowed in inner blocks; same-block redeclaration = error | AC 3, D1 | `bc_ast.py`, C2/C8 |
| Direct loads | constant/char/string operand of `#` and of non-commutative right operands | AC 2 | `bc_ast.py` |
| Size record | `python3 scripts/code_size.py --record` once, after the final rebuild | AC 4 | `src/bc/code_size.csv` |

### 3.2 Open Questions

No open questions. (The two Source Conflict Log items are resolved from the AC and the live code and flagged in the PR.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Compiler: block scopes in the function frame (slot sharing, shadowing) | — | `High` |
| `T2` | Compiler: constants and labels loaded straight into `ds:di` | `T1` | `Medium` |
| `T3` | Docs: C2, C8, 03-compiler, src/bc/CLAUDE.md, doc 07 | `T1` | `Low` |
| `T4` | Full rebuild, size record and size report | `T1`, `T2` | `Low` |
| `T5` | Warning when an inner declaration shadows an outer name (A1) | `T1` | `Low` |

T2 depends on T1 only because both edit `bc_ast.py` and its tests (no parallel edits of one file).

### T1 — Compiler: block scopes in the function frame

*   **Goal**: §2.4 "Block scope", "Frame size F", "Lookup / shadowing", "Calls, returns and nested calls inside blocks".
*   **Depends on**: —
*   **Complexity**: `High` — every program's frame layout; a wrong offset corrupts variables silently.
*   **Pointers**: `src/bc/bc_ast.py` (§2.3), `src/bc/tests/bc_frame_tests.py` (style: behaviour helpers `code_lines`, `body`, `moves`),
    `src/tests/test_e2e_frame.py` (model for the e2e module: one program built flat and with `--obj` + blink, run from the shell),
    `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   blocks are scopes per D1; no `STACKHEAD` move is emitted for any block; F is the high-water mark; the frame-size check holds.
    *   every B program still compiles; if one uses a block local after its block, the source is fixed per D4.
    *   full rebuild: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`.
    *   `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`
        green (the full suite runs at finalize only).
*   **Tests expected** (behaviour, not exact instruction lists — AC 3):
    *   unit (`src/bc/tests`, new tests): sibling blocks reuse the same slot (same offset for two locals in `if`/`else` or two sibling
        blocks) and F shrinks accordingly; nested blocks get distinct slots; a name reused in two sibling blocks compiles; an inner
        declaration shadows an outer local and a parameter, and the outer one is visible again after the block; same-block redeclaration
        is still an error; use after the block is `Undeclared variable`; no `stackheadrll8`/`stackheadroll` is emitted for a block
        (only prologue/epilogue/nested-call wraps); `return` inside a block emits exactly the function epilogue; a call inside a block
        stores its arguments past the whole frame; a block local in a frame ≥ 127 bytes uses the long form correctly.
    *   e2e (new module, area `compiler`, registered in `e2e_areas.py`, not in `HAPPY`; tens of seconds; silent on success, G11): a B program
        run on the booted system checks that sibling-block locals sharing a slot don't disturb outer locals, shadowing reads/writes the
        right variable (inner and outer values both correct afterwards), a nested call and a recursive function inside blocks, and an
        early `return` from a nested block, flat and object mode.
*   **Tests to modify**:
    *   `src/bc/tests/bc_frame_tests.py` :: `TestPrologueEpilogue.test_frame_counts_locals_declared_in_nested_blocks` — reason:
        `w` (if-branch) and `c` (else-branch) are in disjoint blocks, so F drops from 5 to 4 and the offsets it pins change by design (AC 1, D3).
    *   `src/tests/e2e_areas.py` — reason: registers the new e2e module (repo rule).
    *   `src/bc64/testdata/e2e/shared_modules_{ac1,rdr,pre,bofw}_run.golden.txt` — regenerate only (`BC64_UPDATE_GOLDEN=1` for
        `test_e2e_shared_modules`, or `run_tests.py --update-golden`), never hand-edit, and only the progress-dot line may change — reason:
        these goldens keep an unmasked bdio progress-dot line (one dot per 8 sectors), and the programs they load shrink by design (AC 1/AC 4).

### T2 — Compiler: constants and labels loaded straight into `ds:di`

*   **Goal**: §2.4 "Direct `ds:di` loads" (AC 2).
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc_ast.py` — `EXPRESSION_UNARY.emit`, `EXPRESSION_BINARY.emit`/`logic`, `isTermWithConst`,
    `isTermWithConstNumber`, `EXPRESSION_CONSTANT`, `EXPRESSION_CONST_STR`, `context.hint_loaddsdi`; `src/bc/tests/bc_codegen_tests.py`.
*   **Definition of Done**:
    *   `#CONST`, `#'c'`, `#"str"` load `dsdi` directly and `cal :peek16`; `#var`/`#(expr)` unchanged.
    *   `x OP CONST` / `x OP "str"` for every non-commutative operator loads `dsdi` directly with no `psh`/`pop` and no `cs:ci` → `ds:di`
        copy; the result is the same value as before (the `>= 0`, `> 0` short-circuits unchanged).
    *   `hint_loaddsdi` never leaks into a nested emission (reset after use, also on an error path).
    *   full rebuild + `python3 run_tests.py --group unit < /dev/null` + `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` green.
*   **Tests expected**: unit: each non-commutative operator with a constant right operand (no `psh cs` before it, `dsdi` holds the constant);
    a string right operand; peek of a constant and of a string label; peek of a variable keeps the copy; a non-constant right operand keeps
    the stack path. Runtime correctness is covered by the existing e2e suite (every program uses these operators).
*   **Tests to modify**:
    *   `src/bc/tests/bc_codegen_tests.py` :: `TestExpressions.test_binary_sub_non_commutative_uses_stack` — reason: `5 - 3` has a constant right operand,
        which D2 now loads straight into `dsdi` (AC 2).
    *   `src/bc/tests/bc_codegen_tests.py` :: `TestExpressions.test_unary_peek` — reason: `#0xabcd` is a constant address, now loaded straight into `dsdi` (AC 2).
    *   `src/bc64/testdata/e2e/shared_modules_{ac1,rdr,pre,bofw}_run.golden.txt` — regenerate only, progress-dot line only (same reason as T1).

### T3 — Docs

*   **Goal**: the written rules match the code.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `docs/specs/memory/design-decisions.md` C2 ("Variables live on a software stack…") and C8 ("`return` is a direct `ret`…",
    "blocks open no scope" wording); `docs/03-compiler.md` (the "Blocks don't open a new scope … unique within a function" bullet and the
    `return` paragraph "Blocks open no scope (C2, C8)"); `src/bc/CLAUDE.md` ("`CODE_BLOCK` doesn't open a scope…" and the constant-operand
    optimisation bullet, which now also covers non-commutative operators and peek); `docs/analysis/07-self-hosted-compiler.md` wherever it
    states blocks open no scope or describes the `cs:ci` copy as current behaviour (keep measured history as history).
*   **Definition of Done**: C2/C8 amended in place with "(#212)": blocks are scopes, slots of disjoint blocks shared, shadowing rules,
    no block code, F = high-water mark; compiler docs restate it and the direct-load rule. No test parses docs (owner rule).
*   **Tests expected**: none.
*   **Tests to modify**: None.

### T4 — Full rebuild, size record and size report

*   **Goal**: AC 4.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/code_size.py`, `src/bc/code_size.csv`, `src/bc/history.txt`, `docs/analysis/07-measurements/generated.py`,
    the BLINK table-fill check (docs/06 "The BDOS.SYS link and the tables").
*   **Definition of Done**: after a clean full rebuild, `python3 scripts/code_size.py --record` appended rows (only from the final build);
    one line in `history.txt`; `docs/specs/plans/212-Inner-Block-Locals-in-the-Function-Frame-and-Direct-Address-Loads.sizes.md` with old → new
    bytes and % for BDOS.SYS (`prg/bdos`), BLINK, BASM, BASM2, texted and the total, plus the `generated.py` copy counts before/after;
    `python3 scripts/check_memory_map.py` passes. No runtime/library entries are added, so BLINK table fill can only drop (state it).
*   **Tests expected**: none.
*   **Tests to modify**: None.

### T5 — Warning when an inner declaration shadows an outer name

*   **Amended in**: `A1`
*   **Goal**: D6.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `src/bc/bc_ast.py` (`Scope.add_variable` / the block-scope declaration path), `src/bc/bc_log.py` (`warning`),
    `src/bc/bc.py` (`#define` redefinition warning as the model), `src/bc/tests/bc_frame_tests.py` (`TestBlockScopes`),
    `docs/specs/memory/design-decisions.md` C2/C8, `docs/03-compiler.md`, `src/bc/CLAUDE.md`.
*   **Definition of Done**: shadowing an outer local or a parameter from an inner block prints one warning per declaration on stderr
    (`<file>: warning: …` naming the variable), compiles and runs exactly as before; no warning for sibling-block reuse of a name
    (not shadowing) or for a same-block redeclaration (still an error); no B source in the repo triggers it during the full rebuild
    (`cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` prints no shadowing warning); docs mention the
    warning where they state the shadowing rule; unit + `--changed origin/master --tier quick` e2e green.
*   **Tests expected**: unit: shadowing a local and a parameter warns (stderr captured, test silent); sibling reuse and a non-shadowing
    nested declaration don't warn; the generated code is the same as without the warning.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` — no errors, asserts hold.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null`.
*   **Wave loop**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Full suite (finalize only)**: `python3 run_tests.py < /dev/null` — incl. BASM/BLINK on the BC64 (`test_e2e_bcc64_blink_bdos`) and smoke.
*   **Observable**: `python3 docs/analysis/07-measurements/generated.py src` shows 0 constant-address copies; programs smaller than the
    latest `code_size.csv` rows.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | Yes | counts from `generated.py` and a flat compile of the staged sources on master 2c2e3c6 |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1/A2 low-stakes, handled in-plan / by amendment |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the issue was written assuming blocks move `STACKHEAD`; they don't, so the deliverable of part 1 is slot sharing +
shadowing (block scopes, overlapping #24), and the size gain is mostly part 2 — the PR must say so and report the real numbers. Riskiest
point: block-local offsets relative to F inside call scopes and nested-call wraps (`Scope` offset arithmetic: call scopes start at the
frame end, block scopes allocate inside the frame); T1's e2e covers it on the real machine.

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner missing-task: warn on shadowing | Accepted: owner decision; shadowing stays legal (AC 3 unchanged), a stderr warning is added | D6 added; new task T5 (Low); docs touched by T5 |
