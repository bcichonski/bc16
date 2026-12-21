# bc64+: machine profiles (bc64 / bc64+), ISA feature tags and the bc64 baseline Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: One emulator (`src/bc64.py`, `src/bc64/`) runs one machine, the bc64 with the bc8183 CPU. The encoding
    lives once in `src/bc8183_isa.py` (G14), with a form table `FORMS` (67 forms today) that says nothing about which
    CPU has a form. Step 1.1 of the bc64-2 roadmap (`docs/analysis/08-roadmap.md`, `docs/analysis/02-emulator.md` §2)
    says profiles and feature tags must exist before the first bc8186 instruction lands (#215). Two defects of today also
    fall in scope. An unknown `5F` 16-bit ALU code (unknown group or op) is looked up in the CPU's `alu16` table, which
    raises `KeyError`; the emulator then prints `exception at …` and exits 1. An unknown `EXT` sub-opcode, by contrast,
    stops the CPU cleanly (stderr line, `kill`, exit 0, `bc64.dmp`). There are also no recorded bc64 numbers that the
    later bc64+ steps can be compared with.
*   **Goal**: `--machine bc64` (default) and `--machine bc64+` on one emulator. Every ISA form carries the CPU that has it
    (`bc8183`, `bc8186`). On the bc64 profile a bc8186 form stops the machine cleanly with a clear message, and so does
    an unknown `5F` code on every profile. `bc81asmc --cpu bc8183` rejects a bc8186 form with a positioned error, and the
    ROM build uses it. A mechanism runs the e2e set on bc64+. A committed baseline table records the bc64 numbers and
    says how to reproduce them.
*   **In scope**: ISA tags and their helpers; the CPU guard and the clean `5F` stop; the machine profile table, `Bc64`
    and the `--machine` CLI option; the assembler's `--cpu` and its guard; `bcos_rom.py` passing `--cpu bc8183`; the
    e2e profile mechanism (`run_tests.py --machine`, the harness, a new profile-identity e2e module); the baseline
    script and table; the docs.
*   **Out of scope**: any real bc8186 instruction (#215 and later), BASM's encoder table (#300), a web console machine
    selector (`bc64_web.py` only gains an optional `machine` parameter for the e2e tests; the page and worker don't
    use it), a `bc128` profile (#305), CI workflow changes, and the
    emulator performance pass (#303).

### 1.1 Technical Summary

*   **Touched projects**: `src/bc8183_isa.py`, `src/bc64/bc8183_cpu.py`, `src/bc64/bc64_machine.py`, `src/bc64.py`,
    `src/bc81asmc/bc81asmc.py` (CLI and pass 1), `src/bcos_rom.py`, `run_tests.py`, `src/tests/e2e_harness.py`,
    `src/tests/e2e_areas.py`, a new `scripts/measurements/baseline.py`, and the docs.
*   **New patterns**: a CPU feature tag on each `InstructionForm`. The CPU, the assembler and later BASM filter the same
    table by the same tags. A machine profile record is a small table (name → CPU; devices and memory stay as they are
    today).
*   **Infrastructure changes**: None. There is no new device, no change to the ROM or disc bytes, and no CI change.
*   **End-state observable behaviour**: `bc64.py ROM --machine bc64+ …` boots exactly like bc64, with byte-identical
    output and memory. On bc64 a form tagged bc8186 stops with `… is a bc8186 instruction …` (exit 0, dump), and an
    unknown `5F` code stops with a clean message on both profiles. `bc81asmc --cpu bc8183` reports
    `file:line:col: error: … bc8186 …`. `python3 run_tests.py --group e2e --machine bc64+` runs the e2e set on bc64+.
    `docs/01-emulator.md` holds the bc64 baseline table.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| ISA module, emulator, assembler, test runner, docs | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    ISA["bc8183_isa.py<br/>FORMS + cpu tag<br/>CPU names / feature sets"]
    CPU["bc8183_cpu.py<br/>Bc8183(cpu=…, forms=…)"]
    MACH["bc64_machine.py<br/>MACHINES profile table<br/>Bc64(machine=…)"]
    CLI["bc64.py --machine"]
    WEB["bc64_web.py<br/>(default profile)"]
    ASM["bc81asmc.py --cpu<br/>pass-1 guard"]
    ROM["bcos_rom.py<br/>--cpu bc8183"]
    RT["run_tests.py --machine"]
    H["e2e_harness.run_session<br/>BC64_E2E_MACHINE"]
    BL["scripts/measurements/baseline.py"]
    ISA --> CPU --> MACH --> CLI
    MACH --> WEB
    ISA --> ASM --> ROM
    RT -->|env of e2e suite| H -->|--machine| CLI
    BL -->|in-process, count of the run loop| MACH
```

#### Flow diagram (bc64 profile meets a bc8186 form)

```mermaid
sequenceDiagram
    participant CLI as bc64.py --machine bc64
    participant M as Bc64 (profile bc64 → CPU bc8183)
    participant C as Bc8183 CPU
    CLI->>M: build machine for profile
    M->>C: CPU with feature set {bc8183} and the form table
    C->>C: precompute the forms it lacks (empty today → no guard cost)
    loop run
        C->>C: instruction matches a lacking form?
        C-->>CLI: stderr "<syntax> at XXXX is a bc8186 instruction; bc8183 CPU stopped", kill
    end
    CLI->>CLI: dump bc64.dmp, exit 0
```

### 2.2 External Contracts & Evidence

N/A: Internal story. No external repo, no service, no HTTP client.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| e2e on both profiles | AC 1: "the bc64 e2e set passes on both profiles" | /grind owner rule: never run the full suite or full-tier areas; **owner note 2026-12-21**: the /grind rules take precedence | One full both-profile run is about 2 × 50 min | D-6: the mechanism, the unit tests, the quick-tier changed-areas run on bc64, the happy tier plus the new profile module on bc64+. The full set on bc64+ is an **owner-approved deviation**, left to CI or the owner, and named in the PR |
| Code sizes in the baseline | Story: "the code sizes (`scripts/code_size.py`)" | Owner rule (code-size only when > 2 %) and **owner note 2026-12-21**: take the recorded values | Running `code_size.py` is a clean rebuild plus a measurement | D-11: sizes come from the latest rows of `src/bc/code_size.csv`. A program with no row is shown as "not recorded" (deviation) |
| A bc8186 form to test with | AC 2/3 need "a bc8186-only form" | No bc8186 form exists until #215 | Nothing real to test | D-3: tests inject a form table in which an existing form is retagged bc8186. The shipped table gets no new form |
| Headless trigger | `docs/01-emulator.md`: "any option other than `--help`" makes the run headless | `--machine` says nothing about I/O | — | D-8: `--machine` is not a headless trigger. The doc sentence is updated |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc8183_isa.py` (`InstructionForm`, `_form`, `FORMS`) | single source of the encoding. Gains the CPU names, the feature set of each CPU (bc8186 ⊇ bc8183), a `cpu` field per form (every current form `bc8183`), and pure helpers: the forms a CPU lacks, and the form whose fixed nibbles match given bytes | Change |
| `src/bc64/bc8183_cpu.py` (`Bc8183.__init__`, `op_CLC` 5F branch, `op_EXT`, `run_next_opcode`) | the CPU. Takes the CPU name (default `bc8183`) and a form table (default `FORMS`). Guard for the forms it lacks. Clean stop for an unknown 16-bit code | Change |
| `src/bc64/bc64_machine.py` (`Bc64`, `run`) | the machine. Profile table (`bc64` → bc8183, `bc64+` → bc8186), a `machine` parameter (default `bc64`, positional compatibility kept), and the count of instructions the last counted `run` executed | Change |
| `src/bc64.py` (`build_parser`, `is_headless`, `main`) | CLI `--machine {bc64,bc64+}` | Change |
| `src/bc64/bc64_web.py` (`WebMachine.__init__`) | builds `Bc64` with positional args. Gains an optional `machine` (default `bc64`), used only by the web e2e tests | Change (small) |
| `src/tests/test_e2e_web.py` | in-process web e2e. Builds its machines with the selected profile | Change (protected; see T5) |
| `src/bc81asmc/bc81asmc.py` (`main`, `first_pass`, `compile`, `assemble_text`); `bc81asmc_obj.py` reuses `first_pass` | `--cpu {bc8183,bc8186}` (default `bc8183`). The guard runs in pass 1, so it covers flat and `--obj` | Change |
| `src/bc81asmc/bc81asmc_ast.py` (`Instruction`, `MV`, `DB`) | tells instruction lines (guarded) from data lines (`.db`, not guarded) | Reference |
| `src/bcos_rom.py` (`build`, `assemble_flat`) | the ROM build. Passes `--cpu bc8183` to every `--obj` call and to the flat assembly | Change |
| `run_tests.py` (`main`, docstring) | `--machine NAME` for the e2e suite (env `BC64_E2E_MACHINE`) | Change |
| `src/tests/e2e_harness.py` (`run_session`) | adds `--machine` from `BC64_E2E_MACHINE` to every e2e launch (launchers pass argv through) | Change (protected; see T5) |
| `src/tests/test_bc64_smoke.py`, `src/tests/test_e2e_rom.py` | launch `bc64.py` themselves, not through the harness | Change (protected; see T5) |
| `src/tests/e2e_areas.py` | every e2e module must be mapped (`test_areas.py`). Maps the new profile module and puts it in `HAPPY` | Change (protected; see T5) |
| `src/tests/e2e_count_launcher.py`, `test_e2e_bcc64_bcc3_session.py`, `test_e2e_bcc64_blink_bdos.py`, `e2e_bcc_corpus_lib.py`, `e2e_bcc3_lib.py` | the existing ways to count a session (#107 D6) and to set up a `texted.b` compile and a `BDOS.SYS` link on the machine | Reference for T6 |
| `scripts/measurements/` (new `baseline.py`) | where the measurement scripts live (`density.py`, `generated.py`, …) | New |
| `src/bc/code_size.csv` | append-only size log. Its latest rows give the sizes in the baseline | Reference (never written) |
| `docs/01-emulator.md` (Options, Console and headless mode, Exit codes, The bc8183 CPU, End-to-end tests, Performance) | the emulator reference. The baseline table goes under Performance | Change |
| `docs/02-assembler.md` (Usage, errors) | `--cpu` and the guard | Change |
| `docs/07-toolchain-design.md` (Appendix: measurements) | how each recorded number is measured | Change (one bullet) |
| `docs/specs/memory/design-decisions.md` (after G19) | the new decision G20 | Change |
| `src/bc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md` | agent notes | Change |

### 2.4 Key Algorithms & Behaviour

*   **Tags and feature sets (ISA).** The CPU names are `bc8183` and `bc8186`. Each CPU executes the forms of a set of
    CPU names: bc8183 → {bc8183}, bc8186 → {bc8183, bc8186}, because the bc8186 is a superset (M2). A form is available
    on a CPU when its `cpu` tag is in that set. The helpers are pure functions of a form table that is passed in
    explicitly (default `FORMS`), so tests pass their own table and no module global is patched. The module stays plain
    data with no tool imports and only the standard library it already uses (G14).
*   **Identifying a form by its bytes.** A form matches bytes when every one of its fixed nibbles and fixed bits
    (`InstructionForm.fixed`) matches. Emitted forms are unique by `fixed` (existing test). A non-emitted alias
    (`*.reg_short`) has its own tag like every form.
*   **CPU guard.** At construction the CPU computes the forms of its table that it lacks. When there are none (every real
    table today, on both profiles) decode is exactly today's, with **no extra per-instruction work**, so the counts and
    the speed in the baseline are the profile-free numbers. When there are some, an instruction whose first byte can
    start a lacking form is checked against the fixed nibbles before it executes. On a match the CPU does not execute
    it: it prints one line on stderr and in the debug trace, then sets `kill`. The line names the address, the form's
    syntax, the CPU that has the form, and the running CPU. Then the machine halts as with `KIL` (exit 0, `bc64.dmp`).
    This is the same shape as the unknown-`EXT` stop.
*   **Unknown `5F` code.** A 16-bit ALU code (group and op) that is not in the CPU's table stops the CPU cleanly on every
    profile: a stderr and trace line naming the address and the code, `kill`, exit 0, dump. It no longer raises. This
    covers an unknown group and an unknown op in a known group. Every defined code behaves exactly as today.
*   **Profiles.** A profile is a record in `bc64_machine.py`: its name and its CPU. Today both have the same memory and
    the same six devices. `bc64` → bc8183, `bc64+` → bc8186. `Bc64` defaults to `bc64`. An unknown name is a
    `ValueError` in the machine and a usage error (exit 2) in the CLI. The CLI's choices come from the profile table,
    not from a second list.
*   **Instruction count.** `Bc64.run` with a limit already counts in its loop. After the run (normal return, limit, or
    an exception such as `EndOfInput`) the machine exposes the number of instructions that run executed. It is set
    once, when the loop ends, not per instruction. The baseline script always passes a limit.
*   **Assembler guard.** In pass 1, every line that emits instructions (instruction nodes and `.mv`; never `.db` data) is
    matched form by form against the form table. A form not available on the selected `--cpu` becomes a positioned
    `Diagnostic` at the line's position. This is the same position the existing `cannot encode` diagnostics use:
    the node's `lineno`/`col` from the grammar's `positioned`, i.e. the first non-blank character, which on a labelled
    line is the label. No new mnemonic positions are added. The message names the syntax, its CPU and the `--cpu` in
    force. The line emits no bytes, all such lines are reported, and no output file is written (the existing
    error path). Because the shipped table has no bc8186 form, every existing source assembles to identical bytes with
    either `--cpu`.
*   **e2e profile mechanism.** `run_tests.py --machine NAME` sets `BC64_E2E_MACHINE=NAME` in the e2e suite's environment
    only (the `--update-golden` pattern). Without the option the e2e environment is unchanged. Golden protection: the
    goldens are bc64's, so a golden update on a profile other than `bc64` is refused at two levels. (a) `run_tests.py`
    checks the **effective** e2e environment: the CLI options plus any inherited `BC64_UPDATE_GOLDEN`/`BC64_E2E_MACHINE`.
    It exits 2 when an update would run on a non-bc64 profile. (b) The golden writers (the harness's `check_golden` and
    the smoke test's transcript update) refuse to write, with a clear failure, when `BC64_E2E_MACHINE` names a non-bc64
    profile. Direct `unittest` runs are covered too. When the variable is set, `run_session`, the smoke test and the ROM
    e2e test add `--machine NAME` to their command line. The in-process web e2e (`test_e2e_web`) builds its machines with
    that profile through an optional `machine` parameter of `WebMachine` (default `bc64`). This is not a web console
    selector: the page and worker never pass it. When the variable is unset, every command line and machine is exactly
    today's.
*   **Baseline workloads** (all on temp copies, never the repo tree; built tree required):
    1. **Boot to `A>`**: ROM, A = `os.bdd`, B = blank, no keys. The run ends at end of input at the first prompt.
    2. **`texted.b` compile, per pass**: A = `bcc.bdd`, B = `work.bdd` with `TEXTED.B` and the headers it includes (as
       the corpus libs put them). `bcc b:texted`, `bcc2 b:texted` and `bcc3 b:texted` run as three chained sessions
       (each starts from the B image the previous one left). Each pass's share is its session minus a boot-and-`exit`
       session on the same discs (the #107 D6 difference method). The total is the sum. The instruction limit of these
       sessions is the texted-specific **2,000,000,000** that `test_e2e_bcc64_bcc_corpus_texted` uses. The corpus libs'
       default of 200 M is below BCC's share alone.
    3. **`BDOS.SYS` link with BLINK**: as `test_e2e_bcc64_blink_bdos` / `link_on_bc64`. B holds the four bdos objects,
       and the keys are `b:` then `blink bdos` then `exit` (the reference session's form). The share is again minus the
       boot-and-`exit` session (with the same `b:` step).
    **Completion checks.** No number is recorded for a session that did not finish its work. A limit stop (the run
    returns without a halt or end of input), a missing boot prompt, an `error` in the output or a missing `ok` of a pass
    makes the script exit non-zero without printing a table. So does a missing output on B: `TEXTED.TOK` after BCC,
    `TEXTED.IR` after BCC2, `TEXTED.O` after BCC3, and `BDOS.PRG` after BLINK, whose bytes must equal the built
    `src/bdos/bdos.prg` (as the e2e test checks). Optionally the script checks the outputs against the host oracles
    (`bc --tok/--ir/--obj`), as the corpus libs do.
    For each workload the script records the guest instructions and the native wall seconds of the session run alone,
    in-process (no subprocess or launcher overhead). It also records the date, the commit, the Python version and the
    profile (`--machine`, default `bc64`). The output is a Markdown table ready to paste.

---

## 3. Key Decisions & Assumptions

*   **D-1 Tags live on the forms, not in a side list.** `InstructionForm` gains `cpu` (default `bc8183`). All 67 current
    forms are bc8183. One table stays the single source for the CPU, `bc81asmc` and later BASM (02-emulator §2, G14).
*   **D-2 No real bc8186 form lands.** The shipped `FORMS` is unchanged apart from the tag: same count, same layouts,
    `EXT_SUBOPS` unchanged. #215 adds the first one.
*   **D-3 Guards are proved with an injected table** (story-file assumption, accepted). Tests build a copy of `FORMS` in
    which a real, executable bc8183 form (for example `jrx.label` or a 16-bit ALU form) is retagged `bc8186`, and pass
    it to the CPU or assembler explicitly. On bc8183 the form stops or is rejected. On bc8186 it runs or assembles
    exactly as today. This proves the tag machinery end to end without inventing an encoding.
*   **D-4 Guard cost.** No per-instruction work when the CPU lacks no form of its table (always, today). The bc64
    baseline must not measure a guard.
*   **D-5 Stop semantics** follow the unknown-`EXT` precedent: stderr and trace line, `kill`, exit 0, `bc64.dmp`. This
    holds for the bc8186-on-bc64 stop and for the unknown `5F` code (the issue: "stops cleanly … as an unknown `EXT`
    sub-opcode does today").
*   **D-6 e2e on both profiles: owner-approved deviation (owner note 2026-12-21: the /grind rules take precedence).**
    This pipeline delivers the mechanism (`run_tests.py --machine`, the harness, smoke, ROM and web e2e tests), the unit tests,
    `run_tests.py --group e2e --changed origin/master --tier quick` on bc64, `--tier happy --machine bc64+`, and the new
    profile-identity module whole. It does not run the whole e2e set on bc64+. That run is left to CI or the owner
    (`python3 run_tests.py --group e2e --machine bc64+`), and the PR says so explicitly.
*   **D-7 A profile-identity e2e module** (new, area `emulator`, in `HAPPY`): the smoke session on ROM + `os.bdd` and the
    `--no-floppy` monitor session, each run on bc64 and on bc64+, with byte-identical printer output and `bc64.dmp`.
    Because it is in `HAPPY`, the existing PR CI job checks both profiles without any CI change.
*   **D-8 `--machine` is not a headless trigger.** It does not change I/O. `bc64.py ROM --machine bc64+` on a terminal
    is the console. The docs' "any option" sentence is amended.
*   **D-9 `bc81asmc --cpu` default is `bc8183`**, and choices are `bc8183`, `bc8186`. Every program is bc8183 code
    today, so the strict default changes nothing. `bcos_rom.py` also passes `--cpu bc8183` **explicitly**, so a later
    default change (#215/#301) can never let a bc8186 form into the ROM (owner 2026-12-15: one bc8183 ROM for every
    machine). Other `buildos`/`buildtools` calls are left as they are (they get the default).
*   **D-10 Instruction count source.** The existing counted loop of `Bc64.run` provides it (owner 2026-12-15: no
    profiler). There is no new CLI flag and no per-instruction hook. The test-only `e2e_count_launcher.py` is not used
    by the script.
*   **D-11 Code sizes in the baseline come from `src/bc/code_size.csv` (owner note 2026-12-21).** The table quotes the
    latest row (date, bytes) of the main programs: `prg/bdos`, `bcc64/bcc`, `bcc64/bcc2`, `bcc64/bcc3`,
    `bcc64/blink` (flat), `prg/basm`, `prg/basm2`, `prg/texted` and the other `prg/` apps. The linked toolchain programs
    have no `prg/` row. For them the table quotes the sizes already recorded in `docs/06-bcc64.md` (`BCC.PRG`,
    `BCC2.PRG`, `BCC3.PRG` and `BLINK.PRG` code, linked) with that provenance, in a column kept apart from the flat CSV
    sizes. There is no `code_size.py` run and no clean rebuild for sizes. Only a program recorded in neither place is
    marked "not recorded", and that is a stated deviation.
*   **D-12 Size log skipped: estimated code-length change ≤ 2 % (estimate: 0 %).** No B or assembly source changes. The
    ROM, `BDOS.SYS` and every program are byte-identical.
*   **D-13 Where the numbers live.** The table goes in `docs/01-emulator.md` › Performance › "bc64 baseline (#299)", with
    the reproduce command and the conditions. A bullet in `docs/07-toolchain-design.md` › Appendix: measurements gives
    the method. The script is `scripts/measurements/baseline.py`. The roadmap's "How progress is measured" may link the
    table.
*   **D-14 Versions (G9).** The behaviour of the CPU and `bc81asmc` changes, so the dated version strings are bumped:
    the CPU's version comment, and the `bc81asmc` description `v1.3 (240914)` → v1.4 with today's date. Neither is in a
    golden or a test. The current-version references in the docs move with them: `docs/02-assembler.md` (intro "The
    current version is …") and `README.md` (the CPU row and the "currently v1.3 (240914)" line). T7 updates them, and
    the older history entries stay.
*   **D-15 Decision record.** A new `G20` in `design-decisions.md` covers machine profiles and ISA feature tags: the tags
    on the forms, the superset rule, the stop semantics, the bc8183 ROM rule and the `--cpu` default.
*   **Assumption A-1** (accepted, from the story file): "the ROM build passes it" means the ROM build runs with
    `--cpu bc8183` and succeeds. D-9 satisfies both readings.
*   **Assumption A-2**: the e2e set stays bc64's. The bc64+ profile reuses the same goldens (byte-identical output),
    and no bc64+-only goldens are added (none exist before #215).

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| CPU names | `bc8183`, `bc8186` | issue scope | `bc8183_isa.py` |
| Feature sets | bc8183 → {bc8183}; bc8186 → {bc8183, bc8186} | superset (M2) | `bc8183_isa.py` |
| Profiles | `bc64` → bc8183 (default); `bc64+` → bc8186 | issue scope | `bc64_machine.py` |
| `bc81asmc --cpu` default | `bc8183` | D-9 | `bc81asmc.py` |
| ROM build CPU | `--cpu bc8183`, explicit | D-9, owner 2026-12-15 | `bcos_rom.py` |
| e2e profile variable | `BC64_E2E_MACHINE` (unset = no `--machine` arg) | explicit command line, like `BC64_UPDATE_GOLDEN` | `run_tests.py`, `e2e_harness.py` |
| Stop on a lacking form / unknown `5F` code | stderr + trace line, `kill`, exit 0, dump | D-5 | `bc8183_cpu.py` |
| Code sizes in the baseline | latest `src/bc/code_size.csv` rows | D-11, owner 2026-12-21 | `docs/01-emulator.md` |

### 3.2 Open Questions

No open questions. The AC gaps are closed by the owner note of 2026-12-21 (D-6, D-11) and by the story file's
assumptions (D-3, A-1).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | ISA feature tags and form helpers | — | `Medium` |
| `T2` | CPU: feature guard and clean stop on an unknown `5F` code | `T1` | `High` |
| `T3` | Machine profiles, `--machine` and the run's instruction count | `T2` | `Medium` |
| `T4` | `bc81asmc --cpu` guard; ROM build on bc8183 | `T1` | `Medium` |
| `T5` | e2e on a chosen profile; profile-identity e2e module | `T3` | `Medium` |
| `T6` | Baseline script and the recorded bc64 table | `T3` | `Medium` |
| `T7` | Docs, agent notes and decision G20 | `T4`, `T5`, `T6` | `Low` |

### T1 — ISA feature tags and form helpers

*   **Goal**: every form in `src/bc8183_isa.py` carries the CPU that has it. The module knows the CPU names, each
    CPU's feature set, and has pure helpers that the CPU and the assembler share (§2.4).
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc8183_isa.py` (`InstructionForm`, `_form`, `_build_forms`); the docstring.
*   **Definition of Done**: `cpu` field on `InstructionForm` with every current form `bc8183`. CPU-name constants and
    feature sets (bc8186 ⊇ bc8183). Helpers take an explicit form table (default `FORMS`): (a) the forms not available
    on a CPU; (b) the form of a table whose fixed nibbles and bits match given bytes (None when none). An unknown CPU
    name is a clear error. The module still imports nothing from the tools (only the standard library it already uses,
    `dataclasses`; `test_module_imports_only_the_standard_library`) and has no side effects. `FORMS` count, layouts and keys
    are unchanged. The single-source guard still passes.
*   **Tests expected**: unit, in a **new** module under `src/tests/`. Every form's tag is a known CPU name, and every
    current form is bc8183. bc8186's set contains bc8183's. On a real table no form is unavailable on either CPU. On an
    injected table with one form retagged bc8186, that form (and only it) is unavailable on bc8183. Byte matching finds
    the right form for representative encodings and none for an unused encoding. No count pins (owner rule).
*   **Tests to modify**: None.

### T2 — CPU: feature guard and clean stop on an unknown `5F` code

*   **Goal**: the CPU runs as a given CPU (`bc8183` default) over a form table (default `FORMS`). A form it lacks stops
    it cleanly with a clear message, and an unknown 16-bit ALU code stops it cleanly on any CPU.
*   **Depends on**: `T1`
*   **Complexity**: `High`. This is the hot loop of every run and e2e test; a mistake shows up everywhere.
*   **Pointers**: `src/bc64/bc8183_cpu.py` (`Bc8183.__init__`, `op_CLC` `CLC_EXT` branch, `op_EXT` stop as the model,
    `run_next_opcode`, version comment per D-14); `src/tests/test_isa_single_source.py` (no ISA int literals).
*   **Definition of Done**: behaviour per §2.4 "CPU guard" and "Unknown `5F` code". There is no per-instruction cost when
    the CPU lacks no form (D-4). The messages name the address and the instruction, and for the guard also the CPU
    that has it and the running CPU. The stop gives exit 0 and a dump through the existing halt path. Every defined
    encoding behaves byte-for-byte as before, so the existing emulator suite stays green unchanged. The CPU version
    comment is bumped (D-14).
*   **Tests expected**: unit, **new** module(s) in `src/bc64/tests/`. A bc8183 CPU with an injected table (a real form
    retagged bc8186) stops at that instruction: `kill` set, PC not advanced past it, nothing executed, the message on
    stderr. The same program on a bc8186 CPU executes it as today. An unknown `5F` group, and an unknown op in a known
    group, stop cleanly with the message on both CPUs and raise no exception. A CLI subprocess run of a tiny ROM with an
    unknown `5F` code exits 0 and writes the dump.
*   **Tests to modify**: None. Checked: no existing test pins the `KeyError` (`grep` of `src/bc64/tests` for `5f` and
    `KeyError`).

### T3 — Machine profiles, `--machine` and the run's instruction count

*   **Goal**: one emulator, two profiles. `Bc64(…, machine='bc64'|'bc64+')` and `bc64.py --machine`. The machine
    exposes the instruction count of its last counted run.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc64/bc64_machine.py` (`Bc64.__init__`, `run`); `src/bc64.py` (`build_parser`, `is_headless`,
    `main`); `src/bc64/bc64_web.py` (positional construction must keep working); `src/bc64_toolchain.py` (passes argv
    through).
*   **Definition of Done**: profile table per §3.1. The `machine` parameter defaults to `bc64`, and existing positional
    calls are unaffected. An unknown name is a `ValueError`. The CPU gets the profile's CPU. `--machine` uses the
    profile table's names as choices, defaults to `bc64`, is a usage error (exit 2) on a bad name, is not a headless
    trigger (D-8), and appears in `--help`. `run` exposes the executed count however it ends (§2.4), without
    per-instruction cost beyond today's counted loop. `bc64.py ROM --machine bc64+` boots the ROM and discs exactly as
    bc64.
*   **Tests expected**: unit, **new** module(s) in `src/bc64/tests/`. Default profile is bc64 with CPU bc8183, and bc64+
    has bc8186. Unknown profile is rejected. CLI parse: default, both names, bad name exit 2, `--machine` alone is not
    headless, help lists it. The count after a halt, after a limit stop and after end of input equals the instructions
    executed (small ROMs with known instruction counts). A ROM run under both profiles gives identical output.
*   **Tests to modify**: None.

### T4 — `bc81asmc --cpu` guard; ROM build on bc8183

*   **Goal**: `bc81asmc --cpu bc8183` (default) rejects any form not available on bc8183 with a positioned error, and
    `--cpu bc8186` accepts it. The ROM build passes `--cpu bc8183`.
*   **Depends on**: `T1`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bc81asmc.py` (`main`, `first_pass`, `compile`, `assemble_text`, version string per D-14);
    `src/bc81asmc/bc81asmc_obj.py` (reuses `first_pass`); `src/bc81asmc/bc81asmc_ast.py` (instruction vs data nodes);
    `src/bc81asmc/bc81asmc_diag.py` (positioned diagnostics); `src/bcos_rom.py` (`build`, `assemble_flat`).
*   **Definition of Done**: behaviour per §2.4 "Assembler guard", in flat and `--obj` mode. The CPU and the form table
    reach pass 1 explicitly (CLI → `assemble_text`/`compile`/`compile_object` → `first_pass`), defaulting to `bc8183`
    and `FORMS`. `--cpu` takes choices `bc8183`/`bc8186`, and a bad value is exit 2. `bcos_rom.build` passes
    `--cpu bc8183` to every `--obj` call and uses bc8183 for the flat check. The ROM image stays byte-identical. Every
    existing source assembles to identical bytes with either `--cpu`. The `bc81asmc` version is bumped (D-14).
*   **Tests expected**: unit, **new** module(s) in `src/bc81asmc/tests/` and, for the ROM build, a new module under
    `src/tests/`. With an injected table (a real form retagged bc8186), the line using it on bc8183 gives one
    diagnostic naming the CPU, at the line's position (the `cannot encode` convention, §2.4). This includes a
    labelled line (`lbl: <instr>`), where the column is the label's. Other lines are unaffected. Several such lines give one
    diagnostic each. `.db` bytes that look like the form give no error. The same source with bc8186 gives the same
    bytes as without the retag, in flat and `--obj`. CLI: `--cpu` default and both values parse, a bad value exits 2,
    and a real source gives identical output with either value. ROM build: two separate observations, no tree writes
    (`copy_sources` to a temp dir). (a) Every `--obj` subprocess command carries `--cpu bc8183`, seen through the
    build's command runner. (b) The in-process flat assembly (`assemble_flat` → `assemble_text`) is called with
    CPU bc8183, seen by observing that call. The subprocess runner cannot see it.
*   **Tests to modify**: None.

### T5 — e2e on a chosen profile; profile-identity e2e module

*   **Goal**: the whole e2e set can run on `bc64+` with one option, and a small new e2e module proves both profiles are
    byte-identical on the real ROM and discs (D-6, D-7).
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Amended in**: `A1` (`Tests to modify` names the harness self-test that writes a golden in update mode; it must
    pin the bc64 profile, because a bc64+ e2e run now hands it `BC64_E2E_MACHINE=bc64+`).
*   **Pointers**: `run_tests.py` (`main`, the `--update-golden` env pattern, docstring); `src/tests/e2e_harness.py`
    (`run_session`); `src/tests/test_bc64_smoke.py` (`SmokeSessionTests.run_session`); `src/tests/test_e2e_rom.py`
    (`RomBootTests`); `src/tests/test_e2e_web.py` (`WebEquivalenceBase.machine`, the direct `Bc64` construction in
    `WebEquivalenceTests`); `src/bc64/bc64_web.py` (`WebMachine.__init__`); `src/tests/e2e_areas.py` (`MODULE_AREA`,
    `HAPPY`); `src/tests/test_areas.py`; `src/tests/test_run_tests_e2e_options.py` (runner-injection style).
*   **Definition of Done**: behaviour per §2.4 "e2e profile mechanism". `run_tests.py --machine NAME` affects only the
    e2e suite. An unknown name exits 2. A golden update on a non-bc64 profile is refused at both levels of §2.4:
    the effective-environment check in `run_tests.py` (exit 2, inherited variables included) and the golden writers
    (harness `check_golden`, smoke transcript update). `WebMachine` takes an optional `machine` (default `bc64`). The
    web page and worker do not change, and `test_e2e_web` builds its machines with the selected profile. Without the
    option, the e2e environment, every emulator command line and every machine are unchanged. A new e2e module (area `emulator`, listed in `HAPPY`)
    runs the smoke session and a `--no-floppy` monitor session on bc64 and on bc64+, and asserts byte-identical output
    and `bc64.dmp`. `test_areas` stays green. Verified locally: the new module whole;
    `run_tests.py --group e2e --changed origin/master --tier quick`;
    `run_tests.py --group e2e --tier happy --machine bc64+`. **No full-tier run** (D-6).
*   **Tests expected**: unit (new module under `src/tests/`): `--machine` reaches the e2e suite's environment only, the
    unit suites never get it, and it is absent without the option. The bad name exits 2. A non-bc64 update exits 2 when
    it comes from the CLI flags and also when it comes from inherited `BC64_UPDATE_GOLDEN`/`BC64_E2E_MACHINE`. The
    harness's golden writer refuses on a non-bc64 profile. `WebMachine` defaults to bc64 and accepts bc64+. A
    harness-level check that a set variable adds `--machine` to the command and an unset one leaves it unchanged
    (through a test-only launcher or an inspected command; implementer's choice). e2e: the new profile-identity module.
*   **Tests to modify**:
    *   `src/tests/e2e_harness.py :: run_session`: must add `--machine` from `BC64_E2E_MACHINE` (AC 1, D-6). No assertion
        changes.
    *   `src/tests/test_bc64_smoke.py :: SmokeSessionTests.run_session`: launches `bc64.py` itself and must pass the
        selected profile (AC 1, D-6). Expectations unchanged.
    *   `src/tests/test_e2e_rom.py :: RomBootTests.test_no_floppy_boots_the_real_rom_to_the_prompt`,
        `RomBootTests.test_bc64_headless_run_matches_the_script`: launch `bc64.py` themselves and must pass the
        selected profile (AC 1, D-6). Expectations unchanged.
    *   `src/tests/e2e_harness.py :: check_golden`: must refuse a golden write when `BC64_E2E_MACHINE` names a non-bc64
        profile (§2.4 golden protection). The compare behaviour is unchanged.
    *   `src/tests/test_e2e_harness.py :: GoldenTests.test_update_mode_writes_golden_silently_on_stdout` (A1): it is a
        self-test of the bc64 golden writer, run inside the e2e suite, so a `--machine bc64+` run gives it
        `BC64_E2E_MACHINE=bc64+` and the refusal of §2.4 (b) fires. Its update-mode calls must pin the profile to `bc64`
        (or unset the variable) in the same way `TempCase.setUp` already clears an inherited `BC64_UPDATE_GOLDEN`. Only
        the environment changes. The assertions stay the same: the golden is written, the update is silent, and a
        rewrite replaces it. The refusal stays in `check_golden` (§2.4 (b)). Do not add the pin to `TempCase` for every
        class, because `SessionRunnerTests` must keep booting on the selected profile (AC 1).
    *   `src/tests/test_bc64_smoke.py :: SmokeSessionTests.test_built_disc_session_matches_transcript`: its transcript
        update must refuse on a non-bc64 profile (§2.4 golden protection). The compare is unchanged.
    *   `src/tests/test_e2e_web.py :: WebEquivalenceBase.machine`, `WebEquivalenceTests.test_scripted_and_sliced_runs_are_identical`
        (and any other direct `Bc64`/`WebMachine` construction in the module): must build the machines with the
        profile from `BC64_E2E_MACHINE`, so the web equivalence tests run on bc64+ too (AC 1). Expectations unchanged.
    *   `src/tests/e2e_areas.py :: MODULE_AREA, HAPPY`: map the new module to `emulator` and add it to the happy tier
        (D-7; `test_areas` requires every e2e module to be mapped).

### T6 — Baseline script and the recorded bc64 table

*   **Goal**: `scripts/measurements/baseline.py` measures the bc64 workloads (§2.4). Its run on bc64 is committed as a
    table that states how to reproduce it.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/density.py` / `blinkfill.py` (script style, `src` on `sys.path`);
    `src/bc64/bc64_machine.py`, `src/bc64/bc64_env.py` (`ScriptedEnvironment`); `src/tests/e2e_bcc_corpus_lib.py`,
    `src/tests/e2e_bcc3_lib.py`, `src/tests/test_e2e_bcc64_bcc3_session.py`, `src/tests/test_e2e_bcc64_blink_bdos.py`,
    `src/tests/test_e2e_bcc64_blink_link.py` (how the sessions are set up and counted); `src/bc/code_size.csv`;
    `docs/01-emulator.md` › Performance; `docs/07-toolchain-design.md` › Speed (the 362 M figure of #108).
*   **Definition of Done**: the script runs from any directory on a built tree. It has an optional `--machine` (default
    `bc64`). It writes only to temp folders and prints a Markdown table: workload, guest instructions, native seconds,
    plus date, commit, Python version and profile. It applies the completion checks of §2.4: on any failed or incomplete
    session it exits non-zero and prints no table. The `texted.b` sessions use the 2,000,000,000 limit. The bc64 run is
    done **once** (it takes tens of minutes: run it in the background). Its output goes into `docs/01-emulator.md` › Performance ›
    "bc64 baseline (#299)": boot to `A>`; `texted.b` BCC, BCC2, BCC3 and total; `BDOS.SYS` link. Below it go the code
    sizes from the latest `code_size.csv` rows. Beside them, in their own column, go the linked toolchain sizes recorded
    in `docs/06-bcc64.md`, copied by hand with their provenance; the script does not parse docs. Programs recorded in
    neither place are marked "not recorded" (D-11). Then come the reproduce command and the conditions. `code_size.py` is not run, and `code_size.csv` is not written.
*   **Tests expected**: unit, a **new** module in `scripts/tests/` for the parts that need no build: argument parsing,
    the share arithmetic (session minus boot), the completion checks (on fake session results: a limit stop, a missing
    output or an `error` makes it fail), the table formatting, and the latest-row lookup in a temp CSV. No test
    runs the long sessions, and no test reads the docs (owner rule).
*   **Tests to modify**: None.

### T7 — Docs, agent notes and decision G20

*   **Goal**: `docs/01-emulator.md` and `docs/02-assembler.md` describe the option and the guard (AC 5). The notes and
    the decision log match.
*   **Depends on**: `T4`, `T5`, `T6`
*   **Complexity**: `Low`
*   **Pointers**: `docs/01-emulator.md` (Options table, Console and headless mode, Exit codes row 0, The bc8183 CPU,
    End-to-end tests › Running them); `docs/02-assembler.md` (Usage, errors, the bcOS ROM build);
    `docs/07-toolchain-design.md` (Appendix: measurements); `docs/specs/memory/design-decisions.md` (G20 after G19);
    `src/bc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md`, root `CLAUDE.md` (the `run_tests.py` examples: add `--machine`);
    the current-version references (D-14): `docs/02-assembler.md` intro, `README.md` CPU row and the "currently
    v1.3 (240914)" line; optionally `docs/analysis/08-roadmap.md` › How progress is measured
    (a link to the table).
*   **Definition of Done**: `--machine` and the profile table are documented (D-8 wording). Both clean stops are listed
    with the exit codes. `run_tests.py --machine` is shown under running the e2e tests, with the note that the full
    bc64+ run is the owner's/CI's. `--cpu` with its default and the positioned error are documented, and so is the ROM
    build's explicit bc8183. A methods bullet for the baseline is in 07. G20 is written per D-15. Docs follow the repo's
    plain style.
*   **Tests expected**: none (docs only; no tests that parse docs, owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit`. All green; this includes the new modules of T1–T6.
*   **e2e (bc64, changed areas)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick`. The ISA,
    emulator and assembler paths select every area, so this is the quick tier of all areas. It must be green.
*   **e2e (bc64+)**: `python3 run_tests.py --group e2e --tier happy --no-build --machine bc64+` plus the new
    profile-identity module whole. Green, with the same goldens.
*   **Not run here (D-6, owner-approved deviation)**: the full e2e set on both profiles,
    `python3 run_tests.py --group e2e --machine bc64+`. The PR names it as left to CI or the owner.
*   **Observable**: `cd src && printf 'ls\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_2_0.b81 --machine bc64+ --disk-a <copy of os.bdd>`
    gives the same output as without `--machine`. A tiny ROM with an unknown `5F` code exits 0 with a stderr line. The ROM
    `bcos_v1_2_0.b81` is byte-identical before and after the change. The baseline table is in
    `docs/01-emulator.md`.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1, A-2 do not affect correctness beyond D-9/D-6; the owner note closed the rest |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T5's protected files are listed up front |
| Required infra reflected (toggle / bicep) | N/A | no toggle key, no infra |

**Self-review note**: The facts were checked against the live code. The unknown-`5F` `KeyError` path is in `op_CLC` →
`self.alu16[...]` → `run_next_opcode` re-raise. `FORMS` has 67 forms and no `cpu` field. Every e2e module except the
web, smoke and ROM tests launches through `run_session`, `test_areas` requires every e2e module to be mapped, and
`code_size.csv` has no `prg/bcc*`/`prg/blink` rows. The two places that need the most care are T2's hot loop, which
must cost nothing when no form is lacking because the baseline depends on it, and T4's form matching, which applies to
instruction lines only and never to `.db`. The owner note of 2026-12-21 settles the two clashes with the AC (D-6 full
e2e on bc64+ left to CI or the owner; D-11 sizes from the CSV). The PR must name both as owner-approved deviations.

Cross-family review: 10 accepted, 0 rejected. The ISA's stdlib import is kept. The web e2e now takes the profile.
The `texted.b` limit is 2 G. The baseline checks that each session completed. The BLINK session starts with `b:`.
The linked tool sizes come from `docs/06-bcc64.md`. The diagnostic position follows the existing `cannot encode`
convention (labelled-line test; no new mnemonic column). The flat ROM check is observed separately. Golden updates
are refused on the effective environment and in the writers. The doc version references move with D-14.

**A1 re-check**: the refusal in `check_golden` is required by §2.4 (b) and T5's DoD, so the conflicting harness
self-test pins its profile, and the refusal stays where it is. The other `test_e2e_harness` tests were checked live:
no other golden write, and no test pins the exact `run_session` command line (`test_seed_is_passed_as_random_seed_flag`
looks up only its own flag). `test_update_mode_does_not_write_when_markers_missing` still fails on the markers first.
No AC changed and no new Open Question. The plan stays `FINAL`.

---

## 7. Amendment Log

| Rev | Request (kind) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | `src/tests/test_e2e_harness.py :: GoldenTests.test_update_mode_writes_golden_silently_on_stdout` fails under `run_tests.py --group e2e --tier happy --machine bc64+`. It sets `BC64_UPDATE_GOLDEN=1` and expects a write, but it inherits `BC64_E2E_MACHINE=bc64+` and hits the golden refusal (test-conflict, T5) | **Accepted** (option 1: pin the profile in the test). **Rejected** (option 2: move the refusal out of `check_golden`), because §2.4 (b) and T5's DoD put the refusal in the golden writers on purpose, so direct `unittest` runs are covered too. The plan was incomplete, not the code. §2.4 (b) changes `check_golden`'s behaviour on purpose in exactly the environment that a bc64+ e2e run gives this self-test (`test_e2e_harness` is mapped to `emulator` and `GoldenTests` is in `HAPPY`). Re-checked live: `TempCase.setUp` already clears an inherited `BC64_UPDATE_GOLDEN`, so the test was always meant to isolate itself from the golden environment. It is the only update-mode write in the module. No AC is weakened and no assertion changes. | Plan Revision A0 → A1. T5: `Amended in: A1`, and `Tests to modify` lists the test (pin `bc64` in its update-mode calls only, assertions unchanged, refusal stays in `check_golden`, no pin in `TempCase`). §6 A1 re-check note. |
