# bdos 1.5 for bc128
# version 1.0
## key assumptions
- is written in b
- as thin as possible subroutines library for basic operations
- reuse bcOS subroutines where possible
- disk format that supports:
  - files with extensions 8 characters for file + 3 for extension
  - flat structure
  - files in continous block

### disk format
The system disc layout and its requirements (boot sector, catalog, BDOS.SYS, where the data starts) are
stated in `src/disc.bddmanifest`. `ftool mkdisc` builds the disc from it and checks them. `ls -a` shows the
actual positions and lengths.

### disk catalog table
The catalog occupies linear sectors 1 through 31. The boot sector is 0, the BDOS.SYS slot
is 0x20 through 0xbf and allocation starts at 0xc0. The v1 entry stores the start as
track and sector. bdio_getstart and bdio_setstart convert it to and from a linear word.
The [geometry](../../docs/05-bdos.md#disc-geometry) is fixed at build time (default 128 × 16).
A mismatch with the drive or image is not detected.

#### single catalog entry
max 248 entries per disk (31 sectors * 8)
max file size 255 sectors = 32640 bytes (length is a single byte)
catalog entry size: 16bytes = 8 per sector

00 - 00 entry number 1bytes
01 - 02 start track and sector
03 - 03 length in sectors
04 - 04 attributes!
05 - 0c file/dir name 8char
0d - 0f file/dir extension 3char

## bdos io
key assumptions
- file can be a representation of a device that can be read from/writen to or both
- file can be a physical file on disk
- files have to cover continous space of disk blocks, if there is not enough blocks error happens
- there are no directories
- there are some limitations in how file system stores meta on files, therefore number of files and their size is limited
- up to 4 files can be open to read at the same time, but only one can be written (continous)
- bdos subroutines are made to be call indirectly, to allow compatibility with further versions of system
- bdos subroutines are called bdio and offers basic functions, they are loaded and always present
- bdos then has an internal program called shell that uses bdio to:
  - keep track on ACTIVE DRIVE within that drive (for both drives)
  - is able to locate the executive program file of given name, load it to memory and execute it
    (the active drive first, then the other drive; `X:NAME` searches drive X only; D14)
  - it can also pass command line arguments to that program
  - to make shell as simple as possible all system command including: FORMAT, PWD, LS, CP, MV and others are executives
- files have attributes:
  - R=0x01 if allowed to be read
  - W=0x02 if allowed to be modified
  - X=0x04 if allowed to be executed
  - S=0x80 if system(system files attributes cannot be changed)

## bdio
call numbers as dispatched by bdio_call (see bdioh.b and bdosh.b wrappers)
### low level unbuffered disk io
Calls 0x00 and 0x01 take a linear sector word in CSCI and a buffer address in DSDI.
Rebuild callers for these signatures. Only bdio_iosec converts to drive coordinates in bdio.

0x00: bdio_readsect(sector, Pmembuf) - read sector and write it to memory
0x01: bdio_writesect(sector, Pmembuf) - write sector from memory
0x02: bdio_setdrive(drive, silent) - selects active drive, rereads catalog unless silent
0x03: bdio_getdrive() - return number of active drive
### high level file io
0x10: bdio_fbinopenr(Pfnameext, mode) - opens a file handle associated with given cnameext for read, mode can be raw or buffered
0x11: bdio_fbinopenw(Pfnameext, mode) - opens a file handle for write (a new file goes into the largest free gap; a file that outgrows it stops with disc full, see docs/05-bdos.md "Allocation"), mode can be raw or buffered
0x12: bdio_fbinread(fhandle, Pmembuf, sectors) - reads given sectors of file to Pmembuf CS=fhandle, CI=sectors, DSDI = Pmembuf
0x13: bdio_fbinwrite(fhandle, Pmembuf, sectors) - writes given memory to sectors
0x14: bdio_fcreate(Pfnameext, attrib) - creates new file with given attribs
0x15: bdio_fclose(fhandle) - closes opened file handle
0x16: bdio_fdelete(Pfnameext) - removes file from disk
0x17: bdio_fsetattr(Pfnameext, attrib) - sets file attributes
### buffered file io (bdos 1.1)
0x18: bdio_fbinbufread(fhandle, Pmembuf, bytes) - reads given number of bytes, length passed via BDIO_VAR_PMEMBUF_LEN (0xfa12)
0x19: bdio_fbinbufwrite(fhandle, Pmembuf, bytes) - writes given number of bytes, length passed via BDIO_VAR_PMEMBUF_LEN (0xfa12)
### random numbers (opt-in, bdos 1.1)
0x1a: BDIO_RANDOM, wrapper random(max) in random.b (include after bdosh.b) - random word from port 0x05; max=0 returns the whole word, else word % max
buffered I/O contract (return values, EOF, flush, buffer counter): see docs/05-bdos.md, section "Buffered I/O"
### next shell command (#132, D23)
0x1b: bdio_chain(Pcmdline) - copies one line for the next prompt. Returns 1..44 characters kept.
An empty or longer line cancels the previous request and returns 0. Start-up and runtime fatal clear it.
### argument library (opt-in, utilities, #43)
bdosargs.b: getdriveletter, getdrive, changeDriveIfNeeded, getswitch, getexactswitch, argfile, argcopy, argchain, printusage; include after bdostls.b. See docs/05-bdos.md, "Argument library".
### internal, used by the shell only (not available via bdio_call)
bdio_ffindfile(Pfnameext) - find a sector in which catalog entry for given name and extension is located
bdio_getfreesect() - returns next free sector to allocate
bdio_load(Pfnameext) - loads and checks given executable file, does not run it (the shell's `execute` runs it
  with `bdio_run(BDIO_USERMEM)` after reselecting the drive)
bdio_freemem() - returns how much free memory we have
bcOS slot 0x37 (0x007a) calls com_call in bank 0 and bdio_call in bank 7.
  F = 0x37, A = call number, CSCI = param1, DSDI = param2, then cal :os_metacall

## [bc128 memory map](../../docs/05-bdos.md#bc128-layout)

BDOS.SYS occupies 13,641 bytes. The boot sector at 0x0e00 loads it at 0x0f00.
The loader counts linear sectors from 0x20. A load error prints `err` and returns to the bcOS monitor.
The installer switches slot 0 between bank 0 (bcOS) and bank 7 (bdos).

- Bank 7 holds page 0 at 0x0000 and the kernel at 0x0280..0x3248 (12,233 bytes).
  The B variable stack starts at 0x3249. The code limit is 0x3ad0.
  The used-sector map starts at 0x3ed0 and the file-name buffer at 0x3fd0.
- Programs use 0x4000..0xf7ff. Bank 3 stays in slot 3.
- The CPU stack grows down from 0xf9ff to 0xf800. bdio data starts at 0xfa00.
  SCANSECT (0xfa02), FREESECT (0xfa05) and GAPEND (0xfa0a, exclusive) are linear words.
  Each 10-byte descriptor holds the next sector at +2 and the catalog sector at +6, both words.
  The command line starts at 0xfa52, sector buffers at 0xfa80 and file buffers at 0xfb80.
  The pending line starts at 0xfe00 and common code at 0xfe40. KIL stays at 0xffff.

## roadmap
1. extending catalog to have file creation dates
2. relocable executables and memory management
3. script execution
4. pipeline io between programs