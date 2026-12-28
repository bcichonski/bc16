# Test suite review (#319)

This folder holds the review of every test suite of bc16 (issue #319, Part A) and the timings that ranked the work.

*   [timings-before.md](timings-before.md): the "before" tables, measured on the base commit `5308883` (2026-12-23,
    load 1.0 to 3.5): unit 179.0 s (142 modules, one fails alone), e2e quick tier 2145.3 s (86 run units + build, all
    pass).
*   [timings-after.md](timings-after.md): the "after" tables, measured on the final tree (T16): unit 170.8 s (146 modules, all pass), e2e quick tier 2115.1 s (87 run units + build, all pass). The comparison is under [Timing after](#timing-after).
*   One file per review task, `<topic>.md` (listed in the review index below).

## Reading the historical timings

The tables preserve the module names measured in #319. #301 retired the separate experiment A build
and its measurement tests. Current coverage uses `bc_target8186_tests`, `test_xsxi_abi` and
`test_e2e_bc8186_exec` on the normal build. The old timings do not apply to these modules.

## Purpose

The suite had grown bigger and slower than what it protects, and the e2e selection mapped a change to whole areas. The
review checks every unit and e2e module for tests that cost time and protect nothing, and acts on what it finds. The
timing tables rank the work: the slowest modules are reviewed first.

## Categories and decisions

Every flagged test or module gets one row in the file of the task that reviewed it.

| Category | Meaning |
| :--- | :--- |
| `trivial` | the test checks nothing that can break, or nothing real |
| `repeated-setup` | the same expensive setup (a build, an emulator session, a compile on the BC64) runs again in several tests |
| `duplicate` | another test already checks the same rule |
| `flaky` | the result depends on load, order or timing |
| `cross-area` | one long test crosses several areas when lower-level tests would prove its point |
| `wrong-area` | the module sits in an area that is not the doc page of what it exercises |
| `wrong-tier` | the module is in the wrong tier (`SLOW`, `HAPPY`) |

Decisions: `delete`, `merge`, `rewrite`, `reclassify`, `keep (reason)`, `defer (reason)`.

Row format: `path :: Class.test` (or the module), category, decision, one-line reason; for a changed slow module also
its wall time before and after the change (`--jobs 1`, with the load average). A module or test that was reviewed and
needs nothing gets no row: **unlisted = reviewed, keep**. Expected-failure or pinned-bug tests are listed as such and
never counted as passing.

Coverage is kept by construction: every review change keeps each rule checked by at least one test, named in its row.
A `delete` names the test that replaces it; a `merge` keeps every assertion. Identity corpora keep every source.

## Measurement method

All local timings use `run_tests.py --timings FILE` (one process per run unit, wall seconds, the 1-minute
`/proc/loadavg` at the start and end of each unit). The local runs use `--jobs 1` on the same machine (12 CPUs). The
machine is shared with other sessions, so the load is **logged, never assumed idle**: read each time next to its load
columns.

The "before" runs were taken in a detached `git worktree` of `5308883` (full history, so the `release` suite can read
the legacy release commits and the header shows the commit), with the T1 `run_tests.py` copied over it, so concurrent
edits in the story worktree could not change the measured code. The quick-tier run built the pipeline outputs first,
inside that checkout.

### Which number comes from where (deviation from AC 2)

The issue asks for a full-suite timing table before and after. Owner rules (2026-12-09, #299) forbid running the full
suite locally, so the tables are reduced (plan D-2):

| Table | Before | After |
| :--- | :--- | :--- |
| (a) every unit module (`--group unit --jobs 1`) | local, base `5308883` ([timings-before.md](timings-before.md)) | local, final tree (T16) |
| (b) every quick-tier run unit (`--group e2e --tier quick --jobs 1`: non-slow modules whole, slow modules' happy ids) | local, base `5308883` ([timings-before.md](timings-before.md)) | local, final tree (T16) |
| (c) each slow module a review task changes, whole | local, by that task before its change | local, by that task after its change |
| full suite, and the unchanged slow modules whole | CI nightly per-area job durations (below) | the first master CI run after the merge (its job summaries carry the per-module table, `--timings` in CI) |

### CI per-area durations before

Nightly run [51300736310](https://github.com/bcichonski/bc16/actions/runs/51300736310) (2026-12-23 09:42Z, commit
`16fdcb0`, five commits before the base `5308883`: #300 and #205; `ubuntu-latest`, `--jobs` = runner CPUs). Durations
are the job wall times from the GitHub API (`gh run view 51300736310 --json jobs`).

| Job | Wall time |
| :--- | ---: |
| `unit (3.14)` | 4m47s |
| `e2e (bcc64)` | 47m41s |
| `e2e (bdos)` | 3m31s |
| `e2e (compiler)` | 1m02s |
| `e2e (emulator)` | 0m46s |
| `e2e (bcos)` | 0m40s |

`bcc64` is about 90 % of the e2e time. The CI logs of that run have no per-module times (`run_e2e` merged the output).

## Review index

| File | Topic | Task |
| :--- | :--- | :--- |
| [timings-before.md](timings-before.md), [timings-after.md](timings-after.md) | the ranked timing tables (a) unit modules, (b) quick-tier run units | T3, T16 |
| [areas.md](areas.md) | area map, module-level selection, the three sample changes, shared-library fan-out | T4 |
| [bcc-corpus.md](bcc-corpus.md) | BCC pass-1 corpus family | T7 |
| [bcc2-bcc3-corpus.md](bcc2-bcc3-corpus.md) | BCC2 and BCC3 corpus family | T8 |
| [basm.md](basm.md) | BASM library and object family | T9 |
| [link.md](link.md) | BCC3 link and BLINK-on-the-BC64 family (four modules, 2467 to 485 s) | T10 |
| [slow-singles.md](slow-singles.md) | slow singles: bc8186 agreement (600 to 342 s), shared modules | T11 |
| [bcc64-quick.md](bcc64-quick.md) | non-slow bcc64 modules | T12 |
| [harness.md](harness.md) | the e2e harness: wall ceiling from the instruction budget, dead `@slow`, harness unit tests | T13 |
| [bdos-compiler-bcos-emulator.md](bdos-compiler-bcos-emulator.md) | e2e modules of bdos, compiler, bcos, emulator | T14 |
| [unit.md](unit.md) | unit suites | T15 |

Map changes of the review are in "Map reconciliation (T16)" under [Timing after](#timing-after).

### Scope cut (D-13)

Rows with decision `defer` exist (the hand lists, the repeated-setup rows whose cost is the thing under test, the golden
marker note and the `test_e2e_shared_modules` fixture). They are filed as one follow-up issue,
[#322](https://github.com/bcichonski/bc16/issues/322) ("Follow-up of #319"), and listed in roadmap row 1.7
(`docs/analysis/08-roadmap.md`).

The runtime trace of uses (D-20, owner 2026-12-23) is a second scope cut: the harness would record the programs, discs
and files each e2e module really touches and master CI would check them against `MODULE_USES`. It is
[#323](https://github.com/bcichonski/bc16/issues/323), listed next to #322 in roadmap row 1.7. The static scan
(`src/tests/test_module_uses_scan.py`, T19, D-19) is the part delivered here: its gaps and its allow list are in
[areas.md](areas.md#static-module_uses-cross-check-t19-d-19).

### Rework round 1 (Codex review of Step 3b round 1)

Fixes that changed the rows of this review: T4 (areas.md: import detection by `ast`, `helloworld.b` pins, web
manifests, host blink of `test_e2e_basm_workflow`), T5 (data pins pin slow modules; global helpers do not pin), T6
(`verify.sh` Python check covers tracked and untracked files), T11 (slow-singles.md: the host test of the bc8186
agreement pins `+0x00` / `+0x2a` for every register and pair), T12 (bcc64-quick.md: the `basm_obj` row corrected, one
session each, keep).

### Rework round 2 (Codex review of Step 3b round 2)

Fixes that changed the rows or the text of this review: T2 (the test slots fail clearly with a `SlotError` on an unusable
directory, only a `BlockingIOError` is contention, the lock descriptor is passed to the child with `pass_fds`), T4
(areas.md sample counts: `random.b` 28, `random.h` 56, `stdmem.b` 32, `stdmema.basm` 30), T5 (a selection trimmed to
nothing passes without building for `--tier quick` only), T6 (unique default log names), T11 (the agreement test comment
names the host test), T14 (`BdosShellTests.test_cp_then_cat_shows_same_text` and `bdos_cp.in.txt` are kept: the row is
`keep`, nothing was deleted), T19 (the scan rebuilds literal path joins; a `utils.bdd` manifest pin for the two BASM
workflow modules).

## Flaky tests

Each item: test, cause, fix or explanation.

*   `src/bc81asmc/tests/bc81asmc_isa_tests.py` (whole module): fails when run alone (`ModuleNotFoundError: No module
    named 'bc818x_isa'`; row `FAIL` in table (a) of [timings-before.md](timings-before.md)). It passes in `discover` only
    because an earlier module puts `src/` on `sys.path`. Order-dependent; to be fixed by T15 (the module sets up its own
    import path). Fixed by T15: the module appends `src/` to `sys.path` itself and passes alone and in `discover`
    (row `before FAIL` in table (a) of [timings-after.md](timings-after.md)).
*   One failure in the emulator suite of `python3 run_tests.py --group unit`, seen by four tasks (T6, T10, T13, T15), one
    each, while two to nine agents edited the tree and loaded the machine. Every rerun passed, and T16's two unit runs
    on a quiet tree passed (table (a), 146 modules, all PASS). **Unexplained, not reproduced, not fixed.** The failing
    test id was never captured, so there is no cause to name; the most likely reason is a run during a parallel edit
    of a source the suite reads. If it comes back, run `--group unit --timings FILE` and keep the log of the failing run.
*   The wall limit of `run_session` (a slow machine stopped a session whose instruction budget was fine): the
    wall ceiling now derives from the instruction budget at a floor rate of 40 000 instructions per second, never
    below the call's own value, and the error says which limit stopped the run ([harness.md](harness.md), T13).
    Fixed by construction.

## Sample changes

Selection of three changed paths, before (area selection of `5308883`: every module of the selected areas) and after
(module selection, T4). The same table with the reasons per path is in [areas.md](areas.md#sample-changes-d-7-before-and-after);
unit tests pin membership and exclusion, not counts.

| Changed path | What it is | Before: areas / modules | After: areas / modules |
| :--- | :--- | :--- | :--- |
| `src/bdos/random.b` | a bdos library that is not in `BDOS.SYS` | all six / 116 | bcc64, bdos, compiler / 28 |
| `src/bcc64/blink.b` | a BC64 tool | bcc64 / 68 | bcc64, bdos, compiler / 14 |
| `src/tests/e2e_basm_lib.py` | a test helper | none / 0 (the helper bug: a changed helper selected nothing) | bcc64 / 7 |

Not selected after: for `random.b`, `test_e2e_bcos`, `test_e2e_basm_lib_1`, `test_e2e_bdos`; for `blink.b`, the BCC
corpus, the other BASM modules and the bdos shell modules; for the helper, everything except the `test_e2e_basm_lib_*`
modules and `test_e2e_basm_disc_headers`. CI keeps running each selected area whole (D-6), so its job list shrinks
less than the module list.

## Walkthrough: one story through the old and the new pipeline

#300 (BASM for the bc8186) is the recorded story: its progress sidecar (`docs/specs/plans/300-*.progress.md`) lists every
verification run. Each verification run in the old pipeline was the unit group plus `--changed origin/master --tier
quick` (every area a change reached, so a bdos or compiler change ran the chain-reaction set), run at each wave barrier
and again by the verifier and the finalize gate when rework came.

| | Old pipeline (recorded in the sidecar) | New pipeline (this story) |
| :--- | :--- | :--- |
| Wave barriers | six wave runs (`wave1` to `wave6`): `wave1` to `wave4` run by the verifier, `wave5` unit only (docs), `wave6` unit + scripts (docs and csv); the sidecar does not record `--changed quick` for each | build check only (`verify.sh --scope build`), no tests |
| Rework rounds | two rounds, each with a `waveA` and a `waveB` run recorded (`r1` waveA, waveB; `r2` waveA, waveB); the sidecar notes 7 `waveA` and 3 `waveB` passes across tasks, mostly unit only, one `waveB` (T2 `r2`) build + unit + modules + quick | one impacted run per round (`verify.sh`, step 3b) |
| Final gate | unit + `--changed` once more at finalize | the single impacted run is that gate |
| Impacted runs | 10 recorded runs (6 wave + 4 rework: `r1` waveA and waveB, `r2` waveA and waveB), not all of them with `--changed` quick; the plan text counted 5 to 8 by the wave-level runs | 1 + 2 rework rounds = 3 |
| Selection per run | every module of the reached areas where `--changed` ran (a bdos library change: all 116 modules) | the modules that run, build or inspect the changed path (a `random.b` change: 28) |

So the same story needs 3 impacted runs where the sidecar records 10 runs, and each run is smaller. The coding agents run only their
own modules (`run_tests.py --group e2e --module NAME`, see the note below), never `--changed`, a tier or
the full suite. This run's own count: the waves before T18 ran under the old barrier (unit + `--changed` per wave); from T18 on the
barrier is `verify.sh --scope build` and the run has one impacted run in Step 3b, before the review (the final gate
reuses its verdict when the tree is unchanged). A rework round runs only the reworked tasks' own test modules and then
Step 3b once more. Count for this run so far: Step 3b impacted runs = 2 (round 1: the Codex review found 14 CODE findings; round 2: 18 CODE findings). Each rework round ran only the reworked tasks' own test modules, then Step 3b again; the wave barriers ran `test-guard` and `--scope build` only. Round 3 is next: its result is to be added at delivery.

Note on `--module`: `run_tests.py --module X` without `--group` also runs the unit group (reported by T9, T10, T12). Use
`--group e2e --module X`.

## Deviations

*   AC 1, 2 (timing tables, D-2): reduced as described under "Which number comes from where". Locally: (a) every unit
    module, (b) every quick-tier run unit, (c) each slow module a review task changed, whole, before and after. Not
    local (owner rules 2026-12-09 and #299: no full suite): the full-suite total and the unchanged slow modules whole.
    Before: the CI nightly per-area job durations of run 51300736310; after: the first master CI run after the merge,
    whose job summaries carry the per-module table (`--timings` in CI).
*   AC 7 (D-3): "green" = PR CI (unit + happy) + local unit + `--changed origin/master --tier quick` with every changed
    slow module whole. The full suite is observed green on master after the merge, not before.
*   AC 8 (D-4): the sample story is a reduced demonstration: #300's recorded run walked through the old and the new
    pipeline (see the walkthrough above), not a second story run end to end.
*   AC 3 (D-1): #205 (count and inventory pins) was met by master before this story (PR #321, merged at `5308883`); no
    task redid it. Review tasks were to flag only a count pin #205 missed.
*   D-14: `test_e2e_shared_modules` stays in `SLOW` although it takes 72.9 s (under 120 s), because three protected tests
    use it as the slow-module-with-a-happy-id fixture; deferred to [#322](https://github.com/bcichonski/bc16/issues/322).

## Timing after

The "after" tables are in [timings-after.md](timings-after.md) (T16: final tree, `--jobs 1`, same machine, load
logged next to every number; the load was lower than in the before runs, about 1 against 1 to 3.5, so read small
differences as noise).

| Run | Before (`5308883`) | After (final tree) |
| :--- | ---: | ---: |
| (a) `--group unit --jobs 1`, total wall | 179.0 s, 142 modules, 1 FAIL (`bc81asmc_isa_tests` alone) | 170.8 s, 146 modules, all PASS |
| (b) `--group e2e --tier quick --jobs 1`, total wall (incl. build) | 2145.3 s, 86 run units, 270 tests | 2115.1 s, 87 run units, 245 tests |
| (b) with the final `SLOW` (derived, `test_e2e_basm_frame` left out) | | 1985.0 s |

The four new unit modules are the story's own (`test_harness_unit`, `test_run_tests_slots`, `test_run_tests_timings`,
`scripts/tests/test_verify_sh`). In (b), `test_e2e_bcc64_bcc3_link_4` is a new run unit (82.1 s): it left `SLOW`, so
the quick tier now runs it whole. Without it the same 86 units took 2033.0 s after, against 2145.3 s before. The big
wins are in the slow modules, which the quick tier does not run whole: table (c) of the review files (the four
`bcc3_link` modules 2467 to 485 s, [link.md](link.md); `test_e2e_basm_bc8186_agreement` 600 to 342 s,
[slow-singles.md](slow-singles.md)); the full suite after is the first master CI run after the merge.

### Map reconciliation (T16)

Requests in the review rows and the measured times applied to `src/tests/e2e_areas.py`:

| Item | Category | Decision | Reason |
| :--- | :--- | :--- | :--- |
| `test_e2e_bcc64_bcc3_link_4` | `wrong-tier` | `reclassify` (out of `SLOW`) | 93 s whole alone after T10 ([link.md](link.md)), 82.1 s in the after quick run: under the 120 s of D-14. `link_1` to `link_3` (135, 123, 134 s) stay slow. |
| `test_e2e_basm_frame` | `wrong-tier` | `reclassify` (into `SLOW`) | 137.3 s before, 130.1 s after, whole alone at load 1.0: over 120 s (D-14). No `HAPPY` id, so the quick tier leaves it out; full and CI run it. The `bcc64` area keeps its happy ids. |
| `test_e2e_shared_modules` | `wrong-tier` | `defer (protected fixture)` | 72.9 s whole alone ([slow-singles.md](slow-singles.md)), so not slow by D-14, but it is the one slow module with a `HAPPY` id, and the existing runner tests (`test_run_tests_e2e_options.QuickTierTests`, `test_run_tests_changed.QuickChangedTests`, `test_areas` pin tests) use it as that fixture through the real map. Kept in `SLOW` until those tests get another fixture (follow-up). |
| `test_e2e_bcc64_bcc3_link_2` to `_4` (declarations) | `repeated-setup` | `rewrite` (declaration) | After T10 they link host objects with BLINK only (no BCC3 on the BC64): declared as running `blink` and building their stems; `link_1` (BCC3 then BLINK) keeps `bcc3`, `blink` and the headers. |
| `test_e2e_web`, `test_e2e_upchar_z` | `wrong-area` | `reclassify` | applied by T4 ([areas.md](areas.md)). |
| `test_e2e_harness.GoldenTests`, `.DiscMasksTests`, `.SlowDecoratorTests` (`HAPPY`) | | removed | applied by T13 ([harness.md](harness.md)). |

No review row asks to delete, merge, rename or add an e2e module, so the module set is unchanged (116 modules); the
deleted and merged tests (T12, T14) were not `HAPPY` ids. `SLOW_PINS` needs no change (its keys are still slow and its
paths exist). Every area with modules keeps a `HAPPY` id (`test_areas`), and the happy tier passes on the final map.

### Per run unit: quick tier (b), before and after (seconds, `--jobs 1`)

| Suite | Run unit | Before s | After s | Change s | Note |
|---|---|---:|---:|---:|---|
| e2e | tests.test_e2e_basm_frame | 137.3 | 130.1 | -7.2 |  |
| e2e | tests.test_e2e_bcc64_bcc3_session | 109.5 | 106.9 | -2.6 |  |
| e2e | tests.test_e2e_basm_parse | 105.2 | 101.4 | -3.8 |  |
| e2e | tests.test_e2e_bcc64_blink_errors | 104.5 | 101.6 | -2.9 |  |
| e2e | tests.test_e2e_basm_assert | 104.0 | 100.1 | -3.9 |  |
| e2e | tests.test_e2e_bcc64_blink_link | 85.0 | 83.6 | -1.4 |  |
| e2e | tests.test_e2e_bcc64_bcc3_link_4 | - | 82.1 |  | new run unit |
| e2e | tests.test_e2e_bcc64_bcc_errors | 64.4 | 62.9 | -1.5 |  |
| e2e | tests.test_e2e_bcc64_bcc_join | 63.0 | 61.8 | -1.2 |  |
| e2e | tests.test_e2e_bcc64_bcc3_probe | 60.6 | 60.3 | -0.3 |  |
| e2e | tests.test_e2e_bcc64_bcc_parts | 58.3 | 58.2 | -0.1 |  |
| e2e | tests.test_e2e_bcc64_bcc2_hello | 57.1 | 46.9 | -10.2 |  |
| e2e | tests.test_e2e_bcc64_bcc_hello | 54.9 | 36.5 | -18.4 |  |
| e2e | tests.test_e2e_bcc64_bcc3_forms | 48.5 | 47.0 | -1.5 |  |
| e2e | tests.test_e2e_bdos_format_quick | 47.0 | 45.9 | -1.1 |  |
| e2e | tests.test_e2e_basm_af_pairs | 40.3 | 38.7 | -1.6 |  |
| e2e | tests.test_e2e_basm_errors | 40.1 | 39.2 | -0.9 |  |
| e2e | tests.test_e2e_basm_obj_addr | 39.8 | 34.9 | -4.9 |  |
| e2e | tests.test_e2e_bcc64_bcc2_errors | 38.6 | 37.8 | -0.8 |  |
| e2e | tests.test_e2e_conditions | 38.5 | 38.0 | -0.5 |  |
| e2e | tests.test_e2e_basm2_errors | 36.6 | 35.7 | -0.9 |  |
| e2e | tests.test_e2e_basm_obj_forms_all | 34.7 | 32.1 | -2.6 |  |
| e2e | tests.test_e2e_basm_lib_5 | 33.5 | 30.0 | -3.5 |  |
| e2e | tests.test_e2e_bcc64_blink | 33.4 | 33.3 | -0.1 |  |
| e2e | tests.test_e2e_bdos | 32.3 | 28.1 | -4.2 |  |
| e2e | tests.test_e2e_basm_obj_fixkinds | 31.6 | 27.9 | -3.7 |  |
| build | build | 30.9 | 30.1 | -0.8 |  |
| e2e | tests.test_e2e_bdos_cmdtable | 30.6 | 30.0 | -0.6 |  |
| e2e | tests.test_e2e_basm_parts | 30.0 | 29.2 | -0.8 |  |
| e2e | tests.test_e2e_bc8186_frame | 29.4 | 28.9 | -0.5 |  |
| e2e | tests.test_e2e_bcc64_bcc2_probe | 26.3 | 26.3 | +0.0 |  |
| e2e | tests.test_e2e_bdos_format | 25.4 | 24.7 | -0.7 |  |
| e2e | tests.test_e2e_basm_cli | 25.3 | 24.4 | -0.9 |  |
| e2e | tests.test_e2e_basm_obj_forms | 24.9 | 20.9 | -4.0 |  |
| e2e | tests.test_e2e_basm2_order | 23.7 | 22.8 | -0.9 |  |
| e2e | tests.test_e2e_bcc64_bcc2_smoke | 23.3 | 22.7 | -0.6 |  |
| e2e | tests.test_e2e_texted_flows | 22.6 | 22.6 | +0.0 |  |
| e2e | tests.test_e2e_basm_user_errors | 21.0 | 20.3 | -0.7 |  |
| e2e | tests.test_e2e_texted | 20.1 | 13.3 | -6.8 |  |
| e2e | tests.test_e2e_rm_alloc | 19.2 | 19.6 | +0.4 |  |
| e2e | tests.test_e2e_bcc64_bcc3_hello | 19.2 | 9.6 | -9.6 |  |
| e2e | tests.test_e2e_alloc_gap | 19.1 | 17.9 | -1.2 |  |
| e2e | tests.test_e2e_bcc64_bcc_smoke | 17.7 | 17.2 | -0.5 |  |
| e2e | tests.test_e2e_basm2_forms_generated | 17.3 | 16.8 | -0.5 |  |
| e2e | tests.test_e2e_bcc64_bcc3_smoke | 17.1 | 16.5 | -0.6 |  |
| e2e | tests.test_e2e_basm_disc_headers | 14.8 | 14.0 | -0.8 |  |
| e2e | tests.test_e2e_basm_workflow | 14.3 | 14.1 | -0.2 |  |
| e2e | tests.test_e2e_bcc64_bcc3_errors | 13.2 | 12.5 | -0.7 |  |
| e2e | tests.test_e2e_shared_modules | 10.3 | 9.9 | -0.4 |  |
| e2e | tests.test_e2e_ls_free | 10.1 | 9.6 | -0.5 |  |
| e2e | tests.test_e2e_web | 9.6 | 9.8 | +0.2 |  |
| e2e | tests.test_e2e_texted_disc_full | 8.1 | 8.4 | +0.3 |  |
| e2e | tests.test_e2e_search_path | 8.1 | 7.8 | -0.3 |  |
| e2e | tests.test_e2e_compile_cycles | 6.9 | 6.7 | -0.2 |  |
| e2e | tests.test_e2e_bdos_args | 6.6 | 6.4 | -0.2 |  |
| e2e | tests.test_e2e_ftool_text | 6.2 | 6.3 | +0.1 |  |
| e2e | tests.test_e2e_bcc_work | 6.3 | 6.3 | +0.0 |  |
| e2e | tests.test_e2e_texted_commands | 6.0 | 6.0 | +0.0 |  |
| e2e | tests.test_e2e_double_sided | 5.7 | 5.6 | -0.1 |  |
| e2e | tests.test_e2e_calc | 5.5 | 5.2 | -0.3 |  |
| e2e | tests.test_e2e_write_error | 5.0 | 5.0 | +0.0 |  |
| e2e | tests.test_e2e_layout_shift | 4.7 | 4.4 | -0.3 |  |
| e2e | tests.test_e2e_machine_profiles | 4.7 | 4.7 | +0.0 |  |
| e2e | tests.test_e2e_bdos_fatal | 4.5 | 4.5 | +0.0 |  |
| e2e | tests.test_e2e_bdio_buffered | 4.0 | 4.0 | +0.0 |  |
| e2e | tests.test_e2e_theodore | 3.8 | 3.9 | +0.1 |  |
| e2e | tests.test_e2e_bdio_fdelete | 3.9 | 3.8 | -0.1 |  |
| e2e | tests.test_e2e_disc | 3.7 | 3.8 | +0.1 |  |
| e2e | tests.test_bc64_smoke | 3.5 | 3.4 | -0.1 |  |
| e2e | tests.test_e2e_precedence | 3.3 | 3.4 | +0.1 |  |
| e2e | tests.test_e2e_bdio_errors | 2.9 | 3.0 | +0.1 |  |
| e2e | tests.test_e2e_harness | 2.9 | 2.8 | -0.1 |  |
| e2e | tests.test_e2e_random | 2.8 | 2.7 | -0.1 |  |
| e2e | tests.test_e2e_basm_disc_tools | 2.7 | 2.5 | -0.2 |  |
| e2e | tests.test_e2e_div_zero | 2.3 | 2.4 | +0.1 |  |
| e2e | tests.test_e2e_bc_obj | 2.2 | 2.3 | +0.1 |  |
| e2e | tests.test_e2e_upchar_z | 1.8 | 1.8 | +0.0 |  |
| e2e | tests.test_e2e_bcc_disc | 1.7 | 1.8 | +0.1 |  |
| e2e | tests.test_e2e_stdmem | 1.8 | 1.8 | +0.0 |  |
| e2e | tests.test_e2e_frame | 1.7 | 1.7 | +0.0 |  |
| e2e | tests.test_e2e_blocks | 1.6 | 1.6 | +0.0 |  |
| e2e | tests.test_e2e_utils_disc | 1.4 | 1.4 | +0.0 |  |
| e2e | tests.test_e2e_toolchain | 1.4 | 1.4 | +0.0 |  |
| e2e | tests.test_e2e_return | 1.2 | 1.2 | +0.0 |  |
| e2e | tests.test_e2e_printf | 1.0 | 1.0 | +0.0 |  |
| e2e | tests.test_e2e_blink | 0.8 | 0.8 | +0.0 |  |
| e2e | tests.test_e2e_bcos | 0.5 | 0.5 | +0.0 |  |
| e2e | tests.test_e2e_rom | 0.2 | 0.3 | +0.1 |  |

### Per module: unit (a), before and after (seconds, `--jobs 1`)

| Suite | Run unit | Before s | After s | Change s | Note |
|---|---|---:|---:|---:|---|
| compiler | tests.bc_string_join_tests | 20.6 | 18.9 | -1.7 |  |
| emulator | tests.test_bc8186_build | 18.6 | 16.7 | -1.9 |  |
| compiler | tests.bc_cpu8186_tests | 9.5 | 7.8 | -1.7 |  |
| emulator | tests.test_library_needs | 9.0 | 8.0 | -1.0 |  |
| assembler | tests.bc81asmc_obj_tests | 8.7 | 7.1 | -1.6 |  |
| release | tests.test_code_size | 8.4 | 7.6 | -0.8 |  |
| compiler | tests.bc_ir_corpus_tests | 6.7 | 5.9 | -0.8 |  |
| compiler | tests.bc_condition_tests | 6.3 | 5.6 | -0.7 |  |
| emulator | tests.test_ftool_text | 6.0 | 5.2 | -0.8 |  |
| emulator | tests.test_bcos_rom | 5.9 | 5.5 | -0.4 |  |
| compiler | tests.bc_obj_tests | 5.5 | 5.0 | -0.5 |  |
| compiler | tests.bc_tok_corpus_tests | 5.1 | 3.3 | -1.8 |  |
| release | tests.test_check_memory_map | 4.7 | 3.9 | -0.8 |  |
| emulator | tests.test_areas | 0.6 | 4.5 | +3.9 |  |
| compiler | tests.bc_ir_expand_tests | 3.5 | 3.2 | -0.3 |  |
| emulator | tests.test_bcc64_headers | 0.1 | 3.5 | +3.4 |  |
| compiler | tests.bc_ir_ops_tests | 3.5 | 3.1 | -0.4 |  |
| emulator | tests.test_bdos_modules | 3.5 | 3.3 | -0.2 |  |
| assembler | tests.bc81asmc_listing_tests | 2.6 | 2.3 | -0.3 |  |
| compiler | tests.bc_part_include_tests | 2.2 | 2.0 | -0.2 |  |
| compiler | tests.bc_obj_include_tests | 2.2 | 2.0 | -0.2 |  |
| emulator | tests.test_bc64_toolchain | 2.1 | 1.9 | -0.2 |  |
| assembler | tests.bc81asmc_bcos_asserts_tests | 2.1 | 1.9 | -0.2 |  |
| release | tests.test_make_release | 1.9 | 1.8 | -0.1 |  |
| compiler | tests.bc_runtime_bcos_tests | 1.8 | 1.6 | -0.2 |  |
| emulator | tests.test_bcos_rom_cpu | 1.7 | 1.5 | -0.2 |  |
| assembler | tests.bc81asmc_contract_tests | 1.7 | 1.5 | -0.2 |  |
| release | tests.test_verify_sh | - | 1.7 |  | new run unit |
| assembler | tests.bc81asmc_part_tests | 1.4 | 1.3 | -0.1 |  |
| emulator | tests.test_blink | 1.4 | 1.3 | -0.1 |  |
| compiler | tests.bc_ir_tests | 1.3 | 1.3 | +0.0 |  |
| assembler | tests.bc81asmc_bc8186_tests | 1.3 | 1.2 | -0.1 |  |
| assembler | tests.bc81asmc_obj_cli_tests | 1.2 | 1.2 | +0.0 |  |
| compiler | tests.bc_asm_extensions_tests | 1.2 | 1.1 | -0.1 |  |
| compiler | tests.bc_precedence_tests | 1.2 | 1.2 | +0.0 |  |
| emulator | bc64.tests.test_bc64_cli | 1.1 | 1.1 | +0.0 |  |
| release | tests.test_make_web | 1.0 | 1.1 | +0.1 |  |
| emulator | tests.test_bdos_headers | 0.1 | 1.1 | +1.0 |  |
| compiler | tests.bc_div_check_tests | 1.0 | 0.7 | -0.3 |  |
| assembler | tests.bc81asmc_cli_tests | 0.9 | 0.8 | -0.1 |  |
| compiler | tests.bc_short_var_tests | 0.9 | 0.8 | -0.1 |  |
| compiler | tests.bc_output_tests | 0.9 | 0.8 | -0.1 |  |
| assembler | tests.bcos_upchar_tests | 0.8 | 0.7 | -0.1 |  |
| emulator | tests.test_run_tests_slots | - | 0.8 |  | new run unit |
| compiler | tests.bc_string_limit_tests | 0.8 | 0.8 | +0.0 |  |
| assembler | tests.bc81asmc_opcode_agreement_tests | 0.8 | 0.8 | +0.0 |  |
| compiler | tests.bc_compare_helpers_flags_tests | 0.7 | 0.7 | +0.0 |  |
| ftool | tests.test_ftool | 0.7 | 0.6 | -0.1 |  |
| emulator | tests.test_blink_rom | 0.7 | 0.6 | -0.1 |  |
| compiler | tests.bc_tok_tests | 0.7 | 0.6 | -0.1 |  |
| compiler | tests.bc_label_nop_tests | 0.5 | 0.5 | +0.0 |  |
| assembler | tests.bc81asmc_cpu_guard_tests | 0.5 | 0.5 | +0.0 |  |
| release | tests.test_web_site | 0.5 | 0.5 | +0.0 |  |
| assembler | tests.bc81asmc_pre_cli_tests | 0.5 | 0.4 | -0.1 |  |
| compiler | tests.bc_runtime_tests | 0.5 | 0.5 | +0.0 |  |
| compiler | tests.bc_header_tests | 0.4 | 0.4 | +0.0 |  |
| compiler | tests.bc_dce_tests | 0.4 | 0.2 | -0.2 |  |
| compiler | tests.bc_assert_tests | 0.4 | 0.3 | -0.1 |  |
| release | tests.test_make_source_discs | 0.2 | 0.3 | +0.1 |  |
| compiler | tests.bc_runtime_loader_tests | 0.3 | 0.3 | +0.0 |  |
| assembler | tests.bc81asmc_isa_forms_tests | 0.3 | 0.2 | -0.1 |  |
| assembler | tests.bc81asmc_assert_tests | 0.3 | 0.3 | +0.0 |  |
| assembler | tests.bc81asmc_emit_tests | 0.3 | 0.3 | +0.0 |  |
| compiler | tests.bc_rawasm_tests | 0.3 | 0.3 | +0.0 |  |
| compiler | tests.bc_codegen_tests | 0.3 | 0.2 | -0.1 |  |
| emulator | tests.test_run_tests_changed | 0.2 | 0.3 | +0.1 |  |
| compiler | tests.bc_frame_tests | 0.3 | 0.3 | +0.0 |  |
| assembler | tests.bc81asmc_define_operand_tests | 0.3 | 0.3 | +0.0 |  |
| emulator | tests.test_bcc3_probe_ops | 0.3 | 0.3 | +0.0 |  |
| compiler | tests.bc_define_tests | 0.3 | 0.2 | -0.1 |  |
| emulator | tests.test_bcc2_probe_ops | 0.3 | 0.3 | +0.0 |  |
| emulator | tests.test_bcc64_modules | 0.3 | 0.3 | +0.0 |  |
| emulator | bc64.tests.test_machine_profiles | 0.2 | 0.2 | +0.0 |  |
| compiler | tests.bc_module_call_b_tests | 0.2 | 0.2 | +0.0 |  |
| assembler | tests.bc81asmc_compile_diag_tests | 0.2 | 0.2 | +0.0 |  |
| compiler | tests.bc_line_break_tests | 0.2 | 0.2 | +0.0 |  |
| assembler | tests.bc81asmc_mov_pp_tests | 0.2 | 0.2 | +0.0 |  |
| emulator | bc64.tests.test_devices | 0.2 | 0.1 | -0.1 |  |
| emulator | bc64.tests.test_cpu_bc8186_registers | 0.1 | 0.2 | +0.1 |  |
| compiler | tests.bc_module_tests | 0.2 | 0.2 | +0.0 |  |
| emulator | bc64.tests.test_cpu_alu | 0.2 | 0.2 | +0.0 |  |
| emulator | bc64.tests.test_cpu_membus_stop | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_bdos_headers_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_frame_stop | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_db_hilo_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_isa_bc8186 | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_control | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_object_directives_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_bc8186_stop_gaps | 0.1 | 0.1 | +0.0 |  |
| release | tests.test_experiment_a | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_basm2_forms | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_source_line_rules | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_basmi_forms | 0.1 | 0.1 | +0.0 |  |
| compiler | tests.bc_tests | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_diag_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_fast_path | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_no_text_asm | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_io | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_run_tests_timings | - | 0.1 |  | new run unit |
| emulator | tests.test_disc_manifest_sources | 0.1 | 0.1 | +0.0 |  |
| release | tests.test_web_worker_glue | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_env | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_mem | 0.1 | 0.0 | -0.1 |  |
| emulator | tests.test_bc818x_isa | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_addr_directives_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_bdos_corpus_textlines | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_basmtab | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_isa | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_run_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_harness_unit | - | 0.1 |  | new run unit |
| emulator | tests.test_run_tests_e2e_options | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_isa_tests | 0.1 | 0.1 | +0.0 | before FAIL |
| emulator | tests.test_disc_layout_reserved | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_features | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_leading_underscore_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_isa_single_source | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_bcc64_blink_map | 0.1 | 0.1 | +0.0 |  |
| release | tests.test_pages_workflow | 0.1 | 0.1 | +0.0 |  |
| compiler | tests.bc_return_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_ftool_mkdisc_text | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_stack_bounds | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_ftool_text_gap | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_registers | 0.1 | 0.1 | +0.0 |  |
| compiler | tests.bc_runtime_line_length_tests | 0.1 | 0.0 | -0.1 |  |
| emulator | tests.test_bdioh_fatal_vars | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_disc_text_files | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_ret_frames | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_machine_profile_option | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_bc64_machine | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu_frame | 0.1 | 0.1 | +0.0 |  |
| release | tests.test_basm_passes | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_bdioh_codes | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_pair_target_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_bdioh_disc_full | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_web | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_bof | 0.1 | 0.1 | +0.0 |  |
| release | tests.test_baseline | 0.1 | 0.1 | +0.0 |  |
| assembler | tests.bc81asmc_pre_tests | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_isa_cpu_tags | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_cpu | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_basm_pass1_tables | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_run_script | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_dma_wrap | 0.1 | 0.1 | +0.0 |  |
| emulator | tests.test_basmi_records | 0.1 | 0.1 | +0.0 |  |
| emulator | bc64.tests.test_membus | 0.1 | 0.1 | +0.0 |  |

