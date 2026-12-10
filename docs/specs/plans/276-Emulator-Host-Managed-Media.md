# Emulator: host-managed media (`Environment.media_prompts`, insert/eject) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

---

## 1. Problem Statement

*   **Context**: The floppy drive (`FloppyDriveV1.check`) asks the host for an image name with `get_string('Disk X name:')` whenever the active drive has no name, and the tape recorder (`TapeRecorder.set_state` for `TAPE4READ`/`TAPE4WRITE`) asks `Type name of the tape to read/write: `. This is the console's way of choosing a medium. The web console (#6, design `docs/analysis/09-web-console.md` §3.2, roadmap `docs/analysis/10-web-console-roadmap.md` step 3) must never prompt: the page inserts and ejects media itself.
*   **Goal**: one switch on the environment, `media_prompts`, decides who chooses media. `True` (class default, the console) keeps today's prompts byte for byte. `False` makes both devices use only what the host inserted, through new `insert`/`eject` methods; an empty drive / deck gives the existing failure states.
*   **In scope**: `Environment.media_prompts`; `FloppyDriveV1.insert/eject`; `TapeRecorder.insert/eject`; unit tests in `src/bc64/tests/test_devices.py`; decision record E18; `docs/01-emulator.md`.
*   **Out of scope**: `bc64_web.py` / `WebEnvironment` / `WebMachine` (#277); any change to `bc64.py` options, `ScriptedEnvironment` (both stay on `media_prompts = True`), bcOS, bdos.

### 1.1 Technical Summary

*   **Touched modules**: `src/bc64/bc64_env.py` (class attribute), `src/bc64/bc64_io.py` (floppy + tape), `src/bc64/tests/test_devices.py` (new tests only), docs.
*   **New patterns / abstractions**: a host-side API on two devices (`insert`/`eject`) and an environment switch read by the devices.
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: with `media_prompts = False` no device ever calls `get_string`; an empty drive answers `0xe2`/`0xe3`, a missing cassette gives the tape `ERROR` state; inserted media are read and written exactly as prompted ones are today.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Module | Owner |
| :--- | :--- |
| `src/bc64` emulator | bcichonski |

```mermaid
flowchart LR
  Host[host front end: console / later web page] -- insert/eject --> FDD[FloppyDriveV1]
  Host -- insert/eject --> TR[TapeRecorder]
  FDD -- media_prompts? --> Env[Environment]
  TR -- media_prompts? --> Env
  Env -- get_string only when media_prompts --> Console[(console input)]
```

```mermaid
sequenceDiagram
  participant H as Host
  participant F as FloppyDriveV1
  participant C as CPU (bdos)
  H->>F: insert('A', 'os.bdd')
  C->>F: READSECT t,s
  F->>F: check(): name set -> open image, read sector
  H->>F: insert('A', 'work.bdd') (swap)
  F->>F: close old handle, name = work.bdd
  C->>F: READSECT t,s
  F->>F: opens work.bdd, reads sector
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| AC 4 "the full `run_tests.py` passes" | issue AC 4 | owner rule 2026-12-09 (no full suite in /grind) | the run may not execute the full suite | run `--group unit` + `--group e2e --changed origin/master --tier quick`; flag the deviation in the PR (Decision D-7) |
| Software `EJECT` (`0xf4`) with host-managed media | doc 09 §3.2 (silent on it) | bdos `exit` calls `eject()` (`src/bdos/bdos.b`, `bdosa.basm` metacall 0x2d) | clearing the name leaves a web drive empty after every `exit` | Decision D-3 (amended A1, owner): eject empties the drive in both modes; the web console's handling is #289 |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_env.py` — `Environment` | host layer; gets the class attribute `media_prompts = True`. `ScriptedEnvironment` inherits it unchanged. | Change |
| `src/bc64/bc64_io.py` — `FloppyDriveV1` (`check`, `eject_disk`, `CMD_EJECT` branch, `fileA_*`/`fileB_*`) | prompt site for discs | Change: `insert`, `eject`, no-prompt branch |
| `src/bc64/bc64_io.py` — `TapeRecorder` (`set_state` TAPE4READ/TAPE4WRITE, `close`, `enter_end_of_tape`) | prompt site for tapes | Change: `insert`, `eject`, no-prompt branch |
| `src/bc64/tests/test_devices.py` | device unit tests; helpers `ScriptedEnvironment` (records prompts), `FloppyDriveTests`, `TapeRecorderTests` | Add tests only |
| `docs/specs/memory/design-decisions.md` | decision log; last emulator id is **E17** | New **E18** |
| `docs/01-emulator.md` — "Prompts in headless mode", "Tape files", I/O devices (FDD command table row `0xf4` eject, tape section) | reference page | Change |

### 2.4 Key Algorithms & Behaviour

**Switch.** Devices read `self.env.media_prompts` at the moment they would prompt. `True`: today's code path, unchanged. `False`: never call `get_string`.

**Floppy.**
*   `insert(drive, path)`: `drive` is `'A'` or `'B'` (anything else → `ValueError`, a host programming error, not a machine status). Close that drive's open handle (if any), set its name to `path` (`None` = empty drive), handle `None`. The path is used as given: no `.bdd` is appended (the host names a real file). Works in either mode (in prompt mode an inserted name simply means no prompt is needed).
*   `eject(drive)` ≡ `insert(drive, None)`.
*   `check` with no name: `media_prompts` → prompt as today; otherwise return `failure_state` (`STATE_READ_FAILURE` 0xe2 on read, `STATE_WRITE_FAILURE` 0xe3 on write) with no file touched. The range checks keep running first, as today.
*   With a name, behaviour is today's: open on first access (create a zeroed image if the file does not exist), reuse the handle afterwards. A swap therefore makes the next access open the new image.
*   Software `CMD_EJECT` (0xf4): prompt mode unchanged (close + clear the name, next access prompts). Host mode: the same as prompt mode — close the handle and **clear the name** (Decision D-3, A1): the drive is empty, so the next access gives 0xe2/0xe3 with no prompt.

**Tape.**
*   `insert(path)`: the cassette in the deck (`None` = no cassette); `eject()` ≡ `insert(None)`. The path is used as given (no `.btap` appended), opened through the environment's file calls.
*   `set_state(TAPE4READ/TAPE4WRITE)` from `READY`: prompt mode unchanged. Host mode: no cassette → the existing error path (`intstate`/state = `ERROR`, as a failed open gives today); a cassette → open it for read / write (write truncates, as the prompt path does) and continue exactly as the prompt path does after its open.
*   Swapping or ejecting while a file is open: close the file. If the recorder was moving (`MOVE`) or had a file open for a transfer, enter end-of-tape (`enter_end_of_tape`, E16: sticky `0x88` until the ready command). Ejecting / inserting while `READY` with nothing open only changes the cassette.
*   `close()` must tolerate "no open file" (the ready command after an eject-induced end-of-tape must not call `close_file(None)`).
*   A write through an inserted cassette produces the same bytes as the same bit sequence written through the prompt path with `--tape-dir` (one byte 0/1 per bit).

---

## 3. Key Decisions & Assumptions

*   **D-1 (switch location)**: `media_prompts` is a class attribute of `Environment`, default `True`, read by the devices at prompt time. Per doc 09 §3.2 and the issue scope; `WebEnvironment` (#277) overrides it.
*   **D-2 (paths as given)**: `insert` uses the path verbatim — no `.bdd`/`.btap` suffix, no `--tape-dir` resolution beyond what the environment's file calls already do. Suffixing is a console-prompt convenience.
*   **D-3 (software EJECT empties the drive in both modes; amended in A1 by the owner)**: `CMD_EJECT` closes the handle and clears the drive's name whatever `media_prompts` says, so in host mode the drive is empty afterwards (0xe2/0xe3, no prompt). bdos `exit` issues it, so a web drive is empty after `exit`; how the web console reacts is a separate issue, #289 (owner, 2026-12-10). Prompt mode is unchanged (AC 1).
*   **D-4 (empty medium states)**: empty drive → existing 0xe2/0xe3; no cassette → existing `ERROR` path. No new status values (G7, E5).
*   **D-5 (eject while transferring)**: eject/swap with an open tape file closes it and enters end-of-tape (E16), whether moving or only armed; issue AC 3 requires it for "moving", the armed case is the conservative extension (a later MOVE would otherwise read from a closed file).
*   **D-6 (decision id)**: record as **E18** "Media are chosen by the host; `media_prompts` switches the console prompts". If master gains E18 before the PR, renumber.
*   **D-7 (AC 4 suite)**: per the owner rule (2026-12-09), verification runs unit + `--changed origin/master --tier quick`, not the full suite; flagged in the PR.
*   **D-8**: Size log skipped: estimated code-length change ≤ 2 % (estimate: 0 % — emulator Python only, no BC64 program changes).

### 3.1 Decision Lock

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Default | `Environment.media_prompts = True` | console unchanged | `bc64_env.py` |
| Empty drive (host mode) | 0xe2 read / 0xe3 write | existing states | `FloppyDriveV1.check` |
| No cassette (host mode) | tape `ERROR` path | existing state | `TapeRecorder.set_state` |
| Bad drive letter in `insert` | `ValueError` | host API misuse | `FloppyDriveV1.insert` |
| Decision id | E18 | next free E id on master | `design-decisions.md` |

### 3.2 Open Questions

None.

---

## 4. Task Breakdown

### T1 — `media_prompts` switch and insert/eject on floppy and tape (+ unit tests)
*   **Amended in**: A1
*   **Depends on**: —
*   **Complexity**: Medium
*   **Pointers**: `src/bc64/bc64_env.py` (`Environment`), `src/bc64/bc64_io.py` (`FloppyDriveV1`, `TapeRecorder`), `src/bc64/tests/test_devices.py`.
*   **Definition of Done**: §2.4 behaviour implemented; prompt mode byte-for-byte unchanged; no existing test edited; new tests pass; `python3 run_tests.py --group unit` passes.
*   **Test expectations** (unit, `test_devices.py`, new test classes/methods only; add imports on new lines):
    *   default `Environment.media_prompts` is `True`; prompt mode still prompts (covered by existing tests).
    *   floppy, host mode: empty drive read → 0xe2, write → 0xe3, and `get_string` never called; inserted disc is read and written; swap closes the old handle (handle object closed) and the next read returns the new image's bytes; `eject` then access → failure, no prompt; drives A/B independent; bad drive letter → `ValueError`; software `CMD_EJECT` in host mode empties the drive (insert, `CMD_EJECT`, then access → 0xe2/0xe3, no prompt) (A1).
    *   tape, host mode: inserted cassette written bit-for-bit identical to the same sequence written via the prompt path in a tape dir; inserted cassette read back; no cassette → `ERROR` and no prompt (read and write); eject while moving → end-of-tape status (0x88 per E16), sticky, ready command recovers without error; swap while moving likewise; insert in prompt mode does not suppress the tape prompt.
*   **Tests to modify**: None

### T2 — Decision E18 and emulator reference docs
*   **Amended in**: A1
*   **Depends on**: —
*   **Complexity**: Low
*   **Pointers**: `docs/specs/memory/design-decisions.md` (after E17, same format: Purpose / Rationale / Usage / Trade-offs), `docs/01-emulator.md` ("Prompts in headless mode", "Tape files", FDD command table row `0xf4`, tape section).
*   **Definition of Done**: E18 states: media are chosen by the host; `media_prompts` (default `True`, console) vs `False` (host inserts/ejects, no prompts); empty drive 0xe2/0xe3, no cassette `ERROR`; eject/swap while transferring → end-of-tape; software EJECT (`0xf4`) empties the drive in both modes (host mode: next access is the empty-drive failure, no prompt; the web console's reaction is #289); paths used as given. `docs/01-emulator.md` describes `insert`/`eject` and the switch and the `0xf4` row covers both modes. No other decisions edited.
*   **Test expectations**: none (docs only; no tests pinned to docs).
*   **Tests to modify**: None

---

## 5. Verification

*   `python3 run_tests.py --group unit` (includes `bc64/tests/test_devices.py`).
*   `python3 run_tests.py --group e2e --changed origin/master --tier quick` (emulator change; prompt mode must leave every e2e golden unchanged).
*   `test-guard.sh check` against the base: no existing test changed.

## 6. Fact-Integrity Checklist

| Check | Result |
| :--- | :--- |
| Every AC mapped to a task | Yes — AC1/2/3 → T1, AC4 → §5 (D-7), scope decision/docs → T2 |
| No `Assumption` without OQ | Yes — D-3 decided by the owner (A1); D-5 is a decision flagged to the owner, not blockers |
| Tests to modify searched | Yes — prompt-mode tests stay valid; none listed |
| Decision id checked against master | Yes — last is E17 |
| Code/pseudocode absent | Yes |

Self-review: no contradictions found between §2.4, §3 and §4.

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner: software eject empties the drive in host mode too; web handling → #289 | accepted (owner decision) | D-3 reversed; §2.2 conflict row, §2.4 floppy EJECT bullet; T1 test expectation and T2 DoD amended |
