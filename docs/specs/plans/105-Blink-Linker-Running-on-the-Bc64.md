# BLINK: Linker Running on the BC64 Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A3`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Programs are linked only on the host, by `src/blink.py` (#117, decision G17). It is the reference linker
    and the test oracle. Every disc program and `BDOS.SYS` is `bc --obj` + `blink.py` (#126, D15). The BC64 now has its
    own assembler, BASM/BASM2 (#119, C16, `src/bcc64/`). The compiler disc `bcc.bdd` (#129, D16) already holds `RUNTIME.O`,
    the 14 library objects and the library headers, but it has no linker. `docs/05-bdos.md` says "#105 … adds its
    program to `bcc.bddmanifest`".
*   **Goal**: `BLINK.PRG`, a bdos program written in B (`src/bcc64/`), built on the host and shipped on `bcc.bdd`.
    `blink [d:]name` links `NAME.O`, `RUNTIME.O` and every object reached through `NEED` records into `NAME.PRG`. The
    output is byte-identical to `blink.py`'s output for the same objects.
*   **In scope**: the program, its build and disc entry, every AC error with an e2e test, identity e2e tests (HELLO,
    a two-module program, one existing disc program), and a `BDOS.SYS`-sized link to measure memory. Also the docs
    (05 command, 06 design and sizes) and a design decision.
*   **Out of scope**: changes to `blink.py`'s algorithm, to BOF v1 (G15) or to bdio; overlays; a `--map` on the BC64;
    chaining (`bdio_chain`, phase 5); BCC (#106–#108); the roadmap status doc (the `/cleanup` skill updates it).

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/` (new `blink.b` + `blink.h`, possibly a hand-written hot-loop module
    `blinka.basm` under C14); `src/buildasm` (also builds BLINK); `src/bcc.bddmanifest` (new `BLINK.PRG` line);
    `src/tests/` (new e2e modules, `e2e_areas.py` entries); docs `05-bdos.md`, `06-bcc64.md`, `design-decisions.md`;
    `src/bc/code_size.csv` (append-only `bcc64/blink` row).
*   **New patterns**: a streaming BOF v1 *reader* in B. Only BOFW, the writer, exists today. Link tables live at fixed
    addresses (the C12 "caller provides memory" style of `basm2.h`). Every link error is detected before the output
    file is touched.
*   **Infrastructure changes**: `bcc.bdd` gains `BLINK.PRG`.
*   **End-state observable behaviour**: with A = `bcc.bdd` and B = a work disc holding `HELLO.O`, `B>blink hello` prints
    `blink: HELLO -> HELLO.PRG, <size> bytes, <k> sections kept, <d> dropped`, and `B>hello` runs. On any check failure
    it prints a `blink: error: …` line naming the symbol or module, and no `HELLO.PRG` is left. An existing
    `HELLO.PRG` is itself an error (`HELLO.PRG exists`): the user deletes it first (owner, A2), so an old program is
    never touched.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bcc64/blink.b` (new), `src/bcc64/blink.h` (new) | bc16 owner (bcichonski) |
| `src/blink.py` (oracle, read-only reference) | bc16 owner |
| bdos libraries (`std`, `stdio`, `strings`, `bdostls`, `bdosargs`, `bdosh`, `bdioh`) | bc16 owner |
| `src/buildasm`, `src/bcc.bddmanifest`, `src/makedisc` | bc16 owner |

#### C2 diagram

```mermaid
flowchart LR
  subgraph Host build
    B[blink.b + blink.h] -->|bc --obj| BO[blink.o]
    BO -->|blink.py via ./bcl in buildasm| BP[build/asm/blink.prg]
    BP -->|makedisc: bcc.bddmanifest| DISC[bcc.bdd: BLINK.PRG, RUNTIME.O, *.O, *.H]
  end
  subgraph BC64 session
    A[(drive A: bcc.bdd)] -->|BLINK.PRG, RUNTIME.O, lib .O| BL[BLINK on the BC64]
    W[(drive B: work disc NAME.O, own .O)] --> BL
    BL -->|NAME.PRG| W
  end
  ORA[blink.py on host] -. byte-identical oracle .- BL
```

#### Flow diagram (happy path)

```mermaid
sequenceDiagram
  participant U as User (B>)
  participant BL as BLINK
  participant D as bdio (read handle / write handle)
  U->>BL: blink hello
  BL->>D: pass 1: read RUNTIME.O, HELLO.O, then each NEED object (main drive, then A)
  BL->>BL: globals, ADDR, duplicates, mark, layout, size/heap/codelimit, relative-jump ranges, free-gap check
  BL->>D: delete old HELLO.PRG, create HELLO.PRG (one write handle)
  BL->>D: pass 2: re-read objects, stream kept sections in image order, apply fixes, write
  BL->>U: blink: HELLO -> HELLO.PRG, N bytes, k sections kept, d dropped
```

### 2.2 External Contracts & Evidence

N/A — Internal story. The contracts are in the repository. BOF v1 is G15 (`docs/specs/memory/design-decisions.md`).
The link algorithm is G17 and `src/blink.py`. The bdio file API is in `src/bdos/bdosh.h` and `src/bdos/bdioh.h`. The
disc allocation rule is #41/D12: the largest free gap of 12/0..63/15, ties going to the lowest start.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Layout order | doc 07 "What the linker does" step 5: "in list order, the runtime entry section first" | `blink.py` `_layout` (G17, #117 D10): entry, then `F_main`'s section, then the other kept sections in module/section order | Order differs | Follow `blink.py`, because AC-1/2 require byte identity with it (Decision 3) |
| Roots | Issue: "mark sections reachable from the runtime entry point and `F_main`" | `blink.py`: every SECTABS + entry + `F_main`'s section | Same in effect | Same roots as `blink.py` |
| Rel-jump range errors | `blink.py` finds them in pass 2, in memory | BLINK cannot hold the image in memory; doc 07 says "all errors are found in steps 1–6" | When the check runs | BLINK checks every relative fix after layout and before writing (Decision 4) |
| "Leaves too little room for the stacks" (doc 07 step 6) | doc 07 | `blink.py` checks only `end >= #heap` / `end >= #codelimit` | Extra check | Same checks as `blink.py`, nothing more (identity of accepted inputs) |
| "Disc full" | Issue (2026-11-19 change): compare with the **largest free gap** | — | — | The gap `bdio_fcreate` chose for the new `NAME.PRG` (the largest free gap, #41), checked right after creating it (Decision 5, A2) |
| "An existing `.PRG` is kept" | Issue AC-4 | Owner, mid-run (A2): "we can error where there is old .PRG with the same name, we expect it to be removed first" | Relaxes how the old file is protected | An existing `NAME.PRG` is a pre-write error; the old file is never touched (Decision 5) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/blink.py` | Reference algorithm: module list/NEED closure, pass 1 records, `_collect_addrs`, `_define` (incl. `__end`/`__heap` linker symbols), `_mark`, `_layout`, `_check`, `_patch` (fix encodings, `rel7_distance`/`rel15_distance`, G5 sign-magnitude), SECTABS-with-bytes error, `report()` | Reference only |
| `src/bof.py` | Tag values, `FIX_OFFSET_ONLY` (f1/f2 read target from placeholder), `LOCAL_LABEL_FLAG`, version check, reader stops at `END` | Reference only |
| `src/bcc64/basm2.b`, `basm2.h` | Model of a bcc64 tool: `main` parses `[d:]name` with `argfile`, usage via `printusage`, fixed-address data in the `.h`, `#code 0x6000`/`#heap` | Pattern |
| `src/bcc64/bofw.b` / `rdr.b` | Drive handling (select the drive silently around each bdio call, restore it after), buffered handles, `NAME.EXT:0: error:` diagnostics | Pattern |
| `src/bcc64/blink.b`, `blink.h` | The linker | New |
| `src/bcc64/blinka.basm` | Only if a hot loop (byte copy / record skip) is too slow in B. C14 pattern like `basma.basm`, needs a `!` exception in `.gitignore` | New (optional) |
| `src/bdos/bdio.b` (`bdio_fcreate` gap choice, used map at 0x5f00) | Rule BLINK's free-gap check must reproduce | Reference only |
| `src/buildasm` | Stages bdos + bcc64 sources in `build/asm/` and links with `./bcl`; add `blink` | Change |
| `src/bcc.bddmanifest` | Add `BLINK.PRG build/asm/blink.prg RX` after `TEXTED.PRG` | Change |
| `src/tests/e2e_harness.py` | `run_session`, `read_file`, `disc_put`/`read_catalog`, `UTILS_DISK`, `OS_DISK` | Use |
| `src/tests/test_e2e_bcc_work.py`, `test_e2e_basm_workflow.py` | Models of A=`bcc.bdd`/B=work sessions and host-oracle comparison | Pattern |
| `src/tests/e2e_areas.py` | New e2e modules must be mapped (`bcc64`), happy ids and SLOW listed | Change (test file: listed in Tests to modify) |
| `src/tests/test_e2e_bcc_disc.py` | Pins the exact `bcc.bdd` catalog list | Change (one test, by design) |
| `scripts/code_size.py`, `src/bc/code_size.csv` | Auto-discovers `src/bcc64` programs with `main` → row `bcc64/blink`; csv is append-only | Use / append |
| `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/specs/memory/design-decisions.md` | Command docs, BLINK section with size/memory, new decision | Change |

### 2.4 Key Algorithms & Behaviour

**Command.** `blink [d:]name`. No argument prints the usage lines (`printusage`, as basm2 does) and exits. The name is
converted to an 8-character catalog stem with `argfile`. The drive is the main object's drive (the `d:` given, or the
active drive). The output is `NAME.PRG` on that drive.

**Module list and lookup (pass 1).** The list starts `RUNTIME`, `NAME`. Each object is read once, in list order. Each
`de` name not yet listed (compared case-insensitively) is appended. A module `X` is the file `X.O` (upper case, stem at
most 8 characters), searched on the main drive, then on A (only once if the main drive is A). If it is missing, the error
is `module X not found (X.O, needed by <the command line | module Y>)`, as in `blink.py`. A bad header or version also
stops the link with an error naming the module. As in `blink.py`, mark/layout/size checks are skipped once a module is
missing (they would only be noise).

**Pass 1 records** (G15). The pass reads the header (version 01). It reads `ee` (module symbol k → the name's id in one
global name table), `de`, `ad`, `55`/`5a` (a new section: module, index, absolute address if `5a`), `91` (global →
section, offset), `1a` (local label n → section, offset), `ab` (absolute global), `c0` (adds to the section size; the
bytes are skipped without per-byte work) and the fix records. Each fix adds its target to the section's reference set.
Each **relative** fix (`f2`, `fa`) is also stored with its placeholder position (section, offset in the section),
for the pre-write range check. The pass stops at `ed`, and bytes after `END` are ignored (G15 reader rule).

**Checks, in `blink.py`'s order and with its messages** (`blink: error: ` prefix, D8 of #117). The AC requires each to
name the symbol or module:
1. conflicting `#code`/`#heap`/`#codelimit` (`ad` kinds) between modules;
2. duplicate global, naming both modules (or "defined twice in module X"); `__end` and `__heap` are linker-defined;
3. mark from the roots: every SECTABS section, the entry (first section of `RUNTIME`) and the section that defines `F_main`.
   `F_main` missing is `undefined symbol F_main`. Each undefined symbol used by a kept section is reported once per
   (symbol, using module). `__heap` without any `#heap` is undefined (G17/D12);
4. layout from `#code` (default `0x6000`): the entry, then `F_main`'s section, then the other kept SECTSTAT sections in
   module-list order, then section order. `__end` is the address after the image, and `__heap` is the `#heap` value;
5. `program too big: <size> bytes, at most 32640`; image end beyond the address space; image end reaching `#heap` or
   `#codelimit`; overlap of the image with a kept SECTABS section that has bytes, or of two such sections; a kept SECTABS
   section with bytes (a `.prg` holds only the image);
6. every stored relative fix resolved against the layout: out of range is
   `relative jump to <name> out of range: …` (same distance formulas and limits as `blink.py`);
7. **existing output** (A2, owner): `NAME.PRG` already on the output drive is the error `NAME.PRG exists` (wording:
   the implementer's, naming the file, e.g. `NAME.PRG exists, delete it first`). Nothing is created or deleted;
8. **disc full** (A2): the image needs `ceil(size / 128)` sectors. After `bdio_fcreate` has created the empty
   `NAME.PRG`, the gap it chose (`BDIO_VAR_FCAT_FREETRACK`/`FREESECT` up to `BDIO_VAR_FCAT_GAPEND`, the largest free gap
   by #41) is compared with that. If the gap is smaller, BLINK deletes the new empty file and the error is
   `disc full: NAME.PRG needs N sectors, the largest free gap is M`. No sector of the image has been written, and BLINK
   carries no copy of bdio's free-space rule.

Numbers: sizes, counts and sectors are printed in decimal (`putdecw`), addresses as 4 hex digits. The wording follows
`blink.py`'s messages. The e2e tests check the key phrase plus the named symbol or module, never a byte-exact copy of
`blink.py`'s text.

**Writing (only after checks 1–7 pass).** Create `NAME.PRG` (attributes R W X), run check 8, open the one write
handle (buffered) and run pass 2. BLINK never deletes a file it did not create (A2). **Pass 2** streams the image in layout order. It re-reads `RUNTIME.O` for the
entry section, then the module that defines `F_main` for its section, then each module in list order for its remaining
kept SECTSTAT sections. It reads each `CODE` record into a ≤255-byte buffer and applies the fix records that follow it
(`_patch` semantics: ABS16, HI8, LO8, HILO, REL7, REL15; f1/f2 targets come from the placeholder bytes; local label →
section address + offset; symbol k → the global's address). Then it writes the bytes. Dropped sections are skipped.
SECTABS sections are not written; they are empty by check 5. Close, then print
`blink: NAME -> NAME.PRG, <size> bytes, <kept> sections kept, <dropped> dropped`. bdio itself prints a `.` for every
8 sectors a handle reads or writes (`bdio_fbin_internal`, buffered handles too; bdio is out of scope), so BLINK's console
output carries progress dots before the report line (A1). The e2e tests find the report and error lines by pattern and
never compare the whole session output. Kept counts SECTABS too, as in
`blink.py`'s `report()`. If a write fails (I/O error or the bdio `0xf3` disc full) despite the checks, BLINK closes and
deletes the partial file and reports the error.

**Memory.** Code at `#code 0x6000`. The tables sit at fixed addresses defined in `blink.h`, above the code and below the
CPU stack. They are the name pool, the globals, the per-module data (name, drive found, symbol-id array, local-label
array), the sections (module, size, address, kept flag), the reference sets and the relative-fix list. A full table is the
error `too many <what>` and nothing is written. The sizes must hold a `BDOS.SYS`-sized link with headroom. Measured with
`blink.py` on this tree for `bdos/bdos`: 12 modules, 32,710 B of objects, 121 sections (92 kept), 165 `ee` names
(1,903 chars), 123 globals (1,457 chars), 276 local labels, 817 references, 2,903 fixes, 276 relative fixes, image
19,009 B. For `build/asm/basm2`: 16 modules, 160 sections, 234 `ee`, 396 labels, 1,302 references, 355 relative fixes.

**Speed.** On the emulator, bdio file I/O dominates (BASM2: about 70%). BLINK reads every object twice. Pass 1 skips
`CODE` bytes with block reads, not per-byte B loops. The HELLO link e2e test must stay in the tens of seconds (the owner
prefers light e2e tests, #41). A link that takes minutes (`BDOS.SYS`, "too big") goes in `SLOW`.

---

## 3. Key Decisions & Assumptions

1.  **Decision — one program, `src/bcc64/blink.b` + `blink.h`, built by `src/buildasm`.** BLINK is a bcc64 tool (#118
    owner rule: BC64 toolchain B code lives in `src/bcc64/`). `buildasm` already stages the bdos and bcc64 sources and
    links with `./bcl`. Its comment changes from "assembler programs" to "BC64 toolchain programs". It is one program,
    not two passes: the design estimate is 8–11 KB of code plus about 3 KB of tables. If the measured code passes about
    24 KB (so the tables no longer fit), move hot or large routines to `blinka.basm` (C14) before considering a split.
    `BLINK.PRG` must stay ≤ 32,640 B.
2.  **Decision — the includes are the bdos libraries only** (`std`, `bdosh`, `strings`, `stdio`, `bdostls`, `bdosargs`;
    `bdioh.h`/`stdio.h` as needed). There is no RDR, PRE or BOFW: objects are binary records, not text, and BOFW writes
    objects, not images. The BOF reader is private to `blink.b`. The issue says "can reuse the reader parts" of #118 —
    RDR reads text lines, so nothing in it fits a binary record stream. Only the drive-switching and diagnostic patterns
    are reused.
3.  **Decision — `blink.py` is the specification.** It sets the roots, the layout order (entry, `F_main`'s section, then
    module/section order), the linker symbols, the fix encodings, the size/heap/codelimit/SECTABS checks and the
    report numbers. Where doc 07 differs, `blink.py` wins (Source Conflict Log). AC-1/2 require byte identity with it.
4.  **Decision — every check runs before the output is touched, including relative-jump ranges.** Pass 1 stores each
    relative fix (276 for `BDOS.SYS`, about 5 bytes each). After layout they are checked. So "no partial `.PRG`, old
    `.PRG` kept" holds for every link error, not only for the AC list. This follows doc 07's rule that "all errors are
    found in steps 1–6".
5.  **Decision (A2, owner) — an existing `NAME.PRG` is an error, and disc full is read from bdio's own gap choice.**
    The owner relaxed the "old `.PRG` kept" mechanism: "we can error where there is old .PRG with the same name, we
    expect it to be removed first". So BLINK refuses to link when `NAME.PRG` exists on the output drive (the user runs
    `rm` first). It creates `NAME.PRG` and compares the image's sectors with the gap `bdio_fcreate` chose (the largest free
    gap, #41). If the gap is too small, it deletes the new empty file. This replaces A0's private copy of the #41
    free-gap rule, which would have duplicated bdio's placement rule and could drift from it. AC-4's "an existing
    `.PRG` is kept" still holds: BLINK never touches an existing `.PRG`. The PR flags this as an owner decision.
6.  **Decision — output attributes R W X**, so the program runs from the work disc (`B>hello`) and a re-link can
    replace it.
7.  **Decision — e2e oracle**: objects are built on the host (`bc --obj`, `bc81asmc --obj`) and linked by `blink.py`.
    The BC64's `.PRG` is read back from the disc image and compared byte for byte, with the size from the catalog (a disc
    file is whole sectors, so compare the first `len(oracle)` bytes and check the sector count). Library objects come from
    `bcc.bdd` on A. A test's own objects go on the B work disc (a copy of `work.bdd`, or of `utils.bdd` when a session
    needs it).
8.  **Decision — test programs**: (a) HELLO: a small `hello.b` (module name ≤ 8 characters; `helloworld` is 10, so it is
    not usable as an 8.3 object name) using stdio, compiled with `bc --obj`. (b) Two modules: `main` + `util` (with a
    `util.h` holding `#link util`). (c) An existing disc program. The implementer picks the one with the shortest BC64
    link among `cha`/`cp`/`ls`/`rm` (about 15 KB of objects each), using its `.o` from the build and the library objects
    on A. Its oracle is the built `src/bdos/<name>.prg`. (d) `BDOS.SYS`: `bdos.o` + `bdio.o`, `bdioa.o`, `bdosa.o` (not on
    `bcc.bdd`) on B, compared with `src/bdos/bdos.prg`. This test is in `SLOW` and also gives the memory figures for the
    AC.
9.  **Decision — module names longer than 8 characters** can't be catalog names. They are reported as
    `module X not found`; no truncation. This is documented as a limitation in 06.
10. **Decision — the new design decision is `C19`** (C18 is the latest on `origin/master`; bcc64 tools use the C series:
    C12, C16). Re-check the last id right before the PR, since parallel stories collide on ids.
11. **Assumption (low stakes, no OQ)**: the bcc.bdd free space (392 sectors) holds `BLINK.PRG` (≤ 255 sectors). If it
    does not, `ftool mkdisc` fails the build loudly. That would be an implementation finding, not a silent change.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Max image | 32,640 bytes (`program too big: N bytes, at most 32640`) | AC-5, FS limit, = `blink.py` `MAX_IMAGE_SIZE` | `blink.h` |
| Default `#code` | `0x6000` | `blink.py` `DEFAULT_CODE` | `blink.h` |
| Error prefix | `blink: error: ` | `blink.py` `ERROR_PREFIX` | `blink.b` |
| Report line | `blink: NAME -> NAME.PRG, <size> bytes, <k> sections kept, <d> dropped` (decimal) | AC-3, mirrors `blink.py` `report()` | `blink.b` |
| Object search | main object's drive, then A | issue "Input" | `blink.b` |
| Output | `NAME.PRG` on the main object's drive, attributes R W X | issue "Output", Decision 6 | `blink.b` |
| Existing output | `NAME.PRG` on the output drive → pre-write error naming it; user deletes it first | owner A2, Decision 5 | `blink.b` |
| Disc-full rule | gap chosen by `bdio_fcreate` (FREETRACK/FREESECT..GAPEND) vs `ceil(size/128)`; new empty file deleted on failure | issue 2026-11-19 change, owner A2, Decision 5 | `blink.b` |
| Disc entry | `BLINK.PRG build/asm/blink.prg RX`, after `TEXTED.PRG` in `bcc.bddmanifest` | D16 ("#105 adds its line"), programs grouped | `src/bcc.bddmanifest` |
| e2e area | `bcc64` | src/bcc64 tool | `src/tests/e2e_areas.py` |
| Test silence | passing tests print nothing (G11) | owner rule | tests |
| Decision id | `C19` | next free C id | `design-decisions.md` |

### 3.2 Open Questions

No open questions. Possible doubts were closed as follows:

*   "Reuse the reader parts" of #118: the code shows RDR is text-only (Decision 2).
*   Doc 07 vs `blink.py` on layout: the AC requires identity with `blink.py` (Decision 3).
*   Where the disc-full check happens and how an old `.PRG` is protected: owner decision A2 (Decision 5).

---

## 4. Task Breakdown

Builds share `os.bdd`/`bcc.bdd` and the intermediates in one worktree: tasks that build must not run at the same time.
Dev loop per task: `python3 run_tests.py --group unit` and
`python3 run_tests.py --group e2e --changed origin/master --tier quick`. The full suite runs once, before the PR.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | BLINK program: pass 1, mark, layout, pass 2, report; build + disc entry; HELLO identity e2e | — | `High` |
| `T2` | BLINK checks before writing: every AC error, rel-range pre-check, disc-full gap; error e2e tests | `T1` | `High` |
| `T3` | Identity e2e: two-module program, an existing disc program, `BDOS.SYS`-sized link + measurements | `T2` | `Medium` |
| `T4` | Docs: `05-bdos.md` command, `06-bcc64.md` BLINK section with size/memory, decision C19, code_size row | `T3` | `Medium` |

### T1 — BLINK program: pass 1, mark, layout, pass 2, report

*   **Goal**: `blink [d:]name` on the BC64 links a valid program byte-identically to `blink.py` and prints the report line.
    `BLINK.PRG` is built by `./buildasm` and is on `bcc.bdd`.
*   **Depends on**: —
*   **Complexity**: `High`
*   **Pointers**: §2.4 (module list, pass 1, mark, layout, pass 2, memory); `src/blink.py` (the spec);
    `src/bof.py`; G15/G17; `src/bcc64/basm2.b`/`basm2.h` (tool skeleton, fixed data addresses, `argfile`,
    `printusage`); `src/bcc64/bofw.b` (drive switching, buffered write handle); `src/buildasm`;
    `src/bcc.bddmanifest`; `src/tests/test_e2e_bcc_work.py` (A=`bcc.bdd` session model);
    `src/tests/test_e2e_basm_workflow.py` (host oracle model); `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   `src/bcc64/blink.b` + `blink.h` exist. `./buildasm` builds `build/asm/blink.prg`; `./makedisc` puts
        `BLINK.PRG` (RX) on `bcc.bdd` after `TEXTED.PRG`; the full build passes; `BLINK.PRG` ≤ 32,640 B.
    *   No argument → usage. Missing main object → `module NAME not found (…)`, nothing written.
    *   The roots, layout, linker symbols (`__end`, `__heap`), fix encodings and report numbers equal `blink.py`'s.
        Objects are searched on the main drive, then A. The output is on the main drive.
    *   The tables are sized for a `BDOS.SYS` link (§2.4 counts) with headroom. Overflow is a `too many …` error before
        writing.
    *   Errors found in pass 1/mark/layout already stop before any file is created. T2 completes the full set and the
        tests.
    *   Tests silent (G11); unit + quick e2e green.
*   **Tests expected**: a new e2e module in area `bcc64` (e.g. `src/tests/test_e2e_bcc64_blink.py`): A = `bcc.bdd`,
    B = work disc with a host-built `HELLO.O` from a small `hello.b`, `b:` then `blink hello`. Check that `HELLO.PRG`
    equals `blink.py`'s output, and that the report line's size/kept/dropped equal the oracle's `Link`. The usage line
    with no argument. Missing main object → error, no `.PRG`. Optionally run `hello` and see its output. Add the module
    to `MODULE_AREA` and the HELLO test to `HAPPY`. Keep the module in the tens of seconds.
*   **Amended in**: `A1`
*   **Tests to modify**:
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_modules_exist` — add `blink` to the expected header
        list: Decision 1 / §2.4 require the new `src/bcc64/blink.h`, and the C12 header rule
        (`test_defines_live_only_in_headers`) forbids putting the defines in `blink.b` (A1).
    *   `src/tests/test_bcc64_modules.py :: MODULES` — only if a `blinka.basm` module is created (Decision 1 fallback):
        add its entry (`"blinka": ("blink", (…routines…))`) so the module rules cover it (A1).
    *   `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests.test_catalog_is_exactly_the_planned_list` — `bcc.bdd`
        gains `BLINK.PRG` after `TEXTED.PRG` by design (AC: BLINK on the development disc; D16 "#105 adds its line";
        Decision lock "Disc entry").
    *   `src/tests/e2e_areas.py :: MODULE_AREA, HAPPY` — register the new e2e module and its happy test (required for
        any new e2e module).

### T2 — BLINK checks before writing, and the error e2e tests

*   **Goal**: every AC error is detected before the output is written. The message names the symbol/module and no
    partial `.PRG` is left. An existing `NAME.PRG` is refused before anything happens (A2). Relative-jump ranges are
    checked pre-write, and disc space right after the empty file is created.
*   **Depends on**: `T1`
*   **Complexity**: `High`
*   **Amended in**: `A2`
*   **Pointers**: §2.4 "Checks" 1–8 and "Writing"; Decisions 4, 5; `src/blink.py` `_collect_addrs`, `_define`, `_mark`,
    `_check`, `_patch`, `resolve`; `src/bdos/bdio.b` (`bdio_fcreate` sets `BDIO_VAR_FCAT_FREETRACK`/`FREESECT` and
    `BDIO_VAR_FCAT_GAPEND`; check that a later `bdio_fbinopenw` does not reset them before they are read);
    `src/ftool_text.py`/`ftool_mkdisc.py` (the same gap rule on the host, for building test discs);
    `src/tests/e2e_harness.py` (`disc_put`, `read_catalog`, `read_file`).
*   **Definition of Done**:
    *   All eight checks of §2.4 are implemented, with `blink.py`'s conditions for 1–6. Each prints a `blink: error: …`
        line naming the symbol, module or file (and for "too big", the size). Checks 1–7 create or delete nothing.
    *   An existing `NAME.PRG` on the output drive is refused, and its bytes are unchanged (A2).
    *   Disc full compares `ceil(size/128)` with the gap `bdio_fcreate` chose. On failure the new empty `NAME.PRG` is
        deleted, so the catalog equals the one before the run (A2).
    *   A write failure in pass 2 closes and deletes the partial file and reports it.
    *   Tests silent (G11); unit + quick e2e green.
*   **Tests expected**: e2e module(s) in area `bcc64`, e.g. `test_e2e_bcc64_blink_errors.py`. Small objects are built on
    the host (`bc81asmc --obj` from tiny `.basm` sources is cheapest). Each error is one e2e case and asserts: the
    message names the symbol/module (matched by pattern), and the catalog after the run has no `NAME.PRG`, i.e. it equals
    the catalog before:
    *   duplicate symbol (names both modules);
    *   undefined symbol (names the symbol and the using module);
    *   conflicting `#code`, `#heap` or `#codelimit`;
    *   `program too big` with its size (a > 32,640-byte image);
    *   image reaching `#heap` and reaching `#codelimit`;
    *   existing `NAME.PRG`: refused, and its bytes are unchanged (A2);
    *   disc full: the largest gap is too small even though the total free sectors would suffice, proving the gap rule
        (bdio's), and the new empty file is gone;
    *   a relative jump out of range across sections (pre-write rule).

    Group several error cases into one BC64 session where the harness allows, to keep time down. Put a case that needs
    minutes (e.g. too big) in `SLOW`, with a `HAPPY` id for a quick case.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: MODULE_AREA, HAPPY, SLOW` — register the new error module(s) (required for any new
        e2e module).

### T3 — Identity e2e: two-module program, existing disc program, `BDOS.SYS`-sized link

*   **Goal**: AC-2 is proven, and the AC-6 numbers are measured: BLINK's code size and its table use for a
    `BDOS.SYS`-sized link.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: Decision 7, 8; §2.4 Memory; T1's e2e module as the model; `src/bdos/*.o`, `src/bdos/*.prg` from the
    build; `scripts/code_size.py`.
*   **Definition of Done**:
    *   e2e: two modules joined by `#link` (`main` + `util`, objects on B), linked on the BC64 byte-identical to
        `blink.py`. Unused sections are dropped (the report's dropped count > 0 and equal to the oracle's).
    *   e2e: one existing disc program (the fastest of `cha`/`cp`/`ls`/`rm`; only its main `.o` on B) is byte-identical
        to the built `src/bdos/<name>.prg`.
    *   e2e (in `SLOW`): `BDOS.SYS` from `bdos.o` + `bdio.o`/`bdioa.o`/`bdosa.o` on B is byte-identical to
        `src/bdos/bdos.prg`.
    *   The measured numbers are written down in the T3 task notes for T4: `BLINK.PRG` size, the table bytes used by the
        `BDOS.SYS` link per table and in total, and the emulator time of each link. The measuring method is the
        implementer's choice (e.g. table fill levels computed from `blink.py`'s counts with BLINK's entry sizes, or a
        memory probe), and the notes say which.
    *   If a link exposes a BLINK defect, it is fixed in `blink.b`.
    *   Tests silent (G11); unit + quick e2e green.
*   **Tests expected**: the three identity cases above, in area `bcc64`; the `BDOS.SYS` one in `SLOW`.
*   **Amended in**: `A3`
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: MODULE_AREA, HAPPY, SLOW` — register the new module(s) (required for any new e2e
        module).
    *   `src/tests/test_areas.py :: SlowTests.test_slow_holds_the_eight_retimed_modules` — the expected `SLOW` count
        becomes 9: the `BDOS.SYS` link module (~133 s alone, above the ≥ 120 s SLOW rule) joins `SLOW` by Decision 8d (A3).
        Only the count changes; the rest of the test stays.

### T4 — Docs, decision C19, code-size row

*   **Goal**: users and maintainers find the command, its errors, the design and the measured size/memory.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/05-bdos.md` (command reference; the `bcc.bdd` disc listing; the sentence saying "#105 … adds
    its line"; the BASM command docs as the model); `docs/06-bcc64.md` (add a "The linker: BLINK" section like the
    BASM one: command, algorithm differences from `blink.py` (none in output; pre-write checks; disc-full rule; module
    names ≤ 8), sizes vs the 8–11 KB + 3 KB estimate, memory map, emulator times, tests);
    `docs/specs/memory/design-decisions.md` (C19, next to C16); `src/bc/code_size.csv` via
    `python3 scripts/code_size.py --record` (append only this build's rows).
*   **Definition of Done**:
    *   05 documents `blink [d:]name` (input/output/search order, report line, each error, the old `.PRG` kept) and lists
        `BLINK.PRG` on `bcc.bdd` (and that an existing `NAME.PRG` must be deleted first, A2).
    *   06 has the BLINK section with T3's numbers: `BLINK.PRG` size against the 8–11 KB estimate, table bytes for the
        `BDOS.SYS` link against about 3 KB, and the method used.
    *   C19 is recorded: purpose, rationale, usage (the rules of §2.4 and Decisions 3–5), trade-offs.
    *   The `bcc64/blink` code_size row is appended.
    *   No test parses docs.
*   **Tests expected**: none new (docs + metrics). Unit + quick e2e stay green.
*   **Tests to modify**: None

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (buildapps runs buildasm). No errors;
    `BLINK.PRG` on `bcc.bdd`.
*   **Unit**: `python3 run_tests.py --group unit`, all green.
*   **Full suite (once, before the PR)**: `python3 run_tests.py < /dev/null`, all green. List any expected failures with
    their issues; they are not "green".
*   **Observable**: the e2e tests show `B>blink hello` with A = `bcc.bdd` writing a `HELLO.PRG` byte-identical to
    `blink.py`'s, and the same for the two-module program, an existing disc program and `BDOS.SYS`. Each AC error prints
    its named message and leaves the catalog and an old `.PRG` unchanged.
*   **Size**: `python3 scripts/code_size.py`: the `bcc64/blink` row is ≤ 32,640 B.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story; contracts are G15/G17/`blink.py`/`bdioh.h`, read in this repo |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | Only Assumption 11 (disc space), low stakes, fails loudly in the build |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | Sequential by necessity (one source file, shared build outputs) |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: The risks are code size and emulator time. B costs about 27–30 B per line, so 700 lines of B plus
the libraries could reach 20+ KB; Decision 1 gives the fallback (`blinka.basm`). Reading about 30 KB of objects twice
could take minutes, so pass 1 must skip `CODE` bytes with block reads. The table counts in §2.4 were measured with
`blink.py` on this tree (2026-12-02) and are the sizing basis. The implementer must take care that pass 2's image order
(entry, `F_main` section, then the rest) and the `f1`/`f2` placeholder targets match `blink.py` exactly. The
pre-write relative-fix check and the free-gap computation are additions beyond `blink.py`, required by the AC's "an
existing `.PRG` is kept".

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A3 | test-conflict (T3): `test_areas.py::test_slow_holds_the_eight_retimed_modules` pins `len(SLOW) == 8`; the BDOS.SYS link module joins SLOW | Accepted — Decision 8d deliberately puts the ~133 s module in SLOW (the SLOW rule in `e2e_areas.py` is ≥ 120 s); running it whole in the quick tier would slow the owner's dev loop (#200). No AC weakened | T3 amended: Tests to modify adds that test (count 8 → 9 only) |
| A2 | contradiction (owner, mid-run): "we can error where there is old .PRG with the same name, we expect it to be removed first" | Accepted — owner decision. It replaces A0 Decision 5's private copy of bdio's #41 free-gap rule (a duplicated rule that could drift); AC-4's "an existing `.PRG` is kept" still holds (it is never touched); "no partial `.PRG`" holds (the empty file is deleted on disc full); the disc-full AC still uses the largest free gap (bdio's choice) | §1.1, Source Conflict Log, §2.4 checks 7–8 and Writing, Decision 5, §3.1 rows, §3.2 note; T2 amended (goal, DoD, tests: existing-PRG case, disc-full case); T4 docs note |
| A1 | test-conflict (T1): `test_bcc64_headers.py::test_modules_exist` pins the bcc64 header list; `blink.h` is required | Accepted — verified: the test asserts exactly `basm, basm2, basmi, bofw, pre, rdr`; Decision 1 requires `blink.h`, and `test_defines_live_only_in_headers` (C12) forbids defines in `.b`. By design, no AC weakened | T1 amended: Tests to modify adds `test_modules_exist` (add `blink`) and, only if `blinka.basm` is created, `test_bcc64_modules.py :: MODULES` (same reason, Decision 1 fallback) |
| A1 | wrong-fact: bdio prints `.` every 8 sectors read/written, so BLINK output has dots before the report | Accepted — verified in `src/bdos/bdio.b` `bdio_fbin_internal` (`(currSeq & 0x07) = 0x07` → `puts(".")`) | §2.4 "Writing": dots documented; e2e tests match report/error lines by pattern |
