// layout.h - the memory layout of bdos on the bc128 (#306): every address and
//   limit of the 128 build, once.
// src/bdos128.py applies it to the staged copies of the bdos sources:
//   BDIO_*  replaces the #define of the same name in bdioh.h. Every address
//           of bdioh.h from 0x0d80 to 0x5fff needs an entry here; a missing
//           or a stale entry fails the build.
//   BDOS7_CODE, BDOS7_HEAP, BDOS7_CODELIMIT and FNAMETEMP_ADDR replace #code,
//           #heap, #codelimit and the name buffer address of bdos.b.
//   Every name that is not a BDIO_ one is also added to the staged bdioh.h,
//           with the lengths the builder derives (COM_DATALEN, COM_CODELEN,
//           BDOS7_SRC).
//
// Bank 7, slot 0 while bdos runs: page 0, the kernel image, its B variable
//   stack, the used-sector map and the shell's file-name buffer.
#define BDOS7_CODE 0x0280
#define BDOS7_CODELIMIT 0x3ad0
#define BDIO_USEDMAP_ADDR 0x3ed0
// The shell copies a whole command word and adds PRG.
#define FNAMETEMP_ADDR 0x3fd0
#define BDOS7_HEAP 0x4000
//
// Common area, bank 3, always in slot 3: 0xf800-0xffff (0xffff is the
//   start-up KIL). The CPU stack is the lowest part, so an overflow runs into
//   the program's memory and not into bdos's data.
#define COM_BASE 0xf800
#define COM_STACKTOP 0xf9ff
//
// Common data: the legacy block 0x0d80-0x0eff moved as one piece, then the
//   file buffers (the write handle, then read handles 0x20-0x23) and the
//   pending command. It ends at COM_CODE.
#define COM_DATA 0xfa00
#define BDIO_VAR_LASTERROR 0xfa00
#define BDIO_VAR_ACTIVEDRV 0xfa01
#define BDIO_VAR_FCAT_SCAN_TRACK 0xfa02
#define BDIO_VAR_FCAT_SCAN_SECT 0xfa03
#define BDIO_VAR_FCAT_FREEENTRY 0xfa04
#define BDIO_VAR_FCAT_FREETRACK 0xfa05
#define BDIO_VAR_FCAT_FREESECT 0xfa06
#define BDIO_VAR_DISCFULL 0xfa07
#define BDIO_VAR_FCAT_PLASTFOUND 0xfa08
#define BDIO_VAR_FCAT_GAPEND 0xfa0a
#define BDIO_VAR_FCAT_TOTALFREE 0xfa0c
#define BDIO_VAR_FCAT_NEWENTRYADDR 0xfa10
#define BDIO_VAR_PMEMBUF_LEN 0xfa12
#define BDIO_VAR_FDESCTAB_WRITE 0xfa14
#define BDIO_VAR_FDESCTAB_READ 0xfa24
#define BDIO_VAR_FATAL_SP 0xfa4c
#define BDIO_VAR_FATAL_STACKHEAD 0xfa4e
#define BDIO_VAR_FATAL_ORIG 0xfa50
#define BDIO_CMDPROMPTADDR 0xfa52
#define BDIO_TMP_SECTBUF 0xfa80
#define BDIO_TAB_SCANSECTBUF 0xfb00
#define BDIO_FDESCBUF_ADDR 0xfb80
#define BDIO_CHAINADDR 0xfe00
//
// Common code and its entries. Page 0 and the kernel call the entries by
//   address; bdoscom.basm asserts each one. COM_CODE_END is exclusive.
#define COM_CODE 0xfe40
#define COM_CODE_END 0xffff
#define COM_CALL 0xfe40
#define COM_START 0xfe62
#define COM_RUN 0xfe6d
#define COM_EJECT 0xfe90
#define COM_FATAL 0xfebf
//
// BDOS.SYS as the boot loader leaves it at INST_CODE: installer and common
//   code in INST_LEN bytes, then page 0 and the kernel.
#define INST_CODE 0x0f00
#define INST_LEN 0x0300
// Slot 2, where the installer maps bank 7 to fill it.
#define INST_WINDOW 0x8000
//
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
