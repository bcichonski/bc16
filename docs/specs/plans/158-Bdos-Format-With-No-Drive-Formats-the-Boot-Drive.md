# bdos: `format` Without a Drive Formats the Boot Drive — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: On a built `os.bdd`, a bare `format` (no drive argument) formats the **active drive** — drive A, the
    boot disc. The copy-back of the tools then fails with `E0 file not found`, so A is left unusable, and the prompt
    is left at `B>`. `format -q` with no drive prints `format error: 15` and also leaves the prompt at `B>`. Cause:
    `getdrive()` (`src/bdos/bdosargs.b`) falls back to `bdio_getdrive()` when the word is neither `A:` nor `B:`, and
    `format.b`'s `main` uses that fallback as the target. Found while probing #82 (PR #155). Roadmap phase 3.1,
    step 48f: the phase 4 e2e tests use `format`, so it must not lose data.
*   **Goal**: the owner chose all three of the issue's options (issue comment 2026-12-05: "option 1, 2 and 3"):
    1. a drive argument is required; without one, `format` prints its usage and does nothing;
    2. `format` asks for confirmation before it writes anything;
    3. `format` refuses to format the current drive.
*   **In scope**: `src/bdos/format.b` argument handling, refusal and confirmation; a new e2e test module; the two
    existing e2e sessions/tests whose expectation the owner's choice changes; docs (`docs/05-bdos.md`,
    `src/bdos/bdos.md` if it describes `format`), decision **D17**; size log.
*   **Out of scope**: `getdrive()`'s fallback semantics in `bdosargs.b` (other tools rely on "no prefix = current
    drive" for file arguments); the format algorithm itself (wipe/copy, quick catalog); the BDOS-level prompt drive.

### 1.1 Technical Summary

*   **Touched projects**: `src/bdos/format.b` (B program on `os.bdd`); e2e tests under `src/tests/`; docs.
*   **New patterns / abstractions**: none — a y/n answer is read with the existing `readsn` (as `calc.b` reads a
    one-key command); the drive-present flag `DRIVEPRESENT` of `getdrive()` already exists.
*   **Infrastructure changes**: None (FORMAT.PRG grows a little; disc layouts are built, catalog sizes are masked in
    the goldens).
*   **End-state observable behavior**: `format`, `format -q`, `format foo`, `format c:` print the usage and change
    nothing; `format <current drive>:` prints an error and changes nothing; `format <other drive>:` (with or without
    `-q`) asks `y/n` and formats only after `y`/`Y`; in every refused/cancelled case both disc images stay
    byte-identical and the prompt stays on the drive it was on.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| `src/bdos/format.b` (FORMAT.PRG) | bcichonski |
| e2e harness / tests (`src/tests/`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
    shell[bdos shell BDOS.SYS] -->|runs| fmt[FORMAT.PRG format.b]
    fmt --> args[bdosargs.o getdrive/getswitch/printusage]
    fmt --> stdio[stdio.o printf/puts/readsn]
    fmt --> bdosh[bdosh.o bdio wrappers]
    bdosh --> bdio[bdio in BDOS.SYS FDD]
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant U as user
    participant F as format.b main
    participant B as bdio
    U->>F: format [-q] d:
    F->>F: parse switch, then the drive word
    F->>B: bdio_getdrive (current drive)
    F->>U: "format drive B: (y/n)?"
    U->>F: y
    F->>B: format (unchanged algorithm)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Domain & Code Pointers

| Pointer | Role |
| :--- | :--- |
| `src/bdos/format.b` `main`, `getoptions`, `format` | argument parsing, the target/source choice, the format run |
| `src/bdos/bdosargs.b` `getdrive`, `getswitch`, `printusage` (+ `bdosargs.h` `DRIVEPRESENT`) | `getdrive` returns `drive \| DRIVEPRESENT` only for an explicit `A:`/`B:` |
| `src/bdos/strings.h` `strnextword` | returns the address of the terminating NUL at end of line, never 0 (#82) |
| `src/bdos/stdio.h` `readsn` | line input; `calc.b` reads one key with `readsn(buf, 2)` |
| `src/bdos/bdioh.h` `BDIO_DRIVEA`/`BDIO_DRIVEB` | drive numbers 0/1 |
| `src/tests/e2e_harness.py` `run_session(..., inspect=)`, `DISC_MASKS`, `check_golden` | e2e sessions; `inspect` sees the disc images before cleanup (used by `test_e2e_bdos_args`) |
| `src/tests/test_e2e_bdos_args.py` | model for a "discs stay byte-identical" e2e test |
| `src/tests/test_e2e_bdos_cmdtable.py` + `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` | the only existing session that runs `format` on a disc (`format -q b:` from A) |
| `src/tests/e2e_areas.py` `MODULE_AREA` | every e2e module must be mapped (`test_areas`) |
| `docs/05-bdos.md` utilities table (`format [-q] d:`), `docs/specs/memory/design-decisions.md` (D16 is the last D) | docs / decision log |
| `scripts/code_size.py`, `src/bc/code_size.csv` | append-only size log (metrics only) |

### 2.4 Behaviour (the contract)

Order of checks in `main`, each one stopping the program with nothing written to any disc:

1. **Help** — `-h` prints the usage exactly as today (`format disc` / `d: drive` / `-q quick`); the `format -h`
   lines in the `disc_help` and `bdos_cmdtable` goldens must not change.
2. **Missing or bad drive (option 1)** — after an optional `-q`, the next word must be an explicit `A:` or `B:`
   (`getdrive`'s `DRIVEPRESENT` flag). Anything else — no word, `foo`, `c:` — prints the same usage as `-h` and
   stops. The word after `-q` is found as a word (not by a fixed `+3` offset: today `format -q` with nothing after
   it reads past the line's NUL).
3. **Current drive (option 3)** — if the target equals `bdio_getdrive()`, print an error line
   (`error: cannot format the current drive`, Decision D-2) and stop.
4. **Confirmation (option 2)** — print a question naming the drive and mode (e.g. `format drive B: (y/n)?` /
   quick: `quick format drive B: (y/n)?`, exact text is the agent's) and read one answer line. Only `y` or `Y`
   proceeds; anything else (including an empty line) prints `format cancelled` and stops.
5. **Format** — the existing `formatting disc X:...` line and algorithm, unchanged.

After a stop in 2–4 the active drive is the one the program started on (no `bdio_setdrive` happened), so the shell
prompt is unchanged.

---

## 3. Decisions & Assumptions

*   **D-1 (owner)** — implement options 1, 2 and 3 together (issue comment by the owner, 2026-12-05).
*   **D-2 — "boot drive / current drive" = the current (active) drive.** bdio keeps no boot-drive record (grep of
    `bdioh.h`/`bdos.b`: no such variable); bdos always boots from A. Refusing A outright would make formatting A
    impossible even from a system disc in B, so the rule is "never the drive you are on". In the bug's scenario the
    current drive *is* A, the boot disc, so the bug is closed either way. Recorded as decision **D17** in
    `design-decisions.md` (the next free D id; D16 is #129).
*   **D-3 — the usage text is unchanged** and is printed for a missing/bad drive too (no extra error line), so the
    `format -h` golden lines stay byte-identical.
*   **D-4 — confirmation applies to both full and quick format.** A quick format replaces `DISC.CAT`, which loses
    every file on the disc as surely as a full format.
*   **D-5 — `test_e2e_bdos_cmdtable` changes by design.** Its docstring says its golden "must never change", but it
    runs `format -q b:`, which now waits for an answer: the session gets a `y` line after `format -q b:` and the
    golden is regenerated. The diff must be limited to the format command's lines (the question and the `y`
    echo); every other line stays identical. This is the owner's option 2, not a regression.
*   **D-6 — no host unit tests.** `format.b` is B on the BC64; behaviour is proven by e2e on the booted system, as
    for the other utilities.
*   **Assumption A1** — the answer is read with `readsn` from the program's own memory (e.g. the file buffer
    before it is used); the e2e harness feeds one line per answer. Closed: `calc.b`/`theodore.b` already read
    answers this way in e2e sessions.
*   **Assumption A2** — FORMAT.PRG grows by a few hundred bytes; it is linked with `#heap 0xf800`, far above the
    image, and disc catalog sizes/positions and progress dots are masked by `DISC_MASKS`. If an unmasked line of
    another golden moves, that is a cost amendment, not a code change.

*   **D-7 — size log only above 2 % (owner rule, A1).** A code-size measurement runs only when the estimated
    code-length change of the affected programs is more than 2 %. Estimate for #158: about +30 B-code lines in
    `format.b` at ~27–30 B/line ≈ +6 % of FORMAT.PRG; measured by T3: 6744 → 7193 B (+449 B, **+6.7 %**) > 2 %, so
    T3's size rows stay.

### 3.1 Decision Lock (Constants & Policies)

| Item | Value |
| :--- | :--- |
| Accepted confirmation answers | `y`, `Y` (first character of the line) |
| Refusal message | `error: cannot format the current drive` |
| Cancel message | `format cancelled` |
| Decision id | **D17** |
| Size log threshold | estimated code-length change > 2 % (A1) |

### 3.2 Open Questions

None.

---

## 4. Task Breakdown

### T1 — `format` requires a drive, refuses the current drive and asks for confirmation

*   **Goal**: implement §2.4 in `src/bdos/format.b` (AC options 1, 2, 3).
*   **Depends on**: —
*   **Complexity**: Medium
*   **Pointers**: `src/bdos/format.b` (`main`, `getoptions`), `src/bdos/bdosargs.b`/`.h`, `src/bdos/strings.h`
    (`strnextword`), `src/bdos/stdio.h` (`readsn`), `src/bdos/calc.b` (one-key `readsn` example). Build:
    `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (CRLF scripts: see repo CLAUDE.md / memory).
*   **Definition of Done**:
    *   bare `format`, `format -q`, `format foo`, `format c:` print the `-h` usage and write nothing;
    *   `format X:` with X the active drive prints the refusal line and writes nothing;
    *   `format [-q] X:` with X the other drive asks y/n; only `y`/`Y` formats; anything else prints the cancel line;
    *   after any stop the prompt is on the starting drive; `format -h` output is byte-identical to today;
    *   `bdosargs.b` is not changed; the full format and quick format algorithms are not changed;
    *   the cmdtable session gets its `y` line and its golden is regenerated with a diff limited to the format
        command (D-5); `bdos_cmdtable`'s docstring no longer says bare `format` wipes A;
    *   build is green; `python3 run_tests.py --group unit` and
        `python3 run_tests.py --group e2e --changed origin/master --tier quick` pass.
*   **Test expectations**: covered by the existing cmdtable session (quick format with `y`) here; the new
    behaviours get their own module in T2.
*   **Tests to modify**:
    *   `src/tests/test_e2e_bdos_cmdtable.py` :: `COMMANDS` + module docstring — reason: `format -q b:` now asks
        for confirmation (owner option 2, D-1/D-5), so the session needs a `y` answer line; the docstring's
        "bare format wipes drive A" becomes false.
    *   `src/bc64/testdata/e2e/bdos_cmdtable.golden.txt` — reason: same (D-5); regenerate with
        `BC64_UPDATE_GOLDEN=1`, diff limited to the `format -q b:` lines.
    *   `src/tests/test_e2e_bdos_args.py` :: module docstring only — reason: its "format without a drive is
        deliberately NOT tested … wipes drive A" note becomes false by AC option 1; no assertion changes.

### T2 — e2e: `format` refusals leave both discs byte-identical, confirmed formats work

*   **Goal**: pin the issue's "after the fix" test and every §2.4 branch on the booted system.
*   **Depends on**: T1
*   **Complexity**: Medium
*   **Pointers**: new `src/tests/test_e2e_format.py` (area `bdos`); models `test_e2e_bdos_args.py` (`inspect`
    byte-identity), `test_e2e_bdos_cmdtable.py` (session + markers); `src/tests/e2e_areas.py` `MODULE_AREA`.
*   **Definition of Done**: a new e2e module, registered in `e2e_areas.py`, with:
    *   bare `format`, `format -q`, `format c:` → usage printed; **both disc images byte-identical** to the inputs
        (the issue's required test); the next command still runs on A (prompt `A>`);
    *   `format a:` from A, and `format b:` after `b:` → refusal line; discs byte-identical;
    *   `format b:` and `format -q b:` answered `n` (and an empty line) → cancel line; discs byte-identical;
    *   `format b:` answered `y` (full format) → `ls -a b:` lists `BDOS.SYS` and the copied tools; quick `y` is
        already covered by cmdtable (a second check is fine if cheap);
    *   tests stay silent on success (G11); runtime measured — if the module is ≥ 120 s, say so in the report
        (SLOW registration is then a follow-up decision, not done silently).
*   **Test expectations**: e2e layer only; markers/asserts on output lines, `inspect` for disc bytes.
*   **Tests to modify**: `src/tests/e2e_areas.py` — reason: registers the new e2e module (repo rule).

### T3 — Docs, decision D17, size log

*   **Goal**: document the new `format` contract and record the decision and the size change.
*   **Depends on**: T1
*   **Complexity**: Low
*   **Pointers**: `docs/05-bdos.md` (utilities table `format` row; any other `format` usage text),
    `src/bdos/bdos.md` (if it describes `format`), `docs/specs/memory/design-decisions.md` (add **D17** after D16,
    same shape), `scripts/code_size.py --record` → `src/bc/code_size.csv` (append-only; after a clean full
    rebuild; only the rows of this build in the diff) — only because the change is > 2 % (D-7, A1).
*   **Definition of Done**: the `format` row states drive required, current drive refused, y/n confirmation for
    full and quick; D17 recorded with the D-2 reasoning and a link back to #158; size rows appended. No test parses
    docs.
*   **Test expectations**: none (docs).
*   **Tests to modify**: None

---

## 5. Verification

*   Dev / wave: `python3 run_tests.py --group unit`; `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   Finalize (once): full suite `python3 run_tests.py < /dev/null` from the repo root.
*   Manual check (optional): boot `os.bdd` + `utils.bdd`, type `format`, `format a:`, `format b:` + `n`; compare
    disc images.

## 6. Fact-Integrity Checklist

| Check | Result |
| :--- | :--- |
| Every AC item maps to a task | Yes — option 1 → T1/T2, option 2 → T1/T2, option 3 → T1/T2, "after the fix" test → T2 |
| Contract evidence (Integration) | N/A — Internal |
| Open Questions empty | Yes |
| Every task has DoD and Tests to modify | Yes |
| Tests to modify searched (grep `format` in `src/tests`, goldens) | Yes — only cmdtable runs format on a disc; `format -h` lines unchanged (D-3) |
| No code/pseudocode in tasks | Yes |

Self-review: the only judgement call beyond the owner's choice is D-2 ("current drive", not "drive A always"); it is
the conservative reading that closes the bug without making A unformattable, and it is flagged for the owner in the
PR. Confirmation for quick format (D-4) follows the data-loss rationale of the roadmap row.

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | contradiction — size measuring only when the estimated code-length change is > 2 % (owner, permanent /grind rule) | accepted | D-7 added; §3.1 threshold row; T3 pointer notes the condition. T3 not reset: measured +6.7 % > 2 %, its size rows stand. |
