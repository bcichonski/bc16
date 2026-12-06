# Compiler: C-Like Operator Precedence, Unary Scope and Logical `||` — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `src/bc/bc_grammar.py` binds, tightest to loosest: unary → `* / %` → `+ -` → `& |` → `<< >>` → `&& ||` →
    `< <= > >=` → `= !=`. A unary operator takes the whole rest of the expression (`expression_unary_act = seq(unary_operator,
    expression)`), so `!x + 1` is `!(x + 1)` and `#p + 1` is `#(p + 1)`. `||` is emitted as `or csci, dsdi` (bitwise, not 0/1),
    while `&&` gives 0/1. The docs (`docs/03-compiler.md` "Operators", `src/bc/CLAUDE.md`, `src/bdos/CLAUDE.md`) carry this
    as "quirks".
*   **Goal**: B binds like C: unary → `* / %` → `+ -` → `<< >>` → `< <= > >=` → `= !=` → `&` → `|` → `&&` → `||`, all
    left-associative; a unary operator applies to one unary/term operand; `||` gives 0/1 like `&&`. The language version
    goes from **B 1.4** to **B 1.5**.
*   **Owner instruction (mid-run, 2026-12-05)**: *"be carefull to scan every .b file and adjust operator precedence if
    needed!"* — every B source the repo compiles (and every B program embedded in tests and docs) is scanned mechanically for
    expressions whose parse changes, and each one is either parenthesised (to keep its old meaning) or shown to mean the
    same under the new rules. T2 owns this.
*   **In scope**: grammar, `||` codegen, the B sources the scan flags, the language version string, docs/decisions, tests.
*   **Out of scope**: short-circuit evaluation for `&&`/`||` (both operands are still evaluated, C22's note stays), a unary
    minus, assignment as an expression, any other codegen change. The BC64 compiler (#106–#108) doesn't exist yet; it
    inherits B 1.5 through the docs (T4).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc` (grammar, AST codegen for `||`, version strings), possibly `src/bdos`/`src/bcc64` sources
    the scan flags, docs.
*   **New patterns / abstractions**: one grammar level per C precedence level; a reusable precedence-audit script that
    compares the expression trees of two grammar versions over every B source.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: `a < b && c < d` is `(a < b) && (c < d)`; `!x + 1` is `(!x) + 1`; `#p + 1` is
    `(#p) + 1`; `x & 1 = 0` is `x & (1 = 0)` (as in C); `a || b && c` is `a || (b && c)`; `x <- 2 || 0;` stores 1. Every
    program's behaviour is unchanged.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `src/bc` host compiler | bcichonski |

```mermaid
flowchart LR
  SRC[".b sources (bdos, bcc64, bc/code, e2e testdata)"] --> PRE["bc.py preprocess"] --> GR["bc_grammar.py (C levels)"] --> AST["bc_ast.py EXPRESSION_* emit"] --> BASM[".basm"]
  AUD["precedence_audit.py (T2)"] -->|old grammar at a git ref vs working tree| SRC
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_grammar.py` | expression levels `expression_unary` … `expression_equality`, `binary_*` operator parsers | Change: C levels, unary recursion on itself, `&` not matching `&&`, `\|` not matching `\|\|` |
| `src/bc/bc_ast.py` `EXPRESSION_BINARY` (`emit`, `logic`, `emit_and`), `emit_condition`, `unwrap_condition` | `\|\|` codegen; the condition path for a top-level `&&`/`\|\|` (C22) | Change: `\|\|` value = 0/1; truth-only uses keep the raw `or` |
| `src/bc/bc.py` (argparse description), `bc_ast.py` (text-asm error "not part of B 1.4") | language version strings | Change: B 1.5 |
| `src/bc/tests/bc_tests.py`, `bc_codegen_tests.py`, `bc_condition_tests.py` | grammar AST shape tests, codegen, condition shapes | add tests; listed ones modified (see T1) |
| `src/bdos/stdmem.b` (`if (Pnext && count > 0)`) | the only library expression whose parse changes (scan result, §2.4) | Reference: keep (same truth value, new parse is the intended one) |
| `docs/analysis/07-measurements/` | home of measurement scripts | New: `precedence_audit.py` |
| `docs/03-compiler.md` (version line, "Operators" table + quirk note, condition notes), `src/bc/CLAUDE.md` ("Language quirks"), `src/bdos/CLAUDE.md` ("B quirks"), `docs/specs/memory/design-decisions.md` (new C24), `docs/analysis/07-self-hosted-compiler.md` (open decision 2, "quirks included"), `docs/analysis/08-self-hosted-roadmap.md` ("Not in this plan: #18") | docs | Change |
| `src/tests/test_e2e_precedence.py` (new), `src/tests/e2e_areas.py` | run-time proof of the new precedence | New + register |

### 2.4 Key Algorithms & Behaviour

*   **Levels** (tightest → loosest), each a left-associative chain of the existing `EXPRESSION_BINARY(operand1, arguments)`
    shape: unary (`#` `!` `~`, prefix, right-recursive: `!!x`, `#~x`) → `* / %` → `+ -` → `<< >>` → `< <= > >=` → `= !=` →
    `&` → `|` → `&&` → `||`. Parentheses and calls are terms as today. `=` is still equality.
*   **Operator tokens**: `&` must not consume the first character of `&&` and `|` not of `||` (today the alternatives
    happen to backtrack; the new order puts `&`/`|` *inside* `&&`/`||`, so the token parsers must be explicit). `<` and `<<`,
    `>` and `>>`, `<=`/`<-` already work and must keep working (`x <- a < b;`).
*   **`||` value**: 0 or 1 in `csci`, like `&&`. A chain `a || b || c` normalises once, after its last `||`.
    **Truth-only uses keep the raw `or csci, dsdi`**: the top-level `||` of an `if`/`while` condition (C22 already branches on
    its flags), and a `||` chain that is directly an operand of `&&`, `||` or `!` (those only test non-zero). This keeps the
    code-size cost to the value contexts (assignment, `return`, argument, arithmetic/comparison operand). A trial patch that
    normalised every `||` cost +525 B over all programs (BASM +135 B); the truth-only rule must not be larger.
*   **Codegen shape otherwise unchanged**: the deeper nesting (9 binary levels instead of 7) adds wrapper nodes only;
    `unwrap_condition`, `isTermWithConst`, `isTermWithConstNumber` and `const_number` must keep seeing through them, so a
    program with no flagged expression compiles to byte-identical `.basm` except where `||` is in a value context.
*   **Scan result (trial, 2026-12-05, base `f3c5e3c`)**: a prototype of the new grammar compared against the old one over
    the preprocessed text of all 64 tracked `*.b`/`*.h` (src/bdos, src/bcc64, src/bc/code, src/bc64/testdata/e2e) found
    **one** changed expression: `src/bdos/stdmem.b` `if (Pnext && count > 0)` — old `(Pnext && count) > 0`, new
    `Pnext && (count > 0)`. Both are true exactly when `Pnext ≠ 0` and `count ≠ 0` (unsigned `count > 0` ⇔ `count ≠ 0`;
    `&&` is 0/1), and the new parse is what the author meant, so the source stays as is. `src/bc/code/expressions.b`
    (`5 + 8 * 7 - 3`, not a program) parses with neither grammar and is not compiled by anything. B programs embedded in
    Python tests: `bc_condition_tests` `!x <op> 0x23`, `!!x = 0x23`, `a || b && c` change parse; markdown: only the quirk
    example `!a = b` in `docs/03-compiler.md` and bit formulas (`hi << 8 | lo`) that already read the C way.
*   **Run-time check**: every program keeps its behaviour; the full e2e suite (BASM/BLINK/bdos tools) is the proof, plus
    a new e2e program that prints the value of one expression per precedence pair, `||` values and unary-scope cases,
    with the expected values computed in Python by C rules.

---

## 3. Key Decisions & Assumptions

*   **D1 — C precedence, B 1.5.** The issue's order exactly; the version string becomes `v1.5 (B 1.5)`. New design decision
    **C24** (check `origin/master`'s last `### C` id before the PR; parallel stories collide on ids).
*   **D2 — `&` and `|` below `=`/`!=` as in C** (the issue's order). `x & 1 = 0` now means `x & (1 = 0)`; the docs say so and
    recommend parentheses for mask tests. Deliberately the C trap, chosen by the issue.
*   **D3 — `||` is 0/1 only where the value is observable** (§2.4). Truth-only uses keep the raw `or`. Same truth value
    everywhere, smaller code.
*   **D4 — `stdmem.b` stays unchanged** (§2.4: same truth value, intended parse). Owner instruction followed by the scan
    (T2) plus run-time proof (full e2e). Any further hit the T2 script reports on the live tree must be parenthesised to
    keep its old meaning unless the plan's equivalence argument applies, and listed in the PR.
*   **D5 — no short-circuit.** `&&`/`||` still evaluate both operands (C22); out of scope.
*   **D6 — the roadmap's "keep the quirks in B 1.4" recommendation (07 open decision 2, 08 "Not in this plan: #18") is
    overridden by the owner running #18 now**, before any BC64 compiler code exists, so nothing is built twice. Flagged in
    the PR; docs updated (T4).
*   **D7 — Size log skipped: estimated code-length change ≤ 2 %** (trial: +525 B of 260,872 B = +0.2 % with every `||`
    normalised; the largest program, BASM, +0.55 %). `src/bc/code_size.csv` is left alone.
*   **D8 — the audit script is kept** in `docs/analysis/07-measurements/` (metrics/analysis only, no test runs it, no CI
    gate), so a later grammar change can repeat the scan.
*   **Assumption A1** — the trial's codegen growth is all `||` value contexts and the stdmem line; T1/T2 confirm it with
    `code_size.py` on the live tree. No correctness impact (run-time proof covers it).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Precedence | unary > `*/%` > `+-` > `<<>>` > `< <= > >=` > `= !=` > `&` > `\|` > `&&` > `\|\|` | issue | `bc_grammar.py` |
| Language version | B 1.5 / bc v1.5 | AC-3 | `bc.py`, `bc_ast.py` message, docs |
| `\|\|` value | 0/1 (value contexts) | AC-1, D3 | `bc_ast.py` |
| Decision id | C24 | next free C id on master `f3c5e3c` | `design-decisions.md` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Grammar to C precedence, unary scope, `\|\|` 0/1 | — | `High` |
| `T2` | Precedence audit script and the scan of every B source | `T1` | `Medium` |
| `T3` | Run-time e2e test of the new precedence | `T1` | `Medium` |
| `T4` | Docs, design decision C24, version notes | `T1` | `Low` |

### T1 — Grammar to C precedence, unary scope, `||` 0/1

*   **Goal**: the compiler parses B with C precedence (§2.4), a unary operator applies to one operand, `||` gives 0/1 in
    value contexts and keeps the raw flags in truth-only uses, and the version reads B 1.5.
*   **Depends on**: —
*   **Complexity**: `High` (the parser of every program; a wrong level silently miscompiles).
*   **Pointers**: `src/bc/bc_grammar.py`, `src/bc/bc_ast.py` (`EXPRESSION_BINARY.emit`/`logic`/`emit_and`, `emit_condition`,
    `unwrap_condition`), `src/bc/bc.py` (description), `bc_ast.py` text-asm error message.
*   **Definition of Done**: AC-1 behaviours hold; `python3 scripts/code_size.py` on the tree shows changes only in programs
    with a `||` in a value context or the stdmem line (record the per-program delta in the task notes; the total must not
    exceed the trial's +525 B); `src/bc/CLAUDE.md`'s two quirk bullets are replaced by the new rules (that file documents the
    grammar for this folder).
*   **Tests expected** (unit, `src/bc/tests/`): one grammar test per adjacent pair of levels (the tighter operator ends up
    nested inside the looser one, either order of appearance), left associativity on a level (`a - b - c`), unary scope
    (`!x + 1`, `#p + 1`, `~x & y`, `!!x`, `#~x`), `&&`/`&`, `||`/`|` tokenisation, `x <- a < b;` still an assignment, `||`
    value 0/1 codegen in assignment/return/argument, raw `or` kept in a condition and as an operand of `&&`/`!`, normalised
    once per `||` chain. Tests stay silent (G11).
*   **Tests to modify**:
    *   `src/bc/tests/bc_tests.py :: TestGrammar.test_expression_variable` — pins the 7-level `EXPRESSION_BINARY` nesting of a bare term; now 9 levels (D1).
    *   `src/bc/tests/bc_tests.py :: TestGrammar.test_function_def` — same nesting pin (D1).
    *   `src/bc/tests/bc_tests.py :: TestGrammar.test_function_call` — same nesting pin (D1).
    *   `src/bc/tests/bc_condition_tests.py :: TestConditionNegation.test_not_inverts_comparison_jump` — `!x <op> 0x23` meant `!(x <op> 0x23)`; now `(!x) <op> 0x23` (AC-1 unary scope): the test must parenthesise to keep checking that `!` inverts a comparison jump.
    *   `src/bc/tests/bc_condition_tests.py :: TestConditionNegation.test_double_not_restores_jump` — `!!x = 0x23` meant `!!(x = 0x23)` (AC-1 unary scope): parenthesise to keep its intent.
    *   `src/bc/tests/bc_condition_tests.py :: TestConditionLogic.test_chain_ending_in_and_keeps_earlier_or_value` — `a || b && c` is now `a || (b && c)` (AC-1): write it `(a || b) && c` to keep checking a chain that ends in `&&`.
    *   `src/tests/test_e2e_conditions.py :: ConditionTests.test_conditions_eq_ne`, `test_conditions_gt_ge`, `test_conditions_lt_le` — the generated program writes `if(!%s)` / `if(!!%s)` around a comparison text, which meant `!(cmp)` and is now `(!x) <op> k` (AC-1 unary scope). Only `function_source`'s two `!` lines get parentheses (`!(%s)`, `!!(%s)`); expected values, golden and every other line stay unchanged. (Trial full run: these 3 are the only e2e failures; no golden or progress-dot line moved.)

### T2 — Precedence audit script and the scan of every B source

*   **Goal**: the owner's "scan every .b file": a script compares, for every expression, the tree the grammar at a git ref
    (default `origin/master`) builds with the tree the working-tree grammar builds, and reports each difference as
    `file:line: old-tree / new-tree`. It covers every tracked `*.b` and `*.h` (preprocessed like `bc.py` does, includes not
    expanded so every file is reported once, `#define` values substituted), the B programs inside string literals of tracked
    Python test files that parse as a program (format placeholders expanded where possible, otherwise listed as skipped),
    and fenced/inline B examples in tracked markdown outside `docs/specs/plans/` and `docs/CHANGELOG.md`.
*   **Depends on**: `T1`.
*   **Complexity**: `Medium`.
*   **Pointers**: `docs/analysis/07-measurements/` (style of `objsize.py`/`blinkfill.py`: docstring with usage, stdlib +
    parsy only, loads the base grammar by file path from `git show <ref>:src/bc/bc_grammar.py` into a temp dir together
    with that ref's `bc_ast.py`), `src/bc/bc.py` `preprocess`.
*   **Definition of Done**: the script runs from the repo root in < 1 min; its report on the final tree lists only
    differences that are (a) the stdmem line of §2.4 (kept per D4), (b) the test snippets T1 already adapted, (c) docs
    examples T4 rewrites or that already read the C way. Any other hit in a `.b`/`.h` is parenthesised to keep its old
    meaning (or argued equal like D4) in this task, and named in the task notes. The full report is pasted into
    `docs/specs/plans/18-Compiler-C-Like-Operator-Precedence.audit.md` (new file) with the verdict per hit.
*   **Tests expected**: none in the suites (D8, analysis script). Self-check: on a scratch file with the §1.1 examples the
    script reports each of them.
*   **Tests to modify**: None.

### T3 — Run-time e2e test of the new precedence

*   **Goal**: AC-2's "verified at run time" and AC-1 on the real CPU: one B program, compiled with `bc --obj` + blink
    (follow `test_e2e_conditions.py`), prints the value of expressions covering each adjacent precedence pair, both unary
    scopes (`!x + 1`, `#p + 1`, `~x & y`), `||`/`&&` values (0/1) in assignment, argument and return, `||` and `&&` mixed
    chains, and `if`/`while` with unparenthesised `a < b && c < d`; Python computes the expected values by C rules.
*   **Depends on**: `T1`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/test_e2e_conditions.py` (model), `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py` (register the
    module, area `compiler`; not SLOW).
*   **Definition of Done**: new module passes in < 60 s; registered in `e2e_areas.py`; passes in `--tier quick`.
*   **Tests expected**: e2e, as the goal. Silent on success (G11).
*   **Tests to modify**: `src/tests/e2e_areas.py` — register the new e2e module (test-guard counts this file as a test; new entry only).

### T4 — Docs, design decision C24, version notes

*   **Goal**: AC-3: the docs describe B 1.5's precedence; the "quirks" notes are gone.
*   **Depends on**: `T1`.
*   **Complexity**: `Low`.
*   **Pointers**: `docs/03-compiler.md` (version line 4, "Operators" table and the "unusual precedence" note, the text-asm
    error example's "B 1.4", the condition section's `||` wording), `src/bdos/CLAUDE.md` "B quirks" (comparisons in
    parentheses become a style note, not a necessity; warn about `&`/`|` below `=`), `docs/specs/memory/design-decisions.md`
    (new **C24**: context, decision, levels table, `||` 0/1 + truth-only rule, unary scope, scan result, B 1.5),
    `docs/analysis/07-self-hosted-compiler.md` (open decision 2 → decided by #18; "quirks included" → B 1.5 rules),
    `docs/analysis/08-self-hosted-roadmap.md` ("Not in this plan: #18 …" → done, B 1.5). Leave CHANGELOG and older
    decisions' history text alone.
*   **Definition of Done**: no doc outside history (CHANGELOG, plans, older decisions) still says comparisons bind looser
    than `&&`, unary takes the rest, `||` is bitwise, or the current version is B 1.4; table matches §3.1.
*   **Tests expected**: none (no tests pinned to docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick` at wave
    barriers; the full `python3 run_tests.py < /dev/null` once before the PR.
*   `python3 docs/analysis/07-measurements/precedence_audit.py` → only the hits T2's audit file explains.
*   `python3 scripts/code_size.py` → only `||`-value programs / stdmem users change, total ≤ +525 B (D7: no `--record`).
*   Build all (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`): bdos, BASM, BLINK, texted, calc,
    theodore build and their e2e tests pass.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Directionality/ordering meaning | N/A | Internal |
| Every `Assumption` linked to an Open Question | Yes | A1 has no correctness impact (run-time proof) |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, with DoD and tests | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the scan and the `Tests to modify` list come from a trial patch of the grammar run against the
whole repo (unit suite + full suite), so the risk is in the details the trial skipped: the truth-only `||` rule (D3)
and the token parsers for `&`/`|` next to `&&`/`||`. T1 must keep every condition shape test (C22) passing untouched
except the three listed. AC-2's "golden tests in #15" no longer exist (#15 became `code_size.csv`, no tracked `.basm`):
`code_size.py` plus the full e2e suite stand in for them.

---

## 7. Amendment Log

| Id | Date | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
