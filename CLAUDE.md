# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

BC64 is a made-up 8-bit computer that exists only as software, written in Python. The repo
holds its whole stack, and each component has its own `CLAUDE.md` with its specific rules:

| Component | Path | Reference doc |
|---|---|---|
| emulator: bc8186 and bc8183 CPUs + devices | `src/bc64.py`, `src/bc64/` (tests: `src/bc64/tests/`) | `docs/01-emulator.md` |
| assembler `bc81asmc` | `src/bc81asmc/` | `docs/02-assembler.md` |
| compiler `bc` (C-like B language) | `src/bc/` | `docs/03-compiler.md` |
| bcOS ROM monitor | `src/bc81asmc/bcOS/` | `docs/04-bcos.md` |
| bdos disk OS, utilities, apps, B libraries | `src/bdos/` | `docs/05-bdos.md` |
| BC64 toolchain on the BC64 (BASM, BLINK, BCC in B; shared modules RDR, PRE, BOFW) | `src/bcc64/` | `docs/06-bcc64.md` (design: `docs/07-toolchain-design.md`) |
| web console (the emulator in a browser) | `src/web/`, `src/bc64/bc64_web.py`, `scripts/make_web.py` | `docs/01-emulator.md` (design: `docs/08-web-console.md`) |

`docs/0X-*.md` are the detailed reference. Read the relevant page before changing a
component, and update it in the same change when behaviour changes. `docs/07-toolchain-design.md` and
`docs/08-web-console.md` explain the design behind the toolchain and the web console. `docs/analysis/` holds the
bc64-2 analysis (the next machine generation): a proposal, not a plan of record. Run `python3 scripts/measurements/baseline.py` after a build for the bc64+ workloads (#301).
Run `python3 scripts/measurements/stack_depths.py` after a build for the bc64+ BDOS.SYS split and stack depths (`--stack-marks FILE`, #304).
The #299 bc64 baseline and the comparison are in `docs/01-emulator.md`.

**Standing design decisions** (the ABI, memory map, register convention, error codes, and
per-component conventions) are recorded in `docs/specs/memory/design-decisions.md`. Follow
them, and record a new decision there when you make one. `docs/specs/plans/` (spec plans)
and `docs/CHANGELOG.md` belong to the `/grind` workflow.

Active development is on the `master`
branch. Earlier machine generations are frozen as tagged GitHub Releases with zips (`bc16-v1.0`,
`bc32-v1.0`; the current machine is released as `bc64-v*`, the `bc64-v0.1` preview, then `bc64-v1.0`). There is no `release/` folder; see
"Releases" in `README.md`. The zips are built by `scripts/make_release.py` (tests in
`scripts/tests/`, the `release` suite of `run_tests.py`). Publishing a release (pushing tags,
`gh release create`) is the repo owner's step. The top-level `bc/grammar.txt` is an old copy of the
compiler's grammar notes.

## Build pipeline and global conventions

The host `bc` CLI and BCC3 target bc8186 only. The assembler defaults to bc8186. The ROM and boot
loader explicitly use `--cpu bc8183`. Run the five legacy discs on the default `bc64+` profile (CLI, `./run`,
web console, CI and e2e goldens). Use `--machine bc64` for bc64 release binaries (G20, G23).
`--machine bc128` pairs the bc8186 with eight 16 KB banks. The legacy discs use the reset mapping (E23).
The sixth disc, `os128.bdd`, requires `--machine bc128`. It runs bdos in bank 7 (D24).

```
disc programs and BDOS.SYS (./bcl):  .b ──bc --obj──► .o ──blink.py──► .prg ──ftool mkdisc──► src/os.bdd, src/utils.bdd, src/bcc.bdd, src/basm.bdd (and src/work.bdd, the system files only)
ROM (./buildos, bcos_rom.py, G18):   bcos.basm + its #link modules ──bc81asmc --obj──► .o ──blink.py --rom──► bcos_v1_3_0.b81 (+ bcos.map, bcos.lst)
boot loader and flat builds (./bcc): .b ──bc──► .basm ──bc81asmc──► .btap ──ftool btap2bin──► boot.sector / .bin
```

- **Two ways to build a `.b`.** `./bcl path/name` (no `.b`) is the disc pipeline: `bc --obj path/name.b` writes `path/name.o`, then
  `blink.py path/name --map path/name.map` links it with `src/bc/runtime.o` and the library objects into `path/name.prg` (the file that
  goes on the disc) and a symbol map. `./buildos` builds `runtime.o`, the `*a.basm` module objects and one object per bdos library
  (`std stdio strings stdmem bdostls bdosargs bdosh bdioh bdio random`) first, and links `BDOS.SYS` (`bdos/bdos.prg`);
  `buildtools` and `buildapps` run `./bcl` for each program; `buildasm` also builds the bcc64 library objects and links `build/asm/basm.prg`,
  `build/asm/basm2.prg` and `build/asm/blink.prg` (BLINK, #105). In object mode `#include X.b` reads `X.h` and links `X.o` (C13), so a library is compiled and linked once; with no `X.h`, `X.b` is a part of the including module and is pasted (C31, #252).
  `./bcc path/name` is the flat build (everything pasted into one `.basm`, assembled to `.btap`): the boot loader, `debug`, `fddtest`
  and `src/bc/code/*`. The ROM is linked from modules: `./buildos` runs `python3 bcos_rom.py`, which assembles `bcos.basm` (an `.org` file)
  and the modules it names by `#link` with `bc81asmc --obj`, links them with `blink.py --rom` (`.assert`s of `bcos.basm` checked at link)
  and checks that the joined flat text (listed as `bcos.lst`) gives the same bytes (G18, #252). `./makedisc` only converts the boot sector (`btap2bin`); the manifests name the `.prg` files.

- **Only sources are committed** (design decisions G12 and #92). A `.basm` with a
  `.b` of the same name in the same folder is compiler output: it is ignored and never committed.
  Also ignored: `.genb`, `.btap`, `.lst`, `.map`, `.o`, `.prg`, `.sector(s)`, `.b81` and `.bdd` files (see `.gitignore`). Committed:
  the hand-written sources (`.b`, the library headers `bdos/*.h`, `bcos.basm` and its modules `bcOS/bcos*.basm` (G18), `bdos/boot.basm`, `bc/runtime.basm`, the library modules `bdos/*a.basm` (#122), `examples/*.basm`, `testb.sectors` as
  sample data) and `src/disc.bddmanifest`, `src/utils.bddmanifest`, `src/bcc.bddmanifest`, `src/basm.bddmanifest`, `src/work.bddmanifest` and `src/disc128.bddmanifest`. The ROM `bcos_v1_3_0.b81`,
  `src/os.bdd`, `src/utils.bdd`, `src/bcc.bdd`, `src/basm.bdd`, `src/work.bdd` and `src/os128.bdd` are build outputs too: ignored, never committed (the only tracked binary is `bdos/testb.sectors`). Every `.basm` that `bc`
  writes starts with `; generated by bc from <name>.b - do not edit`. CI guards the rules (see CI).
- **A fresh clone must build first.** The ROM, `os.bdd` and the intermediates are missing. Build before
  running the machine or any test that boots it:
  `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`. `./run` prints this command and exits 1
  when the ROM or `os.bdd` is missing. `./makedisc` builds `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`.
  It then calls `./build128` to build `os128.bdd` from `disc128.bddmanifest`.
  `bdos128.py` stages the kernel and programs in `src/build/bdos128/`. For each new fixed address
  in `src/bdos/bdioh.h` from `0x0d80` through `0x5fff`, add an entry in `src/bdos/bc128/layout.h` too.
  `run_tests.py` runs the pipeline for the e2e suite (see Testing), and
  with `--no-build` it reports the e2e suite as FAIL and prints this command when an output is missing.
  People who only want to run the machine use the bc64 Release zip, which holds the built ROM and the discs `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`. `debug`,
  `fddtest` and `src/bc/code/*` are not part of the pipeline: build them on demand with `./bcc` (flat).
- **Source line length (80 characters).** The BC64 sources are TextEd text (D16, #129), and a TextEd line holds at most
  80 characters (`MAXLINELENGTH`, `ftool_text.MAX_LINE_LENGTH`, `RDR_MAXLINE`). Every tracked `.b`, `.h` and `.basm` in
  `src/bdos/`, `src/bcc64/`, `src/bc/runtime.basm` and `src/bc81asmc/bcOS/bcos*.basm` keeps each line at most 80 characters
  (without the line ending), uses only tab and printable ASCII, and has no line that is exactly one space. Long calls and
  conditions break after a comma or an operator; long comments are rewrapped; a long string table is written as adjacent
  string literals (C30). The rule is checked by `src/tests/test_source_line_rules.py` (`SourceLineRulesTests`); the bcOS modules also by `src/tests/test_bcos_rom.py`.
- **Shell scripts:** all of them live in `src/` and must be run from there (`bcc`, `bcl`,
  `buildos`, `buildtools`, `buildapps`, `buildasm`, `makedisc`, `build128`, `makesrcdisc` (the source discs, `docs/05-bdos.md`), `run`, `run_tests`, `ftool`; `run_tests` only wraps the root `run_tests.py`). The ones that call
  Python (`bcc`, `bcl`, `buildos`, `buildasm`, `build128`, `makesrcdisc`, `ftool`, `run`) pick the interpreter themselves: `winpty python` when
  `winpty` is on `PATH` (Git Bash), otherwise `python3`, otherwise `python`. They are
  executable and pinned to LF endings via `.gitattributes`.
- **Python imports are flat** (`from bc64 import …`, `from bc_ast import *`), so the
  working directory matters. See the commands below.
- The only dependency is `parsy`, used by the assembler and the compiler and by the tests that
  cover them. The root `pyproject.toml` (Python >= 3.10) declares it; `pip install -e .` (in a
  venv, from the repo root) installs it and the console commands `bc64`, `bc81asmc`, `bcc` and
  `ftool` (launchers in `src/bc64_toolchain.py`, editable install only). The commands work from
  any directory and take the scripts' arguments; `bcc path/name` takes the path without `.b` and
  compiles + assembles like `./bcc`. The `python3 path/script.py` forms below stay valid.
- Many sources use **CRLF** line endings (e.g. `bcos.basm`). Keep them when editing.
- Headless runs: `--disk-a`/`--disk-b` answer the disk prompts, piped stdin (or `--input FILE`)
  is typed as keys, `--output FILE` captures the printer output, `--max-instructions N` bounds
  the run and `--tape-dir DIR` sets the tape folder. `--random-seed N` makes the port 0x05 random numbers reproducible. `--no-floppy` starts bcOS with no floppy drive,
  straight to the monitor; it can't be combined with `--disk-a`/`--disk-b`. Options and exit codes are in
  `docs/01-emulator.md`. A trace run writes `cpudebug.log` to the working directory; it grows
  to gigabytes, so delete it afterwards.

```bash
cd src
./buildos && ./buildtools && ./buildapps && ./makedisc   # full rebuild of ROM, bdos, utilities, apps, assembler, os.bdd, utils.bdd, bcc.bdd, basm.bdd, work.bdd and os128.bdd (not committed; build first)
python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81            # run; enter "os.bdd" for disk A and "utils.bdd" for disk B ("d" as 2nd arg = CPU trace)
printf 'ls\nhellowrd\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a os.bdd --output out.txt   # headless; use a copy of os.bdd
printf 'b:\ntexted\nq\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a os.bdd --disk-b utils.bdd --output out.txt   # headless, default A/B session; use copies of both discs
```

Tests, from the repo root:

```bash
pip install -e .                                         # parsy, needed by the assembler and compiler tests, plus the console commands
python3 run_tests.py < /dev/null                         # all suites: emulator, ftool, assembler, compiler, release, e2e (exit 0 = pass)
python3 run_tests.py --group unit < /dev/null            # unit suites only: emulator, ftool, assembler, compiler, release
python3 run_tests.py --group e2e < /dev/null             # e2e suite only (full tier, every area)
python3 run_tests.py --group e2e --tier happy < /dev/null   # e2e happy-path tier only (what a PR runs)
python3 run_tests.py --group e2e --tier quick < /dev/null   # e2e quick tier: non-slow modules whole, slow modules' happy ids only (dev loop)
python3 run_tests.py --group e2e --changed origin/master < /dev/null  # the e2e modules the change selects since origin/master (none: nothing runs)
python3 run_tests.py --group e2e --module test_e2e_bdos < /dev/null    # one e2e module, whole (repeatable; without --group the unit group runs too)
python3 run_tests.py --group unit --timings /tmp/t.md < /dev/null   # wall seconds of every run unit (one process per module) to a Markdown table
python3 src/tests/e2e_areas.py modules --paths src/bdos/random.b     # which e2e modules a changed path selects (JSON)
scripts/verify.sh --repo . --scope build|impacted                    # the grind gate: build check, or unit + --changed origin/master --tier quick
python3 run_tests.py --group e2e --area bdos < /dev/null    # e2e of one area: emulator, assembler, compiler, bcos, bdos, bcc64 (repeatable)
python3 run_tests.py --group e2e --jobs 4 < /dev/null       # e2e modules in parallel (default: CPU count; --jobs 1 = one process)
python3 run_tests.py --group e2e --machine bc64+ < /dev/null  # e2e on the default profile, which owns the goldens

cd src && python3 -m unittest discover -s bc64/tests -t . -p "test_*.py"    # emulator package tests (the emulator suite also has src/tests/)
cd src && python3 -m unittest discover -s tests -t . -p "test_*.py"         # src/tests: ftool, toolchain, run_tests, e2e (system tests)
cd src/bc81asmc && python3 -m unittest discover -s tests -t . -p "*_tests.py"   # one suite: assembler
cd src/bc && python3 -m unittest discover -s tests -t . -p "*_tests.py"         # one suite: compiler
cd scripts && python3 -m unittest discover -s tests -t . -p "test_*.py"         # one suite: release (scripts/make_release.py, scripts/make_web.py)
python3 scripts/code_size.py                             # code size of every program vs src/bc/code_size.csv (report)
python3 scripts/code_size.py --check                     # optional, local: exit 1 when a program differs from its latest CSV row
python3 scripts/code_size.py --record                    # after an intended codegen change: append the changed rows to the CSV
python3 scripts/check_memory_map.py                      # after a build: check the G2 addresses in the symbol maps (exit 1 on a violation)
python3 scripts/make_web.py                              # after a build: assemble the web console site into dist/web/ (serve: python3 -m http.server -d dist/web)
cd src && python3 -m unittest bc64.tests.test_cpu.CpuTests.test_CLC16_opcodes   # one test (same form elsewhere)
```

The testing policy (test pyramid, the happy and full e2e tiers, the areas and what triggers them) is in `README.md`, "Testing"; follow it
when adding tests: cover behaviour with unit tests, add an e2e test only for what a booted system shows, register it in
`src/tests/e2e_areas.py` and add it to `HAPPY` only if it is a main flow.

Each tool keeps its tests in a `tests/` package of its folder (`src/bc64/tests/`, `src/bc/tests/`, `src/bc81asmc/tests/`, and `src/tests/` for
the tools in `src/` and the e2e tests; the release script's tests are in `scripts/tests/`). Each suite uses flat imports, so run it from its own directory, as above.
`python3 run_tests.py` runs the e2e suite (full tier, parallel by default) by default (`src/tests/test_e2e_*.py` and `src/tests/test_bc64_smoke.py`, see
`docs/01-emulator.md`), and `python3 run_tests.py --group e2e` runs only that suite. Both first build the
pipeline (`buildos`, `buildtools`, `buildapps`, `makedisc`) so the tests run on the current sources;
`--no-build` skips the build (the outputs must exist), and `--group unit` never builds. There is no full run before a PR: the check before pushing is **one impacted run**, `python3 run_tests.py --group unit` and then `--group e2e --changed origin/master --tier quick` (`scripts/verify.sh`, default scope), with PR CI (unit + happy) behind it and the full tiers on master. While developing, run your own modules only: a unit module with `python3 -m unittest` in its suite directory, an e2e module with `run_tests.py --group e2e --module NAME` (a `/grind` coding agent passes `--no-build` too: parallel agents share one worktree and concurrent builds remove the same staging directory, so the orchestrator's one build provides the outputs; without `--group e2e` the `--module` run also runs the unit group). The `/grind` loop is: each task runs its own modules, the wave barrier only builds (`verify.sh --scope build`), the one impacted run happens in `/grind` Step 3b, before the review (finalize reuses its verdict while the tree is unchanged; a rework round runs only the reworked tasks' own modules, then Step 3b once more), and CI is the backstop. `--changed` selects e2e **modules**, not areas: a changed path selects the modules that run, build, inspect or read it (declared per module in `MODULE_USES` in `src/tests/e2e_areas.py`; a new e2e module needs a declaration, and a changed module must keep its declaration true: list in `MODULE_USES` the programs it runs, the discs it inspects, the sources it reads (`pins`) or builds (`builds`) and the boot flag (`boots`: True when it boots bdos, False for bcOS-only sessions); the static scan test `src/tests/test_module_uses_scan.py` reads every e2e module and its helpers and fails for a visible source, disc or program that the declaration does not cover, and, in a separate check, for a module with no declaration at all; a name the scan cannot judge (a scratch name, a program only imported, never run) goes into its `ALLOWED` list with one reason per entry; the scan sees visible names only, not names built at run time). `--timings FILE` writes the wall time of every run unit with the load average; the machine is shared, so read a time next to its load. Every subprocess of the runner holds one test slot (flock files; `BC16_TEST_SLOTS` = count, default the CPU count, `0` disables; `BC16_TEST_SLOTS_DIR` = directory, default `~/.cache/bc16-run-tests`), so concurrent runs on one machine never run more test processes than that. A slot directory that cannot be used (not creatable, not writable) fails at once with a `SlotError`; only a `BlockingIOError` on a slot file means contention and makes the runner wait for the next slot. The runner passes the locked file descriptor to the child (`pass_fds`), so the slot stays held while the child and anything it spawned run. `scripts/verify.sh` prints a log path and one `VERDICT:` line; its default `--step-timeout` of 25 minutes is too short when `src/tests/e2e_areas.py` itself changed (every module is selected: use `--step-timeout 50`), and its leftover-process kill ends every process whose cwd is inside the repo (pass `--no-kill` when other work runs there). Every unit and e2e module must also pass when run alone. After an intended change in bcOS or bdos output, regenerate the goldens and the smoke transcript
with `python3 run_tests.py --update-golden < /dev/null` (it builds first unless `--no-build`), then review the diff
of `src/bc64/testdata/` by eye before committing. Goldens are stored masked (`DISC_MASKS`, see `docs/01-emulator.md`),
so no disc position is pinned except by `test_e2e_disc`.

The 128 layout tests use `src/os128.bdd`. Legacy shell tests boot a temp copy of the freshly built `src/os.bdd`; the TextEd, calc and theodore tests also boot a temp copy of `src/utils.bdd` in B, and a test that names no B disc gets a blank one (the shell searches the other drive, D14). The smoke test,
`src/tests/test_bc64_smoke.py`, compares the session byte for byte with a committed transcript
(`src/bc64/testdata/smoke_transcript.txt`); regenerate it after an intended change with the same
`--update-golden` command (see `src/bc64/CLAUDE.md`). The tests that boot the real ROM are in `src/tests/test_e2e_rom.py`.

There is no linter. `python3 run_tests.py` is the local check; CI runs it on GitHub (see CI below).

## CI

The `tests` workflow (`.github/workflows/tests.yml`) runs on every push and PR to `master`:
- all jobs except `e2e-areas` install with `pip install -e .`; job `unit` also runs the four console commands from outside the checkout;
- job `unit` checks out with `fetch-depth: 0` (the `release` suite reads the legacy release commits from
  history), then runs `python run_tests.py --group unit` on Python 3.14. Its guard step fails
  if a tracked file matches `.gitignore` (`git ls-files -i -c --exclude-standard`), if a tracked `X.basm`
  sits beside a tracked `X.b`, or if a `cpudebug.log` exists;
- on Python 3.14 the `unit` job also runs `python scripts/code_size.py` (informational, `continue-on-error`), which
  appends the code-size table to the job summary. It is metrics only: nothing fails CI on a size or code change;
- pull requests: job `e2e-happy` (Python 3.14, after `unit`, timeout 5 minutes) runs
  `python run_tests.py --group e2e --tier happy`, which builds the pipeline and runs the happy-path e2e tests on the fresh outputs;
  PRs do not run the full e2e suite (accepted risk, G13); after the happy-path run, `e2e-happy` also runs `./makesrcdisc` in `src/` (the source discs,
  as in `pages.yml`), so a source disc that overflows fails the pull request;
- pushes to `master` (and the nightly 03:00 UTC and manual runs, which select every area): job `e2e-areas` runs `python3 src/tests/e2e_areas.py changed --base <before> --head <sha>` and outputs the JSON list of
  areas to run (all areas when the base is unknown); job `e2e` is a matrix over that list (after `unit` and `e2e-areas`, skipped when the
  list is empty, `fail-fast: false`, timeout 60 minutes each) and runs `python run_tests.py --group e2e --area <area>`;
- nightly and manual runs also schedule `e2e-bc128` after `unit` and `e2e-areas`. Each area runs
  `--tier full --machine bc128` with the same timeout and guards. PRs cover the profile comparisons in `e2e-happy`;
- each master push has its own concurrency group, so it is never cancelled or replaced while pending (each push selects areas from its own diff); a newer PR run cancels an older run of the same PR;
- in every e2e job a guard fails if `git status` is not clean afterwards (the build and the tests must change no tracked file;
  nothing is restored). On failure only the default-profile jobs run `run_tests.py --group e2e --no-build --update-golden` (happy: with `--tier happy`; area jobs:
  with `--area <area>`) and upload the `e2e-golden-diff-happy` / `e2e-golden-diff-<area>` artifact (regenerated goldens and their patch).

The `release` workflow (`.github/workflows/release.yml`) runs on a pushed `bc64-v*` tag: it builds the
pipeline, checks that the build left the tree clean, runs `run_tests.py --no-build`, builds the zip
(with the built ROM and the discs `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`) with `scripts/make_release.py bc64 --tag <tag>` and creates
the GitHub Release. `workflow_dispatch` is a dry run that uploads the zip as an artifact; GitHub offers it
only for workflow files on the default branch (`master`).

The `pages` workflow (`.github/workflows/pages.yml`) runs on a pushed `bc64-v*` tag and on `workflow_dispatch` (same `master`
rule): it builds the pipeline (including `./makesrcdisc`, so the source discs are on the site), checks the tree is clean, runs `scripts/make_web.py` and deploys `dist/web` to GitHub Pages
(job `deploy`, environment `github-pages`, which must admit the `master` branch and `bc64-v*` tags). It runs no tests and is
independent of `release`. How to run the site locally: `docs/01-emulator.md`, "How to build and run the web console".

CI must be green before merge. For `/grind`, a PR is finished only when its `tests` checks pass; the PR
monitor watches those check runs. Nothing is restored in CI, so a source change is tested through the
build. Making `tests` a required status check on
`bc64` is a repo-owner setting.

## Cross-component contracts

The components are separate programs, but they share hard-coded numbers. Change one side
without the other and the system breaks silently.

- **Opcodes:** written once, in `src/bc818x_isa.py`; the CPU (`src/bc64/bc818x_cpu.py`) and the assembler
  (`src/bc81asmc/bc81asmc_ast.py`) import them (G14). Change an opcode or encoding there only, add tests on
  both sides, and extend `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` and the ISA form-table and
  source-guard tests.
- **bcOS system calls:** called via `F` = function number, then `cal :os_metacall`
  (`0x0008`). The `os_metatab` indices are an ABI used by the compiler runtime, bdos and
  apps.
- **The legacy bdio hook:** bdos writes the stub `bdio_call` (`bdioa.basm`, D13) into bcOS table slot `0x37` (`0x007a`) at
  start-up (`bdio_install()`); the stub calls the B function `bdio_dispatch` in `bdio.b`.
- **Memory map:** see [the BC128 layout](docs/05-bdos.md#bc128-layout) for `os128.bdd`.
  The addresses below describe the legacy discs. `bc64` and `bc64+` have flat 64 KB RAM. On `bc128`,
  ports `0x6` and `0x4` map slots 0–1 and 2–3 respectively (16 KB each, banks 0–3 at reset).
  - bcOS: `0x0000–0x0d3d`
  - bdio variables: from `0x0d80`
  - shell command line: `0x0dd2`
  - boot sector: `0x0e00`
  - bdos: `0x0f00` (13,204 bytes, `__end` at `0x4294`)
  - file buffers: `0x5c00` (`0x5c00–0x5dff`)
  - used-sector map: `0x5e00–0x5eff` (256 bytes, `BDIO_USEDMAP_ADDR`)
  - pending shell command: `0x5f00–0x5f2c` (45 bytes, `BDIO_CHAINADDR`, D23)
  - user programs: `0x6000`
  - CPU stack: grows down from `0xfffe`
  - `0xffff`: start-up `KIL` (last byte of bank 3 on `bc128`, visible there while bank 3 occupies slot 3)

  These values are spread over `boot.basm`, `bdioh.h`, `bdos.b`, and the `#code`/`#heap`
  line of every program. The map is asserted at build time: `boot.basm` and the compiler (image end
  below `#heap`, `bdos.b` via `#codelimit`); bcOS asserts its contract addresses and `user_mem <= 0x0d80` in `bcos.basm` (checked at link, G18).
  `bc81asmc` writes a `.lst` (listing) and a `.map` (symbol map) next to each `.btap` in the build (`--lst`/`--map`, #9,
  format in `docs/02-assembler.md`): `boot.map`. The ROM's `bcos.map` comes from `blink.py --rom --map` (globals only) and its `bcos.lst`
  lists the joined flat text (G18). `BDOS.SYS` and every disc program are linked, so their `.map` comes from
  `blink.py --map` (same format, G17); `bdos.map` has no `sys_codeend`, it is checked by `__end`. `python3 scripts/check_memory_map.py`
  checks the addresses above against those maps after a build.
- **Object files (BOF v1):** `bc81asmc --obj file.basm` writes `file.o` and `bc81asmc --dump file.o` prints it (#115,
  A14, format in G15). `./buildos` builds `src/bc/runtime.o` from `src/bc/runtime.basm`, the 8 library module objects `src/bdos/<name>.o` from `src/bdos/<name>.basm` (#122) and, with `bc --obj`, one object per B library (`std.o`, `stdio.o`, …; #126). `src/blink.py` (#117) links objects: `blink.py` imports `bof.py`, `blink.py NAME --map FILE` also writes the symbol map, `blink.py --rom NAME` links a ROM image `NAME.b81` from an absolute main object and relocatable modules (no `RUNTIME`, all sections by default, `--gc` for bank 7 page 0, host only; `--assert`/`--assert-file` check `.assert`s at link; `docs/03-compiler.md`, #252), and `bc --obj file.b` (#121) writes `file.o` through
  `bc81asmc --obj`, the module named after the source stem. With `--obj`, `#include X.b` reads `X.h` and adds `#link X` instead of pasting the body (C13), or pastes `X.b` as a part when no `X.h` exists (C31); a library lists its own dependencies (D15).
  `scripts/code_size.py` also measures the linked disc images as `prg/<stem>` rows.
  `bof.py` is the shared BOF v1 module (writer, reader, dump), so change the format there and in G15 together.
- **Disk layout:** the boot loader range and the catalog location are requirements stated in
  `src/disc.bddmanifest`, and `ftool mkdisc` checks them. A file over its `max=` also fails the build.

Commit messages follow the existing style: `feat: …`, `fix: …`, `chore: …`, `docs: …`.
