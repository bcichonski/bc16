# Compiler: `asm "…"` Text Only Behind `--asm-extensions` (B 1.4) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> Refreshed 2026-12-02 against master `3a4a818`, which was merged into this branch. The first version (2026-11-30)
> was `DRAFT - BLOCKED` because #122–#126 were still open. All of them have merged since (PRs #194–#203), so OQ-1
> is closed with option (a), waiting for them.

---

## 1. Problem Statement

*   **Context**: `bc` accepts two `asm` statement forms. In `asm "text";` the text is copied verbatim into the `.basm`, and `#define` names are replaced inside that text (#19). `asm item, …;` emits one `.db` line (#120, decision C10). The BC64 compiler (phase 4) will implement only the raw-byte form. As long as the host accepts the text form, the byte-identical host-vs-BC64 tests can't cover all of the language.
*   **Owner decision (issue comment, 2026-11-30)** on design open decision 4 (`docs/analysis/07-self-hosted-compiler.md`, "Raw `asm` in B"): *"keep it as host only possible extension, but only with the main level flag `--asm-extensions`, meaning it cannot be used in any shared code between host and bc64."* This replaces the issue body's "drop it (recommended)".
*   **Goal**: B 1.4 = today's language + #19 (`#define`) + #20 + raw-byte `asm` + `#link`, with today's precedence (#18 deferred). `asm "…"` is a compile error unless `bc` runs with `--asm-extensions`. Shared code never uses the flag.
*   **State on master `3a4a818`** (verified by grep):
    *   `src/bdos/` and `src/bcc64/` hold no text `asm` (#122–#126). `src/tests/test_no_text_asm.py` (#125) guards both folders.
    *   Text `asm` is left in 4 sources. `src/bc/code/stdio.b` (7 lines) is included by the measured sample programs `code/strings` and `code/stdmemtest`. `src/bc/code/declarations.b` (2 lines) is a measured sample program. `src/bc/code/stdmem.b` (11 lines) is not included by anything. `src/bc64/testdata/e2e/return_prog.b` (2 lines) is the program of `src/tests/test_e2e_return.py`, compiled by the CLI with `--btap`.
    *   The host compiler unit tests use text `asm` as a fixture in many places, to define labels, hooks and calls (§2.3).
    *   `scripts/code_size.py` compiles every program in `src/bdos/`, `src/bc/code/` and `src/bcc64/` with `bc.py` and no flags. A `bc failed` result is a failure for that program.
*   **In scope**: the `--asm-extensions` flag, the compile error and its message, making the `#define`-in-asm-text rule flag-only, converting the 4 sources above to B 1.4, tests, `docs/03-compiler.md` describing B 1.4, a design decision, and the 07/08 notes on decision 4.
*   **Out of scope**: #18 (precedence), the BC64 compiler itself, and the BC64 preprocessor PRE (it already has no asm-string exception, D-4 of #118).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc/` (CLI, `preprocess`, `compile`, `Context`, `STATEMENT_ASM`), `src/bc/tests/`, `src/bc/code/`, `src/bc64/testdata/e2e/return_prog.b`, `src/bc/code_size.csv`, docs.
*   **New patterns / abstractions**: one compiler option, passed explicitly from the CLI to `preprocess` and `compile`, then held in the codegen `Context`. It is not a module global.
*   **Infrastructure changes**: None. The build scripts (`src/bcc`, `src/bcl`, `buildos`, `buildtools`, `buildapps`, `buildasm`) and `scripts/code_size.py` must **not** pass the flag.
*   **End-state observable behaviour**: `bc x.b` with an `asm "…"` statement exits 1 with `<file>: error: …`. The message quotes the statement's text and names raw `asm item, …;`, `.basm` modules (`#link`) and the host-only `--asm-extensions`. No `.basm` is written. `bc --asm-extensions x.b` compiles exactly as today, and so does `--obj`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `src/bc` host compiler | repository owner |

```mermaid
flowchart LR
  CLI["bc.py main (--asm-extensions)"] --> PRE["preprocess(asm_extensions)"]
  PRE -->|#define in asm text only when on| PARSE["bc_grammar: statement_asm_text | statement_asm_raw"]
  PARSE --> COMP["compile(asm_extensions) -> Context"]
  COMP --> AST["STATEMENT_ASM.emit"]
  AST -->|off| ERR["context.add_error -> exit 1, no output"]
  AST -->|on| OUT[".basm (verbatim, as today)"]
  PARSE -->|raw form| OUT
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Fate of `asm "…"` | Issue body: drop it (recommended) | Owner comment 2026-11-30: keep, host-only, behind `--asm-extensions` | Opposite outcomes | The owner comment wins (latest owner word). The AC "`asm "…"` is a compile error" holds **without** the flag. Flag this in the PR as a deviation from the issue body, not from the AC. |
| When the work can happen | 2026-11-30: #122–#126 open | 2026-12-02: all merged, master `3a4a818` merged into the branch | — | OQ-1 closed with (a). |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` | `main()` argparse (`infile`, `--verbose`, `--btap`, `--obj`); `preprocess(input, verbose, defaultdir, obj=False)`; `apply_defines` with `ENDS_WITH_ASM` (replacement inside the string after `asm`); `compile(ast, verbose, obj=False)` builds `Context`; argparse description says v1.3.1 | Change: add the flag, add an `asm_extensions` keyword (default off) to `preprocess`/`apply_defines` and `compile`, bump the version text to 1.4 |
| `src/bc/bc_ast.py` | `Context` (codegen state, `add_error`); `STATEMENT_ASM.emit` | Change: `Context` carries the option; the text form records an error unless it is on |
| `src/bc/bc_grammar.py` | `statement_asm_text` / `statement_asm_raw` | Reference: keep parsing the text form (D3) |
| `src/bc/bc_dbg.py` | debug driver, compiles `./bc/code/strings.b` through `preprocess`/`compile` | Reference: works once `code/stdio.b` is B 1.4 |
| `src/bc/code/stdio.b`, `declarations.b`, `stdmem.b` | sample sources with text `asm` | Change: B 1.4 (D5) |
| `src/bc64/testdata/e2e/return_prog.b` | `get_stackhead()` reads `sys_stackhead` with 2 text `asm` lines | Change: B 1.4 (D6) |
| `src/bc/code_size.csv` | append-only size log | Append rows only for the programs whose `.basm` text changes (`--record`) |
| `src/bc/tests/bc_codegen_tests.py` (`compile_source`, used by `bc_dce_tests`, `bc_runtime_tests`), `bc_module_tests.py` (`compile_in`), `bc_dce_tests.py` (`compile_verbose`), `bc_define_tests.py` (`pre`), `bc_rawasm_tests.py` (`compile_source`, `pre`), `bc_obj_tests.py` (CLI runs) | Existing host-compiler tests that use text `asm` as a fixture | Opt in to the extension (see T1 Tests to modify) |
| `src/bc/tests/bc_tests.py`, `bc_rawasm_tests.py` grammar tests (`statement_asm.parse('asm "quoted";')`) | parser only | Unchanged (D3) |
| `src/tests/test_no_text_asm.py` | guard: no text `asm` in `src/bdos`, `src/bcc64` | Extend to `src/bc/code` (D5) |
| `src/tests/test_e2e_shared_modules.py` (PRULES line 20) | BC64 PRE, not host `bc` | Unchanged |
| `docs/03-compiler.md` | language reference v1.3.1; "inline asm" row; "keeps its old meaning until #127" note; CLI options | Change: B 1.4 |
| `docs/analysis/07-self-hosted-compiler.md` ("Raw `asm` in B", open decision 4), `docs/analysis/08-self-hosted-roadmap.md` (step 45 row, decision table row `#127`) | design notes | Change: record the owner's decision |
| `docs/specs/memory/design-decisions.md` (C13–C17 live here) | decision log | Add the next free `C` id (C18 on `3a4a818`; check master right before the PR) |

### 2.4 Key Algorithms & Behaviour

*   **Without `--asm-extensions`** (the CLI default and the default of the in-process `preprocess`/`compile` keywords): every `asm "…"` statement, in the main file or an `#include`d file, records a compile error through the C6 path (`<file>: error: …`, exit 1, no `.basm`, no `.o`). It is reported once per statement and quotes the statement's text. `#define` names inside the string are **not** replaced: B 1.4 has no asm-string exception, the same as the BC64 PRE (D-4).
*   **With `--asm-extensions`**: today's behaviour, including the `#define` replacement inside the text. Output is byte-identical to `3a4a818` for any source.
*   **Raw-byte `asm`** behaves the same with or without the flag.
*   **"Cannot be used in shared code"** is enforced by the build. No build script and not `scripts/code_size.py` passes the flag, so every library, disc program and measured sample must compile without it. `test_no_text_asm` also scans for the text form.

---

## 3. Key Decisions & Assumptions

*   **Decision D1 (owner, 2026-11-30)**: keep `asm "…"` as a host-only extension behind `--asm-extensions`. Off by default.
*   **Decision D2**: the `#define`-inside-`asm`-text rule (#19) stays only under the flag. B 1.4 has no such rule. This fulfils "drops the `#define`-inside-`asm` special case" for the language.
*   **Decision D3**: the grammar keeps parsing the text form, so the error names the replacement instead of being a generic parse error. The check lives in codegen (`STATEMENT_ASM.emit` via `Context`), not the grammar.
*   **Decision D4**: the option is explicit state. It is a keyword argument of `preprocess` and `compile` and a `Context` field, defaulting to off, with no module global (see [[explicit-over-hidden-state]]). Tests that use text `asm` as a fixture opt in explicitly.
*   **Decision D5**: the `src/bc/code/` samples become B 1.4. `code/stdio.b` uses raw `asm` for its runtime calls, or B calls where a runtime routine is reachable from B. `declarations.b` uses raw `asm` bytes for `nop` / `xor a`. `stdmem.b` (unused) is converted the same way so the folder holds no text `asm`. Assembled sizes should stay the same. The `.basm` text changes, so append `code_size.py --record` rows for exactly those programs. `test_no_text_asm` covers `src/bc/code` too.
*   **Decision D6**: `return_prog.b` becomes B 1.4. `get_stackhead()` reads `sys_stackhead` with raw `asm` (`hi(:sys_stackhead)` / `lo(...)` operands) or an equivalent B 1.4 form. `test_e2e_return.py` and its golden stay unchanged, and the test still compiles without the flag.
*   **Decision D7**: new design decision id = the next free `C` id on master at PR time (C18 on `3a4a818`). Parallel runs collide on ids, so re-check right before the PR.
*   **Assumption A1** (OQ-2 default, non-blocking): "main level flag" = a `bc` command-line option for the whole compilation, main file and includes. Flag it in the PR so the owner can confirm.
*   **Assumption A2**: "shared code" = every source the build scripts and `code_size.py` compile. Host-only uses are ad-hoc `bc --asm-extensions` runs and the compiler's own unit tests.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Flag name | `--asm-extensions` | owner comment | `src/bc/bc.py` |
| Default | off (CLI and in-process API) | owner: not usable in shared code; D4 | `src/bc/bc.py`, `Context` |
| Error class | compile error, exit 1, no output | C6 | `bc_log` via `context.add_error` |
| Error text must mention | the statement's text, raw `asm item, …;`, `.basm` module / `#link`, `--asm-extensions` (host only) | AC-1 | `STATEMENT_ASM` |
| Build scripts / code_size | never pass the flag | owner | `src/bcc`, `src/bcl`, `src/build*`, `scripts/code_size.py` |
| Language version | B 1.4 | issue | `docs/03-compiler.md`, `bc.py` description |

### 3.2 Open Questions

None blocking. OQ-1 is closed (dependencies merged). OQ-2 ("main level flag" = CLI option vs main-file-only) is non-blocking with A1 as the default, and the PR flags it for the owner to confirm.

---

## 4. Task Breakdown

### T1 — `--asm-extensions` flag and the compile error

*   **Goal**: the §2.4 behaviour in `src/bc`.
*   **Depends on**: —
*   **Complexity**: Medium
*   **Files**: `src/bc/bc.py` (`main`, `preprocess`, `apply_defines`, `compile`), `src/bc/bc_ast.py` (`Context`, `STATEMENT_ASM`), new test module `src/bc/tests/bc_asm_extensions_tests.py`, plus the test helpers listed below.
*   **Definition of Done**: without the flag, `asm "…"` in the main file or in an included file is an error: exit 1, a message per §3.1, no `.basm`/`.o` (flat, `--btap` and `--obj`). With the flag, output is byte-identical to before for text-asm programs (flat and `--obj`). `#define` replacement inside asm text happens only with the flag. Raw `asm` is unaffected. All existing compiler unit tests pass, the fixture ones by opting in. No build script passes the flag.
*   **Tests (unit, `src/bc/tests/`; tests stay silent, G11)**: CLI error, message and exit code without the flag (main file and included file, flat and `--obj`); unchanged output with the flag; define replacement only with the flag; raw `asm` with and without the flag; the in-process API default is off; no build script and not `code_size.py` mentions `--asm-extensions`.
*   **Tests to modify** (each just opts in to the extension; the assertions stay the same):
    *   `src/bc/tests/bc_codegen_tests.py :: compile_source` (helper; also used by `bc_dce_tests`, `bc_runtime_tests`, `bc_rawasm_tests`) — it compiles text-asm fixtures, which are an error by default now (AC-1 / D1, D4). It passes `asm_extensions=True`, or takes a keyword that the text-asm callers set.
    *   `src/bc/tests/bc_codegen_tests.py :: main_lines` and the test that compiles `asm "mov a, 0x55"; asm "nop"` — same reason.
    *   `src/bc/tests/bc_module_tests.py :: compile_in` (helper) and the tests compiling `asm "nop"` — same reason.
    *   `src/bc/tests/bc_dce_tests.py :: compile_verbose` (helper) and the DCE tests whose sources use text `asm` (asm-defined hooks/labels/`.def`) — same reason.
    *   `src/bc/tests/bc_runtime_tests.py` tests calling `compile_source` with text `asm` (`test_unused_routines_are_absent_and_used_ones_present` and the other fragment-selection tests) — same reason.
    *   `src/bc/tests/bc_rawasm_tests.py` tests compiling sources that mix raw and text `asm` (`asm "lbl: nop"`, `asm "nop"`, `asm "mark: nop"`) and its `pre` helper — same reason.
    *   `src/bc/tests/bc_define_tests.py :: pre` (helper) and the asm-string define tests — D2: the replacement inside asm text exists only under the flag.
    *   `src/bc/tests/bc_obj_tests.py :: bc_obj` (helper) / the class's module-level source with `asm "nop"`, `test_runtime_def_constant_is_copied_not_extern`, `test_assembler_error_is_reported_and_exits_1` — CLI runs with text `asm` now need `--asm-extensions` (AC-1 / D1).

### T2 — Remaining sources to B 1.4

*   **Goal**: no text `asm` is left in any source compiled without the flag (D5, D6).
*   **Depends on**: T1 (needs the error to prove it; build-using tasks run one after the other in one worktree)
*   **Complexity**: Medium
*   **Files**: `src/bc/code/stdio.b`, `src/bc/code/declarations.b`, `src/bc/code/stdmem.b`, `src/bc64/testdata/e2e/return_prog.b`, `src/bc/code_size.csv`, `src/tests/test_no_text_asm.py`.
*   **Definition of Done**: `python3 scripts/code_size.py --check` builds every program without failures. The size of every `code/*` program is unchanged, or any change is explained in the PR. `--record` rows are appended only for programs whose `.basm` changed. `test_e2e_return` passes unchanged. `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` builds. `test_no_text_asm` scans `src/bc/code` too.
*   **Tests**: the extended `test_no_text_asm` guard. The existing `test_e2e_return`, `scripts/tests/test_code_size.py` and the full build cover the rest.
*   **Tests to modify**:
    *   `src/tests/test_no_text_asm.py :: FOLDERS` (and its docstring) — D5: the guard grows to `src/bc/code`.
    *   `src/bc64/testdata/e2e/return_prog.b` — D6: the program of `test_e2e_return` drops its text `asm` (behaviour and golden unchanged).

### T3 — Docs: B 1.4 and the decision record

*   **Goal**: `docs/03-compiler.md` describes B 1.4. The version text says 1.4, the "inline asm" row is the raw form, `asm "…"` moves to a host-only extension under the CLI options with `--asm-extensions`, and the "keeps its old meaning until #127" note is gone. `docs/analysis/07` open decision 4 and `08` (step 45 row, decision table row) record the owner's decision. A new `C` decision (D7) goes in `docs/specs/memory/design-decisions.md`. Also touch `src/bc/CLAUDE.md` and `docs/06-bcc64.md` if they describe text `asm` as part of the language.
*   **Depends on**: T1
*   **Complexity**: Low
*   **Files**: `docs/03-compiler.md`, `docs/analysis/07-self-hosted-compiler.md`, `docs/analysis/08-self-hosted-roadmap.md`, `docs/specs/memory/design-decisions.md`, maybe `src/bc/CLAUDE.md`, `docs/06-bcc64.md`.
*   **Definition of Done**: no doc presents `asm "…"` as part of B 1.4; the CLI options list the flag; the decision states the host-only rule and that no build script passes the flag. No tests parse docs (owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   Development / wave barriers: `python3 run_tests.py --group unit` and `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   Before the PR: full `python3 run_tests.py < /dev/null`, `python3 scripts/code_size.py --check`, and a full build with no flag.
*   Manual: `bc` on a text-asm file prints the error and exits 1. `bc --asm-extensions` on the same file gives the same `.basm` as `3a4a818`'s `bc`.

## 6. Fact-Integrity Checklist

| Check | Result |
| :--- | :--- |
| Every AC mapped to a task (AC-1 → T1+T2, AC-2 → T3) | Yes |
| Owner comment reflected; deviation from the issue body logged (§2.2) | Yes |
| No unresolved blocking Open Question | Yes (OQ-2 non-blocking, A1) |
| `Tests to modify` present on every task, with concrete paths | Yes |
| Remaining text-asm sources verified on `3a4a818` by grep | Yes (4 sources, §1) |
| No code / pseudocode / line numbers | Yes |

Self-review: the open design question was the in-process default. Making it off (D4) costs a longer Tests-to-modify list, but it keeps the API and the CLI the same and avoids hidden state. Every listed test only opts in, and its assertions don't change. The define tests are the exception: they now pin D2's flag-only rule.

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
