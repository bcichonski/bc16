# Tape: Reading Past the End of the Tape Raises TypeError — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `TapeRecorder.read_byte` (the moving-read path: every `IN` on port 0x2 while the motor runs in read mode) and `TapeRecorder.read_bit` (the bit handshake: an `OUT` data bit while open for read) both call `ord(self.env.read_byte(handle))`. At the end of the `.btap` file the host returns `b""`, and `ord(b"")` raises `TypeError`, which escapes the CPU loop and ends the emulator with a traceback. Two unit tests pin this today (`test_end_of_tape_raises_type_error_today`, `test_end_of_tape_in_bit_handshake_raises_type_error_today`), and the e2e tape round trip (`test_tape_round_trip`) is an `expectedFailure` because of it.
*   **Goal**: the end of the tape is a device status (G7: errors are returned as status codes, never raised). Software sees it on port 0x2, and bcOS's `l` stops the load with a message and returns to the prompt instead of crashing the emulator.
*   **In scope**: emulator tape device (both read paths), its unit tests, the e2e tape tests (round trip + one new end-of-tape scenario), and the docs (`docs/01-emulator.md` protocol/status tables and Known failures, `docs/04-bcos.md` tape notes, the design-decision record, and the stale #62 mentions in the docs).
*   **Out of scope**: any bcOS (ROM) change. See D2 and the finding F1 (the `l <addr>` header misread), which is a separate bcOS bug, filed as #239 and not fixed here.

### 1.1 Technical Summary

*   **Touched projects**: emulator (`src/bc64/bc64_io.py`), emulator unit tests (`src/bc64/tests/test_devices.py`), e2e (`src/tests/test_e2e_bcos.py`, maybe `src/tests/e2e_harness.py`, `src/bc64/testdata/e2e/`), docs.
*   **New patterns / abstractions**: none. The recorder gets an end-of-tape condition inside its existing state machine (E5).
*   **Infrastructure changes**: none. No ROM, bdos, disc or program change. No code-size change.
*   **End-state observable behaviour**: `w 2000`/`s 2000 0005 hello.txt`/`l 3000`/`p 3000 0005` in the monitor prints `3000 hello` and the session goes on, with no Python traceback. A load from a tape that ends before its header's length prints `load error bad data`, and the prompt comes back.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Component | Owner |
| :--- | :--- |
| Emulator tape device (`TapeRecorder`, port 0x2) | repo owner |
| bcOS tape routines (`tape_read8`, `tape_read_blk`, `exec_load`) | repo owner (read only here) |

```mermaid
flowchart LR
  bcOS["bcOS l command\n(exec_load → tape_read_blk → tape_read8)"] -- "IN port 0x2 (8× per byte)" --> TR["TapeRecorder\nbc64_io.py"]
  TR -- "env.read_byte(handle)" --> Env["Environment / ScriptedEnvironment\n(host .btap file)"]
```

```mermaid
sequenceDiagram
  participant L as bcOS tape_read8
  participant T as TapeRecorder
  participant F as .btap file
  L->>T: IN (moving, read)
  T->>F: read 1 byte
  F-->>T: b"" (end of file)
  T-->>L: status: TAPE4READ | ERROR, MOVE cleared, TX/DX cleared
  Note over L: 8th IN: (status & 0xa0) != 0xa0 → a ≠ 0
  L-->>L: tape_read_blk returns error → "load error bad data" → OUT 0x12 (ready, closes file)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_io.py` — `TapeRecorder.read_byte`, `read_bit`, `set_state` | The two read paths that hit `ord(b"")`; `set_state(READY)` closes the file only when the internal state is `MOVE`. | Change |
| `src/bc64/tests/test_devices.py` — tape tests | The two pinned `*_type_error_today` tests; the other tape tests stay as they are. | Change (2 listed tests) + add |
| `src/tests/test_e2e_bcos.py` — `test_tape_round_trip` (expectedFailure), `test_exec_run_exe_and_save` (comment mentions #62) | The e2e consumers of the fix. | Change (listed) + add a test |
| `src/tests/e2e_harness.py` — `run_session(tape_dir=…, inspect=…)` | Makes the temp tape dir; has no way yet to put a prepared `.btap` in it before the run. | Maybe extend (additive) |
| `src/tests/e2e_areas.py` | Maps e2e modules to areas; `test_e2e_bcos` is already `bcos`. | Reference (no `HAPPY` entry for the new edge-case test) |
| `src/bc81asmc/bcOS/bcos.basm` — `tape_read8`, `tape_read_blk`, `exec_load` | The consumer. `tape_read8` checks `(status & 0xa0) == 0xa0` (read + moving) on its 8th `IN`; `tape_read_blk` stops on a non-zero `a`; `exec_load` prints `load error bad data` and sends `0x12` (ready). The `ERROR` bit `0x08` is not checked anywhere in bcOS. | Reference only (no change, D2) |
| `docs/01-emulator.md` — "Port 0x2: cassette tape recorder", "Known failures" | Protocol and status tables; the known-failure entry for #62. | Change |
| `docs/04-bcos.md` — "Tape file format" | Says how `l` reacts; its preamble line reads `00 FF 00 FF`, while `s` writes `FF 00 FF 00` (spike, F2). | Change |
| `docs/specs/memory/design-decisions.md` — Emulator section | Next free id is `E16`. | Add E16 |
| `src/bc64/CLAUDE.md`, `docs/analysis/08-self-hosted-roadmap.md` | Mention the tape round trip as the known failure / "still fails on #62". | Change the stale sentences |

### 2.4 Key Algorithms & Behaviour

**End of tape (both read paths).** When the recorder tries to read the next bit and the host returns no byte:
*   the status keeps `TAPE4READ` (0x80) set and sets `ERROR` (0x08);
*   `MOVE` (0x20) is cleared: the motor stops at the end of the tape;
*   `TX` (0x02) and `DX` (0x01) are cleared: no bit is available, and a bit read after the end is 0;
*   the condition is sticky: every later `IN` returns the same status and does **not** read the file again, and no exception is raised;
*   the file stays open until software sends the ready command (`0x12`), which closes it and returns the recorder to `READY` with `ERROR` cleared, exactly as a ready command does after a normal read. After that a new `TAPE4READ` must work normally (opens a new file).

**Why this works with today's bcOS (no ROM change).** `tape_read8` reads 8 bits with 8 `IN`s and then tests the last status for `read + moving` (`0xa0`). If the tape ends inside or before a byte, the remaining `IN`s return 0 bits, and the 8th status lacks `MOVE`, so `tape_read8` returns `a ≠ 0`. `tape_read_blk` passes that up, `exec_load` prints `load error bad preamble` (if the tape ends inside the 24-byte header) or `load error bad data` (inside the data), and `exec_load_ret` sends `0x12`, which closes the file. A byte whose 8th status still has `MOVE` was read whole, so no partial byte is ever reported as good.

**Bit handshake path** (`OUT` with only `TX`/data bits while open for read, not moving; `read_bit`): at the end of the file it sets `ERROR`, clears `DX`, and raises nothing. bcOS doesn't use this path; it is covered by unit tests only.

**Write path**: unchanged.

---

## 3. Key Decisions & Assumptions

*   **D1 — End of tape = `ERROR` set and `MOVE` cleared, no new status bit.** The issue allows "`ERROR`, or a new end-of-tape bit". Reusing `ERROR` keeps the status table as it is (bit `0x04` stays free). Clearing `MOVE` is what bcOS already reacts to, and it matches a real recorder (the motor stops at the end of the tape).
*   **D2 — No bcOS change.** bcOS reacts correctly to D1 as it is: the load stops with its existing message and the recorder is reset to ready (see §2.4). A ROM change would move the bcOS end address in the boot banner and churn every e2e golden, for no gain.
*   **D3 — The end-of-tape state is sticky until the ready command.** Later reads must neither touch the file nor raise. Only `0x12` (ready) leaves the state, and it closes the file, so `l` cannot leak a file handle.
*   **D4 — Record the rule as design decision `E16`** in `docs/specs/memory/design-decisions.md` (Emulator section). It applies G7 (status codes, never raise) to the tape and refers to E5.
*   **D5 — Pinned tests.** The two `*_type_error_today` tests assert today's crash. The issue says to change them to assert the correct behaviour (listed in T1 `Tests to modify`). `test_tape_round_trip` loses its `expectedFailure` decorator, as `docs/01-emulator.md` "Known failures" asks once the fix lands (listed in T2).
*   **D6 — Size log skipped: estimated code-length change ≤ 2 % (estimate: 0 %).** No B or asm program, ROM or disc changes. Only Python emulator code changes.
*   **D7 — New e2e scenario for the end of the tape.** The round trip only reaches the end of the tape through finding F1, so it would stop covering this once F1 is fixed. A dedicated scenario boots the monitor with a prepared tape whose data ends before its header's length, runs `l` (no address), and checks `load error bad data`, the prompt coming back and a following command working. It is an edge case, so it is not added to `HAPPY`. If the harness can't put a prepared `.btap` in the tape dir yet, extend `run_session` additively (no change to existing callers).

**Findings** (from the spike on master `f3c5e3c`, not fixed here):
*   **F1 — `l <addr>` reads the tape's saved address as the length.** `s 2000 0005 hello.txt` writes the header `FF 00 FF 00 BC 05 20 00 00 05 00 "hello.txt" 00…` (verified by decoding the `.btap`). `l 3000` prints `load 3000 for 2000` (no name), so it takes the address field as the length and the name from the wrong offset. In `exec_load`, the user-address path (`exec_l_addrset`) does not skip the 2-byte saved-address field, which `exec_l_addrget` does. That is why the round trip reads past the end of the tape. With this story the round trip completes the 5 data bytes and then stops with `load error bad data` (instead of crashing). This is a separate bcOS bug (a ROM change), filed as **#239** at the owner's request during this run.
*   **F2 — `docs/04-bcos.md` gives the preamble as `00 FF 00 FF`, but bcOS writes `FF 00 FF 00`.** Doc-only fix in T3 (verified by the same decode).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| End-of-tape status | `TAPE4READ` + `ERROR` set; `MOVE`, `TX`, `DX`, `READY` cleared → `0x88` | D1; bcOS checks `0xa0` | `TapeRecorder` |
| Leaving end of tape | only the ready command (`0x12`): closes the file, back to `READY` (`0x10`), `ERROR` cleared | D3 | `TapeRecorder.set_state` |
| New status bit | none (`0x04` stays unused) | D1 | docs/01-emulator.md |
| Design decision id | `E16` | next free id | design-decisions.md |

### 3.2 Open Questions

No open questions. Resolution attempts: the issue text allows either status bit (closed by D1); bcOS's reaction was checked against `tape_read8`/`exec_load` source and a headless spike (closed by D2).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Tape device reports the end of the tape as a status | — | `Medium` |
| `T2` | e2e: round trip no longer an expected failure; end-of-tape scenario | `T1` | `Medium` |
| `T3` | Docs and design decision E16 | `T1` | `Low` |

### T1 — Tape device reports the end of the tape as a status

*   **Goal**: neither tape read path raises at the end of the file. The recorder enters the end-of-tape state of §2.4/§3.1.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_io.py` (`TapeRecorder`); `src/bc64/tests/test_devices.py` (tape tests, `create_tape`/`make_tape_file` helpers); `bc64_env.Environment.read_byte` returns `b""` at EOF.
*   **Definition of Done**: moving read at EOF → status `0x88` (§3.1), no exception, file not read again on later `IN`s; handshake read at EOF → `ERROR` set, `DX` cleared, no exception; ready command after EOF closes the file, status back to `READY`, `ERROR` cleared, and a new read open works; the bits before the end are still delivered unchanged; the write path is unchanged; devices still use only `Environment` for host access (E2).
*   **Tests expected** (unit, `src/bc64/tests/test_devices.py`): the EOF status in the moving path (also when the end is reached mid-byte, i.e. a file whose length isn't a multiple of 8); stickiness (repeated `IN`s, no further file reads); recovery via the ready command (file closed, handle `None`, `READY`); EOF in the bit handshake; an empty tape file (EOF on the first read). Tests stay silent (G11).
*   **Tests to modify**:
    *   `src/bc64/tests/test_devices.py :: test_end_of_tape_raises_type_error_today` — pins the crash this story fixes. Rewrite it (rename allowed) to assert the end-of-tape status (issue "Test" section, D5).
    *   `src/bc64/tests/test_devices.py :: test_end_of_tape_in_bit_handshake_raises_type_error_today` — same, for the handshake path (issue "Test" section, D5).

### T2 — e2e: round trip no longer an expected failure; end-of-tape scenario

*   **Goal**: the booted system proves the fix: the monitor's tape round trip completes without a crash, and a short tape makes `l` print its error and return to the prompt.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Amended in**: `A1`
*   **Pointers**: `src/tests/test_e2e_bcos.py`, `src/tests/e2e_harness.py` (`run_session`, `tape_dir`, `inspect`), `src/bc64/testdata/e2e/bcos_tape.in.txt`, `src/tests/e2e_areas.py`, `docs/01-emulator.md` "Adding a scenario". The bcOS tape header format is in `docs/04-bcos.md` "Tape file format" (byte order per F2: `FF 00 FF 00 BC 05`, then addr, len, `00`, name padded to 12 bytes), one `.btap` byte per bit, LSB first.
*   **Definition of Done**: `test_tape_round_trip` runs as a normal test and passes (its markers include `3000 hello`); its comment describes the remaining F1 behaviour (`load 3000 for 2000` then `load error bad data`) instead of the crash, naming #239. A new bcOS-area e2e test loads a prepared tape whose data is shorter than its header's length with `l` (no address), and asserts `load error bad data`, the prompt coming back, a command after it working, and a clean exit (no traceback). Golden or markers follow the module's existing practice; if a golden is committed, it was generated with `BC64_UPDATE_GOLDEN=1` and read. Any harness extension is additive. `test_exec_run_exe_and_save`'s comment no longer claims `l` crashes the emulator (comment only).
*   **Tests expected**: e2e (bcos area) as above; if the harness gains an option, a small harness self-test in `src/tests/test_e2e_harness.py` style. Not in `HAPPY`.
*   **Tests to modify**:
    *   `src/tests/test_e2e_bcos.py :: test_tape_round_trip` — remove `@unittest.expectedFailure` and refresh its comment (name #239 for the remaining `load 3000 for 2000` behaviour); the fix makes it pass, and `docs/01-emulator.md` "Known failures" says to remove the decorator then (D5). Its markers stay.
    *   `src/tests/test_e2e_bcos.py :: test_exec_run_exe_and_save` — comment only (the `#62` crash note is no longer true); no assertion or script change.
    *   `src/tests/e2e_harness.py :: run_session` — additive only (D7, A1): a new optional keyword argument that writes prepared `.btap` files into the tape dir before the run and implies a tape dir. Its signature line and the tape-dir condition change; existing parameters, defaults, callers and behaviour stay as they are. The harness has no other way to pre-populate the tape dir.

### T3 — Docs and design decision E16

*   **Goal**: the reference docs describe the end-of-tape status and no longer list #62 as a known failure.
*   **Depends on**: `T1`
*   **Complexity**: `Low`
*   **Pointers**: `docs/01-emulator.md` (port 0x2 section: status table + read text; "Known failures"); `docs/04-bcos.md` ("Tape file format": what `l` prints at the end of the tape; preamble byte order F2); `docs/specs/memory/design-decisions.md` (add `E16` after `E15`, format of E5); `src/bc64/CLAUDE.md` (the "known failure (tape round trip)" sentence); `docs/analysis/08-self-hosted-roadmap.md` (the "still fails on #62" mentions → past tense; the round trip's remaining `l <addr>` problem is #239).
*   **Definition of Done**: the port 0x2 docs state the end-of-tape status (`0x88`, motor stops, sticky until `0x12`) for both read paths; the "Known failures" section no longer lists the tape round trip (say there are none if none remain; check `grep -rn expectedFailure src scripts`); E16 recorded; F2 corrected; no remaining doc claims that reading past the tape end crashes the emulator (`grep -rn "#62" docs src` shows only historical/changelog mentions). No tests parse docs (owner rule).
*   **Tests expected**: none (docs only).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null` — green.
*   **e2e during development**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, plus `cd src && python3 -m unittest tests.test_e2e_bcos`.
*   **Full suite (finalize only)**: `python3 run_tests.py < /dev/null` — green, and the expected-failure count drops by one (the tape round trip).
*   **Observable behaviour**: from `src/`, `python3 bc64.py bc81asmc/bcOS/bcos_v1_2_0.b81 --no-floppy --tape-dir <tmp> --input bc64/testdata/e2e/bcos_tape.in.txt --output <tmp>/out.txt` exits 0 with no traceback; the output shows `load 3000 for 2000`, `load error bad data`, and `3000 hello`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | No assumptions; bcOS reaction verified from source + spike |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected (toggle / bicep) | N/A | |

**Self-review note**: The bcOS reaction is inferred from reading `tape_read8` (`and 0xa0 / sub 0xa0` on the 8th status) and confirmed by the spike crash location. T2 must actually boot it to prove it. Take care that the end-of-tape state is entered from `read_byte` without changing `intstate` in a way that stops `set_state(READY)` from closing the file. The round trip only completes because F1 makes `l 3000` read `0x2000` bytes; the new scenario is the stable proof of the end-of-tape path.

---

## 7. Amendment Log

| Amendment | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- |
| `A1` | T2 | test-conflict: list `src/tests/e2e_harness.py :: run_session` in T2 `Tests to modify` for an additive `tapes=` kwarg | **Accepted** — D7 already decides an additive `run_session` extension; test-guard protects the harness file, and the two touched lines (wrapped signature, tape-dir condition) are the extension itself, not a weakened assertion. No AC is weakened. | T2 `Tests to modify` += `src/tests/e2e_harness.py :: run_session` (additive); T2 `Amended in: A1` |
