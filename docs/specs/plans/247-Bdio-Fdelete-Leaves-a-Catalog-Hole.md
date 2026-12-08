# bdio_fdelete Leaves a Catalog Hole — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It does not contain implementation code. The implementation agent
> discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `bdio_fdelete` (bdio call `0x16`, `BDIO_FDELETE`) goes through `bdio_finternal` in `src/bdos/bdio.b` with
    `BDIO_FILE_INTERNALMODE_DELETE`. That path sets the entry's sector count to 0 and writes the catalog sector back, and it
    leaves the zero-length row where it is. Every catalog scan stops at the first entry with length 0:
    `bdio_fcat_ffindmem` returns `BDIO_FNAME_EOC` there and `bdio_fcat_scanmem` sets `firstempty` and `BDIO_VAR_FCAT_FREEENTRY`.
    Only the `rm` utility keeps the catalog compact (it moves the last used entry into the freed row). So a program that deletes
    a file which is not the last catalog entry hides every file listed after it until the catalog is compacted. BCC, BCC2, BASM
    (`basmi.b`), BASM2 and BLINK all delete files this way. The repro is in the issue (`bcc b:str` with an error, then
    `bcc b:chr` → `file not found`).
*   **Goal**: `bdio_fdelete` leaves a compact catalog, the way `rm` does. A file listed after the deleted one can be found and
    opened in the same session. `rm` uses the bdio delete instead of its own compaction code.
*   **In scope**: the delete path of `bdio_finternal`; `rm.b` calling `bdio_fdelete`; a BDOS-level e2e regression test; docs and a
    design decision; the size log (see D-5).
*   **Out of scope**: repairing catalogs that already contain a hole (old discs damaged before this fix); `DEFRAG`; any change in
    BCC/BCC2/BASM/BLINK sources (they get the fix through bdio and need no code change); the host `ftool`; the `.TOK`-last
    workaround comment in `src/tests/test_e2e_bcc64_bcc_errors.py` (an existing test file, left as it is).

### 1.1 Technical Summary

*   **Touched**: `src/bdos/bdio.b` (BDOS.SYS), `src/bdos/rm.b` (RM.PRG), a new e2e module in `src/tests/`, `src/tests/e2e_areas.py`,
    docs (`docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/specs/memory/design-decisions.md`), `src/bc/code_size.csv`.
*   **New patterns**: none; the compaction rule already exists in `rm` and in `docs/05-bdos.md`.
*   **Infrastructure changes**: none. No new bdio call, no new bdio variable, no memory-map change, same error codes.
*   **End state**: after any `bdio_fdelete`, the used catalog entries are contiguous from entry 0, the first empty entry is the end
    of the catalog, and every remaining file can be found by name.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| bdos / bdio (`src/bdos`) | repo owner |

```mermaid
flowchart LR
  BCC[BCC / BCC2 / BASM / BASM2 / BLINK] -- bdio_fdelete 0x16 --> BDIO[bdio_dispatch → bdio_finternal DELETE]
  RM[rm.PRG] -- bdio_fdelete 0x16 --> BDIO
  BDIO -- read/write catalog sectors --> FDD[(disc catalog 0/1..1/15)]
```

Happy path of a delete:

```mermaid
sequenceDiagram
  participant P as program
  participant B as bdio (DELETE)
  participant D as catalog on disc
  P->>B: bdio_fdelete("NAME    EXT")
  B->>D: scan: last used entry number L, find the entry E of NAME
  alt E is the last used entry
    B->>D: write E's sector with length 0
  else
    B->>D: copy entry L (all fields except the entry number) into row E, zero row L (length 0)
  end
  B-->>P: BDIO_FILE_OK
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `rm` and `bdio_fdelete` | Issue: "`rm` could then call it" | `rm.b` today: own compaction | none (issue proposes, code allows) | `rm` calls `bdio_fdelete` (D-3) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdio.b` `bdio_finternal` (DELETE branch) | The delete that leaves the hole | Change |
| `src/bdos/bdio.b` `bdio_fcat_scan` / `bdio_fcat_read`, `bdio_ffindfile`, `bdio_fcat_scanmem`, `bdio_new_fcat`, `bdio_tracksector_add`, `bdio_iosec` | Existing helpers: a scan sets `BDIO_VAR_FCAT_FREEENTRY` (first empty entry = one past the last used entry, `0xff` = full); `bdio_new_fcat` shows how an entry number maps to a catalog sector and row (8 entries per sector, from `0/1`) | Reference |
| `src/bdos/rm.b` `remove()` | Today's compaction (the model for the bdio code: copy the last record without its number byte, zero the last row, cross-sector or same-sector cases) | Change: call `bdio_fdelete` |
| `src/bdos/bdioh.h` | Catalog constants (`BDIO_FCAT_*`, `BDIO_VAR_FCAT_*`, `BDIO_TAB_SCANSECTBUF`, `BDIO_TMP_SECTBUF`) | Reference (no new constant expected) |
| `src/bdos/bdosh.b` / `bdosh.h` `bdio_fdelete` | User wrapper | Reference |
| `src/tests/test_e2e_bdos_fatal.py`, `src/tests/e2e_harness.py` | Pattern for an e2e test that builds a B program (`bc --obj` + `blink.py`), puts it on a disc and runs a session | Reference |
| `src/tests/test_e2e_rm_alloc.py`, `test_e2e_bdos.py` (`bdos_rm`), `test_e2e_bdos_cmdtable.py`, `test_e2e_bdos_args.py` | Existing `rm` behaviour; must stay green unchanged | Reference |
| `src/tests/e2e_areas.py` | Every e2e module must be registered with its area | Change (new entry) |
| `docs/05-bdos.md` (catalog rules "First free entry", bdio call table row `0x16`, `rm`, the two "Catalog hole (#247)" notes in the BCC/BCC2 sections), `docs/06-bcc64.md` (BCC2 output note), `docs/specs/memory/design-decisions.md` (C26/C28 trade-off lines naming #247; new D21) | Documentation | Change |
| `src/bc/code_size.csv`, `scripts/code_size.py` | Size log | Change (`--record`) |

### 2.4 Key Algorithms & Behaviour

*   **Catalog rule (unchanged, now enforced by bdio):** the used entries are contiguous from entry 0; the first entry with length 0
    is the end of the catalog. Entry numbers are positional: row `k` of catalog sector `s` holds entry `8·s + k`, and the
    entry's number byte (`BDIO_FCAT_ENTRYOFF_NUMBER`) stays with the row, never with the moved record.
*   **Delete of entry E:**
    1. Find the last used entry L. It must come from a fresh scan of the catalog on disc (L = first empty entry − 1, or the
       last catalog entry `0xf7` when the catalog is full), not from a cached `BDIO_VAR_FCAT_FREEENTRY` that a silent drive
       change or another program may have made stale.
    2. Find E by name as today (not found → `BDIO_FILE_FNAME_NOTFOUND`, drive not ready → `BDIO_FILE_FDD_NOT_READY`, nothing
       written).
    3. E = L → write E's row with length 0 (today's behaviour).
    4. E ≠ L → row E gets L's record (start track, start sector, length, attributes, name — every field except the number byte);
       row L gets length 0. When E and L are in different catalog sectors, both sectors are written; when they share one sector,
       that sector is written once with both changes.
    5. Any FDD failure → `BDIO_FILE_SAVEERR` (the existing code), as today.
*   **Catalog variables after the delete:** a later bdio call must see the compact catalog. `fcreate` already re-scans; the delete
    must leave `BDIO_VAR_FCAT_FREEENTRY` pointing at the new end (L), so an `fcreate` or `ls` right after the delete is correct
    (re-reading the catalog at the end of the delete is an acceptable way to get there).
*   **Buffers:** the delete may use the scan buffer (`BDIO_TAB_SCANSECTBUF`, as today) and the temp sector buffer
    (`BDIO_TMP_SECTBUF`, as `bdio_fcat_scan`/`bdio_new_fcat`/`fclose` already do). It must not touch the file-descriptor buffers
    at `0x5c00` or the used-sector map, so open read handles keep working.
*   **Open handles:** a read handle stores its catalog entry number, track and sector, and uses them only in the shell's exec
    check; nothing is written back for it. A **write** handle's `fclose` writes the length into its stored catalog row, so
    deleting a file while a write handle is open on the last catalog entry would make that `fclose` write into the wrong row.
    No caller does this (BCC, BCC2, BASM, BASM2 and BLINK close their output before deleting it, BASM deletes before it creates;
    checked in `bcc.b`, `bcc2.b`, `basmi.b`, `blink.b`). It is documented as not supported, like "creating a file while the
    write handle is open" in `docs/05-bdos.md`, and not guarded (D-4).
*   **rm:** `rm` keeps its checks and messages (system file without `-f` → `error: cannot remove system file`; file not found →
    the `bdio_printexecres` text) and then deletes with `bdio_fdelete`; on a non-OK result it prints `error: <code>` as it does
    today. The file must not be held open across the delete (open to read the attributes, close, then delete — or any other way
    that reads them). `rm`'s visible output on every path that the existing tests cover stays byte-identical.

---

## 3. Key Decisions & Assumptions

*   **D-1 (design decision D21):** `bdio_fdelete` keeps the catalog compact by moving the last used entry into the freed row and
    zeroing the last row — the rule `rm` already follows and `docs/05-bdos.md` already states. Chosen over "make scans skip
    zero-length rows" because every scan (bdio, BLINK's own catalog reads, the host `read_catalog`, `ls`) and the free-entry
    logic rely on "first empty entry = end", and over a cheaper fix in each tool because five tools delete.
*   **D-2:** the delete finds the last entry with a fresh catalog scan, never from a cached variable (§2.4 step 1).
*   **D-3:** `rm` calls `bdio_fdelete` and its own compaction code goes (issue proposal; one implementation of the rule).
*   **D-4:** deleting while a write handle is open on another file is not supported and not guarded (documented); no caller does it.
*   **D-5: Size log required.** Estimated code-length change: BDOS.SYS +≈0.6–1.2 KB of 14,657 B (+4–8 %), RM.PRG −≈1–2 KB of
    5,258 B (−20–35 %). Both > 2 %, so the last task rebuilds and runs `python3 scripts/code_size.py --record`, and the PR lists
    the size rows. BDOS ends at `0x4841` today, so it has ≈5 KB below the `#codelimit 0x5c00`; no memory-map risk.
*   **D-6:** old catalogs that already contain a hole are not repaired (out of scope). The delete works on them too: the scan stops
    at the first hole, L is the entry before it, and only files before the hole can be found anyway.
*   **D-7:** no change to BCC/BCC2/BASM/BASM2/BLINK; their "Catalog hole (#247)" notes in the docs are replaced by a short
    statement that a delete keeps the catalog compact. The existing `test_e2e_bcc64_bcc_errors.py` ordering comment is an
    existing test file and stays untouched.
*   **Assumption A-1 (low stakes):** the issue's BDOS-level regression test is enough as the e2e proof; no new BCC-level e2e
    session is added (the owner wants e2e tests light, tens of seconds). The new test covers the issue's exact shape (delete a
    non-last file, then open a file listed after it).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Design decision id | `D21` (next after D20 on master `2ec2574`; re-check master's last `### D` id before the PR) | numbering | `docs/specs/memory/design-decisions.md` |
| bdio call number / return codes | unchanged (`0x16`; `BDIO_FILE_OK`, `BDIO_FILE_FNAME_NOTFOUND`, `BDIO_FILE_SAVEERR`, `BDIO_FILE_FDD_NOT_READY`) | no API change | `bdioh.h` |
| New e2e module area | `bdos` | it tests bdio | `src/tests/e2e_areas.py` |
| Size log | run (`--record`) | D-5 | `src/bc/code_size.csv` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

Builds in one worktree must not run at the same time (T1 and T2 both rebuild): the tasks are sequential.

Dev loop for every task (bc16 owner rule): `python3 run_tests.py --group unit < /dev/null` and
`python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` from the repo root. The full suite runs only
at finalize. Tests stay silent (G11). No `git stash`/`checkout`/`restore`.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | bdio delete compacts the catalog + BDOS-level e2e regression test | — | `Medium` |
| `T2` | `rm` deletes through `bdio_fdelete` | `T1` | `Medium` |
| `T3` | Docs, decision D21 and size log | `T2` | `Low` |

### T1 — bdio delete compacts the catalog + BDOS-level e2e regression test

*   **Goal**: `bdio_fdelete` leaves the catalog compact (§2.4), so files after the deleted one stay findable in the same session.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdio.b` (`bdio_finternal` DELETE branch and the catalog helpers in §2.3), `src/bdos/rm.b` (the existing
    compaction as a model), `src/bdos/bdioh.h`; tests: `src/tests/test_e2e_bdos_fatal.py` (build-a-B-program pattern),
    `src/tests/test_e2e_rm_alloc.py` (catalog checks on the session image), `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   delete of a middle entry, the first file entry, the last entry, and an entry in a different catalog sector from the last
        entry all leave the used entries contiguous with the moved record's fields intact and its row number byte unchanged;
    *   return codes unchanged (OK, not found, FDD not ready / save error); not found writes nothing;
    *   after the delete, `BDIO_VAR_FCAT_FREEENTRY` reflects the new end (an `fcreate` right after puts the new entry at L);
    *   BDOS.SYS still builds under `#codelimit 0x5c00`; no new bdio variable or memory use;
    *   a new e2e module (area `bdos`, registered in `src/tests/e2e_areas.py`, not in `HAPPY`) passes.
*   **Tests expected** (e2e, one light session, tens of seconds): a B test program (built like `test_e2e_bdos_fatal.py`) on a disc
    where several files follow the one it deletes: it deletes a file that is not the last entry and then opens (and reads) a
    file listed after it — the issue's shape — and prints the results; a second delete where the last entry lives in another
    catalog sector than the deleted one (fill the catalog past 8 entries with small files); then check the session image's
    catalog: no zero-length row before the last used one, the expected names in the expected order (the last entry moved into the
    hole), every remaining file's sectors unchanged. Positions derived from the built disc, never pinned. Optionally `ls` in the
    same session lists every remaining file.
*   **Tests to modify**: `src/tests/e2e_areas.py :: (module registration table) — adds the new e2e module to area bdos (every e2e module must be registered; required by the existing areas unit test)`.

### T2 — `rm` deletes through `bdio_fdelete`

*   **Goal**: `rm` no longer has its own compaction code; it checks as before and calls `bdio_fdelete`.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/rm.b`, `src/bdos/bdosh.h` (`bdio_fdelete`), `src/bdos/bdosargs.b`.
*   **Definition of Done**:
    *   `rm` behaviour per §2.4 "rm": system-file refusal without `-f`, not-found message, `-h` usage, `error: <code>` on a failed
        delete, drive handling (`changeDriveIfNeeded`, back to the entry drive at the end) — all unchanged;
    *   the catalog after `rm` is the same as before this story (last entry moved into the hole);
    *   the file is not open while it is deleted;
    *   RM.PRG is smaller than before; the existing rm e2e tests (`test_e2e_rm_alloc.py`, `test_e2e_bdos.py` rm test,
        `test_e2e_bdos_cmdtable.py`, `test_e2e_bdos_args.py`) pass unchanged.
*   **Tests expected**: the existing rm e2e tests are the regression net. Add an e2e test only if a path is uncovered (e.g. `rm -f`
    of a system file moves the last entry into its row), kept light.
*   **Tests to modify**: `None`.

### T3 — Docs, decision D21 and size log

*   **Goal**: the docs describe the new delete behaviour, decision D21 is recorded, and the size change is logged.
*   **Depends on**: `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` (catalog "First free entry" bullet: bdio's delete and `rm` both keep it compact; call table row
    `0x16`; the `rm` description; the "Creating a file while the write handle is open is not supported" note — add the delete
    case of D-4; the two "Catalog hole (#247)" bullets in the BCC and BCC2 sections), `docs/06-bcc64.md` (BCC2 "Output" bullet
    naming #247), `docs/specs/memory/design-decisions.md` (new `### D21` after D20, in the existing D-entry format: Purpose,
    Rationale, Usage, Trade-offs; and the C26/C28 trade-off sentences about #247 — state that #247/D21 fixed it, keep the
    history), `src/bdos/CLAUDE.md` only if it states the old behaviour, `src/bc/code_size.csv` via
    `python3 scripts/code_size.py --record` after a full rebuild (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`).
*   **Definition of Done**: no doc still says a delete leaves a hole or that #247 is open; D21 present and linked from 05-bdos;
    `code_size.csv` has the new rows for the changed programs (BDOS.SYS / rm) and only those; no other decision text edited.
*   **Tests expected**: none (docs and size log). `python3 run_tests.py --group unit < /dev/null` stays green.
*   **Tests to modify**: `None`.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors, BDOS.SYS within `#codelimit`.
*   **Dev loop**: `python3 run_tests.py --group unit < /dev/null`; `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Finalize**: full suite `python3 run_tests.py < /dev/null` (exit 0) once before the push.
*   **Observable behaviour**: in one session, deleting a non-last file and then opening a file listed after it succeeds; the disc
    image's catalog has no zero-length row before the last used one; `rm` output unchanged.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is low stakes (test scope), not correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | sequential only because builds share the worktree |
| Required infra reflected | N/A | |

**Self-review note**: The bug and the fix rule are verified in `bdio.b` and `rm.b` on master `2ec2574`; the callers were checked to
close their write handles before deleting. The main risk is existing e2e tests whose session images or transcripts observe a
deleted `.TOK`/`.BAI`/`.IR` row: before this fix the zero-length row stayed in place, now the last entry moves into it, so a test
that checks catalog **order** after a tool deleted a file could change. None was found by grep, but if one fails by design, the
agent must report `Blocked (SPEC: test-conflict …)` rather than edit it. RM.PRG shrinks, which moves later files on `os.bdd`;
goldens are masked for positions and dots, so that is expected to be invisible.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
