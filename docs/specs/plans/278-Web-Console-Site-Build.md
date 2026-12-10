# Web console: site build (`scripts/make_web.py`) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

---

## 1. Problem Statement

*   **Context**: The web console (#6) is delivered step by step (`docs/analysis/10-web-console-roadmap.md`). Steps 2–4 are merged: the machine lives in `src/bc64/bc64_machine.py` (#275), media are host-managed (#276), and `src/bc64/bc64_web.py` (#277) provides `WebMachine` plus `read_map_addresses(path)`, which reads `readstr_loop` and `var_promptbuf` from `bcos.map`. There is no way yet to turn the build outputs (ROM, `bcos.map`, the disc images) and the emulator sources into a static site that a browser can load. Design: `docs/analysis/09-web-console.md` §3.7 (roadmap step 5).
*   **Goal**: a stdlib-only script, `scripts/make_web.py`, that assembles the static site in `dist/web/` from the sources and the build outputs. Afterwards `python3 -m http.server -d dist/web` serves it. The page itself (`src/web/*`) is #279 and the Pages workflow is #6 (step 7).
*   **In scope**: `scripts/make_web.py`; `scripts/tests/test_make_web.py` (release suite); one command line in the root `CLAUDE.md`.
*   **Out of scope**: any file in `src/web/` (the page, #279); `.github/workflows/pages.yml` and the "how to build and run the web console" section of `docs/01-emulator.md` (#6, step 7); a browser test (owner 2026-12-09, roadmap "Not in this plan"); any change to `make_release.py`, `bc64_web.py`, `run_tests.py`, `src/tests/e2e_areas.py` or `.gitignore`.

### 1.1 Technical Summary

*   **Touched projects**: `scripts/` (new script + new test module), root `CLAUDE.md` (one command line).
*   **New patterns / abstractions**: none. The script follows `make_release.py`: a single error type reported as one `make_web: error: …` line with exit code 1, an optional built-output root for tests, and `make_release.BC64_BUILT_FILES` / `BUILD_COMMAND` as the one list of build outputs.
*   **Infrastructure changes**: None. `dist/` is already ignored (`.gitignore` has `dist/`; `git check-ignore dist/web/x` matches it), so the scope line "`dist/` is ignored" is already met and needs no change.
*   **End-state observable behaviour**: after a build, `python3 scripts/make_web.py` writes `dist/web/` with the page files (when `src/web/` exists), `bc64py.zip`, the ROM, every `.bdd` disc image the build produced (owner decision D12) and `manifest.json`, and prints the output path. When a build output is missing it writes nothing, prints one line naming the missing file and the build command, and exits 1.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| `scripts/make_web.py` (new), `scripts/tests/test_make_web.py` (new) | repo owner (bcichonski) |
| `scripts/make_release.py` (reused constants, read-only) | repo owner |
| `src/bc64/bc64_web.py` (reused map reader, read-only) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  subgraph build["build outputs (ignored, from ./buildos ./buildtools ./buildapps ./makedisc)"]
    rom["src/bc81asmc/bcOS/bcos_v1_2_0.b81"]
    map["src/bc81asmc/bcOS/bcos.map"]
    discs["src/*.bdd (os, utils, bcc, basm, work required; any other, e.g. makesrcdisc src*.bdd, too)"]
  end
  subgraph sources["tracked sources"]
    web["src/web/* (page, #279; may be absent)"]
    emu["src/bc8183_isa.py, src/bc64.py, src/bc64/*.py"]
  end
  mr["scripts/make_release.py<br/>BC64_BUILT_FILES, BUILD_COMMAND, find_root, git"]
  bw["src/bc64/bc64_web.py<br/>read_map_addresses"]
  mw["scripts/make_web.py"]
  site["dist/web/<br/>page files, bc64py.zip, rom/, discs/, manifest.json"]
  mr --> mw
  bw --> mw
  rom --> mw
  map --> mw
  discs --> mw
  web --> mw
  emu --> mw
  mw --> site
  site --> http["python3 -m http.server -d dist/web"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant U as developer / pages.yml (later)
  participant MW as make_web.py
  participant FS as working tree
  U->>MW: python3 scripts/make_web.py [--out DIR]
  MW->>FS: check every input exists (ROM, bcos.map, required discs, emulator sources)
  MW->>FS: list every src/*.bdd (owner: all discs)
  MW->>FS: read readstr_loop, var_promptbuf from bcos.map (bc64_web.read_map_addresses)
  MW->>FS: read commit (git rev-parse HEAD)
  MW->>FS: stage the whole site in a temp folder beside the output: src/web/* (if present), bc64py.zip, ROM, discs, manifest.json
  MW->>FS: swap the staged site in place of the output folder
  MW-->>U: prints the output folder
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`. No external repository, API or service is involved. The only consumer of the site layout and `manifest.json` is the page of #279, which does not exist yet; this plan fixes the layout (§3.1) so #279 can build on it.

**Source Conflict Log**

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `src/web/` contents | Issue scope: "copy `src/web/*` into `dist/web/`" | Repo: `src/web/` does not exist on master (the page is #279, which needs this step) | Nothing to copy yet | Copy `src/web/` when present; when absent, build the rest of the site and print a note. No placeholder page (Decision D3). |
| "`dist/` is ignored" | Issue scope lists it as work | `.gitignore` already contains `dist/` (verified with `git check-ignore`) | Already done | No `.gitignore` change; a test guards that the default output folder stays ignored. |
| Disc set | Issue scope / doc 09 §3.7: "the five discs" | Owner decision 2026-12-10: "discs: all .bdd" | Fixed five vs every built disc | Owner wins: every `*.bdd` the build produced (D12); `BC64_BUILT_FILES` discs stay required. |
| "ROM version" | Issue / doc 09 §3.7: "ROM version string" | Repo: version appears as the ROM file name `bcos_v1_2_0.b81` (`bcos_rom.ROM_NAME`, `make_release.BC64_BUILT_FILES`) and as the banner `bcOS 1.2` in `bcoslib.basm`; no version constant | Which string | Derive it from the ROM file name of the build-output list (Decision D5). |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `scripts/make_web.py` | The site builder: CLI, input checks, zip, copy, manifest. Stdlib only. | New |
| `scripts/tests/test_make_web.py` | Release-suite tests on a fake output tree in a temp folder; never needs a disc build. Auto-discovered by `run_tests.py` (release suite = `discover -s tests -p test_*.py` in `scripts/`). | New |
| `scripts/make_release.py` | Owns the list of build outputs (`BC64_BUILT_FILES`: the ROM + `src/os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd`), `BUILD_COMMAND`, `find_root`, `git`. The `make_bc64(root, tag, out_dir, built_root=None)` pattern and its missing-output error text are the model. | Reference (import, no edit) |
| `scripts/tests/test_make_release.py` | Model for the tests: `Bc64ZipTests.write_built` writes stand-in outputs into a temp `built_root`. | Reference |
| `src/bc64/bc64_web.py` | `read_map_addresses(path)` returns `(readstr_loop, var_promptbuf)` from a `bcos.map` (`0xADDR label NAME` lines) and raises `ValueError` naming a missing label. The #277 plan states #278 uses it so nothing is hard-coded twice. | Reference (import, no edit) |
| `src/bcos_rom.py` | Where the ROM and map names come from (`ROM_NAME`, `MAP_NAME`; both written to `src/bc81asmc/bcOS/`). | Reference |
| `src/bc64/` | Package to zip: top-level `*.py` only (`__init__.py`, `bc64_env.py`, `bc64_io.py`, `bc64_machine.py`, `bc64_mem.py`, `bc64_web.py`, `bc8183_cpu.py`); `tests/`, `testdata/`, `CLAUDE.md` excluded. | Reference |
| `src/tests/e2e_areas.py` | Path → e2e area rules: `scripts/*` and `*.md` → no area; an unknown path (e.g. `src/web/*`, `.gitignore`) → all areas. | Reference (why D3 adds no `src/web/` file) |
| `CLAUDE.md` (root) | Command list; add the `make_web.py` line next to the release script. | Change (one line) |

### 2.4 Key Algorithms & Behaviour

**Command line.** `python3 scripts/make_web.py [--out DIR]` from the repo root (from another folder of the clone, give the script's path, e.g. `python3 ../scripts/make_web.py` from `src/`). The script finds the repo root itself (`make_release.find_root`, from the script's own location), so the inputs and the default output do not depend on the working directory. The default output is `dist/web/` in the repo root; a relative `--out` is taken from the working directory. On success it prints the output folder. Usage errors (an unknown option, a missing `--out` value) are argparse's: usage text and exit code 2, as in `make_release.py`. Every build failure is one stderr line `make_web: error: <message>` and exit code 1, the same as `make_release.py`'s `ReleaseError` handling. A programmatic entry takes the source root, an optional built-output root (default: the source root) and the output folder, and lets a caller pass the commit and the build date. Tests use this to build from a fake tree without git or a build.

**Inputs and checks (all before anything is written).**
1.  Required build outputs: every path in `make_release.BC64_BUILT_FILES` (the ROM and the release discs `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd`, which `./makedisc` always writes) plus `bcos.map` beside the ROM, read from the built-output root. If one is missing, the error names its repo-relative path and the build command (`./buildos && ./buildtools && ./buildapps && ./makedisc`, run in `src/`, i.e. `make_release.BUILD_COMMAND`), as `make_release` does. Nothing is written.
2.  Emulator sources: `src/bc8183_isa.py`, `src/bc64.py` and `src/bc64/*.py` from the source root. A missing required one (`bc8183_isa.py`, `bc64.py`, `bc64/__init__.py`, `bc64/bc64_web.py`) is an error naming it. Importing `bc64_web` (which pulls in `bc64_env`, `bc64_machine` and the rest of the machine) is done inside the same error handling: an `ImportError` from an incomplete source tree becomes a one-line error naming the module that failed, never a traceback. No second list of the machine's modules is written; the import itself is the check.
3.  Addresses: `bc64_web.read_map_addresses` on the `bcos.map`. Its `ValueError` means a missing label (the message names it) or a malformed line (e.g. a bad hexadecimal address). Either way it becomes a one-line error that names the map path and keeps the parser's own message. `scripts/` makes `src/` importable for this. The label names and the map format are therefore written once, in `bc64_web.py`.
4.  Commit: the full `HEAD` hash from git in the source root (`make_release.git`). A caller can pass it in; when git cannot give it, it is an error, not a silent blank.

**The disc list (owner decision D12: "discs: all .bdd")** is every `.bdd` disc image the build produced, i.e. every `*.bdd` file directly in `src/` of the built-output root. Today that is the five `./makedisc` discs, plus `srcbdos.bdd`, `srcbasm.bdd` and `srcbcc.bdd` when `./makesrcdisc` has run. There is no fixed list of five: a disc a later build adds goes to the site with no change here. The `.bdd` entries of `BC64_BUILT_FILES` stay the *required* minimum (missing → the error above), because the page powers on with `os.bdd` in A and `utils.bdd` in B. Order: the `BC64_BUILT_FILES` discs first, in that order (so `os.bdd`, `utils.bdd` lead), then every other `.bdd` sorted by name. Subfolders of `src/` are not searched. The e2e tests work on temp copies, so `src/` normally holds only built discs; any `.bdd` placed there is published, as the owner decided.

**Output folder.** The site is written fresh each time, so no stale file from an earlier build survives. It is first staged complete in a new temp folder beside the output folder (same parent, so the swap is a rename). Only then is the old output folder removed and the staged one renamed into its place. A failure while staging removes the temp folder and leaves the previous site as it was. Safety rule (amended A1): an existing output folder is replaced only when it is empty or holds a `manifest.json` that `make_web.py` wrote. "Wrote" is decided by a dedicated marker, not by the data keys: the file parses as a JSON object whose `generator` value is exactly `"make_web"` (§3.1). Holding `commit`, `readstr_loop` or `var_promptbuf` proves nothing, because another tool's manifest may use the same names. Any other existing folder is refused with an error naming it. That includes one with an unrelated `manifest.json` (with or without those keys), a site written before the marker existed (delete it by hand), and an input folder such as `src/`. The check runs before anything is staged, and once more on the existing folder just before the swap moves it aside, so a folder that changed during staging is not deleted either. If the second check fails, the staged folder is removed, the existing folder is left untouched and the error is reported. This is a plain re-check, not a lock. So a mistyped `--out` can never delete unrelated files.

**Site layout** (paths relative to the site root; fixed in §3.1):
*   page files: the contents of `src/web/`, copied recursively when the folder exists (a `__pycache__` or other ignored file is not copied). When it does not exist, the script prints one note saying the page comes from `src/web/` (#279) and builds the rest. `http.server` then shows a directory listing.
*   `bc64py.zip`: entries at the zip root, laid out so that the flat imports work once the zip is unpacked and its folder put on `sys.path` (`import bc8183_isa`, `from bc64 import bc64_web`). It holds `bc8183_isa.py`, `bc64.py` and `bc64/<name>.py` for every top-level `*.py` of `src/bc64/`. There is nothing from `tests/` or `testdata/`, no `__pycache__`, `.pyc` or non-`.py` file. Entries are sorted.
*   `rom/<ROM file name>` (today `rom/bcos_v1_2_0.b81`): the ROM bytes, unchanged.
*   `discs/<name>.bdd`: each disc's bytes, unchanged.
*   `manifest.json`: UTF-8 JSON object with:
    *   `generator`: the string `"make_web"`, the ownership marker of D6 (added A1);
    *   `commit`: full 40-hex commit hash;
    *   `build_date`: UTC build time, ISO 8601 with a `Z` suffix, to the second;
    *   `rom`: `{ "path": "rom/<file>", "version": "<x.y.z>" }`;
    *   `discs`: list of `{ "name": "<file>.bdd", "path": "discs/<file>.bdd" }`, for every disc of the disc list, in its order (the first two are the power-on A and B discs);
    *   `readstr_loop`, `var_promptbuf`: the two addresses as JSON integers, exactly as `read_map_addresses` returns them.

**No-data / error behaviour.** Any check failure → nothing is written, exit 1, one line. There is no partial site: the inputs and the output folder are checked before anything is staged, and the staged site replaces the output only once it is complete.

---

## 3. Key Decisions & Assumptions

*   **D1 — Reuse `make_release.py`'s build-output list and build command.** The ROM and the required discs are `make_release.BC64_BUILT_FILES` and the hint is `make_release.BUILD_COMMAND`. Nothing is copied into a second list. (Story note: "reuse make_release.py's knowledge of build outputs instead of duplicating lists". Note that `run_tests.py` has its own `BUILT_OUTPUTS`; this story does not touch it.)
*   **D2 — Reuse `bc64_web.read_map_addresses` for the two addresses.** This is what the #277 plan intended: one parser, one place for the label names. `make_web.py` imports it from `src/` and adds no map parser of its own.
*   **D3 — No placeholder page in `src/web/`** (Assumption A1). The page belongs to #279. A tracked file in `src/web/` has no rule in `src/tests/e2e_areas.py`, so it would trigger every e2e area on master (≈50 min). The script copies `src/web/` when it exists and otherwise builds the rest with a note. `http.server` then serves a listing of the assets, which meets AC 1 ("serves it") until #279 adds `index.html`. When #279 adds `src/web/`, it should also add an e2e-area rule for `src/web/*` (noted for #279, not done here).
*   **D4 — The site layout and the `manifest.json` schema are fixed here (§2.4, §3.1).** #279 builds on them. Paths in the manifest are relative to the site root, so the page fetches exactly what is listed and never builds a path itself.
*   **D5 — ROM version from the ROM file name.** `bcos_v1_2_0.b81` → `1.2.0` (the `bcos_v<major>_<minor>_<patch>.b81` pattern of the build's own ROM name). If the ROM name in the build-output list ever stops matching that pattern, the script fails with an error naming the file. It never writes an empty version.
*   **D6 — Fresh output folder: stage, then swap, with a guarded delete** (§2.4; guard amended A1). A rebuild must not leave stale discs or page files, and a failed build must not leave a half site or destroy the previous one. The guard keeps `--out` from deleting unrelated files. An existing folder may be replaced only when it is empty or its `manifest.json` is a JSON object with `"generator": "make_web"`. The data keys (`commit`, `readstr_loop`, `var_promptbuf`) are no proof of ownership. The guard runs before staging and again on the existing folder just before it is moved aside. No locking.
*   **D7 — Tests never need a disc build.** Owner rule: the unit job never builds. Every test writes stand-in outputs (bytes, a small fake `bcos.map`) into a temp folder, as `test_make_release.py` does. One optional check against the real build outputs skips cleanly (`skipTest` with the reason) when they are absent, which is always the case in the unit job.
*   **D8 — Owner rules applied to tests.** No test parses docs or README text. No count pin on growing sets: "every `.bdd` in the (fake) build output is in the manifest and in `discs/`" and "every top-level `src/bc64/*.py` is in the zip", never `len == 5` or a fixed file list as the whole expectation. Tests stay fast (no subprocess build; at most one `subprocess` run of the script for the CLI exit code and stderr).
*   **D9 — Chrome only, no browser test** (owner 2026-12-10, roadmap decision). Nothing in this story is browser-specific.
*   **D10 — Size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %). No B, assembly or emulator code changes; only a host-side Python script.
*   **D11 — Impacted-area tests only.** Changed paths are `scripts/*` and `CLAUDE.md`, which map to no e2e area. Verification is the unit group plus `run_tests.py --group e2e --changed origin/master --tier quick` (expected: nothing runs). No full suite.
*   **D12 — Owner decision (2026-12-10): "discs: all .bdd".** The site carries every `.bdd` disc image the build produces (every `*.bdd` directly in `src/`), not a fixed list of five, and `manifest.json` lists all of them. This replaces the issue's "the five discs" wording. The release discs of `BC64_BUILT_FILES` remain required (power-on needs `os.bdd` and `utils.bdd`). Tests assert that every `.bdd` in the fake build output is in the site and in the manifest, never a count.
*   **Assumption A1** (D3): it is enough for this story that `http.server` serves the site with no page in it. AC 1 asks that the script "writes the site" and that the server "serves it"; it does not ask for a page, and the page is #279's scope. This is the conservative reading from the /grind Step 1 notes and is not a blocker: #279 only adds files to `src/web/`, which the script already copies.
*   **Assumption A2** (D5): "ROM version string" means the bcOS ROM version that the build's ROM file name carries (`1.2.0`), not the banner text. This is not a blocker, because the page only shows it.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Default output folder | `dist/web/` in the repo root | Issue scope; `dist/` already ignored | `make_web.py` |
| Build outputs + build hint | `make_release.BC64_BUILT_FILES`, `make_release.BUILD_COMMAND` | D1 | imported |
| Map file | `bcos.map` in the ROM's folder (`src/bc81asmc/bcOS/`) | `bcos_rom.MAP_NAME`, same folder as the ROM | `make_web.py` |
| Address reader | `bc64_web.read_map_addresses` | D2 | imported from `src/bc64/` |
| Zip name / root | `bc64py.zip`, entries at the zip root (`bc8183_isa.py`, `bc64.py`, `bc64/*.py`) | Doc 09 §3.7; flat imports | `make_web.py` |
| Disc set | every `*.bdd` directly in the built root's `src/`; `BC64_BUILT_FILES` discs required and listed first, others after, sorted by name | D12 (owner) | `make_web.py` |
| Site paths | `rom/<rom file>`, `discs/<disc>.bdd`, `manifest.json`, `bc64py.zip`, page files at root | D4 | `make_web.py` |
| Manifest keys | `generator` (`"make_web"`, A1), `commit`, `build_date`, `rom{path,version}`, `discs[{name,path}]`, `readstr_loop`, `var_promptbuf` (integers) | D4, issue scope | `make_web.py` |
| Missing `src/web/` | build the rest, print a note | D3 | `make_web.py` |
| Error format | build failures: one line `make_web: error: …`, exit 1, nothing written; usage errors: argparse, exit 2 | same as `make_release.py` | `make_web.py` |
| Output folder | stage in a temp sibling, then swap; replace only if empty or its `manifest.json` is a JSON object with `"generator": "make_web"` (checked before staging and again before the swap) | D6 (A1) | `make_web.py` |
| Dependencies | Python standard library only (Python ≥ 3.10) | AC 3, G10 | `make_web.py` |

### 3.2 Open Questions

No open questions. Each point the story's AC leaves open (absent `src/web/`, which discs (owner decision D12), the ROM version source, the manifest shape) was closed from the issue text, the /grind Step 1 notes, `make_release.py`, `bcos_rom.py`, `bc64_web.py` and the #277 plan, as recorded in D1–D5, D12 and A1–A2.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `scripts/make_web.py` and its release-suite tests | — | `Medium` |
| `T2` | Command line in the root `CLAUDE.md` | `T1` | `Low` |

### T1 — `scripts/make_web.py` and its release-suite tests

*   **Amended in**: `A1` (D6 ownership marker and the re-check before the swap).
*   **Goal**: the site builder of §2.4 exists and is covered by fast tests in the release suite that never need a real build.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `scripts/make_release.py` (`BC64_BUILT_FILES`, `BUILD_COMMAND`, `find_root`, `git`, `ReleaseError`/`main` error pattern, `built_root` parameter); `src/bc64/bc64_web.py` (`read_map_addresses`, `parse_map`); `src/bcos_rom.py` (`ROM_NAME`, `MAP_NAME`); `scripts/tests/test_make_release.py` (`Bc64ZipTests.write_built`, temp-folder setup, `run_script`).
*   **Definition of Done**:
    *   `python3 scripts/make_web.py [--out DIR]` builds the site with the layout and manifest of §2.4/§3.1. It prints the output folder and exits 0. Standard library only. A module docstring gives the usage, what goes into the site, and the build command to run first, in the style of `make_release.py`.
    *   A missing build output (each of the ROM, `bcos.map` and every required disc of `BC64_BUILT_FILES`) gives one `make_web: error:` line naming the path and `BUILD_COMMAND`, exit 1, and writes nothing (no output folder created or changed).
    *   A missing label or a malformed line in `bcos.map` gives a one-line error naming the map and keeping the parser's message. A failing `bc64_web` import gives a one-line error, not a traceback. A refused output folder (not empty, and no `manifest.json` with `"generator": "make_web"`) gives an error naming it and leaves it untouched. The manifest carries `"generator": "make_web"`. The ownership check is repeated on the existing folder just before the swap; a folder that no longer qualifies is left untouched, the stage is removed and the one-line error is reported.
    *   The site is staged in a temp folder beside the output and swapped in only when complete; a failure while staging leaves the previous site intact and removes the temp folder.
    *   AC 1 shown by hand: the §5 "AC 1 by hand" check (build, `make_web.py`, `http.server`, fetch the files) has been run, and its result is reported.
    *   `bc64py.zip` holds `bc8183_isa.py`, `bc64.py` and every top-level `src/bc64/*.py` (including `bc64_web.py`, `bc64_machine.py`, `__init__.py`), and no path with a `tests` or `testdata` component, no `__pycache__`/`.pyc`.
    *   The site's `discs/` and the manifest's `discs` hold every `*.bdd` directly in the built root's `src/` (owner decision D12), with the `BC64_BUILT_FILES` discs first in their order and any other disc after, sorted by name. No disc list of five is written in the script.
    *   `src/web/` is copied recursively when present. When it is absent, a note is printed and the rest of the site is still built.
    *   No existing file is edited. `make_release.py`, `bc64_web.py`, `run_tests.py`, `e2e_areas.py` and `.gitignore` stay unchanged.
*   **Tests expected** (unit, `scripts/tests/test_make_web.py`, a fake source/output tree in a temp folder; commit and build date passed in where git is not available):
    *   layout: the site holds `manifest.json`, `bc64py.zip`, the ROM under `rom/` and every `.bdd` of the fake build output under `discs/`, including extra discs beyond the release list (e.g. a stand-in `srcbdos.bdd`), each with the stand-in bytes unchanged; a `.bdd` in a subfolder of `src/` or a non-`.bdd` file is not copied; page files from a fake `src/web/` (including a subfolder) are copied;
    *   zip: built from the real `src/` sources, it holds `bc64_web.py`, `bc64_machine.py`, `bc8183_isa.py`, `bc64.py` and every top-level `src/bc64/*.py` (compared with a listing of the folder, not a count), and no entry from `tests/` or `testdata/`. Once unpacked into a temp folder put on `sys.path` in a subprocess, `from bc64 import bc64_web` imports;
    *   manifest: every `.bdd` of the fake build output (compared with a listing of the fake `src/`, not a count) is listed with a path that exists in the site, and the first two are `os.bdd` and `utils.bdd`; `readstr_loop` and `var_promptbuf` equal what `bc64_web.read_map_addresses` reads from the same fake `bcos.map`; `commit`, `build_date` and `rom.version` (`1.2.0` for the real ROM name) are present and well formed; `generator` is `"make_web"`;
    *   missing output: for each required build output in turn (the ROM, `bcos.map`, each `.bdd` of `BC64_BUILT_FILES`), the error names it and the build command, and no site is written; the CLI error path is checked by one subprocess run whose failure does not depend on the build state: `--out` pointing at an unrelated non-empty temp folder exits 1 with a single `make_web: error:` line naming it and leaves the folder untouched;
    *   missing label in `bcos.map` → error naming the label; a malformed address line → error naming the map;
    *   absent `src/web/` → site built, note printed;
    *   rebuild into an earlier site removes a stale file; an unrelated non-empty folder, one holding an unrelated `manifest.json`, and one whose `manifest.json` holds `commit`, `readstr_loop` and `var_promptbuf` but no `"generator": "make_web"` are refused and left intact; an output folder replaced by an unrelated non-empty folder while staging (e.g. through a patched staging step) is left intact, with no temp folder behind; a failure injected while staging (e.g. a copy step patched to raise) leaves an earlier site unchanged and no temp folder behind;
    *   the default output folder (`dist/web/…`) is ignored by git (`git check-ignore` on the real repo; not a doc parse);
    *   optional real-output check: when the real ROM, `bcos.map` and discs exist, a site built into a temp folder has the addresses of the real `bcos.map`; otherwise `skipTest` with the reason.
*   **Tests to modify**: None. No existing test asserts anything this story changes; `test_make_release.py` keeps passing because `make_release.py` is not edited.

### T2 — Command line in the root `CLAUDE.md`

*   **Goal**: the repo guide lists the site build, so a reader finds it next to the release script.
*   **Depends on**: `T1`.
*   **Complexity**: `Low`.
*   **Pointers**: root `CLAUDE.md`, the "Tests, from the repo root" command block (near `scripts/code_size.py` / `check_memory_map.py`) and the release-script sentence in "What this is".
*   **Definition of Done**: one command line `python3 scripts/make_web.py` with a short comment (after a build: assembles the web console site into `dist/web/`; serve with `python3 -m http.server -d dist/web`). Its tests are named as part of the release suite (`scripts/tests/`). No other doc changes. `docs/01-emulator.md`'s how-to section is #6's (roadmap step 7).
*   **Tests expected**: none (docs only; owner rule: no tests that parse docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit (required)**: after `pip install -e .` (parsy, needed by the assembler and compiler suites of the unit group), `python3 run_tests.py --group unit < /dev/null` passes (the release suite now includes `test_make_web.py`). While developing, `cd scripts && python3 -m unittest discover -s tests -t . -p "test_*.py"` is a quicker targeted check, not a substitute.
*   **e2e (impacted areas only)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`. The changed paths are `scripts/*` and `CLAUDE.md`, so no area is selected and nothing runs. No full suite (owner rule).
*   **AC 1 by hand** (needs the build outputs): `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, then from the root `python3 scripts/make_web.py`. Then `python3 -m http.server -d dist/web` in the background, fetch `manifest.json`, `bc64py.zip`, `rom/bcos_v1_2_0.b81` and `discs/os.bdd` over HTTP (status 200, byte sizes equal to the sources), and stop the server. Then `git status` is clean (dist/ ignored).
*   **AC 3**: `make_web.py` imports only the standard library and the repo's own `make_release` / `bc64_web` modules. `pyproject.toml` is unchanged.
*   **Owner rules**: no test parses docs; no `len(...) == 5`-style pins; no test builds discs.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1, A2 are non-blocking conservative readings recorded with their rationale (unattended mode); neither affects correctness of the AC |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | D1–D12 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 only follows T1 so the doc line matches the real CLI |
| Required infra reflected (toggle / bicep) | N/A | No toggle key; no Service Bus |
| Tests to modify searched | Yes | grep of `scripts/tests/`, `src/tests/` for `make_release`, `BC64_BUILT_FILES`, `read_map_addresses`, `dist/`: no expectation changes; none listed |
| Code-size rule | Yes | D10: skipped, 0 % |

A1 re-check: D6, §2.4, §3.1 and T1 now use one ownership rule (the `generator` marker), checked before staging and before the swap; no other section relied on the three-key test.

Cross-family review: 9 accepted, 0 rejected (two with a lighter fix than proposed: no separate input-overlap check, because the folder guard already refuses `src/` and any folder without a make_web manifest; and no temp git checkout for the CLI test, which uses a build-independent failure instead).

**Self-review note**: The repo answered every gap the AC left open. The disc set is the owner's decision D12 (every `.bdd` the build produced; `make_release.BC64_BUILT_FILES` gives the required ones and the order), the build hint comes from `make_release.py`, the addresses from `bc64_web.read_map_addresses`, and `dist/` is already ignored. Two points are conservative readings: no placeholder page (A1/D3, which also keeps `src/web/*` from triggering every e2e area) and the ROM version from the ROM file name (A2/D5). The implementer should take care with three things. Import `bc64_web` from `scripts/` without shadowing (`src/bc64.py` and the `src/bc64/` package share a name; the package wins on import). Use the staged build and the guarded output-folder swap. Make the tests build a fake tree and never depend on real build outputs except in the one skip-clean check.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A0 | — | initial plan | — |
| A1 | contradiction: D6's three-key ownership test (`commit`, `readstr_loop`, `var_promptbuf`) also accepts an unrelated manifest with those keys, so `--out` could delete an unrelated folder, which D6 forbids | accepted: verified in the A0 text (§2.4, §3.1) and `scripts/make_web.py` (`MANIFEST_KEYS`, `check_output`); a real spec gap | §2.4 Output folder + manifest keys, D6, §3.1 (Manifest keys, Output folder): ownership = `manifest.json` object with `"generator": "make_web"`, which the manifest now carries; the guard is repeated just before the swap (consistent with CODE finding r1 #2; no locking). T1 DoD and tests amended (`Amended in: A1`); Tests to modify stays None. |
