# Interactive web console: Pages deploy, how-to and AC check (roadmap step 7) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

---

## 1. Problem Statement

*   **Context**: #6 asks for the BC64 running in a web browser as an interactive console. The owner split the work into
    roadmap steps (`docs/analysis/10-web-console-roadmap.md`); steps 1–6 are merged on `master`: the spike #263 (PR #287),
    the machine move #275 (PR #288), host-managed media #276 (PR #290), `bc64_web.py` #277 (PR #291), the site build
    `scripts/make_web.py` #278 (PR #292) and the page MVP in `src/web/` #279 (PR #293, master `566c007`). The design is
    `docs/analysis/09-web-console.md` (option A: Pyodide in a module worker, sliced loop, keyboard `IN` rewind). The owner
    narrowed #6 to **roadmap step 7 only** (story comments): `.github/workflows/pages.yml`, the "How to build and run the web
    console" section in `docs/01-emulator.md`, the Pyodide G entry in the design decisions, and the AC checked by hand.
    **Chrome only** (owner 2026-12-10), so the roadmap's "three browsers" check is moot.
*   **What is missing on master**: no workflow publishes the site (nothing deploys `dist/web/`); `docs/01-emulator.md` has the
    "Web machine" reference and one paragraph on `src/web/`, but no how-to section; `docs/specs/memory/design-decisions.md`
    has E18/E19 (media from the host, keyboard rewind) but no Global entry for the web console's runtime and deployment
    (Pyodide, CDN, Chrome only, Pages); the roadmap's "Done" column is still all `–`; the AC have not been checked as a whole.
*   **Goal**: a GitHub Pages workflow that builds the pipeline and the site on `bc64-v*` tags and on `workflow_dispatch` and
    deploys it; the how-to section; decision G19; the roadmap marked done; every AC of #6 checked in Chromium against a
    locally built site, with the results reported for the PR.
*   **In scope**: `.github/workflows/pages.yml` (new) and a release-suite test of its structure; the e2e area rule for the new
    workflow file (+ its unit test + the README area-table row); docs: `docs/01-emulator.md` (how-to section),
    `README.md` (Releases paragraph + area row), root `CLAUDE.md` (CI paragraph), `docs/specs/memory/design-decisions.md`
    (G19), `docs/analysis/10-web-console-roadmap.md` (Done marks, Chrome-only note); a one-off, uncommitted AC check.
*   **Out of scope**: any change to `src/web/*`, `scripts/make_web.py`, `src/bc64.py`, `src/bc64/*`, `run_tests.py`,
    `tests.yml`, `release.yml`; a committed browser test (owner 2026-12-09, roadmap "Not in this plan"); turning on GitHub
    Pages, the `github-pages` environment rules, running `workflow_dispatch` and pushing a tag (owner steps; the PAT cannot
    dispatch, 403); Firefox/Safari (moot, owner 2026-12-10); polish issues #264–#273 and the `exit`-ejects-drives issue #289.

### 1.1 Technical Summary

*   **Touched areas**: `.github/workflows/pages.yml` (new); `scripts/tests/` (new structural test of the workflow);
    `src/tests/e2e_areas.py` (one pattern added to the existing "selects no area" rule) and `src/tests/test_areas.py` (new
    trigger test); docs (`docs/01-emulator.md`, `README.md`, `CLAUDE.md`, `design-decisions.md`, roadmap).
*   **New patterns / abstractions**: none in code. The workflow mirrors `release.yml`'s build job (checkout, Python 3.14,
    `pip install -e .`, the four build scripts in `src/`, clean-tree guard) and adds GitHub's standard Pages pair
    (`actions/upload-pages-artifact` → `actions/deploy-pages`).
*   **Infrastructure changes**: a new GitHub Actions workflow. Its first live run needs owner repo settings (Pages source
    "GitHub Actions"; the `github-pages` environment must admit the `master` branch and `bc64-v*` tags). Listed for the PR, not done by the run.
*   **End-state observable behaviour**: pushing a `bc64-v*` tag (or a manual dispatch on `master`) builds the ROM and discs,
    runs `scripts/make_web.py`, and deploys `dist/web/` to GitHub Pages; the page boots to `A>`. A developer can follow the
    how-to section to build and serve the console locally. Edits to `pages.yml` select no e2e area.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `.github/workflows/pages.yml` (new) | repo owner (bcichonski) |
| `scripts/make_web.py`, `src/web/*` (reused, unchanged) | repo owner |
| `src/tests/e2e_areas.py` (rule table) | repo owner |
| GitHub Pages settings, `github-pages` environment | repo owner (settings, outside the repo) |

#### C2 diagram

```mermaid
flowchart LR
  tag["push tag bc64-v*  /  workflow_dispatch"] --> build
  subgraph pages.yml
    build["job build: checkout, Python 3.14, pip install -e ., src/ build scripts, clean-tree guard, make_web.py"] --> art[("Pages artifact: dist/web/")]
    art --> deploy["job deploy: deploy-pages (environment github-pages)"]
  end
  deploy --> site["GitHub Pages site (project URL, relative paths)"]
  site --> chrome["Chrome: index.html, app.js, module worker.js"]
  chrome --> cdn["jsDelivr CDN: Pyodide 314.0.8, xterm 6.0.0 (pinned)"]
  chrome --> assets["site assets: bc64py.zip, rom/, discs/, manifest.json"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant O as owner
  participant GH as GitHub Actions
  participant B as build job
  participant D as deploy job
  participant P as GitHub Pages
  O->>GH: push bc64-v* tag (or dispatch on master)
  GH->>B: run (contents: read)
  B->>B: pip install -e . ; buildos, buildtools, buildapps, makedisc ; tree clean
  B->>B: python scripts/make_web.py  → dist/web/
  B->>GH: upload-pages-artifact (path dist/web)
  GH->>D: run (pages: write, id-token: write, env github-pages)
  D->>P: deploy-pages
  P-->>O: page_url
```

### 2.2 External Contracts & Evidence

`N/A — Internal story.` No external API is called from repo code. The GitHub Actions used by the workflow are pinned by
major version and their inputs/permissions were checked against their sources (recorded in §3.1 as locked values, not as
contract evidence): `actions/upload-pages-artifact` latest release `v5.0.0` (2026-04-10), its `action.yml` has input `path`
(required, the directory of static assets), `retention-days` (default 1) and `include-hidden-files` (default false; dot files
are excluded); `actions/deploy-pages` latest release `v5.0.1` (2026-09-01), its README requires `pages: write` and
`id-token: write` on the deploying job, recommends a separate job that `needs` the build job and the `github-pages`
environment, and exposes output `page_url`. `actions/configure-pages` (`v6.0.0`) is not needed (see D4).

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Browsers for the AC check | Roadmap step 7: "all AC checked by hand in three browsers" | Owner 2026-12-10 (story comment 3, doc 09 §9 item 9): Chrome only | Firefox/Safari checks | Chrome only (Chromium via Playwright in the sandbox); the roadmap text is corrected (T3); the PR says Firefox/Safari are moot. |
| "Checked by hand" | Roadmap / doc 09 §6: checked by hand, no browser test (owner 2026-12-09) | Orchestrator: Chromium + Playwright available, jsDelivr unblocked | Manual vs scripted | A one-off scripted Chromium session (uncommitted, scratchpad) stands in for the hand check; nothing is committed as a browser test (D7). |
| AC 1 discs | AC 1 names only `os.bdd` | TextEd and the game are on `utils.bdd` (doc 09 §5) | Second disc | Already decided in doc 09 §5 and implemented by #279: power-on `os.bdd` in A + `utils.bdd` in B. The AC check uses that default. |
| Tests touching workflow text | Owner rule: no tests that parse docs text | Precedent `scripts/tests/test_make_release.py` reads `release.yml` | Is a workflow structural test allowed | A workflow is CI code, not docs; follow the precedent (D6). No docs text is tested. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `.github/workflows/pages.yml` | the Pages build + deploy workflow | New |
| `.github/workflows/release.yml` | model for triggers, checkout, Python setup, build and clean-tree guard | Reference |
| `scripts/make_web.py` | builds `dist/web/` (default `--out`); needs the build outputs and git (`rev-parse HEAD`, `ls-files src/web`) | Reference |
| `scripts/tests/test_make_release.py` (`test_release_workflow_runs_makedisc_before_packaging`) | precedent for a text-level structural test of a workflow file | Reference |
| `scripts/tests/` (e.g. beside `test_make_web.py`) | home of the new structural test of `pages.yml` (release suite) | New test |
| `src/tests/e2e_areas.py` (`RULES`, the first rule with `release.yml`) | `pages.yml` is today an unknown path, so any edit to it selects **all** e2e areas on master | Change |
| `src/tests/test_areas.py` (`TriggerTests`) | trigger-rule unit tests | New test method |
| `README.md` ("Testing" area table; "Releases") | area table row; one paragraph on the Pages workflow and the owner's setup | Change |
| `docs/01-emulator.md` ("Web machine" end, before "Known quirks"; "Running it") | the new how-to section | Change |
| `CLAUDE.md` ("CI") | one paragraph on the `pages` workflow, like the `release` paragraph | Change |
| `docs/specs/memory/design-decisions.md` (Global, after G18) | new G19 | Change |
| `docs/analysis/10-web-console-roadmap.md` | status line, "Done" column, step 7 browser text | Change |
| `src/web/*`, `src/bc64/bc64_web.py` | what the AC check exercises | Reference (no change) |

### 2.4 Key Algorithms & Behaviour

*   **Workflow triggers**: `push` of tags matching `bc64-v*`, and `workflow_dispatch` (no inputs). Both build **and deploy**.
    No `pull_request`, no branch push, no schedule. Dispatch is available only once the file is on `master` (GitHub rule,
    same as `release.yml`); the owner can use it for the first deployment before the next tag.
*   **Build job** (mirrors `release.yml`'s build job, minus tests and zip): checkout (default depth is enough: `make_web.py`
    needs only `HEAD` and `ls-files`), Python 3.14 with pip cache on `pyproject.toml`, `pip install -e .`, then in `src/`
    `./buildos && ./buildtools && ./buildapps && ./makedisc` with `set -euo pipefail`, then the same clean-tree guard as
    `release.yml` (fails with an `::error::` when the build changed or left tracked/untracked files), then
    `python scripts/make_web.py` (stdin from `/dev/null`, as the repo's workflows do), then upload `dist/web` with
    `actions/upload-pages-artifact`. The site has no dot files, so the default hidden-file exclusion loses nothing.
*   **Deploy job**: `needs` the build job; permissions `pages: write` + `id-token: write`; environment `github-pages` with the
    URL from the deploy step's `page_url`; one step `actions/deploy-pages`.
*   **Permissions**: workflow default `contents: read`; only the deploy job gets the Pages permissions.
*   **Concurrency**: one group for Pages deployments, `cancel-in-progress: false`. A running deployment is never cut off.
    GitHub keeps at most one pending run per group: a newer tag or dispatch replaces an older pending run (which is
    cancelled), so only the newest waiting ref deploys. That is acceptable here (the newest site wins); no multi-run queue.
*   **No tests in `pages.yml`**: the page itself has no automated browser test (owner), and doc 09 §3.7 lists exactly
    build → `make_web.py` → upload → deploy. The same tag also runs `release.yml` (build, unit + happy e2e, zip, release),
    but the two workflows are **independent**: the Pages deploy depends only on its own build job, so a tag can deploy the
    site even when the release tests fail. There is no guarantee that a deployed site matches a successful release.
*   **Site paths**: the page uses only relative URLs (`worker.js`, `manifest.json`, `rom/…`, `discs/…`) and absolute https CDN
    URLs, so it works under the Pages project path (`/<repo>/`) without a base-path step.
*   **e2e area rule**: `.github/workflows/pages.yml` joins the existing first rule (with `docs/*`, `scripts/*`,
    `.github/workflows/release.yml`), which selects no area. `tests.yml` stays in the "all areas" rule.
*   **AC check (one-off)**: follows the new how-to section literally (build, `make_web.py`, `python3 -m http.server -d
    dist/web`), then drives headless Chromium (Playwright, preinstalled; jsDelivr reachable) against `http://localhost:<port>/`:
    *   AC 1: page loads Pyodide and boots the ROM with `os.bdd` (A) + `utils.bdd` (B) to the `A>` prompt;
    *   AC 2: typing works like the console, through the real keyboard path: keystrokes go to the focused xterm terminal
        (Playwright keyboard input into the terminal, which reaches `term.onData`). The "Try" command chips call
        `sendKeys` directly and bypass xterm's keyboard handler, so they do not count as evidence. Covered: shell commands
        (`ls`, `b:` then `ls`), TextEd started, a line typed and edited (e.g. a character deleted with Backspace) and the
        edit visible, then quit; the game (`theodore`) started, a valid stop number (0..99) typed and the game's response
        seen, then left with `100` ("Bye!");
    *   AC 3: a disc write (e.g. a file saved from TextEd or copied with a shell command) shows in a later listing in the
        same session, the drive's *Download* gives a 262144-byte image, and that image, booted in the console
        (`bc64.py --disk-a/--disk-b`, headless) lists the new file;
    *   AC 4: no file under `src/bc64.py`, `src/bc64/`, `src/bc8183_isa.py` changes on the branch (git diff vs `origin/master`),
        the unit group passes (it covers the console and the shared CPU/device code), **and** one native console smoke:
        `bc64.py` with the ROM and no headless options, run in a pseudo-terminal (e.g. a scratchpad script using Python's
        `pty`, outside the repo), answers the `Disk A name:` / `Disk B name:` prompts with temp copies of `os.bdd` /
        `utils.bdd`, types `ls` at `A>` and sees the listing; the process is then stopped cleanly;
    *   AC 5: the how-to section exists and the commands in it were the ones used for this check.
    *   Avoid bdos `exit` in the session (after `exit` the web drives are empty, known issue #289); if it is used, report it
        as that issue, not as an AC failure.
    *   The result (pass/fail per AC, Chromium version, Pyodide version, any console errors) is returned to the orchestrator
        for the PR body. Nothing from the check is committed.

---

## 3. Key Decisions & Assumptions

*   **D1 — Scope is roadmap step 7 only** (owner, story comment 2). No page or emulator code changes; defects found by the AC
    check are reported (issue/PR note), not fixed in this story, unless the fix is in a file this plan changes.
*   **D2 — Chrome only** (owner 2026-12-10). The AC check runs in Chromium; Firefox/Safari are moot and the PR says so.
*   **D3 — Both triggers deploy.** A tag deploys the site built from that tag; a dispatch deploys the dispatched ref
    (normally `master`) as an explicit owner action, e.g. the first deployment before the next tag. So the `github-pages`
    environment must admit both the `master` branch and `bc64-v*` tags (A1).
*   **D4 — No `actions/configure-pages`.** The site needs no base-path rewrite (relative URLs) and no Jekyll; leaving it out
    removes a step that only reads/enables settings the owner sets by hand.
*   **D5 — No tests and no zip in `pages.yml`.** Doc 09 §3.7 lists the steps (build → `make_web.py` → upload → deploy).
    `release.yml` runs the tests on the same tag, but independently: it does not gate the Pages deploy, and the docs must
    not claim that a deployed site always matches a successful release (§2.4).
*   **D6 — One structural test of `pages.yml`** in the release suite (`scripts/tests/`), following the `release.yml`
    precedent: it reads the workflow as text (no YAML library; `parsy` is the only dependency, G10) and checks behaviour that
    matters: the `bc64-v*` tag trigger and `workflow_dispatch`; no `pull_request` trigger; the four build scripts run, and
    `make_web.py` runs after `./makedisc`; the upload step names `dist/web`; the deploy step uses `actions/deploy-pages`
    with `pages: write` and `id-token: write` and the `github-pages` environment. No count pins, no docs text.
*   **D7 — No committed browser test** (owner 2026-12-09, roadmap "Not in this plan"). The AC check is a scratchpad
    Playwright script, run once; its results go to the PR.
*   **D8 — `pages.yml` selects no e2e area** (added to the first rule of `src/tests/e2e_areas.py`, like `release.yml`),
    with a new `TriggerTests` method and a README area-table row. Rationale: unknown paths select all areas (~50 min on a
    master push); a deploy workflow cannot change an e2e result. The existing test methods are not edited.
*   **D9 — Design decision G19** (Global, after G18; G19 is the next free G number, checked): "The web console runs the
    Python emulator under Pyodide in a module Web Worker, served as a static site". Purpose/Rationale/Usage/Trade-offs, the
    file's format. Content: option A (Pyodide 314.0.8, Python 3.14; the same `bc64` package as the console, zipped by
    `make_web.py`), module worker + sliced loop + keyboard rewind (links to E18/E19); browser-runtime dependencies Pyodide
    and xterm.js 6.0.0 from jsDelivr at pinned versions (xterm with SRI, Pyodide without), so G10 (host toolchain, `parsy`
    only) is unaffected; no npm/bundler/Node step; static site built by `make_web.py`, deployed by `pages.yml` on `bc64-v*`
    tags and dispatch; Chrome only for now; no browser test (hand/one-off check). Trade-offs: needs the CDN (vendoring is a
    later option), ~10 MB first load, disc changes live only in the tab (IDBFS is #266), Firefox/Safari unsupported.
*   **D10 — How-to section** in `docs/01-emulator.md`: a `##` section titled "How to build and run the web console",
    placed after the I/O devices section (after "Web machine", before "Known quirks"), short: prerequisites for a fresh
    checkout (a Git clone, because `make_web.py` reads the commit and the tracked page files; Python 3.10 or later;
    `pip install -e .` at the repo root; Chrome; network for the CDN; served over HTTP, not `file://`, because the worker
    is a module worker), the commands with their working directories (build in `src/`: `./buildos && ./buildtools &&
    ./buildapps && ./makedisc`; then from the repo root `python3 scripts/make_web.py` and `python3 -m http.server -d
    dist/web`) and the URL to open, what the
    page does at power-on (A `os.bdd`, B `utils.bdd`), media changes only at a command prompt and session-only disc
    writes with *Download* (links to E18/E19 and the "Web machine" subsection instead of repeating them), and deployment
    (`pages.yml` on `bc64-v*` tags / dispatch; the owner's settings: Pages source "GitHub Actions", and the `github-pages`
    environment admits the `master` branch and `bc64-v*` tags). "Running it" gets a one-line pointer to it.
*   **D11 — Other docs**: `README.md` "Releases" gets one paragraph on `pages.yml` and the owner's setup (Pages source
    "GitHub Actions"; the `github-pages` environment admits the `master` branch and `bc64-v*` tags), and the area table a
    row "the Pages workflow"
    → none; root `CLAUDE.md` "CI" gets one paragraph on the `pages` workflow beside the `release` one.
*   **D12 — Roadmap**: T3 dates the status line 2026-12-10, fills the "Done" column for steps 1–6 with PRs #287, #288, #290,
    #291, #292, #293, and changes step 7's "in three browsers" to "in Chrome (Chrome only, owner 2026-12-10)". Step 7 is
    marked done only by T5, after T4 reports every AC as passing. No other roadmap content changes.
    **Step 7's Done mark carries no PR number (A2)**: in /grind the PR is opened only at finalize, after every task is
    Done, and no commit follows it, so T5 cannot know the number. T5 writes `✅` alone in step 7's "Done" cell (the done
    mark of the sister roadmap `08-self-hosted-roadmap.md`, there followed by a number), and the status line says that
    steps 1 to 7 are done and that step 7's PR is the one that closes #6 (GitHub links it from the issue). Rejected
    alternatives: guessing the next number (issues and PRs share one counter, any new issue or PR breaks it); "this PR"
    (false once merged); writing the number at finalize (needs a commit after the PR is open, which the run does not do).
*   **D13 — Size log skipped**: estimated code-length change of the BC64 programs is 0 % (YAML, docs, Python tests and one
    pattern in a Python rule table; no `.b`/`.basm`/ROM change), so it is ≤ 2 %.
*   **D14 — Test scope in /grind** (owner rule: unit + `--changed origin/master --tier quick` + the story's new tests).
    The story is not "scripts/docs only": T2 edits `src/tests/e2e_areas.py`, which is e2e infrastructure and selects
    **all** areas. So the waves and finalize run `python3 run_tests.py --group unit < /dev/null` (release suite,
    `src/tests/test_areas.py`, the emulator suites) and `python3 run_tests.py --group e2e --tier quick --changed
    origin/master < /dev/null` on the combined patch (it builds first). Never the full suite or a full-tier area. The
    browser part is the one-off AC check (T4).
*   **Assumption A1 (not blocking)**: when Pages uses "GitHub Actions" as source, the `github-pages` environment's default
    deployment rule admits only the default branch, so tag deployments need a tag rule. When the owner switches the rule
    to "Selected branches and tags", both `master` (manual dispatch) and `bc64-v*` (tags) must be listed, or one of the
    two triggers stops deploying. This is an owner setting outside the repo; the docs and the PR list it as a step to
    check. If it is not needed, the instruction is harmless. It does not affect any file in this story.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Workflow file / name | `.github/workflows/pages.yml`, workflow name `pages` | roadmap step 7, doc 09 §3.7 | workflow |
| Triggers | `push: tags: ["bc64-v*"]` and `workflow_dispatch` | roadmap step 7 | workflow |
| Checkout / Python | `actions/checkout@v5`, `actions/setup-python@v6`, Python `3.14`, pip cache on `pyproject.toml` | same as `tests.yml` / `release.yml` | build job |
| Build command | `./buildos && ./buildtools && ./buildapps && ./makedisc` in `src/`, then the clean-tree guard | same as `release.yml` | build job |
| Site command / path | `python scripts/make_web.py` → `dist/web` | `make_web.py` default `--out` | build job |
| Upload action | `actions/upload-pages-artifact@v5`, `path: dist/web` | latest release v5.0.0 | build job |
| Deploy action | `actions/deploy-pages@v5`, step id used for `page_url` | latest release v5.0.1 | deploy job |
| Permissions | workflow `contents: read`; deploy job `pages: write`, `id-token: write` | deploy-pages README | workflow |
| Environment | `github-pages`, url = deploy `page_url` | deploy-pages README | deploy job |
| Concurrency | one Pages group, `cancel-in-progress: false` (a newer run replaces an older *pending* one) | never cut off a running deployment; newest site wins | workflow |
| Workflow lint | `docker run --rm -v "$PWD":/repo -w /repo rhysd/actionlint:latest .github/workflows/pages.yml` exits 0 | reproducible GitHub Actions syntax check; image pulls in the sandbox (actionlint 1.7.12, checked: `release.yml` and `tests.yml` pass) | T1 DoD, §5 |
| Timeouts | build 15 min, deploy 10 min | `release.yml` build is 15 min incl. tests | jobs |
| e2e area of `pages.yml` | none (first rule of `RULES`) | D8 | `src/tests/e2e_areas.py` |
| Decision id | `G19` | next free Global number | `design-decisions.md` |
| Browsers | Chrome only | owner 2026-12-10 | docs, G19, PR |
| Size log | skipped (0 %) | owner 2 % rule | — |

### 3.2 Open Questions

No open questions. (Browsers: closed by owner comment 3. Discs at power-on: closed by doc 09 §5 / #279. Browser test:
closed by owner 2026-12-09. Deploy on dispatch: closed by roadmap step 7 text "build on `bc64-v*` tags and
`workflow_dispatch`, deploy to GitHub Pages". Repo settings: owner steps by the roadmap's own text.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `pages.yml` workflow + release-suite structural test | — | `Medium` |
| `T2` | e2e area rule for `pages.yml` + trigger test + README area row | — | `Low` |
| `T3` | Docs: how-to section, G19, README/CLAUDE.md paragraphs, roadmap | `T1` | `Medium` |
| `T4` | One-off AC check in Chromium against a local site (uncommitted) | `T3` | `Medium` |
| `T5` | Mark roadmap step 7 done after a passing AC check | `T4` | `Low` |

### T1 — `pages.yml` workflow + release-suite structural test

*   **Goal**: a Pages workflow that builds the pipeline and the site and deploys it, as in §2.4 and §3.1, with a test that keeps
    its essential structure.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `.github/workflows/release.yml` (model: header comment style, triggers, checkout, setup-python, install,
    build step with the clean-tree guard), `scripts/make_web.py` (default output `dist/web/`),
    `scripts/tests/test_make_release.py` (`test_release_workflow_runs_makedisc_before_packaging`, the precedent).
*   **Definition of Done**:
    *   `.github/workflows/pages.yml` exists with a short header comment (what it does, that dispatch needs the file on
        `master`, and that turning on Pages and the environment rule are the owner's steps); the values of §3.1; a build job
        and a deploy job as in §2.4; LF line endings.
    *   The workflow passes a reproducible GitHub Actions syntax check: `docker run --rm -v "$PWD":/repo -w /repo
        rhysd/actionlint:latest .github/workflows/pages.yml` (from the repo root) exits 0 with no findings. If the image or
        Docker is unavailable, the check is **unmet** and T1 is not Done (report it as a blocker; a written report does not
        replace the check). Nothing is added to the repo's dependencies.
    *   A new structural test in the release suite (`scripts/tests/`) covers the behaviours in D6 and passes; it reads the
        file from the repo root like the precedent.
    *   No other workflow, script or page file changes.
*   **Tests expected**: release suite (unit): the tag and dispatch triggers present and no `pull_request` trigger; build
    scripts before `make_web.py`; upload of `dist/web`; deploy job with `actions/deploy-pages`, the two Pages permissions and
    the `github-pages` environment. Run `cd scripts && python3 -m unittest discover -s tests -t . -p "test_*.py"`, plus the
    actionlint command above.
*   **Tests to modify**: None.

### T2 — e2e area rule for `pages.yml` + trigger test + README area row

*   **Goal**: an edit to `.github/workflows/pages.yml` selects no e2e area (D8).
*   **Depends on**: `—`.
*   **Complexity**: `Low`.
*   **Amended in**: `A1` (`Tests to modify` names `src/tests/e2e_areas.py`, which test-guard protects as a path under
    `src/tests/`).
*   **Pointers**: `src/tests/e2e_areas.py` (`RULES`, the first rule that lists `.github/workflows/release.yml`; the `src/web/*`
    rule from #279 shows the comment style), `src/tests/test_areas.py` (`TriggerTests`, e.g. `test_web_page_changes_trigger_nothing`
    as the model for a new method), `README.md` "Testing" area table (the `src/web/` row).
*   **Definition of Done**: `.github/workflows/pages.yml` is in the first rule's patterns; `tests.yml` still selects all areas;
    a new `TriggerTests` method asserts that `pages.yml` selects no area (and, in the same method, that `tests.yml` still
    selects all); the README area table has a row for the Pages workflow → none; no existing test method is edited. The
    only change to `src/tests/e2e_areas.py` is the one added pattern in the first `RULES` entry (no other rule, module map
    or tier entry changes); `src/tests/test_areas.py` only gains the new method.
*   **Tests expected**: unit (`src/tests/test_areas.py`): the new method passes and every existing `TriggerTests` method
    still passes. Run `cd src && python3 -m unittest tests.test_areas`.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: RULES` (first entry, the "selects no area" rule) — D8: `.github/workflows/pages.yml`
        is added to its patterns. This is a data change to the e2e area selector, not a test case, but the file lives
        under `src/tests/`, which test-guard treats as test paths. No existing test case's assertion changes.

### T3 — Docs: how-to section, G19, README/CLAUDE.md paragraphs, roadmap

*   **Goal**: the docs describe how to build, run and deploy the web console, and record its standing design decision.
*   **Depends on**: `T1` (the docs describe the workflow as built).
*   **Complexity**: `Medium`.
*   **Pointers**: `docs/01-emulator.md` ("Running it"; "Web machine (`bc64_web.py`)" and the `src/web/` paragraph after it;
    "Known quirks"), `docs/specs/memory/design-decisions.md` (Global section: G18's format, then "## Emulator"; E18/E19 for
    links), `README.md` ("Releases" paragraph on `release.yml`), `CLAUDE.md` ("CI", the `release` paragraph),
    `docs/analysis/10-web-console-roadmap.md` (status line, "Done" columns, step 7 row), `docs/analysis/09-web-console.md`
    §3.7, §5 and §9 (content source; not edited).
*   **Definition of Done**:
    *   `docs/01-emulator.md` has the section of D10, short (a reader can build, serve and open the console from it alone),
        and "Running it" points to it. The commands in it are exactly the ones T4 runs.
    *   `design-decisions.md` has G19 per D9 in the Global section after G18, in the Purpose/Rationale/Usage/Trade-offs
        format, linking E18 and E19 and naming G10 as unaffected.
    *   `README.md` "Releases" and `CLAUDE.md` "CI" each have one paragraph per D11 (the README also says where the console
        goes live and that GitHub only offers dispatch for files on `master`).
    *   The roadmap is updated per D12 (steps 1–6 Done marks, status line, step 7's browser text), nothing else in it;
        step 7 is **not** marked done here (T5 does that after T4 passes).
    *   The how-to and README/CLAUDE.md paragraphs describe `pages.yml` and `release.yml` as independent (D5) and give the
        environment rule as `master` + `bc64-v*` (A1).
    *   Docs style of the repo: plain, short sentences; no tests read any of this text (owner rule).
*   **Tests expected**: none (docs only; owner rule: no tests pinned to docs).
*   **Tests to modify**: None.

### T4 — One-off AC check in Chromium against a local site (uncommitted)

*   **Goal**: every AC of #6 is checked once in Chromium on the branch's sources, following the how-to section, and the
    results are reported for the PR (the "checked by hand" step of the roadmap).
*   **Depends on**: `T3`.
*   **Complexity**: `Medium`.
*   **Pointers**: the how-to section from T3; `src/web/app.js` / `index.html` (terminal, status line, drive panel with
    *Download*), `src/web/worker.js`; Playwright for Node is installed globally (`npm ls -g`: `playwright`), browsers in
    `PLAYWRIGHT_BROWSERS_PATH=/ms-playwright` (chromium); `src/web/app.js` (`term.onData(sendKeys)` is the keyboard path;
    the `.chip` buttons call `sendKeys` directly and do not count for AC 2); `src/tests/test_e2e_theodore.py` (the game's
    prompt "Type train stop number (0..99) or 100 to quit", its responses and "Bye!"); `src/bc64.py` (headless options
    `--disk-a`, `--disk-b`, `--output`, `--max-instructions` to read a downloaded image back; the interactive mode with the
    disc prompts for the native smoke, cf. `src/bc64/tests/test_bc64_cli.py`); the #279 progress notes describe a similar
    smoke.
*   **Definition of Done**:
    *   Build in `src/`, `python3 scripts/make_web.py`, serve `dist/web` with `python3 -m http.server` on a free local port,
        exactly as documented. The server is stopped afterwards; `git status` is clean (`dist/` is ignored; no build output
        tracked).
    *   A scratchpad Playwright script (outside the repo; never committed) runs the checks of §2.4 "AC check" for AC 1–3,
        typing into the focused xterm terminal (not the chips): shell commands, a TextEd edit, a game guess with the game's
        response, then `100`.
    *   AC 4: the source diff and the unit group as in §2.4, plus the native console smoke in a pseudo-terminal (scratchpad
        script, temp disc copies) that answers both disc prompts and sees an `ls` listing. AC 5 as in §2.4.
    *   The task returns a short report: per AC pass/fail with the evidence (terminal text seen, the TextEd edit and the game
        response, downloaded image size and the console listing of the new file, the native console smoke's listing,
        Chromium and Pyodide versions, page console errors if any). A failure caused by the
        page or emulator is reported with its evidence as a defect (not fixed here, D1); a failure caused by T1–T3 is fixed
        in that task's files.
    *   No file is added or changed in the repo by this task.
*   **Tests expected**: none committed (D7). The unit group (`python3 run_tests.py --group unit < /dev/null`) passes on the
    branch (AC 4 evidence).
*   **Tests to modify**: None.

### T5 — Mark roadmap step 7 done after a passing AC check

*   **Goal**: the roadmap shows step 7 (#6) as done only once the AC check has passed.
*   **Depends on**: `T4` (its report must show every AC passing).
*   **Complexity**: `Low`.
*   **Amended in**: `A2` (the Done mark carries no PR number; D12).
*   **Pointers**: `docs/analysis/10-web-console-roadmap.md` (step 7 row's "Done" cell; the status line written by T3);
    `docs/analysis/08-self-hosted-roadmap.md` ("Done" cells, the `✅` mark).
*   **Definition of Done**: if T4 reports all five AC as passing, step 7's "Done" cell holds `✅` alone (no PR number, no
    placeholder such as "this PR" or a guessed number; D12) and the status line, kept dated 2026-12-10, says steps 1 to 7
    are done and that step 7's PR is the one that closes #6; nothing else in the file changes (steps 1–6 keep their bare
    `#NNN`). If any AC failed, the task makes no change and reports that step 7 stays open. Nothing is left for
    finalize or a later commit to fill in.
*   **Tests expected**: none (docs only; owner rule: no tests pinned to docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — all green (release suite incl. the new `pages.yml` test,
    `src/tests/test_areas.py` incl. the new trigger test, the emulator suites for AC 4).
*   **e2e quick, changed**: `python3 run_tests.py --group e2e --tier quick --changed origin/master < /dev/null` on the combined
    patch — green (T2's `e2e_areas.py` edit selects all areas; D14). No full suite, no full-tier area.
*   **Workflow**: `docker run --rm -v "$PWD":/repo -w /repo rhysd/actionlint:latest .github/workflows/pages.yml` exits 0, and
    the file matches §3.1. An unavailable linter is an unmet check, not a pass. The workflow cannot run on the PR
    (tag/dispatch only, and dispatch needs the file on `master`; the PAT cannot dispatch). The first live run is the owner's.
*   **AC check**: T4's report, all five AC pass in Chromium (keyboard through xterm) and the native console smoke passes; the
    PR body carries it and lists Firefox/Safari as moot. T5 then marks roadmap step 7 done.
*   **Owner steps for the PR** (not done by the run): Settings → Pages → Source "GitHub Actions"; the `github-pages`
    environment's deployment rules admit the `master` branch and `bc64-v*` tags (A1); after merge, optionally dispatch `pages.yml` on `master`, or push
    the next `bc64-v*` tag; then open the Pages URL in Chrome.
*   **Observable**: after the owner's steps, the Pages URL shows the console booting to `A>`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story; action inputs/permissions checked against `actions/upload-pages-artifact` v5.0.0 `action.yml` and `actions/deploy-pages` v5.0.1 README anyway |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal; repo pointers in §2.3 |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is non-blocking (owner setting outside the repo; affects no file), so it has no OQ |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1/T2 parallel; T3 after T1; T4 after T3; T5 after T4 |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | No toggle, no Service Bus; the Pages settings are owner steps (§5) |

**Self-review note**: The code for the console is all on master; this story is CI, docs and an acceptance check, so the
risk is in the workflow that cannot run before merge: T1 must mirror `release.yml`'s proven build steps closely and get the
Pages permissions/environment right (verified against the actions' sources). The one fact not verifiable from here is the
`github-pages` environment's tag rule (A1), handled as an owner step. T4 must follow the how-to commands literally so the
check also proves the docs, avoid bdos `exit` (#289), and report page defects rather than fix them. Tests to modify is
`None` everywhere except T2, which lists `src/tests/e2e_areas.py` (amendment A1): D8 changes its `RULES` data and test-guard
protects every path under `src/tests/`; no existing test assertion changes by design.

Cross-family review: 9 accepted, 0 rejected (e2e quick changed tier for the `e2e_areas.py` edit; environment rule
`master` + `bc64-v*`; Pages and release workflows independent; native PTY console smoke for AC 4; AC 2 through the xterm
keyboard with a TextEd edit and a game guess; fresh-checkout prerequisites in the how-to; step 7 Done mark moved to T5
after T4; actionlint via Docker as a required check; pending-run replacement in the concurrency rule).

A2 re-check: only D12 and T5 changed (step 7's Done mark is `✅` without a PR number, because the PR does not exist
while T5 runs and no commit follows it); no AC is weakened (the roadmap mark is a plan decision, not an AC), no test
changes, no new question, so the plan stays `FINAL`.

A1 re-check: T2's `Tests to modify` now names `src/tests/e2e_areas.py` for the D8 rule change; no AC, Decision or other
task changed; still no open questions, so the plan stays `FINAL`.

---

## 7. Amendment Log

| Rev | Request (kind) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | Add `src/tests/e2e_areas.py` to T2's `Tests to modify`: T2 must add `.github/workflows/pages.yml` to the first `RULES` entry (D8, §2.3), but test-guard protects every path under `src/tests/` and the wave barrier reverted the edit (test-conflict, T2) | **Accepted** — the plan was incomplete, not the code: D8 deliberately changes the first `RULES` entry of `src/tests/e2e_areas.py`, and T2's pointer and DoD require that edit. Re-checked live: on master the first rule lists `.github/workflows/release.yml` but not `pages.yml`; the reverted diff only adds the `pages.yml` pattern to that rule; test-guard (`grind-execute-plan/test-guard.sh`) treats paths under `src/tests/` as test paths and allows only `Tests to modify` entries. No AC is weakened and no test assertion changes; the new `TriggerTests` method still guards the behaviour. | Plan Revision A0 → A1; T2: `Amended in: A1`, `Tests to modify` lists `src/tests/e2e_areas.py :: RULES` (D8), DoD limits the edit to the one pattern; §6 self-review note. |
| A2 | T5 must write "the PR closing #6, in the column's existing style" (a `#NNN` PR number) into roadmap step 7's Done cell, but the PR is opened only at /grind finalize, so no number exists while T5 runs (missing-input, T5) | **Accepted** — the plan was wrong, not the code: T5's DoD asked for a fact that cannot exist during implementation. Re-checked live: steps 1–6 in `docs/analysis/10-web-console-roadmap.md` carry bare `#NNN` PR numbers, step 7's cell is `–`, the status line reads "steps 1 to 6 are done; step 7 is in progress"; the PR is opened only at finalize and no commit follows it (orchestrator). A guessed number (shared issue/PR counter), "this PR" (false after merge) and a finalize commit are not workable. The sister roadmap `08-self-hosted-roadmap.md` marks done steps with `✅`. No AC is touched (the Done mark is D12, a plan decision). | Plan Revision A1 → A2; D12: step 7's Done mark is `✅` without a number, the status line names step 7's PR as the one closing #6, rejected alternatives listed; T5: `Amended in: A2`, pointer to doc 08, DoD rewritten; §6 A2 re-check note. |
