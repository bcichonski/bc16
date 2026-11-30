// basm.h - BASM.PRG, pass 1 of the assembler of the BC64 toolchain (issue 119): NAME.BAS to NAME.BAI.
//
// A bdos program, built from the bdos libraries (src/bdos) and RDR, PRE and BASMI (src/bcc64):
//   basm [d:]name       reads NAME.BAS from drive d (default: the active drive), writes NAME.BAI on the same drive.
// The extension of the argument is ignored. No argument prints the usage. Nothing is printed on success.
// An error prints "NAME.EXT:line: error: text", stops at the first one and deletes the unfinished NAME.BAI.
// Pass 2 (basm2) turns NAME.BAI into NAME.O. The format of the .BAI is in basmi.h.
//
// Memory (G2): the code is at 0x6000 and must end below #heap 0xe000 (the build asserts it), the PRG is at most 32,640
// bytes. Everything the program owns at run time is above that, up to the CPU stack that grows down from 0xfffe:
//   BASM_PRE    0xe000  PRE context (PRE_CTX_LEN, its RDR context is the first part)
//   BASM_TABLE  0xe300  the PRE define table, BASM_TABLELEN bytes
//   BASM_BAI    0xeb00  the .BAI writer context (BAI_CTX_LEN)
//   BASM_NAME   0xed00  catalog name of the source; BASM_OUT the .BAI name; BASM_FILE the file of the last record

#define BASM_OK 0x00
#define BASM_ERR 0x03

#define BASM_PRE 0xe000
#define BASM_TABLE 0xe300
#define BASM_TABLELEN 0x0800
#define BASM_BAI 0xeb00
#define BASM_NAME 0xed00
#define BASM_OUT 0xed10
#define BASM_FILE 0xed20

byte basm_usage()
byte basm_sync(word Ppre)
byte basm_line(word Ppre)
byte basm_unsupported(word Ppre, word Ptext)
byte basm_pass(byte drive)
