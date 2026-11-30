// basm2.h - BASM2.PRG, pass 2 of the assembler of the BC64 toolchain (issue 119): NAME.BAI to NAME.O.
//
// A bdos program, built from the bdos libraries (src/bdos) and BOFW and BASMI (src/bcc64). It does not include RDR or PRE:
//   basm2 [d:]name      reads NAME.BAI from drive d (default: the active drive), writes the BOF v1 object NAME.O on the
//                       same drive and deletes NAME.BAI. The extension of the argument is ignored. No argument prints the
//                       usage. Nothing is printed on success.
// An error prints "NAME.EXT:line: error: text", stops at the first one and deletes the unfinished NAME.O (the .BAI stays,
// so the pass can be run again). The module name is the name of the file without the extension.
//
// Memory (G2): the code is at 0x6000 and must end below #heap 0xe000 (the build asserts it), the PRG is at most 32,640
// bytes. Everything the program owns at run time is above that, up to the CPU stack that grows down from 0xfffe:
//   BASM2_BOFW    0xe000  BOFW context (BOFW_CTX_LEN)
//   BASM2_BAI     0xe700  the .BAI reader context (BAI_CTX_LEN)
//   BASM2_NAME    0xe900  catalog name of the .BAI; BASM2_OUT the .O name; BASM2_MOD the module name (NUL-terminated);
//                 BASM2_FILE the source file of the current records (from the last FILE record)
//   BASM2_TMP     0xe940  256 bytes for a name read from a record
//   BASM2_NAMES   0xea40  the name table, BASM2_NAMESLEN bytes (the encoder's, issue 119 T3)

#define BASM2_OK 0x00
#define BASM2_ERR 0x03

#define BASM2_BOFW 0xe000
#define BASM2_BAI 0xe700
#define BASM2_NAME 0xe900
#define BASM2_OUT 0xe910
#define BASM2_MOD 0xe920
#define BASM2_FILE 0xe930
#define BASM2_TMP 0xe940
#define BASM2_NAMES 0xea40
#define BASM2_NAMESLEN 0x0d00

byte basm2_usage()
byte basm2_stmt(word Pbai)
byte basm2_pass(byte drive)
