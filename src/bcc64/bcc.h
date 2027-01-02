// bcc.h - BCC.PRG, pass 1 of the B compiler on the BC64 (issue 106): NAME.B to
// the token stream NAME.TOK.
//
// A bdos program, built from the bdos libraries (src/bdos) and RDR and PRE
// (src/bcc64):
//   bcc [d:]name        reads NAME.B from drive d (default: the active drive)
//   and the headers it includes (the
//                       main file's drive, then A), writes NAME.TOK on the same
//                       drive and prints "ok".
// On success it chains "bcc2 d:NAME" (bdio_chain); the switch -c after the name
// is handed on (compile without the link), -s runs this pass only.
// The extension of the argument is ignored. No argument prints the usage. The
// .TOK format and its oracle are host
// bc --tok (C25, docs/03-compiler.md "Token stream"): the output is
// byte-identical to it.
// PRE runs in object mode (pre_objmode): #include X.b reads X.H and gives a
// LINK X. #link and those LINKs are
// written once per compile, in first-seen order, as spelled in the source;
// #code / #heap / #codelimit / #stack / #overlay give an ADDR token (kind
// 0 / 1 / 2 / 3 / 4) each time. Every expanded line is lexed as bc_tok.lex
// does (keywords, identifiers,
// numbers up to 0xffff, 'c', "string", symbols by longest match). Identifiers
// are numbered in order of first
// appearance over the whole compile: NEWID the first time, then 80+n (n < 128)
// or IDW n. A FILE marker (the
// catalog name as NAME.EXT) and a LINE marker are written lazily before a
// token, as bc_tok.encode does.
// An error prints "NAME.EXT:line: error: text" for the offending line
// (RDR/PRE's diagnostics), stops, closes every
// file and deletes the unfinished NAME.TOK.
//
// Identifier table (BCC_IDS): entries next (word, the chain), number (word),
// length (byte), the name. 64 hash chains
// (BCC_HASH, by length + character sum). The keywords are entries too, with the
// number BCC_KEY | their code.
// LINK list (BCC_LINKS): entries length (byte), the name.
//
// Memory (G2): the code is at 0x4000 and must end below #heap 0xa800 (the build
// asserts it), the PRG is at most
// 32,640 bytes. The B variable stack grows up from the end of the code, below
// 0xaa00. The data is above it:
//   BCC_PRE     0xaa00  PRE context (PRE_CTX_LEN, its RDR context is the first
//   part)
//   BCC_TABLE   0xad00  the PRE define table, BCC_TABLELEN bytes (5,632; the
//   corpus needs 5,186, format)
//   BCC_IDS     0xc300  the identifier table, BCC_IDSLEN bytes (5,120: 256
//   names of 15 characters; the corpus
//                       needs 160 identifiers, 1,696 bytes of names)
//   BCC_HASH    0xd700  64 chain heads (words) of the identifier table
//   BCC_LINKS   0xd780  the LINK list, BCC_LINKSLEN bytes (256: 16 names of 15
//   characters)
//   BCC_BUF     0xd880  the output buffer, BCC_BUFLEN bytes (one bdio write
//   each time it is full)
//   BCC_NAME    0xd900  catalog name of the source; BCC_OUT the .TOK name;
//   BCC_FILE the file of the last FILE marker
//   BCC_FNAME   0xd930  the FILE marker being built (length, NAME.EXT)
//   BCC_LINE    0xd940  the line of the last LINE marker
//   BCC_HANDLE  0xd942  the .TOK handle; BCC_FAILED 1 after an error; BCC_POS
//   bytes in BCC_BUF
//   BCC_IDUSED  0xd946  bytes used in BCC_IDS; BCC_IDNEXT the number of the
//   next identifier; BCC_LINKUSED the
//                       bytes used in BCC_LINKS; BCC_DRIVE (0xd94c) the drive
//                       of the .TOK
//   BCC_MARKED  0xd94e  1 once the current line's markers are written
//   BCC_LAST    0xd94f  the kind of the last token (BCC_K_*), BCC_K_STR while
//                       a literal is pending; BCC_JLEN (0xd950) its length;
//                       up to BCC_VARSEND (main zeroes BCC_HASH..BCC_VARSEND)
//   BCC_JBUF    0xd952  the pending joined literal (#260), BCC_JBUFLEN bytes
//                       (256); adjacent literals join up to BCC_JMAX (254)
// Program memory ends at 0xf800 (COM_BASE, bdioh.h); the CPU stack is in the
// common area above it.

#define BCC_OK 0x00
#define BCC_ERR 0x03

#define BCC_PRE 0xaa00
#define BCC_TABLE 0xad00
#define BCC_TABLELEN 0x1600
#define BCC_IDS 0xc300
#define BCC_IDSLEN 0x1400
#define BCC_HASH 0xd700
#define BCC_LINKS 0xd780
#define BCC_LINKSLEN 0x100
#define BCC_BUF 0xd880
#define BCC_BUFLEN 0x80
#define BCC_NAME 0xd900
#define BCC_OUT 0xd910
#define BCC_FILE 0xd920
#define BCC_FNAME 0xd930
#define BCC_LINE 0xd940
#define BCC_HANDLE 0xd942
#define BCC_FAILED 0xd943
#define BCC_POS 0xd944
#define BCC_IDUSED 0xd946
#define BCC_IDNEXT 0xd948
#define BCC_LINKUSED 0xd94a
#define BCC_DRIVE 0xd94c
#define BCC_MARKED 0xd94e
#define BCC_LAST 0xd94f
#define BCC_JLEN 0xd950
#define BCC_VARSEND 0xd952
#define BCC_JBUF 0xd952
#define BCC_JBUFLEN 0x100
#define BCC_JMAX 254

#define BCC_K_OTHER 0
#define BCC_K_NAME 1
#define BCC_K_STR 2

#define BCC_KEY 0x8000

#define BCC_T_EOF 0x00
#define BCC_T_LINE 0x01
#define BCC_T_FILE 0x02
#define BCC_T_LINK 0x03
#define BCC_T_NEWID 0x04
#define BCC_T_IDW 0x05
#define BCC_T_NUM 0x06
#define BCC_T_STR 0x07
#define BCC_T_ADDR 0x08
#define BCC_T_ID 0x80

byte bcc_usage()
byte bcc_fail(word Ptext)
byte bcc_drive(byte on)
byte bcc_flush()
byte bcc_put(byte value)
byte bcc_put16(word value)
byte bcc_putn(word Psrc, word len)
byte bcc_mark()
byte bcc_jflush()
byte bcc_begin(byte kind)
byte bcc_hash(word P, word len)
word bcc_newid(word P, word len, word number)
word bcc_lookup(word P, word len)
byte bcc_ident(word P, word len)
byte bcc_link(word Pname)
byte bcc_number(word P, word Pend)
word bcc_symbol(word P)
byte bcc_line(word P)
byte bcc_pass(byte drive)
