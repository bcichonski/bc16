# Format -q With a Drive Leaves the Catalog Unchanged Plan (#166)

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code, pseudocode or line
> numbers; the implementation agent discovers the **how** against live code. See §4.

---

## 1. Problem Statement

*   **Context**: on master (624bb08, after #158) `format -q b:` with `utils.bdd` in B, answered `y`, prints
    `formatting disc B...` and `format error: 15`, and `ls -a b:` still lists every file (reproduced in this run). A full
    `format b:` of the same disc happens to work today and prints no error.
*   **Goal**: a quick format of a system-layout disc leaves an empty catalog that still makes it a system disc; a quick
    format of any other disc prints an error and writes nothing; `format` never prints `format error:` on success, and
    its success and error codes are disjoint.
*   **In scope**: `src/bdos/format.b` (`checksourcedrive`, `createcatalog`, `format`, `main`, and where a full format
    puts `BDOS.SYS`: A1/D-8); a new e2e module; the
    `bdos_cmdtable` golden; `docs/05-bdos.md` (`format` row); a new design decision; the size log.
*   **Out of scope**: bare `format`/drive rules (#158, D17); the bdio library; `cp`'s drive bug (#165); the name of the boot-sector entry (`BOOT    .BIN` from
    `format` vs `BOOTSECT.BIN` from `ftool mkdisc`).

### 1.1 Technical Summary

Verified by reading `src/bdos/format.b` and by a headless session (`format -q b:`, `y`, `ls -a b:`, `format b:`, `y`,
`ls -a b:`):

1.  `createcatalog()` starts with `if(result = FDD_RESULT_OK)` on a local `result` that was never assigned. Its value is
    whatever the frame slot held: in the quick path that is `0x15`, so nothing is written and `0x15` is returned
    (the `format error: 15`); in the full path it happens to be 0.
2.  `format()` returns either `checksourcedrive()`'s code (`CHECK_ALLOK` = `0xcf`, `CHECK_BOOTBINOK` = `0xc0` are
    "success" codes) or `createcatalog()`'s / `copy()`'s result (0 = success). `main` prints `format error: %x` for any
    value > 0, so success and error codes overlap.
3.  `checksourcedrive()` calls `bdio_fclose(fhandle)` also when the open failed (the handle is then an error code).
4.  In the quick path a failed check prints `drive is not a system disc%n` through `putsnl` (no format directives, so the
    `%n` is printed literally) and does not switch back to the source drive.
5.  In the full path the boot-sector copy's result is overwritten by `createcatalog()` without being checked.
6.  `createcatalog()` writes only two entries, `BOOT    .BIN` (0/0, 1 sector) and `DISC    .CAT` (0/1, 31 sectors); the full
    format then copies `BDOS.SYS` and the tools. A quick format does no copying, so with only those two entries the disc
    would lose its `BDOS.SYS` entry and `checksourcedrive()` would refuse the next `format -q` of it (D-2).

## 2. Architecture & Design

### 2.1 Architecture Overview

One B program on the booted BC64: `FORMAT.PRG` (built by `./buildtools` → `./bcl bdos/format`, on `os.bdd`). It uses
bdio through `bdosh`/`bdioh.h` (`bdio_readsect`, `bdio_writesect`, `bdio_fbinopenr`, `bdio_fclose`,
`BDIO_VAR_FCAT_PLASTFOUND`) and `bdosargs` (`changeDriveIfNeeded`, `getdriveletter`). No other program changes.

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area | Pointer | Why |
|---|---|---|
| `format` | `src/bdos/format.b` | the bug and the return-code contract |
| e2e | `src/tests/test_e2e_bdos_format.py` (model), new module, `src/tests/e2e_areas.py` `MODULE_AREA` | AC 1, 2, 4 |
| golden | `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` (`test_e2e_bdos_cmdtable.py`) | AC 5 |
| harness | `src/tests/e2e_harness.py` (`run_session(..., inspect=)`, `write_blank_disc`, `read_catalog`, `UTILS_DISK`) | a non-system disc for AC 2, byte checks |
| docs | `docs/05-bdos.md` (utilities table, `format` row), `docs/specs/memory/design-decisions.md` | contract + decision |
| size log | `scripts/code_size.py --record`, `src/bc/code_size.csv` | D-7 |

### 2.4 Key Algorithms & Behaviour

*   **Return contract of `format()`**: 0 = success; any non-zero value = an error, and no "ok" code is ever non-zero.
    `checksourcedrive()` follows the same rule (0 = system disc). `main` prints `format error: XX` only for a non-zero
    result.
*   **Quick format** (`-q`): switch to the target; check it (boot sector signature + `BDOS.SYS` in the catalog). Not a
    system disc → print an error line naming the drive (for example `error: drive B: is not a system disc`), write
    nothing, switch back to the source drive, return the non-zero check code. A system disc → remember the
    `BDOS.SYS` catalog entry found by the check (start track/sector, sector length), write a fresh catalog with the
    same entries a full format writes first (`BOOT.BIN`, `DISC.CAT`) **plus** a `BDOS.SYS` entry at the remembered place,
    all other entries empty; switch back to the source drive; return 0.
*   **Full format**: boot sector, catalog, `BDOS.SYS` and the six tools as today, except that `BDOS.SYS` is written to
    the boot loader's fixed sectors (D-8) and catalogued there, so the formatted disc boots; the tools are copied as
    today (bdio's free gap, from 0C/00). A failed boot-sector read/write stops it with that error instead of being
    overwritten. *(Amended in A1.)*
*   `createcatalog()` never reads an uninitialised variable; `checksourcedrive()` closes only a handle it opened.

## 3. Key Decisions & Assumptions

*   **D-1 (AC 3)**: 0 is the only success value of `checksourcedrive()`, `createcatalog()`, `format()`; the "ok" codes
    `CHECK_BOOTBINOK`/`CHECK_ALLOK` are dropped or no longer returned to `main`. The check's error codes (`0xe0..0xe2`)
    stay; they are printed only as `format error: XX` after the descriptive line.
*   **D-2 (AC 1, assumption, flagged to the owner)**: "the system entries `format` creates" on a quick format are
    `BOOT.BIN`, `DISC.CAT` and the disc's existing `BDOS.SYS` entry (kept where it is). Reason: the issue says the disc
    "has the system layout"; dropping the `BDOS.SYS` entry would leave its sectors uncatalogued and make the disc fail
    `format -q` and the system-disc check afterwards. `ls b:` (no `-a`) shows no files, because these three entries have
    the system attribute. The kept entry gets the attributes `format` gives system entries (`SR--`).
*   **D-3**: the boot entry keeps `format`'s existing name `BOOT    BIN` (the full format already writes it); aligning it with
    mkdisc's `BOOTSECT.BIN` is out of scope.
*   **D-4 (AC 2)**: "changes nothing" = both disc images byte-identical after the session and the shell still on A.
*   **D-5 (AC 4)**: the e2e tests use `format -q b:` / `format b:` with A current and never bare `format` (D17); the
    non-system disc is the harness blank disc (`write_blank_disc`) mounted in B.
*   **D-6**: new design decision **D18** (next free D-id on master 624bb08; re-check `origin/master` before the PR).
*   **D-7 (size rule)**: only `FORMAT.PRG` changes. Estimated +150 … +350 B on ≈7.3 KB (`FORMAT.PRG` is 0x1C80 B on
    the built disc), i.e. 2–5 % of the affected program, so the size step runs: one `code_size.py --record` after the
    final build and a size line in the PR. If the measured change is ≤ 2 %, skip the record (owner rule).
*   **D-8 (owner, A1: "boot must stay at place!")**: a full format writes `BDOS.SYS` to sectors 0x20..0xbf
    (02/00..0B/0F, `BDIO_DISC_BDOSFIRSTSECT`..`BDIO_DISC_BDOSLASTSECT`), the range `boot.basm` loads at fixed
    positions, and catalogs it there with the source entry's length and the system attributes, exactly the layout
    `ftool mkdisc` gives (`src/disc.bddmanifest`: `BDOS.SYS at=2/0 max=160`). Verified before A1: the full format put it
    at 0C/00 (bdio's free gap, sectors 0..191 are never allocated), and `boot.basm` reads only 0x20..0xbf, so such a
    disc could not boot. The copy is sector-level (raw sector read on the source, raw write on the target), not via
    `bdio_fcreate`, because bdio never allocates below 0xc0. The quick format already keeps `BDOS.SYS` in place (D-2).
*   **Assumption A1**: no test other than the cmdtable golden pins `format -q b:` on a system disc (grep `format` in
    `src/tests`, goldens: only `bdos_cmdtable` and `test_e2e_bdos_format`, whose `-q` case is a cancelled one).

### 3.1 Decision Lock (Constants & Policies)

| Item | Value |
|---|---|
| success code of `format()` | 0 |
| quick-format catalog | `BOOT    BIN` 0/0 len 1, `DISC    CAT` 0/1 len 31, `BDOS    SYS` at its old place and length, attributes `SR`; all other entries empty |
| decision id | D18 |
| full-format `BDOS.SYS` place | sectors 0x20..0xbf (02/00), length from the source entry, attributes `SR` (A1) |

### 3.2 Open Questions

None.

## 4. Task Breakdown

**The implementation agent owns the *how***: it reads live code, designs the edits and writes the tests.

### T1 — Fix `format`: return codes, catalog creation, quick format keeps `BDOS.SYS`; e2e tests

*   **Depends on**: —
*   **Complexity**: Medium
*   **Pointers**: `src/bdos/format.b`; `src/bdos/bdioh.h` (catalog offsets, `BDIO_VAR_FCAT_PLASTFOUND`);
    `src/bdos/bdosargs.b`; `src/tests/test_e2e_bdos_format.py` (model for sessions and `inspect`);
    `src/tests/e2e_harness.py`; `src/tests/e2e_areas.py`; `src/tests/test_e2e_bdos_cmdtable.py` + its golden.
*   **Definition of Done**:
    *   behaviour of §2.4 and D-1…D-4; `ls b:` after `format -q b:` on `utils.bdd` lists no files, and `ls -a b:` lists exactly
        `BOOT.BIN`, `DISC.CAT`, `BDOS.SYS`; the B disc still passes a second `format -q b:`;
    *   `format -q b:` on a blank disc prints one error line naming the drive and `format error: XX`, both images are
        byte-identical, the shell stays on A;
    *   no `format error:` after a successful quick or full format;
    *   a new e2e module (registered in `e2e_areas.py`, area `bdos`) covers all of the above in at most two sessions, never
        uses bare `format`, and is silent when it passes (G11);
    *   the cmdtable golden is regenerated (`--update-golden` or the test's own update path) and shows the new quick
        format output and an empty `ls b:`.
*   **Test expectations**: e2e (booted system): quick format on a system disc (listing, catalog via `read_catalog` on the
    inspected image: three system entries, `BDOS.SYS` start/length unchanged), quick format on a blank disc (error,
    byte-identical discs), full format (no `format error:`). Unit: none (B program).
*   **Tests to modify**:
    *   `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` — reason: AC 5, the golden records the buggy `format error: 15`
        and the unchanged `ls b:` listing.
    *   `src/tests/e2e_areas.py` — reason: registers the new e2e module (repo rule, `test_areas`).

### T3 — Full format writes `BDOS.SYS` where the boot loader reads it (A1)

*   **Amended in**: `A1`
*   **Depends on**: T1 (same file and test module)
*   **Complexity**: Medium
*   **Pointers**: `src/bdos/format.b` (`format` full path, `copy`, `createcatalog`/`newfcatentry`); `src/bdos/boot.basm`
    (fixed sector range); `src/bdos/bdioh.h` (`BDIO_DISC_BDOS*`, catalog offsets, `bdio_tracksector_add`);
    `src/disc.bddmanifest`; the T1 e2e module and `test_e2e_bdos_format.py` (`BdosFormatConfirmedTests`).
*   **Definition of Done**:
    *   after `format b:` the catalog of B has `BDOS.SYS` at 02/00 with the source's length, its sectors equal the source
        disc's `BDOS.SYS` bytes, and the six tools are still copied and listed;
    *   the fully formatted B image **boots**: an e2e session started with that image as drive A reaches the bdos shell
        prompt and runs `ls` (the image comes from the first session's `inspect`);
    *   no `format error:` on success; a read/write error in the `BDOS.SYS` copy stops the format with a non-zero code.
*   **Test expectations**: e2e (booted system): catalog place of `BDOS.SYS` (`read_catalog` on the inspected image),
    sector bytes equal to the source file (`read_file`), boot of the formatted image. Add to the T1 module (new
    tests/classes), registered as in T1; tests silent (G11).
*   **Tests to modify**: None (`BdosFormatConfirmedTests` only checks names in the listing, which stay).

### T2 — Docs, decision D18, size record

*   **Depends on**: T1, T3
*   **Complexity**: Low
*   **Pointers**: `docs/05-bdos.md` (utilities table, `format` row; the cmdtable note near "command lines"),
    `docs/specs/memory/design-decisions.md` (after D17), `scripts/code_size.py`, `src/bc/code_size.csv`.
*   **Definition of Done**: the `format` row states the quick-format result (empty catalog keeping `BOOT.BIN`, `DISC.CAT`,
    `BDOS.SYS`), the non-system-disc error, and that `format error: XX` appears only on failure; D18 records D-1/D-2
    (purpose, rationale, usage, rejected alternatives: two-entry catalog, rewriting from the source disc) and D-8 (full format keeps `BDOS.SYS` at the boot
    loader's sectors; rejected: changing bdio's allocator or the boot loader); a clean
    rebuild then `python3 scripts/code_size.py --record` only if `FORMAT.PRG` changed by more than 2 % (D-7), and the
    measured delta is written in the task notes.
*   **Test expectations**: none new (no tests pinned to docs).
*   **Tests to modify**: None

## 5. Verification

*   Wave barrier: `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   Before the PR: the full suite `python3 run_tests.py < /dev/null` once.
*   Manual: the probe session of §1.1 shows the new outputs.

## 6. Fact-Integrity Checklist

| Check | Result |
|---|---|
| Bug reproduced on master | Yes — `format error: 15`, catalog unchanged; full format OK |
| Every AC mapped | AC1 → T1 (D-2), AC2 → T1 (D-4), AC3 → T1 (D-1), AC4 → T1 (D-5), AC5 → T1 golden; owner A1 → T3 (D-8) |
| Open Questions empty | Yes |
| Every task has DoD and Tests to modify | Yes |
| Tests to modify searched | Yes — grep `format` in `src/tests` and goldens (A1) |
| No code/pseudocode in tasks | Yes |

Self-review: the one judgement call is D-2 (keep the `BDOS.SYS` entry on a quick format). It is the reading that keeps
the disc a system disc as the issue describes it; it is flagged for the owner in the PR.

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
|---|---|---|---|
| A1 | owner: full format must keep `BDOS.SYS` where the boot loader reads it ("boot must stay at place!") | accepted — verified: `boot.basm` loads 0x20..0xbf, full format wrote 0C/00 | O-1 replaced by D-8; §1/§2.4/§3.1 updated; new T3; T2 depends on T3 |
