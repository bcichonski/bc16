# #211 — The Callee Moves the Frame, Not the Caller (G16 ABI v2, code size)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Under the G16 ABI (frozen in #113) the **caller** moves `sys_stackhead` around every call:
    `STACKHEAD += <locals declared so far>` (5 B: `mov a, n` + `cal :stackheadrll8`), stores the arguments at
    offsets 0, 1/2, … of the new head, `cal`s, then `STACKHEAD -= n` (5 B). #209 measured that 19 % of generated code
    is these moves; in BLINK 426 of the 464 `+=` wrap a call. While the arguments are evaluated the head has already
    moved, so the caller reads its own variables at negative offsets (the `0x80 | n` form).
*   **Goal**: each function moves the software stack **once**, in its own prologue, and back before each `ret`.
    Call sites store arguments and `cal`, with no move. Every hand-written `.basm` routine that takes B arguments
    or calls B follows the new convention; G16 is amended as ABI version 2. Estimated about −15 % of generated code.
*   **In scope**: `src/bc` frame code (prologue, epilogue, call sites, `return`), every hand-written assembly routine
    that touches the B frame (`runtime.basm`, `src/bdos/*a.basm`, `src/bcc64/*a.basm`), G16/C2 and the compiler docs,
    a `code_size.csv` row, and the size change of BDOS.SYS, BLINK, BASM, BASM2 and texted reported in the PR.
*   **Out of scope**: inner-block locals (#212; blocks open no scope today), compare/branch (#213), short variable
    access (#214, picks its offsets after this change), the BC64 compiler (#106–#108), a shared epilogue per function
    (see D5).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc` (compiler `bc_ast.py`; runtime `runtime.basm` comments only, if anything), `src/bdos/*a.basm`,
    `src/bcc64/basma.basm`, `basm2a.basm` (audit, comments), docs (`design-decisions.md` G16 + C2, `docs/03-compiler.md`,
    `src/bc/CLAUDE.md`, `docs/analysis/07-self-hosted-compiler.md` ABI section, `docs/05-bdos.md` where it states the bdio stub frame).
*   **New patterns**: function prologue/epilogue; the frame size of a function is known before its body is emitted.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: every program is smaller; all e2e (boot, shell, texted, BASM/BLINK on the BC64, smoke) behave as before.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `src/bc` compiler + runtime | repo owner (bcichonski) |
| `src/bdos`, `src/bcc64` assembly modules | repo owner |

```mermaid
flowchart LR
  bcast[bc_ast.py frame code] --> obj[".o / flat .basm of every B program"]
  rt[runtime.basm stackheadrll8 / stackvar*] --> obj
  mods["*a.basm modules (leaf readers + bdio_call)"] --> obj
  obj --> blink[blink.py / BLINK] --> prg[".prg / BDOS.SYS on the discs"]
```

Frame layout, new (ABI v2), for `f(word a, byte b)` with one local `word x` (frame size F = 5):

```mermaid
sequenceDiagram
  participant C as caller (STACKHEAD = end of caller's frame)
  participant F as f
  C->>C: store a at STACKHEAD+0, b at +2 (no move)
  C->>F: cal :F_f
  F->>F: prologue STACKHEAD += 5 (a at -5, b at -3, x at -2)
  F->>F: body; its own calls store args at STACKHEAD+0..
  F->>F: return value in csci; STACKHEAD -= 5 (csci kept)
  F->>C: ret
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Sign of own-variable offsets | Issue Proposal: "offsets inside a function stay positive from its own frame base; negative offsets (`0x8x`) go away" | Issue Proposal: "callee: one `STACKHEAD += framesize` in the prologue; caller stores arguments past its own frame and calls without moving" + AC 1 | With one pointer (`sys_stackhead`) and the runtime helpers unchanged, a callee can only find its arguments at `STACKHEAD + n` on entry if the caller's head already points past the caller's frame, so after its own prologue a function reads its own variables at `-(F - offset)`. Positive own offsets would need the callee to know the caller's frame size (not static). | D1: the callee moves by its own frame size; own variables use the existing negative (`0x80 | n`) and long forms; arguments for a call go at `+n`. "Positive from the frame base" holds as the documented frame layout, not as the encoded offset. Flagged in the PR as a deviation from the Proposal text (not from any AC). |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc_ast.py` — `Scope`, `Context.push_scope`/`pop_scope`/`emit_stackhead_down`, `EXPRESSION_TERM.emit`, `VARIABLE_ASSIGNEMENT.emit`, `EXPRESSION_CALL`, `FUNCTION_DECLARATION.add_code`/`add_func_params`, `STATEMENT_RETURN` | Where offsets are computed and frame moves are emitted | Change |
| `src/bc/runtime.basm` | `stackheadrll8` / `stackheadroll` (keep `csci`), `stackvar*` helpers; header comment states the ABI | Reference; comments only if they state the old rule (lines ≤ 80 chars: BASM reads this file) |
| `src/bdos/bdioa.basm` `bdio_call` | Only assembly that **calls** B (`F_bdio_dispatch`); stores args at +0/+1/+3 | Audit; comment update; code change only if the new rule needs it |
| `src/bdos/{stda,stdioa,stringsa,stdmema,bdosha,bdosa,fddtesta}.basm`, `src/bcc64/{basma,basm2a}.basm` | Leaf routines that read their arguments at `+n` (and `printf` writes its own count/format slots) | Audit; no frame of their own, so the reads stay valid (D4); header comments that cite the old rule are updated (≤ 80 chars) |
| `src/bc/code/*.b`, `src/bdos/*.b`, `src/bcc64/*.b` | B sources; none reads the frame by hand (`grep stackvar` finds nothing in `.b`) | Reference (rebuild only) |
| `src/bc/tests/bc_codegen_tests.py`, `bc_return_tests.py` | Pin the old call/return/offset sequences | Change (listed in Tests to modify) |
| `src/tests/test_e2e_return.py` (model), `src/tests/e2e_areas.py` | A new e2e module runs B programs exercising frames on the booted system | New test module + area registration |
| `docs/specs/memory/design-decisions.md` G16, C2 | The ABI text | Change (G16 v2) |
| `docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/analysis/07-self-hosted-compiler.md` ("The calling convention becomes an ABI", BCC2 IR `ENTER`/`LEAVE` note), `docs/05-bdos.md` | Restate the convention | Change |
| `src/bc/code_size.csv`, `src/bc/history.txt` | Size log | Append rows (`scripts/code_size.py --record`); one history line |

### 2.4 Key Algorithms & Behaviour

*   **Frame size F** of a function = its parameters (plus the hidden variadic count word) + every local declared anywhere in its body
    (blocks open no scope, so all locals are function-scoped). F must be known **before** the body is emitted, because every
    variable access in the body encodes `offset − F`. Computing it from the function's declarations (an AST walk) is the expected
    route; the agent chooses how.
*   **Prologue**: when F > 0, `STACKHEAD += F` at the function label (short form for F < 127, the existing long form otherwise).
    F = 0 → no prologue and no epilogue.
*   **Own variable access**: relative offset `offset − F − shift` (always negative), using the existing short (`0x80 | n`, |n| < 127)
    or long (`stackvarget/set*` with `a = 0x01`) forms. `shift` is the nested-call shift below, normally 0.
*   **Call site**: arguments are stored at `STACKHEAD + 0, +1/+2, …` exactly as G16's argument layout (variadic: count word at 0,
    then fixed, then extra words), then `cal`. No move.
*   **Nested calls** (a call evaluated while an outer call already has k bytes of arguments stored, e.g. `f(a, g(b))` or a call
    inside a `printf` argument): the inner call must not overwrite the outer's stored arguments, so it is wrapped in
    `STACKHEAD += k` / `STACKHEAD -= k` (k = bytes stored so far for the enclosing call(s)); while wrapped, own variables are read
    with `shift = k`. k = 0 → no wrap. These are the only moves left at call sites (AC 1 "call sites store arguments and `cal`" holds
    for every non-nested call).
*   **Return**: `return e` evaluates `e` into `csci`, then `STACKHEAD -= F` (plus any open nested shift, which is 0 at statement level)
    — `stackheadrll8`/`stackheadroll` preserve `csci` — then `ret`. A function that falls off its end gets the same epilogue before
    its trailing `ret`.
*   **Hand-written assembly** (D4): a leaf routine with no frame of its own is entered with `STACKHEAD` = its frame base and reads its
    arguments at `+n`: unchanged. Assembly that calls B stores the arguments at `+n` past its own frame and `cal`s with no move; one
    that keeps its own software-stack frame moves past it first (none exists today). `bdio_call` (entered by bcOS, not by B) stores
    at `+0/+1/+3` of the current head: under v2 that is free space past the running function's frame.
*   **Recursion** keeps working: every activation moves by its own F.

---

## 3. Key Decisions & Assumptions

*   **D1 (frame ownership)**: the callee moves `sys_stackhead` by its **own** frame size F in its prologue and back before every `ret`;
    while a function runs, `sys_stackhead` points at the end of its frame, where the next callee's frame starts. Rationale: the only
    layout where the callee alone moves with the current single pointer and unchanged runtime helpers (see Source Conflict Log).
*   **D2 (offset encoding)**: own variables use the existing negative short/long forms; no runtime helper is added or changed.
    #214 picks its short-access offsets on this layout later.
*   **D3 (nested calls)**: arguments are evaluated and stored left to right as today (side-effect order unchanged); a call nested in
    an argument list is wrapped by the bytes already stored. Rejected: evaluating call arguments first (changes evaluation order).
*   **D4 (assembly modules)**: leaf modules keep their code; only `bdio_call` and comments are reviewed. If the audit finds code that
    must change, it changes in this PR (AC 2, "same PR" rule of the issue).
*   **D5 (epilogue form)**: one `STACKHEAD -= F` per `return` (and before a trailing `ret`); no shared epilogue label. Simplest and
    deterministic; a shared epilogue saves ~2 B per extra return and can be a follow-up. The issue allows either form.
*   **D6 (record)**: G16 is amended in place as **ABI version 2 (#211)**, with the old caller-moves rule kept as a one-line history
    note; C2's Usage follows. No new decision id (avoids id collisions with parallel stories).
*   **Assumption A1**: no test or tool pins exact generated offsets other than the compiler codegen/return tests listed below; any
    other conflict found during implementation goes through an amendment (`Blocked (SPEC: test-conflict …)`), not an edit.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Prologue threshold | F > 0 → prologue; F = 0 → none | no dead moves | `bc_ast.py` |
| Short-form limit | unchanged: |offset| < 127 short, else long | existing runtime helpers | `bc_ast.py` |
| ABI name | G16 "ABI version 2 (#211)" | issue: "new ABI version" | `design-decisions.md` |
| Size record | `python3 scripts/code_size.py --record` once, after the final rebuild | AC 4; append-only CSV | `src/bc/code_size.csv` |

### 3.2 Open Questions

No open questions. (The offset-sign conflict is resolved by D1 from the AC and the code; it is flagged in the PR for the owner.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Compiler: callee-owned frames (prologue, epilogue, call sites, nested calls, return) | — | `High` |
| `T2` | Assembly modules and runtime audited for ABI v2; full rebuild green | `T1` | `Medium` |
| `T3` | Docs: G16 v2, C2, 03-compiler, src/bc/CLAUDE.md, doc 07, 05-bdos | `T1` | `Medium` |
| `T4` | Size record and size report | `T1`, `T2` | `Low` |

### T1 — Compiler: callee-owned frames

*   **Goal**: generated B code moves `sys_stackhead` only in function prologues/epilogues (and around nested calls, D3);
    call sites store arguments and `cal`.
*   **Depends on**: —
*   **Complexity**: `High` — the code model of every program; a wrong offset breaks everything silently.
*   **Amended in**: `A2` (A1 added the ac1 golden, A2 the rdr/pre/bofw goldens of the same module; the code needs no change, only the goldens regenerated and `test_e2e_shared_modules` run whole).
*   **Pointers**: `src/bc/bc_ast.py` (see §2.3), `src/bc/tests/`, `src/tests/test_e2e_return.py` as a model for an e2e module,
    `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   §2.4 rules implemented for flat and `--obj` mode; `PROGRAM` entry and `object_entry` still set `sys_stackhead` and `cal` main.
    *   A non-nested call emits no `stackheadrll8`/`stackheadroll`; a function with F > 0 emits exactly one `+=` at entry and one
        `-=` before each `ret`; F = 0 emits none; F ≥ 127 uses the long forms correctly.
    *   `return` from any depth returns the value intact (csci preserved by the epilogue).
    *   Full rebuild works: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`.
    *   `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` green.
*   **Tests expected**:
    *   unit (`src/bc/tests`): prologue/epilogue presence and size for F = 0, small F, F ≥ 127; call site without moves; argument
        offsets at `+n` incl. variadic count; own-variable offsets `offset − F`; nested call wrap by k and the shifted reads inside it;
        `return` from nested blocks emits the epilogue; recursion compiles to per-activation moves.
    *   e2e (new module, area `compiler`, registered in `e2e_areas.py`, not in `HAPPY` unless trivial; keep it to tens of seconds, silent
        on success): a B program run on the booted system that checks nested calls (`f(a, g(b))`), recursion, a variadic `printf` with a
        call argument, an early `return`, and a function with a frame ≥ 127 bytes give correct results.
*   **Tests to modify**:
    *   `src/bc/tests/bc_codegen_tests.py` :: `TestFunctions.test_call_sets_up_scope_argument_and_calls_label`,
        `TestFunctions.test_callee_reads_parameter_and_returns`, `TestVariables.test_assign_word_local_then_read`,
        `TestVariables.test_second_local_has_offset_after_first`, `TestVariables.test_declared_variable_as_call_argument_through_previous_scope`,
        and any other test in this file that pins an own-variable offset byte or a call-site `stackheadrll8` — reason: D1/D2 change the
        offsets of own variables to `offset − F` and remove call-site moves (AC 1).
    *   `src/bc/tests/bc_return_tests.py` :: `TestReturnFromNestedBlocks.test_nested_return_is_direct_ret_without_stackhead_moves`,
        `TestReturnUnwindsInnerScopes` (all four tests), `test_if_else_returns_still_get_trailing_ret` if the epilogue changes its
        `ret` sequence — reason: a `return` now emits the function's epilogue (`STACKHEAD -= F`) (AC 1, D5).
    *   `src/tests/e2e_areas.py` — reason: registers the new e2e module (repo rule: every e2e module is registered).
    *   `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt`, and (A2) `shared_modules_rdr_run.golden.txt`,
        `shared_modules_pre_run.golden.txt`, `shared_modules_bofw_run.golden.txt` in the same folder — regenerate only (`BC64_UPDATE_GOLDEN=1` for
        `test_e2e_shared_modules`, or `run_tests.py --update-golden`), never hand-edit; the test file itself stays unchanged — reason: the
        golden pins the loader's progress dots (one per 8 sectors), and the program it loads gets smaller by design (AC 1, AC 4). Amended in: A1, A2. These four are the only goldens with an unmasked progress-dot line.

### T2 — Assembly modules and runtime audited for ABI v2

*   **Goal**: every hand-written `.basm` routine that takes B arguments or calls B follows ABI v2, and its comments say so.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/*a.basm`, `src/bcc64/basma.basm`, `src/bcc64/basm2a.basm`, `src/bc/runtime.basm`; BASM reads these files
    on the BC64, so every new or changed line stays ≤ 80 characters; `src/tests/test_no_text_asm.py`, `src/tests/test_bdos_modules.py`.
*   **Definition of Done**:
    *   each module checked: leaf readers unchanged in code; `bdio_call` verified (it calls `F_bdio_dispatch`, whose prologue now moves
        its own frame) and changed only if the rule needs it; comments citing "caller moves" / "no frame of its own (G16)" updated.
    *   full rebuild + boot: `ls`, `cat`, `texted` on the discs work (the `src/bc/CLAUDE.md` rule for code-model changes); BASM and BLINK
        e2e runs pass: `python3 run_tests.py --group e2e --area bcc64 --tier quick < /dev/null` and `--area bdos --tier quick`.
    *   unit green.
*   **Tests expected**: none new unless the audit changes code; then a unit or e2e check of that routine.
*   **Tests to modify**: None.

### T3 — Docs: G16 v2 and the compiler docs

*   **Goal**: the written ABI matches the code.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/specs/memory/design-decisions.md` (G16, C2), `docs/03-compiler.md` ("Calling convention (ABI)", the `return`
    paragraph near "the caller owns the frame", "Variables" in the code model), `src/bc/CLAUDE.md` ("Code model"),
    `docs/analysis/07-self-hosted-compiler.md` ("The calling convention becomes an ABI"; the BCC2 IR note that `ENTER n`/`LEAVE n` wrap
    a call), `docs/05-bdos.md` (bdio stub frame wording), `docs/06-bcc64.md` if it restates the rule.
*   **Definition of Done**: G16 says "ABI version 2 (#211)": callee prologue/epilogue, arguments at `+n` past the caller's frame, nested-call
    shift, own variables at negative offsets, assembly calling B, entry stubs; the Trade-offs line no longer says the caller-moves rule is
    frozen; C2 Usage follows; the other docs restate it consistently; the Source Conflict Log deviation is mentioned where G16 explains the
    layout. No test parses docs (owner rule).
*   **Tests expected**: none.
*   **Tests to modify**: None.

### T4 — Size record and size report

*   **Goal**: AC 4: `code_size.csv` rows for this change and the size deltas of BDOS.SYS, BLINK, BASM, BASM2 and texted.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/code_size.py`, `src/bc/code_size.csv`, `src/bc/history.txt`.
*   **Definition of Done**: after a clean full rebuild, `python3 scripts/code_size.py --record` appended rows (only from the final build); a
    one-line entry in `history.txt`; a table of old → new bytes (and %) for BDOS.SYS (`prg/bdos`), BLINK, BASM, BASM2, texted written to
    `docs/specs/plans/211-Callee-Moves-the-Frame-Not-the-Caller.sizes.md` for the PR body. `python3 scripts/check_memory_map.py` passes.
*   **Tests expected**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` — no errors, asserts hold.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null`.
*   **Full suite (finalize only)**: `python3 run_tests.py < /dev/null` — green, incl. BASM/BLINK e2e on the BC64 and the smoke test.
*   **Observable**: generated `.basm` of any program has no `STACKHEAD +=` before a non-nested `cal :F_…`; programs are ~10–15 % smaller.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low-stakes: handled by the amendment path, no correctness impact |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: the issue's Proposal contradicts itself on offset signs (Source Conflict Log); D1 follows the AC and the only
implementable layout, and the PR must flag it. The riskiest parts are the frame size known before emission, nested calls (k shift,
variadic count word first), and long forms for F ≥ 127; T1 tests must cover each on the real machine. `bdio_call` is the one assembly
routine that calls B; check it against a booted bdos.

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | T1 test-conflict: `shared_modules_ac1_run.golden.txt` pins 26 progress dots; the smaller program prints 23 | Accepted: the dots are one per 8 sectors loaded, a size-derived output that AC 1/AC 4 change by design; the rest of the session matches | T1 Tests to modify: golden added (regenerate only); T1 reset |
| A2 | T1 test-conflict: `shared_modules_{rdr,pre,bofw}_run.golden.txt` pin progress dots too (8→7, 18→16, 13→11) | Accepted: same cause as A1; grep shows these four are the only goldens with an unmasked dot line | T1 Tests to modify: three goldens added; T1 reset |
