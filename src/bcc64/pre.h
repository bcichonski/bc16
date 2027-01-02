// pre.h - PRE, the shared preprocessor of the BC64 toolchain in src/bcc64
// (BASM, BCC, BLINK; issue 118). The bdos libraries come from src/bdos.
//
// Flat build (bc): include after std.b, bdosh.b and rdr.b (PRE reads its lines
// through RDR):
//   #include std.b
//   #include bdosh.b
//   #include rdr.b
//   #include pre.b
// Object build (bc --obj): #include X.b reads X.h and links X.o; pre.b itself
// names the libraries it needs.
// PRE reads a source file through RDR, follows #include, keeps a #define table,
// replaces defined names and hands
// #link, #code, #heap, #codelimit, #stack and #overlay to the caller as events.
//
// State: the context block of PRE_CTX_LEN bytes and the define table area, both
// provided by the caller (fixed
// memory or malloc). The module has no globals and uses no fixed address. The
// RDR context is the first part of
// the PRE context (offset 0), so rdr_lineno(Pctx), rdr_catname(Pctx),
// rdr_error(Pctx, ...) and
// rdr_warning(Pctx, ...) work on a PRE context.
//
// Define table: capacity includes the 128 bytes of heads (the minimum).
// The low 6 bits of the sum of all name bytes select one of 64 word heads.
// Each head points to the newest entry on its chain. Zero ends a chain.
// Entries follow the heads: next address (word), name and value lengths
// (one byte each), name bytes, value bytes. PRE_C_USED includes the heads.
//
// Calls:
//   pre_open(Pctx, Ptable, capacity, drive, Pcatname)
//                         zeroes the context, empties the define table
//                         (capacity bytes at Ptable) and opens the
//                         main file Pcatname (11 characters, as bdio_fnormalize
//                         gives them) on drive through
//                         rdr_open. PRE_OK, or PRE_ERR (printed).
//   pre_objmode(Pctx, on) object-mode include, off after pre_open (BASM never
//   turns it on); call it right after
//                         pre_open. With on = 1, #include X.b (extension B)
//                         reads X.H instead (same drive
//                         search) and pre_next
//                         first returns PRE_EV_LINK with pre_text = X as
//                         spelled in the source (any A:/B:
//                         prefix and the extension left out), while rdr_lineno
//                         / rdr_catname still report the
//                         include line; the next pre_next continues with the
//                         lines of X.H. With no X.H on any drive searched,
//                         X.B is a part of the module (C31): it is read
//                         as any include, with no PRE_EV_LINK; neither file
//                         is "file not found: X.H" at the include line.
//                         Other includes are
//                         unchanged. This is the rule of bc --obj / --tok on
//                         the host (C13, C31).
//   pre_next(Pctx)        handles lines until one is for the caller. The result
//   is:
//                         PRE_LINE          an expanded line is ready:
//                         pre_text, with rdr_lineno / rdr_catname;
//                         PRE_EV_LINK       #link NAME: pre_text holds NAME;
//                         PRE_EV_CODE, PRE_EV_HEAP, PRE_EV_CODELIMIT,
//                         PRE_EV_STACK, PRE_EV_OVERLAY
//                                           pre_value holds X (the BOF ADDR
//                                           kind is
//                                           result - PRE_EV_CODE (0..4));
//                         PRE_EOF           end of the main file;
//                         PRE_ERR           an error was printed, the caller
//                         stops (and calls pre_close).
//   pre_close(Pctx)       closes every file still open (call it after an error
//   too).
//   pre_text(Pctx)        the expanded line or the #link name, NUL-terminated,
//   valid until the next pre_next.
//   pre_value(Pctx)       the 16-bit value of the last #code / #heap /
//   #codelimit / #stack / #overlay event.
//
// Directives: a line whose first non-blank text is # and one of the words
// include, define, link, code, heap, codelimit, stack, overlay, followed by a
// blank or the end of the line. Any other line (an unknown #word too) is
// expanded and passed on.
//   #include NAME.EXT     NAME.EXT is looked up on the main file's drive, then
//   on drive A; with an A: or B:
//                         prefix only on that drive. The file is read next (RDR
//                         include stack, RDR_MAXDEPTH
//                         levels). Not found: "file not found: NAME.EXT".
//   #define NAME value    NAME is an identifier, value the rest of the line
//   without the blanks around it. A
//                         redefinition with another value prints the warning
//                         "redefined: NAME" and the new value
//                         wins. A full table is an error.
//   #link NAME            exactly one identifier.
//   #code X, #heap X, #codelimit X, #stack X, #overlay X
//                         X is hex, with or without 0x, at most 0xffff, never
//                         define-expanded.
// A malformed directive is the error "malformed #word".
//
// Replacement (the #19 rule of bc.py): whole identifier tokens (a letter or _,
// then letters, digits and _) are
// replaced by their value; a token starting with a digit is skipped whole (0x13
// stays); a value is not rescanned;
// nothing is replaced inside "..." strings, inside 'c' char literals or after
// //. There is no exception for asm
// strings. An expanded line longer than PRE_MAXLINE characters is the error
// "expanded line too long".
//
// Diagnostics are RDR's: "NAME.EXT:<decimal line>: error: <text>" (or
// "warning:") for the current line.

#define PRE_OK 0x00
#define PRE_LINE 0x00
#define PRE_EOF 0x01
#define PRE_ERR 0x03
#define PRE_EV_LINK 0x04
#define PRE_EV_CODE 0x05
#define PRE_EV_HEAP 0x06
#define PRE_EV_CODELIMIT 0x07
#define PRE_EV_STACK 0x08
#define PRE_EV_OVERLAY 0x09

#define PRE_MAXLINE 120
#define PRE_CTX_LEN 730
#define PRE_HEADSLEN 128

#define PRE_D_NONE 0
#define PRE_D_INCLUDE 1
#define PRE_D_DEFINE 2
#define PRE_D_LINK 3
#define PRE_D_CODE 4
#define PRE_D_HEAP 5
#define PRE_D_CODELIMIT 6
#define PRE_D_STACK 7
#define PRE_D_OVERLAY 8

#define PRE_CH_TAB 0x09
#define PRE_CH_DQUOTE 0x22
#define PRE_CH_QUOTE 0x27

#define PRE_C_TABLE 580
#define PRE_C_CAP 582
#define PRE_C_USED 584
#define PRE_C_VALUE 586
#define PRE_C_ARGS 588
#define PRE_C_OUTLEN 590
#define PRE_C_OVER 592
#define PRE_C_WORD 594
#define PRE_C_INCNAME 596
#define PRE_C_LINE 608
#define PRE_C_OBJ 729

byte pre_isblank(byte char)
byte pre_isstart(byte char)
byte pre_isident(byte char)
word pre_skipblanks(word Ptext)
word pre_wordend(word Ptext)
word pre_len(word Ptext)
byte pre_isword(word Pword, word len, word Pkey)
// prea.basm compares 0..255 bytes. Zero bytes always compare equal.
byte pre_same(word Pa, word Pb, word len)
byte pre_isplain(byte char)
byte pre_isname(word Pname, word len)
byte pre_say(word Pctx, byte warning, word Ptext, word Pextra, word extraLen)
byte pre_malformed(word Pctx)
word pre_entvalue(word Pentry)
word pre_entnext(word Pentry)
// prea.basm: pre_bucket and pre_find take a name of 1..255 bytes.
// pre_bucket returns the address of the chain head.
// pre_find searches entries written by pre_define and returns the entry or 0.
word pre_bucket(word Ptable, word Pname, word len)
word pre_find(word Ptable, word Pname, word len)
word pre_lookup(word Pctx, word Pname, word len)
byte pre_chain(word Ptable, word Pentry)
byte pre_rechain(word Ptable, word used)
byte pre_emit(word Pctx, word Psrc, word len)
byte pre_expand(word Pctx, word Ptext)
byte pre_directive(word Pctx, word Ptext)
byte pre_define(word Pctx)
byte pre_link(word Pctx)
byte pre_hex(word Pctx)
byte pre_include(word Pctx)
byte pre_objmode(word Pctx, byte on)
byte pre_open(word Pctx, word Ptable, word capacity, byte drive, word Pcatname)
byte pre_next(word Pctx)
byte pre_close(word Pctx)
word pre_text(word Pctx)
word pre_value(word Pctx)
