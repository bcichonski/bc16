# Assembler Two-Pass Object Output Plan (#188)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code, pseudocode or line
> numbers; the implementation agent discovers the **how** against live code. See §4.

---

## 1. Problem Statement

*   **Context**: `bc81asmc --obj` (#115, decision A14) writes BOF v1 objects as if it read the source once, so that BASM on
    the BC64 could copy it byte for byte. Consequences measured in #115: every local label is a 4-byte `LABEL` record that
    also splits the `CODE` record (~6 B per label), every relative jump to a local label is a `REL7`/`REL15` fix, so `.o`
    files are 1.7–1.9× their code (doc 07 planned 1.2–1.3×). The same design forces ordering rules on `--obj` sources:
    `.global`/`.extern` before any use or definition of the name, a `.def` before its first use. BASM2 (`basm2.b`, #119)
    reproduces exactly this one-read behaviour over the `.BAI` file.
*   **Goal**: object mode becomes **two-pass** on both sides — the host `bc81asmc --obj` and BASM2 on the BC64 — so that:
    relative jumps to a same-section local label are filled in place (no fix); absolute references to local labels in an
    `.org` (`SECTABS`) file are filled in place (owner comment on #188: "agreed on two-pass and filling absolute references
    to local labels too"); a `LABEL` record is written only for a local label that a remaining fix refers to; the A14
    ordering rules and their errors are gone; output stays deterministic and BASM2 stays byte-identical to the host.
*   **In scope**: `src/bc81asmc/bc81asmc_obj.py` (and whatever of `bc81asmc.py` it needs), BASM2 (`src/bcc64/basm2.b`,
    `basm2.h`, and `basm2a.basm` only if needed), the tests that pin the old rules, docs (`docs/02-assembler.md` "Object
    files", `docs/06-bcc64.md` BASM sections, doc 07 "The assembler (BASM)", "Object file format" worked example and
    "Size", "Disc cost of a compile"), decisions A14 and C16, the component `CLAUDE.md` files, `src/bc/code_size.csv` rows
    for BASM2.
*   **Out of scope**: BOF v1 layout (G15) and its version (no bump; `bof.py` writer/reader unchanged); flat (non-`--obj`)
    output of any source; BASM pass 1 (`basm.b`, the `.BAI` format) unless BASM2 provably needs a `.BAI` change (it should
    not); `blink.py` / BLINK (they already accept any subset of `LABEL` records and in-place bytes); `bc --obj`'s own
    output text (it may keep writing declarations first); filling references to **global** labels or symbols (they stay
    `EXTRN` fixes even within one section, see D3); checking `.assert` in BASM (stays skipped with its warning); roadmap
    doc 08 status (separate docs PRs).

### 1.1 Technical Summary

*   **Touched projects**: host assembler object writer (Python), BASM2 pass-2 program (B on the BC64), their tests, docs.
*   **New patterns**: a classification/layout pass before record writing — on the host over the already-complete flat
    pass 1 data; on the BC64 a first read of the `.BAI` that sizes every statement and records label sections/offsets and
    which labels need a `LABEL`, then a second read that writes the object.
*   **Infrastructure changes**: none. BASM2 grows; it has ~11 KB of PRG room (21,505 B code, `bcc64/basm2` row,
    2026-12-05).
*   **End-state observable behaviour**: smaller `.o` files (expected ratio ~1.4–1.5× for bcos/boot/helloworld, near 1.0×
    for `.org` files), `.global`/`.extern`/`.def` in any order with `--obj`, same linked images (`prg/*` rows of
    `code_size.csv` unchanged), BASM2 output identical to `bc81asmc --obj` for every e2e source.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `bc81asmc --obj` (`src/bc81asmc/`) | repo owner (bcichonski) |
| BASM2 (`src/bcc64/basm2.b`) | repo owner |
| BOF v1 (`src/bof.py`, G15), `blink.py`, BLINK | repo owner (unchanged consumers) |

#### C2 diagram

```mermaid
flowchart LR
  S[".basm source"] --> H["bc81asmc --obj (pass 1 flat + NEW classify/layout + write)"]
  H --> O1[".o (BOF v1)"]
  S --> B1["basm (pass 1, unchanged)"] --> BAI[".BAI"] --> B2["basm2: NEW read 1 = layout, read 2 = write"]
  B2 --> O2[".o identical to O1"]
  O1 --> L["blink.py / BLINK (unchanged)"]
  O2 --> L
  L --> P[".prg image (unchanged bytes)"]
  BC["bc --obj"] --> H
```

#### Flow diagram (object mode, both sides)

```mermaid
sequenceDiagram
  participant P1 as Layout pass
  participant P2 as Write pass
  P1->>P1: every statement: section, offset, byte length
  P1->>P1: every name: class (global / extern / local .def / local label), value or (section, offset)
  P1->>P1: every reference: filled in place? else fix -> mark target label "needs LABEL"
  P1->>P1: number labels needing LABEL in definition order
  P2->>P2: write NEED/ADDR, sections, GLOBL / LABEL (only marked), ABS, EXTRN, CODE + remaining fixes
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bc81asmc_obj.py` (`compile_object`) | Classifies names, checks A14 rules, numbers local labels by first appearance, writes records line by line. | Change: classification after pass 1 regardless of order; drop ordering errors; fill rules; label numbering; LABEL only when needed |
| `src/bc81asmc/bc81asmc.py` (`first_pass`, `patch_reference`) | Flat pass 1 data (bytes, placeholders, label addresses, spans) and the flat patch arithmetic incl. range messages. | Reference (reuse the flat arithmetic/messages for in-place fills) |
| `src/bof.py` | Writer/reader/dump, `local_label_target`, `FIX_*`. | Reference only (no layout change) |
| `src/bcc64/basm2.b`, `basm2.h` | Pass 2 on the BC64: one read of `.BAI`, name table with fields (flags, decl, def, ref, seen, value, num, sect), A14 errors, `basm2_form` encoding. | Change: add a layout read of the `.BAI`, extra name fields as needed, fill/LABEL/numbering rules, drop A14 order errors; update the header comment and memory map |
| `src/bcc64/basmi.b/.h` | `.BAI` reader shared by both passes. | Reference (re-open/re-read the file) |
| `src/bc81asmc/tests/bc81asmc_obj_tests.py` | Unit tests of object mode, incl. byte-exact `HELLO_O`, `resolve()` flat-consistency for boot/bcos/examples/`MULTI`. | Change listed tests + add new ones |
| `src/bc81asmc/tests/bc81asmc_obj_cli_tests.py` | `--dump` output of a small source. | Reference (its source has only a symbol `jmr` and an absolute local ref — expected unchanged; verify) |
| `src/tests/test_e2e_basm_obj*.py`, `test_e2e_basm_lib_*.py`, `e2e_basm_lib.py`, `test_e2e_basm_workflow.py` | BASM/BASM2 vs host identity on the emulator. | Reference (must stay green); `fixkinds` changes (below) |
| `src/tests/test_e2e_basm2_errors.py`, `test_e2e_basm2_order.py` | Pin the A14 order errors on host and BC64. | Change (cases removed by design) + add any-order cases |
| `src/bc/code_size.csv`, `scripts/code_size.py` | Size records; `prg/*` rows hash linked images. | Append `bcc64/basm2`, `prg/basm2` rows (`--record`); every other row must be unchanged |
| `docs/02-assembler.md` ("Object files (`--obj`)" and subsections, "The assembler on the BC64") | Object-mode reference. | Change |
| `docs/06-bcc64.md` (BASM sections: pass 2, name table, emulator time, "Differences from bc81asmc") | BASM reference. | Change |
| `docs/analysis/07-self-hosted-compiler.md` ("The assembler (BASM)", "Object file format" worked example `HELLO.O` + "Size", "Disc cost of a compile") | Design doc. | Change (measured ratios) |
| `docs/specs/memory/design-decisions.md` (A14, C16) | Standing decisions. | Change A14 in place (note "changed by #188"); C16's `.assert` rationale |
| `src/bc81asmc/CLAUDE.md`, `src/bcc64/CLAUDE.md` | Component notes (object mode, BASM2 sizes). | Change |

### 2.4 Key Algorithms & Behaviour

**Classification (both sides).** After the whole source is known, each name has one class: `.global` (label → `GLOBL`,
`.def` → `ABS`), `.extern`, local `.def` (value filled in place, as today), or local label. Declaration position no longer
matters. The remaining declaration errors stay: a name both `.global` and `.extern`, a defined `.extern`, a `.global`
never defined, duplicate names/sections, `.sect` in an `.org` file, `.org` after `.sect`/`.global`/`.extern`, a relative
jump to a local constant outside an `.org` file, an undefined label.

**Fill rules (reference to a local label `x`):**

| Reference kind | Same section as `x` | Different section | `.org` file (one `SECTABS`) |
| :--- | :--- | :--- | :--- |
| relative (`jmr` REL7, `jrx`/`clr` REL15) | filled in place; out of range = positioned error | fix + `LABEL x` | filled in place (always same section) |
| absolute (`cal`, `.db :x`, `hi()`/`lo()`, `jmp t, :x`, `.mv`) | fix + `LABEL x` (relocatable) | fix + `LABEL x` | filled in place (address final) |

*   Filled bytes are exactly what the flat assembly / linker would produce (same arithmetic as the flat patcher and the
    linker); a relocatable section moves as a whole, so same-section relative offsets are final.
*   References to `.global`/`.extern` names stay `EXTRN` fixes (numbering of `EXTRN` symbols unchanged: first use).
*   **`LABEL` records**: only for local labels targeted by at least one remaining fix. Unreferenced labels and labels
    reached only by in-place fills get no record and no longer split the `CODE` record.
*   **Local label numbering**: 0, 1, 2 … in **definition order** among the labels that get a `LABEL` record (D2).
    Fix placeholders that hold a local-label target use that number.
*   Range errors: same wording as flat mode's out-of-range relative jump, positioned at the reference.
*   Determinism: no dict/set iteration order may leak into output; identical bytes across runs/processes.
*   `.assert`: host behaviour unchanged (evaluated in `.org` files; skipped with a warning when it names a relocatable
    label). BASM still skips `.assert` with its warning.

**BASM2 (BC64).** Read 1 of `NAME.BAI`: for every `STMT`, compute its section and byte length with the same encoder
used for writing (bytes into the unit buffer are discarded), record each label's section and offset, each name's class
and `.def` value, and for each reference whether it will be filled or needs a `LABEL` for its target. Because a label may
be defined after a cross-section reference, the "needs LABEL" decision must be complete before read 2 (e.g. per-name
"referenced absolutely" and "relative refs from which section(s)" data, resolved against the label's section at the end
of read 1 — the agent chooses the representation). Read 2 writes the object exactly as the host does. The name table
capacity may shrink by the extra fields; it must still hold `src/bc/runtime.basm` and every `src/bdos/*a.basm` module
(the e2e identity inputs) with room; report the new capacity in docs. Errors keep the `NAME.EXT:line: error: text`
format and the host wording; the first error reported may differ from the host's line-sorted first (documented today).
Emulator time of pass 2 grows (≈ one more `.BAI` read); keep the e2e instruction budgets/timeouts sufficient and record the
new measured time in doc 06.

---

## 3. Key Decisions & Assumptions

*   **D1 — Two-pass on both sides, no BOF change.** Owner agreed on #188 ("agreed on two-pass and filling absolute
    references to local labels too"). G15 already allows omitting `LABEL`s and filling bytes; no version bump.
*   **D2 — Label numbering = definition order among `LABEL`-record labels.** The issue's own example; it is simple on
    both sides (assign at read 1 end / at definition time of read 2) and deterministic.
*   **D3 — Only local labels are filled.** Global labels and `.extern` names keep `EXTRN` fixes even when the target is in
    the same section (the issue speaks of local labels; keeps the symbol-export semantics and the `EXTRN` order
    unchanged). `.org` absolute fill also applies to local labels only.
*   **D4 — Same-section out-of-range relative jump is an assembler error** (moved from linker to assembler for these
    jumps, AC 1), with the flat-mode wording.
*   **D5 — A14 is amended in place**, title and rationale rewritten ("classified after a layout pass; declarations in any
    order; fills and `LABEL` only where needed"), with "changed by #188". No new decision id. C16's sentence that `.assert`
    "would need the second read of the source that A14 avoids" is reworded (BASM2 now reads the `.BAI` twice; `.assert`
    stays skipped because pass 1 drops it / out of scope).
*   **D6 — `HELLO.O` worked example**: its only local label (`DATA0020`) is reached by `.mv` (absolute, relocatable) and
    it has no relative jumps, so its bytes are expected to be **unchanged**. The byte-exact test then needs no edit; T1
    confirms this, and doc 07 states that the example is valid under the new rules. If the bytes do change, the test
    constant and doc 07 are updated together (AC 4).
*   **D7 — Ratio measurement** is done by running `bc81asmc --obj` on `bcos.basm`, `boot.basm` and the compiled helloworld
    (the `.basm` `bc --obj` writes, i.e. `HELLOWRD`/`helloworld` as in #115's table) and recorded in doc 07 "Size" as a
    table (code bytes, `.o` bytes, ratio, and the #115 ratio for comparison). No test pins those numbers (owner rule: no
    tests pinned to docs).
*   **Assumption A-1** — `bc --obj` needs no change: its generated sources already satisfy the old rules, so they assemble
    under the relaxed ones; its objects only get smaller. Linked images must stay byte-identical, which `code_size.py
    --check` (prg rows) proves. Not blocking: it is verified by T1/T3 checks.
*   **Assumption A-2** — `blink.py` and BLINK need no change (they look up `LABEL` numbers only for fix targets). Verified
    by the existing linker unit/e2e tests and the unchanged `prg/*` rows.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| BOF version | unchanged (1) | G15 permits the subset | `src/bof.py` |
| Local label numbering | definition order among `LABEL` labels | D2 | host + BASM2 |
| Filled references | local labels only: same-section relative; absolute in `.org` files | D3, owner comment | host + BASM2 |
| Relative range error wording | flat mode's existing message | consistency | host + BASM2 |
| Linked images | byte-identical to before | in-place fill = linker arithmetic | `code_size.csv` `prg/*` rows |

### 3.2 Open Questions

None. (The issue's "To decide" on `.org` absolute fills is answered by the owner's comment; roadmap step 48d "now or
drop" is answered by the same comment.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host `bc81asmc --obj` two-pass object writer | — | `High` |
| `T2` | BASM2 two reads of the `.BAI`, identical to the host | `T1` | `High` |
| `T3` | Docs, decisions, measured ratios and size record | `T1`, `T2` | `Medium` |

### T1 — Host `bc81asmc --obj` two-pass object writer

*   **Goal**: implement §2.4 in `bc81asmc_obj.py`: classification independent of declaration order (remove the
    "used before its .def" and "must come before the first use or definition" errors), in-place fills per the fill table,
    range errors for same-section relative jumps, `LABEL` only for fix-targeted local labels, numbering by definition
    order. Flat mode untouched.
*   **Files**: `src/bc81asmc/bc81asmc_obj.py` (main), `src/bc81asmc/bc81asmc.py` (reuse only), tests in
    `src/bc81asmc/tests/`.
*   **Definition of Done**:
    *   AC 1–3, 5 hold on the host: unit tests cover a same-section forward and backward `jmr`/`jrx`/`clr` (no fix, correct
        bytes), an out-of-range one (positioned error), a cross-section relative jump (fix + `LABEL`), a label with no
        references, one with only relative references (no `LABEL`), one with an absolute reference (`LABEL`), `.org` file
        absolute references filled (no fix, no `LABEL`), `.global`/`.extern`/`.def` after use (accepted, correct object),
        numbering in definition order, determinism.
    *   `TestConsistencyWithFlat` passes for boot, bcos, every example and `MULTI` (still multi-section, still exercising
        every fix kind via cross-section/extern references).
    *   `HELLO_O` byte-exact test passes (D6) — if it cannot, update it together with doc 07's example in T3 and say so.
    *   `cd src/bc81asmc && python3 -m unittest discover -s tests -t . -p "*_tests.py"` green; `--group unit` green;
        after `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, `python3 scripts/code_size.py --check`
        reports no change for any row (flat sources and linked images are byte-identical).
    *   bcc64 e2e identity tests (BASM vs host) are **expected to differ until T2**; do not touch BASM2 or those tests here.
*   **Test expectations**: unit (object records/bytes via `bof.read_records`, diagnostics positions); keep tests silent
    (G11).
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestFixKinds.test_jrx_and_clr_are_rel15` (or its class) — same-section
        relative jumps are now filled, no `REL15` (AC 1); rewrite to a cross-section target.
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: test_jmr_is_rel7` — same reason (AC 1).
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: test_forward_and_backward_references_number_by_first_appearance` —
        numbering now by definition order among labels with a `LABEL`, unreferenced `b` gets none (AC 2, D2).
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestSectionsAndSymbols.test_label_at_section_offset_zero_and_on_sect_line`
        — the unreferenced label `l` no longer gets a `LABEL` record (AC 2); keep the "label on a `.sect` line" point with
        a referenced label.
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestSectionsAndSymbols.test_org_file_is_one_sectabs` — `cal :start`
        in an `.org` file is filled in place, no `LABEL` (owner decision, D3).
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: test_no_relative_range_check` — a same-section out-of-range jump is
        now an assembler error (AC 1, D4); keep "no check" only for cross-section jumps.
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestErrors.test_declaration_after_use_or_definition` — the error is
        removed by design (AC 3); turn into "accepted" checks.
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestErrors.test_def_used_before_defined` — removed by design (AC 3).
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py :: MULTI` (module constant used by
        `TestConsistencyWithFlat.test_multi_section_relocatable` and `test_deterministic_in_process`) — its `REL7`/`REL15`
        references are all same-section today and would vanish, so the "every fix kind present" assertion needs
        cross-section relative references in the source (AC 1, AC 4).

### T2 — BASM2 two reads of the `.BAI`, identical to the host

*   **Goal**: BASM2 produces the T1 object for every source it accepts: add a layout read of `NAME.BAI` before the write
    read (§2.4 "BASM2"), apply the same classification, fill, `LABEL` and numbering rules, drop the A14 order errors, add
    the same-section relative range error. Update `basm2.h`'s header comment and memory map (new state/fields), and the
    name-table capacity note.
*   **Files**: `src/bcc64/basm2.b`, `src/bcc64/basm2.h` (`basm2a.basm`, `basmi.*` only if needed — any `.basm`/`.h` line
    BASM reads stays ≤ 80 characters); e2e tests in `src/tests/`.
*   **Definition of Done**:
    *   All bcc64 identity e2e tests pass: `test_e2e_basm_obj`, `_obj_forms`, `_obj_forms_all`, `_obj_fixkinds`,
        `_obj_addr`, `_obj_runtime`, `test_e2e_basm_lib_1..6`, `test_e2e_basm_workflow`, `test_e2e_basm2_errors`,
        `test_e2e_basm2_order`, and the rest of area `bcc64` (`python3 run_tests.py --group e2e --area bcc64 < /dev/null`,
        run once at the end of the task; it is long).
    *   New e2e coverage (added to existing modules where possible, registered in `src/tests/e2e_areas.py` if new): an
        any-order source (`.global`/`.extern`/`.def` after use) identical to the host; a same-section out-of-range relative
        jump reported by BASM2 with the host wording; a cross-section relative reference and an `.org` source with absolute
        local references identical to the host.
    *   BASM2 code still below `#heap 0xe000` and within 32,640 B; measure with `python3 scripts/code_size.py` and report the
        new `bcc64/basm2` size. BASM (pass 1) unchanged (its `code_size` row unchanged).
    *   Emulator budgets: if the runtime/lib identity tests need a larger `MAX_INSTRUCTIONS`/timeout because of the second
        read, that is an e2e helper constant change — list it in the task report (it is not an assertion change).
    *   Dev loop: `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master
        --tier quick < /dev/null` green, plus the area run above.
*   **Test expectations**: e2e on the emulator (area `bcc64`), host oracle comparison; tests silent (G11); keep new e2e
    cases to tens of seconds each where possible.
*   **Tests to modify**:
    *   `src/tests/test_e2e_basm2_errors.py :: CASES` (case `O1`, `.global` after use) — no longer an error by design
        (AC 3); replace with an accepted-order check or drop the case.
    *   `src/tests/test_e2e_basm2_order.py :: CASES` (case `D1`, `.def` used before it) — no longer an error (AC 3).
    *   `src/tests/test_e2e_basm_obj_fixkinds.py :: FIXKINDS` / `test_every_fix_kind_is_identical_to_bc81asmc_obj` — all its
        `jmr`/`jrx`/`clr` targets are same-section local labels, so `REL7` (and local `REL15`) fixes disappear by design
        (AC 1); the source needs cross-section/extern relative references to keep exercising every fix kind.

### T3 — Docs, decisions, measured ratios and size record

*   **Goal**: document the new behaviour and record measurements.
*   **Files**: `docs/02-assembler.md` ("Object files (`--obj`)": names and sections, symbol classes, references and fix
    kinds, record order, `.assert`/`.org`, dump; "The assembler on the BC64"), `docs/06-bcc64.md` (pass 2, name table,
    sizes/memory table for BASM2, emulator time, "Differences from bc81asmc": "Every reference to a label is a fix" goes),
    `docs/analysis/07-self-hosted-compiler.md` ("The assembler (BASM)": one pass → two reads; "Object file format" worked
    example validity and "Size" with the measured table; "Disc cost of a compile"), `docs/specs/memory/design-decisions.md`
    (A14 in place, C16), `src/bc81asmc/CLAUDE.md` (object mode paragraph), `src/bcc64/CLAUDE.md` (BASM2 size/room),
    `src/bc/code_size.csv` (`python3 scripts/code_size.py --record` after a fresh build: only the BASM2 rows may change;
    drop rows from any earlier intermediate record).
*   **Definition of Done**: AC 6 and AC 7 met; the measured `.o`/code ratios for bcos, boot and helloworld are in doc 07
    "Size" next to the #115 numbers; no doc still states the ordering rules or "one pass/no second read" for object mode;
    `code_size.py --check` passes after the record; no test parses doc text.
*   **Test expectations**: none new (docs); `--group unit` stays green.
*   **Tests to modify**: None.

---

## 5. Verification

*   Unit: `python3 run_tests.py --group unit < /dev/null`.
*   Dev/wave loop: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
    After T1 alone, bcc64 identity e2e failures are expected (T2 scope); they must be green after T2.
*   Area: `python3 run_tests.py --group e2e --area bcc64 < /dev/null` after T2.
*   Byte identity of everything outside object files: after a full build, `python3 scripts/code_size.py --check` shows no
    change except the BASM2 rows (after T2) — flat outputs and every linked `.prg` (incl. BDOS.SYS, BASM, BLINK) unchanged.
*   Full suite once before the PR: `python3 run_tests.py < /dev/null`.
*   Manual: `bc81asmc --dump` of `bcos.o`, `boot.o`, a compiled helloworld `.o` before/after shows fewer `LABEL`/`REL*`
    records; numbers go to doc 07.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1, A-2 are non-blocking and verified by DoD checks (code_size prg rows, linker tests) |
| No unresolved Open Questions (for `FINAL`) | Yes | owner comment closes the issue's "To decide" |
| Each Decision states a single committed approach | Yes | D1–D7 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 needs T1's behaviour as its oracle |
| Required infra reflected (toggle / bicep) | N/A | |

**Self-review note**: checked that the fill table matches the AC (same-section relative filled; `LABEL` only for fix
targets; ordering errors removed) and the owner's extension (absolute fills in `.org` files). Tests pinning the removed
behaviour were found by grepping for the error texts, `REL7`/`REL15`/`LABEL` assertions and `TAG_LABEL` in unit and e2e
tests; `bc81asmc_obj_cli_tests.TestDump` and `HELLO_O` are expected unchanged (symbol jump, absolute relocatable label).
`bc_runtime_loader_tests` reads `LABEL`s only for fix targets, so it holds.

---

## 7. Amendment Log

| Rev | Request (by) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
