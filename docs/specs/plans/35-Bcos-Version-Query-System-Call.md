# bcOS Version Query System Call (slot 0x34) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: a program cannot ask the ROM for its version. `BDOS.SYS` therefore cannot tell that a ROM is too old for it, and
    would fail obscurely. The table slots `0x34`–`0x36` of `os_metatab` are free (`0x0000`) today.
*   **Goal**: a new system call `os_version` in slot `0x34` returns the ROM version in `csci`. bdos checks it at start-up, and on a ROM
    older than it needs prints a clear message and stops. The ROM becomes bcOS 1.3.
*   **In scope**: the ROM routine and table entry; the banner, header and file name bump 1.2 → 1.3 in every file that uses them; the
    bdos check; tests; docs.
*   **Out of scope**: slots `0x35`/`0x36`; a B library wrapper for programs (they use `os_metacall`, D-7); a check in the boot loader; a
    bdos version bump (D-8); the bc64-2 plans for bcOS 2.0.

### 1.1 Acceptance criteria (from the issue)

| AC | Text | Covered by |
| :--- | :--- | :--- |
| AC-1 | `mov f, 0x34` + `cal :os_metacall` returns the version in `csci` (an emulator test) | T1 |
| AC-2 | bdos prints a clear message on an older ROM; tested with the 1.2 ROM, which has `0x00 0x00` in the slot, so detect that too | T2 |
| AC-3 | All asserts pass; the end address and headroom are stated in the PR | T1 (asserts), T3 (final numbers), PR body |
| AC-4 | `docs/04-bcos.md` (call table, version history) and the run commands in `CLAUDE.md`/`README.md` are updated | T3 |

Facts closed from the issue text: major in `cs`, minor in `ci`; no other register changes; version 1.2 → 1.3 with a new date; the `.b81` name
follows G9; `os_metatab`, slot `0x37` (`0x007a`) and `os_vartab` must not move; the image must end at or below `0x0d80`.

### 1.2 Technical Summary

*   **Touched components**: bcOS ROM (`src/bc81asmc/bcOS/`), bdos shell (`src/bdos/`), build, release and run scripts, tests, docs.
*   **New patterns / abstractions**: none. One ROM routine, one bdos assembly routine, one check at the start of the shell's `main`.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: the machine boots with `bcOS 1.3`. With a 1.2 ROM the new `os.bdd` prints
    `bDOS needs bcOS 1.3 or newer, this ROM is older` and halts.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Owner |
| :--- | :--- |
| bcOS ROM, bdos, build scripts | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  MAIN[bdos.b main<br/>version check] -->|1. peek slot 0x34 at 0x0074| TAB[os_metatab<br/>in the ROM image]
  MAIN -->|2. only if the slot is not 0| RV[bdosa.basm<br/>F_bdos_romver]
  RV -->|function 0x34| MC[os_metacall 0x0008]
  MC --> TAB
  TAB --> OV[os_version<br/>bcosmon.basm]
  MAIN -->|3. only if new enough| INST[bdio_install<br/>writes slots 0x14 and 0x37]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant BL as boot loader
  participant M as bdos main
  participant R as bcOS 1.3
  BL->>M: jump to 0x0f00
  M->>M: slot 0x34 is not empty
  M->>R: os_metacall, function 0x34
  R-->>M: csci = 0x0103
  M->>M: not below the required 0x0103
  M->>R: bdio_install (slots 0x14, 0x37)
  M->>M: banner, drive A, prompt
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| ROM bytes left | issue: 21 | live build: 71 | the issue predates #31 and #252 | use the measured figures (F1) |
| Context document | issue: `docs/analysis/04-bcos.md`, improvement 5 | live tree: that file is gone; #35 is in `docs/analysis/03-bcos-bdos.md` and roadmap row 1.7 | renamed later | update the live files (T3) |
| "the 1.2 ROM" | issue: a tracked file | no `.b81` is tracked since #92 | no ROM to run | the test makes one (D-6) |

#### Verified repository facts

*   **F1 — headroom, measured** on a scratch build of 580a1b2, and again with a throwaway prototype of this design:

    | Program | Before | Prototype | Limit | Left after |
    | :--- | :--- | :--- | :--- | :--- |
    | ROM image | 3,385 bytes, `user_mem` `0x0d38`, end `0x0d39` (71 bytes left) | 3,390 bytes, `user_mem` `0x0d3d`, end `0x0d3e` | `0x0d80` | 66 bytes |
    | Boot loader | ends exactly at `0x0e80` | unchanged | `0x0e80` | **0 bytes** |
    | `BDOS.SYS` | 13,747 bytes | 13,870 bytes (+123, 0.9 %), ends at `0x452e`, 109 sectors | `0x5c00`, 160 sectors | 5,842 bytes |

*   **F2 — an old ROM would loop.** `os_call` jumps to whatever the table holds. An empty slot means address `0x0000`, the reset entry, so
    calling slot `0x34` on a 1.2 ROM reboots, loads bdos again, and so on. The slot must be read first.
*   **F3 — slot address.** `os_metatab` is at `0x000c` (asserted in `bcos.basm`), so slot `0x34` is the word at `0x0074`, high byte first.
    The ROM lives in plain RAM, so bdos can read it. The fatal test already uses the same derivation for slot `0x14` (`0x0034`).
*   **F4 — bdos writes the table.** `bdio_install()` is the first statement of the shell's `main` and writes slots `0x14` and `0x37`.
*   **F5 — returning a word.** A B function returns its word in `csci`, the register pair `os_version` uses. A routine shaped like
    `F_eject` with function `0x34` is therefore a B function returning the version. `os_call` restores `a`, `csci` and `dsdi` before it calls
    the routine and does not touch them afterwards; `F` is overwritten by the call itself, as for every system call.
*   **F6 — message output.** `printf` works before `bdio_install()`, and `bdos_halt` (`kil`) ends an emulator run with exit code 0.
*   **F7 — the ROM name** `bcos_v1_2_0.b81` is a literal in each place listed in §2.3. `.gitignore` uses `*.b81`, the workflows do not name it, and
    `scripts/make_web.py` and `src/web/` derive the name and the shown version from the list in `scripts/make_release.py`.
*   **F8 — golden diff.** Regenerating on the prototype changed exactly 19 files: `bcOS 1.2` → `bcOS 1.3` in all 19, and in the six `bcos_*`
    goldens also the line `free F2C6 from 0D38 to FFFE` → `free F2C1 from 0D3D to FFFE`. Nothing else changed.
*   **F9 — tests on the prototype.** The whole unit group was red only in the one `test_make_web` test listed in T1. The golden, web, disc,
    layout, fatal, format and profile e2e modules were red only in the tests listed in T1, and green after the listed changes.
    `test_e2e_basm_lib_4` (BASM assembles `bdosa.basm`) and `test_e2e_bcc64_blink_bdos` (BLINK links `BDOS.SYS`) stayed green.
*   **F10 — old ROMs on the prototype.** Three ROMs gave the message, one single boot and exit code 0: the real 1.2 ROM built from
    580a1b2, the 1.3 ROM with slot `0x34` zeroed, and a 1.3 ROM whose routine reports 1.2.
*   **F11 — CPU.** `BDOS.SYS` is bc8186 code. On `--machine bc64` it still stops at its entry stub, before the check, with any ROM.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcos.basm` | header version and date; table entry `0x34`; `.extern` | Change |
| `src/bc81asmc/bcOS/bcosmon.basm` | the routine `os_version`, just before the variables | Change |
| `src/bc81asmc/bcOS/bcoslib.basm` | the banner text | Change |
| `src/bcos_rom.py`, `src/run`, `src/buildos`, `run_tests.py`, `scripts/make_release.py` | ROM file name (constants, comments, docstrings) | Change |
| `src/tests/e2e_harness.py`, `test_bc64_smoke.py`, `test_e2e_rom.py`, `test_run_script.py`, `scripts/tests/test_make_release.py`, `test_make_web.py` | ROM file name or version in tests | Change (T1 allowlist) |
| `src/tests/test_e2e_bcos.py`, `test_e2e_web.py`, `src/bc64/testdata/` | the banner in markers and goldens | Change (T1 allowlist) |
| `src/bdos/bdos.b`, `src/bdos/bdosa.basm` | the check; the routine that asks the ROM | Change |
| `src/tests/test_e2e_bdos.py` | new old-ROM scenarios | Add tests only |
| `docs/`, `README.md`, `CLAUDE.md`, the component `CLAUDE.md` files, `bcos.md`, `bdos.md` | reference, run commands, decisions | Change (T3) |

**Names 1.2 on purpose, leave as they are**: `src/tests/test_harness_unit.py` (sample text for the masks), `src/bc64/tests/test_web.py` (sample
map text), the comment about 1.2 at `os12_comperror`, `docs/CHANGELOG.md`, `docs/test-review/`, older spec plans, the finished-roadmap row and the
release notes list in `README.md`, the version comments in `src/bc/runtime.basm` and `src/bc/history.txt`. TextEd v1.2 and CPU v1.2 are other
products.

### 2.4 Key Algorithms & Behaviour

*   **`os_version`**: loads major into `cs` and minor into `ci` and returns. `a`, `dsdi` and the stack are as before the call. As a word the
    version is major × 256 + minor, so an unsigned comparison orders versions.
*   **The check in bdos**, before anything else in `main`, so also before `bdio_install()`:
    1.  read the word of slot `0x34`;
    2.  if it is zero, the ROM has no version call: treat it as too old and **do not call it** (F2);
    3.  otherwise ask for the version and compare it with the required one;
    4.  too old: print the message on a new line (the loader leaves the cursor after `lding`) and halt the CPU;
    5.  new enough: go on exactly as today, with unchanged output.
*   **For programs**: any program may use the call. One that may meet a 1.2 ROM must read the slot first; `docs/04-bcos.md` says so.

---

## 3. Key Decisions & Assumptions

*   **D-1 — Place of the routine.** `os_version` goes at the end of the code in `bcosmon.basm`, right before the variables. Only the variables
    move, so no other routine address changes.
*   **D-2 — Place of the check.** In `BDOS.SYS`, not in the boot loader, which has no free byte (F1). It is the first thing `main` does, so a
    refused ROM's table is left untouched.
*   **D-3 — How bdos asks.** A small routine in `bdosa.basm`, next to `eject`, with a prototype in `bdos.b`. Text `asm` is not allowed in
    `src/bdos`. The slot address and the required version are named `#define`s in `bdos.b`, not in `bdosh.h`, which is also a file on the compiler
    disc.
*   **D-4 — Required version (assumption).** bdos requires 1.3. The issue does not name a minimum, but AC-2 demands that 1.2 is refused, and 1.3 is
    the first ROM with the call. Consequence for the PR: discs built from now on do not boot on the ROM of an older release; old discs still boot on
    the new ROM.
*   **D-5 — "Stops" means halt (assumption).** bdos halts the CPU, as `exit` does. The alternative, going back to the bcOS prompt, would keep the
    machine running, which is not what "stops" says.
*   **D-6 — The old ROM in the tests.** The test takes the built ROM and writes `0x00 0x00` into slot `0x34` (`0x0074`) of a temp copy. This is
    faithful because bdos looks at nothing else before it decides, and that word is exactly what a 1.2 ROM holds there. A real 1.2 image is not
    available to CI: none is tracked, and the e2e jobs have no full history. T2 adds one manual run with a real 1.2 ROM as evidence for the PR.
    A second case uses a ROM that has the call but reports 1.2.
*   **D-7 — No library function for programs.** Nothing needs it yet; `os_metacall` is the documented way.
*   **D-8 — bdos stays 1.1.** The issue bumps only bcOS, and the bdos banner is in many goldens.
*   **D-9 — Size log skipped**: estimated code-length change ≤ 2 % (measured on the prototype: ROM +0.15 %, `BDOS.SYS` +0.9 %, other programs 0). No
    `code_size.py --record`, no sizes report. The end addresses for AC-3 come from the maps.
*   **D-10 — Literal rename.** Each file that names the ROM keeps its own literal. Deriving them from one constant would be a wider refactor
    (`src/run` is a bash script), and it is not part of this story.
*   **D-11 — New design decision O6** in `design-decisions.md` (the bcOS section ends at O5): the version call, the "read the slot before calling"
    rule, and "bump banner, header, file name and `os_version` together" (extends G9).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| ROM version | `cs` = `0x01`, `ci` = `0x03` | issue | `bcosmon.basm` |
| Banner | `bcOS 1.3` | issue, G9 | `bcoslib.basm` |
| Header version | `1.3.20261228` | G9 (dated versions) | `bcos.basm` |
| ROM file name | `bcos_v1_3_0.b81` | G9; `make_web.py` parses this pattern | §2.3 |
| Function number / slot address | `0x34` / `0x0074` | issue; F3 | `bdosa.basm` / `bdos.b` |
| Required version | `0x0103` | D-4 | `bdos.b` |
| Message | `bDOS needs bcOS 1.3 or newer, this ROM is older` | names the need and the cause | `bdos.b` |
| After the message | CPU halt | D-5 | `bdos.b` |

### 3.2 Open Questions

No open questions. The issue's gaps (minimum version, meaning of "stops", place of the check, source of the old ROM) are closed by D-2, D-4, D-5 and
D-6; D-4 and D-5 are assumptions to repeat in the PR.

---

## 4. Task Breakdown

Rules for all tasks: keep CRLF line endings; source lines at most 80 characters; no tests that parse docs, no pinned counts of growing sets; no
`git stash`; never the full test suite. The tasks run one after another, so a task that needs fresh outputs may run the build
(`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`) itself.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | bcOS 1.3: `os_version` in slot `0x34`, banner and ROM file name | — | `Medium` |
| `T2` | bdos checks the ROM version at start-up | `T1` | `Medium` |
| `T3` | Docs, run commands and decision O6 | `T1`, `T2` | `Low` |

### T1 — bcOS 1.3: `os_version` in slot `0x34`, banner and ROM file name

*   **Goal**: the build makes `bcos_v1_3_0.b81`, which answers system call `0x34` with 1.3 and prints `bcOS 1.3`; every script and test uses the
    new name.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm`, `src/bc81asmc/bcOS/bcoslib.basm`, `src/bc81asmc/bcOS/bcosmon.basm`, `src/bcos_rom.py`, `src/run`,
    `src/buildos`, `run_tests.py`, `scripts/make_release.py`, `src/tests/e2e_harness.py`, `src/bc64/testdata/`
*   **Definition of Done**:
    *   Slot `0x34` points at `os_version`; slots `0x35` and `0x36` stay `0x0000`; `os_metacall`, `os_metatab`, slot `0x37` and `os_vartab` do not
        move. The routine has an O2 header comment with `#34` and its IN/OUT registers.
    *   Values as in §3.1. The ROM build passes all `.assert`s, and `scripts/check_memory_map.py` is OK after a build.
    *   No code, script or test file names `bcos_v1_2_0.b81` any more, except the sample in `src/bc64/tests/test_web.py`. Markdown files are T3's.
    *   The goldens are regenerated with `run_tests.py --group e2e --update-golden` and `--module` for the golden modules below. The diff is
        reviewed and shows only the two line changes of F8.
*   **Tests expected** (new, unit): a module `src/bc81asmc/tests/bcos_version_tests.py`, modelled on `bcos_upchar_tests.py`, that runs the real ROM text on
    the emulated CPU. Behaviours: function `0x34` through `os_metacall` returns the version in `csci`; `a` and `dsdi` are unchanged; the
    returned version, the banner text and the ROM file name agree. Derive the expected version from the banner, so the next bump needs no test edit.
*   **Own test modules**: unit `bcos_version_tests` and `bc81asmc_bcos_asserts_tests` (assembler suite), `test_run_script` and `test_bcos_rom`
    (`src/tests`), `test_make_web` and `test_make_release` (`scripts/tests`); e2e `test_bc64_smoke`, `test_e2e_bcos`, `test_e2e_rom`, `test_e2e_bdos`,
    `test_e2e_bdos_cmdtable`, `test_e2e_disc`, `test_e2e_texted`, `test_e2e_layout_shift`, `test_e2e_web`.
*   **Tests to modify** (reason for all: the issue's version and file name bump, AC-3 / G9; only the name or version text changes):
    *   ROM file name:
        *   `src/tests/e2e_harness.py` :: constant `ROM` (shared by the e2e modules)
        *   `src/tests/test_bc64_smoke.py` :: constant `ROM`
        *   `src/tests/test_e2e_rom.py` :: constant `ROM`
        *   `src/tests/test_run_script.py` :: constant `ROM`
        *   `scripts/tests/test_make_release.py` :: `Bc64ZipTests.BUILT` and `Bc64ZipTests.test_holds_what_is_needed_to_run_and_build`
    *   ROM version `1.2.0` → `1.3.0`:
        *   `scripts/tests/test_make_web.py` :: `ManifestTests.test_manifest_addresses_commit_date_and_rom_version`
    *   Banner text in the assertions:
        *   `src/tests/test_e2e_bcos.py` :: `BcosMonitorTests.test_boot_and_unknown_command`, `test_quit_ends_session_cleanly`,
            `test_bad_argument_ends_session_cleanly`
        *   `src/tests/test_e2e_web.py` :: `WebHotSwapTests.test_swap_discs_without_reset`, both the marker and the "banner never comes back"
            check, which would pass for the wrong reason if it kept the old text
    *   Goldens (data only; the test code stays):
        *   `src/bc64/testdata/smoke_transcript.txt` — `test_bc64_smoke` :: `SmokeSessionTests.test_built_disc_session_matches_transcript`
        *   in `src/bc64/testdata/e2e/`: `bcos_bad_arg`, `bcos_dump_write_print`, `bcos_exec_save`, `bcos_quit`, `bcos_tape`, `bcos_unknown`
            (`.golden.txt`) — `test_e2e_bcos` :: the six golden tests of `BcosMonitorTests` (banner, and the free-memory line because the ROM is 5 bytes
            longer)
        *   `bdos_boot`, `bdos_cat`, `bdos_errors`, `bdos_hellowrd`, `bdos_ls`, `bdos_rm`, `bdos_cp_same_drive`, `bdos_cp_cross_drive`
            (`.golden.txt`) — `test_e2e_bdos` :: `BdosShellTests` and `BdosCpRegressionTests`
        *   `bdos_cmdtable.golden.txt` — `test_e2e_bdos_cmdtable` :: `BdosCommandTableTests.test_transcript_matches_golden`
        *   `disc_help.golden.txt`, `disc_ls_all.golden.txt` — `test_e2e_disc` :: `DiscSessionTests.test_every_utility_prints_usage_and_returns_to_shell`,
            `test_ls_all_lists_every_file`
        *   `texted_roundtrip.golden.txt` — `test_e2e_texted` :: `TextedRoundTripTests.test_save_restart_load_prints_same_lines`
    *   Not in the list on purpose: `test_e2e_layout_shift` reads the same goldens and turns green with them. `src/tests/e2e_areas.py` needs no edit,
        because the story adds no e2e module.

### T2 — bdos checks the ROM version at start-up

*   **Goal**: on a ROM older than 1.3, bdos prints the message and halts; on 1.3 or newer it starts as before.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdos.b`, `src/bdos/bdosa.basm`, `src/tests/test_e2e_bdos.py`
*   **Definition of Done**:
    *   The check follows §2.4 and runs before `bdio_install()`; an empty slot is never called.
    *   The slot address and the required version are named constants in `bdos.b`; a comment ties the version to the message text.
    *   `bdosa.basm` stays valid for `bc81asmc` and BASM (no blank lines, one section per routine, exported), and its header comment lists the new
        routine.
    *   On the 1.3 ROM the boot output is unchanged: no golden changes in this task. `scripts/check_memory_map.py` is OK.
    *   One manual run (not a committed test) boots the new `os.bdd` with a real 1.2 ROM, built from the `origin/master` sources in a scratch folder outside
        the repo. Its output is reported in the task notes for the PR.
*   **Tests expected** (new, e2e, a new class in `test_e2e_bdos.py`; no new module):
    *   a 1.2-style ROM (D-6, slot `0x34` zeroed in a temp copy): the message appears, the shell banner and prompt do not, and `booting from FDD`
        appears only once (no reboot loop); the run ends by itself within a small instruction limit;
    *   a ROM that has the call but reports 1.2: the same result. Make it with `bcos_rom.copy_sources()` and `bcos_rom.build()` on an edited temp copy.
    *   The normal start is already covered by `test_boot_prompt_and_exit`. Do not add the new tests to the happy tier.
*   **Own test modules**: e2e `test_e2e_bdos`, `test_e2e_bdos_fatal`, `test_e2e_basm_lib_4`; unit `test_bdos_modules`, `test_source_line_rules`,
    `test_no_text_asm`, `test_module_uses_scan` (`src/tests`).
*   **Tests to modify**: `None` (the routine table in `test_bdos_modules.py` is a lower bound and needs no entry).

### T3 — Docs, run commands and decision O6

*   **Goal**: the docs describe bcOS 1.3, the version call and the bdos check, and every run command works as written.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/04-bcos.md`, `docs/05-bdos.md`, `docs/01-emulator.md`, `docs/08-web-console.md`, `docs/README.md`, `README.md`, `CLAUDE.md`,
    `src/bc64/CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bdos/bdos.md`, `src/bc81asmc/bcOS/CLAUDE.md`, `src/bc81asmc/bcOS/bcos.md`,
    `docs/specs/memory/design-decisions.md`, `docs/analysis/01-machine.md`, `docs/analysis/03-bcos-bdos.md`, `docs/analysis/08-roadmap.md`
*   **Definition of Done**:
    *   `docs/04-bcos.md`: current version, files table and build command; version history row 1.3; call table row `34` (`os_version`, registers) with
        `35`–`36` still empty; the rule to read the slot (`0x0074`) before calling when the ROM may be 1.2; boot banner; the new end address.
    *   `docs/05-bdos.md`: the check as the first start-up step, with the message and the halt; the module table row of `bdosa.basm`; the memory map rows
        of bcOS and of `BDOS.SYS` (its end is out of date today; use the value in `bdos.map`).
    *   The ROM file name, the banner in sample output and the ROM end address (`0x0d39` → the built value, expected `0x0d3e`, 66 bytes left) are
        updated in every file above that has them, including the rule text in `src/bc81asmc/bcOS/CLAUDE.md` about the free slots (`0x35`–`0x36`).
    *   `design-decisions.md`: O6 added (D-11); G9, G12, G18 and O1 name the new version, file and end address.
    *   `docs/analysis/03-bcos-bdos.md` and roadmap row 1.7 mark the version call (#35) as done.
    *   `git grep bcos_v1_2_0` finds only `docs/CHANGELOG.md`, spec plans and the sample in `src/bc64/tests/test_web.py`. The files listed in §2.3
        as "leave as they are" are unchanged.
    *   One headless run command from `CLAUDE.md` was run as written, on a copy of `os.bdd`.
*   **Tests expected**: none (docs only; the owner allows no tests on docs).
*   **Own test modules**: none.
*   **Tests to modify**: `None`.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` without errors, then `python3 scripts/check_memory_map.py` reports OK.
*   **Impacted test scope**:
    *   (a) `e2e_areas.py modules --paths <task pointers>`: the ROM sources, `run_tests.py`, `src/run` and the harness are global paths, so **every** e2e module
        is selected. `bdos.b` and `bdosa.basm` alone would select nearly all of them too.
    *   (b) Each task's own test modules, as listed in §4.
    *   (c) One impacted run for the delivery: `scripts/verify.sh` (unit + `--changed origin/master --tier quick`), again only after rework. Because every
        module is selected, use `--step-timeout 50`. No full run and no tier run per wave.
*   **Observable behaviour**: the machine boots with `bcOS 1.3` to `A>`; with a 1.2 ROM the same disc prints the message and halts.
*   **PR body must state**: the ROM end address and headroom (expected `0x0d3e`, 66 bytes), the `BDOS.SYS` end, the unchanged boot loader (0 bytes free);
    D-4 and D-5 as assumptions; that new discs need the 1.3 ROM; how the old ROM was made (D-6) and the result of the manual run with a real one;
    the regenerated goldens.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; facts name files, F1 and F8–F10 are prototype results |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story; version ordering is defined in §2.4 |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | D-4 and D-5 are closed with a rationale (unattended mode) and flagged for the PR |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | a real chain: T2 needs the call, T3 needs the final numbers |
| Existing tests that must change were searched for and listed | Yes | by grep, and by running the prototype (F8, F9) |
| Required infra reflected (toggle / bicep) | N/A | no toggle, no infrastructure |

**Self-review note**: the design was built and run in a scratch copy, so the sizes, the golden diff and the list of tests that change are
observations. The prototype did not run every e2e module; the rest are first checked by the one impacted run. The uncertain points are the two
readings of the issue (D-4, D-5). Take most care with the order in bdos: read the slot, then call, then `bdio_install()`.
