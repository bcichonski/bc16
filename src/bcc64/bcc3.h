// bcc3.h - BCC3.PRG, pass 3 of the B compiler on the BC64 (issue 108): the IR
// NAME.IR to the BOF v1 object NAME.O.
//
// A bdos program, built from the bdos libraries (src/bdos) and BOFW (src/bcc64,
// no RDR or PRE):
//   bcc3 [d:]name       reads NAME.IR from drive d (default: the active drive),
//   writes the object NAME.O on the same
//                       drive, deletes NAME.IR and prints "ok".
// On success it chains "blink d:NAME" (bdio_chain); the switch -c or -s after
// the name stops here (no link).
// The extension of the argument is ignored. No argument prints the usage. The
// .IR format is host bc --ir (C27), the
// object is the one host bc --obj writes (bc_ir.expand + bc81asmc --obj):
// byte-identical. The module name is NAME.
// The .IR is read twice (as BCC2 reads its .TOK and BASM2 its .BAI):
//   read 1 (the layout): SYM / SYMA fill the symbol table (numbers 0, 1, 2 ...
//   in file order; SYM name is the label
//   F_name, SYMA name the label as written); ADDR is kept for read 2; FUNC
//   marks its symbol defined (global: flag bit 0
//   or main) and appends it to BCC3_FORD (definition order); every op is
//   expanded in count mode (the bytes go nowhere,
//   only the section offset BCC3_SOFF moves), so LABEL n records its offset in
//   BCC3_LOFS; a reference to a symbol
//   marks it referenced; ENDF keeps the number of strings of the function. Then
//   bcc3_number gives the LABEL record
//   numbers in definition order: a referenced local function at its FUNC, the
//   strings of a function after its code.
//   read 2 (the object): the ADDR records, then NEED per LINK (name in upper
//   case), and per function: SECTSTAT F_name,
//   for main the entry stub and the cells sys_stackhead / sys_heaphead (GLOBL +
//   2 bytes each), the function label
//   (GLOBL when global, a LABEL record when local and referenced), the code,
//   and at ENDF each string as its LABEL
//   record and one line "bytes, 0x00". END ends the object.
// The expander writes each template line of bc_ir as one BOFW unit (bcc3_lb /
// bcc3_lref / bcc3_lend, D3): a reference
// to a symbol or runtime name is an EXTRN symbol, written at its first use
// (BCC3 keeps the numbers: bofw_extrn writes
// on every call), a defined local function or a string is its LABEL number
// (0x8000 | n). A reference (ref word) is an
// IR symbol number, BCC3_R_RT | a runtime name id (BCC3_RT_*, the names in
// bcc3_rtname), or BCC3_R_LAB | a LABEL number.
// An error prints "NAME.IR: error: function: text" (without "function: "
// outside a function), stops, closes every file
// and deletes NAME.O; NAME.IR stays. BOFW prints its own errors ("NAME.O:0:
// error: text").
//
// Symbol table (BCC3_SYMS): BCC3_S_LEN bytes per IR symbol: name (word, the
// NUL-terminated label in BCC3_NAMES),
// object symbol number (word, BOFW_NONE before its EXTRN), label (word: in read
// 1 the number of strings of a defined
// function, then its LABEL number), flags (byte, BCC3_SF_*), alias (byte). A
// SYMA label that is also another name of
// the module shares that name's records: a runtime name (BCC3_SF_RT, alias =
// its id), F_name of a SYM (BCC3_SF_ALIAS,
// alias = that symbol's number), or the runtime constant os_metacall
// (BCC3_SF_DEFV: its value 0x0008 in place, as the
// .def copy of bc_ast.object_declarations).
//
// Both reads combine LDC immediately followed by STVB or STVW at offsets
// -127..+127 into one E5 frame store (low byte or full word). Larger offsets
// keep the load and long store. Even a LABEL breaks the pair.
//
// The op templates of bc_ir (PUSH ... CMPR without a payload) are strings in
// bcc3_op, one per op separated by '|': a
// line is hex byte pairs ended by a space; an upper-case letter is the line
// "cal :name" of the runtime name
// BCC3_RT_GT16 + (letter - 'A'). A jump (jrx) is filled in place from BCC3_LOFS
// (bc81asmc fills a relative jump to a
// label of the same section); a label that read 1 has not laid out is an error.
//
// Memory (G2): the code is at 0x4000 and must end below #heap 0xb000 (the build
// asserts it; the budget is 30,640 bytes
// of PRG, C20). The B variable stack grows up from the end of the code, below
// 0xb400 (no deep recursion). The data is
// above it:
//   BCC3_BOFW    0xb400  the BOFW context (BOFW_CTX_LEN, 1,568 bytes)
//   BCC3_SYMS    0xba40  the symbol table, BCC3_SMAX (160) entries (the corpus
//   max is 71)
//   BCC3_FORD    0xbf40  the defined functions in definition order, a byte
//   (symbol number) each, BCC3_SMAX bytes
//   BCC3_NAMES   0xc000  the symbol names, BCC3_NAMESLEN bytes (3,072)
//   BCC3_LOFS    0xcc00  IR label number -> offset in its section (0xffff: not
//   laid out), BCC3_LMAX (512) words
//                        (the corpus max is 83)
//   BCC3_POOL    0xd000  the strings of the open function (length word, bytes),
//   BCC3_POOLLEN bytes (1,536; the corpus
//                        max is 297 bytes, 12 strings)
//   BCC3_UNIT    0xd600  the bytes of the current line (at most 255)
//   BCC3_TMP     0xd700  a name read from the .IR (NUL-terminated, 256 bytes)
//   BCC3_IN      0xd800  the input buffer, BCC3_INLEN bytes (one bdio read each
//   time it is empty)
//   BCC3_FIX     0xd880  the fixes of the current line, 4 bytes each (kind,
//   offset, target word), BCC3_FIXMAX (64)
//   BCC3_RTNUM   0xd980  runtime name id -> object symbol number (word,
//   BOFW_NONE before its EXTRN), BCC3_RTMAX (48)
//   BCC3_ADDRS   0xd9e0  the ADDR ops of read 1 (kind, value word), BCC3_AMAX
//   (8)
//   BCC3_STATE   0xda00  the state below (main zeroes
//   BCC3_STATE..BCC3_STATEEND):
//     BCC3_FAILED 1 after an error; BCC3_DRIVE the drive of the files; BCC3_IH
//     the .IR handle, BCC3_IOPEN 1 while it
//     is open; BCC3_READ 0 in read 1, 1 in read 2; BCC3_INPOS / BCC3_INEND in
//     BCC3_IN; BCC3_NADDR the ADDR ops;
//     BCC3_ULEN / BCC3_NFIX the bytes and fixes of the current line; BCC3_NSYM
//     the symbols; BCC3_NFUNC the defined
//     functions; BCC3_NAMEUSED bytes used in BCC3_NAMES; BCC3_SOFF the offset
//     in the current section; BCC3_CUR the
//     symbol of the open function (BCC3_NONE outside); BCC3_NSTR its strings so
//     far; BCC3_POOLUSED bytes used in
//     BCC3_POOL; BCC3_SNEXT the next LABEL number of read 2; BCC3_SBASE the
//     LABEL number of the first string of the
//     open function; BCC3_STACKRT the stub target id (__end or __stack)
//   BCC3_NAME    0xda20  catalog name of the .IR (NUL-terminated); BCC3_OUT the
//   .O name; BCC3_MOD the module name
//   BCC3_RTN     0xda50  a runtime name (NUL-terminated, bcc3_rtname)
// Program memory ends at 0xf800 (COM_BASE, bdioh.h); the CPU stack is in the
// common area above it.

#define BCC3_OK 0x00
#define BCC3_ERR 0x03
#define BCC3_NONE 0xffff
#define BCC3_LOCAL 0x8000

#define BCC3_BOFW 0xb400
#define BCC3_SYMS 0xba40
#define BCC3_SMAX 160
#define BCC3_FORD 0xbf40
#define BCC3_NAMES 0xc000
#define BCC3_NAMESLEN 0x0c00
#define BCC3_LOFS 0xcc00
#define BCC3_LMAX 0x0200
#define BCC3_POOL 0xd000
#define BCC3_POOLLEN 0x0600
#define BCC3_UNIT 0xd600
#define BCC3_TMP 0xd700
#define BCC3_IN 0xd800
#define BCC3_INLEN 0x80
#define BCC3_FIX 0xd880
#define BCC3_FIXMAX 64
#define BCC3_RTNUM 0xd980
#define BCC3_RTMAX 48
#define BCC3_ADDRS 0xd9e0
#define BCC3_AMAX 8
#define BCC3_STATE 0xda00
#define BCC3_FAILED 0xda00
#define BCC3_DRIVE 0xda01
#define BCC3_IH 0xda02
#define BCC3_IOPEN 0xda03
#define BCC3_READ 0xda04
#define BCC3_INPOS 0xda05
#define BCC3_INEND 0xda06
#define BCC3_NADDR 0xda07
#define BCC3_ULEN 0xda08
#define BCC3_NFIX 0xda09
#define BCC3_NSYM 0xda0a
#define BCC3_NFUNC 0xda0c
#define BCC3_NAMEUSED 0xda0e
#define BCC3_SOFF 0xda10
#define BCC3_CUR 0xda12
#define BCC3_NSTR 0xda14
#define BCC3_POOLUSED 0xda16
#define BCC3_SNEXT 0xda18
#define BCC3_SBASE 0xda1a
#define BCC3_STACKRT 0xda1c
#define BCC3_NAME 0xda20
#define BCC3_OUT 0xda30
#define BCC3_MOD 0xda40
#define BCC3_STATEEND 0xda50
#define BCC3_RTN 0xda50

// symbol table entry
#define BCC3_S_NAME 0
#define BCC3_S_NUM 2
#define BCC3_S_LABEL 4
#define BCC3_S_FLAGS 6
#define BCC3_S_ALIAS 7
#define BCC3_S_LEN 8
#define BCC3_SF_SYMA 0x01
#define BCC3_SF_DEF 0x02
#define BCC3_SF_GLOB 0x04
#define BCC3_SF_REF 0x08
#define BCC3_SF_RT 0x10
#define BCC3_SF_ALIAS 0x20
#define BCC3_SF_DEFV 0x40

// ref words
#define BCC3_R_RT 0x8000
#define BCC3_R_LAB 0x4000

// runtime name ids: the order of the names in bcc3_rtname
#define BCC3_RT_END 0
#define BCC3_RT_HEAP 1
#define BCC3_RT_STACKHEAD 2
#define BCC3_RT_HEAPHEAD 3
#define BCC3_RT_POKE16 4
#define BCC3_RT_SHRLL8 5
#define BCC3_RT_SHROLL 6
#define BCC3_RT_LONG 7
#define BCC3_RT_GT16 11
#define BCC3_RT_STACK 17
#define BCC3_RT_COUNT 18

// machine code of the template lines (bc818x_isa)
#define BCC3_X_MOVA 0x11
#define BCC3_X_MOVCS 0x18
#define BCC3_X_MOVDS 0x19
#define BCC3_X_CAL 0xa8
#define BCC3_X_RET 0xb0
#define BCC3_X_PSHCS 0x88
#define BCC3_X_PSHCI 0x84
#define BCC3_X_POPCI 0x94
#define BCC3_X_POPCS 0x98
#define BCC3_X_XOR 0x58
#define BCC3_X_XORA 0x14
#define BCC3_X_JRX 0xe1
#define BCC3_X_SUB 0x5f
#define BCC3_X_SUBK 0xa1
#define BCC3_X_IMM16 0x80
#define BCC3_X_FRAME 0xe3
#define BCC3_X_CONST 0xe5
#define BCC3_X_XSXI 0xe6
#define BCC3_X_XSXICS 0x08
#define BCC3_METACALL 0x0008

// .IR op codes (C27)
#define BCC3_I_END 0x00
#define BCC3_I_SYM 0x01
#define BCC3_I_SYMA 0x02
#define BCC3_I_LINK 0x03
#define BCC3_I_ADDR 0x04
#define BCC3_I_FUNC 0x10
#define BCC3_I_ENDF 0x11
#define BCC3_I_RET 0x12
#define BCC3_I_LDC 0x20
#define BCC3_I_LDCD 0x21
#define BCC3_I_LDS 0x22
#define BCC3_I_LDSD 0x23
#define BCC3_I_LDVB 0x24
#define BCC3_I_STVB 0x26
#define BCC3_I_STVW 0x27
#define BCC3_I_PUSH 0x30
#define BCC3_I_SWAP 0x32
#define BCC3_I_BIN 0x40
#define BCC3_I_BINEND 0x50
#define BCC3_I_DIVC 0x51
#define BCC3_I_ANDF 0x57
#define BCC3_I_DEREF 0x60
#define BCC3_I_CMPR 0x66
#define BCC3_I_CMPK 0x67
#define BCC3_I_ENTER 0x70
#define BCC3_I_LEAVE 0x71
#define BCC3_I_CALL 0x72
#define BCC3_I_LABEL 0x80
#define BCC3_I_JZ 0x81
#define BCC3_I_JMP 0x85
#define BCC3_I_ASMB 0x90

byte bcc3_usage()
byte bcc3_fail(word Ptext)
byte bcc3_drive(byte on)
byte bcc3_get()
word bcc3_get16()
byte bcc3_getn(word Pdest, word len)
word bcc3_name(word Pdest)
byte bcc3_streq(word P1, word P2)
word bcc3_skip(word P, byte sep, byte i)
word bcc3_rtname(byte id)
word bcc3_sym(word n)
word bcc3_target(word ref)
byte bcc3_lb(byte value)
byte bcc3_lref(byte kind, word ref, byte mid)
byte bcc3_lend()
byte bcc3_tpl(word P)
byte bcc3_jump(byte cond, word n)
byte bcc3_asmb()
byte bcc3_alias(word E)
byte bcc3_l1(byte a)
byte bcc3_l2(byte a, byte b)
byte bcc3_cal(word ref)
byte bcc3_mv(byte reg, word ref)
byte bcc3_ld(byte reg, word value)
byte bcc3_aflag(byte neg)
byte bcc3_var(byte i, word off, byte ldc, word value)
byte bcc3_move(word n, byte down)
byte bcc3_cell(byte id)
byte bcc3_symop(byte syma)
byte bcc3_func()
byte bcc3_endf()
byte bcc3_lds(byte reg)
byte bcc3_call()
byte bcc3_op(byte code)
byte bcc3_read()
byte bcc3_number()
byte bcc3_open()
byte bcc3_close()
byte bcc3_pass(byte drive)
