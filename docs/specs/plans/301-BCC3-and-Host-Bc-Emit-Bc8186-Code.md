# BCC3 and host `bc` emit bc8186 code (frame `mov` forms) and the bc8186 runtime Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A3`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: Experiment A (#215, PR #314) added the bc8186 frame forms to the ISA, the CPU and `bc81asmc`, and a host-only
    prototype (`bc --obj --cpu bc8186`) whose code was measured out of tree (`src/tests/bc8186_build_lib.py`,
    `scripts/measurements/experiment_a.py`): about -61 % guest instructions for the `texted.b` compile and the `BDOS.SYS` link,
    and linked images 6-9 % smaller. #300 (PR #320) made BASM take the promoted forms (M5: `E3` short-offset frame load/store and
    `E6` `mov xsxi, pp`). The shipped build is still bc8183 code: BCC3 has only the bc8183 templates, the host defaults to the
    bc8183, the runtime does not keep `xsxi`, and the e2e suite, the web console and `./run` boot the `bc64` profile.
*   **Goal**: roadmap step 1.4. Every build of the pipeline (BDOS.SYS, the utilities, the apps, the toolchain, the libraries,
    and the flat builds) is bc8186 code made by the host `bc`; BCC3 emits the same bytes from the same `.IR` (M6); the runtime
    and the bdos assembly modules keep `xsxi` mirroring the stack head under ABI v2; everything runs on the `bc64+` profile,
    which becomes the default; the sizes and the guest instructions are recorded against the #299 baseline.
*   **In scope**: the templates for the promoted forms (word and byte variable load and store, the entry stub), the runtime
    and bdos modules for `xsxi`, the default target and profile switch, the identity and execution tests, the size step, the
    docs and decisions (AC 4).
*   **Out of scope** (flagged, see §3 D-1, D-2): the constant stores (`E5`) and the frame address for `&x` (`E4`) keep their
    existing sequences; their compiler templates belong to #318 (owner, 2026-12-26). The pair offset, the long offset and
    `mov pp, xsxi` stay the M5 measurement question. ABI v3, `enter`/`leave`, peephole rules, a CPU record in BOF.

### 1.1 Technical Summary

*   **Touched projects**: host compiler `src/bc/` (`bc.py`, `bc_ir.py`, `bc_ast.py`, `runtime.basm`), the bdos assembly modules
    `src/bdos/bdioa.basm` and `src/bdos/bdosha.basm`, BCC3 (`src/bcc64/bcc3.b`, `bcc3code.b`, `bcc3.h`), the assembler CLI/API
    default (`src/bc81asmc/bc81asmc.py`), the emulator profile default (`src/bc64/bc64_machine.py`), the e2e harness and
    runner golden rule (`src/tests/e2e_harness.py`, `run_tests.py`), `src/buildos`, the e2e area table, docs.
*   **New patterns**: none. The prototype's design becomes the shipped one, simplified: the runtime's own stack-head moves
    keep `xsxi` (no separate `RT8186` module, no extra `#link`), so `ENTER`/`LEAVE` keep one template for both CPUs.
*   **Removed**: the experiment-A out-of-tree build and its measurement (`bc8186_build_lib.py`, `test_bc8186_build.py`,
    `test_e2e_bc8186_frame.py`, `experiment_a.py`, `test_experiment_a.py`), `src/bc/bc8186/` (`rt8186.basm`, the `bdioa`
    variant), `bc --cpu`.
*   **Infrastructure changes**: none (no CI file change: the CI jobs use the emulator default, which becomes `bc64+`).
*   **End-state observable behaviour**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` builds bc8186 images
    that boot on the default profile; the same discs on `--machine bc64` stop cleanly at the first bc8186 instruction; BCC3
    on the machine writes `.O` files byte-identical to `bc --obj`; variable accesses with an offset of at most 127 are one
    frame instruction.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| host compiler `bc`, runtime (`src/bc/`) | repo owner (bcichonski) |
| BCC3 (`src/bcc64/bcc3*.b`) | repo owner |
| bdos assembly modules (`src/bdos/*a.basm`) | repo owner |
| assembler `bc81asmc`, emulator profiles, e2e harness | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  subgraph Host
    BC[bc.py CLI<br/>target bc8186 only] --> TPL[bc_ir templates<br/>frame forms E3, entry E6]
    EXP[bc_ir.expand<br/>IR -> text, bc8186] --> TPL
    BC --> ASM[bc81asmc<br/>default --cpu bc8186]
    ASM --> RT[runtime.o<br/>stackheadrll8/roll set xsxi]
    ASM --> MODS[bdioa.o / bdosha.o<br/>xsxi at the bdio boundaries]
    ASM --> BLINKPY[blink.py] --> IMG[BDOS.SYS, tools, apps<br/>bc8186 images]
  end
  subgraph BC64 machine, profile bc64+ (default)
    BCC[BCC] --> BCC2[BCC2] --> BCC3[BCC3<br/>bc8186 templates only] --> BLINK[BLINK + RUNTIME.O]
  end
  IMG --> DISCS[os.bdd, bcc.bdd, basm.bdd, utils.bdd, work.bdd]
  BCC3 -. identical .O .-> BC
  ROM[bcOS ROM<br/>bc8183, --cpu bc8183] --> DISCS
```

#### Flow diagram (a variable access and a bdio call)

```mermaid
sequenceDiagram
  participant Entry as program entry stub
  participant F as B function (bc8186)
  participant RT as runtime stackheadrll8
  participant W as F_bdio_call (bdosha)
  participant S as bdio_call stub (bdioa, BDOS.SYS)
  participant D as bdio_dispatch (bdos B)
  Entry->>Entry: head <- __end, xsxi <- head
  F->>RT: ENTER n
  RT-->>F: sys_stackhead += n, xsxi = new head
  F->>F: mov csci, #[xsxi-0x02] (one instruction)
  F->>W: bdio_call(a, csci, dsdi)
  W->>S: os_metacall 0x37
  S->>S: xsxi <- bdos's sys_stackhead
  S->>D: dispatch (frame via ENTER/LEAVE)
  D-->>S: result in csci
  S-->>W: return through bcOS
  W->>W: xsxi <- this program's sys_stackhead, result kept
  W-->>F: return, xsxi = F's head again
  F->>RT: LEAVE n (xsxi = caller's head)
```

### 2.2 External Contracts & Evidence

N/A — Internal story. No external repository, service or API. The "contracts" are in-repo and verified from source (§2.4).

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_machine.py` (`DEFAULT_MACHINE`, `MACHINES`), `src/bc64/bc64_web.py`, `src/bc64.py` | the one default profile every entry point uses (CLI, `./run`, web console, harness when `BC64_E2E_MACHINE` is unset, `baseline.py`) | Change |
| `src/bc81asmc/bc81asmc.py` (`--cpu`, `assemble_text`/`first_pass` default) | default CPU of the assembler (CLI and API); `src/bcos_rom.py` keeps passing `bc8183` | Change |
| `src/tests/e2e_harness.py` (`golden_update_refusal`, `machine_args`), `run_tests.py` (`--machine` help, golden refusal) | goldens belong to the default profile | Change |
| `src/buildos` | boot loader assembled with an explicit `--cpu bc8183`; every other module with the default | Change |
| `src/bc/runtime.basm` (`stackheadrll8`, `stackheadroll`) | the runtime for the bc8186: the head moves also load `xsxi` | Change |
| `src/bdos/bdioa.basm` (`F_bdio_run`, `bdio_call`, `bdio_fatal`) | `xsxi` at the kernel boundaries (from the prototype's variant, minus `mov pp, xsxi`) | Change |
| `src/bdos/bdosha.basm` (`F_bdio_call`) | restores the caller's `xsxi` from its own program's head after the bdio call | Change |
| `src/bc/bc8186/` (`rt8186.basm`, `bdioa.basm`) | prototype files | Delete |
| `src/bc/bc.py` | CLI: always bc8186, flat and object; `--cpu` removed; version line (G9) | Change |
| `src/bc/bc_ir.py` (`BC8186_TEMPLATES`, `frame_operand`, `_frame_move_text`, `RT8186`, `render`, `expand`) | the bc8186 template set; `expand` (the BCC3 oracle) targets the bc8186 | Change |
| `src/bc/bc_ast.py` (`object_entry_text`, flat main entry, `link_names` RT8186 append, long-offset comment) | entry stubs set `xsxi`; no RT8186 link | Change |
| `src/bcc64/bcc3code.b` (`bcc3_var`, `bcc3_func` entry stub), `bcc3.b` (`bcc3_rtname` table), `bcc3.h` (line codes, `BCC3_RT_*`) | BCC3's one template set: bc8186 | Change |
| `src/tests/bc8186_build_lib.py`, `src/tests/test_bc8186_build.py`, `src/tests/test_e2e_bc8186_frame.py`, `scripts/measurements/experiment_a.py`, `scripts/tests/test_experiment_a.py` | experiment-A out-of-tree build (bc8183 vs bc8186), no longer buildable once the shipped modules are bc8186 | Delete |
| `src/tests/e2e_areas.py` (`AREAS`, `MODULE_USES`, `SLOW`/`HAPPY` entries) | drop the deleted module, declare the new one | Change |
| `src/tests/test_e2e_machine_profiles.py` | profile identity: the os.bdd session is now bc64+-only | Change (listed) |
| new `src/tests/test_e2e_bc8186_exec.py` | AC 2 execution tests on the normal build | New |
| `src/bc64/testdata/` (goldens, `smoke_transcript.txt`) | regenerated where the bc8186 images change the output (golden inventory §2.4.7, A2) | Data |
| `src/bc/code_size.csv`, `scripts/code_size.py`, `scripts/measurements/baseline.py` | AC 3 sizes and guest instructions | Reference / data |
| `docs/03-compiler.md`, `docs/06-bcc64.md`, `docs/01-emulator.md`, `docs/02-assembler.md`, `docs/07-toolchain-design.md`, `docs/analysis/01-machine.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`, `docs/specs/memory/design-decisions.md` (G16, G20, G21, new G23), `CLAUDE.md`, `src/bc/CLAUDE.md`, `src/bc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `README.md` | AC 4 | Change |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 Verified facts (from the live code, master `6f8767e`)

*   F1. M5 (owner, 2026-12-22): the promoted forms are `PROMOTED_FORM_KEYS` in `src/bc818x_isa.py`: `mov.frame_load8.short`,
    `mov.frame_load16.short`, `mov.frame_store8.short`, `mov.frame_store16.short`, `mov.xsxi_set`. BASM assembles only these
    (C32). `mov pp, xsxi` (`mov.xsxi_get`), `E4`, `E5` and the long/register/pair offsets are not promoted.
*   F2. The `E3` data operands are `FRAME_REGISTER_NAMES` (`a ci cs di ds ei es`) and `FRAME_PAIR_NAMES` (`csci dsdi esei`):
    `xsxi` itself cannot be stored through a frame form, so with the promoted forms alone `xsxi` can be **set** but never
    **read** into another register. Every boundary that must restore `xsxi` reloads it from a stack-head cell (§2.4.3).
*   F3. The prototype's only use of `mov pp, xsxi` is the `bdio_call` stub of `src/bc/bc8186/bdioa.basm` (saving the
    caller's `xsxi`). `bdio_run` and `bdio_fatal` only set `xsxi` from bdos's `sys_stackhead`.
*   F4. `F_bdio_call` (`src/bdos/bdosha.basm`) is the single program-side wrapper of the bdio metacall (slot `0x37`); the
    only other bcOS-call sites are bcOS functions that do not touch `xsxi`. `bdioa.basm` is linked only into BDOS.SYS
    (`bdio.b` is included only by `bdos.b`).
*   F5. In the bc8183 runtime no assembly module moves `sys_stackhead` except through `stackheadrll8`/`stackheadroll`
    (compiled `ENTER`/`LEAVE`) and the kernel boundaries of `bdioa.basm`. No B source writes `sys_stackhead`.
*   F6. The prototype's `fhrll8`/`fhroll` are `stackheadrll8`/`stackheadroll` plus `mov xsxi, csci` after the head is written
    (`csci` = the new head at that point); `stackheadrll8` preserves `csci`, `stackheadroll` returns the head in `csci`.
*   F7. `bc_ir.expand` is the oracle of BCC3 and of the IR identity tests: `bc_ir_corpus_tests`, `bc_ir_expand_tests` and
    `test_e2e_bcc64_bcc3_forms` compare it with `bc --obj` (CLI) or with BCC3. The BCC3 corpus suites compare BCC3's `.O`
    with `bc --obj` (CLI, `e2e_bcc3_lib.py`). So the CLI and `expand` must target the same CPU.
*   F8. Nothing outside the tests calls `bc.compile`/`bc_ir.render` directly: every build, script and tool runs `bc.py`.
    About a hundred unit-test assertions (`bc_short_var_tests`, `bc_frame_tests`, `bc_ir_ops_tests`, `bc_codegen_tests`, …)
    pin the bc8183 templates through the Python API's `cpu` default.
*   F9. The assembler tests pass `cpu` explicitly wherever they expect a bc8183 rejection; the one CLI case that relies on
    the default rejecting a bc8186 form is `bc81asmc_bc8186_tests :: CliTests.test_bc8183_writes_no_output_and_reports_every_line`.
*   F10. `src/tests/e2e_areas.py modules --paths src/bc/runtime.basm` selects all 116 e2e modules.
*   F11. The BDOS.SYS link fills BLINK's tables to at most 52.4 % (`BL_SECS`, `docs/06-bcc64.md`); this plan adds no runtime
    global, section or module (the head moves change in place).
*   F12. The 16-bit register-register ALU form (`5F k8 pq`) is used by the templates only with `csci` as the first pair
    (`add csci, dsdi`, `sub csci, dsdi`, …), so #315 (a crash when `esei`/`xsxi` is the first pair) is not reachable.
*   F13. The #299 baseline (`docs/01-emulator.md`, "Performance", profile `bc64`): boot 52,742; `texted.b` compile
    368,865,750; `BDOS.SYS` link 42,028,346 guest instructions. `baseline.py` runs on `DEFAULT_MACHINE`.
*   F14 (A2). The e2e modules that compare output with a committed golden (`e2e_harness.check_golden`,
    `test_e2e_layout_shift`'s `compare_masked`, the smoke transcript) are `test_bc64_smoke`, `test_e2e_bcos`,
    `test_e2e_bdio_buffered`, `test_e2e_bdos`, `test_e2e_bdos_cmdtable`, `test_e2e_disc`, `test_e2e_layout_shift`,
    `test_e2e_shared_modules`, `test_e2e_texted` and `test_e2e_toolchain`. `e2e_areas.py modules --paths` for the task
    pointers selects all of them. Of them only `test_e2e_shared_modules` is in `SLOW`; its only `HAPPY` id is
    `SharedModulesTests.test_ac1_texted_plain_includes_defines_to_object_file`. `run_tests.changed_pinned_modules` for
    this story's paths (sources, harness, `e2e_areas.py`, the golden files themselves) pins only `test_e2e_basm_obj_runtime`
    and `test_e2e_basm_lib_6` whole: golden files are not pins. So the quick tier never runs
    `SharedModulesTests.test_rdr_texted_plain_and_includes`, `test_pre_directives_defines_and_includes`,
    `test_pre_object_mode_include_reports_link_then_header` and `test_bofw_records_flush_rules_and_disc_full`. Only the
    full tier runs them (master's `bcc64` area job, the nightly run). Every other golden module is non-slow and runs whole
    in the quick tier.
*   F15 (A2). The only golden bytes that depend on the size of a bc8186 image are the progress dots: `bdio_fbin_internal`
    (`src/bdos/bdiofile.b`) prints one `.` per 8 sectors read, and a program load prints its dot line. `DISC_MASKS` masks
    the catalog size/position fields, the free-sector figure and every dots-only line, so the masked goldens do not depend
    on image sizes. The banner's `… bytes free` figure is the CPU stack pointer (`F_bdio_get_procstackhead`, `ss:si`, in
    `bdioa.basm`) minus `0x6000`, which no template changes (the deleted prototype test pinned it equal for both
    `BDOS.SYS` builds). The unmasked goldens that hold the load-dot line of a program built with the host `bc --btap` (bc8186
    after T3) are `shared_modules_rdr_run`, `shared_modules_pre_run`, `shared_modules_preobj_run`, `shared_modules_bofw_run`,
    `shared_modules_ac1_run` (`test_e2e_shared_modules`) and `bdio_buffered_run` (`test_e2e_bdio_buffered`).
    `toolchain_run`'s load line is empty (a program below 8 sectors) and stays empty when the program shrinks.
*   F16 (A3). Two compiler unit tests reach the CLI (subprocess `bc.py`) and compare it with, or pin, bc8183 output:
    `bc_asm_extensions_tests :: CliTests.test_flag_output_equals_in_process_output` (CLI `.basm` equals an in-process
    `bc.compile` at the API default) and `bc_short_var_tests :: TestEntryDeadCodeObj.test_one_used_entry_is_linked_and_no_other_entry`
    (a `bc --obj` byte read at -1 links the C21 entry `vg8_m1`). `bc.assemble_object` takes an explicit `cpu`, so a bc8183
    object can still be made in process. The A3 sweep (unit group run on the T1-T3 tree; a source scan of `src/bc/tests`,
    `src/bc81asmc/tests`, `src/bc64/tests`, `src/tests`, `scripts/tests` for in-process `bc.compile`/`render`/`expand` against
    the CLI, the C21 names, `--cpu`, `fhrll8`/`fhroll`, `stackvar8*`, the version line and `--machine`/profile defaults) found
    no other test that pins the old CLI/expand/entry output: the BCC3 suites' oracles are the host CLI or `expand` (T4), the
    BASM agreement tests name their CPU, and `scripts/measurements/varaccess.py` (counts C21 calls) has no tests.

#### 2.4.2 Target and profile defaults

*   **Emulator**: the default profile is `bc64+` (bc8186). `bc64` stays selectable for the bc64 release's binaries. One
    constant drives the CLI, `./run`, `WebMachine`, `baseline.py` and the harness when `BC64_E2E_MACHINE` is unset.
*   **Assembler**: `bc81asmc`'s default CPU (CLI and API, one constant) is `bc8186`. The ROM build (`bcos_rom.py`) and the
    boot loader (`buildos`) pass `--cpu bc8183` explicitly, so the ROM and the boot sector stay bc8183 and boot on both
    profiles; every other `.basm` is assembled for the default.
*   **Host compiler CLI**: `bc.py` always targets the bc8186, in flat mode (`.basm`/`--btap`) and object mode (`--obj`);
    `--cpu` is removed; `--tok` and `--ir` are CPU-independent as before. `bc_ir.expand` (and its CLI) target the bc8186.
*   **Python API**: `compile`/`Context`/`render`/`object_entry_text` keep their explicit `cpu` keyword, default `bc8183`: the
    bc8183 template set stays as the frozen reference of the bc64 release's code generation that the existing unit tests pin
    (F8). No build or tool reaches it.
*   **Goldens**: belong to the default profile. A golden write on any other profile is refused (exit 2 in `run_tests.py`,
    an assertion in the writers), with a message naming the default.

#### 2.4.3 The `xsxi` rules (ABI v2, shipped)

*   `sys_stackhead` stays the authoritative cell; `xsxi` mirrors it inside a program. `xsxi` is callee-saved, `esei`
    caller-saved (G16, G21).
*   **Entry**: the object entry stub and the flat main entry set `xsxi` from the new head right after computing it, and push
    nothing.
*   **Frame moves**: `ENTER`/`LEAVE` keep the one template (`cal :stackheadrll8` / the long `stackheadroll` form);
    `stackheadrll8` and `stackheadroll` set `xsxi` to the new head after writing it, keeping their documented outputs (F6).
*   **Kernel boundaries** (BDOS.SYS, `bdioa.basm`):
    *   `bdio_call` stub: sets `xsxi` from bdos's `sys_stackhead` before calling `bdio_dispatch`; it does not restore the
        caller's `xsxi` (it cannot read it, F2).
    *   `bdio_run`: after the program returns, sets `xsxi` from bdos's `sys_stackhead`.
    *   `bdio_fatal` (D19 escape): after restoring bdos's `sys_stackhead`, sets `xsxi` from it.
*   **Program side** (`bdosha.basm`, `F_bdio_call`): after the metacall returns, reloads `xsxi` from its own program's
    `sys_stackhead` (the link resolves the program's cell). The bdio result comes back in `csci` (the `bdio_call` stub's
    contract, "Result in CSCI", `bdioa.basm`), and `F_bdio_call` must return it unchanged in `csci`. `mov xsxi, pp` can
    only copy a pair, and the runtime's `peek16` (IN `dsdi` = address; OUT `csci` = value, `dsdi` = address + 1, `a`
    rubbish) loads the head into `csci`. So the result is kept on the CPU stack around the head load, or the head is
    loaded into a caller-saved pair other than `csci`. `dsdi` and `a` may be clobbered (caller-saved, G16). `esei` is not
    used as the first pair of a 16-bit register-register ALU form (#315). `F_bdio_call` has no frame, so its program's
    head equals the caller's head, and the callee-saved rule holds at the B-callable boundary.
*   Only the promoted forms are used: `mov xsxi, csci` (`E6` set) and the `E3` short forms. Every shipped `.basm` therefore
    still assembles with BASM (`test_e2e_basm_obj_runtime`, `test_e2e_basm_lib_5` for `bdosha`, `test_e2e_basm_lib_6` for
    `bdioa`, compared with `bc81asmc --obj` at its new default).

#### 2.4.4 Templates (host `bc_ir` bc8186 set = BCC3's only set)

| IR op | offset with \|o\| ≤ 127 | offset with \|o\| ≥ 128 |
| :--- | :--- | :--- |
| `LDVW` | `mov csci, #[xsxi±0xHH]` | the bc8183 long runtime form (offset in a pair, sign flag, `cal :stackvarget16`) |
| `LDVB` | `mov ci, #[xsxi±0xHH]`, `mov cs, 0x00` | bc8183 long form (`stackvarget8`) |
| `STVW` | `mov #[xsxi±0xHH], csci` | bc8183 long form (`stackvarset16`) |
| `STVB` | `mov #[xsxi±0xHH], ci` | bc8183 long form (`stackvarset8`) |
| `ENTER`/`LEAVE` | unchanged (`stackheadrll8` below 127, `stackheadroll` form above) | unchanged |
| entry stub | adds `mov xsxi, csci` after the head value is loaded (as the prototype's `object_entry_text`) | — |
| every other op | unchanged; constant stores and `&x` keep their existing sequences (D-1) | — |

*   Offsets are those of the IR (from the current stack head, which `xsxi` mirrors): the IR and BCC2 do not change; the
    recorded IR stays identical for both CPUs.
*   The C21 short entries (`vg16_m2`, `vs16_0`, …) and the short `mov a, k` + `cal :stackvar8*` forms are no longer emitted by
    the bc8186 set. The runtime keeps them (the bc8183 reference set uses them; removing them changes no shipped byte, since
    BLINK's tables already hold them, F11). BCC3 drops their code paths and names.
*   The `.O` of BCC3 equals `bc --obj`'s for every input: same sections, records, externs (fewer runtime externs now) and
    bytes.

#### 2.4.5 Profiles after the switch

*   `bc64+` runs the whole repo build. `bc64` runs the bcOS ROM and the boot loader unchanged and stops cleanly (G20 stop:
    one stderr line, exit 0, `bc64.dmp`) at the first bc8186 instruction of BDOS.SYS.
*   The CI workflows are unchanged: they run on the emulator default.

#### 2.4.6 Measurement (AC 3)

*   Clean rebuild, then `python3 scripts/code_size.py --record` (append-only rows in `src/bc/code_size.csv`; the flat rows and
    the `prg/<stem>` image rows both change) and `python3 scripts/measurements/baseline.py` on `bc64+` for boot, the
    `texted.b` compile and the `BDOS.SYS` link. Results go next to the #299 numbers (F13) with the deltas. Instruction counts
    are deterministic; no timing is needed. If any wall time is quoted, take it from interleaved runs with
    `/proc/loadavg` logged (shared host).
*   Also recorded: BLINK table fill of the BDOS.SYS link (must stay ≤ 80 % per table) and the room left in BASM.PRG,
    BASM2.PRG, BCC3.PRG and the TEXTED slot (sizes shrink; any growth is a finding).

#### 2.4.7 Golden inventory for the bc8186 rebuild (A2, owner exception D-13)

Derived with the repo's own selection (`e2e_areas.py` `MODULE_AREA`/`SLOW`/`HAPPY`, `run_tests.changed_pinned_modules`)
and a source scan for golden comparisons (F14, F15). Listed by module and test, not by count.

| Module | Golden tests (golden files) | Expected to change? | Tier that runs them |
| :--- | :--- | :--- | :--- |
| `test_e2e_shared_modules` (slow) | `SharedModulesTests.test_rdr_texted_plain_and_includes` (`shared_modules_rdr_run`), `test_pre_directives_defines_and_includes` (`shared_modules_pre_run`), `test_pre_object_mode_include_reports_link_then_header` (`shared_modules_preobj_run`), `test_bofw_records_flush_rules_and_disc_full` (`shared_modules_bofw_run`) | yes: load-dot line of a bc8186 program (F15) | **full tier only** |
| `test_e2e_shared_modules` (slow) | `SharedModulesTests.test_ac1_texted_plain_includes_defines_to_object_file` (`shared_modules_ac1_run`) | yes: load-dot line (F15) | quick and happy (`HAPPY` id) |
| `test_e2e_bdio_buffered` | `BdioBufferedTests.test_buffered_write_read_round_trip` (`bdio_buffered_run`) | yes, if the image crosses an 8-sector step (F15) | quick (whole) |
| `test_bc64_smoke` | `SmokeSessionTests.test_built_disc_session_matches_transcript` (`smoke_transcript.txt`) | no (masked, F15) | quick, happy |
| `test_e2e_layout_shift` | `LayoutShiftTests.test_ls_scenarios_match_goldens_and_derived_lines`, `test_hellowrd_scenario_matches_golden`, `test_smoke_session_matches_transcript` (the `bdos_*` goldens, `smoke_transcript.txt`) | no (masked) | quick (whole) |
| `test_e2e_bdos` | `BdosShellTests.*` golden tests, `BdosCpRegressionTests.test_cp_same_drive_creates_identical_copy`, `test_cp_to_other_drive_creates_identical_copy` (`bdos_boot`, `bdos_ls`, `bdos_cat`, `bdos_hellowrd`, `bdos_rm`, `bdos_errors`, `bdos_cp_*`) | no (masked) | quick (whole) |
| `test_e2e_bdos_cmdtable` | `BdosCommandTableTests.test_transcript_matches_golden` (`bdos_cmdtable`, "must never change") | no (masked) | quick (whole) |
| `test_e2e_disc` | `DiscSessionTests.test_ls_all_lists_every_file`, `test_every_utility_prints_usage_and_returns_to_shell` (`disc_ls_all`, `disc_help`) | no (masked) | quick (whole) |
| `test_e2e_texted` | `TextedRoundTripTests.test_save_restart_load_prints_same_lines` (`texted_roundtrip`) | no (masked) | quick (whole) |
| `test_e2e_toolchain` | `ToolchainTests.test_compile_assemble_put_on_disc_and_run` (`toolchain_run`) | no (empty load line, F15) | quick, happy |
| `test_e2e_bcos` | the `bcos_*` golden tests | no (bcOS only; the ROM stays bc8183 byte-identical) | quick (whole) |

*   The gap the owner named is the first row: those golden tests are not in the quick tier, so without D-13 their goldens
    would first fail on master's full tier after the merge.
*   "No" means the golden is not expected to differ. A diff there is a finding: it is regenerated only when the diff is
    nothing but a consequence of the smaller images (named in the PR); anything else is a defect to fix in code, never a
    golden to rewrite.

---

## 3. Key Decisions & Assumptions

*   **D-1 (flagged deviation from Scope bullet 2, owner decision 2026-12-26)**: the constant stores (`E5`) and the frame
    address for `&x` (`E4`) are out of #301 and keep their existing sequences. Their compiler templates moved to
    [#318](https://github.com/bcichonski/bc16/issues/318) (its scope items 5-6 and identity/size ACs: "#301 keeps them on the
    existing sequences"). No new issue. The docs task updates roadmap row 1.9 so it says #318 also covers these templates.
    The pair offset and `mov pp, xsxi` stay the M5 measurement question.
*   **D-2 (M5)**: compiler output uses only the promoted forms. Variable offsets of 128 or more keep the bc8183 runtime long
    form instead of the unpromoted long frame offset; the prototype measured that all 8,851 generated accesses are short, so
    the cost is nil. Whether the long offset is promoted stays with the M5 measurements.
*   **D-3**: the runtime for the bc8186 is `runtime.basm` itself: `stackheadrll8`/`stackheadroll` also load `xsxi` (Scope
    bullet 3, literal). Rejected: the prototype's separate `RT8186` module (`fhrll8`/`fhroll`), which needs a `#link` in
    every object, an `RT8186.O` on `bcc.bdd`, a LINK record in BCC3, two more BLINK globals and a second `ENTER`/`LEAVE`
    template. The runtime is bc8186 code from now on (assembled at the new default).
*   **D-4**: the `bdio_call` stub does not save the caller's `xsxi`; `F_bdio_call` reloads it from its own program's
    `sys_stackhead`. Reason: with the promoted forms `xsxi` cannot be read (F2), and `mov pp, xsxi` would make the shipped
    `bdioa.basm` unassemblable by BASM (contradicting M5 and C32). The rule is explicit (a documented ABI step at one
    wrapper), not a value passed through a scratch cell.
*   **D-5**: the default target flips in one place per tool: emulator `bc64+`, `bc81asmc` `bc8186` (CLI and API), `bc.py`
    CLI bc8186 only (no `--cpu`), `bc_ir.expand` bc8186. The ROM and the boot loader name `bc8183` explicitly. This is how
    "the e2e suite runs on the bc64+ profile" is met: the suite, CI, the web console and `./run` all use the default; CI's
    files do not change.
*   **D-6**: the Python API of `bc` keeps the bc8183 template set behind its `cpu` keyword (default `bc8183`) as the frozen
    reference of the bc64 release's code generation; the unit tests that pin it stay unchanged (F8). Rejected: flipping the
    API default (rewrites about a hundred assertions for no shipped change) and deleting the bc8183 set (same, plus the C21
    tests). A later cleanup may remove it; it is not issue scope.
*   **D-7**: no CPU record in BOF and no mixed-link check (G21 said "#301 adds the CPU record"): the toolchain can no longer
    produce a bc8183 object (both compilers' CLIs are bc8186 only), so there is nothing to refuse; BOF v1, `blink.py` and
    BLINK stay unchanged. G21 is updated accordingly.
*   **D-8**: ABI v2 stays (the prototype's rules ship). ABI v3, `enter`/`leave` IR ops: not in this story (roadmap: only if
    measurements ask for it).
*   **D-9**: experiment A's out-of-tree build and measurement are retired (deleted with their tests): their bc8183 side
    links the shipped `bdioa`/runtime, which are now bc8186 code, so they can no longer be built. Their results stay
    recorded in `docs/analysis/01-machine.md`; the bc8186 numbers of the shipped build come from `baseline.py` (AC 3).
*   **D-10**: the AC 2 execution tests move from the experiment build (`test_e2e_bc8186_frame.py`) to a new light module on
    the normal build (`test_e2e_bc8186_exec.py`); the expected outputs are pinned in the test code, not compared with a
    bc8183 build.
*   **D-11**: size step in scope: the estimated code-length change of all programs is -6 to -9 % (prototype), above the
    2 % threshold, so a clean rebuild, `code_size.py --record` and the size rows in the PR are planned (T7).
*   **D-12**: goldens are regenerated only for the modules whose output changes (per module, `--update-golden --module`),
    reviewed by eye; no full-suite or full-tier run locally (owner rule), except the golden modules of D-13. CI's
    golden-diff artifact and the master full tiers are the backstop.
*   **D-13 (A2, owner exception 2026-12-28, this story only)**: the owner's words: "as an exception run goldens expected to
    fail". Every e2e module that compares with a golden (§2.4.7, F14) is run whole in T6. A module run whole is its full
    tier, so this includes the `test_e2e_shared_modules` golden tests that only the full tier runs. The goldens that the
    bc8186 images change are regenerated in T6. Step 3b adds `test_e2e_shared_modules` whole to the quick-tier impacted
    run. The other golden modules are non-slow and already run whole there. Not affected: everything else stays quick
    tier (no full suite, no full-tier area run, no other slow module beyond the task-owned ones), and the rule "never the
    full tier locally" still holds for every other story.
*   **Assumption A-1** (closed, conservative): "the bc64 profile keeps running the bc64 release's binaries" means the profile
    stays selectable and stops cleanly on the repo's bc8186 discs; no bc64 release binaries are added to the repo or tests.
    The profile identity e2e test is re-scoped to that (T6).
*   **Assumption A-2** (closed): BCC3's size stays within its budget: the bc8186 set removes the C21 entry selection and the
    short runtime path and adds one frame encoder and one entry line; BCC3.PRG itself shrinks as bc8186 code. T4 measures it.
*   **Assumption A-3** (closed): no tracked file pins a disc position or a free-sector figure that depends on image sizes,
    except the masked goldens and the smoke transcript (CLAUDE.md: only `test_e2e_disc` pins positions, by manifest).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Default emulator profile | `bc64+` | the repo build is bc8186 code | `src/bc64/bc64_machine.py` |
| Default assembler CPU (CLI and API) | `bc8186` | every non-ROM source is bc8186; matches BASM | `src/bc81asmc/bc81asmc.py` |
| ROM and boot loader CPU | `bc8183`, explicit | one ROM for every machine (G20); boot sector loadable by both | `src/bcos_rom.py`, `src/buildos` |
| `bc.py` target | bc8186 only, no `--cpu` | "host bc emits bc8186 code only" | `src/bc/bc.py` |
| `bc_ir.expand` target | bc8186 | BCC3 oracle must equal the CLI (F7) | `src/bc/bc_ir.py` |
| Python API `cpu` default | `bc8183` | frozen reference pinned by unit tests (D-6) | `bc.py`, `bc_ir.py`, `bc_ast.py` |
| Frame form use | `E3` short only (\|o\| ≤ 127); `E6` set | M5 | templates, runtime, bdos modules |
| Offsets ≥ 128 | bc8183 runtime long form | M5 (D-2) | templates (host and BCC3) |
| Golden owner | the default profile | goldens follow the build | `e2e_harness.py`, `run_tests.py` |
| Golden modules run whole (owner exception, A2) | the §2.4.7 modules in T6; `test_e2e_shared_modules` whole in Step 3b | owner 2026-12-28 (D-13) | T6, §5 |
| BLINK BDOS.SYS link fill | ≤ 80 % per table | owner (C21/#214) | measured in T7 |

### 3.2 Open Questions

No open questions. The AC-gap questions (constant stores and `&x`, long offsets, the e2e profile, golden handling) were
closed by the owner's 2026-12-26 decision (D-1), M5 (D-2) and conservative readings recorded as D-5, D-12 and A-1..A-3.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Default target and profile: emulator `bc64+`, assembler `bc8186`, goldens follow the default | — | `Medium` |
| `T2` | The runtime and the bdos modules keep `xsxi`; retire the experiment-A build | `T1` | `High` |
| `T3` | Host `bc`: bc8186-only CLI and `expand`, frame templates, entry stubs | `T2` | `High` |
| `T4` | BCC3: the bc8186 template set, byte-identical to `bc --obj` | `T3` | `High` |
| `T5` | AC 2 execution tests on the normal build (`test_e2e_bc8186_exec`) | `T3` | `Medium` |
| `T6` | Profile identity re-scope, goldens and smoke transcript | `T4`, `T5` | `Medium` |
| `T7` | Measurements (sizes, guest instructions, BLINK fill) and docs/decisions | `T6` | `Medium` |

Coding agents run only their own test modules (unit modules with `python3 -m unittest` in the suite folder, e2e modules with
`run_tests.py --group e2e --module NAME --no-build`) and never stash. The impacted run happens once in Step 3b (§5).

### T1 — Default target and profile: emulator `bc64+`, assembler `bc8186`, goldens follow the default

*   **Goal**: the emulator boots `bc64+` by default everywhere and `bc81asmc` assembles for the bc8186 by default; the ROM and
    the boot loader are explicitly bc8183; golden writes belong to the default profile.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Amended in**: `A1` (three more tests that rely on the old defaults, see Tests to modify).
*   **Pointers**: `src/bc64/bc64_machine.py`, `src/bc64/bc64_web.py`, `src/bc64.py` (help text), `src/bc81asmc/bc81asmc.py`,
    `src/buildos` (boot loader line), `src/tests/e2e_harness.py`, `run_tests.py`, `src/tests/test_e2e_web.py` (its two
    `or "bc64"` fallbacks).
*   **Definition of Done**: one default-profile constant (`bc64+`) used by the CLI, `WebMachine`, the harness and
    `baseline.py`; one default-CPU constant (`bc8186`) for the assembler CLI and API; `bcos_rom.py` unchanged (explicit
    bc8183) and `buildos` assembles `boot.basm` with `--cpu bc8183`; `golden_update_refusal` and the runner refuse a golden
    write on any non-default profile with a message naming the default; help texts say so; all outputs on master's sources
    are byte-identical (bc8183 sources assemble the same for either CPU); `--machine bc64` still works.
*   **Tests expected** (unit, own modules: `src/bc64/tests/test_machine_profiles.py`, `src/tests/test_machine_profile_option.py`,
    `src/tests/test_harness_unit.py`, `src/bc81asmc/tests/bc81asmc_cpu_guard_tests.py`, `src/bc81asmc/tests/bc81asmc_bc8186_tests.py`,
    `scripts/tests/test_baseline.py`, `src/bc64/tests/test_cpu_bc8186_registers.py`, `src/bc64/tests/test_cpu_frame_stop.py`,
    `src/bc/tests/bc_cpu8186_tests.py` (A1); e2e: `test_e2e_web`): the default profile is `bc64+` with a bc8186 CPU and `bc64` is still accepted; a bc8186 form
    assembles with no `--cpu` (CLI and API) and is still rejected with `--cpu bc8183`; a golden write on `bc64` is refused
    and on the default is allowed; the web machine's default is bc8186.
*   **Tests to modify**:
    *   `src/bc64/tests/test_machine_profiles.py` :: `ProfileTests.test_default_profile_is_bc64_with_bc8183_cpu` — the default is `bc64+` (D-5).
    *   `src/bc64/tests/test_machine_profiles.py` :: `ProfileTests.test_positional_construction_still_works` — positional construction now yields the default `bc64+` (D-5).
    *   `src/bc64/tests/test_machine_profiles.py` :: `CliTests.test_default_and_both_names` — CLI default is `bc64+` (D-5).
    *   `src/tests/test_machine_profile_option.py` :: `RunTestsMachineTests.test_golden_update_on_a_non_bc64_machine_exits_2` — the refused profile is now any non-default one, e.g. `bc64` (D-5, §2.4.2).
    *   `src/tests/test_machine_profile_option.py` :: `RunTestsMachineTests.test_inherited_variables_are_checked_too` — same rule, inherited variables (D-5).
    *   `src/tests/test_machine_profile_option.py` :: `RunTestsMachineTests.test_golden_update_on_a_non_bc64_machine_is_ignored_for_unit_only_runs` — same rule (D-5).
    *   `src/tests/test_machine_profile_option.py` :: `RunTestsMachineTests.test_golden_update_on_bc64_is_allowed` — allowed on `bc64+` now, refused on `bc64` (D-5).
    *   `src/tests/test_machine_profile_option.py` :: `HarnessMachineTests.test_golden_writer_refuses_on_a_non_bc64_profile` — the writer refuses `bc64`, writes on `bc64+` (D-5).
    *   `src/tests/test_machine_profile_option.py` :: `WebMachineProfileTests.test_default_is_bc64_and_bc64_plus_is_accepted` — the web default is bc8186 (D-5).
    *   `src/tests/test_harness_unit.py` :: `GoldenTests.test_update_mode_writes_golden_silently_on_stdout` — it writes under `BC64_E2E_MACHINE=bc64`, which is now refused; use the default (D-5).
    *   `src/tests/test_e2e_web.py` :: `WebEquivalenceBase` helpers (machine fallback `"bc64"` at both construction sites), used by `WebEquivalenceTests.test_scripted_and_sliced_runs_are_identical`, `WebHotSwapTests.test_swap_discs_without_reset`, `WebPromptTests.test_at_prompt_states`, `WebRewindGuardTests.test_only_the_keyboard_defers_and_state_is_untouched` — the fallback must be the default profile, which will boot the bc8186 os.bdd (D-5).
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` :: `CliTests.test_bc8183_writes_no_output_and_reports_every_line` — its no-flag case now assembles (default bc8186); the explicit `--cpu bc8183` cases stay (D-5).
    *   `scripts/tests/test_baseline.py` :: `ArgumentTests.test_default_machine_is_bc64` — `baseline.py` takes `DEFAULT_MACHINE`, which becomes `bc64+` (D-5).
    *   `src/bc64/tests/test_cpu_bc8186_registers.py` :: `CliRegisterStopTests.test_a_bc8186_register_on_the_bc64_exits_zero_and_dumps` (A1) — it runs `bc64.py` with no `--machine` and expects the bc8183 stop; the default is `bc64+` now (D-5), so the test names `--machine bc64` explicitly. Its assertions (stop line, exit 0, dump, no traceback) stay: the bc64 profile still stops cleanly (G20, §2.4.5).
    *   `src/bc64/tests/test_cpu_frame_stop.py` :: `CliFrameStopTests.test_frame_instruction_on_the_bc64_exits_zero_and_dumps` (A1) — same reason and same change: pass `--machine bc64`, keep every assertion (D-5, G20).
    *   `src/bc/tests/bc_cpu8186_tests.py` :: `Rt8186SourceTests.test_rt8186_assembles_only_for_the_bc8186` (A1) — its first step expects `bc81asmc --obj` with no `--cpu` to reject `rt8186.basm`; the assembler default is `bc8186` now (D-5), so the rejection step names `--cpu bc8183` (the `--cpu bc8186` assembly and the dump checks stay). The whole file is replaced in T3; this keeps it true in between.

### T2 — The runtime and the bdos modules keep `xsxi`; retire the experiment-A build

*   **Goal**: `runtime.basm`, `bdioa.basm` and `bdosha.basm` implement the `xsxi` rules of §2.4.3 with promoted forms only;
    the experiment-A files that assumed a bc8183 shipped `bdioa`/runtime are removed.
*   **Depends on**: `T1` (the modules are assembled at the new default CPU).
*   **Complexity**: `High` (ABI core: every program and the kernel boundary depend on it).
*   **Pointers**: `src/bc/runtime.basm` (`stackheadrll8`, `stackheadroll`), `src/bdos/bdioa.basm`, `src/bdos/bdosha.basm`,
    the prototype variant `src/bc/bc8186/bdioa.basm` (source of the `bdio_run`/`bdio_fatal` changes; delete it),
    `src/tests/bc8186_build_lib.py`, `src/tests/test_bc8186_build.py`, `src/tests/test_e2e_bc8186_frame.py`,
    `scripts/measurements/experiment_a.py`, `scripts/tests/test_experiment_a.py`, `src/tests/e2e_areas.py`.
    Keep `src/bc/bc8186/rt8186.basm` until T3 (the host `--cpu bc8186` path still links it).
*   **Definition of Done**: the head moves set `xsxi` to the new head and keep their documented outputs; the three kernel
    boundaries and `F_bdio_call` follow §2.4.3; no `mov pp, xsxi`, `E4`, `E5` or non-short offset appears in any shipped
    `.basm`; comments state the new rules; 80-character/TextEd line rules hold; the bdioa variant and the experiment-A
    build, measurement and tests are deleted and their `e2e_areas.py` entries removed; the pipeline builds; BASM still
    assembles the changed modules identically to `bc81asmc --obj`.
*   **Tests expected** (own modules: a new unit module for the runtime/bdio `xsxi` contract in `src/bc/tests/` or `src/tests/`,
    `src/bc81asmc/tests/bc81asmc_bc8186_tests.py`, `src/tests/test_source_line_rules.py`; e2e whole: `test_e2e_basm_obj_runtime`,
    `test_e2e_basm_lib_5`, `test_e2e_basm_lib_6`, `test_e2e_bdos_fatal`): on a bc8186 CPU, `stackheadrll8`/`stackheadroll`
    leave `xsxi` = the new head with `csci`/`dsdi` as documented; `F_bdio_call` returns with `xsxi` equal to its program's head
    and the result intact; the stub sets `xsxi` from bdos's head; the shipped modules contain only promoted bc8186 forms (by
    the ISA table, not a count); BASM agreement for runtime, `bdosha` and `bdioa`.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` :: `RealSourceTests.test_runtime_and_the_bdos_modules_are_identical_under_both_cpus` — runtime, `bdioa` and `bdosha` are bc8186 code now and no longer assemble for the bc8183 (D-3, D-4); keep the identity for the modules that stay bc8183-only or restate it as "assembles for the default".
    *   `src/tests/test_bc8186_build.py` :: all tests (`BdioaVariantTests.*`, `SmallBuildTests.*`, `ExperimentPathsTests.*`, `DiscStagingTests.*`) — file deleted with the experiment build (D-9).
    *   `src/tests/test_e2e_bc8186_frame.py` :: `Bc8186FrameTests.test_recursion_nested_arguments_and_long_offsets`, `Bc8186FrameTests.test_bdio_calls_in_all_three_pairings`, `Bc8186FrameTests.test_boot_banner_is_the_same_with_either_bdos_sys`, `Bc8186FrameTests.test_fatal_in_nested_calls_returns_to_the_shell` — file deleted; AC 2 moves to T5 on the normal build (D-9, D-10).
    *   `scripts/tests/test_experiment_a.py` :: all tests (`ArgumentTests.*`, `DeltaTests.*`, `CheckTests.*`, `FormatTests.*`, `ReferenceNoteTests.*`, `StaticCountTests.*`) — file deleted with `experiment_a.py` (D-9).

### T3 — Host `bc`: bc8186-only CLI and `expand`, frame templates, entry stubs

*   **Goal**: every `bc.py` build (flat and object) and `bc_ir.expand` emit the bc8186 set of §2.4.4; the prototype's
    `RT8186` machinery is gone.
*   **Depends on**: `T2` (the runtime's head moves keep `xsxi`).
*   **Complexity**: `High`.
*   **Amended in**: `A3` (two CLI-path compiler unit tests that pin bc8183 output, see Tests to modify; F16).
*   **Pointers**: `src/bc/bc.py`, `src/bc/bc_ir.py`, `src/bc/bc_ast.py`, `src/bc/bc8186/rt8186.basm` (delete; then the
    folder), `src/bc/CLAUDE.md` (short note; full docs in T7), `src/bc/tests/bc_cpu8186_tests.py`.
*   **Definition of Done**: `--cpu` removed and `bc.py` passes the bc8186 explicitly; flat mode supports the bc8186 (frame
    templates, the flat main entry sets `xsxi`); the bc8186 set covers `LDVB`/`LDVW`/`STVB`/`STVW` with short frame forms up
    to 127 and the bc8183 long form from 128, and the entry stub; `ENTER`/`LEAVE` use the common template; no `#link rt8186`;
    `expand` targets the bc8186; the Python API keeps `cpu` with the bc8183 default (D-6); `.IR` output unchanged (byte-
    identical to master for every source); version line per G9; the pipeline builds and BDOS.SYS boots on `bc64+`.
*   **Tests expected** (unit, own modules: a new `src/bc/tests/bc_target8186_tests.py` replacing `bc_cpu8186_tests.py`,
    `bc_obj_tests.py`, `bc_ir_expand_tests.py`, `bc_ir_corpus_tests.py`; e2e: `test_e2e_bc_obj`, `test_e2e_frame`,
    `test_e2e_return`): each var op at offsets 0, ±1, ±127 (frame) and ±128 (long fallback) for byte and word; object and flat
    entries set `xsxi`; no runtime variable-access call for short offsets and no RT8186 link; `--cpu` is a usage error;
    the IR of a source is the same as before the change; a linked bc8186 program runs on `bc64+` and computes the expected
    values (recursion, a frame over 127 bytes); `expand` + `bc81asmc --obj` equals `bc --obj`; (A3) a `bc --obj` program
    with a short-offset byte read links no C21 entry (blink map), as a new test; own modules also
    `bc_asm_extensions_tests.py` and `bc_short_var_tests.py`.
*   **Tests to modify**:
    *   `src/bc/tests/bc_cpu8186_tests.py` :: every test (`TemplateTests.*`, `ProgramTextTests.*`, `CorpusTests.*`, `CliTests.*`, `LinkedRunTests.*`, `Rt8186SourceTests.*`; 27 tests) — the file pins the prototype (`--cpu`, `fhrll8`/`fhroll`, `#link rt8186`, long frame offsets, bc8183 default CLI); replaced by `bc_target8186_tests.py` (D-2, D-3, D-5).
    *   `src/bc/tests/bc_obj_tests.py` :: `ObjTests.test_referenced_runtime_labels_are_extern` — `stackvar8st16` is no longer referenced for a short-offset store (§2.4.4).
    *   `src/bc/tests/bc_obj_tests.py` :: `ObjTests.test_stub_and_cells_head_main_section_with_heap_symbol` — the entry stub gains `mov xsxi, csci` (§2.4.3).
    *   `src/bc/tests/bc_asm_extensions_tests.py` :: `CliTests.test_flag_output_equals_in_process_output` (A3) — it asserts the CLI's `--asm-extensions` `.basm` equals an in-process `bc.compile` at the API default CPU. D-5 makes the CLI bc8186 only and D-6 keeps the API default bc8183, so the two sides now name different targets by design. Change: the in-process compile names the CLI's target (`bc_ir.TARGET_CPU`); the assertion (CLI text = in-process text with the flag, header included) stays. The shared helper keeps the API default for the `ApiTests` that use it.
    *   `src/bc/tests/bc_short_var_tests.py` :: `TestEntryDeadCodeObj.test_one_used_entry_is_linked_and_no_other_entry` (A3) — it builds its object with the `bc --obj` CLI, which no longer emits the C21 short entries (§2.4.4, D-5). The C21 entries stay in the runtime for the bc8183 reference set (§2.4.4, D-6), so the test keeps its intent (blink keeps exactly the referenced entry section) on the bc8183 API path: the object is made in process with `cpu` bc8183 (`bc.compile` in object mode, assembled via `bc.assemble_object` or `bc81asmc --obj`) and linked with blink against `runtime.o` as now; every assertion (`vg8_m1` and `stackoffsclc8` linked, `vg8_m1` the only entry, no `stackvar8gt8`) stays. The bc8186 CLI statement ("links no C21 entry") is a new test (Tests expected), not a rewrite of this one.

### T4 — BCC3: the bc8186 template set, byte-identical to `bc --obj`

*   **Goal**: BCC3 writes, from the same `.IR`, the `.O` that `bc --obj` writes (AC 1, M6), with one template set (bc8186).
*   **Depends on**: `T3` (the host oracle).
*   **Complexity**: `High`.
*   **Pointers**: `src/bcc64/bcc3code.b` (`bcc3_var`, `bcc3_func`'s entry stub), `src/bcc64/bcc3.b` (`bcc3_rtname`),
    `src/bcc64/bcc3.h` (line codes, `BCC3_RT_*`, memory map), `src/bcc64/CLAUDE.md`, the encodings in `src/bc818x_isa.py`.
*   **Definition of Done**: short-offset var ops are the `E3` short frame bytes, offsets from 128 the existing long runtime
    path, the entry stub has the `E6` line; the C21-entry and short-runtime paths and their runtime names are removed; no
    other template changes; BCC3.PRG builds below `#heap 0xd000` and its size is measured (row `bcc64/bcc3`); the existing
    BCC3 identity suites pass against the bc8186 host.
*   **Tests expected** (e2e whole, own modules: `test_e2e_bcc64_bcc3_forms`, `test_e2e_bcc64_bcc3_probe`,
    `test_e2e_bcc64_bcc3_hello`, `test_e2e_bcc64_bcc3_corpus_libs`, `test_e2e_bcc64_bcc3_corpus_programs_1`,
    `test_e2e_bcc64_bcc3_corpus_programs_2`, `test_e2e_bcc64_bcc3_corpus_texted`, `test_e2e_bcc64_bcc3_link_1`; unit:
    `src/tests/test_bcc3_probe_ops.py`): the existing suites are the identity tests of AC 1 (their oracles follow the host);
    add, only if a gap shows, a synthetic-IR case for the ±127/±128 boundaries of byte and word loads and stores on BCC3.
*   **Tests to modify**: `None` — every BCC3 identity oracle is the host (`bc --obj` or `bc_ir.expand`), which T3 switched;
    the expectations do not change.

### T5 — AC 2 execution tests on the normal build (`test_e2e_bc8186_exec`)

*   **Goal**: a light e2e module (tens of seconds) shows that bc8186 programs of the normal build run correctly on the default
    profile: recursion, nested argument lists, bdio calls from nested frames, a frame over 127 bytes, and fatal recovery.
*   **Depends on**: `T3`.
*   **Complexity**: `Medium`.
*   **Pointers**: new `src/tests/test_e2e_bc8186_exec.py` (programs written in the test or under
    `src/bc64/testdata/e2e/`), `src/tests/e2e_areas.py` (`AREAS`, `MODULE_USES`; `HAPPY` only if it is a main flow),
    `src/tests/e2e_harness.py` (helpers), the deleted `test_e2e_bc8186_frame.py` (git history) for program ideas.
*   **Definition of Done**: programs built with the host pipeline in a temp folder, booted on a temp copy of `os.bdd` with the
    default profile; expected output pinned in the test code; locals and arguments checked after bdio calls (proves the
    `F_bdio_call` reload); a division by zero in nested calls prints the D19 line and the shell runs the next command;
    silent (G11); `MODULE_USES` declaration true (`test_module_uses_scan` passes).
*   **Tests expected** (e2e, own module `test_e2e_bc8186_exec` whole; unit `src/tests/test_module_uses_scan.py`,
    `src/tests/test_areas.py`): the behaviours above.
*   **Tests to modify**: `None`.

### T6 — Profile identity re-scope, goldens and smoke transcript

*   **Goal**: the e2e suite passes on the default profile with the bc8186 images; the profile test states what each profile
    runs now.
*   **Depends on**: `T4`, `T5` (final images, including BCC3.PRG on `bcc.bdd`).
*   **Complexity**: `Medium`.
*   **Amended in**: `A2` (owner exception D-13: every golden module of §2.4.7 run whole, including the full-tier-only
    golden tests; the expected goldens regenerated).
*   **Pointers**: `src/tests/test_e2e_machine_profiles.py`, `src/bc64/testdata/` (goldens, `smoke_transcript.txt`),
    `src/*.bddmanifest` (slot `max=` limits), `run_tests.py --group e2e --update-golden --module NAME --no-build` (one module
    per run, default profile only), the golden inventory §2.4.7 and F14/F15, `src/tests/test_e2e_shared_modules.py`,
    `src/tests/test_e2e_bdio_buffered.py` (read only: their goldens change, their code does not).
*   **Definition of Done**:
    *   the profile module checks that the bcOS-only session is identical on both profiles (unchanged) and that booting
        `os.bdd` on `bc64` stops cleanly (stop line, exit 0, dump) while the same session runs on `bc64+`;
    *   on the final T4/T5 build, every golden module of §2.4.7 is run whole (`--module NAME`, which is its full tier):
        `test_e2e_shared_modules` (including its full-tier-only tests `test_rdr_texted_plain_and_includes`,
        `test_pre_directives_defines_and_includes`, `test_pre_object_mode_include_reports_link_then_header`,
        `test_bofw_records_flush_rules_and_disc_full`, plus `test_ac1_texted_plain_includes_defines_to_object_file`),
        `test_e2e_bdio_buffered`, `test_bc64_smoke`, `test_e2e_layout_shift`, `test_e2e_bdos`, `test_e2e_bdos_cmdtable`,
        `test_e2e_disc`, `test_e2e_texted`, `test_e2e_toolchain` and `test_e2e_bcos`;
    *   the goldens expected to change (`shared_modules_rdr_run`, `shared_modules_pre_run`, `shared_modules_preobj_run`,
        `shared_modules_bofw_run`, `shared_modules_ac1_run`, `bdio_buffered_run`) are regenerated per module where they
        differ. Each diff is reviewed by eye and may only change the load-dot line (F15). Then the module is rerun whole
        without `--update-golden` and passes;
    *   a diff in a golden marked "no" in §2.4.7 follows §2.4.7's rule: regenerated only when it is purely an image-size
        consequence, named in the progress notes for the PR; otherwise it is reported as a defect, not rewritten;
    *   no other slow module, no full-tier area run and no full suite is run (D-13 is limited to the golden modules);
    *   every disc builds within its manifest limits.
*   **Tests expected** (e2e, own modules, each run whole: `test_e2e_machine_profiles` and every golden module listed in the
    DoD above): as above. No new tests.
*   **Tests to modify**:
    *   `src/tests/test_e2e_machine_profiles.py` :: `ProfileIdentityTests.test_smoke_session_on_os_disc_is_identical` — the repo's os.bdd is bc8186 code and cannot run on `bc64` by design (A-1, D-5).
    *   golden data (not test code), regenerated where the bc8186 images change the load-dot line (D-12, D-13, F15): `src/bc64/testdata/e2e/shared_modules_rdr_run.golden.txt`, `shared_modules_pre_run.golden.txt`, `shared_modules_preobj_run.golden.txt`, `shared_modules_bofw_run.golden.txt`, `shared_modules_ac1_run.golden.txt`, `bdio_buffered_run.golden.txt`.
    *   any other `src/bc64/testdata/**` golden or `src/bc64/testdata/smoke_transcript.txt` — only under §2.4.7's rule for an unexpected diff (a pure image-size consequence, named in the PR); not test code.

### T7 — Measurements (sizes, guest instructions, BLINK fill) and docs/decisions

*   **Goal**: AC 3 and AC 4.
*   **Depends on**: `T6`.
*   **Complexity**: `Medium`.
*   **Pointers**: `scripts/code_size.py`, `src/bc/code_size.csv`, `scripts/measurements/baseline.py`, `docs/06-bcc64.md` (BLINK
    table method, room table), `docs/01-emulator.md` ("Performance"), `docs/03-compiler.md`, `docs/02-assembler.md`,
    `docs/07-toolchain-design.md`, `docs/analysis/01-machine.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`,
    `docs/specs/memory/design-decisions.md`, `README.md`, `CLAUDE.md` and the component `CLAUDE.md` files.
*   **Definition of Done**:
    *   clean rebuild; `code_size.py --record` rows appended; `baseline.py` (default `bc64+`) numbers for boot, the `texted.b`
        compile and the `BDOS.SYS` link recorded next to the #299 baseline with deltas; BLINK fill of the BDOS.SYS link
        (≤ 80 % per table) and the room of BASM.PRG, BASM2.PRG, BCC3.PRG, TEXTED recorded; a size table ready for the PR;
    *   `docs/03-compiler.md` (target, templates, `xsxi` rules, no `--cpu`, API reference set), `docs/06-bcc64.md` (BCC3
        templates, sizes, BLINK tables), `docs/01-emulator.md` and `docs/02-assembler.md` (defaults), `README.md` and the
        `CLAUDE.md` files (build/run commands, defaults, removed experiment script);
    *   design decisions: G16 (the `xsxi` steps of ABI v2: entry, head moves, kernel boundaries, `F_bdio_call`), G20
        (defaults: `bc64+`, assembler `bc8186`, goldens follow the default), G21 (from prototype to shipped; no CPU record,
        D-7; RT8186 and the variant gone), a new **G23** recording this story's decisions (D-1..D-12);
    *   `docs/analysis/08-roadmap.md` row 1.9: #318 also covers the compiler templates for the constant stores and `&x`
        (owner, 2026-12-26); `docs/analysis/05-bcc.md` "Code generation for the bc8186": what shipped and the numbers.
*   **Tests expected**: none new (no tests on docs text, owner rule); `scripts/tests` and `src/tests/test_source_line_rules.py`
    stay green.
*   **Tests to modify**: `None`.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (all five discs); `scripts/verify.sh --repo .
    --scope build` at each wave barrier.
*   **Unit Tests**: `python3 run_tests.py --group unit < /dev/null` (part of the Step 3b impacted run).
*   **Impacted test scope** (run once, in `/grind2` Step 3b): `scripts/verify.sh --repo . --scope impacted --step-timeout 50`
    (unit + `--group e2e --changed origin/master --tier quick`). `e2e_areas.py modules --paths` for the task pointers selects
    every e2e module (`src/bc/runtime.basm` alone selects all 116, F10), and `e2e_areas.py` itself changes, hence the 50-minute
    step timeout. Plus each task's own modules listed under `Tests expected`, run whole (T4's BCC3 suites, T5's new module,
    T6's profile and golden modules).
*   **Golden tests in full tier (owner exception D-13, A2)**: Step 3b also runs
    `python3 run_tests.py --group e2e --module test_e2e_shared_modules --no-build < /dev/null` (the module whole, so its
    full-tier-only golden tests `SharedModulesTests.test_rdr_texted_plain_and_includes`,
    `test_pre_directives_defines_and_includes`, `test_pre_object_mode_include_reports_link_then_header` and
    `test_bofw_records_flush_rules_and_disc_full` run as well as its `HAPPY` id). This is the only golden module the quick
    tier trims (F14). The other golden modules of §2.4.7 (`test_bc64_smoke`, `test_e2e_bcos`, `test_e2e_bdio_buffered`,
    `test_e2e_bdos`, `test_e2e_bdos_cmdtable`, `test_e2e_disc`, `test_e2e_layout_shift`, `test_e2e_texted`,
    `test_e2e_toolchain`) are non-slow and already run whole in the quick-tier impacted run. Everything else stays quick
    tier: no full suite, no full-tier area run, no other slow module beyond the task-owned modules above.
*   **Observable behaviour**: the default boot of `os.bdd` reaches the shell on `bc64+`; `--machine bc64` stops cleanly in
    BDOS.SYS; a bc8186 `texted.b` compile on the machine produces objects identical to `bc --obj`; `code_size.py` and
    `baseline.py` show smaller images and fewer guest instructions than the #299 baseline; CI `tests` (unit + happy) green on
    the PR, master area jobs as the backstop.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; in-repo facts F1-F13 name their files |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1..A-3 are closed conservative readings, none blocks correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | owner decision D-1 closed the main gap |
| Each Decision states a single committed approach | Yes | rejected alternatives named in D-3, D-4, D-6 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | chain T1→T2→T3→T4/T5→T6→T7 is a real dependency |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed | Yes | profile defaults, golden rule, assembler default, runtime identity, prototype files, obj stub/extern pins, profile identity; A3 sweep (F16): the two CLI-path compiler pins, nothing else |
| Required infra reflected (toggle / bicep) | N/A | no toggle, no Service Bus; CI unchanged (D-5) |

**Self-review note**: the riskiest point is the `xsxi` boundary design (D-4): with only `E3` short and `E6` set, `xsxi` can be
set but never read (F2), so the bdio stub cannot save it and `F_bdio_call` must restore it from its own program's head; T2's
agent must check that no other cross-program entry exists (F4, F5) and keep the shipped modules BASM-assemblable. The second
risk is the CLI/API split in `bc` (D-6): `bc.py` and `bc_ir.expand` are bc8186 while the Python API default stays bc8183 for
the pinned unit tests; any oracle that mixes the API default with the CLI would break, and the known ones (F7) all go through
`expand` or the CLI. Tests-to-modify for unit tests that run `bc.py` and pin template text were found by search
(`bc_obj_tests`); A3 added the two missed CLI-path pins (F16) after a sweep of every test suite found no other. Goldens are regenerated per module (D-12). The
earlier risk that a slow module's golden first fails on master's full tiers is closed by D-13 (A2): the only slow golden
module is `test_e2e_shared_modules` (F14), which T6 and Step 3b run whole.
Plan review (claude): 2 accepted, 1 rejected.
A1: the T1 search for default-reliant tests missed the subprocess runs of `bc64.py` with no `--machine` (the two bc8183-stop
CLI tests) and the `rt8186` no-flag assembly; they are wrong by design of D-5 and now listed in T1. D-5 stays: the AC
("the e2e suite runs on the bc64+ profile") and the owner's bc8186-only rule (2026-12-15) need the default flip; the
other bc8183-stop tests build the CPU directly or pass the profile, so they do not depend on the default.
A2: the golden inventory (§2.4.7) comes from the selection machinery: `MODULE_AREA`, `SLOW`, `HAPPY`,
`changed_pinned_modules` for this story's paths, and a scan for `check_golden`/`compare_masked`/the transcript. It is kept
as modules and tests, with no counts pinned. "Expected to change" rests on F15 (dots are the only size-dependent unmasked
bytes; `bytes free` is the CPU stack pointer). A wrong "no" is caught because T6 runs every golden module whole.
A3: both T3 test-conflicts accepted. Each test reaches the CLI, whose target D-5 flips, while its expectation is the bc8183
API (D-6): one compares the CLI with the API default, one pins a C21 entry the bc8186 set no longer emits (§2.4.4). Neither
change weakens an AC: the CLI/in-process equality and the entry dead-code check keep every assertion, each on a stated CPU.
Sweep for further pins (F16): unit group on the T1-T3 tree fails only these two; the static scan finds none for T3-T5
(T4's oracles follow the host, T5 only adds).

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | 2026-12-26 | T1 (Codex first attempt) | test-conflict: D-5 contradicts `test_cpu_bc8186_registers :: test_a_bc8186_register_on_the_bc64_exits_zero_and_dumps`, `test_cpu_frame_stop :: test_frame_instruction_on_the_bc64_exits_zero_and_dumps` (default bc8183 stop) and `bc_cpu8186_tests :: test_rt8186_assembles_only_for_the_bc8186` (default assembler rejection) | Accepted: each pins the old default, which D-5 deliberately flips (AC: e2e on `bc64+`; owner: bc8186 only). D-5 unchanged. The tests keep their intent: the two CLI stop tests name `--machine bc64` and keep every assertion; the rt8186 test names `--cpu bc8183` for the rejection | T1: `Amended in: A1`, three `Tests to modify` entries, the three modules added to T1's own test modules; §6 self-review note |
| A2 | 2026-12-28 | owner | owner-directive: as an exception, run the goldens expected to fail. T6 lists every golden-comparing e2e test/module whose golden changes with the bc8186 rebuild, including the full-tier-only ones, regenerates them and runs them whole; Step 3b adds exactly those in full tier; record a Decision citing the owner | Accepted (technically possible). Inventory from `e2e_areas.py` (`SLOW`/`HAPPY`), `run_tests.changed_pinned_modules` and a golden-comparison scan: the only full-tier-only golden tests are the non-happy `test_e2e_shared_modules` tests (rdr, pre, preobj, bofw) (slow module, not pinned by the change); the expected changes are the load-dot lines of `shared_modules_*_run` and `bdio_buffered_run` | new F14, F15, §2.4.7 (inventory table), D-12 reworded, new D-13 (owner), §3.1 row; T6: `Amended in: A2`, DoD/pointers/tests/Tests to modify (named golden files); §5: Step 3b adds `test_e2e_shared_modules` whole; §6 notes. T1 untouched (in progress), T7 unchanged |
| A3 | 2026-12-28 | T3 (opus) | test-conflict: `bc_asm_extensions_tests :: CliTests.test_flag_output_equals_in_process_output` compares the bc8186-only CLI `.basm` with an in-process `bc.compile` at the bc8183 API default | Accepted: D-5 (CLI bc8186 only) and D-6 (API default bc8183) deliberately give the two sides different targets; the test keeps its assertion with the in-process side naming the CLI's target (`bc_ir.TARGET_CPU`) | F16; T3: `Amended in: A3`, Tests to modify entry, own modules; §6 |
| A3 | 2026-12-28 | T3 (opus) | test-conflict: `bc_short_var_tests :: TestEntryDeadCodeObj.test_one_used_entry_is_linked_and_no_other_entry` expects the C21 entry `vg8_m1` from a `bc --obj` (CLI) program | Accepted: §2.4.4 removes the C21 entries from the bc8186 set the CLI emits (D-5), while the runtime keeps them for the bc8183 reference set (D-6). The test keeps every assertion on the bc8183 API path (in-process object, `cpu` bc8183, linked with blink); the bc8186 "no C21 entry" statement is a new T3 test. Rejected alternative: restating the test as "links no entry" (drops the entry dead-code check). Sweep (orchestrator request): no other test pins the old CLI/expand/entry output for T3-T5 | F16; T3: Tests to modify entry, Tests expected (new no-C21 test); §6 checklist and note |
