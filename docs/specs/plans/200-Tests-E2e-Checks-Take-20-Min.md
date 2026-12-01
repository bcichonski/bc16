# Tests: e2e Checks Take ~20 Min (quick tier without the slow BASM modules) Plan

**Plan Status**: `DRAFT - BLOCKED` (proposal awaiting the owner's choice of option, OQ-1)

**Story Type**: `Internal`

**Plan Revision**: `A0`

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
*   **Options in the issue** were left to the owner ("owner to choose"). This unattended run picks **P1, a slow tier** (the most
    conservative option: no test is changed, split or dropped, and only *when* a test runs changes), plus a CI timeout fix needed for AC 2.
    P2 (shard `basm_obj_runtime`), P3 (narrower triggers), P5 (faster emulator) are **not** done here; see §3, D7. The choice is flagged for the
    owner in the PR.
*   **In scope**: the SLOW list and a `quick` tier in `src/tests/e2e_areas.py` / `run_tests.py`, their unit tests, the CI e2e area-job timeout,
    and docs (README "Testing", root `CLAUDE.md`, G13).
*   **Out of scope**: any change to an e2e test module, the emulator, BASM, the area trigger rules, and the `/grind` skill files (outside the repo).

### 1.1 Technical Summary

*   **Touched**: `src/tests/e2e_areas.py` (SLOW list), `run_tests.py` (`--tier quick`), unit tests in `src/tests/`, `.github/workflows/tests.yml`
    (timeout), `README.md`, `CLAUDE.md`, `docs/specs/memory/design-decisions.md` (G13).
*   **New pattern**: a third e2e tier, `quick` = every e2e test except the modules listed in `SLOW`, plus the `HAPPY` ids of those modules.
*   **Infrastructure changes**: the CI `e2e (<area>)` job timeout goes from 20 to 60 minutes.
*   **End state**: `python3 run_tests.py --group e2e --changed origin/master --tier quick` on an all-areas change takes about 4 minutes on
    12 CPUs (build included); `python3 run_tests.py` (default full tier) is unchanged and still runs every test.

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

**Rules.**

*   `SLOW` lists **module names** (same spelling as `MODULE_AREA` keys). Module granularity is enough: every slow module spends its time in one
    test or in `setUpClass`, and a module is one process under `--jobs`.
*   Tier `quick`: for each selected module (after the `--area` / `--changed` filter), a module not in `SLOW` runs whole, as in `full`; a
    module in `SLOW` runs only its `HAPPY` ids, and is dropped when it has none. So `happy ⊆ quick ⊆ full`.
*   An unmapped (new) e2e module runs in `quick` as in `full` (it cannot be slow until listed).
*   `full` stays the default tier and is unchanged; `happy` is unchanged.
*   When the quick tier leaves modules out, the runner prints one line before the e2e suite naming how many slow modules were left out and
    that the full tier runs them (wording is the agent's), so a developer never mistakes quick for complete.
*   `--update-golden` with `--tier quick` behaves as with the other tiers (one process).

---

## 3. Key Decisions & Assumptions

*   **D1 — Proposed: option P1 (slow tier), pending OQ-1.** The issue leaves P1–P5 to the owner. P1 changes no test and loses no coverage,
    and the measurement shows it meets AC 1 alone, so it is the conservative pick. *Assumption, flagged in the PR: the owner may prefer
    another option; P1 doesn't block any of them.*
*   **D2 — Slow means ≥ 200 s in a 12-job run here.** The cut-off gives a quick wall under 5 min with margin (§2.4). The list is fixed in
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
*   **D7 — Not done here:** P2 (shard `basm_obj_runtime`, which would cut the full-suite and CI floor from 20 min), P3 (narrower triggers),
    P5 (faster emulator). P2 is the natural follow-up; proposed in the PR, not filed.
*   **AC mapping**: AC 1 → D4 + T1 + measurement in §5; AC 2 → D3 + D6 (full tier unchanged, every test runs in the pre-PR full run and on master)
    + D5.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Tier name | `quick` | Short; says what it is; distinct from the existing `slow` decorator | `run_tests.py` `TIERS` |
| SLOW threshold | ≥ 200 s in a 12-job run | §2.4 | G13 / README text |
| SLOW members | the 16 modules in §2.4 | measured | `src/tests/e2e_areas.py` `SLOW` |
| CI e2e area job timeout | 60 minutes | D5 | `tests.yml` |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| OQ-1: Which option(s) from #200 to implement? This plan proposes **P1 (slow tier, `--tier quick`) + the CI area-job timeout 20 → 60 min (D5)**; alternatives P2 (shard `basm_obj_runtime`), P3 (narrower triggers), P5 (faster emulator), or a combination. Also: is the 200 s threshold / the 16-module SLOW list acceptable, and should the CI timeout fix stay in this story? | Decides which tests developers skip until the pre-PR run; P1 alone leaves the 20-min full-suite floor | AC text names the options but says "owner to choose"; the owner asked mid-run for a PR with the proposal before any implementation | repo owner — answer on the PR, then re-run `/grind 200` |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | SLOW list and the `quick` tier, with unit tests | — | `Medium` |
| `T2` | Docs: README Testing, CLAUDE.md, G13 | `T1`, `T3` | `Low` |
| `T3` | CI e2e area job timeout 60 minutes | — | `Low` |

### T1 — SLOW list and the `quick` tier

*   **Goal**: `python3 run_tests.py --group e2e --tier quick` (alone, with `--area`, or with `--changed REF`) runs every selected e2e module except
    those in `SLOW`, plus the happy ids of the slow ones, per §2.4.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_areas.py` (`SLOW` next to `HAPPY`, a module-level docstring note), `run_tests.py` (`TIERS`, `select_e2e`, the
    `--tier` help, the module docstring, the "left out" line in `main`), `src/tests/test_areas.py`, `src/tests/test_run_tests_e2e_options.py`,
    `src/tests/test_run_tests_changed.py`.
*   **Definition of Done**:
    *   `SLOW` holds exactly the 16 modules of §2.4; `quick` follows the §2.4 rules; `full` and `happy` select exactly what they did before;
    *   the runner prints the "slow modules left out" line only for the quick tier when it drops at least one module;
    *   `python3 run_tests.py --group unit < /dev/null` passes; `python3 run_tests.py --group e2e --tier quick --no-build --area compiler < /dev/null`
        passes (cheap real run).
*   **Tests expected** (unit, fake runners like the existing ones, no boots): every `SLOW` entry is a key of `MODULE_AREA` and appears once;
    quick drops a slow module that has no happy id; quick keeps only the happy ids of a slow module that has some; quick runs a non-slow
    module whole and an unmapped module whole; quick combines with `--area`, with `--changed` and with `--jobs`; happy ⊆ quick ⊆ full over the
    real map; the "left out" line appears for quick and not for full/happy; `--tier quick` is an accepted choice. Tests stay silent (G11);
    tests must not read `docs/` or `README.md`.
*   **Tests to modify**: None.

### T2 — Docs

*   **Goal**: the docs describe three tiers and the new development loop, and match the workflow's timeouts.
*   **Depends on**: `T1`, `T3`
*   **Complexity**: `Low`
*   **Pointers**: `README.md` "Testing" (tier list, command block, "Development loop", CI area timeout "10 minutes" → 60), root `CLAUDE.md`
    (test command block and the sentence on the development loop; CI section mentions of the e2e area job timeout if any),
    `docs/specs/memory/design-decisions.md` G13 (tiers: add `quick` and `SLOW` with the ≥ 200 s rule and "add a new slow module to SLOW";
    development loop D10 → `--changed origin/master --tier quick`; CI area timeout 60; a line in Trade-offs that the quick tier skips the BASM
    identity tests until the pre-PR full run).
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

---

## 5. Verification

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
| No unresolved Open Questions | No | OQ-1 (owner's choice of option) |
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
