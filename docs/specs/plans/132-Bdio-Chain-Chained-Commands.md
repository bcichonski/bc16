# #132 `bdio_chain` and Chained Commands: `bcc` Runs `bcc2`, `bcc3` and `blink` — Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: a bdos program cannot start another one, so building a B program on the BC64 takes four typed commands: `bcc`, `bcc2`, `bcc3`, `blink`. #105 (BLINK) and #108 (BCC3) are closed; every pass exists and works.
*   **Goal**: `bcc hello` alone takes a TextEd source to `HELLO.PRG`. A new bdio call `bdio_chain(Pcmdline)` (`0x1b`) keeps **one** next command line; when the program returns, the shell runs it as if it had been typed. Each compiler pass chains to the next one on success.
*   **In scope**: the bdio call, the shell loop, the clean-up of a pending command, chaining in `BCC`, `BCC2` and `BCC3`, two switches (`-c`, `-s`, Decision 5), the tests, the docs.
*   **Out of scope**:
    *   several commands in the buffer (`bcc hello; hello`): settled by the owner on 2026-12-29 ("one next command to call is enough"). No `;` parsing. Scripts are #44.
    *   return codes / an error level (`docs/analysis/03-bcos-bdos.md` couples them to chaining): stays with #44. A pass that fails simply does not chain.
    *   clean-up of open handles and of the drive after a killed program: #230 (draft PR #340).
    *   chaining `basm` to `basm2`: not asked by the issue.
    *   replacing an existing `NAME.PRG` on a rebuild (Decision 9): a new follow-up issue, to be filed at finalize.

### Facts extracted from the issue

| # | Fact | Where it is met |
| :--- | :--- | :--- |
| F1 | The call is `bdio_chain(Pcmdline)`, number `0x1b`; it copies the line and returns | T1 |
| F2 | The shell runs the line, as if typed, when the program returns | T1 |
| F3 | Each pass chains on success; BCC3 chains to `blink` | T2 |
| F4 | Nothing is chained after an error | T2, T3 |
| F5 | Several commands: optional, dropped by the owner | Out of scope |
| AC-1 | e2e: `bcc hello` from a TextEd source ends with `HELLO.PRG`; `hello` runs | T2 |
| AC-2 | An error in any pass stops the chain | T2 (code), T3 (tests) |
| AC-3 | `docs/05-bdos.md` documents the call | T5 |

### 1.1 Technical Summary

*   **Touched components**: `src/bdos` (bdio, shell, `bdosh`, `bdosargs`), `src/bcc64` (`bcc.b`, `bcc2.b`, `bcc3.b`), the e2e tests of the passes, `scripts/measurements/baseline.py` and `pre_lookup.py`, web console help text, docs.
*   **New patterns / abstractions**: a one-shot next-command buffer owned by the shell; one shared helper in `bdosargs` that composes and chains a `command d:name` line.
*   **Infrastructure changes**: none. The disc manifests do not change.
*   **End-state observable behaviour**: `B>bcc hello` prints `ok`, then the shell shows `B>bcc2 B:HELLO`, `B>bcc3 B:HELLO`, `B>blink B:HELLO` and their output, then an empty prompt; `hello` runs.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Component | Technical Owner |
| :--- | :--- |
| bdos (`src/bdos`), BC64 compiler (`src/bcc64`) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  subgraph DISCA["disc A (bcc.bdd)"]
    BCC[BCC.PRG]
    BCC2[BCC2.PRG]
    BCC3[BCC3.PRG]
    BLINK[BLINK.PRG]
  end
  ARGS[bdosargs: compose and chain]
  SH[bdosh: bdio_chain wrapper]
  DISP[bdio dispatcher 0x1b]
  BUF[(next command buffer 0x5f00)]
  SHELL[bdos shell loop]
  BCC --> ARGS
  BCC2 --> ARGS
  BCC3 --> ARGS
  ARGS --> SH --> DISP --> BUF
  SHELL -->|takes and clears| BUF
  SHELL -->|runs| BCC & BCC2 & BCC3 & BLINK
```

#### Flow diagram

```mermaid
sequenceDiagram
  actor U as User
  participant S as Shell
  participant P as Pass (bcc, bcc2, bcc3)
  participant B as Next command buffer
  participant L as blink
  U->>S: bcc hello
  loop each pass that succeeds
    S->>P: load and run
    P->>B: bdio_chain(next command)
    P-->>S: return
    S->>B: take the line, clear the buffer
    S->>S: show the prompt and the line
  end
  S->>L: blink B:HELLO
  L-->>S: HELLO.PRG written
  S-->>U: prompt, waits for keys
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| Chaining on the route | Roadmap and four pages of `docs/analysis` (`README.md`, `03-bcos-bdos.md`, `05-bcc.md`, `07-tools-and-games.md`; owner cut, 2026-12-15) | Owner comment on #132, 2026-12-29 | cut vs asked for | The newer comment wins. T5 updates all five pages |
| Number of commands | Issue: optionally several | Owner comment: one | several vs one | One |
| Stopping early | Issue: no flag | `docs/analysis/05-bcc.md`: `bcc -c` = no link | flag not in the issue | Added (Decision 5); named in the PR as an addition |
| Place of new shell state | #44: "below `0x0dd2`" | That area is full (`0x0dcc`–`0x0dd1` holds the fatal state) | 45 bytes do not fit | `0x5f00` (Decision 2) |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bdioh.h` | call numbers and fixed addresses | Change: call number, buffer address |
| `src/bdos/bdosh.h`, `bdosh.b` | wrappers for programs | Change: `bdio_chain` wrapper |
| `src/bdos/bdiorw.b`, `bdio.h` | the dispatcher and its B functions | Change: new branch and function |
| `src/bdos/bdioa.basm` | `bdio_install` (start-up) and `bdio_fatal` (killed program) | Change: both empty the buffer |
| `src/bdos/bdos.b` | shell loop | Change: take a pending line before reading keys |
| `src/bdos/bdosargs.h`, `bdosargs.b` | shared argument helpers | Change: helper that composes and chains |
| `src/bcc64/bcc.b`, `bcc2.b`, `bcc3.b` | the passes | Change: switches, chain on success, close status |
| `src/bcc64/blink.b` | end of the chain | Reference only |
| `src/tests/e2e_bcc_corpus_lib.py`, `e2e_bcc2_lib.py`, `e2e_bcc3_lib.py`, `e2e_bcc3_link_lib.py` | run one pass and inspect its output | Change: pass `-s` |
| `src/tests/e2e_areas.py` | e2e module registry | Change: two new modules |
| `scripts/measurements/baseline.py` | measures each pass alone | Change: pass `-s` |
| `scripts/measurements/pre_lookup.py` | measures the define lookup in BCC and BASM, one command per session | Change: pass `-s` for the BCC workloads |
| `src/web/index.html` | help text with the four commands | Change |
| `src/bc/code_size.csv` | size log | Change: recorded rows |
| Docs listed in T5 | reference and design | Change |

### 2.4 Key Algorithms & Behaviour

**The buffer.** 45 bytes at `0x5f00` (`0x5f00–0x5f2c`), the size of the shell's command-line buffer: at most 44 characters and the terminating NUL. An empty string means "nothing is chained".

**`bdio_chain(Pcmdline)`.**
*   It first empties the buffer, then copies the line if it is 1 to 44 characters long. The last call wins.
*   It returns the number of characters kept. `0` means nothing is chained: the line was empty (a way to cancel) or too long. A line is never cut short.
*   It does not check the command, touch the disc or change `BDIO_VAR_LASTERROR`.

**Shell loop.** Before it reads keys, the shell looks at the buffer. If a line is pending:
1. it copies the line to the command-line buffer `0x0dd2` and empties the next-command buffer **before** anything runs;
2. it prints the line after the prompt, with a line end, as the echo of typed keys looks;
3. it goes on exactly as for a typed line: built-ins, drive change, `X:NAME`, the search on the other drive (D14).

Typed-ahead keys stay in the input until no command is pending.

**When a pending command disappears.**

| Event | Result |
| :--- | :--- |
| The shell takes the line | buffer empty before the command runs, so a stale line cannot loop |
| The chained command is not found or cannot be loaded | the usual `error: XX …`, then the prompt; nothing is retried |
| The program is killed (`bdio_fatal`, D19) after it called `bdio_chain` | buffer emptied, the prompt comes back |
| bdos starts (boot, or again after `bcos`) | buffer emptied by `bdio_install` |
| The program returns normally after printing an error | the pass has not chained, so nothing runs |

A program that chains itself on purpose does loop; that is the program's choice.

**Which command each pass chains.** Always lower-case command, explicit drive letter, the name without padding:

| Pass | On success | With `-c` | With `-s` |
| :--- | :--- | :--- | :--- |
| `bcc` | `bcc2 D:NAME` | `bcc2 D:NAME -c` | nothing |
| `bcc2` | `bcc3 D:NAME` | `bcc3 D:NAME -c` | nothing |
| `bcc3` | `blink D:NAME` | nothing | nothing |

*   `D` is the drive of the source, given or active. The longest line (`bcc2 B:LONGNAME -c`) is 18 characters.
*   The active drive never changes during the chain. With `bcc.bdd` in A and the work disc in B, both `A>bcc b:hello` and `B>bcc hello` find every tool on A through D14, and `blink` takes the libraries from A.
*   A pass typed by hand chains too: `bcc2 hello` goes on through `blink`.
*   A usage message chains nothing. A `bcc2` warning (shadowing) is not an error, so the chain goes on.

**Success of a pass.** A pass chains only when it prints `ok`. Today `bcc` and `bcc2` compare the result of closing the output file with "disc full" only. `bdio_fclose` returns the handle on success, and any other value is a failure. A spike showed that a write that fails in the last sector still prints `ok` in `bcc`; the chain would then stop one pass late, with a misleading message. Both passes must treat every result other than the handle as an error: `disc full` as now, otherwise `cannot close file` (BOFW's wording in `bcc3`). `bcc3` and `blink` already do this.

---

## 3. Key Decisions & Assumptions

*   **Decision 1 — one pending command, run by the shell.** No program loads another one; `bdio_load` and `bdio_run` stay shell-only. The CPU stack and the B stack start fresh for each command.
*   **Decision 2 — the buffer is at `0x5f00`.** `0x5f00–0x5fcf` is documented as unused, lies above the used-sector map and below the bdos heap (`0x5fd0`), and no source uses it (checked by search). The bdio variable area below `0x0dd2` has no 45 free bytes.
*   **Decision 3 — the result is the kept length, `0` = nothing chained.** It follows the buffered read/write calls (count, `0` = failed) and needs no new error code. The error range `0xf5–0xfe` stays free, as two existing unit tests check.
*   **Decision 4 — a killed program loses its pending command.** This makes "an error stops the chain" true for a runtime fatal as well.
*   **Decision 5 — two switches after the name, `bcc [d:]name [-c|-s]`, the same for all three passes.** *Not in the issue; name it as an addition in the PR.*
    *   `-c` compiles only and stops before `blink`. Without it every library or module source (no `main`) ends in a link error. It is the flag proposed in `docs/analysis/05-bcc.md`. In `bcc3`, `-c` and `-s` do the same.
    *   `-s` runs this single pass. `.TOK` and `.IR` are deleted by the next pass, so the byte-identity tests (C26–C29) and the per-pass measurements need a way to stop.
    *   The switch follows the name, as in `cat`, `rm` and `format`. Usage lines start as before (`usage: bcc [d:]name`), so the existing usage tests stay valid. An unknown switch is ignored, like any extra word today.
*   **Decision 6 — one composing helper in `bdosargs`.** The three passes already link it, it is the counterpart of `argfile`, and dead-code elimination keeps it out of the other tools. The caller passes the work buffer explicitly; there is no hidden scratch cell. Each pass uses a buffer that it no longer needs after closing its files and that holds at least 19 bytes (its 128-byte I/O buffer fits; `BCC_FNAME` is only 16 bytes).
*   **Decision 7 — chaining happens at the very end of a pass**, after all files are closed and `ok` is printed.
*   **Decision 8 — size step planned (estimate above 2 %).** Spike, linked images: `BCC.PRG` 19,254 → 19,943 (+3.6 %), `BCC2.PRG` 17,871 → 18,560 (+3.9 %), `BCC3.PRG` 18,078 → 18,763 (+3.8 %), `BDOS.SYS` 13,136 → 13,349 (+1.6 %); the other disc programs keep their size. T5 records the sizes. All passes stay far below 30,640 bytes (C20).
*   **Decision 9 — `blink` still refuses an existing `NAME.PRG`** (documented policy). A second `bcc hello` therefore compiles and then stops with `HELLO.PRG exists, delete it first`. The docs tell the user to run `rm hello.prg` before a rebuild. Changing it is a follow-up issue.
*   **Decision 10 — table space (owner's BLINK rule).** In the spike the `BDOS.SYS` link has 134 sections and its fullest table is `BL_SECS` at 53.6 % (cap 80 %). The BASM link reaches 83.6 % (tool links may use 100 %).
*   **Assumption 1 (closed unattended, conservative reading)**: "as if it had been typed" includes the visible prompt and command line. Rationale: the user sees which pass prints which message.
*   **Assumption 2 (closed unattended, conservative reading)**: "each compiler pass" does not include `basm`/`basm2`. Rationale: the issue names only `bcc`, `bcc2`, `bcc3` and `blink`.

**Open work that touches the same files** (master is the base; do not depend on it): #340 (`bdio_fatal`, end of a program), #347 (`srcbcc.bdd` layout), #236 (BLINK). `./makesrcdisc` already fails on master because `srcbcc.bdd` overflows; this story adds about 6 sectors to it and does not fix it. `srcbdos.bdd` still fits (224 sectors free in the spike).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Call number | `0x1b` | from the issue; next free after `0x1a` | `bdioh.h` |
| Buffer address | `0x5f00`, 45 bytes | Decision 2 | `bdioh.h` |
| Longest line | 44 characters + NUL | same as a typed line | `BDIO_CMDPROMPTLEN` |
| Result | characters kept; `0` = nothing chained | Decision 3 | `bdio_chain` |
| Pending line taken | cleared before the command runs | no stale loop | shell loop |
| Switches | `-c` = no link, `-s` = this pass only | Decision 5 | the passes |
| Close failure text | `disc full`, else `cannot close file` | same as BOFW | `bcc.b`, `bcc2.b` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | `bdio_chain` and the shell's next command | — | `Medium` |
| `T2` | The passes chain on success; `-c` and `-s` | `T1` | `High` |
| `T3` | E2E: what stops the chain | `T2` | `Medium` |
| `T4` | Baseline script and web help text | `T2` | `Low` |
| `T5` | Docs, decision record, size log | `T1`, `T2`, `T3`, `T4` | `Medium` |

Rules for every task: source lines at most 80 characters, tab and printable ASCII only, keep each file's line endings; no text `asm` in `.b` files; no golden `.basm`; no tests that read docs text or pin the size of a growing list. A function header must fit on one line.

### T1 — `bdio_chain` and the shell's next command

*   **Goal**: a program can leave one command line that the shell runs after it (§2.4).
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdioh.h`, `src/bdos/bdosh.h`, `src/bdos/bdosh.b`, `src/bdos/bdiorw.b`, `src/bdos/bdio.h`, `src/bdos/bdioa.basm`, `src/bdos/bdos.b`, `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   call `0x1b` works through the `bdosh` wrapper with the lengths and results of §2.4;
    *   the shell takes, clears, shows and runs a pending line, including built-ins and `X:NAME`;
    *   `bdio_install` and `bdio_fatal` empty the buffer; the fatal message and the return to the shell are unchanged;
    *   sessions without chaining print the same bytes as before (existing goldens and the smoke transcript stay as they are);
    *   the build passes, including the `#codelimit` of `BDOS.SYS`.
*   **Tests expected**:
    *   Unit, new module `src/tests/test_bdioh_chain.py`: the buffer has the size of the command-line buffer, starts after the used-sector map and ends below the bdos heap; the call number is not used by another call.
    *   E2E, new module `src/tests/test_e2e_bdos_chain.py` (area `bdos`), with small programs built on the host: a chained command runs once with its arguments and is visible after the prompt; a 44-character line is kept and a 45-character line is refused and also drops an earlier one; the last call wins; an empty line cancels; a chained built-in works; a chained command that is not found prints the error once and the next typed command runs; a program killed after chaining does not run the command.
    *   Register the module in `e2e_areas.py` (area and `MODULE_USES`). Not in `HAPPY`: the session test of T2 covers the main flow there.
    *   Own modules: `test_bdioh_chain`, `test_e2e_bdos_chain`.
*   **Tests to modify**: `None`

### T2 — The passes chain on success; `-c` and `-s`

*   **Goal**: `bcc hello` ends with `HELLO.PRG` (AC-1), and a pass that fails chains nothing (AC-2).
*   **Depends on**: `T1`
*   **Complexity**: `High` (three programs, the shared helper and the test helpers must change together)
*   **Pointers**: `src/bdos/bdosargs.h`, `src/bdos/bdosargs.b`, `src/bcc64/bcc.b`, `src/bcc64/bcc2.b`, `src/bcc64/bcc3.b`, `src/tests/e2e_bcc_corpus_lib.py`, `src/tests/e2e_bcc2_lib.py`, `src/tests/e2e_bcc3_lib.py`, `src/tests/e2e_bcc3_link_lib.py`
*   **Definition of Done**:
    *   the helper in `bdosargs` composes the line in the caller's buffer and chains it; its contract is in the header comment of `bdosargs.b`;
    *   each pass follows the table in §2.4 for no switch, `-c` and `-s`, and the usage line shows both switches after the unchanged start `usage: <pass> [d:]name`;
    *   `bcc` and `bcc2` treat every close result other than the handle as an error, delete the unfinished output and chain nothing;
    *   the switch word is read before `argfile` cuts the command line at the name;
    *   the output files of every pass stay byte-identical to the host's (the existing corpus tests pass with `-s`).
*   **Tests expected**: E2E, by changing the session test listed below: TextEd writes the source, `bcc hello` alone runs all four programs, `HELLO.O` equals the host object, `HELLO.PRG` exists and `hello` runs. The two instruction budgets stay: the compile share is measured with `bcc hello -c`, the link share with the full chain. Own modules: `test_e2e_bcc64_bcc3_session` and the modules listed below.
*   **Tests to modify** (reason for all: a pass now chains by default, AC-1 / Decision 5, so a test that inspects one pass must type `-s`; assertions stay as they are unless stated):
    *   `src/tests/e2e_bcc_corpus_lib.py :: run_bcc` — default command and docstring (helper of all `bcc_corpus` and `bcc_hello` tests)
    *   `src/tests/e2e_bcc2_lib.py :: run_bcc2` — default command and docstring (helper of all `bcc2_corpus` and `bcc2_probe` tests)
    *   `src/tests/e2e_bcc3_lib.py :: run_bcc3` — default command and docstring (helper of all `bcc3_corpus` and `bcc3_probe` tests)
    *   `src/tests/e2e_bcc3_link_lib.py :: link_session` — the `bcc3` commands and docstring
    *   `src/tests/test_e2e_bcc64_bcc_smoke.py :: BccSmokeTests.test_bcc_hello_prints_ok_and_equals_bc_tok`
    *   `src/tests/test_e2e_bcc64_bcc_join.py :: BccJoinTests.test_joined_literals_equal_bc_tok_and_errors_leave_no_tok`
    *   `src/tests/test_e2e_bcc64_bcc_parts.py :: BccPartsTests.test_probe_tok_equals_bc_tok`, `BccPartsTests.test_probe_ir_equals_bc_ir`
    *   `src/tests/test_e2e_bcc64_pre_hash.py :: PreHashTests.test_collisions_and_redefinitions_equal_bc_tok`
    *   `src/tests/test_e2e_bcc64_bcc2_smoke.py :: Bcc2SmokeTests.test_empty_bodies_equal_bc_ir_and_tok_is_deleted`, `Bcc2SmokeTests.test_statements_equal_bc_ir_with_a_shadowing_warning`
    *   `src/tests/test_e2e_bcc64_bcc2_hello.py :: Bcc2HelloTests.test_helloworld_chain_equals_bc_ir_within_10_million_instructions` — both sessions
    *   `src/tests/test_e2e_bcc64_bcc2_errors.py :: Bcc2ErrorTests.test_each_error_prints_its_line_keeps_tok_and_writes_no_ir_then_shadowing_warns` — only the `shadow` command, the one that succeeds
    *   `src/tests/test_e2e_bcc64_bcc3_smoke.py :: run_bcc3` (module helper) — for `Bcc3SmokeTests.test_helloworld_equals_bc_obj_and_ir_is_deleted` and `Bcc3SmokeTests.test_library_strings_and_local_function_equal_bc_obj`
    *   `src/tests/test_e2e_bcc64_bcc3_forms.py :: Bcc3FormsTests.test_every_op_form_equals_the_host_expansion`, `Bcc3FormsTests.test_frame_limit_offsets_equal_the_host_expansion`, and `Bcc3FormsTests.test_constant_stores_and_jumps_equal_the_host_expansion` through the command they share
    *   `src/tests/test_e2e_bcc64_bcc3_hello.py :: Bcc3HelloTests.test_helloworld_equals_bc_obj_within_8_million_instructions` — it still passes without a change, but would count BLINK in BCC3's share
    *   `src/tests/test_e2e_bcc64_bcc3_session.py :: Bcc3SessionTests.test_texted_bcc_bcc2_bcc3_blink_hello_within_budgets` — the typed commands become the chain (AC-1). Keep the test name: it is a `HAPPY` id

### T3 — E2E: what stops the chain

*   **Goal**: AC-2 is proven for every pass.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: new `src/tests/test_e2e_bcc64_bcc_chain.py`, `src/tests/e2e_areas.py`, `src/tests/e2e_fail_write_launcher.py` (reference)
*   **Definition of Done**: the module is registered (area `bcc64`, `MODULE_USES`) and passes alone; it shows which commands ran by the prompt lines and which files are left on B.
*   **Tests expected** (E2E, own module `test_e2e_bcc64_bcc_chain`):
    *   an error in `bcc` (lexer), in `bcc2` (undeclared name) and in `bcc3` (a broken `.IR`): the message is printed, no later pass runs, the pass's input stays;
    *   an error in `blink` (undefined symbol): the message is printed, no `.PRG`, the prompt comes back;
    *   a failed write of the last `.TOK` sector: `bcc` reports it, prints no `ok` and chains nothing (the fail-write launcher; take the sector from a first run, never pin it);
    *   `-c` stops after `bcc3` with `NAME.O` and no link; `-s` stops after `bcc` with `NAME.TOK`; `bcc2 name` typed by hand goes on to `NAME.PRG`;
    *   the chain works with the work drive active (`B>bcc hello`) and with a drive prefix (`A>bcc b:hello`), and the active drive is the same afterwards.
    *   Put several cases in one session where they do not disturb each other, to keep the module short.
*   **Tests to modify**: `None`

### T4 — Baseline script and web help text

*   **Goal**: tools and help that type the pass commands match the new behaviour.
*   **Depends on**: `T2`
*   **Complexity**: `Low`
*   **Pointers**: `scripts/measurements/baseline.py`, `scripts/measurements/pre_lookup.py`, `src/web/index.html`
*   **Definition of Done**:
    *   the per-pass sessions of `baseline.py` use `-s`, so each share still measures one pass; its header comment says so;
    *   the BCC sessions of `pre_lookup.py` use `-s`; the BASM sessions stay as they are. Without `-s` the script fails: it expects `NAME.TOK` on the disc and one `ok`, and the later passes load at the same addresses that its counter watches. The script also measures older built trees (`--root`); their `bcc` ignores the extra word, so the comparison still works;
    *   the web help shows one command, `bcc b:hello`, and says that it builds `HELLO.PRG` on B;
    *   `scripts/measurements/cpu_digest.py` stays unchanged: its session stops inside the first pass.
*   **Tests expected**: unit, added to the `release` suite: the sessions typed by `pre_lookup.py` carry `-s` for a BCC workload and not for a BASM workload. After a build, `python3 scripts/measurements/pre_lookup.py --workload helloworld --workload bdosha` runs once and prints its table with exit code 0. Own modules: `test_baseline`, `test_pre_lookup` (in `scripts/tests`).
*   **Tests to modify**: `None`

### T5 — Docs, decision record, size log

*   **Goal**: the reference, the design pages and the size log describe the shipped behaviour (AC-3).
*   **Depends on**: `T1`, `T2`, `T3`, `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/07-toolchain-design.md`, `docs/03-compiler.md`, `docs/analysis/README.md`, `docs/analysis/03-bcos-bdos.md`, `docs/analysis/05-bcc.md`, `docs/analysis/07-tools-and-games.md`, `docs/analysis/08-roadmap.md`, `docs/specs/memory/design-decisions.md`, `README.md`, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bcc64/CLAUDE.md`, `src/bdos/bdos.md`, `src/bc/code_size.csv`
*   **Definition of Done**:
    *   `docs/05-bdos.md`: the call table and a note on `0x1b` (length limit, result, last call wins, when a pending line is dropped); the memory map row for `0x5f00`; the shell section; the argument library table; the `bcc`, `bcc2`, `bcc3` commands with `-c` and `-s`; the chain section shows `bcc b:hello` as the only command, says that an old `HELLO.PRG` must be deleted before a rebuild, and that library sources need `-c`;
    *   the memory map is also updated in `src/bdos/bdos.md`, `src/bdos/CLAUDE.md`, the root `CLAUDE.md` and decision G2, with the new end and size of `BDOS.SYS` where the current ones are given;
    *   `docs/07-toolchain-design.md`: the section "Chaining" and the other mentions describe a delivered feature with one command, not a proposal with several;
    *   the "planned (#132)" and "until chaining" mentions are gone from `README.md` and `docs/07-toolchain-design.md`; `README.md` shows the one-command build;
    *   the roadmap no longer lists #132 among the cut items and records that the owner re-opened it on 2026-12-29; `docs/analysis/03-bcos-bdos.md` and `05-bcc.md` say what is done and that return codes and scripts stay with #44;
    *   `docs/analysis/README.md` and `docs/analysis/07-tools-and-games.md` no longer say that chaining is missing or out of the route; what they say about return codes and batch files (#44) stays. `docs/analysis/09-critique.md` is a dated review record and is not changed;
    *   a new bdos decision under the next free `D` number covers Decisions 1–5 and 9; C26, C28 and C29 mention the switches and the chain; D19 mentions the dropped command;
    *   size step: clean rebuild, `python3 scripts/code_size.py --record`, the appended rows committed, the changed sizes in `docs/06-bcc64.md`, and a before/after table of the four programs ready for the PR text;
    *   `docs/CHANGELOG.md` is not touched (its own workflow writes it).
*   **Tests expected**: none (no tests on docs text). Check: `python3 scripts/check_memory_map.py` and `python3 scripts/code_size.py --check` exit 0 after the build.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build** (from `src/`): `./buildos && ./buildtools && ./buildapps && ./makedisc` ends without an error; `python3 scripts/check_memory_map.py` reports OK.
*   **While developing**: each task runs only its own modules, listed under `Tests expected`.
*   **Impacted run, once, in Step 3b**: `python3 run_tests.py --group unit`, then `python3 run_tests.py --group e2e --changed origin/master --tier quick`. Never the full suite or a full tier.
*   **The story's new modules, run whole**: `test_bdioh_chain`, `test_e2e_bdos_chain`, `test_e2e_bcc64_bcc_chain`. Also run `test_e2e_bcc64_blink_bdos` whole (the owner's BLINK headroom rule).
*   **Impacted test scope**: `e2e_areas.py modules --paths <task pointers>` selects every e2e module, because `BDOS.SYS` is booted by almost all of them and `e2e_areas.py` itself changes. The quick tier of this selection took 4 minutes on 12 cores in the spike. When `verify.sh` is used, give it `--step-timeout 50`.
*   **Observable behaviour**: with `bcc.bdd` in A and a TextEd `HELLO.B` on B, `b:`, `bcc hello`, `hello` prints `Hello world!`; an undeclared name in the source stops after `bcc2` and leaves the prompt.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Unattended run: both assumptions are closed with a rationale in §3; neither blocks correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2 needs T1; T3 and T4 can run in parallel |
| Required infra reflected | N/A | No toggle, no Service Bus |

**Self-review note**: The design was tried on a throwaway copy of the tree: the full chain, both drives, `-c`, `-s`, the 44/45-character limit, a killed program, a missing command and an error in `bcc`, `bcc2` and `blink` behaved as §2.4 says. In that copy the call returned an error code for a line that is too long; the kept length of Decision 3 replaces it and was not run. The unit group and the quick e2e tier were run there without changing any test; only modules that run the passes failed. After the edits listed in T2, the quick-running BCC modules passed again; the remaining corpus and link modules use the same helpers but were not re-run. Take extra care in `bdio_fatal` (register and stack order), with the size of the work buffer in each pass, and with the close status in `bcc` and `bcc2`, which was found by a spike and is not in the issue.

Plan review (claude): 2 accepted, 0 rejected

---

## 7. Amendment Log

*Empty until implementation or verification sends the plan back.*

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
