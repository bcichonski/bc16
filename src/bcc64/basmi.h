// basmi.h - BASMI, the .BAI intermediate file of BASM, shared by the two passes
// (issue 119). The bdos libraries come from src/bdos.
//
// Flat build (bc): include after std.b and bdosh.b (they bring stdio.b and the
// bdio wrappers):
//   #include std.b
//   #include bdosh.b
//   #include basmi.b
// Object build (bc --obj): #include X.b reads X.h and links X.o; basmi.b itself
// names the libraries it needs.
// Pass 1 (BASM.PRG) writes NAME.BAI, pass 2 (BASM2.PRG) reads it. This module
// holds the format and the helpers for both
// sides, so the passes never touch the bytes of a record themselves. It needs
// neither RDR nor PRE.
//
// State: only the context block of BAI_CTX_LEN bytes that the caller provides
// (one per open file). No globals, no fixed
// address. Diagnostics are "NAME.EXT:0: error: text" for the .BAI file; after
// an error every call returns BAI_ERR
// and writes nothing, and basmi_close still closes the handle.
//
// File format: a sequence of records "kind (1 byte), length (1 byte, 0..255),
// payload". The file is whole sectors, so
// zero padding follows the END record; the reader stops at END and a kind of 0
// is a bad file. Numbers are 16 bit,
// low byte first (as the CPU stores them). A name or string is "length byte,
// then the characters" (no NUL).
//   BAI_K_FILE   11 bytes: the catalog name (NAME    EXT) of the source file
//   the following records come from
//                (applies to every record up to the next FILE). The main file's
//                FILE record comes first.
//   BAI_K_NEED   a name: a #link module.
//   BAI_K_STMT   one statement: line number (word), label (name, length 0 = no
//   label), kind (byte), operand count
//                (byte), then the operands. kind below 0x80 is a form id (the
//                index into bc818x_isa.FORMS, the
//                BAI_F_* defines of the bc8183 forms, the generated
//                basmtab.b entries of the promoted bc8186 forms, ids from
//                BAI_FORMS up); 0x80 and up is a directive (BAI_D_*);
//                BAI_D_NONE is a line with a label only. BAI_D_MV is
//                mov pp, :label (pair, REF) and mov pp, 0xHHHH (pair, VALUE).
//                An operand is a type byte (BAI_O_*) and then a word
//                (BAI_O_VALUE: a number, a register number,
//                a pair, a condition) or a name (BAI_O_REF the :name reference,
//                BAI_O_HI hi(:name), BAI_O_LO
//                lo(:name), BAI_O_NAME a bare name of .global / .extern / .sect
//                / .def, BAI_O_STR a quoted string).
//                BAI_D_ASSERT has 4 operands: left and right (BAI_O_REF name or
//                BAI_O_VALUE), the operator index
//                (BAI_O_VALUE: = 0, != 1, < 2, <= 3, > 4, >= 5) and the text
//                'left op right' (BAI_O_STR).
//   BAI_K_END    empty: the end of the statements.
//   BAI_K_ADDR   3 bytes: a #code / #heap / #codelimit of the main file: the
//   kind (byte, 0 code, 1 heap, 2 codelimit,
//                the BOF ADDR kinds) and the address (word); pass 2 writes it
//                as an ad record at that position.
//
// Writer:  basmi_wopen(Pctx, drive, Pcatname)       creates the file (an older
// file of that name is deleted first)
//          basmi_wfile(Pctx, Pcatname)              a FILE record
//          basmi_wneed(Pctx, Pname)                 a NEED record (Pname
//          NUL-terminated)
//          basmi_wstmt(Pctx, lineno, Plabel, kind)  starts a STMT record
//          (Plabel 0 = none); then the operands:
//          basmi_wopval(Pctx, value) / basmi_wopstr(Pctx, type, Pstr); then
//          basmi_wend(Pctx)                         writes the record that was
//          started (any kind)
//          basmi_wbegin(Pctx, kind) + basmi_w8 / basmi_w16 / basmi_wstr start
//          and fill any record by hand
//          basmi_wfinish(Pctx)                      the END record and
//          basmi_close
// Reader:  basmi_ropen(Pctx, drive, Pcatname)       opens the file (error "file
// not found", printed)
//          basmi_rnext(Pctx)                        the kind of the next
//          record, 0 after an error (printed)
//          basmi_r8 / basmi_r16 / basmi_rstr(Pctx, Pdest) / basmi_rbytes(Pctx,
//          Pdest, n) read the payload in order;
//          basmi_rleft(Pctx) is what is left of it (a read past the end gives 0
//          and copies nothing)
// Both:    basmi_close(Pctx) closes the handle; basmi_delete(drive, Pcatname)
// removes a file (the unfinished output of
//          a failed pass, or the .BAI after a good pass 2).

#define BAI_OK 0x00
#define BAI_ERR 0x03

#define BAI_K_FILE 1
#define BAI_K_NEED 2
#define BAI_K_STMT 3
#define BAI_K_END 4
#define BAI_K_ADDR 5

#define BAI_O_VALUE 1
#define BAI_O_REF 2
#define BAI_O_HI 3
#define BAI_O_LO 4
#define BAI_O_NAME 5
#define BAI_O_STR 6

#define BAI_D_ORG 0x80
#define BAI_D_DB 0x81
#define BAI_D_MV 0x82
#define BAI_D_DEF 0x83
#define BAI_D_GLOBAL 0x84
#define BAI_D_EXTERN 0x85
#define BAI_D_SECT 0x86
#define BAI_D_ASSERT 0x87
#define BAI_D_NONE 0xff

#define BAI_FORMS 67
#define BAI_MAXPAY 255
#define BAI_MAXKIND 5

#define BAI_C_HANDLE 0
#define BAI_C_DRIVE 1
#define BAI_C_ERR 2
#define BAI_C_OPEN 3
#define BAI_C_POS 4
#define BAI_C_NOPS 5
#define BAI_C_NAME 6
#define BAI_C_KIND 18
#define BAI_C_LEN 19
#define BAI_C_PAY 20
#define BAI_CTX_LEN 276

// form ids: the index of the form in bc818x_isa.FORMS (checked by
// src/tests/test_basmi_forms.py)
#define BAI_F_NOP 0
#define BAI_F_MOV_IMM8 1
#define BAI_F_MOV_REG 2
#define BAI_F_MOV_REG_MEM 3
#define BAI_F_MOV_MEM_REG 4
#define BAI_F_PSH 5
#define BAI_F_POP 6
#define BAI_F_ADD_IMM8 7
#define BAI_F_ADD_REG 8
#define BAI_F_SUB_IMM8 9
#define BAI_F_SUB_REG 10
#define BAI_F_AND_IMM8 11
#define BAI_F_AND_REG 12
#define BAI_F_OR_IMM8 13
#define BAI_F_OR_REG 14
#define BAI_F_XOR_IMM8 15
#define BAI_F_XOR_REG 16
#define BAI_F_SHL_IMM8 17
#define BAI_F_SHL_REG 18
#define BAI_F_SHR_IMM8 19
#define BAI_F_SHR_REG 20
#define BAI_F_NOT 21
#define BAI_F_INC 22
#define BAI_F_DEC 23
#define BAI_F_SUB_REG_SHORT 24
#define BAI_F_AND_REG_SHORT 25
#define BAI_F_OR_REG_SHORT 26
#define BAI_F_XOR_REG_SHORT 27
#define BAI_F_ADD16_IMM16 28
#define BAI_F_ADD16_REG 29
#define BAI_F_SUB16_IMM16 30
#define BAI_F_SUB16_REG 31
#define BAI_F_MUL16_IMM16 32
#define BAI_F_MUL16_REG 33
#define BAI_F_DIV16_IMM16 34
#define BAI_F_DIV16_REG 35
#define BAI_F_MOD16_IMM16 36
#define BAI_F_MOD16_REG 37
#define BAI_F_AND16_IMM16 38
#define BAI_F_AND16_REG 39
#define BAI_F_OR16_IMM16 40
#define BAI_F_OR16_REG 41
#define BAI_F_XOR16_IMM16 42
#define BAI_F_XOR16_REG 43
#define BAI_F_SHL16_IMM8 44
#define BAI_F_SHL16_REG 45
#define BAI_F_SHR16_IMM8 46
#define BAI_F_SHR16_REG 47
#define BAI_F_INC16 48
#define BAI_F_DEC16 49
#define BAI_F_NOT16 50
#define BAI_F_JMP_PAIR 51
#define BAI_F_JMP_LABEL 52
#define BAI_F_JMR_LABEL 53
#define BAI_F_JMR_REG 54
#define BAI_F_JRX_LABEL 55
#define BAI_F_JRX_PAIR 56
#define BAI_F_CAL_LABEL 57
#define BAI_F_CAL_PAIR 58
#define BAI_F_CLR_LABEL 59
#define BAI_F_CLR_PAIR 60
#define BAI_F_RET 61
#define BAI_F_KIL 62
#define BAI_F_IN_IMM4 63
#define BAI_F_IN_REG 64
#define BAI_F_OUT_REG 65
#define BAI_F_OUT_IMM8 66

byte basmi_putname(word Pcatname)
byte basmi_fail(word Pctx, word Ptext)
byte basmi_enter(byte drive)
byte basmi_leave(byte entry, byte drive)
byte basmi_delete(byte drive, word Pcatname)
byte basmi_close(word Pctx)
byte basmi_wopen(word Pctx, byte drive, word Pcatname)
byte basmi_wbegin(word Pctx, byte kind)
byte basmi_w8(word Pctx, byte value)
byte basmi_w16(word Pctx, word value)
byte basmi_wbytes(word Pctx, word Psrc, word len)
byte basmi_wstr(word Pctx, word Pstr)
byte basmi_wend(word Pctx)
byte basmi_wfile(word Pctx, word Pcatname)
byte basmi_wneed(word Pctx, word Pname)
byte basmi_wstmt(word Pctx, word lineno, word Plabel, byte kind)
byte basmi_wop(word Pctx, byte type)
byte basmi_wopval(word Pctx, word value)
byte basmi_wopstr(word Pctx, byte type, word Pstr)
byte basmi_wfinish(word Pctx)
byte basmi_ropen(word Pctx, byte drive, word Pcatname)
byte basmi_rnext(word Pctx)
byte basmi_rleft(word Pctx)
byte basmi_rbytes(word Pctx, word Pdest, word n)
byte basmi_r8(word Pctx)
word basmi_r16(word Pctx)
byte basmi_rstr(word Pctx, word Pdest)
