# Emulator: Move Bc64 and import_rom Into bc64/bc64_machine.py

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It does not contain implementation code.

---

## 1. Problem Statement

*   **Context**: The machine (`Bc64`, `import_rom`, `MEMORY_SIZE`, `TOP_ADDRESS`, `STACK_TOP`) lives in
    the script `src/bc64.py`. In `src/`, `import bc64` finds the *package* `src/bc64/`, not the
    script, so code that needs the machine has to load `bc64.py` by file path (`importlib`). The web
    console (#6, roadmap step 2, `docs/analysis/09-web-console.md` §3.2,
    `docs/analysis/10-web-console-roadmap.md` row 2) needs a normal import: the owner decided
    (2026-12-09) to move the machine into `src/bc64/bc64_machine.py`.
*   **Goal**: `from bc64.bc64_machine import Bc64, import_rom` works from `src/`; `bc64.py` keeps only
    the console front end and imports the machine. A pure move: no behaviour change.
*   **In scope**: the move; `bc64.py` importing (and so still exposing) the moved names; the ISA
    single-source guard covering the new file; docs that name the location (`docs/01-emulator.md`,
    `src/bc64/CLAUDE.md`, root `CLAUDE.md` component table).
*   **Out of scope**: `bc64_web.py`, the media switch (#276/#277), any change to the machine's
    behaviour, rewriting the existing by-path loaders to the new import.

### 1.1 Technical Summary

*   **Touched**: `src/bc64.py` (front end), new `src/bc64/bc64_machine.py` (machine), one guard test
    path list, docs.
*   **New patterns / abstractions**: none — a module split.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: `python3 bc64.py …` behaves byte for byte as before (options,
    exit codes 0/2/3, headless runs, `bc64.dmp`); `bc64.bc64_machine` is importable as a package
    module with no import of `argparse`/front-end code.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Module | Role after the change |
| :--- | :--- |
| `src/bc64/bc64_machine.py` | `MEMORY_SIZE`, `TOP_ADDRESS`, `STACK_TOP`, class `Bc64` (bus wiring, `write_top_kil`, `run`), `import_rom` |
| `src/bc64.py` | console front end: `EXIT_*`, argument parsing, env choice, `main`, `dump_mem`; imports the machine names from `bc64.bc64_machine` |

```mermaid
flowchart LR
  script["src/bc64.py (front end)"] --> machine["src/bc64/bc64_machine.py"]
  web["future src/bc64/bc64_web.py (#277)"] -.-> machine
  machine --> cpu["bc64/bc8183_cpu.py"]
  machine --> io["bc64/bc64_io.py"]
  machine --> mem["bc64/bc64_mem.py"]
  machine --> isa["bc8183_isa.py"]
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64.py` | holds the machine today; becomes the front end | Change |
| `src/bc64/bc64_machine.py` | new home of the machine | New |
| `src/tests/test_isa_single_source.py` | `GUARDED_FILES` lists `bc64.py`; the machine code moves out of it | Change (path list only) |
| `src/bc64/tests/test_membus.py`, `src/bc64/tests/test_cpu_stack_bounds.py`, `src/tests/e2e_count_launcher.py`, `src/tests/e2e_fail_write_launcher.py` | load `bc64.py` by path and use `module.Bc64`, `module.MEMORY_SIZE`/`TOP_ADDRESS`/`STACK_TOP`, `module.main`; the count launcher monkeypatches `bc64_main.Bc64.run` | Reference — must keep working unchanged |
| `src/tests/test_bc64_*`, `src/tests/e2e_harness.py`, `src/bc64_toolchain.py` | run `bc64.py` as a subprocess | Reference |
| `src/tests/e2e_areas.py` | emulator area patterns `src/bc64.py`, `src/bc64/*` already cover the new file | Reference |
| `docs/01-emulator.md` (file table; "Memory" constants), `src/bc64/CLAUDE.md` (entry point paragraph; port registration; memory constants), root `CLAUDE.md` (component table) | name where the machine lives | Change |

### 2.4 Key Algorithms & Behaviour

*   **Pure move.** The moved code is copied as is (same names, signatures, defaults, docstrings).
    No logic edits.
*   **Same objects through both paths.** `bc64.py` imports `Bc64`, `import_rom`, `MEMORY_SIZE`,
    `TOP_ADDRESS`, `STACK_TOP` from `bc64.bc64_machine` as module-level names. A by-path load of
    `bc64.py` therefore still exposes them, and `bc64_main.Bc64` *is* `bc64.bc64_machine.Bc64`, so the
    count launcher's monkeypatch of `Bc64.run` still takes effect in `main`.
*   **Front end stays in the script**: `EXIT_OK`, `EXIT_LIMIT`, `positive_int`, `seed_int`,
    `build_parser`, `parse_args`, `stdin_is_tty`, `is_headless`, `make_env`, `main`, `dump_mem`
    (writing `bc64.dmp` is console behaviour; it uses `MEMORY_SIZE` from the machine module).
*   **No front-end imports in the machine**: `bc64_machine.py` imports only the emulator package
    modules and `bc8183_isa` — no `argparse`/`sys` front-end code — so the web worker can import it.
*   **Import resolution**: `bc64.py` runs with `src/` on `sys.path` (script directory), so
    `from bc64.bc64_machine import …` resolves to the package, exactly as the existing
    `from bc64 import bc64_io` does.

---

## 3. Key Decisions & Assumptions

*   **Decision D1 — re-export via import in `bc64.py`.** The front end imports the five machine names;
    no shim, no `__all__` games. Keeps every by-path loader and the launchers unchanged (AC 2, AC 3).
*   **Decision D2 — existing by-path loaders are not rewritten.** The issue says "update the
    importers"; with D1 none of them *needs* an update and the AC says tests change only for import
    paths. Leaving them untouched is the conservative reading; switching them to the new import is
    a possible later cleanup. Subprocess users of `bc64.py` (harness, toolchain, `run`) need no change.
*   **Decision D3 — ISA guard covers the new file (test change, flagged).** `test_isa_single_source`
    parses each file in `GUARDED_FILES` for ISA integer literals. Its `bc64.py` entry guarded the
    machine code (the KIL write). `bc64/bc64_machine.py` is **added** to `GUARDED_FILES` (`bc64.py` stays,
    it still exists). This is a path-list change in a test, which AC 3 ("no test is modified except
    for import paths") does not literally allow; it is the same kind of location update, keeps the
    guard's coverage, and is flagged in the PR. `MEMORY_SIZE` is already in `ALLOWED_LITERALS`
    (module level, any file); `TOP_ADDRESS`/`STACK_TOP` are expressions on a name, not literals.
*   **Decision D4 — AC 4 deviation ("the full `run_tests.py` passes").** Owner rule (2026-12-09, all
    /grind runs): never the full suite locally. Verification is `python3 run_tests.py --group unit`
    + `python3 run_tests.py --group e2e --changed origin/master --tier quick` + the CLI/smoke tests
    whole (§5); the full suite runs in CI on master. Flagged in the PR.
*   **Decision D5 — Size log skipped**: estimated code-length change of the affected programs ≤ 2 %
    (estimate: 0 % — Python emulator source only, no B/BASM program changes).
*   **Decision D6 — new tests**: a small unit test module in `src/bc64/tests/` pins the new import
    path (names importable from `bc64.bc64_machine`; `bc64.py` loaded by path exposes the *same*
    objects; the machine module does not pull in the front end, e.g. has no `main`). New tests only.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Module path | `src/bc64/bc64_machine.py` | owner decision, doc 09 §3.2 | new file |
| Moved names | `Bc64`, `import_rom`, `MEMORY_SIZE`, `TOP_ADDRESS`, `STACK_TOP` | issue scope | `bc64_machine.py` |
| Names staying in the script | `EXIT_OK`, `EXIT_LIMIT`, parser helpers, `make_env`, `main`, `dump_mem` | console front end | `bc64.py` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Move the machine into `bc64/bc64_machine.py` | — | `Low` |
| `T2` | Update docs naming the machine's location | — | `Low` |

### T1 — Move the machine into `bc64/bc64_machine.py`

*   **Goal**: the machine lives in `src/bc64/bc64_machine.py`; `src/bc64.py` is the front end and
    imports it; behaviour unchanged.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bc64.py`, new `src/bc64/bc64_machine.py`, `src/tests/test_isa_single_source.py`
    (`GUARDED_FILES`), by-path loaders listed in §2.3 (must keep passing untouched).
*   **Definition of Done**: §2.4 and D1/D3 hold; `from bc64.bc64_machine import Bc64, import_rom`
    works from `src/`; `bc64.py` no longer defines the moved names itself; no logic change in the
    moved code; all §5 commands pass.
*   **Tests expected**: new unit module per D6 (unit layer, silent on success — G11). Existing
    emulator, CLI, smoke and e2e tests pass unchanged.
*   **Tests to modify**: `src/tests/test_isa_single_source.py :: GUARDED_FILES` — add
    `'bc64/bc64_machine.py'` (keep `'bc64.py'`); the machine code moved there (D3, location update).

### T2 — Update docs naming the machine's location

*   **Goal**: docs say where the machine and the front end live.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `docs/01-emulator.md` (intro + file table row for `bc64.py`, "Memory" section naming
    the constants' file), `src/bc64/CLAUDE.md` (entry-point paragraph; "registered on `IOBus` in
    `bc64.py`"; memory constants line), root `CLAUDE.md` component table row for the emulator.
*   **Definition of Done**: each place that says the machine, its bus wiring, ROM load or the memory
    constants are in `bc64.py` names `bc64/bc64_machine.py`; `bc64.py` is described as the console
    front end (options, `main`, `bc64.dmp` dump). Plain style, short sentences, as the surrounding
    text. Command lines (`python3 bc64.py …`) stay as they are.
*   **Tests expected**: none (docs; no tests pinned to docs).
*   **Tests to modify**: None.

---

## 5. Verification

From `src/` unless noted:

*   `python3 run_tests.py --group unit` (repo root) — green.
*   `python3 run_tests.py --group e2e --changed origin/master --tier quick` (repo root) — green.
*   CLI and smoke tests whole, from `src/`: `python3 -m unittest bc64.tests.test_bc64_cli
    tests.test_bc64_smoke tests.test_bc64_toolchain tests.test_isa_single_source` plus the new test
    module — green (the smoke test needs the built ROM/discs: `./buildos && ./buildtools &&
    ./buildapps && ./makedisc` first if missing).
*   `python3 -c "from bc64.bc64_machine import Bc64, import_rom"` from `src/` — no error.
*   `git diff origin/master -- src/` shows the moved code identical apart from its location.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Identifier meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | none |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1/T2 independent |
| Required infra reflected | N/A | |

**Self-review note**: the only risk is the by-path loaders: the count launcher monkeypatches
`Bc64.run` through the script module, which works only if `bc64.py` imports the class object
(D1) rather than redefining or wrapping it. Two deviations from the AC text are deliberate and
flagged: the ISA guard's path list gains the new file (D3), and the full suite is left to CI (D4).
