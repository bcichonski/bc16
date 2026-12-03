# Code Model Spike: Cheaper Variable Access without a Runtime Call (#17) Plan

**Plan Status**: `DRAFT - BLOCKED`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It has no implementation code, pseudocode or line numbers.
> The implementation agent works out the **how** against the live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: every B variable read or write is `mov a, off` + `cal :stackvar8gt*/st*` (5 B), and the runtime works out
    `sys_stackhead ± off` on every access. #209 measured variable access at **~36 % of generated code** (21.2 % writes and argument
    stores, 14.5 % reads; doc 07, "Where the generated code goes"). The issue's first version (2024 analysis, problem 3) asked to
    keep the frame base in a register (`dsdi`) and inline the access. On 2026-12-02 the owner moved #17 into phase 3.1 as
    **step 48b**: *"a spike that measures the saving on BASM, BLINK, `texted` and `bdos` (`code_size.csv`), then an owner decision:
    do it before #106, or record that it is not done. The numbers feed #209."* The issue also asks for the **ABI cost** (G16 is
    frozen; `runtime.basm`, `printf`, the library and tool `.basm` modules follow it).
    Since then (2026-12-03) the owner added the code-size step #211–#214 (48g–48j). **#214 is the runtime-call answer to #17's
    size question** (3-byte `cal :sv_gt16_3` entries with the offset built in). 48b stays the decision on an **inline/register** model.
*   **Goal**: give the owner the numbers to make the 48b decision. For each candidate code model: bytes on BDOS.SYS, BASM, BASM2,
    BLINK and texted, emulator instructions per access and per real run, and the ABI and toolchain cost. Then a recommendation.
    The decision itself belongs to the owner (doc 08, "Decisions the owner still has to make").
*   **In scope**: measurement scripts (docs tools, like `docs/analysis/07-measurements/generated.py`); prototype access sequences
    assembled with `bc81asmc` in a temp folder; an ABI inventory of the `.basm` modules; a write-up in doc 07 with a recommendation.
*   **Out of scope (deviates from AC 1–3, see D1)**: changing the compiler's code generation, goldens, `code_size.csv` rows,
    `docs/03-compiler.md`, `src/bc/CLAUDE.md` and design decisions. Those follow only if the owner chooses to do the inline model.
    They would then be a follow-up implementation (this issue re-planned, or a new issue), after #211/#212, which change the frame
    layout the inline sequences would address.

### 1.1 Technical Summary

*   **Touched areas**: `docs/analysis/07-measurements/` (new scripts), `docs/analysis/07-self-hosted-compiler.md` (new section with the
    results), `docs/analysis/08-self-hosted-roadmap.md` (48b row: "spike done, owner decides" only). No production source changes.
*   **New patterns**: none. The scripts follow `generated.py` (temp-folder builds, listing-based classification, nothing written to `src/`).
*   **Infrastructure changes**: none.
*   **End state**: doc 07 has a "Code model (#17)" table (bytes and instructions for today's model, #214, and the inline models I1/I2)
    plus an ABI-impact list, and a recommendation the owner can accept or reject in the PR.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

| Area | Owner |
| :--- | :--- |
| `src/bc` code generation, `runtime.basm` | bcichonski |
| `src/bdos/*a.basm`, `src/bcc64/*a.basm` | bcichonski |

```mermaid
flowchart LR
  B[B sources: bdos, texted, basm, basm2, blink] -->|bc flat, temp folder| L[listing .lst]
  L --> S[static census: accesses by kind, size, offset]
  P[prototype access sequences per model] -->|bc81asmc| SZ[bytes and instructions per access]
  S --> T[projected bytes per program per model]
  SZ --> T
  E[emulator runs: BLINK HELLO, BASM small file, texted session, bdos ls] --> D[dynamic access counts]
  D --> I[instructions per run per model]
  A[.basm modules] --> ABI[dsdi use across calls inventory]
  T --> R[doc 07: Code model #17 + recommendation]
  I --> R
  ABI --> R
```

### 2.2 External Contracts & Evidence

N/A — Internal story.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| What #17 delivers | Issue AC 1–3 (2024): inline access implemented, goldens updated, docs describe the new model | Issue "Roadmap context" (2026-12-02) and doc 08 step 48b: spike, then an owner decision | The AC assumes the decision was "do it" | Follow the roadmap (newer, owner-written): spike + recommendation. AC 1–3 are deferred until the owner decides (D1), flagged in the PR. |
| Is inline smaller? | Issue: "programs are smaller and faster" | ISA facts (§2.4): no displacement addressing; `add dsdi, imm16` is 5 B, a word load through `#dsdi` is 7 B | A desk estimate puts an inline access at 16–27 B against 5 B (today) and 3 B (#214) | The spike measures it with assembled sequences; the write-up states the result as it is, even if it contradicts the issue's premise. |
| G16 compatibility | G16 / doc 07: "inline variable access only changes how generated code reads variables, so it stays compatible" | G4: `dsdi` is the second operand / address register in all generated code and asm modules | A reserved `dsdi` frame base changes G4 inside every B function | I1 (no reserved register) keeps G4 and G16. I2 (reserved `dsdi`) is measured with its G4 cost; T3 lists the modules affected. |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `docs/analysis/07-measurements/generated.py` | Builds BLINK/BASM/BASM2/texted flat in a temp folder and classifies listing bytes; has the variable-read offset histogram | Reference / reuse (import or copy helpers; do not change its output) |
| `src/bc/runtime.basm` (`stackvar8gt8/16`, `stackvar8st8/16`, `stackvarget*/set*`, `stackoffsclc8`, `peek16`, `poke16`) | Today's access routines; their instruction count per call is the "today" speed baseline | Reference |
| `src/bc/bc_ast.py`, `src/bc/bc.py` | Where accesses are emitted (`Context`, variable read/write, `push_scope`/`pop_scope`) | Reference only |
| `src/bc8183_isa.py` (`FORMS`, `REGISTERS`, `PAIRS`) | Instruction lengths and the register set the inline sequences can use | Reference |
| `src/bc64/` emulator, `tests/e2e_harness.py` | Headless runs to count executed instructions and calls to `stackvar*` | Reference (drive from a script; no change) |
| `git show 7cb3073:docs/specs/plans/34-hot-path/dyncount.py` | #34's dynamic-count tool (calls per routine, instructions per call) on a closed spike branch | Reference / adapt |
| `src/bc/runtime.basm`, `src/bdos/*a.basm`, `src/bcc64/basma.basm`, `basm2a.basm` | Hand-written code that follows G4/G16 | Inventory for I2 (T3) |
| `docs/analysis/07-self-hosted-compiler.md` | Holds "Where the generated code goes" and the levers list | Change: new "Code model (#17)" section, levers line updated with the numbers |
| `docs/analysis/08-self-hosted-roadmap.md` | Step 48b row and "Decisions the owner still has to make" | Change: note "spike done (PR), owner decides" only, no decision written |

### 2.4 Key Algorithms & Behaviour

**Verified ISA facts** (`src/bc8183_isa.py`): the registers are `a f cs ci ds di ss si pc`; the memory pairs are `csci`, `dsdi`, `sssi`
(`sssi` is the CPU stack). Memory access is only `mov r, #pair` / `mov #pair, r` (2 B), with no displacement. `add pair, 0xHHHH` is
5 B, `add pair, pair2` 3 B, `inc pair` 3 B, `mov r, 0xHH` 2 B, `psh`/`pop` 1 B, `cal :label` 3 B.

**Candidate models** (all measured for 8- and 16-bit reads and writes, short offsets):

| Model | Idea | ABI |
| :--- | :--- | :--- |
| `T0` today | `mov a, off` + `cal :stackvar8*` (5 B) | G16 as is |
| `R1` #214 | `cal :sv_gt16_<off>` entry with the offset built in (3 B); long offsets keep T0 | G16 as is (a runtime change only) |
| `I1` inline, base in memory | load `sys_stackhead` into a pair, add the offset, load or store: no runtime call, no reserved register | G4 and G16 unchanged |
| `I2` inline, base in `dsdi` | `dsdi` holds the frame base during a function, accesses add the offset to a copy; every use of `dsdi` as an operand (G4) saves and restores it; calls restore it after return | G4 changes inside B functions; G16 unchanged if the callee reloads its base (doc 07 claim, to verify in T3) |

The scripts take each model's sequences as **assembled by `bc81asmc`** (bytes) and **run in the emulator** (instructions), never as
hand-counted numbers. The desk estimate in §2.2 (I1 ≈ 27 B, I2 ≈ 16 B per word read, plus I2's save/restore of `dsdi` around operand
uses) is a hypothesis for the spike to confirm or refute.

**Projection rule (static):** for each program, the census counts accesses by kind (read/write × 8/16 bit) and offset class (short
positive, short negative, long). Projected bytes per model = today's program bytes − Σ(accesses × today's access size) + Σ(accesses ×
model size for that kind/class); I2 also adds its per-function prologue cost and its `dsdi` save/restore cost, counted from the listing
(the places where generated code loads `dsdi` as an operand). Programs measured: BDOS.SYS, BASM, BASM2, BLINK, texted (the four of
`generated.py` plus bdos), own functions **and** linked library B code (the decision applies to all generated code).

**Speed rule (dynamic):** instructions per access per model (from the emulator), times the dynamic access counts of real runs: BLINK
linking HELLO, BASM on a small `.bas`, a short texted session and `ls` under bdos (whichever of these the existing e2e tests already
drive; reuse their inputs). Report the share of all executed instructions that variable access takes today, and what each model
would save. This feeds C20's speed budget.

**Baseline caveat:** the measurements are on today's frame layout. #211 removes the negative offsets (callee owns the frame) and
#212 hoists block locals; both change the offset histogram. The write-up states the result on today's layout and how #211/#212
are expected to shift it (negative offsets become positive, short-offset share rises), without re-measuring after them.

---

## 3. Key Decisions & Assumptions

*   **D1 — The story is a spike plus a recommendation; no code model change in this run (deviates from AC 1–3).** The issue's roadmap
    context (2026-12-02) and doc 08 make #17 an owner decision ("spike, then decide"). AC 1 (inline access implemented), AC 2 (goldens,
    full rebuild) and AC 3 (`docs/03-compiler.md`, `src/bc/CLAUDE.md`, `design-decisions.md` describe the new model) only apply if the
    owner chooses the inline model. The PR states this deviation; the issue stays open until the owner decides.
*   **D2 — Measure four models: T0, R1 (#214), I1, I2.** R1 is in because #214 is the runtime-call alternative and the issue says
    "#17 builds on this or replaces it"; I1 because it keeps G4/G16 (preferred by the issue); I2 because it is the issue's own proposal.
*   **D3 — Bytes from the assembler, instructions from the emulator.** Same approach as #34 and `generated.py`: prototypes assembled
    in a temp folder, nothing written to `src/`.
*   **D4 — Scripts live in `docs/analysis/07-measurements/`, no tests.** They are measurement tools like `generated.py` and
    `density.py` (no tests exist for those); no test may pin doc text or numbers (owner rule, #5).
*   **D5 — Preliminary recommendation (to be confirmed by the numbers):** record #17 as **not done for size**: R1 (#214) is the size
    lever, and every inline sequence on this ISA is larger than a 3–5 B call. Whether an inline model is worth it **for speed** in
    hot code is left to C14's hand-written `.basm` modules (BCC2's first remedy), not a compiler-wide code model. The write-up
    replaces this with whatever the measurements show.
*   **Assumption A1 — Prototype sequences are "best reasonable", not optimal.** The agent writes the shortest sequence it can for each
    model and kind; the write-up shows them, so the owner can judge them. (Linked to OQ-1: the owner reviews the plan.)

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Programs measured | BDOS.SYS, BASM, BASM2, BLINK, texted | Issue: "BASM, BLINK, texted and bdos"; BASM2 is in `generated.py` and is the BCC2-like tool | T1/T2 scripts |
| Short offset | \|off\| ≤ 127 (the `stackvar8*` range) | That is today's short form; R1 uses its own smaller set (#214 picks N after #211) | T1 |
| R1 entry set for the estimate | offsets 0–7, 8/16-bit, read and write | #214 issue: 60–64 % of BLINK offsets are 0–7 | T1 |
| Output | Markdown tables printed by the scripts, copied into doc 07 | Like `generated.py` | T4 |

### 3.2 Open Questions

| Question | Impact if wrong | Resolution Attempt | Owner / Follow-up |
| :--- | :--- | :--- | :--- |
| **OQ-1** Owner review of this plan (owner rule from #209: an owner-decision story stops after the plan). Is the spike scope right: four models T0/R1/I1/I2, five programs, measured on today's frame layout before #211/#212? | Measuring the wrong models, or on a layout #211 is about to change, wastes the spike | AC and roadmap text set "spike, then decide" but not the models or the baseline timing; doc 08 says 48b–48f can run in parallel with 48a, and 48g–48j run in order after 48a | bcichonski, in this draft PR |
| **OQ-2** Run the spike now (today's layout), or after #211/#212 (the layout the code would really use)? Recommended: now, since the desk estimate already shows the inline sequences are 3–9× a call, so the layout change can't flip the size result, only the offset shares | If the owner wants the inline model for speed, its sequences depend on #211's frame layout and should be measured after it | Doc 08 orders 48g–48j "in order" but doesn't place 48b against them; #214 says "#17 builds on this or replaces it" | bcichonski |
| **OQ-3** Is speed a criterion for 48b, or only size? The issue says "smaller and faster"; the roadmap asks for "the saving on" the programs (size, `code_size.csv`) | If only size counts, T2 (dynamic counts) can be dropped and D5's answer is nearly settled by the desk estimate | C20 has a speed budget (helloworld ≤ 30 M instructions), so speed matters to phase 4, but 48b's wording only names sizes | bcichonski |

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Static census and size projection per code model | — | `Medium` |
| `T2` | Dynamic access counts and instructions per model | — | `Medium` |
| `T3` | ABI impact inventory for a reserved `dsdi` frame base (I2) | — | `Low` |
| `T4` | Write-up in doc 07, recommendation, roadmap note | `T1`, `T2`, `T3` | `Medium` |

### T1 — Static census and size projection per code model

*   **Goal**: a script that prints, for BDOS.SYS, BASM, BASM2, BLINK and texted, the variable-access census and the projected program
    size under T0, R1, I1 and I2.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `docs/analysis/07-measurements/generated.py` (build in temp folder, listing parsing, offset histogram), `src/bc/runtime.basm`
    (`stackvar*`), `src/bc8183_isa.py`, `src/bdos/bdos.b` and `src/bcc64/*.b`, `src/bcc.bddmanifest` / `src/basm.bddmanifest` for what is built.
*   **Definition of Done**:
    *   New `docs/analysis/07-measurements/codemodel.py`, usage in its docstring, runnable as `python3 docs/analysis/07-measurements/codemodel.py src`
        on a fully built tree; writes nothing under `src/`.
    *   Prototype access sequences for each model and kind (read/write × 8/16, short positive and negative offset; R1 and the I-models'
        long-offset fallback = T0) are assembled with `bc81asmc` and their byte sizes taken from the assembler, not typed in. The
        sequences are printed with the results.
    *   Per program: accesses by kind and offset class (whole program, own functions and libraries separately), today's bytes spent on
        access, projected total bytes per model, and the delta in B and %. I2 includes its prologue and `dsdi` save/restore cost.
    *   Today's totals match `src/bc/code_size.csv`'s latest row for each program it covers (sanity check printed).
*   **Tests expected**: none (docs tool, D4). Verified by running it on a full build; output pasted into the T4 write-up.
*   **Tests to modify**: None

### T2 — Dynamic access counts and instructions per model

*   **Goal**: a script that runs real workloads in the emulator, counts executed `stackvar*` calls by kind, and reports executed
    instructions per access for each model and the projected share of all executed instructions.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `git show 7cb3073:docs/specs/plans/34-hot-path/dyncount.py` (#34's method), `tests/e2e_harness.py` (`run_session`,
    existing inputs of the BLINK, BASM and bdos e2e tests), `src/bc64/` (instruction stepping), `src/bc/runtime.basm`.
*   **Definition of Done**:
    *   New `docs/analysis/07-measurements/codemodel_dyn.py`, docstring usage, runnable on a fully built tree; temp folder only.
    *   Workloads: BLINK linking HELLO, BASM on a small file, a short texted session, `ls` under bdos (reuse inputs from existing e2e
        tests). Each run reports total instructions, `stackvar*` calls by kind and instructions spent in them (today).
    *   Instructions per access for each model measured by running the prototype sequences of T1 (or equivalent ones) in the emulator.
    *   Table: per workload, today's instructions vs. projected under R1, I1, I2.
    *   Run time stays reasonable (each workload in tens of seconds; skip a workload rather than add a multi-minute run, and say so).
*   **Tests expected**: none (docs tool, D4).
*   **Tests to modify**: None

### T3 — ABI impact inventory for a reserved `dsdi` frame base (I2)

*   **Goal**: a list of every hand-written assembly routine that would be affected if `dsdi` held the frame base inside B functions,
    and what each needs; plus whether BASM, BLINK and BOF (G15) are affected, and whether G16 can stay unchanged.
*   **Depends on**: —
*   **Complexity**: `Low`
*   **Pointers**: `src/bc/runtime.basm`, `src/bdos/*a.basm`, `src/bcc64/basma.basm`, `basm2a.basm`, bcOS routines called from B through
    `os_metacall` (`src/bc81asmc/bcOS/bcos.basm`), G4/G16 in `docs/specs/memory/design-decisions.md`, doc 07 "The calling convention
    becomes an ABI".
*   **Definition of Done**:
    *   A markdown table (kept for T4, e.g. `docs/analysis/07-measurements/codemodel-abi.md` or inline in T4's section): module,
        routine, uses/clobbers `dsdi` (yes/no), called from B or calls B, what I2 needs (nothing / caller reloads base / routine
        rewrite).
    *   A short conclusion: can I2 keep G16 by reloading the base after every call (cost counted in T1), or does it need a new ABI
        version with G4/G16 amended; BASM/BLINK/BOF affected or not, with the reason.
    *   Facts only from the sources (grep/read); every "clobbers" claim names the instruction or the called routine.
*   **Tests expected**: none.
*   **Tests to modify**: None

### T4 — Write-up in doc 07, recommendation, roadmap note

*   **Goal**: doc 07 has a "Code model (#17)" section with T1–T3's results and a recommendation; doc 08 notes the spike is done.
*   **Depends on**: `T1`, `T2`, `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/analysis/07-self-hosted-compiler.md` ("Where the generated code goes", the levers list, "Appendix:
    measurements"), `docs/analysis/08-self-hosted-roadmap.md` (48b row, "Decisions the owner still has to make").
*   **Definition of Done**:
    *   New section: the four models with their prototype sequences, the per-program size table, the per-workload instruction table,
        the ABI table and conclusion, the baseline caveat (#211/#212), and a recommendation (D5, replaced by what the numbers show).
    *   The levers bullet for #17 in doc 07 points at the section and states the measured result in one line.
    *   Doc 08: the 48b row and the decisions row say "spike done (#17 PR), owner decides"; no decision is written as made, no other
        issue is edited.
    *   No design decision is added or amended (that waits for the owner).
    *   Docs style matches the surrounding text; lines wrapped like the rest of the file.
*   **Tests expected**: none; `python3 run_tests.py --group unit` stays green (no source change).
*   **Tests to modify**: None

---

## 5. Verification

*   **Scripts**: on a full build (`cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`), both scripts run
    to completion and `git status` shows no change under `src/`.
*   **Sanity**: T1's "today" totals equal `src/bc/code_size.csv`'s latest rows; T2's instruction totals are in the same range as
    C20's measured figures for the same workloads where they exist.
*   **Tests**: `python3 run_tests.py --group unit`; full `python3 run_tests.py < /dev/null` once before the PR (no source change, so
    it must be green as on master).
*   **Observable**: doc 07's new section, with a recommendation the owner can accept or reject.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal |
| Evidence sources are reproducible | N/A | Internal |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A1 → OQ-1 |
| No unresolved Open Questions (for `FINAL`) | No | OQ-1–OQ-3 are for the owner; plan is `DRAFT - BLOCKED` by design (owner-decision story) |
| Each Decision states a single committed approach | Yes | D5 is a preliminary recommendation, explicitly replaced by the measured result |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T1–T3 are parallel; T4 joins them |
| Required infra reflected | N/A | No toggle, no infra |

**Self-review note**: The ISA facts (no displacement addressing, 5-byte `add pair, imm16`, 2-byte memory moves, only `csci`/`dsdi`
usable as data pairs) make an inline access larger than today's 5-byte call. So the issue's premise "smaller and faster" probably
holds for speed only, and #214 already takes the size lever. The plan therefore measures instead of implementing, and leaves the
decision to the owner as the roadmap asks. Take care that prototype sequences are assembled and run, not hand-counted, and that the
write-up doesn't present a recommendation as a decision.

---

## 7. Amendment Log

| Revision | Date | Requested by | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
