# BC128: Programs for the 128 Layout Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A5`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: #306 gave bc128 a second system disc, `os128.bdd`, with bdos in bank 7. Its programs still load at `0x6000`, so `0x4000–0x5fff` is unused. Nothing marks a program as built for one layout or the other. The standard build still makes the legacy layout.
*   **Goal**: The toolchain builds only for the 128 layout. Programs load at `0x4000` and get `0x4000–0xf7ff`. A program and a bdos that do not fit together refuse each other with a clear message.
*   **In scope**: bdos 1.5, the sources and linkers at the new address, the layout flag in objects and programs, both refusals, the default emulator profile, all built discs, tests, docs.
*   **Out of scope**:
    *   **#308**: a B library for data banks. **#311**: the bc128 release, its tag and its name.
    *   Any change to released legacy discs or shells, or to the ROM bytes.
    *   Renaming existing files, commands, modules or profiles.
    *   The legacy bug noted in #306 (the buffer of handle `0x23`). It is absent from the 128 layout.

### Facts and where they are met

| # | Fact (issue, or owner decision of 2026-12-30) | Where |
| :--- | :--- | :--- |
| F1 | `#code 0x4000` for programs; the command line at its common-area address | T3 |
| F2 | A layout flag in the object file and in the program file; both linkers, `bof.py`, G15 | T1, T4 |
| F3 | The 128 shell refuses a legacy program with a clear message | T4 |
| F4 | A 128 program refuses to run on an older bdos, with a message and a defined end | T4 |
| F5 | bdos version 1.5 | T3 |
| F6 | The toolchain builds only the 128 layout, with no switch | T3 |
| F7 | AC1: a utility and an app, built for 128, run on the 128 disc | T4, T5 |
| F8 | AC2: refusal both ways, e2e | T4 |
| F9 | AC3: `docs/03-compiler.md`, `docs/06-bcc64.md` and G15 updated | T7 |

### Deviations from the issue text

Each one goes into the PR description.

| Issue text | What this story does | Why |
| :--- | :--- | :--- |
| AC1: "the same source builds for the legacy layout" | Dropped. Legacy programs are built with the tools of the `bc64-v2.0` release | Owner decision 2 |
| "The shell refuses a 128 program on the legacy layout" | The program refuses, not the shell. The legacy shell is unchanged | Owner decision 4 |
| "programs at `0x4000`: to decide" | Decided: `0x4000` | Owner decision 1 |

### 1.1 Technical Summary

*   **Touched**: `src/bdos` (all programs, bdio, shell), `src/bcc64` (addresses, BLINK, BOFW), `src/blink.py`, `src/bof.py`, `src/bc` (runtime entry, flat output), `src/bdos128.py`, build scripts and manifests, the emulator's default profile, web prompt detection and stack marks, tests, docs.
*   **New patterns**: a start-up check and a program descriptor in the runtime's entry section; BOF version 2; one frozen legacy disc as test data.
*   **Infrastructure changes**: `os128.bdd`, `build128` and the nightly `e2e-bc128` job go away, because the standard discs are now the 128 discs.
*   **End state**: `./run` starts a bc128 with a 128 `os.bdd` that prints `bDOS 1.5 shell` and `B800 bytes free`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 (single repository) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  SRC[B and basm sources] --> OBJ[BOF version 2 objects]
  RT[runtime entry: check + descriptor] --> OBJ
  OBJ --> HL[blink.py] --> PRG[program at 0x4000]
  OBJ --> NL[native BLINK] --> PRG
  RT --> FLAT[flat bc, #code 0x4000] --> PRG
  PRG --> DISCS[os, utils, bcc, basm, work, source discs]
  K[kernel, page 0, common code, installer] --> SYS[BDOS.SYS 1.5] --> DISCS
  DISCS --> EMU[bc128, the default profile]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as User
  participant S as 128 shell
  participant P as Program
  U->>S: program name
  S->>S: load at 0x4000, read the descriptor
  S->>P: enter at 0x4000
  P->>P: slot 0x37 points into the common area
  P-->>S: normal run and return
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bof.py`, `src/bcc64/bofw.h`, `src/bcc64/blinklay.b` | BOF writers and readers | Change |
| `src/bc64/bc64_machine.py` | Default profile | Change |
| `src/bdos/bdioh.h`, `bdos.b`, `bdioa.basm`, `bdiofile.b`, `bdioh.b`, `stdmem.b` | Layout addresses, version, program load, messages, end of the heap | Change |
| `src/bdos/bc128/*`, `src/bdos128.py` | 128 system file; staging is no longer needed | Change / delete the overlay files |
| `src/bdos/*.b` with a `#code`, `src/bcc64/*.b`, `*.h` | Program addresses | Change |
| `src/bc/runtime.basm`, `src/bc/bc_ast.py`, `bc_stdlib.py` | Program entry in linked and flat output | Change |
| `src/blink.py`, `src/bcc64/blink.h` | Default code address and its rule | Change |
| `src/disc.bddmanifest`, `utils`, `bcc`, `basm`, `work` manifests; `buildos`, `makedisc` | Which `BDOS.SYS` goes on each disc | Change |
| `src/build128`, `src/disc128.bddmanifest` | Duplicate of the standard disc | Delete |
| `src/bc64/bc64_web.py`, `scripts/make_web.py`, `src/web/worker.js` | Prompt detection for disc swaps | Change |
| `src/bc64/bc64_marks.py`, `scripts/measurements/stack_depths.py` | Stack marks; legacy layout only today | Change |
| `scripts/check_memory_map.py`, `scripts/code_size.py` | Map check, size probes | Change |
| `scripts/measurements/pre_lookup.py`, `cpu_digest.py` | Boot the built discs on a fixed `bc64+` | Change |
| `src/tests/e2e_areas.py`, `.github/workflows/tests.yml` | Test selection, nightly job | Change |
| `scripts/make_release.py`, `pages.yml`, `release.yml` | File names unchanged. The workflows run on `bc64-v*` tags and by hand | Reference |

### 2.4 Key Algorithms & Behaviour

**The whole switch was prototyped in a scratch copy on 2026-12-30.** Figures and results below come from it.

#### Address map

*   Every fixed address of a program in `0x6000–0xfdff` moves down by `0x2000`: `#code`, `#heap`, `#codelimit` and data tables. This keeps each program's internal map, and brings every table below the common area at `0xf800`. That includes the `ls` buffer at `0xf800`, which #306 left open.
*   **Trap: not every such constant is an address.** `CHECK_BDOS_SIG_PATTERN` (`0xbd05`) in `format.b` is the boot signature. Moving it made `format` report "not a system disc" in the prototype. Bit masks such as `0x8000` stay too. Review each constant; no blind search and replace.
*   Programs get 47,104 B (`0x4000–0xf7ff`), against 40,958 B. The limit for one image stays 32,640 B (255 sectors).
*   **The heap must end there too.** Free memory is measured up to the CPU stack pointer today, and `malloc` keeps only 64 B below it. On the 128 layout the stack lies inside the common area, so both reach into it: the prototype reported `B9F6` bytes free and handed out memory up to `0xf9a5`, inside the 512 B stack region. `bdio_freemem`, `malloc` and `mtotal` therefore stop at `0xf800`. `malloc` also keeps its 64 B distance from the stack pointer, whichever limit is lower. With this the prototype reports `B800` (47,104 B) and a heap can fill memory up to `0xf7fb`.
*   **Consequence for #308**: a program's first 16 KB is now in slot 1, so it cannot map a data bank there while that code runs. Slot 2 is the natural window, provided code and data stay out of it.

#### Building only the 128 layout

*   The 128 values become the only values in `bdioh.h`, `bdos.b` and `bdioa.basm`. The overlay (`bc128/layout.h`, `bdiosect.basm`) and the staging in `bdos128.py` go away. `bdos128.py` still composes installer, common code, page 0 and kernel into `BDOS.SYS`, with its size checks.
*   All five manifests and the source discs use that `BDOS.SYS`.
*   Linker rule, the same in `blink.py` and BLINK: the default is `0x4000`. A `#code` above `0x4000` is an error that names the address a program starts at. A `#code` below `0x4000` is a system image and stays allowed, because the kernel links at `0x0280`. ROM mode is unaffected.

| Output | After this story |
| :--- | :--- |
| `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd`, the four source discs | Same names, 128 layout |
| `os128.bdd` | Dropped. It never shipped |
| ROM | Unchanged, byte-identical |
| Web console and release zip | A merge changes neither. The next `bc64-v*` tag does, and so does a manual run: `pages.yml` then deploys the 128 discs, `release.yml` only builds a zip artifact. The planned release is #311, so nobody should start `pages.yml` by hand before it |
| E2e tests on `bc64` and `bc64+` | Kept for the emulator only, on the monitor and on the frozen legacy disc |
| Legacy discs | Not buildable. They come from the released zips |

#### The layout flag

*   **Object**: the version byte in the BOF header goes from 01 to 02. Version 2 means "for the 128 layout"; the records do not change. Old linkers already reject an unknown version. New linkers reject 01 and say that the object was built for the legacy layout and must be compiled again.
*   **Program**: a descriptor in the image, 6 bytes at offset 4: the letters `BP`, the layout `0128`, then the address the image was linked for. The runtime's entry section holds it. That section comes first in every linked program, so neither linker writes anything extra: the address is an ordinary reference to the entry's own label.
*   **Why the address is there**: the linkers allow system images below `0x4000`, and those carry the same entry. With only the layout in the descriptor, the shell accepted the kernel image as a program and the machine crashed. With the address it is refused.
*   Flat `bc` output gets the same entry when its `#code` is `0x4000`, placed before the main entry point. At any other address its output keeps the present four instructions.

#### Refusal by the 128 shell

After the load, bdio reads the descriptor. If it is missing, names another layout or gives a load address other than `0x4000`, the program is not entered. The shell prints `error: FB not a bc128 program` and returns to the prompt. An unmarked file counts as legacy. The code is `0xfb` (Decision 11), a free value; the prototype used `0xeb`, which `BDIO_FCREATE_READERR` already owns.

#### Refusal by a 128 program

The check is the first thing a program runs, before it touches any 128 address:

*   **Test**: read system-table slot `0x37` (`0x007a`). A pointer at or above `0xf800` means the 128 layout. Legacy bdos points it into its own low code, and `0x0000` means no bdos.
*   **Refusal**: print `needs bDOS 1.5 (bc128)` through bcOS and return.
*   **It must work at the wrong address.** Released shells have `0x6000` compiled in and the catalog holds no load address, so a 128 program is loaded and entered at `0x6000` there. The check uses relative jumps only and corrects the message address by `0x2000`.
*   **It must run on the bc8183**, since released v1.0 discs run on `bc64`. Use only bc8183 instructions.
*   **The kernel links the same runtime**, so it runs the check before `bdio_install`. Page 0 must therefore start with the common-area call entry in slot `0x37`. With the present start value the prototype did not boot (`RET at 02ad`, CPU stopped).

**Result for the owner: the legacy shell survives.** The owner accepted losing it, but the load lands above legacy bdos, so a plain return reaches the prompt and `ls` and `exit` still work.

| Case (prototype) | Result |
| :--- | :--- |
| 128 `os.bdd` on bc128: boot, `ls`, `format`, `hellowrd`, `calc`, `texted` | Work |
| 128 `hellowrd` and `texted` on the released v1.0 disc, on `bc64`, `bc64+` and `bc128` | Refused, back at the prompt |
| 128 `hellowrd`, `texted`, `basm` (26 KB) and `basm2` on the released v2.0 disc, on `bc64+` and `bc128` | Refused, back at the prompt |
| Released v1.0 and v2.0 programs on the 128 disc | Refused by the shell; `ls` works after |
| The kernel image (linked at `0x0280`) started as a program | Refused by the shell |
| Released v2.0 disc on `bc64` | No shell comes up, so there is nothing to refuse |
| v0.1 disc | Inconclusive: no program was started |
| Native BLINK links the 128 kernel | Same bytes as `blink.py` |

**Limits of the check**

*   It tells layouts apart, not bdos versions. The unreleased `os128.bdd` of #306 (bdos 1.1, load address `0x6000`) would pass it.
*   A 128 disc still does not boot on `bc64` or `bc64+`: the installer uses the bank ports and the emulator ends with `KeyError`, as in #306.

#### Size

The entry adds 65 B to a program, the new message 41 B more to programs that link `BDIOH.O`, and the heap limit 23 to 40 B to programs that use `malloc`. BLINK grows by 143 B. All 16 programs together grow from 165,569 to 167,060 B (+0.9 %). `BDOS.SYS` is 14,827 B, 116 of 160 sectors. This is below the 2 % rule, so no size record is taken.

These are prototype figures, from before #356 was merged. #356 made the library modules smaller. On the merged tree the kernel is 13,223 B (`__end` at `0x3627`) and `BDOS.SYS` 14,631 B, 115 sectors. T7 takes the figures for the docs from the build it documents.

#### Emulator tools that know the layout

*   **Prompt detection**: disc swaps are allowed only at a prompt. The 128 shell waits in page 0's own copy of the read routine, with the command line at `0xfa52`, so the present test never sees the shell. It must accept the 128 pair (page 0's read loop from its symbol map, `0xfa52`) as well as the legacy pair, so that swaps also work on a released disc. The prototype confirmed the 128 pair.
*   **Stack marks**: they look for bdos at `0x0f00` and programs at `0x6000`. They move to the kernel at `0x0280` in bank 7 and programs at `0x4000`. One bdio call passes the system-call entry twice on the 128 layout and must count once.

---

## 3. Key Decisions & Assumptions

**Owner decisions (2026-12-30)**

1.  **Programs load at `0x4000`.**
2.  **The toolchain builds only the 128 layout.** No option. The legacy layout is built only by the tools of older releases.
3.  **New text says bc128**, not bc64. Existing names stay.
4.  **The legacy shell is unchanged; a 128 program refuses to run on an older bdos. bdos becomes 1.5.** The owner accepted that the legacy shell may be lost.

**Mechanism proposed by the run, owner informed**

5.  **The program tests slot `0x37`, not the version.** Both would work; the slot test runs no bdos code, is smaller (with a version call the entry was 84 bytes, against 71 with the slot test) and also covers "no bdos". *Rejected: testing the bank ports*, as the owner suggested. On `bc64` and `bc64+` a port access ends the emulator. On bc128, by the E23 and D24 port rules, a legacy disc and a running 128 program show the same mapping; this last point was read, not run.

**Decisions of this plan**

6.  **The object flag is the BOF version byte.** Old linkers then reject new objects with no change to them. A new record would be skipped or misread by them.
7.  **The program flag lives in the runtime entry.** It serves both linkers and flat output from one source, so host and native images stay identical (G17).
8.  **`os.bdd` becomes the 128 disc, and `os128.bdd`, `build128` and `disc128.bddmanifest` are deleted.** Keeping them would build the same disc twice.
9.  **bc128 is the default profile.** The other two stay, to run released discs.
10. **The utility is `ls`, the app is `texted`.** `ls` had the buffer inside the common area. `texted` is the largest app on `utils.bdd` and uses files, the heap and the keyboard.

**Owner decision on the pull request (2026-12-30, amendment A3)**

11. **The result code for "not a bc128 program" is `0xfb`.** It replaces `0xf5`, which becomes free again. `0xfb` is unused in both lists that share this range: the bdio results in `bdioh.h`, and the bcOS fatal codes (`0xce`, `0xf0`, `0xfd`, `0xff`). The floppy command "set drive B" and a BOF record tag also have the value `0xfb`. They are separate domains, as with `0xf2` and `0xf3`, which are floppy commands and bdio results today.

**Assumptions** (conservative readings; none needs a stakeholder)

*   **One released disc may be committed as test data.** The refusal tests need a real legacy system, and the current tools cannot build one. `os.bdd` of `bc64-v2.0`, compressed, is about 13 KB. It is a frozen input, not a build output, so G12's purpose holds; T7 records the exception. A download would make tests depend on the network. `testdata` folders are not in the release zip.
*   **Legacy source with `#code 0x6000` gets a link error, not a silent move.** Its other fixed addresses would be wrong as well.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Program load address | `0x4000` | Owner | `bdioh.h`, `blink.py`, `blink.h` |
| Allowed `#code` in a link | `0x4000`, or below for system images | Kernel at `0x0280` | both linkers |
| Shell text | `bDOS 1.5 shell` | Owner | `bdos.b` |
| BOF version | `02` | Decision 6 | `bof.py`, `bofw.h` |
| Descriptor | offset 4: `42 50 01 28`, then the linked address (`40 00` in a program) | Decision 7 | `runtime.basm`; checked in bdio |
| End of program memory | `0xf800`, exclusive | Start of the common area | `bdioh.h`; `bdiofile.b`, `stdmem.b` |
| Layout test | slot `0x37` pointer at or above `0xf800` | Decision 5 | `runtime.basm` |
| Program's message | `needs bDOS 1.5 (bc128)` | Clear, short | `runtime.basm` |
| Shell's message | `error: FB not a bc128 program`, result code `0xfb` | Decision 11 | `bdioh.h`, `bdioh.b` |
| Default profile | `bc128` | Decision 9 | `bc64_machine.py` |
| Legacy test disc | `src/bc64/testdata/legacy/os-bc64-v2.0.bdd.gz`; the unpacked file has SHA-256 `102aec6af62453ceeff8d464007052f98abec8dccf3b3ba3a4233a2b523a14cb` | From the released `bc64-v2.0` zip | test data |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | BOF version 2 | — | `Medium` |
| `T2` | bc128 as the default profile, legacy disc as test data | — | `Medium` |
| `T3` | Sources, linkers and discs on the 128 layout, bdos 1.5 | `T1`, `T2` | `High` |
| `T4` | Start-up check, program descriptor, refusal both ways | `T3` | `High` |
| `T5` | Existing e2e tests and goldens on the 128 layout | `T4` | `Medium` |
| `T6` | Web prompt detection and stack marks | `T3` | `Medium` |
| `T7` | Documentation and decisions | `T4`, `T5`, `T6`, `T8` | `Medium` |
| `T8` | Tests of #356 on the single `bdio_run` | `T3` | `Medium` |

**Between T3 and T5 many e2e tests are red**, because they pin legacy addresses and texts. The build must pass after every task. In the prototype the quick tier went from 63 failing tests to 14 after the mechanical part of T5, and those 14 are named in the tasks below.

### T1 — BOF version 2

*   **Goal**: New objects carry version 02, and both linkers refuse version 01 with a message that names the reason.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Amended in**: `A1`. **Left to do**: only the version byte in `test_e2e_shared_modules.py`, listed below. The rest of T1 is in the working tree. That test needs a build made after the BOFW change.
*   **Pointers**: `src/bof.py`, `src/bcc64/bofw.h`, `src/bcc64/blinklay.b`, `src/blink.py`
*   **Definition of Done**:
    *   Every writer (`bc81asmc --obj`, `bc --obj`, BASM2, BCC3) writes 02. The records are unchanged.
    *   `blink.py` and BLINK reject 01, say the object is for the legacy layout and must be compiled again, and name the module. Other versions keep the general error.
    *   Host and native tools still write identical bytes.
*   **Tests expected**: unit: a version 01 object gets the legacy message, another version the general one. E2e: native BLINK rejects a version 01 object.
*   **Tests to modify** (all: the version byte, F2, Decision 6):
    *   `src/tests/test_bof.py` :: `ConstantTests.test_tags`, `HelloTests`, `ReaderErrorTests`, `TrailingBytesTests`, `RecordRoundTripTests.test_reader_fields`, `DumpTests` — version byte in expected and input bytes
    *   `src/tests/test_blink.py` :: `ErrorTests.test_bad_version` — the message for 01
    *   `src/bc81asmc/tests/bc81asmc_obj_cli_tests.py` :: `TestDump`, `TestObj.test_writes_o_and_no_btap` — version byte
    *   `src/bc81asmc/tests/bc81asmc_obj_tests.py` :: `TestHello` — version byte
    *   `src/tests/test_e2e_basm_cli.py` :: `BasmCliTests.test_basm_then_basm2_round_trip_writes_an_empty_module_and_deletes_the_bai` — version byte
    *   `src/tests/test_e2e_shared_modules.py` :: `SharedModulesTests.test_bofw_records_flush_rules_and_disc_full` — the version byte in the expected header of `ERR1.O`, and nothing else. The other expected bytes come from `bof.py`

### T2 — bc128 as the default profile, legacy disc as test data

*   **Goal**: The emulator starts a bc128 by default. Tests of the older profiles run on a frozen released disc.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Amended in**: `A1`. **Left to do**: remove the `e2e-bc128` job from `.github/workflows/tests.yml`, with its comment, and change `test_tests_workflow.py` as listed below. The rest of T2 is in the working tree.
*   **Pointers**: `src/bc64/bc64_machine.py`, `src/tests/e2e_harness.py`, `run_tests.py`, `src/tests/e2e_areas.py`, `.github/workflows/tests.yml`, `src/bc64/testdata/legacy/`
*   **Definition of Done**:
    *   `DEFAULT_MACHINE` is `bc128`, and every user of it follows (command line, web machine, harness, golden updates).
    *   The legacy disc is committed as in §3.1. A shared test helper unpacks it to a temporary file and checks its SHA-256. A short note beside it gives its origin.
    *   The nightly `e2e-bc128` job is removed, since the normal jobs now run bc128. Nightly and manual runs still cover every area at the full tier, through the `e2e` job, which is otherwise unchanged.
    *   The master state after this task works: legacy discs run unchanged on bc128.
*   **Tests expected**: unit: the helper rejects changed bytes. E2e: the legacy disc boots on `bc64+` and `bc128`, and stops on `bc64` as before.
*   **Tests to modify** (all: Decision 9, or F6 for tests that need a legacy disc):
    *   `src/bc64/tests/test_machine_profiles.py` :: `ProfileTests.test_default_profile_is_bc64_plus_with_bc8186_cpu`, `ProfileTests.test_positional_construction_still_works`, `CliTests.test_default_and_both_names` — new default
    *   `src/tests/test_machine_profile_option.py` :: `HarnessMachineTests.test_golden_writer_refuses_on_a_non_default_profile`, `RunTestsMachineTests.test_golden_update_on_a_non_default_machine_exits_2`, `RunTestsMachineTests.test_golden_update_on_bc64_plus_is_allowed` — golden updates belong to the new default
    *   `scripts/tests/test_baseline.py` :: `ArgumentTests.test_default_machine_is_bc64_plus` — new default
    *   `src/tests/test_e2e_machine_profiles.py` :: `test_smoke_session_on_os_disc_runs_on_bc64_plus_and_stops_on_bc64`, `test_bc128_smoke_session_matches_bc64_plus`, `test_bc128_boot_to_halt_instruction_count_matches_bc64_plus` — use the legacy disc
    *   `src/tests/test_e2e_boot_reads.py` :: `test_os_disc_on_bc64_plus`, `test_os_disc_on_bc64_stops_at_kernel` — use the legacy disc, and take the expected number of loaded sectors from that disc, not from the built kernel file
    *   `scripts/tests/test_tests_workflow.py` :: `Bc128WorkflowTests` — its `setUp` and four tests read the removed job (Decision 9):
        *   `test_only_nightly_and_manual_runs`, `test_independent_matrix_after_unit_for_every_selected_area` and `test_clean_tree_and_debug_log_guards_always_run` keep what they check, but on the `e2e` job: the nightly and manual triggers, the matrix over the selected areas, and the two guards. That job also runs on a push, so its condition is the one in the workflow today.
        *   `test_full_tier_on_bc128_without_golden_regeneration` is replaced by a check that the `e2e` job runs its area without a lower tier. The `e2e` job regenerates goldens on failure by design.
        *   `test_default_runs_leave_machine_unspecified` stays as it is.
    *   `src/tests/e2e_areas.py` :: the `MODULE_USES` entry of `test_e2e_machine_profiles` — it boots the legacy disc, not a built one (Decision 9). This is a declaration file, but the test guard protects it

### T3 — Sources, linkers and discs on the 128 layout, bdos 1.5

*   **Goal**: The standard build makes only 128 discs. They boot on bc128, and their programs run at `0x4000`.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `High`
*   **Amended in**: `A2`. **Left to do**: only the ten e2e test programs listed at the end of `Tests to modify`. The rest of T3 is in the working tree. T3's own versions of the ten files are in git tree `e84bb778050d1f00f7d58a07e0e515aee144d646` and are right as they are; take them from there. Then `test_e2e_bdio_buffered`, `test_e2e_random`, `test_e2e_return`, `test_e2e_shared_modules`, `test_e2e_stdmem` and `test_e2e_toolchain` pass with no golden changed, as checked for A2 on a build of that tree.
*   **Pointers**: `src/bdos/bdioh.h`, `src/bdos/bdos.b`, `src/bdos/bdioa.basm`, `src/bdos/bdiofile.b`, `src/bdos/stdmem.b`, `src/bdos/bc128/`, `src/bdos128.py`, `src/bdos/*.b`, `src/bcc64/*.b`, `src/bcc64/*.h`, `src/blink.py`, `src/bcc64/blinklay.b`, `src/bcc64/blink.h`, the manifests, `src/buildos`, `src/makedisc`, `src/build128`, `src/bc64/testdata/e2e/*.b`, `scripts/check_memory_map.py`, `scripts/code_size.py`, `scripts/make_web.py`, `scripts/measurements/pre_lookup.py`, `scripts/measurements/cpu_digest.py`, `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   The address map, the build and the linker rule are as in §2.4. No staging and no legacy value or switch is left.
    *   Each define lives in one file only; `test_bdos_headers.py` checks this and stays as it is.
    *   Constants that are not addresses are unchanged. `format` with system files works.
    *   Every table of every program ends at or below `0xf800`.
    *   Free memory, `malloc` and `mtotal` stop at `0xf800` as in §2.4. The limit has one name in the shared headers.
    *   The shell prints `bDOS 1.5 shell`.
    *   `os128.bdd`, `build128`, `disc128.bddmanifest` and their entry in `make_web.py` are gone.
    *   `check_memory_map.py` checks the 128 map only: programs at `0x4000`, the kernel, page 0, common code and installer.
    *   `e2e_areas.py` counts the installer, the common code and page 0 among the boot sources. Today only the dedicated banked test selects on them, through a pin.
    *   `pre_lookup.py` and `cpu_digest.py` run and report on bc128. Both name `bc64+` directly today, so the new default does not reach them, and the new discs do not boot there.
    *   The ROM is byte-identical to `origin/master`. The source discs build.
*   **Tests expected**: unit: the linker rule (default, `0x4000`, above it, below it, ROM mode); the size and range failures of `bdos128.py`; a change to the installer, the common code or page 0 selects every booting module. E2e: the 128 `os.bdd` boots with `B800 bytes free` and `ls` runs; the largest possible `malloc` ends below `0xf800`, and one byte more returns `NULL`.
*   **Tests to modify**:
    *   `src/tests/test_disc128_manifest.py` :: whole file, delete — there is one system disc (Decision 8)
    *   `src/tests/test_bdos128_build.py` :: `BuiltTests`, `FailureTests` — the staging cases go, the size and entry cases stay with the new sources (F6)
    *   `src/tests/test_disc_manifest_sources.py` :: `test_bdos_sys_is_the_linked_bdos_image_on_every_disc`, `test_every_program_source_is_a_prg_from_a_b_with_main` — `BDOS.SYS` comes from the composed file (F6)
    *   `src/tests/test_bdioh_chain.py` :: `test_command_buffer_fits_between_used_map_and_heap` — 128 addresses (F1)
    *   `src/tests/test_bdioh_disc_full.py` :: `test_bdos_codelimit_is_the_file_buffer_address`, `test_reserved_area_constants`, `test_used_map_does_not_overlap_the_file_buffers` — 128 addresses (F1)
    *   `src/tests/test_xsxi_abi.py` :: `KernelBoundaryTests` — bdio's run and call code is now the 128 one (F6)
    *   `src/tests/test_bcc64_blink_map.py` :: `test_tables_are_contiguous_and_end_at_the_cpu_stack` — BLINK's tables moved (F1)
    *   `src/tests/test_bdos_modules.py` :: `test_object_program_using_module_routines_links_without_unresolved_symbols` — `#code` (F1)
    *   `src/tests/test_blink.py` :: `AssemblerEquivalenceTests`, `ErrorTests`, `FixKindTests`, `LayoutTests`, `MapOutputTests`, `MarkTests`, `OutputTests`, `PaddedObjectTests`, `RealRuntimeTests`, `RelativeRangeTests`, `SizeCheckTests` — default address, and addresses above `0x4000` are now refused (F1)
    *   `src/tests/test_blink_rom.py` :: `LinkAssertTests.test_asserts_work_in_program_mode` — address (F1)
    *   `src/bc/tests/bc_target8186_tests.py` :: `RunTests`; `src/bc/tests/bc_obj_include_tests.py` :: `ObjIncludeTests`; `src/bc/tests/bc_obj_tests.py` :: `ObjTests`; `src/bc/tests/bc_short_var_tests.py` :: `TestEntryDeadCodeObj` — `#code` of the linked programs (F1)
    *   `scripts/tests/test_check_memory_map.py` (the checks of bcOS and the boot loader stay as they are):
        *   the shared maps `GOOD` and the bdos and program tests of `SyntheticMaps`; `LinkedBdosMap`; `FreshBuild` — they build or expect the legacy map: `0x6000`, `0x0f00`, `0x5c00` (F1, F6)
        *   `Bdos128Maps`, whole class, with `GOOD128` — it copies and edits `bc128/layout.h`, which is deleted, expects programs at `0x6000`, refuses `0x4000`, and accepts a tree with no 128 build (F1, F6). Its range and contract checks move to the header that now holds the addresses; none is dropped
    *   `scripts/tests/test_code_size.py` :: `Modules.test_prototypes_and_probe_calls_use_zero_arguments`, `Modules.test_size_is_the_probe_difference_and_nothing_is_written_to_the_root`, `Modules.test_record_and_check_treat_module_rows_like_programs` — probe address (F1)
    *   `scripts/tests/test_make_web.py` :: `NotPublishedDiscTests` — the disc is gone (Decision 8)
    *   `src/tests/e2e_areas.py` :: the boot sources, and the pins of `test_e2e_bdos128` on `disc128.bddmanifest` — the file is deleted, and the Definition of Done widens the boot sources (F6, Decision 8). `test_areas.py` fails on a pin that does not exist
    *   The e2e test programs, all for one reason: both linkers refuse `#code 0x6000`, and programs now run at `0x4000` (F1). Only `#code`, `#heap` and the fixed buffer addresses change, each lowered by `0x2000`. Values that are test data stay, such as the addresses the BOFW program writes into its object:
        *   `src/bc64/testdata/e2e/bdio_buffered_prog.b`
        *   `src/bc64/testdata/e2e/random_prog.b`
        *   `src/bc64/testdata/e2e/return_prog.b`
        *   `src/bc64/testdata/e2e/shared_modules_ac1_prog.b`
        *   `src/bc64/testdata/e2e/shared_modules_bofw_prog.b`
        *   `src/bc64/testdata/e2e/shared_modules_pre_prog.b`
        *   `src/bc64/testdata/e2e/shared_modules_preobj_prog.b`
        *   `src/bc64/testdata/e2e/shared_modules_rdr_prog.b`
        *   `src/bc64/testdata/e2e/stdmem_prog.b`
        *   `src/bc64/testdata/e2e/toolchain_prog.b`

### T4 — Start-up check, program descriptor, refusal both ways

*   **Goal**: A 128 program on a legacy system and a legacy program on the 128 system are refused, each with its message, and the prompt comes back.
*   **Depends on**: `T3`
*   **Complexity**: `High`
*   **Amended in**: `A3`. **Left to do**: only the change of the result code from `0xf5` to `0xfb`. The rest of T4 is in the working tree. Three files change:
    *   `src/bdos/bdioh.h`: the value of `BDIO_FEXEC_NOTBC128` and the comment on result codes, as in the Definition of Done. `bdiofile.b` and `bdioh.b` use the name and stay as they are.
    *   `src/tests/test_bdioh_codes.py` and `src/tests/test_e2e_layout_refusal.py`, as listed in `Tests to modify`.
    *   Then rebuild and run those two modules, `test_bdioh_disc_full`, `test_bdos_headers` and `test_source_line_rules`. No program changes in size and no golden changes.
*   **Pointers**: `src/bc/runtime.basm`, `src/bc/bc_ast.py`, `src/bc/bc_stdlib.py`, `src/bdos/bdiofile.b`, `src/bdos/bdioh.h`, `src/bdos/bdioh.b`, `src/bdos/bc128/bdos7.basm`, `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   Check, descriptor and both messages are as in §2.4 and §3.1, for linked and flat programs.
    *   The comment on result codes in `bdioh.h` lists `0xfb` with the exec codes. It gives `0xf5..0xfe` as the free range again, in the wording it had before this story, and the sentence after it names both values taken inside that range: `0xfb` (not a bc128 program) and `0xfd` (division by zero). `test_bdioh_disc_full.py` :: `test_header_comment_lists_disc_full_and_free_range` then passes and stays unmodified.
    *   Flat output at an address other than `0x4000` is byte-identical to before.
    *   The kernel boots with the check in its runtime.
    *   The entry uses only bc8183 instructions and works when loaded at `0x6000`.
*   **Tests expected**: a new e2e module, registered in `e2e_areas.py`:
    *   a system image linked below `0x4000` is refused by the 128 shell;
    *   legacy disc in A, 128 `utils.bdd` in B, on `bc64+` and `bc128`: `hellowrd` (small) and `texted` (large) print the message; then `ls` still runs;
    *   128 `os.bdd` in A, legacy disc in B: legacy `ls` and `hellowrd` are refused; then the 128 `ls` runs;
    *   `ls` and `texted` run on the 128 disc;
    *   a flat program and a linked program both run.
    *   Unit: the entry section starts with the check and has the descriptor at offset 4 with the linked address; the entry assembles for the bc8183; run at `0x6000` with a legacy slot value, it prints the whole message and returns.
*   **Tests to modify**:
    *   `src/bc/tests/bc_runtime_loader_tests.py` :: `LoaderTests.test_entry_section_is_first_and_holds_the_four_line_head` — the entry is now the check (F4)
    *   `src/bc/tests/bc_target8186_tests.py` :: `RunTests` — it runs linked and flat programs with no ROM and no bdos, so slot `0x37` reads zero and the new entry refuses. The test must set a valid 128 slot value in its memory (F4)
    *   `src/tests/test_bdioh_codes.py` :: `test_retired_and_free_values_are_not_used` — `0xfb` is now used (F3, Decision 11). The test asserts that no bdio code has a value in `0xf5..0xfe` other than `0xfb`. So `0xf5` is checked as free again, `0xfd` stays reserved, and the check on `0xe5` stays. The present `0xf6..0xfe` range is from the first version of T4 and goes
    *   `src/tests/test_e2e_layout_refusal.py` :: the constant `NOT_128` — T4's own new module expects the text with `F5`; it becomes `error: FB not a bc128 program` (Decision 11). Nothing else in the module changes
    *   `src/tests/test_bdos128_build.py` :: `BuiltTests.test_page_zero_routes_fatal_and_eject_to_the_common_area` — slot `0x37` starts at the common entry (F4)
    *   `src/tests/e2e_areas.py` :: the `MODULE_AREA` and `MODULE_USES` entries of T4's new e2e module — the new module must be registered (F8). Add entries only; no existing entry changes

### T5 — Existing e2e tests and goldens on the 128 layout

*   **Goal**: The existing e2e tests prove the same behaviour on the 128 discs.
*   **Depends on**: `T4`
*   **Complexity**: `Medium`
*   **Amended in**: `A2` (`Tests to modify` only)
*   **Pointers**: `src/tests/test_e2e_*.py`, `src/bc64/testdata/`
*   **Definition of Done**:
    *   Tests that only compile, assemble or mask text keep their old sample values (`#code 0x6000`, `bDOS 1.1`); they pass unchanged and are not listed.
    *   Addresses, version text and goldens follow the new layout. No test loses a behaviour it checked, except where the list below says so.
    *   Golden diffs show only the version line, the free-memory line (`9FF5` → `B800`), file sizes and positions, progress dots and the moved `#code` value. Anything else is a defect to look into, not a golden to accept.
*   **Tests expected**: none new; this task converts existing ones.
*   **Tests to modify** (every other e2e module and golden passes unchanged and stays closed):
    *   Goldens, regenerated: the version line and the free-memory line (F1, F5):
        *   `src/bc64/testdata/smoke_transcript.txt`
        *   `src/bc64/testdata/e2e/bdos_boot.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_cat.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_cp_cross_drive.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_cp_same_drive.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_errors.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_hellowrd.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_ls.golden.txt`
        *   `src/bc64/testdata/e2e/bdos_rm.golden.txt`
        *   `src/bc64/testdata/e2e/disc_help.golden.txt`
        *   `src/bc64/testdata/e2e/disc_ls_all.golden.txt`
        *   `src/bc64/testdata/e2e/texted_roundtrip.golden.txt`
    *   Goldens, only the line of progress dots. T4's entry makes every program longer, and bdio prints one dot per 8 sectors loaded (F4):
        *   `src/bc64/testdata/e2e/shared_modules_rdr_run.golden.txt` — only if T4's entry and message come out more than 15 bytes larger than in the prototype; then 6 dots instead of 5. Otherwise leave it alone
    *   The `bDOS 1.1` marker (F5):
        *   `src/tests/test_bc64_smoke.py`
        *   `src/tests/test_e2e_basm_disc_tools.py`
        *   `src/tests/test_e2e_bcc_disc.py`
        *   `src/tests/test_e2e_bdos.py`
        *   `src/tests/test_e2e_utils_disc.py`
    *   The program sources in the test: `#code 0x4000`, with `#heap` and fixed addresses lowered to match (F1):
        *   `src/tests/test_e2e_bc8186_exec.py`
        *   `src/tests/test_e2e_bc_obj.py`
        *   `src/tests/test_e2e_bcc64_bcc_chain.py`
        *   `src/tests/test_e2e_bcc64_blink.py`
        *   `src/tests/test_e2e_bcc64_blink_link.py`
        *   `src/tests/test_e2e_bdio_fdelete.py`
        *   `src/tests/test_e2e_bdos_chain.py`
        *   `src/tests/test_e2e_blocks.py`
        *   `src/tests/test_e2e_conditions.py`
        *   `src/tests/test_e2e_div_zero.py`
        *   `src/tests/test_e2e_frame.py`
        *   `src/tests/test_e2e_precedence.py`
        *   `src/tests/test_e2e_printf.py`
    *   `src/tests/test_e2e_bcc64_blink_errors.py` :: `BlinkErrorTests` — image ends, limits and the size of the runtime in the messages (F1, F4)
    *   `src/tests/test_e2e_bdos_fatal.py` :: `test_fatal_in_program_returns_to_shell` — `#code` (F1). `test_fatal_in_bdio_service_returns_to_shell` and `test_fatal_without_program_reaches_bcos_fatal` write into legacy bdos addresses. `test_e2e_bdos128.py` has both cases for bank 7; delete these two if they add nothing (F6)
    *   `src/tests/test_e2e_bdos128.py` :: all tests: the disc is `os.bdd`, `#code 0x4000`, and headers, objects and the kernel map come from the normal build folders (F1, F6, Decision 8). `test_shell_matches_legacy` compares with the legacy disc; version, free memory and progress dots may differ. `test_slot_one_sector_and_nested_stub` must not fill slot 1, which now holds its own code; use slot 2 and keep the nested call
    *   `src/tests/test_e2e_boot_reads.py` :: `test_longer_kernel_loads_extra_sectors_and_boots`, with the shared constant `KERNEL` and `check_boot` — pads the composed 128 `BDOS.SYS`, boots it on `bc128` instead of `bc64+`, and expects the 1.5 marker (F5, F6)
    *   `src/tests/e2e_areas.py` :: the `MODULE_USES` entry of `test_e2e_bdos_fatal`, with its comment — `random.b` goes when the bdio-service test goes (F6)

### T6 — Web prompt detection and stack marks

*   **Goal**: The web console allows disc swaps at the 128 prompt, and stack marks measure the 128 layout.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Amended in**: `A1` (one Definition of Done line and `Tests to modify`)
*   **Pointers**: `src/bc64/bc64_web.py`, `scripts/make_web.py`, `src/web/worker.js`, `src/bc64/bc64_marks.py`, `scripts/measurements/stack_depths.py`
*   **Definition of Done**:
    *   `at_prompt` sees the shell on a 128 disc and on a legacy disc, and the monitor on both.
    *   The page-0 address comes from the build's symbol map through the site manifest, not from a constant.
    *   That address is an optional addition for `WebMachine`, and `read_map_addresses` still returns the two bcOS addresses. `test_web.py`, `test_web_run_to.py` and `test_web_worker_glue.py` use both this way and stay unchanged.
    *   Stack marks report the kernel, the program image and one entry per bdio call. `stack_depths.py --size-only` works on the 128 build.
*   **Tests expected**: unit: both address pairs; a missing label is named in the error; a call that passes the system entry twice counts once.
*   **Tests to modify**:
    *   `src/tests/test_e2e_web.py` :: `WebPromptTests.test_at_prompt_states`, `WebInspectTests.test_step_at_shell_prompt_and_run_back_to_keyboard_in`, `WebHotSwapTests.test_swap_discs_without_reset` — the shell waits in page 0 (F6), version marker (F5). T5 leaves this file alone
    *   `src/bc64/tests/test_stack_marks.py` :: `StackMarksTests`, with the helpers `RUN` and `machine` — they place bdos at `0x0f00` and programs at `0x6000` (F1, F6)
    *   `src/tests/test_e2e_stack_marks.py` :: `StackMarksTests.test_ls_images_calls_and_stack_bounds` — kernel and program addresses (F1)
    *   `scripts/tests/test_stack_depths.py` :: `StackDepthTests`, its fixtures `setUp` and `manifests` and the tests on them — a hand-made bdos map at `0x0f00`, and `BDOS.SYS` taken from `bdos.prg` (F6)
    *   `scripts/tests/test_make_web.py` :: the shared fixture `write_built`, `ManifestTests.test_manifest_addresses_commit_date_and_rom_version`, `MissingInputTests`, `RealOutputTests` — the site needs one more map and address (F6)
    *   `scripts/tests/test_web_site.py` :: the fixture `write_built` — the same extra map (F6)

### T7 — Documentation and decisions

*   **Goal**: The docs describe the 128 layout as the current one and say how to get and run legacy software.
*   **Depends on**: `T4`, `T5`, `T6`, `T8`
*   **Complexity**: `Medium`
*   **Amended in**: `A4` (the docs merged from master with #356 and #354; `A3` was the result code)
*   **Pointers**: `docs/01-emulator.md`, `docs/03-compiler.md`, `docs/04-bcos.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/07-toolchain-design.md`, `docs/08-web-console.md`, `docs/README.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/*`, `README.md`, the `CLAUDE.md` files, `src/bdos/bdos.md`, comments in `src/bdos/calc.b`
*   **Definition of Done**:
    *   `03-compiler.md` and `06-bcc64.md`: load address, linker rule, start-up check, descriptor, BOF version 2.
    *   G15: version 2, its meaning, and that its records equal version 1. G2 and D24: one current map, programs at `0x4000`; the legacy map marked as that of the releases up to `bc64-v2.0`.
    *   G17: BOF version 2, the default address and the `#code` rule with its exception for system images, and that the kernel map is checked against its 128 limit.
    *   A new decision for this story, `D25` (the last ids in use after the merge are D24, E23, G26, A18, C34 and O6): the owner decisions, the slot test with the rejected port test, the default profile and the exception to G12 for the legacy disc.
    *   `05-bdos.md`: bdos 1.5, both refusals and the limits from §2.4. The table of result codes gets a row for `0xfb` (exec, `not a bc128 program`), and its free values become `0xf5`–`0xfa`, `0xfc` and `0xfe`.
    *   G7: `0xfb` named next to `0xfd`. O4 and `04-bcos.md` keep their lists of fatal codes, because `0xfb` is a bdio result and not a fatal code.
    *   README: which disc runs on which profile, and that legacy programs need the released tools. The `bc64-v2.0` release notes stay as they are.
    *   The roadmap marks step 2.3 done, and #308 mentions slot 1. No GitHub issue is edited.
    *   New text says bc128.
    *   **Two variants of `F_bdio_run`, now one.** #356 describes `bdiosect.basm`, a legacy `bdio_run` and `bdio_fatal`. All three are gone: `bdio_run` in `bdioa.basm` always starts a program through `com_run`, and the common code (`com_run`, `com_fatal`) records the stack pointer and handles a fatal. Places:
        *   `design-decisions.md`: G26 (the kernel-boundary rule and the scope), D13, D19, D24 and the ABI note on `bdio_fatal` in G16
        *   `01-emulator.md`, the ROM-protection text on slot `0x14`; `03-compiler.md`, the notes on `xsxi` in `bdioa.basm`; `05-bdos.md`, the module table, start-up, the pending line and "Fatal escape"
        *   `06-bcc64.md`: the sentence on `test_e2e_basm_prea` no longer names `bdiosect.basm`
        *   `src/bdos/CLAUDE.md`: "Fatal escape" and the rule for a new assembly routine
    *   **The rule to copy each new address into `layout.h`** is removed from the root `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bc81asmc/bcOS/CLAUDE.md`, `05-bdos.md` and D24. The file is gone.
    *   **Sizes and addresses that #356 updated for both layouts** become one set, that of the merged build: root `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bdos/bdos.md`, `05-bdos.md`, `analysis/01-machine.md`, `analysis/03-bcos-bdos.md` and G2.
    *   **Stays as it is**: the before/after tables of #356 in `01-emulator.md` and `06-bcc64.md` and the measurements in G26, because they record that change; and the `cp` text of #354, which holds on the 128 layout too.
*   **Tests expected**: none. No test may parse the docs.
*   **Tests to modify**: `None`

### T8 — Tests of #356 on the single `bdio_run`

*   **Goal**: The tests that came from master with #356 check the one `F_bdio_run` that is left, and none reads a deleted file.
*   **Depends on**: `T3` (in the tree). It shares no file with the work left in T4, so both can run at the same time.
*   **Complexity**: `Medium`
*   **Amended in**: `A4`
*   **Pointers**: `src/tests/test_bdio_frame_args.py`, `src/tests/test_e2e_basm_prea.py`, `src/tests/e2e_areas.py`; for reading: `src/bdos/bdioa.basm`, `src/bdos/bdioh.h`, `src/tests/test_xsxi_abi.py` (`KernelBoundaryTests` has a stand-in for `com_run`)
*   **Definition of Done**:
    *   Only the three test files change; `bdiosect.basm` and `layout.h` do not come back.
    *   No test, comment or declaration names `bdiosect.basm`, `layout.h` or a legacy variant of `bdio_run`.
    *   Addresses used by the converted test (`COM_RUN`, the two fatal-record cells) come from `bdioh.h`, not from the old low addresses.
    *   `test_bdio_frame_args`, `test_xsxi_abi`, `test_areas` and `test_module_uses_scan` pass. So do the e2e modules `test_e2e_basm_prea` and `test_e2e_basm_lib_6`, the second as proof that the removed test's coverage is still there.
*   **Tests expected**: none beyond the conversion below.
*   **Tests to modify** (all: F6, the toolchain builds only the 128 layout, so `bdioa.basm` holds the only `F_bdio_run`):
    *   `src/tests/test_bdio_frame_args.py` :: `BdioRunTests.test_the_bdiosect_variant_passes_the_address_on_and_restores_the_head` — converted and renamed. It takes `F_bdio_run` from `bdioa.basm`, with a stand-in for `com_run` at the address `COM_RUN`. It keeps every check: the program address reaches `com_run` in `csci`, the result is 0, the fatal record is cleared, and the head cell and `xsxi` are restored although the program changed both. The record holds a value other than 0 before the run, so that the check on clearing it means something
    *   `src/tests/test_bdio_frame_args.py` :: `BdioRunTests.test_the_legacy_variant_starts_the_program_and_leaves_the_head_cell_alone` — deleted. A direct call of the program and an unrestored head cell no longer exist; the converted test checks the opposite. The stack pointer is now recorded by `com_run`, and `test_e2e_bdos_fatal.py` and `test_e2e_bdos128.py` cover that by returning from a fatal to the shell
    *   `src/tests/test_bdio_frame_args.py` :: the module docstring, the constants `FATAL_SP` and `FATAL_STACKHEAD`, the shared text `VISIT`, `assert_ended` and imports left unused — as far as the conversion needs it. The other test classes stay as they are
    *   `src/tests/test_e2e_basm_prea.py` :: `BasmPreaTests.test_bdiosect_is_identical_to_bc81asmc_obj` — deleted. Both sections of the fragment are now in `bdioa.basm`, and `test_e2e_basm_lib_6.py` assembles that whole module on the BC64 and compares it with `bc81asmc --obj`. The other three tests stay
    *   `src/tests/e2e_areas.py` :: the `MODULE_USES` entry of `test_e2e_basm_prea` — its two deleted files go from `builds`; `prea.basm`, `basma.basm` and `basm2a.basm` stay

---

## 5. Verification

*   **Build**: `./buildos && ./buildtools && ./buildapps && ./makedisc` in `src/`, then `python3 scripts/check_memory_map.py`.
*   **Unit tests**: `python3 run_tests.py --group unit` — all green.
*   **E2e tests**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`, plus the new module from T4 in full. Never the full tier locally; the nightly run covers it.
*   **Impacted test scope** (run once, in `/grind2` Step 3b): `e2e_areas.py modules --paths <pointers>` selects 124 modules for the core pointers, because bdio, the runtime and the emulator reach everything. Add the test modules named per task.
*   **Observable behaviour**:
    *   `./run` with `os.bdd` and `utils.bdd`: `bDOS 1.5 shell`, `B800 bytes free`, `ls` and `b:texted` work.
    *   The same `utils.bdd` with the released `bc64-v2.0` system disc: `b:texted` prints `needs bDOS 1.5 (bc128)` and `A>` returns.
    *   The released disc in drive B of the 128 system: `b:hellowrd` prints `error: FB not a bc128 program`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal story |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Unattended run: the two assumptions are closed in §3 with their reasons |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | E2e tests are red between T3 and T5, stated in §4 |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed in a task's `Tests to modify` with an AC/decision reason (or `None` is justified) | Yes | From the prototype's unit and quick-tier runs plus a search. A1 repeated the unit group in a git clone, with `build128`, its manifest and `os128.bdd` removed. A2 repeated the unit group and the quick tier on the tree of T3 with T4's prototype, converted the failing modules, and matched every failure to a task's list. Of the slow modules, only those named in the self-review note were run |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | |

**Self-review note**: The switch was built and run in a scratch copy, including both refusals on the released v1.0 and v2.0 discs. The heap limit and the address in the descriptor came from the plan review; they were run in sessions and ten e2e modules, not in a whole quick tier. Not prototyped: code `0xfb` (the prototype used `0xeb`), the BLINK text for version 01 objects, stack marks on bank 7, and most slow full-tier modules. Take extra care with constants that look like addresses (T3) and with the kernel running the start-up check before bdos is installed (T4).

Plan review (codex): 9 accepted, 0 rejected.

Amendment A1: the prototype had not touched the workflow file, and it kept `bc128/layout.h` and `os128.bdd`, so their tests did not fail there. The unit group was run again as described in the table: every failure is covered by a task's list, apart from `test_bdioh_codes.py` :: `test_error_values_are_unique` and `test_bdos_headers.py` :: `test_no_define_is_in_both_a_header_and_a_b_file`. Those two come from shortcuts of the prototype (code `0xeb`, a define in two files), and the plan already rules both out. The deletion of `layout.h` and the changes of T6 were checked by reading only.

Amendment A2: A1 checked test code, not test data. This time the lists come from runs. The start-up check and descriptor of T4 were put on top of T3's tree in a scratch copy and built.

*   **T4**: the unit group fails in exactly the tests listed there.
*   **T5**: 29 quick-tier modules fail. T5's list was applied to them, and all pass except two tests of `test_e2e_bdos128.py`, whose rewrite T5 describes, and the tests listed in T6. `test_e2e_layout_shift.py`, `test_e2e_bdos_cmdtable.py`, `test_e2e_disc.py` and `test_e2e_texted.py` need only new goldens.
*   **T6**: with changed addresses in the marks and a required page-0 map, the unit tests fail only in files listed there. The prompt detection itself was not written.
*   **Slow modules**: the four BLINK link modules of BCC3, the BLINK links of bdos, BASM and BASM2, BASM on the runtime and on `bdioa.basm`, and the shared modules were run in full before the conversion. Only the dots of one golden changed.
    In a second run BASM on objects, frames and the bc8186 forms, one BASM library module and three BCC, BCC2 and BCC3 library modules passed too. The other slow BASM library and BCC corpus modules were not run; a search found no legacy address or text in them.

Amendment A3: checked by reading and searching, not by a build. No bdio result or fatal call uses `0xfb`. The text with `F5` is expected in one test module only, `test_e2e_layout_refusal.py`, and in no golden. The new value replaces one constant byte, so the image sizes in §2.4 stand.

Amendment A4: the failures were repeated on the merged tree. The changes of T8 were tried in a separate clone: `test_bdio_frame_args`, `test_areas`, `test_module_uses_scan` and `test_xsxi_abi` pass. `test_e2e_basm_lib_6` passes on the merged build. `test_e2e_basm_prea` was not run without its fourth test. The places listed for T7 come from a search of the merged docs.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | 2026-12-30 | T2 | `test-conflict`: `Bc128WorkflowTests` requires the nightly `e2e-bc128` job that T2 removes | Accepted. Decision 9 makes the job a duplicate, and T2 already asks for its removal | T2: `test_tests_workflow.py` and `e2e_areas.py` listed, remaining work stated, nightly coverage stated. Three of the four tests move to the `e2e` job, so no guard is lost |
| A1 | 2026-12-30 | T1 | `test-conflict`: `test_bofw_records_flush_rules_and_disc_full` expects a version 01 header from native BOFW | Accepted. F2 and Decision 6 change that byte. A search found no other unlisted test with a version 01 byte | T1: the test listed for that byte only, remaining work stated |
| A1 | 2026-12-30 | Orchestrator | `test-conflict`: look for the same gap in T1 and T3 to T7 | Accepted for T3, T5 and T6. Nothing found for T4 and T7 | T3: `Bdos128Maps` and `e2e_areas.py` added, vague entries named. T5: `e2e_areas.py` added. T6: shared fixtures named, two-address interface kept |
| A2 | 2026-12-30 | T3 | `test-conflict`: ten test programs in `src/bc64/testdata/e2e` need `#code 0x4000`, but are protected and not listed | Accepted. F1 and the linker rule make `#code 0x6000` an error. T3's versions change only the addresses named | T3: the ten files listed by path, remaining work and the source of the finished versions stated |
| A2 | 2026-12-30 | Orchestrator | `test-conflict`: close the same gap for T4, T5 and T6, with full paths and only for files that must change | Accepted for T4 and T5. T6 has nothing missing: its six files are the ones that fail, already with full paths | T4: `e2e_areas.py` added; two text tests in `bc_target8186_tests.py` and `bc_obj_tests.py` removed, since they pass with the new entry. T5: goldens and modules listed one by one. Two progress-dot goldens added, one with a condition. `test_e2e_bcc64_blink_bdos.py` and `test_e2e_shared_modules.py` removed, since they pass unchanged; the `e2e_areas.py` entry named |
| A3 | 2026-12-30 | T4 (owner, PR #361) | Owner decision: the code of "not a bc128 program" is `0xfb` instead of `0xf5` | Accepted. `0xfb` is free as a bdio result and as a bcOS fatal code | Decision 11 added; §2.4, §3.1 and §5 updated. T4: remaining work stated, `test_e2e_layout_refusal.py` listed, the new assertion of `test_bdioh_codes.py` stated. T7: the code table and G7. T1, T2, T3, T5 and T6 are not affected |
| A3 | 2026-12-30 | T4 | `test-conflict`: `test_header_comment_lists_disc_full_and_free_range` requires "0xf5..0xfe free" in `bdioh.h` | Accepted, with no change to the test. With `0xfb` the comment keeps its earlier form | T4: the wording of the comment is in the Definition of Done. The test is not in `Tests to modify` |
| A4 | 2026-12-30 | Merge of master (`e425a3d`) | `test-conflict`: `test_bdiosect_is_identical_to_bc81asmc_obj` reads the deleted `bdiosect.basm` and `layout.h` | Accepted. F6 and T3 removed the overlay; `test_e2e_basm_lib_6.py` covers both sections | T8 added: the test is deleted |
| A4 | 2026-12-30 | Merge of master | `test-conflict`: `BdioRunTests` tests two variants of `F_bdio_run`, and only one is left | Accepted. The remaining one behaves like the former `bdiosect` variant | T8: that test is converted, the legacy one deleted, with the coverage named |
| A4 | 2026-12-30 | Merge of master | `test-conflict`: the entry of `test_e2e_basm_prea` in `e2e_areas.py` names two deleted files | Accepted. `test_areas.py` rightly fails on it | T8: the two paths leave the entry |
| A4 | 2026-12-30 | Merge of master | `missing-task`: the docs changed by #356 and #354 | Accepted. The plan had reserved no decision number, so none clashes | T7: `D25` named, the additional places listed, `T8` added to its dependencies. §2.4: size figures of the merged tree |
| A5 | 2026-12-31 | Orchestrator | `wrong-fact`: T5 lists `shared_modules_ac1_run.golden.txt` with 18 dots instead of 17 | Accepted. After the merge of #356 the test program is one sector shorter (142, not 143), and the golden is the file of `origin/master`, unchanged | T5: the entry removed from `Tests to modify`. Text correction only; no task is reopened |
