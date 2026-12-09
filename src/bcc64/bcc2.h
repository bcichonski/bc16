// bcc2.h - BCC2.PRG, pass 2 of the B compiler on the BC64 (issue 107): the
// token stream NAME.TOK to the IR NAME.IR.
//
// A bdos program, built from the bdos libraries (src/bdos) only (no RDR or
// PRE):
//   bcc2 [d:]name       reads NAME.TOK from drive d (default: the active
//   drive), writes NAME.IR on the same drive,
//                       deletes NAME.TOK and prints "ok".
// The extension of the argument is ignored. No argument prints the usage. The
// .TOK format is host bc --tok (C25), the
// .IR format and its oracle are host bc --ir (C27, docs/03-compiler.md
// "Stack-machine IR"): the output is
// byte-identical to it. The .TOK is read twice (as BASM2 reads its .BAI, #188):
//   read 1 (the top level, bodies skipped by brace depth): LINK and ADDR tokens
//   are written as the LINK / ADDR ops in
//   stream order; each function head (type name ( params ) [;] [***] [;]) adds
//   an entry to the function table the
//   first time its name is seen (declaration order = symbol number); a body
//   sets the entry's frame size by the host's
//   frame_high_water rule (2 for a variadic function, plus the parameters; a
//   word / byte declaration adds 2 / 1 to the
//   live bytes, a { saves them and its } restores them; the frame is the
//   highest value reached). A type and a name not
//   followed by ( is the error "variable outside a function". At the end one
//   SYM op per entry, in table order, and
//   the main file is the file of the last FILE marker (the headers come first
//   in a library, so it is not the first);
//   read 2 (the bodies): FUNC sym flags (bit 0: global = the head is in the
//   main file or the name is main), ENTER F
//   when F > 0, the statements (bcc2_body), then, unless the last statement was
//   a return, LEAVE F (F > 0) and RET;
//   ENDF. At the end END.
// An error prints "NAME.EXT:line: error: text" for the file and line of the
// offending token (before the first FILE
// marker: NAME.TOK, line 0), stops, closes every file and deletes the
// unfinished NAME.IR; NAME.TOK stays. The checks
// (D7): undeclared variable / function, duplicate parameter (of the first
// declaration, in read 1), duplicate
// variable in one scope, wrong argument count (more or fewer) for a
// non-variadic function, a variable outside a
// function, an unexpected token, raw asm items, and every table / arena /
// nesting overflow. A block declaration that
// hides a parameter or an outer local prints "NAME.EXT:line: warning: shadowing
// ... x" and the compile goes on (#212).
//
// Identifiers: NEWID appends a name to BCC2_NAMES (length, characters) and its
// address to BCC2_IDX (a word per
// identifier number); both are reset before each read (the numbers are the same
// in both reads). BCC2_IDFN holds a byte
// per identifier number: its function number + 1, or 0.
// Function table (BCC2_FUNCS): BCC2_F_LEN bytes per function: identifier
// (word), frame size (word), flags (byte,
// BCC2_FL_STAR), the number of parameters (byte, at most BCC2_PMAX), the
// parameter types (word, bit i set: parameter
// i is a word). The parameter names of the first declaration (the host binds
// those, also for the body) are in
// BCC2_POOL, a byte (identifier number) each, in function order; read 1 checks
// them for a duplicate.
// Token reader: bcc2_next returns the token code (C25: the keyword / symbol
// code, BCC2_T_ID with the identifier number
// in BCC2_VAL, BCC2_T_NUM with the value, BCC2_T_STR with the length (STR and
// STRW; the bytes are still unread, see
// BCC2_PEND), BCC2_T_LINK with the counted name in BCC2_TEXT, BCC2_T_ADDR with
// BCC2_KIND and the value, BCC2_T_EOF),
// 0 after an error. LINE and FILE markers set BCC2_LINE and BCC2_FILE.
// bcc2_unget gives the last token back once.
//
// Read 2 (the parser, mirrors src/bc/bc_ast.py): statements are parsed and
// emitted as they are read; each expression
// is parsed into a tree in the arena (reset per statement) and then emitted
// with the host's template choices.
//   Node (BCC2_N_LEN bytes): kind (byte: the token code of the operator,
//   BCC2_T_NUM a = value, BCC2_T_STR a = the
//   bytes in BCC2_STRS, b = length, BCC2_T_ID a = identifier, b = its line,
//   BCC2_S_LPAR a call: a = function number,
//   b = the first BCC2_S_COMMA argument node (a = expression, b = next), flags
//   = the number of arguments), flags
//   (byte: BCC2_N_CHAIN on a binary node that continues a chain of its level,
//   as the host's EXPRESSION_BINARY with
//   more than one argument), a (word), b (word).
//   Locals (BCC2_LOC, BCC2_L_LEN bytes each): identifier (word, 0xffff for the
//   hidden count word of a variadic
//   function), offset from the frame end (word), flags (byte: bit 0 word,
//   BCC2_L_PARAM), scope depth (byte: 1 the
//   frame, + 1 per block). A block's names and slots are given back at its }.
//   BCC2_SBASE is the start of the current
//   scope (0 in the frame and its blocks, a call scope's start moves past the
//   arguments already stored, D3 of #211);
//   BCC2_SOFF its next free offset, BCC2_SPEND the bytes of the argument being
//   evaluated, BCC2_SKIND 1 in a call scope.
//   Raw asm labels get the SYMA numbers BCC2_NFUNC + n in first-use order;
//   BCC2_IDSY holds n + 1 per identifier.
//
// Memory (G2): the code is at 0x6000 and must end below #heap 0xd800 (the build
// asserts it; the budget is 30,640
// bytes, D9 of #107). The B variable stack grows up from the end of the code,
// below 0xe000 (the parser recurses,
// BCC2_NESTMAX levels). The data is above it, up to the CPU stack that grows
// down from 0xfffe:
//   BCC2_IDX     0xe000  identifier number -> name, BCC2_IDMAX (256) words
//   BCC2_IDFN    0xe200  identifier number -> function number + 1, BCC2_IDMAX
//   bytes
//   BCC2_NAMES   0xe300  the names, BCC2_NAMESLEN bytes (3,072; the corpus
//   needs 160 identifiers, 1,696 bytes)
//   BCC2_FUNCS   0xef00  the function table, BCC2_FMAX (128) entries of
//   BCC2_F_LEN bytes (the corpus max is 71)
//   BCC2_POOL    0xf300  parameter names, BCC2_POOLLEN bytes (384; the corpus
//   max is 129, bdos.b 148)
//   BCC2_LOC     0xf480  the locals, BCC2_LOCMAX (64) entries
//   BCC2_NODES   0xf600  the expression arena, BCC2_NODESLEN bytes (64 nodes;
//   the corpus max statement has 28 tokens),
//                        also the items of a raw asm (3 bytes each)
//   BCC2_IDSY    0xf780  identifier number -> raw asm label number + 1,
//   BCC2_IDMAX bytes
//   BCC2_STRS    0xf880  the string bytes of a statement, BCC2_STRSLEN bytes
//   (384; the corpus max is 55, bdos.b 157)
//   BCC2_TEXT    0xf900  the counted name of a LINK token (256 bytes; inside
//   BCC2_STRS: a LINK is never in a statement)
//   BCC2_IN      0xfa00  the input buffer, BCC2_INLEN bytes (one bdio read each
//   time it is empty)
//   BCC2_OBUF    0xfa80  the output buffer, BCC2_OBUFLEN bytes (one bdio write
//   each time it is full)
//   BCC2_STATE   0xfb00  the state below (main zeroes
//   BCC2_STATE..BCC2_STATEEND):
//     BCC2_FAILED 1 after an error; BCC2_DRIVE the drive of the files; BCC2_IH
//     / BCC2_OH the .TOK / .IR handles,
//     BCC2_IOPEN / BCC2_OOPEN 1 while they are open; BCC2_INPOS / BCC2_INEND in
//     BCC2_IN; BCC2_OPOS bytes in
//     BCC2_OBUF; BCC2_TOK, BCC2_KIND, BCC2_VAL the current token; BCC2_BACK 1
//     after bcc2_unget; BCC2_INMAIN 1 in the
//     main file (read 2); BCC2_READ 0 in read 1, 1 in read 2; BCC2_NFUNC the
//     entries of BCC2_FUNCS; BCC2_RETLAST 1
//     when the last statement of a body was a return; BCC2_PEND the unread
//     string bytes; BCC2_LINE the line;
//     BCC2_IDNEXT the next identifier number; BCC2_NAMEUSED bytes used in
//     BCC2_NAMES; the last head: BCC2_HID its
//     name, BCC2_HN its parameters, BCC2_HTYPES their types, BCC2_HFLAGS
//     (BCC2_FL_*), BCC2_HPAR their names
//   BCC2_NAME    0xfb40  catalog name of the .TOK (NUL-terminated); BCC2_OUT
//   the .IR name
//   BCC2_FILE    0xfb60  the file of the current token (length, NAME.EXT, at
//   most 31 characters)
//   BCC2_MAIN    0xfb80  the main file (length, NAME.EXT)
//   BCC2_SBASE   0xfba0  the parser state: BCC2_SBASE, BCC2_SOFF, BCC2_SPEND
//   (see above), BCC2_FRAME the frame size,
//     BCC2_LABEL the next label number, BCC2_NTOP / BCC2_STOP the next free
//     node / string byte, BCC2_SAYID the
//     identifier + 1 a diagnostic names (0: none), BCC2_POOLUSED bytes used in
//     BCC2_POOL, BCC2_NLOC the locals,
//     BCC2_DEPTH the scope depth, BCC2_SKIND, BCC2_NSYMA the raw asm labels,
//     BCC2_NEST the parser's recursion
// That leaves 1,086 bytes (0xfbc0-0xfffe) for the CPU stack.

#define BCC2_OK 0x00
#define BCC2_ERR 0x03

#define BCC2_IDX 0xe000
#define BCC2_IDMAX 0x0100
#define BCC2_IDFN 0xe200
#define BCC2_NAMES 0xe300
#define BCC2_NAMESLEN 0x0c00
#define BCC2_FUNCS 0xef00
#define BCC2_FMAX 0x80
#define BCC2_POOL 0xf300
#define BCC2_POOLLEN 0x0180
#define BCC2_LOC 0xf480
#define BCC2_LOCMAX 64
#define BCC2_NODES 0xf600
#define BCC2_NODESLEN 0x0180
#define BCC2_IDSY 0xf780
#define BCC2_STRS 0xf880
#define BCC2_STRSLEN 0x0180
#define BCC2_TEXT 0xf900
#define BCC2_IN 0xfa00
#define BCC2_INLEN 0x80
#define BCC2_OBUF 0xfa80
#define BCC2_OBUFLEN 0x80
#define BCC2_STATE 0xfb00
#define BCC2_FAILED 0xfb00
#define BCC2_DRIVE 0xfb01
#define BCC2_IH 0xfb02
#define BCC2_OH 0xfb03
#define BCC2_IOPEN 0xfb04
#define BCC2_OOPEN 0xfb05
#define BCC2_INPOS 0xfb06
#define BCC2_INEND 0xfb07
#define BCC2_OPOS 0xfb08
#define BCC2_TOK 0xfb09
#define BCC2_KIND 0xfb0a
#define BCC2_BACK 0xfb0b
#define BCC2_INMAIN 0xfb0c
#define BCC2_READ 0xfb0d
#define BCC2_NFUNC 0xfb0e
#define BCC2_RETLAST 0xfb0f
#define BCC2_VAL 0xfb10
#define BCC2_PEND 0xfb12
#define BCC2_LINE 0xfb14
#define BCC2_IDNEXT 0xfb16
#define BCC2_NAMEUSED 0xfb18
#define BCC2_HID 0xfb1a
#define BCC2_HTYPES 0xfb1c
#define BCC2_HFLAGS 0xfb1e
#define BCC2_HN 0xfb1f
#define BCC2_HPAR 0xfb20
#define BCC2_NAME 0xfb40
#define BCC2_OUT 0xfb50
#define BCC2_FILE 0xfb60
#define BCC2_MAIN 0xfb80
#define BCC2_SBASE 0xfba0
#define BCC2_SOFF 0xfba2
#define BCC2_SPEND 0xfba4
#define BCC2_FRAME 0xfba6
#define BCC2_LABEL 0xfba8
#define BCC2_NTOP 0xfbaa
#define BCC2_STOP 0xfbac
#define BCC2_SAYID 0xfbae
#define BCC2_POOLUSED 0xfbb0
#define BCC2_NLOC 0xfbb2
#define BCC2_DEPTH 0xfbb3
#define BCC2_SKIND 0xfbb4
#define BCC2_NSYMA 0xfbb5
#define BCC2_NEST 0xfbb6
#define BCC2_STATEEND 0xfbc0
#define BCC2_NESTMAX 40
#define BCC2_FILEMAX 31

#define BCC2_PMAX 16
#define BCC2_F_ID 0
#define BCC2_F_FRAME 2
#define BCC2_F_FLAGS 4
#define BCC2_F_N 5
#define BCC2_F_TYPES 6
#define BCC2_F_LEN 8
#define BCC2_FL_GLOBAL 0x01
#define BCC2_FL_STAR 0x02
#define BCC2_FL_BODY 0x04
#define BCC2_N_LEN 6
#define BCC2_N_CHAIN 0x01
#define BCC2_L_LEN 6
#define BCC2_L_PARAM 0x02

// .TOK codes (C25)
#define BCC2_T_EOF 0x00
#define BCC2_T_LINE 0x01
#define BCC2_T_FILE 0x02
#define BCC2_T_LINK 0x03
#define BCC2_T_NEWID 0x04
#define BCC2_T_IDW 0x05
#define BCC2_T_NUM 0x06
#define BCC2_T_STR 0x07
#define BCC2_T_ADDR 0x08
#define BCC2_T_STRW 0x09
#define BCC2_T_ID 0x80
#define BCC2_S_WORD 0x10
#define BCC2_S_BYTE 0x11
#define BCC2_S_LPAR 0x20
#define BCC2_S_RPAR 0x21
#define BCC2_S_LBRACE 0x22
#define BCC2_S_RBRACE 0x23
#define BCC2_S_COMMA 0x24
#define BCC2_S_SEMI 0x25
#define BCC2_S_IF 0x12
#define BCC2_S_ELSE 0x13
#define BCC2_S_WHILE 0x14
#define BCC2_S_RETURN 0x15
#define BCC2_S_ASM 0x16
#define BCC2_S_COLON 0x26
#define BCC2_S_ASSIGN 0x27
#define BCC2_S_STAR3 0x28
#define BCC2_U_HASH 0x30
#define BCC2_U_NOT 0x31
#define BCC2_U_INV 0x32
#define BCC2_B_MUL 0x40
#define BCC2_B_DIV 0x41
#define BCC2_B_MOD 0x42
#define BCC2_B_LE 0x49
#define BCC2_B_GE 0x4a
#define BCC2_B_GT 0x4b
#define BCC2_B_LT 0x4c
#define BCC2_B_AND 0x4d
#define BCC2_B_OR 0x4e
#define BCC2_B_EQ 0x4f
#define BCC2_B_NE 0x50

// .IR op codes (C27)
#define BCC2_I_END 0x00
#define BCC2_I_SYM 0x01
#define BCC2_I_SYMA 0x02
#define BCC2_I_LINK 0x03
#define BCC2_I_ADDR 0x04
#define BCC2_I_FUNC 0x10
#define BCC2_I_ENDF 0x11
#define BCC2_I_RET 0x12
#define BCC2_I_LDC 0x20
#define BCC2_I_LDS 0x22
#define BCC2_I_LDVB 0x24
#define BCC2_I_STVB 0x26
#define BCC2_I_PUSH 0x30
#define BCC2_I_POPD 0x31
#define BCC2_I_SWAP 0x32
#define BCC2_I_DIVC 0x51
#define BCC2_I_GEZ 0x53
#define BCC2_I_NEZ 0x54
#define BCC2_I_GTZ 0x55
#define BCC2_I_ORV 0x56
#define BCC2_I_ANDF 0x57
#define BCC2_I_DEREF 0x60
#define BCC2_I_PEEK 0x61
#define BCC2_I_NOT 0x62
#define BCC2_I_INV 0x63
#define BCC2_I_TEST 0x64
#define BCC2_I_CMP 0x65
#define BCC2_I_CMPK 0x67
#define BCC2_I_ENTER 0x70
#define BCC2_I_LEAVE 0x71
#define BCC2_I_CALL 0x72
#define BCC2_I_LABEL 0x80
#define BCC2_I_JZ 0x81
#define BCC2_I_JMP 0x85
#define BCC2_I_ASMB 0x90

byte bcc2_usage()
byte bcc2_putcount(word P)
byte bcc2_say(word Pkind, word Ptext)
byte bcc2_fail(word Ptext)
byte bcc2_failn(word Ptext, word id)
byte bcc2_warn(word Ptext, word id)
byte bcc2_drive(byte on)
byte bcc2_get()
word bcc2_get16()
byte bcc2_getn(word Pdest, word len)
byte bcc2_flush()
byte bcc2_put(byte value)
byte bcc2_put16(word value)
byte bcc2_putn(word Psrc, word len)
byte bcc2_op16(byte code, word value)
byte bcc2_file()
byte bcc2_next()
byte bcc2_unget()
word bcc2_name(word id)
byte bcc2_head()
word bcc2_skip(word live)
byte bcc2_expect(byte t)
word bcc2_node(byte kind, word a, word b)
word bcc2_unary()
word bcc2_idterm(word id)
word bcc2_expr(byte minp, word L)
word bcc2_find(word id)
word bcc2_var(word id, word line)
byte bcc2_local(word id, byte w, byte param)
byte bcc2_isconst(word N)
byte bcc2_leaf(word N, byte d)
byte bcc2_move(byte code, word n)
byte bcc2_call(word N)
byte bcc2_emit(word N, byte mode)
byte bcc2_cmp(word L, byte k, word R)
byte bcc2_cond(word N, byte neg)
word bcc2_label()
byte bcc2_asm()
byte bcc2_deeper(byte d)
byte bcc2_block()
byte bcc2_statement()
byte bcc2_body()
byte bcc2_function()
byte bcc2_read()
byte bcc2_open()
byte bcc2_close()
byte bcc2_pass(byte drive)
