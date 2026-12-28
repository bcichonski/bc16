# Area map and module selection (#319 T4)

`src/tests/e2e_areas.py` now selects e2e **modules** for a changed path (plan §2.4.4). Before, it selected whole areas.
Areas are still the grouping for `--area`, CI and `HAPPY` coverage. The areas of a path are now the areas of the
modules it selects. A global path, an unknown path and an unmapped e2e module still give every area.

*   Every e2e module has a declaration in `MODULE_USES`: the programs it runs, the discs it inspects, the data pins it
    reads, the sources it builds itself, whether it boots bdos, or "every source". The unit tests in `test_areas.py`
    (`DeclarationTests`) fail for a module without a declaration and for a declared program, disc, build source or pin
    that does not exist.
*   The source closure (§2.4.5) is computed from the sources each time the map selects: `#include X.h` is textual,
    `#include X.b` links X (or pastes the part X.b when there is no X.h), and `#link X` follows X.b or X.basm. A disc's
    contents are the closures of the files its manifest builds onto it.
*   Helper bug of §2.4.1, fixed: a changed `src/tests` helper selects every e2e module that imports it, directly or
    through other files. Launcher scripts named as `"X.py"` count too. Before, a helper selected nothing. Imports relative to
    the tests package (`from . import X`, `from .X import Y`) count, and a deleted helper or launcher still selects the
    files that name it (a file that dropped the reference is a changed path itself).
*   New CLI: `e2e_areas.py modules --paths P…` (or `--base/--head`) prints the selected modules as JSON. `changed`
    keeps its output format; it prints the areas of the selected modules.

Conservative readings in the declarations: a bdos shell module declares the system and utilities discs it mounts as
inspected, because `ls`, free counts and catalog checks read them. The BLINK modules declare `bcc.bdd`, whose objects
they link. In #319 the experiment A module declared every source. #301 retired the separate build.
Its successor `test_e2e_bc8186_exec` runs on the normal discs and declares `builds=_SHELL_LIBS`.
The selection counts and examples below describe the #319 snapshot.

## Area review (`MODULE_AREA`)

The area of a module is the doc page of what it exercises.

| Module | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `src/tests/test_e2e_web.py` | `wrong-area` | `reclassify` (bdos → emulator) | It tests `WebMachine`, the web console of the emulator (`src/bc64/bc64_web.py`, `docs/01-emulator.md`). bdos only supplies the session. |
| `src/tests/test_e2e_upchar_z.py` | `wrong-area` | `reclassify` (bdos → bcos) | It tests the bcOS `upchar` call (issue 232, `docs/04-bcos.md`). bdos only supplies the shell that types the names. |

Kept on purpose: `test_e2e_bcc_disc` and `test_e2e_bcc_work` stay in `bdos` (D-17: the compiler disc is a
`docs/05-bdos.md` topic). They are declared as `bcc.bdd` inspectors, so a `src/bcc64` tool source selects them too. Its
areas are `bcc64` and `bdos`, plus `compiler` through the former experiment A build. They are
never the global set. The fixture modules of D-18 keep their areas.

## Sample changes (D-7): before and after

"Before" is the area selection on `5308883` (every module of the selected areas). "After" is the module selection of
this task. 116 e2e modules in total.

| Changed path | Before: areas / modules | After: areas / modules |
| :--- | :--- | :--- |
| `src/bdos/random.b` | all six / 116 | bcc64, bdos, compiler / 28 |
| `src/bcc64/blink.b` | bcc64 / 68 | bcc64, bdos, compiler / 14 |
| `src/tests/e2e_basm_lib.py` | none / 0 (the helper bug) | bcc64 / 7 |

*   `random.b` selects the theodore and random modules, `test_e2e_bdos_fatal` (its bdio-service program includes it), the BCC, BCC2 and BCC3 corpus modules that compile it, the
    inspectors of `bcc.bdd` (BLINK modules, `test_e2e_bcc_disc`, `test_e2e_bcc_work`) and of `utils.bdd` (THEODORE.PRG is
    on it), and the former experiment A build. It does not select `test_e2e_bcos`, `test_e2e_basm_lib_1` or `test_e2e_bdos`.
*   `blink.b` selects the BLINK modules, the BC64 link modules (`test_e2e_bcc64_bcc3_link_*`, `_session`), the
    `bcc.bdd` inspectors and the former experiment A build. It does not select the BCC corpus, the BASM modules (also not
    `test_e2e_basm_workflow`, which links with the host `src/blink.py`) or the bdos shell modules.
*   `e2e_basm_lib.py` selects `test_e2e_basm_lib_1` … `_6` and `test_e2e_basm_disc_headers`, nothing else.

## Shared-library fan-out: before and after

Before, every source of the shared bdos libraries selected all six areas (all 116 modules). After, a source in the
`BDOS.SYS` closure selects every module that boots bdos (114: all but `test_e2e_bcos` and `test_e2e_rom`). A library
that only programs link selects the modules that run, build, inspect or read it.

| Source | Before (modules) | After: areas / modules |
| :--- | ---: | :--- |
| `std.b`, `std.h`, `stdio.b`, `stdio.h`, `strings.b`, `strings.h`, `bdio.b`, `bdio.h`, `bdioh.b`, `bdioh.h`, `bdosh.h` | 116 | all but assembler / 114 |
| `stda.basm`, `stdioa.basm`, `stringsa.basm` | 116 | all but assembler / 114 |
| `bdosh.b`, `bdosha.basm` | 116 | all but assembler / 112 |
| `bdostls.b`, `bdostls.h` | 116 | all but assembler / 104 |
| `bdosargs.b`, `bdosargs.h` | 116 | all but assembler / 103 |
| `stdmem.b` | 116 | bcc64, bdos, compiler, emulator / 32 |
| `stdmem.h` | 116 | bcc64, bdos, compiler, emulator / 60 |
| `stdmema.basm` | 116 | bcc64, bdos, compiler, emulator / 30 |
| `random.b` | 116 | bcc64, bdos, compiler / 28 |
| `random.h` | 116 | bcc64, bdos, compiler / 56 |

A header selects at least the modules its `.b` selects (`test_bdos_headers`). The BCC modules pin every library header
(`src/bdos/*.h`), because the sources they compile on the BC64 include them.

## Static `MODULE_USES` cross-check (T19, D-19)

`src/tests/test_module_uses_scan.py` (unit group) reads every e2e module and the `src/tests` helpers it imports,
and fails when a source, disc or program it visibly names is not covered by its own `MODULE_USES` declaration. It
shows that visible references are declared. It does not show that a declared program is really run, nor does it see
names built at run time; both are the runtime use tracing of follow-up #323.

| Category | Module(s) | What | Fix |
| :--- | :--- | :--- | :--- |
| declaration-gap | the modules that copy `work.bdd` as drive B (the BCC, BCC2, BCC3 smoke/errors/probe/forms/join/parts/link/session modules, the BLINK modules) and the `_bcc_corpus` modules | the empty work disc is the base image of drive B; its manifest was not declared | pin `src/work.bddmanifest` (`_reads_work`, `_bcc_corpus`) |
| declaration-gap | `test_e2e_bcc64_blink_link` | links CHA on the BC64 and compares with the host-built `cha.prg` / `cha.o` | `builds` `src/bdos/cha.b` |
| scan-allow | `e2e_bcc_corpus_lib` | `ls cp rm cha cat texted` are the names of the corpus sources, `bcc` is run by the BCC modules only, `random.h` / `stdmem.h` are its header list (BLINK link modules import only `read_source`) | allow list, one entry each |
| declaration-gap | `test_e2e_bdos_fatal` | its bdio-service program includes `random.b` | `builds` `src/bdos/random.b` |
| over-declaration | `test_e2e_bcc64_bcc_smoke`, `_bcc_errors`, `_bcc_join`, `_bcc2_errors` | declared `texted`, but they write the TextEd-format sources on the host and run only the compiler pass | `texted` removed from `programs` |
| declaration-gap | `test_e2e_basm_workflow`, `test_e2e_basm_user_errors` | copy `utils.bdd` as drive B under the temporary name `work.bdd` (not the work disc) | pin `src/utils.bddmanifest`; the `work.bdd` name is allow-listed |
| scan-allow | `e2e_bcc3_lib`, `e2e_bcc3_link_lib` | `bcc3` runs only for the programs of `via_bcc3` | allow list |
| scan-allow | `test_e2e_bcc64_blink_link` | `cha`, for the BLINK modules that only import its helpers | allow list |
| scan-allow | `test_e2e_bdos`, `test_e2e_harness`, `test_e2e_utils_disc` | `texted` / `theodore` typed or asserted absent from `os.bdd`; never run | allow list |
