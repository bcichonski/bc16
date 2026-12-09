// rdr.h - RDR, the shared line reader of the BC64 toolchain in src/bcc64 (BASM,
// BCC, BLINK; issue 118). The bdos libraries come from src/bdos.
//
// Flat build (bc): include after std.b and bdosh.b (they bring stdio.b and the
// bdio wrappers):
//   #include std.b
//   #include bdosh.b
//   #include rdr.b
// Object build (bc --obj): #include X.b reads X.h and links X.o; rdr.b itself
// names the libraries it needs.
// RDR reads TextEd files (records "<number> <text>" ended by 0x13) and plain
// line files (lines ended by 0x0a,
// 0x0d or 0x13; 0x0d 0x0a is one line end) record by record, with an include
// stack of RDR_MAXDEPTH levels
// (the main file counts as level 1, so 3 read handles).
//
// State: only the context block of RDR_CTX_LEN bytes that the caller provides
// (fixed memory or malloc).
// The module has no globals and uses no fixed address.
//
// Calls (every result is one of RDR_OK, RDR_EOF, RDR_NOTFOUND, RDR_ERR):
//   rdr_open(Pctx, drive, Pcatname)   zeroes the context, opens the main file
//   Pcatname (11 characters, as
//                                     bdio_fnormalize gives them) on drive.
//                                     RDR_OK, or RDR_ERR (printed).
//   rdr_push(Pctx, drive, Pcatname)   include: opens another file on drive as
//   the next level. RDR_OK;
//                                     RDR_NOTFOUND (nothing printed, so the
//                                     caller can try another drive and
//                                     then print rdr_notfound); RDR_ERR
//                                     (printed): too many levels, or any
//                                     other open failure.
//   rdr_next(Pctx)                    next line. RDR_OK: a line is ready.
//   RDR_EOF: end of the whole stack.
//                                     RDR_ERR (printed): line longer than
//                                     RDR_MAXLINE characters.
//                                     At the end of an included file it pops to
//                                     the line after the include.
//   rdr_close(Pctx)                   closes every handle still open (call it
//   after an error too).
//   rdr_text(Pctx)                    the line text, NUL-terminated, valid
//   until the next rdr_next.
//   rdr_lineno(Pctx)                  its line number (the record number of a
//   TextEd file, 1, 2, 3 ... of a
//                                     plain file).
//   rdr_catname(Pctx)                 the 11-character catalog name
//   (NUL-terminated) of the file the line came
//                                     from, as it was given to rdr_open or
//                                     rdr_push.
//   rdr_depth(Pctx)                   number of levels open now (0 = nothing).
//   rdr_maindrive(Pctx)               the drive of the main file.
//   rdr_error(Pctx, Ptext)            prints NAME.EXT:<line>: error: <text> for
//   the current line.
//   rdr_warning(Pctx, Ptext)          the same with "warning:".
//   rdr_notfound(Pctx, Pcatname)      prints the error "file not found:
//   NAME.EXT" for the current line.
//
// Diagnostics are lines "NAME.EXT:<decimal line>: error: <text>" (or
// "warning:"). NAME.EXT is the catalog
// name without the padding: the name, then "." and the extension when the
// extension is not blank ("MAIN    TXT"
// gives "MAIN.TXT", "MAIN       " gives "MAIN"). The line is the current line
// of the file that holds it; for a
// failure while opening a file it is the including file and its line (line 0
// for the main file).
//
// Drives: before each bdio call on a file RDR selects the file's drive
// silently, and it restores the drive that
// was active on entry. It never re-reads the catalog.
//
// A texted file is recognised from its first line (1 to 5 digits, a space,
// ended by 0x13); every other file is
// plain. A file ends at the first 0x00 byte or at its end. Texted records with
// no valid number or no text are
// skipped, as in TextEd. A line longer than RDR_MAXLINE characters is an error,
// never cut.

#define RDR_OK 0x00
#define RDR_EOF 0x01
#define RDR_NOTFOUND 0x02
#define RDR_ERR 0x03

#define RDR_MAXDEPTH 3
#define RDR_MAXLINE 80
#define RDR_BUFLEN 0x80
#define RDR_RECEND 0x13
#define RDR_CTX_LEN 580

#define RDR_C_DEPTH 0
#define RDR_C_MAINDRIVE 1
#define RDR_C_LINENO 3
#define RDR_C_NAME 5
#define RDR_C_TEXT 18
#define RDR_C_LEVELS 100

#define RDR_LEVEL_LEN 160
#define RDR_L_HANDLE 0
#define RDR_L_DRIVE 1
#define RDR_L_TEXTED 2
#define RDR_L_EOF 3
#define RDR_L_LINE 4
#define RDR_L_POS 6
#define RDR_L_LEN 7
#define RDR_L_SKIPLF 8
#define RDR_L_NAME 10
#define RDR_L_BUF 32

word rdr_level(word Pctx, byte index)
byte rdr_putname(word Pcatname)
byte rdr_diag(word Pcatname, word line, word Pkind, word Ptext)
word rdr_fill(word Plvl)
byte rdr_detect(word Plvl)
byte rdr_closelevel(word Plvl)
byte rdr_openlevel(word Pctx, byte index, byte drive, word Pcatname)
byte rdr_readline(word Pctx, word Plvl)
byte rdr_open(word Pctx, byte drive, word Pcatname)
byte rdr_push(word Pctx, byte drive, word Pcatname)
byte rdr_next(word Pctx)
byte rdr_close(word Pctx)
word rdr_text(word Pctx)
word rdr_lineno(word Pctx)
word rdr_catname(word Pctx)
byte rdr_depth(word Pctx)
byte rdr_maindrive(word Pctx)
byte rdr_error(word Pctx, word Ptext)
byte rdr_warning(word Pctx, word Ptext)
byte rdr_notfound(word Pctx, word Pcatname)
