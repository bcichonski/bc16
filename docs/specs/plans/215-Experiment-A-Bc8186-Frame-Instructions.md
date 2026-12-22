# Experiment A: the bc8186 pairs `esei`/`xsxi` and the frame instructions on the host (ISA, CPU, bc81asmc, host bc) Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why**: domain, architecture, decisions and verified facts.
> It does not contain implementation code, pseudocode, line numbers or test bodies.
> The implementation agent works out the **how** against the live code. See §4.

---

## 1. Problem Statement

*   **Context**: #299 (merged, PR #313) gave the emulator two machine profiles (`--machine bc64` = bc8183 CPU, the
    default; `bc64+` = bc8186 CPU), a `cpu` tag on every form of `FORMS` in `src/bc818x_isa.py`, the CPU guard that
    stops a bc8183 on a form it lacks, `bc81asmc --cpu bc8183|bc8186` with a positioned error for a lacking form, the
    ROM built with `--cpu bc8183`, and the recorded bc64 baseline (`scripts/measurements/baseline.py`, table in
    `docs/01-emulator.md` › Performance › "bc64 baseline (#299)"). No bc8186 form exists yet: every form is tagged
    `bc8183`, and the bc8186 executes exactly what the bc8183 does. In B code a variable access is a runtime call
    (`cal :vg16_m2`, or `mov a, k` + `cal :stackvar8*`, about 30 executed instructions), because the bc8183 has no
    frame-relative addressing.
*   **Goal (roadmap step 1.2, "experiment A")**: the first real bc8186 features, on the host only. The new pairs
    `esei` (general purpose) and `xsxi` (frame pointer), and the frame instructions written `mov` with `#[xsxi+o]`, in
    the ISA module, the CPU, `bc81asmc` and the host `bc` templates. `xsxi` mirrors the stack head under ABI v2, so
    BCC2, the IR and BCC3 do not change. Then the budget is measured: the total guest instructions and the code sizes
    for the `texted.b` compile and `BDOS.SYS` (and the boot and the `BDOS.SYS` link, as in the baseline), all-bc8186
    on bc64+ against all-bc8183 on bc64. The result and a recommendation for decision M5 are written into the docs.
    Tests prove recursion, nested arguments, bdio calls, fatal recovery and long offsets.
*   **In scope**: ISA tables and forms; bc8186 execution in the CPU; the bc8183 stop on the new sub-opcodes;
    `bc81asmc` syntax, encoding and guard for the new registers, pairs and forms; `bc --cpu bc8186` (object mode) with
    frame templates; two bc8186-only assembly sources (a small runtime module and a bc8186 variant of `bdioa`); an
    out-of-tree bc8186 build library; one new e2e module on bc64+; a measurement script; the docs, the decision record
    and the M5 recommendation.
*   **Out of scope**: BASM/BASM2 (#300, step 1.3), BCC3 and the on-machine toolchain (#301, step 1.4), `.mv`
    replacement by `mov pp, :label` (#300), a CPU record in BOF/IR objects or a mixed-target link check (#301), ABI v3,
    `ent`/`lev`, block copy and fill (#302), signed support, `brk`, the 16-bit ALU register form reading its second
    pair `q` (D-9), the web console, a disassembler, the emulator speed-up (#303), and any change to the bc64 build
    (ROM, `BDOS.SYS`, programs, discs, goldens) or to `src/bc/code_size.csv`. The owner's decision M5 is not taken
    here.

### 1.0 Acceptance criteria (from the story file; the issue's own AC is a single design-note box, see A-1)

| # | Criterion | Where |
| :--- | :--- | :--- |
| AC-0 | Nothing changes on the bc64 profile: the ROM, every build output, the goldens and the smoke transcript stay byte-identical; bc8186 forms run only on `bc64+` and are rejected by `bc81asmc --cpu bc8183` | D-2, D-4, T1, T3, §5 |
| AC-1 | ISA: pairs `esei`, `xsxi` (M13 numbers) and the frame `mov` forms (M14), tagged `bc8186` | T1 |
| AC-2 | CPU: executes them on bc64+ only; the bc64 profile stops cleanly on them | T1, T2 |
| AC-3 | `bc81asmc`: assembles them with `--cpu bc8186`, rejects them with `--cpu bc8183` | T3 |
| AC-4 | Host `bc`: an opt-in bc8186 code path (frame forms for variable access, `xsxi` mirroring the stack head under ABI v2); default output unchanged | T4 |
| AC-5 | Budget: guest instructions and code size for the `texted.b` compile and `BDOS.SYS` against the bc64 baseline; results and an M5 recommendation in the docs | T7, T8 |
| AC-6 | Tests for recursion, nested arguments, bdio calls and fatal recovery on bc64+ (plus long offsets) | T5, T6 |
| AC-7 | Docs: ISA, emulator, assembler, compiler and analysis pages updated | T8 |

### 1.1 Technical Summary

*   **Touched projects**: `src/bc818x_isa.py`; `src/bc64/bc8183_cpu.py`; `src/bc81asmc/` (grammar, AST, pass-1 guard,
    CLI version); `src/bc/` (`bc.py`, `bc_ast.py`, `bc_ir.py`) and the new folder `src/bc/bc8186/` (`rt8186.basm`,
    `bdioa.basm`); a new test-support build library `src/tests/bc8186_build_lib.py`; a new e2e module
    `src/tests/test_e2e_bc8186_frame.py`; `scripts/measurements/baseline.py` (parameters only) and a new
    `scripts/measurements/experiment_a.py`; the docs.
*   **New patterns**: per-CPU register and pair tables in the ISA module next to the frozen bc8183 tables; a bc8186
    template override per IR op (the recorded IR ops stay the same, only the code text differs); an opt-in,
    out-of-tree "all bc8186" build of `BDOS.SYS`, the libraries and the toolchain programs.
*   **Infrastructure changes**: None. No CI change, no new device, no change to the ROM, `BDOS.SYS`, any shipped
    program, disc or golden.
*   **End-state observable behaviour**: `mov csci, #[xsxi-0x02]` assembles with `bc81asmc --cpu bc8186` to `E3 84 82`
    and is a positioned error with `--cpu bc8183`. On bc64+ it loads the word; on bc64 the CPU stops with
    `mov … at XXXX is a bc8186 instruction; bc8183 CPU stopped` (exit 0, dump). `bc --obj --cpu bc8186 x.b` writes an
    object whose variable accesses are frame instructions. The experiment's B programs give the same printer output on
    bc64+ (bc8186 build) as on bc64 (bc8183 build). `python3 scripts/measurements/experiment_a.py` prints the bc64 and
    the bc8186 workload tables and the size table, and `docs/analysis/01-machine.md` records them with the
    recommendation for M5.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved components & owners

| Component | Technical Owner |
| :--- | :--- |
| ISA module, emulator, assembler, host compiler, bdos module variant, tests, measurement, docs | repo owner (bcichonski) |

#### C2 diagram

```mermaid
flowchart LR
    ISA["bc818x_isa.py<br/>FORMS (+ bc8186 frame forms, appended)<br/>bc8186 registers / pairs"]
    CPU["bc8183_cpu.py<br/>bc8183: stops on E3–E6<br/>bc8186: new regs, pairs, E3–E6"]
    ASM["bc81asmc<br/>--cpu bc8186: new names + mov #[xsxi+o]<br/>--cpu bc8183: positioned errors"]
    BC["bc --obj --cpu bc8186<br/>frame templates (bc_ir override)<br/>entry stub sets xsxi"]
    RT["src/bc/bc8186/rt8186.basm<br/>fhrll8 / fhroll (head + xsxi)"]
    BDIOA["src/bc/bc8186/bdioa.basm<br/>bdio_call / bdio_run / bdio_fatal keep xsxi"]
    LIB["src/tests/bc8186_build_lib.py<br/>out-of-tree all-bc8186 build + discs"]
    E2E["test_e2e_bc8186_frame.py<br/>(bc64+)"]
    EXP["scripts/measurements/experiment_a.py<br/>(uses baseline.py)"]
    ISA --> CPU
    ISA --> ASM
    ASM --> BC
    BC --> LIB
    RT --> LIB
    BDIOA --> LIB
    LIB --> E2E
    LIB --> EXP
    CPU --> E2E
    CPU --> EXP
```

#### Flow diagram (a bc8186 program reads a word variable)

```mermaid
sequenceDiagram
    participant Shell as bdos shell (bc8186 BDOS.SYS)
    participant Stub as program entry stub (bc8186)
    participant F as B function f (bc8186)
    participant RT as rt8186 fhrll8
    Shell->>Stub: bdio_run → cal program
    Stub->>Stub: sys_stackhead ← __end; xsxi ← __end
    Stub->>F: cal :F_main … cal :F_f
    F->>RT: mov a, F; cal :fhrll8 (prologue)
    RT-->>F: sys_stackhead += F; xsxi ← new head (csci kept)
    F->>F: mov csci, #[xsxi-0x02] (one instruction)
    F->>RT: mov a, F|0x80; cal :fhrll8 (epilogue)
    RT-->>F: sys_stackhead −= F; xsxi ← head
    F-->>Stub: ret
    Stub-->>Shell: ret
    Shell->>Shell: bdio_run: xsxi ← kernel's sys_stackhead
```

### 2.2 External Contracts & Evidence

N/A: Internal story. No external repository, service or HTTP client.

#### Source Conflict Log

| Topic | Source A | Source B | Conflict | Chosen Handling |
| :--- | :--- | :--- | :--- | :--- |
| What the story delivers | Issue AC: "Kept as a design note … Nothing is implemented against the current BC64" | Owner-reviewed roadmap `docs/analysis/08-roadmap.md` step 1.2 (PR #298/#312) and the follow-ons #300/#301 ("Depends on #215") | Design note vs implementation | A-1: implement experiment A per the roadmap. The issue AC is kept in spirit by AC-0 (bc64 profile byte-identical). The PR names the deviation |
| `esei`/`xsxi` names in `bc81asmc` | `docs/analysis/01-machine.md`: the names "become register names (they cannot be `#define`d) only in a source assembled for the bc8186" (written for BASM, `04-basm.md`) | `bc81asmc`'s grammar reserves the ISA's register and pair names once, for every `--cpu` | A CPU-dependent grammar | D-7: the six names are reserved on every `--cpu` in `bc81asmc`; using one with `--cpu bc8183` is a positioned error. Checked: no tracked source uses `es`, `ei`, `xs`, `xi`, `esei` or `xsxi` as a name or label. BASM's rule is #300's |
| 16-bit ALU register form on the new pairs | `01-machine.md`: "the bc8186 can read `q` for every pair" | Every bc8183 assembler writes `q` = the implied pair, but a bc8186 source run on a bc8183 would then compute silently with the implied pair | Silent misbehaviour on bc64 | D-9: not in this story; the register form keeps the bc8183 rule on both CPUs. The immediate and one-pair forms take `esei`/`xsxi` on bc8186 |
| Budget values | Roadmap principle 2: "with budgets written down; only what met its budget goes into BASM and BCC" | No numeric budget is written anywhere (checked `docs/analysis/*.md`) | No threshold to meet | A-3: the budget is measured against the bc64 baseline and the existing hard limits; the recommendation states which forms pay; M5 stays the owner's |
| Open points of the ISA sketch | `01-machine.md` › Encoding: "whether loads set `Z`/`N` as `mov` does"; "whether a pair offset should be sign-magnitude" | — | Undecided details | D-5: loads set flags exactly like `mov r, #pair` today (Z/N only when the destination is `a`); pair offset modulo 64 K (the page's recommendation) |
| `mov pp, xsxi` pairs | `01-machine.md` › Moving `xsxi` lists `csci`, `dsdi`, `esei`, `sssi` for `mov xsxi, pp` only | — | The reverse direction is unspecified | D-5: both directions take the same four pairs |
| Constant stores and the address form in templates | Roadmap lists them among the forms; #301 mentions them in templates | The template layer is one op at a time; `csci` liveness after `LDC`+`STV*` is not known without IR changes; B has no address-of a local | Using them needs IR knowledge | D-12: in ISA, CPU and assembler with tests; not used by experiment A's templates. The measurement reports the static count of `LDC`→`STVB`/`STVW` sites as the upper bound of what constant stores could save |

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc818x_isa.py` (`REGISTERS`, `PAIRS`, `MEMORY_PAIR_NAMES`, `ALU16_PAIR_NAMES`, `EXT_SUBOPS`, `LAYOUT_FIELDS`, `InstructionForm`, `_build_forms`, `cpu_features`, `forms_unavailable_on`, `form_for_bytes`) | single source of the encoding (G14, G20). The bc8183 tables stay as they are; bc8186 register/pair tables and the frame forms are added, tagged | Change |
| `src/bc64/bc8183_cpu.py` (`Bc8183.__init__`, `create_registers`, `get_addr`, `alu_getval16`/`alu_setval16`, `op_EXT`, `install_feature_guard`, `feature_stop`, version comment) | bc8183: stop on E3–E6 at no cost to valid code. bc8186: registers 2/3/6/7, the two pairs, E3–E6 | Change |
| `src/bc64/bc64_machine.py` (`MACHINES`) | profile → CPU; unchanged | Reference |
| `src/bc81asmc/bc81asmc_grammar.py` (`paramreg`, `paramreg2`, `_RESERVED`, the `mov` alternatives, `mPSH`/`mPOP`, `mCAL`/`mJMP`/`mJRX`, the 16-bit ALU parsers) | new names; the `#[xsxi+o]` and `[xsxi+o]` operands; `mov xsxi, pp` / `mov pp, xsxi` | Change |
| `src/bc81asmc/bc81asmc_ast.py` (`MOV*`, `check_pair16`, `check_pair_target`, `reject_af_alu`, the 16-bit classes) | encoding of the new forms through the ISA names; register checks | Change |
| `src/bc81asmc/bc81asmc_pre.py` (`RESERVED`, the `#define` check) | rejects `#define` of a register name; gains the six bc8186 names (D-7) | Change |
| `src/bc81asmc/bc81asmc.py` (`first_pass`, `unavailable_forms_in`, `main` description `v1.4 (261221)`) | the pass-1 guard gains the register/pair check; version per G9 | Change |
| `src/bc81asmc/bc81asmc_obj.py` | reuses `first_pass`; object mode must work for the new forms (no fix records in them) | Reference |
| `src/bc/bc_ir.py` (`OPS`, `_var_text`, `_move_text`, `render`) | the bc8186 template override for `LDVB`, `LDVW`, `STVB`, `STVW`, `ENTER`, `LEAVE` | Change |
| `src/bc/bc_ast.py` (`Context`, `Context.op`, `object_entry_text`, `object_declarations`, `Context.object_entry`) | carries the CPU; bc8186 entry text; the `rt8186` link name in the declarations, not as an IR op | Change |
| `src/bc/bc.py` (`main`, `compile`, `assemble_object`, description) | `--cpu {bc8183,bc8186}`; passes `--cpu` to `bc81asmc --obj` | Change |
| `src/bc/runtime.basm` | the bc8183 runtime; **unchanged** (also linked into bc8186 programs: its cell-based routines stay valid) | Reference |
| `src/bc/bc8186/rt8186.basm` (new) | module `RT8186`: `fhrll8`, `fhroll` = `stackheadrll8`/`stackheadroll` plus `xsxi` ← the new head | New |
| `src/bdos/bdioa.basm` | the bc8183 bdio module (`bdio_call`, `bdio_run`, `bdio_fatal`); **unchanged** (also assembled by BASM on the machine, `test_e2e_basm_lib_6`) | Reference |
| `src/bc/bc8186/bdioa.basm` (new) | the bc8186 variant of module `BDIOA` for the experiment's `BDOS.SYS` | New |
| `src/bdos/*.b`, `src/bcc64/*.b`, `src/bdos/*a.basm`, `src/bcc64/*a.basm` | compiled/assembled by the experiment build; unchanged. Audit fact: no `*a.basm` other than `bdioa` and no B source writes `sys_stackhead` | Reference |
| `src/buildos`, `src/buildasm`, `src/bcl`, `src/makedisc`, `src/*.bddmanifest` | the steps the experiment build mirrors (out of tree); unchanged | Reference |
| `src/blink.py` (`--lib`, module search) | links the experiment's objects; unchanged | Reference |
| `src/tests/bc8186_build_lib.py` (new) | test-support library: the all-bc8186 build in a temp folder, and the discs | New |
| `src/tests/test_e2e_bc8186_frame.py` (new), `src/tests/e2e_areas.py` (`MODULE_AREA`) | the AC-6 scenarios on bc64+; area `compiler` | New / Change |
| `src/tests/test_e2e_bdos_fatal.py`, `src/tests/e2e_harness.py` | how a disc program is built and a fatal session checked; how sessions launch | Reference |
| `scripts/measurements/baseline.py` (`Measure`, `boot_workload`, `texted_workload`, `link_workload`) | disc paths become parameters with today's defaults | Change |
| `scripts/measurements/experiment_a.py` (new) | the budget measurement | New |
| tests that iterate `FORMS` (see T1, T3) | scoped by CPU | Change (listed) |
| `docs/02-assembler.md`, `docs/01-emulator.md`, `docs/03-compiler.md`, `README.md`, `docs/analysis/01-machine.md`, `docs/analysis/05-bcc.md`, `docs/analysis/08-roadmap.md`, `docs/analysis/README.md`, `docs/07-toolchain-design.md`, `docs/specs/memory/design-decisions.md`, `src/*/CLAUDE.md` | documentation, decision G21, results | Change |

### 2.4 Key Algorithms & Behaviour

*   **Registers and pairs (M13).** New register numbers: `EI` = `2`, `XI` = `3`, `ES` = `6`, `XS` = `7`. New pairs,
    encoded as their segment register's number like every pair: `esei` = `6` (ES:EI), `xsxi` = `7` (XS:XI). They are
    bc8186 registers: the ISA keeps the bc8183 tables (`REGISTERS`, `PAIRS`, `MEMORY_PAIR_NAMES`, `ALU16_PAIR_NAMES`,
    `EXT_SUBOPS`, …) byte for byte as they are and adds tagged bc8186 tables beside them, with a helper that gives the
    registers and pairs of a CPU (bc8186 ⊇ bc8183, the G20 superset rule). Number `0` stays reserved, `A`/`E` free.
*   **Where the new registers are accepted (bc8186 only).** As 8-bit registers: the register fields of `mov r, 0xHH`,
    `mov r1, r2`, the data register of `mov r, #pair` / `mov #pair, r`, `psh`/`pop`, the 8-bit ALU register form
    `58 ro`. As memory pairs: `mov r, #esei|#xsxi`, `mov #esei|#xsxi, r`, `cal pair`, `jmp t, pair`, `jrx t, pair`. As
    16-bit ALU pairs: the immediate forms and the one-pair forms (`inc`, `dec`, `not`). Not accepted (unchanged
    bc8183 rules): `in`/`out` registers (A11), `jmr t, r`, `clr pair` (A9), the register-register 16-bit form (D-9),
    and `af` stays rejected (A8).
*   **Frame instructions (M14 syntax; encoding as the sketch in `docs/analysis/01-machine.md` › Encoding).** One
    mnemonic `mov`. `#` marks memory and its side gives the direction. The base is only ever `xsxi`, written with the
    offset inside the brackets: `#[xsxi+0x05]`, `#[xsxi-0x02]`, `#[xsxi+0x0140]`, `#[xsxi+ci]`, `#[xsxi+dsdi]`. The
    width comes from the operands: an 8-bit register moves a byte, a pair a word; a constant source is a byte when
    written `0xHH` and a word when written `0xHHHH`; a constant offset is short when written `0xHH` and long when
    written `0xHHHH` (the strict hex rule). Only `+` is allowed before a register or pair offset; a constant offset
    takes `+` or `-`.

    | Sub-op | Second byte | Then | Form |
    | :--- | :--- | :--- | :--- |
    | `E3` | `r m`: r = data register (a pair: its segment number); m = `s w k k` (s = 1 store, w = 1 word, kk = offset kind) | offset | `mov r|pp, #[xsxi+o]`, `mov #[xsxi+o], r|pp` |
    | `E4` | `p k`: p = destination pair, k = offset kind | offset | `mov pp, [xsxi+o]` (the address, no memory access) |
    | `E5` | `w k`: w = 0 byte / 1 word, k = offset kind | offset, then `ii` or `hh ll` | `mov #[xsxi+o], 0xHH|0xHHHH` |
    | `E6` | `0 p` / `1 p` | — | `mov xsxi, pp` / `mov pp, xsxi` |

    Offset kinds: `0` short constant, one byte, 8-bit sign-magnitude −127…+127 (G5); `1` long constant, two bytes,
    16-bit sign-magnitude −32767…+32767 (G5, like `jrx`); `2` register, byte `r0`, zero-extended 0…255; `3` pair,
    byte `p0`, added modulo 64 K. The address `xsxi + offset` wraps at 64 K. A word is big-endian (G6): the byte at the
    address goes to the segment register, the next byte to the index register. The low nibble of `r0`/`p0` is `0` (kept
    for later variants). The 30 forms are appended **after** the 67 bc8183 forms in `FORMS`, tagged `bc8186`, so every
    bc8183 form keeps its index (BASM's form ids, the `.BAI` ids and BASM2's table depend on it). Each form has its own
    fixed nibbles (the `m`/`k`/`w`/`d` nibbles are fixed per form), so `form_for_bytes` and the "one form per layout"
    rule keep working. The layout notation gains the field letters it needs (for example, a 16-bit offset distinct
    from a 16-bit immediate), documented in the module docstring. Reference bytes (from the page): `mov csci,
    #[xsxi-0x02]` = `E3 84 82`; `mov #[xsxi+0x05], a` = `E3 18 05`; `mov a, #[xsxi+ci]` = `E3 12 40`;
    `mov #[xsxi+dsdi], esei` = `E3 6F 90`; `mov dsdi, [xsxi-0x04]` = `E4 90 84`; `mov #[xsxi+dsdi], 0xffdd` =
    `E5 13 90 ff dd`; `mov xsxi, csci` = `E6 08`.
*   **Accepted operands of the frame forms.** Byte data register and register offset: `a`, `ci`, `cs`, `di`, `ds`,
    `ei`, `es`. Word data pair and pair offset: `csci`, `dsdi`, `esei`. `mov xsxi, pp` / `mov pp, xsxi`: `csci`,
    `dsdi`, `esei`, `sssi`. The assembler rejects anything else with a `cannot encode` diagnostic; the bc8186 CPU,
    given hand-made bytes with another register number in a frame form, stops cleanly (stderr + trace line naming the
    address, `kill`, exit 0, dump), like an unknown `EXT` sub-opcode. `mov csci, #dsdi` (a general-purpose pair as a
    base) gets its own assembler error on every `--cpu`: only `xsxi` is a base, written `#[xsxi+o]`.
*   **No defined names in frame constants (D-18).** In a frame form the width of a constant (a constant offset: short
    or long; a constant source: byte or word) is given by its written hex digits only. A `#define` name there is a
    positioned error ("write the constant as 0xHH or 0xHHHH"), because the define resolver turns a value into an int
    for an operand whose width is already known, and a frame operand's width is not known before its digits are
    read. Defined names keep working everywhere they work today.
*   **Flags (D-5).** A frame load into `a` sets `Z`/`N` from the byte, exactly like `mov a, #pair`. Every other frame
    load, every store, the address form and `E6` leave the flags as they are.
*   **bc8183 CPU on E3–E6 (AC-2, D-4).** It stops before executing, with the #299 message
    (`<syntax> at XXXX is a bc8186 instruction; bc8183 CPU stopped`, stderr and trace, `kill`, exit 0, `bc64.dmp`).
    The valid path costs nothing extra: for the shipped table the bc8183's dispatch table holds the plain handlers
    (no wrapper on the `EXT` nibble, which every `jrx` uses). The bc8186 sub-opcodes reach the `EXT` handler's existing
    unknown-sub-op branch, which identifies the form from the bytes and gives the #299 message. The generic wrapper is
    still installed for a lacking form that its opcode handler cannot recognise (an injected table, as the #299 tests
    do). `E0`, `E7`–`EF` stay unknown sub-opcodes on both CPUs ("unknown sub-opcode", as today).
*   **bc8183 CPU on a bc8186 register or pair in an old form (AC-2, D-10).** Today a bc8183 meeting register `2`,
    `3`, `6` or `7` (for example `mov ei, 0x01`, `psh es`, `mov a, ei`) raises `KeyError`, and a pair `6`/`7` as a
    memory, jump/call or 16-bit ALU pair raises or misbehaves (`get_addr` returns `None`); the emulator prints
    `exception at …` and exits 1. After this story the bc8183 stops cleanly instead: one stderr and trace line naming
    the address of the instruction and the bc8186 register or pair (`… names the bc8186 register ei; bc8183 CPU
    stopped`), `kill`, exit 0, `bc64.dmp`. This must cost nothing on valid code: the detection lives on the miss
    path (for example a register-table miss and the existing exception path of `run_next_opcode`), never as an extra
    per-instruction check. The stop happens before the instruction's write where the handler reads the register first
    (`mov`, `psh`, the ALU, the memory forms); where a handler changes state before it reaches the register (`pop`
    moves `SP` first), that state is documented with the stop in `docs/01-emulator.md` › Known quirks. The existing
    `MEM ACCESS TROUBLE` kill for a non-pair register such as `PC` (pinned by `test_cpu_control`) is unchanged.
*   **bc8186 CPU.** Same decode as the bc8183 for every bc8183 encoding; it adds the four registers (reset 0), the two
    pairs (memory, jump/call targets, 16-bit ALU immediate and one-pair forms) and the `E3`–`E6` handlers. Every
    bc8183 program runs on it unchanged (M2); the profile-identity e2e module keeps proving it.
*   **Assembler guard (AC-3, D-7).** With `--cpu bc8183`, a line that emits a bc8186 form is the existing #299
    diagnostic, and a line that names a bc8186 register or pair (in any operand, any form) is a new positioned
    diagnostic at the line's position (the `cannot encode` convention: the first non-blank character), naming the
    register and the CPU. The line emits no bytes; all such lines are reported; no output is written. `.db` data is
    never checked. With `--cpu bc8186` both are accepted. Every existing source assembles to identical bytes with
    either `--cpu`.
*   **`xsxi` mirrors the stack head (ABI v2 prototype, G16 unchanged).** `sys_stackhead` stays the authoritative cell;
    every bc8186 code path that writes it also sets `xsxi` to the same value:
    1.  **prologue/epilogue** (`ENTER n`/`LEAVE n`): the bc8186 templates have exactly the bc8183 shape (short form
        below 127, long form from 127, including the long form's caller-side `psh cs`/`psh ci` … `pop ci`/`pop cs`
        around the call) but call `RT8186`'s `fhrll8` / `fhroll`. Each keeps the contract of the routine it mirrors
        and also leaves `xsxi` = the new head: `fhrll8` as `stackheadrll8` (in: `a` = the 8-bit move, bit 7 = down;
        out: `csci` preserved, `dsdi` = `&sys_stackhead`, `a` rubbish); `fhroll` as `stackheadroll` (in: `csci` = the
        16-bit move, `a` = 0 up / 1 down; out: `csci` = the new head, `dsdi` = `&sys_stackhead`, `a` rubbish), which is
        why the long template saves and restores `csci` itself;
    2.  **program entry** (bc8186 entry text): it sets `sys_stackhead` to `__end` as today and `xsxi` to the same
        value, then calls `F_main` as today. It pushes nothing, so a bc8186 program (and the bc8186 `BDOS.SYS`) uses
        exactly as much CPU stack as its bc8183 build, and the shell's `… bytes free` figure (`bdio_freemem`, from
        `ss:si`) is the same with either `BDOS.SYS`. The program is not responsible for its caller's `xsxi`: its only
        caller is `bdio_run` (rule 5) or the boot loader;
    3.  **bdio stub** (`src/bc/bc8186/bdioa.basm`, `bdio_call`): saves the caller's `xsxi`, sets `xsxi` from the
        kernel's `sys_stackhead`, marshals the arguments and calls `bdio_dispatch` as today, then restores the caller's
        `xsxi`; the result in `csci` is untouched;
    4.  **fatal escape** (`bdio_fatal` in the same variant): after it restores the kernel's `sys_stackhead` and `ss:si`,
        it sets `xsxi` from that cell, then returns as `bdio_run` returns;
    5.  **program run** (`bdio_run` in the same variant): after the program returns normally, it sets `xsxi` from the
        kernel's `sys_stackhead` (a program has its own cell, so the kernel's still holds `bdio_run`'s caller's head),
        then goes on as today. The fatal path is rule 4.

    So the variant differs from `src/bdos/bdioa.basm` in two sections: `F_bdio_run` and `F_bdio_install` (which also
    holds the local routines `bdio_call` and `bdio_fatal`). Every other section is byte-identical, and in
    `F_bdio_install` the install code before `bdio_call` is unchanged apart from the targets of its local fixes.

    Rules stated and tested together (01-machine.md › The ABI): `xsxi` is preserved across calls (callee-saved; code
    that never touches `XS`/`XI`, such as every bc8183 assembly module and the ROM, complies automatically); `esei` is
    caller-saved like the other pairs (G16); the return value in `csci` is untouched. **No mixed link (D-11):** a bc8186
    program links only bc8186-built B objects (a bc8183 B function between two bc8186 frames would leave `xsxi` stale);
    the bc8183 assembly modules and `runtime.o` are fine (they never touch `xsxi`). Across the bdio boundary mixing is
    fine both ways (rules 2–5). Not enforced by a tool in this story (#301's CPU record), stated in the docs.
*   **bc8186 templates (AC-4, D-12).** Offsets are the ones BCC2 and the host already emit (from the current stack
    head, which `xsxi` mirrors). |offset| ≤ 127 uses the short constant form, otherwise the long form.
    *   `LDVW o`: `mov csci, #[xsxi±o]`.
    *   `LDVB o`: `mov ci, #[xsxi±o]` and `cs` ← `0` (the byte result as today: `ci` = value, `cs` = 0).
    *   `STVW o`: `mov #[xsxi±o], csci`; `STVB o`: `mov #[xsxi±o], ci`. `csci` keeps the value.
    *   `ENTER`/`LEAVE`: as above. All other ops keep their bc8183 template.
    The implementer audits that no op sequence reads `a`, `dsdi` or the flags after a variable op without setting them
    first (the bc8183 routines left `a` and `dsdi` as documented rubbish); the e2e differential runs and the
    byte-identical `texted.b` outputs of the measurement are the end-to-end proof.
*   **`bc --cpu`.** Choices `bc8183` (default) and `bc8186`. `bc8186` is accepted only with `--obj` (with `--tok`,
    `--ir`, `--btap` or a flat build it is a usage error, exit 2): experiment A builds linked programs only, and the IR
    and its expander stay bc8183 (BCC3 is untouched). With `bc8186` the compile records exactly the same IR ops and
    payloads as a bc8183 compile (only the code text differs), the object declares the `RT8186` module dependency in
    its declarations (a `#link rt8186` line, not an IR op), and `bc81asmc --obj --cpu bc8186` assembles it. With the
    default, every output is byte-identical to today's.
*   **The experiment build (`src/tests/bc8186_build_lib.py`).** Pure host build into a caller-given temp folder,
    never into the tree; needs the normal built tree for the unchanged parts. Steps (mirroring `buildos`/`buildasm`,
    with the lists written explicitly in the library, not parsed from the shell scripts):
    `runtime.o` and the bdos assembly modules (`stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha`, `bdosa`) as bc8183
    objects; `RT8186` and the `BDIOA` variant with `--cpu bc8186`; every bdos B library (`std stdio strings stdmem
    bdostls bdosargs bdosh bdioh bdio random`) and `bdos.b` with `bc --obj --cpu bc8186`, then `BDOS.SYS` with
    `blink.py`; the bcc64 libraries (`rdr pre bofw basmi`) with `--cpu bc8186`, `basma`/`basm2a` as bc8183 objects,
    and `bcc`, `bcc2`, `bcc3`, `blink` linked; any extra B program (the e2e programs). Discs: copies of `os.bdd` (via
    `disc.bddmanifest`) and `bcc.bdd` (via `bcc.bddmanifest`) built with `ftool mkdisc` from a staging copy of the
    manifests in which only `BDOS.SYS`, `BCC.PRG`, `BCC2.PRG`, `BCC3.PRG` and `BLINK.PRG` come from the bc8186 build;
    every other file (boot sector, utilities, the `.O` objects and `.H` headers that the tools read) is the normal
    build's. It returns the paths of the images and objects, and the generated object-mode `.basm` texts for static
    counts.
*   **Measurement (`scripts/measurements/experiment_a.py`, AC-5).** On a built tree, in one run on one commit:
    1.  configuration **bc64**: the three `baseline.py` workloads (boot to `A>`, `texted.b` compile per pass and total,
        `BDOS.SYS` link with BLINK) on profile `bc64` with the normal discs;
    2.  configuration **experiment A**: the same workloads on profile `bc64+` with the bc8186 discs (bc8186 `BDOS.SYS`
        and tools). The inputs are the same files (`texted.b` and its headers; the four bc8183 bdos objects for the link);
    3.  completion checks as `baseline.py` (no number from an unfinished session), plus: `TEXTED.TOK`, `TEXTED.IR` and
        `TEXTED.O` of experiment A equal configuration bc64's byte for byte, and the bc8186 BLINK's `BDOS.PRG` equals the
        built `src/bdos/bdos.prg`;
    4.  output: a Markdown workload table (bc64, experiment A, Δ instructions, Δ %, both wall times), a size table
        (linked image bytes of `BDOS.SYS`, `BCC`, `BCC2`, `BCC3`, `BLINK` from the normal build and from the bc8186
        build, Δ, Δ %), and static counts from the bc8186 generated code: frame loads and stores by form (short/long),
        `fhrll8`/`fhroll` call sites, and `LDC`/`LDCD` → `STVB`/`STVW` adjacent sites (the constant-store upper bound).
    The configuration-bc64 guest numbers must equal the #299 table (deterministic counts; the bc64 build is
    unchanged); a difference is reported, not hidden.
*   **Recommendation for M5 (T8, A-4).** Written in `docs/analysis/01-machine.md` › Measure first › "Experiment A
    results (#215)", and limited to what the measurements establish. The measured facts are the aggregate guest
    instructions and the linked sizes of the template set as a whole (variable loads and stores together with the
    `RT8186` moves), and whether every program stays within its limits (the link checks `#codelimit`/`#heap`/32,640
    bytes; `BDOS.SYS` within the loader's 160 sectors). The static counts (frame loads/stores by kind, `fhrll8`/`fhroll`
    call sites, constant-store candidate sites) are reported as counts, not as measured savings. The recommendation
    says which conclusions the aggregate supports (promote the load/store forms and the `xsxi` moves that the
    templates use, or not), and names as **not measured** the families no template uses: constant stores, the address
    form, register and pair offsets, `esei` in compiled code. For ABI v3 it says that the prologue/epilogue share was
    not measured separately; the `fhrll8`/`fhroll` site counts are given as the only proxy. It is marked as a
    recommendation; M5 stays open in `docs/analysis/README.md`, with a link to the results.

---

## 3. Key Decisions & Assumptions

*   **D-1 The issue's AC is superseded by the owner's roadmap (see A-1).** The PR description names this deviation
    explicitly.
*   **D-2 bc64 stays byte-identical.** No change to `runtime.basm`, `src/bdos/*`, `src/bcc64/*`, any build script or
    manifest, the ROM build, the goldens or the smoke transcript. The bc8186 sources live in `src/bc/bc8186/` and are
    built only by the experiment library. §5 checks the build outputs against `origin/master` byte for byte.
*   **D-3 One table, bc8186 forms appended (G20).** The frame forms go into `FORMS`, tagged `bc8186`, after the 67
    bc8183 forms. The bc8183 register, pair and sub-op tables are frozen; the bc8186 additions are separate tagged
    tables. Tests that model a bc8183-only tool's view of `FORMS` (BASM, BASM2, the `.BAI` ids) are scoped to the
    bc8183 forms (BASM is #300).
*   **D-4 No cost on the bc8183's valid path.** The `EXT` nibble is not wrapped for the shipped table; the bc8186
    sub-opcodes stop inside the `EXT` handler's unknown branch with the #299 message. The bc64 guest instruction
    counts are unchanged by construction (no instruction changes); the wall time must not get measurably worse.
*   **D-5 Open points of the sketch, closed.** Flags: loads set Z/N only into `a`, like `mov r, #pair`; stores,
    the address form and `E6` change no flag. Pair offset: modulo 64 K (the page's recommendation); register offset
    zero-extended; constant offsets sign-magnitude (G5). `mov pp, xsxi` takes the same four pairs as `mov xsxi, pp`.
    Short constant range: |o| ≤ 127.
*   **D-6 Encoding as the sketch.** `E3`–`E6` exactly as `docs/analysis/01-machine.md` › Encoding (sketch) and its
    examples; unit tests pin the example bytes in test code (no test reads the docs).
*   **D-7 Names in `bc81asmc`.** `es`, `ei`, `xs`, `xi`, `esei`, `xsxi` are reserved names on every `--cpu`
    (verified unused in the tree); with `--cpu bc8183` any use is a positioned error naming the register and the CPU.
    Two reserved sets are built from the ISA's (frozen, D-3) bc8183 name tables today: the grammar's `_RESERVED`
    (`bc81asmc_grammar.py`) and the pre-pass's `RESERVED` (`bc81asmc_pre.py`, which rejects `#define` of a register
    name). Both gain the six bc8186 names, so `#define es 0x01` is the existing "is a register name and cannot be
    #defined" error on both `--cpu` values.
*   **D-8 A new runtime module, not a changed runtime.** `RT8186` (`src/bc/bc8186/rt8186.basm`, routines `fhrll8`,
    `fhroll`, written with bc8186 forms, 80-character lines like `runtime.basm`) is linked into bc8186 programs next to
    the unchanged `RUNTIME`. Adding routines to `runtime.basm` would change `RUNTIME.O` on `bcc.bdd` and BLINK's table
    fill (#214 A4).
*   **D-9 The 16-bit register form stays bc8183's.** On both CPUs `5F k8 pq` keeps the implied second pair and the
    assembler keeps its check. Reading `q` is left to a later step: no experiment-A template or routine needs it, and a
    bc8186 source with an explicit `q` would run silently wrong on a bc8183.
*   **D-10 A bc8183 stops cleanly on a bc8186 register or pair (AC-2).** §2.4: the bc8183 stops with a clear message
    instead of the `exception at` crash of today, detected only on the miss path, so valid code pays nothing. The
    assembler rejects such lines with `--cpu bc8183` as well (D-7).
*   **D-11 No mixed link, not enforced.** All B objects of a bc8186 program are bc8186-built; bc8183 assembly modules
    and `runtime.o` are allowed. The rule is documented (G21, `docs/03-compiler.md`); the enforcing CPU record in the
    object is #301.
*   **D-12 Templates use load/store and the moves only.** Constant stores and the address form are ISA/CPU/assembler
    features with tests, not template output; the measurement reports the constant-store candidate sites.
*   **D-13 Where the experiment build lives.** `src/tests/bc8186_build_lib.py`, a test-support module (not collected
    as a test, like `e2e_bcc_corpus_lib.py`), used by the e2e module and imported by `experiment_a.py` (as
    `baseline.py` imports the e2e libraries). It writes only to the folder it is given.
*   **D-14 The e2e module.** `src/tests/test_e2e_bc8186_frame.py`, area `compiler`, not in `HAPPY` (not a main
    flow), not `SLOW`; whole module in tens of seconds. Its sessions pass `--machine` explicitly (whatever
    `BC64_E2E_MACHINE` says), like `test_e2e_machine_profiles`. It compares printer outputs between builds and checks
    computed markers in test code; it has no golden file.
*   **D-15 Size log skipped for the shipped build: estimated code-length change ≤ 2 % (estimate: 0 %).** Every bc8183
    program is byte-identical, so `code_size.py --record` is not run and `src/bc/code_size.csv` is not written. The
    bc8186 sizes are the experiment's deliverable, measured by `experiment_a.py` from the linked images and recorded
    in the analysis page.
*   **D-16 Versions (G9: "bump them when the behaviour changes").** All three tools change behaviour, so all three
    are bumped with the implementation date: the CPU's version comment (T2), the `bc81asmc` description
    (`v1.4 (261221)` → v1.5 with the date, T3) and the host `bc` description (`v 1.5 (B 1.5)` → a new dated tool
    version, the language staying B 1.5, T4). The doc references to the current versions move with them in T8
    (`docs/02-assembler.md` intro, `docs/03-compiler.md` intro, `README.md`).
*   **D-17 Decision record G21** in `design-decisions.md` (after G20): the bc8186 registers and pairs, the frame
    instructions and their encoding, the bc8183 stop, the `xsxi` mirror rules (prologue, entry, bdio stub, program run, fatal),
    callee-saved `xsxi`, caller-saved `esei`, no mixed link, the opt-in `bc --cpu bc8186`, and the experiment's
    status (host only; M5 open). G16 gets a one-line pointer to G21; G20's "no per-instruction cost" line is updated
    for D-4.
*   **D-18 Frame constants are literal hex only** (§2.4): a `#define` name in a frame constant operand is a
    positioned error; the width rule stays the written digits.
*   **Assumption A-1 (deviation, accepted from the story file):** the owner's roadmap step 1.2 re-scoped #215 as
    experiment A after the issue was filed; #300/#301 depend on it. The issue's "design note only" AC is not followed
    literally. Not blocking: the roadmap is owner-reviewed and the story file says to proceed.
*   **Assumption A-2:** "the `texted.b` compile and `BDOS.SYS`" as a bc8186 budget means the baseline's workloads run
    with bc8186-built `BDOS.SYS` and toolchain programs on bc64+, plus the linked sizes of those programs. The input
    files and the produced outputs are the same as the baseline's (BCC3 and BLINK still emit bc8183 code), which also
    makes the outputs an end-to-end correctness check. The conservative reading named in the story file.
*   **Assumption A-3:** no numeric budget exists; experiment A writes down the measured numbers against the bc64
    baseline and the existing hard limits, plus a recommendation. Setting a promotion threshold is M5 (owner). Not
    blocking: the deliverable is the numbers.
*   **Assumption A-4:** the aggregate before/after totals (the roadmap's stated method: "the numbers are the
    emulator's total guest instructions and the code sizes"; no profiler, owner 2026-12-15) are enough for this
    story. No per-family controlled builds are made. The recommendation is restricted to what the aggregate shows, and
    the families it cannot separate are named as not measured (§2.4). Not blocking: M5 can ask for a follow-up
    measurement.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Register numbers | `EI` 2, `XI` 3, `ES` 6, `XS` 7; `0` reserved; `A`/`E` free | M13 | `bc818x_isa.py` |
| Pair numbers | `esei` 6 (ES:EI), `xsxi` 7 (XS:XI) | M13, pair = segment number | `bc818x_isa.py` |
| Frame sub-opcodes | `E3` load/store, `E4` address, `E5` constant store, `E6` move `xsxi` | sketch, D-6 | `bc818x_isa.py` |
| Still unknown sub-ops | `E0`, `E7`–`EF` on both CPUs | `E7` reserved, `E8`–`EA` #302, `EC`/`ED` ABI v3, `EF` escape | CPU |
| Offset kinds | 0 short (±127 s-m), 1 long (±32767 s-m), 2 register (0…255), 3 pair (mod 64 K) | sketch, G5, D-5 | ISA, CPU, assembler |
| Accepted registers | byte/offset reg: a ci cs di ds ei es; word/offset pair: csci dsdi esei; `E6`: csci dsdi esei sssi | 01-machine.md, D-5 | ISA, assembler, CPU |
| Flags | Z/N only on a frame load into `a` | D-5 | CPU |
| FORMS order | bc8186 forms after the 67 bc8183 forms | BASM ids stable, D-3 | `bc818x_isa.py` |
| `bc81asmc` reserved names | es ei xs xi esei xsxi on every `--cpu` (grammar and pre-pass) | D-7 | `bc81asmc_grammar.py`, `bc81asmc_pre.py` |
| Frame constants | literal hex only; no `#define` names | D-18 | assembler |
| bc8186 entry stub | sets `xsxi`; pushes nothing | §2.4 rule 2 | `bc_ast.py` |
| bc8183 on a bc8186 register/pair | clean stop on the miss path | D-10 | CPU |
| `bc --cpu` | `bc8183` default; `bc8186` only with `--obj` | D-12, IR unchanged | `bc.py` |
| Short/long template offset | short when \|o\| ≤ 127 | D-5 | `bc_ir.py` |
| bc8186 runtime module | `RT8186` = `src/bc/bc8186/rt8186.basm`, `fhrll8`, `fhroll` | D-8 | new file |
| bc8186 bdio module | `src/bc/bc8186/bdioa.basm`, module `BDIOA`; differs in sections `F_bdio_run` and `F_bdio_install` (`bdio_call`, `bdio_fatal`) only | §2.4 rules 3–5 | new file |
| Experiment's bc8186 programs | `BDOS.SYS`, `BCC`, `BCC2`, `BCC3`, `BLINK` (+ the e2e programs) | A-2 | `bc8186_build_lib.py` |
| New e2e module | `test_e2e_bc8186_frame`, area `compiler`, not HAPPY, not SLOW | D-14 | `e2e_areas.py` |
| Measurement script | `scripts/measurements/experiment_a.py` | AC-5 | new file |
| Results page | `docs/analysis/01-machine.md` › Measure first › "Experiment A results (#215)" | AC-5 | docs |
| Decision id | `G21` | next free G id (G20 is #299) | `design-decisions.md` |
| `code_size.csv` | not written | D-15 | — |

### 3.2 Open Questions

No open questions. Resolution attempts: the issue-vs-roadmap clash is closed by the story file and the owner-reviewed
roadmap (A-1); the measurement reading by the baseline's own workloads (A-2); the missing numeric budget by M5 being
the owner's decision after this story (A-3); the sketch's open points by the page's own recommendations and the
existing `mov` behaviour (D-5); the name reservation by checking the tree (D-7).

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | ISA: bc8186 registers, pairs and frame forms; bc8183 stop; bc8183-scoped table tests | — | `High` |
| `T2` | CPU: bc8186 registers, pairs and the frame instructions | `T1` | `High` |
| `T3` | `bc81asmc`: new names, `mov #[xsxi+o]` forms, register guard; agreement tests for bc8186 | `T1`, `T2` | `High` |
| `T4` | Host `bc --cpu bc8186`: frame templates, entry stub, `RT8186` | `T3` | `High` |
| `T5` | bc8186 `BDIOA` variant and the out-of-tree experiment build library | `T4` | `Medium` |
| `T6` | e2e on bc64+: recursion, nested arguments, long offsets, bdio calls, fatal recovery | `T5` | `Medium` |
| `T7` | Measurement script and the recorded experiment-A numbers | `T5` | `Medium` |
| `T8` | Docs, decision G21, notes, versions and the M5 recommendation | `T6`, `T7` | `Medium` |

### T1 — ISA: bc8186 registers, pairs and frame forms; bc8183 stop; bc8183-scoped table tests

*   **Goal**: `src/bc818x_isa.py` holds the bc8186 registers, pairs and the 30 frame forms (§2.4, §3.1), tagged
    `bc8186`. The bc8183 CPU stops cleanly on them at no cost to valid code. Every test that models a bc8183-only view
    of `FORMS` is scoped to the bc8183 forms, so the suite is green.
*   **Depends on**: —
*   **Complexity**: `High` (the encoding core shared by CPU, assembler and later BASM; a wrong nibble propagates).
*   **Pointers**: `src/bc818x_isa.py` (tables, `LAYOUT_FIELDS`, `InstructionForm`, `_form`, `_build_forms`, helpers,
    docstring); `src/bc64/bc8183_cpu.py` (`op_EXT` unknown branch, `install_feature_guard`, `feature_stop`);
    `docs/analysis/01-machine.md` › Register numbers, Frame instructions, Moving `xsxi`, Encoding (sketch) (read
    only); `src/tests/test_isa_single_source.py` (no int literals outside the ISA).
*   **Definition of Done**: bc8183 tables unchanged in content and order. New tagged bc8186 register and pair tables
    and a helper giving the registers/pairs of a CPU (superset rule, unknown CPU = `ValueError`). Constants for the
    `E3`–`E6` sub-ops and the offset kinds. The frame forms appended after the bc8183 forms, each `cpu='bc8186'`,
    emitted, with unique fixed nibbles, a syntax whose operand count equals its operand tuple, a layout made of known
    field letters (new letters documented), and the length of §2.4. `form_for_bytes` identifies each one from its
    bytes. The module still imports only the standard library and has no side effects. In the CPU: for the shipped
    table the bc8183's dispatch table holds the plain handlers (no wrapper on any nibble); `E3`–`E6` on a bc8183 stop
    with the #299 message and leave PC on the instruction; `E0`, `E7`–`EF` stop as unknown on both CPUs; the #299
    injected-table guard behaviour is unchanged. On a bc8186 `E3`–`E6` are still unknown until T2 (T1 leaves the
    bc8186 behaviour of these bytes undefined by tests).
*   **Tests expected**: unit, new modules in `src/tests/` (ISA) and `src/bc64/tests/` (bc8183 stop). ISA: the new
    numbers and pair mapping; superset of registers/pairs; every bc8186 form is tagged bc8186 and every bc8183 form
    keeps its index and key; the reference bytes of §2.4 decode to the expected form keys with `form_for_bytes`; no
    two emitted forms share their fixed nibbles. CPU: each of `E3`–`E6` (one representative per sub-op, and one long
    form) stops a bc8183 with the message naming the bc8186 syntax, nothing executed, registers and memory untouched;
    the dispatch table is unwrapped; `E7`/`EF` stop as unknown on both CPUs. No count pins.
*   **Tests to modify**:
    *   `src/tests/test_isa_cpu_tags.py :: CpuTagTests.test_every_current_form_is_bc8183` — the frame forms are bc8186
        by design (AC-1); it becomes: every form outside the frame sub-ops is bc8183.
    *   `src/tests/test_isa_cpu_tags.py :: CpuTagTests.test_no_form_is_unavailable_on_a_real_table` — the bc8183 now
        lacks exactly the bc8186-tagged forms; the bc8186 still lacks none (AC-1, AC-2).
    *   `src/tests/test_isa_cpu_tags.py :: CpuTagTests.test_retagged_form_is_unavailable_only_on_bc8183` — on bc8183
        the lacking set is the retagged form plus the real bc8186 forms; bc8186 still lacks none (AC-1).
    *   `src/tests/test_bc818x_isa.py :: FormTableTests.test_form_count_per_family` — its total `len(FORMS) == 67`
        becomes the count of the bc8183-tagged forms (a frozen set); no count of the growing bc8186 set (owner rule;
        D-3).
    *   `src/bc64/tests/test_cpu_features.py :: RealTableTests.test_no_guard_is_installed_when_no_form_is_lacking` —
        the bc8183 now lacks forms; the test keeps "no wrapper in the dispatch table" for both CPUs (D-4) and asserts
        `lacking_forms` empty for bc8186 only.
    *   `src/bc64/tests/test_cpu_control.py :: JrxTests.test_JRX_unknown_ext_opcode_stops_cpu_cleanly` — sub-ops 3, 4
        and 5 are bc8186 frame instructions now (the bc8183 names them in its stop); the test keeps the unknown-sub-op
        check for the sub-ops no CPU has (`0`, `F`, and others of `7`–`F`); 3–6 move to the new tests (AC-2).
    *   `src/tests/test_basm2_forms.py :: Basm2FormsTests.test_every_form_has_its_layout_at_its_id`,
        `Basm2FormsTests.test_mv_follows_the_forms_and_every_entry_fits` — BASM2's table covers the bc8183 forms
        (BASM is #300, M15); iterate and count the bc8183 forms.
    *   `src/tests/test_basmi_forms.py :: BasmiFormsTests.test_every_form_has_its_index_as_id`,
        `BasmiFormsTests.test_no_other_form_defines_and_the_count` — the `.BAI` form ids are the bc8183 forms' indexes
        (unchanged by D-3); compare with the bc8183 forms.
    *   `src/tests/test_e2e_basm_parse.py :: BasmParseTests.test_every_emitted_form_gives_its_form_id_and_operands` —
        BASM parses bc8183 forms only (#300); generate the source from the bc8183 emitted forms.
    *   `src/tests/test_e2e_basm_obj_forms_all.py :: BasmObjAllFormsTests.test_every_emitted_form_is_identical_to_bc81asmc_obj`
        (and the module's source generator) — same reason; the bc8183 emitted forms.
    *   `src/bc81asmc/tests/bc81asmc_isa_forms_tests.py :: IsaFormTableTests.test_every_emitted_form_has_a_representative_line`,
        `IsaFormTableTests.test_every_emitted_form_assembles_to_its_record`,
        `IsaFormTableTests.test_the_cpu_consumes_the_length_of_every_emitted_form` (the module's `EMITTED` list) —
        until T3 the assembler has no syntax for the frame forms; scope `EMITTED` to the bc8183 forms here. T3 extends
        them to every form.

### T2 — CPU: bc8186 registers, pairs and the frame instructions

*   **Goal**: on a bc8186 CPU (`--machine bc64+`) the four new registers, the two pairs and every frame form execute
    as §2.4 says. A bc8183 CPU meeting a bc8186 register or pair in an old form stops cleanly (D-10); otherwise the
    bc8183 is unchanged.
*   **Depends on**: `T1`
*   **Complexity**: `High` (the CPU hot loop; every e2e run goes through it).
*   **Pointers**: `src/bc64/bc8183_cpu.py` (`create_registers`, `get_addr`, `alu_getval16`, `alu_setval16`,
    `op_MOV_*`, `op_PSH`/`op_POP`, `op_CLC`, `op_CAL`, `op_JMP`, `op_EXT`, the stop helpers, version comment per
    D-16); `src/bc64/bc64_machine.py` (`MACHINES`); `src/tests/test_isa_single_source.py`.
*   **Definition of Done**: the bc8186 has registers `2`/`3`/`6`/`7` (reset 0) and the pairs `esei`/`xsxi` wherever
    §2.4 lists them; the frame forms per §2.4 (directions, widths, the four offset kinds, sign-magnitude constants,
    zero-extended register, modulo-64 K pair, 64 K wrap, big-endian words, the address form, `E6` both ways); flags
    per D-5; a register or pair number that a frame form does not accept stops it cleanly (stderr + trace, `kill`,
    exit 0, dump); PC advances by the form's length. On the bc8183, a bc8186 register or pair in any old form is the
    clean stop of §2.4 (message naming the address and the register or pair, `kill`, exit 0, dump, no `exception at`),
    detected on the miss path only; any state a handler changed before the miss is documented (Known quirks). The
    bc8183's valid path costs exactly as after T1 (no new per-instruction work), and every bc8183 encoding behaves
    identically on both CPUs (the existing CPU suite stays green unchanged; the
    profile-identity e2e module stays green). The register-register 16-bit form is unchanged on both (D-9).
*   **Tests expected**: unit, new modules in `src/bc64/tests/` (per the emulator CLAUDE.md: CPU control/ALU style).
    For each sub-op and each offset kind: loads and stores of bytes and words with positive, negative and zero short
    offsets, a long offset beyond ±127, register offset ≥ 0x80 (zero-extended), pair offset that wraps (two's
    complement subtraction), an address that wraps at 64 K, big-endian order, the address form, constant byte and word
    stores (a byte store leaves the neighbour byte), `mov xsxi, pp` / `mov pp, xsxi` for each accepted pair; flags set
    only by a load into `a`; a rejected register stops cleanly; the new registers in `mov`, `psh`/`pop`, `58 ro`; the
    new pairs as memory pairs, as `cal`/`jmp`/`jrx` targets and in 16-bit immediate and one-pair forms; the same bytes
    on a bc8183 stop (T1) or behave as today (old forms). On a bc8183: `mov ei, 0x01`, `mov a, ei`, `psh es`,
    `pop xi`, `58 ro` with `es`, `mov a, #esei`, `mov #xsxi, a`, `jmp z, esei`, `cal xsxi`, `jrx z, esei`,
    `add esei, 0x0001`, `inc xsxi` each stop cleanly with the message and raise no exception; a CLI subprocess run of a
    tiny ROM with one of them exits 0 with the dump. A small program on a `Bc64` with `machine='bc64+'` uses frame
    instructions end to end.
*   **Tests to modify**: None.

### T3 — `bc81asmc`: new names, `mov #[xsxi+o]` forms, register guard; agreement tests for bc8186

*   **Goal**: `bc81asmc --cpu bc8186` assembles every new form and the new registers/pairs where §2.4 accepts them;
    `--cpu bc8183` rejects them with positioned errors (D-7). The assembler and the bc8186 CPU agree on every new form.
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `High` (parsy alternation order: `#[` frame operands vs `#pair`, `esei` vs `es`+`ei`, `0xHH` vs
    `0xHHHH`; plus the guard).
*   **Pointers**: `src/bc81asmc/bc81asmc_grammar.py` (`paramreg`, `paramreg2`, `_RESERVED`, `mov` alternatives,
    `mPSH`/`mPOP`, `mCAL`/`mJMP`/`mJRX`, 16-bit parsers; "more specific alternatives first");
    `src/bc81asmc/bc81asmc_ast.py` (`MOV*`, `check_pair16`, `check_pair_target`, `reject_af_alu`, emit via ISA
    names; `CodeContext.number`/`operand`, the define resolver); `src/bc81asmc/bc81asmc_pre.py` (`RESERVED`);
    `src/bc81asmc/bc81asmc.py` (`first_pass`, `unavailable_forms_in`, version per D-16);
    `src/bc81asmc/bc81asmc_obj.py`; `src/bc81asmc/bc81asmc_diag.py`; `src/bc81asmc/CLAUDE.md` rules;
    `src/bc81asmc/tests/bc81asmc_cpu_guard_tests.py` (#299 style).
*   **Definition of Done**: syntax and encoding per §2.4 and §3.1, in flat and `--obj` mode; the reference bytes of
    §2.4 assemble exactly; out-of-range constants (`+0x80` short, a long beyond ±0x7fff), `-` before a register/pair
    offset, a base other than `xsxi`, `mov csci, #dsdi`, and every non-accepted register/pair are positioned
    `cannot encode` (or parse) errors with clear messages; a `#define` name in a frame constant operand is a
    positioned error (D-18) while defined names keep working in every operand that accepts them today; the six
    bc8186 names are reserved in both the grammar and the pre-pass (D-7); the #299 form guard and the new register/pair guard both fire with `--cpu bc8183` (one
    diagnostic per line, no output written, `.db` never checked); every existing source assembles to identical bytes
    with either `--cpu` (ROM byte-identical); the version is bumped (D-16).
*   **Tests expected**: unit, new modules in `src/bc81asmc/tests/`: parse and encode every new form and register/pair
    use; each error case at its position; `#define` of each of `es`, `ei`, `xs`, `xi`, `esei`, `xsxi` is the
    register-name error with `--cpu bc8183` and with `--cpu bc8186`; a defined name as a frame offset or a frame
    constant source is the D-18 error, and `0x05` vs `0x0005` select short vs long offset and byte vs word store; the register guard on bc8183 in flat and `--obj` (also a labelled line);
    a real source (`bcos.basm` modules or `runtime.basm`) identical under both `--cpu`. Agreement: extend the
    existing table-driven tests so each bc8186 form is assembled with `--cpu bc8186` and executed on a bc8186 CPU
    (the representative line, the record, the consumed length, the opcode agreement cases and the grammar/AST
    coverage guards).
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_isa_forms_tests.py :: IsaFormTableTests.test_every_emitted_form_has_a_representative_line`,
        `IsaFormTableTests.test_every_emitted_form_assembles_to_its_record`,
        `IsaFormTableTests.test_the_cpu_consumes_the_length_of_every_emitted_form`,
        `IsaFormTableTests.test_every_grammar_form_parser_maps_to_an_isa_form` (and the module's `specs()`/`EMITTED`)
        — extended back to every emitted form: specs for the bc8186 forms, each assembled with its form's CPU and run on
        that CPU (AC-3; `src/bc81asmc/CLAUDE.md`: "extend it for new forms"). Assertions unchanged.
    *   `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py :: OpcodeAgreementTests.test_every_form_agrees_between_assembler_and_cpu`,
        `OpcodeAgreementTests.test_case_parser_accepts_exactly_the_instruction_line`,
        `GrammarCoverageGuardTests.test_every_grammar_mnemonic_form_is_in_the_table`,
        `GrammarCoverageGuardTests.test_every_ast_instruction_class_is_assembled` (through the shared `Case`,
        `ALL_CASES`, `assemble`, `execute` helpers gaining a CPU, default bc8183) — bc8186 cases added for the new
        forms, registers and pairs; existing cases and assertions unchanged (AC-3, same CLAUDE.md rule).

### T4 — Host `bc --cpu bc8186`: frame templates, entry stub, `RT8186`

*   **Goal**: `bc --obj --cpu bc8186 x.b` writes an object whose variable accesses are frame instructions and whose
    frame moves and entry keep `xsxi` = the stack head (§2.4 rules 1–2); the default output is byte-identical.
*   **Depends on**: `T3`
*   **Complexity**: `High` (codegen of every bc8186 program; the ABI rules).
*   **Pointers**: `src/bc/bc_ir.py` (`OPS`, `_var_text`, `_move_text`, `render`, `SHORT_OFFSET_LIMIT`,
    `SHORT_MOVE_LIMIT`); `src/bc/bc_ast.py` (`Context`, `Context.op`, `object_entry_text`, `object_declarations`,
    `Context.object_entry`, `VARIABLE_ASSIGNEMENT`'s long-form comment line); `src/bc/bc.py` (`main`, `compile`,
    `assemble_object`); `src/bc/runtime.basm` (`stackheadrll8`, `stackheadroll`, `stackoffsclc8`, `poke16` contracts);
    new `src/bc/bc8186/rt8186.basm`; `src/bc/CLAUDE.md` (code model).
*   **Definition of Done**: `--cpu` per §2.4 (choices from the ISA's CPU names, default bc8183, `bc8186` only with
    `--obj`, else exit 2); templates per §2.4 for `LDVB`, `LDVW`, `STVB`, `STVW`, `ENTER`, `LEAVE` (the long form
    keeps its caller-side save and restore of `csci`) and the entry text (sets `xsxi`, pushes nothing);
    all other ops unchanged; the recorded IR ops/payloads of a bc8186 compile equal the bc8183 compile's; the object
    declares `RT8186`; `rt8186.basm` (module `RT8186`, `.global fhrll8`, `.global fhroll`, `.extern sys_stackhead` and
    the runtime routines it uses; the two separate contracts of §2.4 rule 1: `fhrll8` preserves `csci`, `fhroll`
    returns the new head in `csci`; both leave `xsxi` = the new head; 80-character lines; no blank lines) assembles with
    `--cpu bc8186` and is rejected by `--cpu bc8183`; the audit of §2.4 (no op reads `a`, `dsdi` or flags left by a
    variable op) is done and its result noted in the PR. The host `bc` version is bumped per D-16. With the default
    CPU every compiler output (`.basm`, `.o`, `.tok`, `.ir`) is byte-identical to today's.
*   **Tests expected**: unit, new modules in `src/bc/tests/`: CLI choices and the `--obj`-only rule; for small
    programs the bc8186 text uses the frame forms with the right offsets (short, long beyond ±127, negative own
    variables, positive arguments), the moves call `fhrll8`/`fhroll` (the long form with its `csci` save and
    restore), the entry sets `xsxi` and pushes nothing; on a bc8186 CPU (in-process, no bdos) `fhrll8` keeps `csci`
    and `fhroll` returns the new head, both with `xsxi` = the new head and the cell updated; the IR of a
    bc8186 compile equals the bc8183 one for a corpus sample; the default output equals the output without the
    option for a corpus sample. A host run on a `Bc64` with `machine='bc64+'` of a small linked bc8186 program (no
    bdos: ROM-less, as the CPU tests do, or via the T5 library later) is optional here; T6 covers execution.
*   **Tests to modify**: None.

### T5 — bc8186 `BDIOA` variant and the out-of-tree experiment build library

*   **Goal**: a reusable library builds the all-bc8186 `BDOS.SYS`, libraries and toolchain programs, and the bc8186
    copies of `os.bdd` and `bcc.bdd`, into a temp folder (§2.4 "The experiment build"); the `BDIOA` variant keeps
    `xsxi` across bdio calls, program runs and the fatal escape (§2.4 rules 3–5).
*   **Depends on**: `T4`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bdioa.basm` (sections `F_bdio_run` and `F_bdio_install` with the local `bdio_call`,
    `bdio_fatal`; D13, D19 comments); new
    `src/bc/bc8186/bdioa.basm`; `src/buildos`, `src/buildasm`, `src/bcl`, `src/makedisc`, `src/disc.bddmanifest`,
    `src/bcc.bddmanifest`; `src/ftool_mkdisc.py` (manifest paths are relative to the manifest's folder);
    `src/blink.py` (`--lib`); `src/tests/e2e_harness.py`, `src/tests/e2e_bcc_corpus_lib.py` (paths, disc helpers);
    new `src/tests/bc8186_build_lib.py`.
*   **Definition of Done**: the variant differs from `src/bdos/bdioa.basm` only in the sections `F_bdio_run` and
    `F_bdio_install` (§2.4 rules 3–5; same module name `BDIOA` once staged, same globals and externs, the same bytes in
    every other section, and in `F_bdio_install` the install code before `bdio_call` unchanged apart from the targets
    of its local fixes), follows the 80-character rule, assembles with `--cpu bc8186`. The library: an explicit API (build into a given folder; return
    the paths of `BDOS.SYS`, the four tools, the objects, the two disc images and the generated `.basm` texts; build
    extra B programs on request with either CPU, linked against the matching objects); writes nothing in the tree;
    fails with a clear error when the normal build outputs it needs are missing; the bc8186 `BDOS.SYS` and tools link
    within their limits. `src/bdos/bdioa.basm` and every build script are untouched.
*   **Tests expected**: unit, a new module in `src/tests/` that runs on a **clean checkout** (the `unit` group never
    builds, and CI's unit job has no build outputs): it assembles both `src/bdos/bdioa.basm` and the variant into a
    temp folder itself and compares the objects (same globals/externs; identical bytes in every section except
    `F_bdio_run` and `F_bdio_install`; the install prefix as above); it builds a small program's dependencies from
    sources into a temp folder (both CPUs) instead of reading `src/**/*.o`; it checks the disc staging rules (which
    files are swapped) on staged fixture files in a temp folder, not on the built discs; nothing is written outside
    the temp folder. The library's run against the real built tree is covered by T6 and T7, not by unit tests.
*   **Tests to modify**: None.

### T6 — e2e on bc64+: recursion, nested arguments, long offsets, bdio calls, fatal recovery

*   **Goal**: one new e2e module proves the ABI-v2 prototype rules on the booted system (AC-6, D-14).
*   **Depends on**: `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/test_e2e_bdos_fatal.py` (disc program + fatal session pattern),
    `src/tests/test_e2e_machine_profiles.py` (explicit `--machine`), `src/tests/e2e_harness.py`,
    `src/tests/e2e_areas.py` (`MODULE_AREA`), `src/tests/bc8186_build_lib.py`, new test program(s) under
    `src/bc64/testdata/e2e/` or inline in the module.
*   **Definition of Done**: `src/tests/test_e2e_bc8186_frame.py` builds (once per module) the bc8186 `BDOS.SYS` disc
    and one B test program in both builds, and checks on the booted system. Every comparison is made on the
    program's own output (the text between the command and the next prompt); the boot banner, including its
    `… bytes free` figure, is checked separately and must be the same with either `BDOS.SYS` (the entry stub pushes
    nothing, §2.4 rule 2); a difference there is a failure, not a masked value. (1) recursion (a recursive function with
    locals and arguments, several depths) and nested arguments (calls inside argument lists, several levels) and a
    frame larger than 127 bytes (long offsets) — the bc8186 program on bc64+ prints exactly what the bc8183 program
    prints on bc64, and the values computed in test code; (2) bdio calls in all three pairings: bc8186 program on
    bc8186 `BDOS.SYS`, bc8183 program on bc8186 `BDOS.SYS`, bc8186 program on the normal `BDOS.SYS` (all on bc64+),
    each with file I/O and printing, the same output; (3) fatal recovery: a bc8186 program ends in a runtime fatal
    (for example a division by zero, `0xfd`) inside nested calls on the bc8186 `BDOS.SYS`; the fatal line appears, the
    shell prompt returns and a following command (the bc8186 program again, then `ls`) runs correctly. The module is
    mapped to `compiler` in `MODULE_AREA` (not in `HAPPY`, not `SLOW`), runs whole in tens of seconds, writes only to
    temp folders, and uses no golden file.
*   **Tests expected**: e2e (this module). No unit tests beyond T5's.
*   **Tests to modify**:
    *   `src/tests/e2e_areas.py :: MODULE_AREA` — map `test_e2e_bc8186_frame` to `compiler` (`test_areas` requires
        every e2e module to be mapped; D-14).

### T7 — Measurement script and the recorded experiment-A numbers

*   **Goal**: `scripts/measurements/experiment_a.py` measures both configurations (§2.4 "Measurement") and its output
    is recorded for T8.
*   **Depends on**: `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/measurements/baseline.py` (`Measure`, the three workloads, `check_session`,
    `check_link_image`, `format_table`, limits); `scripts/tests/test_baseline.py` (style; must stay green unchanged);
    `src/tests/bc8186_build_lib.py`; `docs/01-emulator.md` › "bc64 baseline (#299)" (the numbers configuration bc64
    must reproduce).
*   **Definition of Done**: `baseline.py` takes the disc and oracle paths as parameters whose defaults are today's
    (its CLI, output and tests unchanged). `experiment_a.py` runs from any directory on a built tree, writes only to
    temp folders, applies every completion check of §2.4 (exit 1, no table, on any failure), and prints the workload
    table, the size table, the static counts and the date, commit, Python version and both profiles. It is run
    **once**, in the background (about 70 minutes; native seconds depend on the host); its full output is kept for T8
    (in the task notes or the PR). No `code_size.py` run, no CSV write (D-15).
*   **Tests expected**: unit, a new module in `scripts/tests/`: argument parsing, the delta arithmetic, the extra
    completion checks on fake results (an output that differs from configuration bc64's, a `BDOS.PRG` that differs),
    the table formatting, the static counters on small generated texts. No test runs the long sessions; no test reads
    the docs.
*   **Tests to modify**: None.

### T8 — Docs, decision G21, notes, versions and the M5 recommendation

*   **Goal**: the reference pages describe the bc8186 features and the experiment; the analysis pages hold the
    measured numbers and the recommendation; G21 is recorded (AC-5, AC-7).
*   **Depends on**: `T6`, `T7`
*   **Complexity**: `Medium` (the recommendation is judgment from the numbers).
*   **Pointers**: `docs/02-assembler.md` (registers, the frame `mov` syntax and encoding table, errors, `--cpu`,
    current version); `README.md` (instruction/CPU tables and the version line); `docs/01-emulator.md` (The bc8183 CPU
    → the bc8186 additions on `bc64+`, the stop list, "#215 adds the first" sentences); `docs/03-compiler.md`
    (`bc --cpu bc8186`, the templates, `RT8186`, the `xsxi` rules, no mixed link); `docs/07-toolchain-design.md`
    (Appendix: measurements, a bullet for `experiment_a.py`); `docs/analysis/01-machine.md` (Frame instructions: the
    closed open points; Measure first › "Experiment A results (#215)"); `docs/analysis/05-bcc.md` § 2 (what the
    prototype measured); `docs/analysis/08-roadmap.md` (step 1.2 status, link to the results);
    `docs/analysis/README.md` (M5 row: numbers linked, still open); `docs/specs/memory/design-decisions.md` (G21 after
    G20, G16 pointer, G20 D-4 note); `src/bc64/CLAUDE.md`, `src/bc81asmc/CLAUDE.md`, `src/bc/CLAUDE.md`, root
    `CLAUDE.md` (component table and the measurement scripts line, if needed).
*   **Definition of Done**: every page above says what changed in the repo's plain style; the results section holds
    T7's tables with date, commit and conditions, the reproduce command, and the recommendation per §2.4 and A-4
    (only what the aggregate numbers establish; the families no template uses and the prologue/epilogue share named
    as not measured; clearly a recommendation; M5 open); the bc8183 register stop of D-10 is in
    `docs/01-emulator.md` (exit codes, Known quirks for any partial state); G21 per D-17; versions per D-16; the PR text lists A-1 (the AC deviation), D-9, D-11
    and D-12 as stated limits.
*   **Tests expected**: none (docs only; no tests that parse docs, owner rule).
*   **Tests to modify**: None.

---

## 5. Verification

*   **Unit**: `python3 run_tests.py --group unit < /dev/null`. All green, including the new modules of T1–T7.
*   **e2e (bc64, changed areas)**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`.
    The ISA, emulator, assembler and `src/bc/*` paths select every area, so this is the quick tier of all areas. Green.
*   **e2e, this story's tests whole**: `cd src && python3 -m unittest tests.test_e2e_bc8186_frame` (new module), and
    the modified e2e tests by id: `tests.test_e2e_basm_parse.BasmParseTests.test_every_emitted_form_gives_its_form_id_and_operands`,
    `tests.test_e2e_basm_obj_forms_all` (whole). Green.
*   **e2e on bc64+ (bc8183 code on the bc8186 CPU)**: `python3 run_tests.py --group e2e --tier happy --no-build
    --machine bc64+ < /dev/null`, including `test_e2e_machine_profiles`. Green with the same goldens.
*   **bc64 byte identity (AC-0)**: build `origin/master` in a separate scratch worktree and this branch, both with
    `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, then compare the SHA-256 of the ROM
    `bcos_v1_2_0.b81`, `bdos/boot.sector`, every `.o` and `.prg` the build writes (`src/bc`, `src/bdos`,
    `src/build/asm`) and the five discs. All identical. `git status` clean after the build and the tests.
*   **Not run (owner rules)**: the full suite and full-tier areas; `code_size.py --record` (D-15). The full bc64+ e2e
    set stays the owner's/CI's, as in #299.
*   **Observable**: in a temp folder, `printf 'mov csci, #[xsxi-0x02]\n' > t.basm`; then
    `python3 <repo>/src/bc81asmc/bc81asmc.py --cpu bc8186 --lst t.lst t.basm` and the listing `t.lst` shows the bytes
    `e3 84 82`; `python3 <repo>/src/bc81asmc/bc81asmc.py --cpu bc8183 t.basm` prints the positioned
    `t.basm:1:1: error: …` diagnostic and writes no `.btap`; a tiny ROM with `E3 84 82` stops with the bc8186 message on `--machine
    bc64` and loads the word on `--machine bc64+`; T7's run printed both tables with experiment A's `TEXTED.*` and
    `BDOS.PRG` equal to bc64's; `docs/analysis/01-machine.md` holds the results and the recommendation.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1–A-3 are closed by the story file, the owner-reviewed roadmap and M5's ownership; none blocks correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | sequenced T1→T2→T3→T4→T5→{T6, T7}→T8; every task has `Tests to modify` |
| Required infra reflected (toggle / bicep) | N/A | no toggle key, no infra |

**Self-review note**: Facts checked against the live code at `dda7729`: `FORMS` has 67 bc8183 forms and helpers
`forms_unavailable_on`/`form_for_bytes`; the CPU's #299 guard wraps whole opcode nibbles (so D-4 avoids wrapping
`EXT`); `op_EXT` stops on sub-ops outside `EXT_SUBOPS`; `bc81asmc_grammar._RESERVED` is built from the ISA names and
pairs parse as two register names; only `runtime.basm`'s head routines, the entry text and `bdioa.basm` write
`sys_stackhead`; `bdioa.basm` is also assembled by BASM on the machine (`test_e2e_basm_lib_6`), hence the separate
variant; the BASM-side tests and `bc81asmc_isa_forms_tests` iterate `FORMS`, hence T1's scoping and T3's extension.
The places that need the most care: the bc8183 hot path (T1/T2 must not slow `jrx`), the grammar order in T3, the
template audit and the entry stub in T4 (`csci` must survive), and the bdio stub's save/restore order in T5. The
recommendation in T8 is written from the numbers, not presumed.

Cross-family review: 10 accepted, 0 rejected. The bc8183 now stops cleanly on a bc8186 register or pair (D-10, T2).
The entry stub pushes nothing and `bdio_run` restores `xsxi`, so the CPU stack and the `bytes free` banner match
between builds (T6 compares program output and the banner separately). The recommendation is limited to the
aggregate numbers (A-4). The `BDIOA` variant's changed sections are named correctly (`F_bdio_run`,
`F_bdio_install`). The pre-pass reserved set is updated. Frame constants take no defined names (D-18). `fhroll`
returns the head in `csci` and the long template keeps its save. T5's unit tests run on a clean checkout. The `bc`
version bump is committed (D-16, T4). The observable assembler command is corrected.

---

## 7. Amendment Log

| Rev | Request (kind) | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
