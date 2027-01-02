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
            return blink_err2("duplicate symbol &: defined twice in module %",
                mi, E + BL_N_NAME, 0);
        }
        return blink_err2("duplicate symbol &: defined by ~ and module %", mi,
            E + BL_N_NAME, m);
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

byte blink_addovl(byte mi, word addr)
{
    //#overlay addr of module mi: the first value counts; a rejected one leaves
    //the module in the root
    word O;
    word old;

    if(mi = 0)
    {
        return blink_err("module % cannot be an overlay: it has the entry",
            mi);
    }
    if(addr < BL_MINOVL)
    {
        return blink_err2("module %: #overlay $ is below $", mi, addr,
            BL_MINOVL);
    }
    O <- blink_ovl(mi);
    old <- #(O + BL_O_ADDR);
    if(old = 0)
    {
        return poke16(O + BL_O_ADDR, addr);
    }
    if(old != addr)
    {
        blink_err2("conflicting #overlay in module %: $ and $", mi, old, addr);
    }
}

byte blink_addr(byte mi)
{
    //ADDR kind value: the first value of a kind is kept, another value is a
    //conflict; #overlay counts for its own module only
    byte kind;
    word value;
    word A;

    kind <- peek8(BL_REC);
    value <- (peek8(BL_REC + 1) << 8) | peek8(BL_REC + 2);
    if(kind > 4)
    {
        return 1;
    }
    if(kind = 4)
    {
        blink_addovl(mi, value);
        return 0;
    }
    if(kind = 3)
    {
        poke8(BL_V_STKS + mi, 1);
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
            return blink_err("module % not found (%.O, needed by the command "
                "line)", mi);
        }
        return blink_err2("module % not found (%.O, needed by ~)", mi, d, 0);
    }
    poke8(M + BL_M_DRV, d);
    poke8(M + BL_M_SEC0, peek8(BL_V_NSEC));
    poke16(M + BL_M_SYM, #(BL_V_SYMTOP));
    poke16(M + BL_M_LAB, #(BL_V_LABTOP));
    poke8(BL_V_SEC, BL_NONE);

    done <- 0;
    tag <- blink_rrec();
    if((tag != BL_T_HEADER) || (peek8(BL_V_RECLEN) < 2))
    {
        done <- 2;
    }
    else if(peek8(BL_REC) = BL_BOF_LEGACY)
    {
        done <- 3;
    }
    else if(peek8(BL_REC) != BL_BOF_VERSION)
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
        blink_err("module %: bad object %.O", mi);
    }
    if(done = 3)
    {
        poke8(BL_V_INC, 1);
        blink_err("module %: %.O is for the legacy layout, compile it again",
            mi);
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
    if(s = BL_ABSOLUTE)
    {
        //G17 D12: no #heap, no __heap; no #stack, no __stack
        if(((E = (#(BL_V_HEAPE))) && (peek8(BL_V_HEAP) = 0)) ||
            ((E = (#(BL_V_STACKE))) && (peek8(BL_V_STACK) = 0)))
        {
            return BL_NONE;
        }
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
    blink_err2("undefined symbol ^ (used by module %)", mi, t, 0);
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
        blink_err("module % has no sections: there is no entry", 0);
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
        blink_err("undefined symbol F_main", 0);
    }
    else if(s = BL_ABSOLUTE)
    {
        blink_err2("symbol F_main of ~ is not in a section", 0,
            peek8(E + BL_N_MOD), 0);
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

byte blink_mainmod()
{
    //the rules that need the module of F_main: it is no overlay, and only it
    //has #stack (its entry stub loads __stack)
    word O;
    byte mmod;
    byte n;
    byte i;

    i <- peek8(BL_V_MAIN);
    if(i = BL_NONE)
    {
        return 0;
    }
    mmod <- peek8(blink_sec(i) + BL_S_MOD);
    O <- blink_ovl(mmod);
    if(#(O + BL_O_ADDR))
    {
        blink_err("module % cannot be an overlay: it defines F_main", mmod);
        poke16(O + BL_O_ADDR, 0);
    }
    n <- peek8(BL_V_NMOD);
    i <- 0;
    while(i < n)
    {
        if((i != mmod) && peek8(BL_V_STKS + i))
        {
            blink_err2("#stack in module %: only ~, which defines F_main, can "
                "have it", i, mmod, 0);
        }
        i <- i + 1;
    }
}

byte blink_place(byte s)
{
    //appends kept SECTSTAT section s to the image or to its overlay (once)
    word S;
    word O;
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
    size <- #(S + BL_S_SIZE);
    O <- blink_ovl(peek8(S + BL_S_MOD));
    end <- #(O + BL_O_ADDR);
    if(end)
    {
        //an object is under 32 KB, so the size of an overlay fits a word
        poke16(S + BL_S_ADDR, end + (#(O + BL_O_SIZE)));
        return poke16(O + BL_O_SIZE, (#(O + BL_O_SIZE)) + size);
    }
    end <- #(BL_V_END);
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
    //sections in module/section order; an overlay's from its own address
    byte n;
    byte s;
    byte kept;
    word code;

    code <- BL_DEFCODE;
    if(peek8(BL_V_ADDRS))
    {
        code <- #(BL_V_ADDRS + 2);
    }
    if(code > BL_DEFCODE)
    {
        blink_err2("#code $: a program starts at $", 0, code, BL_DEFCODE);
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
    poke16((#(BL_V_HEAPE)) + BL_N_VAL, #(BL_V_HEAP + 2));
    poke16((#(BL_V_STACKE)) + BL_N_VAL, #(BL_V_STACK + 2));
}

byte blink_inovl(byte mi, byte kind, word bytes)
{
    //the address of kind (#heap or #stack) inside the bytes that the sectors
    //of overlay mi take is an error
    word A;
    word addr;
    word value;

    A <- BL_V_ADDRS + (kind << 2);
    addr <- #(blink_ovl(mi) + BL_O_ADDR);
    value <- #(A + 2);
    if(peek8(A) && (value >= addr) && ((value - addr) < bytes))
    {
        blink_fail("& $ is inside overlay % ($-$)", mi, blink_kind(kind),
            value, addr, addr + bytes - 1);
    }
}

byte blink_ckovl(byte mi)
{
    //the checks of overlay mi: above the root's end, its area (to the end of
    //the 16 KB slot, or to the common area), #stack and #heap
    word O;
    word addr;
    word size;
    word n;
    word aend;

    O <- blink_ovl(mi);
    addr <- #(O + BL_O_ADDR);
    size <- #(O + BL_O_SIZE);
    if(size = 0)
    {
        return 0;
    }
    if((peek8(BL_V_OVF) = 0) && ((#(BL_V_END)) > addr))
    {
        blink_err2("image end $ is above overlay % at $", mi, #(BL_V_END),
            addr);
    }
    aend <- COM_BASE;
    if(addr < 0xc000)
    {
        aend <- (addr & 0xc000) + 0x4000;
    }
    n <- (size + 127) >> 7;
    if((addr >= aend) || ((n << 7) > (aend - addr)))
    {
        return blink_fail("overlay % too big: @ bytes (@ sectors) at $, "
            "its area ends at $", mi, size, n, addr, aend);
    }
    blink_inovl(mi, 3, n << 7);
    blink_inovl(mi, 1, n << 7);
}

byte blink_check()
{
    //the size checks of blink.py: too big, beyond the address space, reaching
    //#heap, #codelimit or #stack, #stack above #heap, the overlays, SECTABS
    //with bytes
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
        blink_err2("program too big: @ bytes, at most 32640", 0, size, 0);
    }
    if(peek8(BL_V_OVF))
    {
        blink_err2("image end 1$ is beyond the address space", 0, end, 0);
    }
    else
    {
        kind <- 1;
        while(kind <= 3)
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
    if(peek8(BL_V_STACK) && peek8(BL_V_HEAP) &&
        ((#(BL_V_STACK + 2)) >= (#(BL_V_HEAP + 2))))
    {
        blink_err2("#stack $ is not below #heap $", 0, #(BL_V_STACK + 2),
            #(BL_V_HEAP + 2));
    }
    n <- peek8(BL_V_NMOD);
    mi <- 0;
    while(mi < n)
    {
        blink_ckovl(mi);
        mi <- mi + 1;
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
            blink_err("disc full: cannot write *", 0);
        }
    }
    poke16(BL_V_OPOS, 0);
}

byte blink_oput(word P, word n)
{
    //appends n bytes to the current output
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

