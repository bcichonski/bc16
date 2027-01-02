#include blink.h
#link stdio

#code 0x4000
#heap 0x9400

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h

byte blink_usage()
{
    printusage("blink: link NAME.O, RUNTIME.O and the modules they need to "
        "NAME.PRG",
        "usage: blink [d:]name",
        "objects are searched on drive d (default: the active drive), "
        "then on A");
}

word blink_mod(byte mi)
{
    return BL_MODS + (mi * BL_MLEN);
}

word blink_sec(byte s)
{
    return BL_SECS + (s * BL_SLEN);
}

word blink_ovl(byte mi)
{
    return BL_OVLS + (mi * BL_OLEN);
}

byte blink_mname(byte mi)
{
    puts(blink_mod(mi) + BL_M_NAME);
}

byte blink_owner(byte mi)
{
    if(mi = BL_LINKER)
    {
        return puts("the linker");
    }
    puts("module ");
    blink_mname(mi);
}

byte blink_tname(byte mi, word t)
{
    //the readable name of fix target t: the symbol, or "MODULE label n" /
    //"MODULE symbol k"
    word M;
    word P;

    M <- blink_mod(mi);
    if(t & 0x8000)
    {
        blink_mname(mi);
        puts(" label ");
        return putdecw(t & 0x7fff);
    }
    if(t >= (#(M + BL_M_NSYM)))
    {
        blink_mname(mi);
        puts(" symbol ");
        return putdecw(t);
    }
    P <- #(M + BL_M_SYM);
    puts((#(P + (t << 1))) + BL_N_NAME);
}

byte blink_putout()
{
    //prints the current output file, NAME.EXT
    puts(#(BL_V_ONAME));
    putc('.');
    puts(BL_OUT + 8);
}

byte blink_fail(word Ptext, byte mi, word a, word b, word c, word d)
{
    //prints "blink: error: " and Ptext with: % the name of module mi; * the
    //current output file; each of @
    //(decimal), $ (hex), & (string),
    //^ (the name of fix target a of module mi) and ~ (the owner module a) takes
    //the next of a, b, c, d
    byte char;
    byte used;

    poke8(BL_V_ERR, 1);
    puts("blink: error: ");
    char <- peek8(Ptext);
    while(char)
    {
        used <- 1;
        if(char = '@')
        {
            putdecw(a);
        }
        else if(char = '$')
        {
            putw(a);
        }
        else if(char = '&')
        {
            puts(a);
        }
        else if(char = '^')
        {
            blink_tname(mi, a);
        }
        else if(char = '~')
        {
            blink_owner(a);
        }
        else
        {
            used <- 0;
            if(char = '%')
            {
                blink_mname(mi);
            }
            else if(char = '*')
            {
                blink_putout();
            }
            else
            {
                putc(char);
            }
        }
        if(used)
        {
            a <- b;
            b <- c;
            c <- d;
        }
        Ptext <- Ptext + 1;
        char <- peek8(Ptext);
    }
    putnl();
}

byte blink_err2(word Ptext, byte mi, word a, word b)
{
    //the short calls keep the code small
    blink_fail(Ptext, mi, a, b, 0, 0);
}

byte blink_err(word Ptext, byte mi)
{
    blink_fail(Ptext, mi, 0, 0, 0, 0);
}

byte blink_many(word Pwhat)
{
    //a full table: reported once, pass 1 stops
    if(peek8(BL_V_FULL) = 0)
    {
        blink_err2("too many &", 0, Pwhat, 0);
    }
    poke8(BL_V_FULL, 1);
}

word blink_kind(byte kind)
{
    if(kind = 0)
    {
        return "#code";
    }
    if(kind = 1)
    {
        return "#heap";
    }
    if(kind = 2)
    {
        return "#codelimit";
    }
    return "#stack";
}

byte blink_enter(byte drive)
{
    //selects the drive silently, returns the drive that was active
    byte entry;

    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    return entry;
}

byte blink_leave(byte entry, byte drive)
{
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }
}

byte blink_ropen(byte drive, word Pcat)
{
    //opens an object for reading (sector mode); returns 1, or 0 when it is not
    //there
    byte entry;
    byte handle;

    entry <- blink_enter(drive);
    handle <- bdio_fbinopenr(Pcat, BDIO_FOPEN_MODE_SECTOR);
    blink_leave(entry, drive);
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return 0;
    }
    poke8(BL_V_RH, handle);
    poke8(BL_V_RDRV, drive);
    poke16(BL_V_RPOS, 0);
    poke16(BL_V_RLEN, 0);
    return 1;
}

byte blink_rclose()
{
    byte entry;
    byte drive;

    drive <- peek8(BL_V_RDRV);
    entry <- blink_enter(drive);
    bdio_fclose(peek8(BL_V_RH));
    blink_leave(entry, drive);
}

byte blink_rget(word Pdest, word n)
{
    //copies the next n bytes of the open object to Pdest; returns 0 at the end
    //of the file
    word chunk;
    word pos;
    word got;
    byte entry;
    byte drive;

    while(n)
    {
        pos <- #(BL_V_RPOS);
        if(pos = (#(BL_V_RLEN)))
        {
            drive <- peek8(BL_V_RDRV);
            entry <- blink_enter(drive);
            got <- bdio_fbinread(peek8(BL_V_RH), BL_RBUF, BL_RSECT);
            blink_leave(entry, drive);
            got <- got & 0xff;
            if(got = 0)
            {
                return 0;
            }
            pos <- 0;
            poke16(BL_V_RLEN, got << 7);
        }
        chunk <- (#(BL_V_RLEN)) - pos;
        if(n < chunk)
        {
            chunk <- n;
        }
        memcpy(BL_RBUF + pos, Pdest, chunk);
        poke16(BL_V_RPOS, pos + chunk);
        Pdest <- Pdest + chunk;
        n <- n - chunk;
    }
    return 1;
}

byte blink_rrec()
{
    //reads the next record: its content to BL_REC, NUL after it; returns the
    //tag, 0 at the end
    byte tag;
    byte len;

    if(blink_rget(BL_HDR, 2) = 0)
    {
        return 0;
    }
    tag <- peek8(BL_HDR);
    len <- peek8(BL_HDR + 1);
    if(blink_rget(BL_REC, len) = 0)
    {
        return 0;
    }
    poke8(BL_REC + len, 0);
    poke8(BL_V_RECLEN, len);
    return tag;
}

word blink_name(word Pname)
{
    //the entry of the NUL-terminated name, added (undefined) when new
    word len;
    word h;
    word P;
    word E;
    byte c;

    len <- 0;
    h <- 0;
    c <- peek8(Pname);
    while(c)
    {
        h <- h + c;
        len <- len + 1;
        c <- peek8(Pname + len);
    }
    P <- BL_HASH + ((h & 0x3f) << 1);
    E <- #(P);
    while(E)
    {
        if(peek8(E + BL_N_LEN) = len)
        {
            if(strncmp(E + BL_N_NAME, Pname, len) = STRCMP_EQ)
            {
                return E;
            }
        }
        E <- #(E + BL_N_NEXT);
    }
    E <- #(BL_V_NAMETOP);
    if((E + len + BL_N_NAME + 1) > BL_NAMESEND)
    {
        blink_many("names");
        //a scratch entry that is thrown away
        E <- BL_CODE;
        len <- 0;
    }
    else
    {
        poke16(E + BL_N_NEXT, #(P));
        poke16(P, E);
        poke16(BL_V_NAMETOP, E + BL_N_NAME + len + 1);
    }
    poke8(E + BL_N_SEC, BL_NONE);
    poke8(E + BL_N_MOD, BL_LINKER);
    poke16(E + BL_N_VAL, 0);
    poke8(E + BL_N_LEN, len);
    memcpy(Pname, E + BL_N_NAME, len);
    poke8(E + BL_N_NAME + len, 0);
    return E;
}

byte blink_addmod(word Pname, byte by)
{
    //appends module Pname (upper case) to the list unless it is listed
    byte n;
    byte i;
    byte len;
    word M;

    n <- peek8(BL_V_NMOD);
    i <- 0;
    while(i < n)
    {
        if(strncmp(blink_mod(i) + BL_M_NAME, Pname, 15) = STRCMP_EQ)
        {
            return 0;
        }
        i <- i + 1;
    }
    if(n >= BL_MAXMOD)
    {
        return blink_many("modules");
    }
    M <- blink_mod(n);
    mzero(M, BL_MLEN);
    len <- strnlen8(Pname, 255);
    if(len > 15)
    {
        memcpy(Pname, M + BL_M_NAME, 15);
    }
    else
    {
        memcpy(Pname, M + BL_M_NAME, len);
    }
    mfill(M, 11, ' ');
    if((len > 0) && (len <= 8))
    {
        memcpy(Pname, M, len);
        poke8(M + 8, 'O');
    }
    else
    {
        poke8(M, 0);
    }
    poke8(M + BL_M_BY, by);
    poke8(BL_V_NMOD, n + 1);
}

#include blinklay.b
byte blink_patch(byte tag, word P, word a, word p, byte mi, word t)
{
    //applies one fix at P: target address a, placeholder address p (blink.py
    //_patch, G5 sign-magnitude)
    word limit;
    word value;
    byte neg;

    if(tag = BL_T_ABS16)
    {
        poke8(P, a >> 8);
        return poke8(P + 1, a);
    }
    if(tag = BL_T_HI8)
    {
        return poke8(P, a >> 8);
    }
    if(tag = BL_T_LO8)
    {
        return poke8(P, a);
    }
    if(tag = BL_T_HILO)
    {
        poke8(P, a >> 8);
        return poke8(P + 2, a);
    }
    //the distance a - p after this step; its sign comes from the comparison,
    //because two areas can be more than 32 KB apart
    if(tag = BL_T_REL7)
    {
        a <- a + 1;
        limit <- 0x7f;
    }
    else
    {
        p <- p + 1;
        limit <- 0x7fff;
    }
    neg <- a < p;
    if(neg)
    {
        value <- p - a;
    }
    else
    {
        value <- a - p;
    }
    if(value > limit)
    {
        if(P)
        {
            blink_err2("relative jump to ^ out of range (used by module %)",
                mi, t, 0);
        }
        return 1;
    }
    if(P = 0)
    {
        return 0;
    }
    if(neg)
    {
        value <- value | (limit + 1);
    }
    if(tag = BL_T_REL7)
    {
        return poke8(P, value);
    }
    poke8(P, value >> 8);
    poke8(P + 1, value);
}

byte blink_fixes(byte tag, byte mi, word pbase)
{
    //applies the fix record in BL_REC to the CODE record in BL_CODE, placed at
    //address pbase
    byte len;
    byte i;
    byte o;
    word t;

    len <- peek8(BL_V_RECLEN);
    i <- 0;
    while(i < len)
    {
        o <- peek8(BL_REC + i);
        if(tag <= BL_T_REL15)
        {
            t <- (peek8(BL_CODE + o) << 8) | peek8(BL_CODE + o + 1);
            i <- i + 1;
        }
        else
        {
            t <- (peek8(BL_REC + i + 1) << 8) | peek8(BL_REC + i + 2);
            i <- i + 3;
        }
        blink_patch(tag, BL_CODE + o, blink_taddr(mi, t), pbase + o, mi, t);
    }
}

byte blink_emit(byte mi, byte only)
{
    //pass 2 for module mi: writes section only, or (only = BL_NONE) every
    //placed section but the entry and F_main's
    word M;
    word S;
    word soff;
    word pbase;
    byte tag;
    byte len;
    byte cur;
    byte out;
    byte pend;
    byte plen;
    byte done;
    byte flags;

    if(peek8(BL_V_ERR))
    {
        return 0;
    }
    M <- blink_mod(mi);
    if(blink_ropen(peek8(M + BL_M_DRV), M) = 0)
    {
        blink_err("cannot read %.O", mi);
        return 0;
    }
    blink_rrec();
    cur <- peek8(M + BL_M_SEC0) - 1;
    out <- 0;
    pend <- 0;
    plen <- 0;
    soff <- 0;
    pbase <- 0;
    done <- 0;
    while(done = 0)
    {
        tag <- blink_rrec();
        len <- peek8(BL_V_RECLEN);
        if(tag >= BL_T_ABS16)
        {
            if(pend)
            {
                blink_fixes(tag, mi, pbase);
            }
        }
        else
        {
            if(pend)
            {
                blink_oput(BL_CODE, plen);
                pend <- 0;
            }
            if((tag = BL_T_SECTSTAT) || (tag = BL_T_SECTABS))
            {
                cur <- cur + 1;
                soff <- 0;
                S <- blink_sec(cur);
                flags <- peek8(S + BL_S_FLG);
                out <- 0;
                if(flags & BL_F_PLACED)
                {
                    if(only = BL_NONE)
                    {
                        out <- (cur != peek8(BL_V_ENTRY)) &&
                            (cur != peek8(BL_V_MAIN));
                    }
                    else
                    {
                        out <- cur = only;
                        if(cur > only)
                        {
                            done <- 1;
                        }
                    }
                }
            }
            if(tag = BL_T_CODE)
            {
                if(out)
                {
                    memcpy(BL_REC, BL_CODE, len);
                    pend <- 1;
                    plen <- len;
                    pbase <- (#(S + BL_S_ADDR)) + soff;
                }
                soff <- soff + len;
            }
            if((tag = BL_T_END) || (tag = 0))
            {
                done <- 1;
            }
        }
    }
    blink_rclose();
}

byte blink_isout(byte o)
{
    //TRUE when output o is written: 0 is NAME.PRG, o > 0 is the overlay of
    //module o (module 0, RUNTIME, is never one); an empty overlay has no file
    if(o = 0)
    {
        return TRUE;
    }
    return (#(blink_ovl(o) + BL_O_SIZE)) != 0;
}

byte blink_setout(byte o)
{
    //makes output o the current one: BL_OUT and BL_V_ONAME
    word Pname;

    Pname <- #(BL_V_NAME);
    if(o)
    {
        Pname <- blink_mod(o) + BL_M_NAME;
        memcpy("OVR", BL_OUT + 8, 4);
    }
    else
    {
        memcpy("PRG", BL_OUT + 8, 4);
    }
    poke16(BL_V_ONAME, Pname);
    memcpy(Pname - BL_M_NAME + BL_M_CAT, BL_OUT, 8);
}

byte blink_undo()
{
    //deletes the files this run created: every output below BL_V_MADE
    byte entry;
    byte drive;
    byte o;

    drive <- peek8(BL_V_DRIVE);
    o <- 0;
    while(o < peek8(BL_V_MADE))
    {
        if(blink_isout(o))
        {
            blink_setout(o);
            entry <- blink_enter(drive);
            bdio_fdelete(BL_OUT);
            blink_leave(entry, drive);
        }
        o <- o + 1;
    }
}

byte blink_root()
{
    //the sections of the root in image order
    byte n;
    byte mi;
    byte s;

    blink_emit(0, peek8(BL_V_ENTRY));
    s <- peek8(BL_V_MAIN);
    if(s != peek8(BL_V_ENTRY))
    {
        blink_emit(peek8(blink_sec(s) + BL_S_MOD), s);
    }
    n <- peek8(BL_V_NMOD);
    mi <- 0;
    while(mi < n)
    {
        if((#(blink_ovl(mi) + BL_O_ADDR)) = 0)
        {
            blink_emit(mi, BL_NONE);
        }
        mi <- mi + 1;
    }
}

byte blink_write(byte o)
{
    //creates and writes output o; on an error the caller deletes the files
    byte entry;
    byte drive;
    byte result;
    byte handle;
    byte attribs;
    byte n;
    word size;
    word pos;
    word gap;
    word need;

    blink_setout(o);
    attribs <- BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE;
    if(o)
    {
        size <- #(blink_ovl(o) + BL_O_SIZE);
    }
    else
    {
        size <- #(BL_V_SIZE);
        attribs <- attribs | BDIO_FILE_ATTRIB_EXEC;
    }
    drive <- peek8(BL_V_DRIVE);
    entry <- blink_enter(drive);
    result <- bdio_fcreate(BL_OUT, attribs);
    //the gap bdio_fcreate chose: its first sector is the new entry's, the next
    //free one is in FREETRACK/FREESECT
    pos <- #(BDIO_VAR_FCAT_GAPEND);
    gap <- ((pos >> 8) << 4) + (pos & 0x0f) + 1 -
        ((peek8(BDIO_VAR_FCAT_FREETRACK) << 4) +
        peek8(BDIO_VAR_FCAT_FREESECT));
    blink_leave(entry, drive);
    need <- (size + 127) >> 7;
    if(result = BDIO_FCREATE_FNAME_FOUND)
    {
        //an existing file is never touched
        return blink_err("* exists, delete it first", 0);
    }
    if(result = BDIO_FCREATE_OK)
    {
        poke8(BL_V_MADE, o + 1);
    }
    else
    {
        gap <- 0;
        if(result != BDIO_FILE_DISC_FULL)
        {
            return blink_err("cannot create *", 0);
        }
    }
    if(gap < need)
    {
        return blink_err2("disc full: * needs @ sectors, the largest free gap "
            "is @", 0, need, gap);
    }
    entry <- blink_enter(drive);
    handle <- bdio_fbinopenw(BL_OUT, BDIO_FOPEN_MODE_SECTOR);
    blink_leave(entry, drive);
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return blink_err("cannot create *", 0);
    }
    poke8(BL_V_WH, handle);
    poke16(BL_V_OPOS, 0);

    if(o)
    {
        blink_emit(o, BL_NONE);
    }
    else
    {
        blink_root();
    }
    pos <- #(BL_V_OPOS);
    if(pos)
    {
        n <- (pos + 127) >> 7;
        mzero(BL_OBUF + pos, (n << 7) - pos);
        blink_owrite(n);
    }

    entry <- blink_enter(drive);
    result <- bdio_fclose(handle);
    blink_leave(entry, drive);
    if((result != handle) && (peek8(BL_V_ERR) = 0))
    {
        blink_err("cannot write *", 0);
    }
}

byte blink_pass2()
{
    //writes NAME.PRG, then each overlay in module order; an error deletes the
    //files created so far
    byte n;
    byte o;

    //an existing X.OVR is found before the first file is created
    n <- peek8(BL_V_NMOD);
    o <- 1;
    while(o < n)
    {
        if(blink_isout(o))
        {
            blink_setout(o);
            if(blink_ropen(peek8(BL_V_DRIVE), BL_OUT))
            {
                blink_rclose();
                return blink_err("* exists, delete it first", 0);
            }
        }
        o <- o + 1;
    }
    o <- 0;
    while((o < n) && (peek8(BL_V_ERR) = 0))
    {
        if(blink_isout(o))
        {
            blink_write(o);
        }
        o <- o + 1;
    }
    if(peek8(BL_V_ERR))
    {
        blink_undo();
    }
}

byte blink_repovl()
{
    //the report line of each overlay
    byte n;
    byte o;
    word O;

    n <- peek8(BL_V_NMOD);
    o <- 1;
    while(o < n)
    {
        O <- blink_ovl(o);
        if(#(O + BL_O_ADDR))
        {
            puts("blink: ");
            blink_mname(o);
            puts(" -> ");
            if(blink_isout(o))
            {
                blink_setout(o);
                blink_putout();
            }
            else
            {
                puts("no file");
            }
            puts(", ");
            putdecw(#(O + BL_O_SIZE));
            puts(" bytes at ");
            putw(#(O + BL_O_ADDR));
            putnl();
        }
        o <- o + 1;
    }
}

byte blink_lsym(word Pname, word Pcell)
{
    //linker symbol Pname; the cell at Pcell gets its name entry
    word E;

    E <- blink_name(Pname);
    poke8(E + BL_N_SEC, BL_ABSOLUTE);
    poke16(Pcell, E);
}

byte main()
{
    word Pargs;
    word P;
    word d;
    byte c;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        blink_usage();
        return 0;
    }

    mzero(BL_VARS, BL_VARSLEN + BL_HASHLEN);
    mzero(BL_OVLS, BL_OVLSLEN);
    poke8(BL_V_ENTRY, BL_NONE);
    poke8(BL_V_MAIN, BL_NONE);
    poke16(BL_V_NAMETOP, BL_NAMES);
    poke16(BL_V_SYMTOP, BL_SYMS);
    poke16(BL_V_LABTOP, BL_LABS);
    poke16(BL_V_REFTOP, BL_REFS);
    poke16(BL_V_RELBOT, BL_REFSEND);
    poke16(BL_V_RELSEC, BL_REFSEND);

    d <- getdrive(Pargs);
    if(d & DRIVEPRESENT)
    {
        Pargs <- Pargs + 2;
    }
    poke8(BL_V_DRIVE, d);
    P <- Pargs;
    c <- peek8(P);
    while(c && (c != ' ') && (c != '.'))
    {
        P <- P + 1;
        c <- peek8(P);
    }
    poke8(P, NULLCHAR);

    //the linker symbols
    blink_lsym("__end", BL_V_ENDE);
    blink_lsym("__heap", BL_V_HEAPE);
    blink_lsym("__stack", BL_V_STACKE);

    blink_addmod("RUNTIME", BL_LINKER);
    blink_addmod(Pargs, BL_LINKER);
    P <- blink_mod(peek8(BL_V_NMOD) - 1);
    poke16(BL_V_NAME, P + BL_M_NAME);

    c <- 0;
    while((c < peek8(BL_V_NMOD)) && (peek8(BL_V_FULL) = 0))
    {
        blink_pass1(c);
        c <- c + 1;
    }
    if((peek8(BL_V_INC) = 0) && (peek8(BL_V_FULL) = 0))
    {
        blink_mark();
        blink_mainmod();
        blink_layout();
        blink_check();
    }
    if(peek8(BL_V_ERR))
    {
        return 0;
    }

    blink_pass2();
    if(peek8(BL_V_ERR))
    {
        return 0;
    }
    puts("blink: ");
    puts(#(BL_V_NAME));
    puts(" -> ");
    puts(#(BL_V_NAME));
    puts(".PRG, ");
    putdecw(#(BL_V_SIZE));
    puts(" bytes, ");
    putdecw(peek8(BL_V_KEPT));
    puts(" sections kept, ");
    putdecw(peek8(BL_V_NSEC) - peek8(BL_V_KEPT));
    putsnl(" dropped");
    blink_repovl();
}
