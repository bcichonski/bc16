# Web console: source discs, `.bdd` upload, responsive width, teleprinter paper look Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: the web console MVP (#6, #278, #279) is on master (fe6cc20). `src/web/` holds `index.html`,
    `app.js`, `worker.js` and `style.css`. The worker loads every disc listed in `manifest.json`. The page
    shows a fixed 80 × 25 xterm grid whose font scales with the frame width (font 3–28 px, horizontal
    scrollbar allowed). The look is a green phosphor CRT. The site build (`scripts/make_web.py`) already
    takes every `*.bdd` directly in `src/`, release discs first. But `.github/workflows/pages.yml` runs only
    `./buildos && ./buildtools && ./buildapps && ./makedisc`, so the source discs that `./makesrcdisc`
    builds (`srcbdos.bdd`, `srcbasm.bdd`, `srcbcc.bdd`, PR #253) never reach the site. The drive picker
    offers only session discs and *Blank*. There is no upload.
*   **Goal**:
    1. The site carries the source discs. The picker groups the discs into System / Source / Work.
    2. *Upload…* in the drive picker inserts a user `.bdd` (the `.bdd` part of #264).
    3. The terminal always fits 80 columns in the window width (432–1920 px, owner decision D5, which
       replaces AC 3's 360 px), with no horizontal scrollbar. The visible line count follows the window height, and the side panel moves below the
       paper on narrow windows.
    4. The terminal and page look like teleprinter paper: off-white paper, dark ink, and a typewriter-style
       mono font served from the site. A print head follows the cursor and the paper scrolls smoothly.
       Both animations are off under `prefers-reduced-motion` and never slow the output.
*   **In scope**: `pages.yml` (run `./makesrcdisc`), `scripts/make_web.py` (a disc `group` in the manifest),
    `src/web/*` (worker upload + groups, picker, layout, paper style, font, print head, paper scroll), a
    committed OFL font file with its licence, new release-suite tests, and docs (how-to + G19).
*   **Out of scope**: `.btap` upload and the tape deck (#264 / #265). The theme switcher and keeping the
    green theme selectable (#269): paper becomes the only look. Firefox/Safari (owner 2026-12-10:
    Chrome only). Persistence across reloads (#266). Any emulator, ROM or BC64 program change. Closing
    #264: the PR says in plain text that it covers the `.bdd` part of #264, with no closing keyword.

### 1.1 Technical Summary

*   **Touched projects**: `.github/workflows/pages.yml`, `scripts/make_web.py`, `src/web/` (all four files +
    new `src/web/fonts/`), `scripts/tests/` (new tests only), `docs/01-emulator.md`,
    `docs/specs/memory/design-decisions.md` (G19).
*   **New patterns**: a disc **group** in the site manifest and the worker state; a page → worker `upload`
    message; height-driven terminal rows (80 columns fixed, rows variable); decorative overlays (print
    head, paper-scroll nudge) that do a fixed amount of work per animation frame.
*   **Infrastructure changes**: the Pages build job also runs `./makesrcdisc`. No new external
    dependency (the font is committed to the repo, not loaded from a CDN).
*   **End-state observable behaviour**: the picker lists System (os, utils, bcc, basm), Source (srcbdos,
    srcbasm, srcbcc) and Work (work, blanks, uploads) discs. *Upload…* accepts a 262,144-byte image at a
    prompt and rejects any other size with a message. At 432 px width all 80 columns show in IBM Plex
    Mono on off-white paper. A small print head tracks the cursor column.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `pages.yml` build job, `scripts/make_web.py` (site build) | repo owner (bcichonski) |
| `src/web/worker.js` (Pyodide host, media protocol) | repo owner |
| `src/web/app.js`, `index.html`, `style.css`, `fonts/` (page) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  subgraph CI["pages.yml build job"]
    B["buildos / buildtools / buildapps / makedisc"] --> S["makesrcdisc (new)"]
    S --> MW["scripts/make_web.py"]
  end
  MW -->|"discs/*.bdd + manifest.json (discs[].group, new)"| SITE["dist/web (static site)"]
  FONT["src/web/fonts/ (IBM Plex Mono woff2 + OFL)"] --> MW
  SITE --> PAGE["app.js (page: terminal, picker, upload, layout, print head)"]
  PAGE <-->|"postMessage protocol (+ upload, + state.groups)"| W["worker.js (Pyodide)"]
  W --> WM["bc64_web.WebMachine (unchanged)"]
```

#### Flow diagram (upload happy path)

```mermaid
sequenceDiagram
  participant U as User
  participant P as app.js
  participant W as worker.js
  participant M as WebMachine
  U->>P: Swap… → Upload… → picks mydisc.bdd (262,144 bytes)
  P->>P: size check passes, read bytes
  P->>W: {type: upload, drive: B, name: "mydisc.bdd", data}
  W->>W: at prompt? size ok? unique session name
  W->>M: insert_disc(B, /discs/mydisc.bdd)
  W->>P: notice "B: mydisc.bdd inserted" + state (discs, groups: mydisc.bdd → work)
  U->>P: types "b:" then "ls"
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`. There is no new external API, repo or service. The font is a committed static file.
Its provenance is a verified fact (§3.1), not a runtime contract.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Minimum width / font | AC 3: "From 360 px to 1920 px", font "never below the agreed minimum" | Arithmetic: 80 columns × 0.6 em (Plex Mono advance 600/1000) × 9 px = 432 px > 360 px. Owner (bcichonski, 2026-12-11, relayed by the /grind coordinator in this run): "we can set minimal width to 432 px" | 360 px and a ~9 px minimum cannot both hold | Owner decision D5: supported width 432–1920 px, FONT_MIN 8.5 px, and the page keeps a 432 px minimum width below that. The PR states the change to AC 3. |
| Font candidates | Issue: "for example Courier Prime, IBM Plex Mono" | fontTools check: Courier Prime Regular has 0 of 128 box-drawing glyphs (U+2500–257F); IBM Plex Mono Regular has all 128 | Courier Prime fails "box-drawing must render in it" | IBM Plex Mono (D4) |
| Green theme | Issue §4: green "can remain as a selectable theme under #269" | Orchestrator: #269 not in scope | — | Paper is the only look. No theme switcher (#269 adds one). |
| Closing #264 | Issue: "Close #264's `.bdd` part with this issue" | Orchestrator: do not close #264 | — | PR text only ("covers the `.bdd` part of #264"), no closing keyword |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `.github/workflows/pages.yml` (build job, "Build the ignored intermediates" step) | Builds the inputs of the site. Its git-status guard fails on an untracked, non-ignored output. | Change: run `./makesrcdisc` after `./makedisc`, before the guard |
| `src/makesrcdisc`, `scripts/make_source_discs.py` | Build `src/srcbdos.bdd`, `srcbasm.bdd`, `srcbcc.bdd` (ignored by `.gitignore` `*.bdd`, verified with `git check-ignore`). They need `bdos/boot.sector` and `bdos/bdos.prg`. | Reference |
| `scripts/make_web.py` (`disc_paths`, the manifest `discs` list, module docstring) | Lists every `src/*.bdd`, release discs first. | Change: add `group` to each `discs[]` entry |
| `scripts/make_release.py` `BC64_BUILT_FILES` | The release (system) disc list `make_web` uses. | Reference |
| `src/web/worker.js` (manifest validation, `postState`, `swap`, `makeBlank`, handlers table, protocol header comment) | Session discs, the media protocol, change detection, download. | Change: groups in state, `upload` message |
| `src/web/app.js` (`buildPicker`, drive buttons, `createTerminal`, `fitFont`, constants) | Picker, terminal options and sizing. | Change: grouped picker + *Upload…*; width fit + height rows; paper theme; print head; paper scroll |
| `src/web/index.html` | Page structure, help panel, xterm CDN tags (keep the SRI tags as they are). | Change: preload/declare the font, a file input, help text for upload and source discs |
| `src/web/style.css` | Phosphor palette, frame with `overflow-x: auto`, flex layout. | Change: paper palette, narrow-width stacking, no horizontal overflow, tractor margins, print-head styles, reduced-motion rules |
| `src/web/fonts/` (new) | `IBMPlexMono-Regular.woff2` (unmodified) + the OFL licence text. | New |
| `scripts/tests/test_make_web.py`, `test_pages_workflow.py`, `test_web_site.py` | Release-suite tests (group `unit`, suite "release"). | New tests only (no existing test changes) |
| `src/tests/e2e_areas.py` rule `src/web/*` → no area | Verified: `src/web/fonts/…`, `pages.yml`, `scripts/make_web.py` select no area; **`.gitattributes` selects every area**. | Reference (do not touch `.gitattributes`) |
| `docs/01-emulator.md` "How to build and run the web console", `docs/specs/memory/design-decisions.md` G19 | How-to and the web console decision record. | Change |
| `CLAUDE.md` ("CI", `pages` paragraph), `README.md` (`pages` paragraph) | Describe what the Pages build runs. | Change |

### 2.4 Key Algorithms & Behaviour

**Disc groups (make_web → manifest → worker → page).**
*   `make_web` writes `group` for every `discs[]` entry using one rule:
    `work.bdd` → `work`; another release disc (from `BC64_BUILT_FILES`) → `system`; an extra disc whose name
    starts with `src` → `source`; any other extra disc → `work`. The source-disc names come from
    `make_source_discs.py` (`src` + disc key), so #258's new `src*.bdd` discs are grouped with no change.
*   The worker keeps a name → group map. Manifest discs use their `group`. A missing or unknown value
    counts as `system` (it is only a label, so it never fails the load). Blanks and uploads are `work`.
    Every `state` message carries `groups` (name → group) beside `discs`.
*   The picker shows the groups in the order System, Source, Work. Each group has a visible label and
    keeps session order inside. Empty groups are left out. The disc that is in the other drive is still
    left out (#279 D6). After the groups come *Blank (new, needs format)* and *Upload…*.

**Upload (`.bdd`).**
*   Page: *Upload…* opens a file chooser (`.bdd` filter as a hint only). The page checks the file size
    **before reading it**. Any size other than 262,144 bytes is rejected with a notice. The notice names
    the file and its size, says the image must be exactly 262,144 bytes, and says the drive keeps its disc.
    Nothing is sent. Otherwise the bytes go to the worker as an `upload` message
    (`drive`, `name`, `data`), transferred.
*   Worker (authoritative, atomic): a drive other than A/B is ignored silently, as `swap` does (the page
    never sends one). It refuses with the existing "return to a
    prompt" notice when not at a prompt (same rule as swap), and checks the size again. It sanitises the
    name: characters outside `[A-Za-z0-9._-]` become `_`, a leading non-alphanumeric is stripped, an empty
    result becomes `upload`, a lower-case `.bdd` suffix is ensured, and the length is capped. It makes the
    name unique among session discs by adding `-2`, `-3`, … before `.bdd`. It writes the image to
    `/discs/<name>` and records its original bytes (so change detection and *Download* work), adds it to
    the session as `work`, and inserts it with the same path as swap. If the insert is refused, **or throws**
    (the glue turns only `MediaNotAllowed` into a refusal), the staged file, the original bytes, the
    session entry and the group entry are all removed again (nothing changes), and the refusal or error is
    shown as a notice.
    On success it shows the notice `<drive>: <name> inserted` and posts the state.
*   Download needs no change. It reads the FS file, so an unchanged upload downloads byte-identical.
*   An uploaded disc then behaves like any session disc: swap, eject, changed marker, `beforeunload`.

**Responsive terminal (80 columns, variable rows).**
*   Columns are always 80. **Font size** = the largest half-pixel size in [FONT_MIN, FONT_MAX] at which
    the measured 80-column screen fits the frame's content width. It is measured from the rendered screen
    width, as `fitFont` does today. **Below 432 px** (owner decision D5) the page keeps a minimum width of
    432 px. The page then scrolls horizontally, the font stays at FONT_MIN, and the 80 columns still fit
    the 432 px paper.
*   **Rows** = the number of whole cell heights that fit between the paper's top and the bottom of the
    viewport, after leaving room for the chips row under the paper, and at least MIN_ROWS. The count
    comes from the viewport height and the frame's position, never from the frame's own height (no
    ResizeObserver feedback loop). The terminal is resized to 80 × rows. Rows are recomputed on window
    resize, frame width change, font change and after the web font loads.
*   **No printed line is lost on a resize.** The total line capacity (rows + scrollback) never decreases
    during the session. Before rows shrink, the scrollback grows by the same amount, so the lines pushed
    off the paper stay in the scrollback. They are not trimmed, which xterm does when rows + scrollback
    shrinks. The base scrollback is 1,000 lines, as today. Only lines older than the capacity are dropped,
    as today (A3).
*   **Layout**: at a viewport width ≤ the stacking breakpoint the side panel (drives + help) sits **below**
    the paper at full width. Page and frame horizontal padding shrink so that 80 columns at FONT_MIN fit
    in 432 px.
    The tractor-feed margins are shown only above the margin breakpoint. No element may make the page
    wider than the viewport (no horizontal scrollbar on `html`/`body` or on the frame from 432 to 1920 px).
    Vertical page scrolling is allowed, for example to reach the stacked panel.
*   **Font loading**: the terminal measures its cells only after the bundled font has loaded (or failed),
    so the first fit uses the real font. A failed font falls back to the monospace stack and the console
    still works.

**Paper look.**
*   The terminal has an off-white paper background and dark ink (palette in §3.1), a steady block cursor
    in ink, and a light-blue selection that keeps the ink readable. There is no text glow, text shadow,
    or gradient behind the text. Tractor-feed holes are decorative and sit in side margins outside the
    text area. There is no perforation line (optional in the issue and not done, D9).
*   The chrome (header, toolbar, status, chips, drive and help panels, buttons, overlay, run-error panel)
    uses the same paper/ink palette. Status colours are the darker variants in §3.1, so every text colour
    meets WCAG AA (≥ 4.5:1) on its background.

**Print head and paper scroll (decorative, never on the output path).**
*   Output is written to the terminal exactly as today: at once, in arrival order, never held back for an
    animation.
*   Animation state is updated **at most once per animation frame**. Terminal events only mark the frame
    as needing an update. The per-frame work is constant: it does not depend on how many bytes arrived.
*   **Print head**: a small element (`aria-hidden`, `pointer-events: none`) in the frame. It sits at the
    cursor's column on the cursor's line and moves there with a short CSS transition. It is hidden while
    the user has scrolled back from the bottom.
*   **Counting output scrolls**: n is the number of line feeds the terminal processed since the last
    frame. It is counted from xterm's line-feed event and capped at SMOOTH_MAX_LINES + 1, and it is
    **not** a buffer-position delta: once the scrollback is full, xterm recycles lines without moving the
    buffer position. A line feed counts as a paper scroll only when the cursor was on the last row and
    the view was at the bottom. User scrolling (wheel, scrollbar) and resizes never add to n. A resize
    resets n and cancels any nudge.
*   **Paper scroll**: when n ≥ 1 and n ≤ SMOOTH_MAX_LINES,
    the visible screen layer is shifted down by n cell heights and eased back to 0 over SCROLL_MS. If
    n > SMOOTH_MAX_LINES (bulk output), or a nudge is already running, or the user has scrolled back, it
    jumps (any running nudge is cancelled, never queued). It uses a transform only, so the text stays
    selectable and copyable through xterm as today.
*   **Reduced motion**: under `prefers-reduced-motion: reduce` the print head is not shown and the paper
    jumps. This is checked live (a media-query change applies at once). The existing status-pulse rule
    stays.
*   Idle stays idle (#279 D5): no animation-frame loop runs unless an update is pending.

---

## 3. Key Decisions & Assumptions

*   **D1 — Source discs come from `pages.yml`, not from `make_web`.** The build step also runs
    `./makesrcdisc` after `./makedisc`, inside the same step and before the git-status guard. `make_web.py`
    needs no list change, since it already takes every `src/*.bdd` (verified in `disc_paths`).
    `make_release.BC64_BUILT_FILES` is **not** changed, because the source discs are not part of the release
    zip (docs/05-bdos.md, "The source discs").
*   **D2 — Groups are explicit data in the manifest** (owner rule "explicit over hidden state"). The page
    does not guess from names. `make_web` applies the one rule in §2.4, and the worker passes it through in
    `state.groups`. The labels are System / Source / Work. Uploads and blanks are Work.
*   **D3 — Upload validation is done twice: page and worker.** The page rejects a wrong size before reading
    the file, which gives a fast, clear message and never reads a huge file. The worker check is the
    authoritative one. A wrong-size or refused upload changes nothing: same drives, same session list.
    A name clash is renamed (`-2`, …) rather than replacing a session disc, so no user data is lost.
*   **D4 — Font: IBM Plex Mono Regular, committed unmodified.** It has all of printable ASCII and all 128
    box-drawing glyphs (verified with fontTools; Courier Prime has none). It is licensed under the SIL OFL
    1.1 and has a mono advance of 0.6 em. Its IBM typewriter-style slab shapes fit the teleprinter look.
    The file is the `complete/woff2` Regular from npm `@ibm/plex-mono@2.5.0`, about 48 KB. It is shipped
    **unmodified** (no subsetting): the OFL Reserved Font Name "Plex" forbids a modified copy under that
    name. The licence text from the same package goes beside it in `src/web/fonts/`. It is served from the
    site with no runtime font CDN. Only the Regular weight is shipped (the BC64 prints no bold). Since
    `src/` goes into the release zip, the font and its licence are shipped there too, which the OFL allows.
*   **D5 — Owner decision: minimum width 432 px, minimum font 8.5 px CSS.** The owner (bcichonski,
    2026-12-11, relayed by the /grind coordinator in this run) said "we can set minimal width to 432 px".
    This **overrides AC 3's 360 px**: the supported window width is 432–1920 px. The font minimum is the
    size at which 80 columns of IBM Plex Mono (0.6 em) fit a 432 px window, about 9 px. 9 px needs the full
    432 px for the text alone (80 × 5.4), so after the narrowest page and frame padding and border (about
    15–20 px) the largest half-pixel size that fits is **8.5 px**. That is FONT_MIN. Below 432 px the page
    keeps a 432 px minimum width (horizontal page scroll is acceptable there), and the font never shrinks
    below FONT_MIN. The PR states the AC 3 change and cites the owner.
*   **D6 — Rows follow the height, minimum 8, no fixed maximum.** "As many lines as fit the height"
    (issue §3). Below 8 rows the page scrolls vertically instead.
*   **D7 — Side panel stacks below the paper at viewport width ≤ 960 px.** At that width the paper alone
    gets the whole width, so the font stays at about 11 px or more down to tablets.
*   **D8 — Paper is the only look; no theme switcher** (#269 owns themes). The phosphor palette is
    removed from `style.css` and `app.js` (git history keeps it for #269).
*   **D9 — Continuous-form details**: tractor-feed holes in the side margins above 720 px width only. **No
    perforation line**: it is optional in the issue, and a line drawn every N rows would have to scroll
    in sync with xterm's viewport, which brings risk with no AC behind it.
*   **D10 — Both animations are built** (print head + paper scroll) on the frame-coalesced design in
    §2.4. They are decorative overlays and never sit on the output path. A bulk-output frame never
    animates, so a long listing prints at the speed it has without them (AC 5).
*   **D11 — Tests: no browser test committed** (#279 D12, still in force). The committed tests are
    release-suite tests: the manifest group rule, the `pages.yml` order (`./makesrcdisc` after `./makedisc`,
    before `make_web.py`), and the built site (every local `url()` in `style.css` resolves to a file of
    the site, and the page loads no font from an external URL). The browser ACs are checked with a local,
    **uncommitted** Playwright Chromium smoke (§5). Owner rules apply: no tests parsing docs text, no
    count pins, no exact UI strings.
*   **D12 — Do not touch `.gitattributes`.** The woff2 is binary (git detects it with no attribute), and an
    edit to `.gitattributes` selects every e2e area (verified with `e2e_areas.areas_for_path`).
*   **D13 — Size log skipped**: estimated code-length change of the BC64 programs is 0 % (only JS, CSS,
    HTML, the workflow and Python site tooling change, with no `.b`, `.basm` or ROM change), so it is
    ≤ 2 %.
*   **D14 — Eager disc fetch stays.** The worker still fetches every manifest disc before power-on. The
    three source discs add about 768 KB to the roughly 10 MB first load. Lazy loading is not needed.
*   **D15 — `src/web/fonts/` is a new page subfolder.** It is not ignored (verified with
    `git check-ignore`). `make_web` copies the tracked page files recursively (`tracked_page_files` /
    `copy_page`). #279 D1's rule against `lib/`, `build/` and `dist/` folder names still holds. New files
    must be `git add`-ed before `make_web.py` sees them.
*   **Assumption A1** (non-blocking): the owner's 432 px is the window (viewport) width, so page padding
    is included in it, and "≈9 px" is the fit rule, not an exact value. Hence 8.5 px (D5).
*   **Assumption A2** (non-blocking): AC 1's "built by `pages.yml`" is verified by the workflow structure
    test plus a local `./makesrcdisc` + `make_web.py` run. A live Pages deploy is not possible here (the
    PAT cannot dispatch workflows), and the owner deploys on the next `bc64-v*` tag or dispatch.
*   **Assumption A3** (non-blocking): the issue's "the scrollback keeps everything" means that lines
    leaving the paper on a resize stay in the scrollback (§2.4). It does not mean unbounded history. The
    1,000-line base cap of #279 stays, and the capacity never shrinks.
*   **D16 — Workflow lint.** `pages.yml` is linted with `actionlint` (for example the `actionlint-py` wheel
    installed into the scratchpad with `pip install --target`). If it cannot be obtained in the sandbox,
    the fallback is a YAML parse with PyYAML installed the same way, recorded in the PR. Nothing is
    committed for the lint.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Disc image size (upload) | exactly 262,144 bytes (128 × 16 × 128) | issue / #264 / design 3.5; same as the existing blank size | `app.js` check + `worker.js` (reuse the blank-size constant) |
| Group rule | `work.bdd` → work; other release discs → system; extra `src*` → source; other extras → work; blanks/uploads → work; missing/unknown in manifest → system | D2 | `make_web.py`, `worker.js` |
| Group order / labels | System, Source, Work | issue §1 | `app.js` |
| Upload name clash | append `-2`, `-3`, … before `.bdd` | D3 | `worker.js` |
| Columns | 80 (fixed) | AC 3 | `app.js` |
| Supported width | 432–1920 px; below 432 px the page keeps `min-width: 432px` (horizontal page scroll allowed) | owner decision D5 (replaces AC 3's 360 px) | `style.css` |
| FONT_MIN / FONT_MAX | 8.5 px / 28 px (CSS), half-pixel steps | D5 (owner: 80 columns fit 432 px, about 9 px); max unchanged | `app.js` |
| MIN_ROWS | 8, no maximum | D6 | `app.js` |
| Scrollback | base 1,000 lines; rows + scrollback never decreases (scrollback grows before rows shrink) | #279, story §3, A3 | `app.js` |
| Stacking breakpoint | viewport width ≤ 960 px → panel below paper | D7 | `style.css` |
| Tractor margins | shown only at viewport width > 720 px | D9 | `style.css` |
| Paper / ink | paper `#fbf8ef`, ink `#1f1d1a` (15.8:1), page desk `#e9e4d8` (ink 13.3:1) | AC 4 (WCAG AA) | `style.css`, `app.js` theme |
| Secondary text | `#5a554c` (7.0:1 on paper, 5.8:1 on desk) | AA | `style.css` |
| Status colours | running `#8a5a00` (5.6:1), wait `#1e6b34` (6.2:1), error `#b3261e` (6.2:1), link `#1f4e8c` (7.8:1); contrast on paper, all ≥ 4.5:1 on desk too | AA | `style.css` |
| Selection | background `#c9dcf0` (ink on it 12.0:1) | AA, copyable text | `app.js` theme |
| Font | IBM Plex Mono Regular, `@ibm/plex-mono@2.5.0` `fonts/complete/woff2/IBMPlexMono-Regular.woff2`, sha256 `ba204497f16b6d334cee9d1e963a831b73e3a56e1d6300a8489d18df7214b350`, plus `LICENSE.txt` (OFL 1.1, RFN "Plex") from the same package | D4 | `src/web/fonts/` |
| SMOOTH_MAX_LINES / SCROLL_MS | 2 line feeds per frame (counted from line-feed events, capped at 3) / about 80 ms | D10 | `app.js` |
| Print-head transition | short (≤ 80 ms), transform only | D10 | `style.css` |
| Reduced motion | print head hidden, paper jumps, live media-query | AC 5 | `app.js` + `style.css` |
| Size log | skipped (0 % ≤ 2 %) | D13 | — |

Fetching the font: the npm registry and jsDelivr are reachable from the sandbox. Both were verified by
downloading `@ibm/plex-mono@2.5.0` and checking its glyph coverage. The implementer fetches the same tarball
(`npm pack @ibm/plex-mono@2.5.0` or the registry tarball URL) and checks the sha256 above.

### 3.2 Open Questions

No open questions. The unresolved points were closed as assumptions A1–A3, the owner decision D5 and D8, as
unattended mode requires. None of them is a business, security or stakeholder-only fact.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Source discs in the Pages build + disc groups in the manifest | — | `Low` |
| `T2` | Worker: disc groups in state + `upload` message | — | `Medium` |
| `T3` | Paper look, bundled font and responsive 80-column layout | — | `Medium` |
| `T4` | Page: grouped picker + *Upload…* | `T1`, `T2`, `T3` | `Medium` |
| `T5` | Print head + smooth paper scroll (reduced-motion aware) | `T4` | `High` |
| `T6` | Docs: how-to and G19 | `T1`, `T4`, `T5` | `Low` |

T1, T2 and T3 touch disjoint files and can run in parallel. T4 and T5 both edit `app.js` and `style.css`,
so they run in sequence.

### T1 — Source discs in the Pages build + disc groups in the manifest

*   **Goal**: the Pages build produces the source discs, and every manifest disc carries its group.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `.github/workflows/pages.yml` (build step), `scripts/make_web.py` (manifest `discs`, docstring),
    `scripts/make_release.py` `BC64_BUILT_FILES`, `scripts/make_source_discs.py` (disc names).
*   **Definition of Done**:
    *   The build step runs `./makesrcdisc` after `./makedisc`, in the same step and before the
        git-status guard. The workflow comment mentions the source discs.
    *   Each manifest `discs[]` entry has `name`, `path` and `group`, set by the rule in §3.1. Order is
        unchanged (release discs first).
    *   The `make_web.py` docstring lists the new field.
    *   Locally, `git status --porcelain` is the same before and after
        `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && ./makesrcdisc`. The worktree
        already holds untracked plan files, so compare the two outputs rather than expecting empty. Then
        `python3 scripts/make_web.py` writes all eight discs with the right groups.
    *   `pages.yml` passes the workflow lint (D16).
*   **Tests expected** (release suite, new only): the group rule over stand-in discs (a release disc, `work.bdd`, an
    `src*` extra, another extra). The `pages.yml` build job runs `./makesrcdisc` after `./makedisc` and
    before `scripts/make_web.py` (reuse the existing text helpers). No count pins.
*   **Tests to modify**: None.

### T2 — Worker: disc groups in state + `upload` message

*   **Goal**: the worker exposes disc groups and accepts an uploaded image with the §2.4 rules.
*   **Depends on**: — (the manifest `group` field is defined in §3.1, and a missing one counts as `system`).
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/worker.js` (protocol header comment, `fetchManifest`, `postState`, `makeBlank`,
    `swap`, `changeDisc`, `mediaAllowed`, handlers table, `DISC_NAME_RE`, `BLANK_SIZE`). `PY_GLUE` and
    `bc64_web.py` stay **unchanged**.
*   **Definition of Done**:
    *   The protocol comment documents `{type: "upload", drive, name, data: Uint8Array}` and `state.groups`.
    *   `state` carries `groups` for every session disc. Blanks are `work`.
    *   A drive other than A/B is ignored silently, as in `swap`.
    *   `upload` is atomic: a refusal (wrong size, not at a prompt, insert refused) or an exception thrown
        by the insert leaves the drives, session list, groups, originals and FS as they were (the staged
        file is removed), with a clear notice. Success inserts the
        disc, adds it as `work` with its original bytes, shows `<drive>: <name> inserted`, and posts the
        state.
    *   The name is sanitised and made unique as in §3.1. A clash never overwrites a session disc.
    *   An unchanged upload downloads byte-identical. A changed one shows the *changed* marker as other
        discs do.
*   **Tests expected**: no committed browser test (D11). `test_web_worker_glue.py` must still pass, since
    the glue is not touched. Upload into A and into B, wrong-size reject, refusal away from a prompt, the
    name clash and the byte-identical download are covered by the local Playwright smoke in §5 (AC 2).
*   **Tests to modify**: None.

### T3 — Paper look, bundled font and responsive 80-column layout

*   **Goal**: paper/ink look with IBM Plex Mono served from the site, 80 columns at any width from 432 to
    1920 px (owner decision D5), rows that follow the height, and the side panel stacked below on narrow windows.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/style.css` (whole palette, `.main` / `.screen` / `.side-slot` / `.terminal-frame`),
    `src/web/app.js` (`COLS` / `ROWS` / `FONT_*` constants, `createTerminal`, `fitFont`, theme),
    `src/web/index.html` (font preload), new `src/web/fonts/` (woff2 + licence, §3.1),
    `scripts/tests/test_web_site.py` (new tests only).
*   **Definition of Done**:
    *   `@font-face` for IBM Plex Mono points to the local file. No font is loaded from any external URL.
        The terminal font stack starts with it and falls back to the current monospace stack.
    *   The terminal is created or re-measured after the font has loaded (or failed).
    *   Width fit and height-driven rows follow §2.4 and §3.1. There is no ResizeObserver feedback loop
        and no polling. No horizontal scrollbar from 432 to 1920 px. The font is never below 8.5 px. Below
        432 px the page keeps its 432 px minimum width (page scrolls horizontally, font stays at 8.5 px).
    *   A row shrink never loses a printed line: rows + scrollback never decreases (§2.4, §3.1).
    *   The side panel stacks below at ≤ 960 px. Tractor margins show only above 720 px.
    *   The paper palette in §3.1 is used for the terminal theme and all chrome. There is no glow,
        gradient or shadow behind text. The overlay, run-error panel, chips, help and drive panels are
        restyled. The phosphor palette is gone.
    *   The font file is byte-identical to the sha256 in §3.1, and its licence file is beside it.
*   **Tests expected** (release suite, new only, in `test_web_site.py` style): every local `url(...)` in the
    page stylesheet resolves to a file of the built site, and no `@font-face` source or stylesheet
    `url()` is external. The existing local-reference and pinning tests keep passing. No exact
    colour, size or string pins.
*   **Tests to modify**: None.

### T4 — Page: grouped picker + *Upload…*

*   **Goal**: the drive picker shows discs grouped System / Source / Work and offers *Upload…* wired to
    the worker's `upload` message.
*   **Depends on**: `T1` (its AC 1 smoke needs the source discs in the site), `T2` (protocol), `T3` (it
    shares `app.js`, `style.css` and `index.html`).
*   **Complexity**: `Medium`
*   **Pointers**: `src/web/app.js` (`buildPicker`, `updateDrives`, `showNotice`, drive button wiring),
    `src/web/index.html` (a file input and the help panel's Discs list), `src/web/style.css` (picker group
    labels).
*   **Definition of Done**:
    *   The picker renders the groups in the §3.1 order with visible labels. It skips empty groups and
        still leaves out the other drive's disc. *Blank* and *Upload…* come last.
    *   *Upload…* is available only when swap is (at a prompt). The size check happens before reading the
        file, and a wrong size shows the clear notice while the drive keeps its disc. A valid file is sent
        to the worker with its bytes transferred. Choosing the same file twice in a row still works (the
        input resets).
    *   The help panel mentions the source discs and *Upload…* (exactly 262,144 bytes, prompt-only).
*   **Tests expected**: none committed (D11). The local smoke covers AC 1 and AC 2 (§5).
*   **Tests to modify**: None.

### T5 — Print head + smooth paper scroll (reduced-motion aware)

*   **Goal**: a print head that follows the cursor column on the current line and paper that scrolls
    smoothly on line feeds. Both are off under `prefers-reduced-motion` and never slow output.
*   **Depends on**: `T4` (it shares `app.js` and `style.css`, and it builds on T3's frame and cell metrics).
    Through T4 it also follows T1, whose `srcbdos.bdd` its timing smoke needs.
*   **Complexity**: `High`. This is timing-sensitive work against xterm's render and scroll events, and
    AC 5 is a performance criterion.
*   **Pointers**: `src/web/app.js` (terminal events, `handlers.out`, `fitFont`), `src/web/style.css`
    (head element, transitions, the reduced-motion media query).
*   **Definition of Done**:
    *   It meets the §2.4 rules: output is written at once, updates are coalesced to one per animation
        frame with constant work per frame, bulk frames (more than 2 lines) jump, a running nudge is
        cancelled rather than queued, and there is no frame loop while idle.
    *   The head is `aria-hidden` and `pointer-events: none`. Text selection and copy work as before.
    *   Under `prefers-reduced-motion: reduce`, live, the head is hidden and the paper jumps.
    *   After a font or row change, the head position and the scroll nudge use the current cell size.
    *   Output scrolls are counted from line feeds (capped), not from buffer-position deltas. They still
        animate after the scrollback is full. User scrolling and resizes never start a nudge.
*   **Tests expected**: none committed (D11). The local smoke (§5, AC 5) times the `cat -c` of a large
    source file from `srcbdos.bdd` up to the **rendered** final prompt, motion on vs `reducedMotion: 'reduce'`.
    It checks the head tracks the cursor column, a single controlled line feed eases with motion and jumps
    under reduced motion, and the nudge still runs after the scrollback is full.
*   **Tests to modify**: None.

### T6 — Docs: how-to and G19

*   **Goal**: the docs match the new site.
*   **Depends on**: `T1`, `T4`, `T5`.
*   **Complexity**: `Low`
*   **Pointers**: `docs/01-emulator.md` ("How to build and run the web console" and the `src/web` paragraph),
    `docs/specs/memory/design-decisions.md` G19 (usage bullets: runtime dependencies, site, tests); `CLAUDE.md` and `README.md` `pages` paragraphs.
*   **Definition of Done**:
    *   The how-to build command includes `./makesrcdisc`. It describes the disc groups and *Upload…*
        (262,144 bytes, prompt-only, byte-identical download), the paper look, and the font served from
        the site (IBM Plex Mono, OFL, in `src/web/fonts/`).
    *   G19 notes that the font is part of the site (not a CDN dependency), that paper is the default look
        (themes are #269), and that the `pages` build includes the source discs.
    *   The `pages` workflow paragraphs in `CLAUDE.md` ("CI") and `README.md` say that the build also runs
        `./makesrcdisc`.
    *   `docs/analysis/*` (historical design) and the roadmap "Done" columns are not edited.
*   **Tests expected**: none (owner rule: no tests pinned to docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit / release suites**: `python3 run_tests.py --group unit`, all green (includes the new release
    tests).
*   **e2e (impacted only, owner rule)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
    The expected selection is no area, because `src/web/*`, `scripts/*` and `pages.yml` select none
    (verified). Do not run the full suite.
*   **Workflow lint**: `actionlint .github/workflows/pages.yml`, or the PyYAML fallback (D16).
*   **Local site**: record `git status --porcelain`, then run
    `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && ./makesrcdisc && cd ..`, then record
    `git status --porcelain` again (expect it unchanged). Then `python3 scripts/make_web.py` and
    `python3 -m http.server -d dist/web`.
*   **Playwright Chromium smoke (local, uncommitted, scripts in the scratchpad;**
    `NODE_PATH=$(npm root -g)`, wait for `#status[data-state=wait]`):
    *   AC 1: the picker shows the three source discs under Source. Swap B to each in turn at `A>`,
        and `ls b:` lists files.
    *   AC 2: use a disc with **non-system** files, so that plain `ls` shows them. `work.bdd` holds only
        system entries, which `ls` hides without `-a`. Copy `src/utils.bdd` under a new name (for example
        `mine.bdd`). At `A>`, upload it into B, and `ls b:` lists a known file such as TEXTED.PRG with no
        reset. Upload it again into A (it gets a unique name), and `ls a:` lists the same known file. Upload
        a 1,000-byte file: the notice names the size rule and the drive keeps its disc. While a program
        waits for its own input (not at a prompt), *Upload…* is unavailable, and a forced `upload` message
        leaves the drive unchanged with a notice. Download an unchanged upload and compare its bytes with
        the source file. An upload whose name clashes is renamed.
    *   AC 3 (432–1920 px, owner decision D5): at viewport widths 432, 768, 1024, 1366 and 1920 (heights
        640, 400 landscape and 1080), `document.documentElement.scrollWidth <= innerWidth` and the frame
        has no horizontal overflow. The screen shows 80 columns, the computed terminal font size is
        ≥ 8.5 px, and the row count changes with the height. The side panel is below the paper at
        ≤ 960 px. At 360 px (below the minimum) the font is still 8.5 px, the page is 432 px wide
        (horizontal page scroll), and the frame shows 80 columns. Scrollback survival: print numbered
        lines until the scrollback is full, shrink the height, and check that no numbered line within the
        capacity is lost.
    *   AC 4: the computed font family of the terminal rows is IBM Plex Mono, loaded from the site
        (`document.fonts.check`, and the request log shows no external font host). Text vs paper
        contrast is ≥ 4.5:1, computed from the computed colours. Box drawing: the guest cannot type or
        echo Unicode, so the smoke writes a known box-drawing and printable-ASCII sample **directly to
        the xterm instance**. It checks that the sample renders in the bundled face (for example with
        `document.fonts.check` for those code points and a width comparison against the fallback). The
        glyph coverage of the bundled file is also checked with fontTools (§3.1).
    *   AC 5: time `cat -c` of the largest source file on `srcbdos.bdd` from Enter until the final prompt
        is **rendered in xterm**: the terminal buffer's last line holds the prompt after the write
        callback, not the worker's `wait` status, which can arrive before xterm has parsed the output.
        Three runs with motion and three with `reducedMotion: 'reduce'`. The motion runs are not slower
        beyond run-to-run noise, and the listing text is identical. A single controlled line feed at a
        prompt eases (a transform transition runs) with motion and jumps (no transition) under reduced
        motion. Under reduced motion the print head is hidden. Text selection
        and copy still work.
    *   AC 6: Chrome (Playwright Chromium) only.
*   **PR notes**: font choice and why (D4), the owner decision D5 (432 px minimum width replaces AC 3's
    360 px; FONT_MIN 8.5 px), the lint used (D16), the `.bdd` part of #264 covered (no closing keyword), and that the live Pages deploy
    happens on the next tag or dispatch (A2).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story. Local facts cite files; font provenance cites package path + sha256 |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1–A2 are non-blocking and closed with a rationale (unattended mode). No OQ needed |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | Theme switcher and perforation are explicitly not done (D8, D9). Both animations are built (D10) |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | Same-file tasks are sequenced (T4 → T5). T4 depends on T1 for its source-disc smoke |
| Required infra reflected (toggle / bicep) | N/A | No toggle key, no Service Bus |

**Self-review note**: the main uncertainty was the unstated minimum font. 80 columns at 360 px are
incompatible with a ~9 px minimum, and the owner resolved it: the minimum width is 432 px and the minimum
font is 8.5 px (D5, which replaces AC 3's 360 px).
The font was checked here, not assumed: IBM Plex Mono covers ASCII and box drawing, and Courier Prime has
no box drawing. The implementer must ship the unmodified file because of the Reserved Font Name. Take extra
care in T5: the animations must stay off the output path, with one update per frame and no queued nudges.
In T3, the row computation must not feed back through the frame's own height. Do not edit `.gitattributes`
(it selects every e2e area). In T3, a row shrink must grow the scrollback first so no printed line is trimmed.
In T5, count output scrolls from line feeds, not from buffer-position deltas.

Cross-family review: 9 accepted, 0 rejected.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
