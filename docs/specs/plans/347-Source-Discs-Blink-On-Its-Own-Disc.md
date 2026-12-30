# Source Discs: BLINK on Its Own Disc Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions, and verified facts.
> It contains no implementation code. The implementation agent discovers the **how** against live code. See §4.

---

## 1. Problem Statement

*   **Context**: `./makesrcdisc` exits with 1 on master, because the sources assigned to `srcbcc.bdd` (BCC, BLINK, RDR, PRE) are about
    28 sectors too long for one disc. `pages.yml` runs `./makesrcdisc` in its build step, so the Pages run of tag `bc64-v2.0`
    (run 52592585379) failed there and the web console was not deployed. No pull request check builds the source discs.
*   **Goal**: BLINK gets its own source disc `srcblink.bdd` (owner's choice), so that `./makesrcdisc` and the Pages build pass again,
    and a pull request that overflows a source disc fails its CI.
*   **In scope**: the disc split, its tests, one pull request CI step, and the texts that list the source discs.
*   **Out of scope**: any B or assembler source, `ftool mkdisc`, `scripts/make_web.py`, the release zip, the other CI jobs, creating
    tags and dispatching workflows.

Acceptance criteria (from the issue):

| AC | Text | Task |
| :--- | :--- | :--- |
| AC-1 | `./makesrcdisc` exits with 0, and every BCC, BLINK, RDR and PRE source is on a source disc | T1 |
| AC-2 | Each source disc has some free room left for growth | T1 |
| AC-3 | A check on pull requests fails when a source disc overflows | T2 |
| AC-4 | The docs and the places that list the source discs match the new layout | T1 |

### 1.1 Technical Summary

*   **Touched components**: `scripts/make_source_discs.py` (the disc table), `.github/workflows/tests.yml` (one step), docs and comments.
*   **New patterns / abstractions**: none.
*   **Infrastructure changes**: none in the repo settings; the `github-pages` environment already admits `master` and `bc*` tags.
*   **End-state observable behaviour**: `./makesrcdisc` writes four discs and exits with 0; the web console's Source group offers
    `srcblink.bdd` too; job `e2e-happy` goes red when a source disc overflows.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components

| Component | Technical Owner |
| :--- | :--- |
| Source disc builder, CI workflows, web console site | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
    SRC[tracked sources in src/bdos, src/bcc64, src/bc] --> MSD[makesrcdisc / make_source_discs.py]
    SYS[boot.sector, bdos.prg from the build] --> MSD
    MSD --> D1[srcbdos.bdd]
    MSD --> D2[srcbasm.bdd]
    MSD --> D3[srcbcc.bdd]
    MSD --> D4[srcblink.bdd - new]
    D1 & D2 & D3 & D4 --> WEB[make_web.py: Source group of the site]
    PAGES[pages.yml] --> MSD
    PAGES --> WEB
    PR[tests.yml, job e2e-happy - new step] --> MSD
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant PR as Pull request
    participant CI as tests.yml e2e-happy
    participant B as makesrcdisc
    PR->>CI: happy-path e2e (builds the ROM and the discs)
    CI->>B: build the source discs on the fresh outputs
    B-->>CI: exit 0, or exit 1 with the file that does not fit
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `scripts/make_source_discs.py` | `DISCS` maps each disc to its source patterns; the docstring lists the discs. | Change |
| `src/makesrcdisc` | Wrapper; its header comment names the three discs. | Change (comment only) |
| `scripts/tests/test_make_source_discs.py` | One test expects BLINK files on `srcbcc`. | Change (see T1) / add tests |
| `.github/workflows/pages.yml` | The comment above the build step names the discs. The commands are right as they are. | Change (comment only) |
| `docs/05-bdos.md` | Section "The source discs" (heading, disc count, contents) and the build command list. | Change |
| `docs/specs/memory/design-decisions.md` | G19 lists the source discs; G13 describes the CI jobs. | Change (T1: G19; T2: G13) |
| `.github/workflows/tests.yml` | Job `e2e-happy` runs on pull requests and builds the pipeline. | Change (one step) |
| `CLAUDE.md` | Describes what job `e2e-happy` runs. | Change (T2) |
| `scripts/tests/test_pages_workflow.py` | Structural test of a workflow read as text; the model for T2's test. | Reference |
| `scripts/make_web.py` | Puts every disc named `src*` in the Source group. | Reference, no change |

Not affected, checked: `README.md`, `docs/01-emulator.md`, `docs/08-web-console.md` and `src/web/index.html` do not give the full list.
The #327 note under the bc8186 decision in `design-decisions.md` (that `srcbcc.bdd` did not build then) is a historical record and stays.
`*.bdd` is already ignored by git, so the new disc needs no `.gitignore` entry.

### 2.4 Key Algorithms & Behaviour

**Disc contents after the change** (free sectors measured by the session's spike at `199f8c5`; for information, not to be pinned):

| Disc | Contents | Free sectors |
| :--- | :--- | :--- |
| `srcbdos` | unchanged | 240 |
| `srcbasm` | unchanged | 405 |
| `srcbcc` | the BCC sources, RDR, PRE (with the PREA module) | 387 |
| `srcblink` | the BLINK sources only | at least 1277 (the spike also had RDR on it) |

*   BLINK uses only the bdos libraries: its `#include` lines name no RDR or PRE file, and `blink.h` says "no RDR, PRE or BOFW".
*   The BLINK patterns keep the wildcard form, so future BLINK part files go to the new disc without an edit.
*   Everything else in the builder stays: the system lines of `work.bddmanifest`, the TextEd rules, the exit code and the error line.

**Pull request check**: job `e2e-happy` gets a step that runs `./makesrcdisc` in `src/`, after the happy-path tests, whose runner has
just built every input. It is the same command after the same four build scripts as in `pages.yml`, so it catches an overflow and any other
failure of the source disc build.
*   The step runs only when the earlier steps passed, and it comes after the two failure-only golden steps. Placed before them, a full
    disc would trigger a golden regeneration and upload a misleading golden artifact.
*   The job took 48 s in run 52588207385, with a 5-minute limit; the source disc build takes about a second.

---

## 3. Key Decisions & Assumptions

*   **Decision D-1**: BLINK moves to `srcblink.bdd`; BCC, RDR and PRE stay on `srcbcc.bdd`. The owner chose this.
*   **Decision D-2**: `srcblink.bdd` does not carry RDR, PRE or PREA, because BLINK does not use them (§2.4).
*   **Decision D-3**: AC-3 is a CI step in `e2e-happy`, not a unit test that plans the layout with stand-in system files. The step runs the
    real command of the Pages build, so it also protects that build.
*   **Decision D-4**: free room is reported by the builder's output and quoted in the PR. No test pins a number of sectors, files or discs
    (owner rule).
*   **Decision D-5**: deployment after the merge is the owner's step: run the `pages` workflow on `master` (`workflow_dispatch`) or push a new
    `bc64-v*` tag. Re-running the failed run of `bc64-v2.0` fails again, because that tag predates the fix. The PR text must say so.
*   **Decision D-6**: Size log skipped: estimated code-length change ≤ 2 % (estimate: 0 %, no program source changes).
*   **Decision D-7**: BOFW stays only on `srcbasm.bdd`, as today, although `bcc3.b` includes it too. The issue does not ask for it. The
    texts that describe `srcbcc` should not claim that it holds every library BCC uses.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| New disc name | `srcblink` (file `src/srcblink.bdd`) | Owner's instruction; the `src` prefix puts it in the Source group | `DISCS` in `scripts/make_source_discs.py` |
| CI job of the check | `e2e-happy` | Pull requests only, and it has the build outputs | `.github/workflows/tests.yml` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Move BLINK to `srcblink.bdd` and update the texts | — | `Low` |
| `T2` | Build the source discs in the pull request CI | `T1` | `Low` |

### T1 — Move BLINK to `srcblink.bdd` and update the texts

*   **Goal**: `./makesrcdisc` builds four source discs, with BLINK on its own disc, and every text that lists the discs says so.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `scripts/make_source_discs.py`, `src/makesrcdisc`, `scripts/tests/test_make_source_discs.py`,
    `.github/workflows/pages.yml` (comment), `docs/05-bdos.md`, `docs/specs/memory/design-decisions.md` (G19).
*   **Definition of Done**:
    *   `cd src && ./makesrcdisc` exits with 0 on the existing build outputs, skips no source, and prints free sectors above 0 for each of
        the four discs (AC-1, AC-2).
    *   The disc contents match §2.4 and D-2.
    *   The builder's docstring, the `src/makesrcdisc` header, the `pages.yml` comment, both places in `docs/05-bdos.md` and G19 name the four
        discs with the right contents (AC-4), including which discs carry `PREA.BAS` and D-7. A search for `srcbcc` finds no other stale list.
    *   No command in `pages.yml` changes.
    *   `python3 scripts/make_web.py` succeeds on the built tree and its output holds `srcblink.bdd` in the `source` group.
*   **Tests expected** (own module: `scripts/tests/test_make_source_discs.py`, unit, no build needed):
    *   `srcblink` takes the BLINK sources, part file included, and `srcbcc` takes none of them.
    *   Every tracked B, header and assembler source in `src/bcc64` is on at least one source disc.
    *   A future BLINK part file matches the patterns of `srcblink` without an edit.
*   **Tests to modify**:
    *   `scripts/tests/test_make_source_discs.py :: SourceDiscPatternTests.test_srcbcc_takes_the_split_compiler_and_linker_files`: it expects
        `BLINK.B` and `BLINKLAY.B` on `srcbcc`, which D-1 changes. Remove only these two names (the test may be renamed to match); the BCC names stay.

### T2 — Build the source discs in the pull request CI

*   **Goal**: a pull request whose sources overflow a source disc gets a red `e2e-happy` job.
*   **Depends on**: `T1` (before it, the new step fails)
*   **Complexity**: `Low`
*   **Pointers**: `.github/workflows/tests.yml` (job `e2e-happy`), `scripts/tests/test_pages_workflow.py` (reference), `CLAUDE.md` (the
    `tests` workflow section), `docs/specs/memory/design-decisions.md` (G13, the CI bullet).
*   **Definition of Done**:
    *   The step runs `./makesrcdisc` in `src/`, placed as in §2.4; its failure fails the job and does not start the golden steps (AC-3).
    *   The other jobs, triggers and timeouts are unchanged.
    *   `CLAUDE.md` and G13 say that `e2e-happy` also builds the source discs.
*   **Tests expected** (own module: a new `scripts/tests/test_tests_workflow.py`, unit): a structural test, in the style of
    `test_pages_workflow.py` and reusing its helpers where possible. In the pull-request job, `./makesrcdisc` runs after the e2e run that
    builds the outputs and after the failure-only golden steps, and its failure is not ignored. It must not pin the number of steps.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: the outputs in `src/` are complete; `cd src && ./makesrcdisc` exits with 0 and lists four discs with free sectors.
*   **Site**: `python3 scripts/make_web.py` succeeds and publishes `srcblink.bdd`.
*   **Overflow check**: the failure path is already evidenced by run 52592585379 (a full disc makes `./makesrcdisc` exit with 1). On the PR, the
    new step must appear in job `e2e-happy` and be green.
*   **Impacted test scope**:
    *   (a) Selector: `src/makesrcdisc` and `.github/workflows/tests.yml` are global paths, so `--changed` selects **every** e2e module, although
        the first changes only a comment and no program changes. The other paths select none.
    *   (b) Own modules, in `scripts/`: `python3 -m unittest tests.test_make_source_discs` (T1) and `python3 -m unittest tests.test_tests_workflow` (T2).
        `tests.test_pages_workflow` and `tests.test_make_web` must stay green.
    *   (c) Delivery, once: `python3 run_tests.py --group unit`, then `python3 run_tests.py --group e2e --changed origin/master --tier quick`
        (`scripts/verify.sh`). No full-tier run.
*   **After the merge (owner)**: dispatch `pages` on `master` or push a new tag (D-5), and check that the site's drive picker offers
    `srcblink.bdd` under Source.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | No assumptions |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 follows T1, because its step is red without it |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed in `Tests to modify` | Yes | One test (T1); the other tests naming the discs use `srcbdos`/`srcbasm`, or `srcbcc` for BCC and PREA files only |
| Required infra reflected (toggle, Service Bus) | N/A | |

**Self-review note**: The cause was confirmed in the log of the failed Pages run, and the include lines of BLINK were checked, so RDR, which the
spike had put on `srcblink`, is left off. The free sector figures come from the session's spike; T1 repeats the real build. Take care with the
position of the new CI step relative to the failure-only golden steps.

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
