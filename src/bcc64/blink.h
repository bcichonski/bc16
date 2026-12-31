// blink.h - BLINK.PRG, the linker of the BC64 toolchain (issue 105): NAME.O +
// RUNTIME.O + NEEDs to NAME.PRG, and one X.OVR per overlay module (issue 367).
//
// A bdos program built from the bdos libraries only (no RDR, PRE or BOFW).
// src/blink.py is its specification
// (decision G17): the same module list, roots, layout, linker symbols, fix
// encodings and report numbers, and the
// same bytes in the image.
//   blink [d:]name      links NAME.O (drive d, default the active drive),
//   RUNTIME.O and every module reached through
//                       NEED records into NAME.PRG (attributes R W X) on the
//                       drive of NAME.O. A module X is the file
//                       X.O, searched on that drive, then on A. The extension
//                       of the argument is ignored. No argument
//                       prints the usage. A clean link prints
//                       "blink: NAME -> NAME.PRG, <size> bytes, <kept> sections
//                       kept, <dropped> dropped", then one line per overlay:
//                       "blink: X -> X.OVR, <size> bytes at <address>".
// #stack ADDR is the linker symbol __stack; only the module of F_main has it.
// #overlay ADDR makes its module an overlay: it is laid out from its own
// address, in the same link and with the same names, and it is written to X.OVR
// (attributes R W) beside NAME.PRG. The rest of the program is the root.
// Overlays may share an address. The area of one ends with its 16 KB slot, or
// at the common area; an overlay counts in whole sectors.
// Every error prints "blink: error: <text>" naming the symbol, module or file.
// All of them but disc full are found
// before an output file is touched (pass 1, mark, layout, checks,
// relative-jump ranges). An existing NAME.PRG or X.OVR is an
// error (it is never touched: delete it first). Disc full compares the sectors
// of a file with the gap bdio_fcreate
// chose for it; it and a failed write in pass 2 delete every
// file this run created (BL_V_MADE), nothing else.
// A relative fix whose target is in its own section is checked at the end of
// that section (the distance does not
// depend on the layout); the others are kept and checked after the layout.
//
// Pass 1 reads each object once, in module-list order, from its own sector
// buffer (BL_RBUF, BL_RSECT sectors per
// bdio call; a CODE record is one block copy): names go to one hashed name
// table, each module gets its symbol array (EXTRN k -> name entry) and its
// local-label array (n -> section, offset), each section its size and its
// reference set (fix targets, no repeats).
// Pass 2 re-reads the objects in layout order (the entry, F_main's section,
// then the module/section order), patches
// every CODE record with the fix records after it and writes the image through
// BL_OBUF (BL_RSECT sectors per call). It writes the root first, then each
// overlay in module order, one open output file at a time.
//
// Memory (G2): the code is at 0x4000 and must end below #heap 0x9400 (the build
// asserts it; BLINK ends near 0x9200, so
// about 600 bytes are left); the PRG is at most 32,640 bytes. The B variable
// stack (C2) grows up from the end of the
// image, below 0x9600. The tables are above it:
//   BL_VARS   0x9600  the state of the link (BL_V_*), zeroed at the start, 0x80
//   bytes
//   BL_HASH   0x9680  64 hash chain heads of the name table (words)
//   BL_HDR    0x9700  the 2-byte header of the last record; BL_OUT the output
//   catalog name (12 bytes)
//   BL_REC    0x9720  the content of the last non-CODE record (256 bytes, NUL
//   after the content)
//   BL_CODE   0x9820  the content of the last CODE record (256 bytes)
//   BL_RBUF   0x9920  the read buffer, BL_RSECT sectors; during mark it holds
//   BL_RPT (undefined symbols already
//                     reported, 4 bytes each) and BL_WORK (the work stack, one
//                     byte per section, BL_MAXSEC bytes)
//   BL_MODS   0x9b20  the modules, BL_MLEN bytes each, at most BL_MAXMOD (32)
//   BL_SECS   0xa020  the sections, BL_SLEN bytes each, at most BL_MAXSEC (250;
//   the section index is a byte, 254 at most)
//   BL_SYMS   0xa9e4  the symbol arrays of all modules (words: name entry), up
//   to BL_SYMSEND (1,024 bytes, 512 symbols)
//   BL_LABS   0xade4  the local-label arrays of all modules (3 bytes: section,
//   offset), up to BL_LABSEND (600 bytes,
//                     200 labels)
//   BL_REFS   0xb03c  the reference sets of all sections (words: fix target),
//   growing up, and the relative fixes
//                     (6 bytes: section, tag, offset, target) growing down from
//                     BL_REFSEND, sharing 4,608 bytes;
//                     pass 2 reuses its first BL_BUFLEN bytes as the write
//                     buffer BL_OBUF
//   BL_NAMES  0xc23c  the name table (entries: next, section, module, value,
//   length, name, NUL), up to BL_NAMESEND
//                     (6,596 bytes)
//   BL_OVLS   0xdc00  the overlay of each module, BL_OLEN bytes each, zeroed at
//   the start (128 bytes, up to 0xdc80)
// Program memory ends at 0xf800 (COM_BASE, bdioh.h); the CPU stack is in the
// common area above it.
// The CPU stack holds only return addresses and temporaries.
// #207 moved the tables down by 0x1800 into the code room #211-#214 freed and
// re-sized them (C19) so that BASM2 and BASM
// link on the BC64: modules 17 -> 32, sections 170 -> 250, symbols 256 -> 512
// (512 -> 1,024 bytes), labels 400 -> 200
// (1,200 -> 600 bytes), references and relative fixes 2,880 -> 4,608 bytes,
// names 3,492 -> 6,596 bytes.
// Needs measured with blink.py (modules, sections, symbols, labels, references
// + relative fixes, names):
//   BDOS.SYS   12, 131, 204,  33,  727 + 26, 133 names of 2,575 bytes
//   BLINK      13, 145, 221,  68,  992 + 26, 147 names of 2,745 bytes
//   BASM2      16, 169, 289,  67, 1202 + 26, 171 names of 3,221 bytes
//   BASM       17, 195, 347,  80, 1388 + 26, 197 names of 3,738 bytes
// Measured on the BC64 (#207), linking BASM and BASM2: the B variable stack
// reaches 65 bytes above __end (it has over 4 KB, up to BL_VARS), the CPU
// stack takes less than 96 bytes.
// A full table is the error "too many <what>" and nothing is written.

#define BL_MAXIMAGE 32640
#define BL_DEFCODE 0x4000
#define BL_MINOVL 0x4000
#define BL_RSECT 0x04
#define BL_BUFLEN 0x0200

#define BL_VARS 0x9600
#define BL_VARSLEN 0x0080
#define BL_HASH 0x9680
#define BL_HASHLEN 0x0080
#define BL_HDR 0x9700
#define BL_OUT 0x9710
#define BL_REC 0x9720
#define BL_CODE 0x9820
#define BL_RBUF 0x9920
#define BL_RPT 0x9920
#define BL_MAXRPT 32
#define BL_WORK 0x99a0
#define BL_MODS 0x9b20
#define BL_MLEN 40
#define BL_MAXMOD 32
#define BL_SECS 0xa020
#define BL_SLEN 10
#define BL_MAXSEC 250
#define BL_SYMS 0xa9e4
#define BL_SYMSEND 0xade4
#define BL_LABS 0xade4
#define BL_LABSEND 0xb03c
#define BL_REFS 0xb03c
#define BL_OBUF 0xb03c
#define BL_REFSEND 0xc23c
#define BL_NAMES 0xc23c
#define BL_NAMESEND 0xdc00
#define BL_OVLS 0xdc00
#define BL_OLEN 4
#define BL_OVLSLEN 0x0080

// the state (offsets in BL_VARS are fixed addresses)
#define BL_V_NMOD 0x9600
#define BL_V_NSEC 0x9601
#define BL_V_ERR 0x9602
#define BL_V_INC 0x9603
#define BL_V_FULL 0x9604
#define BL_V_DRIVE 0x9605
#define BL_V_SEC 0x9606
#define BL_V_ENTRY 0x9607
#define BL_V_MAIN 0x9608
#define BL_V_OVF 0x9609
#define BL_V_RH 0x960a
#define BL_V_RDRV 0x960b
#define BL_V_WH 0x960c
#define BL_V_RECLEN 0x960d
#define BL_V_NRPT 0x960e
#define BL_V_KEPT 0x960f
#define BL_V_RPOS 0x9610
#define BL_V_RLEN 0x9612
#define BL_V_OPOS 0x9614
#define BL_V_CODE 0x9616
#define BL_V_END 0x9618
#define BL_V_SIZE 0x961a
#define BL_V_NAMETOP 0x961c
#define BL_V_SYMTOP 0x961e
#define BL_V_LABTOP 0x9620
#define BL_V_REFTOP 0x9622
#define BL_V_ENDE 0x9624
#define BL_V_HEAPE 0x9626
#define BL_V_NAME 0x9628
#define BL_V_WORKTOP 0x962a
#define BL_V_RELBOT 0x962c
#define BL_V_RELSEC 0x962e
#define BL_V_CBASE 0x9630
#define BL_V_STACKE 0x9632
// the current output: its module's list name (BL_OUT is its catalog name)
#define BL_V_ONAME 0x9634
// every output below this number was created by this run (0 NAME.PRG, else the
// module number of an overlay)
#define BL_V_MADE 0x9636
// the ADDR values: 4 bytes per kind (set, module, value word); kind 0 #code, 1
// #heap, 2 #codelimit, 3 #stack
#define BL_V_ADDRS 0x9640
#define BL_V_HEAP 0x9644
#define BL_V_STACK 0x964c
// one byte per module (BL_MAXMOD): 1 when it has #stack
#define BL_V_STKS 0x9650

// a module (BL_MLEN bytes): catalog name X.O (11 characters + NUL, first byte 0
// when the name is over 8 characters),
// list name (15 characters + NUL), drive found, needed by (0xff: the command
// line), first section, section count,
// symbol array, symbol count, label array, label count
#define BL_M_CAT 0
#define BL_M_NAME 12
#define BL_M_DRV 28
#define BL_M_BY 29
#define BL_M_SEC0 30
#define BL_M_NSEC 31
#define BL_M_SYM 32
#define BL_M_NSYM 34
#define BL_M_LAB 36
#define BL_M_NLAB 38

// an overlay (BL_OLEN bytes): address (0: the module is in the root), size of
// its kept sections
#define BL_O_ADDR 0
#define BL_O_SIZE 2

// a section (BL_SLEN bytes): module, flags, size, address, reference set,
// reference count
#define BL_S_MOD 0
#define BL_S_FLG 1
#define BL_S_SIZE 2
#define BL_S_ADDR 4
#define BL_S_REF 6
#define BL_S_NREF 8
#define BL_F_ABS 0x01
#define BL_F_KEPT 0x02
#define BL_F_PLACED 0x04

// a name entry: chain, section (BL_NONE undefined, BL_ABSOLUTE no section),
// module (0xff the linker), value, length, name
#define BL_N_NEXT 0
#define BL_N_SEC 2
#define BL_N_MOD 3
#define BL_N_VAL 4
#define BL_N_LEN 6
#define BL_N_NAME 7
#define BL_NONE 0xff
#define BL_ABSOLUTE 0xfe
#define BL_LINKER 0xff

// BOF v1 record tags (G15)
#define BL_T_HEADER 0xb0
// the version byte of a header: 02 is read, 01 (legacy layout) named
#define BL_BOF_VERSION 0x02
#define BL_BOF_LEGACY 0x01
#define BL_T_EXTRN 0xee
#define BL_T_NEED 0xde
#define BL_T_ADDR 0xad
#define BL_T_SECTSTAT 0x55
#define BL_T_SECTABS 0x5a
#define BL_T_GLOBL 0x91
#define BL_T_CODE 0xc0
#define BL_T_LABEL 0x1a
#define BL_T_ABS 0xab
#define BL_T_ABS16 0xf1
#define BL_T_REL15 0xf2
#define BL_T_HI8 0xf8
#define BL_T_LO8 0xf9
#define BL_T_REL7 0xfa
#define BL_T_HILO 0xfb
#define BL_T_END 0xed

byte blink_usage()
word blink_mod(byte mi)
word blink_sec(byte s)
word blink_ovl(byte mi)
byte blink_mname(byte mi)
byte blink_owner(byte mi)
byte blink_tname(byte mi, word t)
byte blink_putout()
byte blink_fail(word Ptext, byte mi, word a, word b, word c, word d)
byte blink_err2(word Ptext, byte mi, word a, word b)
byte blink_err(word Ptext, byte mi)
byte blink_many(word Pwhat)
word blink_kind(byte kind)
byte blink_enter(byte drive)
byte blink_leave(byte entry, byte drive)
byte blink_ropen(byte drive, word Pcat)
byte blink_rclose()
byte blink_rget(word Pdest, word n)
byte blink_rrec()
word blink_name(word Pname)
byte blink_addmod(word Pname, byte by)
byte blink_define(word Pname, byte mi, byte s, word value)
byte blink_addref(byte s, word t)
byte blink_fix(byte tag, byte s, byte o, word t)
byte blink_rel(word R, word P)
byte blink_relcut(byte mi)
byte blink_label(byte mi, byte s)
byte blink_addovl(byte mi, word addr)
byte blink_addr(byte mi)
byte blink_pass1(byte mi)
byte blink_tsec(byte mi, word t)
word blink_taddr(byte mi, word t)
byte blink_keep(byte s)
byte blink_undef(byte mi, word t)
byte blink_mark()
byte blink_mainmod()
byte blink_place(byte s)
byte blink_layout()
byte blink_inovl(byte mi, byte kind, word bytes)
byte blink_ckovl(byte mi)
byte blink_check()
byte blink_owrite(byte sectors)
byte blink_oput(word P, word n)
byte blink_patch(byte tag, word P, word a, word p, byte mi, word t)
byte blink_fixes(byte tag, byte mi, word pbase)
byte blink_emit(byte mi, byte only)
byte blink_isout(byte o)
byte blink_setout(byte o)
byte blink_undo()
byte blink_root()
byte blink_write(byte o)
byte blink_pass2()
byte blink_repovl()
byte blink_lsym(word Pname, word Pcell)
