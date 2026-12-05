# Assembler: cal af, jmp t, af and jrx t, af Are Rejected — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: #67 (PR #152, decision A9) made `clr af` a positioned `cannot encode` error, because the relative-call offset would be read from `a:f` and `f` holds the flags. The other register-pair control-flow forms still take `a:f` without a message. Probed on master `d69ae58` with `bc81asmc`:

    | source line | today | bytes |
    | :--- | :--- | :--- |
    | `cal af` | assembles | `A0 10` (call `A:F`) |
    | `jmp z, af` | assembles | `60 01` (jump to `A:F`) |
    | `jrx z, a` / `jrx z, f` | assembles | `E2 81` / `E2 8B` (relative jump by `A:F`; the CPU's `get_addr` maps either register of a pair to the pair) |
    | `jrx z, af` | syntax error at col 9 (`expected comment or new line`) | — the `jrx` register form takes **one register** that names the pair (grammar `jmraddrarg = paramreg`; e2e `test_e2e_basm_parse.form_line`: "jrx t, pair names the pair by its high register") |
    | `jmp z, ssci` | assembles **silently as `sssi`** (`60 0D`): the emitter encodes `arg[0:2]` only | |
    | `cal aci`, `jmp z, aci` | generic `cannot encode 'cal aci': operand not supported by this instruction` (the `KeyError` fallback) | |
    | `jrx z, pc` | assembles | `E2 8F`; `pc` is not a register of any pair |

*   **Goal**: the register forms of `cal`, `jmp` and `jrx` take only the pairs `csci`, `dsdi`, `sssi` (for `jrx`: a register of one of them). The `a:f` form is a positioned `cannot encode` error that explains the flags problem and suggests `csci`, `dsdi` or `sssi`, like A9; any other non-pair operand gets `'x' is not a pair for <mnemonic> …`. BASM (the assembler on the BC64, `src/bcc64/`) rejects the same lines. The CPU is unchanged.
*   **Owner confirmation**: the issue asks for it ("This needs owner confirmation, as #58 showed …"). The owner confirmed in the /grind #160 session on 2026-12-05: *"i confirm changes, no need to stop"*. Recorded as D1.
*   **In scope**: `bc81asmc` emit checks for `CAL`, `JMP`, `JRX`; BASM pass 1 form table (`basm_match` shapes); docs (`docs/02-assembler.md` Errors table and pair rows, A9 update + new decision A16, `src/bc81asmc/CLAUDE.md` rule, `docs/06-bcc64.md` if it lists the accepted pairs per form); tests.
*   **Out of scope**: the CPU (a hand-encoded `A0 10`, `60 01`, `E2 81` still runs); `jmr t, r` (8-bit relative jump by one register, not a pair; `jmr z, a` stays valid); changing the `jrx` register syntax to pair names (D3); `psh af`, `pop af`, `mov` (af stays valid there, A8/A9).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc81asmc/bc81asmc_ast.py` (emit checks), `src/bcc64/basm.b` (+ `basm.h` comment) → BASM.PRG; tests in `src/bc81asmc/tests/` and `src/tests/`; docs.
*   **New patterns / abstractions**: one generalised pair-operand check (from `check_clr_pair`) shared by `cal`, `jmp`, `clr`, plus a register-of-a-pair check for `jrx`.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: `cal af` → `file:2:1: error: cannot encode 'cal af': cal af is not allowed: the call address would be read from a:f, and f holds the flags (use a pair csci, dsdi or sssi)`; same shape for `jmp z, af` and `jrx z, a` / `jrx z, f`; `cal ssci` / `jmp z, aci` → `'ssci' is not a pair for cal (use csci, dsdi or sssi)`; on the BC64, BASM prints `NAME.BAS:n: error: bad operand: <line>` for the same lines. Every committed build output is byte-identical.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| host assembler `bc81asmc` | repo owner |
| BASM pass 1 (`src/bcc64/basm.b`) | repo owner |

#### Flow diagram

```mermaid
flowchart LR
  src[".basm line"] --> grammar["grammar: mCAL / mJMP / mJRX"]
  grammar --> emit["emit(): pair check BEFORE any byte"]
  emit -- valid pair --> bytes["A0 p0 / 6t 0p / E2 Tp"]
  emit -- af / non-pair --> diag["cannot encode diagnostic (line, col 1 of the instruction)"]
  bas["NAME.BAS line (BC64)"] --> basm["basm_match shape table"]
  basm -- no form fits --> bad["bad operand: line"]
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

*   `src/bc81asmc/bc81asmc_ast.py`: `check_clr_pair`, `CLR_PAIRS` (= `isa.MEMORY_PAIR_NAMES`), `CAL.emit`, `JMP.emit`, `JRX.emit`; `reject_af_*` helpers as the style model.
*   `src/bc8183_isa.py`: `MEMORY_PAIR_NAMES`, `PAIRS`, `ADDRESS_PAIR`, the `FORMS` rows `jmp.pair`, `jrx.pair`, `cal.pair` (descriptions only if they need a note; no opcode change).
*   `src/bcc64/basm.b` (`basm_match` form table: `jmp` pair shape `Y` = any pair, `cal` pair shape `Y`, `jrx` pair shape `R` = any register, which also fits class `A`), `src/bcc64/basm.h` (shape-code comment). The `clr` pair form already uses shape `C` (csci/dsdi/sssi), i.e. BASM already rejects `clr af`.
*   Tests: `src/bc81asmc/tests/bc81asmc_compile_diag_tests.py` (A8/A9 error tests live here, e.g. `TestAluOnAf`, the `clr` non-pair loop), `bc81asmc_opcode_agreement_tests.py` (`jump_cases` has a `jmp af z taken` case), `bc81asmc_isa_forms_tests.py`; e2e `src/tests/test_e2e_basm_errors.py` (model), `src/tests/e2e_areas.py` (module → area registry).
*   Docs: `docs/02-assembler.md` (Errors table row for `clr af`, instruction rows `jmp t, pair`, `jrx t, pair`, `cal pair`), `docs/specs/memory/design-decisions.md` (A9 says "`cal af`, `jmp t, af` and `jrx t, af` still assemble … a possible follow-up"), `src/bc81asmc/CLAUDE.md` (Rules), `docs/06-bcc64.md` ("Differences from bc81asmc", pairs).

### 2.4 Key Algorithms & Behaviour

*   **Check before emit.** As in `CLR.emit`, the operand check runs before `super().emit` / any nibble, so a rejected line contributes no bytes and the driver turns the `ValueError` into a `cannot encode '<line>': <reason>` diagnostic at the first non-blank column; assembly goes on.
*   **`cal pair`, `jmp t, pair`**: operand (a `paramreg2` concatenation) must be exactly one of `csci`, `dsdi`, `sssi`. `af` → the flags reason (call address / jump address); anything else (`ssci`, `aci`, `fa`, `cics`) → `'<op>' is not a pair for <mnemonic> (use csci, dsdi or sssi)`. This also closes the silent `jmp z, ssci` → `sssi` encoding.
*   **`jrx t, r`**: the operand is one register naming a pair (the CPU maps either half to the pair). Accepted: `cs`, `ci`, `ds`, `di`, `ss`, `si` (bytes unchanged). `a` or `f` → the flags reason (the relative offset would be read from a:f), suggesting the pairs csci, dsdi or sssi; `pc` → `'pc' is not a register of a pair for jrx (…)`. Exact wording is the agent's, but it must name the reason and the alternatives, in the A9 style.
*   **BASM**: change the shapes so that the `jmp`/`cal` pair operand fits only csci/dsdi/sssi (shape `C` already means that) and the `jrx` register operand fits only the six pair registers; the line then matches no form and BASM reports its existing `bad operand: <line>` (as for A8's `add af, csci`). Form ids and pass 2 are unchanged.
*   **Byte identity**: today's sources use only `jmp z, csci` and `cal csci` (bcos.basm, boot.basm, bdioa.basm); the compiler emits only label forms (`cal :x`, `jrx t, :x`). Verify by a full build before and after (every `.btap`, `.o`, `.prg`, `.bdd` identical).

---

## 3. Key Decisions & Assumptions

| ID | Decision / Assumption | Rationale |
| :--- | :--- | :--- |
| D1 | The rejection is wanted (owner decision). | Owner in the /grind session, 2026-12-05: "i confirm changes, no need to stop". |
| D2 | New design decision **A16** ("cal, jmp and jrx take no a:f target"); A9's "still assemble … possible follow-up" bullet is updated to point at A16. | A15 is the last A-id on master `d69ae58`; check `origin/master` for a newer A-id right before the PR (parallel runs collide on ids). |
| D3 | `jrx` keeps its one-register syntax. The issue's `jrx t, af` is already a syntax error and stays one; the a:f forms that assemble today are `jrx t, a` and `jrx t, f`, and those get the new error. **Deviates from the issue's literal text** (it names `jrx t, af`), flagged in the PR. | Accepting pair names would be a grammar change in two assemblers, not asked for. |
| D4 | Valid pairs for `cal`/`jmp` are `csci`, `dsdi`, `sssi` (= `isa.MEMORY_PAIR_NAMES`); for `jrx` any of their six registers. | The CPU's `get_addr` supports exactly these pairs; `sssi` is used by tests (`jmp z, sssi`). |
| D5 | Other non-pairs become errors too (`jmp z, ssci` used to assemble as `sssi`; `jrx z, pc` assembled). | Issue: "Any non-pair operand should get the `'x' is not a pair for …` message". No committed source uses them. |
| D6 | BASM applies the same rule in this story with its generic `bad operand` message. | A8/A9 say BASM applies the same rule; BASM (#119) already exists, so the issue's "before roadmap step 31" is moot. Keeps the host and BASM accepting the same set (byte identity promise in `docs/06-bcc64.md`). |
| D7 | Size log skipped: estimated code-length change ≤ 2 % (estimate: BASM.PRG +0…20 B of 24,378 B ≈ 0.1 %; no other program changes). | Owner rule (all /grind runs). |
| D8 | The CPU keeps running the old encodings; a removed assembler-level agreement case for `jmp z, af` may be replaced by a CPU test with hand-encoded bytes. | Same as A8/A9 trade-offs. |

### 3.1 Decision Lock (Constants & Policies)

*   Pairs: `csci`, `dsdi`, `sssi`; jrx registers: `cs ci ds di ss si`.
*   Error class: `cannot encode` (host), `bad operand` (BASM).

### 3.2 Open Questions

None.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host assembler: reject a:f and non-pairs in `cal`, `jmp`, `jrx`; docs and A16 | — | `Medium` |
| `T2` | BASM: same rule in the pass-1 form table; e2e test | `T1` | `Medium` |

### T1 — Host assembler checks, docs, decision A16

*   **Goal**: `bc81asmc` rejects `cal af`, `jmp t, af`, `jrx t, a`, `jrx t, f` with the flags reason and other non-pair operands of these forms with the `not a pair` message (§2.4), before emitting anything.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bc81asmc_ast.py` (`check_clr_pair`, `CAL`, `JMP`, `JRX`), `src/bc8183_isa.py` (`MEMORY_PAIR_NAMES`, `ADDRESS_PAIR`), `docs/02-assembler.md` (Errors, instruction table), `docs/specs/memory/design-decisions.md` (A9, new A16), `src/bc81asmc/CLAUDE.md` (Rules). Byte-identity check: full build (`cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`) before and after the change in a temp copy, compare every build output.
*   **Definition of Done**: the §2.4 behaviour for each listed line, positioned at the instruction's first non-blank column, no bytes for the line, assembly continues; valid forms (`cal csci|dsdi|sssi`, `jmp t, csci|dsdi|sssi`, `jrx t, cs|ci|ds|di|ss|si`) encode exactly as before; all build outputs byte-identical; docs + A16 written; unit suite (`python3 run_tests.py --group unit < /dev/null`) passes.
*   **Tests expected**: unit (assembler) — each rejected form gives its message and position and no bytes; every non-pair spelling sample (`ssci`, `aci`, `fa`, `pc`) gives the `not a pair` message; valid forms keep their bytes; optionally a CPU-level test that a hand-encoded `60 01` / `A0 10` / `E2 81` still runs (CPU unchanged). No test reads `docs/`.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py :: jump_cases` — remove the `jmp af z taken` case: `jmp z, af` is now an assembler error (D1/A16).
    *   `src/bc81asmc/tests/bc81asmc_compile_diag_tests.py :: TestAluOnAf.test_pair_and_non_alu_forms_unchanged` — its "non-ALU uses of af still assemble" line uses `jmp z, af`, which is now an error (A16); use another non-ALU `af` form (e.g. `psh af`).

### T2 — BASM rejects the same lines

*   **Goal**: BASM pass 1 reports `bad operand: <line>` for `cal af`, `jmp t, af`, `jrx t, a`, `jrx t, f`, `jrx t, pc` and the non-pair concatenations, and still accepts every form `bc81asmc` accepts.
*   **Depends on**: `T1` (same rule; both rebuild the discs, so not in parallel)
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/basm.b` (`basm_match` table string, `basm_fits`, `basm_operand` classes `P`/`C`/`Y`/`R`/`A`), `src/bcc64/basm.h` (shape-code comment), `src/bcc64/CLAUDE.md`, `docs/06-bcc64.md`; e2e model `src/tests/test_e2e_basm_errors.py`; register a new e2e module in `src/tests/e2e_areas.py` (area `bcc64`, not HAPPY). Build with `cd src && ./buildos && ./buildasm && ./makedisc` (or let `run_tests.py` build).
*   **Definition of Done**: the rejected lines give BASM's `bad operand`; the existing BASM identity/forms e2e (`test_e2e_basm_obj_forms*`, `test_e2e_basm_parse`) still pass; BASM.PRG still links under its limit.
*   **Tests expected**: e2e (area `bcc64`), a new module in the style of `test_e2e_basm_errors.py`: one session assembling each rejected line (and at least one accepted `jrx t, ci` / `cal sssi` line producing a `.BAI` or `.O`), markers checked, no `.BAI` left for failed files. Keep the session to tens of seconds; tests stay silent (G11); no count-pin of a growing list; no `docs/` reads.
*   **Tests to modify**: `None`.

---

## 5. Verification

*   During tasks: `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   Before the PR (orchestrator): full `python3 run_tests.py < /dev/null`; byte-identity of the build outputs vs master; `test-guard.sh check` against the base ref.
*   Manual: the probe table of §1 re-run shows errors for the a:f and non-pair rows and unchanged bytes for the valid ones.

---

## 6. Fact-Integrity Checklist

| Check | Status |
| :--- | :--- |
| Every AC item mapped to a task (cal/jmp/jrx af error with reason + suggestion: T1; non-pair message: T1; CPU unchanged: §1 scope; scan of sources/templates: §2.4 + T1 DoD; A9/new decision, Errors table, opcode-agreement tests: T1; BASM: T2) | Yes |
| Facts verified against live code (probe table run on `d69ae58`) | Yes |
| Deviations from the issue flagged (D3: `jrx t, af` already a syntax error; D6: BASM in scope) | Yes |
| Tests to modify searched (grep of `af`/non-pair uses of cal/jmp/jrx in all test folders) | Yes |
| Open questions | None |

Self-review: the owner decision is recorded (D1); no Decision hedges; each task has a DoD.

---

## 7. Amendment Log

| ID | Date | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
