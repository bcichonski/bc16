# BC128: the Memory Bus Chip and the `bc128` Profile Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: The emulator has two machine profiles, `bc64` and `bc64+`. They differ only in the CPU; both have one flat 64 KB `bytearray`, which the CPU handlers bind directly for speed (#303). BC128 (roadmap phase 2, issue #305 is step 2.1) needs 128 KB behind the same 16-bit address space.
*   **Goal**: A third profile, `bc128`: the bc8186 CPU plus a memory bus chip that maps 8 banks of 16 KB into four 16 KB slots through two readable ports. The CPU, bcOS and bdos know nothing about it. With the chip at its reset mapping the machine behaves exactly like `bc64+`.
*   **In scope**: the chip, its two ports, the profile, floppy DMA and `--protect-rom` through the mapping, tests, docs, the port decision.
*   **Out of scope**: bdos in bank 7 and the common area (#306), programs for the 128 layout (#307), B library for data banks (#308), RAM disc (#309), a machine selector or a mapping display in the web console, dumping all banks to a file, the behaviour of unmapped ports on `bc64` / `bc64+`, the default profile (stays `bc64+`).

### Facts extracted from the issue

| # | Fact | Closed by |
| :--- | :--- | :--- |
| F1 | A chip between CPU and RAM; the CPU does not know it; floppy DMA goes through it | Issue, specification |
| F2 | 8 banks × 16 KB; slots at `0x0000`, `0x4000`, `0x8000`, `0xc000`; any bank in any slot; one bank may be in two slots at once | Issue, specification |
| F3 | Port X: high nibble = slot 0, low nibble = slot 1. Second port: slots 2 and 3. Both readable | Issue, specification |
| F4 | Nibble `F` keeps the slot; reset is `0x01` / `0x23`; a bank number beyond the fitted banks wraps | Issue, specification |
| F5 | Port numbers are decided in this story; the owner's own suggestion is `0x6`, and `0x4` for the second if the timer stays on `0x3` | Issue; port plan in `docs/analysis/01-machine.md` |
| F6 | Legacy boot unchanged; the chip stays at its reset mapping | Issue, specification |
| F7 (AC-1) | Unit tests: mapping, `F` keep, read-back, a bank in two slots, wrap, DMA into a mapped bank, reset values | T1, T2 |
| F8 (AC-2) | The legacy system disc boots and the bc64 e2e set passes on `bc128` | T3, T5, §5 |
| F9 (AC-3) | Port numbers recorded in the design decisions and `docs/01-emulator.md` | T4 |

### 1.1 Technical Summary

*   **Touched components**: the emulator package `src/bc64/` (`bc64_mem.py`, `bc64_io.py`, `bc64_machine.py`, one condition in `bc818x_cpu.py`), help text in `src/bc64.py`, tests, docs.
*   **New abstractions**: a banked memory bus (a kind of `MemBus`) and a small port device, used twice.
*   **Guest software**: none changes. No ROM, bdos, compiler or assembler change.
*   **End-state observable behaviour**: `bc64.py ROM --machine bc128` boots the current system disc with the same output, the same instruction count and the same `bc64.dmp` as `bc64+`; guest code can remap 16 KB slots with one `out`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| Emulator (`src/bc64/`) | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    CPU[bc8186 CPU handlers] -->|fetch, load, store: CPU address| WIN
    FDD[Floppy drive DMA] -->|CPU address| BUS
    HOST[ROM load, bc64.dmp, web prompt check, CPU window] -->|CPU address| BUS
    CPU -->|in / out 0x6, 0x4| IO[IOBus]
    IO --> P1[Chip port 0x6: slots 0 and 1]
    IO --> P2[Chip port 0x4: slots 2 and 3]
    P1 -->|new mapping| BUS
    P2 -->|new mapping| BUS
    subgraph BUS[Banked memory bus]
        WIN[64 KB window: what the CPU sees now]
        BANKS[(8 banks of 16 KB)]
        WIN <-->|slots copied on a mapping change| BANKS
    end
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant G as Guest code
    participant C as CPU (out handler)
    participant P as Chip port 0x6
    participant B as Banked bus
    G->>C: out port 0x6, 0xF5
    C->>P: write 0xF5
    P->>P: slot 0 keep, slot 1 = bank 5
    P->>B: mapping (0,5,2,3)
    B->>B: window contents back to banks, bank 5 into slot 1
    C->>B: fetch the next instruction byte (new mapping)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

**Source conflict log**

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Second port number | Issue: "port X + 1" | Issue, same section: "the second port `0x4`"; port plan: `0x7` is the serial port, `0x6` memory, `0x4` the second port | `X + 1` would be `0x7` | "X + 1" names the second port, not an arithmetic rule. Ports `0x6` and `0x4` (Decision 1) |
| E1 "one device class per peripheral, one fixed port each", with a class-level `DEFAULT_IO_PORT` | `design-decisions.md` | One chip with two ports | E1 has no form for a peripheral with two ports | An exception to E1, written down in E1 and E23 (T4): one chip class, two instances, each on its own fixed port, over one bus. Every port still has exactly one device object |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc64/bc64_mem.py` | `MemBus`: flat memory, bounds rule (E20), optional ROM protection. Home of the banked bus | Change (add; `MemBus` itself keeps its behaviour) |
| `src/bc64/bc818x_cpu.py`, `bind_memory` | Chooses direct `bytearray` access only for the exact type `MemBus` of 64 KB; everything else goes through slow adapters | Change: the banked bus also gets direct access. No handler changes |
| `src/bc64/bc64_io.py` | Devices and `IOBus`; the floppy DMA already uses the bus by CPU address | Change: add the chip's port device |
| `src/bc64/bc64_machine.py` | `MachineProfile`, `MACHINES`, wiring | Change: `bc128` profile, fitted banks as profile data |
| `src/bc64.py` | `--machine` choices come from `MACHINES`; the help text names the profiles | Change: help text |
| `src/bc64/bc64_web.py`, `src/bc64/bc64_marks.py` | Read memory by CPU address through the bus or the CPU's memory | Reference: work unchanged |
| `src/bc64/tests/` | Emulator unit tests | New modules; two existing tests modified (T2) |
| `scripts/tests/test_baseline.py` | Uses `bc128` as the unknown machine | One existing test modified (T2) |
| `src/tests/test_e2e_machine_profiles.py` | Boots profiles and compares output and dump; listed whole in `HAPPY` | Change: add `bc128` tests |
| `.github/workflows/tests.yml`, `scripts/tests/test_tests_workflow.py` | CI jobs and their structural test | Change (T5): nightly full e2e tier on `bc128` |
| `run_tests.py`, `scripts/measurements/baseline.py`, `basm_passes.py` | Take machine names from `MACHINES`; usage text lists two names | Change: usage text only |
| `docs/01-emulator.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/`, `README.md`, `src/bc64/CLAUDE.md` | Reference and decisions | Change (T4) |

### 2.4 Key Algorithms & Behaviour

**The window.** The banked bus keeps one 64 KB window that always holds what the CPU sees, and 8 stores of 16 KB. The CPU handlers bind the window object once, as they bind the flat memory today, and it is never replaced (E3 rule); only its contents change. So fetch, load and store cost the same as on `bc64+`, and the work is done when the mapping changes, which is rare.

**Mapping change.**
*   A port write is decoded into new banks for its two slots, from bits 7–4 and bits 3–0 of the value only. The register form of `out` can name PC and then hands the device a value wider than a byte; the bits above 7 are ignored, so they can neither hide an `F` in the high nibble nor change a bank number. `F` keeps a slot's bank. Any other nibble is taken modulo the number of fitted banks: `8`–`E` give banks `0`–`6` on the 8-bank machine.
*   Both slots of one write change together. A write that changes nothing does no work.
*   While a bank is in a slot, the window holds its live content and its store may be out of date. A change therefore first writes the live content back and then loads. This must hold for a swap in one write (`0x10`), for a bank that leaves one slot and later returns to another, and for a bank that becomes visible in a second slot while it stays in the first.
*   Contents of banks that are not mapped never change. Banks 4–7 are zero at start.

**A bank in two or more slots.** Every store through any of its slots is visible through all of them at once, from the next read or fetch, whoever stores: CPU stores, stack pushes, block copy, frame stores, DMA, host calls. Loads and fetches stay direct. Only while some bank is shared may a store take a slower path; without sharing a store costs what it costs on `bc64+` (Decision 3).

**Port read.** Returns the banks in effect, high nibble first: `0x01` and `0x23` at start. After a wrapped write it returns the wrapped numbers, so a read never contains `F` or a bank that is not fitted, and writing back a value that was read restores the mapping exactly.

**Switching the slot the code runs from.** The change takes effect inside the `out`. The `out` has already read its operand byte; the next instruction byte is fetched through the new mapping at the next CPU address. This follows from the present order of the `out` handler (device first, then the fetch) and is what #306 relies on: code that switches slot 0 must sit elsewhere, or both banks must agree at that address. It is documented and tested, not guarded.

**Stack and top byte.** The stack bounds stay CPU addresses `0x0000`–`0xffff`. The start-up `KIL` is written at CPU address `0xffff`, so it is the last byte of bank 3. With another bank in slot 3, `0xffff` holds that bank's byte. This is ordinary RAM behaviour and is documented.

**DMA.** The floppy addresses memory by CPU address, wraps at `0xffff` as today, and uses the mapping in force when the transfer runs (in the `out` that sends the sector number). A sector that crosses a slot border is split over the banks mapped there.

**ROM write protection (`--protect-rom`).** The protected bytes belong to the banks where the ROM was loaded (physical bytes, the reset mapping), not to CPU addresses. With bank 7 in slot 0, a write to `0x0100` is allowed; with bank 0 in slot 2, a write to `0x8100` is caught. The message names the CPU address, as today.

**Errors.** The bounds and value rules of E20 are unchanged, for shared banks too: a refused store changes neither copy.

**Host views.** `bc64.dmp` stays 65,536 bytes: the CPU's view at the halt. `inspect_cpu`, prompt detection, stop addresses and stack marks work on CPU addresses and need no change.

**Unmapped ports.** On `bc64` and `bc64+` ports `0x6` and `0x4` stay empty; accessing them ends in `KeyError` (a Python traceback) as before. So a program must not look for the chip by reading a port unless it knows that it runs on a machine with the chip. `docs/analysis/01-machine.md` says otherwise today and is corrected (T4).

---

## 3. Key Decisions & Assumptions

*   **Decision 1 — ports `0x6` (slots 0 and 1) and `0x4` (slots 2 and 3).** Both are free today (used: `0x0`–`0x3`, `0x5`, `0x8`). It is the pair the issue itself names, and it leaves `0x7` to the serial port. Consequence: the later tick counter goes on the clock port `0x3`, which the port plan already lists first.
*   **Decision 2 — the window with copies on a mapping change.** The alternative, a translation on every access, adds a Python call per fetch and undoes #303 for the new machine. Trial (throwaway copy of the tree): the `texted.b` compile (83,203,726 guest instructions) and the `BDOS.SYS` link (8,125,142) ran the same instruction counts on both profiles, 120.5 s and 12.7 s on `bc64+`, 101.6 s and 9.4 s on `bc128`. One run each on a machine with other load, so the times show only that there is no visible slowdown. A mapping change took about 16 µs in the trial's simplest form, roughly 20 guest instructions.
*   **Decision 3 — store mirroring only while a bank is shared.** The window is a `bytearray` subtype; while a bank is shared it switches in place to a sibling type of the same layout whose store also writes the other copies. The bound object stays the same, so handlers need no second table and the opt-in stack marks keep working. In the trial a store-heavy loop ran about 25 % slower while a bank was shared and at normal speed otherwise.
*   **Decision 4 — `bc64` and `bc64+` keep the plain `MemBus` and `bytearray`.** No new check on any of their paths; the only shared change is the bus-type condition in `bind_memory`, evaluated once per CPU. In the trial `cpu_digest.py --no-sessions --programs 8192` gave identical reports before and after.
*   **Decision 5 — number of banks is profile data.** `MachineProfile` says how many banks are fitted (none = flat 64 KB). The chip wraps with that number, so the rule can be tested with another count.
*   **Decision 6 — the default profile stays `bc64+`** and keeps the goldens. `bc128` sessions compare with them and never write them (the runner and the harness already refuse).
*   **Decision 7 — design decision id `E23`** ("The memory bus chip"), the next free emulator id (E22 is the last).
*   **Decision 8 — size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 %, no guest program changes).
*   **Decision 9 — how "the bc64 e2e set passes on `bc128`" is covered.** Three layers:
    1. before the PR, one quick-tier run on `bc128` (every non-slow e2e module whole, happy ids of the slow ones). The full tier is not run locally, by the owner's rule against full suites (#299 set the same limit for `bc64+`, D-6);
    2. on every PR, the `bc128` boot tests of T3: their module is in `HAPPY` whole. On a push to master they run when the emulator area is selected, which includes this change; a docs-only push selects no area;
    3. nightly and on manual dispatch, the full e2e tier on `bc128`, every area (T5). This is what covers the slow modules, and it keeps covering them while #306–#309 change the machine.

    So the slow modules run on `bc128` for the first time in the first nightly or manual run after the merge. The PR must say that this part of AC-2 is open until that run is green. The cost is one more full e2e pass per night; pushes and PRs get no new job.
*   **Assumption 1 — a port reads the wrapped number.** The issue says only "readable" and "wraps". A read of the banks in effect is the reading under which save and restore works and a program can find out how many banks are fitted.
*   **Assumption 2 — "the legacy system disc" is the current `src/os.bdd`** (bcOS 1.3 and the current bdos in the legacy layout). There is no other layout yet, so this is what "legacy boot" can mean.
*   **Assumption 3 — `--protect-rom` follows the bank.** The option exists (#36) and must do something once slot 0 can hold another bank. Protecting CPU addresses would report every write of bdos in bank 7 (#306) and miss real ROM writes through another slot.

All three are closed with these rationales; none needs a stakeholder.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Port, slots 0 and 1 | `0x6` | Decision 1 | chip port device, `bc64_io.py` |
| Port, slots 2 and 3 | `0x4` | Decision 1 | chip port device, `bc64_io.py` |
| Bank size / slots | 16 KB (`0x4000`) / 4 | Issue | `bc64_mem.py` |
| Fitted banks | 8 | Issue | `bc128` entry of `MACHINES` |
| Reset values | `0x01` / `0x23` | Issue | banked bus |
| Keep nibble | `F` | Issue | chip port device |
| Nibbles `8`–`E` | modulo fitted banks | Issue | chip port device |
| CPU of `bc128` | bc8186 | Roadmap: "the same CPU with 128 KB" | `MACHINES` |
| `bc64.dmp` | 65,536 bytes, CPU view | Same dump as `bc64+` | `src/bc64.py`, unchanged |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | The banked memory bus and its direct CPU access | — | `High` |
| `T2` | The chip's two ports and the `bc128` profile | `T1` | `Medium` |
| `T3` | E2E: the legacy system on `bc128` | `T2` | `Medium` |
| `T4` | Docs and decision record | `T1`, `T2`, `T3`, `T5` | `Medium` |
| `T5` | Nightly full e2e tier on `bc128` | `T2` | `Medium` |

### T1 — The banked memory bus and its direct CPU access

*   **Goal**: A bus with 8 banks, four slots and a mapping operation that behaves as §2.4 says, and that the CPU handlers use as directly as the flat memory.
*   **Depends on**: `—`
*   **Complexity**: `High` (memory core; silent corruption if the write-back or sharing rule is wrong).
*   **Pointers**: `src/bc64/bc64_mem.py`, `src/bc64/bc818x_cpu.py` (`bind_memory` only), `scripts/measurements/cpu_digest.py` (run, not changed).
*   **Definition of Done**:
    *   The banked bus offers the whole `MemBus` interface by CPU address, a mapping change for all four slots, the current mapping, and a way for tests to read a bank's true content whether it is mapped or not.
    *   The reset mapping is banks 0–3 in slots 0–3; all rules of §2.4 "Mapping change", "A bank in two or more slots", "ROM write protection" and "Errors" hold.
    *   The window object is the same object for the life of the bus. The CPU binds it directly: no adapter for loads and fetches, none for stores unless ROM protection is on.
    *   `MemBus`, `bc64` and `bc64+` are unchanged: `cpu_digest.py --no-sessions` gives the same report for this tree and for `origin/master` (two roots, same options).
    *   No instruction handler is edited.
*   **Tests expected**: new unit module `src/bc64/tests/test_banked_membus.py`:
    *   reset mapping; each bank reachable in each slot; content kept across unmapping and remapping; a swap of two slots in one change; a bank moving between slots;
    *   a bank in two, three and four slots: a store through each slot is seen in the others; sharing starts with live content and ends without loss;
    *   the CPU itself on this bus: stores by `mov`, `psh`, `cal`, a frame store, `cpl` and `fil` into a shared bank, and a fetch from the other slot of a byte just stored; a stack that crosses a slot border;
    *   refused addresses and values as on `MemBus`, also with a shared bank;
    *   ROM protection in both modes following the bank, for a CPU store and a direct bus write;
    *   the CPU uses the window directly (a run never calls the bus's `read_byte`), as the existing direct-memory tests check for `MemBus`.
*   **Tests to modify**: `None`

### T2 — The chip's two ports and the `bc128` profile

*   **Goal**: `--machine bc128` builds a machine whose mapping guest code reads and changes through ports `0x6` and `0x4`.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_io.py`, `src/bc64/bc64_machine.py`, `src/bc64.py` (help text), `src/bc64/tests/test_machine_profiles.py`, `scripts/tests/test_baseline.py`, usage text in `scripts/measurements/baseline.py` and `scripts/measurements/basm_passes.py`.
*   **Definition of Done**:
    *   `MACHINES` has `bc128`: bc8186, 8 banks. The default stays `bc64+`. `bc64` and `bc64+` get the plain bus and no chip ports.
    *   Port writes and reads follow §2.4 and §3.1, including `F`, wrap, read-back and values wider than a byte.
    *   The floppy works through the mapping without an edit to its DMA code.
    *   `--machine bc128`, `Bc64(..., machine='bc128')` and `WebMachine(..., machine='bc128')` work; the help and usage texts name the profile.
*   **Tests expected**: new unit module `src/bc64/tests/test_memory_bus_chip.py`:
    *   reset values on both ports; mapping by port; `F` on one and on both nibbles; read-back; save and restore of a mapping; wrap of `8`–`E` and wrap with another number of fitted banks;
    *   a register-form `out` of PC with PC above `0xff`: only the low 8 bits count, and an `F` in bits 7–4 still keeps its slot;
    *   a guest program that maps a bank with `out`, stores, remaps and reads back; a guest program that switches the slot it runs from and continues in the new bank;
    *   DMA read and write with a non-reset mapping, into a bank in two slots, and across a slot border;
    *   ports `0x6` and `0x4` stay empty on `bc64` and `bc64+`;
    *   the start-up `KIL` is in bank 3; a small ROM gives the same output and dump as on `bc64+`;
    *   the web machine runs with `bc128`, and its CPU snapshot decodes from the mapped bank.
    *   Own modules: `test_memory_bus_chip`, `test_machine_profiles`, `test_banked_membus`, `scripts/tests/test_baseline.py`.
*   **Tests to modify** (each uses `bc128` as its example of an unknown machine; replace the name with one that stays unknown, for example `bc65`, and keep the assertion):
    *   `src/bc64/tests/test_machine_profiles.py` :: `ProfileTests.test_unknown_profile_is_rejected` — `bc128` is now a profile (issue goal, Decision 5)
    *   `src/bc64/tests/test_machine_profiles.py` :: `CliTests.test_bad_name_is_a_usage_error` — same reason
    *   `scripts/tests/test_baseline.py` :: `ArgumentTests.test_unknown_machine_is_a_usage_error` — same reason; the script takes its choices from `MACHINES`

    Not affected: `scripts/tests/test_make_release.py` uses `bc128` as an unknown *release generation* of `make_release.py`, which does not read `MACHINES`; it stays as it is and must keep passing.

### T3 — E2E: the legacy system on `bc128`

*   **Goal**: A booted `bc128` machine is shown to equal `bc64+` on the current system disc, in every PR.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_machine_profiles.py`, `src/tests/e2e_areas.py` (`MODULE_USES`, only if the new tests use more than the module declares), `run_tests.py` (usage text of `--machine`).
*   **Definition of Done**:
    *   The module boots `os.bdd` with the smoke session on `bc64+` and `bc128`: printer output and `bc64.dmp` are identical and the session reaches its end.
    *   The same for a monitor session without a floppy.
    *   One legacy boot session, run on both profiles with the same discs, keys and instruction limit, executes the same number of instructions (`instructions_executed` of the machine) and ends in a halt, not at the limit. The two counts are compared with each other; no number is pinned.
    *   No golden and no existing test changes. The module's docstring tells what is compared.
    *   The usage text of `run_tests.py --machine` names `bc128`.
*   **Tests expected**: new e2e tests in the module above, which `HAPPY` lists whole, so PR CI runs them. Own modules: `test_e2e_machine_profiles` (`run_tests.py --group e2e --module test_e2e_machine_profiles --no-build`), `test_machine_profile_option`, `test_module_uses_scan`.
*   **Tests to modify**: `None`

### T4 — Docs and decision record

*   **Goal**: The chip, its ports and the profile are documented where the next stories (#306–#309) look for them.
*   **Depends on**: `T1`, `T2`, `T3`, `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/01-emulator.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/01-machine.md`, `docs/analysis/02-emulator.md`, `docs/analysis/08-roadmap.md`, `docs/analysis/README.md`, `README.md`, `CLAUDE.md`, `src/bc64/CLAUDE.md`.
*   **Definition of Done**:
    *   `docs/01-emulator.md`: the profile table and the `--machine` row; a section for the chip among the I/O devices with the two port numbers, the nibbles, `F`, wrap, read-back, reset values; the Memory section with banks and slots, a shared bank, the slot the code runs from, `KIL` in bank 3, DMA, ROM protection by bank, and what `bc64.dmp` holds; the binding note in Performance; one short measured comparison of `bc64+` and `bc128` with its load average.
    *   `design-decisions.md`: a new `E23` with port numbers, the window, sharing, read-back and the ROM rule, and their trade-offs. E1's list of free ports loses `0x4` and `0x6`, and E1 names the chip as its exception: one peripheral class with two instances on two fixed ports. The CI paragraph of G13 names the nightly `bc128` job. G20's statement that memory and devices are the same on all profiles is corrected.
    *   `docs/analysis/01-machine.md`: the port table says `0x6` and `0x4` instead of `X` and `X + 1`. The claim that a program finds the chip by reading its second port is corrected: on `bc64` and `bc64+` that read hits an empty port and ends the emulator with `KeyError`, so probing is unsafe there. `docs/01-emulator.md` says the same in the chip's section.
    *   `docs/analysis/`: the "open" remarks about the port numbers are closed, the port plan gives `0x4` to the chip and the tick counter to `0x3`, and step 2.1 of the roadmap is marked as this story's delivery (PR number added when known).
    *   `README.md` and both `CLAUDE.md` files name the third profile where they list profiles, ports or memory, and the nightly `bc128` job where they describe CI. `docs/CHANGELOG.md` is not edited (it has its own step after the merge).
*   **Tests expected**: none. No test may read or pin docs text (owner rule). Check links and anchors by eye.
*   **Tests to modify**: `None`

### T5 — Nightly full e2e tier on `bc128`

*   **Goal**: CI runs the whole e2e set on `bc128` every night and on manual dispatch (AC-2, Decision 9).
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `.github/workflows/tests.yml` (jobs `e2e-areas` and `e2e`), `scripts/tests/test_tests_workflow.py`.
*   **Definition of Done**:
    *   On `schedule` and `workflow_dispatch` only, every e2e area also runs in full with `--machine bc128`, one job per area, after `unit`, with the same timeout and no fail-fast. A red `bc128` job is visible by name and does not stop the `bc64+` jobs.
    *   Pull requests and pushes to master run exactly the jobs and commands they run today.
    *   The `bc128` jobs have no golden regeneration step (the runner refuses it off the default profile) and keep the clean-tree and `cpudebug.log` guards.
*   **Tests expected**: new structural tests in `scripts/tests/test_tests_workflow.py`: the `bc128` run exists, is a full-tier run per area, runs only on the two events, and regenerates no golden; the default run has no `--machine`. Own module: `tests.test_tests_workflow` (from `scripts/`). The workflow itself cannot run before the merge.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `scripts/verify.sh --repo . --scope build` (the pipeline and a syntax check of the Python files).
*   **While developing**: each task runs only its own modules, listed under `Tests expected`.
*   **Impacted run, once, in Step 3b**: `scripts/verify.sh --repo .`, that is `run_tests.py --group unit`, then `run_tests.py --group e2e --changed origin/master --tier quick`, on the default profile.
*   **AC-2 run, once, in Step 3b after the impacted run** (`verify.sh` has no machine option): `python3 run_tests.py --group e2e --no-build --tier quick --machine bc128 < /dev/null`. In the trial it took 1 min 49 s on 12 cores and all 269 tests passed; the happy tier took 27 s. Repeat it after rework only if T1 or T2 changed.
*   **Never locally**: the full suite or a full tier, on any profile.
*   **CI**: the PR runs the unit group (with the new modules) and the happy tier, which contains the `bc128` boot tests. Pushes to master run the selected areas on `bc64+`, with the `bc128` boot tests in the emulator area. Nightly and manual runs add the full tier on `bc128` (T5).
*   **After the merge**: AC-2 is complete when the first nightly or manual run is green on `bc128`.
*   **Impacted test scope**: `e2e_areas.py modules --paths <task pointers>` selects every e2e module, because all of them run on the emulator core; the quick tier bounds the run.
*   **Unchanged machines**: `cpu_digest.py --no-sessions` reports for `origin/master` and this tree are identical.
*   **Observable behaviour**: `printf 'ls\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a <copy of os.bdd> --machine bc128` prints the same as without `--machine`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Unattended run: the three assumptions are closed with a rationale in §3 |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | A chain by nature: bus, ports, then boot tests and CI in parallel, then docs |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: The design was tried on a throwaway copy of the tree. There the unit group failed in exactly the three tests listed in T2, the happy and quick e2e tiers passed on `bc128`, and small checks of sharing, wrap, the switch of the running slot and ROM protection by bank gave the results in §2.4. Not tried: DMA into a shared bank or across a slot border, and Python versions other than 3.14 (CI and the web console both use 3.14; the in-place type switch of Decision 3 relies on both types having the same layout). Take extra care with the write-back order when a bank is already visible in another slot, and with a refused store into a shared bank. The slow e2e modules were not run on `bc128`; the nightly job of T5 is their first run, which the PR must say.

Plan review (codex): 6 accepted, 0 rejected

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
