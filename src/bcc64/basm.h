// basm.h - BASM.PRG, pass 1 of the assembler of the BC64 toolchain (issue 119):
// NAME.BAS to NAME.BAI.
//
// A bdos program, built from the bdos libraries (src/bdos) and RDR, PRE and
// BASMI (src/bcc64):
//   basm [d:]name       reads NAME.BAS from drive d (default: the active
//   drive), writes NAME.BAI on the same drive.
// The extension of the argument is ignored. No argument prints the usage.
// Nothing is printed on success.
// An error prints "NAME.EXT:line: error: text", stops at the first one and
// deletes the unfinished NAME.BAI.
// Pass 2 (basm2) turns NAME.BAI into NAME.O. The format of the .BAI is in
// basmi.h.
//
// Each line of the main file or of a part (an included NAME.BAS, pasted as if
// written in place, A17): the ; comment is cut (not inside '...'), a blank
// line is skipped, then an optional
// "label:", a mnemonic or directive and its operands. The operands are parsed
// into typed slots (BASM_OPS) and the
// (mnemonic, operand shapes) pair is looked up in the form table of basm_match,
// which gives the form id of
// bc8183_isa.FORMS or the directive kind of the STMT record. A line of an
// included file that is not a part (a B header), or of a part included from
// a header, may only be
// blank, a // comment or a byte / word prototype; it is skipped. .assert is a
// BAI_D_ASSERT statement
// (left, right, operator index, text; pass 2 evaluates it).
// #link gives a NEED record and #code / #heap / #codelimit of the main file
// or a part an
// ADDR record (in a header it is an error).
//
// Form table (basm_match): entries of 4 characters, grouped by mnemonic ('A' +
// its position in the list of
// basm_line): the mnemonic, '0' + the index (the form id of bc8183_isa.FORMS,
// or 67..73 for the directives .org .db
// .mv .def .global .extern .sect, kinds 0x80..0x86), then one shape code per
// operand, padded with blanks. A second
// string gives '0' + the first entry of each mnemonic. The shape codes:
//   R register  A register a  B number < 0x100  W number  N #number < 0x10  H
//   #register  O #register a, ci or di
//   M #csci/#dsdi/#sssi  P csci/dsdi  Q the pair implied by the first
//   (csci<->dsdi)  C csci/dsdi/sssi  Y a pair  J a register of a pair (cs ci ds
//   di ss si)
//   T condition  L :label  D a name  V a .db item (number < 0x100, 'string',
//   :label, hi(:label), lo(:label))
// An operand slot (BASM_OPLEN bytes): class, identifier flag, value (word),
// text (word), text length. The classes are
// shape codes where they can (A register a, R another register, P csci/dsdi, C
// sssi, Y af, T condition,
// B number < 0x100, W a bigger number, L :label, O/H #register, M #pair, N
// #number), plus n another name, h hi(),
// l lo(), S string, X a bad # form. A code fits its own class and the classes
// in the list of basm_fits (W fits B, ...);
// basm_fits turns a name that fits D into class D. The class gives the BAI_O_
// type.
// A register is its number, a pair (csci dsdi sssi af) is (high << 4) | low, a
// condition its code.
//
// Memory (G2): the code is at 0x6000 and must end below #heap 0xe000 (the build
// asserts it), the PRG is at most 32,640
// bytes. The software stack of B grows up from the end of the code, so the data
// starts at 0xe400, above room for it.
// Everything the program owns at run time is there, up to the CPU stack that
// grows down from 0xfffe:
//   BASM_PRE    0xe400  PRE context (PRE_CTX_LEN, its RDR context is the first
//   part)
//   BASM_TABLE  0xe700  the PRE define table, BASM_TABLELEN bytes (4,352:
//   bdioh.h alone takes 3,545)
//   BASM_BAI    0xf800  the .BAI writer context (BAI_CTX_LEN)
//   BASM_NAME   0xf920  catalog name of the source; BASM_OUT the .BAI name;
//   BASM_FILE the file of the last record
//   BASM_STATE  0xf950  1 after the first statement that is not a .def (no .org
//   after it)
//   BASM_MSG    0xf960  a diagnostic being built
//   BASM_KEY    0xfa00  shape code and class being looked up
//   BASM_CUR    0xfa10  the operand being parsed
//   BASM_OPS    0xfa20  the operand slots, BASM_MAXOPS of BASM_OPLEN bytes, up
//   to 0xfc00
// That leaves 1,022 bytes (0xfc00-0xfffe) for the CPU stack, which holds only
// return addresses and temporaries
// (assembling bdioa and bdosha uses 88 bytes of it).

#define BASM_OK 0x00
#define BASM_ERR 0x03

#define BASM_PRE 0xe400
#define BASM_TABLE 0xe700
#define BASM_TABLELEN 0x1100
#define BASM_BAI 0xf800
#define BASM_NAME 0xf920
#define BASM_OUT 0xf930
#define BASM_FILE 0xf940
#define BASM_STATE 0xf950
#define BASM_MSG 0xf960
#define BASM_KEY 0xfa00
#define BASM_CUR 0xfa10
#define BASM_OPS 0xfa20
#define BASM_OPLEN 8
#define BASM_MAXOPS 60

#define BASM_MN_DB 27
#define BASM_MN_ASSERT 33

byte basm_usage()
byte basm_sync(word Ppre)
byte basm_error(word Ppre, word Ptext)
byte basm_say(word Ppre, word Ptext, word Pword, word len)
word basm_scan(word Plist, word Pword)
word basm_find(word Plist, word Pword, word len)
word basm_identend(word P)
word basm_operand(word P)
byte basm_operands(word P)
byte basm_assert(word P)
byte basm_fits(word Pcode, word Pop)
byte basm_match(byte mn, byte nops)
byte basm_strip(word P)
byte basm_header(word Ppre, word P)
byte basm_inhdr(word Ppre)
byte basm_line(word Ppre)
byte basm_pass(byte drive)
