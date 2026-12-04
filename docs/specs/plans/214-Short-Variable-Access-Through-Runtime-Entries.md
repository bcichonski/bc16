# #214 — Short Variable Access Through Runtime Entries with the Offset Built In (code size)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A6`

> What to build and why. The implementation agent finds the how against the live code.

---

## 1. Problem Statement

*   **Context**: every B variable access with an offset in −126..+126 is 5 bytes: `mov a, k` (2 B, `k` = offset, bit 7 =
    negative, G16) + `cal :stackvar8gt16|gt8|st16|st8` (3 B). After #211 (ABI v2, merged in PR #219) these four calls are the
    only variable-access forms in the 31 generated objects of the current build (no `stackvarget*/set*` long form occurs).
    Measured on `origin/master` 2c2e3c6 (full rebuild, every `src/bdos/*.obj.basm` + `src/build/asm/*.obj.basm`):
    gt16 2,380, st16 3,253, gt8 1,693, st8 1,958 calls = 9,284 accesses ≈ 46 KB of code.
    Reads are all at negative offsets (own variables and parameters, `offset − F`); stores are at negative offsets (assignments)
    and at small positive offsets (argument stores past the frame: `+0` alone is 1,610 st16 + 370 st8).
*   **Goal**: the common accesses become one 3-byte `cal :<entry>` into a runtime entry that loads its own offset and continues
    in the shared routine. Uncommon offsets keep the 5-byte form. Dead-code elimination keeps only the entries a program uses.
*   **In scope**: runtime entries in `src/bc/runtime.basm`; the compiler's choice short/long form; the measured histogram and
    the chosen set; docs and a design decision; the size record and the size report.
*   **Out of scope**: #212 (inner-block slot sharing, `ds:di` loads) and #213 (compare/branch); #17's inline model; BCC on the
    BC64 (#106–#108 will emit the same forms, through the same runtime); changing the shared `stackvar8*` routines' contract.

### 1.1 Technical Summary

*   **Touched**: `src/bc/runtime.basm` (new entry sections), `src/bc/bc_ast.py` (`EXPRESSION_TERM.emit`,
    `VARIABLE_ASSIGNEMENT.emit`), one shared table of the entry set used by the compiler (and by a consistency test),
    a histogram script under `docs/analysis/07-measurements/`, docs 03, decision C21, `code_size.csv`.
*   **New pattern**: "offset-specialised runtime entry": a tiny section per (variant, offset) that is a global, loads `a`, and
    jumps into the shared routine; picked by DCE (C9) / blink like any runtime routine.
*   **Infrastructure changes**: none. ABI (G16) unchanged: the shared routines and the offset encoding stay as they are.
*   **End state**: a program's accesses in the chosen set are `cal :vg16_m3`-style 3-byte calls; programs that use no entry
    are byte-identical in size accounting except for codegen they no longer emit.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

```mermaid
flowchart LR
  B[".b source"] --> BC["bc (bc_ast.py)\nshort form if (variant, offset) in ENTRY SET"]
  BC -->|"cal :vg16_m3"| OBJ[".o / flat .basm"]
  RT["runtime.basm\n.sect vg16_m3: mov a,0x83 + copy of stackvar8gt16's body"] --> RTO["runtime.o"]
  OBJ --> BL["blink.py / BLINK / flat add_stdlib (C9)"]
  RTO --> BL
  BL -->|"keeps only referenced entries (+ what their bodies call)"| PRG[".prg / .btap"]
```

Flow of one short read (A1): caller `cal :vg16_m3` → entry sets `a = 0x83` → the entry's own copy of `stackvar8gt16`'s body
runs and returns to the caller. Executed instructions are exactly today's (`mov a` moved from the caller into the entry).

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| When to choose the set | Issue AC 2 / roadmap 08 ("after #211 **and #212**") | #212 still OPEN on 2026-12-04; the story was invoked now | the histogram cannot be measured after #212 | **Deviates from AC 2 (partly)**: measured after #211 only (A1). The set lives in one table, so #212 re-measures with the same script and retunes it; flagged in the PR. |
| Negative offsets | Issue: "the negative ones mostly go away with #211" | Owner comment 2026-12-04 + measurement: all reads are negative after #211 | — | Entries cover negative offsets too (owner comment); D2 picks them by the histogram. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/runtime.basm` | the runtime; one `.sect` + `.global` per routine; `stackvar8gt16/gt8/st16/st8` take the offset in `a` | New entry sections |
| `src/bc/bc_ast.py` `EXPRESSION_TERM.emit`, `VARIABLE_ASSIGNEMENT.emit` | emit `load_a(offs8)` + `cal :stackvar8*` for \|offset\| < 127 | Change: short form when in the set |
| `src/bc/bc_stdlib.py` | loader: fragments, deps derived from `:label` refs | Reference (no change expected) |
| `src/blink.py`, `src/bcc64/blink.b` | keep reachable sections | Reference; BLINK's symbol tables grow with runtime globals (R2) |
| `src/bc/tests/bc_runtime_loader_tests.py` | pins fragment/global counts (39/38) | Tests to modify (T2) |
| `src/bc/tests/bc_frame_tests.py`, `bc_codegen_tests.py` | pin `mov a, k` + `cal :stackvar8*` sequences | Tests to modify where k falls in the set (T2) |
| `docs/analysis/07-measurements/` | `density.py`, `generated.py` (existing measurement scripts) | New histogram script (T1) |
| `docs/03-compiler.md`, `src/bc/CLAUDE.md`, `docs/specs/memory/design-decisions.md` | code model docs, G16, C9 | Docs + new C21 (T3) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | size log | `--record` (T3) |

### 2.4 Key Algorithms & Behaviour

*   **Entry semantics.** Entry `E(variant, k)` behaves exactly like `mov a, enc(k)` + `cal :stackvar8<variant>`: same result
    registers (csci / dsdi / a as the shared routine documents), same memory effect.
    Shape (D1, amended A1 by the owner): `mov a, enc(k)` (`xor a` for k = 0) followed by an inlined copy of the shared
    routine's body (its calls to `stackoffsclc8`, `peek16`, `poke16` stay calls). No jump, no extra call level, **no extra
    executed instruction** per short access. Entry cost per program E(variant) = 2 (1 at k = 0) + the shared body's size
    (≈ 9–11 B; measured from `runtime.o`, not hard-coded). The entry does not depend on its shared routine.
*   **Compiler rule.** For an access with \|offset\| < 127 (unchanged threshold) and `(variant, offset)` in the entry set →
    `cal :<entry name>`; else today's 5-byte form; \|offset\| ≥ 127 → today's long form. The set is one table in the compiler
    (single source); flat and `--obj` mode behave the same; the `+F` long-form paths and the prologue/epilogue are untouched.
*   **Set choice (D2).** Per variant, a **contiguous** offset range `[lo, hi]` (may include negative and positive offsets),
    chosen to maximise the total net saving over all programs in `code_size.csv`: for each program, a used entry saves
    `2 × uses − E(variant)` (A1). Ties → smaller range. Cap: at most 64 entries in total (R2). The script reports the
    histogram per variant/offset (total, and for BDOS.SYS, BLINK, BASM, BASM2, texted) and the chosen ranges with their
    predicted saving; the PR shows that output.
*   **Names (D3).** `vg16_<k>`, `vg8_<k>`, `vs16_<k>`, `vs8_<k>` with `m<n>` for negative k (`vg16_m3`, `vs8_0`). Short on
    purpose: every name is a BOF `GLOBL` in `runtime.o` and an `EXTRN` in each object using it, and BLINK keeps names in its
    tables.
*   **DCE.** Each entry is its own `.sect` with its `.global`; its only dependency is its shared routine (derived by the
    loader, C9): `stackoffsclc8` and `peek16`/`poke16`, never the shared `stackvar8*` routine (A1). A program that uses no entry
    gets none (AC 3).

---

## 3. Key Decisions & Assumptions

| ID | Decision / Assumption | Rationale |
| :--- | :--- | :--- |
| D1 | Entry = `mov a, enc(k)` + an inlined copy of the shared routine's body (amended A1, owner) — not a `jrx` tail jump nor `clr`+`ret` | owner A1: no speed cost (C20 budget); the BC64 has no unconditional jump, so any jump/call form adds 1–2 instructions to ~60 % of executed code |
| D2 | One contiguous range per variant, chosen by total net saving over all programs; (A3) the entry count is capped so that the BDOS.SYS link fills every BLINK table to at most **80 %** (A4, owner: keep free space for big programs); (A5, owner) the set is the D2 choice limited to **8 entries**, and BLINK's `BL_REFS` is enlarged (T4) so that 8 fit under 80 % (counts from `blink.py`'s `Link` for `src/bdos/bdos` × the entry sizes of `blink.h`, the method of docs/06 "The BDOS.SYS link and the tables"); over the cap, drop the edge offset with the smallest marginal saving until it fits | AC 2; a range keeps the compiler table and runtime regular; break-even ≈ 6 uses per program (A1 entry cost); BLINK loads every runtime section in every link, so entries cost table space even when unused (A3) |
| D3 | Names `vg16_*`, `vg8_*`, `vs16_*`, `vs8_*`, `m` for minus | BLINK table and BOF size (R2) |
| D4 | The set table lives in the compiler; a unit test checks every table entry exists in `runtime.basm` as a global section with the right offset load and body, and that no runtime entry is outside the table. (A3) In the body comparison a `cal :x` in the entry matches a `clr :x` in the shared routine: entries call other sections with absolute `cal` (same size, same instruction count), so BLINK stores a 2-B reference instead of a 6-B relative fix | one source of truth without pinning counts (owner: no count-pin tests) |
| D5 | Decision recorded as **C21**; G16 text gets one line saying the 5-byte form may be replaced by an entry call (ABI unchanged) | repo rule: record decisions |
| A1 | **Deviates from AC 2 (partly)**: the histogram is measured after #211 only; #212 is open. #212's slot sharing only shrinks \|offsets\| of block locals, so the set is expected to stay near-optimal; #212 (or later) reruns the T1 script and retunes the table. Flagged in the PR and the report. | the owner invoked #214 now; the set is one table, retuning is cheap |
| A2 | (A1) The short form executes the same instructions as the 5-byte form; T3 states this and, if the emulator exposes an instruction count cheaply, confirms it on one fixed workload | owner set a speed budget in C20 |
| R1 | Risk: an entry missing from the runtime links as an undefined symbol → build error (good); a wrong offset in an entry corrupts silently → D4 test + e2e | |
| R2 | Risk (happened, A3): runtime entries grow BLINK's tables in every link (BDOS.SYS link used 71 % in #105). The cap now comes from the tables (D2, 80 % since A4); docs/06's BDOS.SYS table is re-measured (T3). A bigger set comes with #220 (linker-provided entries, no table cost; opened by the owner 2026-12-04) — flagged in the PR | |

### 3.1 Decision Lock

D1–D5 are fixed for implementation. The exact ranges come out of T1's measurement under D2's rule.

### 3.2 Open Questions

None. (A1 is a flagged deviation, not a blocker.)

---

## 4. Task Breakdown

### T1 — Histogram script and the chosen set

*   **Goal**: a reproducible measurement of variable-access offsets and the D2 set choice.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Amended in**: `A1` (entry cost per variant measured from `runtime.o` instead of 6 B; passed to the running T1 agent).
*   **Pointers**: `docs/analysis/07-measurements/` (`generated.py` as a model), the build outputs `src/bdos/*.obj.basm`,
    `src/build/asm/*.obj.basm` (and any other generated program `.basm` the build writes), `scripts/code_size.py` for the program list.
*   **Definition of Done**:
    *   A script (e.g. `docs/analysis/07-measurements/varaccess.py`) that, after a full build, prints the histogram per variant and
        offset (all programs, plus BDOS.SYS, BLINK, BASM, BASM2, texted) and the D2 choice with its predicted net saving. It must
        recognise both the 5-byte form and (after T2) the short form, so it can re-measure after the change.
    *   Its output on the current build is saved to `docs/specs/plans/214-Short-Variable-Access-Through-Runtime-Entries.histogram.md`
        (the PR quotes it).
*   **Tests expected**: none required (analysis script, like the other `07-measurements` scripts); it must run silently except its report.
*   **Tests to modify**: None

### T2 — Runtime entries and compiler short form

*   **Goal**: AC 1 and AC 3.
*   **Depends on**: T1, T4 (A5)
*   **Complexity**: `High` — touches every program's variable access; a wrong offset breaks programs silently.
*   **Amended in**: `A1` (entry = offset load + inlined body; the D4 test checks the body matches its shared routine's), `A2` (four more tests to modify), `A3` (cap from BLINK's tables, entries call with `cal`; `test_e2e_bcc64_blink_bdos` must pass), `A4` (limit 80 %), `A5` (8 entries; after T4's bigger BL_REFS).
*   **Pointers**: `src/bc/runtime.basm`, `src/bc/bc_ast.py`, `src/bc/bc_stdlib.py`, `src/bc/tests/`, `src/tests/test_e2e_frame.py`
    (model for an e2e check).
*   **Definition of Done**:
    *   Entries for T1's chosen set in `runtime.basm` per §2.4 / D1 / D3, each its own `.sect` + `.global`, comment header per the file's style.
    *   The compiler emits the short form for exactly the set (D4 table), the 5-byte form otherwise, the long form unchanged.
    *   Full rebuild works: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`.
    *   `python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` green.
    *   (A3) The set obeys D2's BLINK cap: `varaccess.py` computes it (a cap option or the table check built in), and
        `cd src && python3 -m unittest tests.test_e2e_bcc64_blink_bdos` (slow, minutes) passes.
    *   Boot `os.bdd` and smoke-test `ls`, `cat`, `texted` (src/bc/CLAUDE.md rule) — the e2e quick tier covers this.
*   **Tests expected** (unit, `src/bc/tests`, behaviour not instruction lists where possible; tests stay silent, G11):
    *   short form for an in-set offset of each variant (read word/byte, write word/byte, argument store at +0), 5-byte form for an
        out-of-set small offset, long form for \|offset\| ≥ 127;
    *   D4 consistency: every table entry is a global section of `runtime.basm` loading the right encoded offset followed by the
        same instructions as its shared routine's body (A1); no entry section outside the table;
    *   DCE: a program using one entry keeps that entry and what its body calls, not the shared `stackvar8*` routine unless the
        5-byte form is also used; a program using none keeps no entry (flat and obj).
    *   e2e: extend nothing unless a booted behaviour is new; existing e2e (frame, shared modules, BLINK byte-identity) must stay green.
*   **Tests to modify**:
    *   `src/bc/tests/bc_runtime_loader_tests.py` :: `LoaderTests.test_fragments_are_unique_and_in_file_order` and (A2, corrected
        name) `PreambleTests.test_every_fragment_label_has_a_global_except_the_metacall_def` — reason: they pin the section count
        (39) and global count (38); new entry sections are added by design (AC 1). Replace the counts with a non-count check
        (owner, #205: no count pins), keep the rest.
    *   (A2) `src/bc/tests/bc_runtime_tests.py` :: `RuntimeFragmentTests.test_dependency_closure_is_emitted` — reason: it requires a
        `stackvar*` fragment; under A1 an in-set access keeps only its entry and `stackoffsclc8`. Accept an entry name too; the
        closure check stays.
    *   (A2) `src/bc/tests/bc_obj_tests.py` :: `ObjTests.test_referenced_runtime_labels_are_extern` — reason: MAIN's word stores are
        all in the set, so the extern is a `vs16_*` entry, not `stackvar8st16` (AC 1). Only that expected name changes.
    *   (A2) `src/bc64/testdata/e2e/toolchain_run.golden.txt` — regenerate only (`BC64_UPDATE_GOLDEN=1` for `test_e2e_toolchain`),
        never hand-edit — reason: the flat `toolchain_prog` grows (675 → 773 B, its accesses each fall below break-even, §5.3)
        and its unmasked progress-dot line gains a dot.
    *   `src/bc/tests/bc_frame_tests.py` and `src/bc/tests/bc_codegen_tests.py` :: every test that pins `mov a, 0x..` +
        `cal :stackvar8gt16|gt8|st16|st8` for an offset that falls inside T1's chosen set (today: `bc_frame_tests` lines asserting
        those sequences in `test_small_frame_prologue…`, `test_falling_off_the_end…`, `test_return_value_is_loaded…`,
        `test_frame_size_from_declarations`, `test_call_site_stores_arguments…`, `test_variadic_call_stores_the_count_word_first`,
        `test_variadic_callee_frame…`, `test_call_as_first_argument…`, `test_nested_call_is_wrapped…`,
        `test_nested_call_in_variadic_arguments…`, `test_doubly_nested_calls…`, `test_recursive_function…`; `bc_codegen_tests`
        `test_non_constant_right_operand_saved_on_stack`, `TestVariables.test_assign_word_local_then_read`,
        `test_byte_local_uses_byte_accessors`, `test_second_local_has_offset_after_first`,
        `test_declared_variable_as_call_argument_through_previous_scope`, `TestFunctions.test_callee_reads_parameter_and_returns`,
        `test_call_sets_up_scope_argument_and_calls_label`) — reason: AC 1 replaces that 5-byte sequence by the entry call. Only
        the pinned sequence may change (to the entry call, or to a check of the offset); what the test asserts about frames/offsets stays.
    *   `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt`, `shared_modules_rdr_run.golden.txt`,
        `shared_modules_pre_run.golden.txt`, `shared_modules_bofw_run.golden.txt` — regenerate only (`run_tests.py --update-golden`
        or `BC64_UPDATE_GOLDEN=1` for `test_e2e_shared_modules`), never hand-edit — reason: they pin the loader's unmasked progress
        dots (one per 8 sectors) and the programs shrink by design (AC 1, AC 4).

### T4 — BLINK: tables moved down, BL_REFS enlarged (A5)

*   **Goal**: room in BLINK's tables for 8 entries at ≤ 80 % (D2) and more headroom for big links (#207), using the code room
    that #211/#214 freed in `BLINK.PRG`.
*   **Depends on**: —
*   **Complexity**: `High` — BLINK's fixed memory map; a wrong address corrupts links silently.
*   **Amended in**: `A5`, `A6` (X split between BL_SYMS and BL_REFS)
*   **Pointers**: `src/bcc64/blink.h` (layout comment + `BL_*` addresses), `src/bcc64/blink.b` (`#heap`), `docs/06-bcc64.md` (memory
    map and the BDOS.SYS-link table), C19 in `docs/specs/memory/design-decisions.md`, `scripts/check_memory_map.py`,
    `docs/analysis/07-measurements/varaccess.py` (its BLINK capacity model must follow `blink.h`).
*   **Definition of Done**:
    *   `#heap` and the table base move down by the smallest multiple of `0x200` that lets BL_REFS hold the BDOS.SYS link with the
        D2 8-entry set at ≤ 80 %, while `BLINK.PRG`'s image still ends ≥ 2 KB below `#heap` (room for the B variable stack and
        #207). (A6) X = 0x200: BL_SYMS 480 → 512 B (the 8-entry set needs 392 B = 77 %), BL_REFS 2,400 → 2,880 B (73 %);
        BL_REFSEND, BL_NAMES, the heap size and the CPU stack area stay as they are; every table ≤ 80 %.
    *   `blink.h` comments, docs/06 memory map and C19 updated; the build assertion (image end < `#heap`) still holds.
    *   Full rebuild; unit; `cd src && python3 -m unittest tests.test_e2e_bcc64_blink_bdos tests.test_e2e_bcc64_blink_link` and every
        other `test_e2e_bcc64_blink*` module pass (identity with blink.py unchanged).
*   **Tests expected**: none new unless a capacity number is checked somewhere (then a non-count check).
*   **Tests to modify**: None

### T3 — Docs, decision, size record and size report

*   **Goal**: AC 4 and the repo's doc rules.
*   **Depends on**: T2, T4
*   **Complexity**: `Medium`
*   **Amended in**: `A3` (redo the size record/report for the capped set; re-measure docs/06's BDOS.SYS-link table; C21 states the BLINK cap and #207).
*   **Pointers**: `docs/03-compiler.md`, `src/bc/CLAUDE.md` (Code model), `docs/specs/memory/design-decisions.md` (G16, C9; new C21),
    `docs/analysis/08-self-hosted-roadmap.md` (48j row), `scripts/code_size.py`, `src/bc/code_size.csv`,
    `docs/specs/plans/211-Callee-Moves-the-Frame-Not-the-Caller.sizes.md` (model for the report).
*   **Definition of Done**:
    *   C21 records D1–D4 + A1 (retune after #212 with the T1 script); G16 gets the one-line note (D5); docs 03 and `src/bc/CLAUDE.md`
        describe the short form and the entry names; roadmap 48j row is not ticked (the `/cleanup` status pass does that).
    *   After a clean full rebuild, `python3 scripts/code_size.py --record` appends the rows (only this build's rows, see memory: drop
        rows of an earlier build).
    *   `docs/specs/plans/214-Short-Variable-Access-Through-Runtime-Entries.sizes.md`: BDOS.SYS, BLINK, BASM, BASM2, texted old/new/
        delta and the all-programs total (same table as #211's), the T1 script re-run after T2 (the histogram of what is left in the
        5-byte form), and the speed note of A2.
    *   `python3 run_tests.py --group unit < /dev/null` green.
*   **Tests expected**: none new.
*   **Tests to modify**: None

---

## 5. Verification

1.  `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` — clean rebuild.
2.  `python3 run_tests.py < /dev/null` — the full suite once, at finalize (AC 4).
3.  `python3 scripts/code_size.py` — every program ≤ its previous size except where a program uses an entry < 4 times
    (expected rare; listed in the report).
4.  Re-run the T1 script: no 5-byte access remains for an offset in the set (AC 1).
5.  `git diff origin/master -- src/bc/code_size.csv` holds only appended rows.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | Yes | histogram from a full build of 2c2e3c6; CPU `op_MOV_imm` sets flags; ISA `jrx.label` = `E1 t0 hh ll`, REL15 fixup in docs/02 |
| Meaning evidenced separately | N/A | Internal |
| Every `Assumption` linked to an Open Question | Yes | A1/A2 are flagged deviations/notes, not unknowns |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and tests | Yes | |
| Required infra reflected | N/A | |

**Self-review note** (A0; A1 replaced the D1 jump by an inlined body, which removes the speed concern): the only real doubt is timing (A1: #212 not done). The measurement shows offsets clustered in −17..+4,
and #212 only moves block locals closer to 0, so the set from today's histogram should hold; it is one table and one script
to retune. Take care in T2 with the sign encoding of `enc(k)` (bit 7 = negative, magnitude in bits 0–6) in both the table and
the entries, and with BLINK capacity (R2).

---

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner (mid-run, 2026-12-04): entry = offset load + inlined access, not a jump into the shared routine | accepted (owner decision; removes the +1 instruction per access) | D1, D2 break-even, A2, §2.1, §2.4; T1 (entry cost), T2 (D4 test, DCE expectation) amended in A1 |
| A2 | T2: test-conflict `bc_runtime_loader_tests::PreambleTests.test_every_fragment_label_has_a_global_except_the_metacall_def` (38-global pin) | accepted — count pin broken by AC 1; the plan had the wrong test name | T2 Tests to modify |
| A2 | T2: test-conflict `bc_runtime_tests::test_dependency_closure_is_emitted` | accepted — A1 deliberately drops the entry→shared-routine dependency | T2 Tests to modify |
| A2 | T2: test-conflict `bc_obj_tests::test_referenced_runtime_labels_are_extern` | accepted — AC 1 changes the referenced runtime label | T2 Tests to modify |
| A2 | T2: test-conflict `toolchain_run.golden.txt` | accepted — program size change by design shows in an unmasked progress-dot line (same class as the shared_modules goldens) | T2 Tests to modify |
| A3 | verification r1: wrong-fact D2 cap 64 — BLINK on the BC64 can't link BDOS.SYS (`too many relative jumps`; sections 121 + 52 > 170) | accepted — R2 fallback; cap from BLINK's tables at 85 % for the BDOS.SYS link | D2, R2, T2 DoD, T3 |
| A3 | verification r1: entries call other sections with `cal` instead of `clr` | accepted — same size/speed, 2-B reference instead of 6-B stored relative fix in BLINK | D4, T2 |
| A4 | owner (mid-run): keep free space in BLINK's tables for big programs; limit 80 % | accepted (owner decision) | D2, R2; T2/T3 apply 80 % |
| A5 | owner (mid-run): ship 6–8 entries; relocate something in BLINK to enlarge the tables | accepted (owner decision) | D2 (8 entries); new T4 (BLINK tables); T2 depends on T4; T3 docs/06 |
| A6 | T4: BL_SYMS would be 82 % with 8 entries; split X = 0x200 into +32 B BL_SYMS, +480 B BL_REFS | accepted — keeps every table ≤ 80 % (A4) within the owner's A5 | T4 DoD |
