# Branch on Compare Flags Directly Plan (#213)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code, pseudocode or line
> numbers; the implementation agent discovers the **how** against live code. See §4.

---

## 1. Problem Statement

*   **Context**: `if`/`while` on a comparison compiles to *compare → 0/1 in A → word in `csci` → test the word again →
    `jrx z`*. For `if (x = 0x23)` that is `mov ds/di` (4 B) + `cal :eq16` (3) + `mov cs, 0x00` + `mov ci, a` (4) +
    `mov a, cs` + `or ci` (4) + `jrx z` (4) = 19 B, and `!=`, `<`, `<=` add a `dec a`. The helper `cal` goes through the
    bcOS metacall (`os_metacall` → `os_call`, 6 pushes, a `poke16`), so it is also slow. The #209 analysis puts
    compare → word → test at about 4 % of generated code plus 2 % for the helper calls.
*   **Goal**: in a **condition context** (`if`, `while`) a comparison compiles to one CPU compare plus one conditional jump,
    with no 0/1-to-word step and no helper call; compares against a constant never `psh`/`pop` the left operand; the
    compare helpers' A/`Z` contract is documented; the size change is recorded and reported.
*   **In scope**: condition emission for `if`/`while` (comparison, unary `!`, top-level `&&`/`||`, anything else);
    constant-left comparisons; the helpers' contract docs (runtime, ROM, docs); a new design decision; code-size record
    and PR size report.
*   **Out of scope**: value-context code (`x <- a = b;`, arguments, `return a < b;`) stays **byte-identical**; B
    semantics (no short-circuit for `&&`/`||`, unary `!` takes the rest of the expression, comparisons bind looser than
    `&&`/`||`); the `else`-skip `xor a; jrx z`; constant folding; the ROM's code bytes.

### 1.1 Technical Summary

*   **Touched projects**: compiler `src/bc/bc_ast.py` (`STATEMENT_IFELSE`, `STATEMENT_WHILE`, a new condition emitter);
    comments in `src/bc/runtime.basm` and `src/bc81asmc/bcOS/bcos.basm`; docs `docs/03-compiler.md`,
    `docs/04-bcos.md`, `src/bc/CLAUDE.md`, `docs/specs/memory/design-decisions.md` (new **C22**); `src/bc/code_size.csv`.
*   **New pattern**: "emit as a condition": an expression emitted for a branch jumps to the false label on the CPU flags
    instead of producing a word.
*   **Infrastructure changes**: none (no new runtime section, no ROM byte change, no BLINK table growth).
*   **End-state observable behaviour**: every program behaves exactly as before and is smaller; `if (x = 0x23)` is
    `sub csci, 0x0023` + `jrx nz, :else` (9 B instead of 19 B).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `bc` compiler (`src/bc/`) | repo owner (bcichonski) |
| bcOS ROM metacalls #21–#23 (`gt16`, `gteq16`, `eq16`) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
    B[".b source"] --> P["bc_grammar (parsy AST)"]
    P --> IF["STATEMENT_IFELSE / STATEMENT_WHILE"]
    IF -->|"new: emit as condition"| COND["condition emitter (bc_ast)"]
    COND -->|"comparison"| CPU["sub csci,dsdi / sub csci,imm + jrx t"]
    COND -->|"other expression"| VAL["EXPRESSION_*.emit (value, unchanged)"]
    VAL -->|"value comparisons only"| RT["runtime.basm eq16/gt16/gteq16"]
    RT --> ROM["bcOS metacall #21..#23 (ROM)"]
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant S as STATEMENT_IFELSE/WHILE
    participant C as condition emitter
    participant E as expression emit
    S->>C: emit condition(expr, false label)
    C->>C: unwrap parentheses / single-operand levels
    alt comparison L op R
        C->>E: L into csci (R into dsdi unless numeric immediate)
        C-->>S: sub ... + one jrx to false label
    else unary ! X
        C->>C: condition(X) with the jump negated
    else top-level && / ||
        C->>E: value code without the final word conversion
        C-->>S: jrx on Z
    else anything else
        C->>E: value code
        C-->>S: mov a, cs / or ci / jrx z (today's test)
    end
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Value of a comparison | AC 1: "Value contexts (`x <- a = b;`) still get 0/1" | `bc_ast.py` `logic()`: `=`, `>`, `>=` give 0/1; `!=`, `<`, `<=` give 0/0x00ff (`dec a`); `!= 0` and `> 0` give the left value itself; `>= 0` gives 1 | "still" describes today's code, which is 0/non-zero, not strictly 0/1 | Value contexts are left **byte-identical** (D5); normalising to 0/1 would add bytes and is not asked for. Flag in the PR. |
| `&&`/`||` operands | Issue Proposal: condition context includes "`&&`/`||` operands" | B semantics (issue: "`&&`, `||` keep their B semantics"): both operands are always evaluated; operands can have side effects (`getswitch(...) = 1`) | Branching per operand needs short-circuit evaluation, which changes semantics | Top-level `&&`/`||` branch on the flag of their own result (D3); their comparison operands keep the value path. AC 1 (if/while on a comparison) is fully met. Flag in the PR. |
| Helpers "also set Z" | Issue Proposal: make `eq16`… also set `Z` | `bcos.basm` #21–#23 end with `xor a` (Z=1) or `mov a, 0x01` (MOV into A updates Z, Z=0); `ret`, `cal`, `os_call`'s tail and `runtime.basm`'s wrappers change no flags after it; `runtime.basm` `mseek` already relies on it (`clr :gteq16` + `jmr nz`) | The contract already holds | No code change to the helpers: document it (runtime, ROM comments, docs) and guard it with a test (D4). |
| Compare against a constant without `psh`/`pop` | AC 2 | Since #212 a constant/string **right** operand is loaded straight into `dsdi` (`emit_dsdi_const`) | Only a constant **left** operand with a non-constant right one still goes through `psh`/`pop` | D2: constant-left comparisons are swapped (mirrored operator). Tests pin both sides. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` — `STATEMENT_IFELSE`, `STATEMENT_WHILE` | emit `mov a, cs` / `or ci` / `jrx z` after the expression | Change: call the condition emitter |
| `src/bc/bc_ast.py` — `EXPRESSION_BINARY.emit` / `logic()`, `EXPRESSION_UNARY`, `isTermWithConst`, `isTermWithConstNumber`, `emit_dsdi_const` | value code of comparisons, `!`, `&&`, `||`; constant detection | Reference / reuse; value output must not change (except D2 swap for `=`/`!=`) |
| `src/bc/bc_grammar.py` | precedence: `expression_equality` → `comparision` → `logic` → … each an `EXPRESSION_BINARY` with an empty `arguments` when there is no operator; parentheses are `EXPRESSION_TERM(term=<expr>)` | Reference (unwrapping rules) |
| `src/bc/runtime.basm` — `gt16`, `gteq16`, `eq16` sections; `mseek` (hand-written caller) | helper wrappers around metacalls 0x21–0x23 | Comments only (contract: A and `Z`), lines ≤ 80 chars (BASM's RDR limit) |
| `src/bc81asmc/bcOS/bcos.basm` — #21–#23 | the real compare code (unsigned) | Comments only, keep CRLF; ROM bytes unchanged |
| `src/bc/tests/bc_codegen_tests.py` (`TestControlFlow`, `test_comparison_operators_call_library`) | pin if/while on plain variables and value comparisons | Add tests; existing ones must keep passing |
| `src/bc/tests/bc_runtime_bcos_tests.py` | assembles `bcos.basm` in-process | Model for the `Z`-contract test |
| `src/tests/test_e2e_blocks.py`, `src/tests/e2e_areas.py` | e2e model (flat + `--obj`/blink program run from the shell); area registry | New e2e module + registration |
| `docs/03-compiler.md` ("How the generated code works", runtime table), `docs/04-bcos.md` (metacall list), `src/bc/CLAUDE.md` (code model), `docs/specs/memory/design-decisions.md` | rule text | Change + new C22 |
| `scripts/code_size.py`, `src/bc/code_size.csv` | size log | `--record` |
| `docs/specs/plans/214-…sizes.md` | model for the size report | New `213-…sizes.md` |

### 2.4 Key Algorithms & Behaviour

**Unsigned compare by subtraction (verified).** The ROM helpers compare unsigned (high byte by `sub` + carry, then low
byte). The 16-bit `sub` (`sub csci, dsdi` 3 B, `sub dsdi, csci` 3 B, `sub csci, 0xHHHH` 5 B) sets `Z` = (result == 0)
and `C` = unsigned borrow (`sub_flags` in `bc8183_cpu.py`; docs/02 "16-bit ALU"). So with L in `csci` and R in `dsdi`:

| Condition true when | Compare | Jump to the false label |
| :--- | :--- | :--- |
| `L = R` | `sub csci, dsdi` | `jrx nz` |
| `L != R` | `sub csci, dsdi` | `jrx z` |
| `L < R` | `sub csci, dsdi` | `jrx nc` |
| `L >= R` | `sub csci, dsdi` | `jrx c` |
| `L > R` | `sub dsdi, csci` | `jrx nc` |
| `L <= R` | `sub dsdi, csci` | `jrx c` |

**Numeric immediate R = k** (an `EXPRESSION_CONSTANT`, incl. chars): no `dsdi` load; `=`, `!=`, `<`, `>=` use
`sub csci, k`; `>` and `<=` use `sub csci, k+1` with `jrx c` / `jrx nc` (L > k ⇔ L ≥ k+1), only for k < 0xffff (k = 0xffff
uses the register form). A string constant R keeps the `dsdi` load (`emit_dsdi_const`) and the register form.

**Constant 0** keeps today's short forms, as a truth test of L (`mov a, cs` / `or ci`): `= 0` and `<= 0` jump on `nz`,
`!= 0` and `> 0` jump on `z`, `>= 0` is always true (no jump; L is still evaluated). `< 0` (always false) may use the
general form.

**Constant left operand** (L constant, R not): swap to `R op' L` with the mirrored operator (`=`→`=`, `!=`→`!=`, `<`→`>`,
`>`→`<`, `<=`→`>=`, `>=`→`<=`). Safe because a constant has no side effects. In **value** context only `=`/`!=` are
swapped (same operator, same value); mirrored relational swaps change the value (0/1 vs 0/0xff) and are not done there.

**Condition emitter**, given an expression, a false label and a negation bit:
1.  Unwrap: an `EXPRESSION_BINARY` with no `arguments` → its `operand1`; an `EXPRESSION_TERM` whose `term` is an
    expression (parentheses) → that expression. A `str` term (a variable) or a call is not unwrapped.
2.  A **single comparison** (exactly one `(op, R)` pair, op in `= != < <= > >=`) → the table above.
3.  Unary `!` X → the condition of X with the negation bit flipped (`!` takes the rest of the expression, as today).
4.  A binary chain whose **last** operator is `&&` or `||` → the value code of the chain without the trailing word
    conversion/re-test: after `&&` the flags of its final `and 0x01` (Z = false), after `||` the flags of `or csci, dsdi`
    (16-bit Z = false); then `jrx z` (`jrx nz` when negated). Both operands are still evaluated, in order.
5.  Anything else (variable, call, arithmetic, chained comparison `a = b = c`, unary `#`/`~`) → its value code, then
    today's `mov a, cs` / `or ci` / `jrx z` (`jrx nz` when negated).
6.  Negation of a comparison picks the opposite jump (`z`↔`nz`, `c`↔`nc`); "always true" negated is an unconditional
    jump (`xor a` / `jrx z`), "no jump" otherwise.

Behaviour must be identical to today's for every input: the truth of every comparison form equals the truth of its
current value (non-zero = true).

---

## 3. Key Decisions & Assumptions

*   **D1 — Condition comparisons use the CPU, not the helpers.** In `if`/`while` a comparison is a 16-bit `sub` plus one
    `jrx` (table §2.4). It is both the smallest form (7 B register / 9 B immediate after the operands, vs 15–20 B) and
    the fastest (no metacall). This is the issue's "use the CPU compare directly"; it applies to every comparison in a
    condition, not just immediates, because the register `sub` is as small as the `cal`.
*   **D2 — Constant operands never go through `psh`/`pop`.** Right constants already load into `dsdi` (#212); numeric
    right constants in conditions use the immediate `sub`; constant-left comparisons are swapped (mirrored in
    conditions; `=`/`!=` only in value context).
*   **D3 — `&&`/`||` keep B semantics.** No short-circuit; operands are evaluated as today. Only a top-level `&&`/`||`
    in a condition drops its word conversion and branches on the flags of its last instruction.
*   **D4 — Helper contract: A = 1/0 and `Z` = 1 iff A = 0 (false).** It already holds through the ROM (#21–#23 end with
    `xor a` / `mov a, 0x01`, nothing after them touches F). No helper code changes; the contract is written in
    `runtime.basm`, `bcos.basm` (comments) and `docs/03`/`docs/04`, and a unit test runs the three helpers through the
    real metacall path. Hand-written callers checked: the only one is `runtime.basm` `mseek` (`clr :gteq16` then
    `jmr nz`), which relies on this contract; no `src/bdos/*a.basm`, `src/bcc64` or `.b` `asm` code calls the helpers.
*   **D5 — Value contexts are byte-identical**, except the `=`/`!=` constant-left swap (D2). Comparison values stay as
    today (0/1 for `=`, `>`, `>=`; 0/0x00ff for `!=`, `<`, `<=`; the `0` short forms).
*   **D6 — New design decision C22** ("Conditions branch on the CPU flags") in `design-decisions.md`, next after C21.
*   **D7 — Size report.** `code_size.py --record` rows for every changed program, and the PR/sizes file states the change
    of BDOS.SYS (`prg/bdos`), BLINK (`bcc64/blink`), BASM, BASM2 (`prg/basm`, `prg/basm2`) and texted (`prg/texted`).
*   **Assumption A1** (no OQ needed): the conversion between flag and word in `&&` (`not a` / `and 0x01`) leaves `Z`
    set from the final A; verified by reading the CPU (`set_flags_alu`), to be pinned by the e2e truth table.
*   **Assumption A2**: no unit test outside "Tests to modify" pins the compare-in-condition sequence (grep: the
    if/while tests use plain variables; `test_comparison_operators_call_library` is value context). A size change can
    move an unmasked progress-dot line in e2e goldens (as in #214 A2); those are listed in T1.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Condition context | expression of `if` and `while` only | issue/AC 1 | `bc_ast.py` |
| Comparison order | unsigned 16-bit (as the ROM helpers) | identical behaviour | condition emitter |
| Jump instruction | `jrx` (4 B, as today) | target distance unknown at emit time | condition emitter |
| Immediate form | numeric constants; `>`/`<=` via k+1 for k < 0xffff | 2 B less than load + register `sub` | condition emitter |
| Helper contract | A ∈ {0,1}, Z = (A == 0) | already true; documented + tested | runtime.basm, bcos.basm, docs |
| Decision id | C22 | next free | design-decisions.md |
| New comment lines in `runtime.basm` | ≤ 80 chars | BASM's RDR line limit (#119) | runtime.basm |

### 3.2 Open Questions

No open questions. (Value-context 0/1 vs 0/0xff and `&&`/`||` per-operand branching were resolved from the code and the
issue's own "keep their B semantics"; both are flagged in the PR for the owner.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Condition emitter for `if`/`while` + constant-left swap | — | `High` |
| `T2` | Compare helper contract (A and `Z`): docs, comments, test | — | `Medium` |
| `T3` | E2E truth table of conditions on the booted system | `T1` | `Medium` |
| `T4` | Docs, decision C22, size record and size report | `T1`, `T2`, `T3` | `Medium` |

Build note: T1 and T3 rebuild programs; they never run builds at the same time (shared `os.bdd`/intermediates). T2 does not
build.

### T1 — Condition emitter for `if`/`while` + constant-left swap

*   **Goal**: `if`/`while` emit their expression "as a condition" per §2.4 (D1–D3), and constant-left comparisons are
    swapped (D2); value-context code is unchanged (D5).
*   **Depends on**: —
*   **Complexity**: `High` — compiler core; a wrong jump silently breaks every program.
*   **Amended in**: `A1` (one more dots-only golden in Tests to modify: `bdio_buffered_run.golden.txt`).
*   **Pointers**: `src/bc/bc_ast.py` (`STATEMENT_IFELSE`, `STATEMENT_WHILE`, `EXPRESSION_BINARY`, `logic`,
    `EXPRESSION_UNARY`, `isTermWithConst*`, `emit_dsdi_const`), `src/bc/bc_grammar.py` (AST shape),
    `src/bc/tests/bc_codegen_tests.py` (helpers `main_lines`, `assertSequence`, `assertContiguous`).
*   **Definition of Done**:
    *   `if`/`while` on each of the six comparisons emit the operands, one `sub` and exactly one conditional `jrx` to the
        false label; no `cal :eq16|gt16|gteq16`, no `mov ci, a`, no `mov a, cs`/`or ci` re-test for them.
    *   Numeric immediates use `sub csci, 0xHHHH` (k+1 for `>`/`<=`, register form when k = 0xffff); constant `0` keeps the
        truth-test short forms; string constants use `dsdi` + register form.
    *   `!X` in a condition inverts the jump; top-level `&&`/`||` jump on their own flags with no word conversion;
        other expressions keep today's test.
    *   Constant-left comparisons emit no `psh`/`pop` (conditions: mirrored; value context: `=`/`!=` only).
    *   Value context (assignment, return, argument) output is unchanged for every operator.
    *   `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` succeeds;
        `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick`
        pass.
*   **Tests expected** (unit, `src/bc/tests/`, new tests only, silent): per operator in `if` and in `while`, register and
    immediate forms, the k+1 and k = 0xffff edges, the `0` short forms, `!` (single and double), top-level `&&`/`||`,
    a non-comparison condition (unchanged), a chained comparison (fallback), constant-left in condition and in value
    context (no `psh`/`pop`), and value-context sequences unchanged for all six operators. No count-pins.
*   **Tests to modify**:
    *   `src/bc64/testdata/e2e/toolchain_run.golden.txt` (`test_e2e_toolchain`) — reason: program sizes shrink by design
        (AC 4); regenerate **only** if the sole diff is a size-derived progress-dot line (as #214 A2).
    *   `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt`, `shared_modules_rdr_run.golden.txt`,
        `shared_modules_pre_run.golden.txt`, `shared_modules_bofw_run.golden.txt` (`test_e2e_shared_modules`) — same
        reason, same restriction (only size-derived progress-dot lines).
    *   `src/bc64/testdata/e2e/bdio_buffered_run.golden.txt` (`test_e2e_bdio_buffered`) — same reason, same restriction
        (A1: its only diff is `...` → `..`).

### T2 — Compare helper contract (A and `Z`): docs, comments, test

*   **Goal**: the helpers' contract (A = 1/0, `Z` = 1 iff A = 0) is written where callers look and guarded by a test (D4).
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/runtime.basm` (`gt16`, `gteq16`, `eq16`, `mseek`), `src/bc81asmc/bcOS/bcos.basm` (#21–#23,
    CRLF), `docs/03-compiler.md` (runtime routine table), `docs/04-bcos.md` (metacalls),
    `src/bc/tests/bc_runtime_bcos_tests.py` (in-process assembly of `bcos.basm`), `src/bc64/` CPU.
*   **Definition of Done**:
    *   `runtime.basm` OUT comments of the three helpers state the `Z` contract (lines ≤ 80 chars, no byte change);
        `bcos.basm` #21–#23 comments state it (CRLF kept, ROM bytes unchanged).
    *   `docs/03-compiler.md` and `docs/04-bcos.md` state the contract and that `mseek` relies on it.
    *   A unit test runs `gt16`, `gteq16` and `eq16` through the real metacall path (bcOS assembled from source, runtime
        wrapper → `os_metacall`) and checks A and `Z` for less / equal / greater, including high-byte-differs and
        0x0000/0xffff cases.
    *   `python3 run_tests.py --group unit` passes.
*   **Tests expected**: unit (compiler or emulator suite, whichever fits the in-process ROM model); silent.
*   **Tests to modify**: None

### T3 — E2E truth table of conditions on the booted system

*   **Goal**: prove on the booted machine that every condition form takes the same branch as the comparison's value.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_blocks.py` (model: one program built flat and with `bc --obj` + blink, run from the
    shell), `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py` (area `compiler`, happy list rules).
*   **Definition of Done**:
    *   One B program evaluates, for each of the six operators, true and false and boundary cases (equal; high byte
        differs; 0x0000; 0xffff; immediate k and k+1 edges; constant left), in `if`, `if`/`else`, `while` (loop count),
        under `!`, and as top-level `&&`/`||`, and prints a compact result line; expected output is computed in the
        test (no golden needed) and compared with the value-context result of the same comparison.
    *   The module is registered in `e2e_areas.py` (area `compiler`) and runs in tens of seconds.
    *   The new module passes; `python3 run_tests.py --group unit` passes.
*   **Tests expected**: e2e (new module), silent.
*   **Tests to modify**: `src/tests/e2e_areas.py` — reason: registers the new e2e module (repo rule).

### T4 — Docs, decision C22, size record and size report

*   **Goal**: the code model docs describe condition emission, C22 is recorded, and the size change is logged and reported (AC 3, AC 4).
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/03-compiler.md` ("How the generated code works"), `src/bc/CLAUDE.md` (code model),
    `docs/specs/memory/design-decisions.md` (C21 as the model), `scripts/code_size.py`, `src/bc/code_size.csv`,
    `docs/specs/plans/214-Short-Variable-Access-Through-Runtime-Entries.sizes.md` (report model),
    `docs/analysis/08-self-hosted-roadmap.md` (lever 3 status, if it tracks it).
*   **Definition of Done**:
    *   docs/03 and `src/bc/CLAUDE.md` describe conditions (table §2.4 in prose, `!`, `&&`/`||`, constant-left swap,
        value context unchanged, unsigned).
    *   C22 added (rule, why, measured effect, the two owner-flagged points from §2.2).
    *   Full rebuild; `python3 scripts/code_size.py --record` appended (only this build's rows);
        `docs/specs/plans/213-Branch-on-Compare-Flags-Directly.sizes.md` lists before/after bytes and % for BDOS.SYS,
        BLINK, BASM, BASM2, texted and the total.
    *   BLINK headroom checked: the BDOS.SYS link still fits ≤ 80 % of every BLINK table (it should drop: fewer `cal`
        references); `test_e2e_bcc64_blink_bdos` passes.
*   **Tests expected**: none new (docs/data); unit + quick e2e pass.
*   **Tests to modify**: None

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors.
*   **Wave loop**: `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Before the PR**: full `python3 run_tests.py < /dev/null` (includes `test_e2e_bcc64_blink_bdos`).
*   **Observable**: `bc.py` on a program with `if (x = 0x23)` shows `sub csci, 0x0023` + `jrx nz`; `code_size.py` shows
    every program smaller or equal, none larger; the new e2e truth table passes flat and linked.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1/A2 are verified-by-reading and test-pinned, not correctness gaps |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggle, no Service Bus |

**Self-review note**: The helpers' `Z` contract already holds through the ROM, so the work is mostly in the compiler's
condition path; the riskiest parts are the jump polarity under negation, the `>`/`<=` k+1 immediate edge and the AST
unwrapping (parentheses vs single-operand levels). Two issue points were read conservatively and must be flagged in the
PR: value contexts keep today's 0/0x00ff values, and `&&`/`||` operands are not branched individually (that would need
short-circuit evaluation).

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | T1: test-conflict `bdio_buffered_run.golden.txt` (test_e2e_bdio_buffered) — only diff is the size-derived progress-dot line `...` → `..` | accepted — program shrinks by design (AC 4); same class as the listed shared_modules goldens (#214 A2); verified by running the test | T1 Tests to modify (Amended in A1) |
