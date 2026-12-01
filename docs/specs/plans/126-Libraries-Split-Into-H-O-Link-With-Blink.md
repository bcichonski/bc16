# Libraries Split Into .h + .o; Every Disc Program and BDOS.SYS Linked With blink.py — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: Since #121 `bc --obj` writes BOF v1 objects and since #117 `blink.py` links them, but nothing in the build
    uses them: `buildos`/`buildtools`/`buildapps`/`buildasm` compile every program flat (`./bcc`: `bc` → `.basm` →
    `bc81asmc --btap`), `makedisc` converts the `.btap` files to `.sectors`, and the manifests put those on the discs.
    In object mode an `#include`d `.b` library is pasted as a **module-private copy** (#121 plan D3a, decision C13), so
    two modules that include `std.b` each carry their own copy. The libraries also don't compile on their own: most rely
    on the program including their dependencies first (`strings.b` uses `TRUE` from `std.h`, `bdostools.b` calls
    `strnposc`, `bdio.b` calls `peek8`/`puts`, the bcc64 modules call `bdio_*` and `memcpy`).
*   **Goal** (issue #126 + the 2026-11-30 owner amendment, "option B"): libraries are their own objects. With `--obj`,
    `#include X.b` reads only `X.h` and adds an implicit `#link X`; `X.o` is built once by `bc --obj X.b`; every disc
    program and `BDOS.SYS` is built as `bc --obj` + `blink.py`; sizes are recorded and compared with the sizes after #16;
    the docs describe the new pipeline.
*   **In scope**: the object-mode include rule in `bc.py`; the library sources made standalone (dependency lines, a new
    `bdio.h`); build scripts, disc manifests, `.gitignore`; `blink.py --map` and `check_memory_map.py` for linked maps;
    `code_size.py` measuring the linked images; docs, `CLAUDE.md`s and design decisions.
*   **Out of scope**: removing flat mode (`./bcc` stays for `debug`, `fddtest`, `src/bc/code/*` and the e2e probe
    programs); `asm "…"` removal (#127); BLINK on the BC64 (#105); changing the shell's search path (#128); the
    roadmap status table (updated by the separate status/cleanup PRs).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc/bc.py` (preprocessor), `src/bdos/*.b`/`*.h` libraries, `src/bcc64/{rdr,pre,bofw,basmi}.b`,
    `src/blink.py`, the build scripts in `src/`, `src/*.bddmanifest`, `scripts/check_memory_map.py`,
    `scripts/code_size.py`, `src/tests/e2e_areas.py`, docs.
*   **New patterns**: object-mode `#include X.b` → `X.h` + `#link X`; a library source names its dependencies itself
    (`#include Y.h` + `#link Y`); a new build script `src/bcl` (compile with `--obj` and link with blink).
*   **Infrastructure changes**: none (CI workflow unchanged; build outputs `*.prg` become ignored).
*   **End-state observable behaviour**: the discs hold blink-linked `.prg` images; every program behaves exactly as
    before (the e2e suite passes; the only visible difference is that each image is 6 bytes shorter, so CHA.PRG drops
    from 43 to 42 sectors and the files after it move by one sector).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `bc` compiler (`src/bc`) | repo owner (bcichonski) |
| bdos libraries and programs (`src/bdos`) | repo owner |
| BC64 toolchain programs (`src/bcc64`) | repo owner |
| `blink.py`, build scripts, `scripts/` | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  subgraph lib[library X, built once]
    XB[X.b] -->|bc --obj| XO[X.o]
    XA[Xa.basm] -->|bc81asmc --obj| XAO[Xa.o]
    XH[X.h]
  end
  RT[bc/runtime.basm] -->|bc81asmc --obj| RTO[runtime.o]
  P[prog.b] -->|"bc --obj: #include X.b -> X.h + #link X"| PO[prog.o]
  XH -.declarations.-> P
  PO -->|blink.py| PRG[prog.prg]
  RTO --> PRG
  XO --> PRG
  XAO --> PRG
  PRG -->|ftool mkdisc| BDD[os.bdd / utils.bdd / asm.bdd]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B as buildos
  participant T as buildtools/buildapps/buildasm
  participant M as makedisc
  B->>B: bc81asmc --obj runtime.basm, every Xa.basm
  B->>B: bc --obj every library X.b (X.o)
  B->>B: bcl bdos (bc --obj bdos.b, blink bdos --map) -> bdos.prg
  T->>T: bcl ls, cp, ..., calc (-> X.prg, X.map)
  T->>T: buildasm: stage, bc --obj rdr/pre/bofw/basmi, bcl basm, basm2
  M->>M: boot.btap -> boot.sector; ftool mkdisc with the .prg files
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `bdioh` | Issue table: "`bdioh.b` → `bdioh.h`, same content" (written when `bdioh.b` was defines only) | Live code: `bdioh.b` has two functions (`bdio_tracksector_add`, `bdio_printexecres`); `bdioh.h` already holds the defines and both prototypes | `bdioh` is not a pure header any more | `bdioh.b` is a library like the others (`bdioh.o`); `bdioh.h` is unchanged. **Deviation from the issue table, flagged in the PR** (D6) |
| Where a library's `#link`s live | Amendment: "the `.h` carries the `#link` of the libraries it needs" | BASM (PRE) reads `stdio.h` and `bdioh.h` on the machine and the BASM e2e copies only those files; a header that gains `#include`/`#link` lines breaks those tests and the machine reading | A dependency line in a header read by BASM is not safe | Dependencies are named in the **library source** `X.b` (`#include Y.h` + `#link Y`); blink follows `de` records transitively, so `X.o`'s NEEDs suffice. `bdosh.h` is the one header that includes others (D4). **Deviation from the amendment's wording, flagged in the PR** |
| #121's two-module e2e test | Amendment AC: "#121's two-module e2e test still passes" | The rule itself: the test's modules include `std.b`/`stdio.b`, so the link now needs `std.o`/`stdio.o`, which the test does not build | The test cannot pass with its setup unchanged | The test's **setup** builds the library objects; its program text, link and assertions stay. Listed in T1's `Tests to modify`; **flagged in the PR** |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` (`preprocess`, `main`, `compile`) | Reads `#include`/`#link`; knows `--obj` only after preprocessing today | Change: object-mode include rule |
| `src/bc/bc_ast.py` (`Context.object_basm`, `main_functions`) | Declarations, `.global`/`.extern` of an object module | Reference (D3a logic stays for bodies from an included non-`.b` file) |
| `src/bdos/{strings,stdmem,bdostools,bdosargs,bdosh,random,bdio}.b` | Libraries that rely on the program's include order | Change: dependency lines |
| `src/bdos/bdio.h` | Does not exist; `bdos.b` includes `bdio.b` | New: prototypes of `bdio.b`'s functions |
| `src/bdos/bdosh.h` | Prototypes of the bdosh wrappers | Unchanged (A2) |
| `src/bcc64/{rdr,pre,bofw,basmi}.b` | bcc64 libraries relying on include order | Change: dependency lines |
| `src/blink.py` | The linker; writes `NAME.prg`, no map | Change: `--map FILE` |
| `src/buildos`, `buildtools`, `buildapps`, `buildasm`, `makedisc`, new `src/bcl` | The build | Change / New |
| `src/disc.bddmanifest`, `src/utils.bddmanifest`, `src/asm.bddmanifest` | Disc contents | Change: `.prg` sources |
| `.gitignore`, `.gitattributes` | Ignored outputs; LF scripts | Change: `*.prg`; `src/bcl` LF |
| `scripts/check_memory_map.py` | G2 check on the built maps; bdos checked through `sys_codeend` | Change: accept a linked map |
| `scripts/code_size.py`, `src/bc/code_size.csv` | Size metrics (flat compile) | Change: `prg/…` ids for the linked images; new rows |
| `src/tests/e2e_areas.py` | Which paths trigger which e2e areas | Change: new/now-shared build paths |
| `docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `docs/specs/memory/design-decisions.md` | Pipeline and library docs, decisions C13/G17 | Change; new decision D14 |

### 2.4 Key Algorithms & Behaviour

**Object-mode include rule (`bc --obj` only).** When the preprocessor meets `#include NAME.b` (at any depth, i.e. in the
main file or in a header it includes):
*   it reads `NAME.h` from the folder the `.b` would have been read from, instead of `NAME.b`;
*   it adds `NAME` to the `#link` list (first-seen order, no repeats, interleaved with explicit `#link` lines in the order
    met), so the object gets a `de NAME` record;
*   `NAME.h` missing is an error: `object mode: #include NAME.b needs NAME.h`, exit 1, no `.o` (D2);
*   `#include` of anything else (`X.h`) is textual, as today. The main file itself is never rewritten, so `bc --obj X.b`
    compiles the library's bodies and exports every function defined in it (they are main-file functions);
*   flat mode is untouched: `#include X.b` still pastes the body.

Consequences: no library function is ever compiled into a program module; every library function exists once, in
`X.o`, and blink's mark phase keeps only the reached sections, so the image holds one copy. Repeated prototypes and
identical repeated `#define`s are already accepted by `bc` (verified: `#include std.b` followed by `#include std.h`
compiles in both modes, and a prototype after a body does not turn the function into an extern).

**Libraries name their dependencies.** Each library `X.b` starts with `#include X.h` (test_bcc64_headers pins this for
bcc64), then `#include Y.h` for every library header whose prototypes or defines it uses and `#link Y` for every library
whose functions it calls. In flat mode the `#link Y` lines have no effect (no `Y.basm` module exists for a library
name; C14) and the repeated header lines are harmless, so flat programs keep including the `.b` files in order as today.
In object mode `X.o` carries `de Y`, and blink loads the whole closure from the program's `de` records.

**Trial (done while planning, scratch copy, not committed)** — with the rule above, the dependency lines below and a
`bdio.h` holding the prototypes of `bdio.b`'s functions, every library compiled alone and every disc program linked:

| Library | Needed (trial) |
| :--- | :--- |
| `strings.b`, `stdmem.b`, `bdosh.b` | `std.h`; `#link std` |
| `bdostools.b` | `std.h`, `strings.h`, `bdioh.h`; `#link std`, `#link strings` |
| `bdosargs.b` | `std.h`, `strings.h`, `bdosh.h`, `bdostools.h`; links of the same four |
| `random.b` | `bdosh.h`; `#link bdosh` |
| `bdio.b` | `bdio.h` (new), `std.h`, `strings.h`, `stdio.h`; links `std`, `strings`, `stdio` |
| `rdr.b`, `bofw.b`, `basmi.b` (bcc64) | `std.h`, `bdosh.h`, `strings.h`; their links |
| `pre.b` (bcc64) | as above plus `rdr.h`; `#link rdr` |
| `bdosh.h` | `#include bdioh.h` and `#include stdio.h` at its top (D4) |

The implementing agent derives the exact minimal set again (a `#link` that is not needed only costs a NEED record).

Trial sizes, flat `.btap` codelen → blink image: ls 5151→5145, cp 5820→5814, format 8687→8681, rm 6490→6484,
cha 5379→5373, cat 6180→6174, helloworld 514→508, texted 12875→12869, theodore 2407→2401, calc 3948→3942,
BDOS.SYS 18114→18108, basm 32377→32371, basm2 28751→28745 (every image 6 bytes shorter; BASM keeps its 263+6 bytes of
slack). The trial disc booted the linked BDOS.SYS and ran `ls -a`, `hellowrd`, `cp`, `cat -c`, `rm` and `calc` from B
with the usual output.

**Build.** `buildos`: assemble `runtime.basm` and every `*a.basm` module with `--obj` (as today), then `bc --obj` every
bdos library (`std stdio strings stdmem bdostools bdosargs bdosh bdioh bdio random`), then `bcl bdos`. `bcl path/name`
= `bc --obj path/name.b` then `blink.py path/name --map path/name.map` (writes `name.prg` and `name.map` beside the
source; exit non-zero on either failure). `buildtools`/`buildapps`: `bcl` per program. `buildasm`: stage as today plus
the bdos library objects (`bdos/*.o`, built by `buildos`), `bc --obj` the bcc64 libraries and `bc81asmc --obj` the two
bcc64 modules in the staging folder, then `bcl` `basm` and `basm2`. blink finds library objects in the main object's
folder and `runtime.o` in its default library folder (`src/bc/`), so no `--lib` is needed. `makedisc`: only the boot
sector is still converted with `btap2bin`; the manifests name `bdos/X.prg` (`BDOS.SYS` → `bdos/bdos.prg`,
`BASM.PRG` → `build/asm/basm.prg`).

**Linked map (`blink.py --map FILE`).** Same text format as `bc81asmc --map` (`bc81asmc_listing.py`): a first comment
line naming the tool and the module, `; org 0xHHHH end 0xHHHH` (org = `#code`, end = `__end`), then one
`0xHHHH label NAME` line per global symbol of the link (including `__end` and, when defined, `__heap`), sorted by
address then name. Written only on a clean link, like the `.prg`. `check_memory_map.py` checks a linked `bdos.map`
by `__end < 0x5d00` when it has no `sys_codeend` (a flat map keeps the `sys_codeend` check, so its existing tests hold).

**Sizes (AC-2).** `code_size.py` keeps measuring every program flat as today and additionally measures each
disc program as the build links it, under ids `prg/<stem>` (from the `.prg` sources the three manifests name):
`start` = `#code`, `bytes` = image length, `basm_sha` = the first 12 hex digits of the SHA-256 of the image (the column
keeps its name; the docstring says what it holds for `prg/` rows). The linked images are built in the temp copy by the
real build scripts (`buildos`, `buildtools`, `buildapps`), never in the repo tree. A root without the manifests (the
unit tests' temp roots) has no `prg/` ids. The new rows are recorded with `--record`. The comparison with the sizes after
#16 (the CSV rows of 2026-11-24, the #16 merge day) goes into the implementation report and the PR as a table:
program, after #16, flat now, linked now.

**No-data / error behaviour.** Missing `X.h` → compile error, no object. Missing `X.o` at link time → blink's existing
`module X not found (x.o, needed by module Y)` error, nothing written. A link that exceeds `#heap`/`#codelimit`/32,640 B
→ blink's existing errors; the build script stops (`check_exit_code`).

---

## 3. Key Decisions & Assumptions

*   **D1 (rule)**: object-mode `#include X.b` → `X.h` + implicit `#link X`, as the amendment states; flat mode unchanged.
*   **D2 (error over fallback)**: a missing `X.h` is an error, not a fallback to pasting the body. Two meanings of one
    line depending on whether a file exists would be hidden state (the owner's "explicit over hidden" rule); every
    library in the repo has its `.h` (plus the new `bdio.h`). This makes #121's D3a-based unit tests that include a
    headerless `lib.b` wrong by design (listed in T1).
*   **D3 (dependencies in the library source)**: a library names its dependencies in `X.b` (`#include Y.h` + `#link Y`),
    not in `X.h`. Reason: blink follows NEED records transitively, so the program needs only `#link X`; headers stay
    declaration-only, which BASM (PRE) relies on for `stdio.h`/`bdioh.h`. Deviates from the amendment's wording "the
    `.h` carries the `#link`" — flagged in the PR.
*   **D4 (programs declare what they use; revised in A2)**: in flat mode `#include bdosh.b` gives a program the bdioh
    defines/functions and the stdio functions (`bdosh.b` → `bdioh.b` → `stdio.b`); the tools rely on that (`printf`,
    `BDIO_*`, `bdio_printexecres`). In object mode the program sees only `bdosh.h`. ~~`bdosh.h` includes `bdioh.h` and
    `stdio.h`~~ — wrong: BASM reads `bdosh.h` (`bdosha.basm` includes it, BASM library e2e lib_5), so headers stay
    non-nesting. Instead every disc program (and any library) that uses bdioh or stdio declarations adds
    `#include bdioh.h` / `#include stdio.h` itself, after its `.b` includes (harmless repeats in flat mode). Linking needs
    no change: `bdosh.o` NEEDs `bdioh` and `bdioh.o` NEEDs `stdio`. `bdosh.h` is unchanged.
*   **D5 (`bdio.h`)**: new header with the prototypes of `bdio.b`'s functions (no defines: the bdio defines stay in
    `bdioh.h`; test_bcc64_headers forbids a define in two headers). `bdos.b` keeps `#include bdio.b`. *(A1)* `bdio` is
    added to `_SHARED_BDOS_LIBS` in `src/tests/e2e_areas.py`, so `bdio.b` and `bdio.h` both trigger every e2e area (the
    rule #114 pins for every `src/bdos/*.h`); `bdio.b` leaves the (bdos, compiler, bcc64) rule. Every booted e2e test runs
    BDOS.SYS, so running all areas on a bdio change is the conservative choice.
*   **D6 (`bdioh` is a library)**: see the Source Conflict Log; `bdioh.o` is built like the other libraries.
*   **D7 (flat mode stays)**: `./bcc` and flat `bc` stay for the programs outside the pipeline (`debug`, `fddtest`,
    `src/bc/code/*`) and the e2e probe programs. Flat output of every program must stay byte-identical in size
    (`code_size.py --check`: no size change; a "code changed, same size" from shifted label numbers is fine and recorded).
*   **D8 (manifests name `.prg`)**: the discs take blink's `.prg` directly; `makedisc` no longer converts program
    `.btap` files. The two e2e tests that read `bdos/calc.sectors`/`bdos/theodore.sectors` for a sector count switch to
    the `.prg` (listed in T3b).
*   **D9 (blink map)**: `blink.py --map FILE` in the `bc81asmc --map` format, so `check_memory_map.py` (G2) keeps working on
    a built tree. Recorded in G17.
*   **D10 (decisions)**: C13 is amended in place (AC: "decision C13 describes `#include X.b` → `X.h` + `#link X`");
    the library layout (D3–D6, D8, the build) is a new decision **D14**; blink's map goes into G17. Check
    `origin/master`'s last ids right before the PR (parallel stories collide on ids).
*   **Assumption A1**: "the e2e suite passes after reviewed golden updates" — goldens are masked (`DISC_MASKS`), so the
    one-sector shift after CHA.PRG is expected to change no golden; `test_e2e_disc` derives positions from `plan_disc()`.
    Any golden that does change must be regenerated with `--update-golden` and the diff reviewed and explained in the PR.
    Low stakes: verified by the full suite.
*   **Assumption A2**: `.o`, `.obj.basm`, `.map` are already ignored; only `*.prg` must be added. Verified in `.gitignore`.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Missing `X.h` in object mode | error `object mode: #include NAME.b needs NAME.h`, exit 1, no `.o` | D2 | `bc.py` |
| Implicit link name | the `.b` file stem, as written in the `#include` line | amendment | `bc.py` |
| Build script name | `src/bcl` (LF, 100755) | short, mirrors `bcc` | `src/` |
| Disc sources | `bdos/<name>.prg`, `build/asm/basm.prg`, `build/asm/basm2.prg`, BDOS.SYS `bdos/bdos.prg` | D8 | manifests |
| Linked-size ids | `prg/<stem>` | AC-2 | `code_size.py`, CSV |
| Library list (bdos) | `std stdio strings stdmem bdostools bdosargs bdosh bdioh bdio random` | every `.b` without `main` that a disc program reaches | `buildos` |
| Library list (bcc64) | `rdr pre bofw basmi` | same | `buildasm` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Object-mode include rule in `bc` | — | `Medium` |
| `T2` | blink `--map` and a linked `bdos.map` in `check_memory_map.py` | — | `Medium` |
| `T3` | Libraries compile on their own | `T1` | `Medium` |
| `T4` | Build every disc program and BDOS.SYS through blink | `T1`, `T2`, `T3` | `High` |
| `T5` | Linked sizes recorded and compared | `T4` | `Medium` |
| `T6` | Docs and design decisions | `T4` | `Medium` |

Common rules for every task (repeat them in each agent prompt): run the commands named in the DoD and do not return
`Done` without their output; tests stay silent (G11); add imports on new lines (test-guard counts an edited import line
as a change); never `git stash`/`checkout`/`restore`; never `git add -A` (coding agents write `.claude/agent-memory/`);
build-using tasks must not overlap in this worktree.

### T1 — Object-mode include rule in `bc`

*   **Goal**: with `--obj`, `#include X.b` reads `X.h` and adds `#link X`; no library body is compiled into a module.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc/bc.py` (`preprocess` needs to know the mode; keep existing callers working, e.g. an optional
    argument defaulting to flat), `src/bc/tests/bc_obj_tests.py`, `src/tests/test_e2e_bc_obj.py`,
    `src/tests/test_bdos_modules.py`, decision C13 for the rule's wording.
*   **Definition of Done**:
    *   the rule of §2.4 holds at any include depth; `#link` order is first-seen, no repeats; missing `X.h` gives the D2
        error with exit 1 and no `.o`;
    *   flat mode output is unchanged (bc unit suite green);
    *   the AC-added-1 behaviour is shown: a program and a `#link`ed module that both `#include std.b` link into an
        image with exactly one copy of each library function they reach (e.g. by counting kept sections in blink's
        `Link`, or `F_` names in the map once T2 exists — use the `Link` object here);
    *   #121's two-module e2e test passes with its setup building the library objects it now needs
        (`std.o`, `stdio.o`); its program text, link and assertions unchanged;
    *   `python3 run_tests.py --group unit < /dev/null` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` pass (exit 0).
*   **Tests expected**: compiler unit tests (new file under `src/bc/tests/`) for: `.b` include → extern prototypes +
    NEED; nested include from a header; repeated include → one NEED; explicit `#link` and implicit ones ordered;
    missing `.h` error; flat mode still pastes; a library compiled as the main file exports its functions. One unit
    test for the one-copy link (temp folder, real tools).
*   **Tests to modify**:
    *   `src/bc/tests/bc_obj_tests.py` :: fixture `LIB`/`build_main` and every test that writes `lib.b` without a `lib.h`
        (`test_writes_obj_basm_and_object_named_after_the_source`, `test_one_section_per_function_with_a_body_in_source_order`,
        `test_main_file_functions_are_global_included_ones_are_not`, `test_prototype_without_body_is_extern_prototype_with_body_is_not`,
        `test_referenced_runtime_labels_are_extern`, `test_declarations_come_before_the_first_section`,
        `test_strings_are_in_their_functions_section_after_the_code`, `test_stub_and_cells_head_main_section_with_heap_symbol`,
        `test_module_without_main_has_no_stub_or_cells`, `test_module_without_main_and_without_heap_compiles`,
        `test_output_is_identical_across_runs`, `test_helloworld_object_links_with_blink`,
        `test_two_modules_including_the_same_library_link_without_duplicate_symbols`) — the fixture gains a `lib.h`
        (and the link tests build `lib.o` / the library objects); `test_one_section_per_function…` no longer expects
        `F_libtwice`/`F_libunused` sections in `prog`, `test_main_file_functions_are_global_included_ones_are_not`
        becomes "included library functions are not in the module, they are `.extern`", and the two-module test
        no longer expects `F_libtwice` in `other`'s sections — amendment AC-added-1 / D1 / D2 replace #121's D3a.
        Every other assertion stays.
    *   `src/tests/test_e2e_bc_obj.py` :: `test_helloworld_and_two_module_program_run_from_shell` — setup only: also copy
        and `bc --obj` the libraries the programs include (`std.b`, `stdio.b`) — amendment rule D1; markers unchanged.
    *   `src/tests/test_bdos_modules.py` :: `test_object_program_using_module_routines_links_without_unresolved_symbols` —
        setup only: also `bc --obj` the four libraries `PROGRAM` includes (and what they need) before linking — D1.

### T2 — blink `--map` and a linked `bdos.map` in `check_memory_map.py`

*   **Goal**: blink can write a symbol map in the `bc81asmc --map` format; the G2 check accepts a linked `bdos.map`.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/blink.py` (`main`, `write_output`, `Link.symbols`), `src/bc81asmc/bc81asmc_listing.py` (format and
    `read_map`), `scripts/check_memory_map.py`, `src/tests/test_blink.py`, `scripts/tests/test_check_memory_map.py`,
    decision G17.
*   **Definition of Done**: `blink.py NAME --map FILE` writes the map of §2.4 only on a clean link (no file on error, an old
    one left as it was, like the `.prg`); the map parses with `check_memory_map.read_map` and with
    `bc81asmc_listing.read_map`; `check_memory_map.py` checks a linked `bdos.map` (no `sys_codeend`) by `__end < 0x5d00`
    and reports a violation naming `__end`; flat maps are checked exactly as before;
    `python3 run_tests.py --group unit < /dev/null` passes. No pipeline build in this task (T1 may run in parallel).
*   **Tests expected**: unit tests in `src/tests/test_blink.py` (map content: header org/end, every global incl. `__end`,
    sorted; no map on error; CLI flag) and in `scripts/tests/test_check_memory_map.py` (linked bdos map passes;
    `__end` at/over the limit fails).
*   **Tests to modify**: None.

### T3 — Libraries compile on their own

*   **Amended in**: A2
*   **Goal**: every library (`std stdio strings stdmem bdostools bdosargs bdosh bdioh bdio random`, bcc64 `rdr pre bofw
    basmi`) compiles alone with `bc --obj X.b`, and every disc program compiles with `bc --obj` and links with blink.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: §2.4 trial table; `src/bdos/*.b`, `src/bdos/bdosh.h`, new `src/bdos/bdio.h`, `src/bcc64/*.b`;
    `src/tests/test_bcc64_headers.py` (first line `#include X.h`; no define in two headers; no clash with bdos
    names); BASM line limit (80 chars) for any `.h`/`.basm` BASM reads; keep each file's line endings.
*   **Definition of Done**:
    *   each library: `#include X.h` first, then its dependency lines (D3); `bdosh.h` per D4; `bdio.h` per D5 with
        a short header comment;
    *   in a scratch copy of `src/` (never the repo tree): every library compiles with `bc --obj`, every disc program
        (`bdos ls cp format rm cha cat helloworld texted theodore calc`, `basm basm2` staged like `buildasm`) compiles with
        `bc --obj` and links with `blink.py`; the bcc64 usage comments ("Include after …") are updated where they now
        mislead; *(A2)* `bdosh.h` stays as on master and each disc program declares the bdioh/stdio names it uses
        through `#include bdioh.h` / `#include stdio.h` (D4);
    *   flat mode: `python3 scripts/code_size.py --check` shows **no size change** for any program (a same-size code
        change is allowed); then `python3 scripts/code_size.py --record` (drop any earlier rows of this branch first);
    *   `python3 run_tests.py --group unit < /dev/null` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` pass.
*   **Tests expected**: a unit test (in `src/tests/`) that compiles each library alone with `bc --obj` in a temp folder
    and checks each object's NEED records include the libraries it calls (derived, not a hand list where avoidable).
*   **Tests to modify**: None.

### T4 — Build every disc program and BDOS.SYS through blink

*   **Goal**: the build scripts make every disc program and `BDOS.SYS` with `bc --obj` + `blink.py`, and the discs hold the
    `.prg` images (AC-1).
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `High`
*   **Pointers**: §2.4 "Build"; `src/buildos`, `buildtools`, `buildapps`, `buildasm`, `makedisc`, new `src/bcl`; the three
    manifests; `.gitignore` (`*.prg`), `.gitattributes` (`src/bcl text eol=lf`; set the mode with
    `git update-index --chmod=+x`); `run_tests.py` (build command, built outputs, disc-source hint);
    `src/tests/e2e_areas.py` (`src/bcl`, `src/blink.py`, `src/bof.py`, `src/bdos/bdio.h` and every new shared path in the
    right rule; `bdio.h` beside `bdio.b`); `src/tests/test_e2e_calc.py`, `test_e2e_theodore.py`;
    `.github/workflows/release.yml` (runs `makedisc` first — check it still holds).
*   **Definition of Done**:
    *   `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` builds from a clean tree (`git clean -xfd src`
        in a scratch copy, not the worktree) and every disc file comes from a `.prg`; no `.btap` of a disc program is
        built any more; `bdos/*.map` are blink maps and `python3 scripts/check_memory_map.py` passes on the built tree;
    *   after the build and the full suite, `git status --porcelain` is empty except the intended source changes (CI's
        e2e guard);
    *   the full suite passes: `python3 run_tests.py < /dev/null` (exit 0); any golden that changes is regenerated with
        `--update-golden`, its diff reviewed, and explained in the report;
    *   `debug.b`, `fddtest.b` and a `src/bc/code/*.b` still build with `./bcc` (flat).
*   **Tests expected**: e2e behaviour is covered by the existing suite. Add one unit test that every program source a
    manifest names is a `.prg` and that each comes from a `.b` with `main` (or `bdos.b`) — the manifests are build
    config, not docs. Extend `src/tests/test_areas.py` only by adding cases for the new trigger paths.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` — area-trigger config (not a test): the new and now-shared build paths (`src/bcl`,
        `src/blink.py`, `src/bof.py`) — AC-1 build change.
    *   `src/tests/test_e2e_calc.py` :: module constant `SECTORS` (used by the catalog-length test) — `bdos/calc.sectors`
        → `bdos/calc.prg`: the build no longer writes `.sectors` for programs (D8, AC-1).
    *   `src/tests/test_e2e_theodore.py` :: module constant `SECTORS` — same change, same reason.

### T5 — Linked sizes recorded and compared (AC-2)

*   **Goal**: `code_size.py` measures every disc program as linked (`prg/<stem>`), the rows are recorded, and the
    comparison with the sizes after #16 is reported.
*   **Depends on**: `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/code_size.py` (discovery, temp-copy build, report, `--check`/`--record`), `src/bc/code_size.csv`,
    `scripts/tests/test_code_size.py`, §2.4 "Sizes".
*   **Definition of Done**: `python3 scripts/code_size.py` lists the `prg/` ids with the image size; `--record` appends
    their rows (and any flat rows still pending), after which `--check` exits 0; the CSV gains only appended rows;
    nothing is written into the repo tree while measuring; the report returned by the agent holds the table
    program | after #16 (CSV row of 2026-11-24, or the first row after it when a program had none that day) |
    flat now | linked now | linked − after #16; `python3 run_tests.py --group unit < /dev/null` passes.
*   **Tests expected**: unit tests in `scripts/tests/test_code_size.py` for `prg/` discovery from manifests (none without
    manifests), the image-hash/size measurement on a tiny linked program, and record/check of a `prg/` row.
*   **Tests to modify**: None.

### T6 — Docs and design decisions (AC-3)

*   **Goal**: the docs describe the new pipeline and the object-mode include rule.
*   **Depends on**: `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `CLAUDE.md` (pipeline diagram, build bullets, test commands mentioning outputs), `docs/03-compiler.md`
    (object mode: the include rule; the pipeline), `docs/05-bdos.md` (libraries as `.h`+`.b`(+`a.basm`) → `.o`,
    dependency lines, how programs are built and put on the discs), `docs/06-bcc64.md` and `src/bcc64/CLAUDE.md`
    (`buildasm`), `src/bdos/CLAUDE.md`, `docs/02-assembler.md`/blink docs if they describe blink's CLI, and
    `docs/specs/memory/design-decisions.md`: C13 amended in place (title, usage, trade-offs: no more private copies),
    new **D15** (renumbered: #128 took D14 in open PR #202) (library layout and build: D3–D6, D8), G17 (the `--map` file).
*   **Definition of Done**: every statement matches the code (commands copied from the scripts); no doc says programs
    are built with `bcc` or that `.sectors` go on the discs; C13 no longer says "private library copies"; D14 exists; no
    edits to unrelated decisions; markdown links resolve.
*   **Tests expected**: none (docs only; never add tests that parse docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — exit 0; the manifests take `.prg` files.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null` — exit 0.
*   **Full suite (once, before the PR)**: `python3 run_tests.py < /dev/null` — exit 0; `git status` clean afterwards
    except the intended changes.
*   **Checks**: `python3 scripts/check_memory_map.py` — OK; `python3 scripts/code_size.py --check` — exit 0 after
    `--record`; flat program sizes unchanged.
*   **Observable behaviour**: on the built discs, BDOS.SYS boots, every tool and app runs as before (the e2e suite);
    `ls -a` shows each program 6 bytes smaller (CHA.PRG 42 sectors).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1/A2 are low-stakes, verified by the suite / `.gitignore`; no OQ needed |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | D1–D10 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | no toggles / no cloud infra |

**Self-review note**: the approach was proven by a trial in a scratch copy (rule patch + dependency lines + `bdio.h`):
every library compiled alone, every disc program and BDOS.SYS linked 6 bytes smaller and ran. Three points deviate from
the issue's wording and must be flagged in the PR: dependencies live in `X.b` not `X.h` (D3), `bdioh` is a library (D6),
and #121's two-module e2e test needs its setup to build the library objects. Take care with the build scripts' order
(`buildasm` needs `bdos/*.o` from `buildos`), with parallel stories taking decision ids, and with the BASM 80-character
line limit for any header BASM reads (`bdosh.h` is not one of them).

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | test-conflict: `bc81asmc_bdos_headers_tests::test_every_header_is_accepted_without_diagnostics` copies only the header under test; `bdosh.h` now includes `bdioh.h`/`stdio.h` (D4) | Accepted — D4 deliberately makes a header include others; the test's intent (every header accepted with no diagnostics) is kept, only its setup copies the sibling headers | T3 `Tests to modify` gains that test (setup only) |
| A1 | contradiction: new `bdio.h` vs `test_bdos_headers::test_header_area_rule_matches_b_rule` (X.h ≡ X.b areas, and ALL) | Accepted — the plan did not classify `bdio.h`; resolved in code, not by weakening the test: `bdio` joins `_SHARED_BDOS_LIBS` (both files → ALL areas) | D5 extended; T3 DoD gains the `e2e_areas.py` change |
| A2 | wrong-fact: D4 claimed BASM does not read `bdosh.h`; `bdosha.basm` includes it and `test_e2e_basm_lib_5` breaks when `bdosh.h` includes other headers | Accepted — verified in `bdosha.basm`. Changing the e2e test was rejected as a fix (a define-table risk, and the real problem is the nesting header). D4 revised: headers stay non-nesting, programs include `bdioh.h`/`stdio.h` themselves | D4 rewritten; T3 DoD and `Tests to modify` updated (A1's header-test change withdrawn and reverted); trial table row for `bdosh.h` updated |
| A2 (note) | test-guard counts `src/tests/e2e_areas.py` (area config) as a test file | Bookkeeping — the edits were already required by D5 (A1) and T4's pointers | `e2e_areas.py` listed in T3 and T4 `Tests to modify` |
