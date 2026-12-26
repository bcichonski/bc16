# Tests: review the suite and run the tests once per story Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: A `/grind` story now takes most of a working day, and most of it goes on tests (#300 ran 10:06Z to past
    14:42Z). Two causes (issue #319):
    1.  The suite is bigger and slower than what it protects: 193 `test_*.py` files, ≈1,765 test methods, 116 e2e modules
        in 6 areas, 31 of them `SLOW`. Some tests repeat the same expensive emulator work, some guard nothing real, and
        `src/tests/e2e_areas.py` maps changes to whole areas: a change to any shared bdos library selects **every** area, and
        the `bcc64` area alone is 47 min of CI time (nightly run 2026-12-23, §2.4.1).
    2.  The pipeline runs the same impacted-areas selection 5–8 times per story: coding agents, every wave barrier
        (unit + `--changed --tier quick`), Step 3b, the verifier, finalize, Step 5. Concurrent `/grind` runs each start
        `run_tests.py --jobs <CPU count>` on the same 12 cores.
*   **Goal**: (Part A) review every suite and act on the findings, ranked by a per-module timing table; correct the e2e
    selection so that a change selects only the modules that exercise it. (Part B) one impacted-areas run per delivery, in
    Step 3b, plus one per rework round; concurrent runs share the machine instead of oversubscribing it.
*   **In scope**: all suites (`src/tests`, `src/*/tests`, `scripts/tests`); `run_tests.py`, `src/tests/e2e_areas.py`,
    `src/tests/e2e_harness.py`; `.github/workflows/tests.yml` (timing capture only); a new repo `scripts/verify.sh`; repo
    `CLAUDE.md`, `README.md` "Testing", `docs/specs/memory/design-decisions.md` (G13 update, new G22),
    `docs/specs/plans/TEMPLATE.md` §5, a new review doc folder `docs/test-review/`; the workspace `/grind` files of Part B
    (outside the repo, see D-12).
*   **Out of scope**: product code (no source under `src/bdos`, `src/bcc64`, `src/bc`, `src/bc81asmc`, `src/bc64` changes,
    except test packages); CI's e2e area matrix (stays the full-suite backstop, D-6); `#205` (done, D-1).

### 1.1 Technical Summary

*   **Touched projects**: `run_tests.py` (`--timings`, `--module`, test slots, module-level `--changed`);
    `src/tests/e2e_areas.py` (module-level selection: per-module uses, source closures, helper-import graph, data pins);
    `src/tests/e2e_harness.py` (wall-time ceiling from the instruction budget, dead `@slow` removed); e2e and unit test
    modules of the review; new `scripts/verify.sh` (bc16's override of the shared `/grind` gate script); docs.
*   **New patterns / abstractions**: a machine-wide **test-slot semaphore** (one `flock`ed slot file per CPU under
    `~/.cache`); a **per-module dependency declaration** for e2e modules (programs run, discs inspected, sources read as
    test data), resolved through the `#include`/`#link` closure of the B sources; a per-run-unit **timing table**.
*   **Infrastructure changes**: CI gets `--timings` on its existing `run_tests.py` steps (job summary only). No new job.
*   **End-state observable behaviour**: `python3 src/tests/e2e_areas.py modules --paths src/bdos/random.b` lists only the
    modules that run, link or read `random.b` (today: every area); one `/grind` story runs the impacted selection once in
    Step 3b plus once per rework round; three concurrent `run_tests.py` runs on one machine never run more than
    CPU-count test processes together; `docs/test-review/` holds the review table and the before/after timings.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 test runner, area map, harness, test suites, CI workflow | repo owner (bcichonski) |
| `/grind` workspace skills and agents (`/c/workspace/.claude/`, not a git repo) | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    subgraph grind["/grind (workspace .claude/, Part B)"]
        CA[coding-agent: own test modules only]
        WB[wave barrier: test-guard + verify.sh --scope build]
        S3B[Step 3b: verify.sh impacted run, once]
        VER[verifier: reads the 3b log, reruns nothing]
        FIN[finalize: reuses 3b verdict if tree unchanged]
    end
    subgraph repo["bc16 repo"]
        VSH[scripts/verify.sh] --> RT[run_tests.py]
        RT -->|"--changed: modules"| AREAS[src/tests/e2e_areas.py]
        AREAS -->|closure| SRC["src/bdos, src/bcc64 #include/#link"]
        AREAS -->|imports graph| HELP["src/tests helper libs"]
        RT -->|"slot per subprocess"| SLOTS["~/.cache/bc16-run-tests/slot-N (flock)"]
        RT -->|"--timings"| TT[timing table .md]
        RT --> E2E[e2e modules] --> H[e2e_harness.run_session]
    end
    CA --> RT
    WB --> VSH
    S3B --> VSH
    VER -.reads log.-> S3B
    CI[GitHub CI: unit, e2e-happy, e2e area matrix] --> RT
```

#### Flow diagram (one story after Part B)

```mermaid
sequenceDiagram
    participant P as spec-planner
    participant C as coding agents
    participant B as wave barrier
    participant V3 as Step 3b gate
    participant R as verifier
    participant F as finalize
    P->>P: §5 lists impacted modules (e2e_areas.py modules --paths)
    C->>C: run own new/changed test modules (+ unit tests of edited tool)
    B->>B: test-guard + verify.sh --scope build (no tests)
    V3->>V3: verify.sh: unit + --changed origin/master --tier quick (once, log)
    R->>V3: read log (no rerun)
    F->>F: tree unchanged → reuse 3b verdict
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Timing table at `--jobs 1` incl. full suite (AC 2) | AC 2 | owner rule 2026-12-09 (never the full suite or a full-tier area locally) + owner ruling #299 (the /grind rule wins) | A full `--jobs 1` run is hours of machine time | D-2 (reduced measurement), flagged "deviates from AC 2" |
| "Full suite stays green in CI" (AC 7) | AC 7 | PR CI runs unit + happy only | Full green is only observable on master after merge | D-3, flagged "deviates from AC 7" |
| "A sample story runs the selection once" (AC 8) | AC 8 | one /grind run cannot run another story | — | D-4 (walkthrough on #300's recorded run + this run's own count), flagged |
| #205 AC (AC 3) | AC 3 | master 5308883 (PR #321 merged #205) | none: already met | D-1, no task |
| CLAUDE.md "The full run is the check before pushing a PR (also for /grind, at finalize)" | repo `CLAUDE.md` | owner rule 2026-12-09 | stale text | T17 rewrites it |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `run_tests.py` | the runner: suites, tiers, `--area`, `--changed`, `--jobs`, CI summary | Change (T1, T2, T5) |
| `src/tests/e2e_areas.py` | area map: `MODULE_AREA`, `HAPPY`, `SLOW`, `SLOW_PINS`, `RULES`, CLI `changed`/`list`. **Protected test path** (`tests/`) | Change (T4; T13 three `HAPPY` lines; T16; T19 `MODULE_USES` declaration gaps only) |
| `src/tests/e2e_harness.py` | `run_session` (wall `timeout=` default 600 s, per-call overrides), `slow` decorator (`BC64_E2E_SLOW`, unused) | Change (T13) |
| `src/tests/e2e_bcc_corpus_lib.py`, `e2e_bcc2_lib.py`, `e2e_bcc3_lib.py`, `e2e_bcc3_link_lib.py`, `e2e_basm_lib.py`, `blink_tool_link.py`, `e2e_bcc2_probe.py`, `e2e_bcc3_probe.py` | shared e2e helpers (one session per corpus file, per library) | Change (families) |
| `src/tests/test_e2e_*.py`, `test_bc64_smoke.py` | the 116 e2e modules | Review / change |
| unit suites `src/bc64/tests`, `src/bc/tests`, `src/bc81asmc/tests`, `src/tests` (non-e2e), `scripts/tests` | unit review | Review / change (T15) |
| `src/tests/test_areas.py`, `test_run_tests.py`, `test_run_tests_changed.py`, `test_run_tests_e2e_options.py` | unit tests of the map and the runner | Change / add (T1, T2, T4, T5) |
| `src/tests/test_module_uses_scan.py` (new, unit group) | static cross-check of every e2e module's references against its `MODULE_USES` declaration (§2.4.10) | New (T19, A2) |
| `src/tests/test_bdos_headers.py`, `src/tests/test_bcc64_headers.py` | the only other tests that call `e2e_areas.areas_for_path` (one test each) | Change (T4, A1) |
| `.github/workflows/tests.yml` | CI; adds `--timings` to the existing `run_tests.py` steps | Change (T1) |
| `scripts/verify.sh` (new), `.gitattributes` | bc16 override of the shared `verify.sh` (the shared script execs `$REPO/scripts/verify.sh` when executable) | New (T6) |
| `/c/workspace/.claude/skills/grind-execute-plan/verify.sh` | shared gate script; `--scope` values, verdict contract | Reference (contract) + Change (`--scope build`, T18) |
| `/c/workspace/.claude/skills/grind/SKILL.md` (Rules "Impacted areas…", Step 3b), `skills/grind-execute-plan/SKILL.md` (barrier part 2), `agents/coding-agent.md` (step 3), `agents/verifier.md` (review mode), `skills/create-spec-plan/SKILL.md`, `skills/grind-setup/assets/plan-TEMPLATE.md` | Part B workspace files | Change (T18) |
| `skills/grind/finalize.md`, `pr-monitor.md`, `amend.md` | read later by **this** run; finalize already has the "tree unchanged → reuse 3b verdict" shortcut | Reference only, **not changed** (D-12) |
| `CLAUDE.md`, `README.md` "Testing", `docs/specs/memory/design-decisions.md` (G11, G13; new G22), `docs/specs/plans/TEMPLATE.md` §5, `docs/01-emulator.md` (`@h.slow` paragraph), `src/bc64/CLAUDE.md` (`BC64_E2E_SLOW` line) | docs | Change (T17) |
| `docs/test-review/` (new): `README.md` + one file per review task | review table, timings, flaky list, sample changes, walkthrough, deviations | New (T3, families, T16, T17) |
| `docs/analysis/08-roadmap.md` row 1.7 | roadmap, for a scope-cut follow-up | Change (T17): #322 (D-13 deferred rows) and #323 (runtime use tracing, D-20) |

### 2.4 Key Algorithms & Behaviour

#### 2.4.1 Verified facts (planner, on `5308883`)

*   **CI durations (nightly run 51300736310, 2026-12-23, ubuntu-latest, `--jobs` = runner CPUs)**: unit 4m47s; e2e areas
    full tier: `bcc64` 47m41s, `bdos` 3m31s, `compiler` 1m02s, `bcos` 0m40s, `emulator` 0m46s. `bcc64` is ≈90 % of e2e.
    CI logs have no per-module time today (`run_e2e` merges the output).
*   **Planner pre-measurement (indicative, not the AC table; idle machine at start, load rose to ≈6)**: unit modules one
    process each, serial: 236 s total; slowest `tests.test_bc8186_build` 27.4 s, `bc_string_join_tests` 25.2 s,
    `bc_cpu8186_tests` 13.6 s, `test_library_needs` 12.3 s, `bc81asmc_obj_tests` 10.5 s, `test_code_size` 10.5 s,
    `test_bcos_rom` 8.9 s. Quick-tier e2e run units, 6 in parallel: see §2.4.9.
*   **Order-dependent unit module (flaky by order)**: `src/bc81asmc/tests/bc81asmc_isa_tests.py` fails alone
    (`python3 -m unittest tests.bc81asmc_isa_tests` from `src/bc81asmc`: `ModuleNotFoundError: bc818x_isa`). It passes in
    `discover` only because an earlier module (e.g. `bc81asmc_bcos_asserts_tests`) puts `src/` on `sys.path`. Part B makes
    agents run single modules, so this must be fixed (T15).
*   **Helper-path selection bug (misses tests)**: `areas_for_path` returns *no area* for an e2e helper in `src/tests`
    (e.g. `e2e_bcc_corpus_lib.py`, `e2e_basm_lib.py`): it is not in `MODULE_AREA` and does not start with `test_e2e_`, so
    it is treated as "a unit test of some tool". Editing a helper selects nothing today.
*   **Shared-library fan-out** (object-mode closure per §2.4.5 decides what `BDOS.SYS` really links): `RULES` sends every `_SHARED_BDOS_LIBS` source (`std stdio stdmem strings bdosh bdioh
    bdosargs bdostls random bdio`, `.b`/`.h`) and the `*a.basm` of `std stdio strings stdmem bdosh` to **ALL** areas.
    `BDOS.SYS` (`src/bdos/bdos.b`) includes only `std`, `strings`, `bdio` (+ its parts `bdiocat`, `bdiofile`, `bdiorw`,
    `bdioh`), `bdosh`, `bdioh`, `stdio`; `random`, `bdostls`, `bdosargs`, `stdmem` are linked only by programs
    (`theodore.b` includes `random.b`, `stdmem.b`).
*   **Discs** (manifests): `os.bdd` = BDOS.SYS, ls, hellowrd, cp, format, rm, cha, cat, TEST.B; `utils.bdd` = BDOS.SYS,
    texted, calc, hellowrd, theodore; `bcc.bdd` = BDOS.SYS, ls, cp, rm, cat, texted, BLINK, BCC, BCC2, BCC3, RUNTIME.O,
    the library `.O`/`*A.O` and `.H` files (incl. `RANDOM.O`, `RANDOM.H`); `basm.bdd` = BDOS.SYS, ls, cp, rm, cat, BASM,
    BASM2 and the library `.H` files; `work.bdd` = system files only.
*   **test-guard protects every file under a `tests/` folder**: `src/tests/e2e_areas.py`, `e2e_harness.py` and every
    helper lib are protected test files (`DEFAULT_PATTERNS` in `test-guard.sh`; bc16 ships no `scripts/test-patterns`).
    Any task that edits an existing line in them must list them in `Tests to modify`.
*   **bc16 has no `scripts/verify.sh`**: the shared `verify.sh` reports `UNSUPPORTED` for bc16 (no `package.json`, no
    `.sln`), so every wave barrier today dispatches a `verifier` agent in verify mode to run the tests.
*   **`@h.slow` is dead**: no test uses it (only `test_e2e_harness.SlowDecoratorTests`); `docs/01-emulator.md` says "No
    scenario is slow yet"; the `SLOW` tier (#200) replaced it.
*   **Non-booting tests in an e2e module and in `HAPPY`**: `test_e2e_harness.GoldenTests`, `DiscMasksTests`,
    `CatalogTests`, `SlowDecoratorTests` are pure-Python checks of the harness, listed in `HAPPY`.
*   **#205 follow-up notes** (plan 205 §2.5 "Out of scope → #319"): hand lists in `test_library_needs.py` (`BDOS_LIBS`,
    `BCC64_LIBS`), `test_bdos_corpus_textlines.py` (`PROGRAMS`, `LIBRARIES`), `test_disc_manifest_sources.py`
    (`MANIFESTS` leaves out `bcc.bddmanifest`, `work.bddmanifest`), `test_e2e_bcc_disc.py` (`HEADERS`, `OBJECTS`),
    `test_bdos_modules.py` (`MODULES`); the `ED` free-entry figure pinned in a `test_e2e_bdos` marker and the `ls` goldens.
*   **Tests that read the real area map (A1, grep of `e2e_areas` / `areas_for_path` / `MODULE_AREA` / `pinned_modules`
    over `src`, `scripts`, `run_tests.py`)**: `test_areas.py`; `test_bdos_headers.py` (one test: every `src/bdos/*.h`
    gives the areas of its `.b` and all `AREAS`); `test_bcc64_headers.py` (one test: every `src/bcc64/*.b|h` gives
    exactly `{"bcc64"}`); `test_run_tests_changed.py` (the `--changed` tests, T5's list); `test_run_tests_e2e_options.py`
    (uses `MODULE_AREA`, `happy_ids`, and the areas of `test_e2e_bcos`, `test_e2e_return`, `test_e2e_harness`,
    `test_bc64_smoke`, `test_e2e_shared_modules`, `test_e2e_basm_lib_6` as fixtures). No file under `scripts/` reads it.
    Every bdos library `.b` includes its own `.h`; the programs and the `src/bcc64` tools include the `.h` files directly
    (object mode), and `basm.bdd`/`bcc.bdd` carry the `.H` files, so a header has more consumers than its `.b`.
*   **The compiler disc is a bdos doc topic**: `bcc.bdd` is described in `docs/05-bdos.md` ("The compiler disc"); the
    modules that inspect it, `test_e2e_bcc_disc` (structure of `bcc.bdd`, headers on `bcc.bdd`/`basm.bdd`, `work.bdd`)
    and `test_e2e_bcc_work` (session A = `bcc.bdd`, B = `work.bdd`, docstring "area bdos", #129), are mapped to `bdos`.

#### 2.4.2 Timing capture (`run_tests.py --timings FILE`, T1)

*   With `--timings FILE`, every run unit is its own process and is timed: each unit test module (the `assembler`,
    `compiler`, `release` suites are split per module instead of one `discover`), each e2e run unit (a module, or a slow
    module's happy ids), and the build. Without the option, nothing changes.
*   Each row: suite, run unit, kind (`whole` / `happy ids`), wall seconds, result, `/proc/loadavg` 1-min value at start and
    end (blank where `/proc` is missing). The file header records the UTC time, `git rev-parse HEAD`, CPU count, `--jobs`,
    the command line and the run's total wall time; a totals row per suite. Rows are appended as units finish (so a long
    run shows progress and survives an interruption); the finished file is sorted by seconds, slowest first, as Markdown.
*   When `GITHUB_STEP_SUMMARY` is set and `--timings` is given, the table is appended to the job summary as well.
*   `--module NAME` (repeatable; `tests.` prefix optional) runs those e2e modules whole; exit 2 for an unknown module or
    when combined with `--area`, `--changed` or a tier other than `full`. It is how coding agents run their own e2e
    modules through the runner (and therefore through the test slots).

#### 2.4.3 Test slots (machine-wide semaphore, T2)

*   Every subprocess `run_tests.py` starts (the build, each unit suite or module, each e2e run unit) holds one **test
    slot** for its lifetime. Slots are `N` lock files in one machine-wide directory; a slot is held by an exclusive
    `flock` on its file, so it is released automatically when the holder dies.
*   A run that finds no free slot waits (polling), and prints once per run a line saying it is waiting for a test slot.
    Concurrent runs therefore interleave module by module and never run more than `N` test processes together; a single
    run with `--jobs N` behaves exactly as today.
*   `--jobs` default stays the CPU count; CI behaviour is unchanged (single-tenant runner, slots never contended).
*   The semaphore lives in the real subprocess path only, so unit tests that inject a fake runner never touch the slot
    directory; the slot directory and `N` are overridable by environment for tests.
*   No `fcntl` (Windows Git Bash) → no semaphore, same behaviour as today.

#### 2.4.4 Module-level selection (T4, T5)

The selection answers "which e2e **modules** exercise this path". Areas stay as the grouping for `--area`, CI and
`HAPPY` coverage. The area functions (`areas_for_path(s)`) keep their contract: a global path (rule 2), an unknown path
and an unmapped e2e module still return **all** `AREAS` (incl. `assembler`, which has no module; `changed_areas` and
`run_tests.py` drop areas without modules, as today); every other path returns the areas of its selected modules.

1.  **Unchanged NONE rules**: docs, `*.md`, `LICENSE`, `bc/`, `scripts/`, release/pages workflows, `code_size.csv`,
    `src/web/`, the unit test folders `src/bc64/tests`, `src/bc/tests`, `src/bc81asmc/tests`, and unit test modules in
    `src/tests` → nothing.
2.  **Global paths → every module** (as today's ALL, minus the bdos library sources): the emulator (`src/bc64.py`,
    `src/bc64/*`), the assembler incl. bcOS (`src/bc81asmc/*`), the compiler and runtime (`src/bc/*`), `src/bc818x_isa.py`
    and other `src/*.py` tools the build or harness import (`blink.py`, `bof.py`, `ftool*`), the build scripts in `src/`,
    `run_tests.py`, `pyproject.toml`, `.github/workflows/tests.yml`, `src/tests/e2e_harness.py`, `e2e_areas.py`,
    `__init__.py`, `src/bc64/testdata/*`, and any path no rule knows.
3.  **The boot closure → every module that boots bdos**: `src/bdos/boot.basm` and the source closure of `bdos.b`
    (§2.4.5). A module declared as not booting bdos (bcOS monitor / ROM / `--no-floppy` sessions) is not selected by it.
4.  **A program's closure → the modules that run it**: a changed source in the closure of program P selects every
    module that declares P among the programs it runs.
5.  **A disc's contents → the modules that inspect that disc**: a module declared as inspecting disc D (catalog,
    structure, headers or every file of D) is selected by any source in the closure of any file built onto D (from the
    manifest) and by D's manifest.
6.  **Data pins → their module**: a module that reads a source as test input (corpus files, `random_prog.b` compiled
    against `src/bdos`, `*a.basm` assembled on the BC64) declares those paths or globs; a change there selects it. This
    generalises `SLOW_PINS` (which keeps its role for the quick tier: a slow module runs whole when a pin or its own test
    file changed).
7.  **Test files**: a changed e2e test module selects itself; a changed helper in `src/tests` selects every e2e module
    that imports it, transitively (static scan of the `import`/`from` lines), fixing the helper bug of §2.4.1.
8.  **Undeclared module = depends on every source** (conservative default): a module without a declaration is selected
    by every non-NONE path, exactly as today. A unit test fails when an e2e module has no declaration (explicit over
    hidden), and a module may declare "every source" explicitly.

The declaration per module (`MODULE_USES` or similar, one central table in `e2e_areas.py`): programs run (by source
stem), discs inspected, data pins, and a boot flag (default: boots bdos). `run_tests.py --changed` runs exactly the
selected modules (tier rules unchanged: quick trims selected slow modules to happy ids unless pinned); it still prints
the line `e2e        changed since REF: <areas>` (unchanged format) plus one line with the number of selected modules.
`e2e_areas.py changed --base --head` (CI) still prints the JSON list of **areas** — now the areas of the selected
modules; CI keeps running each such area whole (D-6). New CLI: `e2e_areas.py modules --paths P…` (or `--base/--head`)
prints the selected modules as JSON; the planner uses it for §5 (Part B).

**Three sample changes (AC 6, D-7)**, shown by unit tests (membership and exclusion, no counts) and in the review doc:
`src/bdos/random.b` (a bdos library not in `BDOS.SYS`) selects the theodore/random modules, the corpus modules that read
it, and the modules inspecting `bcc.bdd`/`utils.bdd`; it does not select e.g. `test_e2e_bcos`, `test_e2e_basm_lib_1`,
`test_e2e_bdos`. `src/bcc64/blink.b` (a tool) selects the BLINK modules and the `bcc.bdd` inspectors, not the BCC
corpus, BASM or bdos-shell modules. `src/tests/e2e_basm_lib.py` (a helper) selects the modules importing it
(`test_e2e_basm_lib_*`, `test_e2e_basm_disc_headers`) and nothing else (today: nothing).

#### 2.4.5 Source closure

*   The closure follows the object-mode semantics of `bc --obj` (`src/bc/bc.py`, C13, C31, D15), transitively:
    `#include X.h` is textual (the header only, no link); `#include X.b` with an `X.h` beside it reads `X.h` and links
    the object `X` (so `X.b` and everything `X` itself needs are in the closure); `#include X.b` without `X.h` pastes
    the part `X.b`; `#link X` links the object named `X`, which is built from `X.b` (a B library) or `X.basm` (an
    assembly module, e.g. `stdioa`), whichever the build makes. Example: `bdos.b` includes `bdosh.h`, which is textual,
    so `bdosh.b` is not in `BDOS.SYS`'s closure unless something links `bdosh`. Resolved in `src/bdos`, then
    `src/bcc64`, then `src/bc`; the runtime (`src/bc/runtime.basm`) is global anyway (rule 2). The unit tests pin these
    four cases on real sources.
*   It is computed from the sources at selection time (no hand list), so a new `#include` is followed automatically.
*   Program stems: `src/bdos/<stem>.b`, `src/bcc64/<stem>.b`; BASM = `basm` + `basm2`, BCC = `bcc`/`bcc2`/`bcc3`, BLINK =
    `blink` (the agent maps disc file names to sources through the manifests).

#### 2.4.6 Part A review method (every review task)

*   Categories (issue Part A): `trivial`, `repeated-setup`, `duplicate`, `flaky`, `cross-area`, `wrong-area`,
    `wrong-tier`. Decisions: `delete`, `merge`, `rewrite`, `reclassify`, `keep (reason)`.
*   Each review task writes its own file `docs/test-review/<task-topic>.md` (no two tasks write the same file): one table
    row per flagged test or module: `path :: Class.test` (or module), category, decision, one-line reason, and for a
    changed slow module its before/after wall time (`--jobs 1`, loadavg). A module or test that is reviewed and needs
    nothing gets no row (the README states that unlisted = reviewed, keep).
*   Changes a review task may make (Decision Lock D-8): share expensive setup (`setUpClass`/`setUpModule`, one session
    with several assertions, a cached build artefact); replace on-the-BC64 regeneration of an input that another test
    already proves identical to the host output (e.g. use the host `.o` of a library that the BCC3 corpus test proves
    identical, instead of compiling it again with BCC3 inside a link test); reduce repeated sample values to one per
    distinct case when a cheaper unit test pins the full value set (name that unit test in the row); split an over-long
    cross-area test into the lowest-level tests that prove its point.
*   What a review task may **not** do: drop a corpus source or a rule (every identity corpus file of D3 and the #107/#108
    plans stays checked); change product code; rename, delete or add an e2e **module**, or rename/delete a test id listed
    in `HAPPY` (module-set and map changes are written into the row as a request and applied by T16); change another
    task's helper (each helper has one owning task, §4); edit `e2e_areas.py` (T4/T16 only).
*   Expected-failure or pinned-bug tests are listed as such in the row, never counted as "passing" (memory rule).

#### 2.4.7 Flaky tests (AC 5, T13 + review tasks)

*   **Wall-time ceilings**: `run_session` stops the emulator after `timeout` wall seconds (default 600, per-call 300 to
    3000). On a loaded machine a session can hit the wall limit while its instruction budget (`max_instructions`, the
    deterministic limit) is still fine. New rule: the instruction budget is the only test limit; the harness derives the
    wall ceiling from the budget at a deliberately low floor rate (D-9), never below the call's own value, so a wall
    stop means a hung host process, not a slow machine. The error text says which limit stopped the run.
*   **Order and isolation**: every unit and e2e module must pass when run alone (`python3 -m unittest <module>` from its
    suite directory) and in any order; `bc81asmc_isa_tests` (§2.4.1) is the known case; T15 checks every unit module
    alone (the `--timings` run of T3 shows any failure) and fixes each by making the module set up its own import path.
*   **`--jobs`**: modules share no files (temp dirs per session); goldens are written only with `--jobs 1`. A test that
    reads a shared build output must not write it.
*   The flaky list (each item: test, cause, fix or explanation) is a section of `docs/test-review/README.md` (T17).

#### 2.4.8 Part B pipeline (the single impacted run)

| Step | Today | After |
| :--- | :--- | :--- |
| Spec plan §5 | commands | + "Impacted test scope": the e2e modules/areas from `e2e_areas.py modules --paths <task pointers>` and each task's own test modules; the run's test scope |
| Coding agent | (bc16) unit + `--changed --tier quick` or nothing | its own new/changed test modules (unit: `python3 -m unittest` in the suite dir; e2e: `run_tests.py --group e2e --module …`) + the unit tests of the tool it edited; never `--changed`, a tier or the full suite |
| Wave barrier | test-guard + `verify.sh` (bc16: verifier agent runs unit + `--changed --tier quick`) | test-guard + `verify.sh --scope build` (bc16: pipeline build + byte-compile the Python), no tests |
| Step 3b | gate + verifier (may rerun) | gate = `verify.sh` impacted run (unit + `--changed origin/master --tier quick`, which runs changed slow modules whole), **once**; verifier reads its log, reruns nothing |
| Rework round | barrier tests + 3b again | reworked tasks' own tests + 3b once more |
| Finalize | reuse 3b verdict when the tree is unchanged (exists) | unchanged |
| Step 5 | local re-check before a fix push | unchanged (only on a red CI) |
| CI | backstop | unchanged |

Count for one story: impacted selection runs = 1 + number of rework rounds (+1 per Step 5 fix push).

#### 2.4.9 Planner's quick-tier pre-measurement

Indicative only (the AC table is T3/T16's): the 86 quick-tier run units of `5308883`, **6 in parallel**, load average
rising from 0.5 to ≈6, after a fresh build; all passed. Sum of unit times 3,983 s (inflated by the parallel load; a
`--jobs 1` run of the quick tier is expected to take 40–60 min, plan T3/T16 for that). 26 units take under 10 s. The
slowest 20 (wall seconds):

| Run unit | s |
| :--- | ---: |
| `test_e2e_basm_frame` | 255 |
| `test_e2e_bcc64_bcc3_session` | 203 |
| `test_e2e_bcc64_blink_errors` | 198 |
| `test_e2e_basm_assert` | 197 |
| `test_e2e_basm_parse` | 188 |
| `test_e2e_bcc64_blink_link` | 180 |
| `test_e2e_bcc64_bcc_join` | 126 |
| `test_e2e_bcc64_bcc_errors` | 125 |
| `test_e2e_bcc64_bcc_parts` | 119 |
| `test_e2e_bcc64_bcc3_probe` | 108 |
| `test_e2e_bcc64_bcc_hello` | 108 |
| `test_e2e_bcc64_bcc2_hello` | 97 |
| `test_e2e_bdos_format_quick` | 90 |
| `test_e2e_bcc64_bcc3_forms` | 83 |
| `test_e2e_conditions` | 79 |
| `test_e2e_bcc64_bcc2_errors` | 76 |
| `test_e2e_basm_af_pairs` | 74 |
| `test_e2e_basm_errors` | 69 |
| `test_e2e_basm2_errors` | 67 |
| `test_e2e_bdos` | 66 |

So the quick tier itself is dominated by non-slow `bcc64` modules (BASM error/parse/frame modules and the BCC/BLINK
hello/errors/join/parts modules), several of which may meet the slow threshold when run alone (`wrong-tier` candidates
for T16, D-14). The slow modules whole are not in this table (owner rule, D-2).

#### 2.4.10 Static `MODULE_USES` cross-check (T19, A2, D-19)

A unit test that proves, for every e2e module, that what the module visibly references is covered by its own
declaration. It is a rule test (each reference covered or explicitly allowed), never a count pin, and it lives in the
unit group so a gap fails the PR.

*   **Scanned text per module**: the module file `src/tests/test_e2e_<x>.py` (and `test_bc64_smoke.py`) plus every
    `src/tests` helper it imports, transitively, through the **same import graph** `--changed` uses (rule 7, incl.
    parenthesised and multi-line imports; one parser, shared with `e2e_areas.py`, never a second one). Excluded: the
    global harness files of rule 2 (`e2e_harness.py`, `e2e_areas.py`, `__init__.py`): a change there selects every
    module anyway, and their literals are harness defaults, not what a module exercises. Only string and bytes
    constants of the parsed AST count; docstrings (first statement of module/class/function) are skipped; comments are
    not in the AST.
*   **Reference kinds and what covers each** ("selects" = the module is selected for that path by its own declaration,
    with the closures `--changed` uses, §2.4.4 rules 3–6, §2.4.5):
    *   **Source**: a literal whose last path segment is a file name ending `.b`, `.h`, `.basm`, `.sectors` or
        `.bddmanifest` that resolves to an existing repo file. Where folders are visible statically (a path literal,
        or the literal segments of a path join after the harness's source root) the exact path; a bare name is looked up
        in `SOURCE_DIRS`, the e2e test data folder and `src/` (manifests). A name that resolves to no repo file (a
        scratch name typed onto a disc, e.g. `abc.b`) is not a reference. A bare name found in several folders is
        covered when at least one candidate selects the module (the folder is not known statically). Covered when the
        path selects the module, or the path is global/NONE under rules 1–2.
    *   **Disc**: a literal whose last segment is a disc of `DISC_MANIFESTS` (`os.bdd`, `utils.bdd`, `bcc.bdd`,
        `basm.bdd`, `work.bdd`). Covered when the module declares the disc as inspected, or its manifest selects the
        module (pin), or `every`, or the disc is `os.bdd` and the module boots, or the disc carries (by its manifest) at
        least one program the module declares (the disc is the carrier of a program it runs).
    *   **Program**: (i) a disc file name `NAME.PRG` in a literal (catalog padding normalised, case ignored) mapped to its
        source stem through the manifests; (ii) a tool word: the first whitespace token of a line of a literal,
        lowercased, equal to the stem of a program some manifest puts on a disc (e.g. `basm b:hello`, `texted`).
        Covered when the program's source selects the module (stem in `programs`, or the source in its `builds`/`pins`
        closure, or `every`), or the module inspects or pins the manifest of a disc that carries that program (a
        catalog listing shows names it does not run).
*   **False positives, explicitly**: one allow list in the new test module, each entry = (module or helper file,
    exact reference) plus a non-empty reason. No wildcards, no whole-module or whole-kind skips. The test also fails on a
    stale entry (the reference is no longer extracted, or is now covered), so the list cannot rot.
*   **Failure output**: every uncovered (module, scanned file, kind, reference) at once, with the declaration kind that
    would cover it.
*   **Limits (stated in the review doc)**: the scan proves that visible references are declared (under-declaration);
    it does not prove that a declared program is really run (over-declaration such as the BLINK sample of the Codex
    3b round 1, a host `blink.py` run declared as the BC64 `blink`), nor names computed at run time. Both are the
    runtime use tracing of follow-up #323 (D-20).

---

## 3. Key Decisions & Assumptions

*   **D-1 #205 is met by master (AC 3).** PR #321 (merged at `5308883`, 2026-12-23) rewrote the count and inventory pins.
    No task redoes it; review tasks flag only a count pin #205 missed. Its "Out of scope → #319" notes (§2.4.1) are T15's
    and the disc review's input.
*   **D-2 Timing tables: the reduced version (deviates from AC 2; owner rules 2026-12-09 and #299).** Locally, at
    `--jobs 1`, same machine, `/proc/loadavg` logged, never on an "idle machine" assumption: (a) every unit module
    (`--group unit` total); (b) every quick-tier run unit (`--group e2e --tier quick` total: non-slow modules whole, slow
    modules' happy ids); before = base `5308883` (T3), after = final tree (T16); (c) every slow module a review task
    changes, run whole before and after its change by that task (allowed: the story's own changed modules run whole).
    Not local: the full-suite total and the unchanged slow modules whole: before = CI nightly per-area job durations
    (§2.4.1); after = the first master CI run after merge, whose job summaries carry the per-module table (`--timings`
    in CI, T1). The PR says which number comes from where.
*   **D-3 AC 7 (deviates):** green = PR CI (unit + happy) + local unit + `--changed origin/master --tier quick` (all
    areas for this story, so every changed slow module whole); the full suite green is observed on master after merge.
*   **D-4 AC 8 sample story (deviates, reduced demonstration):** `docs/test-review/README.md` walks #300's recorded run
    (its progress sidecar: 5 waves, verification rounds) through the old and the new pipeline and counts the impacted
    runs (old 5–8, new 1 + rework rounds); plus the count of this run's own runs after T18.
*   **D-5 Ranking.** Work is ranked by the timing table; the slowest 20 modules are all in `SLOW` (a non-slow module is
    under 120 s by definition, and every family task covers all 31 `SLOW` modules), so the family tasks T7–T11 cover the
    top 20 regardless of their order inside `SLOW`; T12/T14 rank the non-slow modules by the T3 table and §2.4.9.
*   **D-6 CI unchanged in shape.** CI keeps `unit`, `e2e-happy` and the per-area full matrix (the backstop); it only gains
    `--timings`. The area list CI gets is derived from the module selection, so a bdos library change no longer runs
    every area, but each selected area still runs whole.
*   **D-7 Sample changes (AC 6):** `src/bdos/random.b`, `src/bcc64/blink.b`, `src/tests/e2e_basm_lib.py` (§2.4.4).
*   **D-8 Coverage is kept by construction (AC 7 "no real rule loses coverage").** Every review change keeps each rule
    checked by at least one test, named in its row. Identity corpora (D3 of #106, the #107/#108 corpora, the BASM library
    modules of #119) keep every source. A "delete" needs the replacing test named; a "merge" keeps every assertion.
*   **D-9 Wall-time ceiling.** `run_session`'s wall limit = max(the call's value, the instruction budget ÷ a floor rate);
    the floor rate is one tenth of the emulator speed T13 measures on this machine (guest instructions per second,
    recorded in the review doc). Per-call `timeout=` arguments become optional; a task may drop redundant ones in files it
    owns.
*   **D-10 `@h.slow` and `BC64_E2E_SLOW` are deleted** with their tests (`SlowDecoratorTests`) and the `HAPPY` entry; the
    docs mentions go (T13 code, T17 docs). Reason: dead since the `SLOW` tier; its tests guard nothing used.
*   **D-11 The harness tests that need no build output move to a unit module** (`GoldenTests`, `DiscMasksTests`: pure
    Python on temp files) in a new `src/tests/test_harness_*.py` (not `test_e2e_*`, so it runs in the unit group).
    `CatalogTests` (reads `os.bdd`) and `ManifestHelperTests` (`planned_entries` reads the built manifest sources) need
    the build and stay in `test_e2e_harness.py`. T13 removes the `HAPPY` entries of the moved and deleted classes in the
    same change, so `test_areas` never sees a dangling id. Assertions unchanged.
*   **D-12 Part B delivery (workspace files, not a git repo).** The workspace edits are applied in place by T18, the last
    task, after the repo side exists (`scripts/verify.sh`), so the rest of **this** run keeps working: `finalize.md`,
    `pr-monitor.md`, `amend.md` are **not** edited; the shared `verify.sh` only gains a new `--scope build` value
    (backwards compatible); `grind-execute-plan` switches its barrier to `--scope build` in the same task. T18 copies
    every workspace file to the scratchpad before editing and commits one unified diff of all workspace edits to
    `docs/test-review/grind-skills.patch` for review in the PR. Codex can't write outside the repo, so T18 escalates on
    Claude tiers only.
*   **D-13 Scope cuts.** Anything a review task finds but leaves undone is a row with decision `defer` and a reason. If any
    `defer` row exists at T17, T17 files **one** follow-up issue (roadmap-issue style: Goal/Scope/Depends on/AC, listing
    the rows) unless an open issue fits, links it from the review doc and adds it to roadmap row 1.7 (owner rule #300/#318).
*   **D-14 Slow definition.** `SLOW` = modules that take 120 s or more run whole on their own (`--jobs 1`, from
    `--timings`), replacing "in a 12-job run". T16 re-derives `SLOW` from the measured times of the modules it has
    numbers for (local changed modules; others stay as they are until the CI per-module table exists).
*   **D-15 Size log skipped**: estimated code-length change of every program ≤ 2 % (estimate: 0 %, no product source
    changes).
*   **D-16 One owner per helper file** (prevents parallel edits of one file): `e2e_bcc_corpus_lib.py` T7;
    `e2e_bcc2_lib.py`, `e2e_bcc3_lib.py`, `e2e_bcc2_probe.py`, `e2e_bcc3_probe.py` T8; `e2e_basm_lib.py`,
    `test_e2e_basm_obj.py`, `test_e2e_basm_obj_addr.py`, `test_e2e_basm_parse.py` T9; `e2e_bcc3_link_lib.py`,
    `blink_tool_link.py`, `test_e2e_bcc64_blink.py`, `test_e2e_bcc64_blink_link.py` T10; `test_e2e_alloc_gap.py`,
    `test_e2e_texted.py`, `test_e2e_texted_commands.py` T14; `e2e_harness.py` T13; `e2e_areas.py` T4, then T13 (three `HAPPY` lines only), then T16, then T19 (`MODULE_USES` declarations only, A2). A
    non-owner may add new functions to a helper but never change existing ones, and an owner keeps every existing
    function's call signature working for its importers.
*   **D-17 The bcc.bdd inspectors stay in area `bdos` (A1).** `test_e2e_bcc_disc` and `test_e2e_bcc_work` keep
    `MODULE_AREA` `bdos`: what they exercise is the compiler disc, a `docs/05-bdos.md` topic (§2.4.1), and #129 placed
    them there on purpose. Both are declared as inspecting `bcc.bdd` (and `work.bdd`; `test_e2e_bcc_disc` also
    `basm.bdd`): `test_e2e_bcc_work` searches the catalog of drive A, so any file on `bcc.bdd` can move what it sees
    (conservative reading). So a `src/bcc64` tool source selects its bcc64 modules **and** these bdos modules: its
    areas are `bcc64` plus `bdos`, never the global set. Moving them to `bcc64` only to keep a test's old result would
    misfile them; the area of a test is its doc page (T4 DoD).
*   **D-18 Fixture modules keep their area (A1).** The T4 `MODULE_AREA` review does not move `test_e2e_bcos`,
    `test_e2e_return`, `test_e2e_harness`, `test_bc64_smoke`, `test_e2e_calc`, `test_e2e_rom` (existing runner and map
    tests use them as fixtures; their areas are right). A doubt about one of them is a `defer` row, not a change.
*   **D-19 Static `MODULE_USES` cross-check (A2, owner 2026-12-23).** A unit test (§2.4.10, T19) checks every e2e
    module's statically visible references (source paths/names, discs, program names and tool words, in the module and
    its transitively imported helpers) against its own declaration, through the closures `--changed` uses. False
    positives go on an explicit per-reference allow list with a reason; stale entries fail. Gaps it finds are fixed in
    `MODULE_USES` in the same task. Enforcement of "declare what a new e2e module uses" is this test plus the existing
    undeclared-module test, documented in the repo `CLAUDE.md` (T17); the workspace `coding-agent.md` (T18) gets no
    bc16-specific rule.
*   **D-20 Runtime use tracing cut to #323 (A2, owner 2026-12-23).** The harness recording the programs, discs and files
    each module really uses, checked on master CI against `MODULE_USES`, is not part of this story: follow-up issue
    #323, linked next to #322 in `docs/test-review/README.md` and roadmap row 1.7, and listed with the scope cuts.
*   **Assumption A-1**: concurrent `/grind` runs share this sandbox's home directory (the worktrees `bc16-N` live side by
    side in `/c/workspace`), so a slot directory under `~/.cache` is machine-wide for them. Not blocking: without it the
    slots still cap one run, and CI is unaffected.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Slot count | `os.cpu_count()`; env `BC16_TEST_SLOTS` overrides, `0` disables | one test process per core machine-wide | `run_tests.py` |
| Slot directory | `$XDG_CACHE_HOME/bc16-run-tests/` else `~/.cache/bc16-run-tests/`; env `BC16_TEST_SLOTS_DIR` overrides | machine-wide, outside the worktree | `run_tests.py` |
| Slot holder | each subprocess the runner starts (build, unit suite/module, e2e run unit) | simple, cannot leak (flock) | `run_tests.py` |
| `--jobs` default | CPU count (unchanged) | CI unchanged; slots do the sharing | `run_tests.py` |
| Timing file | Markdown table, rows appended as units finish, sorted slowest first at the end | readable, progress visible | `--timings FILE` |
| Review doc | `docs/test-review/README.md` + one `docs/test-review/<topic>.md` per review task | parallel tasks never share a file | docs |
| Workspace patch | `docs/test-review/grind-skills.patch` (unified diff, workspace-relative paths) | reviewable in the PR | T18 |
| Sample changes | `src/bdos/random.b`, `src/bcc64/blink.b`, `src/tests/e2e_basm_lib.py` | a bdos library, a tool, a helper | `test_areas.py`, review doc |
| Barrier scope | `verify.sh --scope build` | no tests at barriers (Part B) | workspace + `scripts/verify.sh` |
| Impacted run | `run_tests.py --group unit` then `--group e2e --changed origin/master --tier quick` | owner rule 2026-12-09 | `scripts/verify.sh` default scope |
| Wall ceiling | max(call value, budget ÷ floor rate); floor = measured speed ÷ 10 | budget is the deterministic limit | `e2e_harness.py` |
| SLOW threshold | ≥ 120 s whole, alone (`--jobs 1`) | D-14 | `e2e_areas.py` comment, G13 |
| New decision id | `G22` (next free global id; G21 is the last) | design-decisions convention | `design-decisions.md` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

**Builds (no concurrent builds in the shared worktree).** No task changes a product source, so the pipeline outputs
are built **once**: T2 ends with a fresh build (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`).
Every task that depends on T2 runs e2e modules with `--no-build` (or `python3 -m unittest` from `src/`) and never runs
the build scripts itself (`buildasm` deletes a shared staging folder, so parallel builds collide). T3 builds only inside
its own isolated checkout. If outputs are missing, return `Blocked (ENV: build outputs missing)` instead of building.
Every task: run commands in the foreground from the repo root unless stated; never `git stash`; never the full suite,
never `--tier full` of an area, never `--changed` (that is the Step 3b gate's job). Run your own new/changed test
modules: unit ones with `python3 -m unittest <module>` from the suite's directory (CLAUDE.md), e2e ones with
`python3 run_tests.py --group e2e --module <name> --no-build … < /dev/null`. Every e2e module a
task changes must pass whole before the task returns `Done`. Kill only processes you started, by PID.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `run_tests.py`: `--timings`, `--module`, CI timing capture | — | `Medium` |
| `T2` | `run_tests.py`: machine-wide test slots | `T1` | `Medium` |
| `T3` | Before measurement and review doc skeleton | `T1` | `High` |
| `T4` | `e2e_areas.py`: module-level selection, declarations, area fixes | — | `High` |
| `T5` | `run_tests.py --changed` runs the selected modules | `T2`, `T4` | `Medium` |
| `T6` | Repo `scripts/verify.sh` (build scope, impacted scope) | `T5` | `Medium` |
| `T7` | Review: BCC pass-1 corpus family | `T2` | `Medium` |
| `T8` | Review: BCC2 and BCC3 corpus family | `T2` | `Medium` |
| `T9` | Review: BASM library and object family | `T2` | `Medium` |
| `T10` | Review: BCC3 link and BLINK-on-the-BC64 family | `T2` | `Medium` |
| `T11` | Review: slow singles (bc8186 agreement, shared modules) | `T2` | `Medium` |
| `T12` | Review: non-slow bcc64 modules | `T2`, `T3` | `Medium` |
| `T13` | Harness: wall ceiling from the budget, dead `@slow`, harness unit tests | `T4`, `T7`, `T8`, `T9`, `T10`, `T11`, `T12`, `T14` | `Medium` |
| `T14` | Review: e2e modules of bdos, compiler, bcos, emulator | `T2`, `T3` | `Medium` |
| `T15` | Review: unit suites | `T3` | `Medium` |
| `T16` | After measurement, map reconciliation (SLOW, HAPPY, module set) | `T3`, `T5`, `T13`, `T15` | `High` |
| `T17` | Repo docs, review README, follow-up | `T6`, `T16`, `T19` | `Medium` |
| `T18` | Part B: workspace `/grind` edits + patch | `T6`, `T17` | `Medium` |
| `T19` | Static `MODULE_USES` cross-check (A2) | `T4` | `Medium` |

### T1 — `run_tests.py`: `--timings`, `--module`, CI timing capture

*   **Goal**: The runner can time every run unit into a table (§2.4.2) and run named e2e modules whole; CI records the
    per-module table in its job summaries.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `run_tests.py` (`build_suites`, `run_suite`, `run_e2e`, `merge_results`, `write_summary`, `main`, module
    docstring); `.github/workflows/tests.yml` (steps "Unit tests", "E2E tests (happy path)", "E2E tests");
    `src/tests/test_run_tests*.py` (patterns for injected runners).
*   **Definition of Done**:
    *   `--timings FILE` behaves as §2.4.2 for `--group unit`, `--group e2e` (every tier, `--area`, `--changed`, `--jobs`
        1 and N) and `all`; counts and the result lines are the same as without it; without it the runner's behaviour
        and output are unchanged.
    *   Unit suites run one process per module only with `--timings`; a module that fails alone fails the suite (this
        surfaces order-dependent modules).
    *   `--module NAME` as §2.4.2 (errors exit 2 with a message naming the option).
    *   `--help` and the module docstring describe both options.
    *   CI passes `--timings "$RUNNER_TEMP/timings.md"` on the unit, happy and area e2e steps; the summary gets the
        table; the golden-regeneration steps are unchanged. (With `--timings` CI's unit step runs each module alone, so it
        is green only once T15 makes every unit module pass alone; T15 runs before the push.)
*   **Tests expected**: unit (`src/tests/`, new test module or new tests): row per run unit, header fields, sorting,
    incremental append, summary append only with the env var, unit split per module only with the option, `--module`
    selection and its errors, unchanged counts. Fake runners, temp dirs; no real suite.
*   **Tests to modify**: None.

### T2 — `run_tests.py`: machine-wide test slots

*   **Goal**: Concurrent `run_tests.py` runs never run more than `N` test processes together (§2.4.3, AC 9).
*   **Depends on**: `T1` (same file).
*   **Complexity**: `Medium`: cross-process locking, must never deadlock or leak.
*   **Pointers**: `run_tests.py` (`run_suite`, `run_build`, `run_e2e`); `fcntl.flock`; Decision Lock rows "Slot …".
*   **Definition of Done**:
    *   Each subprocess the runner starts holds one slot for its lifetime; slots free on exit, crash or kill.
    *   A waiting run prints one line per run; a run with free slots prints nothing new.
    *   `BC16_TEST_SLOTS`, `BC16_TEST_SLOTS_DIR` work as locked; no `fcntl` → no semaphore.
    *   Injected fake runners (the existing unit tests) never create or lock slot files.
    *   `--jobs` default and all existing output unchanged.
    *   Last step: one fresh pipeline build of the worktree (the shared build every later task uses, §4 "Builds").
*   **Tests expected**: unit: two runs (threads or processes) with a slot count of 1 in a temp slot dir never overlap;
    a killed holder frees its slot; `0` disables; no slot dir is created by the fake-runner paths. Fast (no real suite,
    short sleeps).
*   **Tests to modify**: None.

### T3 — Before measurement and review doc skeleton

*   **Goal**: The "before" tables of D-2 (a) and (b) exist, measured on the base tree, and `docs/test-review/README.md`
    exists with the methodology.
*   **Depends on**: `T1`.
*   **Complexity**: `High`: not for the code (there is none) but for the time budget. The measurement runs 45–70 min,
    and only the `High` budget (60 min, stopped at 3×) fits it; a `Medium` agent would be stopped by liveness supervision.
*   **Pointers**: base ref `5308883` (`phases.implementation.base_refs`); `run_tests.py --timings` (T1); `gh run view
    51300736310 --json jobs` (nightly CI, §2.4.1); `/proc/loadavg`.
*   **Definition of Done**:
    *   Measured in an isolated checkout of the base commit with full history (`git worktree add --detach <scratchpad
        dir> 5308883`, removed with `git worktree remove` afterwards; not `git archive`: the `release` suite reads the
        legacy release commits from history and the table header needs `HEAD`) with T1's `run_tests.py` copied over it,
        so concurrent edits in the worktree cannot touch the measurement: (1) `python3
        run_tests.py --group unit --jobs 1 --timings …`; (2) `python3 run_tests.py --group e2e --tier quick --jobs 1
        --timings …` (it builds first; expect 40–60 min, §2.4.9). Run in the background; the task polls by waiting on the background job, not by
        sleeping in the foreground.
    *   The two tables (sorted, totals, loadavg columns, header with HEAD and CPU count) are committed as
        `docs/test-review/timings-before.md` and the README links them; while the run is going the task appends progress
        rows to that file so the work shows activity.
    *   `docs/test-review/README.md` has: purpose and categories (§2.4.6), the measurement method and which number comes
        from where (D-2, deviation text), the CI per-area durations before (§2.4.1), empty sections for the review index,
        the flaky list, the sample changes, the walkthrough, deviations and the timing "after".
    *   Any unit module that fails alone is listed in the README's flaky section (input for T15).
    *   No test or source file changed.
*   **Tests expected**: none (measurement and docs).
*   **Tests to modify**: None.

### T4 — `e2e_areas.py`: module-level selection, declarations, area fixes

*   **Goal**: A path selects only the e2e modules that exercise it (§2.4.4, §2.4.5, AC 6); areas and rules are corrected.
*   **Depends on**: `—`.
*   **Amended in**: `A1` (D-17, D-18; two more tests in `Tests to modify`).
*   **Complexity**: `High`: the selection is the safety net of every later story; a missed dependency silently skips
    tests; 116 module declarations.
*   **Pointers**: `src/tests/e2e_areas.py` (`MODULE_AREA`, `RULES`, `SLOW_PINS`, `pinned_modules`, `areas_for_path(s)`,
    `changed_areas`, `main`); every `src/tests/test_e2e_*.py` and helper (to learn what each runs, boots, inspects and
    reads); `src/*.bddmanifest`; `src/bdos/*.b|*.h|*a.basm`, `src/bcc64/*`; `src/tests/test_areas.py`.
*   **Definition of Done**:
    *   Every e2e module has a declaration (programs, discs inspected, data pins, boot flag, or "every source"); a unit
        test fails for a module without one and for a declared program/disc/pin that does not exist.
    *   The module selection implements rules 1–8 of §2.4.4 with the closure of §2.4.5 computed from the sources.
    *   A public function returns the selected modules for a list of paths; the existing area functions keep their
        names and return the areas of the selected modules; the CLI `changed` output format is unchanged; a new CLI
        `modules` prints the selected modules (JSON) for `--paths` or `--base/--head`.
    *   The helper bug of §2.4.1 is fixed (a helper selects its importers).
    *   `MODULE_AREA` reviewed: each module's area is the doc page of what it exercises; each change is a row in
        `docs/test-review/areas.md` (category `wrong-area`), which also records the before/after selection for the three
        sample changes (D-7) and the shared-library fan-out before/after.
    *   `test_e2e_bcc_disc` and `test_e2e_bcc_work` stay in area `bdos` and are declared as `bcc.bdd` inspectors (D-17);
        the fixture modules of D-18 keep their areas.
    *   `HAPPY` and `SLOW` contents are not changed here (T16); `pinned_modules` keeps its result for the existing
        `SLOW_PINS` (pins of slow modules), so `SlowTests.test_pinned_modules_from_source_and_own_test_file` stays as is.
*   **Tests expected**: unit (`test_areas.py`, new tests): the three sample changes select their expected modules and
    not the listed outsiders (membership/exclusion, no count pins); a `BDOS.SYS` closure source (e.g. `src/bdos/std.b`)
    selects booting modules but not a non-booting one; a global path selects every module; an undeclared module is
    selected by any source; a helper selects its transitive importers; closure follows `#include`, part includes and
    `#link`; the `modules` CLI.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` — the map itself (protected test path): rules and selection rewritten (AC 6).
    *   `src/tests/test_areas.py :: TriggerTests.test_shared_paths_trigger_everything` — bdos library sources
        (`src/bdos/strings.b`, `src/bdos/std.b`) no longer select every area by design (AC 6, §2.4.4 rule 3).
    *   `src/tests/test_areas.py :: TriggerTests.test_bdos_only_paths_trigger_bdos_and_compiler` — `ls.b`, `texted.b`,
        `disc.bddmanifest` select the modules that run/inspect them, not two whole areas (AC 6).
    *   `src/tests/test_areas.py :: TriggerTests.test_object_build_tooling_triggers_everything_by_an_explicit_rule` —
        `src/bdos/bdio.h`/`bdio.b` move from the ALL rule to the boot closure (AC 6); `bcl`/`blink.py`/`bof.py` stay global.
    *   `src/tests/test_areas.py :: SlowTests.test_every_pin_key_is_slow_and_every_pinned_path_exists` — data pins now
        exist for non-slow modules too (§2.4.4 rule 6); the "pinned path exists" half stays.
    *   `src/tests/test_bdos_headers.py :: BdosHeadersTests.test_header_area_rule_matches_b_rule` (A1) — "every header
        gives all `AREAS`" is wrong by design: a non-global path gives only the areas of its selected modules, and
        `assembler` has none (§2.4.4 rules 3–5, AC 6). Equality of `.h` and `.b` is not a design rule either (the `.h`
        has more consumers, §2.4.1). Keep the test's intent, a header change never runs less than its `.b`: every
        `src/bdos/*.h` selects at least the modules its `.b` selects, and a header in the `BDOS.SYS` closure selects
        every booting module.
    *   `src/tests/test_bcc64_headers.py :: Bcc64HeadersTests.test_module_changes_trigger_the_bcc64_area` (A1) — "exactly `{bcc64}`" is
        wrong by design: `bcc.bdd`/`basm.bdd` carry programs built from `src/bcc64`, so their inspectors (area `bdos`,
        D-17) are selected too (§2.4.4 rule 5, D-7). Keep the intent: every `src/bcc64/*.b|h` selects at least one
        bcc64-area module, its areas contain `bcc64`, and they are not the global set (no fan-out to `emulator`,
        `assembler`, `bcos`).

### T5 — `run_tests.py --changed` runs the selected modules

*   **Goal**: `--changed REF` runs exactly the modules T4 selects (tiers as today), so the impacted run of Part B is the
    narrow one.
*   **Depends on**: `T2` (same file), `T4`.
*   **Complexity**: `Medium`.
*   **Pointers**: `run_tests.py` (`changed_e2e_areas`, `select_e2e`, the `--changed` branch of `main`, docstring);
    `src/tests/test_run_tests_changed.py`.
*   **Definition of Done**:
    *   `--changed` selects modules through T4's function; the quick tier trims selected slow modules to happy ids unless
        pinned; "no module affected" passes without building, as today.
    *   A slow module is pinned (runs whole in quick) when its own test file, one of its data pins, or a helper it
        imports (transitively, T4's import graph) changed: a changed `e2e_bcc3_link_lib.py` runs the four link modules
        whole.
    *   A non-empty selection that the quick tier trims to no test at all is PASS with the summary "not run, the selected
        modules have no quick-tier tests (--tier full runs them)" and no build, never the "no e2e tests selected" FAIL
        (that FAIL stays for `--area` / `--module` selections).
    *   The `changed since REF: <areas>` line keeps its format; one more line gives the number of selected modules.
    *   Docstring and `--help` describe module selection.
*   **Tests expected**: unit (new tests in `test_run_tests_changed.py` or a new module): a path selects only its
    modules, not its area's other modules; helper change runs its importers (slow importers whole); pins still run a
    slow module whole; a selection trimmed to nothing passes without building.
*   **Tests to modify**:
    *   `src/tests/test_run_tests_changed.py :: QuickChangedTests.test_quick_with_changed_trims_slow_modules_of_the_affected_areas`
        — a changed `test_e2e_basm_cli.py` now selects only itself, not its area's `test_e2e_basm_workflow` (AC 6).
    *   `src/tests/test_run_tests_changed.py :: QuickChangedTests.test_changed_basm_source_pins_no_slow_module`,
        `QuickChangedTests.test_changed_pinned_source_runs_the_slow_module_whole`,
        `QuickChangedTests.test_changed_own_test_file_runs_the_slow_module_whole` — their selected sets and
        "N slow module(s)" lines follow from area-wide selection (the other slow module of the area was "left out"),
        which changes by design: only the changed/pinned module is selected (AC 6).
        (`test_every_slow_module_pinned_prints_no_left_out_line` stays valid and is not listed.)

### T6 — Repo `scripts/verify.sh`

*   **Goal**: bc16 answers the shared gate contract itself: `--scope build` = build check, the default = the impacted run,
    deterministic, with a log (Part B; the shared `verify.sh` execs it).
*   **Depends on**: `T5`.
*   **Complexity**: `Medium`: must stay compatible with the shared script's arguments, verdict line and exit codes, because
    this very run's barriers start using it as soon as it exists.
*   **Pointers**: `/c/workspace/.claude/skills/grind-execute-plan/verify.sh` (header contract, `ORIG_ARGS` exec,
    `verdict`, `env_reason`, `check_patterns`); `run_tests.py`; `.gitattributes`.
*   **Definition of Done**:
    *   Accepts every argument the shared script forwards (`--repo`, `--scope` repeatable, `--grep-file`, `--log`,
        `--step-timeout`, `--no-kill`); ends with exactly one `VERDICT:` line of the same grammar; exit codes 0/1/2/3 as
        the shared script; writes the full transcript to the log.
    *   `--scope build`: the pipeline build (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`) and a
        byte-compile of the repo's Python files; no tests. `--scope full`, `impacted` or no scope: `run_tests.py --group
        unit` then `--group e2e --changed origin/master --tier quick` (never the full suite). Any other scope value:
        those test modules (path or dotted name), each run from its suite directory (e2e through `--module`).
    *   `--grep-file` semantics equal the shared script's; missing `parsy` or a missing `origin/master` is `ENV(…)`.
    *   LF endings pinned in `.gitattributes`, executable bit set in git.
*   **Tests expected**: unit (`scripts/tests/`, release suite): argument parsing, verdict line and exit code per outcome,
    scope routing, grep-file rules, using a stubbed command (environment override) so no real build or suite runs.
*   **Tests to modify**: None.

### T7 — Review: BCC pass-1 corpus family

*   **Goal**: The BCC identity corpus runs its expensive work once where it is the same work (§2.4.6), every corpus source
    still checked (D-8).
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/e2e_bcc_corpus_lib.py` (`run_bcc`, `check_identity`, `host_tok`: one emulator session per
    corpus file); `test_e2e_bcc64_bcc_corpus_libs_1..3.py`, `..._programs_1..3.py`, `..._texted.py`; their importers
    (`e2e_bcc2_lib`, `e2e_bcc3_lib`, `e2e_bcc3_link_lib`, the bcc/bcc2/bcc3 hello/smoke/errors/forms/probe/session/join/
    parts modules) keep working.
*   **Definition of Done**:
    *   Each module reviewed against all categories; rows (with before/after whole-module times at `--jobs 1` via
        `run_tests.py --group e2e --module … --timings`) in `docs/test-review/bcc-corpus.md`.
    *   Shared work merged where it is the same (e.g. one boot/BCC session compiling several corpus files with one
        assertion per file and a per-file failure message), only where it lowers the module's time; the split into
        modules for parallelism is kept.
    *   Every module changed passes whole; every importer of the helper still imports.
*   **Tests expected**: the changed modules themselves (e2e); no new unit test needed unless a pure helper is added.
*   **Tests to modify**:
    *   `src/tests/e2e_bcc_corpus_lib.py` — `run_bcc`/`check_identity` restructured to share sessions (AC 4, D-16 owner).
    *   `src/tests/test_e2e_bcc64_bcc_corpus_libs_1.py :: BccCorpusLibs1Tests`, `..._libs_2.py :: BccCorpusLibs2Tests`,
        `..._libs_3.py :: BccCorpusLibs3Tests`, `..._programs_1.py :: BccCorpusPrograms1Tests`,
        `..._programs_2.py :: BccCorpusPrograms2Tests`, `..._programs_3.py :: BccCorpusPrograms3Tests`,
        `..._texted.py :: BccCorpusTextedTests` (all in `src/tests/test_e2e_bcc64_bcc_corpus_*.py`) — call the shared
        session (AC 4); the identity assertions per source stay (D-8). Test method names unchanged.

### T8 — Review: BCC2 and BCC3 corpus family

*   **Goal**: As T7 for the BCC2 and BCC3 identity corpora and their probe/hello helpers.
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/e2e_bcc2_lib.py`, `e2e_bcc3_lib.py`, `e2e_bcc2_probe.py`, `e2e_bcc3_probe.py`;
    `test_e2e_bcc64_bcc2_corpus_*.py`, `test_e2e_bcc64_bcc3_corpus_*.py`; importers `e2e_bcc3_link_lib.py`,
    `test_e2e_bcc64_bcc2_hello.py`, `…_bcc2_probe.py`, `…_bcc_parts.py`, `…_bcc3_hello.py`, `…_bcc3_probe.py`,
    `…_bcc3_session.py`, `test_bcc2_probe_ops.py`, `test_bcc3_probe_ops.py`.
*   **Definition of Done**: as T7, rows in `docs/test-review/bcc2-bcc3-corpus.md`; the probe helpers' existing functions
    keep working for the unit modules `test_bcc2_probe_ops.py`/`test_bcc3_probe_ops.py`.
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**:
    *   `src/tests/e2e_bcc2_lib.py`, `src/tests/e2e_bcc3_lib.py` — shared sessions (AC 4, D-16).
    *   `src/tests/e2e_bcc2_probe.py`, `src/tests/e2e_bcc3_probe.py` — only if their probe session repeats setup (AC 4).
    *   `src/tests/test_e2e_bcc64_bcc2_corpus_libs.py :: Bcc2CorpusLibsTests`, `…_bcc2_corpus_programs_1.py ::
        Bcc2CorpusPrograms1Tests`, `…_bcc2_corpus_programs_2.py :: Bcc2CorpusPrograms2Tests`, `…_bcc2_corpus_texted.py ::
        Bcc2CorpusTextedTests`, `…_bcc3_corpus_libs.py :: Bcc3CorpusLibsTests`, `…_bcc3_corpus_programs_1.py ::
        Bcc3CorpusPrograms1Tests`, `…_bcc3_corpus_programs_2.py :: Bcc3CorpusPrograms2Tests`, `…_bcc3_corpus_texted.py ::
        Bcc3CorpusTextedTests` (all `src/tests/test_e2e_bcc64_*`) — call the shared session (AC 4); per-source identity
        kept (D-8).

### T9 — Review: BASM library and object family

*   **Goal**: As T7 for BASM on the BC64: the library modules (`*a.basm`), the runtime object and the object tests.
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/e2e_basm_lib.py` (`assemble_modules`: two sessions per module, basm then basm2);
    `test_e2e_basm_lib_1..6.py`, `test_e2e_basm_obj.py` (`BasmObjMixin`, `ASM_DISK`, `MAX_INSTRUCTIONS`, `oracle`,
    `up_to_end`), `test_e2e_basm_obj_addr.py` (`oracle`, `up_to_end`), `test_e2e_basm_obj_runtime.py`,
    `test_e2e_basm_parse.py` (`ASM_DISK`, `form_line`, `BC8183_FORMS`, `decode_bai`); importers
    `test_e2e_basm_bc8186_agreement.py`, `…_disc_headers.py`, `…_frame.py`, `…_obj_fixkinds.py`, `…_obj_forms.py`,
    `…_obj_forms_all.py`, `…_parts.py`, `…_workflow.py`.
*   **Definition of Done**: as T7, rows in `docs/test-review/basm.md`; every symbol the importers use keeps working;
    every library module assembled and compared with `bc81asmc --obj` as today (D-8).
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**:
    *   `src/tests/e2e_basm_lib.py` — shared sessions (AC 4, D-16).
    *   `src/tests/test_e2e_basm_lib_1.py :: BasmLib1Tests` … `test_e2e_basm_lib_6.py :: BasmLib6Tests` (six files,
        `test_e2e_basm_lib_5.py` included although it is not slow) —
        call the shared session (AC 4).
    *   `src/tests/test_e2e_basm_obj.py :: BasmObjMixin, BasmObjTests`, `src/tests/test_e2e_basm_obj_runtime.py ::
        BasmObjRuntimeTests`, `src/tests/test_e2e_basm_obj_addr.py` (module), `src/tests/test_e2e_basm_parse.py`
        (module) — repeated sessions merged where the work is the same (AC 4); `HAPPY` ids and public helper names kept.

### T10 — Review: BCC3 link and BLINK-on-the-BC64 family

*   **Goal**: The link-on-the-BC64 tests stop regenerating inputs that other tests prove identical (§2.4.6), and repeated
    sessions are shared.
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/e2e_bcc3_link_lib.py` (one session runs `bcc3 b:<each library>` then `blink`, per program);
    `test_e2e_bcc64_bcc3_link_1..4.py`; `src/tests/blink_tool_link.py`, `test_e2e_bcc64_blink_basm.py`,
    `…_blink_basm2.py`, `…_blink_bdos.py`, `test_e2e_bcc64_blink.py`, `…_blink_link.py` (imported by `blink_tool_link`
    and `…_blink_bdos`); the BCC3 corpus identity (T8's modules) as the proof that host and BCC3 objects are equal.
*   **Definition of Done**: as T7, rows in `docs/test-review/link.md`; each link test still links the same program on the
    BC64 and compares it byte for byte with the host build and runs it where it does today; at least one test still
    compiles a program with BCC3 on the BC64 and links it with BLINK end to end (the true end-to-end path is kept, D-8).
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**:
    *   `src/tests/e2e_bcc3_link_lib.py`, `src/tests/blink_tool_link.py` — inputs from the host where proven identical,
        shared sessions (AC 4, D-8, D-16).
    *   `src/tests/test_e2e_bcc64_bcc3_link_1.py :: Bcc3Link1Tests`, `…_link_2.py :: Bcc3Link2Tests`, `…_link_3.py ::
        Bcc3Link3Tests`, `…_link_4.py :: Bcc3Link4Tests`, `src/tests/test_e2e_bcc64_blink_basm.py :: BlinkBasmTests`,
        `…_blink_basm2.py :: BlinkBasm2Tests`, `…_blink_bdos.py :: BlinkBdosTests` — follow the helper (AC 4).
    *   `src/tests/test_e2e_bcc64_blink.py`, `src/tests/test_e2e_bcc64_blink_link.py` (modules) — only shared-setup
        changes; `HAPPY` ids kept (AC 4).

### T11 — Review: slow singles (bc8186 agreement, shared modules)

*   **Goal**: The two remaining slow modules share their sessions and sample only what the host unit tests do not already
    pin (§2.4.6).
*   **Depends on**: `T2`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/test_e2e_basm_bc8186_agreement.py` (four tests, one BASM run each; `promoted_lines` = 5
    offsets × every register per form; host coverage: `src/bc81asmc/tests/bc81asmc_bc8186_tests.py`,
    `src/tests/test_basmtab.py`, `test_isa_bc8186.py`); `src/tests/test_e2e_shared_modules.py` (five tests, five
    sessions).
*   **Definition of Done**: as T7, rows in `docs/test-review/slow-singles.md`; every promoted form, every `mov pp` pair and
    both record boundaries still agree with `bc81asmc --cpu bc8186` on the BC64; the rejections still leave no `.BAI`.
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**:
    *   `src/tests/test_e2e_basm_bc8186_agreement.py :: Bc8186AgreementTests` (all four tests) — one shared BASM run,
        sample values reduced where a named host test pins the full set (AC 4, D-8).
    *   `src/tests/test_e2e_shared_modules.py :: SharedModulesTests` (all five tests) — shared sessions; the `HAPPY` id
        `test_ac1_texted_plain_includes_defines_to_object_file` kept (AC 4).

### T12 — Review: non-slow bcc64 modules

*   **Goal**: The non-slow `bcc64` modules (the largest share of the quick tier, §2.4.9) run their repeated work once.
*   **Depends on**: `T2`, `T3` (its timing table ranks the candidates).
*   **Complexity**: `Medium`.
*   **Pointers**: ranking: T3's `timings-before.md` (when present) and §2.4.9. Candidates with several tests and no shared
    setup: `test_e2e_basm2_errors.py` (`Basm2ErrorMixin`, also used by `test_e2e_basm2_order.py`),
    `test_e2e_basm_assert.py`, `test_e2e_basm_cli.py`, `test_e2e_basm_frame.py`, `test_e2e_basm_errors.py`,
    `test_e2e_basm_af_pairs.py`, `test_e2e_basm_obj_fixkinds.py`, `test_e2e_basm_obj_forms.py`,
    `test_e2e_basm_obj_forms_all.py`, `test_e2e_basm_parts.py`, `test_e2e_basm_user_errors.py`, `test_e2e_basm2_forms_generated.py`, `test_e2e_bcc64_bcc_hello.py`,
    `…_bcc2_hello.py`, `…_bcc3_hello.py`, `…_bcc2_smoke.py`, `…_bcc3_smoke.py`, `…_bcc_parts.py`, `…_blink_errors.py`,
    `…_bcc_errors.py`, `…_bcc2_errors.py`, `…_bcc3_errors.py`, `…_bcc3_session.py`, `…_bcc_join.py`,
    `…_bcc3_forms.py` (all `test_e2e_bcc64_*`; the slowest quick units of §2.4.9 outside the families). Not the files
    owned by T9 (`test_e2e_basm_lib_5.py` is T9's; `test_e2e_basm_parse.py`) or T10 (`test_e2e_bcc64_blink.py`,
    `…_blink_link.py`), and not the probe modules' helpers (T8).
*   **Definition of Done**: rows in `docs/test-review/bcc64-quick.md` for every candidate (decision + reason); repeated
    sessions with the same work merged (e.g. the error-case mixins: one BASM session for all cases of a module, each
    case still asserting its own message and line); changed modules pass whole; `HAPPY` ids kept.
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**: the candidate files listed in Pointers (`src/tests/<name>.py`), each only for shared-setup or
    one-session merges with every case kept (AC 4, D-8); not the helpers owned by other tasks (D-16).

### T13 — Harness: wall ceiling from the budget, dead `@slow`, harness unit tests

*   **Goal**: No e2e session fails on wall time while its instruction budget holds (§2.4.7, D-9, AC 5); the dead `@slow`
    mechanism is gone (D-10); the non-booting harness tests run as unit tests (D-11).
*   **Depends on**: `T4` (it owns `e2e_areas.py` before T13 edits three `HAPPY` lines), `T7`–`T12`, `T14` (they run
    e2e modules through the harness; changing it under them would skew their measurements).
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/e2e_harness.py` (`run_session`, `slow`, `SLOW_ENV`, `DEFAULT_MAX_INSTRUCTIONS`);
    `src/tests/test_e2e_harness.py`; emulator speed: one timed `run_session` of a known budget.
*   **Definition of Done**:
    *   The wall ceiling follows D-9; the measured speed and the floor rate are a constant with a comment and a row in
        `docs/test-review/harness.md`; a wall stop's error names the wall limit and the budget.
    *   `slow`, `SLOW_ENV` and their tests removed; no code references them.
    *   `GoldenTests` and `DiscMasksTests` live in a new unit module `src/tests/test_harness_*.py` with unchanged
        assertions; every test that reads a build output (`CatalogTests`, `ManifestHelperTests`, the session tests) stays
        in `test_e2e_harness.py` (D-11).
    *   The `HAPPY` entries `test_e2e_harness.GoldenTests`, `…DiscMasksTests`, `…SlowDecoratorTests` are removed in the
        same change (only those lines of `e2e_areas.py`); `test_areas` passes.
    *   `test_e2e_harness` (whole) and the new unit module pass.
*   **Tests expected**: unit: the ceiling never undercuts the call value, scales with the budget; e2e: the existing
    harness session tests.
*   **Tests to modify**:
    *   `src/tests/e2e_harness.py` — `run_session` wall ceiling, `slow` removed (AC 5, D-9, D-10).
    *   `src/tests/test_e2e_harness.py :: SlowDecoratorTests` (both tests) — deleted with the decorator (D-10).
    *   `src/tests/test_e2e_harness.py :: GoldenTests`, `DiscMasksTests` — moved to the unit module, assertions
        unchanged (D-11).
    *   `src/tests/e2e_areas.py` — only the three `HAPPY` entries of the moved/deleted harness classes (D-11; T4 is done
        before T13).

### T14 — Review: e2e modules of bdos, compiler, bcos, emulator

*   **Goal**: The non-`bcc64` e2e modules are reviewed; repeated sessions are shared, duplicates of unit tests and
    over-long cross-area tests are resolved (§2.4.6).
*   **Depends on**: `T2`, `T3` (ranking).
*   **Complexity**: `Medium`.
*   **Pointers**: ranking: T3 / §2.4.9. Candidates with several tests and no shared setup: `test_e2e_alloc_gap.py`
    (helpers imported by `compile_cycles`, `double_sided`, `texted_disc_full`, `write_error`), `test_e2e_bcos.py`,
    `test_e2e_bdos.py`, `test_e2e_bdos_fatal.py`, `test_e2e_calc.py`, `test_e2e_compile_cycles.py`,
    `test_e2e_conditions.py`, `test_e2e_double_sided.py`, `test_e2e_ftool_text.py`, `test_e2e_ls_free.py`,
    `test_e2e_rm_alloc.py`, `test_e2e_rom.py`, `test_e2e_search_path.py`, `test_e2e_texted.py`,
    `test_e2e_texted_commands.py`, `test_e2e_texted_disc_full.py`, `test_e2e_texted_flows.py`, `test_e2e_theodore.py`,
    `test_e2e_web.py`, `test_e2e_machine_profiles.py`, `test_bc64_smoke.py`; cross-area candidates (compile → assemble →
    link → disc → boot to check one rule): `test_e2e_toolchain.py`, `test_e2e_frame.py`, `test_e2e_blocks.py`,
    `test_e2e_precedence.py`, `test_e2e_div_zero.py`, `test_e2e_printf.py`, `test_e2e_stdmem.py`; the #205 notes on
    `test_e2e_bcc_disc.py` and the `ED` marker of `test_e2e_bdos` (§2.4.1). Not `test_e2e_harness.py` (T13).
*   **Definition of Done**: rows in `docs/test-review/bdos-compiler-bcos-emulator.md` for every candidate; changes as
    §2.4.6; the golden/`ED` note gets a decision (keep or defer, with reason); changed modules pass whole; `HAPPY` ids
    kept.
*   **Tests expected**: the changed modules themselves; a unit test where an e2e duplicate is replaced by one.
*   **Tests to modify**: the candidate files listed in Pointers (`src/tests/<name>.py`), each only for shared setup,
    one-session merges (every assertion kept) or deleting an e2e test whose rule a named unit test already pins (AC 1,
    AC 4, D-8); `src/tests/test_e2e_bcc_disc.py :: BccDiscStructureTests` (take the `.O`/`.H` set from the catalog, #205
    note); `src/bc64/testdata/e2e/*` goldens of a changed scenario only through `--update-golden`, reviewed by eye.

### T15 — Review: unit suites

*   **Goal**: The unit suites are reviewed for trivial, duplicate, slow-setup and order-dependent tests; every unit module
    passes alone.
*   **Depends on**: `T3` (its per-module unit run lists the modules that fail alone and the slowest ones).
*   **Complexity**: `Medium`.
*   **Pointers**: `src/bc64/tests`, `src/bc/tests`, `src/bc81asmc/tests`, `src/tests` (non-e2e; not `test_areas.py`,
    `test_run_tests*.py`: T1/T2/T4/T5), `scripts/tests`; slowest (§2.4.1): `test_bc8186_build.py`,
    `bc_string_join_tests.py` (one compiler subprocess per case and mode), `bc_cpu8186_tests.py`,
    `test_library_needs.py`, `bc81asmc_obj_tests.py`, `test_code_size.py`, `test_bcos_rom.py`; order: 
    `bc81asmc_isa_tests.py`; #205 notes: `test_library_needs.py`, `test_bdos_corpus_textlines.py`,
    `test_disc_manifest_sources.py`, `test_bdos_modules.py`.
*   **Definition of Done**:
    *   Every unit module passes alone from its suite directory (checked by a loop over all modules; the result is in the
        review file).
    *   Rows in `docs/test-review/unit.md`: the slowest unit modules (decision each), trivial/tautological tests found
        (constant equals its own literal, a method that returns N returns N, output dot counts), the #205 notes (rewrite
        the hand lists to the source of truth where cheap, else `defer`).
    *   ABI and contract constants (G1 system calls, G2 memory map, opcode tables, BOF format) are contracts, not
        tautologies: `keep (contract)`.
*   **Tests expected**: the changed modules themselves.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_isa_tests.py` — module-level import setup so it passes alone (AC 5); tests
        unchanged.
    *   Any other unit module that fails alone — import setup only (AC 5).
    *   `src/bc/tests/bc_string_join_tests.py :: StringJoinTests`, `src/tests/test_bc8186_build.py`,
        `src/bc/tests/bc_cpu8186_tests.py`, `src/tests/test_library_needs.py`, `src/bc81asmc/tests/bc81asmc_obj_tests.py`,
        `scripts/tests/test_code_size.py`, `src/tests/test_bcos_rom.py` — shared setup only (one compile per input, cached
        per class/module, in-process where the test does not test the CLI), every assertion kept (AC 4).
    *   `src/tests/test_library_needs.py`, `src/tests/test_bdos_corpus_textlines.py`,
        `src/tests/test_disc_manifest_sources.py`, `src/tests/test_bdos_modules.py` — hand lists replaced by the source
        of truth (manifests, globs, `.global` lines) (#205 notes, AC 1).
    *   Tests the review marks `delete` as trivial/tautological, each with its reason in `unit.md` (AC 1) — limited to
        tests whose assertion compares a value with its own definition or a literal copy of it and that no contract
        names.

### T16 — After measurement, map reconciliation

*   **Goal**: The "after" tables exist; `SLOW`, `HAPPY`, `SLOW_PINS` and the module set match the reviewed suite.
*   **Depends on**: `T3` (the before tables it compares against), `T5`, `T13`, `T15` (T13 waits for every e2e review
    task).
*   **Complexity**: `High`: the map edits decide what later stories run, and the after measurement needs the 60-min
    budget (as T3).
*   **Pointers**: every `docs/test-review/*.md` (requests in rows); `src/tests/e2e_areas.py`; `run_tests.py --timings`.
*   **Definition of Done**:
    *   Applied every row request: module deletions/merges (with their map entries and declarations), `HAPPY` removals
        and additions (each `HAPPY` id is a main flow; at least one per area), `SLOW` by D-14, declarations updated
        where a module's runs changed.
    *   After tables in the worktree: `run_tests.py --group unit --jobs 1 --timings` and `--group e2e --tier quick
        --jobs 1 --timings` → `docs/test-review/timings-after.md` (same format as before); the before/after comparison
        per module in the README.
    *   `test_areas.py` passes; the happy tier passes.
*   **Tests expected**: existing map tests; the happy tier (`run_tests.py --group e2e --tier happy`).
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` — `SLOW`, `HAPPY`, `SLOW_PINS`, map entries (AC 1 reclassify rows, D-14).
    *   E2E module files a review row marks `delete` or `merge` (only those, from `src/tests/test_e2e_*.py`) — deleted
        or merged as the row says (AC 1).

### T17 — Repo docs, review README, follow-up

*   **Goal**: The repo documents the new selection, the single impacted run, the slots and the timing option; the review
    README is complete (AC 1, 2, 5, 6, 8, 9).
*   **Depends on**: `T6`, `T16`, `T19` (A2: documents its check and its limits).
*   **Amended in**: `A2` (D-19, D-20: #323 links, the declaration rule, the cross-check in the docs).
*   **Complexity**: `Medium`.
*   **Pointers**: `CLAUDE.md` (Tests paragraph: "The full run is the check before pushing a PR (also for /grind, at
    finalize)" is stale), `README.md` "Testing" (tiers, triggers table → module selection, development loop), 
    `docs/specs/memory/design-decisions.md` (G11 order/isolation, G13, new G22), `docs/specs/plans/TEMPLATE.md` §5,
    `docs/01-emulator.md` and `src/bc64/CLAUDE.md` (`@h.slow`), `docs/test-review/README.md`,
    `docs/analysis/08-roadmap.md` row 1.7.
*   **Definition of Done**:
    *   `CLAUDE.md`: the development loop and the `/grind` loop (own modules → one impacted run → CI), `--timings`,
        `--module`, test slots and their env vars, `scripts/verify.sh`; no "full run before the PR" left.
    *   README "Testing": module-level triggers (rules of §2.4.4 in words), the dev loop, slots; G13 updated, G22 added
        (single impacted run per delivery, slots, verify.sh scopes, timing capture); G11 gains "every module passes
        alone".
    *   `TEMPLATE.md` §5 has an "Impacted test scope" part (areas and modules from `e2e_areas.py modules --paths`, the
        tasks' own modules) that the planner fills.
    *   `docs/test-review/README.md`: review index (links to every topic file), before/after timing comparison and
        totals with the D-2 provenance, the flaky list (§2.4.7, each item fixed or explained), the three sample changes
        before/after (D-7), the #300 walkthrough (D-4), the deviations D-2, D-3, D-4, D-1. The scope-cut section lists #323 (runtime use tracing, D-20) beside #322:
        both linked, #323 with one line on what it adds over the static cross-check (§2.4.10 limits).
    *   `CLAUDE.md` Tests paragraph: a new or changed e2e module updates its `MODULE_USES` declaration (programs run,
        discs inspected, data pins, builds, boot flag); the undeclared-module test and the static cross-check of T19
        (`test_module_uses_scan`, with its allow list) fail the unit group otherwise. README "Testing" names the
        cross-check in one sentence.
    *   D-13: if any row is `defer`, one follow-up issue filed (`gh issue create`; or an existing issue named), linked,
        roadmap row 1.7 updated; else the README says no scope was cut. Roadmap row 1.7 names #323 next to #322
        (D-20), in the same "deferred rows of the #319 test review" wording.
    *   No test pins docs text (owner rule).
*   **Tests expected**: none (docs).
*   **Tests to modify**: None.

### T18 — Part B: workspace `/grind` edits + patch

*   **Goal**: The `/grind` skill, its agents and `create-spec-plan` describe and run the single impacted-areas run
    (§2.4.8, AC 8), without breaking this run (D-12).
*   **Depends on**: `T6`, `T17`.
*   **Complexity**: `Medium`.
*   **Pointers**: `/c/workspace/.claude/skills/grind/SKILL.md` (Rules "Impacted areas, never the full suite", Step 3b
    items 2–3), `skills/grind-execute-plan/SKILL.md` (barrier part 2, `--scope` text), `skills/grind-execute-plan/verify.sh`
    (`--scope` handling in `verify_node`/`verify_dotnet`), `agents/coding-agent.md` (step 3 "do not build or test"),
    `agents/verifier.md` (review mode inputs), `skills/create-spec-plan/SKILL.md` (task breakdown, project facts),
    `skills/grind-setup/assets/plan-TEMPLATE.md` §5, `skills/grind/codex-review.md` / `codex-plan-review.md` /
    `skills/grind-execute-plan/codex-task.md` (consistency only).
*   **Definition of Done**:
    *   Before any edit, every file above is copied to the scratchpad; after the edits a unified diff of all of them
        (workspace-relative paths) is committed as `docs/test-review/grind-skills.patch`.
    *   Shared `verify.sh`: `--scope build` = install + build + lint/grep, no tests, for node and .NET; all other values
        unchanged; exec of a repo `scripts/verify.sh` unchanged.
    *   `grind-execute-plan`: barrier part 2 = `verify.sh --scope build`; the coding-agent prompt names the task's own
        test modules; rework re-dispatch runs the reworked tasks' tests.
    *   `coding-agent.md`: repos whose `CLAUDE.md` gives per-module test commands (bc16) run exactly the task's
        new/changed test modules plus the unit tests of the edited tool, never a tier, `--changed` or the full suite;
        other repos keep "do not build or test".
    *   `verifier.md` review mode: reads the Step 3b gate log; reruns nothing.
    *   `grind/SKILL.md`: the Rules paragraph describes the single impacted run (§2.4.8 table in words) and the count
        1 + rework rounds; Step 3b says the gate run is the only one and the verifier reads its log.
    *   `create-spec-plan/SKILL.md` and `plan-TEMPLATE.md` §5: the plan lists the impacted test scope (areas/modules from
        the task pointers via the repo's selection, bc16: `e2e_areas.py modules --paths`) and each task's own test
        modules.
    *   `finalize.md`, `pr-monitor.md`, `amend.md` untouched (D-12); each edited file still reads as a coherent whole.
    *   The walkthrough count of this run's own impacted runs (D-4) is added to `docs/test-review/README.md`.
*   **Tests expected**: `bash -n` on the edited `verify.sh`; a dry `verify.sh --repo <bc16> --scope build` (execs the repo
    script) and `--scope build` on a scratch node or .NET fixture is not required (no network); the repo's
    `scripts/tests` still pass.
*   **Tests to modify**: None.

### T19 — Static `MODULE_USES` cross-check (A2)

*   **Goal**: A unit test fails the PR whenever an e2e module visibly references a source, disc or program that its
    `MODULE_USES` declaration does not cover (§2.4.10, D-19); the gaps it finds today are fixed.
*   **Depends on**: `T4` (the declarations, the closures, the shared import parser incl. parenthesised imports). Not on
    `T5`: the check uses only `e2e_areas.py`, never `run_tests.py`; T5's quick-tier use of data pins consumes the same
    declarations, so the two stay consistent without ordering. T16's `SLOW`/`HAPPY`/`SLOW_PINS` reconciliation is done
    and is kept.
*   **Amended in**: `A2` (new task).
*   **Complexity**: `Medium`: a bounded static scan over the reused selection pieces; mistakes show as test failures,
    not as silent skips.
*   **Pointers**: `src/tests/test_module_uses_scan.py` (new); `src/tests/e2e_areas.py` (`MODULE_USES`, `_uses`,
    `DISC_MANIFESTS`, `PROGRAM_DIRS`, `SOURCE_DIRS`, `program_source`, `disc_sources`, `source_closure`, the import
    graph behind `importers`, the per-path selection behind `_declared_selects`); `src/tests/test_e2e_*.py` and their
    helpers (e.g. `test_e2e_bcc64_bcc_smoke.py`, `test_e2e_bcc64_bcc3_smoke.py`, `test_e2e_web.py`,
    `test_e2e_basm_workflow.py`, `test_e2e_compile_cycles.py`); `src/*.bddmanifest`; `docs/test-review/areas.md`;
    Codex 3b round 1 findings (owner evidence: helloworld smoke, web disc catalogs, parenthesised imports, BLINK sample).
*   **Definition of Done**:
    *   A new unit module in `src/tests` (picked up by `run_tests.py --group unit`, not an e2e module) scans every e2e
        module as §2.4.10 defines (scanned files, the three reference kinds, their coverage rules) and fails listing
        every uncovered reference; it reuses `e2e_areas.py`'s import graph, closures and per-path selection (a small
        public function may be added there for "does this path select this module by its declaration"), never a copy.
    *   Allow list: explicit (file, reference, reason) entries, no wildcards or module/kind skips; a stale entry fails.
    *   The real check passes on the final tree: every gap it found is fixed in `MODULE_USES` with the declaration kind
        that matches what the module does (runs → `programs`, reads as input → `pins`, builds → `builds`, inspects a
        catalog/structure → `discs` or a manifest pin), or is an allow-list entry with a reason. Each fix and each
        allow entry is a row in `docs/test-review/areas.md` (category `declaration-gap` / `scan-allow`).
    *   Scanner tests on small fixture trees (temp dir, as the helper-graph tests do) show: an uncovered source literal
        is reported; one covered by a program closure, `builds`, pins or `every` is not; a scratch name with no repo
        file and a docstring are ignored; the `os.bdd` boot and carrier-disc rules; a `.PRG` name and a tool word map to
        their stem; a reference in a helper imported through a parenthesised import counts for the importer; a stale
        allow entry fails. Two fixtures reproduce the owner's evidence against the pre-fix declarations: a smoke module
        reading `helloworld.b` while declaring only `bcc`, and a module naming `bcc.bdd` that neither inspects it nor
        runs a program on it — both reported.
    *   Only `MODULE_USES` declarations (and an optional new public function) change in `e2e_areas.py`; `SLOW`, `HAPPY`,
        `SLOW_PINS`, `MODULE_AREA` and the rules stay as T16/T4 left them. No count pins, no test reads docs text.
    *   Runs: the new module and `test_areas.py` (`python3 -m unittest` from `src/tests`), `test_bdos_headers`,
        `test_bcc64_headers`; no e2e run (declarations change selection, not test behaviour); no build.
*   **Tests expected**: unit, `src/tests/test_module_uses_scan.py` (new): the fixture-tree scanner tests above and
    the real check over every e2e module (a rule test, no counts).
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` — `MODULE_USES` declaration gaps the scan finds (protected test path; D-19, owner A2).
    *   Every other existing test stays untouched (the new test is additive). If a declaration fix flips an existing
        sample membership/exclusion test in `test_areas.py`, return an amendment request; do not edit that test.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (or let `run_tests.py` build).
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`: all green; every unit module passes alone (T15 loop);
    it includes the static `MODULE_USES` cross-check `test_module_uses_scan` (T19).
*   **e2e (the impacted run, once, Step 3b)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick <
    /dev/null`. For this story every module is selected (`run_tests.py`, `e2e_areas.py`, `e2e_harness.py`, `tests.yml`
    change), so it is the quick tier of every area, plus every changed slow module whole (own test file changed = pinned).
    Never the full suite, never `--tier full` (D-2, D-3).
*   **Impacted test scope (Part B, dog-food)**: areas: all six. Modules run whole: every e2e module a task changed
    (T7–T14, T16) and `test_e2e_harness`; unit: all.
*   **Observable behaviour**:
    *   `python3 src/tests/e2e_areas.py modules --paths src/bdos/random.b` (and `src/bcc64/blink.b`,
        `src/tests/e2e_basm_lib.py`) prints the narrow sets of §2.4.4; `changed --base origin/master --head HEAD` still
        prints a JSON area list.
    *   Two `run_tests.py --group e2e --tier happy --no-build` runs started together with `BC16_TEST_SLOTS=2`: never more
        than 2 test processes at once (watch `ps`), one prints the waiting line.
    *   `docs/test-review/` holds the review table, timings before/after, flaky list, samples, walkthrough, deviations;
        `docs/test-review/grind-skills.patch` holds the workspace diff.
    *   PR body: links the review doc, flags D-2, D-3, D-4 as deviations ("deviates from AC 2/7/8"), states D-1 (#205 met
        by master), and links the follow-up issue if D-13 filed one (#322) and the runtime-tracing follow-up #323 (D-20).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story |
| Evidence sources are reproducible (exact repo file path/symbol) | Yes | §2.4.1 facts checked on `5308883` (files, symbols, CI run id, planner commands) |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 is not blocking (fallback stated); the AC deviations are owner-ruled (#299), no OQ |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | shared files sequenced (T1→T2→T5 on `run_tests.py`; T4→T16→T19 on `e2e_areas.py`); helpers have one owner (D-16) |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | No toggle, no infra |

**Self-review note**: The plan rests on facts checked on `5308883` (§2.4.1) and on two planner pre-measurements (unit modules serially; quick-tier units 6 in parallel), not on the AC tables, which T3/T16 produce. Uncertain: how much each family saves (the review tasks measure it, and a change that does not lower a module's time is not made); whether the per-module declarations of T4 miss a dependency (the conservative default and CI's full-area backstop limit the damage, and the three sample changes plus closure tests pin the rules). Extra care: T4 is the safety net of every later story; T6 is used by this run's own barriers as soon as it exists, so its contract must match the shared `verify.sh`; T18 edits files this run still reads, so `finalize.md`/`pr-monitor.md`/`amend.md` stay untouched; every file under `tests/` (incl. `e2e_areas.py`, `e2e_harness.py`, the helpers) is protected, hence the per-file owners of D-16. The AC deviations (AC 2, 7, 8) follow owner ruling #299 and are flagged for the PR.
Cross-family review: 9 accepted, 0 rejected.
A1: two test-conflicts accepted (AC 6 changes what they assert); every other reader of the real map checked (§2.4.1), D-18 keeps the fixture modules' areas so no further conflict is expected.
A2: two owner requests accepted. T19 is additive (new unit module; only `MODULE_USES` declarations change), depends on T4 only (not T5: no `run_tests.py` use), keeps T16's reconciliation; its extraction and coverage rules are fixed in §2.4.10 so the agent does not invent them, false positives go through an explicit allow list. Its stated limit (over-declaration, computed names) is exactly #323's scope (D-20). T17 amended for #323 and the declaration rule; T18 unchanged (the rule is bc16-specific, so it lives in the repo `CLAUDE.md`, not in the workspace `coding-agent.md`).

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A0 | — | — | Initial plan |
| A1 | T4 test-conflict: `test_bdos_headers.py::BdosHeadersTests.test_header_area_rule_matches_b_rule` | Accepted: rules 3–5 / AC 6 deliberately end "a bdos header gives all areas"; `.h` = `.b` is not a design rule (headers have more consumers) | T4 `Tests to modify` + rewrite intent (header ⊇ its `.b`; closure header → every booting module); §2.3 row; §2.4.1 fact |
| A1 | T4 test-conflict: `test_bcc64_headers.py::Bcc64HeadersTests.test_module_changes_trigger_the_bcc64_area` | Accepted: rule 5 / D-7 select the `bcc.bdd` inspectors (area `bdos`) for `src/bcc64` sources; decided to keep their area `bdos` (doc page `05-bdos.md`, #129), not to move them to `bcc64` | D-17, D-18 (fixture modules keep their area); T4 DoD + `Tests to modify` (areas ⊇ `bcc64`, never global); §2.4.1 grep of every real-map reader (no further protected test conflicts: T5 already lists the `--changed` tests) |
| A2 | owner missing-task: static cross-check of every e2e module's references against `MODULE_USES`, gaps fixed in the same task (evidence: Codex 3b round 1, 4 declaration gaps) | Accepted (owner decision; feasible: string/bytes constants of the module and its imported helpers, mapped through the existing closures). The BLINK over-selection is not detectable by a coverage check, stated as a limit and left to #323 | New T19 (Depends on T4); §2.4.10; D-19; §2.3 row; D-16 owner list; §5 unit line; T17 depends on T19 |
| A2 | owner: runtime use tracing cut to #323; T17 links #323 next to #322 in `docs/test-review/README.md` and roadmap row 1.7 | Accepted (owner scope decision) | D-20; T17 DoD (#323 links, scope-cut list, `CLAUDE.md` declaration rule) and `Amended in: A2`; §2.3 roadmap row; §5 PR body line; T18 unchanged |
