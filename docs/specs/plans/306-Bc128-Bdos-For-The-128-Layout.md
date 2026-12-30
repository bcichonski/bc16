# BC128: bdos for the 128 Layout Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A0`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: On `bc128` (#305, E23) the system disc still runs the legacy layout: bdos sits at `0x0f00–0x5fff`, inside the 64 KB that the program sees. The banks exist but no software uses them.
*   **Goal**: A second system disc whose bdos lives in bank 7 and is switched into slot 0 for each call. Its data, the CPU stack and the switching code live in a 2 KB common area at the top of bank 3.
*   **In scope**: the 128 bdos image, the common area, the installer, a 128 system disc, e2e tests, the map check, docs.
*   **Out of scope**:
    *   **#307**: the program load address (`0x4000` is not decided), the layout flag in objects and programs, the shell refusing the wrong kind of program, layout selection in the toolchain, and the other discs (`utils`, `bcc`, `basm`, `work`) for the 128 layout.
    *   **#308–#310**: a B library for data banks, the RAM disc, overlays. **#311**: shipping the disc in a release or in the web console. Until then `make_web.py` must leave it out (T3).
    *   Any change to the legacy discs, the ROM bytes, the emulator or the BC64-side tools.
    *   **Follow-up issue candidate (legacy bug, not fixed here)**: bdos hands out four buffered read handles and one write handle, but the legacy map has room for four buffers. The fifth, of handle `0x23`, lies on the used-sector map (`0x5e00`), so `bdio_fcreate` overwrites its data. Reproduced on `os.bdd`: after a create, the handle reads `FF` bytes instead of the file. `docs/05-bdos.md` also names three read handles instead of four.

### Facts extracted from the issue

| # | Fact | Where it is met |
| :--- | :--- | :--- |
| F1 | bdos has its own copies of the bcOS routines it uses, linked from `bcoslib.basm` / `bcosmem.basm` (G18) | §2.4 Page 0, T1, T2 |
| F2 | bdos's fatal goes to the fatal escape, eject goes through the eject trampoline | §2.4, T2 |
| F3 | Common area at the top of bank 3: call stub (slot `0x37` points to it, saves and restores the mapping it found), fatal escape, run and eject trampolines, bdos data, CPU stack | §2.4, §3.1, T2 |
| F4 | The install runs from bank 0 at boot | §2.4 Boot, T2 |
| F5 | The shell's place is decided in this story | Decision 1 (owner) |
| F6 | A 128 system disc. The legacy disc is unchanged | T3 |
| F7 | AC-1: the 128 disc boots to `A>` on `bc128`. Every bdos call, a program's fatal and eject work. The mapping is restored after each call | T2, T3, T5 |
| F8 | AC-2: e2e tests for boot, a file round trip, fatal recovery, a nested shell call | T5 |
| F9 | AC-3: `docs/05-bdos.md` and the memory-map decisions describe the layout. `scripts/check_memory_map.py` checks it | T4, T6 |

### 1.1 Technical Summary

*   **Touched**: bcOS module sources (section markers only), `blink.py` (one ROM-mode option), new sources in `src/bdos/bc128/`, a new builder `src/bdos128.py`, `makedisc`, `make_web.py`, `check_memory_map.py`, docs.
*   **New pattern**: bank 7 has a **page 0** with the same system-call entry as bcOS. The compiled bdos and the B runtime therefore need no change.
*   **Infrastructure changes**: one more disc image, `src/os128.bdd`, in the standard build.
*   **End state**: on `--machine bc128`, `os128.bdd` gives the same sessions as `os.bdd`. The legacy outputs are byte-identical to `origin/master`.

---

## 2. Architecture & Design

### 2.1 Architecture Overview

#### Involved services & owners

| Service | Technical Owner |
| :--- | :--- |
| bc16 (single repository) | bcichonski |

#### C2 diagram

```mermaid
flowchart LR
  subgraph Host build
    LIB[bcoslib / bcosmem / bcosmon] --> P0[page 0 image]
    BD[bdos.b, bdio, libraries] --> K[kernel image]
    LAY[bc128/layout.h] --> P0 & K & COM[common code] & INS[installer]
    P0 & K & COM & INS --> SYS[BDOS.SYS for 128]
    SYS --> DISC[os128.bdd]
  end
  subgraph Machine at run time
    B0[Bank 0: bcOS] -- slots 0x37 and 0x14 --> CA[Common area, bank 3 top]
    CA -- maps bank 7 into slot 0 --> B7[Bank 7: page 0, shell, bdio]
    B7 -- run, eject --> CA
  end
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant P as Program (slots 1-3)
  participant O as bcOS (bank 0)
  participant C as Common area
  participant D as bdos (bank 7)
  P->>O: system call 0x37
  O->>C: call stub
  C->>C: save port 0x6, put bank 7 in slot 0
  C->>D: system call 0x37 through page 0
  D-->>C: result in csci
  C->>C: write the saved mapping back
  C-->>P: result
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bc81asmc/bcOS/bcoslib.basm`, `bcosmem.basm`, `bcosmon.basm` | Source of the routine copies | Change: `.sect` lines only |
| `src/blink.py` | Links the ROM and page 0 | Change: ROM-mode option `--gc` |
| `src/bdos/bc128/` (new folder) | 128-only sources: `layout.h`, page 0, common code, installer, the two replaced `bdioa` sections | New |
| `src/bdos/bdioh.h`, `bdioa.basm`, `bdos.b`, the libraries and disc utilities | Inputs of the staged 128 build | Reference (unchanged) |
| `src/bdos128.py`, `src/build128` | Builder (like `bcos_rom.py`) and its shell wrapper | New |
| `src/disc128.bddmanifest`, `src/makedisc` | The disc and the standard pipeline | New / Change |
| `src/bdos/boot.basm`, `src/ftool_mkdisc.py` | Boot loader and D22 patch, reused as they are | Reference |
| `scripts/make_web.py` | Publishes every `.bdd` directly in `src/` on the web site | Change: leave the 128 disc out |
| `scripts/check_memory_map.py` | Map check | Change |
| `src/tests/e2e_areas.py`, new test modules | Test selection, tests | Change / New |
| `docs/05-bdos.md`, `docs/03-compiler.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/*`, the `CLAUDE.md` files | Documentation | Change |

### 2.4 Key Algorithms & Behaviour

**Measured on a scratch prototype (2026-12-30).** The whole design below was built and booted in a scratch copy of the tree. All figures come from that prototype.

| Item | Measured |
| :--- | :--- |
| Kernel (shell, bdio, libraries) linked at `0x0280` | 13,171 B, `__end` `0x35f3` (the legacy image is 13,359 B) |
| Page 0 (system-call entry, table, routine copies) | 516 B (`0x0000–0x0203`) |
| Growth room for the kernel | 1,245 B, up to its limit `0x3ad0`. The variable stack has another 1 KB; the deepest seen was 90 B |
| Common code | 257 B of a 447 B window |
| Installer | 241 B |
| `BDOS.SYS` for 128 | 14,579 B, 114 sectors (slot: 160) |
| CPU stack in the utility sessions | 101 B of the 512 B region. The deepest legacy session of #304 was 154 B (BCC2) |
| ROM after adding `.sect` lines | byte-identical |
| Legacy `boot.sector`, every `.prg` and the five discs, rebuilt after both T1 changes | byte-identical |

Both owner choices fit: the shell stays in bank 7, and 2 KB is enough for the common area.

**Memory map of the 128 layout**

| Address | Bank | Contents |
| :--- | :--- | :--- |
| `0x0000–0x0d3d` | 0 | bcOS, unchanged |
| `0x0000–0x027f` | 7 | page 0: system-call entry at `0x0008`, table at `0x000c`, slot `0x37` at `0x007a`, routine copies |
| `0x0280–0x3acf` | 7 | kernel image (`#code 0x0280`, `#codelimit 0x3ad0`), then its B variable stack |
| `0x3ad0–0x3ecf` | 7 | 1 KB kept for the variable stack |
| `0x3ed0–0x3fcf` | 7 | used-sector map |
| `0x3fd0–0x3fff` | 7 | file-name buffer of the shell, 48 B |
| `0x6000–0xf7ff` | 1–3 | programs. `0x4000–0x5fff` stays unused until #307 decides the load address |
| `0xf800–0xf9ff` | 3 | CPU stack, 512 B, growing down from `0xf9ff` |
| `0xfa00–0xfa51` | 3 | bdio variables, descriptor tables, fatal-escape state (the legacy `0x0d80–0x0dd1`) |
| `0xfa52–0xfa7e` | 3 | command line |
| `0xfa80–0xfb7f` | 3 | two sector buffers |
| `0xfb80–0xfdff` | 3 | five file buffers: the write handle, then read handles `0x20–0x23` |
| `0xfe00–0xfe2c` | 3 | pending (chained) command |
| `0xfe40–0xfffe` | 3 | common code |
| `0xffff` | 3 | start-up `KIL` |

**Why two buffers are in bank 7.** Only bdos and the shell use the used-sector map and the file-name buffer, and only with bank 7 in slot 0. Moving them out of the common area makes two things safe without touching a shared source:

*   **File buffers**: the allocator gives out one write handle and four read handles, so five buffers are needed. All five now have their own 128 B. The legacy map has room for four (see the follow-up in §1).
*   **File name**: the shell copies the whole command word and then adds `PRG`. A line holds 44 characters, so it writes up to 47 B. On the legacy layout that runs into free program memory. In the common area it would run over the call stub. The 48 B buffer holds the longest case, and such a name still ends in "file not found".

**Boot.** The disc uses the same built `boot.sector` as `os.bdd`. `mkdisc` patches one operand in it, at offset `0x3d`, with the last sector of `BDOS.SYS` (D22), so only that byte differs between the two discs. The loader puts `BDOS.SYS` at `0x0f00` in the reset mapping and jumps there. The file holds, in order, the installer, the common code, page 0 and the kernel. The first two together take a fixed `0x300` bytes, so page 0 starts at `0x1200`. The image crosses into bank 1, which is flat memory at that point. The installer runs from bank 0 and, in this order:

1.  Checks the ROM version with the rule and message of the legacy shell. An old ROM is refused and the machine halts, with nothing installed.
2.  Moves the CPU stack to the common area. The start-up stack at `0xfffe` lies where the common code goes.
3.  Copies the common code to its place.
4.  Finds the original bcOS fatal address **before** it clears anything. It is the content of slot `0x14`. If that slot already holds the escape (bdos booted again without `bcos`), it is the address saved earlier in the common data.
5.  Zeroes the common data and stores the original address there. The fatal state and the pending command are then empty, as after `bdio_install` today.
6.  Maps bank 7 into slot 2, copies page 0 and the kernel there, and puts bank 2 back.
7.  Points slots `0x14` and `0x37` in bank 0 to the common area.
8.  Leaves through a start entry in the common code, which maps bank 7 into slot 0 and enters the kernel. The installer cannot switch slot 0 itself, because it runs there.

**Page 0.** Compiled B code and the runtime reach bcOS only by a call to `0x0008` with a function number. Bank 7 answers at the same address with the same table format:

*   Used slots point to copies linked from the bcOS sources: `0x00 0x02 0x04 0x05 0x0d 0x11 0x12 0x18 0x21 0x22 0x23 0x33 0x34`, plus the helpers they call. The dispatcher (`os_call`) is a copy too, so a call has the same frame depth in both banks.
*   Slot `0x14` points to the fatal escape and slot `0x2d` to the eject trampoline, both in the common area.
*   Slot `0x37` is filled at start by the kernel's own `bdio_install`, with its `bdio_call` entry. That is what legacy bdos does with bcOS's slot.
*   Every other slot ends in the fatal escape with code `0xce`, bcOS's code for a removed call.
*   Slot `0x34` answers from the copied routine, so the version check in `bdos.b` passes in bank 7. The real ROM was already checked by the installer.

**Common code.** It must never read slot 0 while it switches it, and it uses only the CPU stack and common data.

*   **Call stub**: keeps the arguments (`a`, `csci`, `dsdi`), saves port `0x6` on the CPU stack, puts bank 7 into slot 0 and keeps slot 1. It then makes the same system call again, which now reaches bdos through page 0. Afterwards it writes the saved byte back. It never touches port `0x4`, and it leaves slot 1 as the caller set it, also while bdos runs, because the caller's buffer may be there. The saved value is what it *found*, never a constant, so a caller that already runs with bank 7 in slot 0 gets bank 7 back.
*   **Run trampoline**: records the CPU stack pointer (non-zero means "a program runs"), sets the default mapping with bank 0 in slot 0, and calls the program. On return it sets the default mapping with bank 7 in slot 0. All four slots are set, so a program that leaves a data bank mapped cannot disturb the shell.
*   **Fatal escape** (D19): entered with either bank in slot 0. With a program running it prints `fatal error XX at AAAA`, where AAAA is the caller of the runtime fatal, found at the same stack depth as today. It clears the pending command, sets the default mapping with bank 7, and returns as the run trampoline returns. With no program running it puts bank 0 back and continues into the saved bcOS fatal, which halts.
*   **Eject**: puts bank 0 into slot 0, restores bcOS slot `0x14`, and enters the bcOS monitor. It does not return.

**Kernel side.** Two sections of `bdioa.basm` differ in the 128 build:

*   `bdio_run` saves bdos's stack head, calls the run trampoline, and then always restores the head, `xsxi` and the cleared run record. A normal return and a fatal therefore take the same path.
*   `bdio_install` only fills bank 7's slot `0x37`. The installer has done the rest.

**Order of the common area.** The CPU stack is at the bottom, *below* bdos's data. This settles the overflow risk raised by #304:

*   An overflow runs down into the program's own memory, as on the legacy layout, and never into bdos's data. In the prototype a program recursed 1,276 B deep, past the 512 B region, and bdos and the disc stayed intact.
*   `malloc` takes the CPU stack pointer as the top of the heap. With the stack at the very top of memory, a growing heap would run through bdos's data.

**Staged build.** The builder copies the bdos sources to `src/build/bdos128/` and applies `layout.h` there:

*   Each address `#define` of `bdioh.h` that the layout overrides is replaced, and the new common-area constants are added.
*   `#code`, `#heap`, `#codelimit` and the name-buffer address of `bdos.b` are replaced. Moving the buffers is an address change only, so no shared source is edited.
*   The two `bdioa` sections above are replaced. Every other section comes from the legacy file.
*   A replacement that does not match exactly once is a build error. So is a `bdioh.h` address between `0x0d80` and `0x5fff` that the layout does not override. A new legacy address can then never be forgotten in the 128 build.

The committed legacy sources and the legacy build steps do not know the 128 layout.

**The programs on the 128 disc.** `os128.bdd` carries the same files as `os.bdd`. The utilities are compiled from the unchanged sources against the staged `bdioh.h`, because they read bdos variables and the command line by address. They keep `#code 0x6000`. No format, flag or tool option is added, so this does not pre-empt #307. The e2e probe programs are built the same way, in a temp folder.

**Limits to document**

*   The 128 disc runs only on `bc128`. On `bc64` or `bc64+` the installer's first port access ends the emulator with `KeyError`, and software has no way to detect the chip (E23).
*   Until #307, a legacy program copied to the 128 disc starts, but finds no arguments and wrong buffered-I/O lengths, because it uses the old addresses.
*   A program that maps another bank into slot 3 loses the common area and the CPU stack. Slot 3 belongs to the system.
*   `ls` keeps its fixed buffer at `0xf800–0xf87f`, in the lowest quarter of the stack region. That leaves 384 B of stack while `ls` runs (101 B used in the measured sessions). #307 should move it.

---

## 3. Key Decisions & Assumptions

*   **Decision 1 (owner, 2026-12-30)**: the shell stays in bank 7. It calls bdos directly and shares its libraries. In bank 0 its strings and buffers would be invisible to bdos during a call. Bank 0 is the fallback if bdos later outgrows bank 7.
*   **Decision 2 (owner, 2026-12-30)**: the common area is 2 KB, `0xf800–0xffff` in bank 3.
*   **Decision 3**: the CPU stack is the lowest part of the common area, bdos's data and the common code lie above it (§2.4). The used-sector map and the shell's name buffer are in bank 7, not in the common area.
*   **Decision 4**: bank 7 gets a page 0 with bcOS's call entry, instead of a second runtime. The runtime and bcOS export the same names (`printstr`, `readstr`, …), so linking the bcOS modules into the kernel directly gives duplicate-symbol errors. Page 0 is a separate link, and `runtime.basm` and the compiler stay untouched.
*   **Decision 5**: the bcOS modules get `.sect` lines and `blink.py --rom` gets `--gc`, which keeps only the sections reachable from the main object. Without them page 0 would also carry the help texts and unused routines. Plain `--rom` behaves as before.
*   **Decision 6**: the boot loader is reused unchanged and the installer copies the kernel. The loader has no free bytes, and a bc8186 block copy moves the kernel with a single instruction.
*   **Decision 7**: a staged build with one overlay file, not `#ifdef`-like switches or copied sources. The legacy bytes cannot change by construction, and #307 can replace the staging with real toolchain support.
*   **Decision 8**: `makedisc` builds the 128 disc as its last step. The documented four-command pipeline, `run_tests.py`, `verify.sh` and CI then need no change. The Pages workflow runs `makedisc` too, and `make_web.py` publishes every disc in `src/`, so `make_web.py` names the 128 disc as not published until #311.
*   **Decision 9**: new design decision **D24** (bdos for the 128 layout), plus updates of G2 and G18.
*   **Decision 10**: size log skipped: estimated code-length change ≤ 2 % (estimate: 0 B for every existing program).

**Assumptions (closed with the conservative reading; to be flagged in the PR)**

*   **Load address**: the 128 bdos keeps `BDIO_USERMEM` at `0x6000`. The owner left `0x4000` to #307, and it is a single constant to change there.
*   **"Nested shell call" (AC-2)** has no definition in the issue. The analysis names the case: the stub must restore the mapping because the shell itself calls bdos. Both readings are tested: a bdos call made with bank 7 already in slot 0, and a command that a program leaves for the shell with `bdio_chain`.

**Deviations from the issue text**

| Issue text | Plan | Why |
| :--- | :--- | :--- |
| "15 functions" | 13 table slots plus the helpers they need | bdos no longer uses `mem_cpy` (#302). Fatal and eject are not copies |
| data "1,199 B", with "heap" | 1,068 B in the common area and 304 B in bank 7, no heap area | #132 added the 45 B pending command. The fifth file buffer and the full-length name buffer are new. bdos never allocates from its heap |

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Common area | `0xf800–0xffff`, bank 3 | Owner | `layout.h` |
| CPU stack top | `0xf9ff` | 512 B region at the bottom | `layout.h` |
| Common data | `0xfa00–0xfe3f` (19 B spare at the end) | the legacy block `0x0d80–0x0eff` moves as one piece | `layout.h` |
| Used-sector map, name buffer | `0x3ed0` (256 B), `0x3fd0` (48 B), bank 7 | used only with bank 7 in slot 0 | `layout.h` |
| Common code window | `0xfe40–0xfffe` | 257 B used of 447 | `layout.h` |
| Call stub address | `0xfe40` | first in the window | `layout.h` |
| Start, run, eject and fatal entries | constants in `layout.h`, asserted against the assembled code | the kernel and page 0 refer to them by address (as G2 and the bcOS contract do) | `layout.h`, common code |
| Page 0 limit, kernel start | `0x0280` | page 0 ends at `0x0204` | `layout.h` |
| Kernel code limit | `0x3ad0` | keeps 1 KB for a variable stack that reached 90 B | `layout.h` |
| Installer plus common code in the file | `0x300` bytes | the kernel source address is then fixed | builder, installer |
| Default mapping | port `0x6` = `0x01` (program) or `0x71` (bdos), port `0x4` = `0x23` | reset mapping, bank 7 in slot 0 for bdos | common code |
| Load address | `0x6000` | assumption above | `bdioh.h`, not overridden |
| Disc image | `src/os128.bdd`, ignored by git, not in a release or on the web site | #311 decides on shipping | `disc128.bddmanifest` |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | bcOS modules in sections, `blink.py --rom --gc` | — | `Medium` |
| `T2` | The 128 bdos image: layout, page 0, common code, installer, builder | `T1` | `High` |
| `T3` | The 128 system disc in the standard build | `T2` | `Low` |
| `T4` | `check_memory_map.py` checks the 128 layout | `T2` | `Medium` |
| `T5` | E2e tests of the 128 layout | `T3` | `Medium` |
| `T6` | Documentation and decisions | `T4`, `T5` | `Medium` |

`T3` and `T4` may run in parallel. Only `T3` builds in the worktree. `T4` and all unit tests build in temp folders only.

### T1 — bcOS modules in sections, `blink.py --rom --gc`

*   **Goal**: single bcOS routines can be linked into another image, and the ROM does not change by one byte.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bc81asmc/bcOS/bcoslib.basm`, `bcosmem.basm`, `bcosmon.basm`, `src/blink.py`, `docs/03-compiler.md` (ROM link mode)
*   **Definition of Done**:
    *   Every routine and variable that page 0 needs (§2.4) is in its own `.sect`. The rest is split where that keeps unneeded code out. Only `.sect` lines are added. A `.sect` line goes before the label, because an e2e test matches `os_version:` together with the instructions after it.
    *   Code that falls through into the next label stays in one section.
    *   `python3 bcos_rom.py` succeeds, and the ROM is byte-identical to one built from `origin/master`.
    *   `--gc` is valid only with `--rom`. It keeps the main object's section and everything reachable from it, reports the dropped sections, and leaves their symbols out of the map. An undefined symbol in a dropped section is not an error, one in a kept section is.
    *   Without `--gc` the output and messages of `blink.py` are unchanged.
    *   The option is documented in `docs/03-compiler.md` and in the module docstring.
*   **Tests expected**: unit, added to the ROM link tests: reachable sections kept, others dropped, transitive reach across modules, undefined symbols in both cases, the usage error, plain `--rom` unchanged. Own modules: `src/tests/test_blink_rom.py`, `src/tests/test_bcos_rom.py`.
*   **Tests to modify**: None

### T2 — The 128 bdos image: layout, page 0, common code, installer, builder

*   **Goal**: one command builds a `BDOS.SYS` for the 128 layout, the utilities for it, and the maps of every part.
*   **Depends on**: `T1`
*   **Complexity**: `High`
*   **Pointers**: `src/bdos/bc128/` (new), `src/bdos128.py` (new), `src/bcos_rom.py` (model for the builder), `src/bdos/bdioa.basm`, `src/bdos/bdos.b`, `src/bdos/bdioh.h`, `src/bc/runtime.basm`, `docs/01-emulator.md` (memory bus chip)
*   **Definition of Done**:
    *   `layout.h` holds every address and limit of §3.1 once. The assembly modules, the B sources and the builder take them from there.
    *   Page 0, common code, installer and the two `bdioa` sections behave as in §2.4.
    *   Build-time asserts cover the page 0 contract addresses (`0x0008`, `0x000c`, `0x007a`), the page 0 limit, each common entry constant, the end of the common code, and the size of installer plus common code. The kernel limit is its `#codelimit`. The builder also checks that the file buffers hold one write handle and `BDIO_FDESCRIPTOR_READ_MAX + 1` read handles, and that the name buffer holds a full command line plus `PRG`.
    *   The builder writes only to its output folder (default `src/build/bdos128/`, selectable, so that tests use a temp folder). It assembles its own runtime and library objects and does not need `./buildos` first. Any failing step stops it with the step's message and a non-zero exit.
    *   The staging rules of §2.4 hold, including both drift errors.
    *   Outputs: the composed `BDOS.SYS`, the utilities `ls cp rm cat cha format helloworld`, the staged headers and objects, and one map per part with real addresses.
    *   No file outside `src/bdos/bc128/`, `src/bdos128.py` and the new test is changed. Sources keep the 80-character rule and have no debug prints.
    *   A trial disc made with `ftool mkdisc` in a temp folder boots to `A>` on `bc128` and runs `ls`. A command of 44 characters gives "file not found", and `ls` still works after it.
*   **Tests expected**: unit, building into a temp folder: the composed file has the parts at their fixed offsets and fits the 160-sector slot, the constants agree with the maps, a missing override and a stale override each fail the build, a page 0 or common part over its limit fails, too few file buffers or a short name buffer fail, the source tree is not written to. Do not pin sizes or counts. Own module: `src/tests/test_bdos128_build.py` (new).
*   **Tests to modify**: None

### T3 — The 128 system disc in the standard build

*   **Goal**: the usual four build commands also produce `src/os128.bdd`.
*   **Depends on**: `T2`
*   **Complexity**: `Low`
*   **Pointers**: `src/disc128.bddmanifest` (new), `src/build128` (new), `src/makedisc`, `src/disc.bddmanifest`, `scripts/make_web.py`, `scripts/tests/test_make_web.py`, `.github/workflows/pages.yml` (unchanged)
*   **Definition of Done**:
    *   The manifest mirrors `disc.bddmanifest`: same names, order and attributes, with the same `boot.sector` input, the 128 `BDOS.SYS` and the 128 utilities.
    *   `build128` runs the builder, then `ftool mkdisc`. It picks the Python interpreter as the other scripts do, has LF line endings and the executable bit in git. `makedisc` calls it last and fails when it fails.
    *   `make_web.py` leaves `os128.bdd` out of the site and its manifest, by an explicit list with the reason (#311). Every other disc is published as before. The release list is unchanged.
    *   After a full build `git status` is clean: every new output is ignored.
    *   **Legacy unchanged**: the ROM, `boot.sector`, `BDOS.SYS`, every `.prg` and the five legacy discs are byte-identical to a build of `origin/master` made in a scratch copy. The task reports the comparison.
*   **Tests expected**: unit: the two system manifests list the same disc files with the same attributes. A site built from a tree that has `os128.bdd` and another extra disc holds only the other one. Own modules: `src/tests/test_disc128_manifest.py` (new), `scripts/tests/test_make_web.py` (added case). The boot is covered by `T5`.
*   **Tests to modify**: None

### T4 — `check_memory_map.py` checks the 128 layout

*   **Goal**: the script reports any violation of the 128 map.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `scripts/check_memory_map.py`, `scripts/tests/test_check_memory_map.py`, `src/bdos/bc128/layout.h`, `src/bdos128.py`
*   **Definition of Done**:
    *   Expected values live in the script, as for the legacy layout.
    *   Checked: page 0 (origin, contract addresses, end), kernel (origin, `__end` below the limit), common code (origin, entry addresses, end), installer (origin, end), and the origin of every 128 program.
    *   Map ends are exclusive (the address after the last byte). The common code may therefore end at exactly `0xffff`, which leaves the `KIL` byte alone. Anything larger is a violation.
    *   From `layout.h`: the used-sector map and the name buffer lie in bank 7 above the variable stack and below `0x4000`. The common ranges lie in `0xf800–0xfffe`, do not overlap, and the CPU stack is below all of bdos's data.
    *   The legacy checks and their messages are unchanged. When the 128 build folder does not exist, the summary says that the 128 layout was not built. When it exists but a map is missing, that is a violation.
    *   This task does not build in the worktree.
*   **Tests expected**: unit, only added: synthetic good maps pass (one with the common code ending exactly at `0xffff`), one failing case per rule, a missing map, the "not built" summary, and one real 128 build in a temp folder that passes. Own module: `scripts/tests/test_check_memory_map.py`.
*   **Tests to modify**: None

### T5 — E2e tests of the 128 layout

*   **Goal**: AC-1 and AC-2 are proven on the built `os128.bdd`.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py` (unchanged), `src/tests/e2e_areas.py`, `src/tests/test_e2e_bdos_fatal.py`, `src/tests/test_e2e_bdos_chain.py`, `src/tests/test_e2e_bdos.py` (old-ROM pattern), `src/build/bdos128/` (staged headers and objects)
*   **Definition of Done**:
    *   One new module, `src/tests/test_e2e_bdos128.py`. It always runs on `bc128`, whatever `BC64_E2E_MACHINE` says, by setting that variable around its own sessions.
    *   Probe programs are compiled in a temp folder against copies of the staged headers and objects. The build folder and the discs are never written to.
    *   A probe that makes a raw system call (not through `bdio_call`) must reload `xsxi` from its own `sys_stackhead` afterwards, as `F_bdio_call` does. Otherwise the calling B function loses its frame.
    *   No golden files: goldens belong to the default profile.
    *   The module is mapped in `e2e_areas.py` (area `bdos`), with the programs it runs and pins for `src/bdos/bc128/*` and `src/disc128.bddmanifest`. One short test (boot and a file round trip) is in the happy tier, so pull requests run it.
*   **Tests expected** (e2e), behaviours:
    *   boot to `A>`, `ls -a`, `hellowrd`, `cp` to B and back with equal contents, `rm`, `exit`. The same session on `os.bdd` gives the same text except the free-memory figure;
    *   every bdio call (`0x00–0x03`, `0x10–0x1b`) returns the right result, and both mapping ports read the same before and after each call, also with a data bank in slot 2;
    *   slot 1: a probe routine copied to slot 2 maps a data bank into slot 1 and reads a sector to a buffer there. The bytes arrive in that bank, bank 1 is untouched, and port `0x6` still shows the data bank after the call;
    *   a file read into a buffer in a data bank in slot 2 puts the file's bytes in that bank;
    *   a program's fatal, also with a data bank mapped, prints the code and the caller's address (from the map), returns to `A>`, discards a pending command, and the next command works;
    *   a fatal raised inside bdos while it serves a program's call (the program patches bank 7 through slot 2, as `test_e2e_bdos_fatal.py` patches the legacy bdos) prints the address in bank 7, returns to `A>`, and works twice in a row;
    *   a fatal with no program running (the probe clears the saved stack pointer first) ends in bcOS's own fatal: the line is printed and the machine halts. Covered with bank 0 and with bank 7 in slot 0;
    *   nested call: the probe reads slot `0x37` while **bank 0** is in slot 0 and checks that it holds the call stub's address. It then puts bank 7 into slot 0 and calls that saved address. The call works and bank 7 is still there. (Slot `0x37` read from bank 7 is `bdio_call` itself and would bypass the stub.) A command left by `bdio_chain` runs at the next prompt;
    *   `bcos` reaches the monitor with bcOS's own address back in slot `0x14`, and booting again from the monitor gives `A>`;
    *   a program that jumps to bcOS's boot routine (address from `bcos.map`) boots bdos again while slot `0x14` still holds the escape. `A>` and a program work afterwards, and `bcos` still puts bcOS's own address back;
    *   command words of the longest length, plain and with a drive letter, give "file not found", and programs and bdos calls work after them;
    *   with four buffered read handles and the write handle open, and a file created in between, every handle reads the right bytes;
    *   recursion past the 512 B stack region leaves bdos working and a following disc round trip correct;
    *   a ROM without the version call is refused with the known message;
    *   a session with `--protect-rom stop` ends normally.
*   **Tests to modify**: `src/tests/e2e_areas.py :: MODULE_AREA, MODULE_USES, HAPPY` — entries for the new module are added. `test_areas.py` fails for an e2e module that is not mapped and declared (AC-2). No existing entry changes.

### T6 — Documentation and decisions

*   **Goal**: AC-3: the docs describe the 128 layout as built, and the owner's M7 choices are marked as decided.
*   **Depends on**: `T4`, `T5`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/05-bdos.md`, `docs/04-bcos.md`, `docs/01-emulator.md`, `docs/specs/memory/design-decisions.md`, `docs/analysis/README.md`, `01-machine.md`, `03-bcos-bdos.md`, `08-roadmap.md`, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bc81asmc/bcOS/CLAUDE.md`
*   **Definition of Done**:
    *   `docs/05-bdos.md`: a section on the 128 layout with the memory map, boot and install, call stub, fatal, eject, what the disc carries, and the limits of §2.4. Addresses and sizes come from the final build.
    *   Decisions: new D24. G2 lists the 128 map next to the legacy one. G18 mentions the sections and `--gc`. D19 and E23 link to D24.
    *   Analysis: the README M7 row, `01-machine.md`, `03-bcos-bdos.md` and the roadmap status say **decided (owner, 2026-12-30)** for the shell in bank 7 and the 2 KB common area, with the rationale and the bank 0 fallback of Decision 1. `0x4000` stays marked open, with #307. Estimates are replaced by measured values. The stack-overflow note points to the chosen order. Roadmap row 2.2 describes the result. The common-area table lists five file buffers, and the used-sector map moves to the bank 7 table.
    *   `docs/01-emulator.md`: the built discs section names `os128.bdd` and that it needs `--machine bc128`. The `--stack-marks` text says that its bdos figures are valid only for the legacy layout, because it looks for bdos at `0x0f00`. The web console text says that the 128 disc is not published yet.
    *   `CLAUDE.md` files: the sixth disc, `build128`, and the rule that a new fixed address in `bdioh.h` also needs an entry in `layout.h`.
    *   No changelog entry (the changelog step writes it). Links resolve.
*   **Tests expected**: none. Do not add tests that parse docs.
*   **Tests to modify**: None

---

## 5. Verification

*   **Build**: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` — no errors, `git status` clean afterwards.
*   **Unit tests**: `python3 run_tests.py --group unit` — all green.
*   **Map**: `python3 scripts/check_memory_map.py` on the built tree reports both layouts as OK.
*   **Legacy identity**: the byte comparison of T3 against `origin/master`.
*   **Observable behaviour**: `bc64.py … --machine bc128 --disk-a os128.bdd` boots to `A>`.
*   **Impacted test scope**:
    *   (a) `blink.py`, the bcOS sources, `makedisc` and `e2e_areas.py` are global paths, so `e2e_areas.py modules --paths …` selects every e2e module in all areas (123 today, plus the new one).
    *   (b) Own modules. T1: `tests.test_blink_rom`, `tests.test_bcos_rom`. T2: `tests.test_bdos128_build`. T3: `tests.test_disc128_manifest`, `scripts/tests/test_make_web.py`. T4: `scripts/tests/test_check_memory_map.py`. T5: `run_tests.py --group e2e --module test_e2e_bdos128`, plus the unit modules `tests.test_areas` and `tests.test_module_uses_scan`. T6: none.
    *   (c) Delivery: one impacted run, `scripts/verify.sh` (unit, then `--changed origin/master --tier quick`), again only after rework. No full run and no tier run per wave.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story |
| Identifier directionality / ordering / freshness meaning evidenced separately | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | Two assumptions, both closed in §3 with a rationale and a test or a single constant. None blocks correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | |
| Required infra reflected | N/A | No toggle key, no Service Bus |

**Self-review note**: The design was built and run in a scratch copy before the addresses were fixed: boot, utilities, buffered I/O, fatal, eject and re-boot, a nested call, deep recursion, an old ROM's refusal and `--protect-rom stop` all worked. After the plan review the changed layout was built again and these also worked: 44-character commands, five buffered handles, a second install over the escape, a fatal inside bdos, a fatal with no program running from both banks, a nested call through the stub, and a sector read into a data bank in slot 1. Not tried there: some single bdio calls (setdrive, fdelete and fsetattr from a probe, the direct handle calls); T5 covers them. The common entry constants depend on the final code, so the implementer sets them from the assembled map and lets the asserts guard them. Take most care with the call stub, which must keep every argument register while it switches banks, and with the frame depth the fatal escape uses to find the caller's address. A probe runs at `0x6000` in slot 1, so code that remaps slot 1 must first be copied to slot 2.

Plan review (codex): 9 accepted, 0 rejected. In two of them the fix differs from the reviewer's: the name buffer got room for the longest command instead of a length check, and the file buffers got a fifth one instead of a new allocation policy. Both keep the shared sources and bdos's behaviour unchanged.
