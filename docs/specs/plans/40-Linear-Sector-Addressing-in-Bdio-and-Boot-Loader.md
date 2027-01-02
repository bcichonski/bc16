# #40 Linear Sector Addressing in Bdio and the Boot Loader Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: bdio, `format`, BLINK and the boot loader carry disc positions as a track byte and a sector byte. The shifts by 4 and the `& 0x0f` masks fix 16 sectors per track in every routine. The host tools and the emulator fix the geometry in class constants.
*   **Goal**: a disc position is one 16-bit linear sector number everywhere in bdio and the boot loader. The geometry is defined once in `bdioh.h`, and it is used only at the drive call and where a v1 catalog entry is read or written. An 80 × 32 disc works in the emulator with a system built for that geometry.
*   **In scope**: `bdioh`, `bdio` and its parts, `bdosh`, `format`, BLINK's gap calculation, `boot.basm`, emulator geometry, `ftool` geometry, `check_memory_map.py`, tests, docs, size log, and the fix `scripts/code_size.py` needs to record it (D-10).
*   **Out of scope**:
    *   Catalog v2, dates and file sizes over 255 sectors (#39), load addresses (#42). Their open owner decisions stay open.
    *   Reading the geometry from the disc or the drive at run time. It belongs with the boot descriptor of roadmap row 3.1 (#39).
    *   The read-buffer overlap #357. It concerns the legacy layout only, and nothing here touches it.
    *   The sector-count wrap #362.

### 1.1 Technical Summary

*   **Touched**: `src/bdos/`, `src/bcc64/blink.b`, `src/bc64/` (floppy drive, machine, CLI), `src/ftool*.py`, `scripts/check_memory_map.py`, docs.
*   **New abstraction**: one geometry block in `bdioh.h`, and two helpers in `bdioh.b` that convert a v1 catalog entry's start to and from a linear number.
*   **Host options**: `bc64.py --floppy-geometry 80x32` and `ftool --geometry 80x32 COMMAND …`. The default stays 128 × 16.
*   **Memory map and disc format**: unchanged for the default geometry.
*   **End state**: the default discs keep the same catalog format and layout. An 80 × 32 build boots, formats, lists, creates and copies files.

### 1.2 Facts from the issue

| # | Fact | Status on master `d5c4432` |
| :--- | :--- | :--- |
| AC-1 | No `& 0x0f` or nibble packing for sectors in `bdio.b` or `boot.basm`; geometry from one place | Still open. `bdio.b` now also means its parts `bdiocat.b`, `bdiofile.b`, `bdiorw.b` |
| AC-2 | With 64 × 16 the system disc boots and every program works, same disc format | The default has been 128 × 16 since #216 (D20). Read as "today's default geometry, same v1 format" (DV-1) |
| AC-3 | With 80 × 32: `format`, file creation, `ls`, `cp` and booting work, "after #39, or with v1 limits" | Delivered with v1 limits |
| AC-4 | The loader fits in 128 bytes (assert); the memory map in `docs/05-bdos.md` and G2 is unchanged | The issue's descriptor addresses are the retired layout. The live ones are in `bdioh.h` (D24) |

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components

| Component | Owner |
| :--- | :--- |
| bdos, boot loader, BLINK, emulator, `ftool` | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  G["bdioh.h geometry block"] --> IO["bdio_iosec"]
  G --> E["v1 entry helpers in bdioh.b"]
  G --> L["boot.basm"]
  F["format, BLINK"] -->|linear sector| K["bdio in the kernel"]
  F --> E
  K --> E
  K -->|linear sector| IO
  IO -->|track, sector| D["FloppyDriveV1"]
  L -->|track, sector| D
  M["ftool mkdisc --geometry"] --> I["disc image"]
  D --> I
```

#### Flow diagram (new file)

```mermaid
sequenceDiagram
  participant P as program
  participant B as bdio
  participant S as bdio_iosec
  participant D as drive
  P->>B: fcreate, write, fclose
  B->>B: scan the catalog, each v1 start to linear
  B->>B: pick the largest gap, linear start and end
  B->>S: read or write linear sector n
  S->>D: track = n >> shift, sector = n and mask
  B->>B: store the linear start in the v1 entry as track and sector
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File | Role in this change | Action |
| :--- | :--- | :--- |
| `src/bdos/bdioh.h` | Geometry block, word-sized position variables, descriptor offsets, helper prototypes | Change |
| `src/bdos/bdioh.b` | `bdio_tracksector_add` goes; the two v1 entry helpers come | Change |
| `src/bdos/bdio.b`, `bdio.h`, `bdiocat.b`, `bdiofile.b`, `bdiorw.b` | Linear numbers throughout; `bdio_iosec` is the only drive conversion | Change |
| `src/bdos/bdosh.b`, `bdosh.h` | `bdio_readsect` and `bdio_writesect` take one linear sector word | Change |
| `src/bdos/format.b` | Linear loops; v1 entries through the helpers | Change |
| `src/bcc64/blink.b` | Gap = gap end + 1 − next free sector, as plain words | Change |
| `src/bdos/boot.basm` | 16-bit linear counter, geometry from `bdioh.h` | Change |
| `src/bc64/bc64_io.py`, `bc64_machine.py`, `src/bc64.py` | Geometry per drive device, CLI option | Change |
| `src/ftool.py`, `ftool_mkdisc.py`, `ftool_text.py` | Geometry option | Change |
| `scripts/check_memory_map.py` | Names and sizes of the changed bdio variables | Change |
| `scripts/measurements/objsize.py` | Assembles a copy of each source in a temporary folder; needs `bdioh.h` beside the loader's copy | Change |
| `scripts/code_size.py`, `scripts/tests/test_code_size.py` | Start address of the composed `BDOS.SYS` image, which has no map of its own (D-10) | Change |
| `src/tests/e2e_areas.py` | Declarations of the new e2e modules | Change (protected, see tasks) |
| `ls.b`, `cp.b`, `rm.b`, `cat.b`, `cha.b`, `texted.b` | Print or skip catalog bytes only; no position arithmetic | Reference |

### 2.4 Key Algorithms & Behaviour

**Geometry block (one place).** A marked block at the top of `bdioh.h` holds everything that changes with the geometry. Values stay literal hex: BASM, `bc81asmc` and `check_memory_map.py` read a define only as one number (D20).

| Define | 128 × 16 (committed) | 80 × 32 (test build) |
| :--- | :--- | :--- |
| `FDD_TRACKS` | `0x80` | `0x50` |
| `FDD_SECTORS` | `0x10` | `0x20` |
| `FDD_SECTSHIFT` (new) | `0x04` | `0x05` |
| `FDD_SECTMASK` (new) | `0x0f` | `0x1f` |
| `BDIO_DISC_SECTORS` | `0x0800` | `0x0a00` |
| `BDIO_DISC_ALLOCSECTORS` | `0x0740` | `0x0940` |
| `BDIO_USEDMAP_ADDR` | `0x3ed0` | `0x3e90` |
| `BDIO_USEDMAP_LEN` | `0x0100` | `0x0140` |

*   Sectors per track must be a power of two, and tracks at most 255.
*   The 80 × 32 map needs 320 bytes and must still end at or below the name buffer (`0x3fd0`), so it starts 64 bytes lower. The code limit `0x3ad0` stays, which leaves at least 960 bytes for the B stack in that build.

**Reserved ranges are linear and do not depend on the geometry**: boot sector 0, catalog `0x01..0x1f`, BDOS slot `0x20..0xbf`, first allocatable `0xc0`. On 80 × 32 the slot therefore starts at track 1 sector 0.

**Position variables.** Each track/sector byte pair becomes one big-endian word at the same address. No address, descriptor length or buffer moves.

| Pair today | Word |
| :--- | :--- |
| `BDIO_VAR_FCAT_SCAN_TRACK/SCAN_SECT` | `BDIO_VAR_FCAT_SCANSECT` at `0xfa02` |
| `BDIO_VAR_FCAT_FREETRACK/FREESECT` | `BDIO_VAR_FCAT_FREESECT` at `0xfa05` |
| descriptor `CURRTRACK/CURRSECT` | `CURRSECT` at offset `0x02` |
| descriptor `FCATTRACK/FCATSECT` | `FCATSECT` at offset `0x06` |
| `BDIO_VAR_FCAT_GAPEND` (`0xfa0a`, track << 8 \| sector) | linear, same address |

The defines that lose their meaning go: `BDIO_FCAT_STARTTRACK`, `BDIO_FCAT_STARTSECTOR`, `BDIO_FCAT_ENDTRACK`, `BDIO_DISC_ENDTRACKSECT` and the `…TRACK` half of each pair.

**`bdio_iosec`** takes command, linear sector and buffer. A sector at or past `BDIO_DISC_SECTORS` must reach the drive as a track that no geometry has (`0xff`), so the drive itself answers `0xe2` or `0xe3` as it does today. Without this rule the track byte is cut to 8 bits and a bad number reads or writes a valid sector.

**v1 catalog entries.** The entry bytes keep the v1 format, with track and sector in the build's geometry. Two helpers in `bdioh.b` are the only code that reads or writes them: entry to linear number, and linear number to entry. The kernel and `format` both use them.

**Catalog scan.** One helper reads a catalog sector and records its number in `BDIO_VAR_FCAT_SCANSECT`. First and next scan, the new entry and `fclose` use it. The scan ends after `BDIO_DISC_FCATLASTSECT`.

**Unchanged behaviour**: largest-gap rule and tie-break, disc-full and write-error codes, free-sector total, compact delete, dots, messages, the append position of a handle opened without `fcreate`.

**Raw sector calls.** `bdio` calls `0x00` and `0x01` take the linear sector in `CSCI`. The wrappers become `bdio_readsect(sector, buffer)` and `bdio_writesect(sector, buffer)`.

**Boot loader.**
*   The counter is a 16-bit linear sector number that starts at `BDIO_DISC_BDOSFIRSTSECT`. Track and sector come from it with `FDD_SECTSHIFT` and `FDD_SECTMASK`, read by `#include bdioh.h`.
*   The D22 patch contract stays: `mov a, 0xbf` at offset `0x3c`, with the operand that `mkdisc` sets at `0x3d`. The loader compares it with the low byte of the counter. That is unique, because the slot has 160 sectors.
*   One status check after each sector replaces two. It demands exactly `READY`. A failed DMA set-up is caught there, because the drive then refuses the read command and stays in a failure state.
*   The messages, the load address `0x0f00` and the signature at `0x7c` stay. The free bytes before the signature are zero padding.

**Emulator.** `FloppyDriveV1` takes tracks and sectors, with its class constants `TRACKS` and `SECTORS` as defaults. Range checks, offsets and new blank images use the instance's values. One geometry holds for both drives.

**ftool.** `--geometry TxS` goes before the command and applies to every disc command: `createbdd`, `mkdisc`, the three sector commands and the two text commands. In a manifest, `at=T/S` always means linear sector T × 16 + S, so one manifest gives the same linear layout in every geometry. Only the entry bytes and the image size change.

**Wrong geometry.** A system built for one geometry does not detect a disc of another. On a drive of the wrong geometry the 80 × 32 disc prints `err` and drops to the bcOS monitor.

### 2.5 Prototype evidence

Measured on a scratch export of `origin/master` with all source changes of this plan. Nothing was committed.

| Check | Result |
| :--- | :--- |
| Boot loader code before the signature | 111 of 124 bytes, 13 free (master: 124, 0 free); `bd_dend` at `0x0e3c` |
| Kernel | 13,223 → 12,235 bytes, `__end` `0x3627` → `0x324b`, limit `0x3ad0` |
| `format.prg` / `blink.prg` | 7,079 → 6,673 / 17,866 → 17,806 bytes |
| `ls`, `cp`, `rm`, `cat`, `cha`, `texted` | same sizes |
| Default geometry, e2e quick tier | 310 tests pass; no golden changed. The only edit needed was the raw-call test in T3. Run just before the last kernel edit (one `#(…)` at a line start spelled as `peek16(…)`, +11 bytes) |
| Unit tests (`src/tests`, assembler, compiler, emulator, `check_memory_map`) | the failures left are the tests listed under `Tests to modify`; `check_memory_map.py` needs its variable list updated (T3) |
| Source discs | `./makesrcdisc` builds; the smallest free space is on `srcbcc.bdd`, 365 sectors |
| 80 × 32 build | boots; `ls`, `cp`, run a program and a full `format b:` work; the formatted disc boots in drive A |
| 80 × 32, file above linear sector 2048 | `cp` allocates it at sector 2100, and a copy of that copy at 2130 |
| B stack in an `ls`/`cp`/`rm`/`cat` session | 81 bytes deep in every build |

---

## 3. Key Decisions & Assumptions

*   **D-1 Deliver #40 alone, on the v1 catalog.** The roadmap says #39, #40 and #42 are "designed once", but #39 has open owner decisions. Positions in memory are already 16-bit linear numbers, and v1 bytes are touched in two helpers only, so catalog v2 replaces those helpers and nothing else.
*   **D-2 Geometry is a build constant (assumption).** The issue asks for "the geometry constants (later read from the disc or the drive)". Reading it at run time needs a disc field or a drive command, and that is the boot descriptor of #39. AC-3 is met by a system built with the 80 × 32 values of §2.4.
*   **D-3 The 80 × 32 system is a test build, not a shipped disc.** Tests build it in a temporary copy of the sources. The committed tree, the five discs and the release stay 128 × 16.
*   **D-4 Raw calls `0x00`/`0x01` become linear.** The issue says that only `bdio_iosec` converts. `format` is the only program that uses them. No bc128 release exists yet, and legacy programs are already refused with `0xfb`. Programs that use these calls must be rebuilt.
*   **D-5 `boot.basm` includes `bdioh.h`.** It is the only way for the loader to share the one geometry block. Five assembler tests and the measuring script `scripts/measurements/objsize.py` assemble `boot.basm` without `bdioh.h` in reach, so they must change (T2).
*   **D-6 The loader keeps the one-byte end operand (D22).** `mkdisc`, the legacy disc and their tests keep working.
*   **D-7 Size log needed.** The estimate, from the prototype, is −7.5 % for the kernel, −5.7 % for `format` and −0.3 % for BLINK. The first two are above 2 %, so T5 records sizes.
*   **D-8 No version bump.** The shell stays `bDOS 1.5`, and markers and goldens stay. Only the loader's comment header changes.
*   **D-9 New decision records**: `D27` (linear sectors, geometry block) and `E24` (drive geometry). `D26` and `E23` are the last ones on master.

*   **D-10 Fix the size tool here (A1).** `code_size.py` reads an image's start address from the map beside it. Since #307 `BDOS.SYS` is composed by `src/bdos128.py` and has maps only for its parts, so `--record` refuses on every tree, clean master included. #308 worked around it by hand. The owner's rule asks for a record here (D-7). The fix is confined to the measuring script: the start address comes from the map of the installer `bdosinst`, the first part of the image, as in #308. The build and its outputs do not change.

### 3.1 Decision Lock

| Constant / Policy | Value | Why | Where |
| :--- | :--- | :--- | :--- |
| Default geometry | 128 × 16 | same discs (AC-2) | `bdioh.h`, `FloppyDriveV1` |
| Geometry option syntax | `TRACKSxSECTORS`, decimal, tracks 1–255, sectors a power of two from 16 to 128; anything else is a usage error | the shift and mask need a power of two, and the 31-sector catalog must stay on tracks 0–1 | `bc64.py`, `ftool.py` |
| Out-of-range sector | drive error `0xe2` / `0xe3` | same result as today | `bdio_iosec` |
| Patch contract | `11 bf` at `0x3c` | D22 | `boot.basm`, `ftool_mkdisc.py` |
| Kernel limit, default used-sector map | `0x3ad0`, `0x3ed0` | AC-4 | `bdioh.h` |

### 3.2 Open Questions

No open questions.

### 3.3 Deviations to state in the PR

| Id | Issue text | What is delivered |
| :--- | :--- | :--- |
| DV-1 | "64×16" in AC-2 and as the emulator default | 128 × 16, today's default (D20) |
| DV-2 | Design together with #39 | #40 only, on v1 (D-1). #39 and #42 stay open and undecided |
| DV-3 | Geometry "later read from the disc or the drive" | Build constant (D-2). Proposed: a comment on #39 that the boot descriptor should carry the geometry |
| DV-4 | Loader "start/end linear sector" | 16-bit counter; the end is compared on its low byte (D-6) |
| DV-5 | — | Raw calls `0x00`/`0x01` change their argument (D-4) |
| DV-6 | "80×32 disc image in the emulator" | Needs a system built for 80 × 32 and `--floppy-geometry 80x32`. The shipped discs do not read it |
| DV-7 | Memory map unchanged (AC-4) | True for the shipped build. The 80 × 32 test build moves the used-sector map to `0x3e90` |
| DV-8 | — | `scripts/code_size.py` is fixed so that it can record sizes again (D-10). The defect is older than #40 |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Drive and `ftool` geometry on the host | — | `Medium` |
| `T2` | Geometry block and linear boot loader | — | `Medium` |
| `T3` | Linear sectors in bdio, `format` and BLINK | `T2` | `High` |
| `T4` | 80 × 32 end-to-end proof | `T1`, `T2`, `T3` | `Medium` |
| `T5` | Docs, decisions and size log | `T1`–`T4`, `T6` | `Medium` |
| `T6` | Size tool measures the composed `BDOS.SYS` | — | `Low` |

Rules for every task:
*   Source lines are at most 80 characters, with no text `asm` in B, no debug prints and no values passed through scratch cells.
*   No B source line may start with `#(`. `bc_tok_corpus_tests` counts such a line as a directive and fails; use `peek16(…)` there.
*   Tests must not read docs text, and must not pin counts or full lists of growing sets.

### T1 — Drive and `ftool` geometry on the host

*   **Goal**: the emulator and `ftool` work with a chosen geometry, and behave as before without one.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_io.py` (`FloppyDriveV1`), `src/bc64/bc64_machine.py`, `src/bc64.py`, `src/ftool.py`, `src/ftool_mkdisc.py`, `src/ftool_text.py`.
*   **Definition of Done**:
    *   `FloppyDriveV1` and `Bc64` take a geometry, and `bc64.py --floppy-geometry TxS` passes it. `--floppy-geometry` with `--no-floppy` is a usage error.
    *   `ftool --geometry TxS COMMAND …` works for every disc command. One parser validates the value for both tools (§3.1).
    *   `mkdisc` keeps the linear layout of a manifest in every geometry. The BDOS slot, catalog and first allocatable sector are linear constants, not multiples of the sectors per track.
    *   The module constants other code imports (`SECTORS`, `TRACKS`, `DISC_SECTORS`, `IMAGE_SIZE`, `ALLOC_FIRST_SECTOR`) keep their names and default values.
    *   The images of all manifests are byte-identical to master's when no option is given.
*   **Tests expected** (unit), in new modules `src/bc64/tests/test_floppy_geometry.py` and `src/tests/test_ftool_geometry.py`:
    *   an 80 × 32 drive reads and writes the last sector at the right image offset, refuses track 80 and sector 32, and creates a 327,680-byte blank image;
    *   the default drive still refuses sector 16;
    *   bad option values are usage errors;
    *   the same manifest gives the same linear positions in both geometries, with entry bytes in the chosen one;
    *   text import and export round-trip on an 80 × 32 image.
*   **Tests to modify**: `None`

### T2 — Geometry block and linear boot loader

*   **Goal**: `bdioh.h` holds the geometry block, and the loader reads `BDOS.SYS` with a 16-bit linear counter that uses it.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdioh.h`, `src/bdos/boot.basm`, `scripts/measurements/objsize.py`, `docs/02-assembler.md` (include rules, 16-bit operations).
*   **Definition of Done**:
    *   `FDD_SECTSHIFT` and `FDD_SECTMASK` exist, and the defines of §2.4's table stand together in one marked block.
    *   The loader contains no literal geometry shift or mask. It assembles with `--cpu bc8183`.
    *   `bd_dend` stays at `0x0e3c` with bytes `11 bf`, `.def bd_shell, 0x0f00` stays, and the `.assert` that ends the sector at or below `0x0e80` stays.
    *   The built `boot.sector` is 128 bytes with the signature at `0x7c`, and `os.bdd` boots.
    *   `python3 scripts/measurements/objsize.py src OLD_SRC` runs to the end with its default source list, `boot.basm` included. `OLD_SRC` is the `src` folder of an exported master tree. The script puts the headers a source includes beside its copy; its output format stays.
*   **Tests expected** (unit), in a new module `src/tests/test_bdioh_geometry.py`:
    *   shift, mask and sectors per track agree, and the block's tracks and sectors equal the `FloppyDriveV1` defaults;
    *   the real loader, assembled against a copy of `bdioh.h` with the 80 × 32 values, differs from the default one only in the shift and mask operands.
    *   Existing `test_e2e_boot_reads` covers the read sequence and must pass unchanged.
*   **Tests to modify** (D-5, AC-1: the loader takes its geometry from `bdioh.h`, so its text no longer assembles alone. Only the way the source is loaded may change; every assertion stays):
    *   `src/bc81asmc/tests/bc81asmc_contract_tests.py` :: `TestBootContract.test_committed_boot_assembles` — must run the pre-pass with the include folder (AC-1 / D-5)
    *   `src/bc81asmc/tests/bc81asmc_contract_tests.py` :: `TestBootContract.test_boot_with_extra_byte_fails_assert` — same reason (AC-1 / D-5)
    *   `src/bc81asmc/tests/bc81asmc_listing_tests.py` :: `TestRealImages.test_boot` — same reason (AC-1 / D-5)
    *   `src/bc81asmc/tests/bc81asmc_listing_tests.py` :: `TestCli.test_bcos_btap_identical_with_flags` — copies `boot.basm` to a temp folder, which now needs `bdioh.h` beside it (AC-1 / D-5)
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py` :: `TestConsistencyWithFlat.test_repo_sources` — the `boot.basm` subtest needs the include folder (AC-1 / D-5)

### T3 — Linear sectors in bdio, `format` and BLINK

*   **Goal**: every disc position in the kernel, `format` and BLINK is a linear word, converted only in `bdio_iosec` and the two v1 entry helpers.
*   **Depends on**: `T2`
*   **Complexity**: `High`
*   **Pointers**: `src/bdos/bdioh.h`, `bdioh.b`, `bdio.b`, `bdio.h`, `bdiocat.b`, `bdiofile.b`, `bdiorw.b`, `bdosh.b`, `bdosh.h`, `format.b`; `src/bcc64/blink.b`; `scripts/check_memory_map.py`.
*   **Definition of Done**:
    *   `bdio_tracksector_add` and the retired defines are gone, and no source shifts or masks a sector with a literal.
    *   Variable and descriptor addresses are those of §2.4, and `check_memory_map.py` knows the new names and sizes and passes on a fresh build.
    *   An out-of-range linear sector gives the drive's error and changes no sector.
    *   The kernel ends below `0x3ad0` with no `#codelimit` change. The prototype ended at `0x324b`; a result far above it needs a reason.
    *   All five discs and the source discs (`./makesrcdisc`) build.
*   **Tests expected**:
    *   e2e, new module `src/tests/test_e2e_linear_sectors.py`, run by a small B program on a scratch disc: the raw calls read and write the first and last sector by linear number; a sector at the disc end and one whose track would wrap to a valid one (for example `0x1000`) return `E2` on read and `E3` on write, and the image is unchanged.
    *   unit, added to `src/tests/test_bdioh_geometry.py`: no code line of the bdio sources, `format.b`, `blink.b` or `boot.basm` names a retired define or `bdio_tracksector_add`.
    *   Existing allocation, delete, format, buffered I/O and BLINK disc-full modules must pass unchanged.
*   **Tests to modify**:
    *   `src/tests/test_bdioh_disc_full.py` :: `BdiohDiscFullTests.test_reserved_area_constants` — its last geometry line checks `BDIO_DISC_ENDTRACKSECT`, a packed track/sector word that no longer exists (AC-1). Remove that line only
    *   `src/tests/test_e2e_bdos128.py` :: `Bdos128Tests.test_calls_and_slot_two_file_read` — the `CALLS` program passes the last sector as `0x7f0f` (track 127, sector 15); calls `0x00`/`0x01` now take `0x07ff` (D-4). Change those arguments only
    *   `src/tests/e2e_areas.py` :: `MODULE_AREA`, `MODULE_USES` — declare `test_e2e_linear_sectors` (new module, AC-1)

### T4 — 80 × 32 end-to-end proof

*   **Goal**: AC-3 is proven by tests that build and boot an 80 × 32 system.
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py` (reference: `run_session` takes `launcher` and `extra_env`), `src/tests/e2e_fdd_reads_launcher.py` (pattern), `scripts/code_size.py` (pattern for building in a temp copy with LF scripts), `src/disc.bddmanifest`.
*   **Definition of Done**:
    *   A new helper `src/tests/e2e_geometry_lib.py` copies the sources to a temp folder, rewrites only the geometry block to the 80 × 32 values, builds the kernel, loader and utilities there, and makes the disc with `ftool --geometry 80x32`. It fails if a define of the block is missing. The build took about 10 s in the prototype.
    *   A new launcher `src/tests/e2e_geometry_launcher.py` adds `--floppy-geometry`. The harness is not changed.
    *   The repo tree is unchanged after the run.
*   **Tests expected** (e2e), new module `src/tests/test_e2e_geometry.py`, one build shared by the class:
    *   the 80 × 32 system disc boots and `ls -a` lists the catalog's own positions;
    *   a program runs, and `cp` gives an identical file on the same and on the other drive;
    *   `format b:` of a blank 80 × 32 disc gives a disc that boots in drive A;
    *   on a disc filled past linear sector 2048 a new file is allocated above it, reads back identical and overlaps nothing;
    *   `rm` of a copied file (with `-f`, as the copy keeps the S attribute) frees its sectors, and `format -q` empties the disc;
    *   the free figure of `ls` matches the catalog;
    *   unit part, no boot: the 80 × 32 map lies between the code limit and the name buffer, and holds one bit per sector.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` :: `MODULE_AREA`, `MODULE_USES` — declare `test_e2e_geometry` with the sources it builds (new module, AC-3). Not in `HAPPY`: it is not a main flow. Not in `SLOW` unless its measured time meets the rule in `docs/specs/memory/design-decisions.md` (G13)

### T5 — Docs, decisions and size log

*   **Goal**: the reference pages, decisions and size log describe the delivered system.
*   **Amended in**: `A1`. **Left to do**: only the size log. Run `--record` once with the tool of T6, and replace the last paragraph of the `.sizes.md` file, which says that the tool could not append rows. The docs, the decisions and the comparison table are in the working tree and stay as they are.
*   **Depends on**: `T1`, `T2`, `T3`, `T4`, `T6`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/05-bdos.md` (Boot, memory map sizes, Allocation, call table, handles, `ftool`), `docs/01-emulator.md` (CLI options, port `0x8`), `docs/02-assembler.md` (loader listing and map excerpts), `docs/06-bcc64.md` (gap end), `docs/analysis/08-roadmap.md` row 3.1, `docs/analysis/03-bcos-bdos.md` section 3, `README.md` roadmap row 7, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bdos/bdos.md`, `docs/specs/memory/design-decisions.md`, `src/bc/code_size.csv`.
*   **Definition of Done**:
    *   New `D27` and `E24`. `D3`, `D12`, `D20`, `D22`, `D24` and G2 agree with them, including the kernel size and end.
    *   `docs/05-bdos.md` has the geometry block, both value sets, how to build another geometry, and the statement that a mismatch is not detected.
    *   The boot section says what a load error does today: `err`, then the bcOS monitor.
    *   Roadmap row 3.1 shows #40 as done and #39 and #42 as open.
    *   After a clean rebuild, `python3 scripts/code_size.py --record` appended the changed rows, and `docs/specs/plans/40-Linear-Sector-Addressing-in-Bdio-and-Boot-Loader.sizes.md` compares kernel, `BDOS.SYS`, `format` and BLINK with master (D-7).
    *   The new CSV rows are only appended, none is typed by hand, and `python3 scripts/code_size.py --check` exits 0 afterwards. The `prg/bdos128` and `prg/format` rows equal the `BDOS.SYS` and `format.prg` sizes of the table. Many programs get a row with the same size and a new hash; that is expected.
*   **Tests expected**: none new. `python3 scripts/check_memory_map.py` passes after the rebuild.
*   **Tests to modify**: `None`

### T6 — Size tool measures the composed `BDOS.SYS`

*   **Goal**: `scripts/code_size.py` measures every image of the manifests again, so `--record` works.
*   **Amended in**: `A1` (new task)
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `scripts/code_size.py` (`measure_image`, module docstring), `src/bdos128.py` (reference: image composition and part names), `scripts/tests/test_code_size.py` (`LinkedImages`).
*   **Definition of Done**:
    *   The start address of `build/bdos128/bdos128.prg` comes from `bdosinst.map` in the same folder, after a check that the image begins with the bytes of `bdosinst.bin`. Size and hash cover the whole image, as in the existing `prg/bdos128` row.
    *   The script names this one composed image explicitly. Every other image without a map still fails with its name, and so does this one when the part's map or binary is missing or the bytes differ.
    *   Images with their own map are measured as before. The CSV format, the options and the exit codes do not change.
    *   The docstring says where the start address of the composed image comes from.
    *   `python3 scripts/code_size.py` reports the whole repo and exits 0 (about two minutes). This task does not write to `src/bc/code_size.csv`; T5 does.
    *   No file under `src/` changes.
*   **Tests expected** (unit), added to `scripts/tests/test_code_size.py`, on temporary files:
    *   the composed image gives the installer's start address, the full image length and the hash of the full image;
    *   it is refused when it does not begin with the installer's bytes;
    *   another image without a map is still a failure, and `--record` then writes nothing.
*   **Tests to modify**: `None`. The existing tests stay valid; `LinkedImages` always writes a map beside its images.

---

## 5. Verification

Never run the full suite.

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && ./makesrcdisc`, then `python3 scripts/check_memory_map.py`.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null`
*   **E2E**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`
*   **New modules, whole**: `test_e2e_linear_sectors` and `test_e2e_geometry` with `run_tests.py --group e2e --module NAME`.
*   **Impacted test scope** (run once, in `/grind2` Step 3b): the modules `e2e_areas.py modules --paths <task pointers>` selects. `src/bc64/bc64_io.py`, `src/ftool_mkdisc.py` and `src/tests/e2e_areas.py` select every e2e module, so use `--step-timeout 50` with `scripts/verify.sh`. `test_e2e_basm_lib_6` is slow but pinned to `bdioh.h`, so the quick tier runs it whole.

| Task | Own test modules |
| :--- | :--- |
| T1 | `bc64/tests/test_floppy_geometry`, `tests/test_ftool_geometry`, then `test_devices`, `test_bc64_cli`, `test_ftool*` |
| T2 | `tests/test_bdioh_geometry`, the three assembler modules it edits, `test_ftool_mkdisc_boot`, `test_disc_layout_reserved`, `test_e2e_boot_reads` |
| T3 | `test_e2e_linear_sectors`, `test_bdioh_geometry`, `test_bdioh_disc_full`, `test_e2e_bdos128`, `bc_tok_corpus_tests`, `scripts/tests/test_check_memory_map` |
| T4 | `test_e2e_geometry`, `test_module_uses_scan`, `test_areas` |
| T5 | — |
| T6 | `scripts/tests/test_code_size` |

*   **Observable behaviour**: the default session transcript and all goldens are unchanged. If a golden changes, treat it as a defect first.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from source | N/A | Internal story |
| Evidence sources reproducible | N/A | Internal story |
| Meaning evidenced separately from field shape | N/A | Internal story |
| Every `Assumption` is linked to an Open Question | N/A | Unattended run: D-2 is recorded as an assumption with its rationale and flagged as DV-3 |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks have a Definition of Done and test expectations | Yes | |
| Existing tests that must change are listed with a reason | Yes | Found by running the unit suites and the e2e quick tier on the prototype |
| Required infra reflected | N/A | No toggle, no bicep in this repo |

**Self-review note**: Byte counts, the 80 × 32 boot and the list of tests to modify come from a working prototype, not from estimates. Not covered by it:
*   the slow e2e modules outside the quick tier, except the pinned `test_e2e_basm_lib_6`;
*   the out-of-range rule of `bdio_iosec`: it was built and the normal sessions pass with it, but no bad sector number was sent. T3 tests it, because without the rule a bad number overwrites a valid sector;
*   a successful `rm` and `format -q` on 80 × 32;
*   the emulator and `ftool` options: the prototype changed constants instead (T1).

Plan review (claude): 1 accepted, 0 rejected.

In BLINK, the variable `pos` of the gap calculation is used again later in the same function, so it must stay.

Amendment A1: checked by running the tool's own functions on the working tree with the start address read from `bdosinst.map`; the CSV was not written. Every program was measured without a failure in 117 s. 21 programs differ from the log, among them `prg/bdos128` 14,631 → 13,641, `prg/format` 7,079 → 6,611 and `bcc64/blink` 17,872 → 17,812 bytes. The image begins with the 234 bytes of `bdosinst.bin`. No e2e module is selected by `scripts/code_size.py`.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | 2026-12-31 | T5 | `missing-task`: `code_size.py --record` cannot run on any tree, because the composed `bdos128.prg` has no map | Accepted. The kernel shrinks by 7.5 %, so the owner's rule asks for a record. The fix is small, touches the measuring script only, and changes no existing test. Dropping the item would leave the log wrong for the next story too | D-10, DV-8 and T6 added. T5: depends on T6, remaining work stated, size-log check made precise. T1 to T4 unchanged |
