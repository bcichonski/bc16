# Kernel Diet and Boot Loader Real Length Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions, and verified facts.
> It holds no implementation code. The implementation agent discovers the **how** against live code. See §4.

Story: [#45](https://github.com/bcichonski/bc16/issues/45). Builds on #37 (`ftool mkdisc`, D8), #166 (`format`, D18), #216 (buffers at `0x5c00`, D20), #301 (bc8186 kernel).

---

## 1. Problem Statement

*   **Context**:
    *   The boot loader always reads 160 sectors (linear `0x20..0xbf`) to `0x0f00..0x5eff`. That covers the file buffers (`0x5c00`) and the
        used-sector map (`0x5e00`). `BDOS.SYS` needs 109 sectors today (13,865 bytes, end `0x4529`).
    *   The issue's numbers are old. It quotes 18,466 bytes and an end at `0x5722`; #16, #33, #123 and #301 have since shrunk the kernel.
        The latest `code_size.csv` row (13,788) is 77 bytes behind the current build.
*   **Goal**: the loader reads exactly the sectors that hold `BDOS.SYS`, the memory map stays as it is, and the unused code that is left in the kernel goes.
*   **Owner's instruction (2026-12-28)**: "assert whats possible, probably patching sector count is the most feasible option but try others".
    The options were built and booted; the results are in §2.4.
*   **In scope**: `boot.basm`, `ftool mkdisc`, three small removals in bdio, tests, docs.
*   **Out of scope**:
    *   moving any address of the memory map;
    *   the catalogued length of `BDOS.SYS` (stays the 160-sector slot, D-3);
    *   size optimisation of code that is in use (D-6);
    *   changes in `format`, bcOS or the linkers.

### Facts taken from the AC and the comments

| # | Fact | Handling |
| :--- | :--- | :--- |
| AC 1 | bdos size before/after stated in the PR | Before 13,865 bytes, expected after 13,838. Taken from the built `bdos.prg`, no `--record` (D-7) |
| AC 2 | The loader reads exactly the sectors of `BDOS.SYS`; an emulator test counts the FDD reads; boot works | T1 and T2 |
| AC 3 | Memory map unchanged, new free space stated | Unchanged against master, where the buffers are at `0x5c00` since #216 (D-8). T4 states the free space |
| Proposal 3 | Assert that the bdos code ends below the file buffers | Already there: `#codelimit 0x5c00` in `bdos.b`, checked by the linker, and again by `scripts/check_memory_map.py`. Verified: with the limit lowered to `0x4500` the link fails with `image end 450e reaches #codelimit 4500`. No work |
| Constraint | The loader fits 128 bytes at `0x0e00` | 124 bytes + 4 signature bytes today: 0 free. The chosen option adds 0 bytes |

### 1.1 Technical Summary

*   **Touched components**: boot loader (`src/bdos/boot.basm`), disc builder (`src/ftool_mkdisc.py`), bdio (`src/bdos/bdiocat.b`, `src/bdos/bdiofile.b`), docs.
*   **New pattern**: `ftool mkdisc` writes the last sector to read into the boot sector of the image, because it is the one place that holds both files.
*   **Infrastructure changes**: `None`.
*   **End-state behaviour**: a disc built by `mkdisc`, or made from one by `format`, loads 109 sectors instead of 160 and boots as before.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos, `ftool`, e2e tests | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
    boot[boot.basm] -->|bc81asmc, btap2bin| bs[boot.sector<br/>last sector = 0xbf]
    bdos[bdos.b + bdio + libraries] -->|bc --obj, blink| prg[bdos.prg]
    bs --> mk[ftool mkdisc]
    prg --> mk
    mk -->|boot sector with the real last sector<br/>+ BDOS.SYS| disc[os, utils, bcc, basm, work<br/>and source discs]
    disc -->|format d: copies both| disc2[formatted system disc]
```

#### Flow diagram

```mermaid
sequenceDiagram
    participant ROM as bcOS
    participant L as Boot loader (0x0e00)
    participant F as FDD
    participant K as bdos (0x0f00)
    ROM->>F: read 0/0 to 0x0e00
    ROM->>L: jump
    loop linear sector 0x20 .. last sector stored in the loader
        L->>F: read sector to 0x0f00 + 128 * n
    end
    L->>K: jump to 0x0f00
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/boot.basm` | The loader. The operand of its `mov a, 0xbf` is the last linear sector to read | Change: name and assert the place, comment, version date. Same bytes |
| `src/ftool_mkdisc.py` | Builds every disc; knows the boot file and the size of the system file | Change |
| `src/bdos/bdiocat.b`, `src/bdos/bdiofile.b` | Hold the only unused code found (D-6) | Change |
| `src/bdos/bdioh.h` | Comments on the reserved range and on `0x0d90` | Change (comments only) |
| `src/bdos/format.b` | Copies the boot sector and the whole catalogued slot from the same source disc, so the pair stays consistent | Reference, no change |
| `src/tests/e2e_fail_write_launcher.py`, `src/tests/test_e2e_machine_profiles.py`, `src/tests/test_e2e_layout_shift.py` | Patterns: a test-only launcher, running a named profile, a changed manifest in a temp folder | Reference |
| `src/tests/e2e_areas.py` | Registration of the new e2e module | Change (added entries) |
| `src/tests/test_disc_layout_reserved.py` | Reads the loader's `0xbf` from the source text after the first `bd_dend` | Reference, must keep passing |
| `src/disc.bddmanifest`, `utils`, `bcc`, `basm` manifests | Comment "reads sectors 0x20..0xbf" | Change (comments only) |
| `docs/05-bdos.md`, `src/bdos/bdos.md`, `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/` | Describe the fixed read and the kernel's end | Change |

### 2.4 Key Algorithms & Behaviour

#### Options compared (built and measured, 2026-12-28)

Each option was built in a scratch copy of this branch, assembled with `--cpu bc8183` and booted on both machine profiles with every loader read recorded.
All loaders that were changed keep the two status checks, the `lding` and `err` messages and the halt. "Code" is out of 124 usable bytes (128 minus the signature).

| Option | Code (free) | Loader reads | Works on bc64 and bc64+ | A larger `BDOS.SYS` written raw over the slot (116 sectors) | Build steps and files touched |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Today: fixed 160 | 124 (0) | 160 | yes | boots | — |
| **A. `mkdisc` patches the last sector (chosen)** | **124 (0)**, code unchanged | **109** | yes | does **not** boot: reads 109 (see the rule below) | `mkdisc` only; 0 existing tests change |
| B. Count generated before the loader is assembled | 124 (0) | 109 (same bytes as A) | yes, same bytes | same as A | `buildos` order (kernel before loader) plus a generated header. `boot.basm` no longer assembles from a clean clone: 5 assembler tests and 1 layout test fail |
| C. Read the length from the catalog entry | first version 130 (does not fit); 124 (0) after tightening | 109 + 1 catalog sector | yes | does not boot: the catalog still has the old length | `mkdisc` must catalogue the real length. **Regression:** after `rm -f bdos.sys` the disc no longer boots, because `rm` moves the last entry into row 2; today and with A it still boots |
| D. Length byte in the head of `BDOS.SYS` | 114 (10) | 109 | yes | not tried; needs a new file that carries its length | the byte sits in the compiler's 8-byte entry head, so either `mkdisc` changes the kernel's bytes on the disc or both linkers (`blink.py` and BLINK) learn a special case |
| E. Read `__end` from the kernel's entry stub | 122 (2) | 109 | yes | **boots, reads 116** | loader rewritten, no tool change. The loader then depends on the operand bytes of one compiler-generated instruction |
| F. End marker | not built | at least one sector too many | — | — | cannot satisfy AC 2. A zero byte is no marker either: 12 of the 109 sectors start with `00`, one with `00 00` |

Also measured for A: 4,105 instead of 5,992 guest instructions in the loader, and a disc made with `format b:` from an A disc boots with 109 reads.

#### Rules of the chosen option

*   **Last sector** = `0x20` + (sectors of the system file) − 1, where sectors = file size divided by 128, rounded up. A file that fills the slot (160 sectors) gives `0xbf`.
*   **Where**: one byte, the operand of the loader's compare value, at offset `0x3d` of the boot sector. `boot.basm` keeps `0xbf` there, so the plain
    `boot.sector` still reads the whole slot.
*   **When**: `mkdisc` replaces the byte only when the boot file has the loader's instruction with the `0xbf` operand (`11 bf`) at offset `0x3c`. Any other
    boot file that passes today's checks is written unchanged.
*   **The planned entry carries the patched bytes**, so the plan of a disc and its image agree (`test_e2e_disc` compares them).
*   **The input file `boot.sector` is never modified.**
*   **Three guards against drift**, because an unrecognised loader is not an error:
    1.  an `.assert` in `boot.basm` fixes the address of the instruction, so a moved instruction fails the build (tried: `assertion failed: :bd_dend = 0x0e3c`);
    2.  a unit test assembles the real `boot.basm` and passes it through `mkdisc`;
    3.  the e2e test counts the reads on the built `os.bdd`.
*   **Raw replacement**: someone who writes a new `BDOS.SYS` over the slot with `ftool importsector` must also import `bdos/boot.sector` (whose `0xbf`
    loads the whole slot), or rebuild the disc with `mkdisc`. T4 documents this. No script or tool in the repo does a raw replacement.
*   **Buffers**: the kernel must end below `0x5c00`, so the loader can no longer write to the file buffers or the used-sector map. Today it stops at `0x457f`.

#### Kernel diet: what the map shows

The linker already drops every function that nothing reaches, so the map has no unused function. The rest is code in use. What was found and measured:

| Removal | Bytes |
| :--- | :--- |
| `bdio_new_fcat`: the write of `BDIO_VAR_FCAT_NEWENTRYADDR` (`0x0d90`); nothing in the repo reads it | −16 |
| An unused local in `bdio_getfree_fdesc_internal`, a needless copy of its result, and a result in `bdio_fclose` that is overwritten before use | −11 |
| **Total** | **13,865 → 13,838 (−27, −0.2 %)** |

The kernel then ends at `0x450e`, which leaves 5,874 bytes up to `0x5c00` (the B variable stack uses the start of that room). It still takes 109 sectors.
**There is little left to remove.** The largest items are all used: `main` 1,063 bytes, `bdio_fbin_internal` 823, `bdio_dispatch` 723, `strncmp` 519.

---

## 3. Key Decisions & Assumptions

*   **D-1 (option A)**: `ftool mkdisc` writes the last sector into the boot sector. It costs no loader bytes and no new loader code, and `mkdisc` is the only step
    that has the final boot file and kernel together. This is also what the owner expected.
    E is the runner-up: it alone survives a raw replacement, but it makes booting depend on how the compiler encodes the entry stub, which #301 changed days ago.
    An explicit number is preferred over a value read out of another program's instruction.
*   **D-2 (unrecognised boot file is copied unchanged)**: making it an error was tried. It breaks 92 of 154 `ftool` tests, whose synthetic boot sectors are
    legitimate input today. With the rule of §2.4 all 154 pass unedited, and the three guards cover the real loader.
*   **D-3 (catalog length stays 160)**: `BDOS.SYS` keeps its catalogued slot (D8). "The sectors of `BDOS.SYS`" in AC 2 means the sectors that hold its bytes, not the
    zero padding. A real length in the catalog is not needed by option A. It would also change the free-sector figure of `mkdisc`, which would count
    51 sectors that bdio never allocates.
*   **D-4 (loader source)**: the instruction gets the label `bd_dend`. The existing comment must lose that word, because `test_disc_layout_reserved` takes the text
    after its first occurrence. The version comment becomes `1.1.20261228` (G9). The signature `BD 05 01 01` does not change.
*   **D-5 (count test)**: the e2e test derives the expected reads from the size of the built `bdos.prg`. No fixed count.
*   **D-6 (diet limits)**: only the removals above. The define `BDIO_VAR_FCAT_NEWENTRYADDR` stays, with a comment that `0x0d90` is reserved and no longer written.
    `BDIO_VAR_LASTERROR` is also never read in the repo, but it is documented, so its write stays. Shrinking code in use, such as `strncmp`, affects every program and is a separate story.
*   **D-7**: size log skipped: estimated code-length change ≤ 2 % (estimate: −0.2 % for `BDOS.SYS`, 0 for the loader). The PR states the sizes from the built `bdos.prg`.
*   **D-8 (flag in the PR)**: AC 3 and the issue name `0x5d00` for the file buffers. Master has them at `0x5c00` since #216; "unchanged" is read against master.
*   **D-9**: a new design decision `D22` records option A, and D8's usage note points to it.
*   **Assumption**: the bc64 profile is covered by counting the loader's reads up to the jump. The current kernel is bc8186 code and stops there by design (G20, G23).
    Rationale: the loader is bc8183 code and has finished at that point.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Address of the instruction | `0x0e3c` (offset `0x3c`) | its place today | `boot.basm` `.assert`, `ftool_mkdisc.py` |
| Patched byte | offset `0x3d` | the operand | `ftool_mkdisc.py` |
| Value in the source | `0xbf` | the whole slot, safe default | `boot.basm` |
| Value on a disc | `0x20` + sectors − 1 | §2.4 | `ftool_mkdisc.py` |
| Unrecognised boot file | copied unchanged | D-2 | `ftool_mkdisc.py` |
| Catalogued length of `BDOS.SYS` | `max=` of the manifest (160) | D-3 | unchanged |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `mkdisc` writes the real last sector into the boot sector | — | `Medium` |
| `T2` | E2E test that counts the loader's reads | `T1` | `Medium` |
| `T3` | Remove the unused bdio code | — | `Low` |
| `T4` | Docs, manifest comments and decision D22 | `T1`, `T3` | `Low` |

### T1 — `mkdisc` writes the real last sector into the boot sector

*   **Goal**: every disc built by `ftool mkdisc` has a boot sector that reads exactly the sectors of its `BDOS.SYS`.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/boot.basm`, `src/ftool_mkdisc.py`, new `src/tests/test_ftool_mkdisc_boot.py`
*   **Definition of Done**:
    *   the rules of §2.4 and the values of §3.1 hold; the module's docstring describes the rule for `role=boot`;
    *   `boot.basm` names the instruction, asserts its address and explains that `mkdisc` replaces the operand (D-4). Its assembled 128 bytes are the same as before;
    *   lines of `boot.basm` stay at most 80 characters;
    *   all checks still run before anything is written, and the input files are not modified;
    *   after a build, the byte at offset `0x3d` of all five discs matches the size of `bdos/bdos.prg`.
*   **Tests expected**: unit, new module `test_ftool_mkdisc_boot`:
    *   the value for a system file of 1 byte, exactly 128 bytes, 129 bytes and the full 160 sectors;
    *   only that one byte differs from the input boot sector;
    *   a boot file without the instruction is copied unchanged;
    *   the planned boot entry equals the bytes in the image;
    *   the real `boot.basm`, assembled in the test for the bc8183, is recognised and patched (no build needed).
    *   Also run, unedited: `test_ftool`, `test_ftool_text`, `test_ftool_text_gap`, `test_ftool_mkdisc_text`, `test_disc_layout_reserved`, `test_source_line_rules`, and
        in `src/bc81asmc` the contract, listing and object tests.
*   **Tests to modify**: `None`

### T2 — E2E test that counts the loader's reads

*   **Goal**: a booted system proves AC 2.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: new `src/tests/test_e2e_boot_reads.py`, new test-only launcher `src/tests/e2e_fdd_reads_launcher.py`, `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   the launcher records each sector read (linear sector and memory address) to a file named by an environment variable; the shipped emulator is unchanged;
    *   the loader's reads are told apart from bdos's own by their memory address: at or above `0x0f00` and below user memory at `0x6000`;
    *   the module is registered in area `bdos` with a true `MODULE_USES` declaration. It is not in `HAPPY` (existing happy tests already boot);
    *   `test_module_uses_scan` and `test_areas` pass.
*   **Tests expected**: e2e:
    *   on `os.bdd` with bc64+: the loader reads the consecutive sectors from `0x20`, each once and in order, to consecutive addresses from `0x0f00`; the count is
        derived from the size of `bdos.prg`; the shell starts and `exit` prints `bye!`;
    *   the same reads on bc64, up to the point where the kernel stops (see the assumption in §3);
    *   on a disc built by `mkdisc` in a temp folder with a zero-padded, longer kernel: the count grows by the added sectors and the disc boots.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py` :: the area table and `MODULE_USES` — added entries for `test_e2e_boot_reads` only, no existing entry changes (AC 2)

### T3 — Remove the unused bdio code

*   **Goal**: the kernel loses the 27 bytes of §2.4 with no change in behaviour.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bdos/bdiocat.b`, `src/bdos/bdiofile.b`, `src/bdos/bdioh.h`
*   **Definition of Done**:
    *   exactly the removals of §2.4 are made; the function comment of `bdio_new_fcat` no longer names the variable;
    *   the partial last buffer is still written by `bdio_fclose`: only the unused result goes, not the call;
    *   in `bdioh.h`, `BDIO_VAR_FCAT_NEWENTRYADDR` keeps its value and gets the comment of D-6, and the comment on the BDOS range says that the range is reserved
        and `boot.basm` loads the used part. No define changes;
    *   `./bcl bdos/bdos` links and `bdos.prg` is about 13,838 bytes.
*   **Tests expected**: no new tests; behaviour is covered. Run `test_bdos_modules`, `test_bdos_headers`, `test_bdioh_codes`, `test_bdioh_disc_full`,
    `test_source_line_rules`, and the e2e modules `test_e2e_bdos`, `test_e2e_bdio_buffered`, `test_e2e_bdio_fdelete`, `test_e2e_alloc_gap`.
*   **Tests to modify**: `None`

### T4 — Docs, manifest comments and decision D22

*   **Goal**: the docs describe the new loading rule and the current numbers.
*   **Depends on**: `T1`, `T3`
*   **Complexity**: `Low`
*   **Pointers**: `docs/05-bdos.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/01-machine.md`, `docs/analysis/03-bcos-bdos.md`, `docs/analysis/08-roadmap.md`,
    `src/bdos/bdos.md`, `src/bdos/CLAUDE.md`, `src/disc.bddmanifest`, `src/utils.bddmanifest`, `src/bcc.bddmanifest`, `src/basm.bddmanifest`
*   **Definition of Done**:
    *   `docs/05-bdos.md`: the boot section, the reserved-range row, the `role=boot` and `role=system` rules, the raw-replacement rule at `importsector`, and the kernel's
        size, end address and free space in the memory map. The numbers come from the built `bdos.map`, not from this plan;
    *   the kernel's end address is also right in `src/bdos/bdos.md`, `docs/analysis/01-machine.md` and `docs/analysis/03-bcos-bdos.md`;
    *   new decision `D22` with the chosen option, the reasons and the rejected options of §2.4; D8 points to it; the loader's version date in G9 is updated;
    *   the #45 entries in `docs/analysis/03-bcos-bdos.md` and roadmap step 1.7 are marked done;
    *   the four manifest comments say that the loader reads the used part of the range. No manifest entry changes;
    *   `docs/CHANGELOG.md` is left to the pipeline.
*   **Tests expected**: none (no tests on docs). Run `test_disc_layout_reserved` and `test_disc_manifest_sources`, which read the manifests.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` without errors, then `python3 scripts/check_memory_map.py` reports OK.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `python3 src/tests/e2e_areas.py modules --paths <task pointers>`: the loader, bdio and `mkdisc` are used by every booting module, so 118 e2e modules are
        selected, plus the new one;
    *   (b) each task's own test modules, listed in §4;
    *   (c) one run for the delivery: `scripts/verify.sh` (unit + `--changed origin/master --tier quick`) with `--step-timeout 50`, because `e2e_areas.py` itself changes.
        No full run and no tier run per wave.
*   **Goldens**: none should change. A changed golden is a defect.
*   **Observable behaviour**: `os.bdd` boots to `A>` after 109 loader reads instead of 160, and a disc made by `format b:` boots too.
*   **PR body must state**:
    *   `BDOS.SYS` before and after (expected 13,865 → 13,838 bytes), its end address and the free space up to `0x5c00` (expected 5,874 bytes);
    *   that little is left to remove from the kernel (§2.4), and that the loader has 0 free bytes;
    *   the comparison table of §2.4, as the answer to the owner's comment;
    *   the deviations D-7 (no size log) and D-8 (`0x5c00`, not `0x5d00`), and D-3 (the catalog still shows 160);
    *   the raw-replacement rule, since writing a larger kernel with `importsector` alone worked before and no longer does.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; measurements are described in §2.4 |
| Identifier directionality / ordering / freshness meaning evidenced separately | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | One assumption, closed with its rationale in §3 (unattended run) |
| No unresolved Open Questions | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed | Yes | Option A was applied in a scratch copy: the 154 `ftool` and layout tests, the assembler's contract, listing and object tests, and 49 e2e tests of 7 modules passed unedited |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: Options A, C, D and E were assembled and booted. B was assembled and gives A's bytes, so it was not booted separately; F was rejected on the kernel's bytes and AC 2.
T1 and T3 were prototyped separately, plus one combined build that passed 31 e2e tests, but neither prototype is in the worktree. The new e2e module of T2 was not prototyped as a test;
its measurements come from a throwaway script. Take care with the word `bd_dend` in the comments of `boot.basm` (D-4), and keep the write call in `bdio_fclose` (T3).

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
