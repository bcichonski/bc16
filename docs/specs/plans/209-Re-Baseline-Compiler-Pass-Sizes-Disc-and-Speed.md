# Re-baseline the compiler pass sizes, disc space and speed from measured B tools Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**. It is a documentation/planning story: no tool code changes.
> The numbers below were measured for this plan on `origin/master` `8b362b4` (2026-12-02). The implementation agents
> re-run the measurement script and use its output; the numbers here are the expected values, not a substitute for it.

---

## 1. Problem Statement

*   **Context**: Doc 07 (`docs/analysis/07-self-hosted-compiler.md`) plans the BC64 compiler as three passes (BCC 17–21 KB,
    BCC2 23–27 KB, BCC3 11–13 KB) from "12 bytes per source line". BASM and BLINK, the first B tools of real size, came out
    2–3× bigger than planned (BLINK 27,217 B vs 8–11 KB; BASM needed two programs, `BASM.PRG` has 269 B left). Issues
    #106–#108 still carry the old numbers, doc 07 has a "superseded" banner over its density section, `bcc.bdd` has 179 free
    sectors, and no speed target exists. Phase 3.1 step 48a of `docs/analysis/08-self-hosted-roadmap.md`.
*   **Goal**: doc 07 carries measured density, a re-estimated size table per compiler program with a pass count that leaves
    at least 2 KB under 32,640 B per program, a disc plan for a compile, and a speed budget for `helloworld`; #106–#108 carry
    the same numbers; the decision is recorded in `design-decisions.md`.
*   **In scope**: doc 07, doc 08 (the 48a row stays unticked — the roadmap status PRs tick it — but the phase 4 table and
    the "decisions the owner still has to make" row change), `docs/analysis/README.md` if it repeats doc 07's numbers, a new
    decision `C20`, a reproducible measurement script, the size/disc/speed lines of #106/#107/#108.
*   **Out of scope**: any change to `src/` (tools, build scripts, manifests, discs), deciding #17/#136/#188/#207 (they stay
    their own steps; this plan only states how they move the numbers), renaming discs or creating the new compiler discs
    (that is #106's work), the bigger discs of #40.

### 1.1 Technical Summary

*   **Touched files**: `docs/analysis/07-self-hosted-compiler.md` (main), `docs/analysis/08-self-hosted-roadmap.md`,
    `docs/analysis/README.md` (only if it repeats the old numbers), `docs/specs/memory/design-decisions.md` (C20), new
    `docs/analysis/07-measurements/density.py`; GitHub issue bodies #106, #107, #108 (written by /grind at finalize from a
    drafted text file).
*   **New patterns**: none. **Infrastructure**: none.
*   **End state**: doc 07 plans the compiler as **six programs** (BCC … BCC6) at measured density, on **two compiler discs**
    (front end and back end) plus `bcc.bdd` for linking, with a speed budget of **30 M instructions to compile and 15 M to
    link `helloworld`**; #106–#108 say which programs each delivers and the budget each must meet.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

Docs only. The compiler pipeline being re-planned (doc 07 today vs. this plan):

```mermaid
flowchart LR
  B[NAME.B + .H] --> P1[BCC<br/>RDR+PRE] --> I[.I] --> P2[BCC2<br/>lexer] --> T[.TOK] --> P3[BCC3<br/>statements] --> S[.STM]
  S --> P4[BCC4<br/>expressions] --> E[.EXP] --> P5[BCC5<br/>resolver] --> IR[.IR] --> P6[BCC6<br/>code gen + BOFW] --> O[NAME.O]
  O --> L[BLINK] --> PRG[NAME.PRG]
```

Doc 07 today: `BCC` (= P1+P2) → `.TOK` → `BCC2` (= P3+P4+P5) → `.IR` → `BCC3` (= P6). `.TOK` and `.IR` keep the formats
doc 07 already defines; `.I`, `.STM` and `.EXP` are new boundaries (see §2.4).

### 2.2 External Contracts & Evidence

N/A — Internal story.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `docs/analysis/07-self-hosted-compiler.md` — "Short answers" (first row, verdict), "Code density of the current compiler" (+ the superseded banner), "Proposed architecture" (diagram, components table), "The compiler (BCC, BCC2, BCC3)" (pass table, rules: clean-up, "more passes are allowed"), "Memory budget of the compiler", "Disc cost of a compile", "Speed", "Which disc holds what", "What the compiler does" (commands), "Phased plan" (phase 4 row), "Risks and open questions" (pass-size and disc bullets), "Appendix: measurements" | the page this story re-plans | Change |
| `docs/analysis/07-measurements/density.py` | reproducible density / object-ratio measurement on a built tree (via `blink.link_program`) | New |
| `docs/analysis/08-self-hosted-roadmap.md` — phase 3.1 text, phase 4 table, "Decisions the owner still has to make" (#209 row) | roadmap that names the passes | Change |
| `docs/analysis/README.md` | analysis index; check for repeated doc 07 numbers (pass count, 12 B/line) | Change if needed |
| `docs/specs/memory/design-decisions.md` — Compiler section, after C19 | new decision C20 | New entry |
| GitHub #106, #107, #108 bodies (the "Roadmap context (phase 3.1)" checkbox and the old size/speed AC lines) | carry the new budget | Change (by /grind, see T4) |
| `src/bc/code_size.csv`, `src/blink.py`, `src/tests/e2e_harness.py`, `docs/06-bcc64.md` (BASM/BLINK timings and tables) | evidence sources only | Reference |

### 2.4 Key Algorithms & Behaviour

**Measurement method** (the script of T1 must reproduce it). On a fully built tree (`cd src && ./buildos && ./buildtools &&
./buildapps && ./makedisc`; `buildapps` runs `buildasm`), link each program with `blink.link_program(path)` and, per module,
sum the sizes of the **kept** sections (and of all sections). Pair each B module with its source (`src/bdos/X.b`, or
`src/bcc64/X.b`; the staged copies are in `src/build/asm/`) and count: all lines, code lines (not blank, not only a `//`
comment), and statements (`;` plus `if`/`while`/`else` outside strings and comments). Report bytes per line, per code line
and per statement, and the `.o`/code ratio from the module's `.o` file size against its total section size. Programs:
`bdos` (BDOS.SYS), `texted`, `ls`, `cp`, `format`, `cat`, `basm`, `basm2`, `blink`. A working draft of exactly this is at
`/tmp/claude-1000/-c-workspace/7084eb47-e8e8-445d-9a1d-da670e1d4304/scratchpad/m/density.py` (read it; the committed
script must be self-contained, take the `src` folder as an argument, print one table, and stay silent otherwise).

**Measured (2026-12-02, `8b362b4`)** — own code of the main module, linked:

| Program | Own code | Lines | Code lines | Statements | B/line | B/code line | B/statement |
|---|---|---|---|---|---|---|---|
| BLINK | 24,832 | 1,460 | 1,329 | 855 | 17.0 | 18.7 | 29.0 |
| BASM2 | 13,830 | 814 | 749 | 441 | 17.0 | 18.5 | 31.4 |
| BASM | 9,094 | 540 | 484 | 291 | 16.8 | 18.8 | 31.3 |
| shared PRE / RDR / BOFW / BASMI | 9,307 / 6,588 / 8,365 / 5,771 | 691 / 511 / 578 / 431 | | | 13.5 / 12.9 / 14.5 / 13.4 | | 25–28 |
| `texted` | 8,318 | 709 | 572 | 367 | 11.7 | 14.5 | 22.7 |
| `ls` / `cp` / `format` / `cat` | 2,103 / 1,657 / 5,154 / 2,117 | | | | 12.0 / 12.4 / 12.9 / 9.5 | | 21–26 |
| `bdio` (in BDOS.SYS) | 13,723 | 1,388 | 1,050 | 666 | 9.9 | 13.1 | 20.6 |

Findings that doc 07 must state:
1. The "~27–30 B per line" of #118 is **per statement**. Per source line (doc 07's unit: comments and blank lines
   included), tool code is **~17 B/line** (texted 11.7, so the old 12 held for app-style code). Density was 1.4× low.
2. The larger miss was the **line counts**: doc 07 estimated BASM's own parts at ~800 lines (operand parser, encoder, label
   table, driver) → `basm`+`basm2`+`basmi` are 1,785 (2.2×); BLINK 600–900 → 1,460 (1.6–2.4×); the shared modules
   RDR+PRE 350 → 1,202 (3.4×) and BOFW 150 → 578 (3.9×). A second calibration agrees: B is ~2–2.4× the line count of the
   host Python doing the same job (`blink.py` 547 code lines → `blink.b` 1,329; `bc81asmc` ≈ 1,600 → BASM's ≈ 3,200).
3. Base cost per program: runtime + libraries kept in BASM/BASM2/BLINK = **2.4–3.4 KB**; a binary intermediate format costs
   **~3.1–3.8 KB per side** (`basmi` kept 3,841 B in BASM, 3,099 B in BASM2).
4. `.o`/code: **1.35–1.45×** for `bc --obj` B modules (blink 33,642/24,832; basm2 18,683/13,830; texted 12,077/8,318;
   pre 13,372/9,307; rdr 9,436/6,588; bofw 11,738/8,365), against 1.7–1.9× for assembly sources (#115). #188 targets the
   assembly case.
5. Emulator speed today: **~0.49 M instructions per host second** (headless run, `--max-instructions` 5 M and 20 M on
   `basm.bdd`: 9.95 s and 40.9 s). BLINK linking a HELLO in its e2e test: 28.5 s for the whole session (boot, link, run).

**Estimation rule** (for code not written yet): doc 07's old line estimate × **2.0–2.5**, at **17 B per line**; measured
modules (RDR 6.6 KB, PRE 9.3 KB, BOFW 8.4 KB) at their measured size; plus per program the base (3.4 KB) and a driver
(old 50 lines → 1.7–2.1 KB); plus 2.5–3.5 KB per format reader and per writer. A program is planned when its **high**
estimate is ≤ 30,640 B (2 KB under the file limit).

**Components** (KB): lexer 8.5–10.6 · statements 10.2–12.8 · expressions 11.9–14.9 · symbols/scopes/frames/checks
8.5–10.6 · code templates 6.8–8.5 · raw `asm` 1.0–1.3.

**Doc 07's three programs at this rule** — none but the last fits:

| Program | Estimate | vs 30,640 B |
|---|---|---|
| BCC (RDR + PRE + lexer + `.TOK` writer) | 32.0–35.5 KB | over (it is BASM pass 1 plus a lexer; BASM pass 1 is 32,371 B) |
| BCC2 (reader + expressions + statements + symbols + `.IR` writer) | 40.7–50.8 KB | over the file limit |
| BCC3 (reader + templates + raw asm + BOFW) | 23.8–27.2 KB | fits |
| total | 96.5–113.5 KB | |

**Six programs (the plan):**

| Program | Content | Reads → writes | Estimate | Sectors | Headroom (high) |
|---|---|---|---|---|---|
| BCC | RDR + PRE (texted records, `#include`, `#define`, `#link`, `#code`/`#heap`/`#codelimit`) | `NAME.B` + `.H` → `NAME.I` (expanded lines with FILE/LINE markers) | 23.5–24.9 KB | 184–195 | ≥ 5.7 KB |
| BCC2 | lexer, identifiers interned | `.I` → `.TOK` (doc 07 format) | 18.6–23.1 KB | 146–181 | ≥ 7.5 KB |
| BCC3 | statements, declarations, blocks; each expression passed on as a bracket-matched token run | `.TOK` → `.STM` | 20.3–25.3 KB | 159–198 | ≥ 5.3 KB |
| BCC4 | expressions to postfix, host precedence and unary quirks | `.STM` → `.EXP` | 22.0–27.4 KB | 172–215 | ≥ 3.2 KB |
| BCC5 | function table, scopes, frame offsets, checks, calls spelled out, constant shortcuts | `.EXP` → `.IR` (doc 07 format) | 18.6–23.1 KB | 146–181 | ≥ 7.5 KB |
| BCC6 | code templates as bytes, raw `asm`, BOFW | `.IR` → `NAME.O` | 23.8–27.2 KB | 186–213 | ≥ 3.4 KB |
| total | | | 126.8–151.0 KB | 993–1,183 | |

Each program also has ≥ 13 KB of the 40,958 B user memory for its data and stack (largest code 27.4 KB).
**Merging** two neighbours is allowed once spikes measure that the merged program's code is ≤ 30,640 B: the formats are
the contract, so a merge only drops one writer/reader pair (−5 to −7 KB). The likeliest merge is BCC2+BCC3 (28.8–35.9 KB:
fits only if the lexer and statement code come in ~23 % under the high estimate). No five-program cut fits at the high
estimate; that is why six are planned.

**Levers** (what doc 07 must say about each):
- **#17 code model** (step 48b): doc 07 already says an inline variable access can't be shorter than today's 5 bytes
  (`mov a, off` + `cal`), so for size it counts as **0** until 48b's spike measures otherwise; it is a speed lever. If the
  spike shows a saving of X % of generated code, every own-code figure scales by (1 − X); ~23 % would allow the BCC2+BCC3
  merge.
- **C14 asm modules for hot loops**: hand-written assembly for character classification, name hashing and table scans;
  ~0.5–1.5 KB per program at most (an estimate, not measured), mainly a speed lever.
- **More passes (C16-style)**: each extra program costs ~10–12 KB of disc (base + driver + a writer/reader pair, ~80–95
  sectors), one program load, and one more temporary file.
- **#188** shrinks assembly objects (library `*a.o`, `RUNTIME.O`), not the passes; B objects are already 1.35–1.45×.

**Disc plan.** A disc gives 832 sectors to files (0–191 are the system area on every disc, D12). The six programs need
993–1,183 sectors, so they don't fit on one disc, with or without anything else:

| Disc | Drive | Holds | Used (est.) | Free (est.) |
|---|---|---|---|---|
| compiler front end (new; name chosen in #106) | A while compiling | BCC, BCC2, BCC3 + the nine library `.H` files (~95 sectors) | 584–669 | 163–248 |
| compiler back end (new; name chosen in #107) | A while compiling | BCC4, BCC5, BCC6 | 504–609 | 223–328 |
| `bcc.bdd` (as today, D16) | A while linking and editing | LS, CP, RM, TEXTED, BLINK, library `.O` files and `.H` files | 653 | 179 (measured) |
| work disc (`work.bdd`, D16) | B always | sources, project `.H`, temporary files, `.O`, `.PRG` | — | 832 at start |

A compile runs BCC–BCC3 with the front-end disc in A, then BCC4–BCC6 with the back-end disc in A, then BLINK with
`bcc.bdd` in A; B never changes. In e2e tests that is one emulator session per disc, with the work disc carried between
sessions. The bigger discs of #40 (80 × 32) would put every tool on one development disc; they are recorded as the way
to remove the swaps, not as a prerequisite.

**Temporary files** (on B; each pass deletes its input when it succeeds, so the peak is one pass's input + output + the
source + earlier `.O` files): ratios to the source size S — `.I` ≈ S plus the included headers' text, `.TOK` ≈ 0.5 of
`.I`, `.STM` and `.EXP` ≈ `.TOK`, `.IR` ≈ 0.5–1 S, `.O` ≈ 1.4 × the code. For `texted.b` (S = 18.8 KB, code 8.3 KB):
peak ≈ S + `.I` + `.TOK` ≈ 19 + 25 + 13 KB ≈ 57 KB ≈ 450 sectors of the 832; `TEXTED.O` ≈ 12 KB (measured 12,077 B).
These ratios are estimates; #106 measures `.I`/`.TOK` and #107 `.STM`/`.EXP`/`.IR`.

**Speed budget** (emulator instructions, so it doesn't depend on the host): compiling `helloworld.b` (17 lines + `std.h`
11 + `stdio.h` 21) through all six programs, program loads included, **≤ 30 M instructions** (≈ 60 s of host time at
today's 0.49 M/s); linking it with BLINK **≤ 15 M** (≈ 30 s; the measured HELLO link session, boot and run included, is
28.5 s ≈ 14 M). Derivation: BASM pass 1 costs 100–140 k instructions per code line (docs/06-bcc64.md), BASM2 ~100 k per
statement; ~35 code lines in BCC and ~30 statements per later pass give ~4–5 M + 5 × ~3 M, plus loads. **How it is
measured:** each pass's e2e test runs with `max_instructions` set to its share of the budget (BCC/BCC2 in #106, BCC3–BCC5
in #107, BCC6 + the full session in #108), so exceeding the budget fails the test; the PR records the host seconds of the
session run alone (`--jobs 1`). The `texted.b` compile time stays a recorded number in #108, not a budget.

**Issue updates (T4 → applied by /grind).** In each of #106/#107/#108: replace the old size line of the AC
(`17–21 KB` / `23–27 KB` / `11–13 KB`, and #108's `.O` 1.2–1.3× and `5–16 s` lines) and fill in the "Roadmap context
(phase 3.1)" checkbox with the concrete budget: which programs the issue delivers (#106: BCC + BCC2; #107: BCC3 + BCC4 +
BCC5; #108: BCC6), their size estimates and the ≤ 30,640 B rule, the disc each goes on, its share of the speed budget,
and the merge rule. Titles and the rest of the bodies stay.

---

## 3. Key Decisions & Assumptions

*   **D1 — Six programs.** Doc 07's three fail at measured density (BCC 32.0–35.5 KB, BCC2 40.7–50.8 KB); no five-program cut
    keeps 2 KB of headroom at the high estimate. Plan six, merge neighbours only on measurement. Recorded as C20.
*   **D2 — Pass names** `BCC`, `BCC2` … `BCC6`, in pipeline order (doc 07's rule: the first pass is the command the user
    types). The intermediate extensions `.I`, `.TOK`, `.STM`, `.EXP`, `.IR` (8+3 names).
*   **D3 — `.TOK` and `.IR` keep doc 07's formats**, so the planned oracles `bc --tok` (#130) and `bc --ir` (#131) stay
    valid. `.I`, `.STM`, `.EXP` are designed by #106/#107; whether they get host oracles too is #106/#107's call (doc 07
    says "each intermediate format can be tested on its own").
*   **D4 — Two compiler discs + `bcc.bdd`**, work disc in B (D16's layout extended); disc names chosen by #106/#107. #40
    removes the swaps later; not a prerequisite.
*   **D5 — Speed budget in instructions**: compile `helloworld` ≤ 30 M, link ≤ 15 M, enforced as e2e `max_instructions`.
*   **D6 — Density for planning: 17 B per source line** (~30 B per statement) for tool code; line estimates × 2.0–2.5.
*   **D7 — Decision id `C20`** (last compiler id is C19, #105). Check `origin/master` for a newer `### C20` right before the PR
    (parallel stories collide on ids); renumber if taken.
*   **Assumption A1 (owner decision, flagged):** the roadmap lists "number of compiler passes, where they go on disc, headroom
    per program, speed budget" as an owner decision for #209. The plan takes the conservative reading of the measurements
    (six programs, two compiler discs, no new prerequisite) and records it as C20 with "proposed in #209; the owner confirms
    on the PR". The PR asks the owner to confirm D1, D4 and D5 explicitly; a different choice comes back as an amendment.
*   **Assumption A2:** the issue bodies of #106–#108 are edited at finalize by /grind (outward-facing writes stay with the
    orchestrator, not a coding agent), from the drafted text of T4, replacing only the size/disc/speed lines and filling the
    phase 3.1 checkbox, each edit marked "(re-planned in #209)".
*   **Assumption A3:** estimates are given in KB = 1,000 B, rounded to 0.1; sector counts = ⌈bytes/128⌉; the limit is
    32,640 B and the planned maximum 30,640 B.
*   **Assumption A4:** helloworld's budget counts the six programs' loads and runs from the first command to the prompt after
    BCC6, without disc swaps (an e2e session per disc), and the link from `blink hello` to the prompt.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Planning density | 17 B/line (≈ 30 B/statement) | measured BLINK/BASM/BASM2 own code | doc 07, C20 |
| Line-count calibration | × 2.0–2.5 of doc 07's line estimates | BASM 2.2×, BLINK 1.6–2.4× | doc 07 |
| Headroom rule | high estimate ≤ 30,640 B | AC: ≥ 2 KB under 32,640 | doc 07, C20, #106–#108 |
| Pass count | 6 (BCC … BCC6), merge on measurement | §2.4 tables | doc 07, C20 |
| Discs | front-end disc, back-end disc, `bcc.bdd`; work disc in B | 993–1,183 sectors > 832 | doc 07, C20 |
| Speed budget | compile helloworld ≤ 30 M instr., link ≤ 15 M | §2.4 derivation | doc 07, C20, #106–#108 |

### 3.2 Open Questions

None blocking. D1/D4/D5 are owner-confirmable choices (A1), not open facts.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Measurement script and doc 07 density + appendix | — | `Medium` |
| `T2` | Doc 07: six programs, memory budget, disc plan, speed, risks | `T1` | `High` |
| `T3` | Decision C20, roadmap 08 and analysis README | `T1` | `Medium` |
| `T4` | Draft the #106–#108 issue updates | `T2` | `Low` |

### T1 — Measurement script and doc 07 density + appendix
*   **Goal**: commit `docs/analysis/07-measurements/density.py` (self-contained, `python3 docs/analysis/07-measurements/density.py src`
    prints the per-program/per-module table of §2.4 incl. `.o` ratios; no output besides the table; needs a built tree and says
    so if `blink.link_program` fails). Run it on a fully built tree. Rewrite doc 07 "Code density of the current compiler":
    the measured table (tools, shared modules, apps, bdio), findings 1–4 of §2.4, the planning rule (D6 + calibration), the old
    "12 bytes per line" kept only as history (one sentence: measured on texted in 2026-11, still right for app-style code).
    Remove the "Superseded (2026-12-02)" banner. Add the measurement to "Appendix: measurements" (commit, command, emulator
    speed method of finding 5).
*   **File pointers**: `docs/analysis/07-self-hosted-compiler.md` (sections "Code density…", "Appendix: measurements");
    draft script path in §2.4; `src/blink.py` (`link_program`, `Module.sections`, `Section.kept/size`).
*   **Definition of Done**: script runs on a built tree and its numbers match the doc table (the agent uses the script's
    output, not this plan's numbers, wherever they differ); doc 07 density section and appendix updated; no other section
    touched; `git diff --stat` shows only these two files (+ nothing under `src/`).
*   **Test expectations**: none (docs + a measurement script, like #34's spike scripts). It must not be picked up by
    `run_tests.py` (not named `test_*`, not under `src/`).
*   **Tests to modify**: None.
*   **Commands that must pass before returning**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` (if not
    built), `python3 docs/analysis/07-measurements/density.py src`, `python3 run_tests.py --group unit < /dev/null` from the
    repo root (expected green; docs only).

### T2 — Doc 07: six programs, memory budget, disc plan, speed, risks
*   **Goal**: make doc 07 plan the compiler as §2.4 says, consistently everywhere: "Short answers" first row and the verdict
    (six programs; why three don't fit); "Proposed architecture" diagram and command example (two compiler discs in A, work
    disc in B), components table (BCC…BCC6); "The compiler" section: pass table with the six programs, the new `.I`/`.STM`/
    `.EXP` boundaries described at the level of the existing `.TOK`/`.IR` subsections (purpose and content only — their byte
    formats are #106/#107's work), clean-up rule (each pass deletes its input on success), "more passes are allowed" →
    merge rule; "Memory budget of the compiler": the doc-07-three vs six-program tables with estimates, sectors and headroom,
    the component estimates, the levers paragraph (#17, C14, more passes, #188); "Disc cost of a compile": temporary-file
    ratios, the texted example, `.o` ratio 1.35–1.45× for B objects; "Which disc holds what": the disc table and the
    compile/link sequence with disc changes, #40 as the way to one disc; "What the compiler does": commands `bcc` … `bcc6`;
    "Speed": the budget and how it is measured (D5, A4); "Phased plan" phase 4 row and "Risks and open questions"
    (pass sizes now measured-based; the development-disc bullet replaced by the disc plan; the decided list gets the
    2026-12-02 item pointing to C20). Update the page's date line. Leave BASM/BLINK/object-format sections alone except for
    numbers that are now wrong because of this story.
*   **File pointers**: `docs/analysis/07-self-hosted-compiler.md` (sections listed in §2.3); §2.4 of this plan; `docs/06-bcc64.md`
    (BASM rates, BLINK times); T1's script output.
*   **Definition of Done**: every AC of #209 about doc 07 is visibly met (measured density replaces 12 B; new size table with
    the pass count and ≥ 2 KB headroom per program; a disc plan naming the disc of each pass, BLINK, the libraries and the
    temporary files, with free sectors; a speed budget for helloworld). No remaining statement in doc 07 that the compiler
    has three passes, or that cites 12 B/line or 17–21/23–27/11–13 KB as the plan (history mentions are fine and say so).
    Links inside the page still resolve (anchors of renamed headings updated everywhere in `docs/`).
*   **Test expectations**: none (docs).
*   **Tests to modify**: None.
*   **Commands that must pass before returning**: `grep -n "3-pass\|three passes\|12 bytes per\|17–21\|23–27\|11–13" docs/analysis/07-self-hosted-compiler.md`
    shows only lines that are explicitly history; `grep -rn "07-self-hosted-compiler.md#" docs/` anchors exist.

### T3 — Decision C20, roadmap 08 and analysis README
*   **Goal**: add `### C20. The BC64 compiler is planned as six programs on two compiler discs, at measured density (#209)` after C19
    in the Compiler section of `design-decisions.md`, in the file's Purpose / Rationale / Usage style: the density and
    calibration (D6), the six programs and the merge rule (D1–D3), the disc plan (D4), the speed budget (D5), "proposed in
    #209; the owner confirms on the PR" (A1). In doc 08: phase 3.1 intro/48a row wording if it states the plan as open,
    the phase 4 table (step 50 #106 → BCC + BCC2, 52 #107 → BCC3–BCC5, 53 #108 → BCC6), phase 4 exit unchanged in intent
    (`.TOK`, `.IR` and `.o` byte-identical), the "Decisions the owner still has to make" #209 row → proposed in C20 (owner
    confirms). Do **not** tick step 48a's Done column. `docs/analysis/README.md`: update any repeated doc 07 numbers (pass
    count, 12 B/line, pass sizes); otherwise leave it.
*   **File pointers**: `docs/specs/memory/design-decisions.md` (C19 at the end of "Compiler"); `docs/analysis/08-self-hosted-roadmap.md`;
    `docs/analysis/README.md`; §2.4 / §3 of this plan.
*   **Definition of Done**: C20 present and consistent with §3.1; check `git fetch && git show origin/master:docs/specs/memory/design-decisions.md | grep "### C20"`
    first and use the next free id if C20 was taken (report it); 08 and README consistent with doc 07's new plan.
*   **Test expectations**: none (docs).
*   **Tests to modify**: None.
*   **Commands that must pass before returning**: `python3 run_tests.py --group unit < /dev/null` (expected green).

### T4 — Draft the #106–#108 issue updates
*   **Goal**: write `docs/specs/plans/209-Re-Baseline-Compiler-Pass-Sizes-Disc-and-Speed.issue-updates.md` with, per issue
    (#106, #107, #108), the exact old lines to replace and the new lines (Markdown, ready to paste), per §2.4 "Issue updates"
    and A2. Read the current bodies with `gh issue view N -R bcichonski/bc16 --json body` (with `GH_TOKEN="$GITHUB_PERSONAL_ACCESS_TOKEN"`)
    — read only; **never edit an issue**. Numbers must match doc 07 after T2.
*   **File pointers**: doc 07 after T2; §2.4 of this plan.
*   **Definition of Done**: the file lists, for each issue, every old size/speed/`.O`-ratio line found and its replacement, and
    the filled phase 3.1 checkbox text; nothing else in the issues is touched.
*   **Test expectations**: none.
*   **Tests to modify**: None.

---

## 5. Verification

*   Docs-only diff: `git diff --stat origin/master` lists only `docs/` files (no `src/`).
*   `python3 docs/analysis/07-measurements/density.py src` on a built tree reproduces doc 07's density table.
*   `python3 run_tests.py < /dev/null` (full suite, once before the PR) stays green — nothing executable changed.
*   Review against #209's AC 1–6 (AC 5 is met when /grind applies T4's text to #106–#108; AC 6 by C20).

---

## 6. Fact-Integrity Checklist

| Check | Status |
| :--- | :--- |
| Every number in §2.4 comes from a measurement in this run or a cited doc/issue | Yes |
| Estimates are labelled as estimates, with their rule | Yes |
| No AC dropped or reinterpreted | Yes — AC 6 is conditional ("any decision the owner takes"): C20 is written as proposed, flagged in the PR (A1) |
| Owner decisions flagged, not silently taken | Yes (A1) |
| No `src/` change | Yes |
| Every task has DoD and Tests to modify | Yes |

Self-review: the six-program cut follows from the estimation rule; if T1's script shows materially different numbers
(> 10 % off on BLINK/BASM density), T2 uses the script's numbers and the tables move with them — the pass count only changes
if a five-program cut then fits at the high estimate (report it as `Blocked (SPEC: …)` in that case).

---

## 7. Amendment Log

| Rev | Date | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- |
