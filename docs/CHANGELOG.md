# Changelog

All notable changes to this project will be documented in this file.
Each entry corresponds to a completed story and is generated from the actual PR diff after
implementation — not from the spec plan.
Entries are ordered by merge date (newest first).

To add entries, run the `generate-changelog-entry` skill (or the `changelog-generator` agent).
It scans `docs/specs/plans/` for `FINAL` plans with no entry here yet, finds each one's merged
PR on GitHub, and drafts from the diff. The format for an entry is in
`docs/changelog-entry-template.md`.

---

## [304] Measure `BDOS.SYS` size and stack depths on bc64+ — 2026-12-29

Tags: `emulator` `bdos` `tests` `docs`
PR: [#344](https://github.com/bcichonski/bc16/pull/344)
Builds on: #211, #301

### What was built
- **`bc64.py --stack-marks FILE`** (new `src/bc64/bc64_marks.py`): writes the deepest CPU stack and bdos variable stack of a session as JSON. Decision **E22**.
- **Collection over the e2e sessions:** `e2e_harness.py` writes marks for each session when `BC64_E2E_STACK_MARKS` names a directory; `scripts/measurements/stack_depths.py` reproduces the whole table after a build.
- **Results** (`docs/01-emulator.md`): `BDOS.SYS` is 13,136 B (shell 1,966, bdio 9,805, libraries 1,365). Deepest use seen: 90 B of bdos variables, 48 B / 59 B of CPU stack in the shell / in a bdio call, 154 B for a whole session (`BCC2.PRG`).
- The BC128 room table in `docs/analysis/01-machine.md` and the outdated `BDOS.SYS` sizes are updated.
- Tests: `test_stack_marks.py`, `test_harness_stack_marks.py`, `test_e2e_stack_marks.py`, `test_stack_depths.py`.

### Key decisions reflected in the diff
- The marks are opt-in wrappers on the `psh`, `cal`/`clr`, `ret` and `E6` handlers. Without the option the decode table is untouched.
- The depths are what the measured sessions reached, not a proven worst case. The M7 proposals (shell in bank 7, a 2 KB common area) are left to the owner.

## [36] Optional ROM write protection (`--protect-rom`) — 2026-12-29

Tags: `emulator` `tests` `docs`
PR: [#346](https://github.com/bcichonski/bc16/pull/346)
Builds on: #63

### What was built
- **`bc64.py --protect-rom[=warn|stop]`**, off by default. `warn` reports a write to the ROM on stderr and lets it through; `stop` refuses it and stops the CPU cleanly with `MEM at XXXX: …, CPU stopped`.
- **Protected ranges** (`src/bc64/bc64_mem.py`) come from the ROM's `.map` file, then a sibling `bcos.map`, then the built-in bcOS 1.3 ranges. The bcOS variables and the table slots `0x14` and `0x37`, which bdos fills at start-up, stay writable. A bad map exits with code 2.
- CPU stores and floppy DMA writes are both checked (`bc818x_cpu.py`, `bc64_io.py`).
- Tests: `test_rom_protect.py`, `test_e2e_rom_protect.py` (a real disc session with no warning), and a check of the default ranges in `test_bcos_rom.py`.

### Key decisions reflected in the diff
- With protection off, `MemBus.write_byte` is unchanged; the checked version is bound to the instance only when the option is given.

## [327] Host `bc` Python API targets the bc8186; the bc8183 templates are removed — 2026-12-29

Tags: `compiler` `tests` `docs`
PR: [#345](https://github.com/bcichonski/bc16/pull/345)
Builds on: #301, #318

### What was built
- `bc.compile`, `Context`, `render` and the other `bc_ast` / `bc_ir` functions have no `cpu` parameter; the API gives the same bc8186 code as the `bc.py` CLI.
- The bc8183 variable templates, the C21 entry table (`SHORT_VAR_ENTRIES`) and their helpers are gone from `bc_ir.py`.
- The compiler unit tests that pinned bc8183 text now check the frame forms. New tests compare API and CLI output (flat and object mode) and the 127/128 offset boundary.
- Decision **G23** extended; it replaces #301's D-6.

### Key decisions reflected in the diff
- The parameter is removed instead of given a new default, because only one value was left.
- The eight C21 entries stay in `runtime.basm`, so shipped output is byte-identical to master `200a1d2`. #220 covers their removal.

## [318] BASM for every bc8186 frame form; `E5` constant stores in both compilers — 2026-12-29

Tags: `assembler` `compiler` `abi` `tests` `docs`
PR: [#342](https://github.com/bcichonski/bc16/pull/342)
Builds on: #300, #301

### What was built
- **BASM:** assembles all bc8186 frame forms: short, long, register and pair offsets for `E3` (load/store), `E4` (address) and `E5` (constant store), and `mov pp, xsxi`. All go through the generated table of `src/basmtab.py`, which is now split into parts of at most 254 characters.
- **Compilers:** in host `bc` and BCC3, a constant load directly followed by a store at offset −127 to +127 becomes one `E5` instruction. The IR does not change.
- **Measured against master `df5847e`:** all programs 308,241 → 299,161 B (−2.95 %), `BDOS.SYS` 13,838 → 13,136 B, `texted.b` compile −1.52 % and `BDOS.SYS` link −1.95 % guest instructions.
- Tests extended: `test_basmtab.py`, `test_e2e_basm_frame.py`, `test_e2e_basm_bc8186_agreement.py`, `test_e2e_bcc64_bcc3_forms.py`, `bc_target8186_tests.py`. Decision **G25**.

### Key decisions reflected in the diff
- `E4` is assembly only: B has no address operator to compile to it. The language part is #341.
- A label between the constant load and the store prevents the combined form.

## [271] Web console CPU window: registers, disassembly, *Step*, *Run to* — 2026-12-29

Tags: `emulator` `tests` `docs`
PR: [#343](https://github.com/bcichonski/bc16/pull/343)
Builds on: #277, #279, #303

### What was built
- **Page:** new `src/web/cpu.js` shows the registers, flags, PC and the instruction at PC, with *Step* and *Run to address*.
- **Worker:** `snapshot`, `step` and `run_to` messages, answered between slices. A failing snapshot gives a notice and never stops the machine.
- **Emulator:** `WebMachine.inspect_cpu()` returns a read-only snapshot; `Bc64.run` and `WebMachine.step` take a stop address (`stop_at`, status `stopped`); new `src/bc64/bc818x_disasm.py` decodes one instruction from the ISA table.
- Tests: `test_web_inspect.py`, `test_web_run_to.py`, `test_cpu_run_to.py`, `test_disasm.py`, `bc81asmc_disasm_tests.py`, and additions to `test_e2e_web.py`. The page's JavaScript state rules have no automated test.

### Key decisions reflected in the diff
- The stop address has a run loop of its own, and a closed window sends nothing, so the normal run stays as it was. Decision **E21**.
- One exception to the owner's cut of debug tools (2026-12-15), for this issue only.

## [28] Host compiler errors name the original file, line and column — 2026-12-29

Tags: `compiler` `tests` `docs`
PR: [#338](https://github.com/bcichonski/bc16/pull/338)

### What was built
- **Source map** (`src/bc/bc_source.py`): keeps the origin of every line through `#include`, included parts and `#define`.
- Syntax, semantic and directive errors, and warnings, print `file:line:col: error: …` with the source line and a caret, in the assembler's format. Syntax errors point to where parsing stopped, not to the start of the function.
- **`bc.py --source-comments`** adds `; file:line` comments to the generated `.basm`; off by default, and refused with `--tok` and `--ir`.
- An "Errors" section in `docs/03-compiler.md` and decision **C34**.
- Tests: `bc_syntax_error_tests.py`, `bc_semantic_error_tests.py`, `bc_source_map_tests.py`, `bc_source_comments_tests.py`.

### Key decisions reflected in the diff
- Host only. BCC and BCC2 already print the original file and line; their column and caret are left out for code size (#337).

## [315] A 16-bit ALU operation with no implied second pair stops the bc8186 cleanly — 2026-12-29

Tags: `emulator` `tests` `docs`
PR: [#335](https://github.com/bcichonski/bc16/pull/335)
Builds on: #215, #303

### What was built
- `src/bc64/bc818x_cpu.py`: the register form of a 16-bit ALU operation whose first pair is `esei` or `xsxi` prints `CLC at XXXX: no implied second pair for …, CPU stopped`, with PC back on the instruction. It used to crash the emulator.
- The bc8183 keeps its own message for a foreign pair. No encoding or assembler change.
- Tests in `test_cpu_bc8186_stop_gaps.py`.

## [303] Emulator performance pass: about 5× faster — 2026-12-29

Tags: `emulator` `devices` `tests` `docs`
PRs: [#336](https://github.com/bcichonski/bc16/pull/336), [#339](https://github.com/bcichonski/bc16/pull/339)
Builds on: #299, #302

### What was built
- **CPU core:** registers and flags are plain ints, a 256-entry decode table is built from `bc818x_isa.py`, the fetch is inlined in the handlers, and the loop without tracing is separate from the traced one. `IOBus` ports are 16-entry lists.
- **Rename:** `bc8183_cpu.py` / `Bc8183` is now `bc818x_cpu.py` / `Bc818x`, since it runs both CPUs.
- **Measured:** the `texted.b` compile went from 315.8 s to 66.8 s natively and from 664.3 s to 129.6 s in Chrome, with equal guest instructions. Tracing is not faster.
- **Tools** in `scripts/measurements/`: `cpu_digest.py` compares the behaviour of two emulator trees, `web_baseline.mjs` runs the baseline workloads in Chrome, and `baseline.py` has `--root`, `--workload` and `--repeat`.
- **#339:** the nominal clock and MIPS of the bc8181–bc8183 and the bc8186 in `docs/01-emulator.md`.
- Tests: `test_cpu_decode_table.py`, `test_cpu_fetch_path.py`, `test_cpu_flag_bits.py`, `test_cpu_register_cells.py`, `test_cpu_run_loops.py`, `test_io_ports.py`.

### Key decisions reflected in the diff
- `Register` objects remain as views on the int cells, so callers and tests keep their API.

## [46] Remove the debug leftovers from the bdos sources — 2026-12-29

Tags: `bdos` `b-stdlib` `apps` `docs`
PR: [#334](https://github.com/bcichonski/bc16/pull/334)

### What was built
- The commented-out debug prints are gone from `bdio.b`, `bdiocat.b`, `bdiofile.b`, `cha.b`, `texted.b` and `stdmem.b`. Build outputs are identical.
- The rule in `src/bdos/CLAUDE.md`: no debug prints in committed code, active or commented out, and no `DEBUG` define.

## [45] Boot loader reads only the sectors `BDOS.SYS` uses — 2026-12-28

Tags: `bdos` `build` `tests` `docs`
PR: [#333](https://github.com/bcichonski/bc16/pull/333)

### What was built
- **`src/ftool_mkdisc.py`** writes the last sector of `BDOS.SYS` into the boot sector (the operand of `mov a, 0xbf` at offset `0x3c`), so the loader reads 109 sectors instead of 160. Decision **D22**. An `.assert` in `boot.basm` fails the build if the instruction moves.
- **Kernel:** an unread variable write, an unused local, a needless copy and an overwritten result are removed (13,865 → 13,838 B).
- Tests: `test_ftool_mkdisc_boot.py`, and `test_e2e_boot_reads.py`, which logs every floppy read of the loader.

### Key decisions reflected in the diff
- The patch happens when the disc is built, so the loader's code does not grow. Anyone who replaces `BDOS.SYS` with a larger one through `ftool importsector` must import `boot.sector` again too.
- Any other boot file is copied unchanged.

## [35] bcOS 1.3: version system call `0x34`, checked by bdos at start-up — 2026-12-28

Tags: `bcos` `bdos` `abi` `tests` `docs`
PR: [#332](https://github.com/bcichonski/bc16/pull/332)

### What was built
- **ROM:** `os_version` in slot `0x34` returns the version in `csci` (`cs` = 1, `ci` = 3) and keeps `a` and `dsdi`. The banner is `bcOS 1.3` and the file is `bcos_v1_3_0.b81`.
- **bdos:** `main` first checks the version and halts with `bDOS needs bcOS 1.3 or newer, this ROM is older` on an older ROM.
- Tests: `bcos_version_tests.py`, and two e2e tests in `test_e2e_bdos.py` for a ROM with an empty slot and one that reports 1.2. Decision **O6**.

### Key decisions reflected in the diff
- bdos reads the slot before it calls it: calling an empty slot on bcOS 1.2 would jump to `0x0000` and boot in a loop.
- New discs need bcOS 1.3.

## [249] PRE `#define` lookup: a hash and assembly hot paths — 2026-12-28

Tags: `compiler` `assembler` `build` `tests` `docs`
PR: [#331](https://github.com/bcichonski/bc16/pull/331)
Builds on: #301

### What was built
- **Define table:** 64 chains, chosen by the low six bits of the sum of all characters of the name (`pre.b`, `pre.h`). Hashing, chain walk and compare are in the new module `src/bcc64/prea.basm`.
- **Measured (guest instructions):** BCC on `ls` 34.35 M → 19.40 M, on `texted` 89.10 M → 43.58 M; BASM on `bdioa` 46.57 M → 21.00 M. `BCC.PRG` and `BASM.PRG` grow by 221 B each.
- **Memory:** both define tables are 512 B larger and start `0x200` lower (BCC `0xcd00`, BASM `0xe500`).
- `scripts/measurements/pre_lookup.py` repeats the numbers. `prea.basm` is on the source discs.
- Tests: `test_prea_module.py`, `test_bcc64_pre_map.py`, `test_e2e_bcc64_pre_hash.py`, `test_e2e_basm_prea.py`, `test_pre_lookup.py`.

### Key decisions reflected in the diff
- An ordered table, comparing from the last character, a linear walk in assembly and a hash in B alone were measured too; decision **C33** records why the hash in assembly won.

## [302] Block copy and fill instructions `cpl`, `cpr`, `fil` — 2026-12-28

Tags: `emulator` `assembler` `b-stdlib` `abi` `tests` `docs`
PR: [#330](https://github.com/bcichonski/bc16/pull/330)
Builds on: #300, #301

### What was built
- **bc8186:** `cpl esei` (`E8 60`), `cpr esei` (`E9 60`) and `fil esei` (`EA 60`). The bc64 profile stops cleanly on them. Decision **G24**.
- **Assemblers:** `bc81asmc` and BASM assemble the three forms to the same bytes.
- **`std`** (`src/bdos/stda.basm`): `memcpy` uses `cpr` when the target overlaps above the source and `cpl` otherwise; `mfill`, and so `mzero`, uses `fil`. The bcOS ROM keeps its loops.
- **Measured against #301:** `BDOS.SYS` link −33.02 %, `texted.b` compile −4.20 % guest instructions.
- Tests: `test_cpu_block.py`, `bc81asmc_block_tests.py`, `test_stda_block.py`.

### Key decisions reflected in the diff
- Each execution handles one byte and repeats at the same PC, so instruction limits and web slices keep working in the middle of a transfer.
- `memcpy`, `mfill` and `mzero` return an unspecified word.

## [239] bcOS `l <addr>` reads the tape's length and file name correctly — 2026-12-28

Tags: `bcos` `tests` `docs`
PR: [#326](https://github.com/bcichonski/bc16/pull/326)

### What was built
- `src/bc81asmc/bcOS/bcoscmd.basm`: loading a tape to an explicit address now skips the saved address first. Before, `l 3000` took that address as the length and ended with a load error.
- `test_e2e_bcos.py` and its tape golden check the load message and that no error is printed.

## [301] BCC3 and host `bc` emit bc8186 code; bc64+ is the default machine — 2026-12-28

Tags: `compiler` `emulator` `assembler` `bdos` `abi` `tests` `docs`
PR: [#328](https://github.com/bcichonski/bc16/pull/328)
Builds on: #211, #215, #299, #300

### What was built
- **Code generation:** the `bc.py` CLI and BCC3 emit bc8186 code only, byte-identical. A variable at offset −127 to +127 is one `E3` frame instruction; larger offsets use the long runtime call. `--cpu` is gone from the compiler.
- **Runtime and bdos (ABI v2):** the stack-head helpers in `runtime.basm`, the `bdio_call` stub, `bdio_run` and `bdio_fatal` keep `xsxi` equal to the stack head; the wrapper `F_bdio_call` reloads the caller's.
- **Defaults:** the emulator boots `bc64+` and `bc81asmc` assembles for the bc8186. The ROM and the boot loader stay bc8183 code.
- **Measured against the #299 baseline:** boot −53.83 %, `texted.b` compile −63.27 %, `BDOS.SYS` link −71.20 % guest instructions. Images are 6–17 % smaller than the bc8183 builds.
- **Removed:** experiment A's separate build (`src/bc/bc8186/`, `bc8186_build_lib.py`, `experiment_a.py` and their tests).
- Tests: `test_e2e_bc8186_exec.py` (recursion, nested arguments, bdio calls, fatal recovery), `test_xsxi_abi.py`, `bc_target8186_tests.py`. Decision **G23**.

### Key decisions reflected in the diff
- Object files carry no CPU field, because there is one compiler target.
- Constant stores (`E5`) and the address form (`E4`) were left to #318, and the Python API's bc8183 default to #327.

## [319] Test suite review; tests run once per story — 2026-12-26

Tags: `tests` `build` `docs`
PR: [#324](https://github.com/bcichonski/bc16/pull/324)
Builds on: #90, #205

### What was built
- **Module-level selection:** `MODULE_USES` in `src/tests/e2e_areas.py` declares what each e2e module runs, inspects and reads, and `--changed` selects only the modules a change can reach. `test_module_uses_scan.py` fails on an undeclared use.
- **`run_tests.py`:** `--timings FILE`, `--module NAME`, and machine-wide test slots (`BC16_TEST_SLOTS`), so parallel runs queue instead of overloading the machine.
- **`scripts/verify.sh`:** `--scope build` builds and checks Python syntax; the default scope runs the unit tests and the impacted quick tier once.
- **Faster modules:** shared setup cuts the BCC3 link modules from 2,467 s to 485 s and the BASM agreement test from 600 s to 342 s.
- **Review record** in `docs/test-review/`: a decision per test, and timings before and after.

### Key decisions reflected in the diff
- One impacted run per delivery, never the full suite locally; the full tiers run on master. Decision **G22**.
- A module without a declaration is selected by every source change.
- Deferred review rows are #322; a runtime trace of `MODULE_USES` is #323.

## [205] Rewrite count and inventory pins of growing sets as rules — 2026-12-23

Tags: `tests`
PR: [#321](https://github.com/bcichonski/bc16/pull/321)
Builds on: #90, #129, #299

### What was built
- **Deleted:** `test_e2e_bcc_disc::test_catalog_is_exactly_the_planned_list` and `test_e2e_utils_disc::test_os_bdd_catalog_is_exactly_the_system_utilities`. The manifest checks already cover them. The one gap, a repeated catalog name, became new rule tests (`test_catalog_names_are_unique_and_match_the_manifest`, `test_os_bdd_catalog_names_are_unique_and_match_the_manifest`).
- **Rewritten as rules:**
  - `test_bdos_modules` / `test_bcc64_modules`: "listed ⊆ sections, sections = globals" instead of an exact routine list; no routine listed twice instead of `len(ALL_FUNCTIONS) == 37`.
  - `test_bcc64_headers::test_modules_exist`: the header glob is not empty and every `.h` has its `.b`.
  - `test_areas`: happy ids are the module's own, in `HAPPY` order; an area with no module is left out (synthetic module list).
  - `test_run_tests::test_group_filtering`: a group gives its suites in build order.
  - `test_code_size::test_repo_discovers_the_known_programs`: every id is a `.b` with `main`, every bdos disc program of the manifests is found, no library is.
  - The utils disc test now checks that no `S`-attribute `.PRG` of `disc.bddmanifest` is on `utils.bdd`.
  - The count lines of `NegatedJrxTests` and `TemplateTests.test_binary_operator_templates` check coverage instead of a number.
- **Kept with a one-line contract comment:** the frozen bc8183 form table (67 forms, `.BAI` ids), the 16-entry opcode nibble space, the 99-byte BOF v1 `HELLO.O`, `run_tests.py`'s suite order, `work.bdd` as system files only, and the 1856 free sectors.

### Key decisions reflected in the diff
- Test-only change: no product code or build output changes. Exact values stay only where they are a real contract, and each says why.
- #205 was folded into #319 by the owner (2026-12-23). Gaps found here that are not count pins are left for #319.

## [300] BASM for the bc8186: generated encoder table, frame `mov` forms, `mov pp` replaces `.mv` — 2026-12-23

Tags: `assembler` `compiler` `bcos` `bdos` `abi` `build` `tests` `docs`
PR: [#320](https://github.com/bcichonski/bc16/pull/320)
Builds on: #215, #299, #119

### What was built
- **Generated encoder table:** `src/basmtab.py` writes BASM's pass 1 and pass 2 tables (`src/bcc64/basmtab.b`, `basm2tab.b`) from `PROMOTED_FORM_KEYS` in `src/bc818x_isa.py`. `--check` fails when the committed tables are stale. Decision **C32**.
- **BASM pass 1** (`basm.b`, `basm.h`): assembles the M5 forms, the `E3` short-offset frame load/store (`mov a, #[xsxi+0x05]`, `mov #[xsxi-0x02], csci`) and `mov xsxi, pp`. A base other than `xsxi` gives `only xsxi is a base`; unpromoted forms and bad numbers give `bad operand`.
- **BASM pass 2** (`basm2.b`, `basm2stm.b`): lays out the generated forms. `mov pp, 0xHHHH` is one 4-byte unit that a BOF record never splits. An unknown form id is an error and leaves no `.O`.
- **`.mv` → `mov pp, :label` / `mov pp, 0xHHHH`** (M17, decision **A18**) in both assemblers. On bc8186 `esei` and `xsxi` work as the pair too. Every `.basm` source (bcOS, `boot.basm`, `bdioa.basm`, `runtime.basm`, the bc8186 variants) and the `bc`/BCC3 templates use it, and `.mv` is now an error.
- **`bc81asmc` fixes:** `.mv af` / `mov af, …` encode again, and pair names match only as whole words (`xsxiValue`, `aci` work as defines).
- **Measurements:** `scripts/measurements/basm_passes.py` reports pass 1 and pass 2 guest instructions net of a boot-and-exit session; numbers in `docs/06-bcc64.md`. `BASM.PRG` grew 26,452 → 28,297 B, `BASM2.PRG` 23,916 → 24,503 B; passes +0.8 % / +0.9 %. 39 rows appended to `src/bc/code_size.csv`.
- **Tests:** `test_basmtab.py`, `test_basm_pass1_tables.py`, `bc81asmc_mov_pp_tests.py`, `test_e2e_basm_frame.py`, `test_e2e_basm2_forms_generated.py`, and `test_e2e_basm_bc8186_agreement.py` (BASM against `bc81asmc --obj --cpu bc8186` for every promoted form and the 252/253-byte record boundary).

### Key decisions reflected in the diff
- Only the M5 promoted forms are in. The `E3` pair offset, `E5` constant stores, `E4` address form and `mov pp, xsxi` went to #318 (roadmap step 1.9). Only the promoted frame family uses the generated table; the bc8183 forms stay hand-written.
- Apart from BASM itself, all binaries are byte-identical to master.

## [70] ftool: run `main()` only under a `__main__` guard — 2026-12-22

Tags: `build` `tests`
PR: [#317](https://github.com/bcichonski/bc16/pull/317)

### What was built
- `src/ftool.py`: `main(argv=None)` reads `sys.argv` when called, `checkargs(no, argv)` takes the list, and the module ends with `if __name__ == '__main__': main()`. Importing it no longer runs a command. Messages and exit codes are unchanged.
- `ftool_mkdisc.py`, `ftool_text.py`: docstrings no longer say that ftool runs on import.
- `test_ftool.py`, `test_ftool_text.py`, `test_ftool_mkdisc_text.py` drop the `_import_ftool()` workaround and pass argument lists to `main(...)`. New `ImportAndEntryPointTests`: a fresh-interpreter import prints nothing and creates no file; script runs still work and still exit 1 on missing arguments.

## [63] Memory bus refuses out-of-range addresses and non-byte values; the CPU stops cleanly — 2026-12-22

Tags: `emulator` `tests` `docs`
PR: [#316](https://github.com/bcichonski/bc16/pull/316)
Builds on: #7

### What was built
- `src/bc64/bc64_mem.py`: `read_byte` / `write_byte` refuse an address outside `0 … size-1` (negative ones included), and `write_byte` refuses a value outside `0x00–0xff`, with the new `MemoryAccessError` (`kind`, `addr`, `value`). The bus never wraps or masks.
- `src/bc64/bc8183_cpu.py`: a refused access inside an instruction prints `MEM at XXXX: <message>, CPU stopped`, exits 0 and writes the dump, like the #7 stack stops. Only the existing exception path catches it (`foreign_register_stop` included).
- Decision **E20** and `docs/01-emulator.md`: the stop does not rewind PC or undo earlier effects of the same instruction (`psh pc`, `mov #pair, pc` while PC > `0xff`, the only reachable bad values).
- Tests: the wrap pins in `test_membus.py` now expect `MemoryAccessError`; new `test_cpu_membus_stop.py` (10 tests) and a `psh pc` CLI test in `test_bc64_cli.py`.

### Key decisions reflected in the diff
- Stop instead of wrap or mask, for both addresses and values (owner to confirm E20). This replaces #7's "MemBus stays a plain bytearray"; the CPU's own wraps (PC, pairs, frames, FDD DMA) are unchanged.

## [215] Experiment A: bc8186 frame instructions (host-only prototype on bc64+) — 2026-12-22

Tags: `emulator` `assembler` `compiler` `abi` `tests` `docs`
PR: [#314](https://github.com/bcichonski/bc16/pull/314)
Builds on: #299

### What was built
- **ISA** (`src/bc818x_isa.py`): register `xs`, the pairs `esei` and `xsxi`, and the bc8186 frame forms `E3`–`E6` (frame load/store, address, constant store, `mov xsxi, pp`), tagged `cpu: bc8186`.
- **CPU** (`src/bc64/bc8183_cpu.py`): executes the new registers and frame forms on `--machine bc64+`, with clean stops at the frame edges. Tests `test_cpu_frame.py`, `test_cpu_frame_stop.py`, `test_cpu_bc8186_registers.py`, `test_cpu_bc8186_stop_gaps.py`.
- **Assembler:** `bc81asmc --cpu bc8186` parses and encodes the forms (`bc81asmc_grammar.py`, `bc81asmc_ast.py`); tests `bc81asmc_bc8186_tests.py` and extended opcode agreement tests.
- **Compiler:** the host-only prototype emitted frame templates with a separate runtime and bdio variant under ABI v2. #301 retired the experimental build, measurement script and tests. The normal build now uses `src/bc/runtime.basm` and `src/bdos/bdioa.basm`, with coverage in `bc_target8186_tests.py`, `test_xsxi_abi.py` and `test_e2e_bc8186_exec.py`.
- **Measurement:** experiment A against the #299 baseline: boot −53.8 %, `texted.b` compile −61.4 %, `BDOS.SYS` link −60.7 % guest instructions; linked images 6–9 % smaller. Results in `docs/analysis/01-machine.md`.
- Decision **G21**; M5 decided by the owner (promote `E3` and `E6`, `docs/analysis/README.md`).

### Key decisions reflected in the diff
- BASM and BCC are untouched (#300, #301); nothing on the bc64 profile changes (102 outputs byte-identical).
- The roadmap row (prototype) was followed instead of the issue's "design note only" (owner, 2026-12-21).
- Known limit: the 16-bit register-register ALU form with `esei`/`xsxi` first ends with an exception, not a clean stop (#315).

## [299] bc64+ machine profiles and ISA feature tags; the bc64 baseline — 2026-12-21

Tags: `emulator` `assembler` `build` `tests` `docs`
PR: [#313](https://github.com/bcichonski/bc16/pull/313)
Builds on: #277, #252

### What was built
- **ISA:** `src/bc8183_isa.py` renamed to `src/bc818x_isa.py`. Each form records its CPU (`cpu`, default `bc8183`). New `CPU_FEATURES` (bc8186 ⊇ bc8183), `cpu_features`, `forms_unavailable_on`, `form_for_bytes`.
- **CPU:** a form the CPU lacks, and an unknown `5F` code (no longer a `KeyError`), stop the machine cleanly with a stderr and trace line, exit 0 and the dump. With the shipped table no guard is installed.
- **Emulator:** `bc64.py --machine bc64` (default, bc8183) / `--machine bc64+` (bc8186); `run(limit)` records `instructions_executed`; `WebMachine` takes an optional `machine`.
- **Assembler:** `bc81asmc --cpu bc8183|bc8186`; a form the CPU lacks gets a positioned error. `src/bcos_rom.py` passes `--cpu bc8183`.
- **Tests:** `run_tests.py --machine NAME` (`BC64_E2E_MACHINE`); golden writes refuse a non-bc64 profile; `test_e2e_machine_profiles` checks byte-identical output on both profiles. New `test_cpu_features.py`, `test_machine_profiles.py`, `bc81asmc_cpu_guard_tests.py`, `test_bcos_rom_cpu.py`, `test_isa_cpu_tags.py`, `test_machine_profile_option.py`.
- **Baseline:** `scripts/measurements/baseline.py`; the bc64 table in `docs/01-emulator.md` (boot 52,742; `texted.b` compile 368,865,750; `BDOS.SYS` link 42,028,346 guest instructions).
- Decision **G20**; docs `01`, `02`, `07`, README and the CLAUDE.md files.

### Key decisions reflected in the diff
- One emulator for both generations and one bc8183 ROM. Code sizes in the baseline come from `code_size.csv` records, not a new run.

## [295] Web console: source discs, `.bdd` upload, responsive width, paper look — 2026-12-11

Tags: `build` `tests` `docs`
PR: [#296](https://github.com/bcichonski/bc16/pull/296)
Builds on: #6, #278, #279

### What was built
- **Source discs:** `pages.yml` runs `./makesrcdisc`; `scripts/make_web.py` writes a `group` (`system` / `source` / `work`) per disc into `manifest.json`, and the drive picker groups them.
- **Upload…** (`.bdd`): the size is checked first (262,144 bytes or a notice), the worker inserts it under the at-prompt rule with no reset, a clashing name gets `-2`, `-3`, …, and a failed insert is rolled back.
- **Layout:** the font is fitted so 80 columns fill the frame (8.5–28 px); rows follow the window height without losing printed lines; the side panel moves below at ≤ 960 px. Minimum width 432 px.
- **Look:** teleprinter paper with tractor-feed margins, IBM Plex Mono Regular in `src/web/fonts/` with its OFL licence (no font CDN), a 16-colour palette with `minimumContrastRatio: 4.5`, a print head that follows the cursor, and an eased paper scroll, both off under `prefers-reduced-motion`.
- Tests in `test_make_web.py`, `test_pages_workflow.py`, `test_web_site.py`; docs `01-emulator.md`, G19, CLAUDE.md and README.

### Key decisions reflected in the diff
- Minimum width 432 px, not 360 px (owner, 2026-12-11). Courier Prime was ruled out: no box-drawing glyphs.
- `.btap` upload stays with #264/#265.

## [6] Web console deploy (GitHub Pages), how-to and decision G19 — 2026-12-10

Tags: `build` `tests` `docs`
PR: [#294](https://github.com/bcichonski/bc16/pull/294)
Builds on: #263, #275, #276, #277, #278, #279

### What was built
- `.github/workflows/pages.yml`: builds the system and the site (`make_web.py` → `dist/web`) on `bc64-v*` tags and `workflow_dispatch`, and deploys to GitHub Pages, independent of `release.yml`. A running deploy is never cancelled. Structural test `scripts/tests/test_pages_workflow.py`.
- `src/tests/e2e_areas.py`: `pages.yml` selects no e2e area (with a trigger test in `test_areas.py`).
- "How to build and run the web console" in `docs/01-emulator.md`; decision **G19** (the Python emulator under Pyodide in a module Web Worker, served as a static site); README and CLAUDE.md notes; `docs/analysis/10-web-console-roadmap.md` steps 1–7 done.

### Key decisions reflected in the diff
- Chrome only for now (owner, 2026-12-10). The acceptance criteria were checked by hand in headless Chromium; there is no committed browser test.

## [279] Web console page MVP (`src/web`) — 2026-12-10

Tags: `build` `tests` `docs`
PR: [#293](https://github.com/bcichonski/bc16/pull/293)
Builds on: #277, #278

### What was built
- `src/web/worker.js` (module worker): loads pinned Pyodide 314.0.8 from jsDelivr, then `manifest.json`, `bc64py.zip`, the ROM and the discs; powers on with `os.bdd` in A and `utils.bdd` in B; runs `WebMachine` in adaptive ~30 ms slices and stops completely while waiting for a key, paused, halted or after an error. Type-ahead capped at 16 KiB; Swap/Eject/Blank re-checked against `at_prompt()`; Reset keeps the discs.
- `index.html`, `app.js`, `style.css`: xterm 6.0.0 with SRI (80 × 25), the console's key map, Reset and Pause/Resume, a status line with instr/s, load progress with *Retry*, a drive panel (changed marker, *Download*, *Swap…* and *Eject* only at a prompt, `beforeunload` warning) and a help panel.
- `src/tests/e2e_areas.py`: `src/web/*` selects no e2e area. Tests `scripts/tests/test_web_site.py` (references resolve, external URLs pinned, SRI valid) and `test_web_worker_glue.py`.

### Key decisions reflected in the diff
- Swap/Eject are allowed at any shell prompt and at the monitor `>` (owner, 2026-12-10). The cursor does not blink, so an idle tab uses no CPU.

## [278] Web console site build (`scripts/make_web.py`) — 2026-12-10

Tags: `build` `tests`
PR: [#292](https://github.com/bcichonski/bc16/pull/292)
Builds on: #277

### What was built
- `scripts/make_web.py` (standard library only) builds `dist/web/`: `bc64py.zip` (the emulator without tests), `rom/`, every `.bdd` in `src/` (`os.bdd` and `utils.bdd` first), `manifest.json` (commit, ROM version, discs, build date, and `readstr_loop` / `var_promptbuf` read from `bcos.map`), and the tracked files of `src/web/`.
- A missing build output gives one `make_web: error:` line and exit 1. The site is built in a temporary folder and swapped in; an existing folder is replaced only when empty or marked `generator: make_web`; an `--out` inside `src/web/` is refused.
- `scripts/tests/test_make_web.py` (29 tests on fake build trees); the root `CLAUDE.md` lists the command.

## [277] Web machine (`bc64_web.py`): keyboard rewind, `at_prompt()`, media hot swap — 2026-12-10

Tags: `emulator` `bcos` `tests` `docs`
PR: [#291](https://github.com/bcichonski/bc16/pull/291)
Builds on: #275, #276

### What was built
- `src/bc64/bc64_web.py`: `NeedInput(BaseException)` and `WebEnvironment` (`media_prompts = False`, type-ahead queue, output buffer). `WebMachine.step(n)` returns `running` / `halted` / `wait`; on `NeedInput` it rewinds PC to the `IN`. `type_keys` maps CR/LF to `0x0d`, `0x7f` to `0x08` and drops escape sequences. `at_prompt()` reports shell / monitor / none from `readstr_loop` and the prompt buffer, read from `bcos.map` (`parse_map`, `read_map_addresses`). `insert_disc` / `insert_tape` raise `MediaNotAllowed` away from a prompt.
- bcOS: `.global readstr_loop` in `bcoslib.basm` (ROM byte-identical).
- Decision **E19** (only the keyboard may defer host input); `docs/01-emulator.md`, `docs/04-bcos.md`.
- Tests: `src/bc64/tests/test_web.py` (rewind, halts, key map, `at_prompt`, map reader) and `src/tests/test_e2e_web.py` (equivalence with `ScriptedEnvironment` under random slices, hot swap, prompt detection, rewind guard).

## [276] Host-managed media: `Environment.media_prompts`, insert/eject on floppy and tape — 2026-12-10

Tags: `emulator` `devices` `tests` `docs`
PR: [#290](https://github.com/bcichonski/bc16/pull/290)
Builds on: #275

### What was built
- `Environment.media_prompts` (default `True`, the console unchanged) in `bc64_env.py`.
- `FloppyDriveV1.insert(drive, path)` / `eject(drive)`: the path is used as given; a swap closes the old handle; an empty drive in host mode reports `0xe2` / `0xe3` and never prompts; the software eject `0xf4` empties the drive in both modes.
- `TapeRecorder.insert(path)` / `eject()`: an eject or swap while a tape file is open gives end-of-tape `0x88`; a bit transfer with no open file does nothing.
- Decision **E18**; `docs/01-emulator.md`. Tests in `src/bc64/tests/test_devices.py`, including a byte-identity check of a host-inserted cassette write against a prompted run.

## [275] Move `Bc64` and `import_rom` into `bc64/bc64_machine.py` — 2026-12-10

Tags: `emulator` `tests` `docs`
PR: [#288](https://github.com/bcichonski/bc16/pull/288)

### What was built
- New `src/bc64/bc64_machine.py` with `Bc64`, `import_rom`, `MEMORY_SIZE`, `TOP_ADDRESS` and `STACK_TOP`, moved verbatim. `src/bc64.py` keeps the console front end and imports them, so the by-path loaders and the count launcher's monkeypatch work unchanged.
- New `src/bc64/tests/test_bc64_machine.py`; `test_isa_single_source.py` guards the new file too.
- `docs/01-emulator.md`, `src/bc64/CLAUDE.md`, `docs/changelog-entry-template.md` name the new location.

## [263] Web console spike: Pyodide in a worker at about 0.5× native — 2026-12-10

Tags: `docs`
PR: [#287](https://github.com/bcichonski/bc16/pull/287)

### What was built
- `docs/analysis/09-web-console.md`: the spike's measurements (Node and Chromium with Pyodide 314.0.8 run the emulator at about 0.5× native; boot ≈0.2 s and `ls` ≈0.9 s after a ≈1.9 s load), the rewind confirmed byte-equal, and slice costs. Findings: a **module** worker is required, Pyodide is vendored, no `TZ` fix is needed. Chrome is the only supported browser.
- The spike code itself stays on the unmerged branch `ai/spike/263-pyodide-worker` (`spike/web-console/`).

### Key decisions reflected in the diff
- Option A (sliced loop with the `IN` rewind) confirmed; option B is not needed.

## [252] Split the oversized sources so every source fits one disc file — 2026-12-09

Tags: `compiler` `assembler` `bcos` `bdos` `build` `tests` `docs`
PR: [#281](https://github.com/bcichonski/bc16/pull/281)
Builds on: #129, #106, #107

### What was built
- **Part files in B (C31):** in object mode (`bc --obj`, `--ir`, `--tok`) `#include X.b` with no `X.h` pastes `X.b` as a part of the module (no link, its functions global, `main` may be in it); neither file is `object mode: #include X.b: neither X.h nor X.b found`; an include cycle is an error. PRE's object mode and BCC2 follow the same rule. New tests `src/bc/tests/bc_part_include_tests.py`.
- **Part files in assembler (A17):** `#include NAME.basm` pastes the lines of a part in `bc81asmc` (`bc81asmc_pre.py`, a `LineMap` reports diagnostics with the part's file and line) and in BASM on the BC64. New tests `src/bc81asmc/tests/bc81asmc_part_tests.py`, `src/tests/test_e2e_basm_parts.py`, `test_e2e_bcc64_bcc_parts.py`.
- **Sources split** at logical boundaries: `bdio.b` → `bdiocat.b`, `bdiofile.b`, `bdiorw.b`; `bcc2.b` → `bcc2expr.b`, `bcc2stmt.b`; `bcc3.b` → `bcc3code.b`; `blink.b` → `blinklay.b`; `basm2.b` → `basm2stm.b`. The objects are byte-identical.
- **bcOS ROM from modules (G18):** `bcos.basm` is the `.org 0x0000` main file with the contract labels and asserts; `bcoslib`, `bcostape`, `bcosmem`, `bcoscmd` and `bcosmon.basm` are relocatable modules named by `#link`. `src/bcos_rom.py` builds them with `bc81asmc --obj` and links with the new host-only `blink.py --rom` mode (`--assert-file` checks the module asserts at link); the joined flat text must assemble to the same ROM bytes, else the build fails. `buildos` calls it. New tests `src/tests/test_bcos_rom.py`, `test_blink_rom.py`.
- `scripts/make_source_discs.py` lists the new part files; docs `02`–`06`, the `CLAUDE.md` files and the design decisions updated.

### Key decisions reflected in the diff
- Owner (#252): split by `#include .b` parts first, new `.o` modules only where that fails; a header still marks a library (C13 unchanged), so no existing build changes.
- bcOS uses `.o` modules (owner, A5), not pasted parts; `bcos.map` now holds only the globals, local labels are in `bcos.lst`.

---

## [232] bcOS upchar converts z to Z — 2026-12-09

Tags: `bcos` `tests` `docs`
PR: [#280](https://github.com/bcichonski/bc16/pull/280)

### What was built
- `src/bc81asmc/bcOS/bcos.basm`: `upchar`'s upper bound is `sub 0x7b` (was `0x7a`), so `z` becomes `Z`; every other byte is unchanged and `ci` holds the old `a`. Comment and the `docs/04-bcos.md` table row updated.
- New unit test `src/bc81asmc/tests/bcos_upchar_tests.py` (every byte value) and e2e `src/tests/test_e2e_upchar_z.py`: a program and a file name typed with a lower-case `z` reach the upper-case name on the disc.

---

## [257] Reflow every BC64 source to at most 80 characters per line — 2026-12-09

Tags: `bdos` `bcos` `compiler` `tests` `docs`
PR: [#261](https://github.com/bcichonski/bc16/pull/261)
Builds on: #129, #260

### What was built
- Every tracked `.b`, `.h` and `.basm` in `src/bdos/`, `src/bcc64/`, plus `src/bc/runtime.basm` and `bcos.basm`, is reflowed to TextEd lines of at most 80 characters (calls and conditions broken after a comma or operator, comments rewrapped, long string tables as adjacent literals, long `.db` lists split); the generated code is unchanged.
- New test `src/tests/test_source_line_rules.py` (`SourceLineRulesTests`): finds the sources by pattern and checks the `ftool_text` line rules (≤ 80 characters, tab and printable ASCII only, no line of exactly one space).
- The rule is written down in the root, `src/bdos`, `src/bcc64` and `src/bc81asmc` `CLAUDE.md` files.

### Key decisions reflected in the diff
- A function header cannot span lines in the host `bc`, so long parameter lists are shortened or passed through memory (as `bdio_new_fdesc` does).

---

## [260] Adjacent string literals join at compile time (bc and BCC) — 2026-12-09

Tags: `compiler` `tests` `docs`
PR: [#262](https://github.com/bcichonski/bc16/pull/262)
Builds on: #106, #108

### What was built
- C-style join: `"ab" "cd"` is `"abcd"`, in `bc`'s grammar (`conststring`, flat, object and IR modes), in `bc.py tokenize` (`--tok`) and in BCC's lexer (`bcc.b`). A joined literal is one `STR` with the file and line of its first piece; `.TOK`, BCC2 and BCC3 are unchanged.
- Blanks, blank lines, comment lines and token-less directives may sit between pieces; a `LINK`/`ADDR` item ends a pending literal. A string next to an identifier, number or char literal is `only string literals can be joined`; the joined length stays at most 254 bytes (D17).
- BCC gets the join buffer `BCC_JBUF` (256 bytes, `bcc.h`); BCC.PRG grows by 557 bytes to 21,393 (row in `code_size.csv`).
- Tests `src/bc/tests/bc_string_join_tests.py` and e2e `src/tests/test_e2e_bcc64_bcc_join.py`; C30 and `docs/03-compiler.md`, `docs/06-bcc64.md`.

### Key decisions reflected in the diff
- Owner: adjacent literals rather than a `..` operator, and the 254-byte limit stays (the `STRW` clause of the AC is moot).

---

## [108] BCC3, pass 3 of the B compiler on the BC64 (.IR to .o) — 2026-12-08

Tags: `compiler` `apps` `build` `tests` `docs`
PR: [#256](https://github.com/bcichonski/bc16/pull/256)
Builds on: #107, #131, #118

### What was built
- New program `src/bcc64/bcc3.b` + `bcc3.h` (BCC3.PRG on `bcc.bdd`): `bcc3 [d:]name` reads `NAME.IR` and writes `NAME.O`, byte-identical to `bc --obj`. Read 1 lays out symbols, label offsets and string/function labels; read 2 writes the object op by op through BOFW, with the op templates as byte strings and same-section jumps filled in place.
- Errors `NAME.IR: error: <function>: <text>`; on error the `.O` is deleted and the `.IR` kept, on success the `.IR` is deleted.
- A string literal is at most 254 bytes in `bc` (every mode), `bc --tok` and BCC3 (`string longer than 254 bytes`, D17); BASM's and BASM2's long table literals are split to fit.
- Discs: `BCC3.PRG` and `CAT.PRG` on `bcc.bdd`; `LS`, `CP`, `RM`, `CAT` on `basm.bdd`.
- Size: 20,390 bytes linked (flat 20,396), 10,250 under the 30,640-byte budget. The helloworld step is about 3.43 M instructions.
- E2E tests `src/tests/test_e2e_bcc64_bcc3_*.py`: corpus identity, the op probe, forms, errors, the full session (TextEd → `bcc` → `bcc2` → `bcc3` → `blink`), and links on the BC64 whose `NAME.PRG` equals the host `.prg`.

---

## [247] bdio_fdelete keeps the catalog compact — 2026-12-08

Tags: `bdos` `filesystem` `apps` `tests` `docs`
PR: [#255](https://github.com/bcichonski/bc16/pull/255)
Builds on: #106, #107

### What was built
- New `bdio_fcat_delete` in `src/bdos/bdio.b`: a delete moves the last used catalog entry (found by a fresh scan) into the deleted row, keeps the entry-number byte, zeroes the last row, writes only the changed sectors and leaves `BDIO_VAR_FCAT_FREEENTRY` at the new end.
- `rm.b` drops its own compaction code and calls `bdio_fdelete` (−~100 lines); return codes unchanged.
- New e2e `src/tests/test_e2e_bdio_fdelete.py`; D21 in the design decisions; `code_size.csv` rows for `bdos` and `rm`.

### Key decisions reflected in the diff
- Compaction in bdio, not "skip zero-length rows" in every scan: bdio, BLINK, the host `read_catalog` and `ls` all rely on "first empty entry = end".
- A write handle must not be open during a delete (documented, not guarded); an older catalog that already has a hole is not repaired.

---

## [107] BCC2, pass 2 of the B compiler on the BC64 (.TOK to .IR) — 2026-12-07

Tags: `compiler` `apps` `build` `tests` `docs`
PR: [#254](https://github.com/bcichonski/bc16/pull/254)
Builds on: #106, #131, #212

### What was built
- New program `src/bcc64/bcc2.b` + `bcc2.h` (BCC2.PRG on `bcc.bdd`): `bcc2 [d:]name` reads `NAME.TOK` and writes `NAME.IR`, byte-identical to `bc --ir` for the corpus. Read 1 writes `LINK`/`ADDR`, one `SYM` per function, frame sizes and flags; read 2 parses bodies, with each expression built in a 64-node arena and emitted with the host's templates.
- Errors `NAME.EXT:line: error: …` (undeclared names, duplicates, argument counts, syntax, table overflows) and the shadowing warning (#212 A1). On success `NAME.TOK` is deleted; on error the `.IR` is deleted and the `.TOK` kept.
- Size: 20,095 bytes linked (flat 20,101), 10,545 under the budget, recorded in `code_size.csv`. The helloworld step is 4,029,569 instructions.
- E2E tests `src/tests/test_e2e_bcc64_bcc2_*.py` (corpus, hello, smoke, errors, the op probe `e2e_bcc2_probe.py`), the instruction-count launcher `e2e_count_launcher.py`.

### Key decisions reflected in the diff
- Documented differences from `bc --ir` (C28): stricter argument count (too few is an error), a char literal as a raw asm item is accepted, `main` without `#heap` still compiles.

---

## [131] bc --ir writes the .IR stack-machine IR (test oracle for BCC2) — 2026-12-07

Tags: `compiler` `tests` `docs`
PR: [#251](https://github.com/bcichonski/bc16/pull/251)
Builds on: #130

### What was built
- Op layer: every code text the compiler writes goes through `Context.op(name, *payload)`; the op table and templates are in the new `src/bc/bc_ir.py`, so each `.basm` stays byte-identical. `Context.strict_ops` turns code text outside an op into an error.
- `bc.py --ir f.b` writes `f.ir` (header `49 01`) from an object-mode compile; `bc_ir.py --dump` prints it, `--expand` rebuilds the object `.basm`. `bc_ast.py` shares `object_declarations` / `object_section` / `object_entry_text` with the expander.
- Op set: 17 `BIN` codes (`40`–`50`), the zero forms and checked divide as their own ops, `TEST`/`CMP*`, the jumps; one `SYM` per declared function in declaration order.
- Tests `bc_ir_tests.py`, `bc_ir_ops_tests.py`, `bc_ir_expand_tests.py` and `bc_ir_corpus_tests.py` (the corpus `.ir` expanded and assembled gives the same `.o` as `--obj`); C27, `docs/03-compiler.md`.

### Key decisions reflected in the diff
- `SYM` in declaration order (as `object_basm()` lists them), not at first use as doc 07 sketched.

---

## [60] An FDD write failure is status 0xe3, and bdos reports write error 0xf4 — 2026-12-07

Tags: `devices` `bdos` `apps` `abi` `tests` `docs`
PR: [#250](https://github.com/bcichonski/bc16/pull/250)

### What was built
- `src/bc64/bc64_io.py`: a short host write, an out-of-range write or an `OSError` on seek/write ends in FDD status `0xe3` (write failure) instead of raising; out-of-range reads stay `0xe2`.
- `src/bdos/bdio.b`: a failed data-sector write stores the new `BDIO_FILE_WRITEERR` (`0xf4`, `bdioh.h`) in the write-stop variable (first stop wins over disc full), and `fclose` returns it; `bdioh.b` prints `write error`. `cp` and `format` report any error code `>= 0xe0`.
- Test-only launcher `src/tests/e2e_fail_write_launcher.py` (fails one chosen sector write) and e2e `test_e2e_write_error.py` (`cp` prints `F4 write error`); unit tests in `test_devices.py`. E17 and the bdio code-domain note in the design decisions.

---

## [106] BCC, pass 1 of the B compiler on the BC64 (lexer, preprocessor) — 2026-12-07

Tags: `compiler` `apps` `bdos` `build` `tests` `docs`
PR: [#248](https://github.com/bcichonski/bc16/pull/248)
Builds on: #130, #122, #129

### What was built
- New program `src/bcc64/bcc.b` + `bcc.h` (BCC.PRG on `bcc.bdd`, built by `buildasm`): `bcc [d:]name` reads `NAME.B` and its headers (TextEd) and writes `NAME.TOK`, byte-identical to `bc --tok` for the 16-file corpus. On error the unfinished `.TOK` is deleted.
- PRE gets an opt-in object mode (`pre_objmode`): `#include X.b` reads `X.H` and gives a `LINK X` event; BASM does not turn it on.
- The corpus (bdos programs and libraries) is reflowed to lines of at most 80 characters, and the host grammar accepts a line break after a binary operator (`bc_grammar.py`, `bc_line_break_tests.py`); generated code is unchanged.
- Size: 20,836 bytes linked (flat 20,842), 9,804 under the 30,640-byte budget; the helloworld step is about 7.5 M instructions.
- E2E tests `src/tests/test_e2e_bcc64_bcc_*.py` (smoke, hello, errors, corpus split in 7 modules), `e2e_bcc_corpus_lib.py`, `test_bdos_corpus_textlines.py`; C26.

---

## [130] bc --tok writes the .TOK token stream (test oracle for BCC) — 2026-12-06

Tags: `compiler` `tests` `docs`
PR: [#246](https://github.com/bcichonski/bc16/pull/246)

### What was built
- `bc.py --tok f.b` lexes the program and its headers (same directive and `#define` rules as object mode, C13) and writes `f.tok`; no `.basm`/`.o`; cannot be combined with `--obj`/`--btap`.
- New `src/bc/bc_tok.py`: lexer, `encode` and `decode` of the format: header `54 01`, interned identifiers (`NEWID`, `80+n`, `IDW`), lazy `FILE`/`LINE` markers, `LINK`, `ADDR`, `STR`/`STRW`, keyword and operator codes (17 binary operators, `!=` is `50`).
- Tests `bc_tok_tests.py` and `bc_tok_corpus_tests.py`; the format table in `docs/03-compiler.md` and C25.

### Key decisions reflected in the diff
- Fixed the open points of doc 07: `#include X.b` is a `LINK X` (D2), lazy markers (D4), upper-cased base file names (D5), line = 10 × host line (D6).

---

## [31] bcOS wins back 50 ROM bytes (short jumps, shared recorder prefix) — 2026-12-06

Tags: `bcos` `docs`
PR: [#244](https://github.com/bcichonski/bc16/pull/244)
Builds on: #30

### What was built
- `src/bc81asmc/bcOS/bcos.basm`: 11 long jumps (`.mv csci, :x` + `xor a` + `jmp z, csci`) become `jmr z` or `jrx z` (`exec_xwrite`, `bdos_boot_run`, the nine `os_parse` dispatch paths, `os_goto_parse`); the help and dump paths share the print path's jump through the new label `os_exec_back`. Every site keeps `xor a`, so A = 0 and Z = 1 as before.
- The three `recorder …: ` messages share one prefix: `tape_check_bad` prints `recorder ` and then the caller's suffix (−6 B).
- `user_mem` moves `0x0d6a` → `0x0d38`; the image ends at `0x0d39`, 71 B under `0x0d80` (was 21 B). The fixed addresses `os_metacall`, `os_metatab`, slot `0x37` and `os_vartab` are unchanged, checked by #30's asserts.
- Five bcOS goldens updated (the banner's free-memory line; `bcos_dump_write_print` also its `0000` dump line). New end address and headroom in `docs/04-bcos.md`, `docs/05-bdos.md`, `README.md`, the root and bcOS `CLAUDE.md`, the analysis docs and `design-decisions.md`.

### Key decisions reflected in the diff
- The 8-byte `os_start` stub and `exec_exe`'s computed `jmp z, csci` stay long: the first keeps `os_metacall` at `0x0008`, the second jumps to the user's address.
- The `load error bad ` prefix is not shared: it was measured at 0 bytes saved net.

---

## [30] bcOS build-time asserts for the ROM contract addresses — 2026-12-06

Tags: `bcos` `abi` `tests` `docs`
PR: [#243](https://github.com/bcichonski/bc16/pull/243)

### What was built
- `src/bc81asmc/bcOS/bcos.basm`: slot `0x37` of `os_metatab` gets the label `os_bdiocall_slot`, and after `user_mem` five `.assert`s check `:os_metacall = 0x0008`, `:os_metatab = 0x000c`, `:os_bdiocall_slot = 0x007a`, `:os_vartab = 0x007c` and `:user_mem <= 0x0d80`. The ROM is byte-identical.
- New unit test `src/bc81asmc/tests/bc81asmc_bcos_asserts_tests.py`: on the committed source, one byte before `os_metacall`, one byte before slot `0x37`, or padding past `0x0d80` fails the build with an `assertion failed` message.
- Docs: `docs/04-bcos.md`, `src/bc81asmc/bcOS/CLAUDE.md`, G1/G2, the root `CLAUDE.md` memory-map note and `docs/analysis/04-bcos.md` (next step 1 done).

---

## [198] BASM evaluates .assert on the BC64 — 2026-12-06

Tags: `assembler` `tests` `docs`
PR: [#242](https://github.com/bcichonski/bc16/pull/242)
Builds on: #119, #188

### What was built
- `src/bcc64/basm.b` (pass 1) parses `.assert left OP right` and writes it to the `.BAI` as the new directive kind `BAI_D_ASSERT` (`0x87`, `basmi.h`) with left, right, operator and the source text; it no longer prints `.assert not checked by basm`.
- `src/bcc64/basm2.b` (pass 2) evaluates each assert in read 2 like `bc81asmc --obj`: relocatable operands skip it with the host's warning; `.def` constants and literals are compared unsigned with all six operators; a false assert prints `assertion failed: …`, stops and deletes the unfinished `.O`; in an `.org` file labels (forward ones too) are evaluated; an unknown name gives `undefined label ':x'`. Asserts emit no bytes and no references.
- New e2e module `src/tests/test_e2e_basm_assert.py` (area `bcc64`) compares BASM/BASM2 with `bc81asmc --obj`; `test_e2e_basm_parse.py` now checks that no warning is printed.
- `code_size.csv`: BASM.PRG 24,378 → 25,606 B, BASM2.PRG 22,032 → 23,790 B. Docs 02/05/06 and decision C16 updated.

### Key decisions reflected in the diff
- Pass 1 parses the assert fully (pass 2 needs no text parser); the room exists since #211–#214.
- A `#define` name as an operand is already replaced by PRE, so BASM's message prints the value where the host prints the name (a documented BASM difference).

---

## [18] C-like operator precedence, one-operand unary, || gives 0/1 (B 1.5) — 2026-12-06

Tags: `compiler` `tests` `docs`
PR: [#241](https://github.com/bcichonski/bc16/pull/241)

### What was built
- `src/bc/bc_grammar.py`: one level per C precedence step, tightest to loosest: unary `#` `!` `~` › `* / %` › `+ -` › `<< >>` › `< <= > >=` › `= !=` › `&` › `|` › `&&` › `||`, every binary level left-associative. A unary operator takes one operand (`!x + 1` is `(!x) + 1`), and `&`/`|` no longer take the first character of `&&`/`||`.
- `src/bc/bc_ast.py`: a `||` chain is normalised to 0/1 once, where its value is used (assignment, `return`, argument, operand of another operator); the top-level `||` of an `if`/`while` and a `||` directly under `&&`, `||` or `!` keep the raw `or`. Still no short-circuit.
- `bc.py` reports v1.5 (B 1.5); decision C24; new operator table in `docs/03-compiler.md`; `src/bc/CLAUDE.md`, `src/bdos/CLAUDE.md` and analysis docs 03/07/08 updated.
- `docs/analysis/07-measurements/precedence_audit.py` parses every B source with the old and new grammar and reports trees that differ; the only `.b` hit, `stdmem.b:98`, means the same under both parses and is unchanged.
- New tests `src/bc/tests/bc_precedence_tests.py` (28 tests) and `src/tests/test_e2e_precedence.py`; three AST-depth tests and four condition tests changed (parenthesised to keep their meaning).

### Key decisions reflected in the diff
- `&` and `|` bind looser than `=`, as in C: `x & 1 = 0` means `x & (1 = 0)`; the docs recommend `(x & 1) = 0`.
- Generated code grows by 68 B in total (`||` as a value in BASM, bdos and PRE), so no `code_size.csv` row. The BC64 compiler (#106–#108) must implement B 1.5.

---

## [62] End of tape is a status (error, motor stopped), not a TypeError — 2026-12-05

Tags: `emulator` `devices` `tests` `docs`
PR: [#240](https://github.com/bcichonski/bc16/pull/240)

### What was built
- `src/bc64/bc64_io.py` (`TapeRecorder`, port 0x2): a read past the end of the `.btap`, on the moving read or the bit handshake, calls `enter_end_of_tape()`: status `0x88` (open for read + `ERROR`; `MOVE`, `TX`, `DX` and `READY` cleared). The state is sticky; only the ready command (`0x12`) leaves it.
- bcOS is unchanged: `l` now prints `load error bad data` (or `bad preamble`) instead of crashing the emulator.
- Tests: the two pinned `TypeError` tests now assert the status; new unit tests for an end mid-byte, stickiness, recovery and an empty tape; new e2e test `test_load_past_end_of_tape_reports_bad_data` with `bcos_tape_end.in.txt`; `test_tape_round_trip` is no longer an expected failure. `run_session` gains a `tapes={name: bytes}` option with a harness self-test.
- Decision E16; port 0x2 end-of-tape rules in `docs/01-emulator.md`; the preamble byte order in `docs/04-bcos.md` fixed to `FF 00 FF 00`.

### Key decisions reflected in the diff
- No new status bit (`0x04` stays free): the end of tape reuses `ERROR` with the motor stopped.
- `l <addr>` reading the saved address as the length is left to #239 (a ROM change).

---

## [216] Logically double-sided discs (128 tracks, 1,856 free sectors) — 2026-12-05

Tags: `bdos` `filesystem` `devices` `abi` `build` `tests` `docs`
PR: [#238](https://github.com/bcichonski/bc16/pull/238)
Builds on: #41

### What was built
- `src/bdos/bdioh.h`: `FDD_TRACKS 0x80`, `BDIO_DISC_SECTORS 0x0800`, `BDIO_DISC_ALLOCSECTORS 0x0740` (1,856), `BDIO_DISC_ENDTRACKSECT 0x8000`, `BDIO_USEDMAP_LEN 0x100`.
- Memory map: the file buffers move to `0x5c00–0x5dff` and the 256-byte used-sector map to `0x5e00–0x5eff`; bdos `#codelimit` and `scripts/check_memory_map.py` use `0x5c00`.
- Emulator `FloppyDriveV1.TRACKS = 128`; `ftool`, `ftool mkdisc`, `makedisc` and the e2e harness derive their sizes from it, so every disc is 262,144 B.
- New e2e test `test_e2e_double_sided.py`: with side one full, `cp` places a file at track 64, it runs, copies back identically, and `ls` shows the right free count. Tests that pinned the old geometry were updated.
- Decision D20 (G2 and D12 amended); README and `docs/05-bdos.md` give measured free counts (os 1,599, utils 1,728, bcc 1,311, basm 1,401, work 1,856).

### Key decisions reflected in the diff
- Sides are logical only (no heads emulated), and old 128 KB images are not supported (owner, D20).

---

## [207] BLINK links BASM2 and BASM on the BC64 (tables moved into freed code room) — 2026-12-05

Tags: `assembler` `tests` `docs`
PR: [#237](https://github.com/bcichonski/bc16/pull/237)
Builds on: #105, #214

### What was built
- `src/bcc64/blink.b`: `#heap` lowered from `0xcc00` to `0xb400`, into the room #211–#214 freed (about 1.4 KB left for code).
- `src/bcc64/blink.h`: new memory map and capacities, 10,464 → 16,608 B of tables: modules 17 → 32, sections 170 → 250, `BL_SYMS` 512 → 1,024 B, `BL_LABS` 1,200 → 600 B, `BL_REFS` 2,880 → 4,608 B, `BL_NAMES` 3,492 → 6,596 B. Output bytes and error texts unchanged.
- New e2e tests `test_e2e_bcc64_blink_basm2` and `test_e2e_bcc64_blink_basm` (slow, shared helper `src/tests/blink_tool_link.py`) check the image against `blink.py`; new unit test `test_bcc64_blink_map.py` checks the tables are contiguous, end at `0xfc00` and hold `BL_VARS`.
- `docs/06-bcc64.md` (memory map, fill per link), C19 updated, new `docs/analysis/07-measurements/blinkfill.py`.

### Key decisions reflected in the diff
- Fix order per the owner: smaller code (already paid by #211–#214), then denser tables; streaming and a second program were not needed. The fullest table on the BASM link is sections at 78 %.
- Section numbers stay one byte (at most 254 per link); two-byte numbers are follow-up #236.

---

## [160] Reject cal af, jmp t, af and jrx t, a|f (bc81asmc and BASM) — 2026-12-05

Tags: `assembler` `tests` `docs`
PR: [#235](https://github.com/bcichonski/bc16/pull/235)

### What was built
- `src/bc81asmc/bc81asmc_ast.py`: the register forms of `cal`/`jmp` take only `csci`, `dsdi`, `sssi`, and `jrx t, r` only a register of those pairs. `cal af`, `jmp t, af`, `jrx t, a`/`f` give a positioned `cannot encode` error naming the flags; other non-pairs get `'x' is not a pair for cal|jmp (use csci, dsdi or sssi)`. The check (`check_pair_target`) is shared with `clr` and runs before any byte is emitted.
- `src/bcc64/basm.b`: BASM rejects the same lines with `bad operand` (`jmp`/`cal` pair operand shape `C`, new `jrx` shape `J`); BASM.PRG +146 B.
- New tests `bc81asmc_pair_target_tests.py` and `src/tests/test_e2e_basm_af_pairs.py`; the `jmp af z taken` agreement case removed and one diag test line changed.
- Decision A16 (A9 points to it); `docs/02-assembler.md`, `docs/06-bcc64.md` and both `CLAUDE.md` rules.

### Key decisions reflected in the diff
- The CPU is unchanged; hand-encoded bytes still run. Non-pairs that used to assemble silently (`jmp z, ssci` as `sssi`, `jrx z, pc`) are rejected too.

---

## [165] cp leaves the shell on the drive that was active before it — 2026-12-05

Tags: `bdos` `apps` `tests` `docs`
PR: [#234](https://github.com/bcichonski/bc16/pull/234)

### What was built
- `src/bdos/cp.b`: `copy()` saves the active drive on entry and reselects it with `bdio_setdrive(activeDrive, FALSE)` at the end, on every path (success, missing source, create/open failure, disc full), like `rm` and `cha`.
- New e2e tests in `BdosCpRegressionTests` (`test_e2e_bdos.py`): copies from, to and within the other drive, and a missing source, each end at the original prompt.
- `test_e2e_bdos_cmdtable`: the `a:` workaround line is removed (golden −1 line); `docs/05-bdos.md` `cp` row updated.

---

## [136] B / and % check a zero divisor; a runtime fatal returns to the bdos shell — 2026-12-05

Tags: `compiler` `bdos` `abi` `tests` `docs`
PR: [#233](https://github.com/bcichonski/bc16/pull/233)
Builds on: #4

### What was built
- `src/bc/bc_ast.py`: a divisor that may be 0 (variable, expression, call, constant `0`) compiles to `cal :divc` / `cal :modc`; a non-zero numeric, char or string-label constant stays inline `div`/`mod`.
- `src/bc/runtime.basm`: new sections `divc` and `modc`; on `O` = 1 (E10) they jump to the runtime `fatal` with code `0xfd`, the error address being the division site.
- `src/bdos/bdioa.basm`, `bdioh.h`, `bdos.b`: `bdio_install` redirects bcOS metacall slot `0x14` (`fatal`) to `bdio_fatal`; `bdio_run` saves the stack pointer and `sys_stackhead` (`0x0dcc`/`0x0dce`, original slot at `0x0dd0`). A fatal in a running program prints `fatal error XX at AAAA` and returns to the shell; with no program running the original bcOS `fatal` halts as before; the `bcos` command restores the slot.
- New tests: `bc_div_check_tests.py`, `bc_runtime_line_length_tests.py` (BASM's 80-character line limit), `test_bdioh_fatal_vars.py`, e2e `test_e2e_div_zero.py` and `test_e2e_bdos_fatal.py`.
- Decisions C23 and D19, E10 confirmed, error `fd` in G7/O4; docs 03/04/05/06 and the `src/bc` and `src/bdos` `CLAUDE.md`.

### Key decisions reflected in the diff
- A divisor check costs 1 byte per possibly-zero site; constant divisors pay nothing.
- The escape accepts that memory may be corrupted and does not close the killed program's open files.

---

## [159] ls counts the last free catalog entry, prints 00 when full — 2026-12-05

Tags: `bdos` `apps` `filesystem` `tests`
PR: [#231](https://github.com/bcichonski/bc16/pull/231)

### What was built
- `src/bdos/ls.b`: free entries are `BDIO_FCAT_LASTENTRY - freeEntry + 1` (the constant is the last entry's index), and `0` when the catalog is full (`BDIO_FCAT_FREEENTRY_FULL`) instead of a wrapped subtraction.
- New tests in `test_e2e_ls_free.py`: the count on the built `os.bdd` matches the manifest, and a disc with all 248 entries used shows `00`. `test_e2e_bdos.py` marker `EC` → `ED`; seven goldens and the smoke transcript change only on the `catalog entries free` line.

---

## [32] bcOS s/l/r/e load DS:DI with the prompt buffer — 2026-12-05

Tags: `bcos` `tests` `docs`
PR: [#228](https://github.com/bcichonski/bc16/pull/228)

### What was built
- `src/bc81asmc/bcOS/bcos.basm`: `os_exec_save`, `os_exec_load`, `os_exec_run` and `os_exec_exe` use `.mv dsdi, :var_promptbuf` instead of `.mv dsci, …`. The old form put the high byte in `DS` and the low byte in `CI`, and worked only because `readstr` had already left the buffer in `DS:DI`. The ROM changes in 4 bytes and no address moves.
- New e2e test `test_e2e_bcos.py::test_exec_run_exe_and_save` with `bcos_exec_save.in.txt`/`.golden.txt`: `x` enters two programs, `r` and `e` run them (checked with `d`), and `s` writes a non-empty tape file.
- Docs: the only "Known quirks" bullet in `docs/04-bcos.md` is removed; `docs/analysis/04-bcos.md`, `docs/01-emulator.md` and the roadmap now name only #62 as the cause of the tape round-trip failure.

### Key decisions reflected in the diff
- The `l` command is not covered past argument parsing: loading still fails on the tape bug #62, so `test_tape_round_trip` stays an expected failure.

---

## [166] format -q empties the catalog; a full format keeps BDOS.SYS bootable — 2026-12-05

Tags: `bdos` `apps` `filesystem` `tests` `docs`
PR: [#227](https://github.com/bcichonski/bc16/pull/227)
Builds on: #158

### What was built
- `src/bdos/format.b`: `checksourcedrive`, `createcatalog` and `format` return 0 only on success; the non-zero "ok" codes `CHECK_BOOTBINOK`/`CHECK_ALLOK` are removed, and `format error: XX` is printed only on failure. `createcatalog()` no longer tests an unassigned local (the cause of `format error: 15`).
- Quick format writes a fresh catalog holding `BOOT.BIN`, `DISC.CAT` and the disc's existing `BDOS.SYS` entry; on a non-system disc it prints `error: drive B: is not a system disc`, writes nothing and stays on the current drive.
- Full format copies `BDOS.SYS` sector by sector to 02/00, where `boot.basm` loads it, instead of through bdio (which placed it at 0C/00 and left the disc unbootable). A failed boot-sector copy stops the format; `checksourcedrive` closes only a handle it opened.
- New e2e module `test_e2e_bdos_format_quick.py` (area `bdos`): quick format on a system and a blank disc, a second quick format, and a full format whose image then boots as drive A. `bdos_cmdtable.golden.txt` regenerated.
- Decision D18; `format` row in `docs/05-bdos.md`. `FORMAT.PRG` 7,193 → 7,994 B.

### Key decisions reflected in the diff
- A quick format keeps the `BDOS.SYS` entry, so the disc stays a system disc and can be quick-formatted again.

---

## [188] Two-pass --obj: same-section relative jumps filled, LABEL only when needed, declarations in any order — 2026-12-05

Tags: `assembler` `bdos` `tests` `docs`
PR: [#225](https://github.com/bcichonski/bc16/pull/225)
Builds on: #115, #117, #122

### What was built
- `src/bc81asmc/bc81asmc_obj.py` and BASM2 (`src/bcc64/basm2.b`, `basm2.h`, `basm2a.basm`): names are classified after a layout pass, so `.global`, `.extern` and `.def` may come in any order; the A14 ordering errors are gone. BASM2 reads `NAME.BAI` twice (layout, then write).
- `jmr`/`jrx`/`clr` to a local label in the same section, and every reference to a local label in an `.org` (`SECTABS`) file, are filled in place with no fix; an out-of-range jump is a positioned assembler error. `LABEL` records are written only for local labels a remaining fix targets, numbered in definition order.
- Global and `.extern` names keep their `EXTRN` fixes, even within one section. BOF stays v1; flat output and linked `.prg` files are unchanged.
- Tests: `bc81asmc_obj_tests.py` extended, new cases in `test_e2e_basm_obj.py`, updated `test_e2e_basm2_errors.py`, `_order.py` and `_obj_fixkinds.py`; BASM2 objects stay byte-identical to the host's.
- New `docs/analysis/07-measurements/objsize.py`; `.o`/code ratio in doc 07 (bcos 1.77 → 1.01, bdio 1.56 → 1.42). Decisions A14 (rewritten) and C16, docs 02 and 06. BASM2 +533 B (22,038 B); its name table holds 142 names (was 153).

---

## [158] format needs a drive, refuses the current drive and asks y/n — 2026-12-05

Tags: `bdos` `apps` `tests` `docs`
PR: [#226](https://github.com/bcichonski/bc16/pull/226)

### What was built
- `src/bdos/format.b`: a bare `format`, `format -q`, or a word that is not a drive prints the usage and writes nothing. The word after `-q` is found with `strnextword` (it was read at `+3`, past the NUL).
- Before writing, `format` asks `format drive X: (y/n)? ` (`quick format drive X: (y/n)? ` for `-q`); only `y`/`Y` proceeds, anything else prints `format cancelled`. The current drive is refused with `error: cannot format the current drive`; after any refusal the shell stays on its drive.
- New e2e module `test_e2e_bdos_format.py` (area `bdos`): every refusal and cancel keeps both disc images byte-identical; a confirmed `format b:` gives B `BDOS.SYS` and the tools. `test_e2e_bdos_cmdtable` answers `y`, and its golden gains that line.
- Decision D17; `format` row in `docs/05-bdos.md`. `FORMAT.PRG` 6,744 → 7,193 B.

### Key decisions reflected in the diff
- "The boot drive" is read as the current drive (bdio keeps no boot-drive record), and the confirmation also covers quick format.

---

## [213] Conditions branch on the CPU flags; constant compares without psh/pop — 2026-12-05

Tags: `compiler` `bcos` `tests` `docs`
PR: [#224](https://github.com/bcichonski/bc16/pull/224)
Builds on: #211, #212, #214

### What was built
- `src/bc/bc_ast.py`: a comparison in `if`/`while` is one 16-bit `sub` plus one `jrx` to the false label, with no `cal :eq16|gt16|gteq16` and no 0/1 re-test. A constant goes into the immediate `sub csci, k` (k+1 for `>`/`<=`, the register form for k = 0xffff); `!X` flips the jump; a top-level `&&`/`||` jumps on its own flags; other expressions keep the truth test.
- A constant-left compare is swapped and the operator mirrored in a condition (only `=`/`!=` in a value context), so it needs no `psh`/`pop`.
- The helper contract (A = 1/0 with `Z` = 1 iff A = 0) is documented in `runtime.basm` and `bcos.basm` (comments only, ROM unchanged) and in docs 03/04.
- New tests: `bc_condition_tests.py` (emitted shapes, unchanged value contexts, a truth table of about 2,000 cases on the CPU), `bc_compare_helpers_flags_tests.py`, and e2e `test_e2e_conditions.py` (area `compiler`, flat and `--obj`/blink). Five e2e goldens changed only in their progress-dot line.
- Decision C22. All programs 273,127 → 254,901 B (−6.7 %), none grew; BDOS.SYS −8.2 %, BLINK −6.4 %.

### Key decisions reflected in the diff
- Value contexts are byte-identical (`!=`, `<`, `<=` still give 0/0x00ff); the operands of `&&`/`||` are not branched one by one, because B evaluates both.

---

## [214] Short variable access through runtime entries — 2026-12-05

Tags: `compiler` `bdos` `build` `tests` `docs`
PRs: [#222](https://github.com/bcichonski/bc16/pull/222), [#223](https://github.com/bcichonski/bc16/pull/223)
Builds on: #105, #211

### What was built
- `src/bc/runtime.basm`: 8 entries (`vg16_m2`, `vg8_m1`, `vs16_0..2`, `vs8_0..2`), each `mov a, enc(k)` (`xor a` at 0) followed by an inlined copy of the shared `stackvar8*` body with its own `ret`, so an access is a 3-byte `cal :<entry>` that runs the same instructions as before. Entries call other sections with `cal`, not `clr`.
- `src/bc/bc_ast.py`: table `SHORT_VAR_ENTRIES` is the single source of the ranges; programs that use no entry link none.
- BLINK (`src/bcc64/blink.h`, `blink.b`): `#heap` 0xce00 → 0xcc00, tables moved down 0x200; `BL_SYMS` 480 → 512 B, `BL_REFS` 2,400 → 2,880 B.
- New `docs/analysis/07-measurements/varaccess.py` (access histogram and entry choice under the BLINK-table cap); new `bc_short_var_tests.py`, updated frame/codegen/runtime-loader tests and goldens. #223 regenerated `shared_modules_ac1_run.golden.txt` after #222 merged with #212.
- Decision C21, notes on G16 and C19, docs 03 and 06. All programs 296,348 → 281,182 B (−5.1 %).

### Key decisions reflected in the diff
- The set is capped at 8 entries by BLINK's tables (each ≤ 80 % on the BDOS.SYS link); the wider set waits for linker-provided entries (#220). Programs with few uses grow slightly (helloworld +38 B).

---

## [212] Block scopes in the function frame; constants loaded straight into ds:di — 2026-12-04

Tags: `compiler` `tests` `docs`
PR: [#221](https://github.com/bcichonski/bc16/pull/221)
Builds on: #211

### What was built
- `src/bc/bc_ast.py`: every inner `{ }` block is a compile-time scope whose locals take frame slots and release them on close, so disjoint blocks share slots; the frame size is the high-water mark. Entering or leaving a block emits no code. Using a block local after its block is `Undeclared variable`.
- An inner declaration that shadows an outer local or a parameter prints one warning on stderr (`variable x shadows an outer variable` / `… shadows parameter a`); output and exit code are unchanged.
- A constant, char or string operand that must end in `dsdi` (the `#` peek operand, the right operand of `- / % < <= > >= << >>`) is loaded straight into it, with no `psh`/`pop` or copy through `cs:ci`.
- New unit tests (`TestBlockScopes`, `TestShadowWarning`, codegen tests in `bc_frame_tests.py`/`bc_codegen_tests.py`) and e2e `test_e2e_blocks.py` (flat and object mode). Two goldens changed only in their progress-dot line.
- G16, C2 and C8 amended; `docs/03-compiler.md`, `src/bc/CLAUDE.md`. All programs −2.4 %, all from the direct loads.

---

## [211] The callee moves the frame, not the caller (G16 ABI v2) — 2026-12-04

Tags: `compiler` `abi` `bdos` `tests` `docs`
PR: [#219](https://github.com/bcichonski/bc16/pull/219)
Builds on: #209

### What was built
- `src/bc/bc_ast.py`: a function with a frame of F > 0 bytes does `STACKHEAD += F` at entry (long form from F ≥ 127) and `STACKHEAD -= F` before every `ret`, preserving `csci`. Callers store arguments at `STACKHEAD + 0, +1/+2, …` and `cal` with no move; a call nested in another call's argument list is wrapped by the bytes already stored.
- Own variables are encoded at `offset − F` with the existing short/long forms; no runtime change. Assembly modules are unchanged apart from comments in `bdioa.basm` and `stdioa.basm`.
- New `bc_frame_tests.py` (19 tests) and e2e `test_e2e_frame.py` (flat and `--obj` + blink: nested calls, recursion, `printf` with call arguments, early returns, a 142-byte frame); `bc_codegen_tests.py`/`bc_return_tests.py` updated; four goldens changed only in their progress-dot line.
- G16 amended to ABI v2 with a history note; C2, docs 03/05/07, `src/bc/CLAUDE.md`. All programs 331,653 → 296,348 B (−10.6 %); BLINK −13.5 %, BASM gains about 4 KB of room.

### Key decisions reflected in the diff
- `STACKHEAD` points at the end of the running function's frame, so own offsets stay negative; passing the caller's frame size in a register was rejected (+2 B per call).

---

## [209] Re-baseline the BC64 compiler: three programs on one double-sided disc — 2026-12-03

Tags: `compiler` `docs`
PR: [#217](https://github.com/bcichonski/bc16/pull/217)
Builds on: #105, #129

### What was built
- Doc 07 (`docs/analysis/07-self-hosted-compiler.md`): measured density (about 17 B per source line, 30 B per statement), where generated code goes and what each code-size lever saves; the compiler as exactly three programs BCC, BCC2, BCC3 with a hard budget of 30,640 B each; one double-sided development disc (#216); a speed budget (compile `helloworld` ≤ 30 M instructions, link ≤ 15 M).
- Decision C20 (owner, 2026-12-03).
- Roadmap 08: phase 3.1 gains the code-size steps #211–#214 and #216; phase 4 maps #106 → BCC, #107 → BCC2, #108 → BCC3.
- New measurement scripts `docs/analysis/07-measurements/density.py` and `generated.py`.

### Key decisions reflected in the diff
- No fourth program: if BCC2 is over budget the fixes stay inside the three programs (hand-written `.basm`, moving work to BCC/BCC3, then the #17 code model).

---

## [105] BLINK, the linker on the BC64 — 2026-12-02

Tags: `bdos` `apps` `build` `tests` `docs`
PR: [#206](https://github.com/bcichonski/bc16/pull/206)
Builds on: #117, #119, #126, #129

### What was built
- New BC64 program BLINK (`src/bcc64/blink.b`, `blink.h`): `blink [d:]name` links `NAME.O`, `RUNTIME.O` and every object reached through `NEED` records into `NAME.PRG`, byte-identical to `blink.py`. Objects are searched on the drive of `NAME.O`, then on A. Its tables sit at fixed addresses (`BL_VARS` at `0xd000` up to the name table at `0xfc00`); a full table is `too many <what>` and nothing is written.
- All checks (pass 1, mark, layout, image size, `#heap`/`#codelimit`, relative jumps) run before `NAME.PRG` is created. An existing `NAME.PRG` is an error and is left alone; on disc full BLINK deletes only the empty file it just created.
- `src/buildasm` builds and links `blink`; `BLINK.PRG` is added to `src/bcc.bddmanifest` (the compiler disc).
- New e2e modules `test_e2e_bcc64_blink.py`, `_blink_link.py`, `_blink_errors.py` and `_blink_bdos.py` (links `BDOS.SYS` on the BC64), in the `bcc64` area.
- Docs: BLINK sections in `docs/06-bcc64.md` and `docs/05-bdos.md`, decision C19.

### Key decisions reflected in the diff
- `blink.py` is the specification and the oracle: BLINK repeats its module list, layout order, linker symbols and fix encodings (C19).
- One program, no overlays, and no RDR/PRE/BOFW. The code is 27,217 bytes (5,423 left below the PRG limit), far above the 8–11 KB estimate; linking `BDOS.SYS` takes 133 s on the emulator.
- BLINK never replaces an existing `.PRG` (owner, #105 A2) and has no copy of bdio's allocation rule: disc full is read from the gap `bdio_fcreate` chose.

---

## [129] Compiler disc bcc.bdd, assembler disc basm.bdd, work disc work.bdd — 2026-12-02

Tags: `bdos` `filesystem` `build` `tests` `docs`
PR: [#204](https://github.com/bcichonski/bc16/pull/204)
Builds on: #119, #126

### What was built
- New manifests: `src/bcc.bddmanifest` (bootable compiler disc for drive A: system files, `LS`, `CP`, `RM`, `TEXTED`, `RUNTIME.O`, the library `.O` and `.H` files, read-only), `src/work.bddmanifest` (empty work disc for drive B: boot sector, `DISC.CAT`, `BDOS.SYS` only). `src/asm.bddmanifest` is renamed to `src/basm.bddmanifest` and gains the nine library headers.
- `src/ftool_mkdisc.py`: manifest option `kind=text` encodes a host text file as a TextEd file (as `ftool importtext` does); encoding errors are a `MkdiscError` naming the manifest line, raised before anything is written. mkdisc prints the free sectors of each disc.
- `src/makedisc` builds all five images (`os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd`); `scripts/make_release.py` ships them in the bc64 release zip (`BC64_BUILT_FILES`) and refuses a missing one.
- The library `bdostools` is renamed `bdostls` (`bdostls.b`/`.h`) so `X.O`/`X.H` are valid disc names; every utility's include is updated.
- New tests: `test_ftool_mkdisc_text.py`, `test_disc_text_files.py`, `test_e2e_bcc_disc.py`, `test_e2e_bcc_work.py`, `test_e2e_basm_disc_headers.py`; the BASM e2e tests use the new disc names.
- Docs: decision D16, disc layout and free sectors in `docs/05-bdos.md`, README release notes.

### Key decisions reflected in the diff
- Every text file on a disc is TextEd (owner, #129); RDR's plain-text reading stays for host files and tests only.
- Library stems are at most 8 characters; discs are named after their tools (`bcc`, `basm`, `work`).
- An all-zero image does not work as a work disc: it needs the three system entries so the bdos tools can open the catalog.

---

## [127] Compiler: asm "…" text only behind --asm-extensions (B 1.4) — 2026-12-02

Tags: `compiler` `tests` `docs`
PR: [#193](https://github.com/bcichonski/bc16/pull/193)
Builds on: #120, #122, #125

### What was built
- `bc --asm-extensions` (`src/bc/bc.py`, `bc_ast.py`): the text form `asm "…";` is accepted only with the flag, which is a keyword of `preprocess()`/`compile()` and a `Context` field (default off). Without it the statement is a compile error that quotes the text and names the raw form, `#link`/`.basm` and the flag; no `.basm` is written.
- The samples in `src/bc/code/` (`declarations.b`, `stdio.b`, `stdmem.b`) are rewritten without text asm; existing compiler tests that use text asm pass the flag.
- New `src/bc/tests/bc_asm_extensions_tests.py`; `src/tests/test_no_text_asm.py` updated.
- Docs: decision C18, `docs/03-compiler.md`, the roadmap and doc 07 notes.

### Key decisions reflected in the diff
- The owner chose (2026-11-30) to keep text asm as a host-only extension rather than drop it; no build script or `code_size.py` passes the flag, so all shared code is B 1.4.
- The flag covers the whole compile, including `#include`d files (assumption A1, for the owner to confirm).

---

## [128] bdos shell search path: active drive, then the other drive — 2026-12-02

Tags: `bdos` `tests` `docs`
PR: [#202](https://github.com/bcichonski/bc16/pull/202)
Builds on: #125

### What was built
- `src/bdos/bdos.b`: a plain program name is searched on the active drive, then (only on "not found", `E0`) on the other drive; `X:NAME` searches drive X only; a bare `a:`/`b:` still switches the drive. The shell reselects the active drive before the program starts, so the program and the prompt keep it.
- `src/bdos/bdio.b`: `bdio_execute` becomes `bdio_load`, which finds, loads and checks a program and returns `BDIO_FEXEC_OK`; the shell's `execute` then calls `putnl()` and `bdio_run(BDIO_USERMEM)`.
- `src/tests/e2e_harness.py` mounts a blank disc in B when a test names none (`write_blank_disc`), so the `Disk B name:` prompt never eats a typed line; `test_bc64_smoke.py` does the same.
- New `src/tests/test_e2e_search_path.py` (9 scenarios: fallback to A, active drive wins, prefixes, no fallback with a prefix, bare drive letters).
- Docs: decision D14, "Shell" in `docs/05-bdos.md`.

### Key decisions reflected in the diff
- The search order is fixed, not configurable. The rule is "the other drive", always: the amendment that searched B only after B was selected was reverted by the owner in PR #202.
- `b:xyz` used to switch the drive and ignore `xyz`; it now runs `XYZ.PRG` from B.

---

## [126] Libraries as .h + .o; every disc program and BDOS.SYS linked by blink.py — 2026-12-01

Tags: `compiler` `b-stdlib` `bdos` `apps` `build` `tests` `docs`
PR: [#203](https://github.com/bcichonski/bc16/pull/203)
Builds on: #117, #121, #122, #123, #124, #125

### What was built
- `bc --obj` include rule: `#include X.b` reads `X.h` from `X.b`'s folder and adds `X` to the `#link` list, so the object gets a `de X` record; a missing `X.h` is an error. This replaces #121's private library copies: each library function exists once, in `X.o`.
- Every bdos library starts with `#include X.h`, then `#include Y.h`/`#link Y` for what it uses; new header `src/bdos/bdio.h`; the bcc64 libraries (`rdr`, `pre`, `bofw`, `basmi`) follow the same layout. Programs add `#include bdioh.h`/`stdio.h` and `#link stdio` where they use them.
- New script `src/bcl` (`bc --obj` then `blink.py --map`). `buildos` assembles `runtime.basm` and every `*a.basm`, compiles every library with `bc --obj` and links `BDOS.SYS`; `buildtools`, `buildapps` and `buildasm` link each program. The disc manifests name `.prg` files and `makedisc` converts only the boot sector.
- `src/blink.py --map FILE` writes the global symbols in the `bc81asmc --map` format, only on a clean link.
- New tests: `test_library_needs.py`, `test_disc_manifest_sources.py`, more `test_blink.py` and `test_areas.py` cases.
- Docs: decision D15, C13 updated, `src/bdos/CLAUDE.md`.

### Key decisions reflected in the diff
- Dependencies live in the library source, not the header: BASM's PRE reads `stdio.h`, `bdioh.h` and `bdosh.h`, so those stay free of `#include`/`#link` (D15).
- Flat mode (`./bcc`) stays for the ROM, the boot loader, `debug`, `fddtest` and the e2e probe programs.
- Every linked image is 6 bytes shorter than its flat compile (CHA.PRG loses a sector).

---

## [200] Tests: faster emulator, quick e2e tier, CI area timeout 60 min — 2026-12-01

Tags: `emulator` `tests` `build` `docs`
PR: [#201](https://github.com/bcichonski/bc16/pull/201)
Builds on: #175

### What was built
- `src/bc64/bc8183_cpu.py`: the F register is computed from the flag bits directly and `set_flag` updates one bit, instead of looping over the flags dict; covered by new `src/bc64/tests/test_cpu_fast_path.py`.
- `run_tests.py --tier quick`: `full` without the whole runs of the `SLOW` modules (their `HAPPY` ids stay). With `--changed`, a slow module runs whole when one of its `SLOW_PINS` sources or its test file changed. `src/tests/e2e_areas.py` gains `SLOW`, `SLOW_PINS` and `pinned_modules`.
- CI e2e area jobs time out after 60 minutes instead of 20 (`.github/workflows/tests.yml`).
- New tests `test_run_tests_changed.py`, `test_run_tests_e2e_options.py`, more `test_areas.py` cases. README "Testing" states the development loop.

### Key decisions reflected in the diff
- Development loop: `--group unit` plus `--group e2e --changed origin/master --tier quick`; the full suite once before pushing (OQ-1, answered by the owner on PR #201).
- `SLOW` (modules over 120 s in a 12-job run) is kept by hand.

---

## [125] bdio entry stub + B dispatcher; no text asm left in src/bdos and src/bcc64 — 2026-12-01

Tags: `compiler` `bdos` `abi` `tests` `docs`
PR: [#199](https://github.com/bcichonski/bc16/pull/199)
Builds on: #119, #122

### What was built
- Flat `bc` (`bc_ast.py`): a B function referenced as `.extern F_name` by a loaded `#link` module gets the label `F_name` and is kept by the dead-code closure (C17); new `bc_module_call_b_tests.py`.
- `src/bdos/bdioa.basm`: the `bdio_call` entry stub (stores A, CSCI, DSDI at `sys_stackhead`, calls `F_bdio_dispatch`), `bdio_install` (writes the stub address into slot `0x37`), `bdio_run` and `bdio_fddout`. `bdio.b`'s former `bdio_call` body becomes `bdio_dispatch(regA, regCSCI, regDSDI)`; `bdio_execute` starts programs with the B call `bdio_run(BDIO_USERMEM)`.
- `bdos_halt()` (`kil`) moves to `bdosa.basm`; `putdecwnl` calls `putnl()`.
- BASM's and BASM2's hot loops move from text asm into new modules `src/bcc64/basma.basm` and `basm2a.basm`.
- New `src/tests/test_no_text_asm.py` (no text `asm "…"` in `.b`/`.h` under `src/bdos` and `src/bcc64`) and `test_bcc64_modules.py`.
- Docs: decisions C17 and D13.

### Key decisions reflected in the diff
- Starting a program through a B call puts the dispatcher's frame above `bdio_execute`'s, fixing a bdio call from a program overwriting `bdio_execute`'s locals (D13).
- Each bdio call costs two extra calls; `BDOS.SYS` grew from 17,966 to 18,114 bytes. The stub's argument layout is copied by hand from `bdio_dispatch`.

---

## [119] BASM, the assembler on the BC64 (basm + basm2, .BAS to .o) — 2026-12-01

Tags: `assembler` `bdos` `apps` `build` `tests` `docs`
PR: [#197](https://github.com/bcichonski/bc16/pull/197)
Builds on: #114, #115, #118

### What was built
- Two BC64 programs: `basm` (`src/bcc64/basm.b`, `basm.h`) reads `NAME.BAS`, chooses the form of each statement and writes `NAME.BAI`; `basm2` (`basm2.b`, `basm2.h`) encodes the `.BAI` and writes `NAME.O`, byte-identical to `bc81asmc --obj`, then deletes the `.BAI`. Errors print `NAME.EXT:line: error: text` and delete the unfinished output.
- The `.BAI` format lives in one shared module, `src/bcc64/basmi.b`/`basmi.h`.
- `src/buildasm` (called by `buildapps`) builds both into `src/build/asm/`; `./makedisc` builds the disc `asm.bdd` (`src/asm.bddmanifest`).
- `runtime.basm`, the `src/bdos/*a.basm` modules and `bdioh.h` are re-wrapped to 80-character lines so the BC64 can read them; output unchanged.
- A large e2e suite in the `bcc64` area: `test_e2e_basm_*` (parse, CLI, errors, workflow, objects, `ad` records, fix kinds, the runtime and the six library modules) and `test_e2e_basm2_*`, plus unit tests `test_basm2_forms.py`, `test_basmi_forms.py`, `test_basmi_records.py`.
- Docs: decision C16, BASM in `docs/06-bcc64.md` and `docs/05-bdos.md`.

### Key decisions reflected in the diff
- Two passes joined by a binary `.BAI`, because the shared base alone is 26,677 bytes: BASM is 32,377 bytes (263 bytes of room left), BASM2 28,751.
- `.assert` is skipped with a warning; pass 2's name table caps names at about 150.

---

## [124] stdmem allocator without the dsdi side effect — 2026-11-30

Tags: `b-stdlib` `bdos` `tests` `docs`
PR: [#196](https://github.com/bcichonski/bc16/pull/196)
Builds on: #122

### What was built
- `src/bdos/stdmem.b` has no `asm` left: `malloc` takes the node from the new helper `mseeknode(size)` and derives `next = #(node + 2)` in B; `mtotal` uses the new `mstackptr()`. Both helpers are in `src/bdos/stdmema.basm` and return one value in `csci`.
- New e2e module `src/tests/test_e2e_stdmem.py` (area `bdos`).
- Docs: decision C15, "Library modules" in `docs/05-bdos.md`.

### Key decisions reflected in the diff
- Library B code never reads registers left by a B expression; an assembly helper returns exactly one value and keeps no state (C15). Rejected: the runtime scratch cell `sys_seektmp`, a data cell in the module, a second `mseek` call.
- Each allocation makes one more call, so allocating programs grow slightly.

---

## [123] printf as an assembly module following the variadic ABI — 2026-11-30

Tags: `b-stdlib` `bdos` `abi` `tests` `docs`
PR: [#195](https://github.com/bcichonski/bc16/pull/195)
Builds on: #113, #122

### What was built
- `printf` moves from `stdio.b` to `F_printf` in `src/bdos/stdioa.basm`, reading its arguments by the G16 variadic rule (count at offset 0, format at 2, argument *i* at `4 + 2·i`). Supports `%s`, `%w`, `%x`, `%n`, `%%`; a value directive with no argument left prints nothing, a trailing `%` ends the output.
- `stdio.h` keeps the prototype; the `PRINTF_*` directive defines are hex values, since `bc` pastes module defines as written and the assembler takes no char immediates.
- `sys_stdprntf` has no user any more and is dropped from the runtime output.
- New e2e module `src/tests/test_e2e_printf.py` (all directives in one session).
- Docs: "printf" in `docs/05-bdos.md`, `docs/03-compiler.md`.

---

## [122] Library asm routines move to .basm modules — 2026-11-30

Tags: `compiler` `b-stdlib` `bdos` `build` `tests` `docs`
PR: [#194](https://github.com/bcichonski/bc16/pull/194)
Builds on: #114, #116, #121

### What was built
- The 30 library functions whose body was only `asm "…"` move to modules `stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha`, `bdioa`, `bdosa` and `fddtesta` (`src/bdos/*a.basm`); the `.b` files keep a prototype and a `#link` line.
- Flat `bc` (`bc.py`, `bc_ast.py`, `bc_stdlib.py`): `#link NAME` reads `NAME.basm` (main source folder, then `src/bdos`) and pastes the sections a program uses, after the runtime fragments, through the C9 closure. Errors for a body that clashes with a module export, two modules exporting one name, or a malformed module.
- `./buildos` assembles each module to `src/bdos/<name>.o`; the modules trigger every e2e area.
- New `src/bc/tests/bc_module_tests.py` and `src/tests/test_bdos_modules.py`.
- Docs: decision C14, "Library modules" in `docs/05-bdos.md`.

### Key decisions reflected in the diff
- A bridge until #126: the module routines are hand copies of the compiled bodies, and every program keeps its size (`code_size.py`).
- The `#link` line goes in the `.b` that held the body, not in a header, so a header included by two `.b` files cannot define a routine twice.

---

## [121] bc --obj writes BOF objects — 2026-11-30

Tags: `compiler` `assembler` `build` `tests` `docs`
PR: [#191](https://github.com/bcichonski/bc16/pull/191)
Builds on: #115, #116, #117, #120

### What was built
- `bc --obj file.b` (`bc.py`, `bc_ast.py`) writes `file.obj.basm` and runs `bc81asmc --obj` on it to produce `file.o`, module named after the stem. Each function of the main file is a `.global F_name` in its own `.sect`; prototypes and other referenced labels are `.extern`; referenced runtime `.def` constants are copied. `#link` becomes `de`; `#code`/`#heap`/`#codelimit` become `ad` records. `--obj` with `--btap` is a usage error.
- The entry stub sits at the head of `F_main`'s section: sets `sys_stackhead` to `__end` and `sys_heaphead` to `__heap`, calls `F_main`. A module with `main` and no `#heap` is an error.
- Assembler (`bc81asmc_pre.py`, `_obj.py`, `_grammar.py`): `#code`, `#heap` and `#codelimit` lines write `ad` records with `--obj` and do nothing in a flat build (A15); identifiers may start with `_` (for `__end`, `__heap`).
- New tests: `bc_obj_tests.py`, `bc81asmc_addr_directives_tests.py`, `bc81asmc_leading_underscore_tests.py`, e2e `test_e2e_bc_obj.py`. CI rejects a tracked `X.obj.basm`.
- Docs: decisions C13 and A15, `docs/02-assembler.md`, `docs/03-compiler.md`.

### Key decisions reflected in the diff
- No second object writer: `bc` emits object-mode assembly and `bc81asmc --obj` (the one BOF writer) assembles it; flat output stays byte-identical.
- Functions from `#include`d `.b` files are module-private copies (replaced by #126's include rule); the compiler does no dead-code elimination, the linker does.

---

## [118] Shared B modules RDR, PRE and BOFW for the BC64 toolchain — 2026-11-30

Tags: `bdos` `compiler` `build` `tests` `docs`
PR: [#182](https://github.com/bcichonski/bc16/pull/182)
Builds on: #113, #115, #117

### What was built
- New folder `src/bcc64/` for the B code of the BC64 toolchain, with three include libraries and their headers: `rdr.b`/`rdr.h` (reads plain and texted source files line by line, with includes up to 3 levels), `pre.b`/`pre.h` (the `#include`/`#define`/`#link` preprocessor, replacing names outside strings, char literals and `//` comments) and `bofw.b`/`bofw.h` (writes BOF v1 records through one buffered write handle). Each keeps its state in a caller-owned context block (`RDR_CTX_LEN`, `PRE_CTX_LEN`, `BOFW_CTX_LEN`).
- New e2e module `src/tests/test_e2e_shared_modules.py` with four test programs and goldens in `src/bc64/testdata/e2e/shared_modules_*`; BOFW's output is checked byte for byte against `bof.BofWriter`. `e2e_areas.py` gains the area `bcc64` (triggered by `src/bcc64/`, `bdos.b`, `bdio.b` and `boot.basm`).
- New `src/tests/test_bcc64_headers.py` for the header rules. `scripts/code_size.py` measures the modules (`module/*` rows in `src/bc/code_size.csv`: rdr 7900, pre 9802, bofw 9631 bytes) with tests in `scripts/tests/test_code_size.py`.
- `src/bof.py`: `read_records` stops at `END` and ignores the bytes after it (BC64 `.o` files are sector-padded); tests in `test_bof.py` and `test_blink.py`.
- Docs: new `docs/06-bcc64.md` (module contracts, limits, file-kind rule), decision C12, `src/bcc64/CLAUDE.md`.

### Key decisions reflected in the diff
- The BC64 toolchain sources live in `src/bcc64/`, not `src/bdos/`; they are bdos programs that include the bdos libraries (owner, C12).
- The modules are opt-in includes with caller-owned state, not additions to `bdosh.b` or `std.b`.
- B costs about 27–30 bytes per code line, so the three modules plus `std`/`bdosh` take about 26.7 KB of the 32,640-byte program limit: BASM (#119) cannot be one program.

## [117] blink.py, the reference linker for BOF objects — 2026-11-30

Tags: `compiler` `build` `abi` `tests` `docs`
PR: [#189](https://github.com/bcichonski/bc16/pull/189)
Builds on: #113, #115, #116

### What was built
- New `src/blink.py`: `cd src && python3 blink.py NAME [--lib DIR]` links `RUNTIME`, `NAME` and every `de` (NEED) module into a raw `NAME.prg` loaded at `#code`. It reads the objects with `bof.read_records`, marks live sections from the roots, lays them out, defines `__end` and `__heap`, checks size, `#heap`/`#codelimit` and relative-jump ranges, then patches every fixup kind.
- Errors go to stderr as `blink: error: …` with exit status 1; the image is written through a temp file only after every check passed, so a failed link leaves no new file.
- New tests: `src/tests/test_blink.py` (86 unit tests) and `src/tests/test_e2e_blink.py` (a linked hello program runs on the emulator, area `compiler`).
- Docs: the linker section of `docs/03-compiler.md`, decision G17.

### Key decisions reflected in the diff
- Roots are every `SECTABS` section, the runtime entry and the section defining `F_main`; `F_main` is required and placed right after `runtime_entry`, which falls through to it until #121 adds the call.
- `__heap` is undefined without `#heap`; an object defining `__end` or `__heap` is a duplicate-symbol error.

## [116] runtime.basm holds the compiler runtime, one section per routine — 2026-11-27

Tags: `compiler` `build` `tests` `docs`
PR: [#190](https://github.com/bcichonski/bc16/pull/190)
Builds on: #16, #115

### What was built
- New `src/bc/runtime.basm`: every runtime routine as assembly, a preamble of `.extern`/`.global` lines, the entry section `runtime_entry`, then one `.sect` per routine or data label.
- `src/bc/bc_stdlib.py` no longer holds the routines as Python strings: it loads `runtime.basm` and turns each `.sect` into a `Fragment` whose dependencies come from its `:label` references. The shared label scanning is in the new `src/bc/bc_labels.py`.
- `./buildos` runs `bc81asmc --obj` on the file to build `src/bc/runtime.o` (module `RUNTIME`, git-ignored).
- New tests `src/bc/tests/bc_runtime_loader_tests.py` check the loader and the object's sections, globals, externs and fixups against the derived dependencies.
- Docs: `docs/03-compiler.md`, decision C11, `src/bc/CLAUDE.md`.

### Key decisions reflected in the diff
- The emitted program text is unchanged (`code_size.py --check`); `bc` drops the preamble and `.sect` lines from flat builds.
- Tests check the object's structure, not its bytes, because #188 changes how `--obj` writes it.

## [115] bc81asmc --obj writes BOF v1 object files — 2026-11-25

Tags: `assembler` `abi` `tests` `docs`
PR: [#187](https://github.com/bcichonski/bc16/pull/187)
Builds on: #113, #114

### What was built
- New `src/bof.py`, shared by every tool: `BofWriter`, `read_records` and `dump` for the G15 record stream.
- New `src/bc81asmc/bc81asmc_obj.py`: after the flat pass 1, it classifies every name (global, external, local `.def`, local label), checks the object-mode rules and turns every label reference into a fix entry (`ABS16`, `REL15`, `HI8`, `LO8`, `REL7`, `HILO`).
- New directives `.global`, `.extern` and `.sect` (no-ops without `--obj`). `bc81asmc --obj file.basm` writes `file.o`; `bc81asmc --dump file.o` prints one line per record.
- New tests: `src/tests/test_bof.py`, `bc81asmc_obj_tests.py`, `bc81asmc_obj_cli_tests.py`, `bc81asmc_object_directives_tests.py`.
- Docs: "Object files (`--obj`)" in `docs/02-assembler.md`, decision A14, size notes in `docs/analysis/07`.

### Key decisions reflected in the diff
- Declarations come first: `.global`/`.extern`/`.def` must precede any use, because BASM reads the source once.
- Code before the first `.sect` is an implicit section named after the module; an `.org` file is one `SECTABS` section.
- A measured `.o` is 1.7–1.9 × the code size, mostly from `LABEL` records (07 estimated 1.2–1.3 ×).

## [114] Assembler #include, #define and #link, and the library .h headers — 2026-11-25

Tags: `assembler` `bdos` `b-stdlib` `tests` `docs`
PR: [#186](https://github.com/bcichonski/bc16/pull/186)

### What was built
- New pre-pass `src/bc81asmc/bc81asmc_pre.py`: `#include`, `#define` and `#link` lines become bare `;` lines (line numbers unchanged); included files are B headers whose defines are read and prototypes skipped; cycles are errors. Defined names are resolved where an operand takes a number.
- New headers `std.h`, `stdio.h`, `stdmem.h`, `strings.h`, `bdioh.h`, `bdosh.h`, `bdosargs.h`, `bdostools.h`, `random.h` in `src/bdos/`; the `.b` libraries include them, and the bdio codes moved from `bdioh.b` into `bdioh.h`.
- New tests: `bc81asmc_pre_tests.py`, `bc81asmc_pre_cli_tests.py`, `bc81asmc_define_operand_tests.py`, `bc81asmc_bdos_headers_tests.py`, `src/tests/test_bdos_headers.py`.
- Docs: `docs/02-assembler.md`, `docs/05-bdos.md`, decision A13.

### Key decisions reflected in the diff
- A line pre-pass, not text substitution: `:name` is never replaced, and register names cannot be defined.
- `#link` is only recorded (for `--obj`); it changes no output.

## [120] Raw-byte asm statement and #link in bc — 2026-11-25

Tags: `compiler` `assembler` `tests` `docs`
PR: [#185](https://github.com/bcichonski/bc16/pull/185)

### What was built
- `bc` accepts `asm item, item, …;` (numbers 0–255, `#define` names, `:name`, `hi(:name)`, `lo(:name)`) and writes one `.db` line; every bad item is reported as `raw asm: …`. `#link NAME` is accepted and recorded per compile (`bc_grammar.py`, `bc_ast.py`, `bc.py`).
- The assembler's `.db` takes `hi(:name)` and `lo(:name)` operands (`bc81asmc_grammar.py`, `bc81asmc_ast.py`).
- New tests: `src/bc/tests/bc_rawasm_tests.py`, `src/bc81asmc/tests/bc81asmc_db_hilo_tests.py`.
- Docs: `docs/02-assembler.md`, `docs/03-compiler.md`, decisions A12 and C10.

### Key decisions reflected in the diff
- Items are plain numbers and label references only, no char literals or expressions, so the compiler stays a pass-through to `.db`. `asm "…"` stays until #127.

## [113] BOF v1 object format and the B calling convention as a frozen ABI — 2026-11-25

Tags: `abi` `docs`
PR: [#183](https://github.com/bcichonski/bc16/pull/183)

### What was built
- Decision G15: BOF v1, a stream of `tag length content` records (header, `EXTRN`, `NEED`, `ADDR`, `SECTSTAT`, `SECTABS`, `GLOBL`, `CODE`, `LABEL`, `ABS`, six fix kinds, `END`) with deterministic writing rules and a version byte.
- Decision G16: the B calling convention frozen as an ABI (arguments on the software stack, variadic count word, result in `csci`, all registers caller-saved, `F_name`/`G_name` symbol names).
- `docs/analysis/07-self-hosted-compiler.md` updated with the final record layout and a byte-exact `HELLO.O`; notes in `docs/02-assembler.md`, `docs/03-compiler.md` and the roadmap.

### Key decisions reflected in the diff
- Two section tags (`SECTSTAT`, `SECTABS`) replace a flags byte (owner).
- Known quirk kept out of the ABI: the host compiler doesn't truncate a `byte` function's return value.

## [9] Assembler listing (--lst) and symbol map (--map) — 2026-11-24

Tags: `assembler` `build` `tests` `docs`
PR: [#184](https://github.com/bcichonski/bc16/pull/184)

### What was built
- `bc81asmc --lst FILE` writes a listing (address, bytes, source) and `--map FILE` a symbol map (labels and `.def` constants by value), formatted by the new `src/bc81asmc/bc81asmc_listing.py`.
- `src/bcc`, `src/buildos` and `src/bc64_toolchain.py` write `.lst` and `.map` next to every build; both are git-ignored.
- New `scripts/check_memory_map.py` checks the G2 memory map (bcOS, boot, bdos and program origins and limits) against the built maps.
- New tests: `src/bc81asmc/tests/bc81asmc_listing_tests.py`, `scripts/tests/test_check_memory_map.py`, additions to `src/tests/test_bc64_toolchain.py`.
- Docs: `docs/02-assembler.md`, decision G2 note.

## [161] CPU: O after shl/shl16 is signed overflow, like add — 2026-11-24

Tags: `emulator` `abi` `tests` `docs`
PR: [#181](https://github.com/bcichonski/bc16/pull/181)
Builds on: #55

### What was built
- `src/bc64/bc8183_cpu.py`: after `shl`/`shl16`, `O` is set when the result read as signed differs from the signed operand × 2ⁿ (as for `add x, x`); a count of at least the width gives `O` = 1 for a non-zero operand. `shr` still clears `O`.
- Tests in `src/bc64/tests/test_cpu_alu.py` (e.g. `0x40 shl 1` now sets `O`, `0xC0 shl 1` clears it).
- Docs: `docs/01-emulator.md`, decisions E12/E13 updated.

### Key decisions reflected in the diff
- After a multi-bit `shl` no flag reports a lost 1 bit any more. The audit of the current build found no flag read after a shift, so no program changes.

## [5] Shared bc8183 ISA table for the emulator and the assembler — 2026-11-24

Tags: `emulator` `assembler` `abi` `tests` `docs`
PR: [#179](https://github.com/bcichonski/bc16/pull/179)
Builds on: #4, #11, #57

### What was built
- New `src/bc8183_isa.py`, plain data with no imports from the tools: register numbers and pairs, condition codes and the flag bits they test, the 16 opcode nibbles, mode bits and sub-opcodes (`CLC_REGISTER_FORM`, `CAL_RELATIVE`, `OUT_PORT_MASK`, `EXT_JRX_ADDR`/`EXT_JRX_REG`, …), the 8- and 16-bit ALU operation numbers, the stack-frame tags, the `KIL` byte, and `FORMS`, a table of every instruction form (opcode nibble, length, nibble layout).
- `src/bc64/bc8183_cpu.py` and `src/bc81asmc/bc81asmc_ast.py` / `bc81asmc_grammar.py` import these names instead of writing their own opcode literals. The CPU decode table and ALU dispatch keys are the ISA tables. The assembler appends `src/` to `sys.path` to find the module, and `src/bc64.py` does the same for the emulator.
- New tests: `src/tests/test_bc8183_isa.py` (the module and its form table), `src/tests/test_isa_single_source.py` (a source guard: no opcode or encoding literal outside the module), `src/bc64/tests/test_cpu_isa.py` (the CPU's tables are the ISA's), `src/bc81asmc/tests/bc81asmc_isa_tests.py` and `bc81asmc_isa_forms_tests.py` (every emitted first byte decodes to one form per layout).
- Docs: new decision G14, and notes in `docs/01-emulator.md`, `docs/02-assembler.md`, the analysis pages and the CLAUDE.md files.

### Key decisions reflected in the diff
- One module holds every encoding number. Changing an encoding means editing it and `docs/02-assembler.md`, then adding tests on both sides (G14).
- The disassembler from the issue title is not in this PR. It is split off as #178 and will decode with `FORMS`.

## [29] Compiler: runtime clean-up, guarding the runtime↔bcOS contract — 2026-11-24

Tags: `compiler` `bcos` `tests` `docs`
PR: [#177](https://github.com/bcichonski/bc16/pull/177)
Builds on: #16, #33

### What was built
- New guard test `src/bc/tests/bc_runtime_bcos_tests.py`. It checks that every `.def` in the runtime (`bc_stdlib.py`) matches the address of that label in the assembled `bcos.basm` and that the metacall indices select the expected `os_metatab` entries in table order. Checker self-tests show that a stale `.def`, a `.def` of an unknown label and a wrong metacall index are each reported.
- Docs: `docs/03-compiler.md` names the guard, and `docs/analysis/03-compiler.md` marks problem 10 (stale `var_promptbuf`/`var_user_mem` definitions) and step 9 as resolved. `src/bc/CLAUDE.md` states the rule: the runtime's only external addresses are `.def`s of bcOS labels (today only `os_metacall`), and bcOS variables are read through `os_vartab`.

### Key decisions reflected in the diff
- No runtime code changed here: #16 had already removed the stale `.def`s. This PR only adds the guard that keeps them out. The hot-path routines are left to the spike #34.

## [175] Test pyramid: happy-path e2e on PRs, full e2e per area on master — 2026-11-24

Tags: `build` `tests` `docs`
PR: [#176](https://github.com/bcichonski/bc16/pull/176)

### What was built
- New `src/tests/e2e_areas.py`: `MODULE_AREA` maps each e2e module to one area (`emulator`, `assembler`, `compiler`, `bcos`, `bdos`), `HAPPY` lists the happy-path test ids, and path rules choose the areas a change affects. Shared code (emulator, assembler, compiler, shared B libraries, build scripts, harness, test data, `run_tests.py`, the workflow) or an unknown path runs every area. Other `src/bdos/` sources and the manifests run `bdos` and `compiler`, and docs, `scripts/` and unit tests run none. Its CLI, `python3 src/tests/e2e_areas.py changed --base <sha> --head <sha>`, prints the areas as JSON.
- `run_tests.py`: `--tier happy|full` (default `full`), `--area NAME` (repeatable), `--changed REF` (areas from the git diff against the merge base, uncommitted and untracked files included), and `--jobs N` (default: CPU count), which runs e2e modules as parallel processes and merges their results. `--update-golden` forces one job.
- `.github/workflows/tests.yml`: `unit` runs on push and PR. `e2e-happy` runs on PRs only (5-minute timeout). On a push to master, the nightly 03:00 UTC run and manual runs, `e2e-areas` selects the areas and an `e2e (<area>)` matrix job runs each one (10-minute timeout, `fail-fast: false`). Every master push has its own concurrency group, a newer PR run cancels the older one, and a failing job uploads its golden diffs as an artifact.
- New tests: `src/tests/test_areas.py` (the map, the happy ids, the triggers, the CLI), `test_run_tests_changed.py` and `test_run_tests_e2e_options.py` (tiers, areas, jobs, argument errors).
- Docs: README.md has a new "Testing" section on the pyramid, the tiers and the development loop. Decision G13 is new and the CLAUDE.md files are updated.

### Key decisions reflected in the diff
- PRs no longer run the full e2e suite, so an edge-case failure can first show up on master. The owner accepted this to keep the full run (9m30 on one CPU) under CI's 10-minute limit.
- Development loop: `--group unit`, `--group e2e --tier happy` and `--group e2e --changed origin/master` while working, and the full suite once before pushing.

## [16] Compiler: dead-code elimination for functions, libraries and the runtime — 2026-11-24

Tags: `compiler` `b-stdlib` `tests` `docs`
PR: [#173](https://github.com/bcichonski/bc16/pull/173)
Builds on: #15, #104

### What was built
- `src/bc/bc_ast.py`: every function is still compiled (errors are still reported and label numbers don't change), but each one is recorded as a chunk (`begin_chunk`/`end_chunk`). `Context.link_functions(entry)` keeps only the chunks reachable from the entry code through `:label` references, in source order, so a function's strings go with it. References inside `asm` strings count, and so do labels defined in them (`asm_labels`, `strip_asm_comment`). References in `;` comments don't.
- `src/bc/bc_stdlib.py`: the runtime is a list of `Fragment`s with declared dependencies. A fragment is emitted only when kept code references one of its labels, plus its dependency closure, in template order. The stale `.def var_promptbuf` / `var_user_mem` (bcOS 1.1 addresses) are gone.
- Result (`src/bc/history.txt`, `code_size.csv`): total code 105367 → 77385 bytes (−27982). For example: `helloworld` 1626 → 500, `bdos` 19493 → 18083, `texted` 14203 → 12669, `ls` 8224 → 5268.
- New tests: `src/bc/tests/bc_dce_tests.py` (unused functions and their strings are dropped, transitive and recursive calls are kept, kept code is byte-identical, an error in an unused function still fails the compile, `--verbose` traces dropped functions) and `bc_runtime_tests.py` (fragment names, declared dependencies equal to the referenced ones, dependency closure, data labels, the output assembles).
- `test_e2e_layout_shift.py` and the smoke transcript follow the smaller `HELLOWRD.PRG`, which now loads with zero progress dots.
- Docs: new decision C9, C5 updated, and `docs/03-compiler.md` and `src/bc/CLAUDE.md` describe the link step.

### Key decisions reflected in the diff
- The compiler compiles everything and then selects by label reachability, the same rule the section-dropping linker (`blink.py`, #117/#126) will apply. Each runtime fragment is meant to become one `.sect` of `runtime.basm` (#116).
- A function reached only through a computed address would be dropped. To keep it, take its address with `.mv rr, :label` in `asm` (C9).

## [61] FDD: parameter bytes are data, even 0xf0..0xfb — 2026-11-24

Tags: `emulator` `devices` `tests` `docs`
PR: [#174](https://github.com/bcichonski/bc16/pull/174)

### What was built
- `src/bc64/bc64_io.py` (`FloppyDriveV1`): the parameter states (`STATE_CFG1/2`, `STATE_RD1/2`, `STATE_WR1/2`) are now handled before any command is matched. A byte received in them is data whatever its value, so a DMA address with high byte `0xf0` is no longer taken as `PING`.
- New tests in `src/bc64/tests/test_devices.py`: DMA address bytes equal to `PING`/`CFG` are data, reading into and writing from a buffer at `0xf0xx`, a command-valued track or sector is data (then out of range, `0xe2`), and `PING` after a completed sequence reports FDD v1.
- Docs: `docs/01-emulator.md` and a new usage line in the design decisions. To recover from an aborted sequence, finish it (at most two parameter bytes), then ping.

## [20] Compiler: return anywhere in a function, one ret per function — 2026-11-23

Tags: `compiler` `tests` `docs`
PR: [#169](https://github.com/bcichonski/bc16/pull/169)

### What was built
- `src/bc/bc_ast.py`: `return e` puts `e` in `csci`, closes every inner scope still open with one `STACKHEAD -=` (new `emit_stackhead_down`, `csci` kept), then emits `ret`, at any depth. Blocks open no scope today, so this is a bare `ret`. The function epilogue skips its trailing `ret` when the body's last top-level statement is `return`.
- New tests: `src/bc/tests/bc_return_tests.py` (one trailing `ret`, a direct `ret` from nested blocks, inner-scope unwinding in one move, large offsets keep `csci`) and e2e `src/tests/test_e2e_return.py` with `return_prog.b` (returns from nested `if`/`while` on the BC64).
- Docs: new decision C8. `docs/03-compiler.md` states that `return` may appear anywhere, the analysis page marks problem 6 as resolved, the entry is removed from `src/bc/bugs.txt`, and `src/bdos/CLAUDE.md` notes that early `return` works.

### Key decisions reflected in the diff
- The suspected bug wasn't there: the callee's `FUNC` epilogue emits no run-time code, and the caller moves `sys_stackhead` before `cal` and back after it, so an early `ret` never skipped anything. The change removes the dead trailing `ret` (1 byte per function) and makes `return` ready for block scopes (#24).
- There is no flow analysis: a body that ends in an `if/else` that returns in both branches keeps its trailing `ret`.

## [41] bdos: reuse freed disc space (largest free gap, disc full) — 2026-11-23

Tags: `bdos` `filesystem` `apps` `build` `abi` `tests` `docs`
PR: [#170](https://github.com/bcichonski/bc16/pull/170)
Builds on: #38, #111, #112

### What was built
- `src/bdos/bdio.b`: `fcreate` builds a used-sector map at `0x5f00` from a fresh catalog scan (`bdio_markused`, `bdio_fcat_scanmem`, `bdio_fcat_scan`), and `bdio_findgap` picks the longest free run in the allocatable area. The disc tail counts as a run, and on a tie the lowest start wins. The new entry starts there and the write handle stops at the gap end. With no free sector, `fcreate` returns `BDIO_FILE_DISC_FULL`. A write past the gap end writes nothing more, and `fclose` saves the entry with the sectors that were written and returns `BDIO_FILE_DISC_FULL`.
- `src/bdos/bdioh.b`: the reserved-area constants (`BDIO_DISC_BOOTSECT`, `FCATFIRST/LASTSECT`, `BDOSFIRST/LASTSECT`, `ALLOCFIRSTSECT` = 192, `BDIO_DISC_SECTORS`), the used map (`BDIO_USEDMAP_ADDR` 0x5f00, 0x80 bytes), the variables `BDIO_VAR_DISCFULL` 0x0d87, `FCAT_GAPEND` 0x0d8a and `FCAT_TOTALFREE` 0x0d8c, and `BDIO_FILE_DISC_FULL` = `0xf3` with the message `disc full`.
- Apps: `ls` prints the free sectors of the whole allocatable area, gaps included (`BDIO_VAR_FCAT_TOTALFREE`). `cp` and `texted` report `disc full` from `fclose`.
- `ftool importtext` (`src/ftool_text.py`) places a file by the same rule and fails with `disc full` before it writes anything. `src/ftool_mkdisc.py` gets `ALLOC_FIRST_SECTOR` = 192.
- New tests: `test_bdioh_disc_full.py`, `test_disc_layout_reserved.py` (the reserved range against both manifests, the boot loader and `ftool`), `test_ftool_text_gap.py`, and the e2e modules `test_e2e_alloc_gap.py` (rm then a smaller file reuses the gap, a file bigger than the largest gap is disc full, a removed `BDOS.SYS` slot is never reused, `ls` counts middle gaps), `test_e2e_compile_cycles.py` and `test_e2e_texted_disc_full.py`.
- Docs: new decision D12 (D10 updated), `docs/05-bdos.md` documents allocation and the error, and the bdos analysis page is updated.

### Key decisions reflected in the diff
- The largest gap is chosen because a file's size is unknown when it is created. Files are never moved, so a file that outgrows its gap is cut at the gap end and keeps the sectors that fit. Defragmenting is left for later.
- The reserved area comes from constants, not from catalog entries, so a damaged or edited catalog can never get boot, catalog or BDOS sectors allocated.
- One error value, `0xf3`, covers both `fcreate` and `fclose` (one value per meaning, #38).
- The owner asked for a light compile-cycle e2e test: one happy test and one disc-full test.

## [43] bdos: shared argument-parsing library for the utilities (bdosargs.b) — 2026-11-23

Tags: `bdos` `apps` `tests` `docs`
PR: [#168](https://github.com/bcichonski/bc16/pull/168)
Builds on: #2, #82

### What was built
- New `src/bdos/bdosargs.b`, an opt-in include with no `#include` of its own: `getdriveletter`, `getdrive` (`A:`/`B:` prefix → drive `| DRIVEPRESENT`, else the active drive), `changeDriveIfNeeded`, `getswitch(Pword, Pletters)` (the `-x` matcher), `argfile(Pword, Pcatname)` (parses `[d:]name.ext` into an 11-character catalog name through `bdio_fnormalize`), `printusage`, and `DRIVEPRESENT` defined once.
- `ls`, `cp`, `rm`, `cha`, `cat` and `format` drop their local copies of these helpers and include `std.b`, `bdosh.b`, `strings.b`, `bdostools.b`, `bdosargs.b` in that order. `cp -h` now answers only when the word is exactly `-H`.
- New e2e `src/tests/test_e2e_bdos_cmdtable.py`, which pins the command lines the six utilities accept: `-h` of each, `ls`/`ls -a` with and without `b:`, `cat`, `cp`, `cha`, `rm` and `format -q b:`.
- Docs: new decision D11, an "Argument library" section in `docs/05-bdos.md`, and updates to `src/bdos/CLAUDE.md` and `bdos.md`.

### Key decisions reflected in the diff
- `texted` isn't ported: it takes no command-line arguments, and its `l`/`s` file names are interactive and have no drive prefix.
- With no dead-code elimination yet, every tool paid for all six helpers, so the six tools grew by 4035 bytes in total. #16, merged the next day, removed the unused ones.

## [68] Compiler: an undeclared variable is a compile error, not a TypeError — 2026-11-23

Tags: `compiler` `tests` `docs`
PR: [#164](https://github.com/bcichonski/bc16/pull/164)
Builds on: #14

### What was built
- `src/bc/bc_ast.py`: new `UndeclaredVariableError(CompilerError)`. `Scope.get_variable` looks the name up through `_find_variable` (this scope and the previous ones) and raises the error with `Undeclared variable <name>` when nothing is found, instead of returning `None` for the caller to index. Leftover debug comments are removed.
- Tests in `bc_codegen_tests.py`: the error is reported exactly once for an assignment, a read and a call argument, and a declared variable is still found through the previous scope. `bc_output_tests.py`: `--verbose` shows `UndeclaredVariableError`, never `TypeError`.
- `docs/03-compiler.md`: an undeclared variable stops the compile with exit code 1, and no `.basm` is written.

### Key decisions reflected in the diff
- The message stays `Undeclared variable x`, which #14's output tests pin, rather than the issue's `undeclared variable 'x'`.

## [104] Compiler: labels and function starts without a nop — 2026-11-23

Tags: `compiler` `b-stdlib` `tests` `docs`
PR: [#167](https://github.com/bcichonski/bc16/pull/167)
Builds on: #103

### What was built
- `src/bc/bc_ast.py`: jump labels (`LABELxxxx:`) and function labels (`F<name><id>:`) are written alone on their line, with no `nop`. `src/bdos/stdio.b`'s `asm "label:"` lines in `printf` follow the same rule.
- This saves 1605 bytes over all programs (100670 → 99065): `bdos` 17623 → 17359 and `texted` 14359 → 14150 (`src/bc/history.txt`, `code_size.csv`).
- New `src/bc/tests/bc_label_nop_tests.py`: function starts, `if`, `if/else` and `while` labels have no instruction, no labelled line has a `nop` except `sys_stackhead`, and consecutive labels assemble.
- Docs: new decision C7. `docs/03-compiler.md` is updated, and in `docs/analysis/07-self-hosted-compiler.md` the `.IR` `FUNC`/`LABEL` records emit 0 bytes.

### Key decisions reflected in the diff
- `sys_stackhead: nop` keeps its `nop`, because that byte is the low byte of the software-stack pointer, not padding.
- BCC3 and `bc --obj` start without the `nop` too, so their output stays byte-identical with the host's.

## [112] ftool: importtext / exporttext for texted files on a .bdd — 2026-11-23

Tags: `build` `tests` `docs`
PR: [#163](https://github.com/bcichonski/bc16/pull/163)
Builds on: #37

### What was built
- New `src/ftool_text.py`, wired into `src/ftool.py`:
  - `ftool importtext DISC.bdd host.txt NAME.EXT` numbers the host lines 10, 20, 30 …, writes them in the TextEd record format (`<number> <text>` + `0x13`, then `0x00`, zero-padded to whole sectors) and adds an R W catalog entry after the last used sector.
  - `ftool exporttext DISC.bdd NAME.EXT host.txt [--numbers]` writes one LF-terminated line per record, without the numbers unless `--numbers` is given.
- Limits: LF or CRLF input, tab and printable ASCII only, at most 80 bytes per line, 6553 lines and 255 sectors. A blank line is stored as one space, so a line of exactly one space is refused. An existing name and `DISC.CAT` are refused. Export rejects malformed records. Everything is checked before anything is written, and an error prints `importtext: error: …` / `exporttext: error: …` on stderr and exits 1.
- New tests: `src/tests/test_ftool_text.py` (exact bytes, round trip, catalog fields, every import and export error, a side-effect-free import) and e2e `test_e2e_ftool_text.py` (TextEd loads an imported file, typed lines export, and a file imported then saved by TextEd exports to the original).
- Docs: a "Host text files" section and table rows in `docs/05-bdos.md`, and new decision D10.

### Key decisions reflected in the diff
- `importtext` never overwrites. Rewriting in place can't grow a file, and freeing the entry would leave a gap that bdio didn't reuse yet (#41 later changed placement to the largest gap).
- Export is strict, so a test can't silently lose lines.

## [38] bdos: clean up bdio error codes (duplicates and collisions) — 2026-11-23

Tags: `bdos` `abi` `tests` `docs`
PR: [#156](https://github.com/bcichonski/bc16/pull/156)
Builds on: #19, #82

### What was built
- `src/bdos/bdioh.b`: each bdio error value now has one meaning. `BDIO_FOPEN_FDD_NOT_READY` is `0xe1`, and `0xe5` is retired. `BDIO_FCLOSE_FCAT_SAVEERR` moved from `0xe7` to `0xef`, so `0xe7` now means only "exec: not executable". The never-produced `BDIO_FCREATE_FNAME_EXISTS` (`0xe6`) is removed, so `0xe6` means only "close: catalog read error". The defines are grouped by operation, with the free and retired values listed.
- `bdio_printexecres` gets a message for `0xef` (`cat save error`). Other codes print as before. Each program grows by 49 bytes, and bdos ends at `0x561e`, under its `0x5d00` limit.
- New unit test `src/tests/test_bdioh_codes.py`: no duplicate names or values, the changed codes are pinned, every changed code has a message, and the handle/error split at `0xe0` holds.
- New e2e `src/tests/test_e2e_bdio_errors.py` (`bdos_bdio_errors.in.txt`): `cha -x` then running the program gives `E7 execution not allowed`, `cha -r` then `cat -c` gives `E3 reading not allowed`, and an unknown command gives `E0 file not found`.
- Docs: the `docs/05-bdos.md` error table is rewritten, G7 in `design-decisions.md` now says "one value per meaning, a retired value is never reused", and problem 6 in `docs/analysis/05-bdos.md` is marked fixed. New rows in `src/bc/code_size.csv`.

### Key decisions reflected in the diff
- The owner chose `0xe1` for drive-not-ready on open, which settles the question left open in #19.
- Only changed codes get new messages ("only changes"), because `bdio_printexecres` is in `bdioh.b` and is linked into every program.
- Program sources didn't change: callers compare codes by name or with `< 0xe0`.

## [82] strings.b: one strnextword with a documented contract — 2026-11-23

Tags: `b-stdlib` `bdos` `apps` `tests` `docs`
PR: [#155](https://github.com/bcichonski/bc16/pull/155)
Builds on: #1

### What was built
- `src/bdos/strings.b`: the dead `strnextwordnull` copy (the one that returned 0) is deleted. `strnextword` has a comment stating its contract: it returns the address of the next word, or of the terminating NUL when there is none, never 0.
- Nine bdos programs are 24 bytes smaller each (bdos, cat, cha, cp, fddtest, format, ls, rm, texted), recorded in `src/bc/code_size.csv`.
- New `src/tests/test_e2e_bdos_args.py` (6 tests, one session): `ls`, `cp`, `rm`, `cha`, `cat` and `cat -c` with missing arguments print the expected errors, and both disc images are unchanged afterwards.
- Docs: the contract is in `docs/05-bdos.md` and in the new design decision D9. A6's note no longer mentions the dead copy.

### Key decisions reflected in the diff
- Option A of the issue: callers test the first byte for `NULLCHAR`, not for a 0 address. TextEd's side was already done by #1.

## [11] Assembler: `out #r, imm` encodes as `Dr HH` — 2026-11-23

Tags: `assembler` `abi` `tests` `docs`
PR: [#153](https://github.com/bcichonski/bc16/pull/153)
Builds on: #10, #65

### What was built
- `OUT.emit` in `src/bc81asmc/bc81asmc_ast.py` emits the CPU's 2-byte immediate form `D` + port register number, then the full 8-bit value: `out #ci, 0x41` → `D4 41`, `out #a, …` → `D1 HH`, `out #di, …` → `D5 HH`. The CPU is unchanged.
- Any other port register (`cs`, `ds`, `f`, `si`, `ss`, `pc`) is a positioned `cannot encode` error that names the fix. The rejected line emits no bytes, and assembly continues.
- The six `#11` expected-failure tests now run as normal tests; the cs/ds ones assert the exact message. New tests cover the allowed encodings with full-byte values, the rejected registers, and assembler↔CPU agreement (value reaches the port, PC + 2, flags unchanged).
- Docs: `docs/02-assembler.md` (I/O row, Errors table, quirk removed), `docs/01-emulator.md` (the immediate form changes no flags), both CLAUDE.md files, analysis docs 01, 02 and 07, and design decision A11.

### Key decisions reflected in the diff
- Fix, don't reject (owner decision). Registers numbered 8 and up are rejected because encoding them would set bit 3 and silently turn the instruction into the register form.
- After this story only one expected failure is left in the whole suite (the tape round trip, #32/#62).

## [69] Compiler: unknown binary operator raises CompilerError — 2026-11-23

Tags: `compiler` `tests`
PR: [#154](https://github.com/bcichonski/bc16/pull/154)
Builds on: #14

### What was built
- `EXPRESSION_BINARY.emit` in `src/bc/bc_ast.py` raises `CompilerError("Unknown binary operator '<op>'")` for an operator that is missing from `oper2lib`/`opercommutative`. The check runs before the table lookup, which used to raise a `KeyError`. It also raises when `logic()` can't handle a table operator, where the old code referenced a missing attribute and crashed with an `AttributeError`.
- `bc.py` reports it as `internal error: …`, exits 1 and writes no `.basm`.
- New `UnknownBinaryOperatorTests` in `src/bc/tests/bc_codegen_tests.py`. `docs/03-compiler.md` notes the error.

### Key decisions reflected in the diff
- The check also runs before the lookup, not just at the message line the issue names, so a new operator (for example from #18) gives the error instead of a `KeyError`. Generated code is unchanged (`code_size.py --check` delta +0).

## [65] Assembler: reject a second `.org` and a `.org` after code or a label — 2026-11-22

Tags: `assembler` `tests` `docs`
PR: [#151](https://github.com/bcichonski/bc16/pull/151)
Builds on: #10, #103

### What was built
- `src/bc81asmc/bc81asmc.py` reports `duplicate .org (first .org at line M); use .org once, at the top` and `.org must come before any code or label` (including a label on the `.org` line). Only comments and `.def` may come before `.org`, and a source with no `.org` still starts at 0x0000.
- A rejected `.org` doesn't change addresses, so later diagnostics are still reported in order. The run exits 1 and writes no `.btap`.
- The two pinned tests now assert the error (`…_is_rejected`). New `TestOrgPlacement` diagnostics tests and a CLI test (exit 1, caret block, no `.btap`).
- Docs: the `.org` row and an Errors row in `docs/02-assembler.md`, and design decision A10 (BASM must follow the same rule).

### Key decisions reflected in the diff
- Reject instead of fixing the fix-up offsets (owner choice, option 2). A fix would still have taken the `.btap` load address from the last `.org`. All built outputs are byte-identical.

## [103] Assembler: a label on a line of its own — 2026-11-22

Tags: `assembler` `tests` `docs`
PR: [#149](https://github.com/bcichonski/bc16/pull/149)
Builds on: #10

### What was built
- `bc81asmc_grammar.py`: `line` has a new `label, comment?` alternative, after `label? instruction comment?`, so labelled instructions parse as before.
- `bc81asmc_ast.py`: a no-byte `LabelOnly` node. The label gets the current address (the next emitted byte), and several label-only lines in a row share it. Duplicate checks, `--verbose` and `.assert` treat it like any labelled line.
- 22 new tests across the grammar, emit and diagnostics test files: references via `jmp`/`jmr`/`jrx`/`cal`/`clr`/`.db`/`.mv`/`.assert`, a label at EOF, duplicates, and inputs that are still errors.
- Docs: Source syntax in `docs/02-assembler.md` and `src/bc81asmc/CLAUDE.md`.

### Key decisions reflected in the diff
- The label takes the current address, like a label on `.assert`/`.def`, so it does not look past a following `.org` (#65 later made a late `.org` an error). All 16 build outputs are byte-identical. This prepares #104 (no `nop` at compiler labels).

## [73] bdos: cp regression tests (bug already fixed by #37) — 2026-11-22

Tags: `bdos` `apps` `tests` `docs`
PR: [#150](https://github.com/bcichonski/bc16/pull/150)
Builds on: #37, #92

### What was built
- No code change: #37 had already fixed it by taking catalog lengths from the real builds (the old catalog gave `CP.PRG` 56 sectors, but it builds to 57).
- New `BdosCpRegressionTests` in `src/tests/test_e2e_bdos.py`: `cp test.b copy.b` on the same drive and `cp test.b b:copy.b` across drives. Both have masked goldens and check that the copy's catalog length and sectors equal TEST.B's, that only `W` is dropped, and that other catalog entries are unchanged.
- New harness helper `e2e_harness.read_file(image, name)` (catalog entry + sector bytes), with a self-test.
- Docs: a root-cause note in `docs/05-bdos.md` (a too-short catalog length loads a truncated program) and the coverage row in `docs/01-emulator.md`.

## [67] Assembler: `clr af` is rejected with a clear message — 2026-11-22

Tags: `assembler` `tests` `docs`
PR: [#152](https://github.com/bcichonski/bc16/pull/152)
Builds on: #10, #66

### What was built
- `check_clr_pair` in `src/bc81asmc/bc81asmc_ast.py`, called from `CLR.emit`. `clr af` → `cannot encode 'clr af': clr af is not allowed: the call offset would be read from a:f, and f holds the flags (use a pair csci, dsdi or sssi)`. Any other non-pair operand → `'x' is not a pair for clr`.
- `clr csci`/`dsdi`/`sssi` and `clr :label` encode as before.
- The pinned test is renamed `test_clr_af_is_rejected_on_purpose` and asserts the message. New `TestClrRegisterForm` tests.
- Docs: Errors table and `clr pair` row in `docs/02-assembler.md`, design decision A9, `src/bc81asmc/CLAUDE.md`.

### Key decisions reflected in the diff
- `clr` is the relative call, not "clear". The owner withdrew the comment that asked to allow `clr af`. `cal af`, `jmp t, af` and `jrx t, af` still assemble (not in scope).

## [19] Compiler: token-based `#define` instead of substring replacement — 2026-11-22

Tags: `compiler` `bdos` `tests` `docs`
PR: [#148](https://github.com/bcichonski/bc16/pull/148)
Builds on: #14, #15

### What was built
- `bc.py` `parse_define`/`apply_defines`: the name is the first token and the value is the rest of the line, so values with spaces work. Only whole identifiers are replaced, in code and in the string right after `asm`. Other strings, char literals and `//` comments are left alone, numbers are scanned whole (`0x10` never matches `x10`), and a replaced value is not rescanned.
- A redefinition with a different value prints `<file>: warning: 'NAME' redefined`, and the last value still wins. A malformed `#define` is `<file>: error: …` with exit 1.
- New `src/bc/tests/bc_define_tests.py` (16 tests).
- `src/bdos/bdioh.b`: the dead first definition of `BDIO_FOPEN_FDD_NOT_READY` is removed, so behaviour is unchanged.
- Docs: Preprocessor table in `docs/03-compiler.md`, `src/bc/CLAUDE.md`, design decision C5.

### Key decisions reflected in the diff
- Every program compiles to byte-identical `.basm` (`code_size.py --check` delta 0). `bc_dbg.py` keeps its own old `preprocess()` (out of scope).

## [56] CPU/ISA: register-count shl/shr settled as `58 r5` / `58 r6` — 2026-11-22

Tags: `emulator` `assembler` `abi` `tests` `docs`
PR: [#147](https://github.com/bcichonski/bc16/pull/147)
Builds on: #55

### What was built
- No behaviour change: the assembler already emits every 8-bit register op as the long form `58 ro` (`shl ci` → `58 45`), and the CPU decodes it. The issue's `5d 40` came from the CPU-only short alias `5(o|8) r0` (sub/and/or/xor only).
- `src/bc64/bc8183_cpu.py`: comment only. The note in `op_CLC` now describes the long form and the short alias.
- The pinned `test_shl_shr_register_forms_are_unreachable` is replaced by `test_single_byte_5d_5e_are_inc_dec` and six `ShiftFlagTests` for `58 r5`/`58 r6`. New assembler tests `TestShiftRegisterForms` and `TestShiftRegisterGrammar`.
- Docs: a new "8-bit ALU encoding" subsection in `docs/01-emulator.md`, a note in `docs/02-assembler.md`, and design decision E15.

### Key decisions reflected in the diff
- Register-count shifts exist in the ISA, encoded as the long register form. BASM must emit the same bytes.

## [59] CPU: RET stops on a single push frame — 2026-11-20

Tags: `emulator` `abi` `tests` `docs`
PR: [#144](https://github.com/bcichonski/bc16/pull/144)
Builds on: #7

### What was built
- `op_RET` and a new `ret_stop()` in `src/bc64/bc8183_cpu.py`: a single push frame on top (no second push frame under it), or a top tag that is neither push nor call, stops the CPU like `KIL`. It prints `RET at XXXX: …, CPU stopped` to stderr and the trace, and leaves PC, registers and memory unchanged. A call frame returns as before, and two push frames still make a computed jump. The #7 bounds check still runs first.
- New `src/bc64/tests/test_cpu_ret_frames.py` (8 tests, including a headless `bc64.py` run).
- Docs: `docs/01-emulator.md` now gives the correct computed-jump order `psh lo; psh hi; ret` (the old text had it backwards), plus design decision E4, `src/bc64/CLAUDE.md` and roadmap step 10.

### Key decisions reflected in the diff
- An unknown top tag also stops, instead of being decoded as two push frames. A probe run showed no system or app code executes a non-call `RET`, so built programs are unaffected.

## [66] Assembler: every 16-bit ALU op on af is rejected with a clear error — 2026-11-20

Tags: `assembler` `tests` `docs`
PR: [#145](https://github.com/bcichonski/bc16/pull/145)
Builds on: #57, #10

### What was built
- `bc81asmc_grammar.py`: `mINC16`/`mDEC16` are tried before `mINC`/`mDEC`, so `inc af`/`dec af` parse.
- `bc81asmc_ast.py`: `inc af`, `dec af` and every 16-bit ALU op on `af` (`add sub mul div mod and or xor shl shr not`, both forms) are `cannot encode` errors that say why (the result would overwrite the flags in `f`) and suggest `csci`/`dsdi`. This check runs before the implied-pair rule, and `af` is gone from `PAIR16_IMPLIED`.
- Pinned test renamed `…_are_rejected_on_purpose`, and the `af` cases of `TestSixteenBitPairs` and the opcode-agreement table were updated. New grammar-order and diagnostics tests.
- Docs: `docs/02-assembler.md`, `docs/01-emulator.md`, design decision A8 (A7 no longer lists `add af, csci`), `src/bc81asmc/CLAUDE.md`, README known limitations.

### Key decisions reflected in the diff
- Owner's mid-run instruction "make other arithmetic blocked on af", read as every 16-bit ALU op. The CPU is unchanged, and all 29 build outputs are byte-identical.

## [58] CPU: 16-bit results on the A:F pair defined (docs + tests) — 2026-11-20

Tags: `emulator` `tests` `docs`
PR: [#140](https://github.com/bcichonski/bc16/pull/140)
Builds on: #53, #54

### What was built
- No CPU or assembler change. The behaviour is now documented: a 16-bit op with destination `af` reads `A:F` as one value, puts the high byte of the result in `A` and the flags in `F`, so the low byte is lost.
- `src/bc64/tests/test_cpu_alu.py`: `test_add16_on_a_f_pair` loses its `PINNED` note, and 5 new tests cover `F` as input low byte, `sub`/`mul` on `af` and the register form.
- Docs: `docs/01-emulator.md`, `docs/02-assembler.md`, design decision E14, roadmap step 9.

### Key decisions reflected in the diff
- Owner: "that is correct cpu behavior; af is not to be used in this context although allowed". The issue's two fix options were not taken. (#66 later made the assembler reject these forms.)

## [54] CPU: C is unsigned carry/borrow, O is signed overflow — 2026-11-20

Tags: `emulator` `bcos` `abi` `tests` `docs`
PR: [#143](https://github.com/bcichonski/bc16/pull/143)
Builds on: #53, #55

### What was built
- `src/bc64/bc8183_cpu.py`: `C` is the unsigned carry for `add`/`inc` and the borrow for `sub`/`dec` (borrow is new). `O` is two's-complement signed overflow. `mul16` sets `C` = `O` = product > 0xffff. Logic ops and a non-zero `div`/`mod` clear both, and `not` no longer sets `O`. Shift flags stay as #55 set them (E12).
- `src/bc81asmc/bcOS/bcos.basm`: the 9 `jmr o`/`jmr no` borrow tests after `sub` (`printhex4`, `upchar`, `prnt_fmt_char`, `gt16`, `gteq16`) are now `jmr c`/`jmr nc`. Instruction sizes are unchanged.
- 18 pinned tests in `test_cpu_alu.py` assert the new flags, plus new tests for signed overflow, borrow, `mul16` and logic ops, and `jmr c`/`nc`/`o` run as code in `test_cpu_control.py`.
- Docs: flags table in `docs/01-emulator.md`, design decision E13, README flag and jump-condition lists.

### Key decisions reflected in the diff
- The owner's mid-run note ("normal 'signed' behaviour") replaced the earlier "unsigned out of range" comment, and the usual 8-bit CPU meanings were adopted. Compiled programs are byte-identical; only the ROM changes.

## [64] Assembler: label or .def at address 0x0000 (regression tests, already fixed by #10) — 2026-11-20

Tags: `assembler` `tests` `docs`
PR: [#142](https://github.com/bcichonski/bc16/pull/142)
Builds on: #10

### What was built
- No assembler change: #10's pass-2 fix-up loop already resolves a name to 0x0000 and reports `undefined label` only when the result is `None`.
- New `TestAddressZeroTargets` in `src/bc81asmc/tests/bc81asmc_emit_tests.py` (9 tests): the issue's repro (`00 68 00`), `.def zero` through `jmp`/`cal`/`.mv`/`jrx`, and a label at 0 reached by `jmr`/`jrx`/`clr`/`.mv`. All 9 fail if the old falsy check is restored.
- `docs/02-assembler.md`: the Labels bullet and the `undefined label` row say a name may resolve to 0x0000.

## [55] CPU: shl/shr flags describe the shifted result — 2026-11-20

Tags: `emulator` `tests` `docs`
PR: [#141](https://github.com/bcichonski/bc16/pull/141)
Builds on: #53

### What was built
- `src/bc64/bc8183_cpu.py`: for `shl`/`shr` and `shl16`/`shr16`, `Z`/`N` come from the stored result, `C` is the last bit shifted out (0 for a count of 0 or more than the width), and `O` is 1 when `shl` shifts out a 1 bit (always 0 for `shr`). Large register counts are capped at the width. `set_flags` loses its `raw_zn` parameter.
- `test_cpu_alu.py`: 7 shift tests get new expectations, and new `ShiftFlagTests` cover the edge counts and `jmp c`/`jmp z` after a shift run as code.
- Docs: `docs/01-emulator.md`, design decision E12, roadmap step 6.

### Key decisions reflected in the diff
- A shift by 0 clears `C` and `O`. An audit of all 165 shifts in the built `.basm` files found nothing that reads their flags, so no program changed.

## [53] CPU: zero flag from the stored result after a wrap — 2026-11-19

Tags: `emulator` `tests` `docs`
PR: [#139](https://github.com/bcichonski/bc16/pull/139)

### What was built
- `set_flags`/`set_flags16` in `src/bc64/bc8183_cpu.py` compute `Z` and `N` from the stored value, so a wrap to `0x00`/`0x0000` sets `Z` (8-bit `add`/`inc`/`not`, 16-bit `add`/`inc`/`mul`/`shl`/`not`). `C`/`O` and the 8-bit shift flags are unchanged (left to #54/#55).
- The seven pinned tests now assert `Z = 1`, and new tests (`test_shl16_wrap_to_zero_sets_z`, `JumpOnZeroAfterWrapTests`) run `jmp z` after a wrap as code.
- Docs: flags table in `docs/01-emulator.md`, design decision E11.

### Key decisions reflected in the diff
- Only #53 was done; #54/#55 are separate roadmap steps. An audit of every `z`/`nz` jump in the built `.basm` files found none after a wrapping op, so built programs are byte-identical.

## [57] Assembler: enforce the implied second pair of 16-bit register-pair ops — 2026-11-19

Tags: `assembler` `abi` `tests` `docs`
PR: [#138](https://github.com/bcichonski/bc16/pull/138)
Builds on: #10

### What was built
- `check_pair16` in `src/bc81asmc/bc81asmc_ast.py`, called from `CLC16_R_R`, `CLC16_R_IMM`, `INC16`, `DEC16` and `NOT16` before anything is emitted. The register form accepts only the pairs the CPU implies (`csci, dsdi`, `dsdi, csci`, `af, csci`), and an unknown pair name gets its own message. Both are positioned `cannot encode` errors.
- New `TestSixteenBitPairs` in `bc81asmc_compile_diag_tests.py`. The pinned opcode-agreement test now runs the hand-encoded `5F A8 88` and asserts that `dsdi` is added.
- Docs: implied-pair table in `docs/02-assembler.md` and `docs/01-emulator.md`, design decision A7, roadmap step 8, `src/bc81asmc/CLAUDE.md`.

### Key decisions reflected in the diff
- The CPU keeps reading only the first pair, and the assembler enforces the convention (owner decision). BASM must apply the same rule. Valid lines encode as before.

## [15] Compiler: code-size and codegen tracking (`code_size.csv`) — 2026-11-19

Tags: `compiler` `build` `tests` `docs`
PR: [#135](https://github.com/bcichonski/bc16/pull/135)
Builds on: #90, #92

### What was built
- New `scripts/code_size.py`: builds every program (each `.b` with `main`: 13 in `src/bdos/`, 5 in `src/bc/code/`) in a temp copy and reports start address, size (`.btap` codelen) and a 12-digit SHA-256 of the `.basm`. With no flag it prints a Markdown table with Δ and always exits 0. `--check` exits 1 on any change, and `--record` appends changed rows.
- New append-only `src/bc/code_size.csv` (`date,program,start,bytes,basm_sha`, latest row per program wins), seeded with all programs.
- New `scripts/tests/test_code_size.py` tests the script on temp trees. In CI, `unit (3.14)` runs it with `continue-on-error` and puts the table in the job summary.
- Docs: `src/bc/CLAUDE.md`, `docs/03-compiler.md`, root `CLAUDE.md`, `docs/analysis/06-toolchain.md`, `history.txt`.

### Key decisions reflected in the diff
- Metrics only (owner): no golden `.basm` is tracked, and nothing fails CI when a program's size or code changes. The grammar-test repair was already done on master.

## [4] Emulator fixes: negated jrx, div/mod by zero, FDD failure state — 2026-11-19

Tags: `emulator` `devices` `tests` `docs`
PR: [#137](https://github.com/bcichonski/bc16/pull/137)
Builds on: #7

### What was built
- `op_EXT` in `src/bc64/bc8183_cpu.py`: `jrx` takes the negation bit from the test code (`t & 0x4`), so `jrx nz/nc/nn/no` work in both forms. An unknown EXT sub-opcode stops the CPU cleanly with one stderr line, instead of raising `UnboundLocalError`.
- 16-bit `div`/`mod` by zero (immediate and register forms) sets `O`, leaves the destination and `Z/N/C` unchanged and continues; a non-zero divisor clears `O`.
- `FloppyDriveV1.write_byte` in `src/bc64/bc64_io.py`: the `setate` typo is fixed, so an unhandled byte (including READSECT/WRITESECT outside READY) puts the drive in `STATE_DRIVE_FAILURE` until PING/CFG/SETDRV.
- The #4 expected-failure tests run as normal tests. New tests cover every negated/plain `jrx` flag in both forms, div/mod by zero, a headless CLI run and FDD recovery. The emulator suite has no expected failures left.
- Docs: `docs/01-emulator.md`, `docs/02-assembler.md`, `src/bc64/CLAUDE.md`, design decision E10, and the roadmap's owner-decision table (#4 → #136).

### Key decisions reflected in the diff
- Division by zero sets a flag instead of stopping the CPU (owner). In B, `x / 0` gives `x`; follow-up #136 decides the compiler side.

## [111] bdos: rm no longer lets a new file overwrite another file; ls free-sector count — 2026-11-19

Tags: `bdos` `filesystem` `apps` `tests` `docs`
PR: [#134](https://github.com/bcichonski/bc16/pull/134)
Builds on: #37, #89

### What was built
- `src/bdos/bdio.b`: `bdio_fcat_scanmem` now reads the free position back as `track << 8 | sector` (it was `<< 4`). After `rm` reordered the catalog, the old code could place a new file on top of an existing one.
- `src/bdos/ls.b`: free sectors are `1024 − (track × 16 + sector)` (the sector was added instead of subtracted).
- New `src/tests/test_e2e_rm_alloc.py` (rm a middle file, the last file on disc, and the last catalog entry, then `cp ls.prg new.prg`; checks that no other file changed and entries don't overlap). New `src/tests/test_e2e_ls_free.py` checks the free count against the manifest layout.
- Docs: Allocation in `docs/05-bdos.md`, prerequisites in `docs/analysis/07-self-hosted-compiler.md`.

## [109] Release bc64-v0.1: release notes and release docs — 2026-11-19

Tags: `build` `docs` `tests`
PR: [#110](https://github.com/bcichonski/bc16/pull/110)
Builds on: #90, #100

### What was built
- README `# BC64` opens with the `bc64-v0.1` (first preview) release notes, which `make_release.py notes bc64` prints as the Release body: running from the zip with `os.bdd` in A and `utils.bdd` in B, what is on each disc, and known limitations linked to open issues.
- README Releases section: a `bc64-v0.1` row (bc64 tags start at v0.1), the `--tag bc64-v0.1` example and the owner's dry-run/tag/push steps. CLAUDE.md and the `make_release.py` help text are updated to match.
- New `Bc64ReleaseNotesTests` in `scripts/tests/test_make_release.py`.

### Key decisions reflected in the diff
- Tagging and publishing are left to the owner; the PR changes no pipeline (`TAG_RE` and the `bc64-v*` trigger already accept the tag).

## [100] utils.bdd gets theodore, hellowrd and a bdos calc; release zip ships both discs — 2026-11-13

Tags: `apps` `build` `tests` `docs`
PR: [#101](https://github.com/bcichonski/bc16/pull/101)
Builds on: #85, #2, #90

### What was built
- `src/bdos/calc.b` is ported to bdos (`#code 0x6000`, `#heap 0xf000`, malloc'd input buffer) and ships as `CALC.PRG` on `utils.bdd`. It is calc v1.1: `h` help, `+ - * /` on unsigned 16-bit decimals (results wrap), `q` → `bye`. New errors: `error: bad number`, `error: division by zero`, `error: unknown command, type h for help`.
- `THEODORE.PRG` moves from `os.bdd` to `utils.bdd`. `HELLOWRD.PRG` is on both discs as the same build. `utils.bdd` holds TEXTED, CALC, HELLOWRD and THEODORE.
- `scripts/make_release.py bc64` also zips `src/utils.bdd`, and a test pins that `release.yml` runs `./makedisc` first.
- New `src/tests/test_e2e_calc.py` with six input scripts, theodore e2e tests moved to the A/B setup, and `test_e2e_utils_disc.py` extended. The goldens lose only the THEODORE row.
- Docs: `docs/05-bdos.md` (layout and program tables), `docs/01-emulator.md`, README, CLAUDE.md files.

### Key decisions reflected in the diff
- calc guards division by zero itself, because the emulator's `alu_div16` crashed on it at the time (before #4). HELLOWRD stays on `os.bdd` as the smoke-test program.

## [85] Separate bootable utils.bdd disc for applications (TextEd first) — 2026-11-12

Tags: `build` `apps` `tests` `docs`
PR: [#99](https://github.com/bcichonski/bc16/pull/99)
Builds on: #37, #89, #92

### What was built
- New `src/utils.bddmanifest`: `BOOTSECT.BIN` 0/0, `DISC.CAT` 0/1, `BDOS.SYS` 2/0 and `TEXTED.PRG` 12/0 (`RX`). It uses the same boot and bdos sectors as `os.bdd`. `./makedisc` builds both discs, and the build is reproducible.
- `TEXTED.PRG` is removed from `src/disc.bddmanifest`. The default session is `os.bdd` in A and `utils.bdd` in B, and TextEd runs after `b:`. `utils.bdd` also boots on its own.
- `run_tests.py` requires `utils.bdd` as a build output, and the `--no-build` hint checks its manifest sources.
- New `src/tests/test_e2e_utils_disc.py` (plan match, catalog, system files byte-identical to `os.bdd`, reproducible, boots alone). TextEd e2e tests run on B, and `os.bdd` tests check that TEXTED is gone. Goldens lose only the TEXTED row.
- Docs: `docs/05-bdos.md`, `docs/01-emulator.md`, README, CLAUDE.md files.

### Key decisions reflected in the diff
- `utils.bdd` is a build output, not committed (since #92), and its catalog comes from the manifest.

## [89] e2e tests: derive disc positions from the manifest instead of pinning tracks/sectors — 2026-11-12

Tags: `tests` `build`
PR: [#96](https://github.com/bcichonski/bc16/pull/96)
Builds on: #37, #92, #49

### What was built
- `src/tests/e2e_harness.py` has `DISC_MASKS` for sessions that load from the system disc. It masks only layout numbers: the `SIZE TT SS LL` of each `ls` line, the hex free-sector count in `catalog entries free; HHHH sectors free` and lines that are only progress dots. Names, attributes, line order and line presence are never masked.
- New harness helpers `planned_entries`, `planned_entry` and `ls_line` read positions from `ftool_mkdisc.plan_disc()` on `src/disc.bddmanifest`. Tests compute the expected `ls` line from them instead of pinning it. They are used by `test_e2e_bdos`, `test_e2e_theodore`, `test_e2e_texted`, `test_e2e_disc` and `test_bc64_smoke`.
- The disc-dependent goldens (8 files) and `smoke_transcript.txt` are now stored masked.
- `run_tests.py --update-golden` sets `BC64_UPDATE_GOLDEN=1` for the e2e suite only, and still builds first unless `--no-build` is given. The smoke transcript test has the same update mode. CI's golden-regeneration step now calls `run_tests.py --group e2e --no-build --update-golden`.
- New `src/tests/test_e2e_layout_shift.py` builds a disc in a temp dir with `HELLOWRD.PRG` grown by 8 zero sectors, which moves every later file. It runs the position-sensitive scenarios on that disc and compares them, masked, with the committed goldens. It only compares and never writes a golden.
- Harness self-tests for the masks and planned entries, and `test_run_tests.py` cases for `--update-golden`.
- Docs: "Masks and derived positions" in `docs/01-emulator.md`, plus the refresh command in `CLAUDE.md`/`src/bc64/CLAUDE.md`.

### Key decisions reflected in the diff
- `plan_disc()` is the single authority. Derived checks read the manifest, not the built disc's catalog, so a disc that disagrees with the manifest fails.
- `SIZE` is masked on every `ls` line, not on a list of "files that can grow", which would itself be pinned data.
- The toolchain, bdio-buffered and bcOS goldens stay unmasked because their output does not come from the system disc.

## [92] Build before test: stop committing the ROM, os.bdd and smoke.bdd (rest of #90) — 2026-11-12

Tags: `build` `tests`
PR: [#94](https://github.com/bcichonski/bc16/pull/94)
Builds on: #90, #37, #50

### What was built
- `src/bc81asmc/bcOS/bcos_v1_2_0.b81`, `src/os.bdd` and `src/bc64/testdata/smoke.bdd` are deleted. `.gitignore` now ignores all ROMs and discs.
- `run_tests.py` builds the ROM and discs before the e2e suite (`--group e2e` or `all`) by running `./buildos && ./buildtools && ./buildapps && ./makedisc` once in `src/`. `--group unit` never builds. `--no-build` skips the build, and a missing ROM, `os.bdd` or manifest source is then reported as FAIL with the path and the build command. If the build fails, e2e is reported FAIL and the other suites still run.
- Every e2e test boots a temp copy of the built `os.bdd`. `SMOKE_DISK` is removed from the harness, and `test_bc64_smoke` runs the transcript test on `os.bdd`.
- The real-ROM tests moved from `test_bc64_cli.py`/`test_bc64_toolchain.py` to the new `src/tests/test_e2e_rom.py`, which boots the freshly built ROM headless without a floppy.
- `src/run` checks for the ROM and `os.bdd` first and exits 1 naming what is missing and the build command. Tests are in the new `src/tests/test_run_script.py`.
- `scripts/make_release.py bc64` takes the ROM and `os.bdd` from the working-tree build (mode 0644) and fails with the build command when they are missing. The other files still come from git objects.
- CI: the e2e job runs `run_tests.py --group e2e`, which builds. The "refresh frozen smoke disc" and "check smoke disc is current" steps are gone, and a final guard step fails on any `git status` change after the build and tests. `release.yml` is simplified to match.
- Docs: design decision G12 is rewritten to "only sources are committed; build before test", and G3 is marked superseded. README, `CLAUDE.md` and component docs describe building after a fresh clone.

### Key decisions reflected in the diff
- The build is triggered by the e2e suite inside `run_tests.py`, so CI and local runs use the same code path.
- No hand-made `.bdd` fixtures remain. `smoke.bdd` was only a copy of `os.bdd`, so the harness uses the built disc everywhere.

## [14] Compiler: quiet output by default, debug prints behind --verbose — 2026-11-12

Tags: `compiler` `build` `tests`
PR: [#93](https://github.com/bcichonski/bc16/pull/93)
Builds on: #10, #12

### What was built
- New `src/bc/bc_log.py` holds the compiler's output channels. `trace` goes to stdout and only with `--verbose`. `info` always goes to stdout. `error`/`warning` go to stderr as `<file>: error: <message>`, or `<file>:<line>:<col>: error: …` once a location is known, and `error_context` prints the source line with a caret.
- `bc.py` and `bc_ast.py` route every trace print through `bc_log`. Without `--verbose`, a successful compile prints one line, `bc: <infile> -> <outfile>`. An error is one stderr line with exit code 1 and no `.basm` output; the traceback is printed only with `--verbose`.
- `--verbose` prints the old trace unchanged and still writes `<name>.genb`.
- `src/bcc` and the `bcc` console command (`bc64_toolchain.py`) no longer pass `--verbose` to the compiler, so a build prints one line per program and writes no `.genb`.
- New `src/bc/tests/bc_output_tests.py` covers quiet vs verbose output, the summary line, the error format and the exit code. There is also a `bcc` launcher test in `test_bc64_toolchain.py`.
- Docs: design decision C6, `docs/03-compiler.md` and `src/bc/CLAUDE.md`.

### Key decisions reflected in the diff
- A module-level helper is used rather than a `Context` attribute, because trace sites sit in `Scope`, `Context`, the AST nodes and the preprocessor. `bc.preprocess(…, verbose, …)` and `bc.compile(ast, verbose)` keep their signatures.
- The error header matches the assembler's (#10), so source locations (#28) only need to be added.
- There is one level, `--verbose`, with no separate `--trace`.

## [90] Build cleanup: GitHub Release zips instead of release/ folders, and rules for which build outputs are committed — 2026-11-12

Tags: `build` `tests` `docs`
PR: [#91](https://github.com/bcichonski/bc16/pull/91)
Builds on: #12, #37, #50

### What was built
- The whole `release/` folder is deleted: the frozen `bc16_v1.0` and `bc32_v1.0` emulators, SDKs, tapes and discs.
- New `scripts/make_release.py` (stdlib only):
  - `bc64 --tag NAME` zips the tracked files of the current machine into `NAME.zip`, leaving out tests, test data, CI and planning docs.
  - `legacy bc16|bc32` rebuilds `<gen>-v1.0.zip` from `release/<gen>_v1.0/` at `7d4cda9`, plus `rom/`. The bc32 ROM comes from the release commit `6304761`. The bc16 ROM is assembled from `bd2498a`'s `bcos.basm` with that commit's assembler.
  - `notes` prints a generation's release notes from the README.
  - Everything is read from git objects. Tests are in `scripts/tests/test_make_release.py`, run as the new unit suite `release`.
- New `.github/workflows/release.yml` runs on `bc64-v*` tags: install, build, tests, zip, upload and create the GitHub Release. README has a "Releases" section with the commands for the owner to publish the legacy zips.
- `.gitignore` is rewritten as one commented block. All `.btap` and `.sectors` files, compiler `.basm` under `src/bdos/` (except `boot.basm`), all `.b81` except the current ROM, and all `.bdd` except `os.bdd`, `utils.bdd` and the test fixtures are now ignored. `src/bdos/testb.sectors` stays tracked.
- 60 generated files are untracked: every `src/bdos` `.basm`/`.btap`/`.sector(s)`, `src/bc/code/*`, `bcos.btap`, the old ROMs `bcos_v1_1_0.b81`/`bcos_v1_1_1.b81` and `src/bdos.bdd`.
- `bc.py` writes a `; generated by bc from <file>.b - do not edit` header on every `.basm`. This is tested in `src/bc/tests/bc_header_tests.py`.
- Tests moved next to their tool: `src/bc/tests/`, `src/bc64/tests/`, `src/bc81asmc/tests/`, and `src/tests/` for the tools directly in `src/` (ftool, launcher, runner, whole-system e2e, `e2e_harness.py`). `run_tests.py` follows them. It reports a missing disc-manifest source as an e2e FAIL with the build command instead of running.
- CI: the unit job uses `fetch-depth: 0` for the release tests. The e2e job builds the ignored intermediates, restores the committed ROM/`os.bdd` with `git checkout`, and fails if the build leaves any status change.
- Docs: new design decision G12, G3 and G9 rewritten (generations are frozen as tagged GitHub Releases), and the component docs and `CLAUDE.md` files are updated for the new paths and build steps.

### Key decisions reflected in the diff
- Publishing is left to the owner: the PR adds the tooling and workflow but pushes no tags and creates no releases.
- The bc32 zip takes its ROM from `6304761`, not `7d4cda9`. The later copy crashes the bc32 emulator at start.
- CI rebuilds the intermediates but never compares rebuilt outputs with the committed ROM/disc. The owner ruled out a rebuild-equals-committed test.

## [37] bdos: build os.bdd from a disc manifest (ftool mkdisc) instead of a hand-made catalog — 2026-11-11

Tags: `bdos` `filesystem` `build` `tests`
PR: [#88](https://github.com/bcichonski/bc16/pull/88)
Builds on: #2, #47, #49

### What was built
- New `src/ftool_mkdisc.py`: `parse_manifest`, `plan_disc`, `encode_catalog`, `build_image` and `mkdisc`.
  - It reads a text manifest with one `NAME.EXT SOURCE ATTRIBS [role=boot|catalog|system] [at=T/S] [max=N]` per line, places the files back to back, numbers all 248 catalog entries and writes the `.bdd`.
  - Each role's hardware rules are enforced: boot is `at=0/0 max=1`, 128 bytes, with the `BD 05 01 01` signature; the catalog is `DISC.CAT -` at `0/1 max=31`; system is at `2/0`. `max=N` checks the size and reserves a slot.
  - All checks run before anything is written. On error it raises `MkdiscError`, and no output file is left behind.
- `ftool mkdisc MANIFEST OUT` dispatches to it and prints `mkdisc: error: …` with exit 1.
- New `src/disc.bddmanifest` holds the system disc layout: boot, catalog, `BDOS.SYS` at `2/0 max=160` (the whole boot-loader range), `LS.PRG` at `12/0`, then the other programs, `TEST.B` and `THEODORE.PRG` back to back.
- `makedisc` builds `os.bdd` with one `./ftool mkdisc disc.bddmanifest os.bdd` instead of 13 `importsector` calls. `src/fcat0800.sector` (the hand-made catalog) is deleted.
- `os.bdd`/`smoke.bdd` are rebuilt. Catalog lengths now come from the real builds: `CP.PRG` is 57 sectors, which fixes the truncation behind #49's `expectedFailure` cp test, now a normal test. HELLOWRD is 14 sectors, and later files moved.
- Tests:
  - `src/test_ftool.py` (≈550 lines) covers manifest parsing, placement, role rules, limits and validate-then-write.
  - New `src/test_e2e_disc.py` checks `os.bdd`/`smoke.bdd` against the manifest, that a corrupt length or source byte is detected, `ls -a` listing every file, and every utility printing its usage and returning to the shell. New goldens are `disc_help` and `disc_ls_all`.
  - `CATALOG_LINES` and the `bdos_ls`/`bdos_rm`/`bdos_hellowrd` goldens are updated.
- Docs: design decision D8. The layout requirements moved from `docs/05-bdos.md` and `src/bdos/bdos.md` into the manifest, and the docs now refer to it. There is also a caveat that discs copied before #37 number only catalog entries 0–15.

### Key decisions reflected in the diff
- The manifest is named `.bddmanifest` because `.gitignore` has `*.manifest`, so `.gitignore` is untouched.
- `BDOS.SYS` covers all 160 loader sectors, zero after the build, so the catalog says exactly what the loader reads.
- At most 247 of the 248 entries can be used. With all 248 in use, `bdio_fcat_read` would report end-of-catalog.
- The old `createbdd`/`importsector`/`exportsector`/`dumpsector` commands are kept.

## [2] Port "Looking for uncle Theodore" game to bdos system disc — 2026-11-11

Tags: `apps` `bdos` `abi` `emulator` `devices` `build` `tests`
PR: [#87](https://github.com/bcichonski/bc16/pull/87)
Builds on: #1, #49

### What was built
- New bdio call `BDIO_RANDOM` (`0x1a`) in `bdio.b`. `bdio_random(max)` reads two bytes from the RNG port `0x05` (`BDIO_RNG_PORT`) and returns the 16-bit word, or `word % max` when `max` isn't 0. Both constants are in `bdioh.b`.
- New opt-in include `src/bdos/random.b` with `random(max)`, a wrapper around `bdio_call(BDIO_RANDOM, …)`. It must be included after `bdosh.b`.
- `theodore.b` is v1.1. It includes `bdosh.b` + `random.b` instead of `stdio.b`, and the "What time is it?" seed prompt (`getRandomSeed`) is replaced by `random(MAXSTOPS)`. The stop numbers are `word`s, the prompt reads `(0..99) or 100 to quit`, and the title typo ("ucle") is fixed.
- `THEODORE.PRG` is on `os.bdd` at 53/0 (38 sectors). `buildapps` builds it, `makedisc` imports it, and `fcat0800.sector` has its catalog entry. `bdos.basm`/`.btap`/`.sector` are rebuilt for the new call.
- Emulator: `bc64.py --random-seed N` (decimal or `0x` hex, ≥ 0) seeds `RandomGenerator` so port `0x05` is reproducible. `run_session(seed=)` in `e2e_harness.py` passes it through.
- Tests:
  - New `src/test_e2e_random.py` with `testdata/e2e/random_prog.b` checks bounded values, same seed gives the same output, and different seeds give different output.
  - New `src/test_e2e_theodore.py` checks the catalog entry and `ls`, a seeded game played to "found", quitting with 100 or a value over 255, and different seeds giving different secret stops.
  - Seeded `RandomGenerator` unit tests and `--random-seed` CLI tests. The `bdos_ls`/`bdos_rm` goldens and the smoke transcript are updated.
- Docs: design decision D7 (optional services are opt-in includes), `BDIO_RANDOM` in `docs/05-bdos.md`, and `--random-seed` in `docs/01-emulator.md`.

### Key decisions reflected in the diff
- The RNG is a bdos call with its wrapper in its own include, not in `bdosh.b`. The compiler links every function of every include, so programs that don't use it don't grow.
- The seed comes from port `0x05`, not the RTC.
- The bdos version stays `bDOS 1.1`: a new call number doesn't change the existing ABI.

## [1] Complete TextEd v1.2 on bdos 1.1 (load/save, rebuild system disc) — 2026-11-11

Tags: `apps` `build` `tests`
PR: [#86](https://github.com/bcichonski/bc16/pull/86)
Builds on: #47, #49

### What was built
- `texted.b` checks for missing arguments by testing the word's first byte (`peek8(Pwstart)`, `peek8(Pwend)`) instead of the pointer. `s` without a name, `l` without a name, and `i`/`p`/`d` with missing numbers now print an error and do nothing.
- The build scripts `buildos`, `buildtools`, `buildapps`, `makedisc`, `ftool`, `run` and `run_tests` are now file mode `100755`. A new root `.gitattributes` keeps them and `bcc` LF. `buildos`, `ftool` and `run` pick `winpty python` on Git Bash, else `python3`, else `python`, so `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` works on Linux.
- `texted.basm`/`.btap`/`.sectors` are rebuilt (TEXTED.PRG is 14334 of 14336 bytes in its 112-sector slot), `os.bdd`/`smoke.bdd` are refreshed, and `bcos.btap` is rebuilt (it was stale).
- New `src/test_e2e_texted_commands.py`: save or load without a name, a name over 12 characters, and insert/print/delete with missing numbers.
- New `src/test_e2e_texted_flows.py`: the start-up banner, insert/print/delete/save with the `ls` size check, and a large file that loads after a restart, with `m` still working.
- Docs: the `texted` row in `docs/05-bdos.md` and the build instructions in `CLAUDE.md`.

### Key decisions reflected in the diff
- Only TextEd is fixed. #82 (one `strnextword` for all tools) stays open, because changing `strings.b` rebuilds every program and TEXTED had almost no room left.
- The disc layout doesn't move: TEXTED stays at 45/0 with 112 sectors.
- The planned full-rebuild e2e check (`test_e2e_build.py`) was removed at the owner's request ("too rigid"). A full rebuild stays a manual check.

## [8] Assembler modernisation: .assert directive to enforce memory-map and ABI addresses — 2026-11-10

Tags: `assembler` `compiler` `bdos` `abi` `tests`
PR: [#84](https://github.com/bcichonski/bc16/pull/84)
Builds on: #10

### What was built
- New `.assert <a> <op> <b>` directive in bc81asmc (`ASSERT` node in `bc81asmc_ast.py`, `dASSERT` in the grammar).
  - Operands are a `:label`/`.def` name or an 8/16-bit hex literal. The operators are `=` `!=` `<` `<=` `>` `>=`.
  - It emits no bytes. `compile()` evaluates all asserts in pass 2 and reports `assertion failed: <l> <op> <r> (0xLLLL <op> 0xRRRR)` or `undefined label` through the #10 diagnostics.
- `boot.basm` ends with `bd_end: .assert :bd_end <= 0x0e80`, so the boot loader must fit its 128 bytes.
- The compiler (`bc_ast.py` `Context`) ends every program with `sys_codeend: .assert :sys_codeend < <heap>`.
- New preprocessor line `#codelimit 0xHHHH` (per compile) adds a second assert. `bdos.b` uses `#codelimit 0x5d00` so bdos ends below the file buffers (`BDIO_FDESCBUF_ADDR`).
- All built programs are regenerated with the end-of-image asserts (one line each in `bdos`, `ls`, `cp`, `format`, `rm`, `cha`, `cat`, `helloworld`, `texted`).
- Tests:
  - New `bc81asmc_assert_tests.py` covers the grammar, operators, failure and undefined-operand messages, and no bytes emitted.
  - New `bc81asmc_contract_tests.py` adds the bcOS contract asserts (`os_metacall = 0x0008`, `os_metatab = 0x000c`, `user_mem <= 0x0d80`) to `bcos.basm` and checks they hold and fail when broken.
  - New `bc_assert_tests.py` covers the compiler's emitted asserts and `#codelimit`.
- Docs: decisions A3 (the `.assert` exception to "no expressions"), A6 and G2, `docs/02-assembler.md` and `docs/03-compiler.md`.

### Key decisions reflected in the diff
- `.assert` is a check, not an expression language: no arithmetic, and `=` means equality.
- The end label sits on the assert line, so it takes the current address and costs no bytes.
- The bdos limit is a generic `#codelimit` preprocessor line rather than a special case in the compiler or inline `asm` in `bdos.b`.
- The bcOS asserts are added only in memory by the contract test. `bcos.basm` itself is left for #30.

## [12] Assembler modernisation: replace Python 3.7 Pipfile with a top-level pyproject.toml — 2026-11-10

Tags: `build` `tests`
PR: [#83](https://github.com/bcichonski/bc16/pull/83)
Builds on: #50, #13

### What was built
- New root `pyproject.toml` (setuptools ≥ 64): project `bc64` 1.0.0, `requires-python >=3.10`, `dependencies = ["parsy>=2.2,<3"]`, MIT license. It defines console scripts `bc64`, `bc81asmc`, `bcc` and `ftool`. Only the launcher module is packaged (`package-dir = src`, `py-modules = ["bc64_toolchain"]`).
- New `src/bc64_toolchain.py` launcher. It runs the existing scripts in-process with `runpy` (script directory first on `sys.path`, caller's cwd and arguments untouched). `bcc` runs `bc.py` then `bc81asmc.py` as child processes. A missing source tree prints the `pip install -e .` hint and exits 1.
- `src/bc81asmc/Pipfile`, `Pipfile.lock` and the root `requirements.txt` are deleted, and `run_tests.py`'s hint says `pip install -e .`.
- CI installs with `pip install -e .` with the pip cache keyed on `pyproject.toml`. The unit job runs `bc64`/`bc81asmc`/`bcc --help` and `ftool createbdd` from outside the checkout.
- New `src/test_bc64_toolchain.py` checks that each console command matches its script (run outside `src/`), help/usage, error exit codes, `bcc` stopping after a compile error, and the install hint without a traceback when the source tree is missing.
- Docs: install steps in `README.md`, `CLAUDE.md`, `docs/README.md` and the component docs. Design decisions are updated.

### Key decisions reflected in the diff
- A launcher module rather than package imports: flat imports and the per-directory test commands stay exactly as they were.
- Editable install (`pip install -e .`) is the only supported install, because the tools run from the source tree.
- The build scripts (`bcc`, `ftool`, `buildos`, …) are not changed.
- CI checks `ftool` with `createbdd`, because `ftool` with no arguments exits 1.

## [10] Assembler modernisation: error messages with file:line:column — 2026-11-10

Tags: `assembler` `bcos` `b-stdlib` `tests`
PR: [#81](https://github.com/bcichonski/bc16/pull/81)

### What was built
- New `src/bc81asmc/bc81asmc_diag.py` holds the `Diagnostic` record, the `AssemblerError` exception, `format_diagnostic`, `line_col_at` and `parse_error_to_diagnostic`. Diagnostics are 1-based `file:line:col: error: message`, followed by the source line and a `^` caret, with a tab counting as one column.
- The grammar records positions with a zero-width `pos` parser and `SourceName` (a `str` that carries `line`/`col`) for label definitions, references and `.def` names.
- `compile()` collects all diagnostics instead of raising on the first one:
  - undefined labels (one per use);
  - out-of-range 7-bit/15-bit relative jumps (the old wording is kept);
  - code past `0xffff`;
  - `cannot encode '<line>': …` for operands the encoder can't handle (the line emits no bytes);
  - duplicate labels, duplicate `.def` names and label/`.def` clashes, naming the line of the first definition.
- A label or `.def` at `0x0000` now counts as defined.
- `main()` prints parse errors (the first one only) and compile errors to stderr. It exits 1 without writing an output file, and adds the traceback with `--verbose`. Progress lines stay on stdout.
- The two duplicate definitions in committed sources are renamed. The first `exec_load_end` in `bcos.basm` is now `exec_load_err`, and the first `strnextword` in `strings.b` is now `strnextwordnull`. The bdos `.basm` files are regenerated, and all `.btap` files are byte-identical.
- New tests:
  - `bc81asmc_diag_tests.py` covers the formatter and parse-error conversion.
  - `bc81asmc_compile_diag_tests.py` covers the collected errors.
  - `bc81asmc_cli_tests.py` covers stderr, exit 1 and no output file.
  - The emit and opcode-agreement tests are adjusted.
- Docs: an "Errors" section in `docs/02-assembler.md`, design decision A6, and `src/bc81asmc/CLAUDE.md` (how new checks report).

### Key decisions reflected in the diff
- Parsing stops at the first syntax error, because parsy's `many()` cannot resume. The later passes run to the end, so all undefined labels show in one run.
- Duplicate definitions are now errors instead of "last one wins". The renamed first `strnextword` is kept as dead code because deleting it would change the size of every program.

## [7] Emulator memory must be the full 64 KB (0x0000-0xffff) — 2026-11-10

Tags: `emulator` `devices` `abi` `tests`
PR: [#80](https://github.com/bcichonski/bc16/pull/80)
Builds on: #3, #49

### What was built
- `bc64.py` replaces `TOPMEM` (`0xffff`, used as a size) with `MEMORY_SIZE = 0x10000`, `TOP_ADDRESS = 0xffff` and `STACK_TOP = 0xfffe`. Memory is the full 64 KB.
- A start-up step, `Bc64.write_top_kil()`, puts `KIL` at `0xffff`, so running or jumping to the end of memory halts. `dump_mem` writes all 65536 bytes.
- `Bc8183` takes `stack_top` from its owner. `Bc64` passes `0xfffe`, and a bare CPU keeps `membus.size - 1`.
- New `stack_fault` check in `PSH`, `POP`, `CAL` and `RET`. A stack access past the top of memory (empty stack) or below `0x0000` (overflow) stops the CPU like `KIL`, with registers and memory untouched. It prints `<op> at <pc>: <reason>, CPU stopped` on stderr and in the debug trace, and the exit code is 0. The stack dump handles an empty or incomplete stack.
- Floppy DMA addresses wrap at `0xffff` (`FloppyDriveV1` read and write).
- Monitor `q` and a bad-argument command (`d 00`) now stop cleanly instead of crashing. New e2e scenarios `bcos_quit` and `bcos_bad_arg` pin this in `test_e2e_bcos.py`.
- New tests:
  - `test_cpu_stack_bounds.py` covers empty-stack and overflow stops, round trips at the top of memory, and the stack dump.
  - `test_dma_wrap.py` covers sector reads and writes across `0xffff`.
  - `test_membus.py` covers the constants, both ends of memory, `KIL` at `0xffff` and PC wrap.
  - `test_bc64_cli.py` covers the 64 KB dump ending in `KIL` and a clean stop with exit 0.
- Docs: the memory map in `docs/01-emulator.md`/`docs/05-bdos.md` (stack from `0xfffe`, `0xffff` = `KIL`) and the design-decision memory map.

### Key decisions reflected in the diff
- The size, top address and stack top are three separate constants, and `TOPMEM` is removed rather than kept as an alias.
- The stack is the one place that fails. The PC, register pairs and DMA wrap modulo `0x10000`.
- `MemBus` stays a plain sized bytearray. The CPU and DMA handle bounds and wrap.
- bcOS is not changed: `q` and bad arguments were empty-stack `RET`s, and the clean stop is enough.

## [47] TextEd: file saved before a restart loads but shows no text — 2026-11-09

Tags: `apps` `build` `tests`
PR: [#77](https://github.com/bcichonski/bc16/pull/77)
Builds on: #76, #49

### What was built
- `texted.b` `l <file>` now actually loads: `loadFile` opens the file in buffered mode (was sector mode) and `readLines` parses `<number> <text>` records as it reads 128-byte chunks, so a record can span chunks. It inserts each one with `insertLineBuf`. Before, it only printed the raw lines. Records with no valid number (over 65535 or not digits) or no text are skipped, and text longer than `MAXLINELENGTH` is truncated.
- `l` replaces the buffer: the existing lines are freed only after the file opens. A missing file prints the bdio error and keeps the buffer.
- New `fileArg` helper shared by `s` and `l`: it parses `<file>`, normalises the name and prints `saving|loading <file>...`. It also fixes `poke16(Pwend, NULLCHAR)`, which wrote a byte too far, to `poke8`.
- TextEd list fixes: `findPreviousLine` handles reaching the end of the list (`PcurrLine = NULL`), and `insertLineBuf` appends after the last line without reading through a NULL `PnextLine`. The input buffer and `readsn` are `MAXLINELENGTH + 1`, and the `h` help says `l` replaces the buffer.
- `cat.b` `-c`: `printchars` carries the line length across sectors (`printbuf` and `printfile` pass `linelen` through), and the newline after each sector is now only printed in hex mode. A record that crosses a sector boundary is shown on one line.
- Every disc program is rebuilt from source (`boot`, `cat`, `cha`, `cp`, `format`, `helloworld`, `ls`, `rm`, plus the first committed `texted.basm`/`.btap`/`.sectors`). `fcat0800.sector` and `os.bdd` are updated: `CAT.PRG` is 62 sectors and `TEXTED.PRG` 112.
- `TEST.B` is now `src/bdos/testb.sectors`, which `makedisc` imports at 52/0, so a full `makedisc` gives a bootable disc.
- New `src/test_e2e_texted.py` (5 scenarios): save → restart → load, a file over one sector with 80-character lines, a missing file keeping the buffer, load replacing a non-empty buffer, and `cat -c` showing saved records whole. Golden `texted_roundtrip.golden.txt`.
- `smoke.bdd`/`smoke_transcript.txt` refreshed. The `bdos_cat`/`bdos_ls`/`bdos_rm` goldens and `CATALOG_LINES` in `test_e2e_bdos.py` are updated for the new catalog.
- Docs: a "TextEd file format" section and the updated catalog table in `docs/05-bdos.md`; design decision D6.

### Key decisions reflected in the diff
- The on-disc text format stays as it was: records end in `0x13` (the `CHAR_LF` of `texted.b` and `cat.b`), with one `0x00` after the last record and zero padding after that. Switching to `0x0a` was rejected because it would break existing files and `cat -c`.
- The committed build outputs were stale and gave an unbootable disc, so the whole program set was rebuilt rather than only TextEd.
- The `CP.PRG` catalog entry was deliberately left at 56 sectors (the build is 57). Fixing it flips #49's `expectedFailure` cp test, so the catalog was not synced to the builds wholesale.

## [76] bdos: buffered file I/O (bdio_fbinbufread / bdio_fbinbufwrite) loses and misreads data — 2026-11-09

Tags: `bdos` `build` `tests`
PR: [#78](https://github.com/bcichonski/bc16/pull/78)
Builds on: #49, #50

### What was built
- `bdio.b` `bdio_fbinbufread` was rewritten as one loop. It refills the handle's sector buffer when it is used up, copies `min(left in buffer, length)` from the buffer offset, and returns the bytes copied (a `word`, was `byte`). That count is less than `length` only at end of file, and `0` at EOF. The debug `printf`s are gone.
- `bdio_fbinbufwrite` was rewritten to match. It fills the buffer in chunks of any length and writes a sector to disc as soon as the buffer is full. It returns the bytes accepted (`word`), and `bdio_fclose` flushes the rest.
- Both calls check the handle's direction bit, its descriptor number and buffered mode before doing anything, and return `0` for a handle that isn't valid buffered I/O.
- `bdio_fbinopen_internal` sets up a buffer only for a valid handle, and starts a read handle's buffer counter at 128 (used up). `bdio_getfdesc_addr` moved above it.
- Rebuilt `bdos.basm`/`.btap`/`.sector`. `os.bdd` and `smoke.bdd` carry the new `BDOS.SYS`.
- New e2e test `src/test_e2e_bdio_buffered.py` with `testdata/e2e/bdio_buffered_prog.b`. It writes a 589-byte pattern in mixed chunk sizes, reads it back in other chunk sizes, and checks the file on the disc image (data + 51 zero padding bytes). Golden `bdio_buffered_run.golden.txt`. The CI golden-regeneration step includes the new module.
- Docs: the `0x18`/`0x19` return values and a new "Buffered I/O" section in `docs/05-bdos.md` (EOF, flush-on-full/flush-on-close, zero padding, buffer-counter meaning). `src/bdos/bdos.md` points there.

### Key decisions reflected in the diff
- The buffer counter means different things per direction: bytes already consumed on a read handle (128 = used up), bytes pending on a write handle (0..127 between calls).
- File length stays whole sectors. A buffered reader sees the zero padding after the last written byte before it gets `0` (EOF).

## [50] CI: GitHub Actions running the Python unit and e2e tests of all components — 2026-11-09

Tags: `build` `tests`
PR: [#74](https://github.com/bcichonski/bc16/pull/74)
Builds on: #48, #49

### What was built
- `.github/workflows/tests.yml` (`tests`) runs on pushes and PRs to `bc64`, with concurrency cancel and read-only permissions:
  - a `unit` job on a Python 3.10 / 3.14 matrix runs `run_tests.py --group unit`;
  - an `e2e` job (needs `unit`, Python 3.14) regenerates `smoke.bdd` and `smoke_transcript.txt` from `os.bdd`, fails if they differ from the committed copies (`git diff --exit-code src/bc64/testdata/`), then runs `run_tests.py --group e2e`;
  - when e2e fails, the job reruns the e2e modules with `BC64_UPDATE_GOLDEN=1` and uploads the golden patch and `testdata/` as the `e2e-golden-diff` artifact;
  - both jobs end with a guard that fails if a `cpudebug.log` appears or `release/` changes.
- `run_tests.py`:
  - `--group unit|e2e|all`;
  - the suites are chosen by rule (`select_src_modules`) rather than a fixed list: `emulator` (`bc64/test_*.py` and other `src/test_*.py`), `ftool`, `assembler`, `compiler`, and `e2e` (`test_e2e_*.py`, `test_bc64_smoke.py`);
  - `parse_counts` reads unittest's counts (failures, errors, skipped, expected failures);
  - when `GITHUB_STEP_SUMMARY` is set, a Markdown results table is appended to it;
  - a suite with no modules fails.
- New `src/test_run_tests.py` (17 tests): suite selection on a synthetic and the real tree, group filtering, parsing the counts, the summary table, and exit codes.
- Docs: a CI section in root `CLAUDE.md`, a README note, and an update to `docs/analysis/06-toolchain.md`.

### Key decisions reflected in the diff
- The per-component split and the summary are in `run_tests.py`, not in the YAML, so a local run and CI report the same thing from one command.
- The CI e2e artifact comes from regenerating the goldens after a failure, not from changes to the harness.
- Slow e2e scenarios (`BC64_E2E_SLOW`) stay off in CI.

## [49] End-to-end tests on the headless emulator (after #3) — 2026-11-09

Tags: `emulator` `devices` `tests`
PR: [#72](https://github.com/bcichonski/bc16/pull/72)
Builds on: #3, #48

### What was built
- `--no-floppy` option in `bc64.py`. It attaches the new `NoFloppyDrive` in `bc64_io.py` on port `0x08` (reads `0x00`, ignores writes), so bcOS goes straight to the monitor. It counts as a headless option and conflicts with `--disk-a`/`--disk-b` (usage error).
- New `src/e2e_harness.py`, a plain module rather than a test. It provides:
  - `run_session`: boots `bc64.py` on temp copies of the discs, fails on exit 3 or another non-zero exit, and checks that the source discs are untouched and no `cpudebug.log` appeared;
  - `check_golden`: a byte-exact compare with a unified diff, plus a `BC64_UPDATE_GOLDEN=1` update mode;
  - regex masks, marker assertions, and a `@slow` decorator (`BC64_E2E_SLOW`);
  - `read_catalog` / `disc_put`, a BFS catalog reader and a file writer that allocates the way bdos does.
- Scenarios in `src/test_e2e_bcos.py`, `test_e2e_bdos.py` and `test_e2e_toolchain.py`, with scripts and goldens in `src/bc64/testdata/e2e/`:
  - monitor: boot, unknown command, dump/write/print;
  - bdos shell on `smoke.bdd`: boot, `ls`, `cat`, `hellowrd`, `rm` (checked in `ls` and in the catalog), error paths;
  - toolchain: B source → `bc.py` → `bc81asmc.py` → `ftool btap2bin` → put on a disc → boot → run.
- Two bugs found by these tests are kept as `expectedFailure` scenarios with markers only, no golden: the tape `s`/`l` round trip, and `cp` swallowing all the remaining input.
- `src/test_e2e_harness.py` tests the harness itself (the session runner, goldens, masks, the slow decorator, the catalog helpers).
- Docs: an e2e section in `docs/01-emulator.md`, a note in `docs/05-bdos.md`, and design decisions E8 (`--no-floppy`) and E9 (e2e testing).

### Key decisions reflected in the diff
- `IOBus` raises `KeyError` on an unmapped port, so "no drive" is a stand-in device rather than a missing one.
- The disc depends on the scenario: monitor scenarios use `--no-floppy`, shell scenarios use the frozen `smoke.bdd`, and the toolchain scenario uses the live `os.bdd` and compares only the program output.
- Instruction limits are set at about 10x the measured need.
- No golden is ever written from broken output. A known bug is an `expectedFailure` that names its issue.

## [3] Emulator headless mode: disks, tape, keyboard and output from the command line — 2026-11-09

Tags: `emulator` `tests`
PR: [#71](https://github.com/bcichonski/bc16/pull/71)
Builds on: #48

### What was built
- `bc64.py` has an argparse CLI: `rom`, an optional `trace` word, `--disk-a`/`--disk-b`, `--tape-dir`, `--input` (`-` = stdin), `--output` and `--max-instructions`.
- The emulator runs headless when any of those options is given or stdin isn't a terminal. Piped stdin is then typed as keys. Without options and with a terminal, the console `Environment` is used as before.
- Exit codes: 0 for a halt or end of input, 2 for a usage error, 3 when the instruction limit is reached (with a message on stderr), and 1 for an exception.
- `Bc64.run(max_instructions)` is a limited run loop. Without a limit it still calls `cpu.run()`.
- New `ScriptedEnvironment` in `bc64_env.py`:
  - answers `Disk A/B name:` from the options without reading input;
  - reads keys from a file or stdin and folds LF, CR LF and CR into one CR;
  - raises `EndOfInput` when the input runs out, which ends the run cleanly with no memory dump;
  - resolves relative `.btap` names in `--tape-dir`;
  - copies every printer byte to `--output`.
- Tests:
  - `ScriptedEnvironmentTests` (12) in `test_env.py`;
  - `src/test_bc64_cli.py` (24): argument parsing, run and exit codes;
  - `src/test_bc64_smoke.py`: a byte-exact transcript of a bdos session on a frozen `testdata/smoke.bdd`, and a live check of `os.bdd` against markers that survive a rebuild.
  - Test data: `smoke_session.txt`, `smoke_live_session.txt`, `smoke_transcript.txt`, and `.gitattributes` `* -text`.
- Docs: a headless-mode section in `docs/01-emulator.md`, how to refresh the smoke disc and transcript in `src/bc64/CLAUDE.md`, and design decision E7.

### Key decisions reflected in the diff
- Headless mode is a separate environment class, so the console path is unchanged. The limited run loop repeats `cpu.run()` in `bc64.py`, so the two must be kept in step.
- End of input is a clean stop (exit 0, no dump). A script has to check its output as well as the exit code.
- Disk prompts are recognised by their text (`Disk X name:`).

## [48] Tests first: fix the current test suites, then add the missing unit tests — 2026-11-08

Tags: `tests`
PR: [#52](https://github.com/bcichonski/bc16/pull/52)
Builds on: #13

### What was built
- A single runner: `run_tests.py` at the repo root (standard library only). It runs the emulator, assembler and compiler suites as subprocesses, each in its own directory, and prints one PASS/FAIL line per suite. `requirements.txt` lists `parsy`, and `src/run_tests` became a thin wrapper around the runner.
- The emulator tests moved from `src/tests/` to `src/bc64/` (`test_cpu`, `test_io`, `test_mem`, `test_registers`). `test_CLR_opcodes` was fixed: its offsets were wrong, the CPU was right.
- New emulator tests:
  - `test_cpu_alu.py` (93): every `alu`/`alu16` operation, its flags and instruction length;
  - `test_cpu_control.py` (57): nop/kil, mov, jmp/jmr/jrx, stack, call/ret, I/O;
  - `test_devices.py` (45): floppy and tape recorder;
  - `test_membus.py` (13);
  - `test_env.py` (14).
- New assembler tests:
  - `bc81asmc_emit_tests.py` (70): labels, relative offsets, directives, `.btap` writer, error cases;
  - `bc81asmc_opcode_agreement_tests.py`: every grammar form is assembled and run for one instruction on the CPU, with a guard test that fails when a grammar form has no test case.
- New compiler tests: `bc_codegen_tests.py` (35), covering program shape, expressions, variables, control flow, functions, asm, the preprocessor and scope errors.
- New `src/test_ftool.py` (11): btap2bin, creating a `.bdd`, sector import/export, the CLI.
- Tests are silent on a passing run: the debug switches in the test modules are now off.
- Docs: the known quirks in `docs/01-emulator.md` are each linked to an issue (#4, #7), and design decision G11 records the runner and the known-bug policy.

### Key decisions reflected in the diff
- Known-bug policy. A bug whose fix is decided gets a test of the correct behaviour marked `@unittest.expectedFailure` with the issue number: #4 negated `jrx`, #11 `out #r, imm`. A bug whose behaviour is undecided gets a test that pins today's behaviour and names the issue: #4 div/mod by zero, #4 `setate` typo, #7 `TOPMEM`.
- A tests-only story: production defects found while testing were reported, not fixed.

## [13] Compiler: run on Linux/macOS and Python 3.13+ (remove the msilib import) — 2026-11-08

Tags: `compiler` `build`
PR: [#51](https://github.com/bcichonski/bc16/pull/51)

### What was built
- `bc_ast.py` drops the Windows-only `from msilib.schema import Error` (removed in Python 3.13), so the compiler imports on Linux, macOS and Python 3.13+. It defines `class CompilerError(Exception)` instead, used by the scope push/pop errors.
- `bc.py` and `bc_dbg.py` write `.basm`/`.genb` files as UTF-8, so the output no longer depends on the host's default encoding.
- `src/bcc` is now executable and picks `winpty python`, then `python3`, then `python`.
- `TestCompilerError` in `bc_tests.py` checks that `CompilerError` is an `Exception` and that `pop_scope` with no scope raises `Scope none error`.
- Docs: `docs/03-compiler.md`, `src/bc/CLAUDE.md`, root `CLAUDE.md` and `design-decisions.md` no longer describe the msilib workaround.

### Key decisions reflected in the diff
- Only `bcc` changed its interpreter choice, and it keeps `winpty` when present, so the owner's Git Bash workflow is unchanged. The other scripts still call `winpty`.
- Newline handling was left as is (native text mode). Only the encoding was pinned, and the committed outputs were not rebuilt.
