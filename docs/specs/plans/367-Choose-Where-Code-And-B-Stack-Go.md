# Choose Where Code and the B Stack Go Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A1`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: a linked B program is one contiguous image from `#code`, and its B stack starts at `__end`. A program over 16 KB therefore has code and B stack in slot 2 and cannot map a data bank there. Builds on #308 (D26, library `bank`), #307 (D25) and #306 (D24).
*   **Goal**: a B program says where its B stack starts, and puts whole modules into other memory areas (bank 3, or a data bank seen in slot 2). BASM, BCC and BLINK need this for #364, #365 and #366.
*   **In scope**: two directives, `#stack` and `#overlay`; the host tools (`bc`, `bc81asmc`, `blink.py`) and the machine tools (BCC, BCC2, BCC3, BASM, BASM2, BLINK); the new output file `.OVR`; docs.
*   **Out of scope**:
    *   Generated bank-call stubs (owner, 2026-12-31).
    *   A loader library, overlays that load on demand, "which overlay is loaded" bookkeeping: #310.
    *   The RAM disc (owner: none for now). Banks 4–6 belong to the running program.
    *   Using the directives in BASM, BCC or BLINK themselves: #364, #365, #366.
    *   Catalog v2 (#39). Any change to bdos, the shell, the ROM or the `bank` library.

### 1.1 Technical Summary

*   **Touched components**: `src/bof.py`, `src/blink.py`, `src/bc/`, `src/bc81asmc/`, `src/bcc64/` (PRE, BOFW, BCC3, BLINK).
*   **New abstractions**: `#stack ADDR` moves the B stack. `#overlay ADDR` in a module's source gives that module its own area and its own file `X.OVR`, in the **same link** as the program.
*   **Formats**: two new `ADDR` kinds (3 and 4) in `.TOK`, `.IR`, `.BAI` and BOF. No new record and no version change.
*   **Infrastructure changes**: `None`.
*   **End state**: `blink NAME` writes `NAME.PRG` and one `X.OVR` per overlay module. The program reads the files into their banks, maps a bank and calls the functions by name.

### 1.2 Acceptance criteria and deviations

| AC | Met by | Literal? |
| :--- | :--- | :--- |
| 1. Program over 16 KB, B stack in bank 3, maps a data bank into slot 2 | T3 | Yes |
| 2. Functions in a data bank; calls into it and between two banks; mapping right after each call | T3, T5 | **Deviation V1** |
| 3. The linker reports an area that is too full and names it | T2, T5 | Yes |
| 4. Programs without the directives build to the same bytes | T6 | Yes, see V5 |
| 5. Host and machine tools give the same output | T4, T5 | Yes |
| 6. `docs/03`, `docs/06`, `docs/07` describe directives, areas, string and pointer rules | T7 | Yes |

Deviations. The PR must list them too.

*   **V1 (AC 2, by owner comment)**: the linker generates no call stubs. The program's own functions in fixed memory map the bank, call, and restore the mapping. The e2e program shows calls into a bank and between two banks, and prints the mapping after each call.
*   **V2 (proposal 2)**: placement is per **module**, not per function. The issue allows "functions or a whole module". A function moves by putting it in its own module; part files (C31) let one module have several sources.
*   **V3 (proposal 2)**: "fixed memory below `0x8000`" gets no directive. Every module without `#overlay` stays in the image, whose order is already fixed (§2.4), and `#codelimit 0x8000` checks that all of it is below slot 2.
*   **V4 (proposal 1)**: the linker checks where the B stack starts and that it lies below the heap. It cannot check how deep the stack grows, because recursion has no static bound.
*   **V5 (AC 4)**: the six tool programs (`BASM`, `BASM2`, `BCC`, `BCC2`, `BCC3`, `BLINK`) may change bytes, because their own sources or shared modules change. Their **old** sources built with the **new** tools must give the old bytes (T6).
*   **V6 (relation to #310)**: #367 delivers placement, the `.OVR` files and the rules, for disc and bank alike. #310 keeps the loader library and loading on demand. Its "linker-generated stubs" item conflicts with the owner's comment; the owner decides there. No new issue is needed. The roadmap rows are updated in T7. Nobody edits #310 from this story.

### 1.3 Answers to the owner's two questions

**Is it technically possible to save a library's `.o` into a separate file at a given address? Yes.**

| Question | Fact |
| :--- | :--- |
| Can a program load it? | Yes, with today's calls. `bdio_fbinread` reads up to 255 sectors to any address and stops at the end of the file; 128 sectors fill a bank. bdos runs in slot 0, so it writes straight through slot 2 into the mapped bank (D24, D26). Moving the code afterwards is possible, but not needed. |
| Must the banked code be a separate file? | In practice yes. A `.PRG` is one image from `0x4000` with at most 32,640 bytes, so it ends at `0xbf80` at the latest. It can never contain code for bank 3, and it cannot hold two modules for the same address. |
| How do the overlay's symbols reach the root, and back? | If both are linked **together**, the linker already knows every address and patches both files. No symbol file is needed. |
| What if the library is linked **alone**? | It needs the root's addresses for the runtime routines and for the `sys_stackhead` cell, so BLINK would have to read a symbol file. The root would have to call a bare address, and B has no call through an address; only raw `asm` can do it. |
| How does a B program call the overlay? | An ordinary call by name. The prototype comes from `X.h`, as for any library. |
| File limits | 16 KB per area, so at most 128 sectors, well under the 255-sector limit. |
| Cost in BLINK | About 1.5–2 KB of code (estimate) and 128 bytes of table. It has 3,638 bytes of code room and about 7 KB of free memory above its tables. |

**Is it worth the hassle? Yes, in the same-link form; no as a separate link.** The same-link form is proposal 2 and its loading (proposal 4) in one step, it is the only way to place code in bank 3, and #364 and #365 need it to merge their passes. It is small enough for this story. The separate link costs more in BLINK, duplicates library code and gives nothing extra. This plan builds the same-link form.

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
  SRC["B sources with #stack, #overlay"] --> BC["bc --obj, or BCC + BCC2 + BCC3"]
  ASM[".basm sources"] --> AS["bc81asmc --obj, or BASM + BASM2"]
  BC --> O[".o: ad records, kinds 3 and 4"]
  AS --> O
  O --> L["blink.py, or BLINK"]
  L --> PRG[NAME.PRG]
  L --> OVR["X.OVR, one per overlay module"]
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant S as Shell
  participant R as Root (fixed memory)
  participant B as Overlay in a data bank
  S->>R: load NAME.PRG, run
  R->>R: map bank 4 into slot 2, read X.OVR to 0x8000, restore
  R->>R: save mapping, map bank 4
  R->>B: ordinary call by name
  B-->>R: result
  R->>R: restore mapping
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bof.py` | `ADDR` kinds, writer, reader, dump | Change |
| `src/bc81asmc/bc81asmc_pre.py` | Reads the `#…` address lines of a `.basm` | Change |
| `src/bc/bc.py`, `bc_tok.py`, `bc_ir.py`, `bc_ast.py` | Directives, token and IR kinds, entry stub, IR expander | Change |
| `src/blink.py` | Reference linker | Change |
| `src/bcc64/pre.h`, `pre.b` | Directive events for BCC and BASM | Change |
| `src/bcc64/bofw.h`, `bofw.b` | Kind limit of the object writer | Change |
| `src/bcc64/bcc3.h`, `bcc3.b`, `bcc3code.b` | Kind check, entry stub, runtime names | Change |
| `src/bcc64/bcc.b`, `bcc2.b`, `basm.b`, `basm2.b`, `basmi.h` | Pass the kind byte through unchanged | Reference; comments only |
| `src/bcc64/blink.h`, `blink.b`, `blinklay.b` | Machine linker | Change |
| `.gitignore` | `.ovr` is a build output (G12) | Change |
| `src/tests/`, `src/bc/tests/`, `src/bc81asmc/tests/`, `src/tests/e2e_areas.py` | Tests and their registration | New / Change |
| `docs/`, `CLAUDE.md` files, `design-decisions.md`, `08-roadmap.md` | Documentation | Change |

### 2.4 Key Algorithms & Behaviour

#### `#stack ADDR`

*   Same spelling rules as `#heap`. It becomes an `ADDR` record of kind 3, passed through every format.
*   When the module that defines `main` has it, the entry stub loads the new linker symbol `__stack` instead of `__end`. The stub is otherwise the same. Without the directive, the stub and the object are unchanged.
*   `__stack` follows the `__heap` rule: the linker defines it, only when `#stack` is set; an object that defines it itself is a duplicate.
*   `__end` keeps its meaning: the end of the image.
*   Linker checks:
    *   two different values are a `conflicting #stack` error;
    *   `#stack` in a module other than the one with `F_main` is an error, because its stub would ignore it;
    *   the image must end below `#stack` (same comparison as for `#heap` and `#codelimit`);
    *   `#stack` must be below `#heap`. The B stack's room is the space from `#stack` to `#heap`.
*   In a flat build the initial stack head is the address itself, with an assertion that the image ends below it.

#### `#overlay ADDR`

*   Written in the module's `.b` (or `.basm`) file, **not in its `X.h`**: a header is read by every includer, which would make them overlays too. It becomes an `ADDR` record of kind 4 that applies only to the module it is in.
*   A flat build ignores the line, as it ignores a `#link` of a B object. Everything is one image there.
*   **Layout**: the root is laid out as today, without the overlay modules. Each overlay module's kept sections are then laid out from its own address, in section order. Dead code is dropped across the whole link, as today.
*   **Symbols**: one global table for the whole link. Root and overlays, and overlays among themselves, refer to each other by name. The linker does **not** check that a called bank is mapped.
*   **Shared code** (runtime and libraries without `#overlay`) is in the root once.
*   **Area** of an overlay at A: from A to the end of A's 16 KB slot, or to `0xf800` in slot 3. Two overlays may have the same address; they go into different banks or are loaded in turn.
*   **Size** counts in whole 128-byte sectors, because a loader writes whole sectors. An overlay that ends inside its last sector still needs that sector.
*   Linker checks. Each error names the overlay module:
    *   an address below `0x4000`;
    *   two different `#overlay` values in one module;
    *   `#overlay` in `RUNTIME` or in the module with `F_main`;
    *   the area is too full: the message gives the module, its size, its address and the area's end;
    *   the root image ends above an overlay's address;
    *   `#stack` or `#heap` lies inside an overlay's occupied sectors;
    *   `#overlay` in a `--rom` link (host only).
*   **Output**: `X.OVR`, the raw bytes, beside `NAME.PRG`. An overlay with no kept section writes no file.
*   **Report**: the existing line stays as it is, with the size of the root. One more line per overlay gives its name, size and address. Kept and dropped counts cover the whole link.
*   **Host map**: `NAME.map` holds the root's symbols. Each overlay gets `x.map` beside it, in the same format. Several overlays share addresses, so one map would be ambiguous.

#### BLINK on the machine

*   Same rules, order and bytes as `blink.py`. Everything that can be checked is checked before a file is created (C19).
*   It writes the root first, then each overlay in module order, one open file at a time. Objects are read again per output, as today.
*   An existing `NAME.PRG` or `X.OVR` is an error and is never touched. If any later step fails, BLINK deletes every file **created by this run**, and nothing else.
*   New state (address and size per module) goes above the name table, from `0xdc00`. The current tables do not move.

#### Order in fixed memory

The linker places the runtime entry, `main`, the rest of the runtime, the other functions of the main file in source order, and then each linked module in the order in which it is first named. A program over 16 KB that maps slot 2 must therefore name `bank` **before** its large modules and define its mapping functions early. The map file shows the result.

#### Rules for programs (documentation, not enforced)

*   A function's strings live with its code. A pointer to an overlay's string is valid only while that bank is mapped. Copy the string to fixed memory before calling anything that changes the mapping.
*   Code in slot 2 cannot use slot 2 as a data window, and must not change slot 2 itself. A call from one bank to another goes through a root function.
*   Arguments and results on the B stack are safe if the stack is outside slot 2.
*   While a bank is mapped, everything that runs must be in fixed memory or in that bank.
*   A program loads its overlays itself. It must check the number of sectors read.

---

## 3. Key Decisions & Assumptions

*   **Decision 1 — one link, several files.** Overlays are linked with the program, not alone. Reasons: §1.3.
*   **Decision 2 — `ADDR` kinds, no new records.** Kinds 3 and 4 fit the existing record in all formats, so BCC, BCC2, BASM and BASM2 only pass a byte on. BOF stays at version `02`: the record layout is unchanged, and old linkers reject an unknown kind instead of misreading it. This also keeps every existing object byte-identical.
*   **Decision 3 — the module names its own area.** Listing modules in the main file would need a record with a name and an address in five formats. The price: a shared library cannot be moved into a bank without a source of its own.
*   **Decision 4 — `__stack` is a separate symbol.** Giving `__end` a second meaning would save a few bytes in BCC3, but the value would then be hidden behind a wrong name.
*   **Decision 5 — no loader library.** Loading is one open, one read and one close. The docs show it. #310 owns a library if one is wanted.
*   **Decision 6 — no bank checks**, in the linker or the `bank` library (D26).
*   **Decision 7 — measure sizes.** BLINK's estimated growth is 8–11 %, over the owner's 2 % threshold. Host code generation does not change, so only the six tool programs and the shared modules are recorded.
*   **Decision 8 — records.** The next free ids are `C35` (the two directives) and `G27` (areas and `.OVR` files in the link). T7 re-checks them.
*   **Assumption 1**: `#overlay` addresses in slot 1 are allowed above the root's end. This only helps programs smaller than 16 KB and needs no extra rule. It affects no AC.
*   **Assumption 2**: the owner's question about `.OVR` allows building it when small. The orchestrator's brief says so. The PR asks the owner to confirm.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| `#stack` kind | 3 | Next free `ADDR` kind | `bof.py`, `bc_tok.py`, `bc_ir.py`, `bofw.h`, `pre.h` (event = kind + first address event) |
| `#overlay` kind | 4 | Next free `ADDR` kind | Same |
| Linker symbol | `__stack` | Like `__end` and `__heap` | `blink.py`, `blink.b`, `bc_ast.py`, `bcc3.b` |
| Overlay file | `X.OVR` (`x.ovr` on the host), X = module name | Owner's suggestion | Both linkers |
| Overlay attributes on disc | Read and write, not executable | The shell must not run it | BLINK |
| Lowest overlay address | `0x4000` | Below it is bcOS or bdos | Both linkers |
| End of the slot 3 area | `0xf800` | Common area | Both linkers |
| BLINK's new table | from `0xdc00`, 32 modules × 4 bytes | Free memory above the names | `blink.h` |

### 3.2 Headroom of the machine tools

Sizes and image ends are from 2026-12-31 (`code_size.csv`, #365, #366). Growth is an estimate.

| Program | Image | Ends at | Limit (`#heap`) | Room | Estimated growth |
| :--- | ---: | :--- | :--- | ---: | ---: |
| BLINK | 17,866 B | `0x85ca` | `0x9400` | 3,638 B | 1,500–2,000 B |
| BCC3 | 18,978 B | `0x8a22` | `0xb000` | 9,694 B | about 150 B |
| BCC | 20,244 B | `0x8f14` | `0xa800` | 6,380 B | about 100 B (PRE) |
| BASM | 26,134 B | `0xa616` | `0xc000` | 6,634 B | about 100 B (PRE) |
| BCC2 | 18,858 B | `0x89aa` | `0xb800` | 11,862 B | 0 |
| BASM2 | 22,207 B | `0x96bf` | `0xc000` | 10,561 B | 0 |

*   All stay under 30,640 bytes and the compiler stays at three programs (C20).
*   **BCC's define table** (5,632 bytes): `texted.b` uses 5,418 bytes (96 %). This story adds no `#define` to any header that `texted.b` reads. `blink.b` (6,905 bytes) and `bcc3.b` (8,084 bytes) are already over the table and are compiled on the host only.
*   **BCC3**: the ADDR list holds 8 entries; a program needs at most 4. The runtime-name table has 48 places and 17 names.
*   **BLINK's tables**: the largest link (BASM) fills `BL_SECS` to 81 %. BASM gets no new function, so no table fill changes much. An overlay adds no table entries beyond its module and sections.
*   **Test programs that contain PRE** (A1): PRE grew by 94 bytes, and `shared_modules_ac1_prog.b` with it, from 18,137 to 18,231 bytes (142 to 143 sectors). bdio prints a dot for every 8 sectors it loads, the first after 7, so the load now prints 18 dots instead of 17. The other four `shared_modules_*` programs keep their dot count.
*   **Stop rule**: if BLINK would end above `0x9400`, the build fails. The task then reports back; it does not move the tables.

### 3.3 Open Questions

No open questions.

---

## 4. Task Breakdown

All tasks that build share one worktree, so the chain is linear.

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | Host formats and compiler: `#stack` and `#overlay` | — | `Medium` |
| `T2` | `blink.py`: stack placement, overlay areas, `.ovr` files | `T1` | `High` |
| `T3` | E2E: run the placed programs on bc128 | `T2` | `Medium` |
| `T4` | Machine compiler and assembler: the two directives | `T3` | `Medium` |
| `T5` | BLINK: stack placement, overlay areas, `.OVR` files | `T4` | `High` |
| `T6` | Byte-identity proof and size records | `T5` | `Medium` |
| `T7` | Docs, decisions and roadmap | `T6` | `Medium` |
| `T8` | One load dot more in the golden `shared_modules_ac1_run` | `T4` | `Low` |

**For Codex**: T1–T5, T7 and T8 work inside the checkout and need no network. Tests use temporary folders, so point `TMPDIR` to an ignored folder in the checkout, for example below `src/build/`. **T6 is not suitable for Codex**: it needs a reference build outside the checkout.

### T1 — Host formats and compiler: `#stack` and `#overlay`

*   **Goal**: `bc` and `bc81asmc` accept both directives and write them to `.tok`, `.ir` and `.o`.
*   **Depends on**: `—`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bof.py`, `src/bc81asmc/bc81asmc_pre.py`, `src/bc/bc.py`, `src/bc/bc_tok.py`, `src/bc/bc_ir.py`, `src/bc/bc_ast.py`
*   **Definition of Done**:
    *   Both lines give `ADDR` records of kind 3 and 4 in all formats, in source order with the other address lines. Kinds above 4 are still rejected.
    *   A malformed line gives the same kind of error as a malformed `#heap`.
    *   The entry stub follows §2.4, both from `bc --obj` and from the IR expander.
    *   Flat `bc` honours `#stack` and ignores `#overlay`. A flat `.basm` ignores both.
    *   Dumps show the directive names.
    *   Sources without the directives give the same `.basm`, `.tok`, `.ir` and `.o` bytes. `scripts/code_size.py --check` reports no difference.
*   **Tests expected** (unit): new `src/bc/tests/bc_placement_tests.py` and `src/bc81asmc/tests/bc81asmc_placement_tests.py`. Cover the records in each format, the round trips, the two stubs, the equality of the `bc --obj` and the IR route, flat behaviour and malformed lines. Add kind cases to `src/tests/test_bof.py`.
*   **Tests to modify**: `src/tests/test_bof.py :: test_writer_errors` — one of its bad calls writes `ADDR` kind 3, which is now valid; use a kind above 4 (Decision 2).

### T2 — `blink.py`: stack placement, overlay areas, `.ovr` files

*   **Goal**: the reference linker implements §2.4 completely. It is the specification for T5.
*   **Depends on**: `T1`
*   **Complexity**: `High`
*   **Pointers**: `src/blink.py`, `.gitignore`
*   **Definition of Done**:
    *   `__stack`, all `#stack` checks, overlay layout, all overlay checks, the report lines and the maps work as in §2.4.
    *   Files are written only by a clean link. A failed link creates nothing and leaves old files as they were, also when one of several writes fails before the files are put in place.
    *   Relative jumps between areas are checked like any other.
    *   Links without the directives give the same image, map and report as before.
    *   The module's docstring describes the new rules.
    *   `*.ovr` is ignored by git.
*   **Tests expected** (unit): new `src/tests/test_blink_placement.py`. Cover each check of §2.4 with the module name in the message, references in both directions and between two overlays at one address, dropped code in an overlay, an overlay with nothing kept, the sector rounding at the area's end, both area ends (`0xc000` and `0xf800`), the files and the maps.
*   **Tests to modify**: `None`

### T3 — E2E: run the placed programs on bc128

*   **Goal**: prove AC 1 and AC 2 on a booted machine with host-built programs, before the design is ported.
*   **Depends on**: `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `src/tests/e2e_harness.py`, `src/tests/test_e2e_bank.py`, `src/tests/e2e_areas.py`, `src/bdos/bank.h`
*   **Definition of Done**:
    *   **AC 1 program**: the image is over 16 KB and reaches into slot 2; `#stack 0xc000`; `#heap` above it. Code below `0x8000` maps a data bank, fills it, reads it back and restores the mapping. B variables survive, and a function above `0x8000` works before and after.
    *   **AC 2 program**: two overlay modules at `0x8000`, in banks 4 and 5, and one at an address in bank 3. The root loads the three files, checks the sectors read, and calls functions with arguments in each. One bank calls the other through a root function. The program prints the results and the mapping after each call.
    *   After the program ends, the next program starts with the default mapping.
    *   The test asserts from the map that the mapping functions are below `0x8000`, so a layout change fails clearly.
    *   No value travels through a fixed scratch address.
*   **Tests expected** (e2e): new module `test_e2e_placement`, registered in `e2e_areas.py` with its area and uses. The AC 2 case is a main flow, so it goes into `HAPPY`.
*   **Tests to modify**: `None`

### T4 — Machine compiler and assembler: the two directives

*   **Goal**: BCC to BCC3, and BASM to BASM2, write the same objects as the host for sources with the directives.
*   **Depends on**: `T3`
*   **Complexity**: `Medium`
*   **Pointers**: `src/bcc64/pre.h`, `pre.b`, `bofw.h`, `bofw.b`, `bcc3.h`, `bcc3.b`, `bcc3code.b`; for reading `bcc.b`, `bcc2.b`, `basm.b`, `basm2.b`, `basmi.h`; `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   PRE reports both directives as address events, with the kind order of §3.1.
    *   BOFW and BCC3 accept kinds 3 and 4 and still reject higher ones.
    *   BCC3 writes the `__stack` stub when the IR has a kind 3 entry, wherever the directive is in the source.
    *   `.TOK`, `.IR` and `.O` are byte-identical to the host's.
    *   Header comments name the new events and kinds. Lines have at most 80 characters.
    *   No `#define` is added to a header that `texted.b` reads.
*   **Tests expected** (e2e): new module `test_e2e_bcc64_placement`, registered in `e2e_areas.py`. Compile on the machine a main module with `#stack` and an overlay module, and assemble a `.basm` with both lines. Compare each output with the host's bytes. Existing modules worth running: `test_e2e_basm_obj_addr`, `test_e2e_bcc64_bcc3_probe`, `test_e2e_bcc64_bcc3_smoke`.
*   **Tests to modify**: `None`

### T5 — BLINK: stack placement, overlay areas, `.OVR` files

*   **Goal**: BLINK links a program with the directives to the same bytes as `blink.py`.
*   **Depends on**: `T4`
*   **Complexity**: `High`
*   **Pointers**: `src/bcc64/blink.h`, `blink.b`, `blinklay.b`; `src/blink.py` as the specification; `src/tests/test_e2e_bcc64_blink_link.py` for its helpers; `src/tests/e2e_areas.py`
*   **Definition of Done**:
    *   Same module order, addresses, checks and bytes as `blink.py`. Messages may be shorter, but name the same module, addresses and limit.
    *   File handling follows §2.4, "BLINK on the machine". Disc full on the second or third file leaves none of the run's files behind, and an old file is untouched.
    *   The existing messages and the report line do not change for a link without the directives.
    *   The new table starts at `0xdc00` and is cleared at the start. The other tables stay where they are.
    *   The image ends below `0x9400` (stop rule in §3.2). BLINK stays one program.
    *   State is explicit in named cells of `blink.h`, as today. No helper returns a second value through a scratch cell.
*   **Tests expected** (e2e): new module `test_e2e_bcc64_blink_placement`, registered in `e2e_areas.py`:
    *   BLINK links the two programs of T3 from host objects; `.PRG` and `.OVR` equal the host's files;
    *   the AC 2 program linked on the machine then runs there;
    *   one session with the error cases: area too full, `#stack` not below `#heap`, an existing `X.OVR`, disc full on an overlay.
    *   Unit: a new static check that the new table lies above the names and below `0xf800`.
    *   Existing modules worth running: `test_e2e_bcc64_blink`, `test_e2e_bcc64_blink_errors`, `test_e2e_bcc64_blink_link`.
*   **Tests to modify**: `None`

### T6 — Byte-identity proof and size records

*   **Goal**: prove AC 4 and record the sizes.
*   **Depends on**: `T5`
*   **Complexity**: `Medium`. **Not suitable for Codex.**
*   **Pointers**: `scripts/code_size.py`, `src/bc/code_size.csv`, the build scripts in `src/`
*   **Definition of Done**:
    *   Two copies of the base commit `d5c4432` are built outside the checkout: one untouched, one with only the host tools of this branch (`src/bof.py`, `src/blink.py`, `src/bc/*.py`, `src/bc81asmc/*.py`). Every build output of the two is byte-identical: ROM, boot sector, objects, `.prg` files, `BDOS.SYS` and all disc images. Generated text files are equal too, except for lines that carry a path or a time.
    *   In the branch's own build, every program outside `src/bcc64/` equals the base build.
    *   The comparison method, the file count and any exception are written to `docs/specs/plans/367-Choose-Where-Code-And-B-Stack-Go.sizes.md`, with a before/after table for the six tools: size, image end and room to the limit.
    *   `scripts/code_size.py --record` has appended the changed rows. Only `bcc64/*`, `module/*` and the tools' `prg/*` rows may change; any other changed row is a defect.
    *   `python3 scripts/check_memory_map.py` passes.
*   **Tests expected**: `None`. The proof is a one-off. The lasting guards are the unit tests of T1 and T2 and the existing machine-against-host e2e tests.
*   **Tests to modify**: `None`

### T7 — Docs, decisions and roadmap

*   **Goal**: AC 6, and the split with #310 on record.
*   **Depends on**: `T6`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/02-assembler.md`, `docs/03-compiler.md`, `docs/05-bdos.md`, `docs/06-bcc64.md`, `docs/07-toolchain-design.md`, `docs/analysis/08-roadmap.md`, `docs/specs/memory/design-decisions.md`, `CLAUDE.md`, `src/bc/CLAUDE.md`, `src/bcc64/CLAUDE.md`
*   **Definition of Done**:
    *   `docs/03`: both directives in the preprocessor table, the format kinds, the entry stub, the linker's areas, order, checks, files and maps, and a section on the rules for strings and pointers from §2.4.
    *   `docs/06`: PRE events, BOFW and BAI kinds, BCC3's stub, BLINK's memory map, outputs and errors, and current sizes.
    *   `docs/07`: the `ADDR` kinds in all format tables, `__stack`, and "Programs bigger than memory" rewritten: what #367 built, no generated stubs, what is left for #310.
    *   `docs/02` and `docs/05`: the directive list; BLINK's messages and extra files; the data bank rules extended with a moved B stack and code in a bank, with one short loading example; the sizes in the `bcc.bdd` table.
    *   `design-decisions.md`: `C35` and `G27` added after checking that the ids are free, and short notes in A15, C19, G15 and G17 where their lists of kinds, symbols or outputs changed.
    *   Roadmap: row 2.8 done, with placement and `.OVR` files. Row 2.6 (#310) reduced to a loader library and loading on demand, noting that the owner left call stubs out of the toolchain. Row 2.9 says that #364–#366 can use the directives.
    *   New text says bc128 for the machine.
*   **Tests expected**: `None`. No test reads the docs.
*   **Tests to modify**: `None`

### T8 — One load dot more in the golden `shared_modules_ac1_run`

*   **Amended in**: `A1`
*   **Goal**: the golden follows the larger PRE of T4 (§3.2).
*   **Depends on**: `T4`
*   **Complexity**: `Low`
*   **Pointers**: `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt`
*   **Definition of Done**:
    *   The line of load dots has 18 dots instead of 17. The file is exactly one byte (`.`) longer; every other byte, line ends included, is unchanged.
    *   No other golden, no test code and no product source changes. Any other difference in the session is a defect to report, not a golden to accept.
    *   `test_e2e_shared_modules` passes whole, on a build of the branch.
*   **Tests expected**: `None` new.
*   **Tests to modify**:
    *   `src/bc64/testdata/e2e/shared_modules_ac1_run.golden.txt` :: `SharedModulesTests.test_ac1_texted_plain_includes_defines_to_object_file` — only the line of load dots: its program contains PRE, which must know the two directives (AC 5, T4). The test file `src/tests/test_e2e_shared_modules.py` stays closed.

---

## 5. Verification

*   **Build**: from `src/`: `./buildos && ./buildtools && ./buildapps && ./makedisc`, no errors.
*   **Unit tests**: `python3 run_tests.py --group unit < /dev/null`.
*   **E2E**: `python3 run_tests.py --group e2e --changed origin/master --tier quick < /dev/null`, plus the three new modules whole: `test_e2e_placement`, `test_e2e_bcc64_placement`, `test_e2e_bcc64_blink_placement`. **No full suite and no full tier locally** (owner rule); CI runs the rest.
*   **Observable behaviour**: the two T3 programs print correct results and mappings on bc128. Host and machine give equal `.TOK`, `.IR`, `.O`, `.PRG` and `.OVR` files. The T6 comparison shows no difference.
*   **Impacted test scope** (run once, in `/grind2` Step 3b):
    *   (a) `e2e_areas.py modules --paths <task pointers>` selects **every** e2e module, because the host tools affect all of them. The quick tier limits the run. The `src/bcc64/` pointers alone select the BASM, BCC and BLINK modules plus `test_e2e_bcc_disc`, `test_e2e_bcc_work` and `test_e2e_shared_modules`.
    *   (b) Own modules per task: T1 `bc_placement_tests`, `bc81asmc_placement_tests`, `test_bof`; T2 `test_blink_placement`, `test_blink`; T3 `test_e2e_placement`; T4 `test_e2e_bcc64_placement`; T5 `test_e2e_bcc64_blink_placement` and its static check; T6 and T7 none; T8 `test_e2e_shared_modules`.
    *   (c) Delivery: one impacted run (`scripts/verify.sh`), again only after rework.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified from producer/contract source | N/A | Internal story |
| Evidence sources are reproducible | N/A | Internal story; repo paths are in §2.3 |
| Identifier directionality / ordering / freshness meaning evidenced | N/A | Internal story |
| Every `Assumption` is linked to an Open Question (§3.3) | N/A | Unattended run: assumptions are closed with a conservative reading in §3 and block nothing |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | |
| Tasks have a Definition of Done and test expectations | Yes | The chain is linear because all builds share one worktree |
| Required infra reflected | N/A | No toggle, no service |

**Self-review note**: The formats, linker rules, table addresses and define-table use were read from the code; nothing was built or run for this plan. The growth figures are estimates, and BLINK's is the one to watch. T2 is the specification for T5, so an unclear rule there costs twice. In T3, the placement of the mapping functions below `0x8000` depends on include order. The `.OVR` files answer an owner question rather than a confirmed order; the PR should point the owner to §1.3.

**A1 note**: checked on the branch's build. All five `shared_modules_*` programs were built from the old and the new sources: only `ac1` changes its number of dots. The failing session differs from its golden by one inserted dot, and the other four tests of the module pass. No other golden shows the load dots of a program this story changes.

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| `A0` | — | Initial plan | — |
| `A1` | Verifier, `test-conflict`: `shared_modules_ac1_run.golden.txt` expects 17 load dots, the run prints 18 | Accepted. The golden pins the program's size through the dots, and AC 5 (T4) makes PRE 94 bytes larger by design. Nothing else in the session changes | New T8, with only the dot line of this golden open; §3.2, §5 (b) and §6 note. T4 is not reopened |
