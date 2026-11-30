# Libraries: stdmem Allocator without the dsdi Side Effect Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**. It deliberately contains no implementation code.
> The implementation agent discovers the **how** against live code.

---

## 1. Problem Statement

*   **Context**: `src/bdos/stdmem.b` (`malloc`, `mcompact`, `mfree`, `mtotal`) holds 72 `asm "…"` lines. `malloc`
    calls the runtime's `mseek` from `asm`, pushes its two results (`csci`, `dsdi`), then stores them into the locals
    `PfirstFree`/`PlastNode` by evaluating the local (which leaves "address of the local + 1" in `dsdi`), `dec dsdi`,
    and `cal :poke16`. The same trick writes the hardware stack pointer into a local in `mtotal`, and plain
    "store a word at an address" is done with `asm` push/pop + `poke16` in `malloc`, `mcompact` and `mfree`. All of it
    depends on what the compiler's local-variable code leaves in registers, so any change to the runtime helpers
    (`stackvar8*`) can break the allocator silently. Roadmap phase 3 (`docs/analysis/08-self-hosted-roadmap.md`), design
    `docs/analysis/07-self-hosted-compiler.md` → "Moving today's `asm`", row "allocator".
*   **Goal**: `stdmem.b` has no `asm` at all. It is B code that calls the library `poke16` (std) for stores and a few
    small assembly helpers in the existing `stdmema.basm` module, each of which returns **one** value in `csci` by the
    frozen ABI (G16). The allocator behaves exactly as before (same heap layout, same addresses returned, same
    `mtotal` value), so texted, calc and theodore pass their e2e scenarios unchanged.
*   **In scope**: the four allocator functions, the helpers in `stdmema.basm`, the #122 module guard test table, a new
    e2e test of allocate/free/compact/`mtotal`, a "no `asm` in stdmem" guard, docs (`docs/05-bdos.md` module table,
    a design decision), the code-size record.
*   **Out of scope**: changing the runtime's `mseek` (it stays as is, in `src/bc/runtime.basm`); allocator algorithm
    changes (first fit, no coalescing beyond `mcompact`'s); `printf` (#123, in progress in parallel); bdio/shell asm
    (#125); `src/bc/code/stdmem.b` (an unrelated compiler sample that only shares the name).
*   **Depends on**: #122 (merged, PR #194): library modules `src/bdos/*a.basm`, flat `#link` (decision C14),
    `stdmema.basm` already exists with `F_mhead`.

### 1.1 Technical Summary

*   **Touched projects**: `src/bdos/stdmem.b`, `src/bdos/stdmema.basm`, `src/tests/` (module guard, new e2e),
    `src/tests/e2e_areas.py`, `docs/05-bdos.md`, `docs/specs/memory/design-decisions.md`, `src/bc/code_size.csv`.
*   **New patterns / abstractions**: "a library never reads a register left by a previous B expression": every value
    an assembly routine produces comes back as the return value of a call (one value in `csci`).
*   **Infrastructure changes**: None.
*   **End-state observable behaviour**: identical program output; `grep asm src/bdos/stdmem.b` finds nothing; a new
    e2e scenario shows malloc/free/compact/reuse and `mtotal` on a booted machine.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos B libraries (`src/bdos/`) | repo owner |

#### C2 diagram

```mermaid
flowchart LR
  P[program: texted / calc / theodore] -->|malloc mfree mtotal| M[stdmem.b - B only]
  M -->|poke16| S[stda.basm F_poke16]
  M -->|mhead, seek helpers, stack pointer helper| MA[stdmema.basm]
  MA -->|cal :mseek, sys_heaphead| R[runtime.basm]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant B as malloc (B)
  participant H as stdmema helpers
  participant R as runtime mseek
  B->>H: seek-node helper(size + 4)
  H->>R: cal :mseek
  R-->>H: csci, dsdi
  H-->>B: csci = the node (end case normalised to the terminal node)
  B->>B: next = #(node + 2): 0 = end of heap, else the free address
  B->>B: link the chunk with poke16 / #, return data pointer
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| `mseek` doc comment vs. its code | `runtime.basm` doc: "csci = address after which free memory begins, dsdi = the block after which there is enough free memory" | `runtime.basm` code and `stdmem.b`'s use of it | The code returns `csci` = the node N whose gap fits and `dsdi` = N's next node (fit case), or `csci` = `dsdi` = terminal node + 4 (end case); `malloc` stores `dsdi` → `PfirstFree`, `csci` → `PlastNode` | Follow the **code** (§2.4). The helpers return exactly what `malloc` stores today. Do not change `mseek` or its comment beyond what this story needs. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/stdmem.b` | The four allocator functions with 72 `asm` lines; `#include stdmem.h`, `#link stdmema` | Change: B only |
| `src/bdos/stdmema.basm` | Assembly module of stdmem (#122): `F_mhead` only today | Change: add the helper sections |
| `src/bdos/stdmem.h` | Public prototypes (`malloc`, `mcompact`, `mfree`, `mhead`, `mtotal`) | Reference (helpers are not public API — D2) |
| `src/bdos/std.h`, `src/bdos/stda.basm` | `poke16(Paddr, value)` (`F_poke16`) | Reference |
| `src/bc/runtime.basm` | `mseek`, `peek16`/`poke16` (leave `dsdi` = address + 1), `sys_heaphead` | Reference, unchanged |
| `src/tests/test_bdos_modules.py` | #122 guard: module ↔ routine table (`MODULES`), "30 routines" count, exact section set per module object | Change (Tests to modify) |
| `src/tests/test_e2e_shared_modules.py`, `src/bc64/testdata/e2e/shared_modules_bofw_prog.b` | Example of an e2e test that compiles its own B program and runs it on a booted machine | Reference (pattern) |
| `src/tests/e2e_areas.py` | e2e module → area map, `HAPPY` list | Change: register the new e2e module |
| `src/bdos/texted.b`, `calc.b`, `theodore.b` | Allocator users (texted also prints `mtotal` in its memory statistics) | Reference; their e2e must pass unchanged |
| `docs/05-bdos.md` → "Library modules" table | Lists module routines | Change |
| `docs/specs/memory/design-decisions.md` | Standing decisions; C14 is the latest compiler/library one | Change: new decision |
| `src/bc/code_size.csv`, `scripts/code_size.py` | Append-only size metrics | `--record` the changed rows |

### 2.4 Key Algorithms & Behaviour

The rewrite is a **behaviour-preserving translation**. The rule for each function is "same memory writes, same return
value as today"; the facts below are read from the current code.

**Heap layout** (unchanged): a singly linked list of chunks starting at the word in `sys_heaphead`. A chunk header is
`+0` length (0 = free), `+2` next chunk address (0 = terminal node), data from `+4`.

**`mseek(size)`** (runtime, unchanged), called by `malloc` with `size + 4`. Walks from the head; for node N with length
L and next X: if X = 0 it returns `csci = dsdi = N + 4` (**end case**); otherwise if the gap `X − (N + 4 + L)` ≥ the
wanted size it returns `csci = N`, `dsdi = X` (**fit case**); else it continues with X. It uses `sys_seektmp` as its
scratch cell for the wanted size.

**Helpers in `stdmema.basm`** (each a `.sect F_name` + `.global F_name`, one value in `csci`, ABI G16):
*   **seek-node** (takes the wanted size as its one word parameter; *Amended in: A1*): calls `mseek` and returns the
    **node**: `mseek`'s `csci` in the fit case; in the end case (`csci = dsdi` = terminal node + 4) `csci − 4`, the
    terminal node. It compares `csci` with `dsdi` itself; no memory cell, no state kept between calls.
*   **stack pointer** (no parameters): returns the hardware stack pointer `sssi` **as the calling B function sees it**,
    i.e. compensating the return address its own `cal` pushed, so `mtotal`'s value is the same as today's inline
    `mov cs, ss / mov ci, si`. The agent verifies the push size/direction in the emulator rather than assuming.

**`malloc(size)`** (*Amended in: A1*): node ← seek-node(`size + 4`); next ← `#(node + 2)`. The rule is explicit in B
and commented there: the node whose next is 0 is the terminal node, so next = 0 means the end case (`PlastNode` =
`PfirstFree` = node + 4); otherwise the fit case (`PlastNode` = node, `PfirstFree` = next, never 0). Then, unchanged:
*   end case (`PfirstFree = PlastNode`): header at `PfirstFree − 4` gets length `size` and next `PfirstFree + size`; the
    word at `PfirstFree + size` (the new terminal node's length) is set to 0; return `PfirstFree`.
*   fit case, node length non-zero: new node at `PlastNode + 4 + length`; `PlastNode.next` ← new node; new node's
    length ← `size`, next ← `PfirstFree`; return new node + 4.
*   fit case, node length 0 (a freed chunk): its length ← `size`, next ← `PfirstFree`; return `PlastNode + 4`.

Every "store word" becomes a `poke16(address, value)` call; reads stay `#address`.

**`mfree(Phandle)`**: header = `Phandle − 4`; its length ← 0; then `mcompact(header)`.

**`mcompact(Pstart)`**: skip the free (length 0) nodes after `Pstart`; if at least one was skipped and the next used
node is non-zero, `Pstart.next` ← that node. (Same as today; only the final store changes to `poke16`.)

**`mtotal()`**: walk to the last node `Plast`; return stack pointer (helper) − `Plast`.

**B pitfalls to respect**: unary `#`, `!`, `~` apply to the whole rest of the expression (parenthesise); no unary minus;
a string literal starting with `:` is read as a label.

---

## 3. Key Decisions & Assumptions

*   **D1 — Keep the runtime's `mseek`; wrap it, don't rewrite it in B.** The issue proposes "B code plus small assembly
    helpers"; reusing `mseek` keeps the search algorithm and timing identical and keeps the change small. A B
    re-implementation of the search would change sizes and speed of every allocator user for no AC.
*   **D2 — The helpers go into `stdmema.basm`, their prototypes into `stdmem.b`** (not `stdmem.h`): they are internal
    to the allocator, not library API. C14 allows prototypes in the `.b` (as for bdio/bdos/fddtest). Names are the
    agent's choice, short, prefixed `m` like the rest of stdmem (for example `mseeknode`, `mseekfree`, `mstackptr`);
    the chosen names are recorded in the docs and the design decision.
*   **D3 — (Amended in A1, owner) `mseek`'s second result is derived in B from the node, not carried in memory.** One
    helper returns the node (fit: `mseek`'s `csci`; end: `csci − 4`); B reads the node's next field: 0 = terminal node
    = end case, otherwise it is the free address. Rejected: `sys_seektmp` (the runtime's scratch cell — a hidden
    dependency on runtime internals, the fragility #124 removes), a documented `mseek` output cell (still global state,
    changes the runtime ABI), a data cell in `stdmema` (hidden state, breaks #122's "only `F_` sections" rule), a
    second `mseek` call (doubles the search), the search rewritten in B (bigger and slower, not asked for).
*   **D4 — Behaviour-preserving**: same heap writes, same returned pointers, same `mtotal` value (including the stack
    pointer compensation). Program sizes may change (calls instead of inline code) and are recorded with
    `code_size.py --record` (metrics only, never fails CI).
*   **D5 — The #122 module guard table changes by design**: `MODULES["stdmema"]` gains the helpers, and the routine
    count in `test_there_are_30_routines` grows by their number. If #123 (adds `printf` to `stdioa`, 30 → 31) merges
    first, rebase and add on top of its count.
*   **D6 — AC 2 is an e2e test** (allocation is only observable on a booted machine): a small B program, built like
    `test_e2e_shared_modules`' program, allocates, frees, compacts, re-allocates and prints `mtotal` and pointers; the
    test asserts the relations (an allocation lowers `mtotal` by size + 4; free + compact leave it unchanged; a smaller
    or equal allocation after a free reuses the freed address; the data written survives). Area `bdos`, not `HAPPY`.
*   **D7 — A unit guard keeps `stdmem.b` free of `asm`** (source scan of `src/bdos/stdmem.b`, the same kind of check
    `test_bdos_modules` already does on B sources; it never parses docs).
*   **D8 — Design decision**: record the rule "library B code never reads registers left by a B expression; an assembly
    routine hands every value back as a call's return value, and no hidden state passes between helpers" with the
    stdmem helpers as its usage, as the next free
    `C` id in `docs/specs/memory/design-decisions.md` (C15 at the time of writing; take the next one if #123 used it).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Home of the helpers | `src/bdos/stdmema.basm`, prototypes in `stdmem.b` | D2 | module + B source |
| `mseek`'s second result | derived in B from the node's next field (no memory cell) | D3 (A1) | `malloc` |
| Allocator behaviour | identical to today (writes, pointers, `mtotal`) | D4 | `stdmem.b` |
| New e2e area | `bdos`, not in `HAPPY` | D6 | `src/tests/e2e_areas.py` |

### 3.2 Open Questions

No open questions. (Checked: the AC text, `stdmem.b`, `runtime.basm` `mseek`/`peek16`/`poke16`, #122's plan and C14,
`test_bdos_modules.py`, the allocator users. The `mseek` doc/code mismatch is resolved by following the code, §2.2.)

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Helpers in `stdmema.basm`, allocator rewritten in B | — | `High` |
| `T2` | e2e test of allocate / free / compact / `mtotal` | `T1` | `Medium` |
| `T3` | Docs, design decision, code-size record | `T1` | `Low` |

### T1 — Helpers in `stdmema.basm`, allocator rewritten in B

*   **Goal**: `stdmem.b` contains no `asm`; `malloc`, `mfree`, `mcompact`, `mtotal` are B using `poke16` and the new
    `stdmema` helpers (§2.4, D1–D4), with unchanged behaviour. Two helpers: seek-node and the stack pointer.
*   **Amended in**: `A1` (D3: no `sys_seektmp`, one seek helper, the end/fit rule in B).
*   **Depends on**: —
*   **Complexity**: `High` — every program that allocates (texted, calc, theodore, BDOS-side users if any) depends on
    it; a wrong store corrupts the heap.
*   **Pointers**: `src/bdos/stdmem.b`, `src/bdos/stdmema.basm`, `src/bdos/std.h` / `stda.basm` (`poke16`),
    `src/bc/runtime.basm` (`mseek`), `src/tests/test_bdos_modules.py`, `docs/03-compiler.md`
    (B syntax, flat `#link`), decision C14.
*   **Definition of Done**:
    *   no `asm` statement (text or raw-byte) in `src/bdos/stdmem.b`;
    *   the helpers exist as `.sect F_x` / `.global F_x` sections in `stdmema.basm`, each returning one value in `csci`;
        the module still assembles with `bc81asmc --obj` to an object of `F_` sections only;
    *   `poke16` is reachable from `stdmem.b` in the flat build and in `bc --obj` (check how the users include std
        before stdmem, and whether a repeated `#include std.h` is tolerated, before adding includes/links);
    *   heap writes, returned pointers and `mtotal` are the same as before (D4);
    *   `test_bdos_modules.py` lists the helpers under `stdmema` and its count matches;
    *   a unit guard (D7) fails if `asm` reappears in `stdmem.b`;
    *   the build (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`) succeeds and
        `python3 run_tests.py --group unit`, `--group e2e --tier happy` and `--group e2e --changed origin/master`
        pass (texted, calc, theodore scenarios included).
*   **Tests expected**: unit — the `asm`-free guard; the updated module table. Existing e2e of texted/calc/theodore
    must pass unchanged (they are the behaviour check).
*   **Tests to modify**:
    *   `src/tests/test_bdos_modules.py :: MODULES` (the `stdmema` entry gains the new helpers) — D5: the module now
        exports them by design; `test_every_module_assembles_to_an_object_of_global_f_sections` reads this table.
    *   `src/tests/test_bdos_modules.py :: BdosModulesTests.test_there_are_30_routines` — the count grows by the number
        of helpers (D5).

### T2 — e2e test of allocate / free / compact / `mtotal`

*   **Goal**: AC 2 — a booted-machine scenario that allocates, frees, compacts, re-allocates and checks `mtotal`.
*   **Depends on**: `T1`.
*   **Complexity**: `Medium`.
*   **Pointers**: `src/tests/test_e2e_shared_modules.py` and its program in `src/bc64/testdata/e2e/` (pattern for
    compiling and running a test program), `src/tests/e2e_harness.py`, `src/tests/e2e_areas.py`, README "Testing".
*   **Definition of Done**: a new `src/tests/test_e2e_*.py` module (and its B program in testdata) registered in
    `e2e_areas.py` under area `bdos`, not in `HAPPY`; it covers the relations of D6 and passes; the
    `src/tests` area-registration tests stay green.
*   **Tests expected**: e2e — `mtotal` drops by size + 4 per allocation at the end of the heap; `mfree` + compaction
    leave `mtotal` unchanged; an allocation that fits a freed chunk returns the freed address; data written into a
    chunk reads back after other allocations.
*   **Tests to modify**: None.

### T3 — Docs, design decision, code-size record

*   **Goal**: the docs describe the new helpers and the rule (D8); sizes are recorded.
*   **Depends on**: `T1`.
*   **Complexity**: `Low`.
*   **Pointers**: `docs/05-bdos.md` "Library modules" table (`stdmema.basm` row; prototype column: `stdmem.h` for
    `mhead`, `stdmem.b` for the helpers), `docs/specs/memory/design-decisions.md` (after C14),
    `scripts/code_size.py --record` (after a full build).
*   **Definition of Done**: the table row lists the helpers; a new decision (next free `C` id) states the rule, the
    node rule of D3 (A1) and the helper contracts; `src/bc/code_size.csv` has rows appended for the programs whose
    size changed (append-only, never edit old rows).
*   **Tests expected**: none (no tests that parse docs).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`.
*   **Unit**: `python3 run_tests.py --group unit < /dev/null`.
*   **e2e (development)**: `python3 run_tests.py --group e2e --tier happy < /dev/null` and
    `python3 run_tests.py --group e2e --changed origin/master < /dev/null`.
*   **Full (finalize only)**: `python3 run_tests.py < /dev/null`.
*   **Observable**: `grep -n asm src/bdos/stdmem.b` is empty; texted/calc/theodore goldens unchanged; the new e2e
    scenario passes.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | none left |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | helper names left to the agent within D2's rule |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2/T3 parallel after T1 |
| Required infra reflected | N/A | no toggles, no infra |

**Self-review note**: the delicate part is `mseek`'s real return contract (its doc comment disagrees with its code) and
which result `malloc` stores where. §2.4 is derived from the code: `csci` → `PlastNode`, `dsdi` → `PfirstFree`. The
agent should confirm it by tracing a run, not trust the comment. The stack-pointer helper must compensate its own return
address so `mtotal` stays the same. `test_bdos_modules.py` is also edited by #123 (in parallel); expect a trivial
merge on the table and count.

---

## 7. Amendment Log

| Amendment | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | owner: `sys_seektmp` in D3 is a hidden runtime dependency; make the behaviour explicit | accepted — the node alone determines both `mseek` results (fit: next ≠ 0; end: next = 0), verified in `runtime.basm` `mseek` | D3, §2.1 diagrams, §2.3, §2.4 seek-node + `malloc`, §3.1, D8 wording; T1 amended (2 helpers, no seek-second); T3 DoD wording |
