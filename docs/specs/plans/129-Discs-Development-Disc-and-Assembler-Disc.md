# Discs: Development Disc and Assembler Disc Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A3`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `./makedisc` builds three discs today: `os.bdd` (system utilities), `utils.bdd` (apps) and `asm.bdd`
    (#119: boot, `BDOS.SYS`, `BASM.PRG`, `BASM2.PRG`). Since #126 every library is a `.h` + `.o` pair, but no disc carries
    them, so nothing on the BC64 can build a program from them. Issue #129 (roadmap step 47, phase 3,
    `docs/analysis/08-self-hosted-roadmap.md`; design `docs/analysis/07-self-hosted-compiler.md` "Which disc holds what")
    asks for ready-made discs.
*   **Goal**: `./makedisc` also builds a bootable **development disc** (`dev.bdd`: boot, `BDOS.SYS`, `LS`, `CP`, `RM`,
    `TEXTED`, `RUNTIME.O`, the library `.O` and `.H` files), the **assembler disc** gains the library `.H` files, and an
    **empty work disc** (`work.bdd`) is built for drive B. The free sectors of each are recorded; an e2e test shows a tool
    on A working on files on B; the README / release notes describe the discs.
*   **In scope**: the manifests, `ftool mkdisc` support for text files and a free-sector report, the `bdostools` → `bdostls`
    rename (owner decision, see §3), the e2e tests, docs.
*   **Out of scope**: `BLINK.PRG` (#105, roadmap step 48, after this one) and `BCC`–`BCC3` (#106–#108) — they don't exist
    yet; each of those stories adds its program to `dev.bddmanifest`. (A2: the new discs ARE added to the Release zip,
    see Decision 6 and T6.)

### 1.1 Technical Summary

*   **Touched areas**: `src/*.bddmanifest`, `src/makedisc`, `src/ftool_mkdisc.py` (+ `ftool_text.py` encoder reuse),
    `src/bdos/bdostools.*` → `bdostls.*` and every includer, `src/buildos`, `run_tests.py` built outputs,
    `src/tests/e2e_areas.py`, new e2e/unit tests, docs.
*   **New pattern**: a manifest line can carry `kind=text`: mkdisc encodes the host text file as a TextEd file (D6
    format, the same encoder as `ftool importtext`) instead of copying raw bytes.
*   **Infrastructure changes**: none (build outputs `dev.bdd`, `work.bdd` are ignored by the existing `*.bdd` rule).
*   **End-state behaviour**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` writes `os.bdd`,
    `utils.bdd`, `asm.bdd`, `dev.bdd`, `work.bdd` and prints each disc's free sectors; booting `dev.bdd` in A with
    `work.bdd` in B, `texted`/`cp`/`ls`/`rm` from A work on files on B, and BASM on `asm.bdd` reads a library header from A.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

Single repo `bcichonski/bc16`, owner bcichonski.

```mermaid
flowchart LR
  buildos --> objs[bdos/*.o, bc/runtime.o]
  buildtools --> prgs[bdos/ls,cp,rm.prg]
  buildapps --> texted[bdos/texted.prg] & basm[build/asm/basm*.prg]
  hdrs[bdos/*.h] -->|kind=text| mkdisc
  objs & prgs & texted --> devm[dev.bddmanifest] --> mkdisc
  basm & hdrs --> asmm[asm.bddmanifest] --> mkdisc
  mkdisc --> dev[dev.bdd] & asm[asm.bdd]
  workm[work.bddmanifest] --> mkdisc --> work[work.bdd]
```

```mermaid
sequenceDiagram
  participant U as user (A=dev.bdd, B=work.bdd)
  participant S as bdos shell
  U->>S: b:
  U->>S: texted   (found on A, D14 search path)
  S-->>U: file saved on B
  U->>S: cp / ls / rm on B files (programs from A)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

**Source Conflict Log**

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| BLINK on the dev disc | Issue proposal lists `BLINK` | Roadmap 08: BLINK is step 48 (#105), after #129 (47) | BLINK.PRG doesn't exist yet | Dev disc ships without it; #105 adds the line (Assumption A1) |
| `bdostools` library | Issue: "the library `.O` and `.H` files" | Disc names are 1–8 + 0–3 chars (`ftool_mkdisc._NAME_RE`) | `BDOSTOOLS.O/.H` can't exist on a disc | Owner (2026-12-02, mid-run): rename the library to `bdostls` (Decision 2) |
| Header format on disc | RDR reads plain or TextEd (`docs/06-bcc64.md` "File kind") | Owner (2026-12-02, mid-run, "URGENT"): all text files as TextEd, no plain text on disc | — | Every text file on a disc is TextEd (Decision 3) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdostools.b`, `bdostools.h` | library with `bdio_fnormalize` | Rename to `bdostls.b`/`.h` (`git mv`) |
| `src/bdos/{bdosargs,ls,cp,rm,cat,cha,format,texted}.b`, `src/bcc64/basm.b`, `basm2.b` | `#include bdostools.*` / `#link bdostools` | Change to `bdostls` |
| `src/buildos` | builds `bdostools.o` | Build `bdostls.o` |
| `src/ftool_mkdisc.py` | manifest parser / planner / image writer | New option `kind=text`; free-sector report |
| `src/ftool_text.py` | `encode_text` (TextEd encoder, D6/D10); imports `ftool_mkdisc` | Reuse the encoder without an import cycle |
| `src/ftool.py` | `mkdisc` command | Print the free-sector summary |
| `src/disc.bddmanifest` | documents manifest columns/options | Document `kind=text` |
| `src/asm.bddmanifest` | assembler disc | Add the 9 library `.H` files (`kind=text`) |
| `src/dev.bddmanifest` | development disc | New |
| `src/makedisc` | builds the discs | Build `dev.bdd`, `work.bdd` |
| `run_tests.py` `BUILT_OUTPUTS` | e2e build check | Add `dev.bdd`, `asm.bdd`, `work.bdd` |
| `src/tests/e2e_areas.py` | areas, `_SHARED_BDOS_LIBS`, `MODULE_AREA`, `HAPPY`, trigger `RULES` | rename entry, new modules, `src/dev.bddmanifest` rule |
| `src/tests/test_library_needs.py` | `BDOS_LIBS` list | rename entry |
| `src/tests/test_e2e_utils_disc.py`, `test_e2e_basm_workflow.py`, `e2e_harness.py` | models for disc structure / sessions | Reference |
| `README.md` "What is on the discs" (= bc64 release notes, `make_release.py notes`), `CLAUDE.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `src/bdos/CLAUDE.md`, `src/bdos/bdos.md`, `docs/03-compiler.md`, `docs/specs/memory/design-decisions.md` | docs | Update |

### 2.4 Key Algorithms & Behaviour

*   **`kind=text` manifest option**: the source is a host text file; mkdisc encodes it exactly as `ftool importtext` does
    (`ftool_text.encode_text`: records `<10·n> <text>` + `0x13`, a final `0x00`, zero-padded to sectors; same validation:
    ≤ 80 chars per line, tab/printable ASCII, no one-space line) and catalogues the encoded size. An encoding error is a
    `MkdiscError` naming the manifest line, raised before anything is written (mkdisc's all-or-nothing rule). Not allowed
    together with a `role=`. Any other `kind=` value is an error. Without `kind`, behaviour is unchanged (raw bytes).
*   **Free-sector report**: after a successful `mkdisc`, the command prints one line naming the output and its free
    sectors = sectors of 0..1023 not covered by any catalogued slot (the reserved 0..191 range is always covered by boot,
    catalog and system). `MkdiscError` paths print nothing new. The library function exposes the number so tests can read
    it without parsing stdout.
*   **Development disc** (`dev.bddmanifest`, bootable, same first three lines as the other manifests): `LS`, `CP`, `RM`
    (`SRX`, as on `os.bdd`), `TEXTED` (`RX`), `RUNTIME.O` and the library objects
    `STD STDA STDIO STDIOA STRINGS STRINGSA STDMEM STDMEMA BDOSTLS BDOSARGS BDOSH BDOSHA BDIOH RANDOM` (`.O`, attribute `R`),
    the headers `STD STDIO STRINGS STDMEM BDOSTLS BDOSARGS BDOSH BDIOH RANDOM` (`.H`, `R`, `kind=text`). Not on it: `bdio`,
    `bdioa`, `bdosa`, `fddtesta` (BDOS-internal / fddtest only). The set must be closed: every external a library object
    needs (BOF `NEED` records / `#link`) is another object on the disc.
*   **Assembler disc**: unchanged programs plus the same 9 headers (`R`, `kind=text`) so `#include stdio.h` in a `.BAS`
    on B resolves on A (PRE: main file's drive, then A).
*   **Work disc** (amended in A1): `work.bdd`, built by mkdisc from `src/work.bddmanifest` with only the three system
    lines (boot sector, `DISC.CAT`, `BDOS.SYS`) and no other file. bdos tools need the system layout: `ls` opens the
    catalog as the system file `DISC    CAT` (`src/bdos/ls.b`), so on an all-zero image `ls`/`cat`/`rm` fail with `E0` and
    `cp` corrupts catalog entry 0 (seen in T4). It is what `format` makes minus the programs; it boots; 832 sectors
    (192..1023) free.
*   **Expected sizes** (measured on master 3a4a818 with plain headers, TextEd headers re-measured): dev disc ≈ 192 reserved
    + 356 (programs + objects) + 84 (TextEd headers) → ≈ 392 free; asm disc ≈ 192 + 478 + 84 → ≈ 270 free. The real
    numbers come from the build and go into the docs.

---

## 3. Key Decisions & Assumptions

*   **Decision 1 — new disc names**: `src/dev.bddmanifest` → `src/dev.bdd`, `src/work.bddmanifest` → `src/work.bdd` (A1); the assembler disc stays
    `asm.bdd`. `./makedisc` builds all five (no separate script).
*   **Decision 2 — `bdostools` becomes `bdostls`** (owner, 2026-12-02 mid-run: "propose bdostls"). Files, `#include`,
    `#link`, `buildos`, BOF module name and current docs all use `bdostls`; disc names `BDOSTLS.O`/`BDOSTLS.H`. History
    (`docs/CHANGELOG.md`, old plans in `docs/specs/plans/`, old analysis text) is not rewritten. Rule recorded in the new
    decision: a library stem is at most 8 characters so `X.O`/`X.H` fit a disc name.
*   **Decision 3 — every text file on a disc is TextEd** (owner, 2026-12-02 mid-run, "URGENT: I want all text files as
    texted, no plaintext on disc"). Headers go on via `kind=text`. (`TEST.B` on `os.bdd` is already TextEd.) Recorded in
    the new decision. The owner also made it official (2026-12-02, mid-run): **TextEd records are the official source
    format** of the BC64 toolchain — the open item "texted records as the official source format" in
    `docs/analysis/08-self-hosted-roadmap.md` "Decisions the owner still has to make" is closed as decided in #129 (D16),
    and the matching open question in `docs/analysis/07-self-hosted-compiler.md` "Risks and open questions" points to it.
    RDR's plain-text reading stays (host files, tests); only what goes on a disc is fixed.
*   **Decision 4 — new design decision `D16`** in `docs/specs/memory/design-decisions.md` (next free D id after D15):
    the development / assembler / work discs, their content rules, text files as TextEd, 8-character library stems.
*   **Decision 5 — free space is recorded** by the `mkdisc` summary line (printed at every build) and as numbers in
    `docs/05-bdos.md` and the README disc section. No test reads the docs (owner rule); tests compute free space from the
    built image.
*   **Assumption A1** — no BLINK/BCC on the dev disc (see conflict log); each later story adds its line. Low stakes:
    the manifest is one line per program.
*   **Decision 7 (A3, owner 2026-12-02: "not asm.bdd but basm.bdd", "bcc.bdd for the future compiler disc")** — the
    disc images are named after their tool: the assembler disc is `basm.bdd` from `src/basm.bddmanifest` (was `asm.bdd` /
    `asm.bddmanifest`, #119), and the development disc is the **compiler disc** `bcc.bdd` from `src/bcc.bddmanifest`
    (was `dev.bdd` / `dev.bddmanifest` in A0–A2; BCC–BCC3 and BLINK join it in their stories). Every mention of
    `dev.bdd`/`asm.bdd` elsewhere in this plan reads as `bcc.bdd`/`basm.bdd` from A3 on. History (CHANGELOG, older plans)
    is not rewritten.
*   **Decision 6 (A2, owner 2026-12-02: "i want that in release zip")** — the bc64 Release zip ships `src/dev.bdd`,
    `src/asm.bdd` and `src/work.bdd` as built outputs next to the ROM, `os.bdd` and `utils.bdd`
    (`scripts/make_release.py` `BC64_BUILT_FILES`; a missing one is refused with the build hint, like `utils.bdd`).
    `release.yml` already builds them (`./makedisc`). Supersedes the former Assumption A2 (zip unchanged).
*   **Assumption A3** — the issue lists exactly `LS`, `CP`, `RM`, `TEXTED` as programs; `FORMAT`, `CHA`, `CAT`,
    `HELLOWRD` are not added (space, and the issue's list).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Dev disc image | `src/dev.bdd` from `src/dev.bddmanifest` | issue | makedisc |
| Work disc image | `src/work.bdd` from `src/work.bddmanifest`: boot, `DISC.CAT`, `BDOS.SYS` only (A1) | an empty disc bdos can use (`format` layout) | makedisc / mkdisc |
| Text option | `kind=text` | owner: all text TextEd | ftool_mkdisc |
| Library rename | `bdostools` → `bdostls` | owner | src/bdos |
| Library file attributes | `R` (no `W`) | drive A is read-only during builds (issue, 07) | manifests |
| New decision id | `D16` | next free D | design-decisions.md |
| Release zip discs | ROM, `os.bdd`, `utils.bdd`, `dev.bdd`, `asm.bdd`, `work.bdd` (A2) | owner | `scripts/make_release.py` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Rename library `bdostools` → `bdostls` | — | `Medium` |
| `T2` | `ftool mkdisc`: `kind=text` and free-sector report | — | `Medium` |
| `T3` | Dev disc, asm-disc headers, work disc in `makedisc` | `T1`, `T2` | `Medium` |
| `T4` | e2e: tools on A work on files on B; BASM reads a header from A | `T3`, `T7` | `Medium` |
| `T5` | Docs: README/release notes, reference docs, decision D16 | `T3`, `T6`, `T7` | `Low` |
| `T6` | Release zip ships `dev.bdd`, `asm.bdd`, `work.bdd` | `T7` | `Low` |
| `T7` | Rename discs: `asm.bdd` → `basm.bdd`, `dev.bdd` → `bcc.bdd` | `T3` | `Medium` |

### T1 — Rename library `bdostools` → `bdostls`

*   **Goal**: the library is `src/bdos/bdostls.b` + `bdostls.h`, built as `bdostls.o`; nothing current names `bdostools`.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `git grep -i bdostools` (src/bdos/*.b, src/bcc64/basm.b, basm2.b, src/buildos, src/tests/e2e_areas.py,
    src/tests/test_library_needs.py, CLAUDE.md, src/bdos/CLAUDE.md, src/bdos/bdos.md, docs/03-compiler.md,
    docs/05-bdos.md, docs/specs/memory/design-decisions.md current-rule text). Use `git mv`. Leave `docs/CHANGELOG.md`,
    `docs/specs/plans/1xx-*.md` and `docs/analysis/*` history as they are.
*   **Definition of Done**: full build (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`) passes;
    `git grep -i bdostools -- src CLAUDE.md docs/0*.md` finds nothing; `BASM.PRG` still fits (≤ 32,640 B; check
    `scripts/code_size.py`; if `code_size.py --record` is run, only append rows of this build); unit + quick e2e green.
*   **Tests expected**: existing suites keep passing; no new test needed beyond the renamed list entries.
*   **Tests to modify**:
    *   `src/tests/test_library_needs.py :: BDOS_LIBS` — library renamed (Decision 2).
    *   `src/tests/e2e_areas.py :: _SHARED_BDOS_LIBS` — library renamed (Decision 2).

### T2 — `ftool mkdisc`: `kind=text` and free-sector report

*   **Goal**: a manifest line with `kind=text` puts the host text file on the disc as a TextEd file; `ftool mkdisc` prints
    the free sectors of the disc it wrote.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/ftool_mkdisc.py` (`_parse_options`, `OPTION_KEYS`, `plan_disc`, `_read_source`, `mkdisc`),
    `src/ftool_text.py` (`encode_text`; it imports `ftool_mkdisc` — avoid a cycle, e.g. a local import or moving the
    encoder's dependency), `src/ftool.py` `mkdisc`, `src/disc.bddmanifest` header comment (document `kind=text`).
*   **Definition of Done**: behaviour per §2.4; module docstrings updated; existing manifests build byte-identical images
    (`os.bdd`, `utils.bdd`, `asm.bdd` unchanged by T2 alone).
*   **Tests expected** (unit, `src/tests/`, new test module or new test classes; silent tests, G11): `kind=text` line gives
    the same bytes as `encode_text`, catalogued length = encoded sectors; a 81-char line / forbidden byte / one-space line
    is a `MkdiscError` and no output file is written; unknown `kind` value and `kind` with `role` are refused; free-sector
    number is right for a small manifest (incl. a gap made by `at=`); `ftool mkdisc` prints the summary line.
*   **Tests to modify**: None.

### T3 — Dev disc, asm-disc headers, work disc in `makedisc`

*   **Amended in**: `A1` (work disc is a system-layout disc from `src/work.bddmanifest`, not an all-zero image).
*   **Goal**: `./makedisc` builds `dev.bdd` (§2.4 content), `asm.bdd` with the 9 TextEd headers, and `work.bdd` from
    `src/work.bddmanifest` (boot, `DISC.CAT`, `BDOS.SYS` only).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Medium`
*   **Pointers**: new `src/dev.bddmanifest` (copy the header comment style of `utils.bddmanifest`), `src/asm.bddmanifest`,
    `src/makedisc`, `run_tests.py` `BUILT_OUTPUTS`, `src/tests/e2e_areas.py` `RULES` (`src/dev.bddmanifest` with the
    `disc.bddmanifest` rule: areas `bdos`, `compiler`), `scripts/code_size.py` `PRG_MANIFESTS` (decide whether dev's
    `.prg` lines duplicate os ones; don't create duplicate ids).
*   **Definition of Done**: full build passes and prints the free sectors of each disc; `dev.bdd` boots (`ls` runs);
    the object set on `dev.bdd` is closed (every module a disc object needs is on the disc); every `.H` on dev/asm is TextEd.
*   **Tests expected** (new e2e module, area `bdos`, modelled on `test_e2e_utils_disc.py`): `dev.bdd` matches its manifest
    (`check_disc_structure`), catalog is exactly the planned list, library files are `R` without `W`, boot/`BDOS.SYS`
    bytes equal `os.bdd`'s, every `.H` on dev and asm decodes as TextEd equal to its source header, the object closure
    holds (read `NEED`/externals with `bof.py`), `work.bdd` matches `work.bddmanifest` with exactly the three system entries
    and 832 free sectors (A1), mkdisc twice is byte-identical. Unit test
    (no build needed) that each manifest's text lines carry `kind=text` and every `.H`/text source in a manifest is a
    TextEd line (no raw text on any disc).
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: RULES / MODULE_AREA / HAPPY` — new manifest trigger and new e2e module registration
        (required by README "Testing" for every new e2e module; AC-2); A1: add `src/work.bddmanifest` to the same rule.
    *   `src/tests/test_e2e_dev_disc.py :: test_work_bdd_is_all_zeros_of_image_size` — A1: the work disc is no longer all
        zeros (this story's own test, written in A0).

### T4 — e2e: tools on A work on files on B; BASM reads a header from A

*   **Amended in**: `A3` (depends on T7; the discs are `bcc.bdd` and `basm.bdd`; its two modules written in A0 are kept).

*   **Goal**: the AC "e2e: a tool on A works on files on B", on the real discs.
*   **Depends on**: `T3`, `T7`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py` (`run_session(disks=…, inspect=…)`, `read_catalog`, `read_file`),
    `test_e2e_basm_workflow.py`, `test_e2e_search_path.py`. Session with A = `dev.bdd`, B = `work.bdd`: `b:`, `texted`
    (run from A by the search path) creates a file on B, then `cp`, `ls`, `rm` on B. Second scenario (area `bcc64`):
    A = `asm.bdd`, B = a work disc holding a small `.BAS` that `#include stdio.h` and uses one of its defines; `basm` +
    `basm2` write the `.O` on B (header found on A as TextEd). Keep it short (BASM ~0.8 s/line).
*   **Definition of Done**: both scenarios pass; A images are unchanged after the sessions (read-only use); tests silent
    (G11); modules registered in `e2e_areas.py` with a `HAPPY` id for the dev-disc flow.
*   **Tests expected**: e2e as above; assert on printer markers and on the B catalog / file bytes, not on full goldens
    unless a golden is clearly simpler.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: MODULE_AREA / HAPPY` — register the new e2e modules (AC-2).

### T5 — Docs: README/release notes, reference docs, decision D16

*   **Amended in**: `A3` (disc names `bcc.bdd` = the compiler disc, `basm.bdd` = the assembler disc, everywhere incl.
    D16 and roadmap/analysis mentions of the new discs; depends on T7). Earlier, `A2` (release notes / README: the zip now holds `dev.bdd`, `asm.bdd`, `work.bdd`, ready to use — not
    "built from source only"; depends on T6). Earlier, `A1` (docs describe `work.bdd` as a system-layout disc from `src/work.bddmanifest`: boot, `DISC.CAT`,
    `BDOS.SYS`, bootable, 832 free; `CLAUDE.md` committed manifests list adds `src/work.bddmanifest`).
*   **Goal**: AC-3: the free space is recorded and the README / release notes describe the discs.
*   **Depends on**: `T3`, `T6`, `T7`
*   **Complexity**: `Low`
*   **Pointers**: `README.md` "What is on the discs" (this section is the bc64 release notes, `make_release.py notes`;
    keep the strings `scripts/tests/test_make_release.py` `PINNED_TEXT` expects), `CLAUDE.md` (pipeline line, `makedisc`
    builds five images, committed manifests list), `docs/05-bdos.md` (disc layout: dev/asm/work tables with free
    sectors, `kind=text`), `docs/06-bcc64.md` (asm disc carries the headers), `src/bdos/CLAUDE.md`,
    `docs/specs/memory/design-decisions.md` (new D16, which states that TextEd records are the official source format),
    `docs/analysis/08-self-hosted-roadmap.md` (owner-decisions table: the texted-records item becomes decided in #129, D16;
    split it from the other two items of that row, which stay open), `docs/analysis/07-self-hosted-compiler.md` (the
    matching open question points to D16). Take the free-sector numbers from the build's mkdisc output.
*   **Definition of Done**: docs match the build; D16 recorded; 08 records the official-source-format decision; no test
    reads docs.
*   **Tests expected**: none new (release suite must stay green).
*   **Tests to modify**: None.

### T6 — Release zip ships `dev.bdd`, `asm.bdd`, `work.bdd`

*   **Amended in**: `A2` (new task); `A3` (the files are `src/bcc.bdd`, `src/basm.bdd`, `src/work.bdd`; depends on T7).
*   **Goal**: the bc64 Release zip built by `scripts/make_release.py` holds the three new discs as built outputs.
*   **Depends on**: `T7`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/make_release.py` (`BC64_BUILT_FILES`, module docstring that lists the zip content),
    `scripts/tests/test_make_release.py`, `.github/workflows/release.yml` (already runs `./makedisc`; check its comments /
    any list of shipped files), `README.md` "Releases" section only if it lists the zip content (T5 owns "What is on the
    discs").
*   **Definition of Done**: `make_bc64` ships the six built files; a missing new disc is refused with `BUILD_COMMAND` in
    the message; release suite green (`cd scripts && python3 -m unittest discover -s tests -t . -p "test_*.py"`, and
    `python3 run_tests.py --group unit`).
*   **Tests expected**: unit (release suite): the zip contains `src/dev.bdd`, `src/asm.bdd`, `src/work.bdd` with the
    stand-in bytes; a missing `src/dev.bdd` (and the others) is refused with the build hint.
*   **Tests to modify**:
    *   `scripts/tests/test_make_release.py :: Bc64ZipTests.BUILT` — the stand-in built outputs gain `src/bcc.bdd`,
        `src/basm.bdd`, `src/work.bdd` (A3 names); without them every bc64 zip test is refused (Decision 6, A2).

### T7 — Rename discs: `asm.bdd` → `basm.bdd`, `dev.bdd` → `bcc.bdd`

*   **Amended in**: `A3` (new task).
*   **Goal**: Decision 7 — the assembler disc is `src/basm.bdd` from `src/basm.bddmanifest`, the development (compiler)
    disc is `src/bcc.bdd` from `src/bcc.bddmanifest`; no current file names `asm.bdd`, `asm.bddmanifest`, `dev.bdd` or
    `dev.bddmanifest`.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `git grep -n -E "asm\.bdd|dev\.bdd"` (exclude `basm.bdd`): `git mv` both manifests; `src/makedisc`,
    `src/buildasm` comment, `run_tests.py` `BUILT_OUTPUTS`, `scripts/code_size.py` `PRG_MANIFESTS`, `src/tests/e2e_areas.py`
    rules/`MODULE_AREA`/`HAPPY`, every e2e test with `ASM_DISK`/a dev-disc path, `src/tests/e2e_basm_lib.py`,
    `src/tests/test_disc_manifest_sources.py`, `scripts/tests/test_code_size.py`, the story's own new tests (rename
    `test_e2e_dev_disc.py` → e.g. `test_e2e_bcc_disc.py` and `test_e2e_dev_work.py` → e.g. `test_e2e_bcc_work.py`,
    updating their `e2e_areas.py` entries). Code comments and docstrings too. Docs are T5's (leave `README.md`, `docs/`,
    `CLAUDE.md` files to T5). Leave `docs/CHANGELOG.md` and older plans alone.
*   **Definition of Done**: full build writes `os.bdd utils.bdd bcc.bdd basm.bdd work.bdd` and no `asm.bdd`/`dev.bdd`;
    `git grep -n -E "(^|[^b])asm\.bdd|dev\.bdd" -- src scripts run_tests.py` finds nothing; unit + quick e2e green.
*   **Tests expected**: no new behaviour; the renamed paths are exercised by the existing suites.
*   **Tests to modify** (all: the disc path/name changes by owner Decision 7, A3; only the name, never an assertion's
    meaning):
    *   `src/tests/test_e2e_basm2_errors.py`, `test_e2e_basm_cli.py`, `test_e2e_basm_errors.py`, `test_e2e_basm_obj.py`,
        `test_e2e_basm_obj_addr.py`, `test_e2e_basm_obj_runtime.py`, `test_e2e_basm_parse.py`,
        `test_e2e_basm_user_errors.py`, `test_e2e_basm_workflow.py`, `src/tests/e2e_basm_lib.py` :: `ASM_DISK` path and
        docstrings/comments naming `asm.bdd`.
    *   `src/tests/test_disc_manifest_sources.py :: MANIFESTS` (+ docstring) — manifest names.
    *   `scripts/tests/test_code_size.py` — the `src/asm.bddmanifest` fixture path.
    *   `src/tests/e2e_areas.py` — trigger rule paths, module names of the renamed story tests.
    *   `src/tests/test_e2e_dev_disc.py`, `src/tests/test_e2e_dev_work.py`, `src/tests/test_e2e_basm_dev_headers.py`,
        `src/tests/test_disc_text_files.py` — this story's own tests: paths, module names (renamed files).

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — all five discs, free sectors printed.
*   **Dev loop**: `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Before PR**: `python3 run_tests.py < /dev/null` (full).
*   **Observable**: boot `dev.bdd` in A and `work.bdd` in B; `b:`, `texted`, save a file, `ls` shows it on B.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Meaning evidenced separately | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1–A3 are low-stakes, non-AC-deviating choices; none affects correctness |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and test expectations | Yes | |
| Required infra | N/A | |

**Self-review note**: The two owner decisions (rename to `bdostls`, TextEd-only text files) arrived mid-planning and are
locked as Decisions 2–3. The riskiest parts are the import cycle between `ftool_text` and `ftool_mkdisc`, keeping
`BASM.PRG` within 32,640 bytes after the rename, and BASM e2e run time; the closure check of the dev disc's object set is
what proves the disc is usable for linking once BLINK exists.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A3 | missing-task (owner) ×2: `asm.bdd` → `basm.bdd`; `dev.bdd` → `bcc.bdd` (compiler disc) | Accepted both — owner naming decisions; no AC weakened | Decision 7; new T7 (rename, `Tests to modify`: the `ASM_DISK` paths of 9 basm e2e modules + e2e_basm_lib, manifest lists, code_size fixture, this story's tests); T4, T5, T6 amended (depend on T7, new names) |
| A2 | missing-task (owner): ship `dev.bdd`, `asm.bdd`, `work.bdd` in the release zip | Accepted — owner decision; matches the issue's "ready-made discs"; strengthens AC-3, weakens nothing | §1 scope, Assumption A2 → Decision 6, §3.1 row; new T6 (`Tests to modify`: the `BUILT` stand-in fixture); T5 amended (depends on T6, notes say the discs are in the zip) |
| A1 | wrong-fact (T4): all-zero `work.bdd` is unusable by bdos tools; build it from `src/work.bddmanifest` (boot, `DISC.CAT`, `BDOS.SYS`) | Accepted — verified `src/bdos/ls.b` opens `DISC    CAT` as a file; an all-zero disc has no such entry (T4: `ls`/`cat`/`rm` E0, `cp` corrupts entry 0). Does not weaken any AC ("an empty work disc": no user files) | §2.4 work disc, §3 Decision 1, §3.1 lock row, C2 diagram; T3 amended (manifest + test, `Tests to modify` adds the own A0 work-disc test); T5 amended (docs). T4 unchanged |
