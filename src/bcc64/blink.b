#include blink.h
#link stdio

#code 0x6000
#heap 0xb400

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

byte blink_fail(word Ptext, byte mi, word a, word b, word c, word d)
{
    //prints "blink: error: " and Ptext with: % the name of module mi; each of @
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

byte blink_many(word Pwhat)
{
    //a full table: reported once, pass 1 stops
    if(peek8(BL_V_FULL) = 0)
    {
        blink_fail("too many &", 0, Pwhat, 0, 0, 0);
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
    return "#codelimit";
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

byte blink_define(word Pname, byte mi, byte s, word value)
{
    //a global of module mi in section s (BL_ABSOLUTE: the value itself); a
    //second definition is an error
    word E;
    byte m;

    E <- blink_name(Pname);
    if(peek8(E + BL_N_SEC) != BL_NONE)
    {
        m <- peek8(E + BL_N_MOD);
        if(m = mi)
        {
            return blink_fail("duplicate symbol &: defined twice in module %",
                mi, E + BL_N_NAME, 0, 0, 0);
        }
        return blink_fail("duplicate symbol &: defined by ~ and module %", mi,
            E + BL_N_NAME, m, 0, 0);
    }
    poke8(E + BL_N_SEC, s);
    poke8(E + BL_N_MOD, mi);
    poke16(E + BL_N_VAL, value);
}

byte blink_addref(byte s, word t)
{
    //adds fix target t to the reference set of section s (the last section, so
    //its set ends at BL_V_REFTOP)
    word S;
    word P;
    word end;

    S <- blink_sec(s);
    P <- #(S + BL_S_REF);
    end <- #(BL_V_REFTOP);
    while(P < end)
    {
        if((#(P)) = t)
        {
            return 0;
        }
        P <- P + 2;
    }
    if((end + 2) > (#(BL_V_RELBOT)))
    {
        return blink_many("references");
    }
    poke16(end, t);
    poke16(BL_V_REFTOP, end + 2);
    poke16(S + BL_S_NREF, (#(S + BL_S_NREF)) + 1);
}

byte blink_fix(byte tag, byte s, byte o, word t)
{
    //fix target t at offset o of the last CODE record of section s: a
    //reference, and a relative fix is also stored
    //(6 bytes: section, tag, offset in the section, target) in the list that
    //grows down from BL_REFSEND
    word P;

    blink_addref(s, t);
    if((tag = BL_T_REL15) || (tag = BL_T_REL7))
    {
        P <- (#(BL_V_RELBOT)) - 6;
        if(P < (#(BL_V_REFTOP)))
        {
            return blink_many("relative jumps");
        }
        poke8(P, s);
        poke8(P + 1, tag);
        poke16(P + 2, (#(BL_V_CBASE)) + o);
        poke16(P + 4, t);
        poke16(BL_V_RELBOT, P);
    }
}

byte blink_rel(word R, word P)
{
    //the stored relative fix at R against the addresses known now: 1 when out
    //of range (P: reported)
    word S;
    word t;
    byte mi;

    S <- blink_sec(peek8(R));
    mi <- peek8(S + BL_S_MOD);
    t <- #(R + 4);
    return blink_patch(peek8(R + 1), P, blink_taddr(mi, t),
        (#(S + BL_S_ADDR)) + (#(R + 2)), mi, t);
}

byte blink_relcut(byte mi)
{
    //at the end of a section: drops its relative fixes to a target in the same
    //section that are in range (the
    //distance does not depend on the layout); the others stay for the check
    //after the layout
    word R;
    word W;
    byte s;

    R <- #(BL_V_RELSEC);
    W <- R;
    while(R > (#(BL_V_RELBOT)))
    {
        R <- R - 6;
        s <- peek8(R);
        if((blink_tsec(mi, #(R + 4)) != s) || blink_rel(R, 0))
        {
            W <- W - 6;
            memcpy(R, W, 6);
        }
    }
    poke16(BL_V_RELBOT, W);
    poke16(BL_V_RELSEC, W);
}

byte blink_label(byte mi, byte s)
{
    //LABEL n: local label n of module mi is at the current offset of section s
    word M;
    word n;
    word nlab;
    word base;
    word P;

    M <- blink_mod(mi);
    n <- (peek8(BL_REC) << 8) | peek8(BL_REC + 1);
    base <- #(M + BL_M_LAB);
    nlab <- #(M + BL_M_NLAB);
    if(n >= nlab)
    {
        P <- base + ((n + 1) * 3);
        if((P > BL_LABSEND) || (n >= 0x2000))
        {
            return blink_many("labels");
        }
        mfill(base + (nlab * 3), (n + 1 - nlab) * 3, BL_NONE);
        poke16(M + BL_M_NLAB, n + 1);
        poke16(BL_V_LABTOP, P);
    }
    P <- base + (n * 3);
    poke8(P, s);
    poke16(P + 1, #(blink_sec(s) + BL_S_SIZE));
}

byte blink_addr(byte mi)
{
    //ADDR kind value: the first value of a kind is kept, another value is a
    //conflict
    byte kind;
    word value;
    word A;

    kind <- peek8(BL_REC);
    value <- (peek8(BL_REC + 1) << 8) | peek8(BL_REC + 2);
    if(kind > 2)
    {
        return 1;
    }
    A <- BL_V_ADDRS + (kind << 2);
    if(peek8(A) = 0)
    {
        poke8(A, 1);
        poke8(A + 1, mi);
        poke16(A + 2, value);
    }
    else
    {
        if((#(A + 2)) != value)
        {
            blink_fail("conflicting &: $ in ~, $ in module %", mi,
                blink_kind(kind), #(A + 2), peek8(A + 1), value);
        }
    }
    return 0;
}

byte blink_pass1(byte mi)
{
    //reads module mi: its names, NEEDs, ADDRs, sections, globals, labels and
    //references
    word M;
    word S;
    word P;
    word t;
    byte tag;
    byte len;
    byte s;
    byte done;
    byte d;
    byte i;
    byte o;

    M <- blink_mod(mi);
    d <- peek8(BL_V_DRIVE);
    done <- 0;
    if(peek8(M))
    {
        done <- blink_ropen(d, M);
        if((done = 0) && (d != BDIO_DRIVEA))
        {
            d <- BDIO_DRIVEA;
            done <- blink_ropen(d, M);
        }
    }
    if(done = 0)
    {
        poke8(BL_V_INC, 1);
        d <- peek8(M + BL_M_BY);
        if(d = BL_LINKER)
        {
            return blink_fail("module % not found "
                "(%.O, needed by the command line)",
                mi, 0, 0, 0, 0);
        }
        return blink_fail("module % not found (%.O, needed by ~)", mi, d,
            0, 0, 0);
    }
    poke8(M + BL_M_DRV, d);
    poke8(M + BL_M_SEC0, peek8(BL_V_NSEC));
    poke16(M + BL_M_SYM, #(BL_V_SYMTOP));
    poke16(M + BL_M_LAB, #(BL_V_LABTOP));
    poke8(BL_V_SEC, BL_NONE);

    done <- 0;
    tag <- blink_rrec();
    if((tag != BL_T_HEADER) || (peek8(BL_V_RECLEN) < 2) || (peek8(BL_REC) != 1))
    {
        done <- 2;
    }
    while(done = 0)
    {
        tag <- blink_rrec();
        len <- peek8(BL_V_RECLEN);
        s <- peek8(BL_V_SEC);
        if(tag = BL_T_EXTRN)
        {
            P <- #(BL_V_SYMTOP);
            if(P >= BL_SYMSEND)
            {
                blink_many("symbols");
            }
            else
            {
                poke16(P, blink_name(BL_REC));
                poke16(BL_V_SYMTOP, P + 2);
            }
        }
        else if(tag = BL_T_NEED)
        {
            upstring(BL_REC);
            blink_addmod(BL_REC, mi);
        }
        else if(tag = BL_T_ADDR)
        {
            done <- blink_addr(mi) << 1;
        }
        else if((tag = BL_T_SECTSTAT) || (tag = BL_T_SECTABS))
        {
            blink_relcut(mi);
            s <- peek8(BL_V_NSEC);
            if(s >= BL_MAXSEC)
            {
                blink_many("sections");
            }
            else
            {
                S <- blink_sec(s);
                mzero(S, BL_SLEN);
                poke8(S + BL_S_MOD, mi);
                if(tag = BL_T_SECTABS)
                {
                    poke8(S + BL_S_FLG, BL_F_ABS);
                    poke16(S + BL_S_ADDR,
                        (peek8(BL_REC) << 8) | peek8(BL_REC + 1));
                }
                poke16(S + BL_S_REF, #(BL_V_REFTOP));
                poke8(BL_V_SEC, s);
                poke8(BL_V_NSEC, s + 1);
            }
        }
        else if(tag = BL_T_END)
        {
            done <- 1;
        }
        else if(tag = BL_T_ABS)
        {
            blink_define(BL_REC + 2, mi, BL_ABSOLUTE,
                (peek8(BL_REC) << 8) | peek8(BL_REC + 1));
        }
        else if(s = BL_NONE)
        {
            //no section yet: a record outside a section, an unknown tag or the
            //end of the file
            done <- 2;
        }
        else if(tag = BL_T_GLOBL)
        {
            blink_define(BL_REC, mi, s, #(blink_sec(s) + BL_S_SIZE));
        }
        else if(tag = BL_T_LABEL)
        {
            blink_label(mi, s);
        }
        else if(tag = BL_T_CODE)
        {
            //kept for the ABS16/REL15 records after it: their targets are in
            //the placeholders
            memcpy(BL_REC, BL_CODE, len);
            S <- blink_sec(s) + BL_S_SIZE;
            poke16(BL_V_CBASE, #(S));
            poke16(S, (#(S)) + len);
        }
        else if((tag = BL_T_ABS16) || (tag = BL_T_REL15))
        {
            i <- 0;
            while(i < len)
            {
                o <- peek8(BL_REC + i);
                t <- (peek8(BL_CODE + o) << 8) | peek8(BL_CODE + o + 1);
                blink_fix(tag, s, o, t);
                i <- i + 1;
            }
        }
        else if((tag >= BL_T_HI8) && (tag <= BL_T_HILO))
        {
            i <- 0;
            while(i < len)
            {
                blink_fix(tag, s, peek8(BL_REC + i),
                    (peek8(BL_REC + i + 1) << 8) | peek8(BL_REC + i + 2));
                i <- i + 3;
            }
        }
        else
        {
            done <- 2;
        }
        if(peek8(BL_V_FULL))
        {
            done <- 1;
        }
    }
    blink_relcut(mi);
    blink_rclose();

    poke8(M + BL_M_NSEC, peek8(BL_V_NSEC) - peek8(M + BL_M_SEC0));
    poke16(M + BL_M_NSYM, ((#(BL_V_SYMTOP)) - (#(M + BL_M_SYM))) >> 1);
    if(done = 2)
    {
        poke8(BL_V_INC, 1);
        blink_fail("module %: bad object %.O", mi, 0, 0, 0, 0);
    }
}

byte blink_tsec(byte mi, word t)
{
    //the section of fix target t of module mi; BL_ABSOLUTE defined but in no
    //section; BL_NONE undefined
    word M;
    word P;
    word E;
    byte s;

    M <- blink_mod(mi);
    if(t & 0x8000)
    {
        t <- t & 0x7fff;
        if(t >= (#(M + BL_M_NLAB)))
        {
            return BL_NONE;
        }
        P <- #(M + BL_M_LAB);
        return peek8(P + (t * 3));
    }
    if(t >= (#(M + BL_M_NSYM)))
    {
        return BL_NONE;
    }
    P <- #(M + BL_M_SYM);
    E <- #(P + (t << 1));
    s <- peek8(E + BL_N_SEC);
    if((s = BL_ABSOLUTE) && (E = (#(BL_V_HEAPE))) &&
        (peek8(BL_V_ADDRS + 4) = 0))
    {
        //G17 D12: no #heap, no __heap
        return BL_NONE;
    }
    return s;
}

word blink_taddr(byte mi, word t)
{
    //the address of fix target t of module mi after the layout
    word M;
    word P;
    word E;
    byte s;

    M <- blink_mod(mi);
    if(t & 0x8000)
    {
        P <- #(M + BL_M_LAB);
        P <- P + ((t & 0x7fff) * 3);
        return (#(blink_sec(peek8(P)) + BL_S_ADDR)) + (#(P + 1));
    }
    P <- #(M + BL_M_SYM);
    E <- #(P + (t << 1));
    s <- peek8(E + BL_N_SEC);
    if(s < BL_ABSOLUTE)
    {
        return (#(blink_sec(s) + BL_S_ADDR)) + (#(E + BL_N_VAL));
    }
    return #(E + BL_N_VAL);
}

byte blink_keep(byte s)
{
    //marks section s kept and puts it on the work stack
    word S;
    word P;

    S <- blink_sec(s);
    if((peek8(S + BL_S_FLG) & BL_F_KEPT) = 0)
    {
        poke8(S + BL_S_FLG, peek8(S + BL_S_FLG) | BL_F_KEPT);
        P <- #(BL_V_WORKTOP);
        poke8(P, s);
        poke16(BL_V_WORKTOP, P + 1);
    }
}

byte blink_undef(byte mi, word t)
{
    //reports an undefined target once per (symbol, using module)
    word M;
    word key;
    word P;
    byte kind;
    byte n;
    byte i;

    M <- blink_mod(mi);
    kind <- 1;
    key <- t;
    if((t & 0x8000) = 0)
    {
        if(t < (#(M + BL_M_NSYM)))
        {
            kind <- 0;
            P <- #(M + BL_M_SYM);
            key <- #(P + (t << 1));
        }
    }
    n <- peek8(BL_V_NRPT);
    i <- 0;
    P <- BL_RPT;
    while(i < n)
    {
        if((peek8(P) = mi) && (peek8(P + 1) = kind) && ((#(P + 2)) = key))
        {
            return 0;
        }
        P <- P + 4;
        i <- i + 1;
    }
    if(n < BL_MAXRPT)
    {
        poke8(P, mi);
        poke8(P + 1, kind);
        poke16(P + 2, key);
        poke8(BL_V_NRPT, n + 1);
    }
    blink_fail("undefined symbol ^ (used by module %)", mi, t, 0, 0, 0);
}

byte blink_mark()
{
    //keeps every section reached from the roots: each SECTABS section, the
    //entry and the section of F_main
    byte n;
    byte s;
    byte d;
    byte mi;
    word S;
    word P;
    word k;
    word E;

    n <- peek8(BL_V_NSEC);
    poke16(BL_V_WORKTOP, BL_WORK);
    s <- 0;
    while(s < n)
    {
        if(peek8(blink_sec(s) + BL_S_FLG) & BL_F_ABS)
        {
            blink_keep(s);
        }
        s <- s + 1;
    }
    if(peek8(blink_mod(0) + BL_M_NSEC) = 0)
    {
        blink_fail("module % has no sections: there is no entry", 0,
            0, 0, 0, 0);
    }
    else
    {
        poke8(BL_V_ENTRY, 0);
        blink_keep(0);
    }
    E <- blink_name("F_main");
    s <- peek8(E + BL_N_SEC);
    if(s = BL_NONE)
    {
        blink_fail("undefined symbol F_main", 0, 0, 0, 0, 0);
    }
    else if(s = BL_ABSOLUTE)
    {
        blink_fail("symbol F_main of ~ is not in a section", 0,
            peek8(E + BL_N_MOD), 0, 0, 0);
    }
    else
    {
        poke8(BL_V_MAIN, s);
        blink_keep(s);
    }

    while((#(BL_V_WORKTOP)) > BL_WORK)
    {
        P <- (#(BL_V_WORKTOP)) - 1;
        poke16(BL_V_WORKTOP, P);
        S <- blink_sec(peek8(P));
        mi <- peek8(S + BL_S_MOD);
        P <- #(S + BL_S_REF);
        k <- #(S + BL_S_NREF);
        while(k)
        {
            d <- blink_tsec(mi, #(P));
            if(d < BL_ABSOLUTE)
            {
                blink_keep(d);
            }
            P <- P + 2;
            k <- k - 1;
        }
    }

    //an undefined symbol used by a kept section is an error
    s <- 0;
    while(s < n)
    {
        S <- blink_sec(s);
        if(peek8(S + BL_S_FLG) & BL_F_KEPT)
        {
            mi <- peek8(S + BL_S_MOD);
            P <- #(S + BL_S_REF);
            k <- #(S + BL_S_NREF);
            while(k)
            {
                if(blink_tsec(mi, #(P)) = BL_NONE)
                {
                    blink_undef(mi, #(P));
                }
                P <- P + 2;
                k <- k - 1;
            }
        }
        s <- s + 1;
    }
}

byte blink_place(byte s)
{
    //appends kept SECTSTAT section s to the image (once)
    word S;
    word end;
    word size;
    byte flags;

    if(s = BL_NONE)
    {
        return 0;
    }
    S <- blink_sec(s);
    flags <- peek8(S + BL_S_FLG);
    if((flags & (BL_F_ABS | BL_F_PLACED)) || ((flags & BL_F_KEPT) = 0))
    {
        return 0;
    }
    poke8(S + BL_S_FLG, flags | BL_F_PLACED);
    end <- #(BL_V_END);
    size <- #(S + BL_S_SIZE);
    poke16(S + BL_S_ADDR, end);
    if((end + size) < end)
    {
        poke8(BL_V_OVF, 1);
    }
    poke16(BL_V_END, end + size);
    poke16(BL_V_SIZE, (#(BL_V_SIZE)) + size);
}

byte blink_layout()
{
    //from #code: the entry, F_main's section, then the other kept SECTSTAT
    //sections in module/section order
    byte n;
    byte s;
    byte kept;
    word code;

    code <- BL_DEFCODE;
    if(peek8(BL_V_ADDRS))
    {
        code <- #(BL_V_ADDRS + 2);
    }
    poke16(BL_V_CODE, code);
    poke16(BL_V_END, code);
    blink_place(peek8(BL_V_ENTRY));
    blink_place(peek8(BL_V_MAIN));
    n <- peek8(BL_V_NSEC);
    kept <- 0;
    s <- 0;
    while(s < n)
    {
        blink_place(s);
        if(peek8(blink_sec(s) + BL_S_FLG) & BL_F_KEPT)
        {
            kept <- kept + 1;
        }
        s <- s + 1;
    }
    poke8(BL_V_KEPT, kept);
    poke16((#(BL_V_ENDE)) + BL_N_VAL, #(BL_V_END));
    poke16((#(BL_V_HEAPE)) + BL_N_VAL, #(BL_V_ADDRS + 6));
}

byte blink_check()
{
    //the size checks of blink.py: too big, beyond the address space, reaching
    //#heap or #codelimit, SECTABS with bytes
    word end;
    word size;
    word A;
    word S;
    byte kind;
    byte n;
    byte s;
    byte mi;

    end <- #(BL_V_END);
    size <- #(BL_V_SIZE);
    if(size > BL_MAXIMAGE)
    {
        blink_fail("program too big: @ bytes, at most 32640", 0, size, 0, 0, 0);
    }
    if(peek8(BL_V_OVF))
    {
        blink_fail("image end 1$ is beyond the address space", 0, end, 0, 0, 0);
    }
    else
    {
        kind <- 1;
        while(kind <= 2)
        {
            A <- BL_V_ADDRS + (kind << 2);
            if(peek8(A) && (end >= (#(A + 2))))
            {
                blink_fail("image end $ reaches & $", 0, end, blink_kind(kind),
                    #(A + 2), 0);
            }
            kind <- kind + 1;
        }
    }
    n <- peek8(BL_V_NSEC);
    s <- 0;
    while(s < n)
    {
        S <- blink_sec(s);
        if(((peek8(S + BL_S_FLG) & (BL_F_ABS | BL_F_KEPT)) =
            (BL_F_ABS | BL_F_KEPT)) && (#(S + BL_S_SIZE)))
        {
            mi <- peek8(S + BL_S_MOD);
            blink_fail("section @ of module % at $ has @ bytes: "
                "a .PRG holds only the image", mi,
                s - peek8(blink_mod(mi) + BL_M_SEC0), #(S + BL_S_ADDR),
                #(S + BL_S_SIZE), 0);
        }
        s <- s + 1;
    }

    //the relative fixes of the kept sections against the layout (pass 2 never
    //meets an out-of-range one)
    A <- #(BL_V_RELBOT);
    while(A < BL_REFSEND)
    {
        S <- blink_sec(peek8(A));
        if((peek8(S + BL_S_FLG) & BL_F_KEPT) &&
            (blink_tsec(peek8(S + BL_S_MOD), #(A + 4)) != BL_NONE))
        {
            blink_rel(A, BL_REC);
        }
        A <- A + 6;
    }
}

byte blink_owrite(byte sectors)
{
    //writes sectors of the output buffer; a short write is disc full
    byte entry;
    byte drive;
    byte done;

    if(peek8(BL_V_ERR) = 0)
    {
        drive <- peek8(BL_V_DRIVE);
        entry <- blink_enter(drive);
        done <- bdio_fbinwrite(peek8(BL_V_WH), BL_OBUF, sectors);
        blink_leave(entry, drive);
        if(done != sectors)
        {
            blink_fail("disc full: cannot write &.PRG", 0, #(BL_V_NAME),
                0, 0, 0);
        }
    }
    poke16(BL_V_OPOS, 0);
}

byte blink_oput(word P, word n)
{
    //appends n bytes to the image
    word chunk;
    word pos;

    while(n)
    {
        pos <- #(BL_V_OPOS);
        chunk <- BL_BUFLEN - pos;
        if(n < chunk)
        {
            chunk <- n;
        }
        memcpy(P, BL_OBUF + pos, chunk);
        pos <- pos + chunk;
        poke16(BL_V_OPOS, pos);
        P <- P + chunk;
        n <- n - chunk;
        if(pos = BL_BUFLEN)
        {
            blink_owrite(BL_RSECT);
        }
    }
}

byte blink_patch(byte tag, word P, word a, word p, byte mi, word t)
{
    //applies one fix at P: target address a, placeholder address p (blink.py
    //_patch, G5 sign-magnitude)
    word d;
    word limit;
    word value;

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
    if(tag = BL_T_REL7)
    {
        d <- a - p + 1;
        limit <- 0x7f;
    }
    else
    {
        d <- a - p - 1;
        limit <- 0x7fff;
    }
    if(d < 0x8000)
    {
        value <- d;
    }
    else
    {
        value <- 0 - d;
    }
    if(value > limit)
    {
        if(P)
        {
            blink_fail("relative jump to ^ out of range (used by module %)", mi,
                t, 0, 0, 0);
        }
        return 1;
    }
    if(P = 0)
    {
        return 0;
    }
    if(d >= 0x8000)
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
        blink_fail("cannot read %.O", mi, 0, 0, 0, 0);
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

byte blink_pass2()
{
    //creates NAME.PRG and writes the image; a failed write deletes the partial
    //file
    byte entry;
    byte drive;
    byte result;
    byte handle;
    byte n;
    byte mi;
    byte s;
    word pos;
    word gap;
    word need;

    drive <- peek8(BL_V_DRIVE);
    entry <- blink_enter(drive);
    result <- bdio_fcreate(BL_OUT, BDIO_FILE_ATTRIB_READ |
        BDIO_FILE_ATTRIB_WRITE | BDIO_FILE_ATTRIB_EXEC);
    //the gap bdio_fcreate chose: its first sector is the new entry's, the next
    //free one is in FREETRACK/FREESECT
    pos <- #(BDIO_VAR_FCAT_GAPEND);
    gap <- ((pos >> 8) << 4) + (pos & 0x0f) + 1 -
        ((peek8(BDIO_VAR_FCAT_FREETRACK) << 4) +
        peek8(BDIO_VAR_FCAT_FREESECT));
    blink_leave(entry, drive);
    need <- ((#(BL_V_SIZE)) + 127) >> 7;
    if(result = BDIO_FCREATE_FNAME_FOUND)
    {
        //an existing NAME.PRG is never touched
        return blink_fail("&.PRG exists, delete it first", 0, #(BL_V_NAME),
            0, 0, 0);
    }
    if(result != BDIO_FCREATE_OK)
    {
        gap <- 0;
        if(result != BDIO_FILE_DISC_FULL)
        {
            return blink_fail("cannot create &.PRG", 0, #(BL_V_NAME), 0, 0, 0);
        }
    }
    if(gap < need)
    {
        blink_fail("disc full: &.PRG needs @ sectors, "
            "the largest free gap is @",
            0, #(BL_V_NAME), need, gap, 0);
    }
    else
    {
        entry <- blink_enter(drive);
        handle <- bdio_fbinopenw(BL_OUT, BDIO_FOPEN_MODE_SECTOR);
        blink_leave(entry, drive);
        if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
        {
            blink_fail("cannot create &.PRG", 0, #(BL_V_NAME), 0, 0, 0);
        }
    }
    if(peek8(BL_V_ERR))
    {
        //only the empty file created above is deleted
        if(result = BDIO_FCREATE_OK)
        {
            entry <- blink_enter(drive);
            bdio_fdelete(BL_OUT);
            blink_leave(entry, drive);
        }
        return 0;
    }
    poke8(BL_V_WH, handle);
    poke16(BL_V_OPOS, 0);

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
        blink_emit(mi, BL_NONE);
        mi <- mi + 1;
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
        blink_fail("cannot write &.PRG", 0, #(BL_V_NAME), 0, 0, 0);
    }
    if(peek8(BL_V_ERR))
    {
        entry <- blink_enter(drive);
        bdio_fdelete(BL_OUT);
        blink_leave(entry, drive);
    }
}

byte main()
{
    word Pargs;
    word P;
    word E;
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
    E <- blink_name("__end");
    poke8(E + BL_N_SEC, BL_ABSOLUTE);
    poke16(BL_V_ENDE, E);
    E <- blink_name("__heap");
    poke8(E + BL_N_SEC, BL_ABSOLUTE);
    poke16(BL_V_HEAPE, E);

    blink_addmod("RUNTIME", BL_LINKER);
    blink_addmod(Pargs, BL_LINKER);
    P <- blink_mod(peek8(BL_V_NMOD) - 1);
    poke16(BL_V_NAME, P + BL_M_NAME);
    memcpy(P, BL_OUT, 8);
    memcpy("PRG", BL_OUT + 8, 3);
    poke8(BL_OUT + 11, NULLCHAR);

    c <- 0;
    while((c < peek8(BL_V_NMOD)) && (peek8(BL_V_FULL) = 0))
    {
        blink_pass1(c);
        c <- c + 1;
    }
    if((peek8(BL_V_INC) = 0) && (peek8(BL_V_FULL) = 0))
    {
        blink_mark();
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
}
