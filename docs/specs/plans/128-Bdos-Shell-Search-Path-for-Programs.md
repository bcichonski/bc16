# bdos Shell Search Path for Programs (active drive, then the other drive) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**. It deliberately contains no code, pseudocode or line numbers.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: The bdos shell (`src/bdos/bdos.b`, `execute` → `bdio_execute` in `src/bdos/bdio.b`) looks a
    `NAME.PRG` up only in the catalog of the active drive. The system utilities (`ls`, `cp`, `rm`, `cat`, `cha`,
    `format`) and later the BC64 toolchain (`BCC`, `BLINK`, …) live on drive A, while the work disc is in B. After
    `b:`, typing `ls` prints `error: E0 file not found` (documented as "by design" in `docs/05-bdos.md`, default
    session step 4). Roadmap step 46 (`docs/analysis/08-self-hosted-roadmap.md`), design
    `docs/analysis/07-self-hosted-compiler.md` "Disc and bdos prerequisites" row 6.
*   **Goal**: When `NAME.PRG` isn't in the active drive's catalog, the shell looks for it on **the other drive**
    (A when B is active, B when A is active — amendment A1, owner: "the other drive!"). The program
    starts with the active drive unchanged, so `B>ls` lists B and `B>bcc hello` works on B.
*   **Owner refinement (issue comment)**: "if the active drive does not have the called program we simply look
    for the other drive, but when drive prefix is specified we do not do that". So a command whose program name
    carries a drive prefix (`b:hello`, `a:ls`) runs from that drive only, with no fallback.
*   **In scope**: shell lookup order, drive-prefixed program names, restoring the active drive before the program
    runs, e2e tests, `docs/05-bdos.md` and the short notes, a design decision.
*   **Out of scope**: a configurable search path or more than two drives; changing `bdio_execute`'s availability
    through `bdio_dispatch` (it stays shell-only); the help text; any change to how utilities parse `b:` arguments.

### 1.1 Technical Summary

*   **Touched projects**: `src/bdos/bdos.b` (shell), `src/bdos/bdio.b` (`bdio_execute`, shell-only), new e2e module in
    `src/tests/`, `src/tests/e2e_areas.py`, docs.
*   **New patterns / abstractions**: none; loading a program and running it become two steps the shell can put a
    drive change between.
*   **Infrastructure changes**: none. `BDOS.SYS` grows by a few hundred bytes; the bdos code currently ends at
    `0x55c2`, well below `#codelimit 0x5d00`.
*   **End-state observable behaviour**: `b:` then `ls` lists drive B and returns to `B>`; a `LS.PRG` on B wins over
    A's; `a:hellowrd` / `b:hellowrd` run from the named drive only and leave the prompt drive as it was.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos shell + bdio (`src/bdos/`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  user[keyboard command line at 0x0dd2] --> shell[bdos.b main / execute]
  shell --> bdio[bdio.b: setdrive, find/open, load, run]
  bdio --> fdd[FDD drives A and B]
  bdio --> prog[NAME.PRG at 0x6000]
```

#### Flow diagram (happy path, active drive B, program only on A)

```mermaid
sequenceDiagram
  participant S as shell
  participant B as bdio
  S->>B: look NAME.PRG up on B (active)
  B-->>S: E0 not found
  S->>B: select A (reads A's catalog)
  S->>B: load NAME.PRG from A to 0x6000
  S->>B: select B again (reads B's catalog)
  S->>B: run 0x6000 (program sees active drive B)
  B-->>S: program returns, prompt B>
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Command `X:something` | Current shell: any line whose 2nd char is `:` changes drive (the rest is ignored) | Owner comment: a drive prefix on a program name means "that drive only" | `b:hello` today changes the drive and ignores `hello` | D14: a bare `a:`/`b:` still changes drive; `X:NAME …` runs NAME from drive X only. No test or golden uses `X:NAME` as a command (grep of `src/tests`, `src/bc64/testdata/e2e/*.in.txt`). |
| `docs/05-bdos.md` default session step 4 | "After `b:`, `ls` … are **not found** … by design" | Issue AC | Doc states the old rule | Rewritten in T2. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdos.b` (`execute`, `main`, `changedrive`) | Builds `NAME    PRG`, decides built-in vs program, changes drive | Change: lookup order, prefix parsing, drive restore |
| `src/bdos/bdio.b` (`bdio_execute`, `bdio_setdrive`, `bdio_getdrive`) | Opens, checks X attribute and memory, loads to `0x6000`, closes, calls `bdio_run` | Change: allow the shell to load first and run after it reselected the drive (split or equivalent) |
| `src/bdos/bdioh.h` | Error codes (`BDIO_FOPEN_FNAME_NOTFOUND` 0xe0, `BDIO_FEXEC_*`), `BDIO_DRIVEA/B`, `BDIO_VAR_ACTIVEDRV` | Reference (no new codes) |
| `src/tests/test_e2e_utils_disc.py`, `test_e2e_bdos.py` | Existing A/B session tests, harness usage (`h.run_session`, `h.OS_DISK`, `h.UTILS_DISK`, `assert_markers`) | Reference (model for the new module) |
| `src/tests/e2e_areas.py` | Module → area map, `HAPPY` tier; `test_areas.py` pins the registry | Change: register the new module in area `bdos`, one happy id |
| `docs/05-bdos.md` (Shell; default session steps 4–5; Testing) | Reference doc of the shell | Change (T2) |
| `src/bdos/bdos.md`, `src/bdos/CLAUDE.md` (Structure: `bdos.b` line) | Short notes | Change (T2) |
| `docs/specs/memory/design-decisions.md` | Standing decisions; bdos section ends at D13 | Change (T2): add D14 |
| `src/bc/code_size.csv` / `scripts/code_size.py --record` | Append-only size metrics | Change (T1): record bdos' new size once |

### 2.4 Key Algorithms & Behaviour

**Parsing the first word** (after the built-ins `exit`, `help`, `bcos` are checked as today):
*   First word is exactly a drive letter plus `:` (`a:`, `B:`, nothing else in the word) → change the active drive, as
    today. The rest of the line is ignored, as today.
*   First word is `X:NAME` (a letter, a colon, at least one more character) → **prefixed run**: drive X, program NAME,
    no fallback. Drive letter mapping is the existing `changedrive` one (`A` → A, any other letter → B).
*   Otherwise → **plain run**: program NAME, search order active drive, then the other drive (A1).
*   The program name is the part after the prefix, upper-cased, padded to 8 and given `PRG`, as today. The command
    line buffer at `0x0dd2` is left as typed (the program still finds its arguments with `strnextword`).

**Lookup and load** (remember the original active drive `D0` first):
1.  Plain run: try `D0`. If the result is **not found** (`0xe0`), try **the other drive** (A↔B, A1):
    *   active B → always try A (A is the boot drive and always has a disc);
    *   active A → try B **only if drive B has been selected successfully earlier in this session** (a bare `b:` or a
        `b:NAME` whose select succeeded). Otherwise there is no fallback and the result is the plain `E0` (A2).
        Reason: selecting a drive with no disc makes the machine ask `Disk B name:` (`FloppyDriveV1.check`), which
        in headless runs eats the next typed line and can create a blank disc; at the console it would ask for a
        disc on every mistyped name.
    *   The "B has a disc" knowledge is an explicit shell variable owned by `main` and passed as a parameter to
        the function that runs commands. It is never a scratch memory cell (owner rule: explicit over hidden state).
        It is set once B's select returned OK and is never cleared (there is no eject in the shell).
    *   Existing A-only sessions print exactly what they print today (goldens such as `bdos_errors` must not change).
    Any other error on `D0` (no X attribute `E7`, out of memory, read failure) is reported as today, **no fallback**:
    a program on the active drive always wins, even when it can't run (AC-2).
2.  Prefixed run: select X if it differs from `D0`, try there only.
3.  Before the program is **run**, and also when nothing was loaded, the shell reselects `D0` if it changed
    (a normal, non-silent select that re-reads `D0`'s catalog), so `bdio_getdrive()` inside the program returns
    `D0`, and the prompt afterwards shows `D0`'s letter. The program is loaded from the other drive, then the drive
    is switched back, then the program is called.
4.  Not found on any searched drive → `error: E0 file not found` (the existing `bdio_printexecres` message), prompt
    still `D0`.
5.  A failed drive select (e.g. no disc in B for `b:hello`) is reported as the select error, like `b:` today, and the
    shell tries to reselect `D0`.

**No-data behaviour**: nothing is cached; every command re-reads the catalogs it needs.

---

## 3. Key Decisions & Assumptions

*   **Decision D14 (new, bdos section of `design-decisions.md`)**: the shell searches the active drive, then the other drive (A1); a
    drive-prefixed program name searches only that drive; the program always starts with the active drive the user
    had. Alternatives rejected: a configurable path variable (no use case, costs bdos bytes); leaving the drive on A
    while the program runs (contradicts the issue's "the program still starts with the active drive unchanged" and
    would make `ls` list A).
*   **Decision**: fallback happens only on "not found" (`0xe0`), not on other exec errors — a same-named program on
    the active drive always wins (AC-2), even if broken.
*   **Decision (A1)**: the fallback is the other drive in both directions: on A it searches B, on B it searches A
    (owner, amendment A1).
*   **Decision (A2)**: from A, B is searched only after B was selected successfully in this session, because the
    machine prompts for a disc when an empty drive is selected (no "has disc" query exists in the FDD). Rejected:
    a new FDD status command or a headless-only emulator change (new hardware ABI / emulator semantics, out of scope);
    always selecting B (prompt on every typo, breaks A-only sessions). **Flag in the PR for the owner to confirm.**
*   **Decision**: the help text stays unchanged (the smoke/goldens don't churn; `a:,b: - selects active drive` stays
    true for the bare form). The rule is documented in `docs/05-bdos.md`.
*   **Decision**: loading and running are separated inside the shell-only part of bdio (how — new function or a
    parameter — is the agent's choice), never by passing state through a scratch memory cell (owner preference:
    explicit over hidden state). `bdio_dispatch` is unchanged.
*   **Assumption (low stakes, from the owner comment)**: "when drive prefix is specified we do not do that" is read as
    adding `X:NAME` program names that run from drive X only. Flag it in the PR for the owner to confirm.
*   **Assumption**: the e2e for AC-2 may create the same-named program on B at run time (e.g. after `b:`,
    `cp a:hellowrd.prg ls.prg` — `cp` itself is found on A by the new fallback — then `ls` prints `Hello world!`
    instead of a listing). The test copies discs to a temp dir, so `src/utils.bdd` is never changed.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Fallback drive | the other drive (A↔B) | Owner, A1 | `bdos.b` |
| A→B fallback precondition | B selected OK earlier in this session (explicit variable in `main`, passed as a parameter) | an empty drive prompts for a disc (A2) | `bdos.b` |
| Fallback trigger | exec result `BDIO_FOPEN_FNAME_NOTFOUND` (0xe0) only | AC-2 | `bdos.b` |
| Error when not found anywhere | existing `error: E0 file not found` | no new codes | `bdio_printexecres` |
| Prefix letter mapping | `A`→A, other letter→B (existing `changedrive`) | consistency with `x:` | `bdos.b` |
| Active drive while the program runs and after it returns (unless the program changes it) | the drive before the command | Issue proposal | `bdos.b` |
| Decision id | D14 | next free bdos id (D13 = `bdio_call` stub) | `docs/specs/memory/design-decisions.md` |

### 3.2 Open Questions

No open questions. (The prefix interpretation was resolved from the owner's issue comment; recorded as an
assumption to confirm in the PR.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Shell search path + drive-prefixed program names, with e2e tests | — | `Medium` |
| `T2` | Document the rule (05-bdos, notes, D14) | — | `Low` |

### T1 — Shell search path + drive-prefixed program names, with e2e tests

*   **Goal**: The behaviour of §2.4 works on a booted system: after `b:`, utilities on A run and see B as the active
    drive; a program on B wins; `X:NAME` runs from X only; the prompt drive never changes because of a lookup.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdos.b` (`execute`, the `:` check in `main`, `changedrive`), `src/bdos/bdio.b`
    (`bdio_execute`, `bdio_setdrive`), `src/bdos/bdioh.h`; harness `src/e2e_harness.py` (imported as `h` in tests);
    models `src/tests/test_e2e_utils_disc.py` (`UtilsDiscSessionTests`), `src/tests/test_e2e_bdos.py`; registry
    `src/tests/e2e_areas.py` (area `bdos`, `HAPPY`). Build from `src/`: `./buildos && ./buildtools && ./buildapps && ./makedisc`.
*   **Definition of Done**:
    *   §2.4 rules implemented in B; no text `asm "…"` added (`src/tests/test_no_text_asm.py`); bdos still builds
        under `#codelimit 0x5d00`; `bdio_dispatch` unchanged; no value passed through a scratch memory cell.
    *   New e2e module (e.g. `src/tests/test_e2e_search_path.py`, os.bdd in A, temp copy of utils.bdd in B) registered
        in area `bdos`; one main-flow id (AC-1) added to `HAPPY`.
    *   `python3 scripts/code_size.py --record` run once after the final build (append-only CSV; if rebuilt later
        in this story, drop this story's earlier rows first).
    *   Every existing test still passes unchanged.
*   **Tests expected** (e2e, silent — G11, each scenario tens of seconds at most):
    *   AC-1: `b:` then `ls` runs (from A) and lists drive B's catalog (e.g. `TEXTED  .PRG`), then the prompt is `B>`.
    *   AC-2: a program on B with the same name as one on A runs instead of A's (see §3 assumption for a way to set it up).
    *   Not found on B nor A → `error: E0 file not found`, prompt stays `B>`.
    *   Prefix: from `A>`, `b:hellowrd` prints `Hello world!` and returns to `A>`; `b:ls` gives `E0` (no fallback to A)
        and the prompt stays `A>`.
    *   Existing behaviour kept: bare `b:` / `a:` still switch the prompt.
    *   (A1/A2) After `b:` then `a:` (B now known to have a disc), from `A>` a program only on B (e.g. `calc`, quit
        it) runs and returns to `A>`; with only A mounted, an unknown name gives exactly one `E0`, no disc prompt, and
        the following command (`exit`) still runs; with B in the drive but never selected, an unknown name on `A>`
        gives `E0` and B is not touched.
*   **Amended in**: A2
*   **Tests to modify**: None.

### T2 — Document the rule (05-bdos, notes, D14)

*   **Goal**: The docs state the search rule and the prefix form (AC-3).
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md` ("Shell" section and its table, "A program is looked up on the active drive only";
    "Default session" steps 4–5; "Testing" — mention the new e2e module), `src/bdos/bdos.md` (shell bullet list),
    `src/bdos/CLAUDE.md` (Structure → `bdos.b` line), `docs/specs/memory/design-decisions.md` (add D14 after D13, same
    format as the other bdos decisions, with the rejected alternatives from §3).
*   **Amended in**: A2
*   **Definition of Done**: `docs/05-bdos.md` describes: active drive first, then the other drive (A1; from A only once
    B has been selected in this session, A2); T1 renamed `bdio_execute` to `bdio_load` (it no longer runs the
    program), so every doc mention of `bdio_execute` follows the live code; only on "not found"; a same-named
    program on the active drive wins; `X:NAME` runs from X only; the program starts with the active drive unchanged.
    Step 4 of the default session no longer says utilities are not found after `b:`. D14 recorded. No test reads docs
    (owner rule: never pin docs text in tests).
*   **Tests expected**: none (docs only).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build** (from `src/`): `./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors, `#codelimit` holds.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — green.
*   **e2e during development**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Full suite (finalize only)**: `python3 run_tests.py < /dev/null` — green, tree clean afterwards (no golden changed).
*   **Observable behaviour**: headless session `b:` / `ls` / `exit` with `--disk-a os.bdd --disk-b utils.bdd` (temp
    copies) lists B and ends at `B>exit`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | Both assumptions are low-stakes and resolved from the owner comment / test design; flagged for PR confirmation |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1 and T2 can run in parallel |
| Required infra reflected | N/A | |

**Self-review note**: The only interpretive step is the drive-prefix form, taken from the owner's comment; it changes
`b:xyz` (today: switch drive, ignore `xyz`) but no test or golden uses that form. Take care that the drive is restored
on every path (not found, exec errors, failed select) before returning to the prompt, and that the program is called
only after the restore, so it sees the original active drive. Existing tests that expect `E0` all run on drive A, where
nothing changes.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | contradiction — fallback to "the other drive", not always A (owner) | accepted — owner decision overrides the issue's "then A"; matches the owner's issue comment | §1 goal, §2.4 step 1, §3 decision, §3.1 rows, T1 tests, T2 DoD (`Amended in: A1`) |
| A2 | wrong-fact — selecting an empty B prompts for a disc (T1) | accepted — verified in `FloppyDriveV1.check`; A→B fallback only after B was selected OK this session | §2.4 step 1, §3 decision A2, §3.1 row, T1 tests, T2 DoD (`Amended in: A2`) |
