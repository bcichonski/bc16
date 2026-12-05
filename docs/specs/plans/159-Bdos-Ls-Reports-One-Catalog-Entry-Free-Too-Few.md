# bdos: ls Reports One Catalog Entry Free Too Few — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: On the built `os.bdd` (11 of 248 catalog entries used) `ls` prints `EC catalog entries free`; the right figure is 248 − 11 = 237 = `ED`. `src/bdos/ls.b` computes the count as `BDIO_FCAT_LASTENTRY - freeEntry`, but `BDIO_FCAT_LASTENTRY` (`0xf7`, `src/bdos/bdioh.h`) is the **index** of the last entry, so the count is one short. When the catalog is full, bdio sets the free-entry variable to `BDIO_FCAT_FREEENTRY_FULL` (`0xff`) and the same byte subtraction wraps to `F8`, which is nonsense.
*   **Goal**: `ls` prints the number of catalog entries from the first free entry to the end of the catalog, inclusive (`ED` on today's os.bdd), and `00` when the catalog is full.
*   **In scope**: `ls.b`'s free-entry figure; the tests and goldens that pin the old figure; new e2e coverage of the figure (derived, not pinned) and of the full-catalog case.
*   **Out of scope**: how bdio finds the first free entry (`bdio_fcat_scanmem` stops at the first entry with length 0; `rm` keeps the catalog without holes by moving the last entry into the freed row — #111, `src/tests/test_e2e_rm_alloc.py`); whether other bdio calls work on a full catalog; the free-sector figure (#111, already right).

### 1.1 Technical Summary

*   **Touched projects**: `src/bdos/ls.b` (LS.PRG), e2e tests in `src/tests/`, goldens in `src/bc64/testdata/`.
*   **New patterns / abstractions**: none.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: `ls` on the built os.bdd prints `ED catalog entries free; …`; on a full catalog it prints `00 catalog entries free; …`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Technical Owner |
| :--- | :--- |
| bdos `ls` (`src/bdos/ls.b`) | repo owner |

```mermaid
flowchart LR
  ls[ls.b listCatalog] -->|peek BDIO_VAR_FCAT_FREEENTRY| bdio[bdio fcat scan]
  ls -->|printf free entries / sectors| printer
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/ls.b` (`listCatalog`, end) | Computes and prints the free-entry figure. | Change |
| `src/bdos/bdioh.h` | `BDIO_FCAT_LASTENTRY 0xf7`, `BDIO_FCAT_FREEENTRY_FULL 0xff`. | Reference (unchanged) |
| `src/bdos/bdio.b` (`bdio_fcat_scan`, `bdio_fcat_scanmem`) | Sets the free-entry variable: index of the first entry with length 0, or `FULL`. | Reference |
| `src/ftool_mkdisc.py` (`CATALOG_ENTRIES`) | 31 catalog sectors × 8 entries of 16 bytes = 248 entries (0–`0xf7`). | Reference |
| `src/tests/e2e_harness.py` (`planned_entries`, `read_catalog`, `disc_put`, `DISC_MASKS`) | Derive the expected figure; the masks do **not** mask the entry count. | Reference |
| `src/tests/test_e2e_bdos.py`, `src/tests/test_e2e_ls_free.py` | Existing `ls` e2e tests. | Change / extend |
| `src/bc64/testdata/e2e/*.golden.txt`, `src/bc64/testdata/smoke_transcript.txt` | Stored transcripts containing the entry count. | Regenerate |

### 2.4 Key Algorithms & Behaviour

*   **Free entries** = `BDIO_FCAT_LASTENTRY − freeEntry + 1` when `freeEntry ≠ BDIO_FCAT_FREEENTRY_FULL`, else `0`. Printed with the existing `%x` format (two hex digits), so the line format stays the same.
*   The figure means "entries from the first free one to the end of the catalog", because that is what bdio's free-entry variable gives. It equals 248 − used entries, because the catalog has no holes (`rm` moves the last entry into the freed row, #111).

---

## 3. Key Decisions & Assumptions

*   **D1 — Fix in `ls.b` only.** bdio's free-entry semantics (index of the first free entry, `0xff` when full) are used by `fcreate`; changing them would touch every program. `ls` handles the full case itself.
*   **D2 — Full catalog prints `00`.** The issue asks what `ls` should print when full; `00` keeps the line format and is the true count. No extra message (keeps LS.PRG small).
*   **D3 — Catalog size verified as 248**: `ftool_mkdisc.CATALOG_ENTRIES = CATALOG_SECTORS * SECTOR_SIZE // ENTRY_SIZE  # 248`, DISC.CAT `max=31` in every `*.bddmanifest`, 8 entries per 128-byte sector in bdio; `0xf7` = 247 is the last index.
*   **D4 — New tests derive the expected figure** from the manifest plan (`248 − len(planned_entries())`), never a pinned hex count (owner rule: no count pins). The existing `bdos_ls` marker `EC` is changed to the correct literal `ED` as the issue asks (the smallest change to an existing test); the new derived test is the real guard.
*   **D5 — Full-catalog test uses a crafted temp disc**: a temp copy of os.bdd whose catalog is filled to 248 used entries by test code (e.g. writing catalog entries directly or via `disc_put`), then `ls`. The test asserts only the free-entry figure `00` (and that the session ends cleanly); if bdio reports an error while listing a full catalog, that is out of scope — the free line is still printed by `ls` after the listing.
*   **D6 — Size log skipped**: estimated code-length change ≤ 2 % (estimate: a few bytes in LS.PRG only, no other program).
*   **D7 — Keep e2e light**: at most two new emulator sessions (built disc, full catalog), each well under a minute.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Catalog size | 248 entries (0–`0xf7`) | D3 | `bdioh.h`, `ftool_mkdisc.py` |
| Full-catalog output | `00 catalog entries free` | D2 | `ls.b` |
| Built os.bdd output | `ED catalog entries free` (derived in tests) | AC | goldens / tests |

### 3.2 Open Questions

No open questions. (The issue's two checks — real catalog size and full-catalog output — are closed by D3 and D2.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Correct the free-entry figure in `ls` and update pinned tests/goldens | — | `Low` |
| `T2` | e2e tests: derived free-entry figure and full catalog | `T1` | `Medium` |

### T1 — Correct the free-entry figure in `ls`

*   **Goal**: `ls` prints `BDIO_FCAT_LASTENTRY − freeEntry + 1` free entries, and `00` when the free-entry variable is `BDIO_FCAT_FREEENTRY_FULL`.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bdos/ls.b` (`listCatalog`), `src/bdos/bdioh.h`; rebuild with `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (or let `run_tests.py` build); refresh goldens with `python3 run_tests.py --update-golden` (or by hand where a marker fails first).
*   **Definition of Done**: built os.bdd `ls` shows `ED catalog entries free`; every stored transcript that contains the count is one higher than before (`EC→ED`, `EB→EC`, `F0→F1`, `EA→EB`, `ED→EE`, …) and nothing else in them changes; unit + `--changed origin/master --tier quick` e2e pass.
*   **Tests expected**: none new here (T2 adds them).
*   **Tests to modify**:
    *   `src/tests/test_e2e_bdos.py :: BdosShellTests.test_ls_lists_catalog` — marker `EC catalog entries free` → `ED` (issue: count was one too low).
    *   `src/bc64/testdata/e2e/bdos_ls.golden.txt` — count +1 (issue fix).
    *   `src/bc64/testdata/e2e/disc_ls_all.golden.txt` — count +1 (issue fix).
    *   `src/bc64/testdata/e2e/bdos_rm.golden.txt` — count +1 (issue fix).
    *   `src/bc64/testdata/e2e/bdos_cp_same_drive.golden.txt` — count +1 (issue fix).
    *   `src/bc64/testdata/e2e/bdos_cp_cross_drive.golden.txt` — count +1 (issue fix).
    *   `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` — count +1 on every `catalog entries free` line (issue fix).
    *   `src/bc64/testdata/smoke_transcript.txt` — count +1 (issue fix).

### T2 — e2e tests: derived figure and full catalog

*   **Goal**: tests prove the figure is `248 − used entries` on the built disc and `00` on a full catalog.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_ls_free.py` (already parses `FREE_LINE` group 1 = entry count), `src/tests/e2e_harness.py` (`planned_entries`, `read_catalog`, `disc_put`, catalog layout helpers), `ftool_mkdisc.CATALOG_ENTRIES`.
*   **Definition of Done**: new tests in `src/tests/test_e2e_ls_free.py` (or a new `src/tests/test_e2e_*.py`): (a) built os.bdd → entry figure equals `CATALOG_ENTRIES − len(planned_entries())`; (b) temp disc with all 248 entries used → `00`. No hard-coded hex counts; tests are silent when passing (G11); temp copies only; each session well under a minute. The full e2e (`python3 run_tests.py < /dev/null`) is left to the orchestrator's final check.
*   **Tests expected**: e2e (headless emulator), behaviours (a) and (b).
*   **Tests to modify**: `None` (add tests only; `run_ls` may be extended by a new helper rather than changed — if an existing helper's behaviour would have to change, add a new one).

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` succeeds.
*   **During development**: `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   **Before PR**: `python3 run_tests.py < /dev/null` — all green.
*   **Observable**: `ls` on the built os.bdd prints `ED catalog entries free`; on a full catalog `00`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` linked to an Open Question | Yes | none |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and test expectations | Yes | T2 needs T1's fix to pass |
| Required infra reflected | N/A | |

**Self-review note**: The catalog size (248) and the full-sentinel (`0xff`) come from `bdioh.h`/`ftool_mkdisc.py`. Unverified: whether bdio can open `DISC.CAT` when the catalog is full (`bdio_fcat_scan` returns ENDOFCAT then); D5 makes the full-catalog test assert only the free figure, so take care that `ls` still reaches its printf in that case and report what the listing does. The goldens contain the unmasked count, so every `ls` transcript changes by one — check none changes in any other way.

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
