// bofw.h - BOFW, the shared BOF v1 object writer of the BC64 toolchain in
// src/bcc64 (BASM, BCC, BLINK; issue 118). The bdos libraries come from
// src/bdos.
//
// Flat build (bc): include after std.b and bdosh.b (they bring stdio.b and the
// bdio wrappers):
//   #include std.b
//   #include bdosh.b
//   #include bofw.b
// Object build (bc --obj): #include X.b reads X.h and links X.o; bofw.b itself
// names the libraries it needs.
// BOFW writes one BOF v1 module (design decision G15, host reference src/bof.py
// BofWriter) through one buffered
// write handle. Every call writes one record kind and the bytes are identical
// to BofWriter driven by the same calls.
//
// State: only the context block of BOFW_CTX_LEN bytes that the caller provides
// (fixed memory or malloc).
// The module has no globals and uses no fixed address.
//
// Names are NUL-terminated strings (1 to 255 characters, less the other fields
// of the record). Every call
// returns BOFW_OK or BOFW_ERR (printed once, then every call returns BOFW_ERR
// and writes nothing; bofw_end still
// closes the file). bofw_extrn returns the symbol number, or BOFW_NONE after an
// error.
//
// Calls:
//   bofw_open(Pctx, drive, Pcatname, Pmodule)  zeroes the context, creates the
//   file Pcatname (11 characters, as
//                                              bdio_fnormalize gives them) on
//                                              drive with fcreate + fbinopenw
//                                              (buffered), and writes the b0
//                                              header with the module name.
//   bofw_extrn(Pctx, Pname)                    ee record, every call (no name
//   table, the caller dedupes names);
//                                              returns the symbol number 0, 1,
//                                              2 ... in call order.
//   bofw_need(Pctx, Pmodule)                   de record.
//   bofw_addr(Pctx, kind, value)               ad record, kind BOFW_ADDR_CODE /
//   HEAP / CODELIMIT / STACK / OVERLAY.
//   bofw_sectstat(Pctx, Pname)                 55 record.
//   bofw_sectabs(Pctx, address, Pname)         5a record.
//   bofw_globl(Pctx, Pname)                    91 record.
//   bofw_label(Pctx, n)                        1a record, n below 0x8000.
//   bofw_abs(Pctx, value, Pname)               ab record.
//   bofw_code(Pctx, Pdata, len, Pfixes, nfix)  a unit of 1..255 bytes (len 0
//   does nothing; longer is an error)
//                                              with nfix fix entries of 4 bytes
//                                              at Pfixes: kind (BOFW_F_*),
//                                              offset
//                                              in the unit, 16-bit target
//                                              (word, used by the f8..fb kinds
//                                              only).
//   bofw_end(Pctx)                             flushes, writes ed 00, closes
//   the file.
//   bofw_flush(Pctx)                           writes the open CODE record and
//   its fix records (for tools that
//                                              want it; every record call does
//                                              it as the rules say).
//
// Writing rules (G15 + A14): every non-CODE record first flushes the open CODE
// record; a unit that doesn't fit in
// the open record (255 bytes) flushes it first and is never split; a flush
// writes the c0 record and then the fix
// records in tag order f1 f2 f8 f9 fa fb, offsets ascending, empty lists left
// out. A list over 255 bytes continues
// in another record with the same tag (255 offsets per f1/f2 record, 85 entries
// per f8..fb record). One open
// record holds at most BOFW_MAXFIX fixes (more is an error).
//
// Output: the file on the disc is whole sectors, so it ends with zero padding
// after ed 00.
// A short write (disc full) is an error. Diagnostics are "NAME.EXT:0: error:
// text" for the output file.
//
// Drives: before each bdio call BOFW selects the output drive silently and
// restores the drive that was active on
// entry. It never re-reads the catalog while the handle is open.

#define BOFW_OK 0x00
#define BOFW_ERR 0x03
#define BOFW_NONE 0xffff

#define BOFW_VERSION 0x02
#define BOFW_MAXREC 255
#define BOFW_MAXFIX 320
#define BOFW_MAXLABEL 0x7fff

#define BOFW_T_HEADER 0xb0
#define BOFW_T_EXTRN 0xee
#define BOFW_T_NEED 0xde
#define BOFW_T_ADDR 0xad
#define BOFW_T_SECTSTAT 0x55
#define BOFW_T_SECTABS 0x5a
#define BOFW_T_GLOBL 0x91
#define BOFW_T_CODE 0xc0
#define BOFW_T_LABEL 0x1a
#define BOFW_T_ABS 0xab
#define BOFW_T_END 0xed

#define BOFW_F_ABS16 0xf1
#define BOFW_F_REL15 0xf2
#define BOFW_F_HI8 0xf8
#define BOFW_F_LO8 0xf9
#define BOFW_F_REL7 0xfa
#define BOFW_F_HILO 0xfb

#define BOFW_ADDR_CODE 0x00
#define BOFW_ADDR_HEAP 0x01
#define BOFW_ADDR_CODELIMIT 0x02
#define BOFW_ADDR_STACK 0x03
#define BOFW_ADDR_OVERLAY 0x04

#define BOFW_C_HANDLE 0
#define BOFW_C_DRIVE 1
#define BOFW_C_ERR 2
#define BOFW_C_OPEN 3
#define BOFW_C_CODELEN 4
#define BOFW_C_NFIX 5
#define BOFW_C_NSYM 7
#define BOFW_C_NAME 9
#define BOFW_C_TMP 21
#define BOFW_C_CODE 32
#define BOFW_C_FIXES 288
#define BOFW_FIX_LEN 4
#define BOFW_CTX_LEN 1568

word bofw_fixaddr(word Pctx, word index)
byte bofw_fixspan(byte kind)
byte bofw_fixgt(word Pent, byte kind, byte offset, word target)
byte bofw_putname(word Pcatname)
byte bofw_fail(word Pctx, word Ptext)
byte bofw_write(word Pctx, word Pdata, word len)
byte bofw_rec(word Pctx, byte tag, byte plen, word Pname)
byte bofw_flush(word Pctx)
byte bofw_begin(word Pctx)
byte bofw_open(word Pctx, byte drive, word Pcatname, word Pmodule)
word bofw_extrn(word Pctx, word Pname)
byte bofw_need(word Pctx, word Pmodule)
byte bofw_addr(word Pctx, byte kind, word value)
byte bofw_sectstat(word Pctx, word Pname)
byte bofw_sectabs(word Pctx, word address, word Pname)
byte bofw_globl(word Pctx, word Pname)
byte bofw_label(word Pctx, word n)
byte bofw_abs(word Pctx, word value, word Pname)
byte bofw_code(word Pctx, word Pdata, word len, word Pfixes, word nfix)
byte bofw_end(word Pctx)
