# Split the Oversized Sources so Every Source Fits One Disc File — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A8`

> This plan captures **what** to build and **why**. It does not contain implementation code. The implementation agent
> discovers the **how** against live code.

---

## 1. Problem Statement

A disc file holds at most 255 sectors (the 1-byte catalog length). The source discs (`scripts/make_source_discs.py`,
`./makesrcdisc`) store every source as a TextEd file (D16), and six sources are too large to be one disc file. Measured
on master 3d6c44c (after #257's reflow and #260's adjacent literals), as TextEd sectors with `ftool_text.encode_text`:

| Source | Sectors | Today |
|---|---:|---|
| `src/bc81asmc/bcOS/bcos.basm` | 427 | not on any source disc (host-built ROM source) |
| `src/bdos/bdio.b` | 385 | in `EXCLUDED`, left off `srcbdos.bdd` |
| `src/bcc64/bcc2.b` | 381 | not even matched: the `srcbcc` pattern is `bcc.*` |
| `src/bcc64/blink.b` | 330 | in `EXCLUDED`, left off `srcbcc.bdd` |
| `src/bcc64/basm2.b` | 261 | skipped by `text_error` (over 255) on `srcbasm.bdd` |
| `src/bcc64/bcc3.b` | 261 | not matched (`bcc.*`); new since the issue was written (#108) |

### 1.1 Technical Summary

- **Owner decision (issue, from #259)**: split by disc files first (each module stays one module, read from several
  files); new `.o` modules only where that is not possible.
- **Owner decision (mid-run, 2026-12-09)**: "first try to split by files with `#include .b`, then if not possible switch
  to include modules with `.o`".
- The obstacle: in object mode (`bc --obj`, C13) and on the BC64 (PRE object mode, BCC), `#include X.b` does **not** paste
  `X.b`. It reads `X.h` and links `X.o`, and a missing `X.h` is an error. Every disc program, library and BC64 tool is
  built in object mode (`./bcl`, `buildos`, `buildasm`), so a plain `#include part.b` cannot work today.
- This story therefore adds a **part file** rule, the same on the host and the BC64: in object mode, `#include X.b` where
  **no `X.h` exists** pastes `X.b` as a part of the including module (textually, at that line). `X.h` present means a
  library, as today. The six sources are then split into a main file + parts, each ≤ 255 sectors, with **byte-identical**
  build outputs.
- `bcos.basm` is assembled by the host `bc81asmc` only (flat ROM). Its pre-pass reads only B headers from `#include`. This
  story adds `#include X.basm` = paste the assembler text of `X.basm` at that line, so `bcos.basm` becomes a main file + parts.
  The ROM `bcos_v1_2_0.b81` stays byte-identical.
- `make_source_discs.py` then takes every part, picks up `bcc2.*`/`bcc3.*` (and later passes) by pattern, and `EXCLUDED`
  becomes empty.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Change |
|---|---|
| host compiler `bc` (`src/bc/bc.py`) | part-file rule in `read_directive` / `preprocess` / `tokenize`; part bodies count as the main file's (global in `--obj`/`--ir`) |
| BC64 PRE (`src/bcc64/pre.b`) and BCC2 (`src/bcc64/bcc2.b`) | same rule on the BC64: object-mode `X.H` not found → read `X.B`, no link; functions of a `.B` file are global |
| host assembler `bc81asmc` (`src/bc81asmc/bc81asmc_pre.py`, diagnostics, listing) | `#include X.basm` pastes assembler text; diagnostics name the part and its line |
| sources | `bdio.b`, `blink.b`, `bcc2.b`, `bcc3.b`, `basm2.b` → main + logically named parts (D-4); `bcos.basm` → main + `bcos<word>.basm` parts |
| `scripts/make_source_discs.py` | patterns, empty `EXCLUDED`, docstring |

#### Flow diagram

```
bc --obj bdio.b:   bdio.b ──#include bdiofile.b (no bdiofile.h)──► pasted here, functions global ──► bdio.o (identical bytes)
                   ls.b   ──#include bdio.b   (bdio.h exists)──► reads bdio.h, #link bdio   (unchanged)
BC64 BCC:          PRE obj mode: BDIOP1.H not found ──► push BDIOP1.B, no LINK event ──► .TOK = bc --tok
bc81asmc bcos.basm ──#include bcosmon.basm──► asm lines pasted ──► bcos_v1_2_0.b81 (identical bytes)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

- `src/bc/bc.py`: `read_directive` (the object-mode `.b` → `.h` rule and its "needs X.h" error), `preprocess`
  (origins: which lines count as the main file, `find_main_functions`), `tokenize` (`walk`, LINK items).
- `src/bc/bc_ast.py`: `is_global_function` / the object section globals (rule unchanged; it follows the origins).
- `src/bcc64/pre.b` / `pre.h`: `pre_include` (object-mode `.B` → `.H`, `PRE_EV_LINK`); `src/bcc64/bcc2.b`: `bcc2_file`
  (`BCC2_INMAIN`), the global flag of a function (`BCC2_FL_GLOBAL`).
- `src/bc81asmc/bc81asmc_pre.py` (`prepass`, `include`, the "parser text keeps main-file line numbers" contract),
  `bc81asmc_diag.py`, `bc81asmc_listing.py`, `bc81asmc.py` (callers of `prepass`).
- `src/bdos/bdio.b`, `src/bcc64/{blink,bcc2,bcc3,basm2}.b`, `src/bc81asmc/bcOS/bcos.basm` + new part files.
- `scripts/make_source_discs.py` (`DISCS`, `EXCLUDED`, docstring); `src/makesrcdisc` is unchanged.
- Docs: `docs/03-compiler.md` (#include in object mode), `docs/06-bcc64.md` (PRE/BCC2), `docs/02-assembler.md`
  (pre-pass), `docs/04-bcos.md` (source layout), `docs/05-bdos.md` (source discs), component `CLAUDE.md` files that
  describe the include rules (`src/bc/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md` if they mention them),
  root `CLAUDE.md` (the C13 sentence), `docs/specs/memory/design-decisions.md`.
- Tests that read `bcos.basm` as text and assemble it in memory (see T5).

### 2.4 Key Algorithms & Behaviour

**Part rule (B, object mode, host and BC64).** For `#include X.b` in object mode:
- `X.h` exists (same lookup as today: host = the main file's folder; BC64 = the RDR drive rules, explicit drive, else
  current drive then A) → today's behaviour: read `X.h`, link `X`.
- no `X.h`, `X.b` exists → paste `X.b` at that line as a **part**: no link, its lines count as the main file's lines, so
  its functions are the module's own (global, as functions of the main file are today) and `main` may be in it.
- neither → an error (host: names `X.h` and `X.b`; BC64: today's not-found message, which names `X.H`, unchanged — A1:
  `test_e2e_shared_modules` and its `shared_modules_preobj_run` golden pin it).
- An include cycle stays an error. A part may include headers; a part including another part is allowed (nesting as for
  any include).
- Flat mode is unchanged (it already pastes every `.b`).
- `--tok`: a part's tokens carry its own FILE marker (`X.B`) and line numbers, exactly as an included header's do today;
  BCC on the BC64 writes the identical `.TOK`.
- BCC2: a function is marked global when its body is in a `.B` file (the main file or a part), i.e. the same set as the
  host's `find_main_functions` with part lines counted as main lines. Headers (`.H`) never hold bodies.

**Assembler parts.** `#include X.basm` in `bc81asmc` pastes the lines of `X.basm` (lookup in the main file's folder, as
for headers today) at the include line; any other include keeps the header rules. Pasted lines are assembled exactly as
if written in the main file. Diagnostics name the part file and its own line number. The listing shows each pasted line
once, in order. Because the parser text is no longer only the main file, the pre-pass needs a line → (file, line) map
(design is the agent's).

**Splitting.** Cut each source at top-level boundaries (between functions, or between bcOS routines/tables) and replace
the cut text by `#include <part>` lines, so the preprocessed text equals today's file (all definitions, prototypes and
`#define`s keep their order). Then the generated code is the same: the linked images, `BDOS.SYS` and the ROM are
byte-identical (hash comparison against a master build).

---

## 3. Key Decisions & Assumptions

### 3.1 Decision Lock (Constants & Policies)

| # | Decision | Rationale |
|---|---|---|
| D-1 | B sources split by files (parts of the **same** module), no new `.o` module. **bcos.basm is split into `.o` modules** (A5, owner): an absolute main object + relocatable modules, linked into the ROM. | Owner decisions: issue + mid-run (files first, `.o` only if not possible); A5 (session, 2026-12-09): "o modules for bcos - confirmed". |
| D-2 | **Part rule:** in object mode, `#include X.b` with no `X.h` pastes `X.b` as a part (no link, part lines count as the main file's). Host `bc` and the BC64 (PRE + BCC2) behave the same. New design decision **C31**. | Keeps the owner's `#include .b` spelling. Header present = library (C13 unchanged; the owner confirmed mid-run on 2026-12-09 that "read X.h and link X.o" stays), so no existing build changes. Parity keeps the BCC identity contract (C26). |
| D-3 | `bc81asmc` `#include X.basm` pastes assembler text; new design decision **A17**. Only the `.basm` extension pastes; every other include keeps the header rules. **BASM on the BC64 gets the same rule** (A5, owner: "parity"): an included `X.BAS` is pasted as assembler lines; headers keep the header rule. | The issue asks for "several files joined by bc81asmc". A1 corrected the fact that BASM did not paste; A5: the owner chose parity. The bcos ROM itself does not use the rule (D-12). |
| D-4 | Part names are **logical** (A3, owner): each part is named for what it holds, keeping the tool prefix so the disc patterns match, stem ≤ 8 characters A-Z/0-9, no `.h`, not ending in `a` (asm-module convention): `bdiocat.b` (catalog: scan, find, free gap, allocation), `bdiofile.b` (descriptors, open/read/write/close/create/delete, load, dispatch), `blinklay.b` (pass 1, symbols/references/fixes, layout, output), `bcc2expr.b` (expressions), `bcc2stmt.b` (statements), `bcc3code.b` (code templates and ops), `basm2stm.b` (statements and declarations); bcos parts likewise (`bcos` + a content word, e.g. `bcosmon.basm`). Cuts sit at the nearest logical boundary **in the existing function order** (no reordering: the linker keeps source order, so reordering would change the outputs). A name may be adjusted when its content differs, but must stay a content word. | Owner mid-run (A3): "can the split be logical not p1 p2?". Byte identity stays the safety check. |
| D-5 | Size target: every file ≤ 255 sectors (the AC). The plan aims at ≤ 200 sectors per file so a source can grow before the next split. The smaller "fits TextEd's heap" target stays open (the AC allows either; not chosen here). | 255 is the hard limit; the TextEd heap target needs measuring on the BC64 that this story doesn't do. |
| D-6 | `bcc3.b` (261 sectors, new since the issue) is split too. | AC 3 puts `bcc3.*` on the compiler disc; unsplit it would be skipped as over 255. |
| D-7 | What stays in each main file: `main` and anything a test reads from the named file. `bdio_call` stays in `bdio.b` (`test_bdos_modules` exempts it there by name). The `basm2_form` table stays in `basm2.b` (`test_basm2_forms` parses `basm2.b`). In `bcos.basm`: the `.org`, the contract asserts and the labels the tests insert before (`os_metacall`, `os_bdiocall_slot`, `user_mem`), `os_metatab` and `os_vartab`. | Fewer tests to modify; the contract of the ROM stays visible in the main file. |
| D-8 | `make_source_discs.py`: `srcbcc` takes `bcc*.b`, `bcc*.h`, `blink*.b`, `blink*.h`, `rdr.*`, `pre.*`; `srcbasm` keeps `basm*` (parts match). `EXCLUDED` stays as a mechanism but is empty. `bcos.basm` and its parts stay off the source discs (not in this issue's AC; #258). | AC 2/3. Keeping the empty dict keeps `test_every_source_is_tracked_and_not_excluded` valid. |
| D-9 | Disc capacity: with every file included, `srcbcc` needs ≈ 1,847 of 1,856 allocatable sectors (measured sum; splitting adds at most a sector per part). If the build reports a full disc, the run stops and asks (amendment), it does not drop files. | Measured. Recorded so nobody is surprised when the next pass arrives. |
| D-10 | Size log skipped: estimated code-length change ≤ 2 % (estimate: PRE fallback ≈ +40–80 B in BCC.PRG and BASM.PRG, BCC2 global rule ≈ ±20 B in BCC2.PRG, i.e. < 0.5 %; all other programs, `BDOS.SYS` and the ROM byte-identical). | Owner rule (#158). |
| D-12 | **bcos ROM from modules** (A5): `bcos.basm` stays the main source and assembles (`bc81asmc --obj`) to an absolute object at `.org 0x0000` holding the contract (vectors, `os_metacall`, `os_metatab`, `os_bdiocall_slot`, `os_vartab` and the contract asserts that name only its own labels); the rest becomes relocatable modules `bcos<word>.basm` (logical names, D-4), each ≤ 255 sectors (aim ≤ 200), named in `bcos.basm` by `#link`. The host linker gets a **ROM link mode** (T7). The ROM `bcos_v1_2_0.b81` stays byte-identical; `buildos` builds it with the new pipeline; `bcos.map` (`--map`) keeps every label that `check_memory_map.py` and the tests read (they become `.global` where needed). A contract check that names a label now in a module (e.g. `user_mem <= 0x0d80`) must still fail the build when violated (in the link step or by the build's map check). New design decision **G18** (next free G id; the ROM pipeline line of the root `CLAUDE.md` changes). | Owner A5. Module order = today's source order, so the layout and every encoded reference stay the same. |
| D-13 | The ROM link mode is a **host-only** feature (`blink.py`); BLINK on the BC64 does not get it. | Owner, session 2026-12-09: "rom link mode may be host only feature". BLINK's tables/headroom (#207, 80 % cap) are unaffected. |
| D-14 | **Whole-ROM listing and joined text** (A6): the shared ROM helper also gives the **joined flat text** (main `bcos.basm`, then each module in `#link` order). With `.global`/`.extern`/`#link` no-ops in a flat build, that text assembles flat to the same ROM bytes. `buildos` keeps writing `bcos.lst`, a listing of that joined flat text (the `--obj` step cannot write `--lst`). The build also checks the flat bytes equal the linked ROM. The ROM file and `bcos.map` come from the link (D-12). | The conservative reading: nothing the build produced today disappears, and the flat/link equality is a free cross-check. `bc81asmc --obj` rejects `--lst` (docs/02-assembler.md). |
| D-11 | BLINK headroom: no new global, section or relative fix in the BDOS.SYS link (parts keep the same functions in the same module). | [[bc16-blink-headroom]] cap 80 %. |

### 3.2 Open Questions

None.

**Assumptions** (low-stakes, no open question): the owner's "#include .b" means "a `.b` that is not a library" (D-2):
the literal object-mode `#include X.b` of a library still links. The B sources use parts; `bcos.basm` uses `.o` modules
by the owner's choice (A5, D-12).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host `bc`: part files in object and token mode | — | `High` |
| `T2` | BC64 PRE + BCC2: the same part rule (parity) | `T1` | `High` |
| `T3` | `bc81asmc`: `#include X.basm` pastes assembler text | — | `High` |
| `T4` | Split `bdio.b`, `blink.b`, `bcc2.b`, `bcc3.b`, `basm2.b` into parts | `T1` | `Medium` |
| `T5` | Split `bcos.basm` into `.o` modules; ROM built by linking; tests build the linked ROM | `T7` | `High` |
| `T6` | Source discs: patterns, empty `EXCLUDED`, size guard, docs | `T4`, `T5` | `Medium` |
| `T7` | `blink.py` ROM link mode | — | `High` |
| `T8` | BASM parity: `#include X.BAS` pastes assembler lines on the BC64 | `T3` | `High` |

### T1 — Host `bc`: part files in object and token mode

*   **Goal**: `bc --obj`, `bc --ir` and `bc --tok` paste `#include X.b` as a part when no `X.h` exists (D-2), and part
    functions are global like main-file functions.
*   **Depends on**: —
*   **Complexity**: `High`
*   **Pointers**: `src/bc/bc.py` (`read_directive`, `preprocess`, `find_main_functions`, `tokenize`), `src/bc/bc_ast.py`
    (`is_global_function`, object section globals), `docs/03-compiler.md`, `src/bc/CLAUDE.md`, root `CLAUDE.md` (C13
    sentence), `docs/specs/memory/design-decisions.md` (new **C31**; C13 gets a pointer to it).
*   **Definition of Done**: the rule of §2.4 in all three modes; neither file → exit 1 with an error naming the include;
    cycles still an error; flat mode unchanged; with no part includes in the tree, every build output is unchanged
    (`python3 scripts/code_size.py --check` delta 0).
*   **Tests expected**: unit tests in `src/bc/tests/` (new file or new test methods; add imports on new lines): a part
    pasted in object mode gives the same `.o` as the same text written in one file; part functions are `.global`;
    `main` in a part; a part with a header include; `X.h` present still links; neither file is an error; cycle; `--tok`
    gives the part its own FILE/LINE markers and no LINK; `--ir` of a split source equals the IR of the unsplit one.
*   **Tests to modify**: `src/bc/tests/bc_obj_include_tests.py :: test_missing_header_is_an_error_and_writes_no_object`
    — by D-2 a headerless `lib.b` is now a part, not an error; keep its intent by checking the new "neither file" error
    (and that no object is written) instead.

### T2 — BC64 PRE + BCC2: the same part rule (parity)

*   **Goal**: on the BC64, BCC compiles a split source exactly like the host: PRE in object mode reads `X.B` when `X.H`
    is not found (no LINK event), and BCC2 marks functions of any `.B` file global. `.TOK` = `bc --tok`, `.IR` = `bc --ir`.
*   **Depends on**: `T1`
*   **Complexity**: `High`
*   **Pointers**: `src/bcc64/pre.b`/`pre.h` (`pre_include`, `PRE_EV_LINK`, `PRE_C_OBJ`, drive fallback, not-found
    message), `src/bcc64/bcc2.b` (`bcc2_file`, `BCC2_INMAIN`, `BCC2_FL_GLOBAL`, the SYM pass), `src/bcc64/bcc.b`,
    `docs/06-bcc64.md`, `src/bcc64/CLAUDE.md`, BCC e2e libraries `src/tests/e2e_bcc_corpus_lib.py`, `e2e_bcc3_lib.py`.
    Every line ≤ 80 characters (`test_source_line_rules`). PRE is shared with BASM, which doesn't use object mode: BASM
    behaviour must not change.
*   **Definition of Done**: a probe (main `.b` + headerless part `.b` + a library include with a header) compiled by BCC
    on the BC64 gives `.TOK` byte-identical to `bc --tok` and, through BCC2, `.IR` byte-identical to `bc --ir`; when
    neither `X.H` nor `X.B` exists, PRE prints today's not-found error naming `X.H` (A1: pinned by
    `test_e2e_shared_modules` and the `shared_modules_preobj_run` golden); all existing BCC/BCC2/BCC3/BASM e2e tests pass.
*   **Amended in**: A1
*   **Tests expected**: one new e2e module in area `bcc64` (keep it short, tens of seconds; tests stay silent, G11)
    for the probe; register it in `src/tests/e2e_areas.py` (not in `HAPPY`; in `SLOW` only if it takes ≥ 120 s).
*   **Tests to modify**: `src/tests/e2e_areas.py` — register the new e2e module (a unit test requires every e2e module
    to be listed); no test changes otherwise.

### T3 — `bc81asmc`: `#include X.basm` pastes assembler text

*   **Goal**: the host assembler pastes `#include X.basm` (D-3), in flat and `--obj` mode, with diagnostics and the
    listing naming the part's own lines.
*   **Depends on**: —
*   **Complexity**: `High`
*   **Pointers**: `src/bc81asmc/bc81asmc_pre.py` (module docstring contract, `prepass`, `include`), `bc81asmc_diag.py`,
    `bc81asmc_listing.py`, `bc81asmc.py`, `bc81asmc_obj.py`, `docs/02-assembler.md`, `src/bc81asmc/CLAUDE.md`,
    `docs/specs/memory/design-decisions.md` (new **A17**). Also offer a small public way to get the expanded source of a
    file (main + parts) for tests that need the whole text (T5 uses it).
*   **Definition of Done**: a `.basm` split into main + part assembles to the same bytes (`.btap`, `--obj` `.o`) as the
    unsplit file; an error in a part reports `part.basm:line:col`; `.assert`, `.def`, labels, `#define`s work across the
    boundary; header includes keep today's rules (a body line in a header is still an error); a missing part is an
    error at the include line; cycles are errors; with no `.basm` include in the tree, every output is unchanged.
*   **Tests expected**: unit tests in `src/bc81asmc/tests/` (new file preferred): identical bytes split vs unsplit,
    flat and obj; diagnostic file/line in a part; listing rows of pasted lines; missing file; cycle; nested part.
*   **Tests to modify**: None.

### T4 — Split `bdio.b`, `blink.b`, `bcc2.b`, `bcc3.b`, `basm2.b` into parts

*   **Goal**: each of the five B sources becomes a main file + logically named parts (D-4, A3), every file ≤ 255 sectors
    (aim ≤ 200, D-5), with byte-identical build outputs.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: the five sources; D-7 (what stays in the main file); `src/buildos`, `src/buildasm` (no change expected:
    they compile the main file); `docs/05-bdos.md`, `docs/06-bcc64.md` (source layout lines that name the files);
    `scripts/code_size.py` (`discover` finds programs by `main`, so `main` stays in the main file).
*   **Definition of Done**: every tracked `.b`/`.h` in `src/bdos/` and `src/bcc64/` encodes as ≤ 255 TextEd sectors; a
    full build gives `BDOS.SYS`, every `.prg` (incl. `BLINK.PRG`, `BCC2.PRG`, `BCC3.PRG`, `BASM2.PRG`) and every disc
    image byte-identical to a build of origin/master (build the master tree in a scratch copy and compare sha256); every
    new file keeps the 80-character rule; `git ls-files` shows no generated file.
*   **Tests expected**: no new behaviour; the existing suites (unit + the bcc64/bdos e2e of the touched tools) prove it.
*   **Tests to modify**: `src/bc/tests/bc_tok_corpus_tests.py :: TokCorpusTests.test_sources_round_trip` and its helper
    `respell` — by D-2/C31 a headerless part `X.B` is part of the main module: the "every other FILE is a `.H`" assertion
    must also accept the module's part files, and their lines count as main-file origins. Nothing else in the test changes.
    The part check must not depend on a naming pattern (A3 names are logical): a part is a `.B` file of the module other
    than the main file.
    `src/tests/test_library_needs.py :: LibraryNeedsTests` (`setUpClass`) — A4: it copies only `<lib>.b`/`<lib>.h` into a
    temp folder; it must also copy each library's part files (C31). Only the copying changes.
*   **Amended in**: A4 (A4: test_library_needs; A2: tests to modify; A3: logical part names and cuts, replacing the `p<N>` parts already made)

### T5 — Split `bcos.basm` into `.o` modules; ROM built by linking; tests build the linked ROM

*   **Goal**: `bcos.basm` becomes the absolute main object + relocatable modules `bcos<word>.basm` (D-12, D-4), each ≤ 255
    sectors (aim ≤ 200); `buildos` assembles them with `bc81asmc --obj` and links the ROM with T7's mode; the ROM
    `bcos_v1_2_0.b81` is byte-identical.
*   **Depends on**: `T7`
*   **Complexity**: `High`
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm` (CRLF endings: keep them in every new file), `src/buildos` (bcos lines:
    today flat `bc81asmc --lst --map` + `ftool btap2bin`), `src/bc81asmc/bcOS/CLAUDE.md` if any, `docs/04-bcos.md`,
    `docs/02-assembler.md`, root `CLAUDE.md` (pipeline diagram + "ROM and boot loader (./bcc, flat)"), `.gitignore`
    (new outputs: module `.o`, maybe a ROM `.map`/`.lst` per module), `scripts/check_memory_map.py` (reads `bcos.map`),
    `scripts/make_release.py` (the bc64 ROM comes from the build; the legacy bc16 ROM path is an old commit: unchanged),
    `docs/specs/memory/design-decisions.md` (**G18**).
*   **Definition of Done**: master's #232 `upchar` fix (`sub 0x7b` + header comment) is in `bcoslib.basm` (A8); ROM byte-identical to master's (now including #232) (sha256 of `bcos_v1_2_0.b81`); every contract check still
    fails the build when violated; `bcos.map` still gives the addresses `check_memory_map.py` and the tests read;
    `./buildos && ./buildtools && ./buildapps && ./makedisc` from a clean tree works; no generated file tracked; every
    new file ≤ 80 characters per line, CRLF like `bcos.basm`; `bcos.lst` is still built, from the joined flat text, and the build fails if its flat bytes differ
    from the linked ROM (D-14).
*   **Tests expected**: unit tests (new file in `src/bc81asmc/tests/` or `src/tests/`) on the linked ROM built from the
    modules: its contract addresses, every bcos source ≤ 255 sectors, a violated contract check fails the build.
*   **Tests to modify** (D-12: `bcos.basm` alone no longer assembles to the ROM, so tests that assemble its text must
    build the linked ROM through a shared helper instead; their assertions stay):
    - `src/bc81asmc/tests/bc81asmc_contract_tests.py` — assembles `bcos.basm` text with appended asserts;
    - `src/bc81asmc/tests/bc81asmc_bcos_asserts_tests.py` — assembles it with lines inserted before labels;
    - `src/bc81asmc/tests/bc81asmc_listing_tests.py :: TestRealImages` — builds the listing of the real `bcos.basm`;
    - `src/bc81asmc/tests/bc81asmc_obj_tests.py :: TestConsistencyWithFlat` (`consistency_sources`) — flat vs obj of `bcos.basm`;
    - `src/bc/tests/bc_runtime_bcos_tests.py` — reads and assembles `bcos.basm` text;
    - `src/bc/tests/bc_compare_helpers_flags_tests.py` — assembles `bcos.basm` text;
    - `scripts/tests/test_check_memory_map.py :: FreshBuild` — copies only `bcos.basm` and assembles it flat;
    - `src/bc81asmc/tests/bc81asmc_part_tests.py :: TestPartFiles :: test_real_bcos_split_in_three_files_equals_rom` (A6)
      — reads `bcos.basm` alone as the whole ROM text; under D-12 it takes the helper's joined flat text (D-14) instead;
    - `src/bc/tests/bc_div_check_tests.py :: CheckedDivisionRunTests` (A7) — `setUpClass` flat-assembles `bcos.basm` alone;
    - `src/bc81asmc/tests/bc81asmc_listing_tests.py :: TestCli :: test_bcos_btap_identical_with_flags` (A7) — copies
      `bcos.basm` alone and assembles it; both take the helper's joined flat text;
    - `src/bc81asmc/tests/bcos_upchar_tests.py` (A8, from master #232) — flat-assembles `bcos.basm` alone with a driver
      appended; takes the helper's joined flat text instead.
    Only those that actually fail may be changed, and only in how they build the ROM (helper), not in what they assert.
*   **Amended in**: A8

### T6 — Source discs: patterns, empty `EXCLUDED`, size guard, docs

*   **Goal**: `./makesrcdisc` puts every source on its disc: `bdio.b` + parts on `srcbdos.bdd`; `blink*`, `bcc*`
    (incl. `bcc2.*`, `bcc3.*` and parts) on `srcbcc.bdd`; `basm2` + parts on `srcbasm.bdd`; nothing excluded or skipped.
*   **Depends on**: `T4`, `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/make_source_discs.py` (`DISCS`, `EXCLUDED`, docstring), `scripts/tests/test_make_source_discs.py`,
    `docs/05-bdos.md` (source discs section), `src/CLAUDE.md`/root `CLAUDE.md` if they list the exclusions, D-8, D-9.
*   **Definition of Done**: `EXCLUDED` is empty; `./makesrcdisc` prints no `excluded`/`skipped` line and exits 0;
    `srcbcc.bdd` holds `BCC2.B`, `BCC2.H`, `BCC3.B`, `BCC3.H`, `BLINK.B` and their parts; a future `bcc4.b` would be
    taken with no edit; a guard test fails when any tracked source in the source-disc folders or `bcos.basm` and its
    parts encodes over 255 sectors.
*   **Tests expected**: new tests in `scripts/tests/` (new file or new methods): `srcbcc` sources include `bcc2`/`bcc3`
    files and a hypothetical `bccN` name matches the pattern; no disc source fails `text_error`; the 255-sector guard over
    every tracked `.b`/`.h`/`.basm` of `src/bdos/`, `src/bcc64/`, `src/bc/runtime.basm`, `src/bc81asmc/bcOS/`.
*   **Tests to modify**: None.

### T7 — `blink.py` ROM link mode

*   **Goal**: `blink.py` links a ROM image from an absolute main object and relocatable modules (D-12).
*   **Depends on**: —
*   **Complexity**: `High`
*   **Pointers**: `src/blink.py` (module docstring = the contract: pass 1, mark, layout, pass 2, `--map`), `src/bof.py`,
    `src/tests/test_blink.py`, `docs/02-assembler.md` / the linker docs (`docs/06-bcc64.md` "linker", G17 in
    design-decisions), `src/CLAUDE.md`/root `CLAUDE.md`.
*   **Definition of Done**: a new option (e.g. `--rom`) with: no `RUNTIME` module; the module list = the main object, then
    its `de` (NEED) names in first-seen order (as today); the image starts at the main object's absolute (SECTABS)
    section, which holds bytes; every section of every module is kept (no DCE) and placed in module-list order, section
    order, right after it; the output is the raw image (file name chosen by an option or `NAME.b81`) and `--map` writes
    the map as today; the program limits (32,640 B, `#heap`) do not apply, but an image past 0xffff, an undefined
    symbol, a duplicate global, a jump out of range, and a second absolute section are errors. Program links are
    byte-identical to before (`code_size.py` prg rows / sha256 of every `.prg`).
*   **Tests expected**: unit tests (new file, e.g. `src/tests/test_blink_rom.py`): a two-module ROM equals the flat
    assembly of the same text; references both ways between main and module; no DCE; errors above; `--map` content.
*   **Tests to modify**: None.
*   **Amended in**: A5

### T8 — BASM parity: `#include X.BAS` pastes assembler lines on the BC64

*   **Goal**: BASM (pass 1, `src/bcc64/basm.b`) pastes an included `X.BAS` as assembler lines, like A17 on the host;
    any other include keeps the header rule (`unexpected line in a header`).
*   **Depends on**: `T3`
*   **Complexity**: `High`
*   **Pointers**: `src/bcc64/basm.b` (`basm_header`, `basm_line`, how a line knows it comes from an include), PRE/RDR
    (include stack, depth 3), `docs/06-bcc64.md`, `src/bcc64/CLAUDE.md`, A17 in design-decisions (add the BC64 side),
    BASM e2e helpers (`src/tests/e2e_basm_lib.py`, `test_e2e_basm_obj_*`). Lines ≤ 80 characters. Report BASM.PRG size.
*   **Definition of Done**: BASM + BASM2 on the BC64 assemble a main `.BAS` that includes a part `.BAS` (and a header)
    to an `.O` byte-identical to `bc81asmc --obj` of the same files on the host; header includes behave as today (the
    pins in `test_e2e_basm_errors` / `test_e2e_basm_obj_addr` stay green); all BASM e2e pass; BLINK's BASM/BASM2
    links stay within the table caps (`test_e2e_bcc64_blink_basm`, `_basm2`).
*   **Tests expected**: one new e2e module in area `bcc64` (short; silent, G11), registered in `src/tests/e2e_areas.py`.
*   **Tests to modify**: `src/tests/e2e_areas.py` — register the new module only.
*   **Amended in**: A5

---

## 5. Verification

*   **Dev loop** (agents, each wave): `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Byte identity**: build origin/master in a scratch copy (`git archive origin/master | tar -x`), build this branch,
    and compare sha256 of every `*.prg`, `bdos/bdos.prg`, `*.bdd` (except the source discs), `bcos_v1_2_0.b81`,
    `boot.sector`. Differences are allowed only in `BCC.PRG`, `BASM.PRG`, `BCC2.PRG` (T2) and the discs holding them
    (`bcc.bdd`, `basm.bdd`).
*   **Source discs**: `cd src && ./buildos && ./makedisc && ./makesrcdisc` — no excluded/skipped lines.
*   **Full suite** once before the PR: `python3 run_tests.py < /dev/null` (≈ 30+ min).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | The one assumption is low-stakes and recorded; no OQ needed |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: Sizes were measured on master 3d6c44c; the object-mode include rule and BCC2's global rule were read
from `bc.py` (`read_directive`, `find_main_functions`) and `bcc2.b` (`bcc2_file`). The riskiest parts are T3 (the
pre-pass's "parser text = main-file lines" contract changes) and T2 (PRE is shared with BASM; byte parity with the host
is tested only through the e2e probe). `srcbcc` is close to full (D-9). The tests in T5's list were found by grep;
others may surface.

---

## 7. Amendment Log

| Rev | Date | Requested by | Request | Decision | Plan changes |
|---|---|---|---|---|---|
| A1 | 2026-12-09 | T2 | test-conflict: the BC64 not-found error for a missing `X.H` and `X.B` was to name `X.B`, but `test_e2e_shared_modules` + `shared_modules_preobj_run` golden pin `NOHDR.H` | accepted (second option): keep today's message naming `X.H`; no AC needs `X.B`, so no protected test changes | §2.4 Part rule, T2 DoD (Amended in A1) |
| A8 | 2026-12-09 | /grind (merge) | missing-task: master's #232 `upchar` fix landed in the old single `bcos.basm`; on the branch `upchar` is in `bcoslib.basm` | accepted: port it; ROM identity is against the new master | T5 DoD + Amended in A8 |
| A8 | 2026-12-09 | /grind (merge) | test-conflict: master's new `bcos_upchar_tests.py` flat-assembles `bcos.basm` alone | accepted: same cause as A6/A7 (D-12); only the text source changes | T5 Tests to modify |
| A7 | 2026-12-09 | T5 | test-conflict: `bc_div_check_tests.py :: CheckedDivisionRunTests` flat-assembles `bcos.basm` alone (`undefined label ':os_init'`) | accepted: same cause as A6 — D-12 makes `bcos.basm` alone no longer the ROM text; only the text source changes | T5 Tests to modify + Amended in A7 |
| A7 | 2026-12-09 | T5 | test-conflict: `bc81asmc_listing_tests.py :: TestCli :: test_bcos_btap_identical_with_flags` assembles a copy of `bcos.basm` alone | accepted: same cause (D-12); the copy gets the joined text, assertions stay | T5 Tests to modify |
| A6 | 2026-12-09 | T5 | test-conflict: `bc81asmc_part_tests.py :: test_real_bcos_split_in_three_files_equals_rom` (T3, new this story) flat-assembles `bcos.basm` alone as the whole ROM; under D-12 the main object names labels moved to modules (`undefined label ':print_newline'`) | accepted: D-12 (owner, A5) deliberately makes `bcos.basm` alone no longer the ROM text; only the text source changes (helper's joined text), assertions stay | T5 Tests to modify + Amended in A6 |
| A6 | 2026-12-09 | T5 | wrong-fact: D-12/T5 silent on `bcos.lst`; `--obj` cannot write `--lst` | accepted: keep `bcos.lst` as a listing of the joined flat text, with a flat-vs-linked byte check (conservative, nothing dropped) | new D-14; T5 DoD |
| A5 | 2026-12-09 | owner (session) | BASM parity; bcos as `.o` modules; blink.py has no ROM link; ROM link host-only | accepted (owner instruction) | D-1, D-3, new D-12, D-13; T5 rewritten (Amended in A5, now depends on T7, High); new T7 (blink.py ROM mode), new T8 (BASM parity) |
| A4 | 2026-12-09 | T4 | test-conflict: `test_library_needs.py` copies only `<lib>.b/.h`, so `bdio.b`'s parts are missing | accepted: C31 parts belong to the module; only the copying changes. Third block-driven amendment without a 3b round: the owner lifted the limit for this run | T4 Tests to modify (Amended in A4) |
| A3 | 2026-12-09 | owner (session) | logical part names and cuts instead of `p<N>` | accepted (owner instruction) | D-4, T4 goal + Amended in A3, T5 goal |
| A2 | 2026-12-09 | T4 | test-conflict: `bc_tok_corpus_tests.py :: test_sources_round_trip` asserts every non-main FILE is `.H` and `respell` treats only the main file as main origins; the split `bdio.b` carries part FILEs `BDIOP1.B`/`BDIOP2.B` | accepted: C31 deliberately makes a part a main-module file, so both assertions are wrong by design | T4 Tests to modify (Amended in A2) |
| A1 | 2026-12-09 | /grind | wrong-fact: D-3 said BASM already pastes includes | accepted: BASM allows only header lines in an include; BASM parity left to the owner (asked in session) | D-3 rationale |
