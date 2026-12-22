# ftool: importing ftool.py runs main() (no `__main__` guard) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: `src/ftool.py` is the host disc/tape tool (`btap2bin`, `createbdd`, `dumpsector`, `exportsector`,
    `importsector`, `mkdisc`, `importtext`, `exporttext`). It binds `argv` at import time (`from sys import argv`) and
    calls `main()` at module level with no `__main__` guard. Importing the module (a test, a future Python build
    script) therefore runs whatever command the importer's `sys.argv` names. Three unit-test modules work around this:
    they import ftool with `sys.argv` set to a harmless unknown command and `Environment.log` muted, then drive
    `main()` by assigning `ftool.argv`. The sibling modules `ftool_mkdisc.py` and `ftool_text.py` carry docstrings
    that point at this side effect ("ftool.py does, it runs main()").
*   **Goal**: importing `ftool` is side-effect free; `main()` runs only when the file is executed as a script, and
    it reads its arguments at call time (an explicit `argv` parameter, defaulting to `sys.argv`). The command-line
    behaviour of every command, and every disc/tape image the build produces, stays unchanged. The tests drop the
    import workaround and assert the correct behaviour instead.
*   **In scope**: start-up and argument plumbing of `src/ftool.py`; the three ftool unit-test modules' workaround;
    the two sibling-module docstrings that describe the side effect.
*   **Out of scope**: any change to a command's semantics, messages, exit codes or argument order; the launcher
    `src/bc64_toolchain.py` (already runs ftool with `run_name="__main__"`); the shell wrappers (`src/ftool`,
    `src/makedisc`, …); argparse-style rewrites; packaging (#12) and `mkdisc` features (#37).

### 1.1 Technical Summary

*   **Touched projects**: `src/ftool.py` (host Python tool); unit tests `src/tests/test_ftool.py`,
    `src/tests/test_ftool_text.py`, `src/tests/test_ftool_mkdisc_text.py`; docstrings in `src/ftool_mkdisc.py`,
    `src/ftool_text.py`.
*   **New patterns / abstractions**: none — the standard Python `if __name__ == '__main__':` entry point and an
    `argv` parameter on `main`.
*   **Infrastructure changes**: None.
*   **End-state observable behavior**: `import ftool` prints nothing, writes nothing and never exits, whatever
    `sys.argv` holds; `ftool.main([...])` dispatches the given argument list; `python3 ftool.py …`, `./ftool …`,
    the `ftool` console script and the build scripts behave exactly as before and produce byte-identical outputs.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| `src/ftool.py` (host disc/tape tool) | bc16 owner |

#### C2 diagram

```mermaid
flowchart LR
    sh["src/ftool (shell wrapper)<br/>src/makedisc, build scripts"] -->|"python3 ftool.py args"| script
    launcher["src/bc64_toolchain.py<br/>(ftool console script)"] -->|"runpy.run_path, run_name=__main__,<br/>sys.argv set"| script
    tests["unit tests<br/>tests/test_ftool*.py"] -->|"import ftool; ftool.main(argv)"| mod
    subgraph ftool.py
      script["__main__ guard"] --> mod["main(argv) → command functions"]
    end
    mod --> mk["ftool_mkdisc"]
    mod --> tx["ftool_text"]
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant Caller as python3 ftool.py / runpy (__main__)
    participant F as ftool module
    participant M as main(argv)
    Caller->>F: execute module
    F->>F: define functions, module env (no command runs)
    F->>M: guard true → main() with no argument
    M->>M: argv defaults to sys.argv (read now, not at import)
    M->>M: arity check on argv, dispatch command
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Test file path | Issue: `src/test_ftool.py` | Repo since #90: `src/tests/test_ftool.py` | Pre-#90 path in the issue | Use `src/tests/test_ftool.py` |
| Other workaround copies | Issue names only `test_ftool.py` | `src/tests/test_ftool_text.py` and `src/tests/test_ftool_mkdisc_text.py` carry the same `_import_ftool()` workaround and assign `ftool.argv` | Issue under-lists | All three are updated (they would break once `ftool.argv` no longer exists) |
| Rebuild check | Issue: full rebuild + `git diff --exit-code` on generated files | Since #92 the ROM and disc images are untracked build outputs | `git diff` can no longer see them | Independent full rebuilds of `origin/master` and the branch, sha256 of every generated `.b81`/`.btap`/`.bdd`/`.prg` (plus `boot.sector`) compared (§5); flag in PR |
| Test run | Issue: `python3 run_tests.py` (full suite) | Owner rule (no full suite in /grind) | Owner rule wins | Unit group + `--group e2e --changed origin/master --tier quick`; flag in PR |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/ftool.py` — module top (`from sys import argv`), `checkargs`, `main`, module bottom (bare `main()`) | Entry point and argument plumbing | Change |
| `src/tests/test_ftool.py` — `_import_ftool()`, `FtoolTestCase.setUp` (saves/restores `ftool.argv`), `MainTests`, `MkdiscMainTests` | Drives `main()` via `ftool.argv`; carries the import workaround | Change + new tests |
| `src/tests/test_ftool_text.py` — `_import_ftool()`, `TextTestCase.setUp`, `run_main`, `ImportErrorTests.test_missing_arguments_exit_1` | Same workaround; drives `main()` via `ftool.argv` | Change |
| `src/tests/test_ftool_mkdisc_text.py` — `_import_ftool()`, `CommandTest.run_ftool` | Same workaround; drives `main()` via `ftool.argv` | Change |
| `src/ftool_mkdisc.py`, `src/ftool_text.py` — module docstrings ("ftool.py does, it runs main()") | Statement becomes false | Change (docstring only) |
| `src/bc64_toolchain.py` — `_run_script` / `ftool()` | Runs `ftool.py` with `run_name="__main__"` and `sys.argv` set; keeps working under the guard | Reference |
| `src/tests/test_bc64_toolchain.py` — `test_ftool_btap2bin_matches_the_script`, missing-source-tree test | Already covers the launcher and the script path end-to-end | Reference (must stay green) |
| `src/ftool`, `src/makedisc` | Shell entry points: `src/ftool` picks `winpty python`, `python3` or `python` (whichever is available) and runs `$PY ./ftool.py "$@"`; `makedisc` builds `boot.sector` and all `.bdd` discs through ftool | Reference |

### 2.4 Key Algorithms & Behaviour

*   **Entry point**: the module defines everything and runs nothing; the only call of `main` sits under the
    `__main__` guard. Both script execution and `runpy.run_path(..., run_name="__main__")` take the guarded path.
*   **Argument source**: `main` takes an optional argument list in the same shape as `sys.argv` (program name first,
    command second). When none is given it uses `sys.argv` as it is at call time. The list is passed explicitly to
    the arity check — no module-level `argv` name remains, so nothing captures arguments at import time.
*   **Unchanged behaviour** (must hold byte-for-byte): the `ftool v1.0` / `Done` log lines, the arity-check message
    and exit status 1, the per-command arity, the `Unknown command: …` log for an unknown command, every command's
    output and exit code, and the module-level `env` (tests still swap `ftool.env`).
*   **No-argument case**: `ftool` with no command still reports "not enough arguments" and exits 1, as today.

---

## 3. Key Decisions & Assumptions

*   **Decision D1 — `main(argv=None)`**: `main` takes an optional `argv` list and falls back to `sys.argv` read at
    call time. This satisfies both options the issue's "Expected" offers and lets tests pass arguments explicitly
    instead of mutating module state (owner rule: explicit over hidden state).
*   **Decision D2 — the arity check receives the argument list explicitly**; the module-level `argv` binding is
    removed rather than kept as an alias, so no test or caller can keep relying on it.
*   **Decision D3 — tests call `ftool.main([...])` with explicit lists** and import `ftool` plainly; the
    `sys.argv`/`Environment.log` import workaround and the `ftool.argv` save/restore are deleted. This is the
    "change that test to assert the correct behaviour" the issue asks for.
*   **Decision D4 — no behaviour change beyond start-up**: messages, exit codes, dispatch and output files stay as
    they are; the build outputs must be byte-identical (verified per §5).
*   **Decision D5 — docstring fixes ride along in T1**: the two sibling-module docstrings are code, not docs; no
    file under `docs/` describes the workaround (searched), so there is no separate docs task.
*   **Decision D6 — Size log skipped**: estimated code-length change ≤ 2 % — `ftool.py` is a host Python tool, not a
    BC64 program; no BC64 code changes (estimate: 0 %).
*   **Assumption A1 — `main(argv=None)` shape** (from the orchestrator notes): the most conservative reading of the
    issue's either/or "Expected"; it satisfies both alternatives, so it needs no Open Question.
*   **Assumption A2 — rebuild check replacement**: the issue's `git diff --exit-code` check is obsolete since #92
    (outputs untracked); independent full rebuilds of `origin/master` and the branch with a sha256 comparison of
    every generated `.b81`/`.btap`/`.bdd`/`.prg` file (story notes) are the equivalent, recorded as a deviation for
    the PR.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `main` signature | optional argv list, default `sys.argv` at call time | Issue "Expected"; testable without module mutation | `src/ftool.py` |
| Module-level `argv` | removed | Nothing may capture arguments at import | `src/ftool.py` |
| CLI messages / exit codes | unchanged | Build scripts and existing tests depend on them | `src/ftool.py` |
| Build outputs | byte-identical to master | Issue warning; committed-image risk | §5 check |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `__main__` guard + `main(argv)` in ftool, tests without the import workaround | — | `Medium` |

### T1 — `__main__` guard + `main(argv)` in ftool, tests without the import workaround

*   **Goal**: importing `ftool` has no side effects; `main` reads its arguments when called (explicit list or
    `sys.argv`); the three ftool test modules import it plainly and drive `main` with explicit lists; the CLI and
    the build outputs are unchanged.
*   **Depends on**: `—`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/ftool.py` (module top, `checkargs`, `main`, module bottom); `src/tests/test_ftool.py`,
    `src/tests/test_ftool_text.py`, `src/tests/test_ftool_mkdisc_text.py` (their `_import_ftool()` helpers, the
    `ftool.argv` save/restore in `setUp`, the `run_main` / `run_ftool` helpers and the main-dispatch tests);
    docstrings of `src/ftool_mkdisc.py` and `src/ftool_text.py`; reference `src/bc64_toolchain.py`, `src/makedisc`.
*   **Definition of Done**:
    *   `src/ftool.py` has no module-level call of `main` outside an `if __name__ == '__main__':` guard and no
        import-time `argv` binding; `main` takes an optional argument list defaulting to `sys.argv` read at call time,
        and the arity check uses that list.
    *   Every command's messages, exit codes and outputs are unchanged (D4).
    *   The three test modules import `ftool` with a plain import (no `sys.argv` swap, no muted `Environment.log`)
        and call `main` with explicit lists; no reference to `ftool.argv` remains in `src/`.
    *   The `ftool_mkdisc.py` / `ftool_text.py` docstrings no longer claim that ftool.py runs `main()` on import.
    *   `python3 run_tests.py --group unit` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick` pass (the e2e run builds the ROM and
        discs first); the byte-identical build check of §5 passes. Do not run the full suite.
*   **Tests expected** (unit, added to `src/tests/test_ftool.py`):
    *   importing `ftool` in a fresh interpreter (subprocess) while `sys.argv` names a real command (e.g. `createbdd`
        on a temp path) prints nothing, creates no file and exits 0 — the regression test for this issue;
    *   `main` called with no argument uses `sys.argv` as set at call time (after import);
    *   running `ftool.py` as a script still dispatches (e.g. `createbdd` creates the image; missing arguments exit 1).
    *   No tests that parse docs text, no count-pin tests.
*   **Tests to modify**:
    *   `src/tests/test_ftool.py :: _import_ftool / FtoolTestCase.setUp` — remove the import workaround and the
        `ftool.argv` save/restore (D1–D3, issue "Test" section).
    *   `src/tests/test_ftool.py :: MainTests.test_createbdd_command_dispatches_to_createbdd,
        MainTests.test_missing_arguments_exit_with_status_1, MainTests.test_unknown_command_is_reported,
        MkdiscMainTests.test_mkdisc_command_writes_image,
        MkdiscMainTests.test_mkdisc_error_exits_1_with_message_on_stderr_and_no_output,
        MkdiscMainTests.test_mkdisc_missing_arguments_exit_with_status_1` — pass the argument list to `main` instead
        of assigning `ftool.argv`, which no longer exists (D2, D3); assertions unchanged.
    *   `src/tests/test_ftool_text.py :: _import_ftool / TextTestCase.setUp / TextTestCase.run_main,
        ImportErrorTests.test_missing_arguments_exit_1` — same workaround and `ftool.argv` use (D2, D3); assertions
        unchanged.
    *   `src/tests/test_ftool_mkdisc_text.py :: _import_ftool / CommandTest.run_ftool` — same workaround and
        `ftool.argv` use (D2, D3); assertions unchanged.

---

## 5. Verification

*   **Unit tests**: `python3 run_tests.py --group unit` — all green (includes `src/tests/test_bc64_toolchain.py`,
    which covers the console-script launcher and the script path).
*   **E2E (quick, changed)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick` — `src/ftool*.py`
    maps to all areas; quick tier only (owner rule: never the full suite). This run builds the ROM and discs.
*   **Build outputs byte-identical**: run the full rebuild (`cd src && ./buildos && ./buildtools && ./buildapps &&
    ./makedisc`) independently in a scratch checkout of `origin/master` and in the branch; record sha256 of every
    generated `.b81`, `.btap`, `.bdd` and `.prg` file (and `bdos/boot.sector`) in both trees and compare — the
    same set of files, all hashes equal. (If two master rebuilds already differ, compare against that baseline and
    report it.)
*   **Observable behaviour**: `python3 -c "import ftool"` from `src/` with any arguments prints nothing;
    `./ftool` with no arguments still prints the "not enough arguments" message and exits 1.
*   **PR notes**: flag the deviations from the issue text (Source Conflict Log): test paths since #90, two extra test
    modules updated, the rebuild check replaced by the hash comparison, no full suite (owner rule).

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | No correctness-affecting assumption: A1/A2 are resolved from the AC text and the story's orchestrator notes, so §3.2 is empty |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | Single task |
| Required infra reflected (toggle / bicep) | N/A | No toggle key, no infrastructure |

**Self-review note**: Verified on the live tree that `ftool.py` still ends with a bare `main()` and binds `argv` at
import, and that the workaround exists in three test modules, not just the one the issue names — all three are in
`Tests to modify`, since dropping the module-level `argv` breaks their `setUp`/helpers. The launcher already uses
`run_name="__main__"`, so the guard is safe there. Take extra care that no message or exit code changes (the build
scripts and many tests rely on them) and that the byte-identical rebuild check is actually run.
Cross-family review: 3 accepted, 0 rejected.
