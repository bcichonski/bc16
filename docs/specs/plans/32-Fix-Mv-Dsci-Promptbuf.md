# bcOS: Fix `.mv dsci, :var_promptbuf` in the s/l/r/e Command Paths Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: In the bcOS monitor dispatcher (`os_parse` in `src/bc81asmc/bcOS/bcos.basm`), the four command paths
    `os_exec_save`, `os_exec_load`, `os_exec_run` and `os_exec_exe` load the prompt buffer address with
    `.mv dsci, :var_promptbuf`. That puts the high byte in `DS` and the low byte in `CI`, so neither register pair holds
    the pointer. The commands work only because `DS:DI` still holds `var_promptbuf` when the dispatcher runs.
    The other paths (`os_exec_write`, `os_exec_xwrite`) already use `.mv dsdi, :var_promptbuf`.
*   **Goal**: The four paths load `DS:DI` explicitly (`.mv dsdi, :var_promptbuf`), the ROM changes only in those four
    instruction bytes, and the analysis no longer lists the problem.
*   **In scope**: the four instructions; a byte-level check of the ROM; an e2e test showing `r`, `e`, `s` and `l` accept
    their arguments; doc updates (`docs/analysis/04-bcos.md` problem 4 / next step 3 and the docs that name #32 as a
    cause of the tape round-trip failure).
*   **Out of scope**: the tape round-trip failure (`l` reads past the end of the tape; Python `TypeError` in
    `TapeRecorder.read_byte`). That is #62, and it is not caused by this register load (see D2). Its `expectedFailure`
    test stays as it is.

### 1.1 Technical Summary

*   **Touched projects**: bcOS ROM source (`src/bc81asmc/bcOS/bcos.basm`), e2e tests (`src/tests/test_e2e_bcos.py` +
    `src/bc64/testdata/e2e/`), docs.
*   **New patterns / abstractions**: none.
*   **Infrastructure changes**: none. No address moves; `user_mem`, `os_metatab` and every label keep their address.
*   **End-state observable behaviour**: the monitor behaves exactly as before; the assembled ROM differs from master's in
    exactly 4 bytes (the register byte of each `.mv`).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

Single component: the bcOS ROM monitor. Flow: `os_prompt` → `readstr` into `var_promptbuf` (preserves `DS`/`DI`, so
`DS:DI` = `var_promptbuf`) → `os_parse` reads the command letter at `DS:DI` and branches → `os_exec_<x>` sets the buffer
pointer → `cal :exec_<x>`, which walks the buffer with `nextword` from `DS:DI` and parses hex arguments with
`parsehex16` (result in `CS:CI`).

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcos.basm` (`os_exec_save`/`_load`/`_run`/`_exe` in `os_parse`) | the four wrong register loads | Change |
| `exec_save`, `exec_load`, `exec_run`, `exec_exe` (same file) | consumers; read arguments from `DS:DI` via `nextword`, never read `CI` as input (verified) | Reference |
| `src/tests/test_e2e_bcos.py`, `src/bc64/testdata/e2e/bcos_*.in.txt` / `.golden.txt` | monitor e2e scenarios; new scenario for `r`/`e`/`s`/`l` with arguments | New test (append) |
| `src/tests/e2e_areas.py` | module → area map; `test_e2e_bcos` is already mapped to `bcos` | Reference (a new test in the existing module needs no mapping; add a HAPPY id only if it is a main flow — it is not) |
| `docs/analysis/04-bcos.md` | problem 4 row and next step 3 | Change: mark fixed / remove |
| `docs/01-emulator.md` (Known failures), `docs/analysis/08-self-hosted-roadmap.md` | name #32 together with #62 as the cause of the tape round-trip failure | Change: name #62 only |
| `docs/04-bcos.md` ("Known quirks") | bcOS reference page; still describes the `.mv dsci` dispatch as a quirk | Change: remove the bullet (A1) |
| `src/bc81asmc/bcOS/CLAUDE.md` | AC-3 names it; verified it does **not** list this problem today | Reference (no change needed) |

### 2.4 Key Algorithms & Behaviour

*   **Byte equivalence (verified by a spike on master `46762f8`)**: assembling `bcos.basm` before/after the four-line
    change and converting with `ftool.py btap2bin` gives two 3435-byte ROMs that differ in exactly 4 bytes, at ROM
    offsets `0x0ce1`, `0x0cf6`, `0x0d0b`, `0x0d20` (value `0x14` → `0x15`, the register-pair nibble). The listings show
    the instructions at `0x0cdf`, `0x0cf4`, `0x0d09`, `0x0d1e`, encoded `19 0d 14 45` → `19 0d 15 45`. Every other byte and
    every address is unchanged.
*   **Behavioural equivalence**: at the dispatcher, `DS:DI` = `var_promptbuf` already (`readstr` pushes/pops `DS`/`DI`;
    `os_parse` reads the command letter at `#dsdi`). Old code: `DS` = high byte (same value), `DI` untouched (same
    value), `CI` = low byte, then overwritten by the routines. New code: `DS:DI` = `var_promptbuf`. `exec_*` read only
    `DS:DI` as input. So the monitor output is identical; the fix removes the accident, not a visible bug.
*   **`OS_PARSE` (`os_metatab` #2f)**: no source in `src/` calls it by index, so resetting `DS:DI` to `var_promptbuf` in
    these four paths changes no external caller.

---

## 3. Key Decisions & Assumptions

*   **D1 — Only the four instructions change.** No refactoring of the dispatcher, no other byte savings (that is #31).
*   **D2 — The tape round-trip `expectedFailure` stays, attributed to #62 only.** A headless run of `bcos_tape.in.txt` on
    master's ROM shows `s` writes `t1.btap` and `l 3000` prints `load 3000 for 2000`, then the emulator stops in
    `TapeRecorder.read_byte` (`ord()` of an empty read): that is #62's end-of-tape bug. Because the fix leaves `DS:DI`
    and every other register value the routines read unchanged (§2.4), it cannot change that outcome. The test file's
    comment ("Related: #32 …") is left alone (test files are protected); the docs are corrected.
*   **D3 — AC-2 ("`s`, `l`, `r` and `e` work with arguments") is shown by a new e2e scenario**: `r <addr>` and
    `e <addr>` run a tiny program written with `x` whose effect is visible in the output (not just a bare `ret`), and
    `s <addr> <len> <name>` / `l <addr>` show they parse their arguments (the save writes a tape file; the load prints its
    `load <addr> …` line). The `l` path stops at the same #62 point as today, so the scenario must not depend on a full
    round trip. **AC deviation, flagged for the PR**: "`l` works" is shown only up to the argument parsing and the load
    header; the full load is blocked by #62.
*   **D4 — Size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 bytes; the instruction length is the
    same).
*   **D5 — Before/after binary check is a manual verification step, not a committed test.** The owner rejected
    rebuild-vs-committed-output tests as too rigid (#86), and build outputs are not tracked (#90).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| New instruction | `.mv dsdi, :var_promptbuf` | issue proposal; same as `os_exec_write` | four `os_exec_*` lines |
| Allowed ROM diff vs master | exactly 4 bytes, `0x14`→`0x15` at `0x0ce1`/`0x0cf6`/`0x0d0b`/`0x0d20` | AC-1 | verification |
| Tape round-trip test | stays `expectedFailure` | D2 | `test_e2e_bcos.py` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Fix the four register loads, check the ROM diff, update docs | — | `Low` |
| `T2` | e2e scenario: `r`, `e`, `s`, `l` with arguments | `T1` | `Medium` |

### T1 — Fix the four register loads, check the ROM diff, update docs

*   **Amended in**: `A1` (add `docs/04-bcos.md` "Known quirks" to the doc updates)

*   **Goal**: The four `os_exec_*` paths use `.mv dsdi, :var_promptbuf`; the ROM differs from master only in those four
    bytes; the docs stop listing the problem.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm` (CRLF file — keep CRLF), `docs/04-bcos.md`, `docs/analysis/04-bcos.md`,
    `docs/01-emulator.md` (Known failures), `docs/analysis/08-self-hosted-roadmap.md`.
*   **Definition of Done**:
    *   No `.mv dsci, :var_promptbuf` left in `bcos.basm`; the four lines use `dsdi`; line endings unchanged
        (`git diff` shows 4 changed lines only).
    *   Assemble master's `bcos.basm` (`git show origin/master:…`) and the new one, convert both with
        `ftool.py btap2bin`, `cmp -l` → exactly the 4 bytes of §3.1. Report the `cmp -l` output.
    *   `04-bcos.md`: problem 4 marked fixed (#32) or removed, next step 3 marked done; `01-emulator.md` and
        `08-self-hosted-roadmap.md` name #62 (not #32) for the tape round trip; `docs/04-bcos.md` "Known quirks" no
        longer lists the `.mv dsci` dispatch (remove the bullet; if the section is then empty, remove the heading too).
        No other doc text changes.
    *   `cd src && ./buildos` succeeds.
*   **Tests expected**: none new in this task (behaviour unchanged); run
    `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null` (run from `src/` as the repo
    does) — all pass apart from the known `expectedFailure`.
*   **Tests to modify**: None.

### T2 — e2e scenario: `r`, `e`, `s`, `l` with arguments

*   **Goal**: A new test in `src/tests/test_e2e_bcos.py` (appended, `--no-floppy`, `tape_dir=True` if `s` is included)
    shows each of the four commands taking its arguments, against a committed golden.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_bcos.py` (`run_scenario`, `check_golden`, markers), `src/tests/e2e_harness.py`
    (`run_session(..., tape_dir=, inspect=)`), `src/bc64/testdata/e2e/bcos_*.in.txt`, `src/bc81asmc/bcOS/bcos.md`
    (command syntax), the bcOS listing (`--lst`) for opcodes.
*   **Definition of Done**:
    *   `r <addr>` and `e <addr>` run a tiny program entered with `x <addr>` whose effect shows in the session output
        (e.g. it prints a character through bcOS or stores a byte a later `d`/`p` shows); both return to the prompt.
    *   `s <addr> <len> <name>` writes a non-empty tape file (checked through `inspect` or the tape dir), and/or the
        `l <addr>` load header line appears — but the scenario must not run into #62's end-of-tape crash (it must exit 0).
        If `l` cannot be exercised without hitting #62, leave `l` to the existing `expectedFailure` test and say so in
        the task report.
    *   A golden generated with `BC64_UPDATE_GOLDEN=1`, read by eye, committed; markers asserted as in the other tests.
    *   The test is silent (G11) and takes seconds, not minutes; no HAPPY id added (edge flow).
    *   Prove the test is meaningful: temporarily break `exec_run`'s argument use in a scratch copy (or point the
        program at a wrong address) and see the test fail — no `git stash`/`checkout`/`restore`.
*   **Tests expected**: e2e (`bcos` area) as above; then the T1 commands again.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors.
*   **Wave loop**: `python3 run_tests.py --group unit < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Before the PR**: full `python3 run_tests.py < /dev/null`; only the known `test_tape_round_trip` expected failure.
*   **Observable**: `cmp -l` of master's ROM vs the new ROM lists exactly the 4 bytes of §3.1; the new e2e scenario passes.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | none |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 needs T1's ROM for its golden |
| Required infra reflected | N/A | |

**Self-review note**: The byte diff and the register state at dispatch were verified by a spike on master, so the fix is
known to be behaviour-neutral. The only judgement call is AC-2 for `l`: the full load is blocked by #62, so the plan shows
`l` only up to argument parsing and flags that in the PR. T2's agent must keep the scenario clear of the #62 crash.

---

## 7. Amendment Log

| Rev | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- |
| `A1` | verifier (round 1) | contradiction — `docs/04-bcos.md` "Known quirks" still lists `.mv dsci`, but T1 allowed no other doc edits | **accepted** — AC-3 asks the docs no longer list the problem, root CLAUDE.md requires the reference page be updated; the plan missed this file (verified: `docs/04-bcos.md` Known quirks bullet) | §2.3 row added; T1 Pointers + DoD amended (`Amended in: A1`) |
