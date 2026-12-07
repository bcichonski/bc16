# FDD: a Host Write Error Returns Status 0xe3 Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A3`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: `FloppyDriveV1.write_sector` (`src/bc64/bc64_io.py`) raises `Exception("Disk write error")` when the host writes fewer than 128 bytes. The exception stops the emulator, which breaks [G7](../memory/design-decisions.md) (errors are returned as status codes, never raised). `STATE_WRITE_FAILURE` (`0xe3`) is defined and documented, but nothing sets it. `check()` reports a track or sector out of range as `0xe2` (read failure), for writes as well.
*   **Goal**: a failed write leaves the FDD in `STATE_WRITE_FAILURE` (`0xe3`), and the emulator keeps running. An out-of-range write reports `0xe3` too (decided below). The docs and a design decision record the behaviour.
*   **In scope**: the FDD write path in the emulator, its unit tests (including the two pinned tests named in the issue), `docs/01-emulator.md`, the FDD list in `README.md`, and a new design decision.
*   **Out of scope**: bcOS changes (bcOS never writes). Read failures and drive failures are unchanged in the emulator. *(A2: bdos is now in scope for one thing, the data-sector write path; see T3 and D7–D10.)*

### 1.1 Technical Summary

*   **Touched projects**: the emulator (`src/bc64/bc64_io.py`, `src/bc64/tests/test_devices.py`) and docs (`docs/01-emulator.md`, `README.md`, `docs/specs/memory/design-decisions.md`).
*   **New patterns / abstractions**: none. This applies G7 to the FDD write path, as E16 did for the tape (#62).
*   **Infrastructure changes**: none.
*   **End-state observable behaviour**: after a write command (`0xf3`, track, sector), the status byte is `0x10` on success. It is `0xe3` when the track or sector is out of range, when the host writes fewer than 128 bytes, or when the host write raises `OSError`. In every case the emulator keeps running.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| emulator FDD device (`FloppyDriveV1`) | repo owner (bcichonski) |
| bdos `bdio` (consumer of the status, unchanged) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  bdio["bdos bdio_iosec / bdio_checkstate"] -- "OUT 0xf3, track, sector" --> FDD["FloppyDriveV1 (port 0x08)"]
  FDD -- "IN status (0x10 / 0xe3)" --> bdio
  FDD -- "seek + write 128 bytes" --> Env["bc64_env.Environment (host .bdd file)"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B as bdio
  participant F as FloppyDriveV1
  participant E as Environment
  B->>F: 0xf3, track, sector
  F->>F: check range and disk (on the write path, out of range gives 0xe3)
  F->>E: move_file_handle + write_bytes(128 bytes)
  E-->>F: bytes written
  F-->>B: status 0x10 (or 0xe3 on a short or failed write)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Out-of-range write status | `docs/01-emulator.md` FDD section and `README.md` FDD list: `0xe2` for reads and writes | Issue #60: "decide whether an out-of-range write should report `0xe3` too, and document it" | the docs pin today's behaviour, and the issue asks for a decision | Decision D2: a write reports `0xe3`. Docs updated in T2. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_io.py`, `FloppyDriveV1.check` / `write_sector` / `read_sector` | `check()` validates the range and opens the disk; it is shared by reads and writes. `write_sector` raises on a short write. | Change |
| `src/bc64/bc64_env.py`, `Environment.write_bytes` / `move_file_handle` | host file access (returns the count from `handle.write`, then flushes); can raise `OSError` | Reference only (G-rule: devices do host I/O only through `Environment`) |
| `src/bc64/tests/test_devices.py` | FDD unit tests. Holds the two pinned tests the issue names. | Change (2 listed tests) + add tests |
| `docs/01-emulator.md`, "Port 0x8: floppy disk drive" | command and status tables | Change |
| `README.md`, the FDD command list (`0xf3 … returns READY or READERROR`, `WRITEERROR: 0xe3 (defined, not used …)`) | user-facing protocol summary | Change |
| `docs/specs/memory/design-decisions.md`, emulator section (after E16) | standing decisions | New decision E17 |
| `src/bdos/bdio.b` (`bdio_checkstate`, `bdio_iosec`), `src/bdos/format.b`, `src/bdos/rm.b` | consumers: every write result is compared with `FDD_RESULT_OK` | Reference only. Verified that no change is needed (§2.4). |
| `src/bc81asmc/bcOS/bcos.basm` | bcOS only reads sectors (boot); it never sends `0xf3` | Reference only |

### 2.4 Key Algorithms & Behaviour

*   **Write status rule**: a write command ends in exactly one of two states:
    *   `STATE_READY` (`0x10`): all 128 bytes were written;
    *   `STATE_WRITE_FAILURE` (`0xe3`): the track or sector is out of range, the host wrote fewer than 128 bytes, or the host seek or write raised `OSError`.
*   **Read status rule (unchanged)**: an out-of-range read is still `STATE_READ_FAILURE` (`0xe2`). The range check must know which operation it serves, so the shared check reports the failure state that fits the caller.
*   **Order of checks (unchanged)**: the range is checked before any disk is asked for or created, so an out-of-range write still never prompts for a disk name or creates a file (an existing test pins this for reads and writes).
*   **After a failure**: the disk handle and name stay as they were (the drive keeps its disk), and the status stays `0xe3` until the next command sets a new one. That is the same "sticky until the next command" rule as `0xe2` today. No exception leaves the device for a host write problem.
*   **Exceptions caught**: only `OSError` from the seek and the write, and only on the write path. Other exceptions are programming errors and must still surface. Opening the disk in `check()` is not part of this story.
*   **Why bdos needs no change**: `bdio_checkstate` treats any status other than `FDD_STATE_READY` (`0x10`) as an error and returns that status. Every write caller (`bdio_iosec` from fclose, setattr/delete, fcreate, the raw `BDIO_WRITESECTOR` call used by `format.b`/`rm.b`) compares the result with `FDD_RESULT_OK` (`0x00`) only. No bdos or bcOS code tests for `0xe2` or `0xe3` as an FDD status. So `0xe3` takes exactly the path `0xe2` took, and a host write error now takes that path too, instead of stopping the emulator. bcOS sends no write commands.

---

## 3. Key Decisions & Assumptions

*   **D1 — A failed host write is a status, not an exception.** A short write, or an `OSError` from the host seek or write, sets `STATE_WRITE_FAILURE` (`0xe3`). Rationale: G7, and the precedent of E16 (tape end of file, #62).
*   **D2 — An out-of-range write reports `0xe3`, an out-of-range read keeps `0xe2`.** Rationale: the issue asks for this decision. `0xe3` is the write failure state, and G7 says "one value per meaning", so `0xe2` should stay a read failure only. No consumer distinguishes the two (§2.4), so the change is safe for bcOS and bdos.
*   **D3 — Record the rule as design decision E17** in the emulator section of `docs/specs/memory/design-decisions.md`, in E16's format (Purpose / Rationale / Usage / Trade-offs), linking G7, E5 and E16.
*   **D4 — The two pinned tests are changed to assert the new behaviour.** The issue says: "when you fix this, change that test to assert the correct behaviour". Test names that state the old behaviour (`…raises_disk_write_error`, `…reports_read_failure`) are renamed to state the new one.
*   **D5 — No bcOS source change; bdos changes only per A2 (T3).** See §2.4. The goldens and the smoke transcript should not change. If the full suite shows any golden diff, that is a finding, not something to regenerate.
*   **D6 — Size log skipped: estimated code-length change ≤ 2 %** (estimate: 0 %; no B, bcOS or bdos source changes, emulator Python only).
*   **Assumption A1 (low stakes, no OQ):** "failed host write" means a short write or an `OSError` from the host file calls during the write. Rationale: the issue names "a short or failed host write". `OSError` is the exception class that Python file I/O raises.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Write failure status | `STATE_WRITE_FAILURE` = `0xe3` (existing constant, value unchanged) | already defined and documented | `FloppyDriveV1` |
| Out-of-range write status | `0xe3` | D2 | `FloppyDriveV1` write path |
| Out-of-range read status | `0xe2` (unchanged) | D2 | `FloppyDriveV1` read path |
| Exceptions converted to status | `OSError` from seek and write only | A1, keep programming errors visible | `FloppyDriveV1.write_sector` |

### 3.2 Open Questions

No open questions.

### A2 decisions (bdos write failures get a bdio code of their own)

*   **D7 — FDD statuses are never bdio results.** The FDD status byte (`0x10`, `0xe1`–`0xe3`) and the bdio result codes (`0xe0`–`0xff`) are two separate domains. They share values (FDD `0xe3` = write failure, bdio `0xe3` = `BDIO_FOPEN_ATTR_NOREAD` "reading not allowed"), so a bdio call that returns a bdio result must map an FDD failure to its own bdio code and never pass the raw status on. Verified state on master: fclose maps a failed catalog write to `BDIO_FCLOSE_FCAT_SAVEERR` (`0xef`), fcreate to `BDIO_FCREATE_SAVEERR` (`0xec`), and delete/setattr to `BDIO_FILE_SAVEERR` (`0xf0`). The raw sector calls `0x00`/`0x01` (`bdio_readsect`/`bdio_writesect`) are documented to return the **FDD status**, and their callers (`format.b`, `rm.b`) print it with `%x`, not `bdio_printexecres`. These stay as they are, and the docs say so explicitly (T3).
*   **D8 — The gap: data-sector writes.** `bdio_fbin_internal` ignores the status of each data-sector write (sector-mode `bdio_fbinwrite`, and the buffered path that flushes through it). A failed write is counted as written, the following fclose reports success, and the file is silently corrupt. Fix: a failed data-sector write stops the write at that sector, like disc full does (the sector is not counted, and later writes to the handle write nothing), and the handle's fclose returns a new bdio code, **`BDIO_FILE_WRITEERR` = `0xf4`**, message **`write error`**. `0xf4` is the first free value in the `0xf3` "file write" neighbourhood (`0xf4..0xfe` free, G7: new codes go into existing ranges, no reuse of the retired `0xe5`).
*   **D9 — One sticky byte, no new variable.** `BDIO_VAR_DISCFULL` (`0x0d87`) today holds `FALSE`/`TRUE`. It becomes the handle's pending write-stop code: `0`, or the bdio code fclose must return (`BDIO_FILE_DISC_FULL` `0xf3`, or `BDIO_FILE_WRITEERR` `0xf4`). Every place that tests it for "write stopped" still works with a non-zero code, and fclose returns the stored code instead of hard-coded `BDIO_FILE_DISC_FULL`. This keeps the bdio memory map unchanged. The name may stay, or get a comment saying it now holds a code. The implementer picks one and keeps `bdioh.h` and the docs consistent. The first stop wins: a write that already stopped for disc full keeps `0xf3`.
*   **D10 — Utilities report it.** `cp` today prints fclose's result only when it is `BDIO_FILE_DISC_FULL`. It prints any fclose error (`>= 0xe0`) with `bdio_printexecres`, so a write error shows `error: F4 write error`. The disc-full output must stay byte-identical. `format`'s file copy (the same loop as `cp`) does the same. TextEd already prints any fclose error. `bdio_printexecres` gets the `write error` message (G7: a new code gets a message).
*   **Size log skipped (A2)**: the bdos change is a few lines in `bdio.b`, `bdioh.b`, `cp.b`, `format.b` (estimate well under 2 % of any program). D6 stands.

### Follow-ups (not in this story)

*   The shell (`bdos.b`) passes a failed `bdio_setdrive` result, which is a raw FDD status from a **read** path, to `bdio_printexecres` (`0xe2` prints `unknown error`). This is the same domain mix as D7, on the read side. `bdio_fbin_internal` also ignores data-sector **read** failures. Both are read-path issues and are not part of #60 (write errors). Mention them in the PR as a candidate follow-up issue.
---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | FDD write failures set `0xe3` instead of raising | — | `Medium` |
| `T2` | Document the FDD write failure status (emulator docs, README, design decision E17) | `T1` | `Low` |
| `T3` | bdos: a failed data-sector write stops the write and fclose returns `BDIO_FILE_WRITEERR` (`0xf4`) | `T1` | `Medium` |

### T1 — FDD write failures set `0xe3` instead of raising

*   **Goal**: a write command whose track or sector is out of range, or whose host write is short or raises `OSError`, leaves the FDD in `STATE_WRITE_FAILURE` (`0xe3`). The emulator keeps running. Reads are unchanged.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_io.py` (`FloppyDriveV1.check`, `read_sector`, `write_sector`); `src/bc64/bc64_env.py` (`write_bytes`, `move_file_handle`; reference); `src/bc64/tests/test_devices.py` (FDD tests and their helpers `create_fdd`, `configure_dma`, `write_sector`, `read_sector`).
*   **Definition of Done**:
    *   No path in `FloppyDriveV1` raises for a short host write or an `OSError` from the write's seek or write. The status is `0xe3`.
    *   An out-of-range write (track or sector) gives `0xe3`, and still asks for no disk and creates no file. An out-of-range read still gives `0xe2`.
    *   After a write failure, the drive keeps its disk handle and name. The next command works normally: a following successful write or read gives `0x10`.
    *   A successful write is unchanged (`0x10`, 128 bytes at the right position).
    *   Device code still does host I/O only through `Environment` (no direct `open`/`print`).
*   **Tests expected** (unit, `src/bc64/tests/test_devices.py`; tests stay silent, G11): a short write gives `0xe3` and doesn't raise; an `OSError` from the host write gives `0xe3`; an out-of-range track and an out-of-range sector on write give `0xe3`; the drive recovers after a write failure (the next good write or read reports ready); out-of-range read is still `0xe2` (an existing test already covers sector; add track if missing). Drive A and drive B both route through the same write path; one test on drive B is enough to show it.
*   **Tests to modify**:
    *   `src/bc64/tests/test_devices.py :: test_short_write_raises_disk_write_error` — asserts that the exception is raised. By D1 / the issue's Expected it must assert status `0xe3` and no exception instead (rename to state the new behaviour, D4).
    *   `src/bc64/tests/test_devices.py :: test_write_with_out_of_range_track_reports_read_failure` — asserts `0xe2` and "not `0xe3`" for a write. D2 reverses this; it must assert `0xe3` (rename, D4).
    *   `src/bc64/tests/test_devices.py :: test_write_with_out_of_range_sector_reports_read_failure` — asserts `0xe2` for a write with sector `0xff`. D2 reverses this; it must assert `0xe3` (rename, D4). *(A1)*
    *   `src/bc64/tests/test_devices.py :: test_command_valued_track_or_sector_is_data_and_out_of_range` — its loop covers `CMD_WRITESECT` and asserts `0xe2` for every case. By D2 the write cases must expect `0xe3`, and the read cases keep `0xe2`. The data-not-command part of the test stays as it is. *(A1)*
*   **Amended in**: `A1`

### T2 — Document the FDD write failure status

*   **Goal**: the docs and the design decisions describe the new write status rule.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `docs/01-emulator.md` ("Port 0x8: floppy disk drive": the command table row for `0xf3`, the paragraph on out-of-range bytes, the status code paragraph); `README.md` (FDD command list: the `0xf3` line, `READERROR`, `WRITEERROR … (defined, not used by the emulator)`); `docs/specs/memory/design-decisions.md` (emulator section; add E17 after E16, and list it wherever the file indexes its decisions).
*   **Definition of Done**:
    *   `docs/01-emulator.md`: the `0xf3` row says `0x10` or `0xe3`. The text says an out-of-range read gives `0xe2` and an out-of-range write gives `0xe3`. The status paragraph says `0xe2` is a read failure (or out-of-range read), and `0xe3` is a write failure (out of range, or a short or failed host write), and that the emulator keeps running.
    *   `README.md` FDD list says the same in its own style (the `0xf3` line returns READY or WRITEERROR, READERROR is for reads only, WRITEERROR is no longer "not used").
    *   Design decision E17 records D1/D2: purpose, rationale (G7, #60, E16 precedent), usage (which conditions give `0xe3`, `0xe2` stays read-only, sticky until the next command, bdos/bcOS need no change because they compare with ready only), and trade-offs (the status doesn't say which cause; `OSError` only).
    *   `docs/CHANGELOG.md` is not edited (owned by the changelog workflow).
*   **Tests expected**: none (docs only). No test may parse doc text (owner rule).
*   **Tests to modify**: None

### T3 — bdos: a failed data-sector write stops the write and fclose returns `BDIO_FILE_WRITEERR` (`0xf4`)

*   **Goal**: an FDD failure while writing a file's data sectors is never ignored and never leaks as a raw FDD status. The write stops at the failed sector, fclose of that handle returns `BDIO_FILE_WRITEERR` (`0xf4`), and `cp`/`format` print `error: F4 write error` (D7–D10).
*   **Depends on**: `T1` (the emulator must report a failed write as a status for the behaviour to be observable).
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdio.b` (`bdio_fbin_internal`, the buffered write path that reads `BDIO_VAR_DISCFULL`, `bdio_fclose`, where the stop byte is reset when a file is opened for writing); `src/bdos/bdioh.h` / `bdioh.b` (result code list and comment block, `bdio_printexecres`); `src/bdos/cp.b`, `src/bdos/format.b` (fclose result after the copy loop); `docs/05-bdos.md` (result code table: `0xf4` row, the `0xf4`–`0xfc` "free" row; the bdio call table note that calls `0x00`/`0x01` return the FDD status, a separate domain from bdio results; the disc-full text, which now has a sibling); `docs/specs/memory/design-decisions.md` (G7 usage: add that FDD statuses are a separate domain and are mapped, never passed on as bdio results; E17 from T2 may link it). Test harness: `src/tests/e2e_harness.py` and existing bdos e2e modules (`src/tests/test_e2e_bdos*.py`), `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   A failed data-sector write (FDD status not ready after the write) in sector or buffered mode: that sector is not counted, the handle's write stops (later writes return 0), and the stop byte holds `BDIO_FILE_WRITEERR`. A disc-full stop still stores `BDIO_FILE_DISC_FULL`, and the first stop wins.
    *   `bdio_fclose` returns the stored stop code (`0xf3` or `0xf4`) after a successful catalog update. Its other results are unchanged (`0xef` on a catalog write failure, `0xe6` on a catalog read failure, the handle on success).
    *   `BDIO_FILE_WRITEERR` `0xf4` is defined in the bdio header(s) and the code-list comment, and has the message `write error` in `bdio_printexecres`. `docs/05-bdos.md`'s table lists it and the free row becomes `0xf5`–`0xfc`, `0xfe`.
    *   `cp` and `format`'s copy print any fclose error with `bdio_printexecres`. Disc-full output is byte-identical to today (existing goldens unchanged).
    *   `docs/05-bdos.md` says that calls `0x00`/`0x01` return the FDD status (`0xe1`–`0xe3` are FDD codes there, not bdio results), and G7 records D7.
    *   The whole build still fits: `./buildos && ./buildtools && ./buildapps && ./makedisc` succeeds (bdos `#codelimit`, every program's heap assert), and no committed golden or smoke transcript changes.
*   **Tests expected**: an e2e scenario (area `bdos`, registered in `src/tests/e2e_areas.py`, not in `HAPPY`) where the emulator's host write fails partway through a file copy. For example, a harness/environment hook makes `write_bytes` fail for sectors at or beyond a chosen track, or the FDD write path is made to fail by another test-only means that does not change shipped behaviour. It boots the built `os.bdd` copy, runs `cp` of a multi-sector file, and checks that the session shows `F4 write error`, that the emulator keeps running (a later command still works), and that the shell is usable. If the harness cannot inject a host write failure without a production change, add the smallest test-only seam in the harness/environment (not in `FloppyDriveV1`'s shipped behaviour), and say so in the summary. Unit tests for the new header constant are not needed (no tests pinning doc text or counts). Tests stay silent (G11).
*   **Tests to modify**:
    *   `src/tests/test_bdioh_codes.py :: test_retired_and_free_values_are_not_used` — asserts that no code lies in `0xf4..0xfe`. D8 assigns `0xf4`, so the free range it checks becomes `0xf5..0xfe`. The retired-`0xe5` check stays. *(A3)*
    *   `src/tests/test_bdioh_disc_full.py :: test_header_comment_lists_disc_full_and_free_range` — requires the header comment to say `0xf4..0xfe free`. With D8, the comment names `0xf4` as write error and the free range starts at `0xf5`, so the expected text follows. The disc-full part stays. *(A3)*
    *   `src/tests/e2e_harness.py` (`run_session`) — the seam that T3's Tests expected asks for: optional `launcher` and `extra_env` parameters, additive and backward-compatible. Every existing caller keeps today's behaviour, and no existing assertion changes. *(A3)*
*   **Amended in**: `A3` (Tests to modify only; the T3 code already in the tree stays and is completed, not redone)

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — all green, no new expected failures.
*   **Dev-loop e2e**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
*   **Full suite before the PR** (finalize only): `python3 run_tests.py < /dev/null`. It builds the pipeline and boots bcOS and `os.bdd` through every e2e area (`ls`, `cat`, `cp`, `format`, `rm`, TextEd saves), which exercises real disk writes through bdio. The goldens and the smoke transcript must not change (D5), and the tree must stay clean.
*   **bdos (A2)**: the new e2e scenario passes, and the full suite leaves every existing golden unchanged.
*   **Observable behaviour**: in a unit-level FDD session, a short or failing host write and an out-of-range write read back `0xe3` from port `0x08`, with no exception. A good write afterwards reads back `0x10`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low-stakes and fixed by Decision Lock; no correctness impact on consumers (§2.4) |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 depends on T1 only for wording |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | no toggle, no infra |

**Self-review note**: the main risk is the ABI warning in the issue. I verified that bdio's `bdio_checkstate` and every write caller (`format.b`, `rm.b`, fclose, fcreate, delete/setattr) only compare the status with ready, and that bcOS never writes, so `0xe3` follows `0xe2`'s path. The shared `check()` is used by reads too: the implementer must keep `0xe2` for reads and keep the "no disk prompt before the range check" order. Catch only `OSError`, so real bugs still surface.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | test-conflict: `test_write_with_out_of_range_sector_reports_read_failure` asserts `0xe2` for an out-of-range write | accepted. D2 deliberately makes an out-of-range write `0xe3`, and the plan missed this test when it built the allowlist. | T1 Tests to modify: test added |
| A1 | test-conflict: `test_command_valued_track_or_sector_is_data_and_out_of_range` asserts `0xe2` for the `CMD_WRITESECT` cases | accepted. Same reason (D2). Only the write cases' expected status changes. | T1 Tests to modify: test added |
| A2 | missing-task (owner): an FDD write failure must not leak as a raw status / be ignored in bdos (`0xe3` FDD vs `0xe3` bdio "reading not allowed") | accepted, owner request. Verified that catalog writes are already mapped (`0xef`/`0xec`/`0xf0`). The real gap is that `bdio_fbin_internal` ignores data-sector write failures. | §1 scope, D5 note, new D7–D10, Follow-ups rewritten (read-path leak left as follow-up), new T3, §5 |
| A3 | test-conflict: `test_retired_and_free_values_are_not_used` pins `0xf4..0xfe` as unused | accepted. D8 deliberately assigns `0xf4`. | T3 Tests to modify: test added |
| A3 | test-conflict: `test_header_comment_lists_disc_full_and_free_range` pins the comment `0xf4..0xfe free` | accepted. D8 / T3 DoD change that comment. | T3 Tests to modify: test added |
| A3 | test-conflict: `e2e_harness.py` `run_session` gets an optional `launcher`/`extra_env` seam | accepted. T3 asks for a harness seam to inject host write failures, and the change is additive. | T3 Tests to modify: harness added |
