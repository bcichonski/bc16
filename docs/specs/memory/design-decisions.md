# Design Decisions

Standing technical decisions for the BC64 project: the patterns a plan should follow
rather than re-argue. This file is the **memory bank** that `create-spec-plan` reads before
drafting. The project has no async messaging, so there is no `async-operations.md`; the
nearest thing, the contracts between components, is recorded here under **Global**.

**Scope.** Durable choices that cut across stories. Story-specific design belongs in the
plan; a record of what was built belongs in `docs/CHANGELOG.md`; detailed behaviour belongs
in the reference pages `docs/01-emulator.md` … `docs/05-bdos.md`.

Sections follow the components (Global, Emulator, Assembler, Compiler, bcOS, bdos), and so
does the changelog tag list in `docs/changelog-entry-template.md`. Each decision is stated
as a rule, with its purpose, rationale, usage and trade-offs.

---

## Global

### G1. bcOS system-call numbers are a stable ABI
- **Purpose:** programs call the OS without knowing where its routines are in the ROM.
- **Rationale:** a jump table (`os_metatab`, reached through `os_metacall` at `0x0008`) lets
  bcOS change internally without breaking the compiler runtime, bdos or apps. Calling fixed
  addresses was the alternative, and it would break on every ROM change.
- **Usage:**
  - `F` = function number, then `cal :os_metacall`;
  - never reorder or remove entries; add new ones at the end or in free slots;
  - retired routines point at `os12_comperror`;
  - slot `0x37` is reserved for bdos; `bcos.basm` asserts `os_bdiocall_slot = 0x007a`, and the
    metacall and metatab addresses (`os_metacall = 0x0008`, `os_metatab = 0x000c`).
- **Trade-offs:** about 10 extra instructions per call, and `F` must be loaded right before
  the `cal`.

### G2. The memory map is fixed; addresses are compile-time constants
- **Purpose:** every component knows where the others live without a loader or relocation.
- **Rationale:** relocatable executables and memory management are on the roadmap and need
  much more toolchain work. Fixed addresses keep the boot loader and shell tiny.
- **Legacy releases through `bc64-v2.0`** load bdos at `0x0f00` and programs at `0x6000`.
  Use those releases for their full maps and tools (D25).
- **Current bc128 map** ([D24](#d24-bdos-on-bc128-306), `src/bdos/bdioh.h`)
  - bank 0 at boot has bcOS at `0x0000`, the boot sector at `0x0e00` and the installer at `0x0f00`.
  - bank 7 in slot 0 has page 0 at `0x0000–0x027f` and the 12,233-byte kernel at `0x0280–0x3248`.
    The variable stack starts at `__end` (`0x3249`). The code limit is `0x3ad0`.
    The default used-sector map occupies `0x3ed0–0x3fcf` (D27) and the shell name buffer `0x3fd0–0x3fff`.
  - programs use `0x4000–0xf7ff` in slots 1–3. The heap stops before the common area.
  - bank 3 stays in slot 3. The CPU stack grows down from `0xf9ff` to `0xf800`.
    bdio variables, descriptors and fatal state start at `0xfa00`. The command line starts at `0xfa52`.
    Sector buffers start at `0xfa80` and `0xfb00`. Five file buffers fill `0xfb80–0xfdff`.
    The pending command uses `0xfe00–0xfe2c`. Common code has `0xfe40–0xfffe` and `KIL` stays at `0xffff`.

  Map constants live in `bdioh.h`, `boot.basm`, and each program's `#code`/`#heap`. A change
  to the map is a cross-cutting story: update all of them plus `docs/05-bdos.md`.
  The map is checked at build time: `boot.basm` asserts the boot sector size (`<= 0x0e80`), the
  compiler asserts every program's image ends below its `#heap` and `bdos.b` ends below `0x3ad0`
  (`#codelimit`), and bcOS asserts its contract addresses (`os_metacall`, `os_metatab`, `os_bdiocall_slot`,
  `os_vartab`) and `user_mem <= 0x0d80` in `bcos.basm` (#30, #8). The symbol maps of a build are
  checked against this table by `python3 scripts/check_memory_map.py` (its test builds fresh maps), #9.
- **Trade-offs:** one program at a time. Growth in bcOS or bdos forces coordinated address
  moves.

### G3. Only the ROM and the shipped disc are committed build outputs (superseded in part by G12; #92 supersedes the rest: they are not committed either)
- **Purpose:** the repo is always runnable (ROM image + `os.bdd`) without rebuilding.
- **Rationale:** the toolchain is Windows/Git-Bash flavoured, and the disc image is
  assembled by hand-maintained scripts.
- **Usage:** (history, replaced by #92: the ROM and `os.bdd` are no longer committed, see G12) after editing `.b`, `.basm` or `bcos.basm`, rebuild the ROM and `os.bdd` and commit
  them in the same change. The other generated files (`.genb`, `.basm` from `.b`, `.btap`,
  `.sector(s)`) used to be committed too; since #90 they are ignored (G12). Keep a rebuild that is
  only churn in a separate commit.
- **Trade-offs:** binary churn in history for the ROM and the disc.

### G4. Register convention: `csci` holds the value, `dsdi` the second operand or address, `A` the status
- **Purpose:** one calling convention shared by bcOS routines, the compiler runtime,
  compiled B code and the bdio API.
- **Rationale:** the bc8183 has few registers and only `csci`/`dsdi`/`af` work as 16-bit
  pairs. A fixed role for each keeps hand-written asm and generated code compatible.
- **Usage:**
  - expression results and function return values are in `csci`;
  - the right operand, or the memory address argument, is in `dsdi`;
  - 8-bit status and flags go in `A` (`0` = ok);
  - bdio: `A` = call, `CSCI` = param1, `DSDI` = param2;
  - routine headers document IN/OUT and which registers are clobbered ("rubbish").
- **Trade-offs:** values often have to be shuffled through push/pop; `F` can't hold data
  across instructions.

### G5. Relative offsets are sign-magnitude, not two's complement
- **Purpose:** one encoding for `jmr` (7-bit), `jrx`/`clr` (15-bit) and the register-relative
  forms.
- **Rationale:** a historical CPU design choice. The CPU, the assembler fix-ups and the tests
  all agree on it.
- **Usage:** bit 7 (or bit 15) is the sign and the rest is the magnitude. Any new relative
  instruction or tool must use the same encoding.
- **Trade-offs:** unusual. `-0` exists, and the range is ±127 / ±32767.

### G6. 16-bit values in memory are big-endian
- **Purpose:** one byte order everywhere.
- **Rationale:** it matches the instruction encoding (`hh ll` immediates) and keeps memory
  dumps readable.
- **Usage:** these are all high byte first:
  - `poke16`/`peek16`;
  - `.db :label`;
  - the `.btap` preamble address and length;
  - FDD DMA configuration;
  - bdio linear sector words (D27) and packed file parameters (`handle<<8|count`).
- **Trade-offs:** none significant; just never assume little-endian, as on x86 or Z80.

### G7. Errors are returned as status codes, never raised
- **Purpose:** predictable error handling in assembly and B, where there are no exceptions.
- **Rationale:** there are no interrupts or exception mechanism. A status byte is the
  cheapest signal.
- **Usage:**
  - `0x00` = ok;
  - error codes are grouped by high nibble: `0x0X` command errors, `0xcX` catalog,
    `0xeX` drive/file, `0xfX` system. `0xfb` is the bdio exec result `not a bc128 program` (D25).
    `0xfd` is the B division by zero fatal (C23).
  - bdio results: a value `< 0xe0` is a file handle, `>= 0xe0` is an error;
  - one value per meaning: a code never has two meanings. A retired value is never reused
    (`0xe5` is retired; drive not ready on open is `0xe1`, the owner's choice, #38);
  - FDD statuses (`0x10`, `0xe1`-`0xe3`) are a separate domain from bdio results and share values with them
    (FDD `0xe3` write failure, bdio `0xe3` reading not allowed): bdio maps an FDD failure to a bdio code of its
    own (a failed data-sector write is `0xf4`, #60) and never passes the raw status on as a bdio result; the raw
    sector calls `0x00`/`0x01` return zero for READY and the FDD status on failure (E17, D27);
  - bcOS: `error` prints and continues; `fatal` prints and halts;
  - B functions return a `result` byte that callers compare against named constants in
    `bdioh.b`;
  - a new or changed code goes into the existing ranges, gets a message in
    `bdio_printexecres`, and goes into the docs (`docs/05-bdos.md`); a code without a
    message prints `unknown error` with its code;
- **Trade-offs:** callers must check every result. Free values are kept free, not
  packed: a code's value is not renumbered to close a gap (e.g. close save error is `0xef`).

### G8. No interrupts: devices are polled through status ports
- **Purpose:** keep the machine, the emulator and the OS single-threaded and deterministic.
- **Rationale:** the CPU has no interrupt line by design ("no interrupts" in every
  generation).
- **Usage:**
  - send a command with `out`, then read the status with `in` and test bits (e.g. FDD
    `status & 0xe0`);
  - multi-byte device commands are command byte + parameter bytes;
  - DMA (FDD only) is the one way a device touches memory.
- **Trade-offs:** busy-waiting, and there are no timers or background I/O. Networking
  (roadmap) will need a polling design too.

### G9. Machine generations are frozen as releases, and each tool carries a dated version
- **Purpose:** a completed machine generation (BC16, BC32) stays runnable while the next one
  evolves.
- **Rationale:** each generation changes the CPU, memory size and OS together.
- **Usage:**
  - each generation is a tagged GitHub Release with a zip: `bc16-v1.0` (`bd2498a`), `bc32-v1.0`
    (`6304761`), `bc64-v*` for the current machine. The zips are built by `scripts/make_release.py`
    and the owner publishes them; there is no `release/` folder, and a published release is never edited;
  - the version strings carry a date: `bc … v1.3.1 (240927)`, `bc81asmc … v1.3 (240914)`,
    `bcOS 1.3.20261228`, boot loader `1.1.20261228`, CPU `version 1.2 (20240814)`;
  - bump them when the behaviour changes;
  - the README keeps a roadmap and notes per generation.
- **Trade-offs:** fixes are not backported; the legacy zips can't be rebuilt without the git history.

### G10. The toolchain is cross-hosted, pure Python, with `parsy` as the only dependency
- **Purpose:** anyone with Python can build and run the whole stack.
- **Rationale:** an assembler and compiler running on the BC64 itself is a later roadmap item
  (steps 8–9). Until then, the host tools must stay simple and portable.
- **Usage:**
  - no new third-party dependencies without a strong reason;
  - scripts and imports assume `src/` as the working directory;
  - keep the tools runnable on Linux as well as Git Bash (the `winpty` wrappers are a known
    wart).
- **Trade-offs:** slow emulation. Packaging is a root `pyproject.toml` (Python >= 3.10, `parsy`
  only) with the console commands `bc64`, `bc81asmc`, `bcc`, `ftool`; the flat-import tools stay in
  `src/`, only a launcher is packaged (editable install). Windows-only leftovers (`winpty`, still
  used by the bash scripts; `bcc` falls back to `python3`) need cleaning up.

### G11. One test runner; tests are silent and deterministic; known bugs are `expectedFailure` tests
- **Purpose:** one command gives one pass/fail signal for the whole stack, and known defects
  stay visible in the test suites until they are fixed.
- **Rationale:** the three suites use flat imports and need different working directories.
  `run_tests.py` at the repo root (standard library only) runs each suite as a subprocess in its
  own directory, so the suites never share module names or `sys.path`. A clean run should read
  as a result, not as log output, so a passing test prints nothing and does not depend on time,
  test order or files left in the tree. Every unit and e2e module passes when run alone (from its
  suite directory) and in any order; a module that needs `src/` on `sys.path` sets it up itself (#319).
- **Usage:**
  - `pip install -e .`, then `python3 run_tests.py` from the repo root runs every
    suite (CI checks CPython 3.14 before a test or code change lands);
  - a test module is silent on a passing run: turn debug output off in the module rather than
    filtering it. Temporary files come from `tempfile`;
  - a known bug whose correct behaviour is decided by its issue gets a test of the correct
    behaviour, marked `@unittest.expectedFailure`, with the issue number in a comment. When the
    fix lands, the test reports an unexpected success and the marker is removed;
  - a known bug whose behaviour is still undecided gets a test that pins today's behaviour and
    names the issue; that test changes when the issue decides;
  - a production defect found by a test is reported (issue or plan note) and is not fixed in a
    test-only change;
  - which tests run where (unit tests, happy-path and full e2e, areas) is G13.
- **Trade-offs:** an expected failure counts as a pass, so the marker must be removed when the
  fix lands or the signal goes stale. A pinned test can hold a bug in place until its issue
  decides.

---

### G17. The reference linker fixes the link rules that BLINK will copy
- **Purpose:** one set of link rules for the host linker `blink.py` (#117) and for BLINK on the BC64 (#126). `blink.py` links
  BOF v2 objects (G15) into a raw image, so real links prove the object format and the algorithm before BASM (phase 2) and
  BLINK (phase 3) copy them. The rules below are the contract: a change to one is a change to both, like G15.
- **Rationale:** the linker decides what the program image is, so what it keeps, where it places things and which checks stop a
  link must be fixed before a second implementation exists. Doing it on the host first, with unit tests, catches a wrong rule
  before BLINK copies it. The algorithm is in [07, "What the linker does"](../../07-toolchain-design.md#what-the-linker-does)
  and ["Linker algorithm (BLINK)"](../../07-toolchain-design.md#linker-algorithm-blink); the decisions that depart from
  it or fill a gap are below.
- **Addresses (#307).** Both linkers default to `#code 0x4000`. Higher addresses fail the link.
  Lower addresses are for system images such as the kernel at `0x0280`. ROM links use G18.
- **Usage:**
  - **command line:** `cd src && python3 blink.py NAME [--lib DIR] [--map FILE]`. `NAME` is a module name or a path, with or without `.o`; the
    main object is `NAME.o` (lower case). The output is `NAME.prg` beside the main object: a raw image loaded at `#code`;
  - **module list:** `RUNTIME` first, then `NAME`, then each `de` (NEED) name not yet listed, in discovery order. A module `M` is
    `m.o`, searched in the main object's folder, then in the library folder (`src/bc/`, where `./buildos` writes `runtime.o`,
    or `--lib DIR`). A missing module is an error naming the module that needs it;
  - **roots:** every `SECTABS` section, the entry (the first section of `RUNTIME`, `runtime_entry`) and the section that defines
    the global `F_main`. `F_main` is required. The roots are G15's plus `F_main`, because the entry does not call `F_main` until
    #121. Dead sections are dropped: a section no root reaches is not in the image, and an undefined symbol used only by dropped
    sections is not an error;
  - **placement:** the entry first, so it is at `#code`; then `F_main`'s section, so the entry, which falls through, reaches
    `main`; then the other kept `SECTSTAT` sections in module-list order and section order. A `SECTABS` section keeps its address
    and is not part of the appended image;
  - **linker symbols (#367).** `__end` follows the last root byte. `__heap` and `__stack` are defined
    only with their directives. All three names are reserved. G27 adds separate overlay areas,
    `.ovr` files, report lines and maps to the root layout and output below.
  - **checks, before any output:** the appended image over 32,640 bytes (255 sectors) is `program too big`; an end address that
    reaches `#heap`, `#codelimit` or `#stack` is an error. Relative jumps (`REL7`, `REL15`) that are out of range are errors naming the
    symbol (a local label as `MODULE label n`), found by the same pass 2 that builds the image;
  - **errors and output:** every error is printed on stderr as `blink: error: <message>`, and the exit status is `1`. A failed link
    creates no file and leaves an old `NAME.prg` as it was: the image is written through a temp file, only after every check
    passed. A successful link prints `blink: NAME -> NAME.prg, N bytes, K sections kept, D dropped` and exits `0`;
  - **determinism:** the same objects give byte-identical output;
  - **map (#126):** `--map FILE` also writes the global symbols of the root in the `bc81asmc --map` text format: the first line
    `; bc81asmc map NAME.prg (linked by blink)`, then `; org 0xHHHH end 0xHHHH` (`#code` and `__end`), then one
    `0xHHHH label NAME` line per global symbol (`__end`, plus `__heap` and `__stack` when defined), sorted by address, then name. It is
    written only by a clean link, through a temp file, so an error creates no map and leaves an old one as it was.
    `scripts/check_memory_map.py` reads it; a linked `bdos.map` has no `sys_codeend`, so it is checked by `__end < 0x3ad0`.
- **Trade-offs:** requiring `F_main` also for an assembly-only program is the conservative reading of the issue, and `__heap`
  without a `#heap` is undefined rather than an error: both are assumptions to revisit with #121. There is no `disc full` check
  (no disc on the host; BLINK has it, phase 3), no library archive (`LIBB.L`, later) and no dependence on #188: the linker reads
  every G15 record, so the record format does not change for two-pass `--obj`. Keeping `F_main` as a root until #121 costs nothing once the
  entry calls it, and keeps an assembly-only program linkable now.

### G18. The bcOS ROM is linked from an `.org` main object and relocatable modules (#252)
- **Purpose:** keep every bcOS source small enough for a TextEd file (255 sectors, aim 200; D16), so the ROM sources can go to
  a source disc, while the ROM `bcos_v1_3_0.b81` stays byte-identical.
- **Rationale:** the owner chose `.o` modules for bcOS (#252 A5) over pasted parts. `bcos.basm` is the main source: an absolute
  `.org 0x0000` file holding the contract (`os_start`, `os_metacall`, `os_metatab`, `os_bdiocall_slot`, `os_vartab`, the
  `.def bdos_bootaddr` and the contract `.assert`s), and it names the modules by `#link`. The modules are relocatable and keep
  the old source order, so the layout and every encoded reference stay the same.
- **Usage:**
  - **sources:** `src/bc81asmc/bcOS/bcos.basm` + `bcoslib.basm` (data, print/read/parse/string routines), `bcostape.basm`
    (tape), `bcosmem.basm` (16-bit compares, memory fill/copy), `bcoscmd.basm` (monitor commands), `bcosmon.basm` (`os_call`,
    start-up, FDD boot, prompt, parser, variables, `user_mem`, the last byte). Names are `bcos` + a content word, never ending in
    `a` (the `*a.basm` B library module convention); module order = the `#link` order of `bcos.basm`. A label used by another
    file is `.global` in its own file and `.extern` in the user; the contract labels of `bcos.basm` are `.global` so the map
    and the link-time asserts see them;
  - **build:** `./buildos` runs `python3 bcos_rom.py` (`src/bcos_rom.py`, the one ROM helper for the build and the tests):
    `bc81asmc --obj` for every source, then `blink.py --rom bcos --out bcos_v1_3_0.b81 --map bcos.map --assert-file bcos.basm`
    (ROM link mode: no `RUNTIME`, no dead-code elimination, the image from the main object's `.org` section, then every module
    section in module order; host only, BLINK has no ROM mode, #252 D-13);
  - **Bank 7 page 0 (#306).** The `.sect` directives in `bcoslib`, `bcosmem` and `bcosmon` split routines and data.
    Plain `--rom` keeps every section. For `bdos7`, `blink.py --rom --gc` keeps only sections reachable
    from the main object, including helpers used by the selected routines.
  - **contract checks:** the asserts that name only `bcos.basm`'s labels are checked by `--obj` already; one that names a
    module's label (`user_mem <= 0x0d80`) is a warning there and is checked by `--assert-file` at link. Any failed assert fails
    the link and writes no ROM;
  - **joined flat text (D-14):** `bcos_rom.joined_text()` is `bcos.basm`, then each module in link order, with `#link` lines
    turned into comments. `.global`/`.extern` emit nothing flat, so it assembles flat to the ROM bytes. The build writes
    `bcos.lst` as its listing and fails (removing the ROM) if those bytes differ from the linked image. Tests that read or edit
    the ROM text use it; tests of the build itself use `bcos_rom.build()` on a temp copy (`copy_sources`);
  - **map:** `bcos.map` comes from the link and holds the globals only (the contract labels, every cross-file label, `__end`);
    `scripts/check_memory_map.py` reads org, end, `os_metacall`, `os_metatab` and `user_mem` there. Local labels are in `bcos.lst`.
- **Trade-offs:** six files and `.global`/`.extern` lists instead of one file; `bcos.map` no longer lists every local label (use
  `bcos.lst`). The flat assembly of the joined text is a second assembly per build (about a second), kept as a free cross-check
  and to keep the whole-ROM listing.

### G19. The web console runs the Python emulator under Pyodide in a module Web Worker, served as a static site (#6)
- **Purpose:** let anyone try the BC64 in a browser tab with no install, without a second emulator to keep in step with the
  Python one.
- **Rationale:** option A of `docs/08-web-console.md`: the same `bc64` package as the console runs in Pyodide
  (314.0.8, Python 3.14); `scripts/make_web.py` zips it into the site. The machine runs in a module Web Worker in slices, so
  the page never blocks, and a keyboard `IN` with no key queued stops the slice and is re-executed after a key arrives
  (keyboard rewind, [E18](#e18-media-are-chosen-by-the-host-media_prompts-switches-the-console-prompts) and
  [E19](#e19-only-the-keyboard-may-defer-host-input-get_char-raises-needinput-and-the-web-machine-rewinds-the-in)).
- **Usage:**
  - **runtime dependencies:** Pyodide and xterm.js 6.0.0 come from jsDelivr at pinned versions (xterm with SRI, Pyodide
    without). They are browser dependencies only, so G10 (host toolchain, `parsy` the only dependency) is unaffected. There is
    no npm, bundler or Node step;
  - **site:** `scripts/make_web.py` builds a static site (`dist/web`); `.github/workflows/pages.yml` deploys it to GitHub
    Pages on `bc64-v*` tags and on `workflow_dispatch`. It is independent of `release.yml`. The `pages` build runs
    `./makesrcdisc` as well, so the source discs (`srcbdos.bdd`, `srcbasm.bdd`, `srcbcc.bdd`, `srcblink.bdd`) are on the site; the drive
    picker groups them as System, Source and Work (#295);
  - **font:** IBM Plex Mono (OFL 1.1) is part of the site, in `src/web/fonts/`, not a CDN dependency;
  - **look:** teleprinter paper is the default look (off-white paper, dark ink); other themes are #269;
  - **browsers:** Chrome only for now (owner, 2026-12-10);
  - **tests:** `scripts/tests/test_web_site.py` checks the site layout; the page has no browser test and is checked by hand;
  - **how to:** `docs/01-emulator.md`, "How to build and run the web console".
- **Trade-offs:** the page needs the CDN (vendoring is a later option); the first load is about 10 MB; disc changes live only
  in the tab (keeping them is #266); Firefox and Safari are unsupported.

### G20. Machine profiles and ISA feature tags: one table, a superset rule, one bc8183 ROM (#299)
- **Purpose:** let the emulator, the assembler and later BASM run one instruction table for every CPU generation, so
  that the bc64+ steps (#215 and later) add forms to one place and the bc64 numbers stay comparable with them.
- **Rationale:** before #299 the table had no way to say which CPU a form belongs to, so a later CPU's form would have
  run on the bc8183 without a check, and an unknown `5F` 16-bit ALU code raised an exception where an unknown `EXT`
  sub-opcode stopped cleanly. The profile names the machine, and the tags name the CPU that has each form.
- **Usage:**
  - **tags on the forms:** each `InstructionForm` in `FORMS` (`src/bc818x_isa.py`) has a `cpu` tag, `bc8183` by
    default. The bc8183 forms keep their indexes; the frame forms of G21 and block forms of G24 are `bc8186`. The CPU, the assembler and BASM filter the same table by the same tags;
  - **superset rule:** `bc8186` is a superset of `bc8183`. A CPU runs the forms tagged with its own name and the names
    below it (`cpu_features`). So a form the CPU lacks is one whose tag is above its own name;
  - **profiles:** `MACHINES` in `src/bc64/bc64_machine.py` maps a name to its CPU and bank count: `bc64` → bc8183,
    `bc64+` → bc8186,
    `bc128` → bc8186 with eight banks and the memory bus chip (E23). The first two use flat 64 KB RAM
    (`bank_count=None`) and have no chip. `--machine` takes its choices from that table;
  - **stop semantics:** a form the CPU lacks, and an unknown `5F` 16-bit ALU code, stop the CPU like an unknown `EXT`
    sub-opcode: one line on stderr and in the trace, `kill`, exit 0, `bc64.dmp`. A bc8183 lacks `E3`–`E6` (G21)
    and `E8`–`EA` (G24); the guard does not wrap `EXT` for them (#215, D-4), so the `jrx` path of a bc8183 stays as fast as before and
    only the unknown-sub-opcode stop meets them. A real table without a lacking form has no per-instruction cost;
  - **assembler:** `bc81asmc --cpu` takes `bc8186` (CLI and API default since #301) or `bc8183`. A line that emits a form the CPU lacks is
    a positioned error, and no output is written. The ROM (`src/bcos_rom.py`) and boot sector (`src/buildos`) use `--cpu bc8183`
    explicitly, so there is one bc8183 ROM for every machine (owner, 2026-12-15);
  - **e2e:** `run_tests.py --machine NAME` sets `BC64_E2E_MACHINE` for the e2e suite only. Goldens follow the default
    profile. The runner refuses updates elsewhere (exit 2) and the writers enforce the same rule. The happy tier
    compares monitor and legacy disc sessions across profiles. The default is `bc128` (D25).
  - **measurement:** `scripts/measurements/baseline.py` uses bc128. See `docs/01-emulator.md` for earlier results.
- **Trade-offs:** the flat profiles run released software. Current discs need the bank ports.

### G21. The bc8186 frame instructions from experiment A to the shipped runtime (#215, #301)
- **Purpose:** measure whether a CPU with a frame pointer and frame-relative `mov` pays, before BASM, BCC3 or any
  shipped program uses it (roadmap step 1.2). **M5 (owner, 2026-12-22, PR #314)** selected short-offset
  frame loads and stores (`E3`) and `mov xsxi, pp` (`E6`) for #300 and #301. G25 extends BASM to all
  frame forms and both compilers to short constant stores.
- **Rationale:** the bc8183 runtime took about 30 guest instructions per variable access. Experiment A measured
  the new forms in isolation from the normal build. Its results remain in `docs/analysis/01-machine.md`.
- **Usage:**
  - **registers (M13):** `ei` = `2`, `xi` = `3`, `es` = `6`, `xs` = `7`; pairs `esei` = `6` and `xsxi` = `7` (the
    segment register's number). Number `0` stays reserved. The six names are reserved on both CPUs. The bc8186 tables
    sit beside the frozen bc8183 tables in `src/bc818x_isa.py` (`registers_of`, `pairs_of`);
  - **frame instructions:** `EXT` sub-opcodes `E3` (`mov` byte or word, register or pair, between a register and
    `#[xsxi+o]`), `E4` (`mov pp, [xsxi+o]`, the address), `E5` (constant store, byte or word) and `E6` (`mov xsxi, pp` /
    `mov pp, xsxi`). `xsxi` is the only base. The offset is a short constant (-127..+127), a long constant (16-bit
    sign-magnitude), an 8-bit register (zero-extended) or a pair (modulo 64 K). A byte load into `a` sets `Z`/`N`;
    nothing else changes a flag. Frame constants are literal hex on the host (D-18). BASM expands defines first (C32).
  - **the bc8183 stops cleanly** on a bc8186 register pair (numbers `6`, `7`) or form, with a message, exit 0 and
    `bc64.dmp`. The alias numbers `2` and `3` in a pair field stop it too, as they select `esei`/`xsxi` on a bc8186;
    the one exception is a `jmp t, r` that is not taken, which falls through (a bc8183 program may hold any nibble
    there);
  - **shipped ABI v2 (#301):** `xsxi` mirrors each program's head (G16). The shared runtime and bdos modules
    replace the prototype's separate `RT8186` and bdio variant. The program wrapper reloads the mirror after a
    metacall, so the kernel need not save the caller's `xsxi` with `mov pp, xsxi`.
  - **one compiler target (G23):** both compilers emit bc8186 code. The proposed CPU record and mixed-link
    check were dropped. the BOF record format is unchanged.
  - **the register-register 16-bit form** `5F k8 pq` stays bc8183's on both CPUs (D-9).
  - **BASM (#300, G25):** BASM takes all frame forms and block forms (G24) from the generated table of C32. `mov pp, :label` and `mov pp, 0xHHHH` (A18) are its `.BAI` kind 0x82.
- **Trade-offs:** ABI v2 keeps BCC2 and the IR unchanged. The aggregate results do not isolate the cost of frame
  moves or establish the benefit of other forms in compiler output.

### G22. One impacted test run per delivery; module-level selection; test slots; timing capture (#319)
- **Purpose:** the suite had grown slow and was run again at every wave and rework step; a delivery now runs the tests once and runs only what a change can reach.
- **Rationale:** an area is the grouping of the doc pages, not what a path affects: a change to one bdos library selected all 116 e2e modules. Declaring what each
  module runs, inspects and reads lets the runner select the modules that can see a change. Parallel sessions on one machine overloaded it, which made timings
  meaningless and sessions hit wall limits, so concurrent runs share a fixed number of slots.
- **Usage:**
  - **single impacted run:** the check before pushing, and the `/grind` gate in Step 3b (before the review; finalize reuses its verdict while the tree is unchanged), is `run_tests.py --group unit` then `--group e2e --changed origin/master
    --tier quick` (changed slow modules whole), run once by `scripts/verify.sh` (default scope; after a rework round only the reworked tasks' modules run, then Step 3b once more). The wave barrier uses `verify.sh --scope build`
    (the pipeline build and a syntax check of every tracked Python file, no tests). Coding agents run only their own modules. Never the full suite locally;
  - **`scripts/verify.sh`** answers the shared gate contract (`--repo`, `--scope build|full|impacted|none|<module>...`, `--grep-file`, `--log`, `--step-timeout` in
    minutes (default 25; use 50 when `e2e_areas.py` itself changed), `--no-kill`) and ends with one `VERDICT:` line. Its leftover-process kill ends every process
    whose cwd is inside the repo; `--no-kill` skips it;
  - **module selection:** `MODULE_USES` in `src/tests/e2e_areas.py` declares for each e2e module the programs it runs, the discs it inspects, the data pins it reads and
    whether it boots bdos; the rules are in G13. The closure of a source follows the object-mode semantics of `bc --obj` (`#include X.h` textual; `#include X.b` with an
    `X.h` links `X`; `#link X` links `X.b` or `X.basm`). An e2e module without a declaration is selected by every source, and a unit test fails for it;
  - **test slots:** every subprocess of `run_tests.py` holds one flock slot (`BC16_TEST_SLOTS` = count, default the CPU count, `0` disables;
    `BC16_TEST_SLOTS_DIR`, default `~/.cache/bc16-run-tests`); there is no semaphore without `fcntl` (Windows);
  - **timing capture:** `--timings FILE` writes one row per run unit (wall seconds, result, load average at start and end) and a total; in CI it is appended to the job
    summary. `SLOW` is derived from these numbers (120 s or more run whole alone, `--jobs 1`);
  - **review record:** the review of the suites (what was trivial, repeated, duplicate, flaky, in the wrong area or tier) and its before/after timings are in
    `docs/test-review/`.
- **Trade-offs:** a module declaration can go stale (a program it starts but did not declare is not selected); the conservative default (undeclared = every source), the unit
  tests and the master full tiers are the backstop. CI keeps each selected area whole. The slots cap total test processes, so a run can wait for another session's.
- **Related:** G11, G13.

### G23. One bc8186 target for host B and BCC3 (#301)
- **Purpose.** Ship the M5 subset under ABI v2 with byte-identical objects from the host and the machine.
- **Templates (D-1, D-2).** `LDVB`, `LDVW`, `STVB` and `STVW` use short `E3` for −127 through +127
  (`LDVB` also clears `cs`). Larger magnitudes use the old long runtime calls. G25 adds the short `E5` template.
  B has no `&x` expression to compile to `E4` (#341). Compiler use of register, pair and long offsets
  and `mov pp, xsxi` still needs measurements.
- **Runtime (D-3, D-4, D-8).** The existing head helpers set `xsxi` with `E6`. This avoids a second runtime
  module, extra LINK records and separate frame-move templates. The wrapper `F_bdio_call` reloads the caller's
  head (G16). ABI v3 and dedicated `enter`/`leave` instructions await measurements.
- **Targets (D-5, D-6, D-7).** G20 sets the machine and assembler defaults. The `bc.py` CLI (flat and object),
  `bc_ir.expand` and BCC3 always target bc8186. There is no compiler `--cpu`. The host Python API
  (`compile`, `Context`, `render`, `object_entry_text`) had a bc8183 default as a frozen test reference until #327.
  Both compiler pipelines now have one target, so neither BOF v2 nor the linkers need a CPU field or mixed-link check.
- **Removal (#327, supersedes #301 D-6).** The bc8183 template set is removed, with the `cpu` keyword that selected it:
  the bc8183 variable templates, the C21 table and its helpers and re-exports, the CPU aliases in `bc_ir` that lost their
  use, and the `cpu` parameters of `compile`, `Context`, `object_entry_text`, `render`, `is_long_offset`, `constant_store`
  and `assemble_object`. `TARGET_CPU` stays. With one set left, a `cpu` parameter had one legal value, like the CLI.
  No build used the set, and the runtime has been bc8186 code since #301, so it was no usable bc8183 target either.
  Shipped output is byte-identical: 138 built files (7 discs, `.prg`, `.o`, `.b81`, `.btap` and generated `.basm`), plus the flat `.basm` of the 13 bdos programs with a main, compared
  with origin/master `200a1d2`, 0 differences. `srcbcc.bdd` does not build on either tree (an existing makesrcdisc failure).
  The bc8183 CPU, the `bc64` profile, `bc81asmc --cpu bc8183`, the ROM and the boot loader are unchanged.
- **Verification (D-9, D-10).** The old comparison build cannot link a bc8183 system with the new runtime.
  Its harness is retired. `test_e2e_bc8186_exec.py` checks expected output on the normal build.
- **Measurements (D-11).** Rebuild, append changed flat and linked rows with `scripts/code_size.py --record`
  and compare guest instructions from `scripts/measurements/baseline.py` with #299. See `docs/01-emulator.md`
  and `docs/06-bcc64.md` for the deltas, image budgets and the 80 % per-table limit on the BDOS.SYS link.
- **Goldens (D-12).** Regenerate only affected modules and inspect each diff. For #301 alone the owner
  authorised whole golden modules (D-13, 2026-12-28), including the slow shared-module cases outside quick.
  This leaves the normal G22 selection policy unchanged.

### G24. Block copy and fill on the bc8186 (#302, M16)
- **Purpose.** Reduce copy and fill to one guest instruction per byte while keeping instruction limits and
  web slices effective in the middle of a transfer.
- **Encoding.** `cpl esei` (`E8 60`), `cpr esei` (`E9 60`) and `fil esei` (`EA 60`) are promoted bc8186 forms
  with ids `0x61`–`0x63` (G14, C32). Only `esei` is a count pair. Any other operand byte stops the bc8186.
  A bc8183 stops on the valid forms under G20. Reserve `E7` and `5F D_` for signed support and keep `5F C_` free.
- **Iteration.** Each execution with a nonzero count transfers one byte and decrements `esei`. `cpl` copies from
  `csci` to `dsdi` and advances both. `cpr` uses the decremented count as an offset from both unchanged bases.
  `fil` writes `a` at `dsdi` and advances `dsdi`. Addresses wrap at 64 KiB. Flags stay unchanged. Commit the
  pairs only after the write succeeds. Fetch again at the same PC while bytes remain, else advance by two.
  A zero count on entry costs one execution and changes only PC.
- **Library.** `memcpy` uses `cpr` if unsigned `(target - source) mod 65536 < length`, otherwise `cpl`. The
  result is unspecified for overlap at both ends around the ring (only possible above 32 KiB), since either
  direction overwrites unread input. `mfill` uses `fil` and `mzero` calls `mfill`. All three return an
  unspecified word. The runtime wrappers `mem_cpy` and `mfill` still reach the bc8183 ROM loops. bdos uses
  `std` today. Its own copies of the bcOS routines belong to #306.

### G25. All bc8186 frame forms in BASM and short constant stores in B (#318)

- **Assembler coverage (D-1, D-3).** Promotion means BASM accepts a form. The explicit
  `PROMOTED_FORM_KEYS` list covers every bc8186 form in `FORMS`, including all four offsets
  for `E3`, `E4` and `E5` and both directions of `E6`. The complete set fits both passes and
  gives the same frame forms as the host without another subset to maintain. C32's generated
  entries are 8 and 14 characters respectively, split at entry boundaries to fit D17.
  Compiler output uses short `E3`, short `E5` and `mov xsxi, pp`. M5 still calls for measurements
  before using long, register or pair offsets or `mov pp, xsxi` in generated code.
- **Address operator (D-2, scope deviation).** `E4` is assembly only. B has binary AND but no
  unary `&x`, IR op or existing sequence to replace. [#341](https://github.com/bcichonski/bc16/issues/341)
  covers the language and IR work and compilation to `E4`.
- **Expansion (D-4).** An adjacent `LDC` and `STVB` or `STVW` at −127 through +127 become one
  `E5` storing the low byte or full word. This covers assignments, arguments and variadic counts.
  A label or any other intervening op prevents combining. Larger offsets keep the load and long
  runtime store. Both host paths share `bc_ir.constant_store` and BCC3 checks on both reads.
  Both ops remain in IR v1, so BCC2, the BOF records and ABI v2 stay unchanged. The bc8183 reference templates
  that were the host's other set were removed in #327 (G23). Arguments travel through frame slots. `csci` is unspecified after assignment and
  on falling off the end of a function without `return`.
- **Goldens (D-7).** Only load dots in `shared_modules_{ac1,rdr,preobj}_run` changed with image
  size. Regeneration and the whole-module run were confined to `test_e2e_shared_modules`.
- **Measurements (2026-12-29).** Against master `df5847e`, total program bytes fell from 308,241
  to 299,161 (−2.95 %). Before, with forms alone and with the new compiler, BASM.PRG measured
  26,274 → 27,017 → 26,186 bytes and BASM2.PRG 22,578 → 23,086 → 22,257, leaving 6,454 and
  10,383 bytes of [room](../../06-bcc64.md#linked-images-and-room-318). On bc64+, the `texted.b`
  compile fell from 84,103,765 to 82,824,659 guest instructions (−1.52 %) and the `BDOS.SYS` link
  from 8,193,783 to 8,034,212 (−1.95 %). See the [comparison with #301](../../01-emulator.md#performance).

### G26. Hand-written bc8186 modules use frame instructions (#356)

- **Rule.** A hand-written module that runs on the bc8186 reads its arguments with the frame forms of `xsxi` (G16, G25),
  for example `mov csci, #[xsxi+0x00]` or `mov a, #[xsxi+0x02]`, and loads straight into the register the next call needs.
  It does not call `stackvar8gt8/16` or `stackvar8st8/16`. The helpers stay in `runtime.basm` for bc8183 code and for the
  host's long-offset forms (G16, "Short access"). G16's "assembly can also use the runtime" stays true; this decision says
  what the modules do. Offsets and constants are literal hex (the host assembler rejects a `#define` name there).
- **Kernel boundary.** On entry to `bdio_call`, `xsxi` belongs to the caller. Save `a`, `csci` and
  `dsdi` on the CPU stack and set `xsxi` from the kernel head before the three frame stores.
  `bdio_run` reads its argument with the kernel frame still active. After `com_run` or `com_fatal`
  returns, restore the saved kernel head and `xsxi` before using the frame again (D19).
- **Register rule.** The returned `csci` is the same as before the conversion in every routine, also where no result is
  documented (callers use it whole, C3): `putb` and `bdio_fddout` return `cs` = 0, `ci` = the byte, `putdigit` returns `cs` = 1,
  `ci` = the digit, `puts` and `putsnl` return `cs` = the high byte of the address, `ci` = 1, and `poke8` returns the address.
  `xsxi`, `sys_stackhead` and `sssi` are unchanged on return. `a`, `dsdi`, `esei` and the flags stay caller-saved (G16).
- **Scope.** Applied to `stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha` and `bdioa` in `src/bdos/` and to `basma`
  and `basm2a` in `src/bcc64/`: none of them calls a `stackvar8*` helper any more. BASM and BASM2 assemble all of them to the
  object `bc81asmc --obj` writes (`test_e2e_basm_lib_*`, `test_e2e_basm_prea`).
- **`printf` deviation (D-10).** The old helper read the offset as sign-magnitude, so from the 63rd extra argument (offset
  `0x80`) it printed garbage. The frame form reads the argument at `4 + 2·i` up to offset `0xfe`, as G16 defines it. No call
  in the repository passes more than 6 extra arguments.
- **Measurements (2026-12-30).** Against `origin/master` `0982d03`: `BDOS.SYS` 13,359 to 13,204 bytes (−1.16 %), the 128 kernel
  image 14,579 to 14,424, the disc programs −1.7 % to −5.9 %, BCC, BCC2, BCC3, BLINK, BASM and BASM2 −0.4 % to −0.6 %. On bc64+
  the `texted.b` compile fell from 83,203,726 to 55,191,007 guest instructions (−33.67 %), `ls -a b:` from 136,226 to 78,946 and
  `cat -c` of a text file from 1,572,502 to 1,168,833. Tables and commands:
  `docs/specs/plans/356-Asm-Modules-Bc8186-Frame-Instructions.sizes.md`.

### G27. One link places the root and writes separate overlays (#367)
- **Purpose.** Put code in fixed memory or in a bank on bc128. One symbol table lets all areas
  call each other by name and share one runtime. The mark step covers the whole link.
- **Placement.** The root follows G17. Each overlay takes its kept sections in order from its
  own address, at least `0x4000`. Neither `RUNTIME` nor the module defining `F_main` can move.
  ROM links reject overlays. Different overlays may share an address.
- **Checks.** With kept bytes, the root must end at or below the overlay address. Round the
  size up to 128-byte sectors. They must fit in the slot below `0xf800` and must exclude
  the `#stack` and `#heap` addresses. Both linkers check relative jumps across areas.
- **Output.** The first line reports root bytes and section counts across all areas. Each
  overlay gets a size and address line. Zero kept bytes skip size and position checks and
  write no file. Otherwise module X gives `X.OVR` beside `NAME.PRG`. The host stages the
  `.prg`, `.ovr` and requested maps as one set. Each overlay file gets a separate map
  beside the root map because addresses can repeat.
- **Trade-off.** Programs load whole sectors, check the count and handle bank switches.
  Neither linker generates call stubs or checks the mapping. See the [rules](../../03-compiler.md#code-strings-and-pointers-in-a-bank).

## Emulator (`src/bc64.py`, `src/bc64/`)

### E1. One device class per peripheral, one fixed port each
- **Purpose:** add or change hardware without touching the CPU.
- **Rationale:** it mirrors real hardware: devices sit on an I/O bus and the CPU only sees
  port numbers.
- **Usage:**
  - subclass `IODevice`, set `DEFAULT_IO_PORT`, implement `read_byte()`/`write_byte()`;
  - register it in `Bc64.__init__`;
  - use a free port (`0x7`, `0x9`–`0xF`);
  - the memory bus chip (E23) is the exception to one fixed port per class. Two instances of
    `MemoryBusPort` share one bus, each with a fixed `io_port` from `FIRST_SLOT` instead of a class default;
  - document the protocol in `docs/01-emulator.md`.
- **Trade-offs:** one device per port; no shared or bank-switched ports.

### E2. All host interaction goes through `Environment`
- **Purpose:** keep devices and the CPU platform-independent and testable.
- **Rationale:** console raw mode differs between Windows (`msvcrt`) and POSIX (`termios`);
  file access needs to be stubbable in tests.
- **Usage:** devices call `env.get_char/write_char/open_file_*/read_*/write_*/log`, never
  `open`/`print`/`input` directly.
- **Trade-offs:** an extra layer for trivial calls.

### E3. Opcode dispatch on the full first byte; a handler fetches its own bytes and moves `PC` once
- **Purpose:** a table-driven decoder that stays one readable source and pays no per-instruction overhead it can avoid
  (#303; before it the dispatch was on the high nibble and every byte went through `inc_pc`).
- **Rationale:** what the first byte says (register, condition, mode, operation) can be settled once, when the table is
  built. Variable-length instructions mean only the handler knows the length.
- **Usage:**
  - `create_instructions()` builds 256 handlers from `make_<NAME>(low)` for the names of `src/bc818x_isa.py` (G14):
    small factory functions, no generated source and no `exec` (D-7). `instructions` is the 16-entry view by high
    nibble; assigning an entry replaces the 16 handlers of that nibble. `op_<NAME>` runs the base handler, never the
    active one, so a guard around it does not recurse;
  - register state is the list `cells` and the flag bits one int beside it; `Register` and `FlagsRegister` are views
    for tests and tools. `membus.mem` and `cells` are bound into the handlers and may not be replaced after the CPU is
    built;
  - **`F` has two values** (D-5): conditions test the flag bits; a write to `F` changes only `F`, and the next flag
    update replaces it with the bits. One shared int would make `mov f, ...` change jumps;
  - **the prefetch rule** (D-6): `nextbyte` holds the next byte at every instruction boundary. `mov #pair, r` prefetches
    before its store; the other writing instructions prefetch after. Reading the opcode at dispatch would change what a
    program does that overwrites its next instruction;
  - `run_next_opcode` stays the public step (D-8): a run uses the fast loop unless the trace is on or that method is
    replaced;
  - the 16-bit ALU extension sits under `CLC` with low nibble `F`;
  - new instructions go into a free sub-code or `EXT` (`0xE`), never a new top-level nibble.
- **Trade-offs:** the common handlers repeat the fetch inline, so they are longer and easy to get off-by-one; tests per
  opcode are mandatory, and `scripts/measurements/cpu_digest.py` compares two trees byte for byte.

### E4. The CPU stack is tagged
- **Purpose:** the stack can be inspected and dumped, and `RET` works as an indirect jump.
- **Rationale:** it makes debugging much easier (`print_cpu_stack`). `RET` with two push
  frames on top jumps to the pushed address.
- **Usage:**
  - `PSH` frame = `0x10` + value (2 bytes);
  - `CAL` frame = `0xC0` + hi + lo (3 bytes);
  - `RET` with two push frames on top jumps to the pushed address (`psh lo; psh hi; ret`): the high
    byte is the last pushed value. A single push frame with no push frame directly below it, or an
    unknown top tag, stops the CPU cleanly like `KIL` (owner decision on #59, 2026-11-20);
  - keep these sizes when touching stack code, and in software that computes stack depth.
- **Trade-offs:** stack use is double what a plain stack needs.

### E5. Multi-byte device protocols are explicit state machines with a readable status
- **Purpose:** a predictable command/parameter sequence for complex devices.
- **Rationale:** without interrupts (G8), software drives the device byte by byte and polls
  its state.
- **Usage:**
  - model states as constants (`STATE_CFG1/2`, `STATE_RD1/2`, clock `STATE_TIME_*`);
  - a reset or command byte returns the device to a known state;
  - a byte received in a parameter state is data whatever its value (the FDD's `STATE_CFG1/2`,
    `STATE_RD1/2`, `STATE_WR1/2`), so a command value is not a reset there: recover from an
    aborted sequence by finishing it (at most two parameter bytes), then ping;
  - `read_byte()` always returns the current status, or the next data byte in a read
    sequence;
  - CPU tests build programs as raw byte lists in a small `MemBus`.
- **Trade-offs:** a wrong byte sequence leaves the device in an intermediate state; a reset
  command is the only recovery.

### E6. The emulator is fast where the source stays readable; speed is not a gate
- **Purpose:** keep the emulator simple and readable first, and fast enough that the e2e tiers and the web console are
  practical (#303, D-14; until then the decision was that the emulator is intentionally slow).
- **Rationale:** compiles of the self-hosted toolchain took minutes, and later machines add work per instruction. The
  feel of a slow 8-bit machine is no longer a property of slow code; it becomes a later speed setting
  (`docs/analysis/02-emulator.md`, speed control). The pass gave about 1.3 M instructions/s natively and 0.6–0.65 M in Chrome.
- **Usage:**
  - stay in plain Python with no dependency (G10): no JIT, Cython or generated source;
  - don't optimise the CPU or the devices as part of an unrelated story;
  - the design and the measurements are in the "Performance" section of `docs/01-emulator.md`;
  - no test asserts wall time.
- **Trade-offs:** repeated code in the hot handlers (E3); the web build stays slower than the native one.

### E7. Headless mode runs the emulator from the command line with scripted input and output
- **Purpose:** a script can drive a whole bcOS session (boot a disc, type commands, capture the
  printer output), so tests and CI can run the real system.
- **Rationale:** the console needs a terminal and a person (raw `getch`, prompts on the
  console), so the system could only be tested by hand. Headless mode is a separate
  environment, so the console path stays as it was.
- **Usage:**
  - options: `--disk-a`/`--disk-b` (prompt answers), `--tape-dir`, `--input` (`-` for stdin),
    `--output`, `--max-instructions`, `--random-seed` (see below); headless when one of them is given or stdin is not a
    terminal, and piped stdin is typed as keys;
  - `ScriptedEnvironment` in `bc64_env.py` is one class built from the options; each feature
    is optional and independent;
  - every line ending in the input becomes one CR, the Enter key;
  - end of input is a clean stop with exit 0 and no memory dump; the dump stays on `KIL`;
  - exit codes: 0 halt or end of input, 1 exception, 2 usage error, 3 instruction limit;
  - `--max-instructions` switches to a limited run loop; without it `cpu.run()` is used as is;
  - disk prompts are matched by their text (`Disk A name:`);
  - `--random-seed N` (int >= 0, decimal or hex, bad value exit 2) seeds the port `0x05`
    `RandomGenerator`, so a test can get reproducible random numbers; without it the generator is
    seeded from the system. It works in console and headless mode and does not by itself select
    headless mode; `run_session(..., seed=N)` passes it.
- **Trade-offs:** the console and headless paths must be kept in step; a halt and end of input
  both exit 0, so a script must check its output as well as the code; the limited run loop
  repeats the CPU's run loop in `bc64.py`, so a change to `cpu.run()` must be mirrored there;
  prompt matching depends on the device's prompt text.

### E8. `--no-floppy` starts bcOS without a floppy drive
- **Purpose:** the monitor (ROM only, no disc) can be run and tested headless, without a disc image.
- **Rationale:** with the floppy device mapped, bcOS always tries to boot from the disc, so the monitor
  cannot be reached without one. `IOBus` raises `KeyError` on an unmapped port, so an absent drive needs
  a stand-in device on port `0x08`, not a missing one.
- **Usage:**
  - `--no-floppy` attaches `NoFloppyDrive` (in `bc64_io.py`): the status read is `0x00` (no READY bit),
    writes are ignored;
  - `FloppyDriveV1` is unchanged;
  - the option is a headless option and conflicts with `--disk-a`/`--disk-b` (usage error, exit 2).
- **Trade-offs:** a program that needs a disc cannot run in this mode; the stand-in only has to match
  the status byte that bcOS reads.

### E9. End-to-end tests boot the headless emulator from scripts and compare goldens byte for byte
- **Purpose:** bcOS, the bdos shell and the toolchain are tested the way a user runs them, through the
  real emulator.
- **Rationale:** unit tests cannot show that a boot, a typed command and the disc agree.
- **Usage:**
  - the harness is `src/tests/e2e_harness.py`, a plain module (D2); the scenarios are `tests/test_e2e_*.py` in `src/`
    (moved there with all tests, see #90);
  - a scenario is a script `<scenario>.in.txt` and a golden `<scenario>.golden.txt` in
    `src/bc64/testdata/e2e/` (D3); the golden is compared byte for byte, and marker strings must appear;
  - discs (D4): monitor scenarios use `--no-floppy`; shell scenarios and the toolchain scenario use a temp copy of the
    freshly built `os.bdd` (the frozen `smoke.bdd` is gone since #92); the toolchain scenario compares only the
    program output;
  - goldens are regenerated with `BC64_UPDATE_GOLDEN=1` (D5) and reviewed before commit;
  - the instruction limit is about 10x the measured need, capped at 200M; exit 3 fails the test (D6);
  - a known bug is an `expectedFailure` that names its issue, not a dropped scenario (D7); a scenario
    with no bug is not written as a golden of broken output;
  - every run uses temp dirs, and the source discs and `cpudebug.log` are checked after each run; no
    apps scenarios (D8);
  - `run_tests.py` discovers the e2e modules like the other `test_*.py`, so it is the `/grind` check (D9);
  - which e2e tests run on a PR and which per area on master is G13.
- **Trade-offs:** goldens follow the emulator and bcOS, so an intended change means regenerating them;
  each scenario costs seconds of run time, and the e2e run needs a build first (#92).

### E10. A zero divisor sets `O` and the CPU goes on; an unknown EXT sub-opcode stops it cleanly
- **Purpose:** a program can see a division by zero and branch on it, and a bad byte stops the
  emulator with one readable line instead of a Python traceback.
- **Rationale:** the old behaviour (a Python `ZeroDivisionError` out of the CPU) ended the whole run.
  The owner chose a flag for division by zero in #4 (decision D8), so the program uses the same test
  as for overflow. An unknown EXT sub-opcode is a clean stop like a stack fault (D3), as in #7.
- **Usage:**
  - 16-bit `div` and `mod` by zero (`csci` or `dsdi`, immediate or register form): the destination
    pair is unchanged, `O` = 1, `Z`/`N`/`C` are unchanged, nothing is printed and execution goes on;
  - a `div` or `mod` with a non-zero divisor sets `O` from its result, so it clears a set `O`;
  - test it right after the operation with `jrx o` or `jmp o`;
  - an unknown `EXT` sub-opcode prints one stderr line, `EXT at XXXX: unknown sub-opcode 0xN, CPU stopped`,
    changes nothing and stops the CPU; a headless run writes `bc64.dmp` and exits 0;
  - code that divides must test `O` itself. The B compiler's `/` and `%` do test it: a zero divisor is
    a fatal error (C23, #136).
- **Trade-offs:** the owner confirmed the destination unchanged (#136), as the rule that requires the
  least work and is compatible with the old behaviour. A program that ignores `O` gets a plausible-looking
  result. A clean stop hides the problem from the running program, but the stderr line and the dump show it.

### E11. `Z` and `N` describe the stored result; `C` and `O` still use the unwrapped result
- **Purpose:** a program can test "the register became zero" with `jmp z` after an operation that wraps
  (for example `add a, 0x01` on `0xff`), as it can after any other operation.
- **Rationale:** `Z` used to come from the raw result, before the register is masked. So `add a, 0x01` on
  `0xff` left `A = 0x00` with `Z = 0`. The owner's "Expected" in #53 is that `Z` and `N` describe the value
  stored in the destination. `C` and `O` (carry, borrow, signed overflow) need an owner decision on their
  meaning, so they keep their values. The meaning of `C` and `O` is set by E13 (#54), the shift flags by E12 (#55).
- **Usage:**
  - 8-bit ops with destination `A`: `Z` = stored `A` == 0, `N` = bit 7 of stored `A`;
  - every 16-bit ALU op with destination pair: `Z` = stored pair == 0, `N` = bit 15 of stored pair;
  - `C` and `O` follow E13 (carry/borrow and signed overflow, from the operands and the unwrapped result);
  - 8-bit `shl` and `shr` set their flags as E12 says (#55);
  - 16-bit `div` and `mod` by zero are unchanged (E10).
- **Trade-offs:** `N` gives the same result as before, because the sign bit of the raw value is the sign bit
  of the stored one. `Z` changes for a wrap to zero. The dependency audit of the built programs (bcOS, bdos,
  apps, the compiler runtime) found no `jmp`/`jrx`/`clr`/`cal` on `z` or `nz` that follows a wrapping op,
  so no program relied on the old `Z`.

### E12. Shift flags describe the shifted result: `Z`/`N` from the stored result, `C` = last bit shifted out
- **Purpose:** after a shift, `Z` and `N` describe the value in the destination, and `C` is the bit that the
  shift moved out, so a program can test it with `jmp c` or `jrx c`.
- **Rationale:** the 8-bit `shl` and `shr` flags did not describe the shifted result. `shl` set `Z` when no bit
  left bit 7, so `0x40 << 1` gave `A = 0x80` with `Z = 1`; `shr` set `N` and `O` from bit 0 of the result, and
  never set `C`. The owner confirmed the expected behaviour in #55 on 2026-11-20 ("it should be fixed as
  expected"): `Z`/`N` from the stored result, and `C` = the last bit shifted out, as most 8-bit CPUs do. `O`
  has the meaning the owner gave in #54 ("unsigned out of range", D3), so after `shl` it was 1 when a 1 bit
  was shifted out. #161 (owner agreement 2026-11-23) made the `shl` `O` follow E13 (signed overflow); after `shr` it
  is always 0. A shift by 0 clears `C` and `O` (D2), since every other ALU op sets all its flags.
- **Usage:**
  - `Z` = stored result == 0; `N` = top bit of the stored result (bit 7, or bit 15 for 16-bit ops);
  - 8-bit `shl`: `C` = bit `8 - n` of the operand; 8-bit `shr`: `C` = bit `n - 1` of the operand;
  - `shl16` and `shr16` use the same rules with width 16 (bit `16 - n`, or bit `n - 1`);
  - `C` = 0 for a shift by 0 and for a shift by more than the width, where every bit is shifted out;
  - after `shl`/`shl16`, `O` = 1 when the stored result, read as signed, is not the signed operand × 2ⁿ (signed
    overflow, E13; for n = 1 the same `O` as `add x, x`); for a count ≥ the width, `O` = 1 when the operand is not 0;
  - `O` = 0 after `shr` and after `shr16` (logical shift, unsigned operand); a shift by 0 clears `C` and `O`;
  - examples: `0x40 shl 1` gives `O` = 1 (was 0), `0xC0 shl 1` gives `O` = 0 (was 1);
  - the 8-bit count is 0 to 255 (immediate or register), the 16-bit count is 0 to 0xffff.
- **Trade-offs:** before this, `shl` set `Z` whenever no bit left bit 7, so `0x40 << 1` gave `Z = 1`, and it never set `N`. `shr` took `N` and `O` from bit 0 of the result and never set `C`. `shl16` set `C` for any bit shifted out, and `shr16` never set `C`. The
  dependency audit of the built programs (bcOS, boot, bdos, utilities, apps, examples, and the compiler runtime;
  165 shifts) found that every shift is followed by a flag-setting instruction before any flag is read, so no
  built program changes. After a multi-bit `shl` no flag says a 1 bit was lost any more (e.g. `0xE0 shl 2` shifts out
  two 1 bits, gives `0x80` and `O` = 0). The #161 audit of the current build (93 shifts: 57 `shl`, 36 `shr`) found no
  flag read after a shift.

### E13. `C` is the unsigned carry/borrow, `O` is signed overflow
- **Purpose:** the flags have the usual 8-bit CPU meaning, so a program can test an unsigned carry or borrow
  with `c`/`nc`, and a signed overflow with `o`/`no`, as on other 8-bit CPUs.
- **Rationale:** #54 asked what `C` and `O` mean. The first owner comment (2026-11-19) read `O` as "unsigned out
  of range", which made `O` a borrow flag and left `C` unused by subtraction. The owner's note of 2026-11-20 replaced
  that reading: "it was a bug in the cpu, let's add normal 'signed' behaviour". So `C` takes the unsigned carry or
  borrow, and `O` takes the two's-complement signed overflow. Before this, `0x7f + 1` did not set `O`, `0xff + 1`
  did, a borrowing `sub` set `O` and not `C`, and `not` always set `O` (`~x` is negative before masking).
  The bcOS borrow tests (`printhex4`, `upchar`, `prnt_fmt_char`, `gt16`, `gteq16`) moved from `jmr o`/`jmr no` to
  `jmr c`/`jmr nc`, so they behave as before.
- **Usage:**
  - `add`, `inc` (8/16-bit): `C` = unwrapped result > max (`0xff` / `0xffff`); `O` = both operands have the same
    sign and the stored result's sign differs;
  - `sub`, `dec` (8/16-bit): `C` = unwrapped result < 0 (a borrow); `O` = the operands' signs differ and the stored
    result's sign differs from the first operand's;
  - 16-bit `mul`: `C = O` = product > 0xffff (unsigned multiply, as x86 `MUL`);
  - `and`, `or`, `xor`, `not` (8/16-bit): `C = O = 0`;
  - 16-bit `div`/`mod` with a non-zero divisor: `C = O = 0`; by zero: `O = 1`, `C` unchanged (E10);
  - shifts (8-bit `shl`/`shr` and 16-bit `shl16`/`shr16`) follow this decision through E12 (#161): `C` = the last
    bit shifted out, `O` = signed overflow after `shl`, `O` = 0 after `shr`;
  - `Z` and `N` follow E11.
  - Examples: `0x7f + 1` gives `O=1, C=0`; `0xff + 1` gives `C=1, O=0`; `0x00 - 1` gives `C=1, O=0`;
    `0x80 - 1` gives `O=1, C=0`. A program tests a borrow with `jmr c`, not `jmr o`.
- **Trade-offs:** `C` and `O` now differ from the old `O`-as-borrow meaning, so any program that tested `o` after
  a `sub` must test `c` instead. The bcOS programs were moved, and the dependency audit found no other such test
  in the built programs. A division by zero is still E10, so `O` there
  is the only flag set. The reading of the 2026-11-20 note is an interpretation, posted on #54 for the owner to
  confirm.

### E14. A 16-bit result written to `af` keeps its high byte in `A`; `F` gets the flags
- **Purpose:** a 16-bit ALU op on `af` has one defined result, so the docs and the tests can state it.
- **Rationale:** `A:F` is one pair for the 16-bit ALU. `alu_setval16` stores the result's high byte in `A` and its low byte in `F`, then `set_flags16` sets `Z/N/C/O` in `F`, which overwrites the low byte. The owner decided to keep the CPU and the assembler as they are and to document the result (#58; owner comment 2026-11-20: "that is correct cpu behavior af is not to be used in this context although allowed").
- **Usage:**
  - input: `A:F` read as one 16-bit value, `F` the low byte;
  - after any 16-bit ALU op with destination `af`: `A` = bits 15–8 of the result, `F` = the `Z/N/C/O` flags of that op (E11 for `Z`/`N`, E13 for `C`/`O`, E12 for shifts); the low byte of the result is lost;
  - `div`/`mod` by zero on `af`: `A` is unchanged and `O` = 1 (E10);
  - the assembler accepts `af` as a destination and gives no warning;
  - do not use `af` for 16-bit arithmetic; use `csci` or `dsdi`.
- **Trade-offs:** code that reads the low byte of a result from `F` after a 16-bit op on `af` gets the flags instead. `af` stays allowed so that the accepted forms do not change. No `.b` or `.basm` source under `src/` uses `af` as a 16-bit ALU destination.

### E15. Register-count shifts use the long register form `58 ro`
- **Purpose:** a program can shift `A` by the value of a register, with one settled encoding that the CPU, the assembler and the docs all state the same way.
- **Rationale:** #56 asked whether register-count shifts exist in the ISA, and if so for a free encoding in both the CPU and the assembler. They already exist. The general long register form `58 ro` (register in the high nibble of byte 2, operation in the low nibble) is implemented by the CPU and emitted by the assembler for every 8-bit register op, so `shl r` is `58 r5` and `shr r` is `58 r6`. No new encoding is needed. The issue's premise, `5d 40` for `shl a, ci`, came from the short register form `5(o|8) r0`. That form is a CPU-only alias for sub/and/or/xor (o = 1…4, e.g. `59 40` = `sub a, ci`), and the assembler never emits it. For shl, shr and not it cannot exist, because `5D`, `5E` and `5F` are inc, dec and EXT. Settled in #56 (2026-11-20).
- **Usage:**
  - `shl r` = `58 r5` and `shr r` = `58 r6` (2 bytes); the count is the register's value, 0 to 255, and the register is unchanged;
  - `shl a` / `shr a` take A's old value as the count;
  - the flags follow [E12](#e12-shift-flags-describe-the-shifted-result-zn-from-the-stored-result-c--last-bit-shifted-out): `Z`/`N` from the stored result, `C` = last bit shifted out, and a count of 0 clears `C` and `O`;
  - `58 ro` is the register encoding of every 8-bit op; the short alias `5(o|8) r0` is CPU-only and exists only for sub/and/or/xor.
- **Trade-offs:** the short alias stays, so hand-encoded programs and tests (`59 40`) still run. CPU behaviour and every emitted byte are unchanged, so no built program changes. Only the misleading "this is a bug" comment in `op_CLC` is rewritten.

### E16. End of tape is a status: error set, motor stopped, sticky until ready
- **Purpose:** a read past the end of a tape file is a normal device status that bcOS can report.
- **Rationale:** the tape device raised a Python `TypeError` at the end of the file (#62). [G7](#g7-errors-are-returned-as-status-codes-never-raised) says errors are returned as status codes, never raised. The end of the tape is set as `TAPE4READ` + `ERROR` (`0x88`), with `MOVE`, `TX`, `DX` and `READY` cleared. bcOS already fails a load whose 8th status lacks `MOVE`, so bcOS needs no change.
- **Usage:**
  - the state is entered from the moving read and from the bit handshake, when the file has no more bytes;
  - while in it, reads return `0x88` and do not read the file again;
  - only the ready command `0x12` leaves it: the file is closed, the state goes back to `READY`, and `ERROR` is cleared;
  - no new status bit: `0x04` stays unused.
- **Trade-offs:** the status does not say why the read stopped, and bcOS does not test `ERROR`; it sees the stopped motor instead. The state follows [E5](#e5-multi-byte-device-protocols-are-explicit-state-machines-with-a-readable-status): explicit, and left only by a known command.

### E17. A failed FDD write is a status, and an out-of-range write reports `0xe3`
- **Purpose:** an FDD write that the host cannot complete is a normal device status that software can check, and the write status says that a write failed.
- **Rationale:** a short host write raised a Python exception (`Disk write error`), and an `OSError` from the host seek or write escaped the emulator (#60). [G7](#g7-errors-are-returned-as-status-codes-never-raised) says errors are returned as status codes, never raised, as [E16](#e16-end-of-tape-is-a-status-error-set-motor-stopped-sticky-until-ready) does for the end of tape. `0xe2` is the read failure, and G7 gives each value one meaning, so an out-of-range write reports `0xe3`, the write failure. Issue #60 asked for this decision.
- **Usage:**
  - a write ends in `0x10`, or in `0xe3` when the track or sector is out of range, the host wrote fewer than 128 bytes, or the host seek or write raised `OSError`;
  - the emulator keeps running, and the failure is never raised;
  - an out-of-range read still reports `0xe2`, and `0xe2` is a read failure only;
  - the status stays until the next command;
  - bcOS never writes, and bdos compares the status with ready only, so neither needs a change.
- **Trade-offs:** the status does not say which cause it was (range, short write or host error), and only `OSError` is caught; other exceptions still propagate.

### E18. Media are chosen by the host; `media_prompts` switches the console prompts
- **Purpose:** a host front end can insert and eject the floppy disks and the cassette, so a program other than the console can drive the machine's media without any prompt.
- **Rationale:** the console prompt was the only way to pick a disk or a tape. The host has to own the media, so the devices need a host API, and the console prompt must stay the default. `Environment.media_prompts` (default `True`) is the switch. It is read by the devices at the moment they would prompt, so no other code changes.
- **Usage:**
  - `Environment.media_prompts` is an attribute of the environment, class default `True`; each device reads it from its environment when it would prompt. `True` is today's console behaviour. A subclass or an instance sets it to `False`: the devices then never ask for a name, and the host inserts and ejects the media instead. Two machines in one process can use different modes;
  - `FloppyDriveV1.insert(drive, path)` sets drive `A` or `B` to a file, or to nothing (`None`, an empty drive). Any other drive letter raises `ValueError`, because that is a host programming error, not a machine status. `eject(drive)` is `insert(drive, None)`;
  - `TapeRecorder.insert(path)` and `eject()` do the same for the cassette in the deck;
  - paths are used as given: no `.bdd` or `.btap` is added;
  - in host mode an empty drive gives `0xe2` on read and `0xe3` on write, and no cassette gives the tape `ERROR` path. No new status value is added;
  - whenever a tape file is open (armed for read or write, moving, or back in ready with the file still open), `insert` or `eject` closes it and the recorder enters end of tape, status `0x88`, sticky until the ready command ([E16](#e16-end-of-tape-is-a-status-error-set-motor-stopped-sticky-until-ready)). With no open file, `insert` and `eject` only change the cassette;
  - software `EJECT` (`0xf4`) empties the drive in both modes: it closes the handle and clears the drive's name. In console mode the next access asks for a name again. In host mode there is no prompt, so the next access gives the empty-drive failure (`0xe2` on read, `0xe3` on write) until the host inserts a disc;
- **Trade-offs:** bdos issues `EJECT` on `exit`, so a web drive is empty after `exit`. How the web console reacts to that is a separate issue (#289). `media_prompts` is read per device from its environment, so two machines in one process can run in different modes.

### E19. Only the keyboard may defer host input: `get_char` raises `NeedInput`, and the web machine rewinds the `IN`
- **Purpose:** a browser page cannot block on a key press, so the web machine must stop cleanly while the program waits for a key and resume later, with no waiting state in any device.
- **Rationale:** the keyboard `IN` is the only blocking host read a web session needs, and it is the one host call that may defer ([E2](#e2-all-host-interaction-goes-through-environment)). `IN` advances PC before its read but writes no other register, so re-executing it once a key is queued is the same as a blocking read (the rewind restores PC). `WebEnvironment.get_char` raises `NeedInput` (a `BaseException`, so the CPU's `except Exception` stack dump lets it pass silently) and the device keeps no state. `WebMachine.step` catches it, rewinds PC to the `IN` with the CPU's PC adjust (so the fetch byte is refreshed on the next run), and returns `("wait", output)`.
- **Usage:**
  - `WebEnvironment.get_char` raises `NeedInput` when no key is queued; `get_string` raises `AssertionError`, so a host prompt in web mode is a bug, not a wait;
  - every other host interaction completes synchronously: media come from the host ([E18](#e18-media-are-chosen-by-the-host-media_prompts-switches-the-console-prompts)), and output is buffered and drained per slice;
  - the guard: before rewinding, `WebMachine` reads the `IN` that raised, from the opcode at `PC - 1`; its port is the value the `IN` itself resolved: the immediate operand, or for the register form the port register read after the CPU advanced PC past the opcode (so when the port register is `PC`, the port is that advanced PC, as `IN a, #pc` resolves it). A port other than `0` raises `RuntimeError`, so a `NeedInput` from any other device is a loud failure. The unit test uses a fake device on another port to check this;
  - `step(n)` returns `running`, `wait` or `halted`; `halted` is sticky; `n < 1` raises `ValueError`; an exception propagates and the buffered output is kept for `drain()`;
  - `WebMachine.at_prompt()` requires `wait` and checks the read loop and saved buffer together. The shell uses the loop from `bdos7.map` with `0xfa52`. The ROM loop from `bcos.map` uses `var_promptbuf` for the monitor or `0x0dd2` for a legacy shell.
  - `insert_disc` and `insert_tape` are allowed only at a prompt, otherwise `MediaNotAllowed`. This is the rule that keeps a disc or tape from changing under a running program;
  - the ROM and the discs are host-side inputs. The machine is built from them with `WebMachine(rom, readstr_loop, promptbuf, disk_a, disk_b, tape, random_seed)`.
- **Trade-offs:** the rule holds only while the keyboard is the one deferred read. A new device that needs host input must complete synchronously or get its own decision. Prompt detection reads `READSTR`'s stack frame, so a change to that frame layout breaks `at_prompt`; the e2e module `src/tests/test_e2e_web.py` checks it on the real ROM. The guard is a runtime check, and the unit test in `src/bc64/tests/test_web.py` covers it. Builds on [G8](#g8-no-interrupts-devices-are-polled-through-status-ports): no interrupts, so the wait is a polled, resumable stop and not a callback.

### E20. Out-of-range addresses and non-byte values stop the CPU cleanly; the bus never wraps (owner to confirm)
- **Purpose:** a bad address or value must neither corrupt memory silently (a negative address that indexes from the end of memory) nor end the emulator with a Python traceback. The bus refuses it with one readable error, and the CPU stops cleanly, as it does for a bad stack access ([E4](#e4-the-cpu-stack-is-tagged), [E10](#e10-a-zero-divisor-sets-o-and-the-cpu-goes-on-an-unknown-ext-sub-opcode-stops-it-cleanly)). Issue #63.
- **Rationale:** #7 kept `MemBus` a plain bytearray and left the bounds to the CPU and the DMA. Those wrap where the architecture says so (PC, register pairs, frame forms, the floppy DMA), and the stack already stops cleanly on a bad access. A bus-level wrap would act only on a bug and hide it, and a 16-bit wrap has no meaning on a bus whose size is not `0x10000` (the test buses are `0x100`). A value mask would silently give `psh pc` and `mov #pair, pc` a new meaning that no ISA decision defines. So the bus refuses, and the CPU stops, as #7 and E10 chose for other bad accesses. The owner is asked to confirm this choice.
- **Usage:**
  - `MemBus.read_byte` and `write_byte` (`src/bc64/bc64_mem.py`) refuse an address outside `0 … size-1` (negative addresses included) and, for a write, a value outside `0x00–0xff`. The bus never wraps or masks. When both are bad, the address is reported.
  - The refusal is one exception, `MemoryAccessError` (a plain `Exception`, not an `IndexError` or `ValueError`), with attributes `kind` (`read` or `write`), `addr` and `value` (`None` for a read). Its message is `read outside memory at 0x…`, `write outside memory at 0x…`, or for a value fault `write of 0x100 at 0x10 is not a byte` (Python `hex()` form: `hex(0x100)` is `0x100`, and the address is in range on a `0x100` bus). Valid accesses behave as before.
  - When an instruction's memory access is refused, the CPU stops cleanly. It prints one line to stderr and to the debug trace, `MEM at XXXX: <message>, CPU stopped`, where `XXXX` is the PC at the fault and is not rewound. It sets `kill`, with no traceback and no CPU stack dump. A headless run writes `bc64.dmp` and exits 0; the web machine shows `halted`. A refusal raised while the CPU's own "not taken" fetch runs ends in the same stop.
  - A refusal outside an instruction (`import_rom`, a host or test call to the bus directly) is not converted. It propagates to its caller with its readable message.
  - The CPU recognises a `MemoryAccessError` only on its existing exception path (the miss path, Decision 3 of #63): a valid instruction does no extra work, and the bus's own check is the only hot-path cost.
  - The CPU's own wraps are unchanged. The floppy DMA still masks its address to `0xffff` and its value to `0xff` (E4 and #7), and the stack stops (`PSH`, `POP`, `CAL`, `RET`) keep their checks.
  - On the 64 KB machine no program can reach a bad address. The only reachable bad value comes from `psh pc` and from `mov #pair, pc` while PC is above `0xff`. Both used to crash the emulator with a traceback (exit 1) and now stop cleanly (exit 0). No tracked source uses either form at planning time.
- **Trade-offs:** the stop is the stated limit that a stop cannot undo work already done by the instruction, because the fault is found inside the access (the rewind would need per-instruction state). The partial effects are these:
  - `psh pc` (PC above `0xff`): the push tag is written at `SS:SI - 1`, `SS:SI` does not move, and PC stays on the `PSH`;
  - `mov #pair, pc` (PC above `0xff`): PC has already moved past the 2-byte instruction, so PC is on the next instruction and memory is unchanged;
  - on a small test bus, a `CAL` may already have written its frame before it fetches past the end.
  The #7 stack stops and the E10 stops keep their "nothing changed, PC on the instruction" guarantee. A stop hides the problem from the running program, but the stderr line and the dump show it. The hot path pays about 10 ns per bus call in a trial measurement (a comparison for a negative address, plus the bytearray's own check turned into the error); the final measurement is recorded in the PR.

### E21. Tool windows pull read-only snapshots; the worker owns the armed stop address (#271)
- **Purpose:** a debug view of the web console must cost nothing while it is closed, must never change the machine, and a stop address must not slow the normal run.
- **Rationale:** the page has no timer and the worker keeps no list of windows, so a closed window cannot cost speed by construction. One call per instruction from `WebMachine` is about 15 times slower than a slice, and a comparison in the fast loop would slow every run, so the stop address has a loop of its own. Writing a stop byte into guest memory is refused, because the guest could read or overwrite it.
- **Usage:**
  - A window sends `snapshot` with its `view` when it opens and once per `state` message that is not `running`; the worker answers between slices from `WebMachine.inspect_<view>()`, which is read-only (no register, memory, key, output or status changes), returns plain values and works in every state.
  - A failing snapshot gives a notice and never the machine-error path; looking at the machine must not stop it.
  - The caller passes the stop address on each slice (`WebMachine.step(n, stop_at)`, status `"stopped"`); the machine stores no target. The worker keeps the armed address beside its `paused` flag and posts it as `run_to` in `state`.
  - *Step* and *Run to* with an address are accepted only while the machine is paused or waiting; the cancel (`run_to` with `null`) is accepted in every state. An armed address survives a wait for a key and is cleared by Pause, Resume, Reset, a halt, a run error, a cancel, the stop itself and a new *Run to*. Closing a window with an address armed sends the cancel.
  - After a *Step* and after an address stop the worker reads the drives back and checks the changed discs before it posts the state, because one `OUT` can write a sector or eject a disc.
  - *Step* on a keyboard `IN` with no key queued executes nothing (E19: the `IN` cannot complete) and says so in a notice.
- **Trade-offs:** the window does not refresh while the machine runs (live values would need polling). The decoder (`bc818x_disasm.py`) is not a disassembler tool: one instruction, no listing, no labels.
- **Related:** E19 (the keyboard wait and rewind), G14 (the ISA table), the owner's rule of explicit over hidden state.

### E22. Opt-in stack marks (#304, #307)
- **Purpose:** measure bdos and program stack use without changing guest code or adding checks to normal execution.
- **Rationale:** `--stack-marks FILE` installs wrappers on the first-byte handlers for `psh`, `cal`/`clr`, `ret` and `E6`. They read registers after a successful instruction. Without the option the decode table stays untouched.
- **Usage:**
  - ABI v2 mirrors `sys_stackhead` in `xsxi`. Observe `mov xsxi, pp` to see head changes without watching every store or looking up the cell in each image. Heads below `0x4000` belong to bdos, heads at or above it to the program.
  - A call to `0x4000` after the kernel starts at `0x0280` in bank 7 opens a program window. A call to `0x0008` with `F = 0x37` opens a bdos window. Ignore the repeat from common code. A return above the saved level closes each window it leaves, including on fatal escape.
  - At the first head write the image is still intact. Match its exclusive end and CRC-32 against the built `.prg` files because tests can reuse a disc name for a different image.
- **Trade-offs:** the marks depend on the current memory map and call convention. The bc8183 lacks `xsxi`. Observed depths cannot bound recursion on other inputs.
- **Related:** G2, D13, D19, [measurement method and results](../../01-emulator.md#bdos-size-and-stack-depths).

### E23. The memory bus chip (#305)
- **Purpose:** give `bc128` 128 KB of RAM while keeping the bc8186's 16-bit addresses and the legacy boot layout.
- **Rationale:** port `0x6` controls slots 0 and 1, port `0x4` slots 2 and 3. This leaves `0x7` for the
  proposed serial port and puts the proposed tick counter on the clock port `0x3`.
- **Usage:**
  - Each slot spans 16 KB. The high nibble selects the first slot of the pair and the low nibble the second.
    Reset reads `0x01` and `0x23` respectively. `F` keeps a slot. Other values wrap modulo the fitted bank
    count (eight). Reads return the effective numbers so software can save and restore the mapping.
  - The CPU and floppy DMA see the same 64 KB window. Before refilling changed slots, `BankedMemBus`
    saves the affected live banks, including a bank about to appear in a second slot. This preserves swaps
    and aliases. Use `read_bank` for a current copy because a mapped bank's backing store can be stale.
  - ROM protection follows physical bytes from the reset mapping. This catches writes through every alias
    and lets ordinary RAM occupy the old ROM addresses. Diagnostics retain the CPU address.
- **Trade-offs:** copying at remap costs time and an extra 64 KB but keeps fetches and loads direct (E3).
  While any bank is shared, the same window switches to `_SharedWindow` in place. Stores then pay for
  mirroring so every alias sees the change at once. The two window classes must keep compatible layouts.
  Reserving `F` limits the protocol to 15 banks. Empty ports raise `KeyError` on the flat machines, so
  software must know the chip is present before reading it.
- **Related:** E1, E3, E20, G20, [D24](#d24-bdos-on-bc128-306), [memory bus chip](../../01-emulator.md#memory-bus-chip).

### E24. One floppy geometry for both drives (#40)

- **Decision.** `FloppyDriveV1` uses its instance geometry for range checks, file offsets
  and blank images. The default stays 128 × 16 with 128 bytes per sector (D20).
  Port `0x8` still takes a track byte and a sector byte.
- **Usage.** Set both drives with `bc64.py --floppy-geometry TRACKSxSECTORS` and use
  `ftool --geometry TRACKSxSECTORS` before the disc command. Use decimal tracks 1–255
  and 16, 32, 64 or 128 sectors per track. The emulator rejects the option with `--no-floppy`.
  Manifest `at=T/S` always means linear sector `T × 16 + S`, so one manifest works for both builds.
- **Limit.** Geometry is a build constant in bdos and the loader (D27). A mismatch between
  that build, the image and the drives is not detected. Only `test_e2e_geometry` built and
  booted 80 × 32 in the emulator. No shipped disc uses it.

---

## Assembler (`src/bc81asmc/`)

### A1. Grammar as parsy combinators; one AST dataclass per instruction with its own `emit`
- **Purpose:** adding an instruction is local and testable.
- **Rationale:** a parser-combinator grammar is compact. Putting encoding in the AST node
  keeps syntax and encoding side by side.
- **Usage:** a new instruction is:
  1. a grammar rule in `bc81asmc_grammar.py`, added to the `mnemonic` / `mCLC` alternatives
     (more specific forms first);
  2. a dataclass with `emit()` in `bc81asmc_ast.py`;
  3. constants matching `bc8183_cpu.py`;
  4. grammar tests in `bc81asmc_tests.py`.
- **Trade-offs:** parsy error messages are poor; the order of alternatives matters.

### A2. Two passes with placeholder fix-ups; `.def` constants share the label namespace
- **Purpose:** forward references without a symbol pre-scan.
- **Rationale:** emitting placeholders (`0xfa`) and patching them in pass 2 is the
  simplest way to handle forward references.
- **Usage:**
  - label operands are recorded as `(addr, label, kind)` with kind `hi`, `lo`, `lorel`
    or `rel15`;
  - out-of-range relative targets are positioned errors (A6);
  - `.assert` lines are evaluated in pass 2, after the patching, so they may use forward references (#8);
  - `.def` gives fixed external addresses (e.g. `os_metacall`, `bdos_bootaddr`) and is
    referenced like a label, `:name`; it shares the label namespace, so a repeated name is
    an error (A6).
- **Trade-offs:** label operands must be byte-aligned (no half-emitted nibble). There are no
  expressions like `label+1`.

### A3. A deliberately minimal language: no macros, no expressions
- **Purpose:** keep the assembler trivial and its output predictable byte for byte.
- **Rationale:** high-level structure belongs in the B compiler. The assembler is a
  near-1:1 mapping of the encoding.
- **Usage:**
  - the only directives are `.org`, `.db`, `.mv` (label → register pair), `.def` and `.assert`;
  - `.assert` is the one exception to "no expressions": it is a build-time check, not an expression
    language. It compares two operands (a `:name` or a literal, no arithmetic) and emits no bytes (#8);
  - lowercase only;
  - fixed-width hex: `0xHH`, `0xHHHH`, `#0xH`;
  - generated `.basm` must follow the same rules;
  - `.db` also takes `hi(:name)` / `lo(:name)` operands, one byte of a label address each (A12).
- **Trade-offs:** verbose hand-written asm, and idioms like `xor a` + `jmp z` for
  unconditional jumps.

### A4. One `.org`, contiguous output, one output format (`.btap`)
- **Purpose:** the assembler knows nothing about where its output ends up.
- **Rationale:** tape is the native medium of the machine. Conversion to ROM or disk sectors
  is a separate concern (`ftool.py`).
- **Usage:** a source file has a single `.org` at the top. The output is always `<name>.btap`
  (preamble + one byte per bit). Use `ftool btap2bin` for raw binaries.
- **Trade-offs:** `.btap` is 8× the size of the code; no sections or multiple segments.

### A5. Operand notation: pairs are concatenated, `#` dereferences, `:` references a label
- **Purpose:** read operands at a glance in both hand-written and generated code.
- **Rationale:** the CPU only addresses memory through register pairs. Naming the pair
  (`csci`, `dsdi`, `sssi`, `af`) makes that explicit.
- **Usage:**
  - `mov a, #dsdi` (memory), `mov #csci, a`;
  - `cal :label`, `jmp z, csci`;
  - port operands use `#` too: `in a, #ci`, `out #cs, a`.
- **Trade-offs:** `#` means both "memory" and "port" depending on the instruction.

### A6. Errors are positioned `file:line:col` diagnostics on stderr; parsing stops at the first syntax error, later passes collect
- **Purpose:** a user error names the place in the source it is about, so a generated `.basm`
  of thousands of lines can be debugged without counting characters.
- **Rationale:** the `file:line:col: error:` form is the GNU/gcc one, and 1-based lines and
  columns match editors, so terminals and IDEs can link to it (D1). parsy's `many()` cannot
  resume after a failed line without restructuring the grammar, so a syntax error stops the run
  (D2). Once parsing succeeds, both passes run to the end, so every undefined label shows up in
  one run. Duplicate labels and `.def` names are errors rather than "last one wins" (D3): the two
  duplicates in the committed sources were renamed, and every `.btap` stayed byte-identical.
  Diagnostics go to stderr; progress lines stay on stdout (D7).
- **Usage:**
  - the header is `<file>:<line>:<col>: error: <message>`, followed by the source line and a `^`
    caret; a tab counts as one column;
  - new checks report through `bc81asmc_diag.py` (see `src/bc81asmc/CLAUDE.md`);
  - a failed `.assert` is an `assertion failed: <l> <op> <r> (0xLLLL <op> 0xRRRR)` diagnostic at the
    first non-blank character of its line, reported with the other pass-2 errors (#8);
  - exit status `1` on any error, and no output file; `--verbose` adds the traceback after the
    diagnostics (`docs/02-assembler.md`, Errors).
- **Trade-offs:** only the first syntax error is shown per run. A duplicate definition now fails
  the build until it is renamed. The renamed first definition of `strnextword` was kept as dead
  code until #82 removed it (see D9).

### A7. 16-bit register-pair ops take an implied second pair; the assembler enforces it
- **Purpose:** a 16-bit register-register instruction must not suggest that it adds a pair it does not add.
- **Rationale:** the encoding `5F k8 pq` carries two pairs, but the CPU reads only the first (`p`)
  and derives the second: `csci` → `dsdi`, `dsdi` → `csci`, `af` → `csci`. The owner decided
  (#57, 2026-11-19) to keep the CPU as it is: the implied pair is part of the ISA. Before this,
  `add csci, af` assembled silently and added `dsdi`. The assembler now requires the written
  second operand to be the implied pair, so the source says what the CPU does.
- **Usage:**
  - write the implied pair: `add csci, dsdi`, `sub dsdi, csci` (`af` is not a 16-bit pair: every 16-bit
    ALU op with destination `af` is rejected, see A8);
  - any other second operand, and any unknown pair name in a 16-bit form, is a `cannot encode`
    diagnostic with no bytes emitted (`docs/02-assembler.md`, Errors);
  - BASM's encoder must apply the same rule when it exists (`docs/06-bcc64.md`).
- **Trade-offs:** the second nibble is now redundant, and a program that wrote `add csci, af`
  to mean `dsdi` must be changed to `add csci, dsdi`. No CPU change, so no emulator behaviour moves.

### A8. Every 16-bit ALU op on af is rejected: the assembler says why
- **Purpose:** `af` holds the flags in `F`, so a 16-bit ALU result written to it would overwrite them.
  The assembler refuses every 16-bit ALU op with destination `af` and says why, instead of a generic
  parse error (`inc af`) or a silent encoding (the other ops, #58).
- **Rationale:** the owner decided on #66 (2026-11-20): "reject with clear message - they makes no sense
  as they will destroy f register". The same day, mid-run (A1): "make other arithmetic blocked on af".
  So the rule is not limited to `inc`/`dec`: it covers `add sub mul div mod and or xor shl shr not` and
  `inc`/`dec`, in immediate and register forms. The binary group (`and or xor shl shr not`) is included
  too, because the reason (the result overwrites `F`) is the same for all of them. Before this, `inc af`
  did not parse: the 8-bit `inc a` matched and the `f` was left over as a syntax error.
- **Usage:**
  - write `inc a` / `dec a` for the 8-bit form, or a pair `csci` / `dsdi` for the 16-bit one;
  - any 16-bit ALU op with destination `af` is a `cannot encode` diagnostic with no bytes emitted
    (`docs/02-assembler.md`, Errors). The `af` check runs before the implied-pair rule, so
    `add af, dsdi` reports the `af` rejection;
  - `af` stays valid in the non-ALU forms (`psh af`, `pop af`, `mov`, ...);
  - BASM must apply the same rule when it exists (`docs/06-bcc64.md`).
- **Trade-offs:** `af` is no longer a 16-bit pair in the assembler, so A7's `add af, csci` is gone (A7 is
  updated). No CPU change: the emulator still runs a hand-encoded `5F AD 10` / `5F AE 10` (the pair nibble
  of `af` is 1), so only the assembler refuses to produce it. PR #140 (#58, open, not on master) says the
  assembler accepts `af` as a destination; that sentence must change when one of the two merges after the other.

### A9. clr af is rejected: the call offset would include the flags
- **Purpose:** `clr pair` is the relative call by the pair value (`A1 pq`). The assembler rejects `clr af`, and any other operand that is not a full pair, with a positioned `cannot encode` error that says why, instead of the generic message of the driver's fallback for the `KeyError` that `CLR.emit` used to raise.
- **Rationale:** `clr` is the relative call, not "clear". The owner's issue comment of 2026-11-22 ("to be consistent clr af should be allowed albeit it may not zero the f register") read `clr` as clear; it was withdrawn the same day ("yes it is a relative call, disregard the comment"). A relative call by `a:f` would take its offset from `a` and `f`, and `f` holds the flags, so the target is unpredictable. Same reasoning as A8.
- **Usage:**
  - the register forms of `clr` take the pairs `csci`, `dsdi` and `sssi`; `clr :label` is unchanged;
  - `clr af` is a `cannot encode` diagnostic that gives the reason; any other non-pair (`clr aci`, `clr ssci`) reports `'aci' is not a pair for clr (use csci, dsdi or sssi)`. No bytes are emitted for the line, and assembly goes on (`docs/02-assembler.md`, Errors);
  - `cal af`, `jmp t, af` and `jrx t, a` / `jrx t, f` are rejected the same way since #160 (A16);
  - BASM must apply the same rule when it exists (`docs/06-bcc64.md`).
- **Trade-offs:** no CPU change: a hand-encoded `A1 1B` still runs and calls relative to `A:F`, so only the assembler refuses to produce it. Odd concatenations such as `clr ssci` that used to assemble are now errors; no repo source used them, so no program changes bytes.

### A10. One `.org`, before any code or label
- **Purpose:** an assembled image has one start address, and its header, labels and fix-ups all agree on it.
- **Rationale:** code is emitted contiguously, so a second `.org` could only shift addresses. Fix-ups were
  patched at `addr - startaddr` of the last `.org`, which overwrote earlier code and left the `0xfa`
  placeholder in place with no error. The `.btap` header also took its load address from the last `.org`.
  The owner decided "reject second org" on 2026-11-22 (issue #65, option 2): a second `.org` is an error,
  not a shift.
- **Usage:**
  - a source has at most one `.org`, and it must come before the first emitted byte and before the first
    label. Comments and `.def` may come before it. A source with no `.org` starts at 0x0000;
  - a second `.org` is reported as `duplicate .org (first .org at line n); use .org once, at the top`, and a
    `.org` after code or a label as `.org must come before any code or label`, both at the `.org` line
    (`docs/02-assembler.md`, Errors);
  - BASM must apply the same rule when it exists: object files allow `.org` only on the
    first line (`docs/07-toolchain-design.md`, "The assembler (BASM)").
- **Trade-offs:** no multi-segment sources. Nothing in the repo used them: a full rebuild with the fix-ups
  patched correctly gave no output difference.

### A11. out #r, imm encodes Dr HH; the port register must be a, ci or di
- **Purpose:** `out #r, 0xHH` assembles to the CPU's 2-byte immediate form `Dr HH` (port `r` gets the value `HH`), and the assembler rejects every port register the form cannot name, with a positioned `cannot encode` error, instead of the old nibble layout.
- **Rationale:** the owner decided on #11 to fix the instruction, not reject it: the CPU already implements the immediate form, so the CPU is the reference and only the encoder changes. The 3-bit port field can only name `a` (1), `ci` (4) and `di` (5). `cs`, `ds`, `f`, `si`, `ss` and `pc` have numbers of 8 or more; a number >= 8 would set bit 3 and silently turn the instruction into the register form `out #r, r2`, so they are rejected (same reasoning as A8 and A9). The immediate form sets no flags, while the register form sets `Z`/`N` and clears `C`/`O`; both are documented in `docs/01-emulator.md`. No shipped source used the form, so every build is byte-identical.
- **Usage:**
  - `out #a, 0xHH`, `out #ci, 0xHH` and `out #di, 0xHH` encode `D1 HH`, `D4 HH` and `D5 HH`;
  - `out #cs, 0xHH` (and `ds`, `f`, `si`, `ss`, `pc`) is a `cannot encode` diagnostic that gives the reason, and no bytes are emitted for the line (`docs/02-assembler.md`, Errors);
  - BASM must encode the same way when it exists (`docs/06-bcc64.md`).
- **Trade-offs:** no CPU change: a hand-encoded `D0 xx` still decodes with port register 0, so only the assembler refuses to produce the other forms. The register form `out #r, r2` (`D8 r r2`) is unchanged.

### A12. `.db` takes `hi(:name)` and `lo(:name)`: one byte of a label address
- **Purpose:** let a `.db` line hold a single byte of a label's address, so generated or hand-written raw bytes can mix opcodes with address halves (the compiler's raw-byte `asm` statement, #120, passes the same spelling through).
- **Rationale:** `.db :name` only emits both bytes, and `.mv` only loads a register pair, so a lone address byte could not be expressed. The new forms are operands, not an expression language: A3 stays (no arithmetic, no `:label+n`). They reuse the hi/lo emission `.mv` already has, so they resolve in pass 2 like `.db :name` and `.mv`.
- **Usage:**
  - `.db hi(:name)` emits the high byte, `.db lo(:name)` the low byte; lowercase, blanks inside the parentheses allowed;
  - `name` is a label or a `.def` constant, forward or backward; an unknown name is the same positioned `undefined label` diagnostic as for `.db :name`;
  - they mix with `0xHH`, `'text'` and `:label` in one `.db` line (`docs/02-assembler.md`).
- **Trade-offs:** one more operand form in the grammar; nothing else (no arithmetic on the result).

### A13. `#include`, `#define` and `#link` are a pre-pass; names are resolved in numeric operands
- **Purpose:** let assembly source share named constants (device ports, addresses, masks) through B-style headers,
  using `#include` and `#define` as B does (issue #114, roadmap step 32).
- **Rationale:** a line pre-pass, not text substitution. The operand width is known only to the parser, because
  the literals are fixed-width hex, and B's decimal and char forms are not assembly syntax, so substituting text would
  need width-aware rewriting or a looser grammar. An included file is a B header: it carries defines, includes
  and links, its prototypes are skipped and assembly code is never included (modules are linked from #115). `:name` is
  never replaced, which differs on purpose from B's `asm` strings (C10). A value is checked only where a name
  uses it, a define takes effect in reading order, and a redefinition warns with the last value winning.
  Include paths are relative to the main file's directory at every level, with no depth limit, and a cycle is an error.
  `#link` is recorded for `--obj` and changes no output. Register and pair names cannot be defined.
- **Usage:**
  - `#include NAME` reads a B header; `#define NAME value` names a number (decimal, `0x` hex of any digit count, or a
    `'c'` char) that can stand where an operand takes a number; `#link NAME` records a module;
  - a directive line emits nothing and has no address, and line numbers are unchanged (`docs/02-assembler.md`).
- **Trade-offs:** one more line kind in front of the grammar; names are not expanded in strings, comments or labels, so
  a label-like constant needs a `.def`; a bad value is reported at its use, not at its `#define`; a header cannot hold
  code.

### A14. `--obj` writes BOF v2 object files; names are classified after a layout pass, declarations in any order
- **Purpose:** make `bc81asmc --obj file.basm` write a relocatable `file.o` in BOF v2 (G15), the byte-exact reference
  that BASM (phase 2) must reproduce and the input of `blink.py` (#117) (issue #115, roadmap step 33). Changed by #188: the
  object is written in two passes, on the host and in BASM2, so it is smaller and the declaration order rules are gone.
- **Rationale:**
  - one shared module `src/bof.py` holds the writer, the reader and the dump, so `blink.py` and `bc --obj` (#121) use
    the same code (the ISA module, G14, is the precedent);
  - the module name and the `NEED` names are upper case (BFS names, doc 07's `HELLO.O`); symbol and section names keep their case;
  - code before the first `.sect` goes into an implicit `SECTSTAT` named after the module, so any plain `.basm` makes a
    usable object; an `.org` file is one `SECTABS` section, and `.sect` there is an error;
  - **names are classified after a layout pass, declarations in any order** (changed by #188; before it `.global`/`.extern`
    had to come before any use or definition of the name and a `.def` before its first use, because BASM read the source
    once). The host classifies after its flat pass 1; BASM2 reads the `.BAI` twice, read 1 sizing every statement and
    classifying the names, read 2 writing the records. No BOF change, no version bump: G15 already allows a subset of
    `LABEL` records and bytes filled in place. The remaining declaration errors stay (both `.global` and `.extern`, a
    defined `.extern`, a `.global` never defined, duplicates);
  - **fills**: a reference to a local label is filled in place when its value is final: a relative jump (`jmr`, `jrx`,
    `clr`) to a label of the same section (a relocatable section moves as a whole; out of range is an assembler error with
    the flat wording), and every reference to a local label in an `.org` file (one absolute section; owner comment on #188).
    Every other label reference is a fix entry. References to `.global`/`.extern` names stay `EXTRN` fixes, also within one
    section (`EXTRN` numbered at first use); a local `.def` is resolved in place, as in a flat build;
  - **`LABEL` only where needed**: a local label gets a record only when a remaining fix targets it, numbered 0, 1, 2 … in
    definition order. Other labels write nothing and do not split the `CODE` record;
  - `de`, `ad` and `ab` records flush the open `CODE` record too (a clarification of G15's writing rules, no layout change);
  - `.assert` naming a label is evaluated in an `.org` file and skipped with a warning in a relocatable module (the
    address exists only after linking; the linker checks the image end);
  - `.global`, `.extern` and `.sect` are no-ops without `--obj`, so every flat build is byte-identical and a runtime
    source with `.sect` lines can still be pasted into one;
  - no assembler syntax for `ad` records: no `.basm` uses `#code`/`#heap`/`#codelimit`, and #121, the first producer, adds
    what it needs;
  - `bc81asmc --dump file.o` is the dump command (the reader lives with the writer), not an `ftool` command.
- **Usage:**
  - `bc81asmc --obj file.basm` writes `file.o` and no `.btap`; it cannot be combined with `--lst` or `--map`;
  - `bc81asmc --dump file.o` prints one line per record (`docs/02-assembler.md`, "Object files (`--obj`)").
- **Trade-offs:** BASM2 needs two reads of the `.BAI` (more emulator time) and extra name fields (a smaller name table);
  a relative jump to a local `.def` needs an `.org` file; an `.assert` on a label in a relocatable module is not checked until linking
  (a warning marks it); `ad` records cannot be produced from assembly yet (A15 adds the source form).

---

### A15. `#code`, `#heap` and `#codelimit` lines write `ad` records with `--obj` and do nothing in a flat build
- **#367.** The same assembler rules apply to `#stack` (kind 3) and `#overlay` (kind 4), C35.
- **Purpose:** let `bc --obj` (#121) pass the B program's `#code`, `#heap` and `#codelimit` addresses on to the linker
  as `ad` records (G15), so that the object file carries them as the B compiler's directives do (issue #121, D6).
- **Rationale:**
  - the spelling is the B compiler's (`#code ADDR` with `ADDR` read as hex, `0x` optional, either case, up to `0xffff`), so
    a line means the same in a `.b` file and in the `.basm` that `bc` writes from it;
  - the lines are pre-pass lines, like `#link` (A13): they are blanked to `;` and keep every line number, so a flat
    build assembles to the same bytes with or without them, and no flat output changes (`code_size.py --check`);
  - one `ad` record per line, in source order, repeats included: the linker sees the same sequence the source gave, and
    the record carries no meaning beyond its kind and value (`ADDR_CODE`, `ADDR_HEAP`, `ADDR_CODELIMIT`, `ADDR_STACK`, `ADDR_OVERLAY` in `src/bof.py`);
  - a malformed line is a positioned error in both modes, like a bad `#link`, so an object never silently drops one;
  - the records are placed with the `NEED` records by line, so a relocatable module's record order follows its source;
  - supersedes the note in A14 that `ad` records have no assembler syntax.
  - identifiers may start with `_` (A2, T5), so an object can reference the linker symbols `__end`, `__heap` and `__stack` (G17) with `.extern` and `:name`; flat builds are unchanged.
- **Usage:**
  - `#code 0x4000` and `#heap 0xd000` in a program or `#codelimit 0x3ad0` in the kernel give `ADDR` records in `bc81asmc --dump file.o`.
  - the syntax and the error text are in `docs/02-assembler.md`, "Address directives".
- **Trade-offs:** the assembler does not check that the addresses make sense (a `#heap` below `#code`, or a
  `#codelimit` past the heap): that is the linker's check (`blink.py`, "conflicting" and "image end" errors), not the
  assembler's, so a bad value reaches the `.o` and fails at link time.

---

## Compiler (`src/bc/`)

### C1. The compiler emits readable assembly text, not binary
- **Purpose:** the generated code can be inspected, diffed and hand-checked.
- **Rationale:** reusing the assembler avoids a second encoder, and `.basm` output doubles
  as documentation of the code generation.
- **Usage:** `bc.py` writes `.basm` (and `.genb`, the preprocessed source, with
  `--verbose`); `./bcc` chains it with the assembler. When debugging, read the `.genb` and
  the `.basm`, not just the `.b`.
- **Trade-offs:** two tool invocations per build; both grammars must agree on syntax.

### C2. Variables live on a software stack; the CPU stack holds only return addresses and temporaries
- **Purpose:** support recursion and many locals despite an 8-bit stack index and tagged
  frames.
- **Rationale:** CPU stack frames are 2–3 bytes per item (E4) and awkward to index.
  A separate stack (`sys_stackhead`, after the program image) with offset-based helpers
  is compact.
  The calling convention built on it is frozen as an ABI in G16.
- **Usage:**
  - the callee moves `sys_stackhead` forward by its own frame size in its prologue and back
    before `ret`; a call stores the arguments at `sys_stackhead` +n and `cal`s, with no move
    (nested calls shift by the bytes already stored, G16);
  - access goes through `stackvar*` helpers, using short-offset forms when the offset is
    under 127;
  - every inner `{ }` block is a compile-time scope (#212): its locals take the next free frame slots after those live in
    the enclosing scopes and give them back on close, so disjoint blocks share slots; entering or leaving a block emits no
    code; F is the high-water mark of this in-order allocation, computed before the body;
  - an inner declaration may shadow an outer local or parameter, and the outer name is visible again after the block;
    the compiler prints one warning on stderr for it (`variable x shadows an outer variable` or `variable x shadows parameter x`,
    #212 D6) and compiles and runs exactly as before;
    redeclaring a name in the same block is an error, and a block local used after its block is `Undeclared variable`.
- **Trade-offs:** each variable access is a subroutine call; the stack space isn't bounds
  checked.

### C3. Everything is evaluated as 16 bits; types only set storage width
- **Purpose:** a single code path for all expressions.
- **Rationale:** the bc8183 16-bit ALU makes word arithmetic as cheap as byte arithmetic, and
  type checking would add a lot of compiler code.
- **Usage:**
  - `byte` stores the low byte on assignment;
  - comparisons are unsigned;
  - there are no implicit conversions or type errors;
  - results of logical operators are `0`/`1` (`||` excepted: it's a bitwise OR).
- **Trade-offs:** no signed arithmetic and no type safety; mistakes show up at run time.

### C4. Code size is the optimisation metric; prefer native bc8183 instructions over runtime calls
- **Purpose:** fit bdos and the apps in a small address space (G2).
- **Rationale:** `history.txt` tracks every optimisation as bytes saved (e.g. bdos
  14339 → 13063).
- **Usage:**
  - emit native `add/sub/mul/div/mod/and/or/shl/shr csci, dsdi`;
  - load constant right operands straight into `dsdi`;
  - short-circuit comparisons with 0;
  - use relative `clr`/`jrx`;
  - measure any codegen change by the size of `bdos.btap`.
- **Trade-offs:** optimisations add special cases in `bc_ast.py`; test them on real programs
  (bdos, texted).

### C5. Modularity is textual: `#include`/`#define`, one image, no linker
*(Superseded by G16 once programs are linked, phase 3; object mode (`bc --obj`, C13) is the first step; today's flat host builds still work as described here.)*

- **Purpose:** keep the compiler single-file-in, single-file-out.
- **Rationale:** a linker and object format would double the toolchain. Textual inclusion
  is enough at this scale.
- **Usage:**
  - libraries are B source in `src/bdos/` (`std.b`, `stdio.b`, `strings.b`, `stdmem.b`,
    `bdosh.b`), included by path relative to the main file;
  - constants are `#define`s;
  - `#define` is token-based (#19): name = first token, value = rest of line; whole identifiers are
    replaced in code and in the string directly after `asm`, never in other strings, char literals
    or `//` comments; a redefinition with a different value warns and the last one wins;
  - the asm runtime `bc_stdlib.py` is appended to every program, but only the routines the program uses are appended (C9);
  - removing unused code is roadmap step 5; see C9.
- **Trade-offs:** every program is compiled from the whole of every included library, but only reachable functions are emitted (C9); `#define`
  replaces whole identifier tokens in code and in `asm` strings only, not in other strings or comments.

### C6. Compiler output is quiet by default; trace only with `--verbose`, errors are `file: error:` lines on stderr
- **Purpose:** a build of many programs should print one line per program, and a compile error
  should be easy to find among the output.
- **Rationale:** the trace was printed on every run (4,532 lines for `bdos.b`), so it buried
  the one line that matters. Errors use the A6 `file:line:col: error:` form, with the source line and a
  caret since #28 (C34). They go to stderr with exit code 1, the same as the assembler (#14).
- **Usage:**
  - without flags, a successful compile prints one line on stdout, `bc: <infile> -> <outfile>`;
  - `--verbose` prints the trace on stdout, as before, and writes `<name>.genb`;
  - an error or warning is a stderr header, `<file>: error: <message>` (with `:<line>:<col>` once
    known), then the source line and a caret when it is located; the compile exits 1 and writes no `.basm`.
    A traceback is printed only with `--verbose`;
  - a located error gives the original file, line and column, not the preprocessed text (#28, C34);
  - `bcc` runs the compiler without `--verbose`, so it writes no `.genb`.
- **Trade-offs:** `bcc` no longer leaves a `.genb` behind; `bc.py --verbose` gives one. The trace
  keeps its old free-form text, so it is for people to read, not for tools to parse.

### C7. Labels cost no bytes: a label is written alone on its line, with no padding `nop`
- **Purpose:** keep every byte of the image useful, and keep host and BC64 compiler output
  byte-identical.
- **Rationale:** the host wrote `LABELxxxx:  nop` and `F<name>:  nop`, so every label cost a
  byte, and a loop's start label was executed on every iteration (#104). The assembler accepts
  a label on a line of its own (#103), so the `nop` is not needed.
- **Usage:**
  - the compiler writes each jump label (`LABELxxxx:`) and function label (`F<name><id>:`)
    alone on its line, with no instruction;
  - `asm "label:"` lines in the B libraries (`stdio.b`) follow the same rule;
  - `sys_stackhead: nop` keeps its `nop`: that byte is the low byte of the software-stack
    pointer word, not a label carrier;
  - the design page's `.IR` table gives `FUNC` and `LABEL` no code (0 bytes), so BCC3 and
    `bc --obj` start without the `nop`.
- **Trade-offs:** the rule relies on the assembler accepting label-only lines (#103); a
  `.basm` from an older assembler will not assemble. The `sys_stackhead` exception must be
  kept in mind when auditing `nop`s: a grep for `nop` on a labelled line finds only that one.

### C8. `return` is a direct `ret` from any depth; the caller owns the frame; a function ends with one `ret`
- **Purpose:** allow `return` anywhere in a function without an epilogue jump, and emit no dead code.
- **Rationale:** the callee's `FUNC` scope starts at offset 0, so `pop_scope('FUNC')` emits no
  run-time code. The caller moves `sys_stackhead` before `cal` and back after it, so an early
  `ret` skips nothing (#20). A trailing `ret` after a body that ends in `return` was dead code
  (1 B per function), so it is omitted.
- **Usage:**
  - `return e` evaluates `e` into `csci`, then emits the function epilogue (`STACKHEAD -= F`, `csci` kept) and `ret`,
    at any depth (#212: block scopes add nothing);
  - the function epilogue emits `ret` unless the body's last top-level statement is `return`;
  - the callee moves `sys_stackhead` forward in its prologue and back before every `ret` (G16, #211);
  - blocks are compile-time scopes only (#212): entering or leaving one emits no `STACKHEAD` move, so `return` inside
    a block is the same epilogue as anywhere else and skips nothing.
- **Trade-offs:** a body that ends in an `if/else` with returns in both branches keeps its
  trailing `ret` (no flow analysis). Each `return` costs one `STACKHEAD -= F` call (the same code as the
  function's normal exit).

### C9. The compiler emits only code reachable from `main`
- **Purpose:** emit only the code a program can reach, so that unused functions, strings and runtime
  routines take no space (#16).
- **Rationale:** label-reference reachability covers B calls, `asm` strings and runtime calls by one rule,
  and it is the same rule a section-dropping linker (#126 `blink.py`) will apply. Compile-everything-then-select
  keeps kept code byte-identical to what it was before.
- **Usage:**
  - all functions are still compiled, so errors are reported and label numbers do not change; the link step
    (`Context.link_functions`) then keeps only the function chunks (code and their strings) reachable from the
    entry code by `:label` references, in source order;
  - references inside `asm` strings count, and so do labels defined inside them (bdos.b's `main` loads
    `:bdio_call`, defined in an `asm` string of `bdio.b`); `;` comments do not count;
  - the runtime is a list of fragments with dependencies derived from their references (`bc_stdlib.py`, C11); a
    fragment is emitted when kept code references one of its labels, plus its dependency closure, in template order;
  - each fragment is one `.sect` of `src/bc/runtime.basm` (C11).
- **Trade-offs:** a false `:name` match only keeps code. A function reached only by a computed address (no
  label reference) would be dropped: take its address with `.mv rr, :label` in `asm` to keep it.

### C10. Raw-byte `asm` statement and `#link` (syntax only until `--obj`)
- **Purpose:** let B code place exact bytes and name the objects a header needs, without the compiler
  needing an assembler (#120, roadmap step 38).
- **Rationale:** `asm "…"` is text that an assembler on the BC64 would have to parse. A list of numbers and
  label references maps one-to-one to `.db`, so the compiler stays a pass-through. The item set is the one
  07 lists for BCC: no char literals, no expressions (A3).
- **Usage:**
  - `asm item, item, …;` writes one `.db` line in place. Items: a number 0–255 (decimal or `0x`) or a `#define`
    name for one (1 byte); `:name` (2 bytes, high byte first); `hi(:name)` / `lo(:name)` (1 byte). A bad item
    gives `raw asm: …` through `Context.add_error` (C6), and every bad item is reported;
  - labels in items count for the dead-code step (C9), as labels in `asm` strings do;
  - `#link NAME` is accepted and recorded per compile; it changes no output;
  - the `--obj` side is #121, not this decision: `:name` becomes an `ABS16` fixup, `hi(:name)` / `lo(:name)`
    become `HI8` / `LO8`, and each `#link` name becomes a `de` (NEED) record;
  - `asm "…"` is a host-only extension behind `bc --asm-extensions` (C18, #127).
- **Trade-offs:** `'a'` is not an item, so a char byte is written as a number. A `#define` named like a label
  used as `:name` replaces it too (D3, the same as in strings today). `hi`/`lo` in `.db` need the assembler
  to know them (A12).

---

### C11. The runtime is an assembly source, `runtime.basm`, one section per routine
- **Purpose:** keep the runtime routines in one assembly file that `bc` and `bc81asmc --obj` both read, so the
  runtime can be linked as an object (`RUNTIME.O`) and dead-code elimination keeps only the routines a program uses (#116).
- **Rationale:** the runtime was Python strings with a declared dependency list that had to match the text. An
  assembly source is what BASM on the BC64 (phase 2) and the linker need. One `.sect` per routine gives the object
  one section per routine, and deriving the dependencies from the `:label` references removes the list.
- **Usage:**
  - `src/bc/runtime.basm` is the only source of the routines. Edit the `.basm`, not Python. No blank lines
    (`bc81asmc` rejects them);
  - layout: a preamble (a header comment, `.extern sys_stackhead` and `sys_heaphead`, one `.global` per section
    label, except the `os_metacall` `.def`). The first section, `runtime_entry`, holds the bc128
    check and descriptor (D25). The main stub is in `F_main` (C13). One `.sect NAME` follows per
    routine or data label. Flat builds use the check only at `#code 0x4000`.
  - `.global` is each section's own label (the routines, `sys_stdprntf`, `sys_seektmp`), not internal labels such as
    `poke16_ok`, so generated code in another module can call or load them;
  - `bc_stdlib.py` loads the file and keeps its public names; each `.sect` becomes a `Fragment` whose `deps` are the
    other sections whose labels it references (the fixups of the object). The per-program tail (`sys_heaphead`
    data, `sys_stackhead`, `sys_codeend`) stays generated by `bc`, not in the file;
  - the emitted text of every program is unchanged (`python3 scripts/code_size.py --check`);
  - `./buildos` runs `bc81asmc --obj` on the file to build `src/bc/runtime.o` (module `RUNTIME`). The object is
    ignored by git (`*.o`) and not shipped yet. Tests check its structure (sections, globals, externs, fixups against
    the derived dependencies), not its bytes: #188 changes the object format.
- **Trade-offs:** `bc` drops the preamble and the `.sect` lines, so a directive that only `--obj` reads never reaches a
  flat program; the build and the tests are what catch it. A label that is not `.global` cannot be linked from
  another module.

---

### C12. The BC64 toolchain lives in `src/bcc64/`; its shared modules RDR, PRE and BOFW are B include libraries with caller-owned state (#118)
- **Purpose:** one implementation of source reading, preprocessing and object writing for the assembler (BASM, #119) and the later tools, instead of one copy per tool.
- **Rationale:** B has no globals, and a fixed address in a library would collide with the caller's own memory map (D5). So each module keeps its state in a context block that the caller provides, with its size in the header, and the three modules are opt-in includes (D7), not part of `bdosh.b` or `std.b`. The three are B sources, not `.o` modules, because BLINK on the BC64 is phase 3. The host reference (`bof.BofWriter`, `bc.py`'s #19 rule, TextEd's `readLines`) is the oracle for each module's bytes and rules.
- **Usage:**
  - the B sources of the tools that run on the BC64 (BASM, BLINK, BCC) live in `src/bcc64/`, not in `src/bdos/`: they are bdos programs that include the bdos libraries, not part of bdos (owner, 2026-11-30); their e2e tests are the area `bcc64`, documented in `docs/06-bcc64.md`;
  - include order: `std.b`, `bdosh.b`, `rdr.b`, `pre.b`, `bofw.b`; each `X.b` starts with `#include X.h`, and every `#define` and prototype is in the header;
  - each module keeps its state in `RDR_CTX_LEN`, `PRE_CTX_LEN` or `BOFW_CTX_LEN` bytes of caller memory; PRE also takes a define table of caller memory, and the RDR context is at PRE's offset 0; nothing is added to `bdosh.b` or `std.b`;
  - the modules print `NAME.EXT:line: error|warning: text` (the `bc81asmc` form, decimal line numbers) and return a documented error result; the caller stops;
  - PRE replaces defined names outside `"..."` strings, `'c'` char literals and `//` comments, with no exception for `asm` strings; a redefinition with another value warns; PRE does not strip comments, the tool does;
  - BOFW writes the BOF v2 records of G15 through the one buffered write handle, with the same bytes as `bof.BofWriter` for the same calls; `extrn` keeps no name table, so the caller declares each name once and dedupes names itself;
  - the contracts, the limits (80-character lines, 255-byte code units, 3 include levels) and the file-kind rule are in `docs/06-bcc64.md`, "Shared tool modules (RDR, PRE, BOFW)".
- **Trade-offs:** the three modules are only as small as their callers allow: every program that includes one pays for every function it contains (until dead-code elimination, C9, keeps only what is called). The caller owns the memory and must size the contexts. Three include levels are less than the host B sources nest, which is enough for BASM's `.h` includes but not for the compiler passes, which will need more. A plain file whose first line looks like a texted record is read as texted. A BOF file is sector padded after `END`, and readers ignore the padding (G15; owner decision on #118).

### C13. Object mode (`bc --obj`) writes a BOF v2 object through `bc81asmc --obj`, with `F_name` globals; `#include X.b` reads `X.h` and links `X.o` (#121, #126)
- **Purpose:** let a B program be linked with other modules (G15, G17, `blink.py`) instead of being one image, starting with
  one object per source file.
- **Rationale:** `bc` already emits assembly text, and `bc81asmc --obj` (A14) is the one BOF writer (`bof.py`). So object
  mode is `bc` emitting an object-mode `.basm` and the assembler writing the object, with no second writer. Object mode is a
  flag of the compile, so the flat output stays byte-identical and its tests stay as they were.
- **Usage:**
  - `bc --obj file.b` writes `file.obj.basm` beside the source and runs `bc81asmc --obj` on it, which writes `file.o`; the
    module name is the source stem. `--obj` with `--btap` is a usage error;
  - each function defined in the main source file is `F_name`, exported with `.global`. **Include rule (#126):** with `--obj`,
    `#include X.b` (in the main file or in any header it includes) reads `X.h` from the folder of `X.b` instead and adds `X`
    to the `#link` list (first-seen order, no repeats, interleaved with explicit `#link` lines in the order met), so the
    object gets a `de X` record. A `.b` with no `X.h` is not a library but a part of the module and is pasted (C31, #252,
    which replaced the "needs X.h" error); neither file is an error. `#include X.h` is textual, the main file is never rewritten (so `bc --obj X.b` compiles a
    library and exports its functions), and flat mode still pastes the `.b`. This replaces #121's private copies (its D3a): no
    library function is compiled into a program module, each exists once in `X.o`;
  - a prototype without a body, and any other referenced label, is `.extern`; a referenced runtime `.def` constant (such as
    `os_metacall`) is copied as a `.def`;
  - one section per function, `.sect F_name`, holding the code and then its strings. The compiler does no dead-code
    elimination; the linker keeps what a link reaches (G17);
  - `#link` becomes `de`; `#code`, `#heap`, `#codelimit`, `#stack` and `#overlay` become `ad` records;
  - the entry stub is at the head of `F_main`'s section: it sets `sys_stackhead` to `__end` (or `__stack` with `#stack`, C35) and `sys_heaphead` to `__heap`,
    calls `F_main` and returns. The two cells `sys_stackhead` and `sys_heaphead` follow the `ret`, so they are never run.
    `runtime_entry` falls through into the stub;
  - a module that defines `main` must have a `#heap` line (A3): without it the default heap address would lie below program memory
    when the program is linked at 0x4000, so `bc --obj` reports `object mode: a module with main needs #heap` and exits 1
    with no `.o`. A module without `main` is allowed and needs no `#heap`; the linker reports a missing `F_main`.
- **Trade-offs:** a library must have a header, and a program that uses a library's functions declares them through the header
  and the link (a `.b` library may not rely on the program's include order, see D15). The compiler emits the whole of each object, and only the linker's dead-code elimination removes unused code.
- **Replaces:** #121's module-private library copies (D3a) since #126. C5 still describes the flat host build; G16 describes the ABI
  that object mode follows.

### C14. Flat `bc` pastes the used sections of `#link`ed `.basm` modules (#122)
- **Purpose:** move the assembly routines of the B libraries (the 30 functions whose body is only `asm "…"` text and
  parameter loads) into `.basm` modules that follow the frozen ABI (G16). B keeps a prototype for each one, and every
  program keeps its size. Linking every program with blink is #126, which needs #123–#125 first.
- **Rationale:** a `#link NAME` line already names an object for `blink.py` (C13, G15). Flat `bc` reads the same line and
  pastes the sections of `NAME.basm` that a program uses, exactly as it pastes the runtime's (C9, C11). No program changes
  its build until #126, and no second directive has to name the same module.
- **Usage:**
  - in a flat build `#link NAME` reads `NAME.basm`, first in the main source's folder, then in `src/bdos` (D4). If neither
    has it, the line has no effect, as for a `#link` of a B object (D5);
  - a module is parsed like `runtime.basm`: one fragment per `.sect`, and no entry section. Its `.global`, `.extern`,
    `.def`, comment, `#include` and `#define` lines are never emitted. Its `#define` names are substituted in the code, and
    its `#include`s are looked up next to the module file;
  - a function declared without a body whose `F_name` a loaded module exports is called as `F_name`, with no numbered
    label. Two errors: a function with a body whose `F_name` a module also exports, and two loaded modules that export the
    same `F_name`. A malformed module is an error that names the file;
  - after the C9 closure, the kept module fragments join the kept runtime fragments in one closure, and are emitted after
    them, in link order then file order;
  - modules are named `<lib>a.basm`: `stda`, `stdioa`, `stringsa`, `stdmema`, `bdosha`, `bdioa`, `bdosa`, `fddtesta` in
    `src/bdos`, and `basma`, `basm2a` (#125) and `prea` (#249, C33) in `src/bcc64`. Each name is 8 characters or
    fewer, and `std.b` can later become `std.o` without a clash (D2);
  - the `#link` line goes in the `.b` that holds the function's body, not in a header, so two `.b` files that include
    one header cannot define the same routine twice (D3). Prototypes stay in the `.h` files (std, stdio, strings, stdmem,
    bdosh), and in the `.b` for bdio, bdos and fddtest, which have no header (D6);
  - `bc --obj` does not read modules: the prototypes become `.extern`, and the `#link` names are the object's `de` records
    (C13). `./buildos` assembles the bdos modules to `src/bdos/<name>.o` with `bc81asmc --obj`.
    `./buildasm` assembles the bcc64 modules to `src/build/asm/<name>.o`.
- **Trade-offs:** the module routines are hand-written (originally copies of the compiled bodies; since #356 they read their
  arguments with frame instructions, G26), so a change to a B body must be carried into its module by hand, and the size record
  (`scripts/code_size.py`) shows any difference. Until #126 the flat paste is
  how a disc program gets these routines, while the `--obj` build links the module objects, so one routine exists in two
  forms.
- **Bridge:** this is a bridge until #126 links every program with blink. Then the flat paste of modules is no longer needed,
  and the `#link` lines move into the headers as part of that split (D3).
- `printf` joined `stdioa` in #123 (`F_printf`), reading its arguments by the G16 variadic rule.
- The other direction, a module calling a B function, is C17 (#125); the bdio entry stub of `bdioa` is its user (D13).
- **Related:** G16 (the ABI and the `F_name` symbols the routines follow), C13 (object mode), C9 (the dead-code closure),
  C11 (`runtime.basm`, the pattern this copies).
---

### C15. Library B code never reads registers left by a B expression; assembly helpers return one value (#124)
- **Purpose:** keep `stdmem.b` free of `asm`, so that no B code depends on what the compiler's local-variable code leaves
  in registers. Before #124, `malloc` read `dsdi` after `mseek` and stored through an address a local expression left
  there; any change to the runtime helpers could break the allocator silently.
- **Rationale:** a value from assembly comes back as the return value of a call, in `csci` (G4, G16), and B stores it.
  No hidden state passes between helpers: a runtime scratch cell (`sys_seektmp`) or a data cell in the module would make
  the helpers depend on call order and on runtime internals.
- **Usage:**
  - an assembly helper of a library module (C14) returns exactly one value in `csci` and keeps nothing between calls;
    B code stores through `poke16` and never reads a register left by an expression;
  - the allocator's helpers, in `stdmema.basm` with prototypes in `stdmem.b` (#124 D2):
    - `mseeknode(size)` calls the runtime's `mseek(size)` and returns the **node**. Fit case: `mseek` gives `csci` = the
      node, `dsdi` = its next, so the helper returns `csci`. End case: `mseek` gives `csci` = `dsdi` = terminal node + 4,
      so the helper compares the two itself and returns `csci - 4`. No memory cell is kept;
    - `mstackptr()` returns the hardware stack pointer as the calling B function sees it. The `cal` into the helper pushed
      a 3-byte call frame, so the helper adds 3 to `sssi`. `mtotal` then equals the former inline `mov cs, ss` / `mov ci, si`;
  - B derives `mseek`'s second result from the node: `malloc` reads `next = #(node + 2)`. next = 0 is the terminal node
    (end case: the free address is node + 4, the new chunk ends the heap). Otherwise the gap after the node fits
    (fit case: the node is the chunk's predecessor, the free address is next). The runtime's `mseek` comment disagrees with
    its code; the rule follows the code.
- **Trade-offs:** each allocation makes one more call than the inline code, so the programs that allocate grow (the
  size record, `scripts/code_size.py`, shows it). `mseek`'s search is not repeated and the runtime is unchanged.
- **Rejected (#124 D3):** `sys_seektmp`, the runtime's scratch cell (a hidden dependency on runtime internals); a documented
  `mseek` output cell (still global state, and it changes the runtime ABI); a data cell in `stdmema` (hidden state, and it
  breaks the C14 rule that a module has only `F_` sections); a second `mseek` call (doubles the search); the search
  rewritten in B (bigger and slower, not asked for).
- **Related:** C14 (the modules and their flat paste), C9 and C11 (the runtime `mseek`, `peek16`, `poke16`), G4 and G16
  (register and ABI conventions), `docs/05-bdos.md` "Library modules".

### C16. The BC64 assembler is two programs, BASM and BASM2, joined by a binary `.BAI` file (#119)
- **Purpose:** an assembler that runs on the BC64 and writes the same object as `bc81asmc --obj` (A14), each program within
  the 32,640-byte limit of one PRG.
- **Rationale:** the shared base (`std.b`, `bdosh.b`, RDR, PRE and BOFW) alone is 26,677 bytes, so one program with the
  parser and the encoder cannot fit. Doc 07 estimated 25–30 KB for one program; the measured code of the two programs was
  61,128 bytes (BASM 32,377, BASM2 28,751) at #119, before the code-size work of #211–#214; that measurement justified the split. The linked sizes after #198 are BASM.PRG 25,606 + BASM2.PRG 23,790 = 49,396 bytes. Overlays are not available (blink has no overlay support). So the work is cut where the text ends: pass 1
  (`basm`) reads the source and chooses the form of each statement, and pass 2 (`basm2`) writes the bytes and the object.
  The cut matches the pass model of doc 07 (`bcc`, `bcc2`, `bcc3`). The `.BAI` format is the only contract between the
  passes, and it lives in one shared module, `basmi.b`/`basmi.h`, so neither pass touches a record's bytes itself.
- **Usage:**
  - `basm [d:]name` reads `NAME.BAS` and writes `NAME.BAI` on the same drive; `basm2 [d:]name` reads `NAME.BAI` and writes
    `NAME.O` on the same drive, then deletes `NAME.BAI`. No argument prints the usage. Both are silent on success;
  - an error prints `NAME.EXT:line: error: text`, stops at the first error and deletes the unfinished output. After a
    `basm2` error `NAME.BAI` stays, so the pass can be run again;
  - the form table is only in pass 1 and the encoding table only in pass 2, so a syntax error is found before pass 2 runs
    and pass 2 needs no text parser. `.assert` is written by pass 1 as an ASSERT statement (`0x87`, operands left, right, operator, text)
    and evaluated by pass 2 in read 2, as `bc81asmc --obj` does (#198). Blank lines are accepted, since they write no bytes, and
    `runtime.basm` comments are wrapped to 80 characters so the file can be read on the BC64, which changes no output;
    the same holds for the library modules `src/bdos/*a.basm` and `bdioh.h` (#122, T8);
  - `#code`, `#heap`, `#codelimit`, `#stack` and `#overlay` of the main file are `ad` records (A15): pass 2 writes them in source order with the
    `NEED` records, as `bc81asmc --obj` does. In an included header they are an error. Names may start with `_`;
  - the programs are built by `src/buildasm` (called by `buildapps`) into the ignored `src/build/asm/`; the disc `basm.bdd`
    (`src/basm.bddmanifest`) is built by `./makedisc`, is not committed, and is in the bc64 release zip (D16);
  - the sizes and memory are in `docs/06-bcc64.md`, and the user commands in `docs/05-bdos.md`. The e2e tests are the
    area `bcc64` (`test_e2e_basm_*`, `test_e2e_basm2_*`).
- **Trade-offs:** the user runs two commands and keeps a `.BAI` file between them. The `.BAI` carries the names, and pass 2's
  name table caps the names at 142 of 8 characters (#188, A14). `BASM.PRG` is 25,606 bytes
  with 7,034 bytes of code room left (`BASM2.PRG` 23,790 bytes, 8,850 left), so any growth must be measured, and it may need to move to `basm2` or to a shared module. With
  several errors, `basm2` may report a different first one than `bc81asmc`. PRE replaces define names inside multi-character
  strings and after `:`, which the host does not do. Byte identity holds only for the sources that `bc81asmc --obj` accepts.

### C17. Flat `bc`: a `#link`ed module calls a B function as `F_name`, and that function is kept (#125)
- **Purpose:** let an assembly module of C14 call back into B (the bdio entry stub calls the dispatcher, D13), so that the
  last `asm "…"` text of bdos and the BC64 toolchain can move into `.basm` modules.
- **Rationale:** C14 covers only the direction B to assembly. A module that needs a B function has to name it, and a flat
  build numbers the labels of B functions (`FNAME00xx`), which a hand-written module cannot know. The `F_name` of G16 is the
  name a module already uses, so the compiler gives a B function that name when a module asks for it.
- **Usage:**
  - in a flat build, a B function `name` with a body gets the label `F_name` when a loaded `#link` module references
    `F_name` and no loaded module defines it (`.extern F_name` in the module). Other functions keep their numbered labels;
    the numbering of the other labels does not change;
  - the dead-code closure (C9) keeps that function when a kept module section references it. A module section that nothing
    reaches does not keep it;
  - `bc --obj` is not affected: every B function is already `F_name` there (C13).
- **Trade-offs:** a B function called from a module has a fixed name, so renaming it means changing the module. The B
  signature (argument sizes and offsets, G16) is copied by hand into the module's stub.
- **Bridge:** like C14, until #126 links every program with blink, which resolves `F_name` itself.
- **Related:** C14 (modules), C9 (closure), G16 (the ABI), D13 (the first user).

### C18. The text form `asm "…"` is a host-only extension behind `bc --asm-extensions` (#127)
- **Purpose:** B 1.4 has only the raw-byte `asm item, …;` (C10) and `.basm` modules (C14). The host keeps the text
  form for its own tests and ad-hoc runs, without it being part of the language that BC64 must compile.
- **Rationale:** the byte-identical host-vs-BC64 tests cannot cover the whole language while the host accepts
  text `asm`, and the `#define` replacement inside asm text is a special case (#19) that BC64 PRE does not have
  (D-4 of #118). The owner decided on 2026-11-30 (#127 comment) to keep the form as a host-only extension, not
  usable in shared code.
- **Usage:**
  - `bc --asm-extensions` accepts `asm "…";` and copies the text verbatim, with `#define` names replaced inside it.
    The option is explicit state: a keyword of `preprocess()` and `compile()` and a `Context` field, default off
    (no module global);
  - without the flag, `asm "…"` is a compile error (`C6`): the message quotes the statement's text, names the raw form,
    `#link` / `.basm` and `--asm-extensions`, and no `.basm` is written;
  - shared code never passes the flag: no build script (`bcc`, `bcl`, `buildos`, `buildtools`, `buildapps`,
    `buildasm`, `makedisc`) and not `scripts/code_size.py`. Every library, disc program and measured sample is B 1.4;
  - the BC64 PRE has no asm-string exception either (D-4 of #118), so a `#define` name is never replaced in an
    `asm` string in shared code.
- **Trade-offs:** the host accepts a form that BC64 will reject, so a program that uses it only compiles on the host.
  The rule is kept by the build and by `test_no_text_asm`, not by the compiler's grammar.
- **Alternatives rejected:**
  - *drop `asm "…"` entirely* (the issue body's recommendation): replaced by the owner's comment of 2026-11-30;
  - *main-file-only scope* (the flag covers only the main source, not `#include`d files): not chosen. Assumption A1
    (main level flag = a compile-wide option), for the owner to confirm in the PR.

### C19. BLINK runs on the BC64, as one program that writes what `blink.py` writes (#105)
- **Purpose:** link `NAME.O`, `RUNTIME.O` and the objects that `NEED` records reach into `NAME.PRG` on the BC64, so a program
  can be built there without the host.
- **Rationale:** `blink.py` is the specification (G17) and the test oracle, so BLINK repeats its module list, roots, layout
  order, linker symbols, fix encodings and report numbers, and the image is byte-identical. A linker must not leave a broken
  file on a disc that has no way to undo it, so everything that can be checked is checked before `NAME.PRG` is touched.
- **Usage:**
  - `blink [d:]name` (`src/bcc64/blink.b`, `blink.h`; `BLINK.PRG` on `bcc.bdd`). Objects are searched on the drive of `NAME.O`,
    then on A. BLINK uses no RDR, PRE or BOFW.
  - **#367 (G27).** BLINK writes `NAME.PRG` (RWX), then each nonempty `X.OVR` (RW) in module
    order. It refuses existing outputs and on failure deletes only files created by this run.
    `BL_OVLS` adds 32 address and size pairs at `0xdc00` (128 bytes).
  - layout order: `RUNTIME`'s entry section (its first section) at `#code`, then the section that defines `F_main`, then the
    other kept SECTSTAT sections in module-list order, then section order; SECTABS sections stay at their addresses, are
    roots, and one with bytes is an error;
  - the checks run before the write: pass 1, the mark, the layout, the area and `#heap`/`#codelimit`/`#stack` checks, and the
    relative jumps. A relative fix whose target is in its own section is checked at the end of that section; the fixes to
    other sections are stored and checked after the layout;
  - an existing `NAME.PRG` is an error and is never touched; the user deletes it first (owner decision, #105 A2). Disc full is
    decided from the gap that `bdio_fcreate` chose for the new file, and BLINK then deletes that new empty file. BLINK has no
    copy of bdio's allocation rule, so it cannot drift from it. BLINK deletes only a file it created;
  - the tables are at fixed addresses (`blink.h`: `BL_VARS` at `0x9600` up to the name table's end at `0xdc00`), sized from the
    BASM link, the largest measured (#207, D2/D3): modules 32 × 40 B, sections 250 × 10 B, symbols 512 (1,024 B), labels 200
    (600 B), references and relative fixes 4,608 B, names 6,596 B; a full table is `too many <what>` and nothing is written;
  - #214 (A5/A6) moved `#heap` (`0xce00` → `0xcc00`) and the tables up to `BL_REFS` down by `0x200` into the code room #211/#214
    freed, so the 8 short variable-access entries (C21) fit the `BDOS.SYS` link at ≤ 80 % per table: `BL_SYMS` 480 → 512 bytes, `BL_REFS` 2,400 → 2,880;
  - #207 (owner, D1) moved `#heap` (`0xcc00` → `0xb400`) and the tables down by `0x1800` into the code room #211–#214 freed, and
    re-sized them to the measured BASM link: `BL_MODS` 17 → 32 modules, `BL_SECS` 170 → 250 sections, `BL_SYMS` 512 → 1,024 B,
    `BL_LABS` 1,200 → 600 B, `BL_REFS` 2,880 → 4,608 B, `BL_NAMES` 3,492 → 6,596 B. The 80 % cap binds the `BDOS.SYS` link only;
    the tool links may fill a table up to 100 % (owner). Section numbers stay bytes (at most 250; the structural maximum is 254),
    so a link beyond that needs word section indices;
  - module names are at most 8 characters (a catalog name has 8 + 3).
- **Trade-offs:** the code is 20,026 bytes today (27,217 at #105), far above the 8–11 KB estimate, with 12,614 bytes left below the limit of one PRG.
  An object is read twice from disc, which is slow on the emulator (26 s for a two-module program, 133 s for `BDOS.SYS`). The
  overlap message of `blink.py` is not ported, since a SECTABS section with bytes is already an error. The messages are shorter than
  those of `blink.py` (no byte distance for a relative jump). The user must delete the old `.PRG`, instead of the link replacing it.
  Reference: `docs/06-bcc64.md` (BLINK), `docs/05-bdos.md` (`blink`).

---

### C20. The BC64 compiler is three programs on one double-sided development disc, planned after the code-size step (#209)
- **Purpose:** plan #106–#108 on what BASM, BASM2 and BLINK measured, not on doc 07's first estimates, so that every program
  fits one PRG with room to spare and the disc and speed costs are known before a pass is written. Decided by the owner
  2026-12-03.
- **Rationale:** tool code in B is ~17 bytes per source line (~30 per statement), not 12, and doc 07's line counts were 2.0–2.5×
  too low (BASM 2.2×, BLINK 1.6–2.4×). At that size doc 07's BCC (32.0–35.5 KB) and BCC2 (40.7–50.8 KB) do not fit one PRG
  (limit 32,640 B). Generated code is the lever: 19 % of it is frame moves around calls, 36 % is variable access, so the
  code-size step (#211–#214, roadmap 48g–48j) takes about 30–35 % off it, and only then do three programs fit. The formats
  between passes are the contract, so a program can move work to a neighbour without touching the formats.
- **Usage:**
  - planning rule: line estimate × 2.0–2.5, at 17 B per line, plus ~3.4 KB base per program, a driver and a reader/writer
    per format; after #211–#214 every part except the base scales by 0.65–0.70 (low × 0.65, high × 0.70). A program is planned
    only if its **post-lever high** estimate is ≤ 30,640 B (2 KB under the file limit of 32,640 B);
  - **exactly three programs, a hard limit** (decided by the owner 2026-12-03: "just 3, no trigger for 4, must be at most 3
    or fail"): `BCC` (RDR + PRE + lexer, `NAME.B` + `.H` to `.TOK`), `BCC2` (statements, expressions, symbols, scopes, frames,
    checks, `.TOK` to `.IR`), `BCC3` (code templates, raw `asm`, BOFW, `.IR` to `NAME.O`). After the levers they are
    22.0–25.9, 27.6–36.6 and 16.7–20.1 KB, 66.3–82.6 KB in all against 91.9 KB of room, so three always fit in total;
  - `.TOK` and `.IR` keep the formats of doc 07, so the oracles `bc --tok` (#130) and `bc --ir` (#131) stay valid. Changing
    `.IR` to make BCC2 fit needs the owner;
  - BCC2 is the tight program: 30,640 B is its hard budget (it keeps 10.3 KB of the legacy 40,958 B of user memory for data and
    stack). If its spike (#107, measured after #211–#214) is over, #107 brings it under **inside the three programs**, in this
    order: (1) hand-written `.basm` modules for hot and table code (C14, ~0.5–1.5 KB); (2) moving work that does not change
    the `.IR` contract to a neighbour with room (identifier interning and keyword lookup into BCC, constant shortcuts into
    BCC3); (3) the #17 inline code model, if 48b chose it. Moving name resolution or frame layout into BCC3 changes `.IR`
    and needs the owner. **A fourth program is not an option**: if nothing brings BCC2 under budget, #107 fails and goes back
    to the owner;
  - prerequisite: #211–#214 (in that order) and #216 come before phase 4; doc 07's size table is re-measured after them;
  - disc plan: one development disc, double-sided (#216: 128 tracks, 1,856 allocatable sectors) in A, always: the tools,
    BLINK, the library `.O` and `.H` files and BCC, BCC2, BCC3, 1,172–1,300 sectors used (an estimate that does not count the
    levers' saving on today's files). The work disc (`work.bdd`, D16, double-sided) in B, always: sources, project `.H`,
    temporary files, `.O`, `.PRG`. A compile and a link need **no disc swap**. `basm.bdd` stays its own disc;
  - speed budget, in emulator instructions: compiling `helloworld.b` through the three programs, loads included, ≤ 30 M (BCC
    12 M, BCC2 10 M, BCC3 8 M), linking it with BLINK ≤ 15 M. It is enforced by the `max_instructions` of the e2e tests in
    #106–#108;
  - status: decided by the owner 2026-12-03 (pass count, disc plan, code-size step, speed budget).
- **Trade-offs:** three programs mean BCC2 may be over budget before the levers and the in-three remedies are applied, and
  the plan depends on #211–#214 and #216 landing first. A hard limit means a failed spike goes back to the owner instead of
  being solved by a fourth program. Three programs load three times and write two temporary formats (`.TOK`, `.IR`) on B. The
  estimates are not measurements; the spikes of #106–#108 replace them.
  Reference: `docs/07-toolchain-design.md` ("Sizes"); the retired roadmap `docs/analysis/08-self-hosted-roadmap.md` (phase 3.1) is in git history.

---

### C21. Short variable access through runtime entries with the offset built in, 8 entries (#214)
- **Purpose:** the code-size step (#211-#214) takes the 5-byte variable access (`mov a, k` + `cal :stackvar8*`) down to a 3-byte
  `cal :<entry>` for the most common offsets, so the three compiler programs fit (C20).
- **Rationale:** after #211 the four `stackvar8gt16/gt8/st16/st8` calls were the only variable access in the generated code, 9,284
  accesses (about 46 KB) in the 14 measured programs. Offsets cluster at -20..+4. An entry that loads its own offset saves 2 bytes
  per access at the cost of one entry (10-17 B) per program that uses it. A set of 52 entries (-20..+4) saved 28,552 B, but BLINK
  on the BC64 could not link BDOS.SYS with it: its tables were full (D2).
- **Usage:**
  - **D1 (amended by the owner, A1):** an entry is `mov a, enc(k)` (`xor a` for k = 0) followed by an inlined copy of the shared
    routine's body, its `ret` included. There is no jump and no extra call level, so a short access executes exactly the
    instructions of the 5-byte form (the `mov a` moved from the caller into the entry). The entry does not depend on its shared
    `stackvar8*` routine. Where the body calls another section (`stackoffsclc8`, `peek16`, `poke16`) it uses `cal` (A3: a 2-byte
    reference, where `clr` would add a stored relative fix of 6 B to BLINK's `BL_REFS`). Each entry is its own `.sect` + `.global`,
    so dead-code elimination (C9) keeps only the entries a program uses. `enc(k)` is the G16 encoding (bit 7 = negative, magnitude
    in bits 0-6);
  - **D2 (the cap, A3-A6):** the set is chosen by `scripts/measurements/varaccess.py`: per variant one contiguous range of
    offsets, maximising the total net saving (`2 x uses - E` per program, E = the entry size) over all programs. Every entry is a
    `.sect` and a `GLOBL` in `runtime.o`, and BLINK stores all of them, used or not, so the set is capped by BLINK's tables for the
    BDOS.SYS link, the largest link of the system: **every table at most 80 % full** (owner, A4: free space stays for big programs)
    and **at most 8 entries** (owner, A5). To fit, T4 moved BLINK's tables down 0x200 (`#heap` 0xcc00): `BL_SYMS` 512 B and
    `BL_REFS` 2,880 B (A6, C19). The chosen set: `vg16_m2`, `vg8_m1`, `vs16_0..2`, `vs8_0..2`. Measured fill of the BDOS.SYS link
    with it (docs/06): `BL_MODS` 71 %, `BL_SECS` 76 %, `BL_SYMS` 77 %, `BL_LABS` 69 %, `BL_REFS` 73 %, `BL_NAMES` 73 %. Offsets
    outside the set keep the 5-byte form, |offset| >= 127 keeps the long form;
  - **D3:** names `vg16_<k>`, `vg8_<k>`, `vs16_<k>`, `vs8_<k>` (`g` = get, `s` = store), `m<n>` for a negative offset (`vg16_m2`,
    `vs8_0`). Short on purpose: every name is a `GLOBL` in `runtime.o` and an `EXTRN` in each object using it, and BLINK keeps
    them in its tables;
  - **D4:** one table, `SHORT_VAR_ENTRIES` in `src/bc/bc_ast.py`, is the single source of the ranges. A unit test checks that every
    table entry is a global section of `runtime.basm` with the right offset load and the body of its shared routine, and that no
    entry is outside the table;
  - **A1 (deviation from the issue's AC 2, flagged):** the histogram was measured after #211 only, because #212 (inner-block slot
    sharing) is still open. #212 only moves block locals closer to 0, so the set is expected to stay near-optimal. When #212 (or
    a later story) lands, it re-runs `varaccess.py` and retunes `SHORT_VAR_ENTRIES` and `runtime.basm` together. A program that uses
    an entry only a few times is bigger (break-even is 5-9 uses per entry: `helloworld` +38 B);
  - **the way to the full set:** #220 (opened by the owner) makes the linker provide the entries, with no BLINK table cost, and
    then widens the set toward the 52-entry choice (-28,552 B measured);
  - measured saving (8 entries): -15,166 B over all programs, see
    `docs/specs/plans/214-Short-Variable-Access-Through-Runtime-Entries.sizes.md`.
- **Trade-offs:** 8 more runtime globals in BLINK's tables, so only part of the possible saving (15,166 of 28,552 B); tiny programs
  grow; the set is tuned to today's code, not to every future program. Speed is unchanged.
  Reference: G16 (the ABI the entries follow), C9 (dead-code closure), C19 (BLINK's memory map), C20 (why the code-size step).
- **Status (#327, D-2).** No compiler emits the entries any more: the host `bc`, `bc_ir` and BCC3 use the bc8186 short
  frame forms (G23, G25), and `SHORT_VAR_ENTRIES` and the bc8183 templates are gone. The eight entries stay in `runtime.basm`
  and that file is not edited: it is stored on `srcbdos.bdd` and its assembled code on `bcc.bdd`, so even a comment edit changes `srcbdos.bdd`
  (AC-4, F4). They cost linked programs nothing, because the linkers drop unused sections. The comment in `runtime.basm`
  that names `SHORT_VAR_ENTRIES` in `bc_ast.py` is outdated and accepted. #220 covers taking the entries out of `runtime.o`.

---

## bcOS (`src/bc81asmc/bcOS/`)

### C22. Conditions branch on the CPU flags (#213)
- **Purpose:** the code-size step (#211-#214) removes the 8 wasted bytes per `if`/`while` on a comparison, so the compiler programs fit (C20).
- **Rationale:** a condition built a 0/1 word (`cal :eq16|gt16|gteq16`, `mov ci, a`, `mov cs, 0x00`), then re-tested it (`mov a, cs`, `or ci`,
  `jrx z`). The CPU already has the answer in the flags after a 16-bit `sub`.
- **Usage:**
  - **Rule:** in the expression of `if` and `while`, a comparison is the operands, one `sub` and one `jrx` to the false label (`=` `jrx nz`,
    `!=` `jrx z`, `<` `jrx nc`, `>=` `jrx c`; `>` and `<=` with the `sub` direction flipped, or with an immediate `k+1`). A numeric constant
    on the right is an immediate `sub csci, k` (no load into `dsdi`; the register form at k = 0xffff). The comparison is unsigned, as the
    ROM helpers. Constant `0` keeps its truth-test short forms. `!` inverts the jump. A top-level `&&`/`||` branches on the flags of its own
    last instruction, without the word conversion. Any other expression keeps the truth test. A constant left operand is swapped (mirrored in
    conditions, `=`/`!=` only in a value context), so it needs no `psh`/`pop`;
  - **Helpers:** `eq16`, `gt16`, `gteq16` are unchanged; their contract (`a` = 1/0 and `Z` = 1 iff `a` = 0) is written down in
    `runtime.basm`, `bcos.basm` and the docs, and a test runs them through the metacall; `mseek` relies on it;
  - **Measured effect:** over the 33 programs of `code_size.csv`, 273,127 -> 254,901 bytes (-6.7 %): BDOS.SYS -8.2 %, BLINK -6.4 %, BASM -6.5 %,
    BASM2 -6.9 %, texted -5.1 %. BLINK's `BL_SYMS` and `BL_REFS` fill drops by 2 points (75 % and 71 % of the BDOS.SYS link, every table at most 80 %);
  - **Flagged for the owner (kept as the issue says "keep their B semantics"):** (1) a comparison in a value context (assignment, `return`,
    argument) is unchanged: `0`/`1` for `=` `>` `>=`, `0`/`0x00ff` for `!=` `<` `<=`, and the `0` short forms; only a condition is flag-based;
    (2) the operands of `&&`/`||` are not branched on individually, because that needs short-circuit evaluation, which B does not have (both
    operands are evaluated, side effects included); only the final `&&`/`||` branches on its flags.

### C23. `/` and `%` check a zero divisor through `divc` / `modc` (#136)
- **Purpose:** a B program that divides by zero stops with a readable fatal error instead of silently
  getting its dividend back.
- **Rationale:** E10 gives `O` = 1 and the destination unchanged on a zero divisor, and the old
  `div csci, dsdi` never tested it. The owner chose a runtime error (issue #136 comment, 2026-12-05),
  consistent with the existing `fatal` (O4): the check goes through the runtime `fatal` path with code
  `0xfd`. A shared routine per site costs one byte more than the 2-byte register `div`; an inline
  `jrx o` would cost four.
- **Usage:**
  - `EXPRESSION_BINARY.emit` (`bc_ast.py`) checks a divisor unless it is a non-zero numeric or char
    constant or a string label: those keep the inline `div csci, dsdi` / `mod csci, dsdi`;
  - every other divisor (variable, expression, call, constant `0`) is loaded into `dsdi` as before,
    then `cal :divc` or `cal :modc` (`runtime.basm`). The routine does the `div`/`mod`; when `O` = 1
    it sets `a` = `0xfd` and jumps into `fatal`, so the printed address is the site's return address;
  - the output is `fatal error fd at AAAA`; under bdos the program ends and the shell prompt returns
    (D19), elsewhere the machine halts;
  - the result in `csci` is the same as before for a non-zero divisor.
- **Trade-offs:** each checked site costs one byte, and programs that divide by a variable also carry
  the two routines. The code-size log is not recorded: the estimated change is far below 2 % (owner
  rule #158). A constant divisor is checked only when it is `0`, which is known at compile time.

### C24. B 1.5: C operator precedence, one-operand unary, `||` gives 0/1 (#18)
- **Purpose:** B binds like C, so a program's expressions mean what a C reader expects, and the host `bc` and the BC64 compiler
  (#106-#108) share one language.
- **Context:** B 1.4 bound (tightest to loosest) unary, `* / %`, `+ -`, `& |`, `<< >>`, `&& ||`, `< <= > >=`, `= !=`. A unary operator
  took the whole rest of the expression (`!x + 1` was `!(x + 1)`), `||` was a bitwise `or` (truthy, not 0/1), and comparisons bound
  looser than `&&`/`||`, so every comparison in the sources was parenthesised.
- **Decision:** B 1.5 (`bc v1.5`) uses these levels, tightest to loosest, each binary level left-associative:
  unary `#e` `!e` `~e` > `* / %` > `+ -` > `<< >>` > `< <= > >=` > `= !=` > `&` > `|` > `&&` > `||`. `=` is equality.
  - **Unary scope:** a unary operator applies to one unary or term operand (`!!x` and `#~x` nest).
  - **`||` value:** 0 or 1 in `csci`, like `&&`, normalised once after the last `||` of a chain. Truth-only uses keep the raw
    `or csci, dsdi`: the top-level `||` of an `if`/`while` condition (C22 branches on its flags), and a `||` chain that is directly an
    operand of `&&`, `||` or `!`.
  - **No short-circuit:** `&&` and `||` still evaluate both operands (C22).
  - **Token rule:** `&` and `|` never take the first character of `&&` / `||`.
- **Scan result (plan 18, §2.4; [audit](../plans/18-Compiler-C-Like-Operator-Precedence.audit.md), [`precedence_audit.py`](../../../scripts/measurements/precedence_audit.py)):**
  over the preprocessed text of every tracked B source, one expression changes parse: `src/bdos/stdmem.b` `if (Pnext && count > 0)`.
  Old `(Pnext && count) > 0`, new `Pnext && (count > 0)`; both are true exactly when `Pnext` and `count` are non-zero, and the new
  parse is the author's intent, so the source is kept. The embedded Python test programs and the docs' `!a = b` example were updated.
- **Usage:** write `(x & 1) = 0` for a mask test; comparisons need no parentheses around `&&`/`||`, though parentheses are fine style.
- **Size:** +68 B per program over all programs, under 2 % (owner rule #158); the code-size log is not recorded.
- **Consequences:** the BC64 compiler (#106-#108) must implement B 1.5 precedence and the `||` rules above. The roadmap's
  "keep the quirks in B 1.4" recommendation (08, 07 open decision 2) is overridden by the owner running #18 before any BC64
  compiler code existed, so nothing is built twice.

### C25. The `.TOK` token stream of `bc --tok` (#130)
- **Purpose:** BCC (#106) is compared byte for byte with the host compiler, so the `.TOK` format is fixed once, in one place, before
  BCC is written. `bc --tok f.b` writes `f.tok` as the oracle.
- **Context:** the design in `docs/07-toolchain-design.md` left four points open or wrong: an `#include X.b` in token
  mode, the `FILE` marker timing (headers that only `#define`), the host file name, and the line numbers. The design table also
  lists 17 binary operators in 16 codes.
- **Decision:**
  - **Include and link (D2):** token mode follows the object-mode rule of C13. `#include X.b` reads `X.h` from the main file's
    folder and is a `LINK X` token on the include line, deduplicated with the explicit `#link` lines in first-seen order.
  - **Lazy markers (D4):** a `FILE` (then a `LINE`) is written before a token whose file differs from the last `FILE` written; a
    `LINE` is written when the line differs from the last one. A header with only `#define`s writes no marker.
  - **File names (D5):** `FILE` holds the base name of the file as opened, upper-cased, 1 to 255 bytes, with no 8.3 check.
  - **Line numbers (D6):** 10 × the host line, per file, blank lines counted; a line number above 65535 is an error.
  - **Operator codes (D3):** `*` `/` `%` `+` `-` `&` `|` `<<` `>>` `<=` `>=` `>` `<` `&&` `||` `=` are `40`–`4f` in this order,
    and `!=` is `50`.
  - **Long strings (D11):** a string of 0 to 255 bytes is `STR` (`07 len(1) bytes`); one of 256 bytes or more is `STRW`
    (`09 len(2) bytes`, length big-endian).
  - The header is `54 01`, payloads of two bytes are big-endian, identifiers are interned (`NEWID`, `80+n`, `IDW` for n ≥ 128).
- **Usage:** `docs/03-compiler.md`, "Token stream: `bc --tok`", is the reference for the codes and the rules. The decoder
  (`src/bc/bc_tok.py`, `decode`) reads a `.tok` back for the tests and for BCC2.
- **Consequences:** BCC (#106) must follow D2–D6 and D11 exactly. The 17 binary operators do not fit the design's `40`–`4f`, so the
  IR's `BIN`/`BINZ` codes must be laid out for 17 operators in #131. The code size of every program is unchanged (no codegen change),
  so the code-size log is not recorded.

### C26. BCC (pass 1) on the BC64: `bcc [d:]name` writes the byte-identical `.TOK` (#106)
- **Purpose:** the first of the three compiler programs (C20) runs on the BC64, reads `NAME.B` and its headers from TextEd
  discs and writes `NAME.TOK`, the stream of C25, so BCC2 can start from it on the BC64.
- **Context:** `bc --tok` (C25) is the oracle. BCC has to match it byte for byte for the corpus (the 7 programs and 9 libraries
  of the compiler disc), within the code-size budget of C20 and the speed of the helloworld session.
- **Decision:**
  - **Command (D6):** `bcc [d:]name [-c|-s]`, the argument as `basm` reads it (`bdosargs`); the extension is ignored. The source is
    `NAME.B` on drive d (default the active drive), the output `NAME.TOK` on the same drive. No argument prints the usage
    `usage: bcc [d:]name [-c|-s]`. Success prints `ok`.
    It then chains `bcc2 D:NAME` (D23). `-c` travels with the command to skip linking. `-s` stops here.
  - **Object-mode include (D1):** PRE (shared with BASM) gets an opt-in object mode, which BCC turns on and BASM does not. With
    it, `#include X.b` reads `X.H` and gives a `LINK X` (C25 D2) before the header's lines, the spelling of the source. Other
    includes are read as given. BASM's behaviour is unchanged.
  - **Errors:** each is `NAME.EXT:line: error: text` through RDR/PRE, with the file and line of the offending line (line 0 for a
    main file that is not found). The compile stops, every handle is closed and the unfinished `NAME.TOK` is deleted, so no
    `.TOK` is left. The BDOS catalog hole that a delete can leave is not fixed here (#247). Fixed by #247 (D21).
  - **Capacities (D7):** the `#define` table originally 5,120 bytes (5,632 since C33), the identifier table 5,120 bytes (256 names; the corpus needs 160 names,
    1,696 bytes), the LINK list 256 bytes (16 names). They are the constants of `bcc.h`.
  - **Size and speed (D8, D5):** `BCC.PRG` is 20,836 bytes linked (flat 20,842), 9,804 bytes under the 30,640-byte hard budget
    and within the 25,940-byte target of AC 3. The helloworld BCC step runs within 12 M instructions; the figures are in
    `docs/06-bcc64.md`.
  - **Line length (D2, D14):** the corpus sources are reflowed to TextEd lines of at most 80 characters, and the host grammar
    accepts a line break after a binary operator; the code generated for every existing source is unchanged.
- **Trade-offs:** Use `bcc [d:]name -s` to keep the `.TOK` that BCC2 consumes.
  Identifiers are interned over the whole compile, so the token bytes depend on the header order, as they do on the host.
  Because BDOS's delete leaves a catalog hole (#247), a failed compile with an old `NAME.TOK` can hide the files after it until
  the catalog is compacted. Fixed by #247 (D21).
- **Consequences:** `docs/05-bdos.md` ("The compiler: `bcc`"), `docs/06-bcc64.md` (BCC section), `docs/03-compiler.md`
  ("Token stream") and `src/bcc64/CLAUDE.md` describe it. The `bcc64/bcc` row of `src/bc/code_size.csv` records the flat size
  (D12); the BASM, texted and shared-module rows are not recorded by #106 (their growth is D1's PRE option and D2's formatting).

### C27. The `.IR` stack-machine IR of `bc --ir` (#131)
- **Purpose:** BCC2 (parser) and BCC3 (code generator) are compared with the host compiler stage by stage. `bc --ir f.b` writes
  `f.ir` as the oracle for BCC2's output and the input of BCC3, whose `.o` must be byte-identical to `bc --obj`'s.
- **Context:** the design in `docs/07-toolchain-design.md` sketched the op table before ABI v2 (#211), blocks (#212),
  the `dsdi` loads, short variable access (C21, #214), the compare-with-zero forms (C22, #213) and the checked divide (C23, #136);
  it also had 16 binary codes for 17 operators (C25) and `SYM` at the first use of a function.
- **Decision:**
  - **Op layer (D1):** `Context.op` records every op even when two share a template (G25). Comment lines
    (`;FUNCTION`, `;depth`, `;//`) are not ops and stay plain emits. `Context.strict_ops` makes code text outside an op an error.
  - **Op set (D2):** re-derived from the templates of the live compiler: 17 `BIN` codes (`40`–`50`, the `.TOK` order), the zero
    forms and the checked divide as separate ops (`GEZ` `NEZ` `GTZ`, `DIVC` `MODC`), `TEST` `CMP` `CMPR` `CMPK`, and the jumps
    `JZ` `JNZ` `JC` `JNC` `JMP`. Except for G25, one op is one template and only what the payload decides (the form of a variable access, of
    `ENTER` / `LEAVE`) is left to the reader.
  - **Symbols (D3):** one `SYM` per declared function in declaration order, as `object_basm()` lists them (a prototype without a
    body is an `.extern`). This deviates from doc 07's "when a function is first called or defined". `SYMA` is a raw-`asm` label at
    its first use.
  - **Object mode (D4):** the IR is that of the object-mode compile (`F_name` symbols, `LINK`, `ADDR`); `--ir` cannot be
    combined with `--obj`, `--tok` or `--btap`, and the text form `asm "…"` has no IR form.
  - **Tools (D5):** the decoder, the expander and the dump live in `bc_ir.py` (`--dump`, `--expand`), like `bc81asmc --dump`.
  - **Identity test (D6, AC1):** the compiler suite compiles the `.TOK` corpus (seven programs, ten libraries) with `--obj` and
    `--ir`, expands the `.ir`, assembles it under the same module name and compares the `.o` bytes.
  - The header is `49 01`, payloads of two bytes are big-endian, variable offsets are signed 16-bit.
- **Usage:** `docs/03-compiler.md`, "Stack-machine IR: `bc --ir`", is the reference for the codes and the rules.
- **Consequences:** BCC2 and BCC3 (#107, #108) follow the table, the symbol order and the label numbering exactly.
  The strict switch finds code written outside the layer. Introducing the op layer left every program
  byte-identical. G25 changes expansion while preserving the recorded ops.

### C28. BCC2 (pass 2) on the BC64: `bcc2 [d:]name` writes the byte-identical `.IR` (#107)
- **Purpose:** the second of the three compiler programs (C20) runs on the BC64, reads `NAME.TOK` (C25, written by BCC, C26) and
  writes `NAME.IR`, the stack-machine IR of C27, so BCC3 can start from it on the BC64.
- **Context:** `bc --ir` (C27) is the oracle. BCC2 has to match it byte for byte for the corpus (the seven programs and the nine
  compiler-disc libraries, `bdio.b` excluded as BDOS-internal), within the 30,640-byte hard budget of C20 and within 10 M
  instructions for the BCC2 step of the helloworld session.
- **Decision:**
  - **Command (D10):** `bcc2 [d:]name [-c|-s]`, the argument read as `bcc` reads it (`bdosargs`); the extension is ignored. The source is
    `NAME.TOK` on drive d (default the active drive), the output `NAME.IR` on the same drive. No argument prints the usage
    `usage: bcc2 [d:]name [-c|-s]`. Success prints `ok`.
    It then chains `bcc3 D:NAME` (D23). `-c` travels with the command to skip linking. `-s` stops here.
  - **Two reads (D2):** read 1 writes the `LINK` and `ADDR` ops, collects one `SYM` per declared function (in declaration order,
    before the first `FUNC`), the frame sizes (the host's `frame_high_water` rule) and the global flags; read 2 parses the bodies
    and writes their ops as it reads them. No function's IR is held in memory. The main file is the file of the last `FILE`
    marker of read 1.
  - **Checks and warning (D7):** errors print `NAME.EXT:line: error: text` (the format of C26) for an undeclared variable or
    function, a duplicate parameter (checked on the first declaration), a duplicate variable in one scope, a wrong argument count
    for a non-variadic function (more **or fewer** arguments), a variable outside a function, a top-level variable (its own error;
    the host gives a syntax error), a syntax error, raw asm item errors, and every table, arena and nesting overflow. A block
    declaration that hides a parameter or an outer local prints `NAME.EXT:line: warning: shadowing ... x` and the compile goes on
    (#212 A1).
  - **Delete rules (D11):** on success `NAME.TOK` is deleted; on error the unfinished `NAME.IR` is deleted and `NAME.TOK` is kept.
    The first error stops the compile and closes every file. A missing `NAME.TOK` prints `NAME.TOK:0: error: file not found`.
  - **Capacities (D9):** the constants of `bcc2.h`: identifiers 256 (names 3,072 bytes), functions 128, parameter-name pool 384
    bytes, locals 64, expression arena 64 nodes, statement strings 384 bytes. The corpus needs 160 identifiers, at most 71
    functions, 129 parameter names, 55 string bytes in one statement.
  - **Size and speed (D9, D6):** `BCC2.PRG` is 20,095 bytes linked (flat 20,101), 10,545 bytes under the 30,640-byte hard budget and about 7.5 KB
    under the low end of its 27.6–36.6 KB estimate. No remedy was needed (no `bcc2a.basm`). The helloworld BCC2 step is
    4,029,569 instructions (session 11,468,129 minus 7,438,560 without `bcc2`). The figures are in `docs/06-bcc64.md`.
  - **Known differences from `bc --ir` (D1, documented, not fixed):** a char literal as a raw asm item is accepted (the `.TOK`
    stores it as a number); `main` without `#heap` still writes the `.IR` (the host refuses it); the variadic hidden count word
    cannot be named in a body; duplicate parameters are checked on the first declaration.
- **Trade-offs:** BCC2 deletes its `NAME.TOK`, and BDOS's delete leaves a catalog hole (#247), so within one session a file listed
  after the deleted entry is not found again until the catalog is compacted. #247 must be fixed before BCC3 (#108) runs after BCC2
  in one session. No BDOS change is made here. Fixed by #247 (D21).
- **Consequences:** `docs/05-bdos.md` ("The compiler, pass 2: `bcc2`"), `docs/06-bcc64.md` (BCC2 section), `docs/03-compiler.md`
  ("Stack-machine IR") and `src/bcc64/CLAUDE.md` describe it. The `bcc64/bcc2` row of `src/bc/code_size.csv` records the size.

### C29. BCC3 (pass 3) on the BC64: `bcc3 [d:]name` writes the byte-identical `.o` (#108)
- **Purpose:** the third compiler program (C20) runs on the BC64. It reads `NAME.IR` (C27, written by BCC2, C28) and writes
  `NAME.O`, the BOF v2 object (G15) that `bc --obj` writes (C13), so the chain `bcc`, `bcc2`, `bcc3`, `blink` compiles and links
  a program on the machine.
- **Context:** `bc --obj` is the oracle: `bc_ir.expand` and `bc81asmc --obj` give the same object bytes. BCC3 must match it byte for
  byte for the corpus (the seven programs and the nine compiler-disc libraries; `bdio.b` is left out as BDOS-internal, as in
  #106/#107), within the 30,640-byte hard budget of C20 and within the step budgets of the helloworld session.
- **Decision:**
  - **Command (D9, D10):** `bcc3 [d:]name [-c|-s]`, the argument read as `bcc2` reads it; the extension is ignored. The source is
    `NAME.IR` on drive d (default the active drive), the output `NAME.O` on the same drive. No argument prints
    `usage: bcc3 [d:]name [-c|-s]` and writes nothing. Success prints `ok` and deletes `NAME.IR`.
    It then chains `blink D:NAME` (D23). Either `-c` or `-s` stops at the object.
  - **Two reads (D2):** read 1 lays out the module: one symbol per `SYM` / `SYMA` in file order, the offset of every label in its
    section (each op counted by the expander's own size rules), and the LABEL numbers of the strings and of the local functions
    that a fix targets. Read 2 writes the object op by op. Only the strings of the open function are kept in memory.
  - **Units and jumps (D3):** one BOFW `bofw_code` unit per template line. The templates are byte strings in `bcc3.b`, since there is
    no assembler on the BC64. A same-section relative jump is filled in place from read 1's offsets (forward ones too), as
    `bc81asmc --obj` does, so it has no fix record. A name outside the section gets its `EXTRN` at the first use (BCC3 dedupes it).
  - **Errors (D8):** `NAME.IR: error: <function>: <text>`, or `NAME.IR: error: <text>` before the first function and for the file
    as a whole. The first error stops the compile; the unfinished `NAME.O` is deleted and `NAME.IR` is kept. BOFW's own messages
    are printed as BOFW gives them.
  - **Literals (D17):** a string is at most 254 bytes in `bc`, BCC and BCC3. BCC3 rejects a longer string in a hand-made `.IR`
    (`string longer than 254 bytes`); `bc` rejects it in every mode, and BCC cannot receive one (its lines are at most 80
    characters). The formats are unchanged (`.TOK` `STRW` stays readable by BCC2).
  - **Disc (D16):** `BCC3.PRG` is on `bcc.bdd` after `BCC2.PRG`. The file tools are on the development discs: `CAT.PRG` on
    `bcc.bdd` after `RM.PRG`; `LS`, `CP`, `RM` and `CAT` on `basm.bdd` (`TEXTED` is not added to it).
  - **Capacities:** the constants of `bcc3.h`: 160 symbols, 3,072 bytes of names, 512 labels, a 1,536-byte string pool per function,
    64 fixes per line, 8 `ADDR` ops. The corpus needs at most 71 symbols, 83 labels per module, 297 string bytes and 12 strings per
    function, and a section of 859 bytes.
  - **Size (D10):** `BCC3.PRG` is 20,390 bytes linked (flat 20,396), 10,250 bytes under the 30,640-byte hard budget, and 0.3 KB above
    the high end of its 16.7–20.1 KB estimate. No remedy was needed (no `bcc3a.basm`). The `.O` is 1.41–4.83 times the CODE bytes
    over the 16 corpus objects (`texted` 1.45, `strings` 1.41).
  - **Speed (D7, D8, D11):** the helloworld BCC3 step is about 3.43 M instructions (budget 8 M). The compile share of the full session
    (TextEd to `bcc3`) is 14,864,113 (budget 30 M); the link share is 10,432,525 (budget 15 M). `texted.b` through `bcc`, `bcc2` and
    `bcc3` is 362,286,734 instructions, 880.3 host seconds, a one-off measurement. The figures are in `docs/06-bcc64.md`.
  - **Readings of the plan (D4, D6, D11):** the corpus leaves out `bdio.b`. The link (AC 2) is made on the BC64 by BCC3's own
    objects of the program and its B libraries, with the `*a.o` assembly objects from drive A; the linked `NAME.PRG` equals the
    host `.prg`, and `hello` and `ls` run live. The texted time is recorded here and in the docs, not asserted by a test.
- **Trade-offs:** the object of a small module is 2 to 5 times its CODE bytes, because it carries a fixed part (header, `NEED`
  and `EXTRN` names, `SECTSTAT`, `GLOBL`, `LABEL`). The `.O` ratio is recorded per file in `docs/06-bcc64.md`, not as a limit.
- **Consequences:** `docs/05-bdos.md` ("The compiler, pass 3: `bcc3`") and `docs/06-bcc64.md` (BCC3 section) describe it,
  `docs/03-compiler.md` (Literals, Stack-machine IR, Object mode) and `src/bcc64/CLAUDE.md` point to it. The `bcc64/bcc3` row of
  `src/bc/code_size.csv` records the size.

### C30. Adjacent string literals join at compile time (#260)
- **Purpose:** a long string can be split over source lines in `bc` and BCC. BCC's source lines are at most 80 characters, so
  before #260 BCC could not hold a string that a single line could not give, and a table of strings had to be one long line
  or several `.def`s.
- **Decision:**
  - **Syntax (owner, 2026-12-08):** adjacent string literals join, in C style (`"ab" "cd"` is `"abcd"`). The `..` join operator
    of the draft was not taken.
  - **Length (owner):** D17 stays, so a joined literal is at most 254 bytes (`string longer than 254 bytes`). The `STRW` clause of
    AC 2 is moot, an owner-accepted deviation.
  - **Where (lexers):** the join is made in the lexers: `bc`'s grammar (`conststring`) for the flat, object and IR modes,
    `bc.py tokenize` for `--tok`, and BCC's `bcc.b` lexer. The `.TOK` stream, BCC2 and BCC3 are unchanged: a joined literal is one
    `STR`, there is no new token code and no language version bump.
  - **Line rule:** the joined `STR` carries the file and line of its first piece. No marker is written for the pieces after it,
    and the next token gets its own line's marker under the lazy rule (C25). In BCC the pending literal is written before the
    marker of the token that ends it.
  - **Leniency, the same in every path (amendment A1):** between two pieces there may be blanks, any number of blank lines,
    comment-only lines and directive lines that give no token, such as `#define`. A LINK or ADDR item ends a pending literal, a
    repeated `#link` does not. The D14 rule for binary operators is unchanged.
  - **Errors:** a string literal directly next to an identifier, a number or a char literal is `only string literals can be
    joined` (host `bc`: `<file>, line <n>: …` in `--tok`, the usual output in the other modes; BCC: `NAME.EXT:line: error: …`).
    The over-length error keeps its existing text.
  - **BCC join buffer:** `BCC_JBUF` (`0xd952`, 256 bytes, the join limit 254 plus one), with `BCC_MARKED`, `BCC_LAST` and
    `BCC_JLEN` before it. The CPU stack uses the common area (G2). In #260 BCC.PRG grew by 557 bytes (+2.7 %) to 21,393 bytes, as
    recorded by the `bcc64/bcc` row of `src/bc/code_size.csv` (A2).
- **Consequences:** `docs/03-compiler.md` (Literals, Operators, Token stream) and `docs/06-bcc64.md` (BCC section) describe the join;
  the "BCC cannot receive a longer string" note of C29 and of the D17 text is superseded by the BCC length check.

### C31. Part files: in object mode `#include X.b` with no `X.h` pastes `X.b` as a part of the module (#252)
- **Purpose:** a source file on the BC64 source discs is at most 255 sectors (the 1-byte catalog length), so the big modules
  (`bdio.b`, `blink.b`, `bcc2.b`, …) must be read from several files while each stays one module with the same object.
- **Decision (owner, #252, 2026-12-09):** split by files with `#include .b` first, new `.o` modules only where that fails.
  "Read `X.h` and link `X.o`" stays for a library (C13 unchanged).
- **Usage:**
  - in object mode (`bc --obj`, `--ir`, `--tok`), `#include X.b`: `X.h` exists in the main file's folder → C13 (read `X.h`,
    link `X`); no `X.h` but `X.b` → paste `X.b` at that line as a **part**: no link, its lines count as the main file's, so
    its functions are global (`.global F_name`, IR `FUNC` global) and `main` may be in it; neither → error
    `object mode: #include X.b: neither X.h nor X.b found`, exit 1, no output;
  - a part may include headers and other parts; an include cycle is an error (`#include cycle through X.b`);
  - `--tok`: a part's tokens carry its own `FILE X.B` marker and line numbers (as a header's), and no `LINK`;
  - flat mode is unchanged (it already pastes every `.b`);
  - part names: logical, each named for its content with the tool prefix kept (`bdiocat.b`, `blinklay.b`, `bcc2expr.b`, …), cut at a logical boundary in the existing function order, no `.h`, not ending in `a` (asm-module convention); the stem stays a valid disc name (≤ 8 characters);
  - the BC64 tools (PRE object mode, BCC2) follow the same rule, so BCC writes the same `.TOK` as `bc --tok` (C26); when
    neither file exists, PRE keeps its not-found error naming `X.H`.
- **Rationale:** keeps the owner's `#include .b` spelling; a header marks a library, so no existing build changes, and a
  split source builds byte-identical objects (the preprocessed text equals the one file).
- **Related:** C13 (object-mode include rule), C25 (token stream), C26 (BCC identity), D16 (TextEd sources).

### C32. BASM for the bc8186: a generated table for the promoted forms, `mov pp` in place of `.mv` (#300)
- **Purpose:** BASM (pass 1 and pass 2) must assemble the promoted frame forms (M5, G21) and block forms
  (#302, G24) used by compiled B and library modules with the same bytes as `bc81asmc --obj --cpu bc8186`.
- **Decision (D-1, D-3, D-5, D-6, D-7, D-10 of #300):**
  - **D-1 (superseded by G25).** #300 initially covered short `E3` and `mov xsxi, pp`. BASM now takes all
    30 frame forms, including `E4`, `E5` and `mov pp, xsxi`.
  - **D-3 (follow-up):** only promoted forms go into a generated table. The 67 bc8183 forms of BASM stay
    hand-written; moving them is a follow-up, to be decided on the measurements recorded in `docs/06-bcc64.md`.
  - **Generated tables (C32, G12):** `src/bcc64/basmtab.b` (pass 1) and `basm2tab.b` (pass 2) are written by
    `src/basmtab.py` from `bc818x_isa.py` (`PROMOTED_FORM_KEYS`), with `--check` as the currency test. They are B parts
    (C31, no `.h`, D-4), committed, so the source disc has them.
  - **D-5:** a frame offset is one `.BAI` VALUE (sign-magnitude byte or word, register number or packed pair).
    Pass 1 checks width, range and sign. Pass 2 interprets the layout. `mov pp, :label` keeps the `.mv` statement (kind 0x82, REF); `mov pp, 0xHHHH` is
    the same kind with a VALUE operand, one 4-byte unit. The `.BAI` format gains no kind; BOF stays v1.
  - **D-6 (G25).** The new register names are confined to frame and block forms and the `mov pp` loads
    of a label or constant. Those loads take `csci dsdi sssi af esei xsxi`.
  - **D-7 (G25).** A wrong base in either frame family or a bare `#pair` with a frame data pair gives
    `only xsxi is a base: <line>`. Other invalid frame operands give `bad operand: <line>`. BASM leaves
    no `.BAI`. The old `.mv` gives `unknown mnemonic: .mv`.
  - **D-10 (G25).** BASM matches `bc81asmc --obj --cpu bc8186` on all shared forms. PRE expands
    `#define` names first, so BASM also accepts defined frame offsets and stored constants by their
    expanded digits, and defines named after bc8186 registers.
- **Rationale:** a generated table keeps BASM's frame and block entries in step with `bc818x_isa.py` (G14) without a second
  hand copy. The compiler uses the frame forms and `stda.basm` uses both families. A
  statement with an unknown form id is an explicit pass 2 error, not 0 bytes.
- **Usage:** see [06-bcc64.md](../../06-bcc64.md), "bc8186 forms and the generated table", for the forms, the regenerate
  command (`cd src && python3 basmtab.py`, `--check`) and the `.BAI` layout; [02-assembler.md](../../02-assembler.md) for
  the syntax.
- **Trade-offs:** BASM.PRG grows by the table (the measured size is recorded in `docs/06-bcc64.md`); the table is code
  that must stay in step with the ISA (guarded by `--check`); the bc8183 forms keep two sources (the hand table and the
  ISA) until D-3's follow-up.
- **Related:** G12, G14, G21, G24, C13, C31, A17, A18.

### C33. PRE hashes every byte of a define name and searches one chain in assembly (#249)

- **Decision (owner, A1, 2026-12-28).** BCC and BASM share the same index. Sum all name bytes modulo 256 and
  use the low six bits to select one of 64 chains. This gave 1.22, 1.90 and 1.73 chain steps per lookup on
  `ls`, `texted` and `bdioa`, respectively, fewer than adding the length, using XOR or rotating before adding.
- **Layout.** The first 128 bytes of the caller's table hold 64 word addresses. Each entry holds a next address
  (zero terminates the chain), byte lengths for name and value, then the name and value. B appends new entries
  and links them at the head. A changed definition warns, removes the old entry, compacts the table and rebuilds
  the chains before insertion. Both tables grow by 512 bytes, to 5,632 in BCC and 4,864 in BASM. This covers
  the heads and two extra bytes per entry up to 192 definitions. Beyond that the table can fill earlier.
- **Assembly.** `pre.b` links `prea.basm` (C14). `pre_bucket` computes the head address for both search and
  insertion. `pre_find` skips unequal lengths and compares from the first byte. `pre_same` also serves BCC and
  BASM directly. A bcc64 module must use only forms BASM assembles, so users can build it on the BC64.
  For example, BASM rejects `mov es, #dsdi` even though the host accepts it.

**Alternatives measured on bc64+ (A1 prototypes).** Net guest instructions per command, with the change in
linked bytes per program relative to master `ab0fe72`. The ordered variants binary-search an array of entry
addresses by length, then by name. All variants produced identical `.TOK` and `.BAI` files.

| Implementation | BCC hello | BCC ls | BCC texted | BASM bdioa | BASM bdosha | Δ bytes |
|---|---:|---:|---:|---:|---:|---:|
| Linear, B (master) | 2,603,056 | 34,347,844 | 89,103,435 | 46,569,048 | 4,452,535 | 0 |
| **Hash, assembly (chosen)** | 2,393,754 | 19,399,812 | 43,578,863 | 21,000,738 | 4,269,245 | +221 |
| Hash, B only | 2,540,711 | 20,970,716 | 47,043,203 | 22,305,682 | 4,497,665 | +451 |
| Ordered, last byte first | 2,401,772 | 19,476,325 | 43,751,950 | 21,118,159 | 4,279,071 | +552 |
| Ordered, first byte first | 2,400,893 | 19,500,091 | 43,773,172 | 21,139,990 | 4,277,568 | +532 |
| Linear, assembly | 2,394,980 | 20,304,991 | 46,528,244 | 22,687,869 | 4,269,298 | −63 |

The chosen hash used the fewest instructions on all five inputs and the least code among the indexed versions.
On `ls`, lookup alone cost 136,046 instructions against 206,596 and 217,066 for binary search (last and first
byte first), 1,120,745 for linear assembly and 14,454,981 on master. Reversing the comparison **with the hash**
saved only 29 byte comparisons on `ls` (813 → 784), added 19 code bytes and cost 0–0.004 % more instructions
overall. PRE stores names as written. See the [final measurements](../../06-bcc64.md#pre-lookup-measurements-249).

### O1. The ROM stays minimal; features go to libraries or bdos
- **Purpose:** keep bcOS below `0x0d80`. Its last byte is at `0x0d3d`.
- **Rationale:** the ROM can't be updated by programs, and its size directly limits RAM
  for bdos and apps.
- **Usage:**
  - bcOS provides the monitor, terminal and tape I/O, hex parsing, comparisons, and the
    FDD boot hand-off;
  - anything disk- or file-related lives in bdos;
  - helpers that compiled code inlines better live in `bc_stdlib.py`;
  - **routines that exist in both the ROM and the compiler runtime are owned by the ROM**:
    the runtime calls them through `os_metacall` instead of carrying private copies
    (decided 2026-11-08, option (a); implementation #33). The hot paths (`poke16`/`peek16`,
    `gt16`/`gteq16`/`eq16`) stay as they are until the spike #34 decides between a ROM call,
    a private copy and an inline sequence.
- **Trade-offs:** a ROM call costs a dispatch through `os_metacall` per use, which is
  accepted (E6); until #33 lands, the duplication remains.

### O2. Every routine starts with a header comment that is its contract
- **Purpose:** callers in asm, the B runtime and bdos rely on exact register behaviour.
- **Rationale:** there is no type system or calling convention beyond G4, so the header
  comment is the only spec.
- **Usage:**
  ```
  ;=============
  ; #NN: NAME(args) - description
  ; IN:   reg - meaning
  ; OUT:  reg - result / preserved / rubbish
  ```
  `#NN` must equal the real `os_metatab` index. Update the header in the same change as the
  code.
- **Trade-offs:** comments can drift; review them as carefully as the code.

### O3. Removed routines keep their table slot and point at `os12_comperror`
- **Purpose:** old programs fail loudly instead of calling the wrong routine.
- **Rationale:** follows from G1. In 1.2 the software `inc16/dec16/add16/sub16/mul16/div16`
  were replaced by CPU instructions, but their slots stayed.
- **Usage:** to retire a routine, point its slot at `os12_comperror` (fatal `0xce`), keep the
  `; #NN: … - removed` header, and update `docs/04-bcos.md`.
- **Trade-offs:** dead slots take table space.

### O4. `error` continues, `fatal` halts; error codes come from one shared list
- **Purpose:** consistent user-visible failure behaviour.
- **Rationale:** the monitor must keep running after user mistakes, but must stop on
  corrupted state.
- **Usage:**
  - `error` (`0x15`) for recoverable problems such as a bad argument or a tape error;
  - `fatal` (`0x14`) for quit (`0xf0`), compatibility (`0xce`), unexpected errors
    (`0xff`) and a B division by zero (`0xfd`, C23); under bdos a running program's `fatal` ends the
    program and returns to the shell (D19);
  - new codes go in `bcos.md` and `docs/04-bcos.md`.
- **Trade-offs:** messages are just codes ("error 03"); the user needs the docs to read them.

### O5. The monitor UI is single-letter commands with fixed-width hex arguments
- **Purpose:** the smallest possible parser in ROM.
- **Rationale:** only the first character is dispatched, and arguments are exactly
  4 (address/length) or 2 (byte) hex digits, parsed by `parsehex16/8`.
- **Usage:** new commands get an unused letter. They parse their arguments from
  `var_promptbuf` with `nextword` + `parsehex*`, and are listed in `data_help`, `bcos.md`
  and `docs/04-bcos.md`.
- **Trade-offs:** cryptic for users; no decimal input; a 32-character line limit.

### O6. A program reads the bcOS version from slot 0x34, and reads the slot before it calls (#35)
- **Purpose:** a program or bdos can tell that the ROM is too old for it, and stop with a clear message.
- **Rationale:** an empty slot holds `0x0000`, and `os_call` jumps to whatever the table holds. Calling an empty slot on an old ROM
  jumps to the reset entry, which boots again, so the caller must look first.
- **Usage:**
  - `os_version` (`0x34`) returns the version in `csci`: major in `cs`, minor in `ci`. As a word it is major × 256 + minor, so an
    unsigned compare orders versions;
  - a caller that may meet an older ROM reads the word at `0x0074` first and calls the slot only when it is not `0x0000`;
  - a version bump changes the banner, the header, the ROM file name and `os_version` together (extends G9 and G12).
- **Trade-offs:** discs built with a bdos that needs the new version do not boot on the ROM of an older release. Old discs still
  boot on the new ROM. Slots `0x35`–`0x36` stay free.

### C34. Host diagnostics show the original file, line and column; `--source-comments` names the source lines (#28)

- **Decision.** A located error or warning uses the A6 form `<file>:<line>:<col>: error: <message>`, followed by the source
  line and a caret. The preprocessor builds a source map with one entry per preprocessed line: the file, the original line
  number and text, and how columns map after `#define` substitution. The map is passed explicitly: `preprocess_with_map()`
  (`bc.py`) returns the text and the map, `preprocess()` stays a wrapper that returns the text, and `compile()` takes the
  map and the source-comment flag as keyword arguments. No module-level state holds them (D-2).
- **Deepest failure.** A grammar rule label (`labelled()` in `bc_grammar.py`) replaces parsy's expected list only when the
  rule failed at its own first character. Otherwise the deeper failure is kept, so a missing `;` is reported at the end of
  its line, not at the start of the enclosing function (D-3).
- **Positions on nodes.** The grammar gives each node the text index of its first character, in `Instruction.position`.
  It is a plain attribute: not a constructor argument, not part of equality and not in `str()`, so the tests that build nodes
  positionally still compare them by value. `Context.add_error` and `Context.add_warning` take that position. A node without
  one, or a compile without a map, gives the unlocated form.
- **Wording.** `bc_source.syntax_error_message` uses the assembler's rule: with at most five expected items the message lists
  them, otherwise it names the unexpected token, end of line or end of file. The join error keeps its own text. `bc` keeps its
  own copy and does not import `bc81asmc_diag` (D-5).
- **Flag.** `--source-comments` (off by default, flat or `--obj`) writes `; <file>:<line>` before each function and each
  statement that emits code, through `Context.emit`, so the IR and the bytes are unchanged (D-6). With `--tok` or `--ir` it
  is a usage error, exit code 2.
- **Scope (D-1, flagged deviation).** No BC64 change. BCC and BCC2 already print the file and line of the error, but not the
  column or the caret; BCC3 names the `.IR` file and the function, with no line. The column and caret for BCC and BCC2 are
  left for a follow-up issue.
- **Constraints.** `bc_ast`, `bc_grammar`, `bc_log`, `bc_labels` and `bc_stdlib` do not import `bc_source`, because
  `scripts/measurements/precedence_audit.py` loads them from an older git ref. The parser still recurses deeply, so the
  positions do not lower the depth that `sys.setrecursionlimit(2000)` allows.
- **Rationale.** The owner prefers explicit values to hidden state (D-2), and the grammar's labels were hiding the true
  location of a syntax error (D-3).
- **Trade-offs:** the map costs one entry per preprocessed line. A `#define` value inside a line maps to the first character
  of the name, so a position in a long substituted value is coarse.

### C35. `#stack` places the B stack and `#overlay` places one module (#367)
- **Purpose.** Let a bc128 program use slot 2 even when its image exceeds 16 KB.
- **Format.** Both lines take a hex address like `#heap`. Kinds 3 and 4 fit the existing
  `ADDR` records in `.TOK`, `.IR`, `.BAI` and BOF v2. No record layout changes.
- **Stack.** Only the module defining `F_main` may set `#stack`. Its stub then uses `__stack`
  instead of `__end`, which still means the end of the root. The root must end below
  `#stack` and the stack must start below `#heap`. Flat B loads the address directly and
  asserts that the image ends below it. The CPU stack is unchanged.
- **Overlay.** Put `#overlay` in the module source. A shared B header would move every
  includer. Naming the area locally avoids carrying a module name in each address record.
  Flat B ignores the line. G27 covers the link and the files.

---

## bdos (`src/bdos/`)

### D1. bdos is written in B; only the boot loader is assembly
- **Purpose:** use the OS to exercise the compiler, and keep OS code high-level.
- **Rationale:** the project's goal is a working language compiler. bdos is its biggest test
  and its main driver for optimisations (C4).
- **Usage:**
  - shell and bdio in `bdos.b`/`bdio.b`;
  - shared constants in `bdioh.b`;
  - `asm "…"` only for register-level glue (calls into bcOS, port I/O);
  - `boot.basm` has to fit in one 128-byte sector, so it stays assembly.
- **Trade-offs:** bdos size depends on compiler quality; compiler bugs surface as OS bugs.

### D2. A tiny shell; every real command is an external `.PRG`
- **Purpose:** keep the resident part small and make tools independently replaceable.
- **Rationale:** a micro-kernel style, as in early DOS/CP/M. Built-ins are limited to
  `exit`, `bcos`, `help` and `a:`/`b:`.
- **Usage:**
  - a program is `NAME.PRG` with the X attribute, built with `#code 0x4000`;
  - it reads its arguments from `BDIO_CMDPROMPTADDR` (`upstring` + `strnextword`);
  - it supports `-h` for usage and `[d:]` drive prefixes on file arguments;
  - it ends with a normal return;
  - it is added to `buildtools`/`buildapps`, `makedisc` (its `btap2bin` line) and `src/disc.bddmanifest`.
- **Trade-offs:** every command loads from disk; no pipes or scripts yet (roadmap).

### D3. BFS: flat v1 catalog and contiguous files
- **Purpose:** the simplest file system that supports create, read, write and delete.
- **Rationale:** a fixed 16-byte catalog entry (number, start track/sector, length in
  sectors, attributes, 8+3 name) needs no on-disc allocation bitmap.
- **Usage:**
  - names are upper case and space-padded (`"LS      PRG"`); use `bdio_fnormalize` to
    convert;
  - attributes are R `0x01`, W `0x02`, X `0x04`, S `0x80`;
  - new files take the largest free gap (D12). bdio converts the v1 start to a linear word (D27).
  - files are written append-only.
- **Trade-offs:**
  - a contiguous file can fill its gap while other gaps are free.
  - at most 255 sectors (about 32 KB) per file and 248 entries per disk;
  - no directories or dates (bdos 2.0 roadmap).

### D4. One numbered dispatcher (`bdio_call`) with B wrappers; programs use only the wrappers
- **Purpose:** a stable bdos API reachable through the bcOS meta-call (G1, slot `0x37`).
- **Rationale:** the same indirection as bcOS lets bdos move internally. Packing arguments
  into `CSCI`/`DSDI` fits the register convention (G4).
- **Usage:**
  - call numbers live in `bdioh.h`: `0x0X` sectors and drives, `0x1X` files;
  - wrappers in `bdosh.b` pack the arguments (e.g. `(handle << 8) | sectors`);
  - extra parameters go through fixed variables (e.g. the length at `0xfa12`);
  - shell-only internals stay out of the dispatcher.
- **Trade-offs:** an extra indirection per call; argument packing is easy to get wrong in
  new wrappers.

### D5. Static resources in fixed memory, no dynamic allocation in the kernel
- **Purpose:** predictable memory use in a fixed map (G2).
- **Rationale:** a kernel heap allocator would cost code size and could fail at run time.
- **Usage:**
  - one write and four read descriptors at `0xfa14` and `0xfa24`, 10 bytes each.
  - one 128-byte buffer per handle from `0xfb80`, write first.
  - sector buffers at `0xfa80` and `0xfb00`.
  - opening more files returns an error rather than allocating;
  - `malloc` (`stdmem.b`) is for user programs, which choose their own `#heap`.
- **Trade-offs:** hard limits on open files; buffered I/O is limited to one sector of
  buffering per handle.

### D6. TextEd files keep the `0x13` line-end text format (#47, D1)
- **Purpose:** one stable on-disc format for TextEd text files.
- **Rationale:** `0x13` is the `CHAR_LF` of both `texted.b` and `cat.b`, so `cat -c` already
  shows the records as lines (` !ln`); existing files such as `TEST.B` and `saveLines` already
  use it. Switching to `0x0a` was rejected: it would break those files and `cat -c`, for no gain.
- **Usage:**
  - one record per line, `<decimal line number> <text>` followed by `0x13`;
  - one `0x00` after the last record, then zero padding to the end of the sector;
  - the loader stops at the first `0x00` or at the end of the file (format details in
    `docs/05-bdos.md`, TextEd file format).
- **Trade-offs:** not a plain-text format for host tools, which expect `0x0a` line ends.

### D7. Optional services are opt-in includes (#2)
- **Purpose:** a bdio call any program may use, whose wrapper lives in its own include file, so
  programs that do not use it do not grow.
- **Rationale:** the compiler links every function of every included file, so a wrapper added to
  `bdosh.b` or `std.b` grows every program (TEXTED has 2 bytes left in its disc slot). The RNG is
  a bdos call (`BDIO_RANDOM` = `0x1a`), not a bcOS call: ROM growth would change the free-memory
  line of every bcOS golden.
- **Usage:**
  - `#include bdosh.b`, then `#include random.b`; `random(max)` returns `0..max-1`, or the whole
    16-bit word for `max` = 0;
  - the include file contains no `#include` itself (duplicate definitions are build errors);
  - tests seed the emulator RNG with `--random-seed N` (see E7).
- **Trade-offs:** the caller must include the files in the right order; the modulo has a slight bias.

### D8. The system disc is built from a manifest by `ftool mkdisc` (#37)
- **Purpose:** catalog lengths and start tracks come from the real files, and a disc that does not fit fails the build.
- **Rationale:** the hand-made binary catalog drifted from the builds (`CP.PRG` was truncated, so `cp` failed). The tool places files back to back and checks every limit before it writes anything.
- **Usage:**
  - the manifest is `src/disc.bddmanifest`: one file per line, `NAME.EXT SOURCE ATTRIBS [OPTIONS]`, where the options are `role=boot|catalog|system` (the first three lines, in order), `at=T/S` (linear sector `T × 16 + S` in every geometry, S from 0 to 15) and `max=N` (a fixed slot of at most N sectors). The layout requirements of the system disc are stated there;
  - `BDOS.SYS` has a catalogued slot of 160 sectors, zero after the bdos build; the boot loader reads only up to
    the last sector of the file, which `mkdisc` sets in the boot sector (D22);
  - all 248 catalog entries are numbered, as `format` does; at most 247 are used, so the catalog is never full;
  - all checks run before the output is written; a failed build writes no output file.
- **Trade-offs:** a file that grows moves the files after it. Old discs copied before #37 number only entries 0–15, so a 17th file would overwrite `BOOTSECT.BIN`'s entry: re-make them (see `docs/05-bdos.md`).

### D9. `strnextword` returns the address of the terminating NUL when there is no next word, never 0 (#82)
- **Purpose:** one word-scanning contract for every program that parses the command line, so a missing argument is detected the same way everywhere and a pointer returned by the scanner is always a valid address in the buffer.
- **Rationale:** option A, the existing contract. TextEd already tests the first byte (#1), and the other tools read the NUL as an empty word. Option B (return 0 when there is no next word) would need a 0 check in each of the seven callers and would grow every program that includes `strings.b`, while TEXTED has almost no slack. The dead first definition `strnextwordnull` (it returned 0) had no caller and was deleted, which makes every program that includes `strings.b` smaller.
- **Usage:**
  - `strnextword(P)` skips the word at `P` and the spaces after it, and returns the address of the next word, or of the terminating NUL when there is none;
  - the result is never `0`; a missing argument is detected by `peek8(result) = NULLCHAR`, not by comparing the pointer;
  - the function's comment in `src/bdos/strings.b` states the same contract.
- **Trade-offs:** the NUL-pointer result is not visible from the name, so a caller that compares the pointer with 0 (as an option-B caller would) reads a missing word as present; the contract must be kept in the comment, `docs/05-bdos.md` and here.

### D10. `ftool` moves host text to and from TextEd files: numbered records, no overwrite, strict export (#112)
- **Purpose:** put a host text file (a B or assembly source) on an existing disc as a file TextEd can load, and get a TextEd file back as host text, without any BC64-side reader.
- **Rationale:** `importsector` writes raw sectors with no catalog entry, and `mkdisc` builds only fresh discs from a manifest, so neither can add a text file to a disc that already exists. The tool writes the record format of D6, and it places the new file where bdio would place a file TextEd saves, so the tool, bdio and TextEd agree on the disc.
- **Usage:**
  - `ftool importtext DISC.bdd host.txt NAME.EXT` numbers the lines 10, 20, 30 …, adds a catalog entry with attributes R W, and places the file in the largest free gap, the rule bdio uses for a file TextEd saves (#41, D12);
  - an existing name is refused, never overwritten. Rewriting in place cannot grow a file, and freeing its entry leaves a gap that later files may take (#41, D12);
  - a blank host line is stored as one space, because `readLines` skips records with no text. A host line of exactly one space is refused, since it could not be told apart from a blank line;
  - the character set is tab and printable ASCII; any other byte is refused;
  - `ftool exporttext DISC.bdd NAME.EXT host.txt [--numbers]` is strict: a malformed record is an error and the host file is not written, so a test cannot silently lose lines. Without `--numbers` each line is the record text, and a one-space text becomes an empty line; with `--numbers` each line is the whole `<number> <text>` record;
  - both commands validate everything before they write, and an error leaves the disc or the host file unchanged.
- **Trade-offs:** a file cannot be replaced by `importtext`; remove it first (`rm`, which leaves a gap) or import under another name. A host line of exactly one space cannot be imported. Tabs are kept as they are; whether BASM or BCC accept them is their concern. The 80-character, 6553-line and 255-sector limits come from TextEd and the catalog, and `docs/05-bdos.md` lists them.

### D11. Utilities parse arguments with `bdosargs.b` (#43)
- **Purpose:** one implementation of the drive prefix, option and file-argument parsing that the bdos utilities share, instead of a copy in each tool.
- **Rationale:** each of the six utilities had its own `getdrive`, `changeDriveIfNeeded` and `-x` matching, and four of them repeated the `[d:]name.ext` sequence. The helpers are in a separate include (D7), not in `bdostls.b`, so `texted`, which parses no command line, does not grow for nothing. All six tools include `bdostls.b` and `bdosargs.b`, including `ls` and `format`, because `argfile` calls `bdio_fnormalize`.
- **Usage:**
  - include order in each utility: `std.b`, `bdosh.b`, `strings.b`, `bdostls.b`, `bdosargs.b`; `bdosargs.b` contains no `#include`;
  - the helpers are `getdriveletter`, `getdrive`, `changeDriveIfNeeded`, `getswitch`, `argfile` and `printusage`, with their contracts in `docs/05-bdos.md` ("Argument library"); `DRIVEPRESENT` is defined there;
  - a new utility parses its arguments with these helpers and does not keep its own copy. `texted` is not ported because it has no command-line arguments; porting its interactive `l`/`s` file names to `argfile` would add drive prefixes, i.e. change its command syntax.
- **Trade-offs:** until #16 (no dead-code elimination) every tool pays for all the helpers, so the ported tools grew: `cat` +457, `cha` +536, `cp` +613, `rm` +495, `ls` +978 and `format` +956 bytes (`src/bc/code_size.csv`, rows of 2026-11-23). The library removes the duplicates but saves no bytes today; its gain is one place to fix parsing. `getswitch` returns only the matched letter, so each tool keeps its own option precedence.

### D12. bdio puts a new file in the largest free gap; a file that outgrows it stops with `disc full` (#41)
- **Purpose:** reuse the sectors that `rm` frees, so a disc no longer fills up for good after a few create and delete cycles, without moving any file.
- **Rationale:** the size of a file is unknown when it is created, so a rule that picks a gap that fits would need the size up front, and growing a file in place would move others. Choosing the largest gap and never moving a file touches no other file; the cost is that a file that grows past its gap is cut at the gap end. The reserved area is fixed by constants, not by catalog entries, so a damaged or hand-edited catalog cannot send a write into the boot sector, the catalog or the BDOS range. The used-sector map is built only in `fcreate`, the one place that allocates, so a drive change reads only the free-sector total that `ls` shows.
- **Usage:**
  - Reserve linear sector 0 for boot, `0x01–0x1f` for the catalog and `0x20–0xbf` for BDOS.
    Allocation starts at `0xc0` and stops before `BDIO_DISC_SECTORS` (D27).
    The default build has 1,856 allocatable sectors (D20).
  - `fcreate` builds the default used-sector map at `0x3ed0` (`BDIO_USEDMAP_ADDR`, 256 bytes) from a fresh catalog scan, takes the longest free run (the tail of the disc counts; on a tie the lowest start wins), starts the entry at its start with length 1 and limits the write handle to the gap end; with no free sector it returns `BDIO_FILE_DISC_FULL` (`0xf3`) and writes no catalog entry;
  - a write that needs a sector at or past the gap end writes nothing more; `fclose` then saves the catalog entry with the sectors that were written and returns `BDIO_FILE_DISC_FULL` instead of the handle. The file is never moved and no other file is touched;
  - `ftool importtext` uses the same rule and tie-break, and fails with `disc full` before it writes when the text does not fit the largest gap;
  - `ls` prints the total free sectors of the allocatable area (`BDIO_VAR_FCAT_TOTALFREE`), computed at catalog read; the used-sector map is not built there;
  - one error value, `0xf3`, covers both places (one value per meaning, #38). A failed data write gives `0xf4` on close. `0xf5`–`0xfa`, `0xfc` and `0xfe` stay free.
- **Trade-offs:** the largest-gap rule can leave several small gaps that no file can use, so a disc can report `disc full` while some free sectors remain; a file that outgrew its gap keeps the sectors that fit and must be removed by hand. `DEFRAG` (moving files together) is a follow-up. Creating a file while the write handle is open is not supported (not guarded).

### D13. The bdio entry is a stub in `bdioa.basm` that calls the B function `bdio_dispatch`; programs start through `bdio_run` (#125)
- **Purpose:** remove the last text `asm "…"` from `src/bdos` and `src/bcc64` (the `bdio_call` prologue, the FDD port
  output, the program start, the slot install, `kil`), and fix the frame the dispatcher used.
- **Rationale:** `bdio_call` is entered by bcOS (`os_metacall`, slot `0x37`), not by a B call (G16 "entry from outside B").
  So the entry is an assembly stub and the work is plain B. Before, the B `bdio_call` put its locals at the current
  `sys_stackhead`, which during a program run is the frame base of `execute` (the shell): a bdio call of the program
  overwrote `execute`'s locals. Starting the program through a B call moves `sys_stackhead` past those locals first.
- **Usage:**
  - the stub `bdio_call:` is inside `.sect F_bdio_install` of `bdioa.basm`, after the `ret` of `F_bdio_install`, so the
    section that installs the stub brings it along (every section stays a global `F_name` section). It stores A (byte,
    offset 0), CSCI (word, offset 1) and DSDI (word, offset 3) through `xsxi` (G26), calls `F_bdio_dispatch`
    and returns its result in CSCI. The stub has no frame of its own (G16, C17).
  - `bdio_dispatch(byte regA, word regCSCI, word regDSDI)` in `bdio.b` is the former `bdio_call` body; branches, call
    numbers and results are unchanged. A new bdio call is a branch there;
  - `bdio_load(Pfnameext)` (shell-only, `bdiofile.b`) finds, loads and checks a program and returns `BDIO_FEXEC_OK`; it does
    not run it. The shell's `execute` reselects the original drive, calls `putnl()`, then starts the loaded program with
    the B call `bdio_run(BDIO_USERMEM)`. `F_bdio_run` calls `com_run`, which saves the CPU stack pointer,
    switches banks and calls the program. The dispatcher's frame lies above the frame of `execute`.
  - `bdio_install()` puts `bdio_call` in bank 7 slot `0x37` (`0x007a`). Bank 0 uses `com_call` (D24).
  - `bdos_halt()` (`F_bdos_halt` in `bdosa.basm`) is `kil`; `bdio_fddout(byte value)` writes `value` to `FDD_PORT`, and
    `bdio_configure`, `bdio_iosec` and `bdio_setdrive` send their bytes through it in the order the asm did;
  - `putdecwnl` calls `putnl()` instead of a text `cal :print_newline`;
  - `src/tests/test_no_text_asm.py` fails if a `.b` or `.h` under `src/bdos` or `src/bcc64` has a text `asm "…"`. Raw-byte
    `asm item, …;` (C10) is allowed.
- **Trade-offs:** each bdio call costs two extra calls (stub to dispatcher) and the store helpers; the argument layout of
  `bdio_dispatch` is copied by hand into the stub, so a change of its parameters must change the stub. `BDOS.SYS` grew from
  17,966 to 18,114 bytes; `helloworld` and `texted` grew by 14 bytes (the `putnl` call). The slot address `0x007a` exists
  in `bdioa.basm` and in `bdosh.h`.
- **Related:** C14, C17, G16, D12 (the same `bdio` area).

### D14. The shell searches the active drive, then the other drive; a drive prefix on the program name searches only that drive (#128)
- **Purpose:** run the utilities on A after `b:`, and a program on B after `a:`, without copying them, and keep the active drive the one the user chose.
- **Rationale:** the system utilities and the BC64 toolchain live on A, while the work disc is in B. The search order is fixed, not configured. Rejected: a configurable search path variable (no use case, and it costs bdos bytes); leaving drive A active while the program runs (the program would start on A, and `ls` would list A instead of B).
- **Usage:**
  - a plain name is searched on the active drive, then on the other drive (A when B is active, B when A is active; A1), and the second search happens only on "not found" (`E0`), from A always on B (owner, PR #202); an empty other drive makes the machine ask for a disc name, as a bare `b:` does; other errors are reported with no fallback, so a same-named program on the active drive always wins;
  - `X:NAME` searches drive X only, with no fallback; a bare `a:` or `b:` still changes the active drive;
  - the shell reselects the active drive before the program runs, so the program starts with it and the prompt keeps it;
  - headless runs mount a disc in B: the e2e harness (`run_session`) and the smoke test mount a blank disc when a test names none, so the `Disk B name:` prompt never eats a typed line;
  - the rule is documented in `docs/05-bdos.md` ("Shell").
- **Rejected alternatives:** searching B from A only after B was selected in the session (amendment A2, reverted by the
  owner in PR #202: the rule is "the other drive", always). A new FDD "has disc" command (new hardware ABI, out of scope)
  and a headless-only emulator change (emulator semantics) were not needed: the tests mount a disc in B instead.
- **Trade-offs:** `b:xyz` used to change the drive and ignore `xyz`; it now runs `XYZ.PRG` from B. A same-named program on the active drive that cannot run (for example, no X attribute) hides the one on the other drive; the user runs that copy with its prefix (`a:NAME` or `b:NAME`). From A with no disc in B, a mistyped name asks for a disc
  (`Disk B name:`).

### D15. Libraries are objects; every disc program and the kernel are linked by `blink.py` (#126)
- **Purpose:** build the discs from linked images, not from flat compiles, so each library function exists once per image and the
  pipeline uses the object format and linker that BLINK (phase 3) will copy.
- **Rationale:** since #121 `bc --obj` writes objects and since #117 `blink.py` links them, but the build still pasted every library
  into every program. With C13's include rule a library is compiled once, so the libraries must compile alone, and the programs
  need nothing but the headers. Dependencies live in the library source, not in the header: BASM (PRE) reads `stdio.h`, `bdioh.h`
  and `bdosh.h` (`bdosha.basm` includes `bdosh.h`), so those headers must stay free of `#include`/`#link` lines.
- **Usage:**
  - **library layout (bdos):** `X.h` (defines and prototypes), `X.b`, and `Xa.basm` for assembly routines; the objects are
    `std stdio strings stdmem bdostls bdosargs bdosh bdioh bdio random bank`. `bdioh` is a library too (`bdioh.b` has
    `bdio_getstart`, `bdio_setstart` and `bdio_printexecres`); `bdio.h` is new and holds the prototypes of `bdio.b` (the bdio defines stay in
    `bdioh.h`; `bdio` is in the shared libs of `src/tests/e2e_areas.py`, so `bdio.b` and `bdio.h` trigger every e2e area);
  - **dependency lines:** a library `X.b` starts with `#include X.h`, then `#include Y.h` and `#link Y` for each library it
    uses (and `#link Xa` for its module). In `X.o` they are `de` records, which blink follows transitively, so a program names
    only its own libraries. In flat mode the lines are harmless (C14: no `Y.basm` for a B library);
  - **programs:** a program includes the `.b` of what it calls (flat builds paste, object builds link) and, for the bdioh
    defines and stdio functions it uses, adds `#include bdioh.h`, `#include stdio.h` and `#link stdio` itself: a flat
    `#include bdosh.b` used to bring them in through `bdioh.b` -> `stdio.b`, an object build sees only `bdosh.h`;
  - **build:** `./buildos` assembles `runtime.basm` and every `*a.basm` with `bc81asmc --obj`, compiles every library with
    `bc --obj`, then `./bcl bdos/bdos` and `bdos128.py` (D24). `./bcl path/name` is `bc --obj path/name.b` then `blink.py path/name --map path/name.map`.
    `buildtools` and `buildapps` run `./bcl` for each program; `buildasm` stages the sources and the library objects in
    `build/asm`, builds the bcc64 libraries (`rdr pre bofw basmi`) with `bc --obj`, `basma`, `basm2a` and `prea` with
    `bc81asmc --obj`, and links `basm` and `basm2`. blink finds the library objects in the main object's folder and
    `runtime.o` in `src/bc/`, so no `--lib` is given;
  - **discs:** the manifests name the `.prg` files (`BDOS.SYS` is `build/bdos128/bdos128.prg`, `BASM.PRG` is `build/asm/basm.prg`);
    `makedisc` converts only the boot sector. `*.prg` is ignored by git;
  - **flat mode stays** (`./bcc`) for the ROM, the boot loader, `debug`, `fddtest`, `src/bc/code/*` and the e2e probe programs;
  - `scripts/code_size.py` also measures the linked images as `prg/<stem>` rows, next to the flat rows.
- **Trade-offs:** the build has two compile paths (flat and object) and more steps (about a dozen library objects before any
  program); a library's dependency list is kept by hand, and a missing `#link` shows only at link time (a module-not-found or
  undefined symbol error). Every linked image is 6 bytes shorter than its flat compile, so
  a program that crosses a sector boundary (CHA.PRG) is one sector shorter and the files after it move. A program needs
  `#include bdioh.h`/`stdio.h` lines the flat build did not need.
- **Related:** C13 (the include rule), C14, G15, G17 (the `--map` file), D8, D13.

### D16. The compiler, assembler and work discs; every text file on a disc is TextEd; library stems are at most 8 characters (#129)
- **Purpose:** ready-made discs for working on the BC64: a compiler disc for drive A (the tools, the runtime and the library objects
  and headers), the assembler disc with library headers and an empty work disc for drive B.
- **Rationale:** TextEd records are the official source format of the BC64 toolchain (owner, #129; an open item of
  the retired self-hosting roadmap). A disc holds no plain text, so one reader format serves every source on a disc. RDR's
  plain-text reading stays for host files and tests; only what goes on a disc is fixed. A library stem is at most 8 characters because
  `X.O` and `X.H` must be disc names: `bdostools` became `bdostls`. The discs are named after their tools (owner, #129): `bcc.bdd` is
  the compiler disc, `basm.bdd` the assembler disc, and `work.bdd` the work disc.
- **Usage:**
  - `src/bcc.bddmanifest` builds `bcc.bdd` (bootable, drive A): the system files of `os.bdd`, `LS`, `CP`, `RM`, `TEXTED`, `RUNTIME.O`,
    the library `.O` files and the library `.H` files. Library files are `R` (no `W`): drive A is read-only during builds. The object
    set is closed: every module a library object needs is on the disc. `bdio`, `bdioa`, `bdosa` and `fddtesta` are not on it;
  - `src/basm.bddmanifest` builds `basm.bdd` (bootable, drive A): the system files, `BASM.PRG`, `BASM2.PRG` and the ten library headers,
    so `#include X.h` on drive B resolves on drive A (D14 and the PRE search order);
  - `src/work.bddmanifest` builds `work.bdd` (drive B): only the three system entries (boot sector, `DISC.CAT`, `BDOS.SYS`), so it
    boots and the bdos tools, which open the catalog as a file, work on it. It has no other file. An all-zero image does not work;
  - manifest option `kind=text`: mkdisc encodes the host text file as a TextEd file, as `ftool importtext` does (D6, D10). Any encoding
    error is a `MkdiscError` naming the manifest line, raised before anything is written. `kind` is not allowed with `role=`, and no other
    `kind` value is accepted. Every text file on a disc is `kind=text`;
  - `mkdisc` prints the free sectors. `makedisc` builds `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`.
  - the bc64 release zip ships the five images as built outputs next to the ROM (`scripts/make_release.py` `BC64_BUILT_FILES`); a missing
    one is refused with the build hint;
  - `bcc.bddmanifest` includes BLINK and all three BCC passes.
  - the free sectors are recorded in `docs/05-bdos.md`, and the discs are described in the README release notes.
- **Rejected alternatives:** plain-text headers on the disc (against the TextEd rule; a reader would then need both formats on the BC64);
  a separate script for the new discs (`./makedisc` already builds the others).
- **Trade-offs:** the compiler disc has 818 free sectors in the #40 build, so every later tool story spends some of them; the library files are
  read-only, so a build on drive A cannot change them.
- **Related:** C13, C16, D6, D8, D10, D14, D15.

### D17. `format` needs an explicit drive, refuses the current drive and asks before it erases a disc (#158)
- **Purpose:** a disc is never formatted by accident. `format` (full or `-q` quick) erases the target's files, so the command must name the drive, must not touch the drive it is running on, and must confirm.
- **Rationale:** a bare `format` used to format the boot drive (A), which wiped the system disc under the user. The fix needs a rule for "boot drive": bdio keeps no boot-drive record (no such variable in `bdioh.h` or `bdos.b`), and bdos always boots from A, so "A" is not the right test. Refusing A outright would make formatting A impossible even from a system disc in B. The rule is therefore "the drive you are on" (the current drive). In the bug's scenario the current drive is A, the boot disc, so the bug is closed either way. The confirmation covers quick format too: a quick format replaces `DISC.CAT`, which loses every file on the disc as surely as a full format.
- **Usage:**
  - the drive is required: after an optional `-q`, the next word must be an explicit `a:` or `b:`; anything else (no word, `foo`, `c:`) prints the `-h` usage and writes nothing;
  - the current drive is refused: a target equal to the active drive prints `error: cannot format the current drive` and writes nothing;
  - otherwise `format` asks `format drive X: (y/n)? ` (quick: `quick format drive X: (y/n)? `) and formats only on `y` or `Y`; any other answer, including an empty line, prints `format cancelled` and writes nothing;
  - the rules are documented in `docs/05-bdos.md` (the utilities table, `format` row) and pinned by `src/tests/test_e2e_bdos_format.py` on the booted system.
- **Rejected alternatives:** refusing drive A always (formatting A would then be impossible, even from a system disc in B); a "boot drive" record in bdio (a new state for one command); a confirmation for full format only (a quick format destroys the catalog and the files just as well).
- **Trade-offs:** `format` takes one more line of input, so scripts and the e2e command table answer the question (the cmdtable golden gained the question and a `y` line); the usage is printed for a missing drive too, with no separate error line.
- **Related:** D14, D16.

### D18. `format` returns 0 only on success, a quick format keeps the system layout, and a full format puts `BDOS.SYS` where the boot loader reads it (#166)
- **Purpose:** `format` reports only real failures, a quick format leaves a disc that is still a system disc, and a disc made by a full format boots.
- **Rationale:** (D-1) 0 is the only success code of `checksourcedrive`, `createcatalog` and `format`; `format error: XX` is printed only on a non-zero result. The old "ok" codes `CHECK_BOOTBINOK` (0xc0) and `CHECK_ALLOK` (0xcf) were non-zero, so they overlapped the error test and `main` printed `format error:` after a successful format. `createcatalog` also read an uninitialised result, so a quick format returned 0x15 and wrote nothing. (D-2) A quick format keeps the disc's `BDOS.SYS` entry in place, so the disc stays a system disc and the next `format -q` still accepts it; the new catalog holds `BOOT.BIN`, `DISC.CAT` and that entry, so `ls` shows no files and `ls -a` shows the three system entries. This reading is flagged for owner confirmation. (D-8, owner: "boot must stay at place!") `boot.basm` loads the disc's `BDOS.SYS` from sectors 0x20..0xbf (02/00..0B/0F), but bdio never allocates below 0xc0, so the full format put `BDOS.SYS` at 0C/00 and such a disc could not boot. A full format now copies `BDOS.SYS` sector by sector to the boot loader's sectors and catalogs it there with the source length and system attributes, the layout `ftool mkdisc` gives. The copy is sector-level because `bdio_fcreate` cannot place a file there.
- **Usage:**
  - `format -q d:` on a system disc leaves `ls d:` with no files and `ls -a d:` with `BOOT.BIN`, `DISC.CAT` and `BDOS.SYS`; a second `format -q d:` still works;
  - `format -q d:` on any other disc prints `error: drive X: is not a system disc`, then `format error: XX`, and writes nothing; both discs stay byte-identical and the shell stays on the source drive;
  - `format d:` writes a system disc that boots, and prints no `format error:` on success;
  - the e2e tests are in `src/tests/test_e2e_bdos_format_quick.py` (booted system, `format -q b:` and `format b:` with A current, never bare `format`, D17); the rules are in `docs/05-bdos.md` (utilities table, `format` row).
- **Rejected alternatives:** a two-entry quick catalog (`BOOT.BIN` and `DISC.CAT` only: it drops `BDOS.SYS`, so the disc is no longer a system disc and `format -q` refuses it next time); changing bdio's allocator (it never allocates below 0xc0) or the boot loader (`boot.basm` reads 0x20..0xbf): both change shared code for one tool.
- **Trade-offs:** a quick format keeps the old `BDOS.SYS` sectors, so it does not reclaim their space; the full format copies one more file range, so `format` grows (`FORMAT.PRG` from 7193 to about 7994 bytes, +11 %, recorded in `src/bc/code_size.csv`); the golden of `test_e2e_bdos_cmdtable` shows the new quick-format output.
- **Related:** D17, D12, the disc layout in `src/disc.bddmanifest` (`BDOS.SYS at=2/0 max=160`).

### D19. Under bdos a runtime fatal ends the program and returns to the shell (#136)
- **Purpose:** a fatal error in a B program (C23 division by zero, or any runtime `fatal`) returns the
  user to the shell instead of halting the machine.
- **Rationale:** the owner asked that `fatal` escape to bdos and accepted that memory may be corrupted
  (#136). bdos loads and runs the program, so the shell is the place to return to. Outside bdos, and
  when no program runs, the old halt stays.
- **Recovery (D24).** The installer saves bcOS slot `0x14` (`0x0034`) at `0xfa50` and installs `com_fatal`.
  - `bdio_run` saves the kernel's `sys_stackhead` at `0xfa4e`. `com_run` records `ss:si` at `0xfa4c`
    before switching banks and calling the program. A nonzero pointer means a program is running.
  - With no program, `com_fatal` jumps to the original handler, which halts. Otherwise it prints
    `fatal error XX at AAAA` with the return address of the runtime fatal call, drops the pending command
    and restores the CPU stack and kernel mapping. As on normal return, `bdio_run` restores the B head
    and `xsxi` and clears the saved pointer.
  - `com_eject` restores the original slot when the shell leaves for the monitor.
  - bcOS's own direct `cal :fatal` (monitor `q`, `os_end`, `os12_comperror`) does not use the slot and
    still halts.
- **Trade-offs:** the program's memory may be corrupted after the escape, and its open file handles are
  not closed (follow-up #230). bdos's own faults still halt, because no program is running then.

### D20. The default disc has 128 tracks (256 KB, 1,856 allocatable sectors); tracks 64–127 are a logical second side (#216)
- **Purpose:** give one disc room for the development disc of phase 3.1 (the compiler passes, BLINK, the library objects and headers, about 900–985 sectors), which does not fit in the 832 allocatable sectors of a 64-track disc.
- **Rationale:** the emulator has no sides or heads, so a second side is only a range of track numbers. Doubling the tracks to 128 keeps the linear sector numbering (`track × 16 + sector`) and bdio's unsigned word compares. The owner's comment on #216 is that old 128 KB release discs need not work here, so the emulator needs no read-past-end or grow-on-write logic: every disc this repo builds or creates by default is 256 KB.
- **Usage:**
  - by default the drive has 128 tracks (`FloppyDriveV1.TRACKS`): 128 × 16 × 128 B = 262,144 B per disc. `ftool`, `ftool mkdisc` and the e2e harness derive their default sizes from it, and a new empty disc is 256 KB;
  - default bdio geometry (`bdioh.h`): `FDD_TRACKS` `0x80`, `BDIO_DISC_SECTORS` `0x0800` (2,048), `BDIO_DISC_ALLOCSECTORS` `0x0740` (1,856, allocatable 12/0..127/15). The constants are literal hex, so BASM reads them as written; `test_bdioh_disc_full` keeps them consistent;
  - `ls` on an empty formatted disc shows 1,856 free sectors (`0740`);
  - the five file buffers are in the common area. The used-sector map stays in bank 7 (G2, D12).
- **Trade-offs:** a 128 KB image from an older release is not supported; reads past its end return whatever the host file gives. For the 80 × 32 test build see D27 and E24.

### D21. bdio_fdelete keeps the catalog compact (#247)
- **Purpose:** a delete must not hide the files listed after the deleted one for the rest of the session. BCC, BCC2, BASM,
  BLINK and `rm` all delete files, so the rule belongs in bdio, not in each tool.
- **Rationale:** every catalog scan stops at the first entry with length 0, and the free-entry logic treats the first empty
  entry as the end of the catalog. So a delete keeps the used entries contiguous, the rule `rm` already followed. Chosen over
  making the scans skip zero-length rows, because bdio, BLINK's catalog reads, the host `read_catalog` and `ls` all rely on
  "first empty entry = end", and over a fix in each tool, because five tools delete.
- **Usage:**
  - the delete finds the last used entry L with a fresh catalog scan, not from `BDIO_VAR_FCAT_FREEENTRY`, which a drive change
    may have made stale;
  - if the deleted entry is L, its row gets length 0. Otherwise its row takes L's record (start track and sector, length,
    attributes, name), the entry number byte stays with its row, and row L gets length 0. Only the sectors that change are
    written;
  - the delete leaves `BDIO_VAR_FCAT_FREEENTRY` at the new end, so a later `fcreate` or `ls` sees the compact catalog;
  - the delete uses the scan buffer and the temp sector buffer, not the file buffers or the used-sector map;
  - `rm` calls `bdio_fdelete` and has no compaction code of its own. The return codes are unchanged.
- **Trade-offs:**
  - a write handle must not be open during a delete: its `fclose` writes its length into its stored catalog row, which the
    delete may have moved. This is documented, not guarded, and no caller does it;
  - a catalog that already has a hole (from an older build) is not repaired. The delete still works on it, but only the files
    before the hole can be found.

### D22. `mkdisc` sets the last sector that the boot loader reads, in the boot sector (#45)
- **Purpose:** the boot loader reads `BDOS.SYS` by its real length, not the 160-sector slot, without loader code that finds the length and without a catalog read.
- **Rationale:** `mkdisc` is the only step that has the final boot file and the kernel together, and it costs no loader bytes. The #45 loader used all 124 bytes before the signature, so a length read in the loader had to be tightened to fit. Two such options fit, and they were rejected for the reasons below.
  The #40 loader uses 110 and pads the next 14 with zeros. It compares the low byte of
  its 16-bit linear counter with the patched operand. Each sector in the slot has a unique
  low byte. The current 13,641-byte file takes 107 reads from `0x20` through `0x8a`.
  The loader checks for READY once after each read. A load error prints `err` and
  returns to the bcOS monitor.
- **Options compared** (measured for #45 on bc64 and bc64+, with every loader read counted; byte counts are of the 124 usable loader bytes):
  - patch the last sector in `mkdisc` (chosen): built and booted on both profiles; loader code unchanged (124 bytes, 0 free), 109 reads (160 before); a larger `BDOS.SYS` written raw over the slot (116 sectors) does not boot; no existing test changes;
  - count the sectors before the loader is assembled, with a generated header: built and assembled, not booted separately, because its bytes equal the chosen option's (124 bytes, 109 reads). Rejected: `boot.basm` no longer assembles from a clean clone, and 5 assembler tests and 1 layout test fail;
  - read the length from the catalog entry: built and booted. The first version was 130 bytes, which does not fit; tightened, it is 124 bytes and fits, with 109 reads and one extra catalog sector. Rejected for a regression, not for lack of room: after `rm -f bdos.sys` the disc is left unbootable, because `rm` moves the last entry into row 2. A raw larger `BDOS.SYS` does not boot either, because the catalog keeps the old length;
  - a length byte in the head of `BDOS.SYS`: built and booted, 114 bytes (10 free), 109 reads. Not tried with a raw replacement. Rejected: the byte sits in the compiler's entry head, so either `mkdisc` changes the kernel's bytes or both linkers learn a special case;
  - read `__end` from the kernel's entry stub: built and booted, 122 bytes (2 free), 109 reads, and a larger `BDOS.SYS` written raw boots and reads 116 sectors. Rejected: the loader then depends on the operand bytes of one compiler-generated instruction, and #301 has already changed that encoding;
  - an end marker: not built. Rejected on the sector count: a marker reads at least one sector too many. A zero byte is no marker either, because 12 of the 109 sectors start with `00` (one starts with `00 00`).
- **Usage:**
  - the last sector is `0x20` + (sectors of the file) − 1, where sectors = file size divided by 128, rounded up. A file that fills the slot gives `0xbf`;
  - the value is the operand of `mov a, 0xbf` at offset `0x3c` of the boot sector (`bd_dend`, `0x0e3c`), so it is written at offset `0x3d`. `boot.basm` keeps `0xbf`, so `src/bdos/boot.sector` still reads the whole slot;
  - `mkdisc` replaces the byte only when offset `0x3c` holds `11 bf`. Any other boot file that passes the checks is copied unchanged; rejecting it broke 92 of the 154 `ftool` tests, whose synthetic boot sectors are valid input;
  - the planned entry carries the patched bytes, and the input file is never modified;
  - three guards against drift: an `.assert` in `boot.basm` fixes the address of the instruction, a unit test assembles the real `boot.basm` through `mkdisc`, and the e2e test counts the reads on the built disc;
  - someone who writes a new `BDOS.SYS` over the slot with `ftool importsector` must also import `bdos/boot.sector`, or rebuild the disc with `mkdisc`.
- **Trade-offs:** the catalog still shows the 160-sector slot for `BDOS.SYS` (D8), so `ls -a` does not show the real length. The kernel must end below `0x3ad0`. In #45 it ended at `0x450e`, leaving 5,874 bytes. The kernel diet of #45 removed 27 bytes (13,865 → 13,838): the unused write to `0x0d90` in `bdio_new_fcat` (nothing reads it), an unused local, a needless copy and a result that is overwritten. The define `BDIO_VAR_FCAT_NEWENTRYADDR` stays, and `0xfa10` is reserved.

### D23. A program can leave one command for the next shell prompt (#132)
- **Purpose.** One `bcc hello` builds `HELLO.PRG` even though each pass occupies the same program memory.
- **Decision.** Only the shell loads and runs programs (`bdio_load`, `bdio_run`). Each pass closes its files,
  prints `ok`, requests its successor and returns normally. Each program starts with fresh stacks.
  The shell needs no return code to decide whether to continue.
- **Storage.** Reserve 45 bytes at `0xfe00` for the pending line, separate from the current arguments.
- **Call.** `bdio_chain(Pcmdline)` (`0x1b`) replaces the pending line and returns the number of characters
  copied, excluding NUL. Empty input or more than 44 characters clears the request and returns zero.
  The last call wins. The call leaves the disc and `BDIO_VAR_LASTERROR` alone.
- **Lifetime.** Before reading keys the shell copies the line to `0xfa52`, clears the request, echoes
  the line and dispatches it normally (D14). A load failure cannot retry it. Start-up and runtime fatal
  recovery (D19) clear it too. A program can deliberately request itself again.
- **Compiler.** BCC → BCC2 → BCC3 → BLINK, passing the source drive explicitly. Each pass checks the word
  after the name for an exact match. Use `-c` to stop before linking (libraries have no `main`), or `-s` to run only
  that pass (preserve intermediates for comparisons and measure one pass). BLINK still refuses an
  existing `NAME.PRG`. Delete it before rebuilding.

### D24. bdos on BC128 (#306)
- **Purpose.** Let bdio use buffers in slots 1 and 2 while a program has data banks mapped there.
- **Decision (owner, 2026-12-30).** Keep the shell with bdio in bank 7. Reserve the top 2 KB of bank 3
  (`0xf800–0xffff`) as the common area. The shell shares libraries with bdio and can call it directly.
  Switching out bank 0 would hide any shell strings and buffers kept there. Bank 0 is a fallback
  if the kernel outgrows bank 7. The CPU stack lies below the common data so an overflow reaches
  program memory first. The used-sector map and name buffer stay in bank 7 (G2).
- **Boot.** The existing loader starts the installer in bank 0. It copies common code into bank 3
  and fills bank 7 through slot 2. A separate link gives bank 7 a call table and copies of the
  bcOS routines it needs (G18). Slot `0x37` initially points to `com_call` for the kernel's runtime check.
- **Calls.** Bank 0 slot `0x37` enters common code. It saves port `0x6`, selects bank 7 in slot 0,
  repeats the call and restores the saved mapping (E23). The program runs with banks 0–3.
  Return and fatal recovery (D19) restore banks 7, 1, 2, 3. Eject restores the original bcOS fatal slot.
- **Programs.** `bdio_run` calls `com_run` to enter programs at `0x4000`. A fatal returns through
  `com_fatal` to the same cleanup in `bdio_run`. See the [bc128 map](../../05-bdos.md#bc128-layout).
- **Build.** `./buildos` runs `bdos128.py` to combine installer, common code, page 0 and kernel.
  The 12,233-byte kernel starts at `0x0280` and has `__end` at `0x3249` (G2).
  All shipped discs share this 13,641-byte `BDOS.SYS` and the addresses in `bdioh.h`. The legacy map
  belongs to releases through `bc64-v2.0`.

### D25. Programs for bc128 (#307)

- **Owner decision (2026-12-30).** bdos 1.5 loads programs at `0x4000`. The tools build only
  the bc128 layout. Use the released tools for legacy programs. Keep existing names and use
  bc128 in new text. The default profile is `bc128` for the CLI, web console, tests and measurements.
- **Compatibility.** Keep released shells unchanged. BOF v2 identifies bc128 objects (G15).
  The shared runtime entry carries `BP`, `0x0128` and the linked address at offset 4. Checking
  all three lets the shell reject unmarked programs and system images with `0xfb` (G7).
- **Start-up.** Before touching bc128 data, read slot `0x37` at `0x007a`. A pointer below
  `0xf800` means legacy or absent bdos. Print `needs bDOS 1.5 (bc128)` and return. A released
  shell enters at `0x6000`, so use relative jumps, adjust the message by `0x2000` and use only
  bc8183 instructions. This tests the layout without calling bdos. The #306 prototype also passes.
- **Rejected port test.** Access to the bank ports stops the emulator on either flat profile.
  On bc128 a legacy disc and a running program can both show the reset mapping.
- **G12 exception.** Keep `src/bc64/testdata/legacy/os-bc64-v2.0.bdd.gz` as a frozen test input.
  It supplies a real released shell offline. Current tools cannot rebuild it.

### D26. Data banks for bc128 (#308)

- **Owner decision (2026-12-31).** The opt-in library `bank` only reads and switches
  mappings. The programmer of each tool and of bdos must follow the
  [mapping rules](../../05-bdos.md#data-banks). A wrong slot or bank is undefined.
  The owner rejected slot, bank and B stack head checks and refusal codes.
  The caller knows which code, stack frames and data must stay visible.
- **Slots.** Keep both slots 1 and 2 available to code below `0x4000`, such as
  bdos in bank 7. Restricting the library to slot 2 would cost the kernel a window.
  A disc program removes its own code if it switches slot 1. It can switch slot 2
  when the image and B stack stay below it and the heap starts at `0xc000`.
  C35 also lets a larger program put the B stack in bank 3 and keep the code
  needed during a switch in fixed memory.
- **Line storage.** [TextEd](../../05-bdos.md#texted-memory-map) maps banks 4–6
  into slot 2. A window pointer loses its meaning on a switch. A word reference
  keeps the bank selector (1–3) in the top two bits and the offset in the low 14.
  Zero means no line. TextEd reuses whole free places. Its records stay within a
  bank. Ordinary `malloc` needs contiguous memory. Keep allocation in TextEd
  so the library imposes no record format on other programs.
- **Limits.** TextEd checks the 32,640-byte file limit before creating a file.
  It keeps an oversized text in memory instead of splitting it across files.
  The running program owns banks 4–6. Sharing them with a RAM disc belongs to #309.

### D27. Linear sectors in bdio and the boot loader (#40)

- **Decision.** Geometry is a build constant shared through the literal
  [geometry block](../../05-bdos.md#disc-geometry) in `bdioh.h`. A mismatch between
  the build, disc and drive is not detected (E24). The default is 128 × 16. Only
  `test_e2e_geometry` built and booted 80 × 32 in the emulator. That build moves
  the used-sector map to `0x3e90` for 320 bytes. It still ends before `0x3fd0`.
- **Reason.** A linear word lets the loader, bdio, `format` and BLINK count and compare
  sectors across track boundaries. The v1 bytes stay compatible. Catalog v2 (#39)
  and load addresses (#42) remain open.
- **Conversions.** The loader (D22) and `bdio_iosec` shift and mask the sector for
  drive commands. For a sector at or beyond the disc end, `bdio_iosec` sends track
  `0xff` to prevent wraparound. The drive reports `0xe2` for a read or `0xe3` for a write.
  `bdio_getstart` and `bdio_setstart` convert the v1 entry's track and sector bytes.
- **Layout.** `BDIO_VAR_FCAT_SCANSECT` at `0xfa02`, `BDIO_VAR_FCAT_FREESECT` at `0xfa05`
  and the exclusive `BDIO_VAR_FCAT_GAPEND` at `0xfa0a` are big-endian linear words.
  Each 10-byte descriptor holds `CURRSECT` at +2 and `FCATSECT` at +6 in the same form.
- **Callers.** Update and rebuild callers of `bdio_readsect(sector, buffer)` (`0x00`)
  and `bdio_writesect(sector, buffer)` (`0x01`). Pass the linear word in `CSCI` and
  the address in `DSDI`. The two-argument wrappers replace the old three-argument calls.

### G12. Only sources are committed; build before test; generated `.basm` files say so
- **Purpose:** keep build output out of the history, so PRs show only real changes, and make every test run on binaries built from the sources in the same run (#90, #92).
- **Rationale:** compiler output churned every PR that touched the compiler, and the ignore list had drifted from what was tracked (37 tracked-but-ignored files).
- **Usage:**
  - a `.basm` with a `.b` of the same name in the same folder is a build output; ignored, never committed;
  - ignored: `.genb`, `.btap`, `.lst`, `.map` (the assembler listing and symbol map, #9), `.sector(s)`, `.b81`, `.bdd`, including the ROM `bcos_v1_3_0.b81` and `src/os.bdd`. Committed exceptions: `bdos/testb.sectors` and the frozen legacy disc (D25), hand-written `.basm` (`bcos.basm`, `boot.basm`, `examples/*.basm`);
  - every `.basm` written by `bc` starts with `; generated by bc from <name>.b - do not edit`;
  - CI guards it: `git ls-files -i -c --exclude-standard` must print nothing, no tracked `X.basm` may sit beside a tracked `X.b`, and the e2e job runs `run_tests.py --group e2e` (which builds) and fails if `git status` is not clean afterwards; nothing is restored;
  - `run_tests.py` (all and e2e) builds `buildos`, `buildtools`, `buildapps`, `makedisc` first; `--no-build` skips it, `--group unit` never builds; current shell tests boot a temp copy of the fresh `os.bdd`; the real-ROM tests are in `test_e2e_rom.py`;
  - `release.yml` builds, checks the tree is clean, runs the tests with `--no-build` and zips the built ROM and the discs (`scripts/make_release.py` `BC64_BUILT_FILES`); people who only want to run the machine use the bc64 Release zip;
  - after a fresh clone, build with `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc` before `./run` or the e2e tests (`./run` says so); `debug`, `fddtest` and `src/bc/code/*` are built on demand with `./bcc`.
- **Trade-offs:** a fresh clone needs a build before it runs; a build failure fails the e2e job; the e2e tests are slower by the build time.

---

### G13. Test pyramid: mostly unit tests, e2e in a happy-path tier and a full tier split into areas
- **Purpose:** keep CI fast and green-able while the e2e suite grows: the full e2e run took 9m30 on one CPU and hit the 10 minute limit (#175).
- **Rationale:** every e2e module boots the emulator, so e2e is the expensive layer; functionality belongs in unit tests, and e2e covers only
  what a booted system shows. A short happy-path tier gives a PR fast feedback, and the full suite runs after the merge, split by area so the jobs
  run in parallel and only for what a change can affect.
- **Usage:**
  - the pyramid and the tiers are described in `README.md`, "Testing"; an edge case goes into a unit test when possible, else into the full e2e tier;
  - tiers: `happy` (explicit test ids, `HAPPY` in `src/tests/e2e_areas.py`, at least one per area that has modules), `quick` (`full` without the
    `SLOW` modules: every other module whole, a slow module only its `HAPPY` ids, dropped when it has none; with `--changed`, a slow module runs whole
    when a source it pins (`SLOW_PINS`), its own test file or a helper it imports changed) and `full` (every e2e test; happy ⊆ quick ⊆ full).
    `python3 run_tests.py --tier happy|quick|full` (default `full`). `SLOW` = the modules that take 120 s or more run whole on their own
    (`--jobs 1`, from `--timings`; #319, D-14), listed by hand (a new slow module is added to `SLOW` by hand). A slow module's source pins name only the repo paths that only that
    module checks, so editing one of them runs its identity test even in quick;
  - areas are the doc pages: `emulator`, `assembler`, `compiler`, `bcos`, `bdos`, `bcc64` (apps and utilities are bdos; the BC64 toolchain in `src/bcc64/` is bcc64, #118). `MODULE_AREA` maps every e2e module
    to one area (a unit test fails for an unmapped one; the runner still runs an unmapped module in the full tier). `--area NAME` (repeatable)
    runs the modules of those areas; the assembler has no e2e module yet, so selecting only it reports FAIL "no e2e tests selected";
  - triggers are path rules in `src/tests/e2e_areas.py`, at **module** level since #319: the emulator, the assembler including bcOS, the compiler and
    runtime, the tools the build imports, build scripts, harness, test data, `run_tests.py` and the workflow run every module; the boot closure of
    bdos (followed from `#include` and `#link`) runs every module that boots bdos; the closure of a program runs the modules that run it; a disc's
    sources and manifest run the modules that inspect it; data pins run their module; a changed test module or helper runs itself or its importers;
    an undeclared module is selected by every source (a unit test fails for it); docs, `scripts/` and unit tests run none; an unknown path runs all.
    Each module declares its programs, discs, data pins and boot flag in `MODULE_USES`. The area functions keep their contract (the areas of the
    selected modules). The CLI `python3 src/tests/e2e_areas.py changed --base <sha> --head <sha>` prints the JSON list of areas (each runs whole in CI),
    and all areas when the base cannot be resolved; `modules --paths P...` (or `--base/--head`) prints the selected modules;
  - CI concurrency: each master push has its own concurrency group, so it is never cancelled or replaced while pending (each push selects areas from its own diff); a newer PR run cancels an older run of the same PR;
  - `--jobs N` (default: CPU count) runs the e2e modules as parallel `unittest` processes and merges them into one result with the same counts;
    `--jobs 1` and `--update-golden` run one process (goldens are shared between modules);
  - CI (`.github/workflows/tests.yml`): `unit` on push and PR; `e2e-happy` on PR only (timeout 5 minutes; after the happy-path run it also builds the source discs with `./makesrcdisc`, so an overflow fails the PR); on push to `master`, and on the nightly 03:00 UTC and manual runs (every area), `e2e-areas` selects
    the areas and an `e2e (<area>)` matrix job runs each (timeout 60 minutes, `fail-fast: false`); a docs-only push runs no e2e job;
  - nightly and manual runs cover every area on the default profile, `bc128`.
  - a new e2e test is added to the map, and to `HAPPY` only if it is a main flow;
  - development loop (D10, changed by #319): while developing, run the tests of what you touch (`python3 -m unittest` in the suite directory;
    `run_tests.py --group e2e --module NAME` for an e2e module). One impacted run, `--group unit` then `--group e2e --changed origin/master --tier quick`
    (`scripts/verify.sh`), is the check before pushing; `--group e2e --tier happy` remains the PR CI check and a smoke run. The full suite is not
    run before a PR (owner rule, 2026-12-09); the full tiers run per area on master. See G22. Stated in `README.md`, "Testing".
- **Trade-offs:** PRs do not run the full e2e suite, so a PR can merge with an edge-case failure that only the master run catches; the owner
  accepted this (#175). The map must be kept in step with the tests (checked by unit tests). The chain reaction runs every area for most source
  changes, so the saving is mostly on docs, bdos-only and test-only changes. The quick tier leaves the whole runs of the slow modules out (their happy ids
  stay in quick, and a change to a pinned source, the module's own test file or a helper it imports runs the module whole); the full run of them is on
  master. Since #319 the chain reaction is cut at module level (G22), so a change to one library no longer runs every area.

### G14. One ISA module is the only place the bc8183 encoding is written
- **Purpose:** the CPU and the assembler cannot disagree on an opcode, because there is one copy of every number (#5).
- **Rationale:** the opcodes were written twice, in `src/bc64/bc8183_cpu.py` and `src/bc81asmc/bc81asmc_ast.py`, and only an agreement test caught a drift. One module of plain data removes the second copy. A table of every instruction form (opcode nibble, length, nibble layout) in the same module is the base a disassembler decodes with (#178).
- **Usage:**
  - `src/bc818x_isa.py` holds registers, condition codes, opcode nibbles, mode bits and sub-opcodes, ALU operation numbers, stack tags, the `KIL` byte and the form table `FORMS`. It is plain data: it imports nothing from the tools and has no side effects;
  - no other file writes an opcode or encoding literal; the CPU and the assembler import the names (a source-guard test checks this);
  - the emulator has `src/` on `sys.path`; the assembler, which runs with `src/bc81asmc/` first, appends `src/` to `sys.path` before importing the module;
  - to change an encoding, edit the module and `docs/02-assembler.md`, add tests on both sides, and extend the agreement and form-table tests.
- **Trade-offs:** the tools now share one import outside their own folders, so each must find `src/` on its path. A mistake in the module breaks both tools at once, which the agreement and form-table tests are there to catch.

### G15. Object files are BOF v2, a record stream whose layout is frozen
- **Purpose:** one object format for every tool that writes or reads `.o` files: `bc81asmc --obj` (#115), `bc --obj` (#121), the
  linkers `blink.py` (#117) and BLINK, and later BASM and BCC3 on the machine. The layout is a contract between them, like G1 (#113).
- **Rationale:** bdos files are read strictly in order (no seek) and a writer can't know sizes before it writes, so the format is a
  stream of short records with no index. One section per function makes dead-code elimination exact. 16-bit fix entries keep the
  target in the placeholder, so a call or jump costs 1 fix byte. The design and its sizes are in
  [07, "Object file format"](../../07-toolchain-design.md#object-file-format); the record layout was decided on 2026-11-13
  and the section records `SECTSTAT`/`SECTABS` in #113.
- **Usage:**
  - every record is `tag(1) length(1) content[length]` (content at most 255 bytes; a reader skips a record it doesn't need by its
    length); 16-bit values are big-endian (G6); a name is the rest of its record and carries no length of its own;
  - the records:

    | Tag | Record | Content | Meaning |
    |---|---|---|---|
    | `b0` | header | `version(1) module-name` | always first, so the tag is also the magic number |
    | `ee` | `EXTRN` | `name` | declares symbol number k (k = 0, 1, 2… in order of the `ee` records); defined in this or another module |
    | `de` | `NEED` | `module-name` | from `#link module-name`: `module-name.O` must be linked too; missing is an error |
    | `ad` | `ADDR` | `kind(1) value(2)` | from `#code` (0), `#heap` (1), `#codelimit` (2), `#stack` (3) or `#overlay` (4) (C35, same BOF v2 record) |
    | `55` | `SECTSTAT` | `name` | starts a relocatable section (one function plus its strings); the section offset starts at 0; kept only if something kept refers to it |
    | `5a` | `SECTABS` | `address(2) name` | starts a section placed at `address`: never moved, always kept; the section offset starts at 0 |
    | `91` | `GLOBL` | `name` | the global symbol `name` is at the current section offset |
    | `c0` | `CODE` | `bytes` | code/data bytes appended to the current section, placeholders included |
    | `1a` | `LABEL` | `n(2)` | local label n is at the current section offset |
    | `ab` | `ABS` | `value(2) name` | an absolute global symbol (from `.def`) |
    | `f1` | fix `ABS16` | `offset(1)…` | 16-bit absolute address at each offset; the target is in the placeholder |
    | `f2` | fix `REL15` | `offset(1)…` | 15-bit relative offset (`jrx`, `clr`); the target is in the placeholder |
    | `f8` | fix `HI8` | `(offset(1) target(2))…` | high byte of the target's address |
    | `f9` | fix `LO8` | `(offset(1) target(2))…` | low byte of the target's address |
    | `fa` | fix `REL7` | `(offset(1) target(2))…` | 7-bit relative offset (`jmr`) |
    | `fb` | fix `HILO` | `(offset(1) target(2))…` | high byte at `offset`, low byte at `offset + 2`: the `18 hh 14 ll` of `.mv csci, :x` |
    | `ed` | `END` | – | end of the module: `ed 00` |

  - fix records patch the `CODE` record they follow; each `offset` is a position in that record. A target is 16 bits: top bit clear =
    symbol k (the k-th `ee` record), top bit set = local label n in the low 15 bits. `f1`/`f2` keep the target in their 2-byte
    placeholder, so an entry is only the offset; `f8`, `f9`, `fa` and `fb` have 1-byte placeholders (written as `00`) and carry the
    target in the entry. There is no addend. `REL15`/`REL7` are encoded as the assembler does (G5); a target out of range is a link
    error naming the symbol;
  - writing rules, which make the output deterministic: the `CODE` record is flushed when full, before a `LABEL`, `GLOBL`, `SECTSTAT`,
    `SECTABS`, `ee` or `END`, and before a template (or raw `asm` item) that wouldn't fit whole, so a placeholder never straddles two records;
    `de`, `ad` and `ab` records flush the open `CODE` record too, so the bytes before them are written first;
    the fix records follow their `CODE` record directly, in tag order `f1`, `f2`, `f8`, `f9`, `fa`, `fb`, with offsets ascending,
    empty lists not written, and a list over 255 bytes continued in another record with the same tag; every symbol a fix refers to
    is declared by an `ee` record before the `CODE` record that uses it, written at its first use (a call within the module goes
    through an `ee` too; `91` defines a name but allocates no number); a `de` for every `#link` and an `ad` for every `#code`, `#heap`,
    `#codelimit`, `#stack` or `#overlay` line is written where it appears, repeats included;
  - sections: a `SECTSTAT` (`55`) section is relocatable and the linker keeps it only if something it keeps refers to it. A
    `SECTABS` (`5a`) section is placed at the absolute `address(2)` instead of being appended to the image; it is not moved, it is
    always kept, and overlapping another section is a link error naming both. An `.org` file assembled with `--obj` is one
    `SECTABS` section at its `.org` address (A10). There is no flags byte. The dead-code roots are every `SECTABS` section plus the
    first section of the first linked object, the entry (the runtime entry stub, or the entry of an assembly-only program), which
    is placed at `#code`. The runtime entry stub refers to `F_main`, so a B program's roots are the same as "from `main`" today.
    Section offsets start at 0 either way, and fix-ups in a `SECTABS` section resolve like any other;
  - The version byte in the header is `02` for the bc128 layout. All records have the same format as in version 1.
    Both linkers reject `01` (legacy) and ask for a recompile. Old linkers reject `02` as unknown.
    Change the version for any change to a record layout or flag meaning.
  - reader rule (owner, #118): a reader stops at `END` and ignores any bytes after it, because bdos files are whole sectors, so a `.o`
    written on disc can have zero padding after `END`. Writers stop at `END`.
  - worked example: the byte-exact `HELLO.O` of `word main() { puts("hi"); return 0; }` is in
    [07, "Object file format"](../../07-toolchain-design.md#object-file-format).
- **Trade-offs:** no index, so a linker reads every object twice (symbols, then emit); a `CODE` record holds at most 255 bytes and an
  `ee` flushes it, so short records cost 2 bytes of header each (a `.o` measured 1.7–1.9 × the code size in #115, mostly from `LABEL` records, and less after #188; see 07, "Size"). A new kind of section takes a new tag and a version bump. The two section tags are the
  owner's decision in #113 (they replace a flags byte).

### G16. The B calling convention is a frozen ABI, with fixed symbol names (ABI version 2, #211)
- **Purpose:** assembly modules (`.basm`, `runtime.basm`) call B and are called by B, and modules from different tools are linked
  (G15). So the way arguments, results and registers are passed, and the names of the symbols, are a contract, like G1 (#113).
- **Rationale:** until now the convention was only how the host compiler happens to work (C2). Writing it down as it is today costs
  nothing and keeps every existing library working; changing it later would break every assembly routine. The design is in
  [07, "The calling convention becomes an ABI"](../../07-toolchain-design.md#the-calling-convention-becomes-an-abi) and
  ["Symbol names"](../../07-toolchain-design.md#symbol-names); every rule below was checked against `src/bc/bc_ast.py`
  (`EXPRESSION_CALL`, `FUNCTION_DECLARATION.add_func_params`, `STATEMENT_RETURN`, `Context.push_scope`/`emit_stackhead_down`).
- **ABI version 2 (#211).** G16 was amended in place; the callee now moves the frame. History: version 1 (#113) had the caller move
  `sys_stackhead` forward past its own locals before `cal` and back after it, and the callee never moved it. Version 2 keeps the
  argument layout, the result, the registers and the symbol names, and changes who moves `sys_stackhead` (the rules below).
- **Frame pointer (#301).** `sys_stackhead` is authoritative and `xsxi` mirrors it. Both flat and object entry
  load `xsxi` from the initial head without pushing. After writing the cell, `stackheadrll8` and `stackheadroll`
  set `xsxi` to the new head, including around nested arguments. The first preserves `csci`, the second returns
  the head in it.
- **Kernel crossings (#301).** In `bdioa.basm`, `bdio_call` sets `xsxi` from the kernel head before dispatch,
  and `bdio_run` restores the saved kernel head and its mirror after either `com_run` or `com_fatal` returns (D19).
  The stub leaves the kernel mirror in place. The frameless `F_bdio_call` in `bdosha.basm` saves the result
  on the CPU stack across `peek16` of its own program's head, sets `xsxi` and restores the result in `csci`.
- **Short access (#214, C21; no compiler emits it since #327).** The eight C21 entries in `runtime.basm` are still there, but
  no compiler emits `cal :<entry>` any more: the host and BCC3 use the bc8186 short `E3`/`E5` frame forms (G23, G25). The
  ABI and the `stackvar8*` routines are unchanged.
- **Usage:**
  - **frame:** a function with a frame of F bytes (its parameters, the hidden variadic count word, and the high-water mark of the locals
    live at once: locals of disjoint inner `{ }` blocks share slots, computed before the body, with no code for entering or
    leaving a block (#212; see C2 and C8)) moves `sys_stackhead` forward by F in its prologue (`STACKHEAD += F`, the short
    form below 127, the long form from 127) and back by F before every `ret` (`return` and falling off the end). The epilogue
    preserves `csci`. A function with F = 0 has no prologue and no epilogue. While a function runs, `sys_stackhead` points at the end
    of its frame, which is where the next callee's frame starts. Recursion works because every activation moves by its own F;
  - **arguments:** the caller stores them at `sys_stackhead` +0, +1 or +2, …, which is past its own frame, and `cal`s, with no move
    (short frame stores or long runtime calls). An argument's offset is the sum of the sizes of the arguments before it (byte 1,
    word 2): in `poke8(word Paddr, byte value)`, `Paddr` is at 0 and `value` at 2. On entry the callee finds them at +n, and its
    prologue then moves past them (they are its first F bytes). Hand-written bc8186 assembly reads them with
    frame instructions at `xsxi` (G26); the runtime helper `mov a, 0x02` + `cal :stackvar8gt8` still exists;
  - **own variables:** the frame layout is still "arguments first, then the locals, each at the sum of the sizes before it,
    counted from the frame base". The encoded offset of an own variable is negative, `offset - F` (the short form `0x80 | n` for
    n through 127 on bc8186, `stackvarget/set*` with `a = 0x01` for longer ones). The layout is positive from the frame base, but the code
    cannot encode it that way: a callee does not know how big its caller's frame was, so the only fixed point it has is the end of
    its own frame, where `sys_stackhead` points after the prologue. (The Proposal of #211 said "positive offsets"; the AC and the
    single `sys_stackhead` pointer need the negative encoding, so the story deviates from that wording only, not from any AC.);
  - **nested calls:** arguments are evaluated and stored left to right. A call that is evaluated while an outer call has k bytes
    of arguments already stored (`f(a, g(b))`, or a call inside a `printf` argument) is wrapped in `STACKHEAD += k` /
    `STACKHEAD -= k`, so it does not overwrite them, and k is not counted for the slot being evaluated. Own variables read while
    wrapped are shifted by k. With k = 0 there is no wrap. These are the only moves left at call sites;
  - **variadic functions** (`printf(word PformatStr)***`): a hidden word with the number of arguments is added before the declared
    parameters (offset 0), then the fixed arguments, then the extra ones, each as a word. For `printf`: the count at 0, `PformatStr`
    at 2, the extra arguments at 4, 6, …;
  - **return value:** in `csci`, which callers use whole (C3). A routine whose prototype says `byte` must return it with `cs` = 0, so
    a caller can treat the result as a word. A `return e` leaves `e` in `csci`, and the unwinding `STACKHEAD -=` preserves `csci`;
  - **registers:** `xsxi` is callee-saved. `esei`, `A`, `F` and the other working registers are caller-saved. A caller keeps live values on the CPU stack, as generated
    code does. The CPU stack is balanced on return;
  - **calling B from assembly:** store the arguments at +n past the routine's own frame and `cal`, with no move. A routine that
    keeps its own software-stack frame moves past it first (`stackheadrll8`, as in generated code) and back after. A leaf routine
    that keeps nothing on the software stack doesn't touch `sys_stackhead`, and is entered with `sys_stackhead` at its frame base,
    reading its arguments at +n;
  - **entry from outside B:** code entered by something other than a B call is an assembly stub that stores the arguments and calls
    B: bcOS calling `bdio_call` through slot `0x37` (D13), which stores them at +0, +1 and +3 of the current `sys_stackhead`
    (free space past the running function's frame), and the compiler-generated program entry, which sets `sys_stackhead` to the
    end of the image and calls `F_main` (whose prologue then moves it);
  - **symbol names:** a B function `name` is the global symbol `F_name` (one namespace, so the prefix keeps B's `peek16` apart from
    the runtime's `peek16`). `G_name` is reserved for B globals. Every other label (jump and string labels of a B function, assembly
    labels like `poke16` or `sys_stackhead`) is local to its module and isn't callable from B by name. An assembly routine callable
    from B defines `F_name`, exports it with `.global F_name`, and B sees it through a prototype in a `.h` file, which gives the
    argument sizes the caller needs: `byte poke8(word Paddr, byte value);`;
  - **replaces C5 from phase 3:** once programs are linked (#121–#126), "one image, no linker" (C5) no longer holds; this decision
    and G15 are how modules fit together. Until then C5 describes how the host builds work.
- **Known quirk:** the host compiler doesn't truncate a `byte` function's return value today: `byte f() { return 300; }` compiles to
  `mov cs, 0x01` / `mov ci, 0x2c` / `ret`, so the caller sees 300. The ABI rule above is what callers may rely on and what assembly
  routines must follow; B code that returns a value above 255 from a `byte` function is outside it.
- **Trade-offs:** the software-stack frame layout and the argument offsets are frozen, so an optimisation such as keeping arguments
  in registers needs a new ABI version (as the move from caller to callee was version 2), not a quiet change (roadmap item 5b,
  inline variable access, only changes how generated code reads variables, so it stays compatible). Version 2 moves the frame
  once per function instead of once per call site, which saves code (#211), but a function that is called from few places and
  has a large frame gains little. Nested calls still need a wrap. Saving live working registers costs extra pushes in callers.

### A16. cal, jmp and jrx take no a:f target
- **Purpose:** `cal pair`, `jmp t, pair` and `jrx t, reg` read an address or offset from a pair. The assembler rejects `a:f` there, and any other operand that is not one of the pairs `csci`, `dsdi`, `sssi`, with a positioned `cannot encode` error that says why, like `clr` (A9).
- **Rationale:** the owner confirmed on #160 (2026-12-05: "i confirm changes, no need to stop"). `f` holds the flags, so a target or offset read from `a:f` is unpredictable (same reasoning as A8 and A9). The check also closes the silent encodings of non-pairs: `jmp z, ssci` assembled as `sssi`, and `jrx z, pc` assembled as `E2 8F`.
- **Usage:**
  - the register forms of `cal` and `jmp` take `csci`, `dsdi` or `sssi`; `jrx t, r` takes one register of those pairs (`cs ci ds di ss si`; the `jrx` register syntax is unchanged, it names the pair by one register, so the issue's `jrx t, af` is still a syntax error and the `a:f` forms that assembled are `jrx t, a` and `jrx t, f`). Label forms are unchanged;
  - `cal af`, `jmp t, af`, `jrx t, a` and `jrx t, f` are `cannot encode` diagnostics that give the reason and suggest a pair; any other non-pair (`cal ssci`, `jmp z, aci`) reports `'ssci' is not a pair for cal (use csci, dsdi or sssi)`, and `jrx z, pc` reports `'pc' is not a register of a pair for jrx (...)`. The check runs before any byte is emitted, and assembly goes on (`docs/02-assembler.md`, Errors);
  - BASM applies the same rule (its generic `bad operand` message).
- **Trade-offs:** no CPU change: a hand-encoded `A0 10`, `60 01` or `E2 81` still runs, so only the assembler refuses to produce it. No repo source used the rejected forms, so no program changes bytes.

### A17. `#include X.basm` pastes the assembler lines of a part (#252)
- **Purpose:** a source file on the BC64 source discs is at most 255 sectors (the 1-byte catalog length), so the host-built
  ROM source `bcos.basm` must be read from several files (a main file + parts) while it stays one program with the same
  bytes.
- **Rationale:** the issue asks for "several files joined by bc81asmc"; BASM on the BC64 gets the same rule (BC64 side below,
  owner: parity). Only the `.basm` extension pastes, so every header include (B headers,
  A13) keeps its rules and no existing build changes (with no `.basm` include, every output is byte-identical).
- **Usage:**
  - `#include NAME.basm` in the main file or in a part pastes the lines of `NAME.basm` (looked up in the main file's
    folder, like headers) right after the include line, which is blanked to `;` as any directive; the pasted lines are
    assembled exactly as if written there (labels, `.def`, `.assert`, `#define`, `#link`, `#code` work across files);
  - a part may include headers and other parts; an include cycle and a missing part are errors at the include line;
    a `.basm` included from a header is read as a header (a body line there is still an error);
  - the parser text is the main file with the parts pasted in; `bc81asmc_pre.LineMap` maps each parser line back to
    its file and line, so a diagnostic in a part reports `part.basm:line:col` with the part's line, a message that
    names another line says `line L of part.basm`, and a main-file line keeps its own number;
  - the `.lst` shows each line once, in reading order (the include line, then the part's lines); the `.map` is
    unchanged;
  - `bc81asmc_pre.expand_source(path)` returns the whole text (every part in place of its include line), which
    assembles to the same bytes; tests that read the ROM source as one text use it.
- **Trade-offs:** a define, `#link` and `.lst` row are numbered by parser line internally; only diagnostics are
  translated back, so code that reads `context.line_records` sees parser lines.
- **BC64 side (BASM, #252 T8):** BASM pass 1 (`src/bcc64/basm.b`) has the same rule: an included `NAME.BAS` is a part,
  its lines are assembled as if written in place (labels, `.def`, `#link`, `#code`/`#heap`/`#codelimit` across files),
  and every other include keeps the header rule (`unexpected line in a header`); a part included from a header is read
  as a header (`basm_inhdr` checks every file below the main file on the RDR include stack). The include line names
  `NAME.bas` (3-character catalog extension) where the host names `NAME.basm`; otherwise the same files give a
  byte-identical `.o` (`src/tests/test_e2e_basm_parts.py`). RDR opens at most 3 files (main + 2 levels); a diagnostic
  names the part and its own line (`PART.BAS:2: error: …`), as RDR does for any include. Cost: 138 bytes of BASM.PRG.

### A18. `mov pp, :label` and `mov pp, 0xHHHH` replace `.mv` (M17, #300)
- **Purpose:** `.mv pair, :label` was a directive that only loaded a label address into a pair, and the bc8186 frame work
  needed a pair constant as well. A rename gives one form for both, and removes a directive from both assemblers.
- **Decision (owner, 2026-12-15, M17):** a rename only. `mov pp, :label` and `mov pp, 0xHHHH` emit the same two 8-bit
  `mov`s as `.mv` (4 bytes, the `HILO` fix for a label), so every compiled program and ROM keeps its bytes. No new opcode
  is added for pair constants. The forms are valid on the bc8183 too.
- **Usage:**
  - `pp` is a pair of `csci dsdi sssi af` (the pairs `.mv` took) on bc8183; `bc81asmc --cpu bc8186` and BASM also take `esei` and `xsxi`; `mov esa, :label` stays a syntax error (the name rule of [02-assembler.md](../../02-assembler.md));
  - `.mv` is removed from `bc81asmc` and BASM, from every hand-written source (`.basm`, `.b`, `.h`) and from the output of
    both compilers, in #300. A `.mv` line is now an error: BASM `unknown mnemonic: .mv`, `bc81asmc` the ordinary
    parse error at the line (D-7);
  - the history stays as it was written: the CHANGELOG, the spec plans and the analysis pages keep the old `.mv` text.
- **Trade-offs:** a source written with `.mv` no longer assembles, so an old copy needs the rename. The gain is one form
  for label and constant pairs, with no change to the emitted bytes (checked by the byte-identity compare of #300).
- **Related:** C32 (BASM), G14 (the ISA table), G21 (the frame forms).
