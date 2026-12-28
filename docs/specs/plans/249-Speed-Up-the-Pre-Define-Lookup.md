# PRE: Speed Up the `#define` Lookup (BCC and BASM) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: PRE (`src/bcc64/pre.b`), the preprocessor shared by BCC (compiler pass 1) and BASM (assembler pass 1), looks every
    identifier of every line up in its `#define` table. `pre_lookup` walks the whole table in B code: about 239 guest instructions
    per entry. The corpus programs define about 160 names (137 of them in `bdioh.h`), so one lookup costs up to about 40,000
    instructions. On today's master this is 42 % of BCC on `ls.b`, 49 % on `texted.b` and 55 % of BASM on `bdioa.basm` (§2.2.1).
*   **Goal**: remove most of that cost without changing any output, and leave a repeatable measurement behind.
*   **In scope**: a hash over all characters of the name for the `#define` table of PRE; the hash, the chain walk and the name compare as an
    assembly module (C14); the table size and position in BCC and BASM; build and packaging; a measuring script; before/after numbers; docs and a decision.
*   **Out of scope**: the other costs of PRE and RDR (`pre_isident`, `rdr_readline`, `pre_expand`, the rest of `pre_define`), precompiled headers, BCC2 and
    BCC3 (they do not use PRE), BCC's own identifier table, any language or file-format change.

### 1.1 Technical Summary

*   **Touched projects**: `src/bcc64/` (PRE, `bcc.h`, `basm.h` and a new module `prea.basm`), `src/buildasm`, `.gitignore`,
    `scripts/make_source_discs.py`, `scripts/measurements/`, tests, docs.
*   **New patterns / abstractions**: none. The chains follow BCC's identifier table (64 heads); the module is the third of the C14 kind next to
    `basma.basm` and `basm2a.basm`.
*   **Infrastructure changes**: None (no CI, disc-manifest, `.TOK`, `.BAI` or BOF change).
*   **End-state observable behaviour**: `bcc b:ls` needs about 19.4 M instead of 34.3 M guest instructions, `basm b:bdioa` about
    21.0 M instead of 46.6 M; every `.TOK`, `.BAI` and `.O` is byte-identical; `BCC.PRG` and `BASM.PRG` grow by about 220 bytes each.

---

## 2. Architecture & Design

### 2.1 Overview

#### Involved services & owners

| Component | Technical owner |
| :--- | :--- |
| PRE, BCC, BASM (`src/bcc64/`) | repo owner (bcichonski) |
| Measuring scripts (`scripts/measurements/`) | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
  BCC["BCC.PRG (bcc.b)"] --> PRE["PRE (pre.b / pre.h)"]
  BASM["BASM.PRG (basm.b)"] --> PRE
  BCC -->|pre_same| PREA
  BASM -->|pre_same| PREA
  PRE -->|"#link prea"| PREA["prea.basm (new): pre_bucket, pre_find, pre_same"]
  PRE --> RDR["RDR (rdr.b)"]
  PRE --> TABLE[("define table, caller memory: 64 chain heads, then the entries")]
  PREA --> TABLE
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant T as BCC or BASM
  participant P as pre_expand / pre_define (B)
  participant L as pre_lookup (B, thin)
  participant F as pre_find (assembly)
  participant K as pre_bucket (assembly)
  T->>P: pre_next
  P->>L: context, name, length
  L->>F: table, name, length
  F->>K: table, name, length
  K-->>F: address of the chain head
  F-->>L: entry address or 0
  L-->>P: entry address or 0
  opt a new or changed #define
    P->>K: table, name, length
    K-->>P: chain head, the entry goes in front
  end
  P-->>T: expanded line
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### 2.2.1 Verified measurements (planner, 2026-12-28, base `ab0fe72`)

Method: a full scratch build per variant, profile `bc64+`, one session per source with the discs of the e2e corpus tests. "Net" is
the session minus a boot-and-`exit` session on the same discs. "Lookup" is every instruction between the entry of `F_pre_lookup`
(address from the link map) and its return, callees included. Guest instruction counts are exact for a build.

Net instructions (A1, all variants give the same `.TOK` / `.BAI` as master):

| Workload | Master | **Chosen: hash, assembly** | Hash, B only (state after T4) | Ordered table, compare from the last character | Ordered table, from the first | Linear walk, assembly (A0) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `bcc` `helloworld` | 2,603,056 | **2,393,754** | 2,540,711 | 2,401,772 | 2,400,893 | 2,394,980 |
| `bcc` `ls` | 34,347,844 | **19,399,812** | 20,970,716 | 19,476,325 | 19,500,091 | 20,304,991 |
| `bcc` `texted` | 89,103,435 | **43,578,863** | 47,043,203 | 43,751,950 | 43,773,172 | 46,528,244 |
| `basm` `bdioa` | 46,569,048 | **21,000,738** | 22,305,682 | 21,118,159 | 21,139,990 | 22,687,869 |
| `basm` `bdosha` | 4,452,535 | **4,269,245** | 4,497,665 | 4,279,071 | 4,277,568 | 4,269,298 |

Lookup instructions (hashing included):

| Workload | Lookups | Master | **Chosen** | Hash, B only | Ordered, from the last | Ordered, from the first | Linear, assembly |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bcc` `helloworld` | 111 | 142,923 | **14,972** | 68,785 | 21,803 | 20,959 | 22,790 |
| `bcc` `ls` | 723 | 14,454,981 | **136,046** | 808,822 | 206,596 | 217,066 | 1,120,745 |
| `bcc` `texted` | 1,469 | 43,899,014 | **278,087** | 1,563,978 | 444,810 | 452,178 | 3,309,278 |
| `basm` `bdioa` | 997 | 25,363,780 | **169,990** | 859,538 | 285,513 | 293,874 | 1,924,989 |
| `basm` `bdosha` | 294 | 147,239 | **39,802** | 183,444 | 48,061 | 46,573 | 43,686 |

| Linked size (bytes) | Master | **Chosen** | Hash, B only | Ordered, from the last | Ordered, from the first | Linear, assembly |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `BCC.PRG` | 19,758 | **19,979 (+221)** | 20,209 (+451) | 20,310 (+552) | 20,290 (+532) | 19,695 (−63) |
| `BASM.PRG` | 26,053 | **26,274 (+221)** | 26,504 (+451) | 26,605 (+552) | 26,585 (+532) | 25,990 (−63) |

*   The hash with a compare from the last character was measured too: 0 to 0.004 % more instructions than the chosen variant and 19 bytes more. Over all of
    `ls` only 813 characters are compared (784 backwards), so there is nothing left to save there.
*   The ordered variants keep a sorted array of 2-byte entry addresses and search it in assembly, by length first and then by the characters. On `ls` that is about
    5 probes per search, against 10 characters hashed and 1.2 chain steps.
*   Hash functions compared on the real define and lookup streams (64 heads, chain steps per lookup on `ls` / `texted` / `bdioa`): plain sum 1.22 / 1.90 / 1.73;
    sum + length 1.65 / 2.23 / 1.92; xor 1.83 / 2.17 / 1.74; rotate and add 1.32 / 1.94 / 1.90. The longest chain with the plain sum is 8 entries.
*   Checks on the chosen prototype: `test_e2e_shared_modules`, `test_e2e_bcc64_bcc_errors`, `test_e2e_bcc64_bcc_hello` and `test_e2e_basm_lib_6` pass (the first two also on the
    B-only hash); a source with 64 names on a few chains and five redefinitions gives the `.TOK` of `bc --tok`; BASM + BASM2 assemble the module
    byte-identically to `bc81asmc --obj`. In the unit group only `test_library_needs` fails because of the change (T2, `Tests to modify`); the other failures come from the scratch copy
    (no git repository, build output in the tree).

#### 2.2.2 Facts from the AC and the code

| Fact | Source |
| :--- | :--- |
| The issue's ~98 M (`ls.b`) and ~38 M (lookup) are from before #299/#301/#302. Today's baseline is 34.3 M and 14.5 M | §2.2.1 |
| Budgets: `BCC.PRG` ≤ 30,640 bytes; BCC on `helloworld` ≤ 12 M instructions (enforced by the test's `max_instructions`) | C20, `docs/07-toolchain-design.md`, `test_e2e_bcc64_bcc_hello` |
| `BASM.PRG` limit is one PRG, 32,640 bytes | C16 |
| Table entry today: name length, value length, name, value. Only `pre.b` reads it; callers only provide the area | `pre.b`, `bcc.b`, `basm.b` |
| `PRE_CTX_LEN` is 730 and stays; both callers reserve 768 bytes before their define table | `pre.h`, `bcc.h`, `basm.h` |
| Table use today: 4,176 of 5,120 bytes (BCC, `texted`), 3,681 of 4,352 bytes (BASM, `bdioa`); with heads and links 4,636 and 4,083 | measured |
| The code ends far below the data: `0xae0b` (BCC) and `0xc6a2` (BASM) on the prototype, so the data can start `0x200` lower without touching `#heap` (`0xc800`, `0xe000`) | linked sizes, `bcc.h`, `basm.h` |
| Test programs that call `pre_open` pass capacity 1,024, except one table-full case with capacity 16 | `shared_modules_*_prog.b` |
| A source line has at most 80 characters, so name length + value length is below 255 and every compared length fits one byte | `RDR_MAXLINE`, RDR's error for longer lines |
| `pre_same` is also called from `bcc.b` and `basm.b`, always with at most 80 characters | grep |
| BASM accepts `ei`, `es` and `esei` only in the promoted frame forms, `mov pp` and the block forms; other uses are `bad operand`, though `bc81asmc` takes them | `docs/06-bcc64.md`; seen on a first prototype |
| `#link` in `pre.b` is followed by `e2e_areas.py`: `prea.basm` selects the same modules as `pre.b` | run on the prototype |

### 2.3 Affected Areas

| Area / file (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bcc64/pre.b`, `pre.h` | table layout, chains, hash, `pre_open`, `pre_define`; then `#link prea` and thin callers; contract comments | Change |
| `src/bcc64/bcc.h`, `basm.h` | position and length of the PRE context and define table, memory-map comments | Change |
| `src/bcc64/prea.basm` | hash, chain walk and name compare, one `.sect` each | New |
| `src/buildasm` | stages and assembles the bcc64 modules | Change |
| `.gitignore` | ignores `src/bcc64/*.basm` except the named modules | Change |
| `scripts/make_source_discs.py` | the patterns of `srcbasm` and `srcbcc` (`pre.*` does not match `prea.basm`), docstring | Change |
| `scripts/measurements/pre_lookup.py` | the repeatable measurement of AC 1 | New |
| `scripts/measurements/baseline.py`, `basm_passes.py` | session runner, share arithmetic, failure rules, `--root` pattern | Reference |
| `src/bcc64/basma.basm`, `src/bdos/stda.basm` | module style; `F_memcpy` shows parameters read through the frame | Reference |
| `src/tests/test_xsxi_abi.py` | pattern for running module routines on a host CPU | Reference |
| `src/tests/test_bcc64_blink_map.py` | pattern for a static memory-map test | Reference |
| `src/tests/e2e_areas.py` | area and declaration of the two new e2e modules | Change |
| `docs/06-bcc64.md`, `05-bdos.md`, `03-compiler.md`, `docs/analysis/04-basm.md`, `05-bcc.md`, `08-roadmap.md`, `src/bcc64/CLAUDE.md`, `design-decisions.md` | reference, numbers, module lists, decision | Change |

### 2.4 Key Algorithms & Behaviour

**2.4.1 The table.** The caller's area starts with 64 chain heads of 2 bytes (128 bytes); the entries follow. An entry is: address of the next entry on
its chain (0 ends the chain), name length, value length, name, value. That is 2 bytes more per entry than today.

*   The heads are inside the caller's area, so `PRE_CTX_LEN` and the signature of `pre_open` stay. `pre_open` clears the heads. The capacity still counts the
    whole area, heads included, and must be at least 128 (stated in `pre.h`).
*   A new entry goes to the end of the used area and to the front of its chain. Names are unique, so the order on a chain does not matter.
*   A redefinition with another value works as today: warning, the old entry is dropped and the entries after it move down, the new one is appended. The
    move changes entry addresses, so all chains are built again from the entries. This is rare and always comes with a warning.

**2.4.2 The hash.** The sum of all characters of the name, modulo 256, of which the low 6 bits select the head. Every character counts, as the owner asked; the plain sum also gave
the shortest chains on the real sources (§2.2.1). `pre_bucket` (table, name, length) returns the address of the head. The lookup and the insertion both use it, so the hash exists once.

**2.4.3 The lookup.** `pre_lookup` keeps its signature and result and stays a thin B function: it takes the table address from the context and calls `pre_find`
(table, name, length), which returns the entry or 0. `pre_find` hashes the name and follows the chain. An entry with another length is skipped; one with an
equal length is compared character by character, first to last, up to the first difference. The preconditions (name length 1 to 255, entries as `pre_define` writes them) are in the contract comments.

**2.4.4 Assembly for the hot paths.** `pre_bucket`, `pre_find` and `pre_same` move to `prea.basm` with the same signatures and results; B keeps the rare paths (insertion, redefinition).

*   `pre_same` returns `TRUE` when `len` characters are equal, `FALSE` at the first difference, `TRUE` for length 0. Its length is at most 255 (stated in `pre.h`); all callers are far below it.
*   The routines follow the bc8186 ABI v2: parameters through the frame, result in `csci`, `xsxi` preserved, stack balanced on every path. They write neither table nor
    names, keep no state between calls and have no cells. They may use their own parameter slots as scratch. `pre_find` has the same parameters as `pre_bucket`, so it can call it on its own frame.
*   The module knows the head and entry layout but no context offset. It uses **only instruction forms BASM assembles**, so the sources on the source
    discs can still be built on the BC64 (a prototype using `mov es, #dsdi` was rejected by BASM).

**2.4.5 Memory maps and unchanged behaviour.** Both programs give the table 512 bytes more, by starting the PRE context and the table `0x200` lower; the end of the table and
everything above it stay, and so does `#heap`.

| | PRE context | Define table | Length | Used by the largest corpus source |
| :--- | :--- | :--- | :--- | :--- |
| BCC | `0xcc00` → `0xca00` | `0xcf00` → `0xcd00` | `0x1400` → `0x1600` (5,632) | 4,636 (`texted`), 996 free; today 944 free |
| BASM | `0xe400` → `0xe200` | `0xe700` → `0xe500` | `0x1100` → `0x1300` (4,864) | 4,083 (`bdioa`), 781 free; today 671 free |

The room for names and values is not smaller than today for up to 192 defines (the corpus has at most 166). With more, the table is full slightly earlier
than today. Unchanged: warning texts, `define table full`, the expansion rules, link events and all diagnostics.

**2.4.6 The measurement (AC 1).** `scripts/measurements/pre_lookup.py` runs the five workloads of §2.2.1 on a built tree and prints a
Markdown table: net instructions, instructions inside `F_pre_lookup` with callees, their share, number of lookups, native seconds,
load average, and the linked sizes of `BCC.PRG` and `BASM.PRG`.

*   It measures any built tree (`--root`), so "before" and "after" use the same script. Workloads can be selected.
*   "Lookup" is everything between the entry and the return of `F_pre_lookup`. The function exists in every tree, so the same script works on all: on master it covers the
    table walk and the name compares, after the change also the hashing. Filing a new define on its chain belongs to `pre_define`, so it is part of the net count only. The docstring says so.
*   The lookup count comes from a separate, stepped session: it follows the program counter and the stack pointer against the
    address in the link map. The net count and the seconds come from the plain session. Counting starts only once the measured
    program is loaded, because bdos code runs at other addresses before that.
*   An unfinished session (limit reached, `error` printed, missing output file, missing map symbol) fails with exit 1 and no table.

---

## 3. Key Decisions & Assumptions

*   **D-1 — the table becomes a hash over all characters of the name, with the hot paths in assembly.** The owner asked for the hash (A1), then allowed an ordered table with
    binary search and a reversed compare as candidates, with the measurements to decide. All of them were built and measured (§2.2.1):
    *   *Chosen: 64 chains, plain sum of all characters, assembly.* Fewest instructions on all five workloads (`ls` −44 %, `texted` −51 %, `bdioa` −55 %) and the smallest code of the indexed variants.
    *   *Ordered table with binary search, assembly.* Very close: 0.2 to 0.7 % more instructions in total, with lookups 17 to 73 % dearer. It needs no heads (128 bytes less table), but 311 to 331 bytes more code per program
        than the hash, because the index must be kept in order and corrected after a redefinition.
    *   *Compare from the last character.* The names do share prefixes (`BDIO_…`), and this halves the characters compared in the ordered table, but the gain in total is about 0.1 % there. With
        the hash it gains nothing, because a chain rarely holds a second name of the same length. No name is stored reversed.
    *   *Linear walk in assembly (the A0 plan).* The smallest code, but `ls` needs 4.7 % and `texted` 6.8 % more than the hash, and the cost grows with every new define.
    *   *Hash in B only.* 5 to 8 % dearer in total than with assembly, and `bdosha`, which has few defines, gets 1 % slower than master. So the assembly step is needed, not only wanted.
*   **D-2 — two steps: the hash in B first (T4), then the assembly (T2).** The owner's clarification puts the hash first and the assembly on top. After T4 the format, the
    chains and the memory maps are complete and tested; T2 then replaces three B bodies by routines with the same signatures. The throwaway work is those bodies, about 40 lines.
    `pre_lookup` stays a thin B function, so the context offsets stay in `pre.h` only (owner rule: no hidden state).
*   **D-3 — `pre_same` moves to assembly too.** The issue names it; it also serves BCC's own identifier table.
*   **D-4 — Size log skipped**: estimated code-length change ≤ 2 % (estimate: +1.1 % for BCC and +0.8 % for BASM; no other program links
    PRE). No `code_size.py --record`, no sizes report. AC 4 still gets its numbers: the linked file sizes that the script of T1 prints. The state between T4 and T2 (+2.3 % for BCC) is not released.
*   **D-5 — AC 5 is scoped.** Re-timed after the change, one module at a time, load average noted: the seven modules
    `test_e2e_bcc64_bcc_corpus_*`, and `test_e2e_basm_lib_6` (the only library module that includes `bdioh.h`) and `test_e2e_basm_obj_runtime` for BASM. The
    other `SLOW` BASM modules assemble sources with few or no defines, so the lookup is a small part of them. Flagged in the PR.
*   **D-6 — `SLOW` membership does not change**, even for a module that now runs under 120 s (`…_programs_1` took 95 s on the prototype). The AC asks for timing
    only, and the change would make the quick tier longer. The PR lists such modules.
*   **D-7 — no whole-compile instruction limit in a test.** Unit tests bound the instructions `pre_find` spends per skipped entry and `pre_bucket` per character, which guards the gain cheaply.
    The e2e speed budget (12 M for `helloworld`) stays as it is.
*   **D-8 — the heads live in the table area, not in the context.** So `PRE_CTX_LEN` and all callers' context slots stay. The two tables grow by 512 bytes to keep their free room (§2.4.5).
*   **Assumption (closed) A-1**: "clearly fewer than ~98 M" is judged against the new baseline of 34.3 M, not the old number, which master already beats. This is the stricter
    reading.
*   **Assumption (closed) A-2**: "the #209 budget" means C20 as it stands: 30,640 bytes for `BCC.PRG` and 12 M instructions for `helloworld`.

### 3.1 Decision Lock (Constants & Policies)

| Constant / policy | Selected value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Hash | sum of all characters, low 6 bits; 64 heads | owner (all characters), shortest chains measured | `pre.h`, `pre.b`, then `prea.basm` |
| Entry | next (2), name length, value length, name, value; heads (128 bytes) in front | §2.4.1 | `pre.h`, `pre.b`, `prea.basm` |
| Table position and length | BCC `0xcd00`, `0x1600`; BASM `0xe500`, `0x1300`; contexts `0xca00`, `0xe200` | §2.4.5 | `bcc.h`, `basm.h` |
| `PRE_CTX_LEN`, `#heap`, everything above the tables | unchanged | D-8 | `pre.h`, `bcc.*`, `basm.*` |
| Module and routines | `prea.basm`: `F_pre_bucket`, `F_pre_find`, `F_pre_same` | C14 naming, one `.sect` each | `src/bcc64/` |
| Target, BCC on `ls.b` (net) | ≤ 21.0 M instructions (baseline 34.3 M, −39 %) | prototype 19.4 M plus margin | T3 record, PR |
| Target, lookup in `ls.b` | ≤ 0.25 M (baseline 14.5 M) | prototype 0.14 M | T3 record, PR |
| Target, BCC on `texted.b` / BASM on `bdioa` | ≤ 47 M / ≤ 22.5 M | prototypes 43.6 M / 21.0 M | T3 record, PR |
| No regression | `helloworld` and `bdosha` not above their baseline after T2 | small tables must not pay | T3 record |
| `pre_find`, skipped chain entry | at most 20 instructions | prototype 15 | new unit test |
| `pre_bucket`, per character | at most 8 instructions | prototype 5 | new unit test |
| Size against master | ≤ +300 bytes each for `BCC.PRG` and `BASM.PRG` | prototype +221 | T2, T3 record |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Script that measures the lookup cost | — | `Medium` |
| `T4` | Hash over all characters for the define table (B) | — | `Medium` |
| `T2` | Hash, chain walk and compare as the module `prea.basm` | `T4` | `Medium` |
| `T3` | Before/after numbers, re-timing, docs and decision | `T1`, `T2`, `T4` | `Medium` |

### T1 — Script that measures the lookup cost

*   **Amended in**: A1
*   **Goal**: anyone can repeat the measurement of AC 1 with one command on any built tree.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/pre_lookup.py` (new), `scripts/tests/test_pre_lookup.py` (new); reuse `scripts/measurements/baseline.py` and the
    `--root` pattern of `basm_passes.py`.
*   **Definition of Done**:
    *   the behaviour of §2.4.6, including the workload selection and the failure rules;
    *   the measured tree is never written; everything runs on temp copies;
    *   the docstring states the method and the meaning of "net" and "lookup", on master (table walk) and after the change (hashing, chain, compare);
    *   a run on a tree of unmodified master gives the master columns of §2.2.1 for at least `helloworld` and `bdosha`. T4 may be changing the
        shared worktree at the same time, so measure a scratch copy of `origin/master`, built there.
*   **Tests expected**: unit (`release` suite, no build and no emulator session). Reading an address from map text; a missing symbol fails; counting inside a
    routine over a made-up trace, with nested calls and more than one call; table format; failure rules. Own module: `scripts/tests/test_pre_lookup.py`.
*   **Tests to modify**: `None`

### T4 — Hash over all characters for the define table (B)

*   **Amended in**: A1 (new)
*   **Goal**: a lookup follows one short chain instead of the whole table, with identical results. This step stands on its own, with no assembly.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/pre.b`, `src/bcc64/pre.h`, `src/bcc64/bcc.h`, `src/bcc64/basm.h`, `src/tests/e2e_areas.py`; pattern for chains: the identifier table of `src/bcc64/bcc.b`.
*   **Definition of Done**:
    *   the behaviour of §2.4.1–§2.4.3 in B, with `pre_bucket`, `pre_find` and a thin `pre_lookup` as separate functions with the signatures that T2 keeps;
    *   the memory maps of §2.4.5, in the constants and in the header comments of `bcc.h` and `basm.h`; `pre.h` describes the heads, the entry layout, the hash and the smallest capacity;
    *   the hash is computed in one place only;
    *   the tree builds and `BCC.PRG` stays below 30,640 bytes and `BASM.PRG` below 32,640. The size bound against master is checked after T2.
*   **Tests expected** (all new tests):
    *   unit, `src/tests/test_bcc64_pre_map.py` (new, pattern `test_bcc64_blink_map.py`): in BCC and BASM the PRE context fits before the table, the table ends at or
        before the next area, the context starts at or above `#heap`, and the table holds more than the 128 bytes of heads;
    *   e2e, `src/tests/test_e2e_bcc64_pre_hash.py` (new, area `bcc64`, not `SLOW`, not `HAPPY`): BCC on generated sources, `.TOK` against `bc --tok`. Many names on few chains, including names with the
        same characters in another order; names that are prefixes of others; undefined names that fall on used chains; redefinition of the first, a middle and the last entry, twice for one name, and with the same value; uses
        before and after each redefinition. Declared in `e2e_areas.py`.
    *   Existing modules to run: `test_bcc64_headers`, `test_areas`, `test_source_line_rules` (unit); `test_e2e_shared_modules`, `test_e2e_bcc64_bcc_errors`, `test_e2e_bcc64_bcc_hello` and
        `test_e2e_basm_lib_6` (e2e, after a build).
*   **Tests to modify**:
    *   `src/bc64/testdata/e2e/shared_modules_pre_prog.b` (`test_pre_directives_defines_and_includes`) — only the capacity of the `PTABLE` case, 16 → 148: heads and links now
        take part of the area (D-1, §2.4.1). The same line must still give `define table full`, and the golden does not change
    *   `src/tests/test_e2e_bcc64_bcc_errors.py` — only the comment above `VALUE` that names the 5,120-byte table (D-8); no code and no case changes
    *   `src/tests/test_e2e_basm_lib_6.py` — only the module docstring sentence on the bytes `bdioh.h` takes in the table (D-8); no code changes

### T2 — Hash, chain walk and compare as the module `prea.basm`

*   **Amended in**: A1
*   **Goal**: the hot paths of the define lookup and the name compare run in assembly in BCC and BASM, with identical results.
*   **Depends on**: `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/prea.basm` (new), `src/bcc64/pre.b`, `src/bcc64/pre.h`, `src/buildasm`, `.gitignore`, `scripts/make_source_discs.py`,
    `src/tests/e2e_areas.py`; style `src/bcc64/basma.basm`, `src/bdos/stda.basm`.
*   **Definition of Done**:
    *   the behaviour and the module rules of §2.4.2–§2.4.4; no text `asm` in B;
    *   `pre.b` has `#link prea` and no body for the three routines; `pre.h` has their prototypes and limits;
    *   `./buildasm` stages and assembles the module; the file is tracked by git and is on `srcbasm` and `srcbcc`;
    *   the comments in `buildasm`, `.gitignore`, `scripts/code_size.py` and `make_source_discs.py` that list the bcc64 modules name it;
    *   lines are at most 80 characters and the module has no blank line;
    *   BASM + BASM2 assemble `prea.basm` to the bytes of `bc81asmc --obj`;
    *   `BCC.PRG` and `BASM.PRG` are at most 300 bytes larger than on master.
*   **Tests expected** (all new tests):
    *   unit, `src/tests/test_prea_module.py` (new): the assembled routines on a host bc8186 CPU, compared with a simple host model of the table.
        `pre_bucket`: the sum of all characters, wrap-around of the 8-bit sum, names of 1 and 80 characters, same characters in another order, a table that does not start on a page. `pre_find`: empty
        table; hit on the first, a middle and the last entry of a chain; miss on an empty and on a used chain; same length with a difference in the first and in
        the last character; a name that is a prefix of another; many generated tables. `pre_same`: equal, different at each end, length 0. For all: `xsxi`, stack
        pointer, table and names unchanged. The instruction bounds of §3.1;
    *   unit: the source-disc choice holds `PREA.BAS` on both discs (a new test in `scripts/tests/test_make_source_discs.py`);
    *   e2e, `src/tests/test_e2e_basm_prea.py` (new, area `bcc64`, not `SLOW`, not `HAPPY`): BASM + BASM2 on `prea.basm` against `bc81asmc --obj`, declared in
        `e2e_areas.py` with the module source it reads.
    *   Existing modules to run: `test_bcc64_modules`, `test_bcc64_headers`, `test_library_needs`, `test_areas`, `test_module_uses_scan`,
        `test_source_line_rules` and `test_no_text_asm` (unit); `test_e2e_bcc64_pre_hash` (T4), `test_e2e_shared_modules`, `test_e2e_bcc64_bcc_hello` and `test_e2e_basm_lib_5` (e2e, after a build).
*   **Tests to modify**:
    *   `src/tests/test_library_needs.py` :: `LibraryNeedsTests.test_objects_need_only_known_libraries_and_not_themselves` — the set of known needs must gain `prea`, since `pre.o` now links it (D-1)
    *   `src/tests/test_bcc64_modules.py` :: the `MODULES` table — add the `prea` row so its checks cover the new module (D-1); no existing row changes
    *   `src/tests/test_e2e_shared_modules.py` :: `SharedModulesTests.build_program` (helper) — it copies only `*.b` and `*.h`; the flat build of PRE now also needs the `*a.basm` modules of `src/bcc64` (D-1)
    *   `src/tests/e2e_basm_lib.py` (helper) — an optional source folder, if the new e2e module reuses it (D-1); existing callers unchanged

### T3 — Before/after numbers, re-timing, docs and decision

*   **Amended in**: A1
*   **Goal**: AC 1, 2, 4 and 5 are answered with recorded numbers, and the docs describe the hash and the new module.
*   **Depends on**: `T1`, `T2`, `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/06-bcc64.md` (PRE section, table layout, memory maps of BCC and BASM, BCC run time, BASM speed), `docs/05-bdos.md` (module table, source discs, assembler disc, the capacity of the `#define` table and the `MANY.B` line number), `docs/03-compiler.md`
    (library modules), `docs/analysis/04-basm.md`, `docs/analysis/05-bcc.md`, `docs/analysis/README.md` (M15), `docs/analysis/08-roadmap.md` (step 1.7), `src/bcc64/CLAUDE.md`,
    `docs/specs/memory/design-decisions.md` (C14 module list, new decision C33).
*   **Definition of Done**:
    *   the T1 script ran on a scratch build of `origin/master` ("before") and on the built branch ("after"), all five workloads; both tables and the
        command are in `docs/06-bcc64.md`, and the targets of §3.1 are met. A missed target is reported, not hidden;
    *   the linked sizes of `BCC.PRG` and `BASM.PRG`, before and after, and the room under 30,640 and 32,640 bytes are recorded;
    *   the nine modules of D-5 ran whole, one at a time, and passed; seconds and load average are recorded, next to the issue's 164–455 s, with a note that
        older times come from another machine state and an older CPU profile. This run also proves AC 3 for the whole #106 corpus;
    *   the old `ls.b` figures (98 M, 38 M) in the reference page are replaced; the table addresses, capacities and corpus needs match §2.4.5; in the analysis pages and the roadmap the PRE hash is
        marked as done by #249, and the proposed key (first and last character and length) is replaced by the sum of all characters;
    *   decision C33 records the hash (key, 64 chains, heads in the table area), the assembly for the hot paths, the numbers, the measured alternatives (ordered table with binary search,
        compare from the last character, linear walk) with their results, and the rule that a bcc64 module uses only forms BASM assembles;
    *   the text for the PR states the owner's decision and the comparison of §2.2.1, and lists the deviations: D-5 (scope of the re-timing), D-6 (`SLOW` unchanged). The hash itself is no deviation.
*   **Tests expected**: none new (measurements and docs; the owner rule forbids tests pinned to docs text). Runs: the nine modules of D-5 with
    `run_tests.py --group e2e --no-build --module NAME`, about 20 minutes together.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` without errors; `git status` clean apart from the change.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`.
*   **Observable behaviour**: the "after" table of `scripts/measurements/pre_lookup.py` meets §3.1; the BCC corpus modules prove `.TOK` identity, `test_e2e_basm_lib_6` and
    `test_e2e_basm_obj_runtime` prove `.O` identity with `bc81asmc --obj`.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `e2e_areas.py modules --paths <pointers>`: `pre.b`, `pre.h` and `prea.basm` alone select 49 modules (areas `bcc64` and `bdos`), but `src/buildasm`, `src/tests/e2e_areas.py` and
        `src/bc64/testdata/*` are global paths, so **every** e2e module is selected (116 today, plus the two new ones);
    *   (b) own modules: T1 `scripts/tests/test_pre_lookup.py`; T4 `test_bcc64_pre_map`, `test_e2e_bcc64_pre_hash`, `test_e2e_shared_modules` and the modules it lists; T2 `test_prea_module`, `test_e2e_basm_prea`, `test_e2e_shared_modules` and the modules it lists; T3 the nine modules of D-5;
    *   (c) one impacted run: `scripts/verify.sh --step-timeout 50` (unit, then `--changed origin/master --tier quick`; the default 25 minutes is too short when
        every module is selected). Again only after rework. No full run and no tier run per wave.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal story |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal; measurements in §2.2.1 are repeated by T1 and T3 |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1 and A-2 are closed with the strictest reading (unattended run) |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1 and T4 can run in parallel; T2 builds on T4, T3 is last |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed in a task's `Tests to modify` with an AC/decision reason (or `None` is justified) | Yes | found by running the unit group and the shared-module and error e2e tests on the A1 prototypes; the goldens did not change |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | |

**Self-review note**: the uncertainty was which index to use, so every candidate the owner named was built in a scratch copy and measured on the same five workloads. The full quick tier was not run
on the prototypes. Take extra care with BASM's narrower operand rules for `ei`/`es`/`esei` (`bc81asmc` alone does not catch them), with the chains after a redefinition (every entry address behind the
dropped one changes) and with the memory-map comments. The progress-dots line of the shared-module goldens depends on the program size; it did not move for +221 or +451 bytes, so no golden is listed for change.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | 2026-12-28 | owner | The `#define` table gets a simple hash over all characters of the name, and the hot routines are still written in assembly; overrides the linear table of D-1 | accepted: owner decision, confirmed by the prototype | §1, §2, §3 rewritten for the hash; D-1 replaced, D-2 to D-4 and D-7 revised, D-8 new; new targets |
| A1 | 2026-12-28 | owner | Consequences for the design: hash function, buckets, layout, memory maps, redefinition, capacities, targets, size | accepted | §2.2.1 measured again, §2.4.1–§2.4.5, §3.1; tables of BCC and BASM 512 bytes larger |
| A1 | 2026-12-28 | owner | Consequences for the tasks: T1 measures the hashing too, T2 and its tests describe the hash, T3 drops "no hash" | accepted | T1, T2, T3 amended |
| A1 | 2026-12-28 | owner | Clarification: the hash is mandatory, the assembly follows on top where feasible | accepted: all three hot routines are feasible in assembly | T4 new (hash in B); T2 depends on it and adds the assembly (D-2) |
| A1 | 2026-12-28 | owner | Also measure an ordered table with binary search and a compare from the last character; the measurements decide | accepted: built and measured, neither beats the hash | §2.2.1 tables, D-1 alternatives; no task |
