# bdos + emulator: Logically Double-Sided Discs (128 Tracks, 1,856 Free Sectors) — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: A BC64 disc has 64 tracks × 16 sectors × 128 B (128 KB), with 832 allocatable sectors (12/0..63/15). The phase 3.1 disc plan (C20, #209) puts the compiler passes, BLINK, the library objects and headers on one development disc, ~900–985 sectors, which doesn't fit.
*   **Goal**: every disc has 128 tracks (256 KB, 2,048 sectors). Tracks 64–127 are "the second side" only in the numbers; the emulator has no sides or heads. 1,856 sectors are allocatable (12/0..127/15).
*   **Owner refinement (issue comment, overrides AC-2 and the emulator bullet of "What changes")**: *"instead of handling special read past end case we can simply extend all the discs with this story, they are not stored anywhere anyway, old releases discs do not need to work with those here"*. So there is **no** read-past-end/zero-fill or grow-on-write logic in the emulator; every disc this repo builds or creates is 256 KB, and old 128 KB release images are out of scope.
*   **In scope**: bdio constants and the used-sector map (256 B), the memory-map move that makes room for it, the emulator geometry, host tools (`ftool`, `ftool mkdisc`, e2e harness), docs and decisions, tests that pin the old geometry.
*   **Out of scope**: #40 (linear 80×32 addressing), any change to the boot loader (it only loads `0x20`–`0xbf`), catalog format, `ls`/`format` code (they are geometry-free, see §2.4), the roadmap doc 08 (status PRs update it; its row 48k still says "old images keep working", flagged in the PR).

### 1.1 Technical Summary

*   **Touched areas**: `src/bdos/bdioh.h`, `src/bdos/bdos.b` (`#codelimit`), emulator `src/bc64/bc64_io.py`, `src/tests/e2e_harness.py`, `scripts/check_memory_map.py`, docs (`01-emulator`, `03-compiler`, `05-bdos`, `src/bdos/CLAUDE.md`, `src/bdos/bdos.md`, `design-decisions.md`).
*   **New patterns**: none. New decision **D20** (double-sided geometry); D12 and G2 amended in place.
*   **Infrastructure changes**: memory map: file buffers `0x5d00` → `0x5c00` (still 4 × 128 B), used-sector map `0x5f00–0x5f7f` → `0x5e00–0x5eff` (256 B), bdos `#codelimit` `0x5d00` → `0x5c00`. `0x5f00–0x5fcf` becomes unused.
*   **End-state observable behaviour**: `ls` on an empty disc shows 1,856 (`0x0740`) free sectors; bdio creates, writes and reads files on tracks 64–127; `./makedisc` builds 256 KB `os.bdd`/`bcc.bdd`/`basm.bdd`/`work.bdd`; the emulator creates 256 KB empty discs.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

One geometry constant pair drives everything:

*   **Emulator** `FloppyDriveV1.TRACKS` (Python). `ftool`, `ftool_mkdisc` (`DISC_SECTORS`, `IMAGE_SIZE`, `free_sectors`), and the emulator's own range check and `create_disk` all derive from it. `src/tests/e2e_harness.py` hardcodes `TRACKS = 64` and must derive it too.
*   **bdos** `FDD_TRACKS` in `bdioh.h` (B). `BDIO_DISC_SECTORS`, `BDIO_DISC_ALLOCSECTORS`, `BDIO_DISC_ENDTRACKSECT` and `BDIO_USEDMAP_LEN` are written out as literals and pinned to each other by `test_bdioh_disc_full`.

Memory map after the change (bdos 1.1):

| Address | Contents |
|---|---|
| `0x0f00–…` | `BDOS.SYS` code (today ends ≈ `0x47d6`) + its B variable stack (grows up from `__end`) |
| `0x5c00–0x5dff` | per-handle 128-byte buffers (write handle, then 3 read handles) — `BDIO_FDESCBUF_ADDR` |
| `0x5e00–0x5eff` | used-sector map, 256 bytes, one bit per sector — `BDIO_USEDMAP_ADDR` |
| `0x5f00–0x5fcf` | unused |
| `0x5fd0` / `0x5fe0` | bdos heap / temporary file-name buffer (unchanged) |
| `0x6000` | user memory (unchanged) |

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdioh.h` | `FDD_TRACKS`, `BDIO_DISC_*`, `BDIO_USEDMAP_*`, `BDIO_FDESCBUF_ADDR`, the allocatable-area comment | Change |
| `src/bdos/bdos.b` | `#codelimit` and its comment | Change |
| `src/bdos/bdio.b` | used map / gap scan / buffers — all through the constants; only comments mentioning addresses may need updating | Reference |
| `src/bc64/bc64_io.py` `FloppyDriveV1` | `TRACKS = 128` | Change |
| `src/tests/e2e_harness.py` | `TRACKS` derived from `FloppyDriveV1.TRACKS` | Change |
| `src/ftool.py`, `src/ftool_mkdisc.py` | derive from `TRACKS`; only comments (`# 1024`, `# 131072`) and any help text naming 128 KB | Change (comments/help) |
| `scripts/check_memory_map.py` | bdos limit `0x5d00` → `0x5c00` (docstring + both checks) | Change |
| `docs/01-emulator.md` (FDD section), `docs/05-bdos.md` (memory map, disk format, layout tables, `ls`/allocation text, per-disc free counts, `createbdd`, ftool text section "exactly 131072 bytes"), `docs/03-compiler.md` (`#codelimit` example), root `CLAUDE.md` (memory map), `src/bdos/CLAUDE.md`, `src/bdos/bdos.md` | geometry and memory map | Change |
| `docs/specs/memory/design-decisions.md` | G2 (file buffers `0x5c00`, map `0x5e00`, bdos below `0x5c00`), D12 (allocatable 12/0..127/15, map at `0x5e00`), new **D20** | Change |
| tests listed in §4 `Tests to modify` | pin 64 tracks / 832 / 1024 / 131072 / `0x5d00` limit | Change |

### 2.4 Key Algorithms & Behaviour

*   **Why the B code needs no logic change** (verified while planning): bdio positions are `track << 8 | sector` words and linear sectors `track * 16 + sector` words; the highest end value becomes `0x8000` (`BDIO_DISC_ENDTRACKSECT`). The issue states B compares words unsigned (`docs/03-compiler.md`); C22 (#213) keeps that. The FDD track is one byte (0–127 fits). `bdio_markused`, `bdio_fcat_scanmem` and the gap scan use `BDIO_DISC_SECTORS`/`BDIO_USEDMAP_ADDR` only. `format` and `ls` don't use `FDD_TRACKS`. `FDD_TRACKS` itself is referenced by no B code, only by tests. The e2e test that writes past track 63 (T3) is the proof; if it fails because of a signed compare somewhere, that is a code defect for T1, not a spec change.
*   **Used-sector map**: 2,048 bits = 256 B. `BDIO_USEDMAP_RESERVEDLEN` stays `0x18` (192 reserved sectors / 8).
*   **Emulator**: `TRACKS = 128`. A read past the end of a shorter image file is **not** handled (owner comment); new empty discs are 256 KB through `create_disk`.
*   **Free sectors**: `ls` shows `BDIO_VAR_FCAT_TOTALFREE`, initialised from `BDIO_DISC_ALLOCSECTORS` = `0x0740` (1,856); goldens mask the figure as `XXXX`, so no golden should move because of it. Catalog-entry counts and file positions on system discs don't change (files are placed from 12/0 upwards).

---

## 3. Key Decisions & Assumptions

*   **Decision — owner comment replaces AC-2**: no read-past-end zero handling and no grow-on-write in the emulator; all discs built or created by the repo are 256 KB; an old 128 KB image is not supported (reads past its end are undefined/whatever the host file read returns). The AC-2 deviation is flagged in the PR (grind AC-deviation rule).
*   **Decision — map placement**: move the four file buffers down by 0x100 (`BDIO_FDESCBUF_ADDR` `0x5c00`) and put the 256-byte map right after them at `0x5e00–0x5eff`; lower bdos `#codelimit` to `0x5c00`. This keeps the existing order "buffers → map → heap" (so `test_bdioh_disc_full::test_reserved_area_constants` keeps holding unchanged, and the heap and file-name buffer don't move). bdos code ends ≈ `0x47d6` today, so its code + variable stack keep ≈ 5 KB of room below `0x5c00`. Rejected: map at `0x5f00–0x5fff` (would move the heap and name buffer, and `0x5fd0` is pinned by the test) and map at `0x5c00` below unmoved buffers (breaks the documented order and the existing constant test).
*   **Decision — no new `FDD_TRACKS`-driven B code**: constants stay literal hex in `bdioh.h` (BASM reads it; `#define` values are pasted as written), consistency stays guarded by `test_bdioh_disc_full`.
*   **Decision — D20** records the geometry (128 × 16 × 128 B, tracks 64–127 = second side in numbers only, 1,856 allocatable, no old-image compatibility per the owner, map/buffer addresses). D12 and G2 are amended in place to the new numbers.
*   **Decision — size log skipped**: estimated code-length change ≤ 2 % (constant values only; ~0 B).
*   **Decision — goldens**: free counts are masked (`XXXX`), so no golden regeneration is expected. If a golden moves anyway, it's regenerated on purpose only when the change is the disc size/free count (AC-4); anything else is a finding.
*   **Assumption (low stakes, no OQ)**: the roadmap doc 08 row 48k text ("old 128 KB images keep working") is left to the next status PR; the PR body notes it.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `FDD_TRACKS` | `0x80` | 128 tracks | `bdioh.h` |
| `BDIO_DISC_SECTORS` | `0x0800` | 128 × 16 | `bdioh.h` |
| `BDIO_DISC_ALLOCSECTORS` | `0x0740` (1,856) | 2,048 − 192 | `bdioh.h` |
| `BDIO_DISC_ENDTRACKSECT` | `0x8000` | 128 << 8 | `bdioh.h` |
| `BDIO_USEDMAP_LEN` | `0x100` | 2,048 / 8 | `bdioh.h` |
| `BDIO_USEDMAP_ADDR` | `0x5e00` | after the buffers, before the heap | `bdioh.h` |
| `BDIO_FDESCBUF_ADDR` | `0x5c00` | buffers move down 0x100 | `bdioh.h` |
| bdos `#codelimit` / map-check limit | `0x5c00` | code must end below the buffers | `bdos.b`, `check_memory_map.py` |
| `FloppyDriveV1.TRACKS` | `128` | image 262,144 B | `bc64_io.py` |
| old 128 KB images | not supported | owner comment | D20 |

### 3.2 Open Questions

None.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Geometry: bdos constants, memory-map move, emulator, host tools, unit tests | — | `Medium` |
| `T2` | Docs and design decisions (D20, D12, G2) | — | `Low` |
| `T3` | e2e: files on the second side and the free count on an empty disc | `T1` | `Medium` |

### T1 — Geometry: bdos constants, memory-map move, emulator, host tools, unit tests

*   **Amended in**: `A1` (Tests to modify: two more geometry-pinning tests and the e2e harness constant)
*   **Goal**: every disc is 128 tracks; bdio allocates over 12/0..127/15 with a 256-byte used map; the memory map has room for it; all host tools and the harness agree.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdioh.h`, `src/bdos/bdos.b`, `src/bc64/bc64_io.py`, `src/tests/e2e_harness.py`, `src/ftool.py`, `src/ftool_mkdisc.py`, `scripts/check_memory_map.py`, the tests below. Rebuild everything (`buildos`/`buildtools`/`buildapps`/`buildasm`/`makedisc`; see `src/CLAUDE.md` / memory for the python3 equivalents — the scripts are CRLF and call `winpty python`).
*   **Definition of Done**:
    *   constants per §3.1; the allocatable-area comment in `bdioh.h` says 12/0..127/15 (linear `0xc0..0x7ff`, `0x740` sectors);
    *   `bdos.b` `#codelimit 0x5c00` with its comment; `check_memory_map.py` checks bdos `< 0x5c00` (both the `sys_codeend` and the linked `__end` path, docstring too) and passes on a fresh build;
    *   emulator `TRACKS = 128`, new empty discs 262,144 B; no read-past-end special case;
    *   `e2e_harness.TRACKS` derived from the emulator; comments in `ftool.py`/`ftool_mkdisc.py` (and help text, if any names 128 KB) updated;
    *   `./makedisc` (python3 equivalent) builds 256 KB discs; full rebuild clean.
*   **Tests expected** (unit, silent per G11): `bdioh` constant consistency still green (map lies after the buffers and ends at or below the heap — already covered); add a check that the map does not overlap the four buffers and that `BDIO_FDESCBUF_ADDR` equals the bdos `#codelimit` in `bdos.b` (one source of truth for the limit); emulator: read/write on track 127 works, track 128 is out of range; `ftool mkdisc` places a file on the second side.
*   **Tests to modify**:
    *   `src/bc64/tests/test_devices.py :: FloppyDriveTests.test_geometry_constants` — pins 131,072 B; becomes 262,144 (AC-5, D20).
    *   `scripts/tests/test_check_memory_map.py :: SyntheticMaps.test_sys_codeend_at_limit`, `LinkedBdosMap.test_linked_map_passes`, `LinkedBdosMap.test_linked_map_end_at_limit_fails` (and the class docstring) — limit `0x5d00` → `0x5c00` (AC-3, Decision map placement).
    *   `src/tests/test_ftool.py :: MkdiscErrorTests.test_file_past_end_of_disc`, `MkdiscErrorTests.test_file_ending_exactly_at_end_of_disc_is_accepted`, `MkdiscOptionTests.test_slot_past_the_end_of_the_disc_is_an_error` (plus the `TRACKS`/`IMAGE_SIZE` comments) — disc end moves from sector 1024 / 63/15 to 2048 / 127/15 (AC-1, D20).
    *   `src/tests/test_ftool_text.py :: ImportErrorTests.test_disc_full` (and its comment) — four 208-sector files no longer fill the allocatable area of 1,856 (AC-1, D20).
    *   `src/tests/test_ftool_text_gap.py :: GapPlacementTests.test_reserved_area_free_in_catalog_but_alloc_area_full_is_disc_full` — same reason (AC-1, D20).
    *   `src/tests/test_e2e_bcc_disc.py :: WorkDiscTests.test_work_bdd_has_all_data_sectors_free` — 832 → 1,856 (AC-1, AC-4).
    *   `src/tests/test_ftool.py :: MkdiscErrorTests.test_explicit_start_outside_geometry` — its `64/0` subTest becomes `128/0` (`12/16` unchanged): track 64 is now inside the disc (AC-1, D20; A1).
    *   `src/tests/test_ftool_mkdisc_text.py :: FreeSectorsTest.test_gap_from_at_is_free` — the literal `830` (= 1024 − 194) becomes 1,854 (= 2048 − 194) (AC-1, D20; A1).
    *   `src/tests/e2e_harness.py` — the shared e2e helper module (no tests in it): only the `TRACKS` constant, derived from `FloppyDriveV1.TRACKS` as this task's DoD requires (D20; A1).
    *   `src/tests/test_e2e_alloc_gap.py`, `src/tests/test_e2e_ls_free.py` — module/function docstrings only ("832", "1024", "63/15"); no assertion changes (D20).

### T2 — Docs and design decisions (D20, D12, G2)

*   **Goal**: docs describe the 128-track disc and the new memory map.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: §2.3 docs rows. `docs/05-bdos.md`: memory map table (§2.1 above), "Disk format" (128 tracks, 256 KB), layout table (`12/0`–`127/15`, 1,856, `BDIO_DISC_SECTORS` `0x0800`), allocation text (map at `0x5e00`, 256 bytes), `ls` text (1,856 minus …), the per-disc free-sector sentences (recompute from the built discs: free = 1,856 − used allocatable sectors), `createbdd` row (256 KB), ftool text section ("exactly 262144 bytes"). `docs/01-emulator.md` FDD: 128 tracks × 16 × 128 = 256 KB, tracks 64–127 are the logical second side, no sides/heads emulated. `docs/03-compiler.md` `#codelimit` example `0x5c00`. `src/bdos/CLAUDE.md`, `src/bdos/bdos.md` memory map lines, the root `CLAUDE.md` "Cross-component contracts → Memory map" (file buffers `0x5c00`, used map `0x5e00`). `design-decisions.md`: G2 usage list (file buffers `0x5c00`, used map `0x5e00`, bdos below `0x5c00`), D12 (allocatable 12/0..127/15, map at `0x5e00`), new D20 after D19 (Purpose / Rationale / Usage / Trade-offs, citing #216, the owner's no-compat comment, #40 left for a later geometry change). Don't edit `docs/analysis/*` or `docs/CHANGELOG.md`.
*   **Definition of Done**: no doc outside `docs/analysis/`, the changelog and old plans still states 64 tracks, 128 KB, 832 allocatable, `0x5d00` buffers/limit or `0x5f00` map as current facts.
*   **Tests expected**: none (no tests pinned to docs).
*   **Tests to modify**: None.

### T3 — e2e: files on the second side and the free count on an empty disc

*   **Goal**: prove AC-1 end to end on the headless emulator.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py`, models `src/tests/test_e2e_alloc_gap.py` (fill helpers, `run`), `src/tests/test_e2e_ls_free.py`, `src/tests/e2e_areas.py` (area of a new module: bdos). Keep it light (tens of seconds).
*   **Definition of Done**: a new e2e module shows: (a) on a disc whose first side is filled up to near track 63 (host-side catalog fill), the BC64 creates a file whose sectors land at or beyond track 64 (catalog entry track ≥ 64), the bytes are in the 256 KB image at that offset, and reading it back (e.g. `cat`/`cp` back) gives the same bytes; (b) `ls` on a disc with only the system files (e.g. `work.bdd`-like) shows `1,856 − used` free, with an empty allocatable area giving `0740`. Registered in `e2e_areas.py` if the area table requires it.
*   **Tests expected**: e2e, silent (G11), ≤ ~30 s.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: full rebuild (python3 equivalents of `buildos`, `buildtools`, `buildapps`, `buildasm`, `makedisc`); `python3 scripts/check_memory_map.py` OK; every disc image 262,144 B.
*   **During development**: `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   **Before the PR**: full `python3 run_tests.py < /dev/null` green.
*   **Observable**: `ls` on `work.bdd` → `… 0740 sectors free` region (masked in goldens); a file written past track 63 reads back.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | the one assumption (roadmap row) is cosmetic, not correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T3 needs T1's geometry |
| Required infra reflected | N/A | no toggles/bicep |

**Self-review note**: The B code is geometry-free apart from constants, verified by reading `bdio.b`, `format.b` and grepping `FDD_TRACKS`; the e2e in T3 is the real proof that unsigned word compares hold up to `0x8000`. The map placement moves the file buffers, a G2 address, but nothing outside `bdio.b` references them (grepped `src/bdos`, `src/bcc64`). Watch the e2e fill helpers (`disc_put` caps 255 sectors per entry) and test runtime with the larger images. Unmasked progress-dot lines in goldens shouldn't move (no program size change).

---

## 7. Amendment Log

| Amendment | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- |
| A1 | T1 | test-conflict: add `test_ftool.py::MkdiscErrorTests.test_explicit_start_outside_geometry` (`at=64/0` is now inside the disc) | accepted — D20 moves the disc end from track 64 to 128 | T1 Tests to modify + entry |
| A1 | T1 | test-conflict: add `test_ftool_mkdisc_text.py::FreeSectorsTest.test_gap_from_at_is_free` (pins 830 = 1024 − 194) | accepted — AC-1/D20 change the disc to 2,048 sectors | T1 Tests to modify + entry |
| A1 | wave-1 test guard | contradiction: T1 DoD changes `src/tests/e2e_harness.py` `TRACKS`, which is not in Tests to modify | accepted — the plan required the edit but omitted the allowlist entry | T1 Tests to modify + entry (constant only) |
