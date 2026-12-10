# Web console: delivery order (roadmap, 2026-12-09)

The step-by-step order of work for #6: the BC64 running in a web browser. The design and the
reasons are in [09-web-console.md](09-web-console.md); this page is only the order, and each
step is a GitHub issue. All the issues carry the `web-console` label.

The order is: **spike** (prove option A under Pyodide) → **Python core** (the machine move, the
media switch, `bc64_web.py`, all tested on CPython) → **page and release** (site build, page,
deploy; this closes #6) → **polish** → **tool windows**.

The "Done" column names the PR that closed each finished step (steps 1 to 6). A ✅ marks
a step done by the PR that closes #6 (step 7). Status on 2026-12-10: steps 1 to 7 are done.

Work one step at a time, top to bottom. Steps inside the same phase with different tracks can
run in parallel (the "Track" column), but every step depends only on steps above it.

## Phase 0: spike

Prove the chosen design (option A: sliced loop, keyboard `IN` rewind) in real browsers before
any code is merged. Nothing from the spike is kept.

| Step | Done | Issue | Track | What | Why it comes first |
|---|:-:|---|---|---|---|
| 1 | #287 | #263 | web | Pyodide in a Web Worker boots `os.bdd` + `utils.bdd`, types `ls`; measure instr/s in Chrome, Firefox and Safari, the cost of `step()` and `NeedInput`, the time zone | it is the only thing that could still change the design (fall back to option B) |

**Exit:** speed measured in three browsers and recorded in doc 09; the `ls` output matches a
headless console run; option A confirmed (or B chosen, and doc 09 amended before phase 1 step 4).

## Phase 1: Python core

Everything the browser needs from Python, written and tested on plain CPython in the existing
suites. The console keeps its behaviour at every step.

| Step | Done | Issue | Track | What | Why here |
|---|:-:|---|---|---|---|
| 2 | #288 | #275 | emulator | move `Bc64`, `import_rom` and the constants into `src/bc64/bc64_machine.py`; `bc64.py` keeps the console front end | the web code cannot import the machine from the script; a pure move, best done alone |
| 3 | #290 | #276 | emulator | `Environment.media_prompts` and `insert`/`eject` on `FloppyDriveV1` and `TapeRecorder`; decision record (media are chosen by the host) | removes every host prompt except the keyboard, which the rewind relies on |
| 4 | #291 | #277 | emulator | `src/bc64/bc64_web.py`: `NeedInput`, `WebEnvironment`, `WebMachine` (`step`, key map, `insert_*`), `at_prompt()`; `test_web.py` (equivalence, hot swap, prompt detection, rewind guard); decision record (only the keyboard defers) | needs steps 2 and 3; the whole browser behaviour, tested without a browser |

Steps 2 and 3 do not depend on the spike and can run alongside it (and each other). Step 4
waits for the spike's exit.

**Exit:** the full `run_tests.py` passes with the console unchanged (CLI, smoke and e2e tests
untouched); `test_web.py`'s equivalence test passes with random slice sizes.

## Phase 2: page and release

The site itself. The last step closes #6 and checks its acceptance criteria.

| Step | Done | Issue | Track | What | Why here |
|---|:-:|---|---|---|---|
| 5 | #292 | #278 | build | `scripts/make_web.py`: `dist/web/` with `bc64py.zip`, ROM, the five discs, `manifest.json` (with the `bcos.map` prompt addresses); tests in the release suite | the page needs a built site to run locally; can start once step 2 is done |
| 6 | #293 | #279 | web | page MVP in `src/web/`: worker and slice loop, xterm.js 80 × 25, key map, status line, Reset/Pause, power-on `os.bdd` + `utils.bdd`, drive panel (swap/eject at the prompt, download), help | needs steps 4 and 5 |
| 7 | ✅ | #6 | build + docs | `.github/workflows/pages.yml` (build on `bc64-v*` tags and `workflow_dispatch`, deploy to GitHub Pages); "How to build and run the web console" in `docs/01-emulator.md`; the Pyodide G entry in design decisions; all AC checked by hand in Chrome (Chrome only, owner 2026-12-10) | closes the story |

Turning on GitHub Pages in the repo settings and pushing the next `bc64-v*` tag are the owner's
steps; the site goes live then.

**Exit:** every AC of #6 is met: the page boots to `A>`, typing works like the console (shell,
TextEd, the game), disc writes last for the session and download, the console works as before,
and `docs/01-emulator.md` has the how-to section.

## Phase 3: polish

Small, independent follow-ups after the site is live, in order of value. Each one is a page
change (plus Python only where noted).

| Step | Done | Issue | Track | What | Why in this order |
|---|:-:|---|---|---|---|
| 8 | – | #270 | web | crash panel: message, PC, traceback, memory dump, *Copy report* | once the site is public, bug reports need it first |
| 9 | – | #264 | web | upload `.bdd` (size-checked) and `.btap` | bringing your own discs is the most asked-for gap; #265 uses it |
| 10 | – | #265 | web | tape deck panel: insert, eject, download, at a command prompt | needs step 9 for tape upload; the device side is already in step 3 |
| 11 | – | #266 | web | keep discs across reloads (IDBFS), *Restore factory discs* | work survives a closed tab |
| 12 | – | #267 | web | mobile line-input bar, screen reader mode | phones and accessibility |
| 13 | – | #268 | web | deep links: `?type=` keys after boot, `?seed=` | sharing a link that starts the game |
| 14 | – | #269 | web | themes: green, amber, paper | cosmetic |

Steps 8, 9, 11, 12, 13 and 14 are independent of each other; only step 10 waits for step 9.

**Exit:** none as a phase; each issue has its own AC.

## Phase 4: tool windows (extensions)

Debug views docked beside the terminal (doc 09, section 4.7). Not needed for #6.

| Step | Done | Issue | Track | What | Why in this order |
|---|:-:|---|---|---|---|
| 15 | – | #271 | web + emulator | CPU window: registers, flags, disassembly, step, run to address; adds the shared `snapshot` message and `WebMachine.inspect_*` | the first extension builds the mechanism the others use |
| 16 | – | #272 | web | memory view: hex dump with the memory map regions | needs step 15 |
| 17 | – | #273 | web | FDD view: track/sector activity, catalog, sector map | needs step 15; parallel with step 16 |

**Exit:** none as a phase; with every window closed, the speed is unchanged.

## Not in this plan

- Option B (`SharedArrayBuffer`) and option C (JSPI): only if the spike rules out A (B) or
  later browsers make C attractive (doc 09, section 2).
- A browser test (Playwright) in `pages.yml`: not now (owner, 2026-12-09); can be added later,
  outside `run_tests.py`.
- Vendoring Pyodide into the Pages artifact instead of the CDN: only if the CDN proves a problem.
- Hot swapping through bdos's `eject` command, presets, a tape or printer view: not planned.

## Decisions

| Where | Decision | Needed before |
|---|---|---|
| doc 09, section 10 | **decided 2026-12-09:** option A; `Bc64` into `bc64_machine.py`; deploy on `bc64-v*` tags; files in `src/web/`; no browser test now; `Environment.media_prompts`; swaps only at a command prompt, no restart; power-on `os.bdd` in A; tool windows later | — |
| #263 | option A confirmed in real browsers, or fall back to B | step 4 |
| repo settings | turn on GitHub Pages (owner) | step 7 goes live |
