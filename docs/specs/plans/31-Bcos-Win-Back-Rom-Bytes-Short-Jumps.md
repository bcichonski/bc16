# bcOS: Win Back ROM Bytes (Short Jumps, Shared Error Strings) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: The bcOS ROM image (`src/bc81asmc/bcOS/bcos.basm`) ends at `user_mem` = `0x0d6a` (map header `end 0x0d6b`); the bdio variables start at `0x0d80`. That leaves 22 bytes, so nearly any addition forces the bdos memory map to move. The source uses a 6-byte long jump (`.mv csci, :target` = 4 bytes + `jmp z, csci` = 2 bytes), normally after a 2-byte `xor a` that only sets Z, where `jrx z, :target` (4 bytes) or `jmr z, :target` (2 bytes, 7-bit sign-magnitude range ±127) does the same. The load error strings repeat the text `load error bad `.
*   **Goal**: Shrink the ROM measurably without moving any fixed address, and state the new end address and headroom in the docs.
*   **In scope**: the long-jump sites in `bcos.basm`; shared message text where it saves bytes; a layout test on the real ROM source; the five bcOS e2e goldens that print `user_mem`; docs.
*   **Out of scope**: build-time `.assert`s in `bcos.basm` and the `os_bdiocall_slot` label (that is #30, open on another branch); moving `0x0d80` or any bdos address; changing any visible text; the `os_metatab` ABI.

### 1.1 Technical Summary

*   **Touched**: `src/bc81asmc/bcOS/bcos.basm` (CRLF), one new assembler test file, five e2e goldens in `src/bc64/testdata/e2e/`, docs.
*   **New patterns**: none. This uses the existing `jmr`/`jrx` forms, and the bcOS CLAUDE.md "long jump" rule is rewritten to prefer them.
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: the monitor banner reads `free XXXX from 0DYY to FFFE` with a lower `0DYY` than `0D6A`; every monitor command behaves as before; `os.bdd` boots.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| bcOS ROM (`bcos.basm`) | bcichonski |

```mermaid
flowchart LR
  ROM["bcOS ROM 0x0000..user_mem"] -->|"os_metacall 0x0008 / os_metatab 0x000c (indices)"| BDOS["bdos, boot.basm, B runtime, apps"]
  BDOS -->|"writes bdio_call into slot 0x37 = 0x007a"| ROM
  ROM -->|"os_vartab 0x007c (pointers to vars, user_mem)"| BDOS
```

Callers reach routines and variables only through `os_metacall`, `os_metatab` indices and `os_vartab` pointers, so routine and variable addresses after the table may move.

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| "the asserts from the bcOS asserts issue pass" (AC1) | Issue #31 AC1 | `origin/master`: #30 is open (status:active, separate branch), so no `.assert`s are in `bcos.basm` | AC names asserts that don't exist on the base | **Resolved by A1:** #30 merged (PR #243) and the branch was rebased onto it; the in-source asserts now run on every ROM build and pass. No deviation remains. |
| Number of long-jump sites | Issue: "14 places" | master: 13 `jmp z, csci`; one of them (`exec_exe`) jumps to a parsed address | count differs | D1: 11 replaceable sites + the `os_start` stub (kept) + `exec_exe` (not the pattern, kept). |
| `xor a` size | Issue: "1 byte" | listing: `xor a` = `58 14`, 2 bytes | — | No design impact: the stub is still exactly 8 bytes. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcos.basm` — `exec_xwrite` (`.mv csci, :exec_xwrt_fin` after `sub 0x21`) | Long jump with Z already set by `sub` (no `xor a`) | Change |
| `bcos.basm` — `bdos_boot_run` | Long jump to `.def bdos_bootaddr` (`0x0e00`, outside the image) | Change (`jrx`) |
| `bcos.basm` — `os_parse` dispatch: `os_exec_help/dump/print/write/xwrite/save/load/run/exe` | Nine long jumps to `os_goto_parse` | Change |
| `bcos.basm` — `os_goto_parse` | Long jump back to `os_prompt` (~0xee bytes back, beyond `jmr` range) | Change (`jrx`) |
| `bcos.basm` — `os_start` (0x0000) | 8-byte stub that keeps `os_metacall` at `0x0008` | **Keep unchanged** |
| `bcos.basm` — `exec_exe` `jmp z, csci` | Jumps to the user's parsed address (the `e` command) | **Keep unchanged** |
| `bcos.basm` — data block (`data_load_prbad1`, `data_load_dtbad1`, `data_load_prinf1` = `'load '`, `data_error` = `'error '`, `data_tape_check1..3` share `'recorder '`) | Candidates for shared message text | Change only where net bytes are saved |
| `src/bc81asmc/tests/` (new file, e.g. `bc81asmc_bcos_layout_tests.py`) | Assembles the real `bcos.basm` and checks the fixed addresses | New |
| `src/bc81asmc/tests/bc81asmc_contract_tests.py` | Already appends `os_metacall`/`os_metatab`/`user_mem <= 0x0d80` asserts to the real source | Reference (must keep passing) |
| `src/bc/tests/bc_runtime_bcos_tests.py` | Runtime ↔ bcOS contract guard (derives everything from the source) | Reference (must keep passing) |
| `scripts/check_memory_map.py` | Map check: `os_metacall`, `os_metatab`, `user_mem <= 0x0d80`, end `<= 0x0d80` | Reference (run after build) |
| `src/bc64/testdata/e2e/bcos_{quit,unknown,bad_arg,dump_write_print,exec_save}.golden.txt` | Print `free F294 from 0D6A to FFFE`; `dump_write_print` also dumps `0x0000–0x000f` (bytes of `os_metacall`'s `cal :os_call` and the first `os_metatab` entries, which move if the data block shrinks) | Regenerate |
| `src/tests/test_e2e_bcos.py` | Runs those scenarios | Reference |
| Docs: `docs/04-bcos.md` (memory layout `~0x0d6b`), `docs/analysis/04-bcos.md` (problem 1, next step 2), `docs/05-bdos.md` (`0x0000–0x0d6b` row), `README.md` (`0x0000-0x0d6b`), `src/bc81asmc/bcOS/CLAUDE.md` ("about 0x0d6b", "about 20 bytes", the long-jump rule), `src/bdos/bdos.md` if it names the end | State the new end and headroom | Change |

### 2.4 Key Algorithms & Behaviour

*   **Jump replacement rule (per site).**
    *   The condition flag must still hold at the jump. Keep `xor a` where the flags are not already known; at `exec_xwrite` Z is set by the preceding `sub 0x21` (the `jmr nz` above it fell through), so no `xor a` is added.
    *   Use `jmr z, :target` when the final assembled distance fits (the assembler errors when it is out of range). Otherwise use `jrx z, :target`. Only non-negated conditions are used (#4 is closed anyway).
    *   A dispatch site may jump to a neighbouring identical `xor a` + jump sequence, or directly to `os_prompt`, if that saves bytes. Every dispatch path must still end at `os_prompt` with `A = 0`, as before.
    *   **Register effects:** the old pattern left `csci` = target address and `A = 0`. The new one leaves `csci` as it was, and `A = 0` only where `xor a` stays. Before replacing a site, the agent checks that its target does not read `csci` (or `A`/flags, where `xor a` is dropped) before writing it. Already verified: `os_prompt` loads `dsdi`/`ci` itself; `boot.basm` (`bd_bootstrap`) sets `a`, `dsdi`, `ci`, `cs` before use. `exec_xwrt_fin` must be checked by the agent.
*   **Fixed layout (never moves):** `os_start` stays the same 8 bytes, so `os_metacall` = `0x0008`, `os_metatab` = `0x000c`, slot `0x37` = `0x007a` (`os_metatab + 2 × 0x37`), `os_vartab` = `0x007c`, `user_mem <= 0x0d80`.
*   **Shared message text.** The printed text must stay byte-identical, because goldens and users see it. Only apply a sharing change when its net saving (text bytes removed minus extra `.mv dsdi` + `cal :printstr` bytes, or a fall-through trick like the existing `data_fatal` → `data_error`) is positive, measured from the map/listing. Candidates are `load error bad preamble` / `load error bad data` (shared `load error bad ` prefix, and `'load '`/`'error '` already exist) and `recorder … : ` ×3. If no candidate saves bytes, record that with numbers and change nothing.
*   **Measurement:** assemble with `--map`/`--lst` (to a temp dir; outputs are ignored build files) before and after each change, and record the old/new `user_mem`, `end` and bytes saved for the PR.

---

## 3. Key Decisions & Assumptions

*   **D1 — Sites.** Replace the 11 long jumps listed in §2.3 (`exec_xwrite`, `bdos_boot_run`, nine dispatch sites, `os_goto_parse`). Keep the `os_start` stub as is (the issue allows that; padding a shorter jump with `nop`s gains no bytes) and keep `exec_exe`'s computed `jmp z, csci`.
*   **D2 — Shared strings only on a measured net saving**, with output byte-identical. A candidate that saves nothing is skipped and reported.
*   **D3 — Contract check (Amended in A1).** #30 is merged (PR #243, `4c72105`) and this branch is rebased onto it, so `bcos.basm` itself asserts `os_metacall = 0x0008`, `os_metatab = 0x000c`, `os_bdiocall_slot = 0x007a`, `os_vartab = 0x007c` and `user_mem <= 0x0d80` at build time, and `bc81asmc_bcos_asserts_tests.py` covers them. This story adds no test of its own for the layout. The T1 layout test is removed by T5 as a duplicate. `scripts/check_memory_map.py` still runs after the build. AC1 and AC2 are met as written.
*   **D4 — Size log skipped.** The ROM is not tracked in `src/bc/code_size.csv`, and the estimated change is ~30–46 bytes of ~3,435 (≈1.0–1.3 %, ≤ 2 %), so there is no `code_size.py --record`. The bytes saved (an AC) come from the map and are stated in the PR.
*   **D5 — Hard-coded addresses.** A check on this base (grep of `.b`/`.h`/`.basm`/`.py` outside `bcos.basm` and the tests for addresses `0x0080–0x0d7f`) found only sizes and unrelated constants (`bdioh.h` `0x0740`/`0x0800`, `blink.h` `0x0080`/`0x0200`, test program data). No source hard-codes a ROM routine or variable address. The final task repeats this check before the PR, as the issue asks.
*   **D6 — Golden updates are expected by design.** The banner prints `user_mem` (AC1: it moves down). The `dump_write_print` dump of `0x0000–0x000f` may change in its `cal :os_call` and `os_metatab` bytes if the data block shrinks. No other line of those goldens may change.

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `os_metacall` | `0x0008` | ABI | `bcos.basm`, layout test |
| `os_metatab` | `0x000c` | ABI | same |
| slot `0x37` / `os_vartab` | `0x007a` / `0x007c` | bdos writes `bdio_call` | same |
| image end bound | `user_mem <= 0x0d80` | bdio variables | same, `check_memory_map.py` |
| `os_start` stub | unchanged 8 bytes | keeps `0x0008` | `bcos.basm` |
| Visible text | byte-identical | users and goldens | `bcos.basm` data block |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Short jumps in `bcos.basm` + layout test | — | `Medium` |
| `T2` | Shared message text where it saves bytes | `T1` | `Medium` |
| `T3` | Regenerate bcOS goldens + monitor/system check | `T1`, `T2` | `Medium` |
| `T4` | Docs: new end address and headroom | `T1`, `T2` | `Low` |
| `T5` | Drop the duplicate layout test after #30 (A1) | `T4` | `Low` |

### T1 — Short jumps in `bcos.basm` + layout test

*   **Goal**: The 11 long-jump sites of D1 use `jmr`/`jrx` per §2.4; the fixed addresses are unchanged and covered by a test.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm` (**CRLF — keep it**), `src/bc81asmc/bcOS/CLAUDE.md` (rules), `docs/02-assembler.md` (`jmr`/`jrx` encodings and ranges), `src/bc81asmc/tests/bc81asmc_contract_tests.py` (how to assemble the real source in a test).
*   **Definition of Done**: no `.mv csci, :label` + `jmp z, csci` pair is left except `os_start`; `exec_exe`'s computed jump is untouched; per-site register and flag reliance is checked (§2.4) and noted in the task report; the assembled map shows `os_metacall` `0x0008`, `os_metatab` `0x000c`, `os_vartab` `0x007c`, and a `user_mem` lower than `0x0d6a`; the old and new `user_mem`/`end` are reported; `./buildos` (or the bcOS build commands) succeeds and `scripts/check_memory_map.py` passes after a build.
*   **Tests expected**: a **new** assembler test file assembles the committed `bcos.basm` and checks the four fixed addresses (D3) and `user_mem <= 0x0d80`. Don't pin the exact new `user_mem` value (it changes with every ROM edit). Existing assembler, compiler (`bc_runtime_bcos_tests`) and `bc81asmc_contract_tests` suites stay green. The bcOS e2e goldens are expected to differ until T3; don't touch them here.
*   **Tests to modify**: None

### T2 — Shared message text where it saves bytes

*   **Goal**: Apply D2 to the load-error and recorder messages (and any other repeated text found), only where it saves bytes.
*   **Depends on**: `T1` (same file)
*   **Complexity**: `Medium`
*   **Pointers**: `bcos.basm` data block and its users (`exec_l_error`, `exec_l_err2`, `exec_s_inittap`, `exec_load_init`, the `data_tape_check2` users); the existing `data_fatal` → `data_error` fall-through as a model.
*   **Definition of Done**: every printed message is byte-identical to before (headless check of `l` on a bad tape file and of a recorder error where reachable, or reasoning from the listing where not reachable headlessly); the net bytes saved per change are reported from the map; a candidate with no saving is left unchanged and reported with numbers; the fixed addresses are still correct (T1's test passes).
*   **Tests expected**: existing tape e2e scenarios (`bcos_tape`, `bcos_tape_end`) keep passing; add a unit or e2e check for a changed message only if no existing test shows its exact text.
*   **Tests to modify**: None

### T3 — Regenerate bcOS goldens + monitor/system check

*   **Goal**: The five bcOS goldens match the new ROM, and the monitor and disc system are shown to work (AC3).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_bcos.py`, `src/tests/e2e_harness.py` (`BC64_UPDATE_GOLDEN=1`), `src/bc64/testdata/e2e/bcos_*`, CLAUDE.md headless commands.
*   **Definition of Done**: goldens regenerated; their diff is **only** the `free … from 0DYY to FFFE` line and, in `bcos_dump_write_print`, the `0x0000–0x000f` dump bytes of `os_metacall`/`os_metatab` (D6). Any other changed line is a regression to fix in T1/T2, not a golden to accept. A headless session runs every monitor command (`d`, `p`, `w`, `x`, `s`, `l`, `r`, `e`, `h`, an unknown command), and a disc session boots `os.bdd` and runs `ls` and `texted` (`B:` utils disc as in CLAUDE.md); the transcripts are summarised in the task report. The D5 hard-coded-address grep is repeated and reported. `python3 run_tests.py --group e2e --area bcos` passes, and so does `--group unit`.
*   **Tests expected**: no new test beyond regenerated goldens, unless a monitor command has no e2e coverage and one is cheap to add.
*   **Tests to modify**:
    *   `src/bc64/testdata/e2e/bcos_quit.golden.txt` — banner prints the new `user_mem` (AC1, D6)
    *   `src/bc64/testdata/e2e/bcos_unknown.golden.txt` — same (AC1, D6)
    *   `src/bc64/testdata/e2e/bcos_bad_arg.golden.txt` — same (AC1, D6)
    *   `src/bc64/testdata/e2e/bcos_dump_write_print.golden.txt` — banner, plus the `0x0000–0x000f` dump bytes of the moved `os_call`/table entries (AC1, D6)
    *   `src/bc64/testdata/e2e/bcos_exec_save.golden.txt` — banner prints the new `user_mem` (AC1, D6)

### T4 — Docs: new end address and headroom

*   **Goal**: The docs state the new image end and headroom (AC4).
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Low`
*   **Pointers**: `docs/04-bcos.md` (memory layout table), `docs/analysis/04-bcos.md` (problem 1 row; next step 2, mark done with the bytes saved), `docs/05-bdos.md` (memory map row `0x0000–0x0d6b`), `README.md` (memory line), `src/bc81asmc/bcOS/CLAUDE.md` (end address, headroom, and the long-jump rule: now "prefer `jmr z`/`jrx z` after `xor a`; `.mv csci` + `jmp z, csci` only where a computed or out-of-range target needs it"), `src/bdos/bdos.md`, the root `CLAUDE.md` memory map (`bcOS: 0x0000–0x0d6b`), `docs/specs/memory/design-decisions.md` G2 if it gives the bcOS end, and `docs/analysis/README.md` if it repeats the 21 bytes.
*   **Definition of Done**: every doc mention of `0x0d6b`/`0x0d6a`/"21 bytes"/"about 20 bytes" for the bcOS end now gives the measured new value (taken from the built map, not computed by hand); no doc claims #30's asserts exist.
*   **Tests expected**: none (docs only; no tests pinned to doc text).
*   **Tests to modify**: None

### T5 — Drop the duplicate layout test after #30 (A1)

*   **Amended in**: A1
*   **Goal**: No duplicate coverage of #30's asserts: remove the layout test that T1 added, and point the docs at the in-source asserts.
*   **Depends on**: `T4`
*   **Complexity**: `Low`
*   **Pointers**: `src/bc81asmc/tests/bc81asmc_bcos_layout_tests.py` (added on this branch, not on master), `src/bc81asmc/tests/bc81asmc_bcos_asserts_tests.py` (#30, reference), `docs/analysis/04-bcos.md` next step 2 (names the layout test).
*   **Definition of Done**: the layout test file is gone; no doc names it; the analysis doc says the `bcos.basm` asserts (#30) guard the fixed addresses; the assembler suite and `bc81asmc_bcos_asserts_tests.py` pass; the ROM assembles (its asserts pass).
*   **Tests expected**: none new.
*   **Tests to modify**: None (the removed file is not a baseline test: it does not exist at the base ref `4c72105`).

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (python3 equivalents per the bc16 sandbox notes), then `python3 scripts/check_memory_map.py` → OK.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`.
*   **e2e**: `python3 run_tests.py --group e2e --area bcos < /dev/null` during development; the full `python3 run_tests.py < /dev/null` once before the PR.
*   **Observable behaviour**: the banner shows the new `user_mem`; every monitor command works; `os.bdd` boots and `ls`/`texted` run; the map shows `os_metacall` `0x0008`, `os_metatab` `0x000c`, `os_vartab` `0x007c`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from source | N/A | Internal |
| Evidence sources reproducible | N/A | Internal |
| Directionality / ordering / freshness meaning | N/A | Internal |
| Every `Assumption` linked to an Open Question | Yes | No assumptions left; the #30 gap is a Decision (D3) |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks independent, each with DoD and tests | Yes | T2 to T4 depend on T1 because of the shared file and final addresses |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: Facts come from a trial assembly of `origin/master` (`user_mem` `0x0d6a`, end `0x0d6b`, `os_prompt` `0x0c44`, `os_goto_parse` `0x0d32`, `xor a` = 2 bytes) and a grep for goldens and hard-coded addresses. Take extra care with: each site's `csci`/`A`/flags reliance; `jmr` range after the code moves (let the assembler decide); keeping CRLF in `bcos.basm`; keeping visible text byte-identical. Merge risk: #30's branch edits `os_metatab`'s last line and the file end; this story edits the middle and the data block.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | wrong-fact: #30 merged, D3/AC1 deviation obsolete | accepted (owner note "its merged, resync"; verified on origin/master 4c72105, rebased, asserts pass) | D3 rewritten, Source Conflict Log row resolved |
| A1 | missing-task: remove the duplicate layout test, point docs at the asserts | accepted (same four addresses + user_mem as #30's in-source asserts and their test) | added T5 |
