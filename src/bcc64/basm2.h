// basm2.h - BASM2.PRG, pass 2 of the assembler of the BC64 toolchain (issue 119): NAME.BAI to NAME.O.
//
// A bdos program, built from the bdos libraries (src/bdos) and BOFW and BASMI (src/bcc64). It does not include RDR or PRE:
//   basm2 [d:]name      reads NAME.BAI from drive d (default: the active drive), writes the BOF v1 object NAME.O on the
//                       same drive and deletes NAME.BAI. The extension of the argument is ignored. No argument prints the
//                       usage. Nothing is printed on success.
// An error prints "NAME.EXT:line: error: text", stops at the first one and deletes the unfinished NAME.O (the .BAI stays,
// so the pass can be run again). The module name is the name of the file without the extension.
//
// The object is the one "bc81asmc --obj" writes for the same source (src/bc81asmc/bc81asmc_obj.py, decision A14), in one
// read of the .BAI:
//   - a name gets its class at first sight: .global (GLOBL at the label, ABS at the .def), .extern (EXTRN at the first
//     use), a .def that is not .global (a local constant, patched in place), else a local label (numbered 0, 1, 2 ... in
//     order of first appearance, reference or definition). Every use of a .global or .extern name is an EXTRN symbol,
//     numbered in order of first use (one EXTRN record per name);
//   - the records of a statement: the section (SECTSTAT at .sect, or the section named after the module at the first
//     label or bytes; SECTABS at the .org address in an .org file, also before END when nothing else wrote it), GLOBL or
//     LABEL, ABS, the EXTRNs in reference order, then the bytes as one BOFW unit with their fixes (NEED records are
//     written where the .BAI has them);
//   - the bytes of a form come from the table of basm2_form: 10 characters per form id (bc8183_isa.FORMS order, then
//     .mv), one per nibble: 0-9 A-F a fixed nibble; a-h a nibble of an operand value (operand (c - 'a') & 1, shifted
//     right by ((c - 'a') >> 1) * 4); t operand 0 with bit 3 set; or one per reference placeholder: j LO8 (1 byte),
//     k REL7 (1), m REL15 (2), n ABS16 (2), q the first byte of a HILO (src/tests/test_basm2_forms.py checks it).
//     ABS16 and REL15 placeholders hold the target (k, or 0x8000 | n), the others 00;
//   - the errors the oracle reports for a valid pass-1 source: duplicate label / symbol / section, .global or .extern
//     after the first use, both on one name, a defined .extern, a .def used before it, .sect in an .org file, a relative
//     jump to a constant outside an .org file or too far, and at the end the first (lowest line) of an undefined label
//     (at its first reference) and a .global that is never defined.
//
// Name table (BASM2_NAMES, BASM2_NAMESLEN bytes): entries "length, characters, NUL, BASM2_E_LEN bytes of fields", a
// length of 0 ends it. An entry takes 17 + the length of the name bytes, so the table holds 153 names of 8 characters
// (3,840 bytes; src/bc/runtime.basm has 50 names, 481 characters). A full table is the error "too many names".
//
// Memory (G2): the code is at 0x6000 and must end below #heap 0xe000 (the build asserts it), the PRG is at most 32,640
// bytes. Everything the program owns at run time is above that, up to the CPU stack that grows down from 0xfffe:
//   BASM2_BOFW    0xe000  BOFW context (BOFW_CTX_LEN)
//   BASM2_BAI     0xe700  the .BAI reader context (BAI_CTX_LEN)
//   BASM2_STATE   0xe820  the state of the pass (BASM2_MAIN ... BASM2_FAILED), zeroed at the start
//   BASM2_NAME    0xe900  catalog name of the .BAI; BASM2_OUT the .O name; BASM2_MOD the module name (NUL-terminated);
//                 BASM2_FILE the source file of the current records (from the last FILE record)
//   BASM2_TMP     0xe940  256 bytes for a name read from a record
//   BASM2_UNIT    0xea40  the bytes of the statement (at most 255)
//   BASM2_FIX     0xeb40  its fixes, 4 bytes each (kind, offset, name or target word), at most 64
//   BASM2_NAMES   0xec40  the name table, BASM2_NAMESLEN bytes (up to 0xfb40; the CPU stack has the 1.2 KB above)

#define BASM2_OK 0x00
#define BASM2_ERR 0x03

#define BASM2_BOFW 0xe000
#define BASM2_BAI 0xe700
#define BASM2_STATE 0xe820
#define BASM2_STATELEN 0x0040
#define BASM2_MAIN 0xe820
#define BASM2_ORG 0xe830
#define BASM2_INSEC 0xe831
#define BASM2_FAILED 0xe832
#define BASM2_LEN 0xe833
#define BASM2_NFIX 0xe834
#define BASM2_ADDR 0xe836
#define BASM2_SIZE 0xe838
#define BASM2_NLOCAL 0xe83a
#define BASM2_LINE 0xe83c
#define BASM2_CUR 0xe83e
#define BASM2_OPV 0xe840
#define BASM2_NAME 0xe900
#define BASM2_OUT 0xe910
#define BASM2_MOD 0xe920
#define BASM2_FILE 0xe930
#define BASM2_TMP 0xe940
#define BASM2_UNIT 0xea40
#define BASM2_FIX 0xeb40
#define BASM2_NAMES 0xec40
#define BASM2_NAMESLEN 0x0f00

// the fields of a name table entry (after its NUL), offsets
#define BASM2_E_FLAGS 0
#define BASM2_E_DECL 1
#define BASM2_E_DEF 3
#define BASM2_E_REF 5
#define BASM2_E_SEEN 7
#define BASM2_E_VALUE 9
#define BASM2_E_NUM 11
#define BASM2_E_SECT 13
#define BASM2_E_LEN 15

// the flags of a name
#define BASM2_N_GLOBAL 0x01
#define BASM2_N_EXTERN 0x02
#define BASM2_N_DEF 0x04
#define BASM2_N_LABEL 0x08
#define BASM2_N_REF 0x10
#define BASM2_N_SYM 0x20
#define BASM2_N_LOCAL 0x40
#define BASM2_N_SECT 0x80

byte basm2_usage()
byte basm2_fail(word line, word Ptext, word Pname, word n)
word basm2_look(word Pkey, word Ptable)
word basm2_name(word Pname)
byte basm2_seen(word F, word line)
word basm2_local(word F)
byte basm2_ref(byte kind, word Pname)
byte basm2_form(byte index, word Pname)
byte basm2_db(word P, byte nops)
byte basm2_patch(byte kind, byte off, word value)
byte basm2_refs(word line)
byte basm2_decl(word line, byte kind, word Pname)
byte basm2_def(word line, word Pname)
byte basm2_label(word line, word Plab)
byte basm2_stmt(word Pbai)
byte basm2_finish()
byte basm2_pass(byte drive)
