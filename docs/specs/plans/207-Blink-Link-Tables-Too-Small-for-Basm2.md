# BLINK: Link Tables Too Small for Programs Bigger than BDOS.SYS (BASM2, BASM) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: BLINK (`src/bcc64/blink.b` + `blink.h`, #105, decision C19) keeps its link tables at fixed addresses
    `0xce00`–`0xfbff`, sized for a `BDOS.SYS` link. Larger programs stop with `blink: error: too many …`, so the toolchain
    cannot link itself on the BC64 (roadmap `docs/analysis/08-self-hosted-roadmap.md`, phase 3.1 step **48e**).
*   **Goal**: BLINK links BASM2 and BASM on the BC64, byte-identical to `blink.py`, with capacity left for the compiler passes
    (#106–#108, each planned at ≤ 30,640 B by C20).
*   **Owner direction (issue comment, 2026-12-05)**: "try to resolve using first 1. then 2. then 3. and only when absolutely not
    possible 4. For this time ban on using more than 80% entries is lifted, can be used up to 100%". So: (1) smaller code, then
    (2) denser tables, then (3) streaming, and (4) two programs only as a last resort; the 80 % fill cap of
    [bc16-blink-headroom] / C19 does not bind this story's measured links (they may fill a table up to 100 %).
*   **In scope**: BLINK's memory map and table capacities (`blink.h`, and `blink.b` wherever a limit or address is used); e2e
    identity tests for the BASM2 and BASM links; docs (06, C19, `src/bcc64/CLAUDE.md`).
*   **Out of scope**: options 3 (streaming) and 4 (two programs), not needed (D1); `blinka.basm`; #220 (linker-provided
    entries); word-sized section indices (the byte-index limit is recorded, D5); the roadmap status table (separate docs PRs).

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/blink.h` (memory map, capacities, `BL_V_*` addresses), `src/bcc64/blink.b` (only where a
    capacity or address is hard-coded), new e2e tests in `src/tests/`, `src/tests/e2e_areas.py`, docs.
*   **New patterns / abstractions**: none. Same fixed-address tables, moved down and re-sized.
*   **Infrastructure changes**: None.
*   **End-state observable behavior**: on the BC64, `blink basm2` and `blink basm` write `BASM2.PRG`/`BASM.PRG` equal to the
    host-built `build/asm/basm2.prg`/`basm.prg` and print the same report numbers as `blink.py`; `BDOS.SYS`, `cha`, two-module,
    HELLO and the error tests are unchanged.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| BLINK (`src/bcc64/blink.*`) | bcichonski |
| `blink.py` (oracle, unchanged) | bcichonski |
| e2e harness / areas (`src/tests/`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  buildasm["src/buildasm (host)"] -->|bc --obj, bc81asmc --obj| objs["build/asm/*.o + src/bdos/*.o + runtime.o"]
  objs -->|blink.py| oracle["build/asm/basm2.prg, basm.prg (oracle)"]
  objs -->|copied to disc B / on bcc.bdd A| bc64["BC64 emulator: BLINK.PRG"]
  bc64 -->|BASM2.PRG / BASM.PRG on B| test["e2e identity test"]
  oracle --> test
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant T as e2e test
  participant E as BC64 (bcc.bdd A, work disc B)
  participant L as BLINK
  T->>E: boot, "b:", "blink basm2"
  E->>L: run BLINK.PRG
  L->>L: pass 1 (tables), mark, layout, checks
  L->>E: pass 2 writes BASM2.PRG
  T->>T: compare BASM2.PRG with build/asm/basm2.prg and the report with blink.py
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/blink.h` | Memory map header comment, `#define`s of every table base/end/capacity and the fixed `BL_V_*` state addresses. | Change |
| `src/bcc64/blink.b` | `#heap` line; `blink_many` callers (`names`, `modules`, `references`, `relative jumps`, `labels`, `symbols`, `sections`); any byte-sized compare of a count against a capacity. | Change (small) |
| `src/blink.py` | Specification/oracle (G17). No capacity checks of its own. | Reference |
| `src/tests/test_e2e_bcc64_blink_bdos.py`, `test_e2e_bcc64_blink_link.py` (`link_on_bc64`, `check_identity`, `host_build`), `test_e2e_bcc64_blink.py` (`session`, `work_disc`) | The pattern for a slow BLINK identity test. | Reference |
| `src/tests/e2e_areas.py` | Areas (`bcc64`) and `SLOW` for the new modules. | Change |
| `src/tests/test_areas.py` | Pins `len(areas.SLOW) == 9`. | Change (listed in Tests to modify) |
| `src/bcc.bddmanifest` | What disc A provides (RUNTIME.O and the bdos library objects; no bcc64 library objects). | Reference |
| `docs/06-bcc64.md` (BLINK: sizes, memory map, "The BDOS.SYS link and the tables", emulator time, tests) | Reference doc to update. | Change |
| `docs/specs/memory/design-decisions.md` C19 | Records the table placement; update in place (as #214 did). | Change |
| `docs/05-bdos.md` (`blink` error table) | Points at 06 for sizes; check for stale numbers. | Reference / Change if stale |
| `src/bcc64/CLAUDE.md` | States "code must end below `#heap 0xcc00`". | Change |
| `docs/analysis/07-measurements/varaccess.py` | Reads the capacities from `blink.h` by `#define` name (`BL_MLEN`, `BL_MAXMOD`, `BL_SLEN`, `BL_MAXSEC`, `BL_SYMS`/`BL_SYMSEND`, `BL_LABS`/`BL_LABSEND`, `BL_REFS`/`BL_REFSEND`, `BL_NAMES`/`BL_NAMESEND`, `BL_N_NAME`). Those names must survive. | Reference |

### 2.4 Key Algorithms & Behaviour

**Measured needs (this run, 2026-12-05, master `c935213`, `blink.py` `link_layout` counts × the entry sizes of `blink.h`:
40 B/module, 10 B/section, 2 B/symbol, 3 B/label, 2 B/reference + 6 B/relative fix to another section, 8 B + name per name):**

| Link (image) | modules | sections | symbols | labels | refs + rel | names | table bytes |
|---|---|---|---|---|---|---|---|
| `BDOS.SYS` (19 KB) | 12 | 131 | 204 | 33 | 727 + 26 | 133 / 2,575 B | 6,482 |
| BLINK (20,026 B) | 13 | 145 | 221 | 68 | 992 + 26 | 147 / 2,745 B | 7,501 |
| BASM2 (22,074 B) | 16 | 169 | 289 (113 % of `BL_SYMS`) | 67 | 1,202 + 26 | 171 / 3,221 B | 8,890 |
| BASM (24,420 B) | 17 (100 %) | 195 (115 %) | 347 (136 %) | 80 | 1,388 + 26 (102 %) | 197 / 3,738 B (107 %) | 10,234 |

Today's six tables hold 10,464 B in total, but `BL_LABS` (1,200 B) is used at most 20 %, and four tables overflow for BASM.

**Where the room comes from (option 1, already paid):** BLINK's code shrank from 27,217 B (#105) to **20,026 B** (`__end` =
`0xae3a`) through the code-size steps #211–#214, but `#heap` is still `0xcc00`, so about **7.6 KB** below `#heap` is unused. The
B variable stack grows up from `__end`, so it needs only its high-water mark, not the whole gap. The tables move down into that
room.

**Rules the new map must keep:**
- The code ends below `#heap` (the build asserts it), with room for small future growth (D2).
- The B variable stack, from `__end` up to `BL_VARS`, has room for its measured high-water mark during the BASM link plus a
  margin (D2). The CPU stack keeps `0xfc00`–`0xfffe` and its low-water mark during the BASM link stays above `0xfc00`.
- Section, module and name-entry fields stay byte-indexed: section numbers `0x00`–`0xfd` (`0xfe` = `BL_ABSOLUTE`, `0xff` =
  `BL_NONE`), module numbers below `0xff` (`BL_LINKER`). The mark work stack (`BL_WORK`, one byte per section inside
  `BL_RBUF`) must hold `BL_MAXSEC` bytes.
- `BL_REFS` is still shared (references up, relative fixes down) and pass 2 still reuses its start as `BL_OBUF`
  (≥ `BL_BUFLEN`).
- All `BL_V_*` stay inside `BL_VARS` (fixed offsets from its base). Every address in `blink.h` is derived from the new base,
  with no table overlapping another (a host unit check of the header is welcome, see T1).
- A full table is still `too many <what>`, and nothing is written. The error texts don't change.
- The output bytes and report numbers don't change for any link (the tables are an implementation detail; `blink.py`
  is the oracle).

---

## 3. Key Decisions & Assumptions

*   **D1 — Approach, in the owner's order:** (1) **smaller code**: the code room that #211–#214 freed (7.2 KB) is claimed for the
    tables by lowering `#heap` and the table base. No `blinka.basm` and no further code cuts are needed for the AC. (2) **denser
    tables**: rebalance the capacities to the measured needs, and shrink `BL_LABS` from 1,200 B, which is ≤ 20 % used by every
    measured link, to give the room to the overflowing tables. (3) streaming and (4) two programs are **not used**, because 1 + 2
    cover BASM with room to spare. The PR states this order.
*   **D2 — Memory map (target values; T1 may move a boundary by at most 0x100 B if a measured high-water mark needs it, and
    records the final numbers):** `#heap` `0xb400` (code room up to there: 21,504 B; today 20,026 B, so 1,478 B of growth); `BL_VARS`
    at `0xb600`. The variable stack therefore has `0xb600 − __end` (≥ 512 B + code slack). It must be ≥ 1.5 × the measured
    high-water mark of a BASM link, or `#heap`/`BL_VARS` move down. The fixed areas keep their sizes in the same order (`BL_VARS`
    128, `BL_HASH` 128, `BL_HDR`/`BL_OUT` 32, `BL_REC` 256, `BL_CODE` 256, `BL_RBUF` 512). The tables follow up to `BL_NAMESEND` =
    `0xfc00`.
*   **D3 — Capacities (Decision Lock below):** sized so that BASM fills no table above ~80 % and a compiler pass of 30,640 B
    (≈ 1.25 × BASM, by C20's budget) fits every table at ≤ 100 %, except the section limit (D5).
*   **D4 — The 80 % cap does not apply to the new tool links** (owner, this story). The BDOS.SYS link is far under 80 %
    after the change anyway, so the C21/#214 rule is still met for it.
*   **D5 — Byte indices kept.** At most 250 sections (structural maximum 254). A compiler pass with ≈ 1.25 × BASM's 195
    sections (≈ 244) still fits. Beyond that would need word section indices in names, labels, relative fixes and the work
    stack. This is recorded in docs/06 as the next limit, not built now.
*   **D6 — Tests:** two new slow e2e modules (one link per module, so they can run in parallel): `test_e2e_bcc64_blink_basm2`
    and `test_e2e_bcc64_blink_basm`, area `bcc64`, in `SLOW`, not `HAPPY`. Each one puts the program's own objects (those not
    on `bcc.bdd`) on disc B, runs `blink <name>` from B, and checks BOTH byte identity with `blink.py`'s `link.image` and the
    built `build/asm/<name>.prg`, and the report numbers (size, kept, dropped) through the existing `check_identity`.
*   **D7 — Decision record:** C19 is **updated in place** (as #214 did), no new decision id. This avoids id collisions with
    parallel runs.
*   **D8 — Size log skipped:** estimated code-length change ≤ 2 % (only `#define` values and at most a few compares change in
    BLINK; other programs unchanged). No `code_size.py --record`. If T1 changes BLINK's code by more than 2 % anyway, record it.
*   **D9 — Fill-report script:** a small reusable script `docs/analysis/07-measurements/blinkfill.py` prints the table fill
    (counts × entry sizes from `blink.h`, same method as above) for given link names. docs/06 cites it for "the largest link
    measured" (AC 3). It is a docs tool. No test pins its output ([no-tests-pinned-to-docs]).
*   **Assumption A1 (closed by measurement, not an OQ):** the B variable stack high-water mark of BLINK is a few hundred bytes
    (no recursion on the B stack: mark uses its own work stack). T1 measures it on the BASM link and adjusts D2 if needed.
    D2 already allows for this, so it isn't a blocker.
*   **Deviation note:** none from the AC. The AC's "e2e test (SLOW is fine)" is met with two SLOW modules.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `#heap` | `0xb400` (±0x100 per D2) | claims the room #211–#214 freed; ~1.4 KB of code growth left | `blink.b`, `blink.h` comment |
| `BL_VARS` (table base) | `0xb600` (±0x100 per D2) | variable stack above `__end` | `blink.h` |
| `BL_MAXMOD` × `BL_MLEN` | 32 × 40 = 1,280 B | BASM 17; a compiler pass ≈ 21 | `blink.h` |
| `BL_MAXSEC` × `BL_SLEN` | 250 × 10 = 2,500 B | BASM 195 (78 %); byte index max 254 (D5) | `blink.h` |
| `BL_SYMS` | 1,024 B (512 symbols) | BASM 694 B (68 %) | `blink.h` |
| `BL_LABS` | 600 B (200 labels) | max measured 80 labels (40 %), D1 option 2 | `blink.h` |
| `BL_REFS` | 4,608 B | BASM 2,932 B (64 %) | `blink.h` |
| `BL_NAMES` | the rest up to `0xfc00` (≈ 6,596 B at base `0xb600`) | BASM 3,738 B (57 %) | `blink.h` |
| `BL_HASH` | 64 chain heads (unchanged) | ≤ 250 names → short chains | `blink.h` |
| CPU stack | `0xfc00`–`0xfffe` (unchanged) | C2 | `blink.h` |
| Error texts | unchanged (`too many <what>`) | docs/05 table, error tests | `blink.b` |
| Fill cap for this story's links | up to 100 % (owner) | issue comment 2026-12-05 | docs/06, C19 |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Move and re-size BLINK's tables (memory map in `blink.h`, `#heap`) | — | `Medium` |
| `T2` | e2e: BLINK links BASM2 and BASM byte-identical to `blink.py` (two SLOW modules) | `T1` | `Medium` |
| `T3` | Docs: capacities, memory map, largest link, C19 update, fill script | `T1` | `Low` |

### T1 — Move and re-size BLINK's tables

*   **Goal**: BLINK's tables sit in the code room below the old `#heap`, with the D2/D3 capacities, so that BASM2 and BASM fit.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/blink.h` (all `BL_*` addresses, `BL_V_*`, header comment), `src/bcc64/blink.b` (`#heap`,
    `blink_many` call sites and the count compares next to them), `src/blink.py` (oracle), the measurement method in §2.4,
    `docs/analysis/07-measurements/varaccess.py` (`blink_capacities` must still parse the header).
*   **Definition of Done**:
    *   `blink.h` holds the new map per §3.1, every table contiguous and non-overlapping, `BL_NAMESEND` = `0xfc00`, all
        `BL_V_*` inside the new `BL_VARS`, and `BL_WORK` room ≥ `BL_MAXSEC`. The header comment states the new map, the
        capacities and the measured needs (BDOS.SYS, BLINK, BASM2, BASM).
    *   `#heap` lowered per D2. `./buildasm` passes (code below `#heap`).
    *   Every capacity check in `blink.b` uses the new limits. No count that can now exceed 255 is compared or stored as a
        byte unless it is capped below 255 (modules ≤ 32, sections ≤ 250 are fine; check symbols, labels, references, names,
        which are pointer- or word-based).
    *   Measured on the emulator during a BASM link: the B variable-stack high-water mark (`sys_stackhead`, address from
        `build/asm/blink.map`) and the CPU-stack low-water mark. Both fit the map with the D2 margin (otherwise adjust within
        D2). The numbers go into the header comment and the task notes for T3.
    *   On the BC64 (manual probe, scratch dir), `blink basm2` and `blink basm` produce images equal to `build/asm/basm2.prg`
        and `basm.prg`.
    *   `python3 docs/analysis/07-measurements/varaccess.py` still runs against the new header (report only).
*   **Tests expected**: existing BLINK e2e (`test_e2e_bcc64_blink`, `_link`, `_errors`, `_bdos`) green. Optionally a unit test
    that parses `blink.h` and checks that the tables don't overlap, end at `0xfc00`, and that `BL_V_*` lie inside `BL_VARS`
    (in `src/tests/`, unit suite). Must run before returning: `python3 run_tests.py --group unit < /dev/null`,
    `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, and `test_e2e_bcc64_blink_bdos`
    alone (slow, ~2–3 min). The quick tier skips that test, and it is the only one that catches a table regression on the
    BDOS.SYS link. The full suite is the orchestrator's job.
*   **Tests to modify**: None.

### T2 — e2e: BLINK links BASM2 and BASM

*   **Goal**: AC 1 as two slow e2e modules that prove byte identity on the BC64.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_bcc64_blink_bdos.py` (pattern), `test_e2e_bcc64_blink_link.py` (`link_on_bc64`,
    `check_identity`, `host_build`), `test_e2e_bcc64_blink.py` (`session`, `work_disc`, paths), `src/bcc.bddmanifest` (what A
    provides), `src/buildasm` (where the bcc64 objects are built: `build/asm/`), `src/tests/e2e_areas.py`.
*   **Definition of Done**:
    *   `src/tests/test_e2e_bcc64_blink_basm2.py`: disc B holds `BASM2.O` and the bcc64/library objects of that link that A
        lacks (from `build/asm/`: e.g. `BASM2A.O`, `BOFW.O`, `BASMI.O`; derive the list from `blink.py`'s module list minus
        A's manifest, not by hand), `blink basm2` from B. The image equals `blink.py`'s `link.image` (from the same objects)
        and `build/asm/basm2.prg`, sector count and RWX attributes as in `check_identity`, and the report (size, kept,
        dropped) matches.
    *   `src/tests/test_e2e_bcc64_blink_basm.py`: the same for BASM (`BASM.O`, `BASMA.O`, `RDR.O`, `PRE.O`, `BASMI.O`, …).
    *   Both registered in `e2e_areas.py` (area `bcc64`, in `SLOW`, not in `HAPPY`). The tests stay silent (G11) and leave no
        files in the tree.
    *   Each module runs in a few minutes on its own. Record the wall time for T3/docs.
*   **Tests expected**: the two new modules above; `python3 run_tests.py --group unit < /dev/null` green (areas unit tests).
*   **Tests to modify**:
    *   `src/tests/test_areas.py` :: the test asserting `len(areas.SLOW) == 9` — D6 adds two SLOW modules by design (9 → 11).
        Change the pinned count only.
    *   `src/tests/e2e_areas.py` (counted as a test file by test-guard) — register the two new modules (D6).

### T3 — Docs: capacities, memory map, largest link

*   **Goal**: AC 3. docs/06 records the new capacities and memory map and the largest link measured. C19 and the bcc64
    `CLAUDE.md` match.
*   **Depends on**: `T1` (final numbers; T2's timings when available. If T2 isn't done, leave the emulator-time row to the
    orchestrator.)
*   **Complexity**: `Low`
*   **Pointers**: `docs/06-bcc64.md` sections "Sizes against the design estimate", "Memory map (`blink.h`)", "The BDOS.SYS link
    and the tables", "Emulator time", "Tests"; `docs/specs/memory/design-decisions.md` C19 (update in place: table bullet,
    trade-offs code size 27,217 → current); `docs/05-bdos.md` (`blink` section and error table, only if a number is stale);
    `src/bcc64/CLAUDE.md` (`#heap` line); new `docs/analysis/07-measurements/blinkfill.py` (D9).
*   **Definition of Done**:
    *   docs/06 memory-map table = the `blink.h` map. A fill table per measured link (BDOS.SYS, BLINK, BASM2, BASM) with
        used/capacity/%. BASM named as the largest link measured. The owner's order (D1) and the byte-index section limit (D5)
        stated. The "80 %" text says it binds the BDOS.SYS link only, and that the tool links may use up to 100 % (owner,
        #207).
    *   C19 updated in place with a `#207` bullet, no new id.
    *   `blinkfill.py` prints the table for given link stems (default: `src/bdos/bdos`, `src/build/asm/blink`, `basm2`,
        `basm`). Its output equals the docs table.
    *   Only the BLINK texts change. No edits to unrelated decisions or sections.
*   **Tests expected**: none (docs). `python3 docs/analysis/07-measurements/blinkfill.py` runs after a build.
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc` — passes, and BLINK's code
    ends below the new `#heap`.
*   **Unit Tests**: `python3 run_tests.py --group unit < /dev/null` — green.
*   **e2e**: the dev loop runs `--group e2e --changed origin/master --tier quick`. Before the PR, the full
    `python3 run_tests.py < /dev/null`, which includes the SLOW `test_e2e_bcc64_blink_bdos` and the two new modules.
*   **Observable behaviour**: on the BC64, `blink basm2` and `blink basm` print `blink: BASM2 -> BASM2.PRG, …` /
    `blink: BASM -> BASM.PRG, …` with `blink.py`'s numbers, and the files equal the host builds. `blinkfill.py` shows every table
    of the BASM link ≤ ~80 %.
*   **Size**: skipped per D8.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal; measurements reproducible by `blink.py link_layout` (§2.4, D9) |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is closed by a measurement inside T1 with a bounded fallback (D2), not a stakeholder question |
| No unresolved Open Questions (for `FINAL`) | Yes | Approach chosen by the owner's issue comment |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2/T3 parallel after T1 (T3 docs-only) |
| Required infra reflected | N/A | |

**Self-review note**: The measured needs come from `blink.py` counts on this run's build. A parallel story that adds runtime
sections would change them a little, and the new capacities leave ≥ 20 % on every table for BASM. The uncertain number is
BLINK's B variable-stack high-water mark, so T1 measures it before fixing `BL_VARS`. Take care in T1 with byte-sized counts and
compares in `blink.b`, and with the derived `BL_V_*` addresses (all move). T2 must derive the object list for disc B from the
link, because the e2e area pins nothing by hand.

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
