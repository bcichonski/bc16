# BC128: Data Banks for Programs Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why** — domain, architecture, decisions, and verified facts.
> It deliberately does **not** contain implementation code, pseudocode, line numbers, mock setups, or test bodies.
> The implementation agent discovers the **how** against live code. See §4 Task Breakdown.

---

## 1. Problem Statement

*   **Context**: bc128 has eight 16 KB banks. bcOS uses bank 0, programs use banks 1–3 and bdos uses bank 7. Banks 4–6 (48 KB) are free, but no B library can map them. Only the common code of bdos uses the bank ports.
*   **Goal**: A B program can use banks 4–6 as data, and bdos reads into them and writes from them directly. One real program, TextEd, proves it.
*   **In scope**: the library `bank`, its rules, its tests, TextEd with its lines in data banks, the docs.
*   **Out of scope**:
    *   **#309**: the RAM disc, and who owns a bank when the RAM disc and a program both want it.
    *   **#310**: overlays, meaning code in banks.
    *   An allocator for data banks in the library. TextEd has its own.
    *   Any change to bdos, `bdioh.h`, `bdosh.b`, `std.b` or the ROM.
    *   Files over 255 sectors (see Follow-up in §3).

### Facts and where they are met

| # | Fact from the issue | Where |
| :--- | :--- | :--- |
| F1 | A B library maps a bank into slot 1 or 2, reads the current mapping and restores it | T1 |
| F2 | Rules for what may live in a switched slot. Code, stack and the common area may not | Documentation only: §2.4, written into the docs in T3. The library does not enforce them (Decision 2) |
| F3 | Unit and e2e tests of the library | T1 |
| F4 | A bdos read into a mapped data bank and a write from one | T1, and TextEd's save in T2 |
| F5 | One data-heavy program handles more data than fits without banks | T2 |
| F6 | Documented in `docs/05-bdos.md` | T3, with a memory map of TextEd (owner, A1) |

### To state in the pull request

There is no deviation from the issue. Two points need a sentence each:

*   **The library only swaps banks.** It checks neither the slot nor the bank, by decision of the owner. The issue's rules for a switched slot are met by documentation.
*   **Slot 1 is of no use to a program loaded from disc.** Every program loads at `0x4000`, so slot 1 holds its own start code, runtime and variables. A program that maps slot 1 removes its own running code. Slot 1 is for code that lives below `0x4000`, such as the bdos kernel in bank 7, which #309 needs.

### 1.1 Technical Summary

*   **Touched**: a new library in `src/bdos`, `texted.b`, `buildos`, two disc manifests, tests, docs.
*   **New patterns**: an opt-in library, as `random` is, that only swaps banks and checks nothing; line references that hold a bank and an offset in one word.
*   **Infrastructure changes**: `None`.
*   **End state**: TextEd loads any TextEd file that bdos can store (up to 255 sectors), if its line numbers are distinct. A file that repeats one number thousands of times can still run out of memory (§2.4). Today it stops at line 341 of a 380-line file.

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
  TE[TextEd] --> BANK[library bank] --> CHIP[bank ports 0x6 and 0x4]
  TE --> SH[bdosh: file calls] --> STUB[common area: bdos call stub]
  STUB --> K[bdos in bank 7, slot 0]
  K -- reads and writes the caller's buffer --> W[slot 2: data bank 4, 5 or 6]
  CHIP --> W
```

#### Flow diagram

```mermaid
sequenceDiagram
  participant P as Program
  participant L as Library bank
  participant B as bdos
  P->>L: map bank 5 into slot 2
  P->>B: read sectors to 0x8000
  B-->>P: data is in bank 5, mapping unchanged
  P->>L: restore the saved mapping
```

### 2.2 External Contracts & Evidence

`N/A — Internal story`.

### 2.3 Affected Areas

| Area / File (pointer) | Role in this change | Likely action |
| :--- | :--- | :--- |
| `src/bdos/bank.h`, `bank.b`, `banka.basm` | The library: header, B file, assembly module | New |
| `.gitignore` | `src/bdos/*.basm` is ignored, so a new module needs its own exception line | Change |
| `src/buildos` | Builds each library object | Change |
| `src/bcc.bddmanifest`, `src/basm.bddmanifest` | Library objects and headers on the tool discs | Change |
| `src/bdos/texted.b` | The proving program | Change |
| `src/tests/`, `src/tests/e2e_areas.py` | New tests and their registration | New / Change |
| `src/bdos/bc128/bdoscom.basm`, `src/bdos/bdioh.h` | Call stub, run and fatal paths, port constants | Reference |
| `src/tests/test_e2e_bdos128.py` | Existing tests of the call stub with a bank in slot 2 | Reference |
| `docs/`, `CLAUDE.md`, `src/bdos/CLAUDE.md` | Documentation | Change |

### 2.4 Key Algorithms & Behaviour

**The library and the TextEd change were prototyped in a scratch clone on 2026-12-31.** Figures and results below come from it. With the prototype, all unit suites and the quick e2e tier (126 modules, 320 tests) passed after the test edits listed in §4. The size check when saving (see TextEd) was not part of the prototype. The prototype's `bank_map` still checked its arguments. Without the checks, the size and instruction figures for TextEd can only get slightly smaller.

#### What already works

These paths need no change. All four follow from `bdoscom.basm` and the shell's load code. The first two were also run with a data bank mapped, in the prototype or in `test_e2e_bdos128`.

| Case | Mapping afterwards |
| :--- | :--- |
| A bdos call, successful or failed | As the caller had it. The stub saves and restores port `0x6` and never writes port `0x4` |
| The program returns, or ends in a fatal error | The defaults. All four slots are set after the program and again before the next one |
| A fatal error inside bdos during a call | The defaults, through the same path |
| The shell refuses a program | Unchanged. The program never ran |

Banks 4–6 keep their contents between programs. A program must therefore fill its bank before it reads it.

#### The library

Three functions. The header holds the prototypes and the constants.

| Function | Behaviour |
| :--- | :--- |
| `bank_get()` | Returns the mapping as one word, one hex digit per slot. The default is `0x0123` |
| `bank_map(slot, bank)` | Puts the bank into slot 1 or 2. The other slots stay as they are |
| `bank_restore(map)` | Puts slots 1 and 2 back as in a word from `bank_get()`. Slots 0 and 3 stay as they are |

The library only swaps. It checks no argument and reports no error. B has no functions without a result, so `bank_map` and `bank_restore` return a byte, but it has no meaning and callers must not use it.

**A wrong slot or bank is the programmer's fault, and the result is undefined.** The library does not detect it, and usually the machine crashes with no message. For example, bank 0 or 7 exposes bcOS or bdos to the program's writes, and the chip wraps bank 8 to bank 0.

**Rules for the programmer.** They go into the docs:

*   `slot` is 1 or 2. Slot 0 holds bcOS or bdos. Slot 3 holds the common area and the CPU stack.
*   `bank` is a data bank (4–6), or the slot's own default bank to put it back.
*   Nothing in use may lie in the slot: no code, runtime, strings, B variables or heap.
*   **Slot 1**: a program loaded from disc must not map it, because it removes its own running code. Only code below `0x4000` can use it.
*   **Slot 2** is free only while the image and the B stack end below `0x8000`. The B stack starts after the image and grows upwards with each call, so the program must leave room for it. `#codelimit` makes the linker keep that room free of code.
*   The heap must not lie in the window. Set `#heap 0xc000`. That leaves 14 KB of heap in bank 3.
*   An address in the window is valid only while its bank is mapped.
*   A buffer that crosses `0xbfff` continues in bank 3, not in the next data bank.
*   `bank_restore` takes only a word from `bank_get()`.

#### TextEd

**Why TextEd.** It is the issue's first example, and a user meets its limit with files that exist today. A 255-sector file of 380 lines with 80 characters stops with `Out of memory` after 341 lines. BLINK would need more work for less: its tables have separate limits, and #310 will rework it.

**Memory**

| Range | Today | After |
| :--- | :--- | :--- |
| `0x4000` up to `0x7fff` | Image and B stack | Same, with `#codelimit 0x7c00` |
| `0x8000–0xbfff` | Heap | Window onto banks 4, 5 and 6 |
| `0xc000–0xf7ff` | Heap | Heap: input buffer, editor variables, file buffers |

**Line references.** The links between lines hold a reference, not an address. The top two bits (1–3) select bank 4–6 and the other 14 bits are the offset in the bank. References start at `0x4000`, so zero stays the empty reference. To touch a line, TextEd maps its bank and works on an address in the window.

**Storing lines.** New lines go one after another through bank 4, then 5, then 6. A line never crosses a bank end. Each line records the size of its place. Deleted and replaced lines go onto a list, and a new line takes the first place there that is big enough. Loading a file starts again with empty banks.

*   Free places are not merged. After many edits some space may be unusable until the text is saved and loaded again.
*   The free memory that `m` prints covers the space never used so far, as it does today.

**Finding the line before.** Today every insert walks the list from the start. Switching banks at each step would make that slower. TextEd therefore remembers the last inserted line and starts there when the new number is higher. Deleting or replacing a line forgets it.

**Saving must check the size first.** The buffer can now hold more than one file: a file has at most 255 sectors (32,640 bytes). In the prototype, saving 388 long lines reported success and left a file of 4 sectors, because the sector count is one byte and wraps. TextEd therefore works out the file size before it creates anything. If the text is too big, it prints the message in §3.1, keeps the buffer and creates no file.

**Traps found while prototyping**

*   The present code reads fields through an empty link (address 0). With references that would read whatever bank is mapped. Every access must treat the empty reference on its own.
*   `deleteLines` reads the next link after it frees a line. The new list uses that same field, so the link must be read first.
*   Any helper that maps another line's bank makes an address fetched earlier wrong.

**Results of the prototype**

| Measure | Today | Prototype |
| :--- | ---: | ---: |
| Lines loaded from a full file, 380 lines of 80 characters | 341 | 380 |
| Lines loaded from a file of 1,200 lines of 20 characters | 1,048 | 1,200 |
| Most lines of 80 characters in the buffer | 341 | 570 |
| Instructions to load 340 lines of 80 characters | 20.4 M | 9.6 M |
| Instructions to print them | 0.52 M | 0.71 M |
| Instructions to save them | 1.95 M | 2.14 M |
| `TEXTED.PRG` | 9,215 B | 9,788 B |

*   The full file, spread over all three banks, was loaded and saved again byte for byte. The save writes straight from the mapped banks.
*   570 lines hold 45,600 characters. That is more than all program memory left beside TextEd's image without banks (about 37,900 bytes).
*   Every TextEd file that bdos can store fits, if its line numbers are distinct. A stored line costs 6 bytes more than its text. In the file it costs at least 3 bytes more, and 6 with a four-digit line number. Few numbers are shorter than four digits, so the difference is about 1.1 KB at most.
*   **Exception: thousands of short lines with the same number.** The format allows repeated numbers, and TextEd keeps every line that repeats the number of the first line. For example, 6,400 lines `1 xx` take 32,001 bytes in the file but 51,200 bytes in the banks, which hold 49,152. Loading such a file stops with `Error. Out of memory.` and keeps the lines read so far.
*   The BC64 toolchain (BCC, BCC2, BCC3, BLINK) compiles and links the new TextEd, equal to the host build.

---

## 3. Key Decisions & Assumptions

1.  **A new opt-in library, `bank`.** Only programs that include it grow. The linker does drop unused functions (the prototype's TextEd contains only `bank_map`), but every constant in a shared header also takes room in BCC's `#define` table, which TextEd already fills to 4,678 of 5,632 bytes.
2.  **The library only swaps banks** (owner, 2026-12-31, A1). It has no checks and no refusal codes. The programmer of each tool, or of bdos, follows the rules in §2.4. *Rejected: checks of the slot, the bank and the B stack head in `bank_map`*, which the first version of this plan had.
3.  **`bank_map` maps slot 1 or 2 for every caller.** The issue names both slots, and the bdos kernel can use both. The docs warn programs loaded from disc about slot 1. *Rejected: slot 2 only*, which would drop part of the issue.
4.  **TextEd is the proving program**, for the reasons in §2.4.
5.  **TextEd keeps its own store for lines.** `malloc` works on one block of memory and cannot follow a bank switch. A general allocator is not in the issue.
6.  **TextEd stays v1.2**, with the same commands and file format. The only new output is the message in §3.1.
7.  **The library goes on `bcc.bdd` and `basm.bdd`** like the other libraries. TextEd is compiled on the BC64 in tests and needs it there.
8.  **No bank ownership.** The running program owns banks 4–6. #309 must decide what happens when the RAM disc uses them too. T3 writes this into roadmap row 2.5.
9.  **Sizes are recorded.** TextEd grows by about 6 %, which is over the owner's 2 % rule. No other program changes.

**Assumptions** (conservative readings; none needs a stakeholder)

*   **"More data than fits without banks" means more than TextEd holds today.** The tests also cover the stricter reading, more than all program memory without banks.
*   **Unmerged free places are acceptable.** The buffer grows from about 30 KB to 48 KB, so an edit session normally has more room than before.
*   **A file over 255 sectors is refused, not split.** bdos has no larger files, and a save command for part of the text would be a new feature.

**Follow-up for the orchestrator (not filed by this plan)**

*   **New issue plus a roadmap row in phase 3**: bdio should stop a write at 255 sectors with an error. Today the sector count wraps and the write reports success. The fault exists on master, and any program can reach it. This story only keeps TextEd away from it. No open issue covers it: #39 (catalog v2, 64 KB files) would raise the limit but does not name this fault.

### 3.1 Decision Lock (Constants & Policies)

| Constant / Policy | Selected Value | Why | Where it lives |
| :--- | :--- | :--- | :--- |
| Library files | `bank.h`, `bank.b`, `banka.basm` (`BANK.H`, `BANK.O`, `BANKA.O`) | Stem of at most 8 characters | `src/bdos` |
| `BANK_FIRST`, `BANK_LAST` | `4`, `6` | Free banks | `bank.h` |
| `BANK_WINDOW`, `BANK_SIZE` | `0x8000`, `0x4000` | Slot 2, one bank | `bank.h` |
| Bank ports | The `MAP_LOW` and `MAP_HIGH` of `bdioh.h` | One place for each define | `bdioh.h`, unchanged |
| TextEd `#heap`, `#codelimit` | `0xc000`, `0x7c00` | Free window; at least 1 KB for the B stack | `texted.b` |
| Largest text file | 32,640 bytes, counting the final zero byte | 255 sectors | `texted.b` |
| Message for a larger text | `Error. Text does not fit in a file (32640 bytes).` | Style of the other TextEd errors | `texted.b` |
| Largest `TEXTED.PRG` | 79 sectors (10,112 bytes) | One more sector adds a progress dot and changes a golden | Checked in T2 |

### 3.2 Open Questions

No open questions.

---

## 4. Task Breakdown

| Task | Title | Depends on | Complexity |
| :--- | :--- | :--- | :--- |
| `T1` | The library `bank` | — | `Medium` |
| `T2` | TextEd keeps its lines in data banks | `T1` | `High` |
| `T3` | Documentation, decision and sizes | `T1`, `T2` | `Medium` |

The tasks run one after another. T2 needs the library, and T1 and T2 both register a module in `e2e_areas.py`.

### T1 — The library `bank`

*   **Goal**: A B program includes `bank.b` and can map a bank into slot 1 or 2, read the mapping and restore it, as in §2.4.
*   **Amended in**: `A1`
*   **Remaining work**: the worktree holds a first version with checks. Take the checks, `BANK_OK` and `BANK_REFUSED` out of `bank.h` and `banka.basm`, and bring `test_bank.py` and `test_e2e_bank.py` in line. Both test files are new in this story, so they may be rewritten. The changes to `.gitignore`, `buildos`, the manifests, `e2e_areas.py` and `XSXI_SOURCES` stay.
*   **Depends on**: —
*   **Complexity**: `Medium`
*   **Pointers**: `src/bdos/bank.h`, `src/bdos/bank.b`, `src/bdos/banka.basm`, `.gitignore`, `src/buildos`, `src/bcc.bddmanifest`, `src/basm.bddmanifest`, `src/tests/e2e_areas.py`. `src/bdos/random.b` and `src/bdos/bdosha.basm` show the pattern.
*   **Definition of Done**:
    *   The three functions behave as in §2.4. The library has no check of the slot, the bank or the B stack head, and no result codes.
    *   The routines follow the ABI in `src/bdos/CLAUDE.md`: arguments from the frame, `xsxi` and the stacks unchanged.
    *   `buildos` builds both objects. `BANK.O` and `BANKA.O` are on `bcc.bdd`, `BANK.H` is on `bcc.bdd` and `basm.bdd`.
    *   `banka.basm` is tracked by git. `bdioh.h` is unchanged, and so are the bytes of the ROM, `BDOS.SYS` and every program.
    *   All source lines are at most 80 characters.
*   **Tests expected** (new files):
    *   Unit, on an emulated bc128 without bdos: `bank_map` puts each data bank and the slot's own default bank into slot 1 and into slot 2, and changes only that slot; read and restore; `bank_restore` leaves slots 0 and 3 alone; `xsxi` and the CPU stack stay as they were.
    *   E2e `test_e2e_bank`, registered in `e2e_areas.py`, with programs that use the library:
        *   data in the three banks is kept while another bank is mapped;
        *   bdos reads a file straight into a mapped bank and writes a file straight from it, the bytes are right, and the mapping is the same after each call;
        *   a failing bdos call keeps the mapping;
        *   after a normal end, and after a fatal error with a bank mapped, the next program finds the mapping `0123`.
    *   No test passes a wrong slot or bank, because the result is undefined. Slot 1 is covered by the unit tests only: a program loaded from disc cannot map it.
    *   Own modules: the new unit module, `test_e2e_bank`, `test_e2e_bcc_disc`, `bc81asmc_bc8186_tests`, `test_bdos_headers`, `test_source_line_rules`, `test_areas`, `test_module_uses_scan`.
*   **Tests to modify**:
    *   `src/bc81asmc/tests/bc81asmc_bc8186_tests.py` :: `RealSourceTests.test_runtime_and_the_bdos_modules_are_identical_under_both_cpus` — add `banka.basm` to `XSXI_SOURCES`, the list of modules that only the bc8186 accepts. The test finds every `*a.basm` file by itself and expects an unlisted one to assemble for the bc8183 (F1: the library reads its arguments from the bc8186 frame)
    *   `src/tests/e2e_areas.py` :: the `MODULE_AREA` and `MODULE_USES` entries of `test_e2e_bank` — a new module must be registered (F3). Add entries only

### T2 — TextEd keeps its lines in data banks

*   **Goal**: TextEd holds up to 48 KB of lines in banks 4–6 and loads every TextEd file that bdos can store, if its line numbers are distinct (§2.4 has the exception).
*   **Depends on**: `T1`
*   **Complexity**: `High` — every function that walks the lines changes, and a mistake loses the user's text without a message.
*   **Pointers**: `src/bdos/texted.b`, `src/tests/e2e_areas.py`, `src/tests/e2e_bcc_corpus_lib.py`, `src/tests/test_module_uses_scan.py`
*   **Definition of Done**:
    *   Memory, references, line storage and the shorter search work as in §2.4.
    *   Commands, messages and the file format are unchanged, apart from the new message in §3.1.
    *   A text over 32,640 bytes is not saved: the message appears, no file is created and the buffer is kept. A text of exactly 32,640 bytes is saved.
    *   When the banks are full, TextEd prints `Error. Out of memory.` and keeps the lines it has, as today.
    *   TextEd restores the mapping it found before it ends.
    *   No access goes through an empty reference (see the traps in §2.4). All commands work on an empty buffer.
    *   `TEXTED.PRG` has at most 79 sectors, and no golden changes.
*   **Tests expected** (new e2e module `test_e2e_texted_banks`, registered in `e2e_areas.py`):
    *   A file of 255 sectors with 380 lines of 80 characters loads completely and is saved again byte for byte. The lines differ, so a mixed-up bank would show. The text is exactly 32,640 bytes with the final zero, the largest size that may be saved.
    *   With that file loaded, lines are deleted, replaced and inserted in more than one bank. The printed result is right.
    *   Typing on until the banks are full gives the out-of-memory message with more than 37,900 characters of text in the buffer. The editor goes on working. In the prototype this session took about 20 seconds.
    *   One byte more than that, `s` prints the new message and creates no file. After deleting lines, `s` works.
    *   On an empty buffer, `p`, `d`, `m` and `s` do not disturb a later insert.
    *   Own modules: `test_e2e_texted_banks`, `test_e2e_texted`, `test_e2e_texted_commands`, `test_e2e_texted_disc_full`, `test_e2e_texted_flows`, `test_areas`, `test_module_uses_scan`, `test_source_line_rules`, `test_bdos_corpus_textlines`. Also these four, because they compile or link TextEd on the BC64: `test_e2e_bcc64_bcc_corpus_texted`, `test_e2e_bcc64_bcc2_corpus_texted`, `test_e2e_bcc64_bcc3_corpus_texted`, `test_e2e_bcc64_bcc3_link_4`. The quick tier leaves out the first three.
*   **Tests to modify**:
    *   `src/tests/e2e_bcc_corpus_lib.py` :: the constant `HEADERS` — add `bank.h`. The helper gives the compiler exactly these headers, and TextEd now includes `bank.b` (Decision 4). Without it `bc --tok texted.b` fails
    *   `src/tests/test_module_uses_scan.py` :: the constant `ALLOWED` — one entry for `bank.h` in `e2e_bcc_corpus_lib`, with the same reason as `random.h`. The BLINK link modules import that helper but do not use the header (Decision 4)
    *   `src/tests/e2e_areas.py` :: the `MODULE_AREA` and `MODULE_USES` entries of `test_e2e_texted_banks` — a new module must be registered (F5). Add entries only

### T3 — Documentation, decision and sizes

*   **Goal**: A programmer can use data banks from the docs alone, and the size change is on record.
*   **Amended in**: `A1`
*   **Depends on**: `T1`, `T2`
*   **Complexity**: `Medium`
*   **Pointers**: `docs/05-bdos.md`, `docs/03-compiler.md`, `docs/06-bcc64.md`, `docs/analysis/01-machine.md`, `docs/analysis/08-roadmap.md`, `docs/specs/memory/design-decisions.md`, `CLAUDE.md`, `src/bdos/CLAUDE.md`, `src/bc/code_size.csv`, `docs/specs/plans/308-Bc128-Data-Banks-For-Programs.sizes.md`
*   **Definition of Done**:
    *   `docs/05-bdos.md` has a section on data banks: the three functions, all rules for the programmer from §2.4, what happens to a mapping when a program ends or fails, and a short example with a bdos read. It says plainly that the library checks nothing, that a wrong slot or bank has an undefined result, and that a program loaded from disc removes its own running code if it maps slot 1. The library, module and disc tables include the new files.
    *   The TextEd entry gives the new limits: 48 KB of lines, 32,640 bytes per file, and space lost to edits comes back after saving and loading.
    *   `docs/05-bdos.md` has a **memory map of TextEd**, as its own subsection next to "TextEd file format" (owner, A1). TextEd has no doc file of its own, and none is created. It has two tables:
        *   **Address ranges of the running program**: image and runtime, B stack, the window `0x8000–0xbfff`, the heap in bank 3 with what it holds, and the common area with the CPU stack. Each row names its bank and says whether the range changes with the mapping. Only the window does.
        *   **Banks 4, 5 and 6**: the order in which they fill, the fields of a line record with their sizes, how a reference selects the bank and the offset, the empty reference, and the list of free places.
        *   Addresses and field sizes come from the program as built in T2 (its link map and `texted.b`), not from this plan or the prototype.
    *   Other places that list the libraries, the headers on the discs or TextEd's `#define` use are brought up to date. Positions, lengths and sizes come from the build.
    *   A new decision, `D26`, records that the library only swaps and leaves the rules to the programmer (owner), what slot 1 is for, TextEd's references and the rejected alternatives, including the checks.
    *   The roadmap marks step 2.4 as done. Row 2.5 says that the RAM disc and programs share banks 4–6 and that #309 must settle it. No GitHub issue is edited.
    *   `scripts/code_size.py --record` has run once after a clean build. The sizes file compares TextEd with `origin/master` (9,215 B). It also explains the other new rows: #307 changed every program and recorded nothing.
    *   New text says bc128.
*   **Tests expected**: none. No test reads docs or pins a size.
*   **Tests to modify**: `None`

---

## 5. Verification

*   **Build**: from `src/`: `./buildos && ./buildtools && ./buildapps && ./makedisc`, then `./makesrcdisc`. Never run two builds at once in this worktree. Then `python3 scripts/check_memory_map.py`.
*   **Observable behaviour**: load a 255-sector text in TextEd on bc128. All lines arrive, `s` writes an identical file, and the next program finds the mapping `0123`.
*   **Impacted test scope**:
    *   (a) `src/buildos` and `src/tests/e2e_areas.py` are global paths, so the selection takes every e2e module. The other pointers alone select 64 modules, mostly TextEd, the discs and the BC64 compiler.
    *   (b) Each task's own modules are listed in its `Tests expected`. Run unit modules with `python3 -m unittest` in their suite directory, and e2e modules with `run_tests.py --group e2e --no-build --module NAME`.
    *   (c) One impacted run for the delivery: `scripts/verify.sh` (unit, then `--changed origin/master --tier quick`). Use `--step-timeout 50`, because `e2e_areas.py` changes. The quick tier took about 2 minutes with the prototype. No full run and no full-tier run.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts (routes, payload type ids, DTO fields, identifier types) verified from producer/contract source — not story text | N/A | Internal |
| Evidence sources are reproducible (exact repo file path/symbol) | N/A | Internal |
| Identifier directionality / ordering / freshness **meaning** evidenced separately from field shape, or moved to an Open Question | N/A | Internal |
| Every `Assumption` is linked to an Open Question (§3.2) | N/A | Unattended run: the assumptions are conservative and carry their reasons in §3 |
| No unresolved Open Questions (for `FINAL`) | Yes | |
| Each Decision states a single committed approach | Yes | Decisions 2 and 3 replaced by A1 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | They run in sequence. T1 and T3 checked again for A1 |
| Required infra reflected: toggle-gated where the story carries a toggle key; new Service Bus subscription/queue ⇒ a task updates `infrastructure.bicep` | N/A | |
| Existing tests covering behaviour this story changes were searched for; every one that must change is listed in a task's `Tests to modify` with an AC/decision reason (or `None` is justified) | Yes | Found by running the unit suites and the quick tier on the prototype, plus the slow TextEd modules |

**Self-review note**: The mapping rules, the bdos paths and TextEd were prototyped, so the figures are measured, except the file overhead per line, which is worked out from the format. The size check when saving is the one part that was not prototyped; it closes a silent loss of text that the bigger buffer makes possible. Take most care in T2 with empty references and with addresses that become wrong after a bank switch. The slow modules other than TextEd's were not run on the prototype; the story does not change what they compile.

**A1**: No part of the plan relies on a refusal any more. T2 never used one: its out-of-memory and file size messages come from TextEd's own code. TextEd's image ends near `0x6640`, so about 6 KB remain for its B stack below the window.

**A2**: The claim that every storable file fits was too broad, and now holds for distinct line numbers. The bound was worked out again: at most about 34,000 of 49,152 bytes, including the space left at bank ends. The behaviour in the exception is already in T2's Definition of Done, so no task is amended and no code changes.

---

## 7. Amendment Log

| Rev | Date (UTC) | Requested by | Request (summary) | Decision | Plan changes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | 2026-12-31 | Owner | Owner decision: the library only swaps banks, with no checks and no refusal codes. The rules are the programmer's responsibility | Accepted as decided. F2 asks for rules, and documentation meets it, so no AC is dropped | Decisions 2 and 3 replaced. F2, §1.1, §2.1, §2.4, §3.1 and §6 updated: the refusal cases, the stack head table, `BANK_OK` and `BANK_REFUSED` removed, the rules for the programmer listed. T1 and T3 amended |
| A1 | 2026-12-31 | Owner | Consequence: slot 1 is no longer refused for programs loaded from disc | Accepted. Every program loads at `0x4000`, so the warning belongs in the docs | §1: the deviation removed, the slot 1 warning kept for the pull request. T3: the docs must state it |
| A1 | 2026-12-31 | Owner | Consequence: T1's code and tests exist with checks, and T2 and T3 must not rely on a refusal | Accepted. The files in the worktree have the checks. T2 relies on no refusal, so it does not change | T1: remaining work, Definition of Done and tests rewritten. T3: docs and `D26` content |
| A1 | 2026-12-31 | Owner | Owner request: TextEd's documentation gets its new memory map, including the banks | Accepted. The story changes TextEd's memory layout, and the docs have no map of it. TextEd's documentation is its part of `docs/05-bdos.md` | F6 names the map. T3: a Definition of Done item with the address ranges and the content of banks 4–6 |
| A2 | 2026-12-31 | Verifier | Wrong fact: not every TextEd file that bdos can store fits. 6,400 lines `1 xx` need 51,200 bytes in the banks | Accepted. `insertLineBuf` keeps lines that repeat the first line's number, and the format does not forbid them. No AC is affected | §1.1, §2.4 and the goal of T2 limited to distinct line numbers, with the exception described. §6: note added. Wording only: no task is to be implemented again, so T2 is not marked as amended |
