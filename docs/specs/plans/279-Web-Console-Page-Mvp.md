# Web console: page MVP in `src/web` (terminal, worker, status, drive panel) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: #6 (web console) runs the Python emulator under Pyodide in a Web Worker (design
    `docs/analysis/09-web-console.md`, option A, owner 2026-12-09). Its Python core is on master:
    `src/bc64/bc64_web.py` (`WebMachine`, `WebEnvironment`, `NeedInput`, key map, `at_prompt()`,
    prompt-only `insert_disc`; #277). The site build is there too: `scripts/make_web.py` writes
    `dist/web/` with `bc64py.zip`, the ROM, every disc and `manifest.json` (#278). The page is missing:
    `src/web/` does not exist on master (838021b), and `make_web.py` prints a note that the site has no
    page files.
*   **Goal**: the page MVP in `src/web/`: `index.html`, `app.js`, `worker.js` and `style.css`. Served from
    `dist/web/`, it boots straight to `A>` with `os.bdd` in A and `utils.bdd` in B. It has an 80 × 25
    xterm.js terminal, Reset and Pause, a status line with instr/s, a drive panel (Swap… and Eject only
    at a command prompt, Download at any time, a *changed* marker and a `beforeunload` prompt), loading
    progress, a clear load error with *Retry*, a help panel and "Try" chips. An idle tab uses no CPU.
*   **In scope**: the four page files; an e2e-area rule so that `src/web/*` changes trigger no e2e
    area; a small release-suite test of the page as the site build assembles it (no browser); a short
    pointer to the page in `docs/01-emulator.md`.
*   **Out of scope** (each has its own issue, roadmap `docs/analysis/10-web-console-roadmap.md`):
    `pages.yml`, the "How to build and run the web console" section and the Pyodide G decision (#6);
    the crash panel with memory dump (#270); upload (#264); the tape deck panel (#265); IDBFS persistence
    (#266); the mobile line-input bar and screen-reader toggle (#267); `?type=` / `?seed=` deep links
    (#268); themes (#269); tool windows (#271–#273). There are no changes to any Python module of the
    emulator, to `make_web.py`, or to bcOS/bdos.

### 1.1 Technical Summary

*   **Touched**: new `src/web/{index.html,app.js,worker.js,style.css}`; `src/tests/e2e_areas.py`
    (one rule) and a new test in `src/tests/test_areas.py`; a new test module in `scripts/tests/`;
    `README.md` (the testing table row) and `docs/01-emulator.md` (one paragraph).
*   **New patterns**: a module Web Worker that hosts Pyodide and drives `WebMachine.step()` in adaptive
    time slices, plus a small message protocol between the page and the worker (§2.4). Browser-only
    runtime dependencies come from a CDN at pinned versions: Pyodide 314.0.8 and `@xterm/xterm` 6.0.0.
*   **Infrastructure changes**: none. There is no npm, bundler or Node step in the build, and the Python
    toolchain keeps `parsy` as its only dependency.
*   **End-state observable behaviour**: from the repo root, `(cd src && ./buildos && ./buildtools &&
    ./buildapps && ./makedisc)`, then `python3 scripts/make_web.py` and `python3 -m http.server -d dist/web`. In Chrome the page shows
    loading progress, then the boot output, then `A>`. Typing works as in the console. Swap and Eject are
    enabled only at a command prompt, discs download, and the worker sleeps while the machine waits.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 web console (`src/web/`), emulator web machine, site build | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  subgraph Page["main thread: index.html + app.js + style.css"]
    term[xterm.js 6.0.0 terminal 80x25]
    ui[toolbar, status line, drive panel, help, Try chips]
  end
  subgraph Worker["module worker: worker.js"]
    loop[slice loop + message handler]
    py[Pyodide 314.0.8]
    wm[bc64_web.WebMachine from bc64py.zip]
    fs[(Pyodide FS: ROM, /discs/*.bdd)]
  end
  site[(dist/web from make_web.py: manifest.json, bc64py.zip, rom/, discs/)]
  cdn[(jsDelivr CDN: pyodide@314.0.8, @xterm/xterm@6.0.0)]
  term -- keys --> loop
  ui -- control and media --> loop
  loop -- output, state, stats, files --> Page
  loop --> py --> wm --> fs
  Worker -- fetch --> site
  Worker -- import, indexURL --> cdn
  Page -- script and stylesheet with SRI --> cdn
```

#### Flow diagram (happy path)

```mermaid
sequenceDiagram
  participant A as app.js
  participant W as worker.js
  participant M as WebMachine (Python)
  A->>W: new module Worker
  W-->>A: progress: loading Python runtime
  W->>W: load Pyodide, fetch manifest, zip, ROM, all discs into FS
  W-->>A: progress: powering on / ready (disc list, ROM version, commit)
  W->>M: WebMachine(ROM, addresses, A=os.bdd, B=utils.bdd)
  loop until wait
    W->>M: step(slice)
    M-->>W: running + output
    W-->>A: out bytes, stats
  end
  M-->>W: wait + output
  W-->>A: state wait, prompt=shell, drives, changed
  Note over W: sleeps; no timers
  A->>W: keys "ls" + Enter
  W->>M: type_keys, then slices until the next wait
  A->>W: swap B to work.bdd (enabled at prompt)
  W->>M: insert_disc(B, /discs/work.bdd)
  W-->>A: state (drives updated), notice "B: work.bdd inserted"
```

### 2.2 External Contracts & Evidence

`N/A — Internal story.` There is no external repository, service API, queue or HTTP client. Pyodide and
xterm.js are browser-runtime libraries used through their documented APIs. The facts the plan relies on
were checked locally (2026-12-10):

*   Pyodide: on npm, `pyodide` has the stable versions up to `314.0.8`; after that only `315.0.0-alpha.*`
    (`npm view pyodide versions`). The #263 spike (branch `ai/spike/263-pyodide-worker`,
    `spike/web-console/worker.js`, `session.mjs`) used the **npm package of 314.0.8** unchanged. In a
    **module** worker it used `loadPyodide({indexURL})`, `pyodide.unpackArchive(zip, "zip",
    {extractDir})`, `pyodide.FS.writeFile/mkdirTree`, `runPython` and `pyodide.globals.get`, and it
    booted `os.bdd`/`utils.bdd` with output byte-equal to the console. Classic workers are rejected by
    Pyodide 314.
*   xterm.js: `@xterm/xterm` latest is `6.0.0` (`npm view`). The tarball has `lib/xterm.js` (a UMD bundle
    that puts `Terminal` on `globalThis`), `lib/xterm.mjs` and `css/xterm.css`. The typings have
    `scrollback`, `convertEol` and `screenReaderMode`. SRI of the files in the npm tarball:
    `lib/xterm.js` = `sha384-f/1U6Z9wM4D71a5eRXEZnyOTMOvjqxr2XLwh+Go1OvIl3L3tOcvUrzudnhbECwl4`,
    `css/xterm.css` = `sha384-n2n7twoohnW+d3myBKaUgl7DSiwidw6MkQy9oesGzkPpMjejKRR3XlnD+5yCdtBD`.
*   The sandbox blocks `cdn.jsdelivr.net` (HTTPS 403 from the proxy). The npm registry is reachable. This
    is deliberate policy: do not try other CDNs to get around it.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Browsers | AC: "checked by hand in Chrome, Firefox and Safari" | Owner 2026-12-10 (#263): the web console supports only Chrome for now | Firefox/Safari checks | **Moot by owner decision.** Chrome only. The PR states that the Firefox/Safari part of the AC is moot. |
| Browser test | Design 09 §6 and the AC: checked by hand | /grind could automate a check | — | No browser test is committed (owner 2026-12-09). The story allows a local, uncommitted smoke only if the sandbox network can load Pyodide/xterm. jsDelivr is blocked (policy), so there is **no browser smoke** in this run. The block is reported, and browser verification is the owner's Chrome check (§5). |
| "Blank" disc | Design 3.5: *Blank disc* = a new zeroed image | `docs/05-bdos.md` "The work disc": an all-zero image does not work for `ls`/`cat`/`rm`/`cp` until formatted | A blank disc is not usable as is | Keep the design's meaning (a zeroed 262,144-byte image, as the issue says "Blank"). The help panel says to run `format b:` on it (or to use `work.bdd` for an empty usable disc). Decision D7. |
| "`A>`" in AC 3 | AC: Swap/Eject enabled "only at `A>` or the monitor `>`" | `WebMachine.at_prompt()` returns `"shell"` at any bdos shell prompt (`A>` or `B>`), design 09 3.2/4.4 "a command prompt" | Is `B>` included? | `A>` stands for the bdos shell prompt. The issue's own Scope says "*Swap…* … and *Eject* enabled only at a command prompt", and design 09 says "the bdos shell `A>`" and "swap at the A> or > prompt". It is enabled at any shell prompt and at the monitor `>`, exactly when `at_prompt()` is not `None`. This is not a reinterpretation: the AC's safety intent (no program running) is what `at_prompt()` decides. The PR states this reading explicitly. |
| Programs/discs named in the issue | Issue: `calc`, `work.bdd`, compiler/assembler swap recipes | master: `CALC.PRG`, `TEXTED.PRG`, `THEODORE.PRG`, `HELLOWRD.PRG` on `utils.bdd` (`src/utils.bddmanifest`); `work.bdd`, `bcc.bdd` (BCC/BCC2/BCC3/BLINK), `basm.bdd` (BASM/BASM2) built by `./makedisc` and listed in `make_release.BC64_BUILT_FILES`; recipes in `README.md` ("start it with `bcc.bdd` (or `basm.bdd`) in drive A and `work.bdd` in drive B") | none | All exist. Nothing is invented and there is no deviation. |
| Pyodide source | Design 3.7: Pyodide from a CDN, SRI where allowed | Spike: vendored from npm because jsDelivr was blocked | none for the product | The product loads from jsDelivr's npm mirror of the same 314.0.8 package (D2). Vendoring is a later option (roadmap "Not in this plan"). |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/web/worker.js` | Module worker: Pyodide bootstrap, site assets into the FS, `WebMachine` lifecycle, slice loop, message handler, media operations, change detection, downloads | New |
| `src/web/app.js` | Main thread: creates the worker, the xterm terminal, the toolbar, the status line, the drive panel and picker, the help panel, the chips, loading/error/Retry, `beforeunload` | New |
| `src/web/index.html` | Page shell: header with version/commit and `?`, toolbar, terminal area, drive panel, chips bar, help panel; xterm script and stylesheet from the CDN with SRI | New |
| `src/web/style.css` | Layout (terminal takes most of the page), dark phosphor-green theme, status colours, disabled-button look | New |
| `src/bc64/bc64_web.py` (`WebMachine`, `step`, `type_keys`, `at_prompt`, `insert_disc`, `MediaNotAllowed`, `drain`, `env.keys`, `STATUS_*`) | The only Python API the worker calls; unchanged | Reference |
| `docs/01-emulator.md` "Web machine (`bc64_web.py`)" | API contract of `WebMachine`; gets one paragraph pointing to the page | Change (small) |
| `scripts/make_web.py` (`copy_page`, `tracked_page_files`, manifest keys) | Copies **git-tracked** `src/web/` files into the site root; manifest: `generator`, `commit`, `build_date`, `rom{path,version}`, `discs[{name,path}]`, `readstr_loop`, `var_promptbuf` | Reference |
| `scripts/tests/test_make_web.py` | Uses fake source roots for the page; no test depends on the real `src/web/` being absent | Reference (unchanged) |
| `src/tests/e2e_areas.py` (`RULES`) | Path → e2e areas. `src/web/*` is unknown today, so it would trigger every area | Change (one rule) |
| `src/tests/test_areas.py` (`TriggerTests`) | Unit tests of the rules | Add a test |
| `README.md` "Testing" area table ("docs, `scripts/`, unit tests → none") | Lists what triggers no area | Change (one row) |
| `src/tests/test_e2e_web.py` | Already proves the machine side of AC 1–3 on the built system (equivalence, hot swap at the prompt, `at_prompt()`, rewind guard) | Reference |

### 2.4 Key Algorithms & Behaviour

**Loading (worker).** On creation the worker reports stages to the page: "Loading Python runtime…",
"Loading BC64 ROM and discs…", "Powering on…". It loads Pyodide from the pinned CDN `indexURL`, then
fetches `manifest.json` and `bc64py.zip` from their **fixed site-root paths** (the make_web layout; the
manifest has no field for them). The ROM and disc paths come only from the manifest (`rom.path`,
`discs[].path`, relative to the site root, make_web D4); the worker builds no ROM or disc path itself.
It unpacks `bc64py.zip` into a code folder that
is put on `sys.path` (the package `bc64/` wins over `bc64.py` in the import, which
`test_make_web` already shows). It writes the ROM and **every disc in the manifest** into the FS before
power-on, keeps each disc's original bytes for change detection, and creates
`WebMachine(rom, readstr_loop, var_promptbuf, disk_a=os.bdd, disk_b=utils.bdd)`. A manifest without
`os.bdd` or `utils.bdd`, a failed fetch or a Pyodide load error ends loading with an `error` (phase
`load`) that names what failed.

**Slice loop.**
*   It runs only in state `running`. Each slice calls `step(slice)`, posts the drained output (if any)
    as one byte message, and adapts the slice so it takes about `SLICE_MS` of wall time (§3.1 bounds).
*   Between slices it yields to the message queue with a zero-delay **message-channel** yield, not a
    clamped `setTimeout`, so Pause, keys and media messages are handled between slices.
*   On `wait` it stops and posts `state` (status `wait` and `at_prompt()`), and the worker then does
    **no work until a message arrives**. On `halted` it stops, posts `halted` with the PC and keeps no
    timer. The same holds while paused. There is no polling timer anywhere in the worker or the page
    while the machine is not running (AC 4).
*   **instr/s**: counted over completed `running` slices only (each ran exactly `slice` instructions),
    divided by their wall time, smoothed over about one second. It is posted at most about twice a
    second, from inside the loop (no timer). While the machine is not running the status line shows no
    live rate.

**Keys and paste.** xterm's `onData` gives JS strings (Enter `\r`, Backspace `\x7f`, paste as one
string). The page sends them to the worker as UTF-8 bytes. The **key map is `WebMachine.type_keys`**
(single source): CR, LF and CR LF give one `0x0d`, DEL and BS give `0x08`, Tab and printable ASCII are
kept, escape sequences and bytes ≥ `0x80` are dropped. There is no local echo, because bcOS echoes.
Output bytes go to `term.write` unchanged (no `convertEol`; bcOS prints LF CR). Typed keys resume a
waiting machine, or are only queued while paused. **Resume always restarts slicing**. A machine that
waits with no key queued simply re-enters `wait` on its first slice. A command typed (or chipped) while
paused therefore runs on Resume with no extra keypress.

**Type-ahead cap.** The queued key bytes (`WebEnvironment.keys`) never exceed the cap (§3.1). Input
beyond the cap is dropped, and the page shows a notice ("type-ahead buffer full, N characters dropped").

**State and prompt gating.**
*   States: `loading`, `running`, `wait` (`at_prompt()` = `shell` / `monitor` / `None`), `paused`,
    `halted`, `error`.
*   The status line shows: running (amber, pulsing only in this state), "at shell prompt" or "at monitor
    prompt" (green), waiting for input (green), paused, "halted at PC xxxx" (grey), error (red).
*   *Swap…* and *Eject* are enabled **only** in state `wait` with a non-`None` prompt and not paused.
    Otherwise they are disabled with the tooltip "Return to the A> prompt to change discs".
*   *Download* is enabled whenever its drive holds a disc, in every state after loading.
*   The worker re-checks: a media request outside a prompt (`MediaNotAllowed`, for example a race with
    typed keys) changes nothing and posts a notice.

**Media.**
*   The session disc set is every manifest disc plus the blank discs made in this session, each a file
    in the FS.
*   *Swap…* opens a picker: the session discs not in the other drive, and *Blank*. *Blank* makes a new
    zeroed 262,144-byte image with a fresh name (`blank1.bdd`, `blank2.bdd`, …) and inserts it. The new
    disc joins the session list, which the worker sends with every `state`. A blank that was swapped out
    can therefore be picked again later.
*   A swap or an eject calls `insert_disc` (with `None` to eject). The machine is not restarted. The page
    then shows the drive contents and a short notice ("B: work.bdd inserted").
*   Swapped-out discs keep their contents for the session. *Download* reads the current file bytes of
    the disc in that drive and saves them as `<name>` (the `.bdd` name).
*   **Changed marker**: a disc is *changed* when its current bytes differ from the bytes it had when it
    joined the session (the fetched image, or zeros for a blank). The worker re-evaluates this at every
    quiet point (`wait`, `halted`, pause, after a swap). **While running** it also re-checks the
    inserted discs at most about once a second, from inside the slice loop (no timer). It posts a `state`
    as soon as the changed set grows. A write made by a long-running program therefore arms the
    warning before the machine next waits. The page shows the marker per drive. While any
    session disc is changed, leaving the page triggers the browser's `beforeunload` confirmation.

**Reset.** It closes the current machine's disc handles and powers on a new `WebMachine` with **the discs
that are in the drives now** (not the power-on set), with an empty type-ahead queue and paused cleared.
The terminal keeps its scrollback and shows a "[reset]" line. Disc contents and changed markers are kept.
A page reload starts again from `os.bdd`/`utils.bdd` (design 3.5).

**Halt and error.** On halt the terminal shows `[machine halted — press Reset]` and the status shows "halted
at PC xxxx". A Python exception in `step` (an emulator bug) stops the loop. The page shows an error panel
with the message and the Python traceback, and Reset stays available. The memory-dump download is #270.
A **load** error shows a clear message in the terminal area, a *Retry* button that repeats loading without
a manual reload (a full page reload is acceptable only when the terminal library itself failed to load),
and a link to the release zip.

**Message protocol (contract between T2 and T3/T4).** The names and meanings are fixed here. The payload
encoding is up to the implementer.

| Direction | Message | Meaning |
| :--- | :--- | :--- |
| page → worker | `keys` | bytes typed or pasted, or a chip's command + CR |
| page → worker | `pause` / `resume` | stop at the next slice boundary / continue slicing (a machine that was waiting with no keys queued returns to `wait` at once; keys queued while paused are consumed without another keypress) |
| page → worker | `reset` | Reset as above |
| page → worker | `swap` | drive + session disc name, or *blank* |
| page → worker | `eject` | drive |
| page → worker | `download` | drive |
| worker → page | `progress` | loading stage text |
| worker → page | `ready` | session disc names, ROM version, commit, build date (from the manifest) |
| worker → page | `out` | printer bytes of one slice |
| worker → page | `state` | status, prompt kind, disc name in A and in B (or empty), the current session disc list (manifest discs + blanks made so far), names of changed discs |
| worker → page | `stats` | instr/s |
| worker → page | `halted` | PC |
| worker → page | `error` | phase (`load` / `run`), message, detail (traceback) |
| worker → page | `file` | disc name + bytes (answer to `download`) |
| worker → page | `notice` | short user message (inserted, ejected, buffer full, not at a prompt) |

**Page layout and UX** (design 09 §4.1–4.5, MVP subset):
*   Header: "BC64 · web console", the ROM version and short commit (from `ready`), and `?`.
*   Toolbar: Reset and Pause/Resume, the status line and instr/s.
*   The terminal: 80 columns × 25 rows, 1,000 lines of scrollback. The font size is scaled to fit 80
    columns in the available width (on resize too), and the columns never reflow. A click focuses the
    terminal. The toolbar has no single-letter shortcuts.
*   The drive panel: A and B, each with the disc name or "(empty)", the *changed* marker, *Download*,
    *Swap…* and *Eject*, plus the hint "(swap at the A> or > prompt)".
*   The chips bar: `ls`, `b:`, `texted`, `theodore`, `calc`, `help`. Each chip types its command + Enter
    into the type-ahead, has a tooltip, and works in any state (keys are queued). The bar also carries the
    note "Changes are kept until you close this tab. Download!"
*   The help panel (`?`):
    *   what the BC64 is;
    *   keys: Enter, Backspace, Tab, paste;
    *   discs: power-on A `os.bdd`, B `utils.bdd`; swap only at a prompt; Blank needs `format b:`;
        download before closing;
    *   the recipes from `README.md`: compiler at `A>` with A → `bcc.bdd` and B → `work.bdd`, then
        `bcc b:hello`, `bcc2 b:hello`, `bcc3 b:hello`, `blink b:hello`; assembler with A → `basm.bdd`;
    *   links to the repository README and the Releases page.
*   Theme: dark background with phosphor-green text. Contrast is readable (WCAG AA intent); themes
    are #269.

---

## 3. Key Decisions & Assumptions

*   **D1 — Four flat files in `src/web/`** (issue scope; owner decision 3: web files in `src/web/`). No
    sub-folder, and in particular none named `lib/`, `build/` or `dist/`: `.gitignore` ignores those
    names, and the CI guard fails on a tracked file that matches `.gitignore`.
*   **D2 — CDN and pinning.** Pyodide `314.0.8` comes from jsDelivr's npm mirror: the worker imports
    `loadPyodide` from `https://cdn.jsdelivr.net/npm/pyodide@314.0.8/pyodide.mjs` and passes the folder
    `https://cdn.jsdelivr.net/npm/pyodide@314.0.8/` as `indexURL` (the spike did the same: it imported
    `pyodide.mjs` and used the folder as `indexURL`). This
    is the same npm package the spike ran unchanged; only the stdlib is needed, with no extra Pyodide
    packages. xterm `@xterm/xterm@6.0.0` comes from the same CDN: `lib/xterm.js` as a classic
    `<script>` and `css/xterm.css` as a stylesheet, both with the `integrity` values in §2.2 and
    `crossorigin="anonymous"`. **SRI where allowed**: an ES-module `import` inside a worker and Pyodide's
    own fetches of its wasm/stdlib cannot carry SRI, so Pyodide is pinned by its exact version in the URL
    only. No add-ons: the fit-to-width font scaling is done in `app.js`, so no `@xterm/addon-fit`.
*   **D3 — The worker is a module worker** (`type: "module"`). Pyodide 314 rejects classic workers
    (spike #263).
*   **D4 — The key map stays in Python** (`WebMachine.type_keys`). The page forwards xterm data as
    bytes, so there is one tested key map.
*   **D5 — Idle means idle (AC 4).** The worker runs no timer and no loop while in `wait`, `paused`,
    `halted` or `error`. The page runs no polling interval. The terminal cursor is **steady** (no blink
    timer), and the status pulse animates only in `running`. The waiting state is shown by the green
    status instead of a blinking cursor (a deviation from design 4.2's "cursor blinking", made for AC 4).
*   **D6 — Same disc in both drives is not offered.** Two open handles to one image could disagree, so
    the picker leaves out the disc that is in the other drive.
*   **D7 — *Blank* = a zeroed image** (design 3.5, issue wording). The help panel tells the user to
    `format b:` it first, or to use `work.bdd` for a ready empty disc.
*   **D8 — Reset keeps the inserted discs and the scrollback** (design 3.5: "Reset reboots with the discs
    that are in the drives, as a real reset would"). It clears the type-ahead and leaves pause.
*   **D9 — Change detection by content** against the bytes the disc had when it joined the session, at
    quiet points and, while running, throttled to about once a second inside the loop (so `beforeunload`
    is armed during long runs, too). It is deterministic and needs no change to the Python API. The implementer may add a
    cheap pre-check (for example the FS node's modification time) if it gives the same result.
*   **D10 — instr/s from completed `running` slices only.** `WebMachine.step` does not return the count of
    a partial slice, and adding it would change emulator code (every e2e area) for a display figure.
*   **D11 — e2e area rule: `src/web/*` triggers no e2e area.** No e2e test exercises the page, and
    without the rule every future page edit would run every area on master (≈50 min). The #278 plan
    (D3) asked #279 to add this rule. The one-time cost: changing `src/tests/e2e_areas.py` itself selects
    every area for this PR (`--changed` quick tier locally, the area matrix once on master).
*   **D12 — Tests: no browser test committed** (owner 2026-12-09). The committed tests are (a) the area
    rule unit test and (b) a release-suite test that builds the site from the **real** `src/web/` with
    stand-in build outputs. (b) checks that the four page files land in the site root, that every local
    script/stylesheet/worker reference of the page resolves to a file of the built site, and that every
    URL the page loads code or styles from is `https`, names an exact version and, for `<script>`/`<link>`
    tags, has `integrity` + `crossorigin`. Plain hyperlinks (`<a href>`) are exempt. There is no test of
    docs text, no count pin (no "exactly N files/chips"), and no assertion of exact UI strings.
*   **D13 — Size log skipped**: estimated code-length change of the BC64 programs is 0 % (JS/HTML/CSS and
    Python tests only; no `.b`/`.basm`/ROM change), so it is ≤ 2 %.
*   **D14 — Docs**: one paragraph in `docs/01-emulator.md` under "Web machine" says that the page in
    `src/web/` drives `WebMachine` from a module worker (the files and their roles). The full how-to
    section stays with #6. `README.md`'s area table gains `src/web/`. Roadmap "Done" columns are not
    touched (the merged steps 2–5 are not ticked either).
*   **D15 — `make_web.py` picks up only git-tracked page files** (`tracked_page_files`). During
    development the new files must be `git add`-ed before `make_web.py` copies them into the site.
    This is a working note, not a code change.
*   **Assumption A1** (not blocking): jsDelivr's `/npm/pyodide@314.0.8/` serves the package files
    (wasm, stdlib zip, lock file) as Pyodide's loader expects. It cannot be checked from the sandbox
    (jsDelivr blocked). The same package worked unchanged when served locally (spike), and jsDelivr serves
    npm files verbatim with CORS. The owner's manual Chrome check (AC 1) confirms it. If it fails, loading
    shows the clear error and Retry (by design).
*   **Assumption A2** (not blocking): jsDelivr serves `@xterm/xterm@6.0.0/lib/xterm.js` and
    `css/xterm.css` byte-identical to the npm tarball, so the SRI values in §2.2 match. If the hash is
    wrong, the browser refuses the script, and that shows up in the first manual load.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Pyodide | `314.0.8`; module import `https://cdn.jsdelivr.net/npm/pyodide@314.0.8/pyodide.mjs`, `indexURL` `https://cdn.jsdelivr.net/npm/pyodide@314.0.8/` | latest stable on npm; spike-verified package | `worker.js` |
| xterm.js | `@xterm/xterm@6.0.0`, `lib/xterm.js` + `css/xterm.css` with the §2.2 SRI | latest; UMD exposes `Terminal` | `index.html` |
| Worker type | module | Pyodide 314 | `app.js` |
| Slice target | 30 ms wall time | design 3.3, spike (settles ≈8,000 instr) | `worker.js` |
| Initial slice | 5,000 instructions | design 3.3 | `worker.js` |
| Slice bounds | 1,000 – 200,000 instructions; per-adjustment factor clamped to ×0.5 – ×2 | stable adaptation, quick Pause | `worker.js` |
| Yield between slices | zero-delay message-channel yield | `setTimeout(0)` clamps to ≥ 4 ms | `worker.js` |
| Type-ahead cap | 16,384 bytes queued | design 3.4 ("e.g. 16 KB"), #277 D-8 (the page caps) | `worker.js` |
| Terminal | 80 × 25, scrollback 1,000, steady cursor, no `convertEol`, font scaled to width | design 3.4, D5 | `app.js` |
| Power-on discs | A `os.bdd`, B `utils.bdd`; all manifest discs loaded first | design 3.5 | `worker.js` |
| Blank disc | 262,144 zero bytes, names `blankN.bdd` | design 3.5, D7 | `worker.js` |
| Media gating | Swap/Eject only in `wait` with `at_prompt()` ≠ `None`, not paused; Download whenever the drive holds a disc | AC 3, design 4.4 | `app.js` + `worker.js` (re-check) |
| Browser support | Chrome only | owner 2026-12-10 | PR note |
| e2e areas of `src/web/*` | none | D11 | `src/tests/e2e_areas.py` |

### 3.2 Open Questions

No open questions. All gaps were closed from the AC, the design doc, master and the /grind notes
(§2.2 conflict log; A1/A2 are verified by the AC's own manual check and do not block).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | e2e area rule for `src/web/*` + its unit test + README row | — | `Low` |
| `T2` | Worker: Pyodide bootstrap, slice loop, protocol, media, reset | — | `High` |
| `T3` | Page shell: terminal, keys/paste, toolbar, status, loading/error/Retry | `T2` | `Medium` |
| `T4` | Drive panel, swap picker, download, changed marker, `beforeunload`, help panel, Try chips | `T3` | `Medium` |
| `T5` | Release-suite test of the page in the built site + docs paragraph | `T4` | `Low` |

### T1 — e2e area rule for `src/web/*` + its unit test + README row

*   **Goal**: a change under `src/web/` selects no e2e area.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/tests/e2e_areas.py` (`RULES`, the first `NONE` rule), `src/tests/test_areas.py`
    (`TriggerTests`), `README.md` "Testing" area table (the row "docs, `scripts/`, unit tests | none").
*   **Definition of Done**: `areas_for_path` returns no area for paths under `src/web/` (any depth).
    Other rules are unchanged. The README row names `src/web/` (the web page) with "none".
*   **Tests expected**: unit (`src/tests/test_areas.py`): a new test that `src/web/index.html`,
    `src/web/app.js` and a nested path under `src/web/` trigger no area. The existing tests stay green.
*   **Tests to modify**: None.

### T2 — Worker: Pyodide bootstrap, slice loop, protocol, media, reset

*   **Goal**: `src/web/worker.js` implements the worker half of §2.4: loading with progress and clear
    load errors, the adaptive slice loop that is idle in `wait`/`paused`/`halted`/`error`, the message
    protocol, the type-ahead cap, the media operations with the prompt re-check, Blank discs, change
    detection, Download, Reset, halt and run errors, and instr/s.
*   **Depends on**: —
*   **Complexity**: `High` (event loop, idle guarantee, Python/JS boundary, media safety).
*   **Pointers**: `src/bc64/bc64_web.py` (the API only; do not change it), `docs/01-emulator.md` "Web
    machine", `scripts/make_web.py` (manifest keys, site layout), the spike's `spike/web-console/worker.js`
    and `session.mjs` on `origin/ai/spike/263-pyodide-worker` (Pyodide calls that worked; throwaway code,
    reference only), design `docs/analysis/09-web-console.md` §3.3–3.6.
*   **Definition of Done**:
    *   a module worker with Pyodide 314.0.8 from the §3.1 URLs; `manifest.json` and `bc64py.zip` fetched
        from their fixed site-root paths, the ROM and disc paths taken from `manifest.json`;
    *   powers on with `os.bdd` in A and `utils.bdd` in B after loading every manifest disc;
    *   every message of the §2.4 protocol is handled or emitted with the stated meaning;
    *   no timer, interval or loop while not `running`, and a message-channel yield between slices;
    *   Resume restarts slicing, so keys queued while paused are consumed with no extra keypress;
    *   Swap/Eject act only at a prompt (re-checked; `MediaNotAllowed` → notice, no change); a disc is
        never in both drives;
    *   the changed set is accurate at every quiet point and is updated within about a second of a disc
        write while running; Reset keeps the inserted discs;
    *   Python object proxies returned per slice are released (no growing memory over a long session);
    *   `node --check` (or an equivalent syntax check) passes on the file. Only standard browser/worker
        APIs are used, no Node-only APIs.
*   **Tests expected**: no committed browser test (D12). Behaviour is checked by the T5 static test (pinned
    URL) and the §5 manual owner check. The machine semantics are already covered by
    `src/tests/test_e2e_web.py`.
*   **Tests to modify**: None.

### T3 — Page shell: terminal, keys/paste, toolbar, status, loading/error/Retry

*   **Goal**: `index.html`, `style.css` and the core of `app.js`. The page creates the worker and shows
    loading progress in the terminal area. It hands over to an 80 × 25 xterm, forwards keys and paste,
    writes the output, and has Reset and Pause/Resume, the status line with instr/s, the halt message,
    the run-error panel, the load error with *Retry* and the release link, and a header with ROM version
    and commit.
*   **Depends on**: `T2` (the protocol as implemented).
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/worker.js` (T2), §2.4 "Page layout and UX" and "Keys and paste", §3.1 (xterm
    pin and SRI), design 09 §4.1–4.5.
*   **Definition of Done**:
    *   xterm 6.0.0 script and stylesheet tags with the §2.2 `integrity` and `crossorigin`;
    *   the terminal is fixed at 80 × 25 with 1,000 lines of scrollback, a steady cursor, no `convertEol`,
        and font scaling to the width on load and resize; a click focuses it;
    *   keys and paste are sent as bytes; there is no local echo; the type-ahead "buffer full" notice is
        shown;
    *   the status line covers every §2.4 state; instr/s is shown only while running; the running pulse
        animates only while running;
    *   Retry works after a load failure; the halt and run-error paths are shown as in §2.4;
    *   there are no polling intervals on the main thread.
*   **Tests expected**: none committed beyond T5 (D12); the owner's manual Chrome check per §5.
*   **Tests to modify**: None.

### T4 — Drive panel, swap picker, download, changed marker, `beforeunload`, help panel, Try chips

*   **Goal**: the rest of the page UX. The drive panel for A and B (name, changed marker, Download,
    Swap…, Eject) is gated as in §3.1, with a picker of session discs + *Blank*, notices, and the
    `beforeunload` confirmation while any disc is changed. It also adds the `?` help panel with the
    content in §2.4 and the Try chips with tooltips and the "Changes are kept…" note.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/app.js`, `index.html`, `style.css` (T3), `src/web/worker.js` (T2), §2.4
    "Media", "State and prompt gating", "Page layout and UX"; the recipes in `README.md` (the compiler
    and assembler disc paragraphs); the `format` usage in `docs/05-bdos.md` (utilities table).
*   **Definition of Done**:
    *   Swap/Eject are enabled only in `wait` at a shell or monitor prompt (not paused), with the
        disabled tooltip otherwise; Download is enabled when the drive holds a disc;
    *   the picker is built from the latest `state` session list, leaves out the disc in the other drive
        and offers *Blank*; a blank disc that was swapped out is offered again and can be re-inserted
        with its contents;
    *   a download saves the current bytes under the disc's session name (for example `utils.bdd`,
        `blank1.bdd`);
    *   the changed marker follows the worker's `state` (including updates sent while running), and
        `beforeunload` asks only while a disc is changed, also before the machine next waits;
    *   the help panel and the chips are present; the chips type their command + Enter;
    *   the recipes match `README.md`, with no invented programs or discs.
*   **Tests expected**: none committed beyond T5 (D12); the owner's manual Chrome check per §5.
*   **Tests to modify**: None.

### T5 — Release-suite test of the page in the built site + docs paragraph

*   **Goal**: a committed, browser-free guard that the real page assembles into a working site layout
    and loads only pinned code; plus the `docs/01-emulator.md` pointer paragraph (D14).
*   **Depends on**: `T4`
*   **Complexity**: `Low`
*   **Pointers**: a new module in `scripts/tests/` (release suite; reuse the stand-in build-output approach
    of `scripts/tests/test_make_web.py`, without changing that file), `scripts/make_web.py`,
    `src/web/*`, `docs/01-emulator.md` "Web machine (`bc64_web.py`)".
*   **Definition of Done**:
    *   the new test module covers the D12 (b) behaviours: the page files are in the site root; every local
        `src`/`href` of a script, stylesheet or worker resolves in the built site; external code/style URLs
        are `https` and version-pinned; external `<script>`/`<link rel=stylesheet>` carry `integrity` and
        `crossorigin`; plain `<a href>` links are exempt;
    *   it uses only the stdlib (`html.parser`, `re`);
    *   it pins no counts, no exact UI strings and no docs text;
    *   it builds the site from stand-in outputs (no real build needed), so it runs in `--group unit`;
    *   the docs paragraph is added.
*   **Tests expected**: release-suite unit tests as above; run that module whole.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null`. It is all green, and the new `test_areas`
    test and the new `scripts/tests` module run whole.
*   **e2e (impacted areas, quick tier)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
    Because `src/tests/e2e_areas.py` changes (D11), this selects every area at the quick tier. That is
    expected and allowed. Never run the full tier or the full suite (owner rule).
*   **Code size**: skipped (D13).
*   **Site build** (all from the repo root): `(cd src && ./buildos && ./buildtools && ./buildapps &&
    ./makedisc)` in a subshell, then stage the page files (`git add src/web`, D15), then
    `python3 scripts/make_web.py`. The site contains
    `index.html`, `app.js`, `worker.js`, `style.css`, `bc64py.zip`, `rom/`, `discs/` and `manifest.json`,
    and `make_web` prints no "no page files" note.
*   **No browser smoke in this run.** The story allows a local smoke only if the sandbox network can load
    Pyodide/xterm. `cdn.jsdelivr.net` is blocked by sandbox policy, so the run reports the block and does
    not substitute local copies (no `npm pack` packages served at intercepted CDN URLs, no other CDN).
    Browser verification is the owner's manual Chrome check below. The run still checks the JS files'
    syntax (`node --check`) and the T5 static test.
*   **Manual AC check (owner, Chrome only; the PR lists these steps as pending)**: AC 1–4 as written:
    boot to `A>`; `ls`, `b:`, `texted`, `theodore`, `calc`; save a file in TextEd → Reset → the file is
    still there → Download; Swap/Eject disabled while running and inside `calc`/TextEd, enabled at `A>`
    and the monitor `>`; swap B to `work.bdd`, then `ls b:` shows it with no reboot. The Firefox/Safari part is moot (owner
    2026-12-10), and the PR says so. AC 4: Chrome's Task Manager shows the tab and its worker at ~0 % CPU
    at `A>`. AC 2's last step: open the downloaded image with `python3 bc64.py
    bc81asmc/bcOS/bcos_v1_2_0.b81` (disk A `os.bdd`, disk B the downloaded file) and `ls b:` / `cat`
    the file.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story; library facts checked from npm metadata/tarball and spike source (§2.2) |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal; pointers given anyway (§2.2, §2.3) |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1/A2 are non-blocking: the AC's own manual check settles them, and a failure shows as the designed load error |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2–T4 are sequential by file ownership; T1 is parallel |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | No toggle, no infra |

**Self-review note**: The facts this plan was least sure of are the CDN behaviours, which the sandbox
cannot verify because jsDelivr is blocked. Pyodide is therefore pinned to the exact package the spike ran,
and the xterm SRI values come from the npm tarball (A1/A2). The implementer of T2 must take extra care
with the idle guarantee (AC 4): no timers outside `running`. Proxy objects must be released each slice,
and media requests must be re-checked against `at_prompt()`. The plan makes two deliberate choices that
the PR must state. A steady cursor replaces design 4.2's blinking cursor, for AC 4. "`A>`" in AC 3 is read
as any bdos shell prompt, which is exactly `at_prompt()`. Changing `e2e_areas.py` makes this PR's quick
e2e run cover every area once. There is no browser smoke: jsDelivr is blocked by policy, and serving local
copies at intercepted URLs would route around that block.

Cross-family review: 7 accepted, 2 rejected.
