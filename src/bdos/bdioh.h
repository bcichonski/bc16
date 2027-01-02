// Disc geometry (begin). At most 255 tracks, power-of-two sectors per track.
// Keep these as literal values for B, BASM and the memory map checker.
#define FDD_TRACKS 0x80
#define FDD_SECTORS 0x10
#define FDD_SECTSHIFT 0x04
#define FDD_SECTMASK 0x0f
#define BDIO_DISC_SECTORS 0x0800
#define BDIO_DISC_ALLOCSECTORS 0x0740
#define BDIO_USEDMAP_ADDR 0x3ed0
#define BDIO_USEDMAP_LEN 0x0100
// Disc geometry (end).

#define FDD_PORT 0x08

#define FDD_CMD_CONFIG 0x0f1
#define FDD_CMD_READ 0xf2
#define FDD_CMD_WRITE 0xf3
#define FDD_CMD_SETDRVA 0xfa
#define FDD_CMD_SETDRVB 0xfb

#define FDD_STATE_READY 0x10

#define FDD_RESULT_OK 0x00
#define BDIO_RESULT_ENDOFCAT 0xc0

#define BDIO_DRIVEA 0x00
#define BDIO_DRIVEB 0x01
#define BDIO_FCAT_ENTRYOFF_NUMBER 0x00
#define BDIO_FCAT_ENTRYOFF_STARTTRACK 0x01
#define BDIO_FCAT_ENTRYOFF_STARTSECTOR 0x02
#define BDIO_FCAT_ENTRYOFF_SECTLEN 0x03
#define BDIO_FCAT_ENTRYOFF_ATTRIBS 0x04
#define BDIO_FCAT_ENTRYOFF_FNAME 0x05
#define BDIO_FCAT_ENTRY_LENGTH 0x10
#define BDIO_FCAT_ENTRY_NAMELEN 11
#define BDIO_FCAT_FREEENTRY_FULL 0xff
#define BDIO_FCAT_LASTENTRY 0xf7

#define BDIO_FREEMAP_FULL 0x0000

// A disc position is one linear sector number everywhere. Only bdio_iosec
//   turns it into track and sector for the drive, and only bdio_getstart and
//   bdio_setstart (bdioh.b) read and write the pair in a catalog entry.
// Reserved linear sectors: boot 0, catalog 1..0x1f, BDOS 0x20..0xbf.
// boot.basm loads only the part of the slot that BDOS.SYS uses.
#define BDIO_DISC_BOOTSECT 0x00
#define BDIO_DISC_FCATFIRSTSECT 0x01
#define BDIO_DISC_FCATLASTSECT 0x1f
#define BDIO_DISC_BDOSFIRSTSECT 0x20
#define BDIO_DISC_BDOSLASTSECT 0xbf
#define BDIO_DISC_ALLOCFIRSTSECT 0xc0

// Used-sector map built by bdio_fcreate: one bit per sector (byte = sector
//   >> 3, bit 0x80 >> (sector & 7)),
// 1 = used. The first BDIO_USEDMAP_RESERVEDLEN bytes cover the reserved
//   sectors 0..0xbf.
#define BDIO_USEDMAP_RESERVEDLEN 0x18
#define BDIO_FNAME_NOTFOUND 0x0000
#define BDIO_FNAME_ENDOFCAT 0x0001
#define BDIO_FNAME_EOC 0xff

#define BDIO_FDESCRIPTOROFF_NUMBER 0x00
#define BDIO_FDESCRIPTOROFF_FCATENTRYNO 0x01
// word: next linear sector to read or write
#define BDIO_FDESCRIPTOROFF_CURRSECT 0x02
#define BDIO_FDESCRIPTOROFF_CURRSEQ 0x04
#define BDIO_FDESCRIPTOROFF_SEQLEN 0x05
// word: linear catalog sector that holds the file's entry
#define BDIO_FDESCRIPTOROFF_FCATSECT 0x06
#define BDIO_FDESCRIPTOROFF_BUFFCOUNTER 0x08
#define BDIO_FDESCRIPTOROFF_ACCESSMODE 0x09
#define BDIO_FDESCRIPTOR_READ_MAX 0x03
#define BDIO_FDESCRIPTOR_WRITE_MAX 0x00
#define BDIO_FDESCRIPTOR_LEN 0x0a
#define BDIO_FDESCRIPTOR_NUMBERFREE 0x00
#define BDIO_FDESCRIPTOR_NUMBERWRITE 0x10
#define BDIO_FDESCRIPTOR_NUMBERREAD 0x20
#define BDIO_FDESCRIPTOR_ACCESSMODE_DIRECT 0x0d
#define BDIO_FDESCRIPROT_ACCESSMODE_BUFFERED 0x0b

// Result codes: a result below 0xe0 is a file handle, 0xe0..0xff is an error.
// One value per meaning, grouped by operation (see docs/05-bdos.md):
//   open/exec  0xe0 0xe1 0xe3 0xe4    close  0xe2 0xe6 0xef    exec
//   0xe7..0xea 0xfb
//   create     0xeb..0xee             delete/setattr  0xf0..0xf2
//   disc full  0xf3 (fcreate: no free sector; fclose: a write hit the end
//   of the file's gap)
//   file write 0xf4 write error (fclose: a data-sector write failed)
//   0xe5 retired (never reuse), 0xf5..0xfe free, 0xff = no free handle.
//   Of these, two are taken: 0xfb (exec: not a bc128 program) and 0xfd (the B
//   runtime's division-by-zero fatal, G7).
// bdio_printexecres names only some codes; the others print "unknown error".
#define BDIO_FOPEN_FNAME_NOTFOUND 0xe0
#define BDIO_FOPEN_FDD_NOT_READY 0xe1
#define BDIO_FOPEN_ATTR_NOREAD 0xe3
#define BDIO_FOPEN_ATTR_NOWRITE 0xe4
#define BDIO_FDESCRIPTOR_NUMBERFULL 0xff
#define BDIO_FOPEN_MODE_SECTOR 0x00
#define BDIO_FOPEN_MODE_BUFFERED 0x01

#define BDIO_FCLOSE_FDESC_NOTFOUND 0xe2
#define BDIO_FCLOSE_FCAT_READERR 0xe6
#define BDIO_FCLOSE_FCAT_SAVEERR 0xef

#define BDIO_FEXEC_ATTR_NOEXEC 0xe7
#define BDIO_FEXEC_FDESCFCAT_ERR 0xe8
#define BDIO_FEXEC_OUTOFMEM 0xe9
#define BDIO_FEXEC_SECTFAIL 0xea
#define BDIO_FEXEC_NOTBC128 0xfb
#define BDIO_FEXEC_OK 0x00

#define BDIO_FCREATE_READERR 0xeb
#define BDIO_FCREATE_SAVEERR 0xec
#define BDIO_FCREATE_FDD_NOT_READY 0xed
#define BDIO_FCREATE_FNAME_FOUND 0xee
#define BDIO_FCREATE_OK 0x00

#define BDIO_FILE_SAVEERR 0xf0
#define BDIO_FILE_FDD_NOT_READY 0xf1
#define BDIO_FILE_FNAME_NOTFOUND 0xf2
#define BDIO_FILE_DISC_FULL 0xf3
#define BDIO_FILE_WRITEERR 0xf4
#define BDIO_FILE_OK 0x00

#define BDIO_FILE_INTERNALMODE_DELETE 0xd0
#define BDIO_FILE_INTERNALMODE_SETATTR 0x5a

#define BDIO_FILE_ATTRIB_READ 0x01
#define BDIO_FILE_ATTRIB_WRITE 0x02
#define BDIO_FILE_ATTRIB_EXEC 0x04
#define BDIO_FILE_ATTRIB_SYSTEM 0x80

// Memory map (D24). Bank 7, in slot 0 while bdos runs: page 0, the kernel
//   image, its B variable stack, the used-sector map and the shell's
//   file-name buffer. #code, #heap and #codelimit of bdos.b repeat BDOS7_*.
#define BDOS7_CODE 0x0280
#define BDOS7_CODELIMIT 0x3ad0
// The shell copies a whole command word and adds PRG.
#define FNAMETEMP_ADDR 0x3fd0
#define BDOS7_HEAP 0x4000
// Common area, bank 3, always in slot 3: 0xf800-0xffff (0xffff is the
//   start-up KIL). COM_BASE is the end of program memory (exclusive). The CPU
//   stack is the lowest part, so an overflow runs into the program's memory
//   and not into bdos's data.
#define COM_BASE 0xf800
#define COM_STACKTOP 0xf9ff
// Common code and its entries: page 0 and the kernel call them by address,
//   bdoscom.basm asserts each one. COM_CODE_END is exclusive.
#define COM_CODE 0xfe40
#define COM_CODE_END 0xffff
#define COM_CALL 0xfe40
#define COM_START 0xfe62
#define COM_RUN 0xfe6d
#define COM_EJECT 0xfe90
#define COM_FATAL 0xfebf
// BDOS.SYS as the boot loader leaves it at INST_CODE: installer and common
//   code in INST_LEN bytes, then page 0 and the kernel.
#define INST_CODE 0x0f00
#define INST_LEN 0x0300
// Memory bus chip: MAP_LOW is the port of slots 0 and 1, MAP_HIGH of slots 2
//   and 3; a value is one bank number per nibble, 0xf keeps the slot.
#define MAP_LOW 0x06
#define MAP_HIGH 0x04
// Default mapping: bank 0 (programs) or bank 7 (bdos) in slot 0.
#define MAP_LOW_BCOS 0x01
#define MAP_LOW_BDOS 0x71
#define MAP_HIGH_DEFAULT 0x23
// Bank 7 into the first slot of the port, the second one as it is.
#define MAP_BANK7_KEEP 0x7f

// The ROM version rule of the installer and the shell. Keep the version in
//   their messages in sync with this word.
#define BCOS_VERSION_SLOT 0x0074
#define BCOS_MIN_VERSION 0x0103

// Common data, from COM_DATA to COM_CODE: the bdio variables, the command
//   line, the sector and file buffers and the pending command.
#define COM_DATA 0xfa00
#define BDIO_VAR_LASTERROR 0xfa00
#define BDIO_VAR_ACTIVEDRV 0xfa01
// word: linear catalog sector read last (bdio_fcat_readsect)
#define BDIO_VAR_FCAT_SCANSECT 0xfa02
#define BDIO_VAR_FCAT_FREEENTRY 0xfa04
// word: next linear sector that a write takes
#define BDIO_VAR_FCAT_FREESECT 0xfa05
// pending write-stop code of the write handle (reset to 0 when a write
//   handle is opened): BDIO_FILE_DISC_FULL once a write hit
//   BDIO_VAR_FCAT_GAPEND, BDIO_FILE_WRITEERR once a sector write failed;
//   the first stop wins and fclose returns it
#define BDIO_VAR_DISCFULL 0xfa07
#define BDIO_VAR_FCAT_PLASTFOUND 0xfa08
// word: the write handle never writes at or past this linear sector
//   (gap end; disc end after fcat_read)
#define BDIO_VAR_FCAT_GAPEND 0xfa0a
// word: free sectors of the allocatable area (computed by fcat_read,
//   lowered by every written sector)
#define BDIO_VAR_FCAT_TOTALFREE 0xfa0c
// word: 0xfa10 is reserved and no longer written; the value is kept
#define BDIO_VAR_FCAT_NEWENTRYADDR 0xfa10
#define BDIO_VAR_PMEMBUF_LEN 0xfa12
#define BDIO_VAR_FDESCTAB_WRITE 0xfa14
#define BDIO_VAR_FDESCTAB_READ 0xfa24
// Fatal escape (metacall 0x14 while a program runs, com_fatal in
//   bc128/bdoscom.basm): the free tail after the read descriptor table (4 x
//   BDIO_FDESCRIPTOR_LEN from 0xfa24 = 0xfa24..0xfa4b), below
//   BDIO_CMDPROMPTADDR.
// word: CPU stack pointer (ss:si) at bdio_run's entry; 0 = no program runs
#define BDIO_VAR_FATAL_SP 0xfa4c
// word: bdos's sys_stackhead at bdio_run's entry
#define BDIO_VAR_FATAL_STACKHEAD 0xfa4e
// word: the original bcOS slot 0x14 (fatal) address, saved by the installer
#define BDIO_VAR_FATAL_ORIG 0xfa50
// bcOS os_metatab entry 0x14 (fatal): 0x000c + 2 * 0x14
#define BDIO_BCOS_FATALSLOT 0x0034
// file buffers: the write handle, then read handles 0x20-0x23
#define BDIO_FDESCBUF_ADDR 0xfb80

#define BDIO_CMDPROMPTADDR 0xfa52
// Both lines include the terminating NUL. Empty chain means read keys.
#define BDIO_CHAINADDR 0xfe00
#define BDIO_CMDPROMPTLEN 0x2d
#define BDIO_TMP_SECTBUF 0xfa80
#define BDIO_TAB_SCANSECTBUF 0xfb00
#define BDIO_SECTBUF_LEN 0x80

// Programs load here and own the memory up to COM_BASE.
#define BDIO_USERMEM 0x4000
#define BDIO_NULL 0x00

#define BDIO_READSECTOR 0x00
#define BDIO_WRITESECTOR 0x01
#define BDIO_SETDRIVE 0x02
#define BDIO_GETDRIVE 0x03
#define BDIO_FBINOPENR 0x10
#define BDIO_FBINOPENW 0x11
#define BDIO_FBINREAD 0x12
#define BDIO_FBINWRITE 0x13
#define BDIO_FCREATE 0x14
#define BDIO_FCLOSE 0x15
#define BDIO_FDELETE 0x16
#define BDIO_FSETATTR 0x17
#define BDIO_FBINBUFREAD 0x18
#define BDIO_FBINBUFWRITE 0x19
#define BDIO_RANDOM 0x1a
#define BDIO_CHAIN 0x1b
#define BDIO_RNG_PORT 0x05

#define BDIO_FBINBUFREAD_ERROR 0x00
#define BDIO_FBINBUFWRITE_ERROR 0x00

word bdio_getstart(word Pentry)
byte bdio_setstart(word Pentry, word sector)
byte bdio_printexecres(byte execres)
