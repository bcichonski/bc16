# #209 issue updates for #106, #107, #108 (T4)

**Status**: drafted by T4 (Plan Revision A2). Not applied. `/grind` applies this text to the issue bodies only after the
owner approves the plan (Assumption A2). Nothing here edits an issue.

**Source**: doc 07 (`docs/analysis/07-self-hosted-compiler.md`, sections "The compiler (BCC, BCC2, BCC3)", "Memory budget
of the compiler", "Which disc holds what", "Speed") is the source of truth for every number below. The old lines were read
from the live bodies on 2026-12-03 with `gh issue view N -R bcichonski/bc16 --json body` (read only).

**Rules applied**

*   Exactly three programs: BCC (#106), BCC2 (#107), BCC3 (#108). No fourth program.
*   Each program has a hard budget of 30,640 B. Over budget: the issue fails back to the owner.
*   Post-lever size estimates are the "After #211–#214" column of doc 07, high estimate at the end of each range.
*   Disc: one logically double-sided development disc (#216) in drive A, read only; work disc in B holds the sources, headers,
    temporary files, objects and the `.PRG` of a project; no disc swap.
*   Speed: instruction budgets from doc 07 (BCC ≤ 12 M, BCC2 ≤ 10 M, BCC3 ≤ 8 M; whole `helloworld` compile ≤ 30 M;
    link ≤ 15 M), enforced as e2e `max_instructions`.
*   Titles, Use case, Proposal (apart from the lines listed here), Depends-on entries other than the new ones, and the
    rest of each body stay as they are. Each new line is marked "(re-planned in #209)".

---

## #106 — BCC (`BCC.PRG`, lexer and preprocessor)

### 1. Proposal, "Input" bullet: disc sentence

Old (quoted from the body):

> files are searched on the main file's drive, then on A.

New (re-planned in #209):

> files are searched on the main file's drive (the work disc, B), then on A (the development disc, read only; no disc
> swap during a compile). (re-planned in #209)

### 2. Proposal, "Output" bullet: disc sentence

Old:

> **Output:** `NAME.TOK` on the drive of `NAME.B`, in the format of the design page.

New:

> **Output:** `NAME.TOK` on the work disc (B), the drive of `NAME.B`, in the format of the design page. The development
> disc (A) is only read. (re-planned in #209)

### 3. Proposal, spike paragraph: own-code estimate

Old:

> **Start with a spike:** build the reader, the lexer and the `#define` table and measure the size before the rest. The
> design estimates 8 KB of own code; if it is far over, the estimates for BCC2 are wrong too.

New:

> **Start with a spike:** build the reader, the lexer and the `#define` table and measure the size before the rest. The
> re-planned estimate for BCC is 22.0–25.9 KB in total after the code-size step #211–#214 (lexer 5.5–7.4 KB of own code;
> RDR and PRE at their measured sizes). If the spike is far over that, the estimate for BCC2 is wrong too: report it to the
> owner, do not add a fourth program. (re-planned in #209)

### 4. Acceptance criterion, size

Old:

> - [ ] `BCC.PRG` size and run-time data use are recorded against the estimate (17–21 KB in total).

New:

> - [ ] `BCC.PRG` size and run-time data use are recorded against the estimate of 22.0–25.9 KB in total after #211–#214
>   (172–203 sectors), with at least 4.7 KB under the hard budget of 30,640 B. Over 30,640 B, this issue fails back to the
>   owner. (re-planned in #209)

### 5. Acceptance criterion, speed (new line)

Added (no old line; the body had no speed criterion):

> - [ ] e2e: the BCC step of the `helloworld` compile runs with `max_instructions` 12 M (speed share of BCC; the whole
>   compile of `helloworld` is ≤ 30 M). (re-planned in #209)

### 6. Depends on (new entry)

Added:

> - #211–#214 (the code-size step, roadmap 48g–48j) and #216 (the double-sided development disc), both before this pass is
>   written. (re-planned in #209)

### 7. Context, roadmap paragraph: size sentence

Old:

> Phase 3.1 (#209) re-plans this pass before it starts. The size estimate above comes from doc 07's 12 B per line, but BASM
> and BLINK measured 2–3× more.

New:

> Phase 3.1 (#209) re-planned this pass before it starts. The size estimate above (17–21 KB, from doc 07's 12 B per line)
> is superseded: BASM and BLINK measured 2–3× more, and the re-planned numbers are in the checkbox below.
> (re-planned in #209)

### 8. "Roadmap context (phase 3.1, 2026-12-02)" checkbox: filled text

Old:

> - [ ] The size, disc and speed budget from #209 is met (pass count, at least 2 KB under 32,640 B, the disc the pass goes on).

New (re-planned in #209):

> - [ ] The size, disc and speed budget from #209 is met:
>   - **Pass:** BCC, one of exactly three programs (BCC, BCC2, BCC3). No fourth program.
>   - **Size:** 22.0–25.9 KB after the code-size step #211–#214 (172–203 sectors). Hard budget 30,640 B per program, which
>     is at least 4.7 KB under the 32,640 B file limit at the high estimate. Over budget: this issue fails back to the owner.
>   - **Prerequisites:** #211–#214 and #216 before the program is written.
>   - **Disc:** `BCC.PRG` on the development disc in A (read only); `NAME.B`, the project's headers and `NAME.TOK` on the work
>     disc in B. No disc swap.
>   - **Speed:** BCC ≤ 12 M instructions of the whole `helloworld` compile (≤ 30 M).
>   (re-planned in #209)

---

## #107 — BCC2 (`BCC2.PRG`, parser)

### 1. Proposal: disc (new line)

Added (no old line about disc in this body):

> - **Disc:** `NAME.TOK` is read and `NAME.IR` written on the work disc (B); the development disc (A) is read only. The
>   peak during BCC2 is the source, `.TOK` and `.IR`, plus earlier `.O` files: about 51 KB for `texted.b`, about 400 of the
>   1,856 sectors of the double-sided work disc. No disc swap. (re-planned in #209)

### 2. Acceptance criterion, size, and the remedies

Old:

> - [ ] `BCC2.PRG` size and run-time data use are recorded against the estimate (23–27 KB in total). If it doesn't fit comfortably, the PR says which lever is taken (dead-code elimination, or an extra expression pass).

New:

> - [ ] `BCC2.PRG` size and run-time data use are recorded against the estimate of 27.6–36.6 KB in total after #211–#214
>   (216–286 sectors). The hard budget is 30,640 B. At the low estimate it fits; at the high estimate it can be up to 6.0 KB
>   over, so the PR states the remedy used. Remedies, in this order, all inside the three programs:
>     1. Hand-written `.basm` modules for its hot and table code (C14): about 0.5–1.5 KB.
>     2. Move work that does not change the `.IR` contract to a neighbour with room: identifier interning and keyword
>        lookup into BCC (at least 4.7 KB of room), constant shortcuts into BCC3 (at least 10.5 KB of room). Moving name
>        resolution or frame layout into BCC3 changes the `.IR` and needs the owner.
>     3. The #17 inline code model, if roadmap step 48b chose it.
>   Dead-code elimination and an extra expression pass are not remedies here: an extra pass would be a fourth program.
>   If none of these brings BCC2 under 30,640 B, this issue fails back to the owner. (re-planned in #209)

### 3. Acceptance criterion, speed (new line)

Added:

> - [ ] e2e: the BCC2 step of the `helloworld` compile runs with `max_instructions` 10 M (speed share of BCC2). (re-planned in #209)

### 4. Depends on (new entry)

Added:

> - #211–#214 (the code-size step, roadmap 48g–48j) and #216 (the double-sided development disc). (re-planned in #209)

### 5. Context: size sentence

Old:

> BCC2 is the largest pass and the one most at risk on size.

New:

> BCC2 is the largest pass and the one most at risk on size: 27.6–36.6 KB after #211–#214 against a hard budget of
> 30,640 B, and the one that needs the remedies above. (re-planned in #209)

### 6. Context, roadmap paragraph: size sentence

Old:

> Phase 3.1 (#209) re-plans this pass before it starts. The size estimate above comes from doc 07's 12 B per line, but BASM
> and BLINK measured 2–3× more.

New:

> Phase 3.1 (#209) re-planned this pass before it starts. The old size estimate (23–27 KB, from doc 07's 12 B per line) is
> superseded: BASM and BLINK measured 2–3× more, and the re-planned numbers are in the checkbox below. (re-planned in #209)

### 7. "Roadmap context (phase 3.1, 2026-12-02)" checkbox: filled text

Old:

> - [ ] The size, disc and speed budget from #209 is met (pass count, at least 2 KB under 32,640 B, the disc the pass goes on).

New (re-planned in #209):

> - [ ] The size, disc and speed budget from #209 is met:
>   - **Pass:** BCC2, one of exactly three programs. No fourth program.
>   - **Size:** 27.6–36.6 KB after the code-size step #211–#214 (216–286 sectors). Hard budget 30,640 B. Fits at the low
>     estimate; up to 6.0 KB over at the high estimate, so the in-three remedies (hand-written `.basm` modules, moving
>     non-contract work to BCC or BCC3, #17) apply. Over budget after them: this issue fails back to the owner.
>   - **Prerequisites:** #211–#214 and #216 before the program is written.
>   - **Disc:** `BCC2.PRG` on the development disc in A (read only); `NAME.TOK` read and `NAME.IR` written on the work disc in
>     B. No disc swap.
>   - **Speed:** BCC2 ≤ 10 M instructions of the whole `helloworld` compile (≤ 30 M).
>   (re-planned in #209)

---

## #108 — BCC3 (`BCC3.PRG`, code generator)

### 1. Proposal: disc (new line)

Added (no old line about disc in this body):

> - **Disc:** `NAME.IR` is read and `NAME.O` written on the work disc (B); the development disc (A) is read only. No disc swap.
>   (re-planned in #209)

### 2. Acceptance criterion, size

Old:

> - [ ] `BCC3.PRG` size is recorded against the estimate (11–13 KB in total)

New:

> - [ ] `BCC3.PRG` size is recorded against the estimate of 16.7–20.1 KB in total after #211–#214 (131–158 sectors). Hard
>   budget 30,640 B, at least 10.5 KB under it at the high estimate. Over budget: this issue fails back to the owner.
>   (re-planned in #209)

### 3. Acceptance criterion, `.O` ratio

Old (the same line, second half):

> and the `.O` size against the code size (the design estimates 1.2–1.3 ×).

New:

> and the `.O` size against the code size: the measured ratio is 1.35–1.45 × for B objects (`bc --obj`, doc 07), and 1.7–1.9 ×
> for assembly objects (#115); the design's 1.2–1.3 × is replaced. (re-planned in #209)

### 4. Acceptance criterion, timing

Old:

> - [ ] Compile time for `texted.b` over all three passes is recorded (the design estimates 5–16 s of emulated time).

New:

> - [ ] Compile time for `texted.b` over all three passes is recorded, in host seconds and in instructions. This is a
>   recorded number, not a budget. The budget is in instructions and is replaced by the following: BCC3 ≤ 8 M instructions;
>   the whole `helloworld` compile through BCC, BCC2 and BCC3 (program loads included) ≤ 30 M; link ≤ 15 M. (re-planned in #209)

### 5. Acceptance criterion, speed (new line)

Added:

> - [ ] e2e: the BCC3 step of the `helloworld` compile runs with `max_instructions` 8 M, and the full session test (`bcc`,
>   `bcc2`, `bcc3`, `blink`, run) is bounded by the whole-compile budget of 30 M and the link budget of 15 M. Doc 07 gives no
>   separate e2e test for the link share; this draft counts it in this session test. (re-planned in #209)

### 6. Depends on (new entry)

Added:

> - #211–#214 (the code-size step, roadmap 48g–48j) and #216 (the double-sided development disc). (re-planned in #209)

### 7. Context, roadmap paragraph: size sentence

Old:

> Phase 3.1 (#209) re-plans this pass before it starts. The size estimate above comes from doc 07's 12 B per line, but BASM
> and BLINK measured 2–3× more.

New:

> Phase 3.1 (#209) re-planned this pass before it starts. The old size estimate (11–13 KB, from doc 07's 12 B per line) is
> superseded: BASM and BLINK measured 2–3× more, and the re-planned numbers are in the checkbox below. (re-planned in #209)

### 8. "Roadmap context (phase 3.1, 2026-12-02)" checkbox: filled text

Old:

> - [ ] The size, disc and speed budget from #209 is met (pass count, at least 2 KB under 32,640 B, the disc the pass goes on).

New (re-planned in #209):

> - [ ] The size, disc and speed budget from #209 is met:
>   - **Pass:** BCC3, one of exactly three programs. No fourth program.
>   - **Size:** 16.7–20.1 KB after the code-size step #211–#214 (131–158 sectors). Hard budget 30,640 B, at least 10.5 KB
>     under it at the high estimate. Over budget: this issue fails back to the owner.
>   - **Prerequisites:** #211–#214 and #216 before the program is written.
>   - **Disc:** `BCC3.PRG` on the development disc in A (read only); `NAME.IR` read and `NAME.O` written on the work disc in B.
>     No disc swap.
>   - **Speed:** BCC3 ≤ 8 M instructions; whole `helloworld` compile ≤ 30 M; link ≤ 15 M.
>   (re-planned in #209)
