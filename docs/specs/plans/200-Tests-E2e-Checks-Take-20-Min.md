# Tests: e2e Checks Take ~20 Min (faster emulator + quick tier without the slow BASM modules) Plan

**Plan Status**: `FINAL` (OQ-1 answered by the owner on PR #201, 2026-12-01)

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: since #119/#122/#125 the `bcc64` area holds BASM identity tests that run the assembler on the emulator for minutes each.
    Every self-compiler story touches a path that triggers **all** areas (`src/bc/*`, shared bdos libraries, build scripts), so the
    development check `run_tests.py --group e2e --changed origin/master` is the full e2e suite: about **20 minutes** wall time on 12 CPUs,
    paid after every `/grind` wave (issue #200). Master CI is also affected: the `e2e (bcc64)` job of run 46672136824 (merge of #199,
    2026-12-01) was **cancelled at its 20-minute timeout**, so the bcc64 area currently never finishes on master.
*   **Goal**: a per-wave / development e2e check of 5 minutes or less (AC 1) with no coverage lost, because every e2e test still runs before
    merge in the full local run and on master in CI (AC 2).
*   **Options in the issue** were left to the owner. The owner chose on PR #201 (2026-12-01): **"P5 (the default speed-up) + P1 (the quick
    tier) + raise the CI timeout, and drop P2."** So: a behaviour-identical emulator speed-up that is always on (no switch), the slow tier,
    and the CI area-job timeout. P2 (shard `basm_obj_runtime`) and P3 (narrower triggers) are not done; see §3, D7.
*   **In scope**: the emulator hot-path speed-up (T4), the SLOW list and a `quick` tier in `src/tests/e2e_areas.py` / `run_tests.py`, their unit
    tests, the CI e2e area-job timeout, and docs (README "Testing", root `CLAUDE.md`, G13).
*   **Out of scope**: any change to an e2e test module, BASM, the area trigger rules, any change to what the emulator *does* (output, traces
    with `--trace`, flags, timing-independent behaviour), a boot snapshot (#175 P4), and the `/grind` skill files (outside the repo).

### 1.1 Technical Summary

*   **Touched**: `src/bc64/bc8183_cpu.py` (hot path), `src/tests/e2e_areas.py` (SLOW list), `run_tests.py` (`--tier quick`), unit tests in `src/tests/` and `src/bc64/tests/`, `.github/workflows/tests.yml`
    (timeout), `README.md`, `CLAUDE.md`, `docs/specs/memory/design-decisions.md` (G13).
*   **New pattern**: a third e2e tier, `quick` = every e2e test except the modules listed in `SLOW`, plus the `HAPPY` ids of those modules.
*   **Infrastructure changes**: the CI `e2e (<area>)` job timeout goes from 20 to 60 minutes.
*   **End state**: the emulator runs about 2× faster by default with identical output; `python3 run_tests.py --group e2e --changed origin/master
    --tier quick` on an all-areas change takes well under 5 minutes on 12 CPUs (build included; ≈3.8 min before the speed-up);
    `python3 run_tests.py` (default full tier) still runs every test, and its wall time drops from ≈20 min toward ≈9 min.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `run_tests.py` and the e2e area map `src/tests/e2e_areas.py` | repo owner |
| CI workflow `tests.yml` | repo owner |

```mermaid
flowchart LR
  A[e2e_areas.py: MODULE_AREA, HAPPY, SLOW, RULES] --> R[run_tests.py select_e2e]
  R -->|tier full| F[every module whole]
  R -->|tier happy| H[HAPPY ids]
  R -->|tier quick| Q[non-SLOW modules whole + HAPPY ids of SLOW modules]
  C[--changed / --area] --> R
```

Tier subsets: `happy` ⊆ `quick` ⊆ `full`, for any area selection.

### 2.2 External Contracts & Evidence

`N/A — Internal story`. No conflicts found between the issue, the code and the docs, except one doc drift: README "Testing" and G13 say the
CI area jobs time out after 10 minutes; `tests.yml` says 20 (fixed by T3/T2).

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc8183_cpu.py` (`run_next_opcode`, `print_context`, `print_debug`, `FlagsRegister.set_flag`/`_getflagsval`, `inc_pc`, `Register`) | CPU loop; per-instruction debug formatting is paid even when debug is off | Change: skip the debug work when debug is off; optional measured micro-optimizations (T4) |
| `src/bc64/tests/` (`test_cpu*.py`, `test_registers.py`), `src/bc64.py` (`--trace` → `debug`) | CPU unit tests; the trace switch | Reference; add tests |
| `src/tests/e2e_areas.py` | Area map: `MODULE_AREA`, `HAPPY`, trigger `RULES`; loaded by `run_tests.py` and CI | Change: add `SLOW` and a helper for "is this module slow" |
| `run_tests.py` (`TIERS`, `select_e2e`, `main`, module docstring) | Turns tier + areas into run units | Change: tier `quick` |
| `src/tests/test_areas.py` | Unit tests of the map (every module mapped, happy ids resolve) | Add tests for SLOW |
| `src/tests/test_run_tests_e2e_options.py`, `src/tests/test_run_tests_changed.py` | Unit tests of `--tier/--area/--jobs/--changed` with fake runners | Add tests for `quick` |
| `src/tests/e2e_harness.py` (`slow` decorator, `BC64_E2E_SLOW`) | An older env-gated skip decorator, unused by any e2e module | Reference only; not used (D3) |
| `.github/workflows/tests.yml` job `e2e` | Master/nightly per-area matrix, `timeout-minutes: 20` | Change: 60 |
| `README.md` "Testing", `CLAUDE.md` (test commands), `docs/specs/memory/design-decisions.md` G13 | Testing policy and the development loop | Change |

### 2.4 Key Algorithms & Behaviour

**Measurements** (this worktree at `origin/master` bd495ea, 12 CPUs, idle machine, build 21 s; each of the 50 e2e modules as its own
`python3 -m unittest --durations 0` process, 12 at a time; all passed):

*   whole e2e suite: **1214 s wall** (20.2 min), 146 CPU-minutes; the wall is `test_e2e_basm_obj_runtime` alone (1214 s).
*   CPU seconds per area: bcc64 7340, bdos 1476, compiler 25, emulator 20, bcos 2.
*   modules ≥ 200 s: `basm_obj_runtime` 1214, `basm_lib_6` 930, `basm_lib_2` 786, `basm_lib_4` 480, `shared_modules` 414, `basm_obj` 410,
    `basm_lib_1` 351, `basm_lib_3` 346, `basm_errors` 294, `basm_parse` 265, `basm2_errors` 246, `basm_obj_addr` 243, `bdos_cmdtable` 232,
    `basm_lib_5` 218, `basm_cli` 203, `basm_obj_forms_all` 201 (16 modules, 6835 CPU s, 78%).
*   the other 34 modules plus the happy id of `shared_modules`, 12 at a time in alphabetical order: **204 s wall**, longest
    `basm2_order` 169 s. With the build: about 3.8 min. That is the quick tier on an all-areas change.

**Emulator profile** (PR #201 addendum, headless session `ls`, `hellowrd`, `ls`, 835k instructions): 43% of CPU time is
`Bc8183.print_context()`, called by `run_next_opcode` after every instruction; it formats 5 strings that `print_debug` then drops because
debug is off. Skipping it when debug is off: 4.30 s → 1.95 s (2.2×), printer output byte-identical. Of the rest, about 25% is
`FlagsRegister.set_flag` rebuilding the whole flags byte via `_getflagsval` on every flag write, plus `inc_pc` and `Register.get/set`.

**Emulator rules (T4).**

*   With debug **on** (`--trace`, `debug=True`), `cpudebug.log` gets exactly the same lines as before, in the same order.
*   With debug **off**, nothing observable changes: memory, registers, flags (including the value read back through `f.get()` and
    `get_flag`), I/O, stdout/stderr and exit codes are the same for every program. Only the time goes down.
*   No switch: the fast path is the only path (owner: "the default speed-up").
*   Micro-optimizations beyond the debug skip (flags kept as a plain int, cheaper `inc_pc`/`Register`) are optional. Keep one only if it
    keeps every rule above **and** a measurement shows a real gain (≥ 10% on the profile session on top of the previous step). Note a quirk
    to preserve: `FlagsRegister.set()` (e.g. a write to F through `regs`) does not update the per-flag registers today, and the next
    `set_flag` rebuilds F from them; whatever the representation, `f.get()` / `get_flag` must give the same values as today after any
    sequence of `set`/`set_flag` calls. If that can't be kept cheaply, leave the flags code as it is.

**Re-timed on the fast emulator (A1)** — this branch after T4, each of the 50 e2e modules as its own `python3 -m unittest` process,
12 at a time, 12 CPUs, all passed: whole e2e **476 s wall, 3148 CPU s** (before T4: 1214 s, ≈ 8770 CPU s). Per module (s):
`basm_obj_runtime` 390, `basm_lib_6` 346, `basm_lib_2` 276, `basm_lib_4` 173, `basm_obj` 148, `basm_lib_3` 143, `basm_lib_1` 129,
`shared_modules` 121 | `basm_errors` 102, `basm_parse` 97, `basm_obj_addr` 89, `basm2_errors` 86, `bdos_cmdtable` 81,
`basm_obj_forms_all` 79, `basm_lib_5` 78, `basm_cli` 72, `basm2_order` 63, `basm_obj_fixkinds` 61, `basm_user_errors` 60, every other ≤ 53.
The 16-module list measured before T4 is superseded by this table.

**Correctness review of the slow modules (A1).** What each slow candidate alone proves, and whether quick still covers it:

| Module | What it proves | In quick? |
| :--- | :--- | :--- |
| `basm_errors` | BASM pass-1 error reporting (the only test of it) | yes, whole (102 s < 120) |
| `basm_parse`, `basm2_errors`, `basm_obj_addr`, `basm_cli` | pass-1 records, pass-2 errors, `ad` records, BASM CLI | yes, whole |
| `basm_obj_forms_all` | every `FORMS` entry assembles on BASM like on the host (catches a host-only form, D3 of #119) | yes, whole |
| `basm_lib_5` | one real library module (`bdosha`) BASM ≡ host | yes, whole — the quick stand-in for the library identity checks |
| `bdos_cmdtable` | frozen golden of the six bdos tools' command lines | yes, whole |
| `shared_modules` | RDR / PRE / BOFW | its `HAPPY` id (AC 1 end-to-end) |
| `basm_obj` | BASM2 object ≡ host object on fixture sources | no; covered in quick by `basm_obj_forms_all`, `basm_obj_forms`, `basm_obj_fixkinds`, `basm_obj_addr` |
| `basm_obj_runtime`, `basm_lib_1/2/3/4/6` | the real `runtime.basm` / each library module BASM ≡ host | only when its own source changes (pins, below) |

**Rules.**

*   `SLOW` lists **module names** (same spelling as `MODULE_AREA` keys). Module granularity is enough: every slow module spends its time in one
    test or in `setUpClass`, and a module is one process under `--jobs`.
*   Tier `quick`: for each selected module (after the `--area` / `--changed` filter), a module not in `SLOW` runs whole, as in `full`; a
    module in `SLOW` runs only its `HAPPY` ids, and is dropped when it has none. So `happy ⊆ quick ⊆ full`.
*   An unmapped (new) e2e module runs in `quick` as in `full` (it cannot be slow until listed).
*   **Source pins (A1).** Each slow module may name the repo paths that only it checks; with `--changed`, a slow module runs **whole** in
    quick when a changed path matches one of its pins or is its own test file `src/tests/<module>.py`. Pins:
    `basm_obj_runtime` ← `src/bc/runtime.basm`; `basm_lib_1` ← `src/bdos/stda.basm`; `basm_lib_2` ← `src/bdos/stdioa.basm`;
    `basm_lib_3` ← `src/bdos/stringsa.basm`; `basm_lib_4` ← `src/bdos/stdmema.basm`, `src/bdos/bdosa.basm`, `src/bdos/fddtesta.basm`;
    `basm_lib_6` ← `src/bdos/bdioa.basm`, `src/bdos/bdioh.h`; `basm_obj`, `shared_modules` ← their test file only. Without `--changed`
    (plain `--tier quick` or `--area`), pins don't apply. The pin only overrides the slow cut for a module the area selection already
    selected. Changes to BASM itself (`src/bcc64/basm*.b`) pin nothing: the forms/fixkinds/addr/errors/parse modules stay in quick.
    A story that edits a pinned source pays that module's time (up to ≈ 6.5 min for `runtime.basm`), accepted for correctness.
*   The "left out" line counts only the slow modules actually cut (pinned ones run whole).
*   `full` stays the default tier and is unchanged; `happy` is unchanged.
*   When the quick tier leaves modules out, the runner prints one line before the e2e suite naming how many slow modules were left out and
    that the full tier runs them (wording is the agent's), so a developer never mistakes quick for complete.
*   `--update-golden` with `--tier quick` behaves as with the other tiers (one process).

---

## 3. Key Decisions & Assumptions

*   **D1 — Owner's choice (OQ-1): P5 + P1 + CI timeout, no P2.** P5 = the default emulator speed-up (T4), P1 = the quick tier (T1),
    CI area timeout (T3, D5).
*   **D8 — Emulator speed-up is behaviour-identical and always on.** No `--fast` switch, so tests run the code users run (PR #201 addendum,
    accepted by the owner). The debug trace keeps its exact content when on. Further micro-optimizations only with a measured gain (§2.4).
*   **D2 — Slow means ≥ 120 s in a 12-job run on the fast emulator** (amended in A1 at the owner's request; was ≥ 200 s before T4).
    SLOW = the 8 modules of §2.4 "Re-timed". 120 s keeps `basm_errors` (the only BASM pass-1 error test, 102 s) in quick and gives a quick
    wall of about 2–3 min on an all-areas change (≈ 1330 CPU s left / 12 jobs, floor ≈ 102 s, plus the build).
*   **D9 — Correctness keeps (A1).** Every slow module's property is covered in quick by a faster module, a `HAPPY` id, or a source pin
    (§2.4 table). Pins tie a slow identity test to the one source only it checks, so editing `runtime.basm` or a library module runs its
    identity test even in quick. The cut-off gives a quick wall under 5 min with margin (§2.4). The list is fixed in
    `SLOW` by name, not computed at run time. A future slow module is added to `SLOW` by hand (policy in G13/README).
*   **D3 — Selection, not skipping.** Slow modules are left out of the run units, so neither their tests nor their `setUpClass` run.
    The old `e2e_harness.slow` decorator (skip unless `BC64_E2E_SLOW=1`) is not used: a skip would still pay `setUpClass`, and would hide
    tests from the full tier unless an env var is set. It stays as it is.
*   **D4 — Development loop / per-wave check** becomes `python3 run_tests.py --group unit` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick` (it includes the happy tests of the affected areas);
    `--group e2e --tier happy` remains the PR CI check and a fast smoke run. The full suite (`python3 run_tests.py`) runs once before the PR, as
    before. This is the AC 1 measure.
*   **D5 — CI e2e area jobs: timeout 60 minutes** (was 20). The bcc64 area needs about 7340 CPU s (§2.4); on a 4-vCPU GitHub runner that is
    about 31 min, with the 20-min `basm_obj_runtime` as the floor. The 20-min limit cancelled the bcc64 job on master
    (run 46672136824), so AC 2's "runs in CI" didn't hold. *Deviation note: the issue doesn't ask for it; it's included because AC 2 depends on it,
    and flagged in the PR. It can't be checked on the PR (PRs run only happy; the PAT can't dispatch workflows): the first master push after
    the merge is the check.*
*   **D6 — CI selection unchanged.** PRs keep `e2e-happy`; master keeps the full tier per area. The quick tier is a local/dev tier only.
*   **D7 — Not done here:** P2 (the owner dropped it), P3 (narrower triggers), #175 P4 (boot snapshot).
*   **AC mapping**: AC 1 → D4 + T1 + T4 + measurement in §5; AC 2 → D3 + D6 (full tier unchanged, every test runs in the pre-PR full run and on master)
    + D5.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Tier name | `quick` | Short; says what it is; distinct from the existing `slow` decorator | `run_tests.py` `TIERS` |
| SLOW threshold | ≥ 120 s in a 12-job run, fast emulator (A1) | §2.4, D2 | G13 / README text |
| SLOW members | the 8 modules in §2.4 "Re-timed" (A1) | measured | `src/tests/e2e_areas.py` `SLOW` |
| Source pins | §2.4 "Source pins" (A1) | D9 | `src/tests/e2e_areas.py`, next to `SLOW` |
| CI e2e area job timeout | 60 minutes | D5 | `tests.yml` |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| ~~OQ-1: Which option(s) from #200 to implement?~~ **Resolved** | — | Owner on PR #201 (2026-12-01 16:34 UTC): "P5 (the default speed-up) + P1 (the quick tier) + raise the CI timeout, and drop P2." → D1, D8, T4 | closed |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | SLOW list and the `quick` tier, with unit tests | — | `Medium` |
| `T2` | Docs: README Testing, CLAUDE.md, G13 | `T1`, `T3`, `T4` | `Low` |
| `T3` | CI e2e area job timeout 60 minutes | — | `Low` |
| `T4` | Emulator speed-up: no per-instruction debug work when debug is off (+ measured micro-optimizations) | — | `High` |

### T1 — SLOW list and the `quick` tier

*   **Amended in**: A1 — SLOW becomes the 8 re-timed modules (D2), add the source pins (D9, §2.4 "Source pins"); the first version (16
    modules, no pins) is already implemented in the worktree: change it, don't start over.
*   **Goal**: `python3 run_tests.py --group e2e --tier quick` (alone, with `--area`, or with `--changed REF`) runs every selected e2e module except
    those in `SLOW`, plus the happy ids of the slow ones, and with `--changed` also every selected slow module whose pins match, per §2.4.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_areas.py` (`SLOW` next to `HAPPY`, a module-level docstring note), `run_tests.py` (`TIERS`, `select_e2e`, the
    `--tier` help, the module docstring, the "left out" line in `main`), `src/tests/test_areas.py`, `src/tests/test_run_tests_e2e_options.py`,
    `src/tests/test_run_tests_changed.py`.
*   **Definition of Done**:
    *   `SLOW` holds exactly the 8 modules of §2.4 "Re-timed"; the pins are exactly §2.4 "Source pins"; `quick` follows the §2.4 rules;
        `full` and `happy` select exactly what they did before; the `SLOW` comment states the ≥ 120 s rule;
    *   the runner prints the "slow modules left out" line only for the quick tier when it drops at least one module;
    *   `python3 run_tests.py --group unit < /dev/null` passes; `python3 run_tests.py --group e2e --tier quick --no-build --area compiler < /dev/null`
        passes (cheap real run).
*   **Tests expected** (unit, fake runners like the existing ones, no boots): every `SLOW` entry is a key of `MODULE_AREA` and appears once;
    quick drops a slow module that has no happy id; quick keeps only the happy ids of a slow module that has some; quick runs a non-slow
    module whole and an unmapped module whole; quick combines with `--area`, with `--changed` and with `--jobs`; happy ⊆ quick ⊆ full over the
    real map; the "left out" line appears for quick and not for full/happy; `--tier quick` is an accepted choice. A1: every pin key is in
    `SLOW` and every pinned path exists in the repo; with `--changed`, a changed pinned source (e.g. `src/bc/runtime.basm`) or the slow
    module's own test file runs that module whole in quick; a change to `src/bcc64/basm.b` doesn't pin any slow module; pins have no effect
    without `--changed`. Tests stay silent (G11); tests must not read `docs/` or `README.md`.
*   **Tests to modify** (all added by this story's T1, not on master): `src/tests/test_areas.py` :: the `SLOW` size assertion (16 → 8) and any
    assertion naming a module that A1 takes out of `SLOW` — D2 (A1); `src/tests/test_run_tests_e2e_options.py`,
    `src/tests/test_run_tests_changed.py` :: assertions naming a module that A1 takes out of `SLOW` or whose expectations the pins change — D2/D9 (A1).

### T2 — Docs

*   **Amended in**: A1 — threshold ≥ 120 s on the fast emulator, 8 modules, source pins.
*   **Goal**: the docs describe three tiers and the new development loop, and match the workflow's timeouts.
*   **Depends on**: `T1`, `T3`, `T4`
*   **Complexity**: `Low`
*   **Pointers**: `README.md` "Testing" (tier list, command block, "Development loop", CI area timeout "10 minutes" → 60), root `CLAUDE.md`
    (test command block and the sentence on the development loop; CI section mentions of the e2e area job timeout if any),
    `docs/specs/memory/design-decisions.md` G13 (tiers: add `quick` and `SLOW` with the ≥ 200 s rule and "add a new slow module to SLOW";
    development loop D10 → `--changed origin/master --tier quick`; the source pins (D9) and "a slow module's pins name the sources only it
    checks"; CI area timeout 60; a line in Trade-offs that the quick tier skips the BASM
    identity tests until the pre-PR full run); a short note where the emulator's debug/trace is documented (if anywhere, e.g. `src/bc64/CLAUDE.md`
    or the emulator doc) that the per-instruction context is only built with `--trace`, plus the new e2e timing figures if the docs quote any.
*   **Definition of Done**: every place that lists the tiers or the dev-loop commands names `quick` consistently with `run_tests.py --help`;
    no doc still says the area jobs time out after 10 (or 20) minutes; no other doc content changes.
*   **Tests expected**: none (docs only; no test may read docs).
*   **Tests to modify**: None.

### T3 — CI e2e area job timeout

*   **Goal**: the master / nightly `e2e (<area>)` matrix jobs may run up to 60 minutes.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `.github/workflows/tests.yml`, job `e2e`, `timeout-minutes`. Nothing else in the workflow changes.
*   **Definition of Done**: `timeout-minutes: 60` on job `e2e`; the workflow still parses (e.g. `docker run --rm -v "$PWD":/repo -w /repo rhysd/actionlint`
    if the image pulls, else a YAML parse with Python); unit suite still passes.
*   **Tests expected**: none.
*   **Tests to modify**: None.

### T4 — Emulator speed-up

*   **Goal**: the emulator runs the same programs with the same results, about 2× faster by default (P5, D8).
*   **Depends on**: —
*   **Complexity**: `High` (CPU semantics must not move)
*   **Pointers**: `src/bc64/bc8183_cpu.py` (`run_next_opcode`, `run`, `runAsync`, `print_context`, `print_debug`, `flush_debug`,
    `FlagsRegister`, `Register`, `inc_pc`), `src/bc64.py` (`--trace`, the `run(max_instructions)` loop that calls `run_next_opcode`),
    `src/bc64/bc64_io.py` (`FlagsRegister` reused as a device state register), `src/bc64/tests/`.
*   **Definition of Done**:
    *   with debug off, `run_next_opcode` does no per-instruction string formatting or debug bookkeeping;
    *   with debug on, the `cpudebug.log` content for a short program is line-for-line identical to the base version (prove it in a test that
        compares against lines built by the old formatting rules, or against a fixed expected list; no golden file from docs);
    *   any extra micro-optimization kept is listed in the agent's report with its measured gain; anything without a ≥ 10% gain is reverted;
    *   a before/after timing of the profile session (`ls`, `hellowrd`, `ls` headless, or the e2e harness equivalent) in the report;
    *   `python3 run_tests.py --group unit < /dev/null` passes; `python3 run_tests.py --group e2e --tier happy < /dev/null` passes;
        `python3 run_tests.py --group e2e --area emulator --area bdos --no-build < /dev/null` passes.
*   **Tests expected**: debug off → `print_context`'s formatting is not called (e.g. a counter/mock) and results match; debug on → the
    trace lines are unchanged; if flags change representation: `f.get()`/`get_flag` agree with the old semantics after mixed
    `set`/`set_flag` sequences (including a direct `set` of F followed by `set_flag`), and `FlagsRegister` still works as `bc64_io`'s state
    register. Tests stay silent (G11).
*   **Tests to modify**: None.

---

## 5. Verification

*   **A1 re-timing**: done before the amendment (§2.4); repeat the AC 1 measure below after T1's A1 change.
*   **Emulator identity**: full suite passes unchanged (no test modified); T4's before/after timing recorded in the PR.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — exit 0.
*   **AC 1 measure**: on this branch (it changes `run_tests.py` and `e2e_areas.py`, so `--changed` selects **all** areas, like a typical
    self-compiler story): `time python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` — passes, ≤ 5 min wall
    with the build, on an otherwise idle 12-CPU machine. Record the time in the PR.
*   **AC 2**: `python3 run_tests.py < /dev/null` (full tier, default) — passes and runs all 50 modules (the e2e count equals the full count before
    the change); `happy ⊆ quick ⊆ full` unit test passes.
*   **CI**: the PR runs `unit` + `e2e-happy`; the 60-min area timeout is proven only by the first master push after merge (D5).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | D1/D5 assumptions are owner preferences flagged in the PR, not correctness blockers |
| No unresolved Open Questions | Yes | OQ-1 resolved by the owner on PR #201 |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: timings come from one idle run on this machine; another load makes them vary, so the 200 s threshold has margin
(quick 3.8 min vs 5). The owner did not choose the option; P1 is reversible and changes no test. The CI timeout change (D5) goes beyond
the issue's options and can only be proven after merge. The agent must keep `full` and `happy` selection byte-for-byte the same.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A0 | OQ-1 answered (owner on PR #201, 2026-12-01): "P5 (the default speed-up) + P1 (the quick tier) + raise the CI timeout, and drop P2." | Accepted (resolution of `DRAFT - BLOCKED`, still revision A0) | D1 rewritten, D8 added, T4 added, T2 depends on T4, §1/§2.4/§5 updated, status FINAL |
| A1 | owner-request: re-time SLOW after T4 | Accepted — the 16-module list was measured on the old emulator; re-timed (476 s wall) | §2.4 re-timed table, D2 → ≥ 120 s / 8 modules, Decision Lock; T1 amended |
| A1 | owner-request: decide which slow tests must stay for correctness | Accepted — §2.4 correctness table; source pins for the real-source identity tests; `basm_errors` & co. back in quick via the threshold | §2.4 table + "Source pins" rule, D9; T1 and T2 amended (T1 `Tests to modify`: its own new tests) |
