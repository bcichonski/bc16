# bdos: cp from Another Drive Leaves the Shell on the Source Drive — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

---

## 1. Problem Statement

*   **Context**: `cp` (`src/bdos/cp.b`) reads the active drive at the start of `copy()` but never keeps it. Its last drive change selects the **source** drive (non-silent, so the catalog of the source is read and `BDIO_VAR_ACTIVEDRV` becomes the source). So `A>cp b:hellowrd.prg h2.prg` ends at `B>`, and the system tools on A are then not found until the user types `a:`. `rm` and `cha` already save `activeDrive` at the start and restore it with `bdio_setdrive(activeDrive, FALSE)` at the end; `cp` doesn't. The same happens on the error paths (source not found on B, create failed): they too end on the source drive.
*   **Goal**: after `cp` returns, the active drive (prompt letter, `BDIO_VAR_ACTIVEDRV`, catalog in memory) is the one that was active before the command, for every combination of source and target drive and on every path through `copy()` (success, source not found, create failed, open-for-write failed, disc full).
*   **In scope**: `cp.b`; a new e2e regression test; the `bdos_cmdtable` golden (and its command table/docstring, which carry the `a:` workaround); one docs sentence.
*   **Out of scope**: the other tools (`rm`, `cha`, `cat` already restore; `ls` and `format` are not touched here); the shell's own search-path logic (D14); copy semantics (attributes, disc full) — unchanged.

### 1.1 Technical Summary

*   **Touched**: `src/bdos/cp.b` (B source of `CP.PRG`), `src/tests/test_e2e_bdos.py`, `src/tests/test_e2e_bdos_cmdtable.py` + `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt`, `docs/05-bdos.md`.
*   **New patterns**: none — the `rm`/`cha` save-and-restore pattern.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: `A>cp b:hellowrd.prg h2.prg` is followed by an `A>` prompt; `B>cp a:x y` is followed by `B>`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| bdos utility `cp` (`CP.PRG` on os.bdd) | bc16 owner |

```mermaid
flowchart LR
  shell[bdos shell] -->|runs| cp[CP.PRG copy()]
  cp -->|bdio_getdrive / bdio_setdrive| bdio[bdio in BDOS.SYS]
  bdio --> fdd[FDD A / B]
```

```mermaid
sequenceDiagram
  participant S as shell (A active)
  participant C as cp
  participant B as bdio
  S->>C: cp b:x y
  C->>B: getdrive → A (remember it)
  C->>B: setdrive(B) and copy (silent switches A/B)
  C->>B: close source on B
  C->>B: setdrive(A, not silent) — reread catalog of A
  C-->>S: return, prompt A>
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/cp.b` — `copy()` | does all drive switching; must remember the drive active on entry and reselect it last | Change |
| `src/bdos/rm.b`, `src/bdos/cha.b` | reference pattern: `activeDrive <- bdio_getdrive()` at the start, `bdio_setdrive(activeDrive, FALSE)` at the end | Reference |
| `src/bdos/bdio.b` — `bdio_setdrive(drive, silent)` | silent = only the FDD select; non-silent also reads the catalog and sets `BDIO_VAR_ACTIVEDRV`. The restore must be non-silent | Reference |
| `src/bdos/bdosargs.b` — `changeDriveIfNeeded` | switches only when the drive differs; returns the new current drive | Reference |
| `src/tests/test_e2e_bdos.py` — `BdosCpRegressionTests` | home of cp e2e regressions (#73); the new test goes here, so `e2e_areas.py` needs no new module entry | Change (add) |
| `src/tests/test_e2e_bdos_cmdtable.py` + `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` | recorded `B>` after `cp b:hellowrd.prg h2.prg` and an `a:` workaround | Change |
| `src/tests/test_e2e_search_path.py :: test_program_on_active_drive_wins_over_the_one_on_a` | runs `b:`, `cp a:hellowrd.prg ls.prg`, `b:` (the second `b:` was a workaround for this bug). After the fix it becomes a no-op `B>b:`; its markers still hold | Reference (keeps passing, not modified) |
| `docs/05-bdos.md` — utilities table, `cp` row | describe that the active drive is unchanged after `cp` | Change |

### 2.4 Key Algorithms & Behaviour

*   **Rule**: `copy()` remembers the drive that is active on entry (before any switch). After all its own work — including closing the source file on the source drive — it reselects that drive **non-silently** (catalog of the active drive back in memory, `BDIO_VAR_ACTIVEDRV` correct), on every path through the function (success and every error branch).
*   **Ordering**: the source read handle is still closed on the source drive (existing behaviour) before the restore; the restore is the last drive operation of `copy()`.
*   **Same-drive copy** (`cp x y` with everything on the active drive): behaviour and output unchanged (a restore to the drive already active is allowed to reread the catalog — `rm` does the same unconditionally; it prints nothing).
*   **Output**: no new messages. Transcript changes only in the prompt letter after a cross-drive `cp` whose source is not the active drive.

---

## 3. Key Decisions & Assumptions

*   **Decision D-1 — reuse the `rm`/`cha` pattern**: save the entry drive in a local and restore with a non-silent `bdio_setdrive` at the end of `copy()`, covering every branch. No new library helper (helpers grow every program that includes the library).
*   **Decision D-2 — remove the `a:` workaround from the cmdtable command table**: AC 3 says the golden records "an `a:` workaround"; with the bug fixed the line has no purpose, so the `"a:"` entry after `cp b:hellowrd.prg h2.prg` is removed from `COMMANDS` and the golden is re-recorded. The module docstring ("must never change") gets a sentence that #165 deliberately changed `cp`'s final prompt. Nothing else in that golden may change.
*   **Decision D-3 — new e2e test inline, no new golden**: the new regression test writes its session script in a temp dir (as `test_e2e_search_path.py` does), mounts `h.OS_DISK` in A and `h.UTILS_DISK` in B, and checks prompts with `assert_markers`, so no new golden file and no new module in `e2e_areas.py`.
*   **Decision D-4 — no design-decision id**: restoring the active drive is the existing convention of the other tools, not a new design rule; it is documented in the `cp` row of `docs/05-bdos.md` only.
*   **Decision D-5 — size log skipped**: estimated code-length change ≤ 2 % (estimate: a few bytes in `CP.PRG` only, other programs unchanged).
*   **Assumption A-1**: `test_e2e_search_path`'s second `b:` stays (it now is a harmless no-op); removing it is not required by the AC and that test is not listed for modification.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Restore mode | non-silent `bdio_setdrive(entry drive, FALSE)` | catalog + `BDIO_VAR_ACTIVEDRV` must match the active drive for the shell | `cp.b` `copy()` |
| Restore coverage | every path of `copy()` | error paths also leave the source drive today | `cp.b` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | cp restores the active drive + e2e test + cmdtable golden | — | `Medium` |
| `T2` | docs: cp keeps the active drive | — | `Low` |

### T1 — cp restores the active drive, e2e test, cmdtable golden

*   **Goal**: `cp` always ends on the drive that was active before it; a regression test proves it; the command-table golden shows `A>` after the cross-drive copy.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bdos/cp.b`; pattern in `src/bdos/rm.b` / `src/bdos/cha.b`; `src/tests/test_e2e_bdos.py` (`BdosCpRegressionTests`); `src/tests/test_e2e_bdos_cmdtable.py`; `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt`; harness `src/e2e_harness.py` (`run_session`, `assert_markers`, `OS_DISK`, `UTILS_DISK`, `check_golden`). Build with `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (or let `run_tests.py` build).
*   **Definition of Done**:
    *   §2.4 rule holds on every path of `copy()`.
    *   With A active: `cp b:hellowrd.prg h2.prg`, `cp b:hellowrd.prg a:h3.prg`, `cp b:hellowrd.prg b:h4.prg`, `cp test.b b:t.b`, and an error case `cp b:nosuch.x y.x` are each followed by an `A>` prompt; with B active (`b:` first): `cp a:test.b t.b` is followed by `B>`. A following `ls` (from A) runs and lists A.
    *   `COMMANDS` in the cmdtable test no longer has the `a:` line after `cp b:hellowrd.prg h2.prg` (D-2), its docstring mentions #165, and the golden is re-recorded so the only differences are that cp's prompt/`a:` lines (`B>a:` gone, next prompt `A>`). Regenerate **only that golden** (`BC64_UPDATE_GOLDEN=1` on this one module) — not `run_tests.py --update-golden` (full e2e, ~40 min). Check `git diff` of the golden: no other line may change.
    *   `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick` pass (full suite is run by the orchestrator before the PR).
*   **Tests expected**: e2e (headless emulator) — a new test (or a few) in `BdosCpRegressionTests` covering the cases in the DoD, including that the copy exists on the target. Add imports on new lines; never edit an existing import line.
*   **Tests to modify**:
    *   `src/tests/test_e2e_bdos_cmdtable.py :: COMMANDS (module constant) and module docstring` — the `a:` workaround line is removed and the docstring records #165 (AC 3, D-2).
    *   `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` — prompt after `cp b:hellowrd.prg h2.prg` becomes `A>`, the `B>a:` line goes (AC 1, AC 3).

### T2 — docs: cp keeps the active drive

*   **Goal**: the `cp` row of the utilities table in `docs/05-bdos.md` says the active drive is the same after `cp` as before, whatever the source and target drives (since #165).
*   **Depends on**: `—`.
*   **Complexity**: `Low`.
*   **Pointers**: `docs/05-bdos.md` (utilities table, `cp` row). Only that row; no other doc edits, no decision id (D-4).
*   **Definition of Done**: the row states it in one short clause; nothing else in docs changes.
*   **Tests expected**: none (docs only; no tests pinned to docs text).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors.
*   **Tests**: `python3 run_tests.py < /dev/null` (full suite, once before the PR) — green, no new expected failures.
*   **Observable behaviour**: in an e2e session with os.bdd in A and utils.bdd in B, `A>cp b:hellowrd.prg h2.prg` is followed by `A>`, and `ls` runs without `a:`.
*   **Golden diff**: `bdos_cmdtable.golden.txt` differs only around the `cp b:hellowrd.prg h2.prg` command.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is not correctness-relevant (that test keeps passing either way) |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggle, no infra |

**Self-review note**: Root cause verified by reading `cp.b` (last drive op = non-silent switch to the source) and `bdio_setdrive` (silent switches don't update `BDIO_VAR_ACTIVEDRV`). Searched all e2e tests for `cp` across drives: only the cmdtable golden pins the buggy prompt; `test_e2e_search_path`'s workaround `b:` keeps passing, and `bdos_cp_cross_drive` (source = active drive) is unaffected. Take care that the restore also covers the error branches and stays after the source `bdio_fclose`.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
