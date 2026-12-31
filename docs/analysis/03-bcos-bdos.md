# bc64-2: bcOS and bdos

Part of the [bc64-2 analysis](README.md). The machine underneath is [01-machine.md](01-machine.md).

## Where they stand

**bcOS 1.3** (ROM, `src/bc81asmc/bcOS/`, reference [04-bcos.md](../04-bcos.md)):

- about 3.4 KB at `0x0000–0x0d3d`, linked from `bcos.basm` and five modules (G18), with 66 bytes left before the ROM limit at `0x0d80`.
- the monitor (`d p w x s l r e`, single letters, fixed-width hex, O5), the tape routines, the print, read and parse
  routines, and the system-call table `os_metatab` (56 slots; `0x34` is `os_version` (#35, since 1.3), `0x35`–`0x36` free, `0x37` is the bdio hook);
- six slots point at `os12_comperror` since 1.2 (the removed software 16-bit arithmetic, O3);
- principle O1: the ROM stays minimal; features go to libraries or bdos.

**bdos 1.5** (`src/bdos/`, reference [05-bdos.md](../05-bdos.md)):

- a 128-byte boot loader and `BDOS.SYS` (13,641 bytes, 107 sectors). The installer starts at `0x0f00` in bank 0.
- BFS: a flat catalog of 16-byte entries (8 per sector, at most 248 files), contiguous files of at most 255 sectors
  (32,640 B), attributes `SRWX`, no dates; a new file goes into the largest free gap (D12);
- 1 write handle and 4 read handles, sector and buffered I/O, 16 bdio calls (`0x00`–`0x03`, `0x10`–`0x1b`);
- a shell with `help`, `a:`/`b:`, `bcos`, `exit`, and a search over both drives (D14); every command is a `.PRG` loaded
  at `0x4000`; a runtime fatal returns to the shell (D19);
- utilities `ls cp rm cat cha format`; apps `texted calc theodore hellowrd`; the toolchain discs (D16).

What users and the toolchain hit:

| Limit | Where it hurts | Issue |
|---|---|---|
| no return codes or scripts | `bcc hello` builds one program, but a multi-module project still needs separate commands | #44 |
| 32,640 B per file, 248 files, no dates | big sources and objects; no "newer than" for builds | #39 |
| Geometry is fixed at build time | The system cannot detect a mismatch | #40 done on v1 |
| no load address in the catalog | every program runs at `0x4000`; no relocation | #42 |
| 1 write handle | a tool that writes two files (a linker map, a listing) cannot | |
| output goes only to the printer | no redirection to a file, no pager | |
| The kernel shares bank 7 with its B stack | `__end` is `0x3249` and must stay below `0x3ad0` | #45 |
| no rename | `cp` + `rm` | |
| debug leftovers, removed by #46 (no debug prints in committed code) | noise in output | done (#46) |
| bcOS prints cryptic `error XX` | users need the docs | |

## bcOS 2.0

bcOS should stay a small monitor (O1). bc64-2 gives it two jobs it cannot avoid: driving the new devices for programs
that run without bdos, and staying the stable system-call ABI (G1) for everything.

### With no room (bcOS 1.3, on the bc64 memory map)

Only what fits in 66 bytes, or what frees bytes first:

- the **version call** in slot `0x34` (#35): **done** in bcOS 1.3, `csci` = version; programs and bdos check for bc64-2 features with it;
- **free bytes** only by tidying. The ROM stays bc8183 code and keeps its copy and fill loops. Since #302 bdos
  gets `cpl`/`cpr`/`fil` through `std`'s `memcpy`, `mfill` and `mzero`. Its `strncpy` calls still use the ROM.
  [Step 2.2](08-roadmap.md) links the needed bcOS routines into bank 7 (#306).
- nothing else. The terminal library and the keyboard-status call live in a B library (`term.h`, below) until bcOS 2.0.

### bcOS 2.0 on BC128: growing into bank 0

*The ROM-page idea was on hold after the critique (C3: a window inside the user area could hide the caller's buffer).
The BC128 layout ([01-machine.md](01-machine.md#memory-bc128)) removes the problem without a ROM page: in the 128
layout bdos lives in bank 7, so bank 0 has 12,928 B free (`0x0d80–0x3fff`), and bank 0 is in slot 0 whenever bcOS
runs.*

The ABI stays where it is: the start vector, `os_metacall` (`0x0008`), `os_metatab` (`0x000c`), slot `0x37` (`0x007a`)
and `os_vartab` (`0x007c`), all asserted as today (G18). The new code goes above `0x0d80`, in the 128 layout only; the
legacy layout keeps bcOS 1.x. Then bcOS can afford:

| Feature | Why |
|---|---|
| a **console driver**: `print` handles the terminal control codes (clear, cursor, inverse) and reads the keyboard status and extended keys; new slots `0x35`–`0x36` and an extended table behind one "extended call" slot | programs written for the terminal work with and without bdos; bdos and B libraries call it instead of emitting codes themselves |
| **error texts** (`error 03: bad address` instead of `error 03`) | the monitor becomes usable without the docs |
| a **`b` command** to re-run the floppy boot, and an `m` command to show the bank mapping | recovery after a disc swap; banking visible |
| loading a sector from disc in the monitor | recovery when bdos does not boot |

The memory map below `0x0d80` does not move, so legacy programs keep their addresses. On a bc64 or bc64+ (no banking)
bcOS 2.0 is not possible; there the features go to bdos or a library instead (O1).

## bdos 2.0

### The order matters

Several items change the disc format or the memory map, and doing them one by one would break discs and programs more
than once. Group them:

1. **Process items** (no format change): scripts, redirection, rename, more handles, the RAM disc, kernel diet.
2. **The format change, once** (catalog v2 + linear sectors (done on v1, #40) + load addresses), with a converter and a read path for v1
   discs.
3. **Directories or user areas**, only with the hard disc.

### 1. Process: chaining, scripts, redirection

- **Chaining is implemented (#132, D23).** The owner reopened it on 2026-12-29.
  [`bdio_chain`](../07-toolchain-design.md#chaining) leaves one line for the next prompt.
  Each successful compiler pass requests its successor, so `bcc hello` runs through BLINK.
  The shell clears the line before running it. A runtime fatal discards it.
- **Return codes and scripts (#44)** remain outside the route (owner, 2026-12-15).
  `bdio_run` still zeroes `CS:CI` on normal return when clearing the fatal record.
  An error level for scripts would require preserving `main`'s result and defining fatal cleanup.
- **Batch files** (#44): a `.BAT` (TextEd text) run line by line by the shell, with `%1`–`%9` arguments, `rem`, `echo`,
  `pause` and `if errorlevel n` (the last program's return value). Build scripts for the toolchain and `autoexec.bat` at
  boot come with it.
- **Output redirection** (`prog > file`, `prog >> file`): bdos already redirects bcOS slot `0x14` while a program runs
  (D19); it can redirect the print slots the same way and send the bytes to a write handle. This catches only output
  that goes through the slots: bcOS's own print helpers write to the port directly, so the design states which output is
  redirected (the slot calls, which B's `printf` and the bdos libraries use) and which is not. Input redirection
  (`prog < file`) through `READSTR`'s slot the same way, with a defined end of file (an empty line and a flag). **Pipes** (`a | b`) are then the MS-DOS kind: run `a > tmp`, then
  `b < tmp`, then delete `tmp`. No multitasking needed.

### 2. Files and handles

- **Rename** (`bdio_frename`, a `ren`/`mv` utility): a catalog edit, no data moves.
- **Two write handles** (one more 128-byte buffer): the linker can write a map, the assembler a listing, `cp` can copy
  while a redirect is open. The descriptor table grows by 10 bytes.
- **`bdio_fseek`** for read handles (a sector index into a contiguous file is cheap): random access for a text editor
  that pages its buffer, for the linker's second pass and for a database-style game.
- **Device names**: `CON:` (screen/keyboard), `PRN:` (the printer port), `SER:` (the serial port), usable wherever a
  file name is (`cp file ser:`). Small table in bdio.
- **The RAM disc `M:`** when the machine has one ([01-machine.md](01-machine.md#memory-bc128)): a third drive letter
  whose sector I/O goes to the bank controller instead of the floppy. The shell, `ls`, `cp` and the search path treat it
  like A and B. Putting `.TOK` and `.IR` on `M:` makes compiles noticeably faster.

### 3. The format change: catalog v2

**Done (#40).** The loader and bdio now count linear sectors. Each converts to track and
sector at the drive. The v1 catalog still stores two bytes for the start. `bdio_getstart`
and `bdio_setstart` convert those bytes. The [geometry](../05-bdos.md#disc-geometry) is a
build constant. A mismatch is not detected. Only `test_e2e_geometry` built and booted
80 × 32 in the emulator. Shipped discs use 128 × 16.

**Open (#39 and #42).** Designed once (#39, #40, #42 together), as the old analysis recommended:

| Field | v1 (16 B) | v2 (32 B, 4 per sector) |
|---|---|---|
| start | track (1) + sector (1) | linear sector number (2) |
| length | sectors (1): ≤ 32,640 B | sectors (2) + bytes in the last sector (1): exact byte length, files up to the disc size |
| catalog size | 31 sectors, 248 entries | 62 sectors to keep 248 entries (31 sectors would hold only 124) |
| name | 8 + 3 | 8 + 3 |
| attributes | `SRWX` (1) | `SRWX` + hidden + archive (1) |
| dates | — | created and modified, from the RTC (2 × 4: date and minutes) |
| load address | — | 2 (0 = `0x4000`, #42) |
| owner / directory | — | user area (1), for later |

- The **disc signature** (`BD 05 01 01`) gains a version. bdos 2.0 reads and writes v2; reading v1 (to copy files off)
  and booting v1 discs are separate, smaller promises. A full v1 disc does not always fit a v2 layout in place, so the
  converter writes a **new image** (`ftool` on the host first, a utility on the machine later) and never converts in place.
  `ftool mkdisc` writes either (by manifest), so the release can ship both during the transition.
- **Boot.** The loader uses 110 bytes, followed by 14 zero bytes and the four-byte signature.
  It reads from sector `0x20` up to a last sector that `mkdisc` writes into the boot sector (D22).
  A load error prints `err` and returns to the bcOS monitor.
  A tight loader that reads the catalog length fits in the 124 usable bytes, but leaves no
  room for anything more (validation, a second catalog format), and a disc stops booting after `rm -f bdos.sys`. So the
  v2 design needs a **bounded boot descriptor** (a few bytes at a fixed place: first sector and count of `BDOS.SYS`) or
  a second-stage loader, and load ranges are validated against the memory map.
- A **load address** places a linked image; it is not relocation, which stays a separate feature (as in the earlier
  decision on #42).
- **Programs bigger than 32 KB on disc** are possible with v2, but user memory is still 40 KB, so overlays are still the
  answer above that (see BLINK in [05-bcc.md](05-bcc.md)).
- **Exact byte lengths** remove the "trailing garbage in the last sector" handling every text reader has today.

### 4. Directories or user areas

A flat catalog of (with v2) 124–248 entries is enough for floppies. For a hard disc, the cheapest structure is CP/M-style
**user areas** (a number 0–15 per file, `user 3` in the shell). Real directories (a catalog file per directory, paths
`A:\SRC\BCC2.B`) are more work in bdio, the shell, every utility and the toolchain's search rules. Recommendation: user
areas with the hard disc; directories only if the owner wants them.

### 5. Kernel diet and memory

- #45 ✅ (D22): the boot loader reads `BDOS.SYS`'s real length instead of 160 sectors (`mkdisc` sets the last sector). The kernel diet took 27 bytes (13,865 → 13,838); `BDOS.SYS` gets smaller with the bc8186
  (frame-relative code is 0–2 bytes shorter per variable access).
- **M7 — decided (owner, 2026-12-30).** The shell stays in bank 7 with bdio. They share libraries
  and the shell can call bdio directly. Bank 0 is the fallback if bdos outgrows bank 7. During a bdos call,
  bank 7 would hide any shell buffers kept in bank 0.
- On [bc128](../05-bdos.md#bc128-layout), page 0 takes 516 bytes. The kernel uses 12,233 bytes
  at `0x0280–0x3248`. Its B stack starts at `0x3249`. The code limit at `0x3ad0` reserves 1 KB.
  The used-sector map and shell name buffer stay in bank 7.
- The [2 KB common area](01-machine.md#memory-bc128) in bank 3 (`0xf800–0xffff`) holds the
  512-byte CPU stack below bdos data, including five file buffers. The switching code takes
  257 bytes. Programs use `0x4000–0xf7ff` (#307).
- #46 (done): the debug leftovers are removed, and the owner's rule is no debug prints in committed code, active or
  commented out, with no `DEBUG` define (rule in `src/bdos/CLAUDE.md`).

### 6. Terminal and keyboard for programs

Before bcOS 2.0 exists, programs need the terminal and the keyboard status somewhere:

- a B library `term.h` / `term.b` (with a `terma.basm` module for the port access): `cls()`, `gotoxy(r, c)`, `clreol()`,
  `inverse(on)`, `keyready()`, `getkey()` (non-blocking, `0` = none), `waittick()`;
- the shell uses it for nothing at first; TextEd 2.0, a pager and the first real-time game use it
  ([07-tools-and-games.md](07-tools-and-games.md));
- when bcOS 2.0 arrives, the library calls the new slots instead of the ports, with the same B interface.

### 7. Serial and networking

- A `SER:` device and a small library: `seropen(baud)`, `serready()`, `serget()`, `serput(b)`, `serwrite(P, n)`.
- A file-transfer protocol between two BC64s (block, checksum, acknowledge, retry; XMODEM-like), as a utility and as a
  library so the toolchain or a game can use it.
- No networking stack in the kernel. A "network" in the 1980s sense is a serial link and programs that agree on a
  protocol; anything above that (a message format for a two-player game, a chat) is a program.

### 8. Utilities that belong to the system

`ren`, `type` (text output, like `cat -c` but for TextEd files without line numbers), `more` (pager, needs the terminal),
`dir`-style `ls -l` with dates (catalog v2), `date`/`time`, `mem` (free memory and banks), `defrag` (moves files to close
the gaps D12 leaves), `diskcopy`, `chkdsk` (checks the catalog against the used-sector map), `sys` (writes the boot loader
and `BDOS.SYS` to a disc, as `format` does today). The full list with the apps is in
[07-tools-and-games.md](07-tools-and-games.md).

## Versions

| Version | Content | Needs |
|---|---|---|
| bdos 1.2 | `ren`, `term.h`, `#46`, `#45`, rebuilt as bc8186 code (chaining done in #132, scripts and return codes outside the route) | bc64+ |
| bdos 1.3 | redirection, two write handles, `fseek`, device names, `SER:` | the serial port for `SER:` only |
| bdos for BC128 | Implemented in #306 with bdos in bank 7, a common area and copies of bcOS routines. Data bank support (#308) and RAM disc `M:` (#309) are planned. | BC128 |
| bdos 2.0 | catalog v2 + linear sectors (done on v1) + load addresses (#39, #40, #42), converter | nothing new in hardware |
| bdos 2.1 | hard disc, user areas | the hard disc |
| bcOS 1.3 | version call (#35) | nothing new in hardware |
| bcOS 2.0 | in bank 0's free space (128 layout): console driver, error texts, `b`, `m` | BC128 |

## Risks

| Risk | Mitigation |
|---|---|
| a format change strands discs and tests | one change, a read path for v1, a converter, `ftool` writing both; the e2e harness's catalog reader updated in the same story |
| redirection must handle D19's fatal escape | clear redirect state on a fatal just as bdos already clears the pending command |
| bdos grows past its buffers | the `#codelimit 0x3ad0` assert already fails the build; measure after every story (`scripts/code_size.py`) |
| a terminal-only feature makes the printer case unusable | every program that uses `term.h` checks the terminal bit and falls back to line output, or says it needs a screen |
