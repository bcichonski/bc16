I have always wanted to build 8bit computer, as i am to lazy to work with hardware, this is the closest thing to that. Ultimate goal is to have a language compiler working for it.

**That goal is reached.** The current machine, **bc128**, runs its own B compiler, assembler and linker.
The toolchain has built its own programs since `bc64-v1.0`. The emulator also runs in a web browser
(the [web console](docs/01-emulator.md#how-to-build-and-run-the-web-console), live at
<https://bcichonski.github.io/bc16/> once Pages is enabled).

Detailed documentation of bc128 (emulator, assembler, compiler, bcOS, bdos, the toolchain on the BC64 and the web
console) is in [docs/](docs/README.md). What could come next, the **bc64-2** generation, is analysed in
[docs/analysis/](docs/analysis/README.md).

[![tests](https://github.com/bcichonski/bc16/actions/workflows/tests.yml/badge.svg?branch=master)](https://github.com/bcichonski/bc16/actions/workflows/tests.yml)

# Getting started

Needs Python 3.10 or newer. From the repo root:

```bash
python3 -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .                                # installs parsy and the bc64, bc81asmc, bcc and ftool commands
cd src
./buildos && ./buildtools && ./buildapps && ./makedisc
bc64 bc81asmc/bcOS/bcos_v1_3_0.b81              # run the emulator; at the "Disk A name:" prompt enter: os.bdd, at "Disk B name:" enter: utils.bdd
bcc bdos/helloworld                             # build a program: helloworld.b -> .basm -> .btap
cd .. && python run_tests.py                    # run all the tests
```

**bc128 is the default** for the CLI, `./run`, web console and e2e tests. The built discs use
[banked memory](docs/05-bdos.md#bc128-layout). Both B compilers target the bc8186.
The host assembler defaults to it too. The ROM and boot loader use `--cpu bc8183`.

| Discs | Profiles that run them |
|---|---|
| Current `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd` and source discs | `bc128` |
| `bc64-v2.0` | `bc64+`, `bc128` |
| `bc64-v1.0` | `bc64`, `bc64+`, `bc128` |

For legacy software, get the matching [release zip](#releases). Use its ROM and discs, for example
`bc64 ROM --machine bc64+ --disk-a os.bdd` for `bc64-v2.0`. Use the tools from that release to
build legacy programs. Current tools build only for bc128.

The frozen `bc64-v2.0` disc is test data. The ROM (`bcos_v1_3_0.b81`), the discs (`src/os.bdd`, `src/utils.bdd`, `src/bcc.bdd`, `src/basm.bdd`, `src/work.bdd`) and everything else the build
produces (`.basm`, `.btap`, `.sector(s)`, and `.genb` from `bc.py --verbose`) are ignored by git. A fresh clone must
build first, before `./run` or the tests (`./run` tells you so if something is missing):

```bash
cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc
```

`python run_tests.py` builds the pipeline itself before the end-to-end tests (`--no-build` skips that). If you only
want to run a released version, use its zip from the Release page. It has the built ROM and the discs `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`. Run it with disk A `os.bdd`, and answer `utils.bdd` at the `Disk B name:` prompt for the default two-disc session.

`debug`, `fddtest` and the programs in `src/bc/code/` aren't part of the pipeline. Build them on demand with
`./bcc <name>` (for example `./bcc bdos/debug`).

# Testing

Tests follow a pyramid. Most of the functionality is covered by **unit tests**: they are fast and live in the `tests/` folder of each tool
(`src/bc64/tests/`, `src/bc81asmc/tests/`, `src/bc/tests/`, `src/tests/`, `scripts/tests/`). **End-to-end (e2e) tests** boot the whole
system on the headless emulator and cover only what a booted system shows: bcOS, the bdos shell, the discs, the programs and the toolchain
working together. They are slow (every module boots the emulator), so there are few of them.

E2E has three tiers:

- **happy path**: the main flows, one or more per area (the list is `HAPPY` in `src/tests/e2e_areas.py`). It runs on every pull request, in the
  `e2e-happy` CI job (timeout 5 minutes).
- **quick**: the full tier without the slow modules, for the development loop. Every module not in `SLOW` (in `src/tests/e2e_areas.py`: the
  modules that take 120 s or more run whole on their own, `--jobs 1`, measured with `--timings`) runs whole; a slow module runs only its happy-path ids, and is left out when
  it has none. With `--changed`, a slow module runs whole when a source it pins (`SLOW_PINS`), its own test file or a helper it imports changed.
  So happy ⊆ quick ⊆ full. Quick takes about 2100 s of wall time with `--jobs 1` (measured, see `docs/test-review/`); `--jobs` shortens it.
- **full**: every e2e test, edge cases included. Pushes to `master` run it for affected areas. Pull requests skip it. A pull request can
  therefore merge with an edge-case failure that only the master run shows. The full tier is split into areas named after the doc pages:
  `emulator`, `assembler`, `compiler`, `bcos`, `bdos` and `bcc64` (`docs/01-emulator.md` to `docs/06-bcc64.md`). CI runs one job per affected area, in
  parallel (`e2e (<area>)`, timeout 60 minutes each). The assembler has no e2e module of its own yet; it is covered by unit tests and by
  every other area.

Nightly and manual runs cover every area on bc128. PRs compare profiles with the monitor and a frozen legacy disc.

A red master run must be fixed right away: a later push that touches other areas runs only its own areas and can turn the badge green while the failure remains.

A change runs only the e2e **modules** that can see it (module-level selection; the areas stay the grouping for `--area`, the CI jobs and the
happy-path list). Every module declares in `MODULE_USES` (`src/tests/e2e_areas.py`) which programs it runs, which discs it inspects, which
sources it reads as test data and whether it boots bdos; a changed path selects the modules by these rules:

| Changed | Modules that run |
| :--- | :--- |
| the emulator, the assembler (including bcOS), the compiler and its runtime, the tools the build or the harness import, the build scripts in `src/`, the e2e harness and its map, the test data, `run_tests.py`, the workflow, a path the rules do not know | every module |
| the boot closure of bdos (`boot.basm`, `bdos.b` and what it includes or links, followed from the `#include` and `#link` lines) | every module that boots bdos |
| the closure of a program (a B or assembly source of a tool, a utility or a library that a program links) | the modules that run that program |
| a source that goes onto a disc, or the disc manifest | the modules that inspect that disc |
| a source a module reads as test input (corpora, `random_prog.b`, `*a.basm` assembled on the BC64) | that module |
| an e2e test module, or a helper in `src/tests` | that module, or every module that imports the helper (transitively) |
| a module without a declaration | selected by every source (a unit test fails for it) |
| docs, `*.md`, `scripts/`, unit tests, `src/web/`, the release and Pages workflows | none |

`python3 src/tests/e2e_areas.py modules --paths <path>...` prints the selected modules as JSON (the spec plan's "Impacted test scope" uses it).
Examples: `src/bdos/random.b` (a library that is not in `BDOS.SYS`) selects the random and theodore modules, the corpus modules that compile it
and the inspectors of `bcc.bdd` and `utils.bdd`, not `test_e2e_bcos` or `test_e2e_bdos`; `src/bcc64/blink.b` selects the BLINK modules and the
`bcc.bdd` inspectors, not the BCC corpus. `docs/test-review/areas.md` has the tables. CI still runs each area that has a selected module whole.

A declaration that is too small silently drops a module from a change, so two checks guard it. The unit test `src/tests/test_module_uses_scan.py`
is the static cross-check: it reads every e2e module and the `src/tests` helpers it imports and fails when a source, a disc or a program it
visibly names is not covered by its `MODULE_USES` declaration (programs, discs, pins, builds, the boot flag), and, as a separate check, when an
e2e module has no declaration at all. A name the scan cannot judge goes into its `ALLOWED` list with a reason. When you add an e2e module,
declare it; when you change one, update its declaration to match. The scan sees only visible names, not names built at run time; the runtime
trace of what a module really touches is follow-up #323.

The map (modules to areas, their declarations, the happy-path list and these rules) lives in `src/tests/e2e_areas.py`. Adding an e2e test means adding its
module to that map, and to `HAPPY` only if it is a main flow. An edge case belongs in a unit test when it can be one, and in the full e2e
tier only when it needs the booted system.

```bash
python3 run_tests.py < /dev/null                          # everything: unit suites and the full e2e tier (builds first)
python3 run_tests.py --group unit < /dev/null             # unit suites only
python3 run_tests.py --group e2e --tier happy < /dev/null # the happy-path e2e tier, what a pull request runs
python3 run_tests.py --group e2e --tier quick < /dev/null # the quick tier: no slow modules, their happy-path ids only
python3 run_tests.py --group e2e --area bdos < /dev/null  # the full e2e tests of one area (repeat --area for more)
python3 run_tests.py --jobs 4 < /dev/null                 # e2e modules in parallel; default: the number of CPUs, --jobs 1 = one process
python3 run_tests.py --group e2e --changed origin/master < /dev/null  # only the e2e modules the change selects since origin/master (none: nothing runs)
python3 run_tests.py --group e2e --module test_e2e_bdos < /dev/null   # one e2e module, whole (repeatable; add --group e2e, else the unit group runs too)
python3 run_tests.py --group unit --timings /tmp/timings.md < /dev/null  # wall time of every run unit, with the load average, as a Markdown table
```

Add `--no-build` to skip the build when the ROM and discs are already built.

**Test slots.** Every subprocess the runner starts holds one machine-wide slot (flock files), so several runs on one machine (parallel agents,
two worktrees) never run more test processes together than the CPU count. `BC16_TEST_SLOTS` sets the count (`0` disables), `BC16_TEST_SLOTS_DIR`
the directory (default `~/.cache/bc16-run-tests`). A run that has to wait prints one line. The machine stays shared, so a time from `--timings`
is read next to its load average.

**Development loop.** While developing, run the tests of what you touch: a unit module with `python3 -m unittest` in its suite directory, an
e2e module with `run_tests.py --group e2e --module NAME`. Every module must pass alone and in any order. Before pushing, one impacted run:
`python3 run_tests.py --group unit < /dev/null` and `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`
(`scripts/verify.sh` does both; the `/grind` pipeline runs it once in Step 3b before the review; finalize reuses that verdict while the tree is unchanged, and a rework round runs only the reworked tasks' modules, then Step 3b once more). PR CI adds unit and the happy tier,
and the full tiers per area run on master. Nobody runs the full suite before a PR (the owner rule since 2026-12-09).

# Releases

Every machine generation is a tagged GitHub Release with a zip. The tags are:

| Tag | Generation | Commit |
|---|---|---|
| `bc16-v1.0` | BC16 (tape only) | `bd2498a` |
| `bc32-v1.0` | BC32 (adds clock, random generator, floppy drive) | `6304761` |
| `bc64-v0.1` | BC64 preview (bc64 tags start at `v0.1`, and pre-1.0 means in progress) | the merge commit of #109, tagged by the owner |
| `bc64-v1.0` | BC64 (bc8183 CPU; first full release, the toolchain runs on the BC64) | a `master` commit, tagged by the owner |
| `bc64-v1.0-emu-v2.0`, `bc64-v1.0-emu-v2.1` | BC64 v1.0 software with the emulator of the web console (`bc64_machine.py`, `bc64_web.py`, #275–#279, #6) | the merge commit of #294, tagged by the owner |
| `bc64-v2.0` | bc64+ (the BC64 with the bc8186 CPU) | a `master` commit, tagged by the owner |
| `bc-v0.5` | an early tag that already existed | |

What the zips contain:

- **bc64** (`bc64-vX.Y.zip`, root folder `bc64-vX.Y/`): the tracked files of the emulator, the built ROM and the discs `src/os.bdd`, `src/utils.bdd`, `src/bcc.bdd`, `src/basm.bdd` and `src/work.bdd`, the
  toolchain (`bc`, `bc81asmc`, `bdos`, `ftool`, the shell scripts), `README.md`, `LICENSE`, `pyproject.toml` and the
  reference docs `docs/0*-*.md`. Tests, test data, CI files and planning docs are left out. Unpack it, then
  `cd bc64-vX.Y/src && ./run` starts the machine. At the prompts enter `os.bdd` for disk A and `utils.bdd` for disk B.
- **bc16** and **bc32** (`bc16-v1.0.zip`, `bc32-v1.0.zip`): the frozen `bc16_v1.0` / `bc32_v1.0` folders that used
  to live in `release/` (emulator, assembler, tapes or discs), plus a `rom/` folder with the bcOS ROM and a
  `RELEASE-NOTES.md`. The bc32 ROM is bcOS 1.1.1. The bc16 ROM (bcOS 1.0) is assembled at release time from
  commit `bd2498a`. The only change to the frozen files is that `run` picks the Python interpreter like `src/run`.

`scripts/make_release.py` builds the zips (standard library only, run it in a full clone with history, from
anywhere). Output goes to `dist/` unless `--out DIR` is given:

```bash
python3 scripts/make_release.py bc64 --tag bc64-v2.0      # dist/bc64-v2.0.zip, from HEAD
python3 scripts/make_release.py legacy bc16               # dist/bc16-v1.0.zip
python3 scripts/make_release.py legacy bc32               # dist/bc32-v1.0.zip
python3 scripts/make_release.py notes bc16                # prints the release notes (the README "# BC16" section)
```

The `legacy bc16` command needs `parsy` (`pip install -e .`), because it assembles the old ROM.

`.github/workflows/release.yml` publishes bc64: pushing a `bc64-v*` tag builds the intermediates, runs the tests,
builds the zip and creates the GitHub Release with the zip attached. Running the workflow by hand
(`workflow_dispatch`, input: zip name) does the same without publishing and uploads the zip as a workflow artifact.
GitHub only offers `workflow_dispatch` for a workflow file on the default branch (`master`), so the dry run is
available only after the file is there.

`.github/workflows/pages.yml` publishes the web console: pushing a `bc64-v*` tag builds the intermediates (including the source
discs from `./makesrcdisc`) and the site (`scripts/make_web.py`) and deploys it to GitHub Pages, and `workflow_dispatch` does the same for the dispatched ref. As for
`release.yml`, GitHub only offers dispatch once the file is on `master`, so the first deployment before the next tag is a
dispatch after the merge. The two workflows are independent: `pages` runs no tests, so the site does not prove that the
release of the same tag passed. The console goes live at the project's GitHub Pages address (`https://bcichonski.github.io/bc16/`)
after the repo owner sets the Pages source to "GitHub Actions" and lets the `github-pages` environment admit the `master`
branch and `bc64-v*` tags. To build and run it locally, see
[How to build and run the web console](docs/01-emulator.md#how-to-build-and-run-the-web-console).

The bc64 release is published by the repo owner. Optional dry run, then tag a `master` commit and push the tag:

```bash
gh workflow run release.yml -f name=bc64-v2.0
git tag bc64-v2.0 <master commit>
git push origin bc64-v2.0
```

The two legacy releases are published once, by the repo owner:

```bash
git tag bc16-v1.0 bd2498a
git tag bc32-v1.0 6304761
git push origin bc16-v1.0 bc32-v1.0
python3 scripts/make_release.py legacy bc16
python3 scripts/make_release.py notes bc16 > dist/bc16-notes.md
gh release create bc16-v1.0 dist/bc16-v1.0.zip --title bc16-v1.0 --notes-file dist/bc16-notes.md
python3 scripts/make_release.py legacy bc32
python3 scripts/make_release.py notes bc32 > dist/bc32-notes.md
gh release create bc32-v1.0 dist/bc32-v1.0.zip --title bc32-v1.0 --notes-file dist/bc32-notes.md
```

# BC64
## release notes: bc64-v2.0 (bc64+)
`bc64-v2.0` is the first release of the **bc64+**: the BC64 with a new CPU, the **bc8186**. The bc8186 runs everything the
old bc8183 runs and adds instructions for the work compiled programs do most: reaching local variables, and copying and
filling memory. The operating system, the apps and the toolchain are rebuilt to use them.

### What is the bc64+?

| | BC64 (`bc64-v1.0`) | bc64+ (`bc64-v2.0`) |
|---|---|---|
| CPU | bc8183 | **bc8186**, a superset of the bc8183 |
| Memory and devices | 64 KB, two 256 KB floppy drives, tape, clock, random generator | the same |
| ROM | bcOS 1.2 | bcOS 1.3 |
| Emulator profile | `--machine bc64` | `--machine bc64+` (the default) |

New in the bc8186:
- **Four registers**, `es`, `ei`, `xs` and `xi`, forming two 16-bit pairs: `esei` for general use and `xsxi`, the frame pointer.
- **Frame instructions.** `mov` loads and stores a byte or a word directly at `#[xsxi+o]`, stores a constant there, or computes
  the address. The offset can be a constant, a register or a pair. Most accesses to a local variable in a B program used to
  call a runtime routine; now they are one instruction.
- **Block instructions.** `cpl esei` copies a block from its first byte, `cpr esei` from its last (for overlapping blocks), and
  `fil esei` fills one. Each repeats itself, one byte at a time, so no loop code is needed. The library's `memcpy`, `mfill` and
  `mzero` use them.

### How much faster is it?
Instructions the machine executes for the same job, with the `bc64-v1.0` generation measured on 2026-12-21:

| Job | BC64 | bc64+ | |
|---|---:|---:|---:|
| Boot to `A>` | 52,742 | 22,099 | 2.4× fewer |
| Compile `texted.b` (`bcc`, `bcc2`, `bcc3`) | 368,865,750 | 82,824,659 | 4.5× fewer |
| Link `BDOS.SYS` (`blink`) | 42,028,346 | 8,034,212 | 5.2× fewer |

Not all of this is the CPU: the compilers generate better code, and `bcc` and `basm` look up `#define` names through a hash.
Programs are smaller too; `BDOS.SYS` went from about 15.2 KB to 13.1 KB.

Separately, the emulator itself is about 5× faster (#303), and that helps old programs as well. Both gains together took the
`texted.b` compile from about 21 minutes to about one minute on the development machine.

### Compatibility
- **Old programs run on the bc64+.** The `bc64-v1.0` discs boot and run on it unchanged, with the old ROM or the new one.
- **New programs need the bc64+.** The `bc64-v2.0` discs do not run on the bc8183: it stops at the first bc8186 instruction and
  names it. They also need the bcOS 1.3 ROM from this zip; on an older ROM bdos says so and halts.
- Both B compilers now generate bc8186 code only. The assembler `bc81asmc` can still target the old CPU with `--cpu bc8183`.
- To run old discs on the old CPU, call the emulator directly from `src/`:
  `python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --machine bc64`.

### Running it
Unpack the zip, then `cd bc64-v2.0/src && ./run` (Python 3.10 or later is needed). At the `Disk A name:` prompt enter
`os.bdd`, and at the `Disk B name:` prompt enter `utils.bdd`. Type `b:` to switch to the apps disc. To build programs on the
machine, start it with `bcc.bdd` (or `basm.bdd`) in drive A and `work.bdd` (or a copy) in drive B.

### What is on the discs
Every shipped disc is logically double-sided: 128 tracks of 16 sectors of 128 bytes (256 KB), and every disc boots.
- `os.bdd` (drive A): boot, bdos (`BDOS.SYS`), the system utilities `ls`, `cp`, `rm`, `format`, `cha` and `cat`,
  the `hellowrd` sample and the sample file `TEST.B`. 1,638 sectors are free.
- `utils.bdd` (drive B): the apps `texted` (text editor), `calc`, `hellowrd` and `theodore`. 1,738 sectors are free.
- `bcc.bdd` (drive A): the compiler disc. The compiler passes `bcc` (`.B` to `.TOK`), `bcc2` (`.TOK` to `.IR`) and `bcc3`
  (`.IR` to `.O`), the linker `blink` (`.O` to `.PRG`), the editor `texted`, the file tools `ls`, `cp`, `rm` and `cat`, the
  runtime, the library objects and their headers. 841 sectors are free.
- `basm.bdd` (drive A): the assembler `basm` (`BASM.PRG`, pass 1, and `BASM2.PRG`, pass 2), the file tools `ls`, `cp`, `rm`
  and `cat` and the library headers. 1,231 sectors are free.
- `work.bdd` (drive B): an empty disc for your own files (only the system files); 1,856 sectors are free.

With `bcc.bdd` in A and a TextEd source `HELLO.B` on B, type **`bcc b:hello`**. After each successful pass the shell
runs the next command automatically (`bcc2`, `bcc3`, then `blink`). Run the result with `b:hello`. Before rebuilding,
remove the old program with `rm b:hello.prg`. Use `bcc b:util -c` for a library or `bcc b:hello -s` for pass 1 alone.
See [the compiler chain](docs/05-bdos.md#the-chain-on-the-bc64).

### What else changed since bc64-v1.0
- Toolchain: `basm` and `bc81asmc` assemble all bc8186 frame and block instructions (#300, #302, #318); `bcc3` and the host `bc`
  generate bc8186 code (#301, #318); the host `bc` reports errors with file, line, column and a caret (#28).
- bcOS 1.3: a version system call (#35), and `l <addr>` loads tapes correctly (#239).
- bdos: the boot loader reads only the sectors `BDOS.SYS` uses (#45).
- Emulator: machine profiles (`--machine`, #299), optional ROM write protection (`--protect-rom`, #36), stack measurements
  (`--stack-marks`, #304), and bad memory accesses stop the CPU cleanly (#63).
- Web console (since the `bc64-v1.0-emu` releases): a CPU window with registers, disassembly, step and run-to-address (#271).

### Toolchain on the host
The zip also holds the B compiler (`bc`, `bcc`), the assembler (`bc81asmc`), the linker (`blink.py`), `ftool` (disc images)
and the build scripts. Building from source needs `pip install -e .` (it installs `parsy`). The reference docs are listed in
`docs/README.md`; the new instructions are in `docs/02-assembler.md`.

### Known limitations
- The emulator is pure Python, so a
  large source takes a while to compile on the machine (`texted.b`: 66.75 s natively, 129.62 s in Chrome, measured for #303).
- The B language has no `for`, `break`/`continue`, arrays, signed numbers or structs yet (#21, #22, #23, #25, #26).
- B has no address operator, so the frame-address instruction is available in assembly only (#341).
- BLINK links at most 254 sections (#236).

## the machine at a glance (bc128)

| Part | What it is |
|---|---|
| CPU | **bc8183** and **bc8186** v1.6 (20261228): 8-bit accumulator `A` and flags `F`; register pairs `CS:CI`, `DS:DI` and the stack `SS:SI`; 16-bit add, sub, mul, div, mod, and, or, xor, shifts, not, inc, dec on the pairs; relative jumps `jmr` (7-bit) and `jrx` (15-bit) and the relative call `clr`; a tagged CPU stack; no interrupts. The default `bc128` and the flat `bc64+` profiles run the **bc8186**: a superset with the registers `ei xi es xs`, the pairs `esei xsxi`, the frame `mov` forms `#[xsxi+o]` (short loads and stores in compiled B since #301) and the block instructions `cpl esei`, `cpr esei` and `fil esei` (#302). Nominal clock (speculative, at 10 clocks per instruction): 3–4 MHz for the bc8181 to bc8183 (bc8183: 0.29–0.40 MIPS), 13 MHz for the bc8186 (1.26–1.28 MIPS), see [Nominal clock and speed](docs/01-emulator.md#nominal-clock-and-speed). Reference: [docs/01-emulator.md](docs/01-emulator.md#the-cpus-bc8183-and-bc8186), instruction set: [docs/02-assembler.md](docs/02-assembler.md#instruction-set) |
| Memory | 64 KB flat on `bc64` and `bc64+`. On `bc128` four 16 KB slots map eight banks. bdos runs in bank 7. Programs use `0x4000–0xf7ff` (47,104 bytes). The common area starts at `0xf800`. |
| Devices | terminal keyboard `0x0`, terminal printer `0x1`, tape recorder `0x2`, real-time clock `0x3`, random generator `0x5`, two floppy drives `0x8` (256 KB discs: 128 tracks × 16 sectors × 128 bytes, DMA). On `bc128` only, memory bus chip at `0x6` (slots 0–1) and `0x4` (slots 2–3) |
| ROM | bcOS 1.3: the monitor, tape routines and the `os_metacall` system-call table ([docs/04-bcos.md](docs/04-bcos.md)) |
| OS | bdos 1.5: boot loader, the bdio file layer, a shell with a search path over both drives, the BFS file system (flat catalog, contiguous files) ([docs/05-bdos.md](docs/05-bdos.md)) |
| Language | B 1.5: `word`/`byte`, C operator precedence, `if`/`else`/`while`/`return`, block scopes, raw-byte `asm` ([docs/03-compiler.md](docs/03-compiler.md)) |
| Programs | system utilities `ls`, `cp`, `rm`, `cat`, `cha`, `format`; apps TextEd 1.2, calc 1.1, theodore 1.1; the toolchain BASM, BLINK, BCC, BCC2, BCC3 ([docs/06-bcc64.md](docs/06-bcc64.md)) |
| Emulator | Python (only `parsy` for the host tools), about 1.3 M instructions/s natively and 0.6–0.65 M in Chrome; the same code runs in the browser under Pyodide |

## roadmap (done)

The BC64 roadmap is complete:

| # | Item | Status |
|---|---|---|
| 0 | memory increased to 64 KB | done |
| 1 | CPU 16-bit arithmetic and binary operations, long relative jumps (bc8183) | done; "improved stack frames" moved to bc64-2: experiment A (#215) measured the frame instructions, see [the results](docs/analysis/01-machine.md#experiment-a-results-215) |
| 2 | matching changes in the assembler, the compiler and bcOS 1.2 | done |
| 3 | bdos 1.1 (buffered reads and writes) | done |
| 4 | TextEd and game new versions | done (TextEd v1.2 #1, theodore v1.1 #2) |
| 5 | compiler: drop unused code, cheaper frames | done (#16, #211–#214) |
| 6 | bdos 1.1b: catalog with dates and load addresses | moved to bdos 2.0 in bc64-2 (#39, #42) |
| 7 | bigger discs | Done. Shipped discs use 128 × 16 (#216). The loader and bdio use [linear sectors](docs/05-bdos.md#disc-geometry) (#40). Only `test_e2e_geometry` built and booted 80 × 32 in the emulator. |
| 8 | assembler on the BC64 | done (BASM, #119) |
| 9 | compiler on the BC64 | done (BCC, BCC2, BCC3, BLINK; #105–#108) |
| 10 | networking | moved to bc64-2 |
| – | web console (not on the original roadmap) | done (#6) |

## what's next: bc64-2

The next generation is analysed in [docs/analysis/](docs/analysis/README.md): first **bc64+** (released as `bc64-v2.0`), a **bc8186** CPU with
frame-relative addressing and block copy and fill, then **BC128** with banked memory, a pollable keyboard, a terminal screen and later a video card, a
timer, a serial port for machine-to-machine links, bdos 2.0, faster assemblers and compilers, B 1.6–2.0, a BASIC for
easy use, full-screen tools and games. The recommended route is in
[docs/analysis/08-roadmap.md](docs/analysis/08-roadmap.md). It is a proposal: the owner's decisions so far are in its
[decision table](docs/analysis/README.md#decisions-for-the-owner); the bc64+ and BC128 steps are filed as issues
(#299–#311). The default is now bc128. Its [program layout](docs/05-bdos.md#bc128-layout) arrived in #307.

# BC32
## roadmap
0. smaller peripherals
1. fdd
2. memory extension
3. bcos upgrade
4. bdos development
5. new binary file format
6. new assembler
7. new blang compiler

## architectural notes
### OS
bcos v1.1 
 - some procedures from b compiler stdlib incorporated
 - minor fixes
 - still tape-only suport with for .btap files
 - new code to recognize presence of floppy disk drive to boot their system

bdos v1
 - disk operation system
   - micromode (the os itself just knows how to load and run executables)
 - bfs file system
   - only files
   - but with some attributes

### CPU
microprocessor: bc8182 (very small fixes regarding f register)
64kb address space
16 in/out ports
no interrupts
one extension slot (basically allows a device to use memory directly)

## memory
memory: 32kb
~6kb rom + 26kb ram with option to extend in future

### peripherals
same as BC16 plus
- real time clock 0x3
- random generator 0x5
- floppy disk drive 0x8
  - port 0x8 used for instructions and communication:
    - 0xf0 - ping with response with version of the drive: returns READY | FDVER1 (0x11)
    - 0xf1 <imm16> - configure DMA - sets where drive can put read sector, always 128 bytes returns READY
    - 0xfa - set active drive A returns READY
    - 0xfb - set active drive B returns READY
    - 0xf2 <imm8:t> <imm8:s> - reads sector s from track t returns READY or READERROR
    - 0xf3 <imm8:t> <imm8:s> - writes sector s from track t returns READY or WRITEERROR
    - 0xf4 - eject active drive
    - response codes:
      - READY: 0x10
      - FDVER1: 0x01
      - DRIVEERROR: 0xe1
      - READERROR: 0xe2 (also returned for a read with track/sector out of range)
      - WRITEERROR: 0xe3 (returned for a write with track/sector out of range, a short write, or a host OSError)

  - uses direct memory access to read entire sector
  - double drive for 3" floppy disks, default geometry: 128 tracks of 16 sectors of 128 bytes = 256 KB (tracks 64-127 are the logical second side)


# BC16
## architectural notes
### OS
bcos v1.0
tape-only suport with for .btap files

### CPU
microprocessor: bc8181 - bc8182
64kb address space
16 in/out ports
no interrupts

### memory
memory: 16kb
4kb rom + 12kb ram with option to extend in future

### the bc8182 microprocessor
same as bc8181 but with some small errors fixed
some extentions like 16bit arithmetic? or 8bit div/mod/mul


### peripherals:
- terminal keyboard uses io ports 0x0
- terminal printer uses io ports 0x1
- cassette recorder uses io ports 0x2
  ports 0x2 are used for manipulating recorder:
    valid commands to sent via 0x2 output port:
    0x80 - load tape - set this bit and question for the name of the tape file to read will appear; only one of 0x80/0x40 flag can be set
    0x40 - save tape - set this bit and question for the name of the tape file to save will appear; only one of 0x80/0x40 flag can be set
    0x20 - start moving recorder engine, initiates read/write sequence
    0x10 - stop and go back to ready state (closes the tape file)
    0x02 - TX flag - has to be set in every command, otherwise the command is ignored
    0x01 - data bit for writing or reading bit to/from the device (when none of the above is set)
    status read from 0x2 port uses the same bits: 0x80 read mode, 0x40 write mode, 0x20 moving,
    0x10 ready, 0x08 error (ie wrong state or file not found), 0x02 bit available, 0x01 data bit

  example session for writing to the tape:
  read 0x2 port

### the bc8181 microprocessor
#### registers:
```
0xF 0xE PC - 16bit
0xD SS - address of STACK segment
0xC SI - 8 bit stack index goes down from memory top

0xB F - 8bit processor flags
 0x0 - ZERO
 0x1 - CARRY (carry or borrow, unsigned)
 0x2 - NEGATIVE
 0x3 - OVERFLOW (signed overflow, two's complement)
0x1 A - 8bit accumulator
0x4 CI - 8bit register addressing C segment
0x5 DI - 8bit register addressing D segment
0x8 CS - 8bit register storing address of C segment
0x9 DS - 8bit register storing address of D segment
```
#### instuctions
```
instructions are 1,2 or more bytes long:
B0(HL)B1(HL)
bc8181 instruction set B0H:
0x0 - NOP               ;
0x1 - MOV rno,imm        ; r=imm
0x2 - MOV rno1,rno2      ; r1 = r2
0x3 - MOV rno1,(rno2, rno3)    ; r1 = mem(r2) , r2 can be CI or DI
0x4 - MOV (rno1,rno2), rno3   ; mem(r1) = r2
0x5 - CLC A
  0x0 - add imm          ; A += imm
  0x8 - add rno          ; A += r
  0x1 - sub imm
  0x9 - sub rno
  0x2 - and imm
  0xA - and rno
  0x3 - or imm
  0xB - or rno
  0x4 - xor imm
  0xC - xor rno
  0x5 - shl imm
  0x6 - shr imm
  0x7 - not A - only 1 byte
  0xD - inc A - only 1 byte!
  0xE - dec A - only 1 byte!
  0xF - 
      0xa - 16bit arithmetic
      - 0x0 add16 rno imm16
      - 0x8 add16 rno
      - 0x1 sub16 rno imm16
      - 0x9 sub16 rno
      - 0x2 mul16 rno imm16
      - 0xa mul16 rno
      - 0x3 div16 rno imm16
      - 0xb div16 rno
      - 0x4 mod16 rno imm16
      - 0xc mod16 rno
      - 0xd inc16 rno
      - 0xe dec16 rno
      0xb - 16bit binary
      - 0x2 and16 rno imm16
      - 0xa and16 rno
      - 0x3 or16 rno imm16
      - 0xb or16 rno
      - 0x4 xor16 rno imm16
      - 0xc xor16 rno
      - 0x5 shl16 rno imm16
      - 0xd shl16 rno
      - 0x6 shr16 rno imm16
      - 0xe shr16 rno
      - 0x7 not16 rno
      note: in the register forms the second operand is implied by the first one:
      csci is combined with dsdi, dsdi and af are combined with csci
0x6 - JMP t,(rno1,rno2)
  0x0 - if ZERO
  0x4 - if NOT ZERO
  0x1 - if CARRY (carry or borrow, unsigned)
  0x5 - if NOT CARRY
  0x2 - if NEGATIVE
  0x6 - if NOT NEGATIVE
  0x3 - if OVERFLOW (signed overflow)
  0x7 - if NOT OVERFLOW
  0x8-0xF is special mode where addres is CS:imm (its kind of short absolute jump)
0x7 - JMR t,imm7
  t like JMP, imm7 is 8bit sign-magnitude value (bit 7 = sign, bits 0-6 = distance)
  when t 0x8-0xF is special mode where rno is treated like imm7
0x8 - PSH rno
0x9 - POP rno
0xA - CAL(R) 
  0x0 (rno1,rno2)
  0x8 imm16 - call to address
  0x1 (rno1,rno2) - extended relative call
  0x9 imm15 - extended relative call
0xB - RET
0xC - IN
 0x0-0x7 - rno, #imm
 0x8-0xf - rno1, #rno2
0xD - OUT imm,rno
 0x0-0x7 - #rno1, imm  (not working: assembler and cpu disagree on encoding, unused)
 0x8-0xf - #rno1, rno2
0xE - EXT - extensions
    0x01 - JRX t, imm15 - extended relative jump (15bit sign-magnitude)
    0x02 - JRX t, regno - same
    note: negated conditions (nz, nc, nn, no) are currently evaluated as plain ones by the cpu
0xF - KIL
```
full and current reference: [docs/02-assembler.md](docs/02-assembler.md)
### software
external assembler bc81asmc up to 1.1 (240317) - currently v1.6 (261228) for bc8183 and bc8186
external compiler bc of b language for bc8181-bc8182 cpu v 1.0.0 (240317) - currently v1.8 (261229) for bc8186
calc - basic calculator (v1.1, a bdos app on `utils.bdd`, so run `b:` first)
texted - basic line editor (on `utils.bdd`)
theodore - simple game (v1.1, on `utils.bdd`, so run `b:` first)

