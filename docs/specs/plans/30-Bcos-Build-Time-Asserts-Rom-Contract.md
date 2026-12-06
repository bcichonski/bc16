# bcOS: Build-Time Asserts for the ROM Contract Addresses Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: bcOS (`src/bc81asmc/bcOS/bcos.basm`) exposes a fixed binary contract: `os_metacall` at `0x0008`, `os_metatab` at `0x000c`, the bdos-owned table slot `0x37` at `0x007a` (bdos writes `bdio_call` there), `os_vartab` right after the table at `0x007c`, and an image that must end before the bdio variables at `0x0d80` (`bdioh.b`). These addresses are hard-coded in `boot.basm`, `bdosh.b`, `bdos.b` and `src/bc/bc_stdlib.py`. Nothing in the ROM build checks them; only #8's `bc81asmc_contract_tests.py` checks three of them, by **appending** asserts to the source in a test, so `./buildos` itself still accepts a broken ROM.
*   **Goal**: the ROM build (`bc81asmc bcos.basm`) fails with a clear message when any contract address moves or the image grows past `0x0d80`, while the emitted bytes stay identical.
*   **In scope**: the asserts and the new `os_bdiocall_slot` label in `bcos.basm`; tests that prove the committed source fails on the two AC scenarios; docs (`docs/04-bcos.md`, `src/bc81asmc/bcOS/CLAUDE.md`, G1/G2 in `design-decisions.md`).
*   **Out of scope**: winning back bytes (#31); moving any address; the bc64-hosted BASM (it never assembles `bcos.basm`); asserts in `boot.basm` and the compiler (already done by #8); `docs/CHANGELOG.md` (written by the changelog generator).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc81asmc/bcOS/bcos.basm` (source only), `src/bc81asmc/tests/` (new tests), docs.
*   **New patterns / abstractions**: none — uses the existing `.assert` directive (#8).
*   **Infrastructure changes**: None.
*   **End-state observable behavior**: `python3 bc81asmc/bc81asmc.py bc81asmc/bcOS/bcos.basm` prints `…: error: assertion failed: :os_metacall = 0x0008 (0x0009 = 0x0008)` (and similar) and produces no output when a contract address moves; the committed source builds a byte-identical `bcos.btap`/`bcos_v1_2_0.b81`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bcOS ROM (`bcos.basm`) | repo owner |
| bc81asmc `.assert` (#8) | repo owner (reference only) |

#### C2 diagram

```mermaid
flowchart LR
  bcos[bcos.basm + asserts] --> asm[bc81asmc]
  asm -->|all asserts hold| btap[bcos.btap -> bcos_v1_2_0.b81]
  asm -->|an assert fails| err[positioned error, no output]
  boot[boot.basm] -. calls 0x0008 / 0x000c .-> btap
  bdos[bdos.b / bdosh.b] -. writes slot 0x007a .-> btap
  rt[bc_stdlib.py runtime] -. calls 0x0008 .-> btap
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant Dev
  participant Asm as bc81asmc
  Dev->>Asm: assemble bcos.basm
  Asm->>Asm: pass 1+2, patch labels
  Asm->>Asm: evaluate .assert lines
  Asm-->>Dev: bcos.btap (unchanged bytes)
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| End of image | Issue: "image ends at `0x0d6b`" | Trial build listing: `user_mem` at `0x0d6a` (its `nop` byte is the last byte, so the image ends at `0x0d6b` exclusive) | Wording only; same layout | Docs may keep "about `0x0d6b`" / say `user_mem` ≈ `0x0d6a`; the assert uses `:user_mem` as the issue states. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcos.basm` | ROM source; `os_metatab` ends with the `.db 0x00, 0x00, 0x00` line that holds the last byte of slot `0x36` and the 2 bytes of slot `0x37`; `user_mem: nop` is the last code line | Change: split that line, add label `os_bdiocall_slot`, add the asserts. **CRLF file.** |
| `src/bc81asmc/tests/bc81asmc_contract_tests.py` | #8's contract tests; they append their own copy of three asserts (`BCOS_ASSERTS`) to the source | Reference; new tests go in a new class/file (see T1). Existing tests keep passing unchanged. |
| `src/bc81asmc/bc81asmc.py` (`evaluate_asserts`) | Evaluates asserts after patching; message format `assertion failed: <expr> (<values>)` | Reference only |
| `docs/04-bcos.md` | Memory-map table (`0x0008`, `0x000c`, `0x007a`, `~0x0d6b`) | Change: say these are asserted at build time |
| `src/bc81asmc/bcOS/CLAUDE.md` | Rules: slot `0x37`, fixed addresses, ~20 bytes headroom | Change: mention the asserts |
| `docs/specs/memory/design-decisions.md` G1, G2 | G2 says "bcOS's asserts follow once #30 lands" | Change: G1 and G2 point at the asserts |
| `CLAUDE.md` (repo root) | Cross-component contracts: "bcOS follows in #30" | Change: present tense, name the asserts |
| `docs/analysis/04-bcos.md` | Next step 1 describes this story | Optional: mark it done (#30) |

### 2.4 Key Algorithms & Behaviour

*   **Byte identity.** `.assert` and labels emit nothing. Splitting `.db 0x00, 0x00, 0x00` into `.db 0x00` followed by `os_bdiocall_slot: .db 0x00, 0x00` emits the same 3 bytes; the label lands on `0x007a` (verified by a trial build: listing shows `0x007a os_bdiocall_slot`, and `cmp` of the trial `.btap` against the base is identical).
*   **Asserts** (verified passing on the trial build):
    *   `:os_metacall = 0x0008`
    *   `:os_metatab = 0x000c`
    *   `:os_bdiocall_slot = 0x007a`
    *   `:os_vartab = 0x007c` (the optional table-length guard from the issue — adopted, see D2)
    *   `:user_mem <= 0x0d80`
*   **Failure**: a failed assert is a positioned diagnostic (`file:line:col: error: assertion failed: …`) and the assembler writes no `.btap`; verified on a trial with one extra byte in the table (`os_bdiocall_slot` and `os_vartab` asserts both fail).
*   **Placement**: asserts may sit anywhere (they are evaluated after patching). Place them as one block right after `user_mem: nop`, before the trailing memory-map comment, with a short `;` comment saying what they guard. **Blank lines are a syntax error in bc81asmc** — use `;` lines, not empty ones.

---

## 3. Key Decisions & Assumptions

*   **D1 — Asserts live in `bcos.basm`, not only in tests.** The AC asks the *ROM build* to fail, so `./buildos` must see them.
*   **D2 — Also assert `:os_vartab = 0x007c`.** The issue offers it as optional; it costs no bytes and stops a slot being added or dropped from the table by accident (slot `0x37` stays the last one before `os_vartab`).
*   **D3 — `:user_mem <= 0x0d80`, exactly as the issue states.** `user_mem` is where free RAM starts; its `nop` placeholder is not part of the contract. Using `<` instead would tighten the limit by one byte the issue does not ask for.
*   **D4 — Demonstrated failures are automated tests**, not a manual check in the PR. Tests run the **committed** `bcos.basm` unchanged except for the injected fault, *without* appending any extra asserts, so they prove the asserts are in the source. They pin no doc text (owner rule).
*   **D5 — #8's existing `TestBcosContract` stays as is.** It appends a duplicate copy of three asserts; duplicates are harmless (asserts carry no label) and the tests keep passing. Removing that duplication would mean changing an existing test without an AC reason.
*   **D6 — Size log skipped**: estimated code-length change ≤ 2 % (estimate: 0 bytes — no emitted byte changes).
*   **Assumption A1** (low stakes, no OQ): the AC phrase "growing the image past `0x0d80`" is demonstrated by padding before `user_mem` until it passes `0x0d80`, as #8's test already does.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| New label name | `os_bdiocall_slot` | Named by the issue | `bcos.basm`, `os_metatab` last line |
| Asserted addresses | `0x0008`, `0x000c`, `0x007a`, `0x007c`, `user_mem <= 0x0d80` | Issue + D2/D3 | `bcos.basm` after `user_mem` |
| ROM output | byte-identical to base | AC-1 | `bcos.btap`, `bcos_v1_2_0.b81` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Contract asserts and `os_bdiocall_slot` in `bcos.basm`, with failure tests | — | `Low` |
| `T2` | Docs: bcOS reference, bcOS CLAUDE.md, G1/G2 | `T1` | `Low` |

### T1 — Contract asserts and `os_bdiocall_slot` in `bcos.basm`, with failure tests

*   **Goal**: the ROM source carries the five asserts of §2.4 and the new label; the build still emits identical bytes, and a moved contract address fails the build.
*   **Depends on**: `—`.
*   **Complexity**: `Low`.
*   **Pointers**: `src/bc81asmc/bcOS/bcos.basm` (CRLF; keep CRLF), `src/bc81asmc/tests/bc81asmc_contract_tests.py` (helpers `read`, `insert_before_label`, `messages_of` show the pattern), `src/bc81asmc/bc81asmc.py` `evaluate_asserts`.
*   **Definition of Done**:
    *   `os_bdiocall_slot` labels table slot `0x37`; the five asserts are in `bcos.basm`.
    *   Assembling base and new `bcos.basm` gives byte-identical `bcos.btap`, and `ftool.py btap2bin` gives identical `.b81` (`cmp`).
    *   No other file under `src/` changes except tests.
*   **Tests expected** (unit, assembler area; tests stay silent per G11):
    *   the committed `bcos.basm`, with no appended asserts, assembles;
    *   one byte inserted before `os_metacall` → error mentioning `os_metacall` (from the in-source assert);
    *   one byte inserted inside `os_metatab` before slot `0x37` → errors mentioning `os_bdiocall_slot` and `os_vartab`;
    *   padding before `user_mem` past `0x0d80` → error mentioning `user_mem`;
    *   a failed build produces no output (the diagnostic is an `AssemblerError`).
*   **Tests to modify**: None.

### T2 — Docs: bcOS reference, bcOS CLAUDE.md, G1/G2

*   **Goal**: the docs say these addresses are asserted at build time and where.
*   **Depends on**: `T1`.
*   **Complexity**: `Low`.
*   **Pointers**: `docs/04-bcos.md` (memory-map table near `0x0008`/`0x000c`/`0x007a`/`user_mem`), `src/bc81asmc/bcOS/CLAUDE.md` (Rules), `docs/specs/memory/design-decisions.md` G1 (slot `0x37` reserved) and G2 ("bcOS's asserts follow once #30 lands"), root `CLAUDE.md` (Cross-component contracts → Memory map), optionally `docs/analysis/04-bcos.md` next step 1.
*   **Definition of Done**: root `CLAUDE.md` ("bcOS follows in #30") is updated to present tense; `docs/04-bcos.md` and `bcOS/CLAUDE.md` list the asserts (name `os_bdiocall_slot`) and say a moved address or an image past `0x0d80` fails the ROM build; G1 and G2 point at them (G2's "follow once #30 lands" becomes present tense). No doc claims a manual check is still needed.
*   **Tests expected**: none (no tests that parse docs — owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Byte identity**: assemble base (`origin/master`) and branch `bcos.basm`; `cmp` both `.btap` and the `btap2bin` `.b81`.
*   **Unit**: `python3 run_tests.py --group unit` — all green.
*   **e2e quick**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`.
*   **Full suite** once before the PR: `python3 run_tests.py < /dev/null`.
*   **Observable**: inserting a `nop` before `os_metacall` in a scratch copy makes `bc81asmc.py` print `assertion failed: :os_metacall = 0x0008 (0x0009 = 0x0008)`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 is low-stakes and follows #8's existing test; no correctness impact |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | |

**Self-review note**: The layout facts were verified with a trial patch (labels at `0x007a`/`0x007c`, `user_mem` at `0x0d6a`, identical `.btap`). The risky spots are mechanical: `bcos.basm` is CRLF, blank lines do not parse, and the `.db` split must keep exactly three zero bytes. #8's test-side asserts stay as they are on purpose (D5).
