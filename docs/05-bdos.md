# bdos: the disk operating system

bdos is the disk operating system for bc128. It boots from floppy drive A and has three parts.
- a 128-byte **boot loader**;
- **bdio**, the resident disk and file I/O layer;
- a small command **shell** that loads and runs `.PRG` programs. Every system command
  (`ls`, `cp`, …) is such a program.

The shell and most of bdio are written in [B](03-compiler.md). The boot loader and bank switches use assembly.
All built discs use **bdos 1.5** and the [bc128 layout](#bc128-layout).

Sources are in `src/bdos/`:

| File | Contents |
|---|---|
| `boot.basm` | boot loader (assembly, loaded at `0x0e00`) |
| `bdos.b` | the shell (`main`) plus start-up |
| `bdio.h`, `bdio.b`, `bdiocat.b`, `bdiofile.b`, `bdiorw.b` | the disk/file I/O layer and the `bdio_dispatch` dispatcher (the entry stub `bdio_call` is in `bdioa.basm`); `bdio.h` holds its prototypes (no defines: they stay in `bdioh.h`); `bdiocat.b` (catalog), `bdiofile.b` (descriptors, open, close, create, delete, load) and `bdiorw.b` (buffered read/write, random, dispatch) are parts of `bdio.b` pasted by `#include` (no `.h`, C31, #252) so that each source fits a disc file |
| `bdioh.h`, `bdioh.b` | `bdioh.h` holds the constants, memory addresses, error codes and call numbers and the prototypes of `bdioh.b`; `bdioh.b` holds `bdio_getstart`, `bdio_setstart` and `bdio_printexecres` |
| `bdosh.b` | wrappers that user programs include to call bdio |
| `bdostls.b` | `bdio_fnormalize` (converts `name.ext` to the catalog form) |
| `bdosargs.b` | argument helpers of the utilities (`getdrive`, `getswitch`, `argfile`, `printusage`, …); opt-in, see "Argument library" |
| `bank.b` | [Data banks](#data-banks) on bc128. Include it to read, change or restore the mapping. |
| `random.b` | `random(max)`: opt-in wrapper for `BDIO_RANDOM` (`0x1a`); it names `bdosh` as its dependency (`#include bdosh.h`, `#link bdosh`); a flat program still includes it after `bdosh.b` |
| `ls.b`, `cp.b`, `rm.b`, `cat.b`, `cha.b`, `format.b` | system utilities |
| `helloworld.b` | app on both discs: `HELLOWRD.PRG` is the smoke program on `os.bdd`, and the same build is on `utils.bdd` |
| `texted.b`, `theodore.b`, `calc.b` | apps on the utilities disc (`utils.bdd`, run `b:` first) |
| `fddtest.b`, `debug.b` | older or test programs, not on the disc |
| `bdos.md` | short design notes: disk format, bdio call list, memory map |

**Headers.** Each shared library has a `.h` next to its `.b`: `bdio.h`, `bdioh.h`, `std.h`, `stdio.h`, `strings.h`, `stdmem.h`,
`bdosh.h`, `bdostls.h`, `bdosargs.h`, `random.h` and `bank.h`. A header holds the library's `#define`s (they live only
there, never copied into the `.b`) and one prototype for every function the `.b` defines, in the same order and with
the same signature. Each `.b` starts with `#include X.h`. `bdio.h` (#126) holds the prototypes of `bdio.b`; the bdio defines stay in `bdioh.h`.
Programs still include the `.b` files, which a flat build pastes and an object build (`bc --obj`) turns into `X.h` plus a link to `X.o` (see
"Libraries as objects"). The assembler reads `stdio.h`, `bdioh.h` and `bdosh.h` too (`#include bdioh.h` in a `.basm`, see
`docs/02-assembler.md`), so those headers hold declarations only and include nothing.

Building a program creates generated files next to it: `*.obj.basm`, `*.o` (objects), `*.prg` (the linked image that goes on the disc), `*.map`
(its symbol map), and for the flat builds `*.genb`, `*.basm`, `*.btap`. They are ignored by git and must be rebuilt after a fresh
clone (the pipeline command is below). The hand-written assembly sources and `testb.sectors` (sample data) are committed. `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd`, `work.bdd` and the ROM are build outputs too and are not committed.

## Libraries as objects

Since #126 (decisions [C13](specs/memory/design-decisions.md#c13-object-mode-bc---obj-writes-a-bof-v2-object-through-bc81asmc---obj-with-f_name-globals-include-xb-reads-xh-and-links-xo-121-126)
and [D15](specs/memory/design-decisions.md#d15-libraries-are-objects-every-disc-program-and-the-kernel-are-linked-by-blinkpy-126))
a library is a header, a source and, when it has assembly routines, a module: `X.h` (defines and prototypes), `X.b` and `Xa.basm`.
`./buildos` builds each one into an object once, and every program links it:

- **Objects.** `bc --obj X.b` writes `X.o` for `std stdio strings stdmem bdostls bdosargs bdosh bdioh bdio random bank` (`bdioh` is a library too: `bdioh.b`
  holds `bdio_getstart`, `bdio_setstart` and `bdio_printexecres`; `bdioh.h` keeps the defines). `bc81asmc --obj` writes `Xa.o` for every `*a.basm` module and
  `src/bc/runtime.o`.
- **Include rule.** With `--obj`, a program's `#include X.b` reads `X.h` and links `X.o` (a missing `X.h` is an error, see
  [03-compiler.md](03-compiler.md#object-mode-bc---obj)); the library bodies are never compiled into the program. `blink.py` keeps only the
  functions the program reaches, so each library function exists once in the image.
- **Dependency lines.** A library names what it needs itself, at the top of `X.b`: `#include X.h`, then `#include Y.h` for each header whose
  defines or prototypes it uses and `#link Y` for each library whose functions it calls (for example `bdostls.b` has `std.h` and `strings.h`
  and `#link std`, `#link strings`; `bdosargs.b` also `bdosh.h`, `bdostls.h`, `stdio.h`). The headers stay declaration-only. The link of
  `X.o` carries the `de Y` records, so blink loads the whole closure from the program's own `#link`/`#include X.b` lines. The `.b` of a library with
  assembly routines also has `#link Xa`.
- **Programs.** A flat `#include bdosh.b` gave a program the bdioh defines, the stdio functions and `bdio_printexecres` through `bdosh.b` ->
  `bdioh.b` -> `stdio.b`. In object mode the program sees only the headers, so each program that uses them adds `#include bdioh.h`,
  `#include stdio.h` and `#link stdio` after its `.b` includes (a flat build repeats them harmlessly).
  `bdosh.o` needs `bdioh`, and `bdioh.o` needs `stdio`, so no other link line is needed. `helloworld.b` includes `std.b` and `stdio.b`.
- **BDOS.SYS.** `bdos.b` includes `std.b`, `strings.b` and `bdio.b` (so `bdio.h` and `bdio.o`), then `bdosh.h`, `bdioh.h`, `stdio.h`.

## Library modules

The assembly routines of the libraries are in `.basm` modules in `src/bdos/` and `src/bcc64/` (#122, decision
[C14](specs/memory/design-decisions.md#c14-flat-bc-pastes-the-used-sections-of-linked-basm-modules-122)). Each routine is
one `.sect F_name` with `.global F_name`. A program gets them through `#link NAME` (see
[03-compiler.md](03-compiler.md#library-modules-link-in-flat-mode)). `./buildos` assembles the bdos modules to `src/bdos/<name>.o`.
`./buildasm` assembles the bcc64 modules to `src/build/asm/<name>.o`. The prototypes stay in the headers, or in the `.b` where there is no header:

| Module | Routines | Prototype in |
|---|---|---|
| `stda.basm` | `peek8`, `peek16`, `poke8`, `poke16`, `mfill`, `memcpy` | `std.h` |
| `stdioa.basm` | `putdigit`, `putb`, `putc`, `putw`, `putwnl`, `putnl`, `puts`, `putsnl`, `readsn`, `printf` | `stdio.h` |
| `stringsa.basm` | `strpeek8`, `strpoke8`, `strnlen8`, `strcpy`, `strncpy`, `upchar`, `strnextword` | `strings.h` |
| `stdmema.basm` | `mhead`, `mseeknode`, `mstackptr` | `mhead`: `stdmem.h`; the two helpers: `stdmem.b` |
| `banka.basm` | `bank_get`, `bank_map`, `bank_restore` | `bank.h` |
| `bdosha.basm` | `bdio_call` (the program-side wrapper; loads `BCOSMETA_BDOSCALLNO`) | `bdosh.h` |
| `bdioa.basm` | `bdio_getstate` (loads `FDD_PORT`), `bdio_rngbyte` (loads `BDIO_RNG_PORT`), `bdio_get_procstackhead`, `bdio_get_sysstackhead`, `bdio_fddout` (writes a byte to `FDD_PORT`), `bdio_run` (calls `com_run` in common code), `bdio_install` (writes bank 7 slot `0x37`; the `bdio_call` entry stub is in the same section) | `bdio.b` |
| `bdosa.basm` | `eject`, `bdos_romver` (`os_version` through `os_metacall`, function `0x34`), `bdos_halt` (`kil`) | `bdos.b` |
| `basma.basm` | `basm_scan`, `basm_strip` (`src/bcc64`, BASM) | `basm.h` |
| `basm2a.basm` | `basm2_look` (`src/bcc64`, BASM2) | `basm2.h` |
| `prea.basm` | `pre_bucket`, `pre_find`, `pre_same` (`src/bcc64`, PRE for BCC and BASM, #249) | `pre.h` |
| `fddtesta.basm` | `getFddPing` | `fddtest.b` |

`bdos.b` and `fddtest.b` have no header, so their prototypes stay in the `.b`. `bdio.h` (#126) holds the prototypes of `bdio.b`.

**Block operations in `std` (#302).** `memcpy(source, target, length)` copies backwards with `cpr esei`
when `(target - source) mod 65536` is less than `length` (unsigned), forwards with `cpl esei` otherwise.
For example, copying four bytes from `0xfffe` to `0x0000` goes backwards because the distance is two.
Overlap is safe except when the blocks overlap at both ends around the 64 KiB ring. That requires more
than 32 KiB and leaves the result unspecified because neither direction protects all source bytes.

`mfill(address, length, value)` writes the byte with `fil esei`. `mzero(address, length)` calls `mfill`
with zero. All three functions write nothing for length zero and return an **unspecified word**.
bdos uses these library routines. It has no private copies of the bcOS block routines yet (#306).
The ROM keeps its bc8183 loops, including the string routines used by `strncpy` and `strcpy`.

The allocator is B only since #124 (decision [C15](specs/memory/design-decisions.md#c15-library-b-code-never-reads-registers-left-by-a-b-expression-assembly-helpers-return-one-value-124)). Its two helpers
`mseeknode` and `mstackptr` are internal to `stdmem`, not library API, so their prototypes stay in `stdmem.b`. `malloc`
gets the node from `mseeknode(size + 4)` and reads its next field itself: next = 0 means the node is the terminal node,
so the free address is node + 4 (end of heap); otherwise the free address is next.
`malloc` returns `NULL` if a new chunk and its terminal node would reach `0xf800` or come
within 64 bytes (`MALLOC_STACKRESERVE`) of the CPU stack pointer. It reads `sssi` with `mstackptr`.
A freed gap below a live chunk needs no such check. `mtotal` also stops at the common area.

### printf

`printf(word PformatStr)***` is the routine `F_printf` of `stdioa.basm` (#123). `stdio.h` keeps its prototype, and
`stdio.b` has no body for it. The format text is printed as it is, and each directive takes the next extra argument:

| Format text | Output | Consumes an argument |
|---|---|---|
| any char other than `%` | the char | no |
| `%%` | `%` | no |
| `%n` | newline | no |
| `%x` | the low byte of the argument, 2 hex digits | yes |
| `%w` | the argument word, 4 hex digits | yes |
| `%s` | the NUL-terminated string the argument points to | yes |
| `%` + any other char | nothing | no |

The arguments are read by the variadic rule of the ABI (G16): the word at offset 0 is the count of all arguments
(the format included), `PformatStr` is at 2 and extra argument *i* (0-based) at `4 + 2·i`. Each argument is a word.
Two malformed calls are safe: a value directive (`%x`, `%w`, `%s`) with no extra argument left prints nothing and
consumes nothing, and a `%` that is the last character of the format ends the output. `printf` returns 0.

The directive characters are `PRINTF_*` defines in `stdio.h`, written as hex values (`0x25` `%`, `0x6e` `n`,
`0x78` `x`, `0x77` `w`, `0x73` `s`): `bc` pastes a module's `#define` values into the flat `.basm` as written, and
the assembler takes no char immediates.

## Boot

1. bcOS finds the drive, loads **track 0 sector 0** to `0x0e00` and jumps there (see
   [04-bcos.md](04-bcos.md)).
2. The loader prints `lding` and counts linear sectors from `0x20` in the 16-bit register
   `CSCI`. For each read it sends the track and sector to the drive using the shift and mask
   from `bdioh.h`. DMA writes successive 128-byte blocks starting at `0x0f00`. The loader
   checks once after each read for exactly `READY` (`0x10`). A failed DMA setup also prevents
   the read. On a load error it prints `err` and returns to the bcOS monitor.
   After the last successful read it jumps to `0x0f00`.

   `ftool mkdisc` sets the last sector to `0x20` plus the unpadded file size rounded up to
   sectors, minus one (D22). The current `BDOS.SYS` uses 107 sectors (13,641 bytes).
   Its last sector is `0x8a` (track 8, sector 10 on the default disc). The loader compares
   only the low byte of the counter because all 160 sectors in the slot have distinct low bytes.
   The plain `src/bdos/boot.sector` has `11 bf` at offset `0x3c` and reads the whole slot.
   `mkdisc` changes the operand at `0x3d` in the image. Fourteen zero bytes follow the loader
   before the signature `BD 05 01 01` at offset `0x7c`.
3. The [installer](#boot-and-installation) checks the ROM before switching banks. A zero word at
   `0x0074` means there is no version call. In that case, or if slot `0x34` returns less than
   `0x0103`, it prints `bDOS needs bcOS 1.3 or newer, this ROM is older` and halts.
4. The kernel installs `bdio_call` in bank 7. It prints `bDOS 1.5 shell`, `B800 bytes free`
   and `reading disc...`, then selects drive A and reads its catalog.

A new `BDOS.SYS` written over the slot raw, with `ftool importsector`, must be followed by an import of
`bdos/boot.sector` too, whose `0xbf` reads the whole slot. Otherwise the disc's boot sector keeps the old
last sector and a larger file is cut short. Rebuilding the disc with `mkdisc` does both. No script or tool
in the repo writes a raw replacement (D22).

## BC128 layout

Use a copy of `os.bdd` in drive A. From `src/` you can run

```bash
cp os.bdd test128.bdd
python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --machine bc128 --disk-a test128.bdd
```

The default profile is `bc128`. All five discs and the four source discs use the same `BDOS.SYS`.
`./buildos` links the kernel as `bdos/bdos.prg`. Then `bdos128.py` combines the installer,
common code, page 0 and kernel in `build/bdos128/bdos128.prg`. The kernel and programs
share the addresses in [bdioh.h](../src/bdos/bdioh.h).

### Memory after installation

The table uses the [default geometry](#disc-geometry).

Slot 0 contains bank 0 while a program runs and bank 7 while the shell or bdio runs.
Bank 3 stays in slot 3. Its top 2 KB (`0xf800–0xffff`) are common to both mappings.

| Bank | CPU addresses | Contents |
|---|---|---|
| 0 | `0x0000–0x0d3d` | bcOS 1.3 |
| 7 | `0x0000–0x027f` | Page 0 uses 516 bytes through `0x0203`. The rest is padding. |
| 7 | `0x0280–0x3248` | Kernel (shell, bdio and libraries), 12,233 bytes |
| 7 | `0x3249–0x3ecf` | B variable stack from `__end`. The kernel must end below `0x3ad0` to leave at least 1 KB for the stack. |
| 7 | `0x3ed0–0x3fcf` | Used-sector map, 256 bytes |
| 7 | `0x3fd0–0x3fff` | Shell file-name buffer, 48 bytes for up to 44 characters plus `PRG` and NUL |
| 1–3 | `0x4000–0xf7ff` | Program image, B variable stack and heap. `bdio_freemem()` reports 47,104 bytes. The file limit is still 255 sectors (32,640 bytes). |
| 3 | `0xf800–0xf9ff` | CPU stack, 512 bytes, grows down from `0xf9ff` |
| 3 | `0xfa00–0xfa51` | bdio variables, descriptor tables and fatal state (saved CPU stack pointer at `0xfa4c`, B stack head at `0xfa4e`, original fatal address at `0xfa50`) |
| 3 | `0xfa52–0xfa7e` | Command line, 45 bytes |
| 3 | `0xfa80–0xfb7f` | Temporary sector buffer and catalog scan buffer, 128 bytes each |
| 3 | `0xfb80–0xfdff` | Five 128-byte file buffers, one for writing and four for read handles `0x20–0x23` |
| 3 | `0xfe00–0xfe2c` | Pending command, 45 bytes |
| 3 | `0xfe40–0xfffe` | Common code uses 257 of 447 bytes, through `0xff40` |
| 3 | `0xffff` | Start-up `KIL` |

Only the shell and bdio need the name buffer and used-sector map. Keeping them in bank 7 leaves
room for all five file buffers. The CPU stack sits below the common data. If it grows past
`0xf800`, it enters program memory.

### Boot and installation

The boot loader reads `BDOS.SYS` at `0x0f00` with the reset mapping.
The 234-byte installer and the common code occupy the first 768 bytes including padding.
Page 0 follows at `0x1200`, then the kernel at `0x1480`.

1. The installer runs in bank 0. It checks for bcOS 1.3 or later and halts on an older ROM.
2. It moves the CPU stack to `0xf9ff` and copies the common code to `0xfe40`.
   It reads the original fatal address from slot `0x14`. On a repeat boot with the escape still
   installed, it uses the saved address. It clears the common data and saves the address again.
3. It maps bank 7 into slot 2, copies page 0 and the kernel there and puts bank 2 back.
   It sets bcOS slots `0x14` and `0x37` to the common fatal and call entries.
4. The common start code at `0xfe62` maps bank 7 into slot 0 and enters the kernel at `0x0280`.
   Page 0 starts with `com_call` in slot `0x37` so the kernel passes the runtime check.
   Then `bdio_install` sets that slot in bank 7 to `bdio_call`.

### Calls, return and eject

Both banks have the call entry at `0x0008`, the table at `0x000c` and slot `0x37` at `0x007a`.
Page 0 in bank 7 links the bcOS dispatcher, routines for 13 slots and their helpers.
Slots `0x14` and `0x2d` lead to common code. Unused slots raise fatal error `0xce`.

- **Call.** In bank 0, slot `0x37` enters the stub at `0xfe40`. It preserves the arguments,
  saves port `0x6` on the CPU stack and maps bank 7 into slot 0. It repeats the call through
  page 0 and restores the saved mapping, even if bank 7 was already present. The result is in
  `CSCI`. Slot 1 stays in place and the stub leaves port `0x4` alone. Buffers in slots 1 and 2
  stay visible throughout the call.
- **Run.** The entry at `0xfe6d` saves the CPU stack pointer and calls the program with banks
  0, 1, 2, 3. On return it restores banks 7, 1, 2, 3. `bdio_run` restores the B stack head
  and `xsxi` and clears the saved run state.
- **Fatal.** With a program running, the escape at `0xfebf` prints `fatal error XX at AAAA`,
  drops the pending command and restores the CPU stack and shell mapping. It returns through
  the same cleanup as a normal return. Without a program it restores bank 0 and calls the
  original bcOS fatal handler, which halts.
- **Eject.** The shell command `bcos` uses slot `0x2d`. The entry at `0xfe90` restores the reset
  mapping and the original bcOS slot `0x14`, then enters the monitor.

### BC128 limits

- On `bc64` and `bc64+` the emulator ends with `KeyError` when the installer uses the bank ports.
- The runtime checks the layout only. The unreleased #306 disc (`os128.bdd`) also passes
  the check, though its shell loads programs at `0x6000`.
- Leave bank 3 in slot 3. Switching it out hides both the common code and the CPU stack.
- Slot 1 contains the first 16 KB of the program. Keep it mapped while that code runs.
  The `ls` catalog buffer is at `0xd800`, clear of the CPU stack.

### Data banks

Use `#include bank.b` to access banks 4–6 on bc128. Each holds 16 KB.
`bank.h` defines `BANK_FIRST` (4), `BANK_LAST` (6), `BANK_SIZE` (`0x4000`)
and `BANK_WINDOW` (the start of slot 2 at `0x8000`).

| Call | Effect |
|---|---|
| `bank_get()` | Returns a word with one hex digit per slot, from slot 0 to slot 3. Programs start with `0x0123`. |
| `bank_map(slot, bank)` | Changes only the selected slot. |
| `bank_restore(map)` | Restores slots 1 and 2. Slots 0 and 3 stay put. Pass only a word saved by `bank_get()`. |

**The library checks nothing. A wrong slot or bank gives an undefined result.**
The programmer of each tool and of bdos must follow these rules. Ignore the bytes
returned by `bank_map` and `bank_restore`. Neither call reports success or failure.

- Use only slot 1 or 2. Slot 0 holds bcOS or bdos. Slot 3 holds the CPU stack and common area.
  Map only banks 4–6 or the slot's own default bank (1 or 2).
- **A disc program that maps slot 1 removes its own running code.** Programs load at
  `0x4000`. Only code below `0x4000`, such as the kernel in bank 7, can use slot 1.
- Keep the B stack, heap and any data you need across a switch outside slot 2.
  For a small image, use `#codelimit 0x7c00` to leave room for the stack below
  `0x8000` and `#heap 0xc000` for 14 KB of heap in bank 3.
- A larger root may reach into slot 2. Use `#stack 0xc000` and `#heap 0xe000`
  in the module with `main` to give the B stack 8 KB in bank 3. Check the map.
  All code that runs during a switch, including the mapping routines, must stay visible.
  Restore the original bank before calling root code there.
- Banks 4–6 keep their contents between programs. Fill a bank before reading it.
  A window address refers to your data only while its bank is mapped. A buffer that
  crosses `0xbfff` continues in bank 3. Map the next data bank separately.

bdos can read and write directly through the window. A successful or failed call
preserves the caller's mapping. This helper reads one sector into bank 5 from a
file open in sector mode. It returns the number of sectors read. Map bank 5 again
to use the data after the helper returns.

```b
#code 0x4000
#heap 0xc000
#codelimit 0x7c00
#include bdosh.b
#include bank.b

byte readBank(byte handle)
{
    word saved;
    byte count;
    saved <- bank_get();
    bank_map(2, 5);
    count <- bdio_fbinread(handle, BANK_WINDOW, 1);
    bank_restore(saved);
    return count;
}
```

On return or a fatal error, even inside bdos, the shell regains `0x7123`.
The next program starts with `0x0123`. Refusing a program leaves the mapping unchanged.

### Loading an overlay

A module `four.b` with `#overlay 0x8000` and a reachable function gives
`FOUR.OVR`. Link it with `#link four`. For a file of one sector on the active
drive, this root code loads it into bank 4. The catalog name has eight characters
padded with spaces, then the three characters of the extension.

```b
#include bdosh.b
#include bank.b

byte load(word name, word addr, byte sectors)
{
    byte handle;
    byte count;
    handle <- bdio_fbinopenr(name, 0);
    if(handle >= 0xe0) { return 0; }
    count <- bdio_fbinread(handle, addr, sectors);
    bdio_fclose(handle);
    return count = sectors;
}

byte loadfour()
{
    word saved;
    byte ok;
    saved <- bank_get();
    bank_map(2, 4);
    ok <- load("FOUR    OVR", BANK_WINDOW, 1);
    bank_restore(saved);
    return ok;
}
```

Use the reported byte count rounded up to sectors of 128 bytes. If `loadfour()`
returns zero, stop. Otherwise save the mapping, map bank 4 again, call the
function by name and restore the mapping. Code in slot 2 must leave its bank
in place. To call a different bank, go through a fixed root function that
restores the caller's bank before returning. Copy strings to fixed memory
before a switch. [Pointers into an overlay](03-compiler.md#code-strings-and-pointers-in-a-bank)
work only while it is loaded and visible.

### Running programs from another layout

After loading a file at `0x4000`, `bdio_load` checks six bytes at offset 4. They must be
`42 50 01 28 40 00` (`BP`, layout `0x0128`, linked address `0x4000`). A missing or wrong
descriptor gives `error: FB not a bc128 program`. The shell returns to the prompt without
calling the file. This also rejects the kernel image linked at `0x0280`.

In the other direction, a released shell loads a new program at `0x6000`. Before using any
bc128 data, the program checks slot `0x37` at `0x007a`. A pointer below `0xf800` means
legacy bdos or no bdos. The program prints `needs bDOS 1.5 (bc128)` through bcOS and returns
to the calling shell. The check uses bc8183 instructions, relative jumps and a message address
adjusted by `0x2000`. It can run even on the CPU used by `bc64-v1.0`.
Use the release zip and its tools to run and build legacy programs.

## Disk format (BFS)

A shipped disk has 128 tracks × 16 sectors × 128 bytes (256 KB). Tracks 64 to 127 are the "second side"
in the numbers only: the emulator has no sides or heads, so they are addressed like any other track.
The file system is flat, with no directories. Each file is one **contiguous** run of sectors.

### Disc geometry

Geometry is a build constant. The loader, bdio and `format` share the block marked
`Disc geometry` in [bdioh.h](../src/bdos/bdioh.h). Keep the values as hex literals
so B, the assemblers and the memory map checker can all read them.

| Define | 128 × 16 (shipped) | 80 × 32 (test only) |
|---|---|---|
| `FDD_TRACKS` | `0x80` | `0x50` |
| `FDD_SECTORS` | `0x10` | `0x20` |
| `FDD_SECTSHIFT` | `0x04` | `0x05` |
| `FDD_SECTMASK` | `0x0f` | `0x1f` |
| `BDIO_DISC_SECTORS` | `0x0800` | `0x0a00` |
| `BDIO_DISC_ALLOCSECTORS` | `0x0740` | `0x0940` |
| `BDIO_USEDMAP_ADDR` | `0x3ed0` | `0x3e90` |
| `BDIO_USEDMAP_LEN` | `0x0100` | `0x0140` |

For a power of two sectors per track, the shift is its base-2 logarithm and the mask
is one less than the sector count per track. Multiply tracks by sectors per track for
the total and subtract `0xc0` for the allocatable count. Allow one bit per sector in
bank 7. The 320-byte test map starts 64 bytes lower so it still ends just before the
name buffer at `0x3fd0`. That leaves 960 bytes between the code limit and the map.

**A geometry mismatch is not detected.** The system reads no geometry from the drive
or disc. Use matching binaries, images and drive settings. A wrong setting can send
a read or write to the wrong place. The host options alone cannot change the loader or bdio.

Only `test_e2e_geometry` built and booted the 80 × 32 system in the emulator. It used
a temporary source copy and the system disc manifest. No shipped disc uses that geometry.
To reproduce that system in a separate source copy, replace the eight values above
with the test column. From that copy's `src/` directory, run

```bash
./buildos && ./buildtools && ./bcl bdos/helloworld
python3 ftool.py btap2bin bdos/boot.btap bdos/boot.sector
python3 ftool.py --geometry 80x32 mkdisc disc.bddmanifest os80.bdd
python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --floppy-geometry 80x32 --disk-a os80.bdd
```

The standard `./makedisc` uses the default geometry. The disc tables below describe that build.

### Layout of the system disc (`src/os.bdd`, built by `./makedisc`)

The layout of the system disc and its requirements are stated in `src/disc.bddmanifest`, and
`ftool mkdisc` enforces them. `ls -a` lists the actual positions and lengths. The system disc holds the
system, the system utilities (`LS`, `CP`, `FORMAT`, `RM`, `CHA`, `CAT`) and the sample programs `HELLOWRD.PRG`
and `TEST.B`. `HELLOWRD.PRG` is also on the utilities disc, from the same build. The applications `TEXTED.PRG`,
`CALC.PRG` and `THEODORE.PRG` are on the utilities disc (below), not on this one.

It has eleven entries:

| File | Source | Attributes | Start (track/sector) | Length (sectors) |
|---|---|---|---|---|
| `BOOTSECT.BIN` | `bdos/boot.sector` | SR | 0/0 | 1 |
| `DISC.CAT` | (written by the tool) | SR | 0/1 | 31 |
| `BDOS.SYS` | `build/bdos128/bdos128.prg` | SR | 2/0 | 160 |
| `LS.PRG` | `bdos/ls.prg` | SRX | 12/0 | 30 |
| `HELLOWRD.PRG` | `bdos/helloworld.prg` | RX | 13/14 | 4 |
| `CP.PRG` | `bdos/cp.prg` | SRX | 14/2 | 36 |
| `FORMAT.PRG` | `bdos/format.prg` | SRX | 16/6 | 52 |
| `RM.PRG` | `bdos/rm.prg` | SRX | 19/10 | 28 |
| `CHA.PRG` | `bdos/cha.prg` | SRX | 21/6 | 31 |
| `CAT.PRG` | `bdos/cat.prg` | SRX | 23/5 | 35 |
| `TEST.B` | `bdos/testb.sectors` | RW | 25/8 | 2 |

The positions and lengths are those of a build at the time of writing; `ls -a` shows the actual values.

The catalog itself is a file: `DISC.CAT`. On the default disc it runs from track 0 sector 1 to the end of track 1.

### Layout of the utilities disc (`src/utils.bdd`, built by `./makedisc`)

The utilities disc holds the applications and games that are not on the system disc. As for `os.bdd`, the
layout and its requirements are stated in `src/utils.bddmanifest`, which is the authority, and `ftool mkdisc`
enforces them. Its first three entries are the same boot, catalog and system files as on `os.bdd`, so the boot
loader and the shell work from either disc. It has seven entries:

| File | Source | Attributes | Start (track/sector) | Length (sectors) |
|---|---|---|---|---|
| `BOOTSECT.BIN` | `bdos/boot.sector` | SR | 0/0 | 1 |
| `DISC.CAT` | (written by the tool) | SR | 0/1 | 31 |
| `BDOS.SYS` | `build/bdos128/bdos128.prg` | SR | 2/0 | 160 |
| `TEXTED.PRG` | `bdos/texted.prg` | RX | 12/0 | 76 |
| `CALC.PRG` | `bdos/calc.prg` | RX | 16/12 | 23 |
| `HELLOWRD.PRG` | `bdos/helloworld.prg` | RX | 18/3 | 4 |
| `THEODORE.PRG` | `bdos/theodore.prg` | RX | 18/7 | 15 |

The positions and lengths are those of a build at the time of writing; `ls -a` shows the actual values. The
application and game entries have no `S` attribute. Only `TEXTED.PRG` is pinned, with `at=12/0`, the first sector
after the BDOS slot; the others follow it back to back. `HELLOWRD.PRG` is the same build as on `os.bdd`.

A disc made from `utils.bddmanifest` can also boot alone in drive A. It then shows the bdos shell with `A>` and
its built-in commands (`help`, `a:`, `b:`, `bcos`, `exit`), but none of the system utilities: `ls` gives
`error: E0 file not found`. The applications and games on it (`texted`, `calc`, `hellowrd`, `theodore`) run from it.

#### Default session: `--disk-a os.bdd --disk-b utils.bdd`

The default session has the system disc in A and the utilities disc in B. In headless mode these are the
`--disk-a` and `--disk-b` options; on the console, answer `os.bdd` and `utils.bdd` at the disk prompts.

1. The system boots from A and shows the `A>` prompt.
2. `b:` makes B the active drive, and the prompt becomes `B>`.
3. `texted`, `calc`, `theodore` and `hellowrd` run from B, and each returns to the `B>` prompt. TextEd's `s` and
   `l` save and load files on B, so a file saved in one session is loaded from B in the next one.
4. After `b:`, `ls` and the other utilities run from A, and the prompt stays `B>`. The shell looks a `.PRG` up
   on the active drive first, then on the other drive (A when B is active, B when A is active), so `ls` lists
   drive B. A `LS.PRG` on B runs instead of A's. From A, a program only on B (e.g. `calc`) runs from `A>`, and the
   prompt stays `A>`. With no disc in B, a name that is not on A makes the machine ask `Disk B name:`.
5. File names take a drive prefix, so a utility can work on the other drive: from A, `ls b:` lists drive B, and
   `cat -c b:note.txt` prints a file on B. A drive prefix on the program name (`b:ls`) runs the program from B
   only.

### Catalog entry (16 bytes, 8 per sector, up to 248 entries)

| Offset | Size | Field |
|---|---|---|
| `0x00` | 1 | entry number |
| `0x01` | 1 | start track |
| `0x02` | 1 | start sector |
| `0x03` | 1 | length in sectors (so a file is at most 255 × 128 B ≈ 32 KB) |
| `0x04` | 1 | attributes |
| `0x05` | 8 | name, space-padded, upper case |
| `0x0d` | 3 | extension (stored without the dot) |

### Attributes

| Bit | Attribute |
|---|---|
| `0x01` | R: readable |
| `0x02` | W: writable |
| `0x04` | X: executable (required to run a file from the shell) |
| `0x80` | S: system (`rm` refuses without `-f`) |

### Allocation

bdio and `format` use a 16-bit linear sector number, `track × FDD_SECTORS + sector`.
The v1 catalog keeps the start track and sector in bytes 1 and 2. `bdio_getstart` and
`bdio_setstart` in `bdioh.b` convert between those bytes and the linear word.
Within bdio only `bdio_iosec` converts for the drive. It sends `n >> FDD_SECTSHIFT`
and `n & FDD_SECTMASK`. For `n >= BDIO_DISC_SECTORS` it sends invalid track `0xff`
so the drive reports `0xe2` on read or `0xe3` on write instead of wrapping to a valid track.

The reserved linear ranges stay fixed. For example, sector `0x20` is 2/0 on 128 × 16
and 1/0 on 80 × 32. The first column uses the default geometry.

| Sectors | Use | Constants (`bdioh.h`) |
|---|---|---|
| `0/0` | boot sector | `BDIO_DISC_BOOTSECT` (`0x00`) |
| `0/1`–`1/15` | catalog (31 sectors, 248 entries) | `BDIO_DISC_FCATFIRSTSECT`–`BDIO_DISC_FCATLASTSECT` (`0x01`–`0x1f`) |
| `2/0`–`11/15` | BDOS range: `boot.basm` loads only the part that `BDOS.SYS` uses (see Boot) | `BDIO_DISC_BDOSFIRSTSECT`–`BDIO_DISC_BDOSLASTSECT` (`0x20`–`0xbf`) |
| `12/0`–`127/15` | allocatable: 1,856 sectors | `BDIO_DISC_ALLOCFIRSTSECT` (`0xc0`) up to the disc end `BDIO_DISC_SECTORS` (`0x0800`, exclusive) |

The reserved sectors count as used whatever the catalog says: if `BOOTSECT.BIN`, `DISC.CAT` or `BDOS.SYS` was
removed with `rm -f`, or `BDOS.SYS` is shorter than its slot, those sectors are still never allocated.

When the catalog is read (`bdio_fcat_read`, run on every drive change), bdio finds:

- **First free entry:** the first catalog entry with length 0. The scan stops there. `bdio_fdelete` and `rm` keep the
  catalog compact by moving the last entry into the hole, so the first empty entry is the end.
- **Free sectors:** the number of free sectors in the allocatable area, kept as a word
  (`BDIO_VAR_FCAT_TOTALFREE`, `0xfa0c`). `ls` prints this figure.
- **Append position.** `BDIO_VAR_FCAT_FREESECT` at `0xfa05` holds the maximum of start +
  length over all used entries, in linear sectors. A write handle opened without `fcreate` can write up to the disc end.

bdio stores sector positions as big-endian words. `BDIO_VAR_FCAT_SCANSECT` at `0xfa02`
records the last catalog sector read by `bdio_fcat_readsect`. The scan stops at the first empty entry or after sector `0x1f`.
`BDIO_VAR_FCAT_FREESECT` is the next sector to take. `BDIO_VAR_FCAT_GAPEND` at `0xfa0a`
is the exclusive write limit, initially the disc end and then the end of the chosen gap.

**New file (`fcreate`):** bdio builds the default used-sector map at `0x3ed0` (`BDIO_USEDMAP_ADDR`, 256 bytes, one bit
per sector) from a fresh scan of the catalog, so a file removed by another program is seen. The reserved
sectors are marked used; every catalog entry with a length marks its extent, clipped to the disc. The scan
stops at the first empty entry, as before. The new file goes into the **largest free gap**: the longest run
of free sectors in the allocatable area. The tail of the disc counts as a gap, and on a tie the gap with the
lowest start wins. The entry starts at the gap start with length 1, and the gap end becomes the limit of the
write handle. If no sector is free, `fcreate` returns `disc full` (`0xf3`) and writes no catalog entry.

**Growing a file (write and `fclose`):** the write handle writes the sectors of its file in order and never at
or past the gap end. When a write needs such a sector, it writes nothing more and the handle is marked disc
full. `fclose` saves the catalog entry with the sectors that were actually written, and returns `disc full`
(`0xf3`) instead of the handle. The file keeps the sectors that fit: it is never moved, no other file is
touched, and the user can `rm` it to free them.

A failed data-sector write (the FDD status is not ready after the write) stops the handle the same way: that
sector is not counted, the handle writes nothing more, and `fclose` returns `write error` (`0xf4`) after saving the
catalog entry. The handle keeps one pending stop code (`0xf3` or `0xf4`) and the first stop wins. `cp` and
`format` print any `fclose` error, e.g. `error: F4 write error`.

**`ls`:** the free figure is the total number of free sectors in the allocatable area (by default, 1,856 minus the used
sectors there), so gaps count too. On a disc without gaps, subtract the first unused linear sector from the total sector count.

Not part of #41: `DEFRAG` (moving files to close the gaps) is a follow-up. Creating a file while the write
handle is open is not supported; no caller does it, and it is not guarded. Deleting a file while a write handle is open is
not supported either: the handle's `fclose` writes its length into its stored catalog row, and a delete may have moved that
row. No caller does it, and it is not guarded.

**Discs made before #37.** `os.bdd` discs copied before #37 number only catalog entries 0–15, and entries 16–247 hold 0. bdio takes the first empty entry's number byte as the slot for a new file, so on such a disc the 17th file gets entry number 0 and overwrites the entry of `BOOTSECT.BIN`. The disc still boots, but its catalog is corrupted. Re-make the disc (`format` from a new system disc, or a copy of the new `os.bdd`), or keep it at 16 files or fewer. Discs made by `format` and the `src/os.bdd` built now number all 248 entries and are not affected.

## bdio: the system call API

User programs call bdio through the bcOS meta-call: `F = 0x37`, `A` = function,
`CSCI` = param1, `DSDI` = param2, then `cal :os_metacall`. The result comes back in `CSCI`.
The [common call stub](#calls-return-and-eject) switches to bank 7 and calls through page 0.
`bdio_call` in `bdioa.basm` stores `A` (byte), `CSCI`
and `DSDI` (words) at `sys_stackhead` +0, +1 and +3 without moving `sys_stackhead`, and calls the B function
`bdio_dispatch(byte regA, word regCSCI, word regDSDI)` in `bdio.b`, which has one branch per call number (decision
[D13](specs/memory/design-decisions.md)). The shell's `execute` starts a program with the B call `bdio_run`. Under the
callee-moves ABI (G16, #211) `sys_stackhead` points past the frame of the running function, so the three stored values lie in
free space there, and the dispatcher's prologue moves past them: its frame lies above the frame of `execute`.

Calls `0x00` and `0x01` take a linear sector word in `CSCI` and the buffer address in `DSDI`.
Update and rebuild programs that passed track and sector separately. bdio maps drive
`READY` (`0x10`) to zero. On failure these calls return the FDD status (`0xe1`-`0xe3`),
a separate domain from the bdio results below: `0xe1`-`0xe3` there are FDD codes, not bdio results.
For file calls, bdio maps an FDD failure to its own code and never passes it on as a result.

In B, `#include bdosh.b` and use the wrappers:

| No. | Wrapper (bdosh.b) | Parameters | Returns |
|---|---|---|---|
| `0x00` | `bdio_readsect(sector, Pbuf)` | read 128 bytes into `Pbuf` | 0 on success, FDD status on failure |
| `0x01` | `bdio_writesect(sector, Pbuf)` | write 128 bytes from `Pbuf` | 0 on success, FDD status on failure |
| `0x02` | `bdio_setdrive(drive, silent)` | `0` = A, `1` = B; if not silent, re-reads the catalog | status |
| `0x03` | `bdio_getdrive()` | | active drive |
| `0x10` | `bdio_fbinopenr(Pname, mode)` | open for reading (needs R). Mode `0` = sector, `1` = buffered | handle, or error ≥ `0xe0` |
| `0x11` | `bdio_fbinopenw(Pname, mode)` | open for appending (needs W) | handle or error |
| `0x12` | `bdio_fbinread(h, Pbuf, sectors)` | read whole sectors | sectors read |
| `0x13` | `bdio_fbinwrite(h, Pbuf, sectors)` | write whole sectors | sectors written |
| `0x14` | `bdio_fcreate(Pname, attribs)` | new catalog entry | `0` or error |
| `0x15` | `bdio_fclose(h)` | flushes and updates the catalog entry | status |
| `0x16` | `bdio_fdelete(Pname)` | remove the catalog entry and keep the catalog compact (the last entry moves into the hole) | status |
| `0x17` | `bdio_fsetattr(Pname, attribs)` | change attributes | status |
| `0x18` | `bdio_fbinbufread(h, Pbuf, bytes)` | buffered byte-count read (the length goes through `0xfa12`) | bytes copied, `1..length` (`0` = EOF, `length` 0, or not buffered) |
| `0x19` | `bdio_fbinbufwrite(h, Pbuf, bytes)` | buffered byte-count write | bytes accepted (`length`; `0` = not buffered) |
| `0x1a` | `random(max)` (`random.b`, needs `bdosh.b` first; see below) | hardware random number: reads port `0x05` twice (first byte high) | word in `0..max-1` (`max` = 0: the whole 16-bit word); never fails |
| `0x1b` | `bdio_chain(Pcmdline)` | copy one NUL-terminated command line for the shell | characters kept (1–44), or 0 if nothing is pending |

- **`0x1b` chaining (D23).** The last call wins. `BDIO_CHAIN` clears the old line first, so an empty string
  cancels it and a line longer than 44 characters leaves nothing pending. The shell never runs a truncated line. The call
  returns immediately without checking the command, accessing the disc or changing `BDIO_VAR_LASTERROR`.
  The installer clears the pending line at boot. `com_fatal` discards it on a program fatal.
- **`0x1a` random:** `BDIO_RANDOM` reads the emulator RNG port `0x05` twice and joins the bytes into a
  16-bit word. The word modulo `max` is returned (slight modulo bias), or the whole word when
  `max` = 0. It does not touch `BDIO_VAR_LASTERROR` or the disc. The wrapper `random(max)` lives in
  `random.b`, not `bdosh.b`, so programs that do not include it do not grow. `random.b` includes only headers
  (`bdosh.h`, `bdioh.h`) and links `bdosh`; in a flat build put `#include bdosh.b` before it.
- **File names:** `Pname` is the 11-character catalog form `NAME    EXT` (space-padded, no
  dot). `bdio_fnormalize` (bdostls.b) converts `name.ext` to that form.
- **Handles:** bdio assigns one write handle (`0x10`) and four read handles (`0x20–0x23`).
  Each handle has its own 128-byte buffer.
  The write descriptor starts at `0xfa14` and the read table at `0xfa24`. Each descriptor
  is 10 bytes. Offsets 0 and 1 hold the handle and catalog entry numbers. `CURRSECT`
  at +2 is the next linear sector to read or write. Bytes +4 and +5 hold the current
  and total sequence numbers. `FCATSECT` at +6 identifies the catalog sector holding
  the entry. Both sectors are big-endian words. Byte +8 is the buffer counter and +9
  is the access mode (`0x0d` direct or `0x0b` buffered).
- **Shell-only functions:** `bdio_ffindfile`, `bdio_getfreesect`, `bdio_load` and
  `bdio_freemem` are used by the shell and are not reachable through `bdio_dispatch`.

### Buffered I/O

Buffered handles (`0x18` / `0x19`, open mode `1`) work on byte counts, not whole sectors.

- **Read (`0x18`)**: returns the bytes copied, `1..length`. It returns fewer than `length` only
  when the end of the file is reached during the call. It returns `0` at the end of the file, for
  `length = 0`, or for a handle that is not buffered. Read chunks may be `1..128` bytes (any `word`
  value works).
- **Write (`0x19`)**: returns the bytes accepted, which is `length` on success, or `0` for a handle
  that is not buffered. Write chunks may be any length.
- **Caller buffer**: must hold `length` bytes.
- **Flush**: data reaches the disc as each 128-byte sector fills (flush-on-full). The rest is written
  by `bdio_fclose` (flush-on-close), and the final sector is zero-padded.
- **File length** is whole sectors. A buffered reader gets the zero padding bytes after the last
  written byte, before the `0` at the end of the file.
- **Buffer counter** (one byte per handle): on a read handle, the bytes of the current buffer
  already consumed (`128` = used up; a freshly opened read handle starts at `128`). On a write
  handle, the bytes pending (`0..127` between calls).

### Result and error codes (bdioh.h)

A result byte below `0xe0` is a file handle. `0xe0` and above is an error: callers test
`result < 0xe0` to tell the two apart. Each value has one meaning, and a retired value is
never reused. The codes are grouped by the operation that returns them. The last column is
the text `bdio_printexecres` prints after `error: XX`. Only the codes listed with a message
have one; every other code prints `unknown error` with its code.

| Code | Operation | Meaning | Printed by `bdio_printexecres` |
|---|---|---|---|
| `0x00` | any | ok | — (not an error) |
| `0xc0` | catalog scan | end of catalog | — (not an error) |
| `0xe0` | open, exec | file not found | `file not found` |
| `0xe1` | open, exec | drive (fdd) not ready | `fdd not ready` |
| `0xe2` | close | file handle not found | `unknown error` |
| `0xe3` | open, exec | reading not allowed | `reading not allowed` |
| `0xe4` | open | writing not allowed | `unknown error` |
| `0xe5` | - | retired (was open: drive not ready; `0xe1` is used instead, not reused) | `unknown error` |
| `0xe6` | close | catalog read error | `unknown error` |
| `0xe7` | exec | execution not allowed | `execution not allowed` |
| `0xe8` | exec | catalog and file handle mismatch | `cat and file handle mismatch` |
| `0xe9` | exec | not enough user memory | `not enough user memory` |
| `0xea` | exec | not all sectors loaded (sector read failed) | `not all sectors loaded` |
| `0xeb` | create | catalog read error | `unknown error` |
| `0xec` | create | catalog save error | `unknown error` |
| `0xed` | create | drive (fdd) not ready | `unknown error` |
| `0xee` | create | file name already exists | `unknown error` |
| `0xef` | close | catalog save error | `cat save error` |
| `0xf0` | delete, setattr | catalog save error | `unknown error` |
| `0xf1` | delete, setattr | drive (fdd) not ready | `unknown error` |
| `0xf2` | delete, setattr | file not found | `unknown error` |
| `0xf3` | fcreate, close | disc full: no free sector for a new file, or a write hit the end of the file's gap | `disc full` |
| `0xf4` | close | a data-sector write failed (the file keeps the sectors written before it) | `write error` |
| `0xf5`–`0xfa`, `0xfc`, `0xfe` | - | free (not assigned) | `unknown error` |
| `0xfb` | exec | missing or wrong program descriptor | `not a bc128 program` |
| `0xfd` | - | taken by the B runtime's division by zero (a bcOS fatal, not a bdio result, C23) | `fatal error fd at AAAA` |
| `0xff` | open | no free file handle (`BDIO_FDESCRIPTOR_NUMBERFULL`) | `unknown error` |

Close codes are not contiguous (`0xe2`, `0xe6`, `0xef`): `0xe7` stays the exec code, so the
close save error moved to `0xef`.

**Fatal escape (D19).** Under bdos a fatal error in a running program (a B division by zero, C23, or
a runtime `fatal`) ends the program. The installer saves the original slot `0x14` at `0xfa50`
and installs `com_fatal`. `bdio_run` saves the kernel's B stack head at `0xfa4e` and calls
`com_run`, which saves the CPU stack pointer at `0xfa4c`. On a fatal, `com_fatal` prints
`fatal error XX at AAAA`, drops the pending command and restores the CPU stack and bank mapping.
Both paths return to `bdio_run`, which restores `sys_stackhead` and `xsxi` and clears the saved
pointer. Open handles stay open (#230). With no program running, the original handler halts.

## Shell

The prompt shows the active drive, e.g. `A>`. Before reading keys, the shell checks for a command
left by `bdio_chain`. It copies that line to `BDIO_CMDPROMPTADDR`, clears the pending buffer and echoes the line after
the prompt, including a newline. Built-ins, drive changes and program lookup work exactly as for typed
input. A missing or unloadable program reports the usual error once. Keys already typed wait until
there is no pending command.

| Input | Effect |
|---|---|
| `help` | list the commands |
| `a:` / `b:` | change the active drive (reads its catalog) |
| `bcos` | leave bdos and go back to the bcOS prompt |
| `exit` | stop the whole system (CPU halt) |
| *anything else* | run a program: `NAME args…`, or `X:NAME args…` (from drive X only) |

A program is looked up on the active drive first. Only when it is not found there (`E0`), the shell looks on
the other drive: A when B is active, and B when A is active. A program that exists only on B (e.g. `calc`) runs
from `A>`, and the prompt stays `A>`. With no disc in B, a name that is not on A makes the machine ask for a disc
name (`Disk B name:`), as `b:` does; headless runs mount a disc in B (the e2e harness mounts a blank one). Other errors, such as `E7` (no X attribute), are reported with no fallback, so a program on the active
drive always wins over one of the same name on the other drive. A drive prefix on the program name, `X:NAME args…`,
runs the program from drive X only, with no fallback: `b:hellowrd` never looks on A. A bare `a:` or `b:` still
changes the active drive. A program always starts with the active drive unchanged: when it was loaded from the
other drive, the shell reselects the active drive before the program runs, and the prompt keeps that drive's
letter. If the program is not found on any drive it searched, the shell prints `error: E0 file not found`.

To run a program, the shell takes the first word, upper-cases it, pads it to 8 characters
and adds `PRG`. It then:
1. looks the file up in the catalog;
2. checks the **X** attribute;
3. checks that the file fits in free memory;
4. loads it at `0x4000`, checks the [descriptor](#running-programs-from-another-layout) and calls it through `bdio_run` and `com_run`.

The program returns to the shell with `ret`. The whole command line stays in the buffer at
`0xfa52`, and programs parse it with `strnextword(BDIO_CMDPROMPTADDR)`. `strnextword(P)` returns the
address of the next word, or of the terminating NUL when there is none. It never returns `0`,
so a program finds a missing argument by testing the first byte of the result for NUL.

## Argument library (`bdosargs.b`)

The six utilities (`ls`, `cp`, `rm`, `cha`, `cat`, `format`) share their argument helpers in `src/bdos/bdosargs.b`
(issue #43, D11). `bdosargs.b` includes the headers of what it uses and links those libraries itself (`#link std`, `strings`,
`bdosh`, `bdostls`, `stdio`; see "Libraries as objects"). Each utility includes these files in this order (the first five
lines are the flat order, the last three are the declarations an object build needs for `printf`/`BDIO_*`):

```
#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h
#link stdio
```

In a flat build `bdostls.b` comes before `bdosargs.b` because `argfile` calls `bdio_fnormalize`. The command line is upper-cased
(`upstring`) before any helper reads it.

`texted` does not use the library. It takes no command-line arguments, and its `l` and `s` file names are interactive
commands with no drive prefix, so it keeps `bdostls.b` alone (D11).

| Helper | Contract |
|---|---|
| `getdriveletter(drive)` | `"A"`, `"B"`, or `"?"` for any other drive |
| `getdrive(Pword)` | a word starting with `A:` gives `BDIO_DRIVEA \| DRIVEPRESENT`, `B:` gives `BDIO_DRIVEB \| DRIVEPRESENT`; otherwise the active drive (`bdio_getdrive()`) without the flag |
| `changeDriveIfNeeded(current, target, silent)` | switches to `target` when it differs from `current`; returns the drive that is now active |
| `getswitch(Pword, Pletters)` | the `-x` option matcher: returns the 1-based position of the word's second character in the NUL-terminated list `Pletters` when the word starts with `-`, else 0. Only the first two characters are read, so a bare `-` gives 0. Each tool maps the position to its own mode and keeps its own precedence |
| `getexactswitch(Pword, Pletters)` | `getswitch` for a word of exactly two characters (a space or NUL follows); a longer word such as `-silent` gives 0. The compiler passes use it, so they ignore an unknown switch |
| `argfile(Pword, Pcatname)` | parses one `[d:]name.ext` word: returns the `getdrive` result, skips the `d:` prefix, ends the word in place at its first space (the rest of the line stays in the buffer), and writes the 11-character catalog name with `bdio_fnormalize`. A caller that needs a later word takes its address with `strnextword` before calling `argfile` on the earlier one |
| `argcopy(Pdest, Psrc, max)` | copies up to `max` characters, stopping at a space or NUL. Adds a NUL and returns its address |
| `argchain(Pbuf, Pcmd, drive, Pname, Pswitch)` | builds `cmd D:NAME[ switch]` in at least 23 caller-supplied bytes and returns the result of `bdio_chain`. Uses up to eight command characters, drive A or B, the unpadded catalog stem (up to eight characters) and a two-character switch or a null pointer |
| `printusage(Ptitle, Pline1, Pline2)` | prints each non-zero string followed by a newline, title first; `0` skips a line |

`DRIVEPRESENT` (`0x0100`) is defined once, in `bdosargs.b`.

**Size trade-off.** The compiler links every function of every included file, and dead-code elimination is still open
(#16). Each tool therefore pays for all six helpers, including those it does not call (`ls` and `format` also pay for
`argfile` and `bdio_fnormalize`). The library removes the duplicated helpers, but the ported tools are **larger** today,
not smaller. The table is from `src/bc/code_size.csv`: the "before" rows are the sources before the port, the "after"
rows are the ported sources, both dated 2026-11-23. Compare with `python3 scripts/code_size.py`. The saving is expected
once #16 lands.

| Tool | Before (bytes) | After (bytes) | Change |
|---|---:|---:|---:|
| `ls` | 7318 | 8296 | +978 |
| `cp` | 7095 | 7708 | +613 |
| `rm` | 7915 | 8410 | +495 |
| `cha` | 7029 | 7565 | +536 |
| `cat` | 7767 | 8224 | +457 |
| `format` | 10307 | 11263 | +956 |
| **six tools** | **47431** | **51466** | **+4035** |

## Programs and the discs they are on

Use `-h` for help in each tool. File arguments accept a drive prefix: `[d:]name.ext`.

| Program | Usage | What it does |
|---|---|---|
| `ls` | `ls [-a] [d:]`; `ls -h` prints help | lists files: name, `SRWX` attributes, size in bytes, start track/sector, length in sectors; then free catalog entries and the free sectors of the allocatable area (see Allocation). `-a` includes system files |
| `cp` | `cp [d:]src.ext [d:]dst.ext` or `cp [d:]src.ext d:` | Copy a file without overwriting an existing file. A drive alone keeps the source name (e.g. `cp test.b b:` creates `B:TEST.B`). The active drive stays the same. |
| `rm` | `rm [-f] [d:]name.ext` | delete a file; `-f` is needed for system files |
| `cat` | `cat [-b\|-c] [d:]name.ext` | print a file as a hex dump (`-b`) or as characters (`-c`) |
| `cha` | `cha [+-][SRWX] [d:]name.ext` | set or clear attributes |
| `format` | `format [-q] d:` | the drive is required: with no drive, or a drive other than an explicit `a:` or `b:` (for example `format c:`), `format` prints the usage (as `-h`) and writes nothing. The current drive is refused (`error: cannot format the current drive`), so the disc you booted from or are working on is never formatted by mistake. Otherwise it asks `format drive X: (y/n)?` (quick: `quick format drive X: (y/n)?`); only `y` or `Y` formats, any other answer prints `format cancelled` and writes nothing. `-q` (quick) needs a disc with the system layout and writes a new catalog holding only `BOOT.BIN`, `DISC.CAT` and the disc's `BDOS.SYS` entry (kept in place), so `ls` shows no files and the disc stays a system disc; on any other disc it prints `error: drive X: is not a system disc`, then `format error: XX`, and writes nothing. A full format makes the target a **system disc**: copies the boot sector, creates the catalog, writes `BDOS.SYS` to the sectors the boot loader reads (linear sector `0x20` onwards, as `mkdisc` does), so the disc boots, then copies `LS`, `CP`, `FORMAT`, `RM`, `CHA`, `CAT` from the source system disc. `format error: XX` is printed only when the format fails (0 = success, D18) |
| `hellowrd` | `hellowrd` | prints "Hello world!" and a number. On `os.bdd` and on `utils.bdd` (same build) |
| `texted` | `texted` | TextEd v1.2 (on `utils.bdd`, so run `b:` first), a line editor with [48 KB for line records](#texted-memory-map). Files hold at most [32,640 bytes](#texted-file-format). Save and reload to recover space lost to edits. `i <n> <s>` insert lines from `n` in steps of `s`, `p <n> <m>` print, `d <n> <m>` delete, `l <file>` load (replaces the buffer; a missing file prints the bdio error and keeps it); when the memory runs out it prints `Error. Out of memory.`, stops and keeps the lines read so far, `s <file>` save (a missing file name or number prints an error and does nothing), `m` memory stats, `h` help, `q` quit |
| `theodore` | `theodore` | On `utils.bdd`, so run `b:` first. Looking for uncle Theodore v1.1, a guessing game: find uncle Theodore among train stops 0..99 with north/south hints; the start stop comes from the hardware random generator; 100 (or more) quits |
| `calc` | `calc` | On `utils.bdd`, so run `b:` first. Calculator v1.1, a bdos program (v1.1 adds input validation and the error messages): `h` help, `q` quit, and `+`, `-`, `*`, `/` on two operands (asked for with `1>` and `2>`, the result is printed after `res>`). An operand is a decimal number from 0 to 65535; anything else prints `error: bad number` and the operation stops there. Results are unsigned 16-bit and wrap modulo 65536 (`3-5` gives 65534), and `/` truncates (`100/7` gives 14). Dividing by 0 prints `error: division by zero`. Any other command prints `error: unknown command, type h for help` |
| `basm` | `basm [d:]name` | assembler pass 1 (`BASM.PRG`, on `basm.bdd`): reads `NAME.BAS`, writes `NAME.BAI` on the same drive. Silent on success. See "The assembler" below |
| `basm2` | `basm2 [d:]name` | assembler pass 2 (`BASM2.PRG`, on `basm.bdd`): reads `NAME.BAI`, writes the object `NAME.O` on the same drive and deletes `NAME.BAI`. Silent on success |
| `blink` | `blink [d:]name` | linker (`BLINK.PRG`, on `bcc.bdd`): links `NAME.O`, `RUNTIME.O` and the modules they need into `NAME.PRG` and any `.OVR` files. Reports each area. See "The linker" below |
| `bcc` | `bcc [d:]name [-c\|-s]` | compiler pass 1 (`BCC.PRG`, on `bcc.bdd`): reads `NAME.B`, writes `NAME.TOK`. On success prints `ok` and normally chains `bcc2`. See "The compiler: `bcc`" below |
| `bcc2` | `bcc2 [d:]name [-c\|-s]` | compiler pass 2 (`BCC2.PRG`, on `bcc.bdd`): reads `NAME.TOK`, writes `NAME.IR` and deletes `NAME.TOK`. On success prints `ok` and normally chains `bcc3`. See "The compiler, pass 2: `bcc2`" below |
| `bcc3` | `bcc3 [d:]name [-c\|-s]` | compiler pass 3 (`BCC3.PRG`, on `bcc.bdd`): reads `NAME.IR`, writes the object `NAME.O` and deletes `NAME.IR`. On success prints `ok` and normally chains `blink`. See "The compiler, pass 3: `bcc3`" below |

`fddtest` and `debug` are in the sources but are not built onto the disc. `basm` and `basm2` are on the assembler disc and `blink` on the compiler disc, not on the system or the utilities disc.

### TextEd file format

A file holds at most **32,640 bytes** (255 sectors), including line numbers, spaces,
line endings and the final zero. For larger texts see [#363](https://github.com/bcichonski/bc16/issues/363).
If the text exceeds the limit, `s` prints `Error. Text does not fit in a file (32640 bytes).`
It keeps the buffer and creates no file.

`s <file>` writes, and `l <file>` reads, a text file of records (`saveLines` / `readLines` in
`texted.b`):

- one record per line: `<decimal line number> <text>`, followed by `0x13`. This is the
  `CHAR_LF` of `texted.b` and `cat.b`, not `0x0a`;
- after the last record, one `0x00`;
- then zero padding to the end of the sector (buffered write, flush-on-close).

`l` replaces the buffer. It reads the file in buffered chunks, so records may span sectors; it
stops at the first `0x00` or at the end of the file. A record with no valid number or no text
is skipped, and text longer than the line length is truncated. `cat -c` shows each record
ending with ` !ln`.

For host text files (`ftool importtext` and `ftool exporttext`), see "Host text files" under "Building the system disc".

### TextEd memory map

`TEXTED.PRG` is 9,693 bytes (76 sectors). The ranges below come from `texted.map`
and `texted.b`. TextEd changes only slot 2 and restores the entry mapping on quit.

| CPU addresses | Bank | Contents | Changes when TextEd maps a bank? |
|---|---|---|---|
| `0x0000–0x3fff` | 0, or 7 during a bdos call | bcOS or bdos | No |
| `0x4000–0x65dc` | 1 | TextEd image, including runtime, library code and strings | No |
| `0x65dd–0x7fff` | 1 | B stack grows up from `__end`. The image limit `#codelimit 0x7c00` reserves at least 1 KB. | No |
| `0x8000–0xbfff` | 2 on entry, then 4, 5 or 6 | 16 KB window onto line records | Yes |
| `0xc000–0xf7ff` | 3 | Heap (`#heap 0xc000`). Editor variables take 14 bytes and the input buffer takes 81. A temporary buffer takes 210 bytes on load or 12 on save. | No |
| `0xf800–0xffff` | 3 | Common area. The CPU stack grows down from `0xf9ff` to `0xf800`. bdos data and common code follow above it. | No |

Banks 4, 5 and 6 fill in that order. Each record stays in one bank. A line
needs its text length plus six bytes, at most 86 bytes. Each bank fits 190
records of that size. The full 32,640-byte file with 380 lines of 80 characters
uses banks 4 and 5 only. Bank 6 has room for another 190 such lines.

| Item | Layout in banks 4–6 |
|---|---|
| Reference | The top two bits select bank 4, 5 or 6 (values 1, 2 or 3). The low 14 bits give the offset. References span `0x4000–0xffff`. Zero means no line. Map the bank and use `0x8000 + offset`. |
| `+0` (2 bytes) | Next line reference, or next free place when unused |
| `+2` (2 bytes) | Line number |
| `+4` (1 byte) | Size of the whole place in bytes, including any space left over on reuse |
| `+5` (up to 81 bytes) | Up to 80 characters followed by NUL |
| Free places | Deleting or replacing a line puts its old place first on the free list. TextEd takes the first place large enough, newest first. It uses the whole place and never splits or merges places. |

`m` reports unused space as `0x10000` minus the next unused reference (zero bytes
when the reference wraps to zero). It excludes free places. Once `l` opens the
file, it clears the lines and free list and starts again in bank 4. Saving and
reloading recovers space lost to edits. When no place fits, TextEd prints
`Error. Out of memory.` and keeps the lines already in the buffer.

## The assembler: `basm` and `basm2`

The assembler runs on the BC64 in two programs, `BASM.PRG` (pass 1) and `BASM2.PRG` (pass 2). They are on the assembler disc
`basm.bdd`. The design, the `.BAI` format and the measured sizes are in [06-bcc64.md](06-bcc64.md).

### Commands

```
basm [d:]name      NAME.BAS -> NAME.BAI on the same drive
basm2 [d:]name     NAME.BAI -> NAME.O on the same drive, and NAME.BAI is deleted
```

- `name` is the file name without its extension (an extension given is ignored). `d:` selects the drive; the default is the
  active drive.
- With no argument each program prints its usage. On success nothing is printed, except warnings.
- The source is a texted file (the TextEd format, as `texted` saves it) or a plain text file. An `#include NAME.H` is
  looked up on the source's drive, then on drive A.

### Files

| File | Written by | Contents | Kept |
|---|---|---|---|
| `NAME.BAI` | `basm` | the statements of the source, in the intermediate format | deleted by a successful `basm2`; kept after a `basm2` error, so `basm2` can be run again |
| `NAME.O` | `basm2` | the BOF v2 object: the same bytes as `bc81asmc --obj` for the same source | deleted after an error |

An existing `NAME.BAI` or `NAME.O` is deleted before the new one is created.

### Errors

```
PROG.BAS:12: error: text
```

The format is `NAME.EXT:line: error: text`. `NAME.EXT` is the file that holds the line, which is an included header
when the error is in one. The line number is decimal; in a texted source it is the TextEd record number. A warning is the
same with `warning:` in place of `error:`. The first error stops the pass, the unfinished output is deleted, and nothing else
is printed.

### Limits

- A line is at most 80 characters, not counting its number and its line end. `#include` nests at most 3 levels.
- Names are 8+3 catalog names.
- Pass 2 holds about 150 names of 8 characters. A full name table gives the error `too many names`.
- `#code`, `#heap`, `#codelimit`, `#stack` and `#overlay` of the main file or a part are written as `ad` records, in source order, as `bc81asmc --obj` does.
  In an included header such a line is the error `unexpected line in a header`, as on the host.
- Names (labels, `:refs`, and the names of `.def`, `.global`, `.extern` and `.sect`) may start with `_`, as on the host.
- `.assert` is checked as on the host. A relocatable operand (an `.extern`, or a label outside an `.org` file) gives the
  warning `.assert not checked with --obj: ':x' is relocatable` and the assert is skipped. A false assert is an error that
  stops `basm2` and deletes the `.O`.
- Blank lines are accepted.
- Only the first error is reported. With several errors `basm2` may report a different first one than `bc81asmc`, which
  sorts them by line.
- A known quirk: a define name is replaced inside a multi-character `'...'` string and after a `:`. Do not use a define name in
  those places.

## The linker: `blink`

The linker runs on bc128 as one program, `BLINK.PRG`, on the compiler disc `bcc.bdd`. It links the same objects as
`src/blink.py` and writes the same bytes. The design, the memory map and the measured sizes are in [06-bcc64.md](06-bcc64.md).

### Command

```
blink [d:]name     NAME.O + RUNTIME.O + dependencies -> NAME.PRG and any X.OVR files
```

- `name` is the file name without its extension (an extension given is ignored). `d:` selects the drive; the default is the
  active drive. With no argument `blink` prints its usage.
- Input: `NAME.O`, `RUNTIME.O` and every module reached through the `NEED` records (module `X` is the file `X.O`). Each one is
  searched on the drive of `NAME.O` first, then on drive A. So with `bcc.bdd` in A, `blink b:prog` reads `PROG.O` on B and
  takes `RUNTIME.O` and the library objects from A (or from B, if B has them).
- BLINK writes the root `NAME.PRG` (RWX) on the drive of `NAME.O`. Each overlay with kept bytes
  gets a raw `X.OVR` (RW) there, named for its module. Both linkers use the same
  [layout and checks](03-compiler.md#overlay-areas).
- Delete old outputs first with `rm`. BLINK refuses to replace an existing `NAME.PRG` or `X.OVR`.
- Module names are at most 8 characters.
- While the file is written, bdio prints a dot for every 8 sectors, so dots come before the report line.

### Report

```
blink: PROG -> PROG.PRG, 1234 bytes, 20 sections kept, 112 dropped
blink: FOUR -> FOUR.OVR, 96 bytes at 8000
blink: UNUSED -> no file, 0 bytes at 9000
```

The first line gives the root size and section counts for the whole link. Each overlay line
gives its size and address. Zero kept bytes mean no file and no size or position checks.

### Errors

An error prints `blink: error: text` and the link stops. BLINK checks placement and relative jumps
before writing. It writes the root first, then overlays in module order. If a later step fails,
it deletes only the files it created in this run. In the texts below `%` stands for a module name,
`Y` for another module, `X` for a symbol, `A`, `E`, `H` and `N`/`M` for numbers (addresses are hexadecimal).

| Message | Meaning |
|---|---|
| `module % not found (%.O, needed by the command line)` | `NAME.O` or `RUNTIME.O` is on neither drive |
| `module % not found (%.O, needed by module Y)` | a `NEED` record names a module that is on neither drive |
| `cannot read %.O` | the object cannot be read |
| `module %: %.O is for the legacy layout, compile it again` | recompile this BOF version 1 object for bc128 |
| `#code A: a program starts at 4000` | the requested address is too high |
| `module %: bad object %.O` | the file is not a valid BOF v2 object |
| `module % has no sections: there is no entry` | the objects have no sections at all |
| `undefined symbol F_main` | no module defines `F_main` |
| `symbol F_main of module Y is not in a section` | `F_main` is an absolute symbol |
| `undefined symbol X (used by module %)` | a kept section uses a symbol that no module defines |
| `duplicate symbol X: defined twice in module %` | a symbol is defined twice in one module |
| `duplicate symbol X: defined by module Y and module %` | a symbol is defined by two modules |
| `conflicting #heap: E in module Y, H in module %` | two `ad` records give different addresses (also `#code`, `#codelimit` and `#stack`) |
| `image end E reaches #heap H` | the image ends at or above the `#heap` (also `#codelimit` and `#stack`) |
| `#stack in module %: only module Y, which defines F_main, can have it` | move the directive to the module with `main` |
| `#stack A is not below #heap H` | no room for the B stack |
| `module % cannot be an overlay: it has the entry` | `RUNTIME` must stay in the root |
| `module % cannot be an overlay: it defines F_main` | the main module must stay in the root |
| `module %: #overlay A is below 4000` | address below program memory |
| `conflicting #overlay in module %: A and H` | two addresses in one module |
| `image end E is above overlay % at A` | the root extends into the overlay area |
| `overlay % too big: N bytes (M sectors) at A, its area ends at E` | whole sectors would cross the slot boundary or enter common memory |
| `#stack A is inside overlay % (E-H)` | stack or heap starts in an occupied sector (also `#heap`) |
| `image end 1E is beyond the address space` | the image passes `0xffff` (the end is written with a leading 1) |
| `program too big: N bytes, at most 32640` | the image is over the limit of one PRG |
| `section N of module % at A has M bytes: a .PRG holds only the image` | a section at an absolute address (`SECTABS`) has bytes |
| `relative jump to X out of range (used by module %)` | a relative jump (`jmr`, `jrx`, `clr`) is out of range. The check also covers jumps between areas. X is a symbol, or `MODULE label n` |
| `NAME.PRG exists, delete it first` | an old `NAME.PRG` is on the drive; it is not touched |
| `disc full: NAME.PRG needs N sectors, the largest free gap is M` | the image does not fit the gap that bdio chose for the new file; `blink` deletes the empty `NAME.PRG` it created |
| `cannot create NAME.PRG` | the catalog or the disc refused the file |
| `disc full: cannot write NAME.PRG` | a sector write in the second pass came up short; the partly written new `NAME.PRG` is deleted |
| `cannot write NAME.PRG` | closing the output failed (`bdio_fclose`); the new `NAME.PRG` is deleted |
| `too many modules` (also `sections`, `symbols`, `labels`, `references`, `relative jumps`, `names`) | a table is full (the sizes are in [06-bcc64.md](06-bcc64.md)); nothing is written |

The file errors above also apply to `X.OVR`. The message names the affected file.

### The compiler disc (`bcc.bdd`)

`bcc.bdd` is built by `./makedisc` from `src/bcc.bddmanifest`. It has the boot sector, the catalog and `BDOS.SYS` of the other
discs, then the utilities `LS`, `CP`, `RM`, `CAT` and `TEXTED`, the linker `BLINK`, the three compiler passes `BCC`, `BCC2` and `BCC3`, the runtime and library objects, and the library headers. The library
files are read-only (`R`), so a build on drive A cannot change them. The table shows the bc128 build.

| File | Source | Attributes | Start (track/sector) | Length (sectors) |
|---|---|---|---|---|
| `BOOTSECT.BIN` | `bdos/boot.sector` | SR | 0/0 | 1 |
| `DISC.CAT` | (written by the tool) | SR | 0/1 | 31 |
| `BDOS.SYS` | `build/bdos128/bdos128.prg` | SR | 2/0 | 160 |
| `LS.PRG` | `bdos/ls.prg` | SRX | 12/0 | 30 |
| `CP.PRG` | `bdos/cp.prg` | SRX | 13/14 | 36 |
| `RM.PRG` | `bdos/rm.prg` | SRX | 16/2 | 28 |
| `CAT.PRG` | `bdos/cat.prg` | SRX | 17/14 | 35 |
| `TEXTED.PRG` | `bdos/texted.prg` | RX | 20/1 | 76 |
| `BLINK.PRG` | `build/asm/blink.prg` | RX | 24/13 | 163 |
| `BCC.PRG` | `build/asm/bcc.prg` | RX | 35/0 | 159 |
| `BCC2.PRG` | `build/asm/bcc2.prg` | RX | 44/15 | 148 |
| `BCC3.PRG` | `build/asm/bcc3.prg` | RX | 54/3 | 149 |
| `RUNTIME.O` | `bc/runtime.o` | R | 63/8 | 17 |
| `STD.O` | `bdos/std.o` | R | 64/9 | 3 |
| `STDA.O` | `bdos/stda.o` | R | 64/12 | 2 |
| `STDIO.O` | `bdos/stdio.o` | R | 64/14 | 3 |
| `STDIOA.O` | `bdos/stdioa.o` | R | 65/1 | 5 |
| `STRINGS.O` | `bdos/strings.o` | R | 65/6 | 11 |
| `STRINGSA.O` | `bdos/stringsa.o` | R | 66/1 | 3 |
| `STDMEM.O` | `bdos/stdmem.o` | R | 66/4 | 9 |
| `STDMEMA.O` | `bdos/stdmema.o` | R | 66/13 | 2 |
| `BDOSTLS.O` | `bdos/bdostls.o` | R | 66/15 | 4 |
| `BDOSARGS.O` | `bdos/bdosargs.o` | R | 67/3 | 15 |
| `BDOSH.O` | `bdos/bdosh.o` | R | 68/2 | 10 |
| `BDOSHA.O` | `bdos/bdosha.o` | R | 68/12 | 1 |
| `BDIOH.O` | `bdos/bdioh.o` | R | 68/13 | 8 |
| `RANDOM.O` | `bdos/random.o` | R | 69/5 | 1 |
| `BANK.O` | `bdos/bank.o` | R | 69/6 | 1 |
| `BANKA.O` | `bdos/banka.o` | R | 69/7 | 2 |
| `STD.H` | `bdos/std.h` | R | 69/9 | 3 |
| `STDIO.H` | `bdos/stdio.h` | R | 69/12 | 6 |
| `STRINGS.H` | `bdos/strings.h` | R | 70/2 | 5 |
| `STDMEM.H` | `bdos/stdmem.h` | R | 70/7 | 2 |
| `BDOSTLS.H` | `bdos/bdostls.h` | R | 70/9 | 1 |
| `BDOSARGS.H` | `bdos/bdosargs.h` | R | 70/10 | 4 |
| `BDOSH.H` | `bdos/bdosh.h` | R | 70/14 | 8 |
| `BDIOH.H` | `bdos/bdioh.h` | R | 71/6 | 85 |
| `RANDOM.H` | `bdos/random.h` | R | 76/11 | 1 |
| `BANK.H` | `bdos/bank.h` | R | 76/12 | 2 |

After the 192 reserved sectors (boot, catalog, `BDOS.SYS`), the listed files use 1,038 of the 1,856 allocatable
sectors, leaving **818 free sectors**. `./makedisc` prints the free count after each build. Use `ls -a` to check
the positions and lengths on a running system.

The object set is closed: every module that a library object needs (its `NEED` records, its `#link`s) is also on the disc. Not on it:
`bdio`, `bdioa` and `bdosa` (BDOS-internal) and `fddtesta` (fddtest only). Each library header is a TextEd file (`kind=text`).
`BLINK.PRG` (`build/asm/blink.prg`, attributes `RX`) is on it, built by `./buildasm` like the assembler programs (#105). The three
compiler passes follow it. See [linked sizes](06-bcc64.md#linked-images-on-bc128-367) for byte counts before sector padding.

### The work disc (`work.bdd`)

`work.bdd` is the empty disc for drive B, built by `./makedisc` from `src/work.bddmanifest`. It has only the three system entries
of the other discs: the boot sector, the catalog (`DISC.CAT`, which the bdos tools open as a file) and `BDOS.SYS`. It boots, and the
sectors 192 to 2047 (1,856 sectors) are free. On an all-zero image, `ls`, `cat` and `rm` fail.
`cp` checks for `DISC.CAT` before creating a file and leaves an unformatted target untouched.

### The source discs (`srcbdos.bdd`, `srcbasm.bdd`, `srcbcc.bdd`, `srcblink.bdd`)

`./makesrcdisc` (no arguments, after `./buildos && ./makedisc`) runs `scripts/make_source_discs.py`, which writes four bootable
discs to `src/` with the sources as TextEd files (D16, attributes `RW`): `srcbdos.bdd` holds `src/bdos` (`*.b`, `*.basm`, the headers
that are not on `bcc.bdd`) and `bc/runtime.basm`; `srcbasm.bdd` the assembler sources of `src/bcc64` (basm, basm2, basmi, basma, basm2a,
rdr, pre, prea, bofw); `srcbcc.bdd` the compiler sources (bcc, rdr, pre, prea; `bcc3.b` also includes `bofw.b`, which is only on `srcbasm.bdd`); `srcblink.bdd` the linker sources (blink, blinklay). `srcbasm.bdd` and `srcbcc.bdd` carry `PREA.BAS` (#249). BLINK uses no RDR, PRE or BOFW, so `srcblink.bdd` has none of them. `X.basm` is stored as `X.BAS`, `helloworld.b` as
`HELLOWRD.B`. Each disc starts with the system lines of `work.bddmanifest`. Only git-tracked files are taken. Sources over 255 sectors are split into part files (#252, C31), so every source is on a disc (the `bcc*`, `blink*` and `basm*` patterns take the parts); a source that breaks a TextEd rule (a line over 80 characters) is skipped and listed;
the build still succeeds. The source discs are not part of `./makedisc` or the release zip.

### The assembler disc (`basm.bdd`)

`basm.bdd` is built by `./makedisc` from `src/basm.bddmanifest`. It has the boot sector, the catalog and `BDOS.SYS` of the
other discs, then the file tools `LS`, `CP`, `RM` and `CAT` (from track 12, sector 0, D16), then `BASM.PRG` and `BASM2.PRG`. The two programs are built by `./buildasm`,
which `./buildapps` calls, into the ignored folder `src/build/asm/` (`./bcl` links `basm.prg` and `basm2.prg` there, with the bdos library
objects copied in, the bcc64 libraries built with `bc --obj` and `basma`, `basm2a` and `prea` assembled with `bc81asmc --obj`). The disc is not
committed. The linked images are 26,228 bytes for `BASM.PRG` and 22,207 bytes for `BASM2.PRG`.
BASM has 4,864 bytes for PRE definitions, including the 128 bytes of chain heads.

The disc holds the boot sector, the catalog and `BDOS.SYS` as on `os.bdd`, then the table below. The positions and
lengths are from the bc128 build. The 625 sectors of the programs and headers after the 192 reserved ones
leave **1,231 free sectors** of the 1,856 allocatable ones.

| File | Source | Attributes | Start (track/sector) | Length (sectors) |
|---|---|---|---|---|
| `BOOTSECT.BIN` | `bdos/boot.sector` | SR | 0/0 | 1 |
| `DISC.CAT` | (written by the tool) | SR | 0/1 | 31 |
| `BDOS.SYS` | `build/bdos128/bdos128.prg` | SR | 2/0 | 160 |
| `LS.PRG` | `bdos/ls.prg` | SRX | 12/0 | 30 |
| `CP.PRG` | `bdos/cp.prg` | SRX | 13/14 | 36 |
| `RM.PRG` | `bdos/rm.prg` | SRX | 16/2 | 28 |
| `CAT.PRG` | `bdos/cat.prg` | SRX | 17/14 | 35 |
| `BASM.PRG` | `build/asm/basm.prg` | RX | 20/1 | 205 |
| `BASM2.PRG` | `build/asm/basm2.prg` | RX | 32/14 | 174 |
| `STD.H` | `bdos/std.h` | R | 43/12 | 3 |
| `STDIO.H` | `bdos/stdio.h` | R | 43/15 | 6 |
| `STRINGS.H` | `bdos/strings.h` | R | 44/5 | 5 |
| `STDMEM.H` | `bdos/stdmem.h` | R | 44/10 | 2 |
| `BDOSTLS.H` | `bdos/bdostls.h` | R | 44/12 | 1 |
| `BDOSARGS.H` | `bdos/bdosargs.h` | R | 44/13 | 4 |
| `BDOSH.H` | `bdos/bdosh.h` | R | 45/1 | 8 |
| `BDIOH.H` | `bdos/bdioh.h` | R | 45/9 | 85 |
| `RANDOM.H` | `bdos/random.h` | R | 50/14 | 1 |
| `BANK.H` | `bdos/bank.h` | R | 50/15 | 2 |

The ten headers are TextEd files (`kind=text`), so `#include stdio.h` in a source on drive B resolves on drive A (see
[06-bcc64.md](06-bcc64.md)).

Boot `basm.bdd` in drive A and put the work disc in drive B. Both programs are on A, so they run from the `A>` prompt, and
the drive prefix names the work disc:

```
basm b:prog        PROG.BAS on B -> PROG.BAI on B
basm2 b:prog       PROG.BAI on B -> PROG.O on B
```

## The compiler: `bcc`

`BCC.PRG` is pass 1 of the B compiler on the BC64 (C20, #106): it reads `NAME.B` and the headers it includes, and writes the
token stream `NAME.TOK`. It is on the compiler disc `bcc.bdd`. The design, the sizes and the speed are in
[06-bcc64.md](06-bcc64.md), and the format is the one of `bc --tok` ([03-compiler.md](03-compiler.md#token-stream-bc---tok),
decision [C26](specs/memory/design-decisions.md#c26-bcc-pass-1-on-the-bc64-bcc-dname-writes-the-byte-identical-tok-106)).

### Command

```
bcc [d:]name [-c|-s]      NAME.B -> NAME.TOK on the same drive, then prints ok
```

- `name` is the file name without its extension (an extension given is ignored). `d:` selects the drive; the default is the
  active drive. With no argument `bcc` prints the usage line `usage: bcc [d:]name [-c|-s]` and writes nothing.
- On success the shell runs `bcc2` next. `-c` passes on the request to skip linking. `-s` stops after this pass.
- The headers that the source includes (`#include NAME.H`) are looked up on the source's drive, then on drive A.
- A `NAME.TOK` left by an earlier run is deleted before the new one is created.

### Errors

```
MANY.B:800: error: define table full
```

In this example each definition uses 69 bytes (a five-byte name, a 60-byte value and four bytes of overhead).
After the 128 bytes of heads, 79 entries fit. The 80th fails at TextEd line 800.

The format is `NAME.EXT:line: error: text`, the file and line of the offending line (an included header when the error is in one).
For a main file that is not found, the line is 0 (`CHR.B:0: error: file not found`). The errors are the reader's and the
preprocessor's (`file not found`, `include nested too deep`, `define table full`, `malformed #define`, `unterminated string`,
`unterminated char literal`, `character starts no token`, `malformed number`, `number above 0xffff`, `identifier table full`,
`link table full`, `line too long`, `expanded line too long`, `disc full`, `cannot create file`, `cannot close file`). The first error stops the compile, every file is closed, and the unfinished `NAME.TOK` is
deleted, so no `.TOK` is left behind.

### Limits

- A line is at most 80 characters (TextEd lines); a preprocessed line at most 120. `#include` nests at most 3 levels.
- `#define` table 5,632 bytes including the heads (`texted` needs 5,418 bytes for 205 defines); identifier table 5,120 bytes, 256 names of
  up to 15 characters (`texted` uses 165 identifiers); LINK list 256 bytes, 16 names. Numbers are at most `0xffff`.
- Only `NAME.TOK` is written, and it is written through the buffered write handle.
- **Deletes.** A failed compile deletes its unfinished `NAME.TOK`. A delete keeps the catalog compact (D21), so files listed
  after the deleted one stay findable in the same session.

## The compiler, pass 2: `bcc2`

`BCC2.PRG` is pass 2 of the B compiler on the BC64 (#107, C28): it reads `NAME.TOK` and writes the stack-machine IR `NAME.IR`,
the bytes of `bc --ir` (C27). It is on the compiler disc `bcc.bdd`, after `BCC.PRG`. The design, the size and the speed are in
[06-bcc64.md](06-bcc64.md), and the format is the one of `bc --ir` ([03-compiler.md](03-compiler.md#stack-machine-ir-bc---ir),
decision [C28](specs/memory/design-decisions.md#c28-bcc2-pass-2-on-the-bc64-bcc2-dname-writes-the-byte-identical-ir-107)).

### Command

```
bcc2 [d:]name [-c|-s]     NAME.TOK -> NAME.IR on the same drive, deletes NAME.TOK, then prints ok
```

- `name` is the file name without its extension (an extension given is ignored). `d:` selects the drive; the default is the
  active drive. With no argument `bcc2` prints the usage line `usage: bcc2 [d:]name [-c|-s]` and writes nothing.
- On success the shell runs `bcc3` next. `-c` passes on the request to skip linking. `-s` stops after this pass.
- The `.TOK` is read twice: the first read collects the `LINK` and `ADDR` tokens, the declarations, the frame sizes and the
  global flags; the second reads the bodies and writes the IR. No function's IR is kept in memory.
- A `NAME.TOK` that is not there is reported as `NAME.TOK:0: error: file not found`.

### Errors and warnings

```
HELLO.B:12: error: undeclared variable x
LS.B:40: warning: shadowing ... x
```

The format is `NAME.EXT:line: error: text`, the file and line of the offending token (before the first `FILE` marker of the
`.TOK`, the line is 0 and the file is `NAME.TOK`). The errors are the checks of the compiler (D7 of #107): an undeclared variable or
function, a duplicate parameter or a duplicate variable in one scope, a wrong argument count (more **or fewer** arguments for a
non-variadic function; the host accepts fewer), a variable outside a function, a top-level variable, a syntax error, a raw `asm`
item error, and every table, arena or nesting overflow (`table full`). The first error stops the compile, every file is closed, and
the unfinished `NAME.IR` is deleted; `NAME.TOK` is kept, so the compile can be run again.

A block declaration that hides a parameter or an outer local is a warning (`shadowing`, #212): the compile goes on, and `ok` is
printed when it succeeds.

### Limits

- Identifiers: 256 names in 3,072 bytes of names (the corpus needs 160 names, 1,696 bytes). Functions: 128 entries (the corpus has at
  most 71). Parameter names: a pool of 384 bytes (the corpus needs 129). Expression arena: 64 nodes per statement. Statement strings:
  384 bytes. The constants and the memory map are in [`src/bcc64/bcc2.h`](../src/bcc64/bcc2.h).
- **Deletes.** Deleting `NAME.TOK` (and an unfinished `NAME.IR`) keeps the catalog compact (D21), so a file listed after the
  deleted entry stays findable in the same session, and `bcc3` can run after `bcc2` in one session (#108).

## The compiler, pass 3: `bcc3`

`BCC3.PRG` is pass 3 of the B compiler on the BC64 (#108, C29): it reads `NAME.IR` (the `bcc2` output, C27) and writes
`NAME.O`, the BOF v2 object (G15) that `bc --obj` writes for the same source. It is on the compiler disc `bcc.bdd`, after
`BCC2.PRG`. The design, the size and the speed are in [06-bcc64.md](06-bcc64.md#the-compiler-pass-3-bcc3-bcc3b-bcc3h), and the
decision is [C29](specs/memory/design-decisions.md#c29-bcc3-pass-3-on-the-bc64-bcc3-dname-writes-the-byte-identical-o-108). The
object is the one of [Object mode](03-compiler.md#object-mode-bc---obj), byte for byte.

### Command

```
bcc3 [d:]name [-c|-s]     NAME.IR -> NAME.O on the same drive, deletes NAME.IR, then prints ok
```

- `name` is the file name without its extension (an extension given is ignored). `d:` selects the drive; the default is the
  active drive. With no argument `bcc3` prints the usage line `usage: bcc3 [d:]name [-c|-s]` and writes nothing.
- By default the shell runs `blink` next. Either `-c` or `-s` stops at `NAME.O`.
- The `.IR` is read twice (as `bcc2` reads its `.TOK`): the first read lays out the symbols and the labels, the second writes the
  object. A `NAME.O` left by an earlier run is deleted before the new one is created.
- A `NAME.IR` that is not there is reported as `NAME.IR: error: file not found`.

### Errors

```
HELLO.IR: error: main: unknown op
HELLO.IR: error: not an IR file of version 1
```

The format is `NAME.IR: error: <function>: <text>`, the function whose op failed. Before the first `FUNC`, or for an error in the
file as a whole, it is `NAME.IR: error: <text>`. The `.IR` has no line numbers, so an error is named by its function. The
errors are BCC3's own limits and checks (BCC2 did the language checks):

| Message | Meaning |
|---|---|
| `file not found` | no `NAME.IR` on the drive |
| `not an IR file of version 1` | the file does not start with `49 01` |
| `truncated file` | the file ends inside an op |
| `unknown op` | an op byte that is not in the table of the `.IR` format |
| `op outside a function` | an op before a `FUNC` or after an `ENDF` |
| `FUNC inside a function` | a `FUNC` before the `ENDF` of the one before |
| `function defined twice` | two functions with one name |
| `FUNC of a raw asm label`, `CALL of a raw asm label` | a name that a raw `asm` item defines, used as a function |
| `no ENDF` | the file ends inside a function |
| `symbol out of range` | a symbol number that is not declared |
| `label out of range`, `label not defined` | a label number over the table, or a jump to a label that is not laid out |
| `jump out of range` | a same-section relative jump that does not reach its target |
| `unknown raw asm item` | an `ASMB` item that is not a byte, a name, `hi( )` or `lo( )` |
| `unknown ADDR kind` | an `ADDR` kind outside 0–4 |
| `too many ADDR ops` | more than 8 |
| `too many symbols` | more than 160 |
| `too many names` | the names of the module over 3,072 bytes |
| `too many labels` | more than 512 labels |
| `too many strings` | the strings of one function over the 1,536-byte pool |
| `string longer than 254 bytes` | a string of a hand-made `.IR` over 254 bytes (D17; `bc` never writes one) |
| `line too long` | a template line that does not fit one object unit |
| `too many references on a line` | more than 64 fixes on one line |
| BOFW messages (`NAME.O:0: error: text`) | the object writer's own checks |

On an error the message is printed, every file is closed, and the unfinished `NAME.O` is deleted. `NAME.IR` is kept, so the
compile can be run again after the cause is removed. On success `NAME.IR` is deleted, as `bcc2` deletes `NAME.TOK`.

### The chain on the BC64

With `bcc.bdd` in A and a TextEd source `HELLO.B` on the work disc in B, type just one build command.

```
A>bcc b:hello
```

After each successful pass the shell echoes the next command and runs it automatically. You will see
`bcc2 B:HELLO`, `bcc3 B:HELLO` and `blink B:HELLO`. The prompt stays on A. From B, `bcc hello`
builds the same files and leaves B active. The build leaves `HELLO.O` and `HELLO.PRG` on B.
Run the program separately with `b:hello`. **Before rebuilding, delete the old `HELLO.PRG`** with
`rm b:hello.prg` (or `rm hello.prg` on B). Otherwise BLINK reports `HELLO.PRG exists, delete it first`.

- **Library sources without `main` need `-c`**, e.g. `bcc b:util -c`. The compiler stops at `UTIL.O`.
- **Use `-s` to inspect one pass.** For example, `bcc b:hello -s` leaves `HELLO.TOK`. Starting
  `bcc2 b:hello` by hand resumes the chain through BLINK. Each pass recognises only the exact words
  `-c` and `-s` immediately after the name. It ignores longer words such as `-silent`.
- A pass requests its successor only after closing its files and printing `ok`. Usage or an error stops
  the chain. A shadowing warning allows it to continue. BCC and BCC2 require the output close to return
  the handle. Otherwise they report `disc full` or `cannot close file` and delete the unfinished output.

`HELLO.O` equals the object of `bc --obj hello.b` on the host, and the linked `HELLO.PRG` runs the same as the host's image.

## Building the system disc

From `src/` (the scripts pick the interpreter themselves: `winpty python` on Git Bash, else `python3`):

```bash
./buildos      # ROM, boot loader, runtime and libraries, kernel and complete BDOS.SYS
./buildtools   # ls cp format rm cha cat (./bcl: bdos/NAME.o, NAME.prg, NAME.map)
./buildapps    # helloworld texted theodore calc (./bcl), and the assembler programs (buildasm)
./makedisc     # build the five bc128 discs
./makesrcdisc  # optional: the source discs srcbdos.bdd, srcbasm.bdd, srcbcc.bdd and srcblink.bdd (scripts/make_source_discs.py)
./run          # start the emulator; enter "os.bdd" when asked for the disk name
```

A fresh clone must build first. Run the whole pipeline once: `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`.
It builds the ROM, `os.bdd`, `utils.bdd`, `bcc.bdd`, `basm.bdd` and `work.bdd`.
`./run` prints this command
when the ROM or `os.bdd` is missing. `python3 run_tests.py` runs it before the e2e tests.
`debug`, `fddtest` and the programs in `src/bc/code/` are not part of the pipeline; build them on demand
with `./bcc` (the flat build, for example `./bcc bdos/debug`).

A single disc program is built with `./bcl bdos/ls` (it needs the objects `./buildos` makes: `runtime.o` and the library objects). The
console command `bcc bdos/ls` (after `pip install -e .`) is the flat build, not what goes on the disc. The emulator starts with
`bc64 bc81asmc/bcOS/bcos_v1_3_0.b81`.

How a program gets on a disc: `./bcl` writes `bdos/NAME.prg` (a raw image with the descriptor in the runtime entry) and the manifest line names
it (`LS.PRG  bdos/ls.prg  SRX`); `BDOS.SYS` is `build/bdos128/bdos128.prg`, and `BASM.PRG`/`BASM2.PRG` are `build/asm/basm.prg`/`basm2.prg`. No
generated `.sectors` file is involved. `makedisc` only converts the boot loader (`btap2bin`) and runs `ftool mkdisc`.

Use `ftool [--geometry TRACKSxSECTORS] COMMAND ...`. Put the option before the
command, for example `./ftool --geometry 80x32 mkdisc disc.bddmanifest os80.bdd`
from a matching build in `src/`. The default is `128x16`. Use 1–255 tracks and
16, 32, 64 or 128 sectors per track, in decimal with a lowercase `x`. Invalid geometry
is a usage error (exit 2). The option applies to every disc command below. Sector
commands take coordinates in the selected geometry. `btap2bin` needs no geometry.

| Command | Effect |
|---|---|
| `btap2bin in.btap out.bin` | drop the tape preamble and decode bits to bytes |
| `createbdd file.bdd` | make a zeroed disk of the selected size (default 256 KB) |
| `importsector in.bin disk.bdd track sector` | write a file to the disk starting at that sector |
| `exportsector disk.bdd out.bin track sector` | read one sector out |
| `dumpsector disk.bdd track sector count` | hex dump sectors |
| `mkdisc disc.bddmanifest out.bdd` | build a disc from a manifest: places the files, writes the catalog. Any error stops it before anything is written (see below). `makedisc` runs it for `disc.bddmanifest` (`os.bdd`), for `utils.bddmanifest` (`utils.bdd`), `bcc.bddmanifest` (`bcc.bdd`), `basm.bddmanifest` (`basm.bdd`) and `work.bddmanifest` (`work.bdd`). After a successful write it prints the output and its free sectors |
| `importtext DISC.bdd host.txt NAME.EXT` | add a host text file to an existing disc as the TextEd file `NAME.EXT` (line numbers 10, 20, 30 …). See "Host text files" |
| `exporttext DISC.bdd NAME.EXT host.txt [--numbers]` | write the text of the TextEd file `NAME.EXT` to a host file, without line numbers; `--numbers` keeps the `<number> ` prefix of each record |

**Warning:** `importsector` writes raw bytes and does not patch the boot sector. A larger `BDOS.SYS` written over the slot this way is cut short unless `bdos/boot.sector` is imported too. See Boot (D22).

### Disc manifest

`src/disc.bddmanifest` lists the files of `os.bdd`, and it states the layout requirements of the system
disc. `./makedisc` runs `ftool mkdisc disc.bddmanifest os.bdd`, which writes the catalog and every file.
`src/utils.bddmanifest` is the manifest of `utils.bdd` and works the same way (`./makedisc` runs
`ftool mkdisc utils.bddmanifest utils.bdd`). `src/bcc.bddmanifest` (`bcc.bdd`) and `src/basm.bddmanifest` (`basm.bdd`) work the same
way, and their layouts are above. The catalog lengths are the source sizes, so a program that grows
gets its new length, and the files after it move, unless it has a fixed slot (`max=`). A new system utility is
one line in `disc.bddmanifest`; a new application or game is one line in `utils.bddmanifest`. A catalog length shorter than the real program loads a truncated program that never returns to the shell. That is what made `cp` hang before #37 (issue #73): it ate the keyboard input and created no copy.

One file per line. `#` starts a comment, and blank lines are ignored:

```
NAME.EXT  SOURCE  ATTRIBS  [OPTIONS]
```

| Column | Meaning |
|---|---|
| `NAME.EXT` | 1–8 characters, plus an optional extension of 0–3. `A–Z` and `0–9` only, upper-cased. `DISC.CAT` is reserved |
| `SOURCE` | file path, relative to the manifest's directory. `-` for `DISC.CAT`, which the tool writes |
| `ATTRIBS` | letters `R W X S`, in any order |
| `OPTIONS` | `key=value` tokens, in any order, each at most once (see below) |

| Option | Meaning |
|---|---|
| `role=boot\|catalog\|system` | the three special entries. They are the first three lines, in this order: `BOOTSECT.BIN` (boot), `DISC.CAT` (catalog), `BDOS.SYS` (system) in `src/disc.bddmanifest`. Only the catalog has a required name, `DISC.CAT`. No other line has a role |
| `at=T/S` | linear start `T × 16 + S` in every geometry (decimal, S from 0 to 15). It may not be before the end of the previous slot, and must be on the disc |
| `max=N` | at most N sectors. It reserves an N-sector slot, so the next file without `at=` starts after it. Without `max`, the slot is the file's own size |
| `kind=text` | the source is a host text file: mkdisc writes it as a TextEd file, numbered records as `ftool importtext` does (see "Host text files"). Not with `role=`; any other `kind` value is an error. Without `kind`, the file is copied as it is |

The roles keep their hardware rules:

- `role=boot` needs `at=0/0 max=1`, and a 128-byte file ending with the signature `BD 05 01 01`. If the file has `11 bf` at offset `0x3c`, `mkdisc` patches the boot entry's last-sector byte (offset `0x3d`) when it places `BDOS.SYS` (see `role=system`). Any other boot file is copied unchanged.
- `role=catalog` needs source `-`, `at=0/1 max=31` (catalog v1).
- `role=system` needs `at=2/0` and `max` up to 160 (the boot loader range). Its catalog length is `max`, and the file is zero-padded.
  `mkdisc` sets the last sector in the boot entry from the unpadded size of this file: `0x20` + sectors − 1, where sectors = size / 128 rounded up. The patch happens only when the boot file has `11 bf` at offset `0x3c` (see Boot, D22).

Files without `at=` follow back to back after the previous slot.

**Every text file on a disc is TextEd** (D16): a text source, such as a library header, goes on with `kind=text`, and no plain
text is put on a disc. RDR still reads plain text on the host (host files and tests).

Any error stops the build with a message on stderr (`mkdisc: error: ...`), exit status 1, and no output file:

- a source file is missing or empty;
- a file is over its `max=`, or over 255 sectors (the length is one byte);
- `max` is over 255;
- a role rule is broken, or the three role lines are missing or out of order;
- an unknown or malformed option, or an option given twice;
- a file would extend beyond the selected disc size;
- more than 247 catalog entries are used (one must stay empty);
- an explicit start is before the previous slot ends, or outside the disc;
- a bad or duplicate name, an unknown attribute letter, or empty attributes;
- a malformed line.

### Host text files

`ftool importtext` and `ftool exporttext` (`src/ftool_text.py`) copy text between a host file and a
TextEd file on a disc image. The image must be exactly tracks × sectors per track × 128 bytes (262,144 by default). They change
only the one catalog entry and the sectors of the new file (`importtext`), or only the host file (`exporttext`).

```bash
ftool importtext DISC.bdd host.txt NAME.EXT
ftool exporttext DISC.bdd NAME.EXT host.txt [--numbers]
```

`importtext`:

- numbers the host lines 10, 20, 30 …, and writes them in the TextEd format (see "TextEd file format");
- adds a catalog entry with attributes R W (`0x03`), and places the file in the largest free gap, the same rule
  bdio uses for a file that TextEd saves (see Allocation; #41). If the text needs more sectors than the largest gap,
  the command fails with `disc full` before it writes anything;
- never overwrites: a name that already exists on the disc is refused. The name follows the manifest rules
  (1–8 characters, plus 0–3 for the extension; `A–Z` and `0–9`, upper-cased). `DISC.CAT` is refused.

Host text rules:

| Item | Rule |
|---|---|
| line endings | host input may use LF or CRLF (the CR is dropped); a missing last newline is accepted; each record on the disc ends in 0x13; exporttext writes LF line endings (every line, including the last, ends with LF) |
| characters | tab (`0x09`) and printable ASCII (`0x20`–`0x7e`) only; any other byte is an error |
| line length | at most 80 bytes, the TextEd limit |
| line count | at most 6553, so that line numbers fit in 16 bits |
| empty line | stored as one space, because `readLines` skips a record with no text. A host line of exactly one space cannot be told apart from an empty line, so it is refused |
| file size | at most 255 sectors (the catalog length is one byte) |

`exporttext`:

- finds the entry by name, and reads its sectors up to the first `0x00`;
- writes one LF-terminated host line per record. Without `--numbers` the line is the record text only (a
  one-space text becomes an empty line). With `--numbers` the line is the whole record, `<number> <text>`;
- is strict: a malformed record (no number, a number above 65535, no space after it) is an error, so that no
  line is lost without notice. `--numbers` must be the last argument; any other extra argument is an error;
- replaces the host file only when the whole export succeeded.

Both commands check everything before they write. On an error the disc image (`importtext`) or the host file
(`exporttext`) is left unchanged, and the command prints one line on stderr and exits with status 1:

```
importtext: error: NAME.TXT already exists on the disc (it is never overwritten)
exporttext: error: NAME.TXT not found on the disc
```

Other messages name the limit that was broken, for example `line 3: 81 characters, at most 80 (TextEd limit)`,
`line 2: byte 0x0b is not allowed (only tab and printable ASCII)`, `catalog full`, or `disc full`.

## Testing

The shell is tested end to end in `src/tests/test_e2e_bdos.py`. The scripts `src/bc64/testdata/e2e/bdos_*.in.txt`
boot a temp copy of the freshly built system disc (`os.bdd`) and check the output of `ls`, `cat`, `hellowrd`, `rm`
and the error messages. `cp` copies a file (`cp test.b copy.b`), and `cat` checks the copy. See `docs/01-emulator.md`,
End-to-end tests.

`src/tests/test_e2e_bdos_cmdtable.py` pins the command lines the six utilities accept. It runs a table of example
command lines (`-h` of each tool, `ls` and `ls -a` with and without `b:`, `cat`, `cp`, `cha`, `rm` and `format -q b:`, which asks for a confirmation that the table answers `y`)
on `os.bdd` in A and a temp copy of `utils.bdd` in B, and compares the masked transcript with the golden
`src/bc64/testdata/e2e/bdos_cmdtable.*`. The golden must not change with the library (see "Argument library").

The TextEd tests (`src/tests/test_e2e_texted*.py`) boot `os.bdd` in A with a temp copy of `utils.bdd` in B, and
run `b:` then `texted`, so the save and load happen on B.

The calculator and theodore tests (`src/tests/test_e2e_calc.py`, `src/tests/test_e2e_theodore.py`) use the same
setup: `os.bdd` in A, a temp copy of `utils.bdd` in B, and `b:` before the program.

The shell search path (the active drive, then the other drive; `X:NAME` from drive X only) is tested in
`src/tests/test_e2e_search_path.py`, with `os.bdd` in A and a temp copy of `utils.bdd` in B.

The utilities disc is tested in
`src/tests/test_e2e_utils_disc.py`: its structure against `utils.bddmanifest`, that its `BOOTSECT.BIN` and
`BDOS.SYS` bytes equal those on `os.bdd`, that the build is reproducible, and that it boots alone in A.

## Roadmap (from README / bdos.md)

- **bdos 1.1b / 2.0:** use the real-time clock for file dates in the catalog, store load
  addresses and a manifest in it (still no directories, still simple allocation).
  Catalog v2 (#39) and load addresses (#42) remain open.
- relocatable executables and memory management, script execution, pipes between
  programs.
- bigger discs (80 tracks × 32 sectors). Linear sectors are in use on v1 (#40). The 80 × 32 build is for tests only.
