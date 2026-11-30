# Shared B Modules RDR PRE BOFW Plan

**Plan Status**: `FINAL`

**Story Type**: `Internal`

**Plan Revision**: `A2`

> This plan captures **what** to build and **why**. It does not contain implementation code.
> It replaces the `DRAFT - BLOCKED` version of 2026-11-24. That version was blocked on phase 1
> (#113–#117), which is now merged into `master` and into this branch (95ebb95).

---

## 1. Problem Statement

* **Context.** Issue #118 is roadmap step 36, the first step of phase 2 in
  `docs/analysis/08-self-hosted-roadmap.md` (the assembler on the BC64). Phase 1 is done:
  * BOF v1 is frozen as decision G15 (#113);
  * `bc81asmc` has `#include`/`#define`/`#link` (A13, #114), and it has `--obj`/`--dump` (A14, #115);
  * `runtime.basm` exists (C11, #116), and so does `blink.py` (G17, #117).

  The host has a reference object writer (`src/bof.py` `BofWriter`) and a reader (`read_records`, `dump`).
  Nothing runs on the BC64 yet that reads source files with line numbers, expands includes and defines,
  or writes a `.o`.
* **Goal.** Write three B include libraries once, under `src/bdos/`, so that BASM (#119), and later the
  compiler passes and BLINK, share them:
  * **RDR** reads texted-format files, and also plain-line files, record by record with line numbers.
    It keeps an include stack of at most 3 levels.
  * **PRE** handles `#include`, `#define` (whole identifiers outside strings), `#link`, `#code`,
    `#heap` and `#codelimit`.
  * **BOFW** writes BOF v1 records through the one write handle by the G15 writing rules. Given the
    same sequence of calls, it writes the same bytes as `bof.BofWriter`.
* **In scope.**
  * The three libraries and their headers.
  * An e2e test program on the BC64 that exercises all three.
  * A code-size measurement per module, recorded in `code_size.csv`.
  * Documentation.
* **Out of scope.**
  * BASM itself: the operand parser, the encoder, the label table and the skipping of prototype lines
    in headers (#119).
  * `.o` modules of these libraries (phase 3, needs BLINK).
  * Any change to BOF v1, `bof.py`, `bc81asmc` or `bc.py`.
  * Deduplicating `EXTRN` names (the tool's symbol table, #119).

### 1.1 Acceptance criteria (from the issue, verbatim)

- AC-1: An e2e test program on the BC64 exercises each module: reads a texted file and a plain file,
  expands includes and defines, writes a `.o` that `bc81asmc --dump` reads back as expected.
- AC-2: Code size of each module recorded.
- AC-3: Documented in `docs/05-bdos.md` (or a new tools page).

The issue body adds these facts, all closed from its text:
- RDR accepts plain lines that end in `0x0a`, `0x0d` or `0x13`.
- The include stack has at most 3 levels, the main file counted (3 read handles).
- PRE looks an `#include` up on the main file's drive, then on A.
- PRE follows the #19 whole-identifier rule.
- BOFW writes through the one write handle, with the deterministic flush rules and fix lists.
- The modules are written as B sources included by each tool.

### 1.2 Technical Summary

* **Touched projects.**
  * New: `src/bdos/rdr.b|h`, `src/bdos/pre.b|h`, `src/bdos/bofw.b|h`.
  * A new e2e module, with its B test program and fixtures under the e2e testdata folder.
  * `src/tests/e2e_areas.py`, `scripts/code_size.py` and `src/bc/code_size.csv`.
  * Docs: `docs/05-bdos.md`, `src/bdos/CLAUDE.md` and the design decisions.
* **New patterns.**
  * B has no globals, so each module keeps its state in a caller-provided context block. Its size is
    a `#define` in the module's header.
  * The modules print their own diagnostics, in the form `FILE.EXT:line: error: text`.
  * Each module selects its own drive silently around its bdio calls.
* **Infrastructure changes.** None. No disc layout or memory map change, and nothing goes onto `os.bdd`
  or `utils.bdd`.
* **End-state observable behaviour.**
  * A BC64 program reads a texted main file. That file includes a plain file, which in turn includes a
    file found only on drive A.
  * The program prints every expanded line with its file and line number, and turns the directive
    events into BOFW records.
  * The program writes `TEST.O`. Its bytes up to `END` equal what `bof.BofWriter` writes for the same
    calls, the rest of the file is zero padding, and `bc81asmc --dump` reads the file as written (A1: readers ignore bytes after `END`).

---

## 2. Architecture & Design

### 2.1 Architecture Overview

```
 MAIN.EXT (texted or plain, drive d) ──► RDR  ctx: 3 levels × {handle, drive, catalog name,
                                         │      line number, kind texted|plain, read state}
                                         │  one line + its number + its file
                                         ▼
                                        PRE  ctx: define table (caller memory), expanded-line buffer
                                         │  #include → RDR push (drive d, then A)
                                         │  #define  → table (warning on a different redefinition)
                                         │  #link / #code / #heap / #codelimit → event to the tool
                                         │  other lines → whole-identifier replacement outside strings
                                         ▼
                              tool (BASM in #119; the e2e test program here)
                                         │  records
                                         ▼
                                        BOFW ctx: open CODE record (≤ 255 B) + its fix lists
                                         └──► NAME.O through the one buffered write handle
                                              (sector padded with zeros after END, as every bdos file)
```

Each module is a B include library, like `bdosargs.b`. `X.b` starts with `#include X.h`, and the header
holds every `#define` and the prototypes (#114 rule, enforced by `src/tests/test_bdos_headers.py`).
Since #16 (C9), dead-code elimination keeps only the functions a program calls.

### 2.2 External Contracts & Evidence

N/A: this is an Internal story. These are the internal contracts it builds on, each verified on this branch:

| Contract | Source | Status |
|---|---|---|
| BOF v1 layout and writing rules: record kinds, flush points, fix order, the `ee` numbering, 255-byte record split | `docs/specs/memory/design-decisions.md` G15; A14 adds that `de`/`ad`/`ab` flush the open CODE record | Verified |
| Reference writer: `BofWriter(module)` with `extrn`, `need`, `addr`, `sectstat`, `sectabs`, `globl`, `label`, `abs_symbol`, `code(data, fixes)`, `flush`, `end`, `getvalue` | `src/bof.py` | Verified |
| `read_records` rejects any byte after `END` ("data after END record") today; the owner decided on 2026-11-30 that readers ignore bytes after `END` (A1, T7). `bc81asmc --dump FILE` prints one line per record and exits 1 on a `BofError`; `blink.py` reads objects through `read_records` | `src/bof.py`, `src/bc81asmc/bc81asmc.py` `dump_object`, `src/blink.py` | Verified |
| TextEd record format: `<decimal number> <text>` + `0x13`, then one `0x00`, zero padded to whole sectors. `readLines` skips a record with no valid number or no text | `docs/05-bdos.md` "TextEd file format" (D6), `src/ftool_text.py` | Verified |
| 3 read handles, 1 write handle, a 128-byte buffer each at `0x5d00–0x5eff`. Buffered read returns `1..n` bytes, `0` at end of file; reads take 1..128 bytes, writes any length | `src/bdos/bdioh.h`, `docs/05-bdos.md` "Buffered I/O" | Verified |
| A file descriptor holds no drive; the FDD drive is global. `bdio_setdrive(d, TRUE)` (silent) switches the drive without re-reading the catalog. `bdio_fcat_read` (non-silent switch) resets `BDIO_VAR_FCAT_GAPEND` to the disc end. `bdio_fbinopenr` finds the file by scanning the catalog sectors on disc. `cp.b` selects the drive silently before every read and write | `src/bdos/bdio.b` (`bdio_setdrive`, `bdio_fcat_read`, `bdio_ffindfile`), `src/bdos/bdioh.h` field list, `src/bdos/cp.b` | Verified |
| #19 define rule: name = first token, value = rest of line (trimmed); whole identifier tokens only, a token starting with a digit is skipped whole, a value is not rescanned; string literals, `'c'` char literals and `//` comments left alone; a redefinition with a different value warns; a malformed `#define` is an error | `src/bc/bc.py` `parse_define`, `substitute_tokens`, `apply_defines`, `preprocess` | Verified |
| `#code`/`#heap`/`#codelimit` values are read as hex (`int(x, 16)`, with or without `0x`); `#link NAME` takes one identifier | `src/bc/bc.py` `preprocess` | Verified |
| `ADDR` kinds: `#code` = 0, `#heap` = 1, `#codelimit` = 2 | `src/bof.py` `ADDR_*`, G15 | Verified |
| e2e plumbing: `bc.py --btap` → `bc81asmc.py --btap` → `ftool.py btap2bin` → `h.disc_put` → `h.run_session`; `ftool_text.import_text(disc, host, NAME)`; `h.read_file(image, name)`; `h.check_golden`, `h.assert_markers` | `src/tests/test_e2e_bdio_buffered.py`, `src/tests/e2e_harness.py`, `src/ftool_text.py` | Verified |
| A new e2e module must be added to `MODULE_AREA` (a unit test fails otherwise); `src/bdos/*.b|h` changes trigger every area | `src/tests/e2e_areas.py`, `src/tests/test_areas.py`, `test_bdos_headers.py` | Verified |
| `code_size.py`: a program is a `.b` with `main` directly in `src/bdos/` or `src/bc/code/`; the CSV is append-only (`date,program,start,bytes,basm_sha`); `--root`/`--csv` for tests | `scripts/code_size.py`, `scripts/tests/test_code_size.py` | Verified |
| Function/define names: no existing `rdr_`, `pre_`, `bofw_`, `RDR_`, `PRE_`, `BOFW_` anywhere in `src/bdos`, `src/bc` or `runtime.basm` | grep on this branch | Verified |

### 2.3 Affected Areas (pointers)

- New libraries: `src/bdos/rdr.h`, `src/bdos/rdr.b`, `src/bdos/pre.h`, `src/bdos/pre.b`,
  `src/bdos/bofw.h` and `src/bdos/bofw.b`.
- Helpers to reuse:
  - `bdio_fnormalize` (`bdostools.b`);
  - `getdrive`, `argfile` and `changeDriveIfNeeded` (`bdosargs.b`);
  - `strncmp`, `strcpy` and `upchar` (`strings.b`);
  - `memcpy`, `mzero` and `parsedecw` (`std.b`);
  - `puts` and `putdecw` (`stdio.b`).
- e2e:
  - a new module, `src/tests/test_e2e_shared_modules.py` (area `bdos`), registered in `src/tests/e2e_areas.py`;
  - its B program(s) and input fixtures in the e2e testdata folder (`h.GOLDEN_DIR`, like `bdio_buffered_prog.b`);
  - the model to follow is `src/tests/test_e2e_bdio_buffered.py`.
- Code size: `scripts/code_size.py` (+ `scripts/tests/test_code_size.py`), and `src/bc/code_size.csv` via
  `--record`.
- Docs:
  - `docs/05-bdos.md`: a new section, "Shared tool modules (RDR, PRE, BOFW)";
  - `src/bdos/CLAUDE.md`: the libraries list;
  - `docs/specs/memory/design-decisions.md`: the next free bdos decision id, D13. Check `origin/master`
    right before the PR, because parallel stories take ids;
  - `docs/analysis/07-self-hosted-compiler.md`: only if a measured size contradicts its estimates
    ("reader 200 / PRE 150 / object writer 150 lines").

### 2.4 Key Behaviour

**Common to all three modules**
- **State.** Each module keeps all its state in a context block that the caller provides (fixed
  memory or `malloc`). Its size is `RDR_CTX_LEN`, `PRE_CTX_LEN` or `BOFW_CTX_LEN` in the header. A module
  must not use any fixed address of its own, and must not add anything to `bdosh.b` or `std.b` (D7).
- **Diagnostics.** A module prints its own diagnostics, one line each:
  `NAME.EXT:<decimal line>: error: <text>`, or `warning:` in place of `error:`. `NAME.EXT` is the file
  that holds the line. A failing call returns a documented error result, and the caller stops.
- **Drives.** A module selects its file's drive **silently** (`bdio_setdrive(d, TRUE)`) before every
  bdio call it makes on that file. Before returning, it reselects the drive that was active on entry.
  This lets read handles on A and B and the write handle work together. It never re-reads the catalog
  while a write handle is open, so `BDIO_VAR_FCAT_GAPEND` stays valid. Opening the output file
  (`fcreate` + `fbinopenw`) is BOFW's job, and it follows the `cp.b` pattern.

**RDR**
- **Open.** It opens the main file read-only in buffered mode on a drive the caller names.
- **Next line.** Each call returns the next line as a NUL-terminated text, with its line number and the
  catalog name of the file it came from. At the end of the whole stack it reports end of input.
- **File kind.** RDR decides per file, from the start of its first line:
  - it is **texted** when the first line begins with 1–5 decimal digits and a space, and ends in `0x13`;
  - otherwise it is **plain**.
- **Texted files.**
  - The line number is the record's number. The text is what follows the space.
  - A record with no valid number, or no text, is skipped, as TextEd's `readLines` skips it (D6).
- **Plain files.**
  - A line ends at `0x0a`, `0x0d` or `0x13`. A `0x0d` directly followed by `0x0a` is one line end.
  - Line numbers count 1, 2, 3 …
  - A last line with no line end still counts.
- **End of a file.** For both kinds, a `0x00` byte or the end of the file ends it, so the zero padding
  of the last sector is never read as text.
- **Line length.**
  - At most 80 characters (`RDR_MAXLINE`, the TextEd limit), excluding the number and the line end.
  - A longer line is an error naming the file and line. It is never cut silently, because cutting would
    change the meaning of an assembly line.
- **Include stack.**
  - Push (called by PRE) opens a file on a given drive as the next level.
  - At the end of an included file, RDR closes it and pops back to the line after the `#include`.
  - The main file counts as level 1, so 3 levels need 3 read handles.
  - A 4th level is an error. A file that can't be opened is an error. Both name the including file and
    line.
- **Close.** Closing releases every handle still open, including after an error.

**PRE**
- **Directives.** A line is a directive when its first non-blank text is `#` followed by one of the
  words below, then a blank or the end of the line. Any other line is passed on as it is, including a
  line with an unknown `#word`, which the tool decides about. Line numbers never change, because each
  line carries its own.
  - `#include NAME`:
    - converts `name.ext` with `bdio_fnormalize`;
    - with an explicit `A:`/`B:` prefix, it uses only that drive (Assumption A-3);
    - otherwise it tries the main file's drive, then drive A, and the first one where the file exists
      wins;
    - it pushes the file into RDR. Not found on either drive is an error naming the including file and
      line.
  - `#define NAME value`:
    - follows the #19 rule. A missing value, or a name that is not an identifier, is an error;
    - redefining a name with a different value prints a warning, and the new value wins;
    - the table lives in caller memory with a capacity the caller gives. A full table is an error;
    - the line itself produces no output line.
  - `#link NAME`, `#code X`, `#heap X`, `#codelimit X`: handed to the tool as **events**, each carrying
    its kind, and the name or the 16-bit value.
    - `#link` takes exactly one identifier.
    - The three address values are read as hex, with or without `0x` (as in `bc.py`). They are not
      define-expanded.
    - A malformed event line is an error.
- **Other lines: whole-identifier replacement.**
  - Identifier = a letter or `_`, then letters, digits and `_`. A token that starts with a digit is
    skipped whole, so `0x13` is never touched.
  - A replacement value is not rescanned.
  - No replacement inside `"…"` strings, inside `'c'` char literals, or after `//`.
  - There is no exception for an `asm` string (Decision D-4).
  - An expanded line longer than `PRE_MAXLINE` is an error naming the file and line.
- **Prototype lines** of a `.h` file are passed on like any line. Skipping them is BASM's job (#119).

**BOFW**
- **API.** It mirrors `bof.BofWriter` one call per record kind:
  - open (output catalog name, drive, module name; writes the `b0` header);
  - `extrn`, `need`, `addr`, `sectstat`, `sectabs`, `globl`, `label`, `abs`;
  - `code` (a unit of bytes with its fix entries);
  - `end`, which writes `ed 00`, flushes, and closes the file.
- **`extrn`** writes an `ee` record every time it is called, and returns the next symbol number
  (0, 1, 2 …). BOFW keeps no name table, so the caller calls it once per name (Decision D-5).
- **Writing rules** (G15 + A14), so that the bytes are identical to `BofWriter`:
  - every non-CODE record first flushes the open CODE record;
  - a code unit that doesn't fit in the open record (more than 255 bytes in total) flushes it first;
  - a unit of 1–255 bytes is never split. A longer unit is an error (Assumption A-4);
  - a flush writes the `c0` record, then the fix records in tag order `f1 f2 f8 f9 fa fb`, offsets
    ascending, empty lists not written. A list over 255 bytes continues in another record with the same
    tag: 255 offsets per `f1`/`f2` record, 85 entries per `f8`–`fb` record;
  - fix offsets are relative to the unit as given and become relative to the CODE record. `f1`/`f2`
    entries are only the offset. `f8`–`fb` entries are the offset + the 16-bit target, big-endian.
- **Output.** It writes through the buffered write handle. The file on the disc is whole sectors, so it
  is followed by zero padding after `END`.
  - The host reader stops at `END` and ignores what follows (Decision D-6, amended in A1), so
    `--dump` and `blink.py` read a BC64 `.o` as written. The e2e test still checks the padding is zero.
  - A write that returns short (`disc full`, `0xf3`) is an error.

---

## 3. Key Decisions & Assumptions

### 3.1 Decision Lock

- D-1: The modules are B include libraries `rdr.b`, `pre.b` and `bofw.b`, each with its header (from
  the issue). They are not `.o` modules, because BLINK on the BC64 is phase 3.
- D-2: State lives in caller-provided context blocks, with their sizes in the headers. There are no
  fixed addresses inside the modules, and nothing is added to `bdosh.b` or `std.b` (D7, owner rule from
  #2).
- D-3: Modules print their own `FILE.EXT:line: error|warning: text` lines. The format mirrors
  `bc81asmc`'s `file:line:` diagnostics, with decimal line numbers as TextEd shows them.
- D-4: PRE replaces defines outside strings, char literals and `//` comments, with **no** `asm`-string
  exception. The issue says "outside strings", and B 1.4 drops `asm "…"` text in favour of raw `asm`
  (doc 07). PRE does not strip `//` or `;` comments; the tool does.
- D-5: BOFW numbers `EXTRN` records in call order and keeps no name table. The tool's symbol table
  (#119) dedupes names. This keeps BOFW small, and it matches `BofWriter` byte for byte when each name
  is declared once.
- D-6 (amended in A1, owner: "ignore bytes after the end"): a BOF reader stops at the `END` record and
  ignores every byte after it. `bof.read_records` changes (T7), so `bc81asmc --dump` and `blink.py` read a
  sector-padded BC64 `.o` as it is. This changes no record layout, so the version stays `01`; G15 gets the
  reader rule. Writers still write nothing after `END` (`BofWriter` is unchanged).
- D-7: The AC-1 oracle for BOFW is the host `bof.BofWriter`, driven by the same call sequence in the
  test. The BC64 file's bytes up to `END` must equal its bytes, and `bc81asmc --dump` of both must give the
  same text. The oracle is independent of the BC64 output, so the golden is not just the output read
  back.
- D-8: The code size of each module is measured by `scripts/code_size.py`, so the measurement is
  repeatable (T5).
  - Each module gets one CSV row, with the id `module/rdr`, `module/pre` or `module/bofw`.
  - `bytes` = the size of a probe program that calls every function in the module's header, minus the
    same probe with no calls. DCE (C9) makes that difference the module's own code.
  - Metrics only. CI never fails on it (owner rule, #15).
- D-9: The e2e module is in area `bdos`. Its AC-1 test is added to the happy tier only if it runs in
  ≤ 30 s locally. Otherwise it stays in the full tier, and the PR says so.

**Assumptions** (conservative readings of the AC; each is recorded here and flagged in the PR, and none
blocks correctness):
- A-1: RDR decides texted versus plain once per file, from its first line (see §2.4). A plain file
  whose first line looks like a texted record (`10 x` + `0x13`) is read as texted. That is documented
  as a limitation.
- A-2: In a plain file, `0x0d 0x0a` is one line end. Otherwise CRLF host files would gain a blank line
  after every line and count double line numbers.
- A-3: An explicit `A:`/`B:` prefix on `#include` uses only that drive. The issue's lookup order
  applies to a bare name.
- A-4: A BOFW code unit is at most 255 bytes. Source lines are at most 80 characters, so no line of
  `.db`/`.mv` can produce more. `BofWriter`'s split of longer units isn't needed on the BC64.
- A-5: Lines longer than 80 characters are an error, not truncated (see §2.4).
- A-6: The include stack has at most 3 levels, as the issue says. Today's host B sources nest deeper
  (program → `bdosh.b` → `bdosh.h` → `bdioh.b` → …). That is a concern for the B compiler passes
  (phase 4), not for BASM's `.h` includes, and it is noted in the docs.

### 3.2 Open Questions

None. The four questions of the blocked version are closed:
- OQ-1 is closed by G15;
- OQ-2 is closed by A14 `--dump`;
- OQ-3 is closed by D-4 and §2.4. On the host the assembler expands names only in operands (A13); on
  the BC64, PRE does textual replacement outside strings, and numeric operands come out the same;
- OQ-4 is moot, because all three modules are delivered.

---

## 4. Task Breakdown

Build-using tasks must not run at the same time in this worktree, because builds rewrite `os.bdd` and the
intermediates. That is why T2–T5 are chained even where the code is independent.

### T1 — RDR: texted and plain line reader with a 3-level include stack
- Depends on: —
- Complexity: Medium
- Files:
  - new: `src/bdos/rdr.h`, `src/bdos/rdr.b`;
  - new: `src/tests/test_e2e_shared_modules.py`, registered in `e2e_areas.py` `MODULE_AREA` as `bdos`;
  - new: a B test program and fixtures in the e2e testdata folder.
- DoD:
  - every RDR behaviour in §2.4 works on the emulator:
    - texted and plain files, with every plain line end and CRLF;
    - correct line numbers, skipped texted records, no read of the padding;
    - a push to 3 levels and the pop back to the line after the push;
    - a 4th level, a missing file and an over-long line each give the `FILE.EXT:line: error:` line;
  - reading works with the main file on B and an included file on A;
  - `rdr.b`'s first line is `#include rdr.h`, and every `#define` is in the header;
  - the headers' tests pass.
- Tests:
  - one e2e session that reads the fixtures and prints `file:line:text` for each line, checked with
    explicit markers and a golden;
  - error cases in the same session where possible;
  - tens of seconds in total;
  - put texted inputs on the disc with `ftool_text.import_text`, and plain ones with `h.disc_put`
    (attributes R).
- Tests to modify: None

### T2 — PRE: directives, #include lookup, #define table and replacement
- Depends on: T1
- Complexity: High
- Files: new `src/bdos/pre.h` and `src/bdos/pre.b`; extend T1's test program/module (add tests, do not
  change T1's).
- DoD: every PRE behaviour in §2.4 works on the emulator:
  - `#include` lookup on the main drive then A, and with an explicit prefix;
  - the #19 rule cases from `bc.py` (whole identifiers, digit tokens, strings, char literals, `//`, no
    rescan), and a redefinition warning;
  - malformed `#define` and `#link`;
  - events for `#link`, `#code`, `#heap` and `#codelimit`, with their values;
  - a full define table, and an expanded line that is too long.
- Tests: e2e on the emulator, mirroring the `bc.py` define tests (`src/bc/tests`) where the rule is the
  same; one session where possible.
- Tests to modify: None

### T3 — BOFW: BOF v1 writer through the write handle
- Depends on: T2, T7 (T2 only serialises the shared build tree; T7 makes the reader accept the padding)
- Complexity: Medium
- Amended in: A1
- Files: new `src/bdos/bofw.h` and `src/bdos/bofw.b`; add a BOFW test to `test_e2e_shared_modules.py`.
- DoD:
  - a BC64 program writes a `.o` with every record kind (`b0 ee de ad 55 5a 91 c0 1a ab f1 f2 f8 f9 fa
    fb ed`);
  - it exercises each flush rule: a unit that doesn't fit, every non-CODE record after code, a CODE
    record reaching 255 bytes, and a fix list over 255 bytes continued in a second record;
  - the bytes up to `END` equal `bof.BofWriter` driven by the same calls in the test (D-7);
  - the padding after `END` is all zero, and `bc81asmc --dump` of the file exactly as read from the disc
    (padding included, not cut) exits 0 with the same text as the dump of the oracle;
  - a disc-full write is reported as an error.
- Tests: one e2e session, plus host-side comparison in the test.
- Tests to modify: None

### T4 — AC-1 combined e2e: texted + plain + includes + defines → `.o`
- Depends on: T3
- Complexity: Medium
- Amended in: A1
- Files: `test_e2e_shared_modules.py` (a new test) + its B program and fixtures; `e2e_areas.py` `HAPPY`
  (only per D-9).
- DoD: one BC64 program and one session do all of this:
  - PRE reads a texted main file on drive B. It includes a plain file, which includes a file that exists
    only on A;
  - define names are expanded, in both files;
  - the `#link`/`#code`/`#heap`/`#codelimit` events become `de`/`ad` records;
  - the expanded lines become `c0` code units (for example a `.db`-like line of the line's bytes), with
    at least one fix;
  - the program writes `TEST.O`;
  - on the host, `bc81asmc --dump` of `TEST.O` as read from the disc (padding included) matches the dump of the `BofWriter` oracle;
  - the printed lines match the expected expansion;
  - AC-1 is met.
- Tests: the e2e test above. Record its duration in the PR.
- Tests to modify: None

### T5 — Code size per module (AC-2)
- Depends on: T4
- Complexity: Medium
- Files: `scripts/code_size.py`, `scripts/tests/test_code_size.py` (new tests only), `src/bc/code_size.csv`
  (via `--record`).
- DoD:
  - `code_size.py` reports and records `module/rdr`, `module/pre` and `module/bofw` per D-8. Probes
    are generated in the temp copy, and nothing is written to the repo tree;
  - `--check` treats the rows like program rows;
  - a `--root` with no such modules skips them, so the existing tests and fixtures keep passing;
  - one CSV row per module is appended with `--record`, and no program rows change;
  - existing behaviour for programs is unchanged.
- Tests: unit tests in `scripts/tests/test_code_size.py` for module discovery, the difference rule, and
  skipping when a module is absent.
- Tests to modify: None

### T6 — Documentation (AC-3) and decision
- Depends on: T5
- Complexity: Low
- Amended in: A1
- Files: `docs/05-bdos.md`, `src/bdos/CLAUDE.md`, `docs/specs/memory/design-decisions.md`.
- DoD:
  - `docs/05-bdos.md` has a new section, "Shared tool modules (RDR, PRE, BOFW)", with:
    - purpose, include order and context sizes;
    - the API of each module, the file-kind rule and line ends, the include lookup and the depth limit;
    - the define rule, the events, and the diagnostics format;
    - the drive handling, and the BOFW rules (G15 by reference, not copied);
    - the zero padding after `END` (readers ignore it, A1), and that code size is recorded via `code_size.py` (no numbers copied
      into the doc);
  - `CLAUDE.md`'s libraries list names the three modules;
  - a new decision D13 (or the next free D id) records D-2–D-5 and A-1–A-6;
  - no other decision text is edited (T7 owns the G15 reader-rule line).
- Tests: none (docs). Never add tests that parse docs.
- Tests to modify: None

### T7 — BOF readers ignore bytes after `END` (owner, A1)
- Depends on: —
- Complexity: Low
- Amended in: A1
- Files: `src/bof.py` (`read_records`, its docstring and the module docstring); `src/tests/test_bof.py`;
  `docs/specs/memory/design-decisions.md` G15 (one reader-rule bullet, no version bump);
  `docs/02-assembler.md` "Object files (`--obj`)" (`--dump` accepts trailing bytes after `END`).
- DoD:
  - `read_records` returns the records up to and including `END` and ignores any bytes after it (zeros or
    not); everything else it rejects today it still rejects (missing `END`, truncated, unknown tag …);
  - `bc81asmc --dump` and `blink.py` therefore accept a file with bytes after `END`;
  - `BofWriter` is unchanged;
  - G15 and `docs/02-assembler.md` state the rule ("a reader stops at `END`; bdos files are whole sectors").
- Tests: unit (`src/tests/test_bof.py`): sector padding after `END` is ignored, non-zero bytes after `END`
  are ignored, `--dump` of a padded file prints the same as the unpadded one; a `blink.py` unit test that
  links a padded object.
- Tests to modify: `src/tests/test_bof.py :: ReaderErrorTests.test_data_after_end` — it asserts a byte
  after `END` is rejected; the owner's A1 rule makes it accepted and ignored (D-6 as amended). Replace it
  with the opposite expectation.

---

## 5. Verification

- During development and at wave barriers, run `python3 run_tests.py --group unit`, then
  `--group e2e --tier happy`, then `--group e2e --changed origin/master`. A `src/bdos` change triggers
  every area.
- Run the full `python3 run_tests.py < /dev/null` once, before the PR.
- `python3 scripts/code_size.py --check` passes after `--record`. Program rows are unchanged, because
  no existing program includes the new modules.
- AC-1: T4's test passes. In the run, `bc81asmc --dump` reads the BC64 `TEST.O` (padding included) and the
  output equals the oracle's dump.
- AC-2: three `module/*` rows in `code_size.csv`.
- AC-3: the `docs/05-bdos.md` section exists.

---

## 6. Fact-Integrity Checklist

| Check | Yes / No / N/A | Notes |
| :--- | :--- | :--- |
| External contracts verified | N/A | Internal; the internal contracts in §2.2 are all Verified |
| Evidence sources reproducible | Yes | file paths in §2.2 |
| Identifier meaning evidenced | Yes | G15/A14, `bof.py`, `bc.py` rules read on this branch |
| Every `Assumption` is linked to an Open Question (§3.2) | Yes | A-1–A-6 are conservative readings, recorded and flagged in the PR; none blocks correctness |
| No unresolved Open Questions (for `FINAL`) | Yes | OQ-1–OQ-4 closed (§3.2) |
| Each Decision states a single committed approach | Yes | D-1–D-9 |
| Tasks are independent, each with a Definition of Done and test expectations | Yes | T2–T6 are chained to serialise builds |
| Required infra reflected | N/A | none |

**Self-review note.**
- The blocked version's dependencies are all merged.
- The only frozen contract touched is BOF v1, and it is written exactly as G15 and `BofWriter` define it,
  with the host writer as an independent oracle.
- Two places could silently drift from the host and are pinned by decisions:
  - zero padding after `END` (D-6, amended in A1 by the owner: readers ignore bytes after `END`);
  - `EXTRN` dedup (D-5: left to the tool).
- `Tests to modify` is `None` everywhere. All work is new files, plus additive changes to
  `e2e_areas.py` and `code_size.py`. Their existing tests were checked: `test_areas` needs the new
  module registered (an addition), and `test_bdos_headers` needs `X.b` to start with `#include X.h`
  (followed).

---

## 7. Amendment Log

| Revision | Request | Decision | Plan changes |
| :--- | :--- | :--- | :--- |
| A1 | contradiction: D-6 kept the reader strict and cut the padding in the test; owner: "ignore bytes after the end" | accepted (owner decision) | D-6 rewritten; §2.2/§2.4/§5 updated; T3, T4, T6 amended (no cut, docs split) |
| A1 | test-conflict: `test_bof.py :: ReaderErrorTests.test_data_after_end` | accepted: the owner's rule deliberately changes what it asserts | listed in T7's Tests to modify |
| A1 | missing-task: change the reader and its docs | accepted | added T7 (Low); T3 depends on T7 |
| A2 | wrong-fact: the modules are not bdos (owner) | accepted (owner decision) | files moved from `src/bdos/` to `src/bcc64/` (owner chose the name: `src/bcc` is the compile script); docs moved to the new `docs/06-bcc64.md`; decision D13 became C12; done directly after the PR, not re-planned task by task |
| A2 | missing-task: a test area for the toolchain (owner) | accepted | new e2e area `bcc64` (`MODULE_AREA`, rules for `src/bcc64/*`, and `bdos.b`/`bdio.b`/`boot.basm` also trigger it); `src/tests/test_bcc64_headers.py` keeps the header rules for the moved files |
