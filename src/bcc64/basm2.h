// basm2.h - BASM2.PRG, pass 2 of the assembler of the BC64 toolchain (issue
// 119): NAME.BAI to NAME.O.
//
// A bdos program, built from the bdos libraries (src/bdos) and BOFW and BASMI
// (src/bcc64). It does not include RDR or PRE:
//   basm2 [d:]name      reads NAME.BAI from drive d (default: the active
//   drive), writes the BOF v1 object NAME.O on the
//                       same drive and deletes NAME.BAI. The extension of the
//                       argument is ignored. No argument prints the
//                       usage. Nothing is printed on success.
// An error prints "NAME.EXT:line: error: text", stops at the first one and
// deletes the unfinished NAME.O (the .BAI stays,
// so the pass can be run again). The module name is the name of the file
// without the extension.
//
// The object is the one "bc81asmc --obj" writes for the same source
// (src/bc81asmc/bc81asmc_obj.py, decision A14, #188),
// in two reads of the .BAI. Read 1 (the layout) sizes every statement with the
// encoder of read 2 (the bytes are
// thrown away) and classifies the names from the whole source, so .global,
// .extern and .def may come in any order:
//   - a name is .global (GLOBL at the label, ABS at the .def), .extern, a .def
//   that is not .global (a local constant,
//     patched in place) or else a local label. Read 1 keeps the address,
//     section number (0 before the first .sect,
//     then 1, 2 ...) and definition order (the chain of BASM2_E_NEXT) of each
//     label, and in BASM2_E_NUM where it is
//     referenced from: 0 nowhere, the section + 1 when every reference is a
//     relative jump (jmr, jrx, clr) from that
//     section, else 0xffff;
//   - at the end of read 1: the errors of the whole source, then, outside an
//   .org file, a local label that is
//     referenced other than by a relative jump from its own section "needs" a
//     LABEL: these are numbered 0, 1, 2 ...
//     in definition order (BASM2_E_NUM, flag BASM2_N_NEED);
//   - read 2 writes the records. A reference to a local label is filled in
//   place when its value is final: in an .org
//     file (one absolute section) and for a relative jump to a label of the
//     same section, out of range is an error;
//     every other reference to a local label is a fix to its LABEL number.
//     Every use of a .global or .extern name is
//     an EXTRN symbol, numbered in order of first use (one EXTRN record per
//     name);
//   - the records of a statement: the section (SECTSTAT at .sect, or the
//   section named after the module at the first
//     label or bytes; SECTABS at the .org address in an .org file, also before
//     END when nothing else wrote it), GLOBL or
//     LABEL, ABS, the EXTRNs in reference order, then the bytes as one BOFW
//     unit with their fixes (NEED records are
//     written where the .BAI has them);
//   - the promoted bc8186 forms (form ids from BAI_FORMS up to 0x7f, #300)
//     come from the generated table basm2_ptab (basm2tab.b, written by
//     src/basmtab.py): 14 characters an entry, the form id as 2 hex digits,
//     then the layout in the notation below (12 characters). A literal holds
//     at most 254 characters, so basm2_ptab(part) gives the table in parts 0,
//     1, ... and an empty string after the last one. An id that is in neither
//     table is the error "bad intermediate file: unknown form id". The
//     kind BAI_D_MV is
//     "mov pp, :label" (the entry at BAI_FORMS, a REF operand) or
//     "mov pp, 0xHHHH" (a
//     VALUE operand: the entry after it, "1chf1adb", two mov.imm8 as one
//     4-byte unit, no fix);
//   - the bytes of a form come from the table of basm2_form: 10 characters per
//   form id (bc818x_isa.FORMS order, then
//     mov pp, :label), one per nibble: 0-9 A-F a fixed nibble; a-h a nibble
//     of an operand
//     value (operand (c - 'a') & 1, shifted
//     right by ((c - 'a') >> 1) * 4); t operand 0 with bit 3 set; or one per
//     reference placeholder: j LO8 (1 byte),
//     k REL7 (1), m REL15 (2), n ABS16 (2), q the first byte of a HILO
//     (src/tests/test_basm2_forms.py checks it).
//     ABS16 and REL15 placeholders hold the target (k, or 0x8000 | n), the
//     others 00;
//   - the errors the oracle reports for a valid pass-1 source: in read 1 a
//   duplicate label / symbol / section, both
//     .global and .extern on one name, .sect in an .org file, and at its end
//     the first (lowest line) of an undefined
//     label (at its first reference), a .global that is never defined and a
//     defined .extern; in read 2 a relative jump
//     to a constant outside an .org file or a relative jump out of range;
//   - .assert (BAI_D_ASSERT, #198) emits no bytes and makes no reference (the
//   object is the same without it; a label
//     on its line is a label-only line). Read 2 checks it at its statement,
//     operands left then right: a .def (local or
//     .global) is its value; an .extern, or a label outside an .org file, is
//     relocatable: the first one prints
//     "NAME.EXT:line: warning: .assert not checked with --obj: ':x' is
//     relocatable" and the assert is skipped; a label
//     in an .org file is its address (forward labels too, read 1 laid them
//     out); any other name is the error
//     "undefined label ':x'". Then the unsigned 16-bit compare; false is the
//     error
//     "assertion failed: left op right (0xLLLL op 0xRRRR)".
//
// Name table (BASM2_NAMES, BASM2_NAMESLEN bytes): entries "length, characters,
// NUL, BASM2_E_LEN bytes of fields", a
// length of 0 ends it. An entry takes 19 + the length of the name bytes, so the
// table holds 142 names of 8 characters
// (3,840 bytes; src/bc/runtime.basm has 50 names, 481 characters). A full table
// is the error "too many names".
//
// Memory (G2): the code is at 0x4000 and must end below #heap 0xc000 (the build
// asserts it), the PRG is at most 32,640
// bytes. Everything the program owns at run time is above that:
//   BASM2_BOFW    0xc000  BOFW context (BOFW_CTX_LEN)
//   BASM2_BAI     0xc700  the .BAI reader context (BAI_CTX_LEN)
//   BASM2_STATE   0xc820  the state of the pass (BASM2_MAIN ... BASM2_LAST),
//   zeroed at the start; BASM2_READ is 0 in
//                 read 1 and 1 in read 2
//   BASM2_NAME    0xc900  catalog name of the .BAI; BASM2_OUT the .O name;
//   BASM2_MOD the module name (NUL-terminated);
//                 BASM2_FILE the source file of the current records (from the
//                 last FILE record)
//   BASM2_TMP     0xc940  256 bytes for a name read from a record
//   BASM2_UNIT    0xca40  the bytes of the statement (at most 255)
//   BASM2_FIX     0xcb40  its fixes, 4 bytes each (kind, offset, name or target
//   word), at most 64
//   BASM2_NAMES   0xcc40  the name table, BASM2_NAMESLEN bytes (up to
//   0xdb40)
// Program memory ends at 0xf800 (COM_BASE, bdioh.h); the CPU stack is in the
// common area above it.

#define BASM2_OK 0x00
#define BASM2_ERR 0x03

#define BASM2_BOFW 0xc000
#define BASM2_BAI 0xc700
#define BASM2_STATE 0xc820
#define BASM2_STATELEN 0x0040
#define BASM2_MAIN 0xc820
#define BASM2_ORG 0xc830
#define BASM2_INSEC 0xc831
#define BASM2_FAILED 0xc832
#define BASM2_LEN 0xc833
#define BASM2_NFIX 0xc834
#define BASM2_ADDR 0xc836
#define BASM2_SIZE 0xc838
#define BASM2_NLOCAL 0xc83a
#define BASM2_LINE 0xc83c
#define BASM2_CUR 0xc83e
#define BASM2_OPV 0xc840
#define BASM2_READ 0xc844
#define BASM2_SECNO 0xc846
#define BASM2_FIRST 0xc848
#define BASM2_LAST 0xc84a
#define BASM2_NAME 0xc900
#define BASM2_OUT 0xc910
#define BASM2_MOD 0xc920
#define BASM2_FILE 0xc930
#define BASM2_TMP 0xc940
#define BASM2_UNIT 0xca40
#define BASM2_FIX 0xcb40
#define BASM2_NAMES 0xcc40
#define BASM2_NAMESLEN 0x0f00

// the fields of a name table entry (after its NUL), offsets
#define BASM2_E_FLAGS 0
#define BASM2_E_DECL 1
#define BASM2_E_DEF 3
#define BASM2_E_REF 5
#define BASM2_E_VALUE 7
#define BASM2_E_NUM 9
#define BASM2_E_SECT 11
#define BASM2_E_LSECT 13
#define BASM2_E_NEXT 15
#define BASM2_E_LEN 17

// the flags of a name
#define BASM2_N_GLOBAL 0x01
#define BASM2_N_EXTERN 0x02
#define BASM2_N_DEF 0x04
#define BASM2_N_LABEL 0x08
#define BASM2_N_REF 0x10
#define BASM2_N_SYM 0x20
#define BASM2_N_NEED 0x40
#define BASM2_N_SECT 0x80

byte basm2_usage()
byte basm2_say(word line, word Pkind, word Ptext, word Pname, word n)
byte basm2_fail(word line, word Ptext, word Pname, word n)
word basm2_look(word Pkey, word Ptable)
word basm2_name(word Pname)
byte basm2_ref(byte kind, word Pname)
byte basm2_form(byte index, word Pname)
byte basm2_db(word P, byte nops)
byte basm2_patch(byte kind, byte off, word value)
byte basm2_refs(word line)
byte basm2_decl(word line, byte kind, word Pname)
byte basm2_def(word line, word Pname)
byte basm2_label(word line, word Plab)
byte basm2_assert(word line, word P)
byte basm2_stmt(word Pbai)
byte basm2_finish()
byte basm2_read()
byte basm2_pass(byte drive)
