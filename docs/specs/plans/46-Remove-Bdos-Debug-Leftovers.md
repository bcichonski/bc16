# Remove Bdos Debug Leftovers Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It holds no implementation code.

Story: [#46](https://github.com/bcichonski/bc16/issues/46). Related: #47 / #76 (removed the active printfs), #252 (split `bdio.b`).

---

## 1. Problem Statement

*   **Context**: some bdos sources still hold commented-out debug prints, and no written rule keeps debug output out of commits.
    Part of the issue is already done on master: the active printfs of `bdio_fbinbufread` (the issue counts 9, the code had 8) were removed by #76, and the line in `rm.b` is gone.
    The issue's line numbers are old, because `bdio.b` was split into four files.
*   **Goal**: no debug prints, active or commented out, in `src/bdos/*.b`, and the owner's rule written down.
*   **In scope**: the leftovers listed in §2.4, the rule in `src/bdos/CLAUDE.md`, and the `docs/analysis` lines about #46.
*   **Out of scope**: user-facing messages, `debug.b`, `fddtest.b`, and any change of generated code.

### 1.1 Technical Summary

*   **Touched components**: comments in six bdos sources; docs.
*   **New patterns / abstractions**: `None`.
*   **Infrastructure changes**: `None`.
*   **End-state behaviour**: unchanged. Every build output is byte-identical.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

Owner of all parts: bcichonski. No dependency or flow changes, so there are no diagrams: the preprocessor drops `//` lines before the compiler sees them.

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Convention | Owner's comment on #46: "no debug print in commited code" | `docs/analysis/03-bcos-bdos.md` and `04-basm.md`: debug output behind a define | Two different rules | The owner's comment wins (D-1); the analysis pages are corrected |
| Active printfs | Issue: 9 active in `bdio_fbinbufread` | Live code: none (8 before #76) | Issue is out of date | Nothing to remove, so AC 2 means a fully identical build (D-3) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdio.b`, `bdiocat.b`, `bdiofile.b`, `cha.b`, `texted.b`, `stdmem.b` | Hold the leftovers of §2.4 | Change (comments only) |
| `src/bdos/CLAUDE.md` | Rules for bdos code | Change (one new rule) |
| `docs/analysis/03-bcos-bdos.md`, `04-basm.md`, `08-roadmap.md` | Name #46 as open, or describe the rejected convention | Change (the #46 lines only) |

### 2.4 Key Algorithms & Behaviour

**What to remove** (a search of all `src/bdos/*.b` found nothing else):

| File | Leftover |
| :--- | :--- |
| `bdio.b` | the `drv:` printf in `bdio_getdrive` |
| `bdiocat.b` | the two-line `free` printf before a `return result` |
| `bdiofile.b` | the `iowrite` printf, the whole commented-out function `printbins`, and the `fclose` printf |
| `cha.b` | the two-line `changing attributes` printf |
| `texted.b` | two three-line `PcurrLine` printfs in `findPreviousLine` |
| `stdmem.b` | six `puts`/`putwnl` lines (`size`, `PfirstFree`, `PlastNode`) and the two `putsnl` markers `"B"` and `"C"` |

**What stays**: comments that explain the code, and every active print. The active prints were checked one by one, and none is debug output. Two could look like it:

*   the dot in `bdiofile.b` is the progress display, documented in `docs/05-bdos.md` and expected by the e2e tests;
*   the `printing … with options …` line in `cat.b` is the header of its output, which `test_e2e_texted` checks. The live `printbins` in `cat.b` is its hex dump.

---

## 3. Key Decisions & Assumptions

*   **D-1 (owner)**: the convention is "no debug prints in committed code". This covers commented-out prints too. There is no `DEBUG` define.
*   **D-2**: the rule goes into the "Rules" section of `src/bdos/CLAUDE.md`. It says: no debug prints in committed code, active or commented out; debug locally
    or in a scratch program that is not on the disc, like `debug.b`; messages for the user are not debug output.
*   **D-3**: AC 2 is checked by comparing hashes of all build outputs before and after. The issue's `.sectors` files are no longer how programs are built; the outputs
    are now `.o`, `.prg` and the discs. The flat `.basm` of `bdos`, `cha` and `texted` is compared too, as the AC names the `.basm` diff.
*   **D-4**: no new test. A comment-only change has no behaviour to test, and a pattern test could not tell a debug print from a user message.
*   **D-5**: size log skipped: estimated code-length change ≤ 2 % (estimate: 0 bytes).
*   **Assumption**: the `stdmem.b` lines are in scope although they are not `printf`s. The title and use case ask for no stale debug code, and removing them changes no output.
*   **Assumption**: `debug.b` stays as it is. The issue names it as the example of a scratch program, and its commented-out lines are not prints.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Debug output | None in committed code, active or commented out | Owner's decision | `src/bdos/CLAUDE.md` |
| Generated code | Byte-identical | AC 2 | Build outputs |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Remove the debug leftovers and write down the rule | — | `Low` |

### T1 — Remove the debug leftovers and write down the rule

*   **Goal**: the bdos sources hold no debug prints, the rule is documented, and the build output does not change.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bdos/bdio.b`, `src/bdos/bdiocat.b`, `src/bdos/bdiofile.b`, `src/bdos/cha.b`, `src/bdos/texted.b`, `src/bdos/stdmem.b`, `src/bdos/CLAUDE.md`,
    `docs/analysis/03-bcos-bdos.md`, `docs/analysis/04-basm.md`, `docs/analysis/08-roadmap.md`
*   **Definition of Done**:
    *   everything in the §2.4 table is gone, with no doubled blank lines left behind; the source diff removes only comment and blank lines;
    *   no commented-out `printf`, `puts`, `putsnl`, `putw…`, `putb` or `putnl` call is left in `src/bdos/*.b`;
    *   `src/bdos/CLAUDE.md` holds the rule of D-2;
    *   `03-bcos-bdos.md`: the #46 entries (the problem table and the "Kernel diet and memory" list) say it is done, with the owner's rule instead of the `DEBUG` define;
    *   `04-basm.md`: the `.if` proposal no longer says that #46 asks for debug code behind a define;
    *   `08-roadmap.md`: #46 is marked done in step 1.7 and in the status paragraph, in the style used for #45;
    *   the comparison of D-3 shows no difference. Build "before" and "after" in scratch copies outside the worktree, with the steps and order
        of §5 "Identity" (one pipeline build takes about 40 seconds), and report the result;
    *   `docs/CHANGELOG.md` is left to the pipeline.
*   **Tests expected**: none new (D-4). Run, unedited, the unit modules `test_source_line_rules`, `test_bdos_modules` and `test_bdos_corpus_textlines`.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` without errors. This does not write the flat files of the identity check.
*   **Identity (AC 2)**: hashes of all `.o`, `.prg`, `.map`, `.obj.basm`, ROM, boot sector and `.bdd` files, and of the flat `.basm`/`.btap` of `bdos`, `cha` and `texted`, equal those of
    `origin/master`. In each scratch copy, record the hashes of the pipeline build first. Then run `./bcc bdos/bdos`, `./bcc bdos/cha` and `./bcc bdos/texted` from `src/`
    and hash the flat files: a flat build overwrites the program's `.map`.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `python3 src/tests/e2e_areas.py modules --paths <T1 source pointers>` selects 117 e2e modules, because every booting module uses bdio;
    *   (b) T1's own modules, listed in §4;
    *   (c) one run for the delivery: `scripts/verify.sh --repo .` from the repo root (unit + `--group e2e --changed origin/master --tier quick`). No full run.
*   **Goldens**: none may change.
*   **PR body must state**: that the active printfs were already gone (#76), that the build is byte-identical, and that `stdmem.b` was cleaned as well.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced separately | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Two scope assumptions, closed with their rationale in §3 (unattended run) |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | One task |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed | Yes | `None`: no behaviour changes |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: the removal was tried in a scratch copy of `dc1bb69`: all 154 build outputs compared and the flat `.basm`/`.btap` of `bdos`, `cha` and `texted` came out identical.
No e2e test was run on it. Take care in `bdiofile.b` to remove only the commented-out `printbins`; the function of the same name in `cat.b` is in use.
Plan review (codex): 3 accepted, 0 rejected.

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
