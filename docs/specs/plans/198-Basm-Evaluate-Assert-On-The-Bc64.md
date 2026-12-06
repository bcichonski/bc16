# BASM: Evaluate .assert on the BC64 (as bc81asmc --obj) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: BASM (pass 1, `src/bcc64/basm.b`) drops every `.assert` line with the warning
    `.assert not checked by basm` and writes nothing for it (a labelled `.assert` line becomes a label-only `STMT`,
    kind `BAI_D_NONE`). So a module whose assert fails on the host (`bc81asmc --obj`) assembles silently on the BC64.
*   **Goal**: BASM + BASM2 check `.assert` the way `bc81asmc --obj` does (`src/bc81asmc/bc81asmc_obj.py`, the
    `.assert` block after the reference loop; `evaluate_asserts` in `src/bc81asmc/bc81asmc.py`; docs/02-assembler.md
    "`.assert` and `.org` files" and the Errors table):
    - an assert that names a relocatable name (a label outside an `.org` file, or an `.extern`) is skipped with the
      warning `.assert not checked with --obj: ':x' is relocatable` (`:x` = the first relocatable operand), the `.o` is
      still written;
    - an assert of `.def` constants (local or `.global`) and literals is evaluated; a failure is the error
      `assertion failed: <left> <op> <right> (0xLLLL <op> 0xRRRR)`, BASM2 stops and deletes the unfinished `.O`;
    - in an `.org` file labels are absolute, so asserts on labels (forward ones too) are evaluated;
    - an operand that names nothing is the error `undefined label ':x'` (host wording).
*   **In scope**: the `.BAI` ASSERT statement (pass 1 writes it), its evaluation in pass 2, e2e tests against the host,
    docs (02, 05, 06, decision C16), the size record of BASM/BASM2.
*   **Out of scope**: reporting every failed assert (BASM keeps "first error only", an existing documented difference);
    host changes (`bc81asmc` is the oracle and stays as is); BLINK (no runtime/library change, so no table cost).

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/basm.b`/`basm.h` (parse `.assert`), `src/bcc64/basmi.h` (new directive kind
    `BAI_D_ASSERT`), `src/bcc64/basm2.b`/`basm2.h` (evaluate, warn, fail), new e2e test module in `src/tests/`,
    `src/tests/e2e_areas.py`, docs, `src/bc/code_size.csv`.
*   **New patterns / abstractions**: none — one more `STMT` directive kind; pass 2 gains a warning printer next to
    `basm2_fail`.
*   **Infrastructure changes**: None.
*   **End-state observable behavior**: on the BC64, `basm` + `basm2` on a source with passing asserts write the same `.o`
    as `bc81asmc --obj`, silently; a failing assert prints `NAME.BAS:line: error: assertion failed: …` (host wording)
    and leaves no `.O`; a relocatable assert prints the host's warning text and the `.o` is written.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| BASM / BASM2 / BASMI (`src/bcc64/basm*`) | bcichonski |
| `bc81asmc --obj` (oracle, unchanged) | bcichonski |
| e2e harness / areas (`src/tests/`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  bas["NAME.BAS"] -->|basm: parse .assert| bai["NAME.BAI (STMT kind BAI_D_ASSERT)"]
  bai -->|basm2 read 1: layout, classify names| names["name table: .def values, label addresses, .extern, .org flag"]
  bai -->|basm2 read 2: evaluate at the STMT| out["NAME.O (unchanged bytes) / warning / error + no .O"]
  names --> out
  host["bc81asmc --obj (oracle)"] -.same .o, same wording.-> out
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B1 as basm (pass 1)
  participant BAI as NAME.BAI
  participant B2 as basm2 (pass 2)
  B1->>BAI: STMT(line, label, BAI_D_ASSERT, [left, right, op, text])
  B2->>BAI: read 1 — layout; the assert adds no bytes, no reference, no LABEL need
  B2->>BAI: read 2 — at the ASSERT STMT: classify operands, evaluate or warn
  B2-->>B2: pass → nothing printed; .O written as before
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`. The behavioural oracle is in-repo: `bc81asmc_obj.py` (relocatable test: a name in
`context.defs` is never relocatable; a name in `externs`, or in `labeladdresses` when not `org_ok`, is; the first such
operand is named in the warning and the assert is skipped; everything else goes to `evaluate_asserts`), and
`bc81asmc.py::evaluate_asserts` (message format, unsigned compare, undefined operand → `undefined label ':x'`, no
assertion diagnostic for that assert).

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| BASM.PRG headroom | Issue: "263 bytes left" | `src/bcc64/CLAUDE.md`: 8,074 B left (24,566 of 32,640 after #211–#214) | Issue text predates the code shrinks | Pass 1 parses the assert fully (D1); T4 measures |
| Where pass 2 evaluates | Issue: keep label asserts of an `.org` file "until the end of the file" | Since #188 BASM2 reads the `.BAI` twice; read 1 knows every value before read 2 | Issue predates #188 | Evaluate in read 2 at the statement (D2) — same result, no storage |
| `#define` name as operand | Host prints the define *name* (`NameRef`) in the message | BASM: PRE has already replaced the name by its value text | Message text differs for that case only | Accept; document as a BASM difference (D5) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/basm.b` (`basm_line`, the `BASM_MN_ASSERT` branch; `basm_operand`) | pass 1 line parser; today drops `.assert` with a warning | Change: parse `left OP right`, write an ASSERT STMT |
| `src/bcc64/basm.h` | pass-1 defines / memory map / prototypes | Change if new helpers/defines |
| `src/bcc64/basmi.h` | `.BAI` format comment + `BAI_D_*` kinds | Change: add `BAI_D_ASSERT` (0x87), document its operands |
| `src/bcc64/basm2.b` (`basm2_stmt`, `basm2_fail`, `basm2_name`, read 1/2 via `BASM2_READ`) | pass 2 | Change: evaluate in read 2, warning printer |
| `src/bcc64/basm2.h` | pass-2 header comment (the rules list) | Change: document the assert rules |
| `src/bc81asmc/bc81asmc_obj.py`, `bc81asmc.py::evaluate_asserts` | oracle | Reference only |
| `src/tests/test_e2e_basm_parse.py` | pins pass-1 `.BAI` records incl. the two `.assert` lines and the old warning | Change (listed in Tests to modify) |
| `src/tests/test_e2e_basm2_errors.py`, `test_e2e_basm_obj.py` | patterns for host-vs-BC64 error and identity tests | Reference (model for the new test) |
| `src/tests/e2e_areas.py` | area / HAPPY / SLOW registry | Change: register the new module |
| `docs/06-bcc64.md`, `docs/05-bdos.md`, `docs/02-assembler.md` (section "The assembler on the BC64"), `docs/specs/memory/design-decisions.md` C16, `src/bcc64/CLAUDE.md` | docs that list `.assert` as skipped / sizes | Change |
| `src/bc/code_size.csv` via `scripts/code_size.py --record` | size log | Change (append rows) |

### 2.4 Key Algorithms & Behaviour

*   **Pass 1 (`basm`)**: `.assert <left> <op> <right>` — `left`/`right` each a `:name` or a number (anything
    `basm_operand` accepts as a number class: hex, decimal, `'c'`, a define after PRE); `op` one of
    `= != < <= > >=` (longest match first: `<=` before `<`, `>=` before `>`, `!=` before `=`), blanks around the
    operator optional. Anything else is a pass-1 error `malformed .assert` (the existing `malformed <directive>` path).
    It writes one `STMT` with kind `BAI_D_ASSERT`, the line's label if any, and 4 operands in this order:
    left (`BAI_O_REF` name or `BAI_O_VALUE`), right (same), the operator index (`BAI_O_VALUE`, 0..5 in the order
    `= != < <= > >=`), and a `BAI_O_STR` holding the text the host prints: `left op right` single-spaced, each operand
    as written (`:name`, the literal's text). No warning is printed in pass 1. A label on the line is defined exactly as
    before (it gets the current address).
*   **Pass 2 read 1**: an ASSERT statement emits no bytes, makes **no reference** (it must not set `BASM2_N_REF`, change
    `BASM2_E_NUM`/LABEL needs, or create EXTRN symbols) — the object of a source must be byte-identical with and without
    its asserts, as on the host. Its label (if any) is handled like any label-only line.
*   **Pass 2 read 2**, at the ASSERT statement, in operand order (left, then right):
    1. a `:name` that is a `.def` (local or `.global`) → its value; never relocatable;
    2. a `:name` that is `.extern`, or a label while the file is not an `.org` file → relocatable: print the warning
       `NAME.EXT:line: warning: .assert not checked with --obj: ':x' is relocatable` (the first relocatable operand) and
       skip the assert;
    3. a `:name` that is a label in an `.org` file → its absolute address (forward labels included — read 1 laid them out);
    4. a `:name` that is none of these → error `undefined label ':x'` (unless step 2 already skipped the assert);
    5. both values known → unsigned 16-bit compare; false → error
       `assertion failed: <text> (0xLLLL <op> 0xRRRR)` (4 lowercase hex digits), through `basm2_fail` (stop, delete `.O`).
    The warning is printed once (read 2 only), in the error line format with `warning` instead of `error`.
*   **Ordering / no-data**: none beyond the two reads; an error after a warning prints both, the error stops the run.

---

## 3. Key Decisions & Assumptions

*   **D1 — ASSERT is a `STMT` directive kind `BAI_D_ASSERT` = 0x87** with operands `[left, right, op, text]` (§2.4).
    Rationale: reuses the STMT reader/writer, no new record kind (`BAI_MAXKIND` unchanged); the text operand lets pass 2
    print the host's message without a text parser (C16: pass 2 has none). BASM.PRG has ~8 KB room, so the issue's
    "263 bytes" constraint no longer applies.
*   **D2 — Pass 2 evaluates in read 2 at the statement**, not at the end of the file: since #188 read 1 already gives
    every `.def` value and every label address, so forward labels in an `.org` file work with no assert storage.
*   **D3 — Relocatable classification mirrors `bc81asmc_obj.py` exactly** (§2.4 steps 1–4, first relocatable operand
    named, skip beats undefined).
*   **D4 — Asserts make no references and change no object byte.** A labelled assert line keeps its label as before.
*   **D5 — A `#define` name used as an operand is printed as its value text** (PRE replaced it); the host prints the
    name. Documented as a BASM difference; tests use `.def`s and literals as the AC asks.
*   **D6 — The warning comes from `basm2`, not `basm`**: only pass 2 knows `.def`s declared later and `.extern`s. Pass 1
    prints nothing for asserts. The old warning `.assert not checked by basm` is removed.
*   **D7 — Docs**: `docs/06-bcc64.md`, `docs/05-bdos.md` and `docs/02-assembler.md` drop `.assert` from the BASM
    differences (06 gets the D5 note), the `.BAI` table in 06 lists the ASSERT kind; decision C16 says asserts are
    evaluated by pass 2 (with this issue number) instead of "skipped".
*   **D8 — Size log recorded**: estimated growth BASM ≈ +300–500 B of 24,566 (≈1.5–2 %), BASM2 ≈ +600–900 B of 22,032
    (≈2.7–4 %) > 2 %, and the AC asks for it explicitly → T4 rebuilds, runs `scripts/code_size.py --record` and updates
    the size statements in `src/bcc64/CLAUDE.md`/docs 06. BLINK is unaffected (no runtime/library section added).
*   **D9 — Test layout**: one new e2e module `src/tests/test_e2e_basm_assert.py` (area `bcc64`) covering AC 1–4 against
    `bc81asmc --obj`; it is put in `SLOW` if a test takes more than about a minute, not in `HAPPY` (not a main flow).
*   **Assumption A1** (low stakes, no OQ): the warning line format is `NAME.EXT:line: warning: text`, matching RDR's
    pass-1 warnings; the AC asks for the host's warning *text*, which this keeps.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `BAI_D_ASSERT` | `0x87` | next free directive kind | `basmi.h` |
| Operator index | `= 0, != 1, < 2, <= 3, > 4, >= 5` | AC order | `basmi.h` comment, basm/basm2 |
| ASSERT operands | left, right, op, text | D1 | `basmi.h` comment |
| Failure message | `assertion failed: <l> <op> <r> (0xLLLL <op> 0xRRRR)` | host wording | basm2 |
| Warning message | `.assert not checked with --obj: ':x' is relocatable` | host wording | basm2 |
| Malformed assert | `malformed .assert` (pass 1) | existing malformed path | basm |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Pass 1 writes the ASSERT statement | — | `Medium` |
| `T2` | Pass 2 evaluates asserts; e2e tests vs the host | `T1` | `High` |
| `T3` | Docs and decision C16 | — | `Low` |
| `T4` | Size record and size statements | `T1`, `T2` | `Low` |

### T1 — Pass 1 writes the ASSERT statement

*   **Goal**: `basm` turns each `.assert` line into a `STMT` of kind `BAI_D_ASSERT` with the operands of D1/§2.4, prints
    no warning, and rejects a malformed assert with `malformed .assert`.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/basm.b` (`basm_line`, `basm_operand`, `basm_say`), `basm.h`, `basmi.h` (format comment,
    `BAI_D_*`), `src/tests/test_e2e_basm_parse.py` (`decode_bai`).
*   **Definition of Done**: `BAI_D_ASSERT` (0x87) defined and documented in the `basmi.h` format comment; the parse test's
    `.assert` lines decode to ASSERT records (`:start < 0x1000` → `[(O_REF,"start"), 0x1000, 2, (O_STR, ":start < 0x1000")]`,
    the labelled one keeps label `done`); a malformed assert (e.g. no operator, unknown operator, a register operand) is a
    pass-1 error; `basm2` must still assemble the rest correctly (until T2 it may ignore kind 0x87 — check it does not
    emit bytes or error on it); BASM.PRG builds below `#heap`.
*   **Tests expected**: e2e (area bcc64): the updated parse test; add a pass-1 case for every operator spelling with and
    without blanks and decimal/hex/`'c'` operands, and a malformed-assert error case. Unit: `test_basmi_forms`/
    `test_basmi_records` keep passing (0x87 ≥ 0x80).
*   **Tests to modify**: `src/tests/test_e2e_basm_parse.py :: BasmParseTests.test_directives_labels_defines_includes_and_comments`
    — lines 18/19 no longer warn `.assert not checked by basm` and now write ASSERT records instead of being dropped /
    label-only (AC "evaluate `.assert`", D1, D6). Also its module docstring's "directive 0x80..0x86" range.

### T2 — Pass 2 evaluates asserts; e2e tests vs the host

*   **Goal**: `basm2` evaluates ASSERT statements per §2.4 / D2–D4 with host wording, and a new e2e module proves AC 1–4
    against `bc81asmc --obj`.
*   **Depends on**: `T1`
*   **Complexity**: `High` (pass-2 name classes, read 1 vs read 2 state, object byte identity)
*   **Pointers**: `src/bcc64/basm2.b` (`basm2_stmt`, `basm2_refs`, `basm2_name`, `basm2_fail`, `BASM2_READ`, `BASM2_ORG`,
    name-table flags/fields), `basm2.h` (rules comment), oracle `bc81asmc_obj.py`/`bc81asmc.py::evaluate_asserts`,
    test models `src/tests/test_e2e_basm2_errors.py`, `test_e2e_basm_obj.py`, `e2e_harness.py`, `e2e_areas.py`.
*   **Definition of Done**:
    - AC1: a relocatable module with passing asserts of `.def`s (local and `.global`, declared before and after the
      assert) and literals, all six operators, gives a `.o` byte-identical to `bc81asmc --obj` and no output;
    - AC2: a failing assert prints `NAME.BAS:line: error: assertion failed: …` whose text after `error: ` equals the
      host's message, and no `.O` is left;
    - AC3: an assert naming a local label / `.global` label / `.extern` prints the host's warning text for the first
      relocatable operand, and the `.o` is still written and byte-identical to the host's;
    - AC4: an `.org` file with label asserts, one on a forward label, passes byte-identical; a failing label assert in an
      `.org` file fails as on the host;
    - an undefined name in an assert gives `undefined label ':x'` as on the host;
    - asserts add no LABEL/EXTRN/section records (an identity case where the only use of a label is an assert);
    - the new module is registered in `e2e_areas.py` (area `bcc64`, `SLOW` per D9); `basm2.h` comment updated.
*   **Tests expected**: e2e, one new module `src/tests/test_e2e_basm_assert.py`, each source also run through the host to
    check the host gives the same result (like `test_e2e_basm2_errors`). Keep the number of BC64 sessions low (batch several
    sources per session). Tests stay silent (G11).
*   **Tests to modify**: None.

### T3 — Docs and decision C16

*   **Goal**: the reference docs describe asserts as evaluated by BASM2 (AC 6).
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `docs/06-bcc64.md` ("Differences from bc81asmc", the `.BAI` format table and STMT kinds, pass 2 text),
    `docs/05-bdos.md` (BASM limits list), `docs/02-assembler.md` ("The assembler on the BC64 (BASM)"),
    `docs/specs/memory/design-decisions.md` C16 (the `.assert` sentence), `src/bcc64/CLAUDE.md` if it mentions asserts.
*   **Definition of Done**: no doc lists `.assert` as skipped/unchecked by BASM (`grep -rn "not checked by basm" docs src`
    finds nothing outside history); 06 documents ASSERT (kind 0x87, operands), the relocatable/`.org`/undefined rules, the
    warning and error wording, and D5 (a define name is printed as its value); C16 updated with `#198`.
*   **Tests expected**: none (docs only; no test may parse docs).
*   **Tests to modify**: None.

### T4 — Size record and size statements

*   **Goal**: the new sizes of BASM and BASM2 are recorded and the size statements are true (AC 5).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/code_size.py --record`, `src/bc/code_size.csv`, `src/bcc64/CLAUDE.md` ("Tests and size"),
    `docs/06-bcc64.md` sizes, `src/buildasm`.
*   **Definition of Done**: after a clean `./buildos && ./buildasm`, BASM.PRG and BASM2.PRG are each ≤ 32,640 bytes and end
    below `#heap`; `code_size.py --record` appended only the changed rows (drop rows from any earlier intermediate build);
    the byte counts/room left in `src/bcc64/CLAUDE.md` and docs 06 match the measured values.
*   **Tests expected**: none new.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` (CRLF scripts in the sandbox:
    `bash <(tr -d '\r' < script)`).
*   **Unit Tests**: `python3 run_tests.py --group unit < /dev/null`.
*   **e2e (dev loop)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, plus the new
    module alone; full `python3 run_tests.py < /dev/null` once before the push.
*   **Observable behaviour**: on the BC64, `basm b:x` + `basm2 b:x` for the AC sources: same `.o` as `bc81asmc --obj`,
    host-identical warning/error text, no `.O` after a failure.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal; oracle read from `bc81asmc_obj.py`/`bc81asmc.py` |
| Evidence sources are reproducible | N/A | |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low-stakes wording of the line prefix, AC fixes only the message text |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: The issue's two constraints (BASM 263 B headroom, "keep label asserts to the end of the file")
predate #211–#214 and #188; both are superseded (D1, D2) without changing any AC. The risky part is T2: an assert must
not count as a reference in read 1 (or LABEL/EXTRN records and the object change) and the relocatable test must follow
the host's order exactly (`.def` first, then `.extern`/label-outside-`.org`, else undefined). Size: BASM2 likely grows
> 2 %, so T4 records sizes (also asked by the AC).
