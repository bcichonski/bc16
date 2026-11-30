# Compiler: `asm "…"` Text Only Behind `--asm-extensions` (B 1.4) Plan

**Plan Status**: `DRAFT - BLOCKED`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> Blocked on ordering, not on design: the work needs #122–#126 (roadmap steps 40–44) merged first.
> The design below takes the owner's 2026-11-30 decision and is ready to run once they are. See §3.2.

---

## 1. Problem Statement

*   **Context**: `bc` accepts two `asm` statement forms. `asm "text";` copies text verbatim into the `.basm`, and `#define` names are replaced inside that text. `asm item, …;` emits one `.db` line (#120, decision C10). The BC64 compiler (phase 4) will implement only the raw-byte form. As long as the host accepts the text form, the byte-identical host-vs-BC64 tests can't cover all of the language.
*   **Owner decision (issue comment, 2026-11-30)** on design open decision 4 (`docs/analysis/07-self-hosted-compiler.md`, "Raw `asm` in B"): *"keep it as host only possible extension, but only with the main level flag `--asm-extensions`, meaning it cannot be used in any shared code between host and bc64."* This replaces the issue body's "drop it (recommended)".
*   **Goal**: B 1.4 = today's language + #19 (`#define`) + #20 + raw-byte `asm` + `#link`, with today's precedence (#18 deferred). `asm "…"` is a compile error unless `bc` runs with `--asm-extensions`. Shared code (the libraries and programs built for both compilers) never uses the flag.
*   **In scope**: the `--asm-extensions` flag, the compile error and its message, the `#define`-in-asm-text special case becoming flag-only, tests, `docs/03-compiler.md` describing B 1.4, and the 07/08 notes on decision 4.
*   **Out of scope**: moving the ~366 remaining `asm "…"` lines out of the sources. That is #122 (assembly routines → `.basm`), #123 (printf), #124 (stdmem), #125 (bdio/bdos/shell) and #126 (libraries as `.h` + `.o`). Also #18 (precedence).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc/` (CLI, grammar/AST for `STATEMENT_ASM`, preprocessor `#define` handling), `src/bc/tests/`, `docs/03-compiler.md`, `docs/analysis/07`/`08` notes.
*   **New patterns / abstractions**: one compiler option, threaded from the CLI to the code that handles `STATEMENT_ASM`.
*   **Infrastructure changes**: None. The build scripts (`src/bcc`, `buildos`, `buildtools`, `buildapps`) must **not** pass the flag.
*   **End-state observable behaviour**: `bc x.b` with an `asm "…"` statement exits 1 with a positioned `<file>: error:` that names raw `asm` and `.basm` modules as the replacement. `bc --asm-extensions x.b` compiles it exactly as today.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| `src/bc` host compiler | repository owner |

```mermaid
flowchart LR
  CLI["bc.py CLI (--asm-extensions)"] --> PRE["preprocess / #define"]
  PRE --> PARSE["bc_grammar: statement_asm_text | statement_asm_raw"]
  PARSE --> AST["bc_ast: STATEMENT_ASM (text) / STATEMENT_ASM_RAW"]
  AST -->|text form, flag off| ERR["bc_log error, exit 1"]
  AST -->|text form, flag on| OUT[".basm (verbatim, as today)"]
  AST -->|raw form| OUT
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Fate of `asm "…"` | Issue body: drop it (recommended) | Owner comment 2026-11-30: keep, host-only, behind `--asm-extensions` | Opposite outcomes | Owner comment wins (latest owner word). The AC "`asm "…"` is a compile error" holds **without** the flag. Flagged in the PR as a deviation from the issue body, not from the AC. |
| When the work can happen | Issue: "Depends on #126"; roadmap 08 step 45 after steps 40–44 | master `abd3e5c`: #122–#126 all open, 366 `asm "…"` lines in `src/bdos/*.b` (bdosh, bdos, bdio, std, stdio, stdmem, strings, fddtest) and `src/bc/code/*.b` | Implementing now breaks every build unless the build scripts pass `--asm-extensions`, which the owner ruled out for shared code | **Blocked**: OQ-1. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc/bc.py` | CLI (`argparse`: `infile`, `--verbose`, `--btap`, `--obj`); preprocessing incl. the `#define` replacement after the `asm` keyword (`ENDS_WITH_ASM`) | Change: add `--asm-extensions`; the asm-text `#define` replacement runs only with the flag |
| `src/bc/bc_grammar.py` | `statement_asm_text` / `statement_asm_raw` | Reference (keep parsing the text form so the error is positioned and clear) |
| `src/bc/bc_ast.py` | `STATEMENT_ASM` (text), `STATEMENT_ASM_RAW` | Change: the text form reports the error unless the option is on |
| `src/bc/bc_log.py` | positioned `<file>: error:` + exit 1 (C6) | Reference |
| `src/bc/tests/` (`bc_tests.py`, `bc_codegen_tests.py`, `bc_define_tests.py`, `bc_dce_tests.py`, `bc_rawasm_tests.py`, `bc_runtime_tests.py`), `src/tests/test_e2e_shared_modules.py` | Existing tests that compile `asm "…"` source | Re-derive when unblocked (see §4 Tests to modify) |
| `src/bc64/testdata/e2e/return_prog.b` | e2e test program with `asm "…"` | Convert to raw `asm` or keep under the flag (decide when unblocked, by what #122–#126 did with similar programs) |
| `docs/03-compiler.md` | language reference, v1.3.1; "inline asm" row; "keeps its old meaning until #127" note | Change: describe B 1.4 |
| `docs/analysis/07-self-hosted-compiler.md` (open decision 4, "Raw `asm` in B"), `docs/analysis/08-self-hosted-roadmap.md` (step 45, decision table) | design notes | Change: record the owner's decision |

### 2.4 Key Algorithms & Behaviour

*   **Without `--asm-extensions`**: any `asm "…"` statement, in the main file or in an `#include`d file, is a compile error at its source location. The message names the replacement, e.g. "`asm \"…\"` text is a host-only extension (`--asm-extensions`); use raw `asm item, …;` or a `.basm` module". Exit 1, no `.basm` written (C6).
*   **With `--asm-extensions`**: today's behaviour, byte-identical output (`scripts/code_size.py --check` delta 0 for every program built with the flag), including `#define` replacement inside the text.
*   **Raw-byte `asm`** is unchanged by the flag.
*   **"Cannot be used in shared code"** is enforced by the build: no build script (`bcc`, `buildos`, `buildtools`, `buildapps`) passes the flag, so every shared library and disc program must compile without it. A test pins that the build scripts don't pass it (see Assumption A2).

---

## 3. Key Decisions & Assumptions

*   **Decision D1 (owner, 2026-11-30)**: keep `asm "…"` as a host-only extension behind `--asm-extensions`; off by default.
*   **Decision D2**: the `#define`-inside-`asm`-text special case (#19) stays, but only under the flag. Without the flag there is no text form for it to apply to. This fulfils "drops the `#define`-inside-`asm` special case" for B 1.4.
*   **Decision D3**: the grammar keeps parsing the text form so the error is positioned and names the replacement, instead of a generic parse error.
*   **Decision D4**: new design decision id = the next free `C` id on master at implementation time (C13 is the latest as of `abd3e5c`; check right before the PR).
*   **Assumption A1**: "main level flag" means a command-line option of `bc` that applies to the whole compilation (main file and its includes). Alternative reading: the flag allows the text form only in the main source file, and included files always reject it. → OQ-2 (non-blocking; A1 is the default if the owner doesn't answer).
*   **Assumption A2**: "shared code" = every source the build scripts compile (all libraries and disc programs), since phase 4 compiles all of them on the BC64. Host-only uses are ad-hoc `bc --asm-extensions` runs and tests.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Flag name | `--asm-extensions` | owner comment | `src/bc/bc.py` |
| Default | off | owner: not usable in shared code | `src/bc/bc.py` |
| Error class | compile error, exit 1, no output | C6 | `bc_log` |
| Build scripts | never pass the flag | owner: not in shared code | `src/bcc`, `src/build*` |

### 3.2 Open Questions

| ID | Question | Owner | Blocking? |
| :--- | :--- | :--- | :--- |
| OQ-1 | #127 needs #122–#126 first (roadmap steps 40–44, all open on 2026-11-30). 366 `asm "…"` lines remain in shared libraries and programs, so making the text form an error now breaks the build unless `bcc`/`build*` pass `--asm-extensions`, which the owner ruled out for shared code. Options: **(a)** wait, and re-run `/grind 127` on this branch after #126 merges (recommended, the roadmap order); **(b)** land the flag now with the build scripts passing it temporarily, and #126 removes it. (b) contradicts "cannot be used in any shared code" until #126. | repository owner | **Yes** |
| OQ-2 | Does "main level flag" mean a plain `bc` CLI option for the whole compilation (A1), or that the text form is allowed only in the main source file and never in `#include`d files? | repository owner | No (A1 is the default) |

---

## 4. Task Breakdown

Run only after OQ-1 is resolved. Re-check every pointer against master at that time, since #122–#126 will have changed the sources and tests.

### T1 — `--asm-extensions` flag and the compile error

*   **Goal**: §2.4 behaviour in `src/bc`.
*   **Depends on**: —
*   **Complexity**: Medium
*   **Files**: `src/bc/bc.py`, `src/bc/bc_ast.py` (`STATEMENT_ASM`), `src/bc/bc_log.py` (reference), `src/bc/tests/` (new test module next to `bc_rawasm_tests.py`).
*   **Definition of Done**: without the flag, `asm "…"` (main file and included file) is a positioned error with exit 1 and no `.basm`; with the flag, output is byte-identical to before for a text-asm program; `#define` replacement in asm text happens only with the flag; raw `asm` unaffected; every program built by `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` builds without the flag and `scripts/code_size.py --check` shows no change.
*   **Tests (unit, `src/bc/tests/`)**: error and message without the flag (main file, included file); unchanged output with the flag; define replacement only with the flag; raw `asm` with and without the flag; a test that the build scripts don't pass `--asm-extensions`.
*   **Tests to modify**: to be re-derived when unblocked. Existing compiler tests that compile `asm "…"` source (§2.3 list) now need `--asm-extensions` or a raw-asm rewrite. List each one whose expectation changes with reason "AC-1 / D1" after #122–#126 land, because those stories will already have rewritten some of them.

### T2 — Docs: B 1.4 and decision record

*   **Goal**: `docs/03-compiler.md` describes B 1.4 (language version, the raw `asm` statement as the only `asm` in the language, `--asm-extensions` as a host-only extension in the CLI section, `asm "…"` moved there). `docs/analysis/07` open decision 4 and `08` step 45 / decision table record the owner's decision. New design decision (D4) in the decisions doc where C10–C13 live.
*   **Depends on**: T1
*   **Complexity**: Low
*   **Files**: `docs/03-compiler.md`, `docs/analysis/07-self-hosted-compiler.md`, `docs/analysis/08-self-hosted-roadmap.md`, the design-decisions doc that holds C13.
*   **Definition of Done**: no doc says `asm "…"` is part of B 1.4; the "keeps its old meaning until #127" note is gone; CLI section lists the flag; no tests parse docs (owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   `python3 run_tests.py --group unit`, `--group e2e --tier happy`, `--group e2e --changed origin/master` during development; full `python3 run_tests.py < /dev/null` before the PR.
*   Full build without the flag + `scripts/code_size.py --check` (no code change).

## 6. Fact-Integrity Checklist

| Check | Result |
| :--- | :--- |
| Every AC mapped to a task (AC-1 → T1, AC-2 → T2) | Yes |
| Owner comment reflected; deviation from issue body logged (§2.2 conflict log) | Yes |
| No unresolved blocking Open Question | **No — OQ-1** |
| `Tests to modify` present on every task | Yes (T1 deferred re-derivation, stated) |
| No code / pseudocode / line numbers | Yes |

Self-review: the design is settled by the owner's comment. The only blocker is ordering: the story can't ship without either the dependency chain or a temporary exception the owner excluded.

## 7. Amendment Log

| Rev | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
