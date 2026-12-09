#include bcc3.h
#link stdio

#code 0x6000
#heap 0xd000

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bofw.b
#include bdioh.h
#include stdio.h

byte bcc3_usage()
{
    printusage("bcc3: compile the IR NAME.IR to the object NAME.O (pass 3)",
        "usage: bcc3 [d:]name", 0);
}

byte bcc3_fail(word Ptext)
{
    //prints the first error only, "NAME.IR: error: function: text"; the compile
    //stops (bcc3_get returns 0 from now on)
    word s;

    if(peek8(BCC3_FAILED) = 0)
    {
        puts(BCC3_MOD);
        puts(".IR: error: ");
        s <- #(BCC3_CUR);
        if(s != BCC3_NONE)
        {
            puts(#(BCC3_SYMS + (s << 3)) + 2);
            putc(':');
            putc(' ');
        }
        putsnl(Ptext);
    }
    poke8(BCC3_FAILED, 1);
    return BCC3_ERR;
}

byte bcc3_drive(byte on)
{
    //selects the drive of the files silently (on) or the active drive again
    //(off), around each bdio file call
    byte active;
    byte target;

    active <- bdio_getdrive();
    target <- active;
    if(on)
    {
        target <- peek8(BCC3_DRIVE);
    }
    if(peek8(BCC3_DRIVE) != active)
    {
        bdio_setdrive(target, TRUE);
    }
}

byte bcc3_get()
{
    //the next byte of the .IR, 0 (END) after an error
    word got;
    byte pos;

    if(peek8(BCC3_FAILED))
    {
        return 0;
    }
    pos <- peek8(BCC3_INPOS);
    if(pos = peek8(BCC3_INEND))
    {
        bcc3_drive(1);
        got <- bdio_fbinbufread(peek8(BCC3_IH), BCC3_IN, BCC3_INLEN);
        bcc3_drive(0);
        if((got = 0) || (got > BCC3_INLEN))
        {
            bcc3_fail("truncated file");
            return 0;
        }
        poke8(BCC3_INEND, got);
        pos <- 0;
    }
    poke8(BCC3_INPOS, pos + 1);
    return peek8(BCC3_IN + pos);
}

word bcc3_get16()
{
    //big-endian
    word value;

    value <- bcc3_get() << 8;
    return value | bcc3_get();
}

byte bcc3_getn(word Pdest, word len)
{
    //reads len bytes to Pdest (0: skips them)
    byte value;

    while(len)
    {
        value <- bcc3_get();
        if(Pdest)
        {
            poke8(Pdest, value);
            Pdest <- Pdest + 1;
        }
        len <- len - 1;
    }
}

word bcc3_name(word Pdest)
{
    //reads a counted name to Pdest, NUL-terminated; returns its length
    word len;

    len <- bcc3_get();
    bcc3_getn(Pdest, len);
    poke8(Pdest + len, 0);
    return len;
}

byte bcc3_streq(word P1, word P2)
{
    //1 when the NUL-terminated strings are equal
    while(peek8(P1) = peek8(P2))
    {
        if(peek8(P1) = 0)
        {
            return 1;
        }
        P1 <- P1 + 1;
        P2 <- P2 + 1;
    }
    return 0;
}

word bcc3_skip(word P, byte sep, byte i)
{
    //the item i of a list whose items end with sep
    while(i)
    {
        if(peek8(P) = sep)
        {
            i <- i - 1;
        }
        P <- P + 1;
    }
    return P;
}

word bcc3_rtname(byte id)
{
    //the NUL-terminated runtime name of id (BCC3_RT_*), copied to BCC3_RTN
    word P;
    word Pd;

    P <- "__end __heap sys_stackhead sys_heaphead poke16 stackheadrll8 "
         "stackheadroll stackvar8gt8 stackvar8gt16 stackvar8st8 "
         "stackvar8st16 stackvarget8 stackvarget16 stackvarset8 "
         "stackvarset16 vg8_m1 vg16_m2 vs8_0 vs8_1 vs8_2 vs16_0 vs16_1 "
         "vs16_2";
    if(id >= BCC3_RT_GT16)
    {
        P <- "gt16 gteq16 eq16 divc modc peek16";
        id <- id - BCC3_RT_GT16;
    }
    P <- bcc3_skip(P, ' ', id);
    Pd <- BCC3_RTN;
    while(peek8(P) > ' ')
    {
        poke8(Pd, peek8(P));
        P <- P + 1;
        Pd <- Pd + 1;
    }
    poke8(Pd, 0);
    return BCC3_RTN;
}

word bcc3_sym(word n)
{
    //the table entry of IR symbol n (an error when it is not declared; then
    //entry 0)
    if(n >= #(BCC3_NSYM))
    {
        bcc3_fail("symbol out of range");
        n <- 0;
    }
    return BCC3_SYMS + (n << 3);
}

word bcc3_target(word ref)
{
    //read 2: the fix target of a reference: a LABEL number (0x8000 | n) or the
    //object symbol number (EXTRN at first use)
    word P;
    word Pname;

    if(ref & BCC3_R_LAB)
    {
        return BCC3_LOCAL | (ref & 0x3fff);
    }
    if(ref & BCC3_R_RT)
    {
        P <- BCC3_RTNUM + ((ref & 0xff) << 1);
        Pname <- 0;
    }
    else
    {
        P <- bcc3_sym(ref);
        if((peek8(P + BCC3_S_FLAGS) & (BCC3_SF_DEF | BCC3_SF_GLOB)) =
            BCC3_SF_DEF)
        {
            //a function defined local in this module: its label
            return BCC3_LOCAL | #(P + BCC3_S_LABEL);
        }
        Pname <- #(P + BCC3_S_NAME);
        P <- P + BCC3_S_NUM;
    }
    if(#(P) = BOFW_NONE)
    {
        if(Pname = 0)
        {
            Pname <- bcc3_rtname(ref & 0xff);
        }
        poke16(P, bofw_extrn(BCC3_BOFW, Pname));
    }
    return #(P);
}

byte bcc3_lb(byte value)
{
    //appends a byte to the current line
    byte n;

    n <- peek8(BCC3_ULEN);
    if(n = 255)
    {
        return bcc3_fail("line too long");
    }
    poke8(BCC3_UNIT + n, value);
    poke8(BCC3_ULEN, n + 1);
}

byte bcc3_lref(byte kind, word ref, byte mid)
{
    //a reference placeholder on the line: ABS16 (the target in its 2 bytes),
    //HILO (00 mid 00), HI8 / LO8 (00);
    //read 1 marks a referenced symbol, read 2 adds the fix entry
    word target;
    word P;
    byte n;

    target <- 0;
    if(peek8(BCC3_READ))
    {
        target <- bcc3_target(ref);
        n <- peek8(BCC3_NFIX);
        if(n = BCC3_FIXMAX)
        {
            return bcc3_fail("too many references on a line");
        }
        P <- BCC3_FIX + (n << 2);
        poke8(P, kind);
        poke8(P + 1, peek8(BCC3_ULEN));
        poke16(P + 2, target);
        poke8(BCC3_NFIX, n + 1);
    }
    else
    {
        if((ref & (BCC3_R_RT | BCC3_R_LAB)) = 0)
        {
            P <- bcc3_sym(ref) + BCC3_S_FLAGS;
            poke8(P, peek8(P) | BCC3_SF_REF);
        }
    }
    if(kind = BOFW_F_ABS16)
    {
        bcc3_lb(target >> 8);
        return bcc3_lb(target & 0xff);
    }
    bcc3_lb(0);
    if(kind = BOFW_F_HILO)
    {
        bcc3_lb(mid);
        bcc3_lb(0);
    }
}

byte bcc3_lend()
{
    //ends the line: read 2 writes it as one BOFW unit; both reads move the
    //section offset
    word len;

    len <- peek8(BCC3_ULEN);
    if(peek8(BCC3_READ))
    {
        bofw_code(BCC3_BOFW, BCC3_UNIT, len, BCC3_FIX, peek8(BCC3_NFIX));
    }
    poke16(BCC3_SOFF, #(BCC3_SOFF) + len);
    poke8(BCC3_ULEN, 0);
    poke8(BCC3_NFIX, 0);
}

byte bcc3_tpl(word P)
{
    //an op template up to '|' or the end (bcc3.h): hex byte pairs, a space ends
    //the line, an upper-case letter is a
    //line "cal :name" of a runtime name
    byte c;
    byte v;
    byte k;

    c <- peek8(P);
    while((c != 0) && (c != '|'))
    {
        if(c = ' ')
        {
            bcc3_lend();
            P <- P + 1;
        }
        else
        {
            if((c > '9') && (c < 'a'))
            {
                bcc3_cal(BCC3_R_RT | (BCC3_RT_GT16 + (c - 'A')));
                P <- P + 1;
            }
            else
            {
                v <- 0;
                k <- 2;
                while(k)
                {
                    c <- peek8(P) - '0';
                    if(c > 9)
                    {
                        c <- c - 39;
                    }
                    v <- (v << 4) | c;
                    P <- P + 1;
                    k <- k - 1;
                }
                bcc3_lb(v);
            }
        }
        c <- peek8(P);
    }
}

byte bcc3_jump(byte cond, word n)
{
    //jrx cond, :label (one line of 4 bytes), filled in place in read 2: label -
    //(line + 3), bit 15 set backward
    word d;

    bcc3_lb(BCC3_X_JRX);
    bcc3_lb(cond);
    d <- 0;
    if(peek8(BCC3_READ))
    {
        if(n >= BCC3_LMAX)
        {
            return bcc3_fail("label out of range");
        }
        d <- #(BCC3_LOFS + (n << 1));
        if(d = BCC3_NONE)
        {
            return bcc3_fail("label not defined");
        }
        if((d | #(BCC3_SOFF)) & 0x8000)
        {
            return bcc3_fail("jump out of range");
        }
        d <- d - (#(BCC3_SOFF) + 3);
        if(d & 0x8000)
        {
            d <- (0 - d) | 0x8000;
        }
    }
    bcc3_lb(d >> 8);
    return bcc3_l1(d & 0xff);
}

byte bcc3_asmb()
{
    //ASMB: one line ".db item, ..." (bc_ir._asm_item): a byte, :name (ABS16),
    //hi(:name) (HI8) or lo(:name) (LO8);
    //a SYMA alias refers to the name it shares (bcc3.h), os_metacall is its
    //value in place
    byte n;
    byte k;
    byte f;
    word s;
    word E;

    n <- bcc3_get();
    while(n)
    {
        k <- bcc3_get();
        if(k = 0)
        {
            bcc3_lb(bcc3_get());
        }
        else
        {
            if(k > 3)
            {
                return bcc3_fail("unknown raw asm item");
            }
            s <- bcc3_get16();
            E <- bcc3_sym(s);
            f <- peek8(E + BCC3_S_FLAGS);
            if(f & BCC3_SF_DEFV)
            {
                if(k != 3)
                {
                    bcc3_lb(BCC3_METACALL >> 8);
                }
                if(k != 2)
                {
                    bcc3_lb(BCC3_METACALL & 0xff);
                }
            }
            else
            {
                if(f & BCC3_SF_RT)
                {
                    s <- BCC3_R_RT | peek8(E + BCC3_S_ALIAS);
                }
                if(f & BCC3_SF_ALIAS)
                {
                    s <- peek8(E + BCC3_S_ALIAS);
                }
                f <- BOFW_F_ABS16;
                if(k > 1)
                {
                    f <- BOFW_F_HI8 + (k - 2);
                }
                bcc3_lref(f, s, 0);
            }
        }
        n <- n - 1;
    }
    return bcc3_lend();
}

byte bcc3_alias(word E)
{
    //read 1, SYMA: a label that names a runtime name, os_metacall or the F_name
    //of a SYM shares its records (bcc3.h)
    word Pname;
    word P;
    byte i;

    Pname <- #(E + BCC3_S_NAME);
    if(bcc3_streq(Pname, "os_metacall"))
    {
        return poke8(E + BCC3_S_FLAGS, BCC3_SF_SYMA | BCC3_SF_DEFV);
    }
    i <- 0;
    while(i < BCC3_RT_COUNT)
    {
        if(bcc3_streq(Pname, bcc3_rtname(i)))
        {
            poke8(E + BCC3_S_ALIAS, i);
            return poke8(E + BCC3_S_FLAGS, BCC3_SF_SYMA | BCC3_SF_RT);
        }
        i <- i + 1;
    }
    i <- 0;
    P <- BCC3_SYMS;
    while(P < E)
    {
        if((peek8(P + BCC3_S_FLAGS) & BCC3_SF_SYMA) = 0)
        {
            if(bcc3_streq(Pname, #(P + BCC3_S_NAME)))
            {
                poke8(E + BCC3_S_ALIAS, i);
                return poke8(E + BCC3_S_FLAGS, BCC3_SF_SYMA | BCC3_SF_ALIAS);
            }
        }
        P <- P + BCC3_S_LEN;
        i <- i + 1;
    }
}

byte bcc3_l1(byte a)
{
    bcc3_lb(a);
    return bcc3_lend();
}

byte bcc3_l2(byte a, byte b)
{
    bcc3_lb(a);
    return bcc3_l1(b);
}

byte bcc3_cal(word ref)
{
    //cal :ref
    bcc3_lb(BCC3_X_CAL);
    bcc3_lref(BOFW_F_ABS16, ref, 0);
    return bcc3_lend();
}

byte bcc3_mv(byte reg, word ref)
{
    //.mv csci, :ref (reg BCC3_X_MOVCS) or .mv dsdi, :ref (BCC3_X_MOVDS)
    bcc3_lb(reg);
    bcc3_lref(BOFW_F_HILO, ref, reg - 4);
    return bcc3_lend();
}

byte bcc3_ld(byte reg, word value)
{
    //mov cs, hi + mov ci, lo (reg BCC3_X_MOVCS) or mov ds / mov di
    //(BCC3_X_MOVDS): two lines
    bcc3_l2(reg, value >> 8);
    return bcc3_l2(reg - 4, value & 0xff);
}

byte bcc3_aflag(byte neg)
{
    //mov a, 0x01 (neg) or xor a
    if(neg)
    {
        return bcc3_l2(BCC3_X_MOVA, 1);
    }
    return bcc3_l2(BCC3_X_XOR, BCC3_X_XORA);
}

byte bcc3_var(byte i, word off)
{
    //LDVB LDVW STVB STVW (i = code - BCC3_I_LDVB) at offset off, as
    //bc_ir._var_text (C21): the runtime entry when the
    //offset has one, else the short form (|off| < 127: mov a, offset8 + cal
    //:stackvar8*), else the long form
    byte id;
    byte neg;

    id <- 0;
    if((i = 0) && (off = 0xffff))
    {
        id <- BCC3_RT_VG8M1;
    }
    if((i = 1) && (off = 0xfffe))
    {
        id <- BCC3_RT_VG16M2;
    }
    if((i = 2) && (off < 3))
    {
        id <- BCC3_RT_VS8 + off;
    }
    if((i = 3) && (off < 3))
    {
        id <- BCC3_RT_VS16 + off;
    }
    if(id)
    {
        return bcc3_cal(BCC3_R_RT | id);
    }
    neg <- off > 0x7fff;
    if(neg)
    {
        off <- 0 - off;
    }
    if(off < 127)
    {
        if(neg)
        {
            off <- off | 0x80;
        }
        bcc3_l2(BCC3_X_MOVA, off);
        return bcc3_cal(BCC3_R_RT | (BCC3_RT_SHORT + i));
    }
    bcc3_ld(BCC3_X_MOVDS, off);
    bcc3_aflag(neg);
    return bcc3_cal(BCC3_R_RT | (BCC3_RT_LONG + i));
}

byte bcc3_move(word n, byte down)
{
    //ENTER n (STACKHEAD += n) or LEAVE n (down), as bc_ir._move_text: nothing
    //for 0, short below 127, else long
    if(n = 0)
    {
        return 0;
    }
    if(n < 127)
    {
        if(down)
        {
            n <- n | 0x80;
        }
        bcc3_l2(BCC3_X_MOVA, n);
        return bcc3_cal(BCC3_R_RT | BCC3_RT_SHRLL8);
    }
    bcc3_l1(BCC3_X_PSHCS);
    bcc3_l1(BCC3_X_PSHCI);
    bcc3_ld(BCC3_X_MOVCS, n);
    bcc3_aflag(down);
    bcc3_cal(BCC3_R_RT | BCC3_RT_SHROLL);
    bcc3_l1(BCC3_X_POPCI);
    return bcc3_l1(BCC3_X_POPCS);
}

byte bcc3_cell(byte id)
{
    //a program cell of main's section: GLOBL name, then 00 00
    if(peek8(BCC3_READ))
    {
        bofw_globl(BCC3_BOFW, bcc3_rtname(id));
    }
    return bcc3_l2(0, 0);
}

byte bcc3_symop(byte syma)
{
    //SYM name (the label F_name) or SYMA name (the label as written): read 1
    //adds the next symbol
    word n;
    word len;
    word P;
    word E;

    len <- bcc3_name(BCC3_TMP);
    if(peek8(BCC3_READ))
    {
        return BCC3_OK;
    }
    n <- #(BCC3_NSYM);
    if(n = BCC3_SMAX)
    {
        return bcc3_fail("too many symbols");
    }
    if((#(BCC3_NAMEUSED) + len + 3) > BCC3_NAMESLEN)
    {
        return bcc3_fail("too many names");
    }
    P <- BCC3_NAMES + #(BCC3_NAMEUSED);
    E <- P;
    if(syma = 0)
    {
        poke8(E, 'F');
        poke8(E + 1, '_');
        E <- E + 2;
    }
    memcpy(BCC3_TMP, E, len + 1);
    poke16(BCC3_NAMEUSED, (E + len + 1) - BCC3_NAMES);
    E <- BCC3_SYMS + (n << 3);
    poke16(E + BCC3_S_NAME, P);
    poke16(E + BCC3_S_NUM, BOFW_NONE);
    poke16(E + BCC3_S_LABEL, 0);
    poke8(E + BCC3_S_FLAGS, syma);
    if(syma)
    {
        bcc3_alias(E);
    }
    poke16(BCC3_NSYM, n + 1);
    return BCC3_OK;
}

byte bcc3_func()
{
    //FUNC sym flags: read 1 defines the function; read 2 starts its section;
    //main gets the entry stub and the cells
    word s;
    word E;
    word n;
    byte flags;
    byte f;
    byte ismain;

    s <- bcc3_get16();
    flags <- bcc3_get();
    E <- bcc3_sym(s);
    if(peek8(BCC3_FAILED))
    {
        return BCC3_ERR;
    }
    if(#(BCC3_CUR) != BCC3_NONE)
    {
        return bcc3_fail("FUNC inside a function");
    }
    f <- peek8(E + BCC3_S_FLAGS);
    if(f & BCC3_SF_SYMA)
    {
        return bcc3_fail("FUNC of a raw asm label");
    }
    poke16(BCC3_CUR, s);
    poke16(BCC3_SOFF, 0);
    poke16(BCC3_NSTR, 0);
    poke16(BCC3_POOLUSED, 0);
    ismain <- bcc3_streq(#(E + BCC3_S_NAME), "F_main");
    if(peek8(BCC3_READ) = 0)
    {
        if(f & BCC3_SF_DEF)
        {
            return bcc3_fail("function defined twice");
        }
        f <- f | BCC3_SF_DEF;
        if((flags & 1) || ismain)
        {
            f <- f | BCC3_SF_GLOB;
        }
        poke8(E + BCC3_S_FLAGS, f);
        n <- #(BCC3_NFUNC);
        poke8(BCC3_FORD + n, s);
        poke16(BCC3_NFUNC, n + 1);
    }
    else
    {
        bofw_sectstat(BCC3_BOFW, #(E + BCC3_S_NAME));
    }
    if(ismain)
    {
        //bc_ast.object_entry_text
        bcc3_mv(BCC3_X_MOVCS, BCC3_R_RT | BCC3_RT_END);
        bcc3_mv(BCC3_X_MOVDS, BCC3_R_RT | BCC3_RT_STACKHEAD);
        bcc3_cal(BCC3_R_RT | BCC3_RT_POKE16);
        bcc3_mv(BCC3_X_MOVCS, BCC3_R_RT | BCC3_RT_HEAP);
        bcc3_mv(BCC3_X_MOVDS, BCC3_R_RT | BCC3_RT_HEAPHEAD);
        bcc3_cal(BCC3_R_RT | BCC3_RT_POKE16);
        bcc3_cal(s);
        bcc3_l1(BCC3_X_RET);
        bcc3_cell(BCC3_RT_STACKHEAD);
        bcc3_cell(BCC3_RT_HEAPHEAD);
    }
    if(peek8(BCC3_READ))
    {
        if(f & BCC3_SF_GLOB)
        {
            bofw_globl(BCC3_BOFW, #(E + BCC3_S_NAME));
        }
        else
        {
            if(f & BCC3_SF_REF)
            {
                bofw_label(BCC3_BOFW, #(E + BCC3_S_LABEL));
                poke16(BCC3_SNEXT, #(E + BCC3_S_LABEL) + 1);
            }
        }
        poke16(BCC3_SBASE, #(BCC3_SNEXT));
    }
    return BCC3_OK;
}

byte bcc3_endf()
{
    //ENDF: read 1 keeps the number of strings; read 2 writes each string
    //(LABEL, then one line "bytes, 0x00")
    word E;
    word P;
    word len;
    word n;

    E <- BCC3_SYMS + (#(BCC3_CUR) << 3);
    if(peek8(BCC3_READ) = 0)
    {
        poke16(E + BCC3_S_LABEL, #(BCC3_NSTR));
    }
    else
    {
        P <- BCC3_POOL;
        n <- 0;
        while(n < #(BCC3_NSTR))
        {
            bofw_label(BCC3_BOFW, #(BCC3_SBASE) + n);
            len <- #(P);
            memcpy(P + 2, BCC3_UNIT, len);
            poke8(BCC3_UNIT + len, 0);
            poke8(BCC3_ULEN, len + 1);
            bcc3_lend();
            P <- P + len + 2;
            n <- n + 1;
        }
        poke16(BCC3_SNEXT, #(BCC3_SNEXT) + n);
    }
    poke16(BCC3_CUR, BCC3_NONE);
    return BCC3_OK;
}

byte bcc3_lds(byte reg)
{
    //LDS / LDSD: the string goes to the pool (read 2), the line is .mv to its
    //label
    word len;
    word n;
    word used;
    word P;

    len <- bcc3_get16();
    used <- #(BCC3_POOLUSED);
    if(len > 254)
    {
        return bcc3_fail("string longer than 254 bytes");
    }
    if((used + len + 2) > BCC3_POOLLEN)
    {
        return bcc3_fail("too many strings");
    }
    P <- 0;
    if(peek8(BCC3_READ))
    {
        P <- BCC3_POOL + used;
        poke16(P, len);
        P <- P + 2;
    }
    bcc3_getn(P, len);
    poke16(BCC3_POOLUSED, used + len + 2);
    n <- #(BCC3_NSTR);
    poke16(BCC3_NSTR, n + 1);
    return bcc3_mv(reg, BCC3_R_LAB | (#(BCC3_SBASE) + n));
}

byte bcc3_call()
{
    //CALL sym: cal :F_name
    word s;

    s <- bcc3_get16();
    if(peek8(bcc3_sym(s) + BCC3_S_FLAGS) & BCC3_SF_SYMA)
    {
        return bcc3_fail("CALL of a raw asm label");
    }
    return bcc3_cal(s);
}

byte bcc3_op(byte code)
{
    //one op of the .IR (both reads); every op that is not handled here is an
    //error
    word v;
    word P;
    byte k;

    if(code = BCC3_I_SYM)
    {
        return bcc3_symop(0);
    }
    if(code = BCC3_I_SYMA)
    {
        return bcc3_symop(BCC3_SF_SYMA);
    }
    if(code = BCC3_I_LINK)
    {
        bcc3_name(BCC3_TMP);
        if(peek8(BCC3_READ))
        {
            upstring(BCC3_TMP);
            bofw_need(BCC3_BOFW, BCC3_TMP);
        }
        return BCC3_OK;
    }
    if(code = BCC3_I_ADDR)
    {
        //read 1 keeps them: the object has every ADDR before the first NEED
        k <- bcc3_get();
        v <- bcc3_get16();
        if(k > 2)
        {
            return bcc3_fail("unknown ADDR kind");
        }
        if(peek8(BCC3_READ) = 0)
        {
            if(peek8(BCC3_NADDR) = BCC3_AMAX)
            {
                return bcc3_fail("too many ADDR ops");
            }
            P <- BCC3_ADDRS + (peek8(BCC3_NADDR) * 3);
            poke8(P, k);
            poke16(P + 1, v);
            poke8(BCC3_NADDR, peek8(BCC3_NADDR) + 1);
        }
        return BCC3_OK;
    }
    if(code = BCC3_I_FUNC)
    {
        return bcc3_func();
    }
    if(#(BCC3_CUR) = BCC3_NONE)
    {
        return bcc3_fail("op outside a function");
    }
    if(code = BCC3_I_ENDF)
    {
        return bcc3_endf();
    }
    if(code = BCC3_I_RET)
    {
        return bcc3_l1(BCC3_X_RET);
    }
    if(code = BCC3_I_LDC)
    {
        return bcc3_ld(BCC3_X_MOVCS, bcc3_get16());
    }
    if(code = BCC3_I_LDCD)
    {
        return bcc3_ld(BCC3_X_MOVDS, bcc3_get16());
    }
    if(code = BCC3_I_LDS)
    {
        return bcc3_lds(BCC3_X_MOVCS);
    }
    if(code = BCC3_I_LDSD)
    {
        return bcc3_lds(BCC3_X_MOVDS);
    }
    if((code >= BCC3_I_LDVB) && (code <= BCC3_I_STVW))
    {
        return bcc3_var(code - BCC3_I_LDVB, bcc3_get16());
    }
    if(code = BCC3_I_ENTER)
    {
        return bcc3_move(bcc3_get16(), 0);
    }
    if(code = BCC3_I_LEAVE)
    {
        return bcc3_move(bcc3_get16(), 1);
    }
    if(code = BCC3_I_CALL)
    {
        return bcc3_call();
    }
    if(code = BCC3_I_LABEL)
    {
        //read 1 lays out the label; a jump of read 2 fills its offset in place
        //(no record)
        v <- bcc3_get16();
        if(v >= BCC3_LMAX)
        {
            return bcc3_fail("too many labels");
        }
        poke16(BCC3_LOFS + (v << 1), #(BCC3_SOFF));
        return BCC3_OK;
    }
    if((code >= BCC3_I_BIN) && (code <= BCC3_I_BINEND))
    {
        //the 17 BIN ops in .TOK order: * / % + - & | << >> <= >= > < && || = !=
        return bcc3_tpl(bcc3_skip(
            "5faa89 |5fab89 |5fac89 |5fa889 |5fa989 |5fba89 |5fbb89 |5fbd89 |"
            "5fbe89 |A5e 1800 2410 |B1800 2410 |A1800 2410 |B5e 1800 2410 |"
            "2180 5843 24b0 2190 5853 21b0 5843 57 5201 1800 2410 |5fbb89 |"
            "C1800 2410 |C1800 5e 2410 ", '|', code - BCC3_I_BIN));
    }
    k <- 0xff;
    if((code >= BCC3_I_DIVC) && (code <= BCC3_I_ANDF))
    {
        k <- code - BCC3_I_DIVC;
    }
    if((code >= BCC3_I_PUSH) && (code <= BCC3_I_SWAP))
    {
        k <- code - (BCC3_I_PUSH - 7);
    }
    if((code >= BCC3_I_DEREF) && (code <= BCC3_I_CMPR))
    {
        k <- code - (BCC3_I_DEREF - 10);
    }
    if(k != 0xff)
    {
        //DIVC MODC GEZ NEZ GTZ ORV ANDF, PUSH POPD SWAP, DEREF PEEK NOT INV
        //TEST CMP CMPR
        return bcc3_tpl(bcc3_skip(
            "D|E|1800 1401 |||2180 5843 24b0 5fb780 5fb2800001 |"
            "2180 5843 24b0 2190 5853 21b0 5843 57 5201 |88 84 |95 99 |"
            "2980 2540 94 98 |2980 2540 F|F|2180 5843 24b0 5fb2800001 |"
            "5fb780 |2180 5843 |5fa989 |5fa998 ", '|', k));
    }
    if(code = BCC3_I_CMPK)
    {
        //sub csci, value
        v <- bcc3_get16();
        bcc3_lb(BCC3_X_SUB);
        bcc3_lb(BCC3_X_SUBK);
        bcc3_lb(BCC3_X_IMM16);
        bcc3_lb(v >> 8);
        return bcc3_l1(v & 0xff);
    }
    if((code >= BCC3_I_JZ) && (code <= BCC3_I_JMP))
    {
        //JZ JNZ JC JNC: jrx z / nz / c / nc (condition 0x00 0x40 0x10 0x50);
        //JMP: xor a, jrx z
        v <- bcc3_get16();
        k <- code - BCC3_I_JZ;
        if(code = BCC3_I_JMP)
        {
            bcc3_aflag(0);
            k <- 0;
        }
        return bcc3_jump(((k & 1) << 6) | ((k & 2) << 3), v);
    }
    if(code = BCC3_I_ASMB)
    {
        return bcc3_asmb();
    }
    return bcc3_fail("unknown op");
}

byte bcc3_read()
{
    //one read of the open .IR after its header, closed at the end: read 1
    //(BCC3_READ 0) or read 2 (1)
    byte code;

    poke16(BCC3_CUR, BCC3_NONE);
    poke16(BCC3_SNEXT, 0);
    code <- bcc3_get();
    while(code)
    {
        bcc3_op(code);
        if(peek8(BCC3_BOFW + BOFW_C_ERR))
        {
            poke8(BCC3_FAILED, 1);
        }
        code <- bcc3_get();
    }
    if((peek8(BCC3_FAILED) = 0) && (#(BCC3_CUR) != BCC3_NONE))
    {
        bcc3_fail("no ENDF");
    }
    return bcc3_close();
}

byte bcc3_number()
{
    //after read 1: the LABEL numbers in definition order, a referenced local
    //function at its FUNC, then the strings
    //of each function after its code
    word i;
    word n;
    word nstr;
    word E;

    n <- 0;
    i <- 0;
    while(i < #(BCC3_NFUNC))
    {
        E <- BCC3_SYMS + (peek8(BCC3_FORD + i) << 3);
        nstr <- #(E + BCC3_S_LABEL);
        if((peek8(E + BCC3_S_FLAGS) & (BCC3_SF_GLOB | BCC3_SF_REF)) =
            BCC3_SF_REF)
        {
            poke16(E + BCC3_S_LABEL, n);
            n <- n + 1;
        }
        n <- n + nstr;
        i <- i + 1;
    }
}

byte bcc3_open()
{
    //opens NAME.IR and checks its header 49 01
    byte handle;

    poke8(BCC3_INPOS, 0);
    poke8(BCC3_INEND, 0);
    bcc3_drive(1);
    handle <- bdio_fbinopenr(BCC3_NAME, BDIO_FOPEN_MODE_BUFFERED);
    bcc3_drive(0);
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return bcc3_fail("file not found");
    }
    poke8(BCC3_IH, handle);
    poke8(BCC3_IOPEN, 1);
    if(bcc3_get() != 'I')
    {
        return bcc3_fail("not an IR file of version 1");
    }
    if(bcc3_get() != 1)
    {
        return bcc3_fail("not an IR file of version 1");
    }
    return BCC3_OK;
}

byte bcc3_close()
{
    //closes NAME.IR; returns BCC3_OK, or BCC3_ERR after an error
    if(peek8(BCC3_IOPEN))
    {
        poke8(BCC3_IOPEN, 0);
        bcc3_drive(1);
        bdio_fclose(peek8(BCC3_IH));
        bcc3_drive(0);
    }
    if(peek8(BCC3_FAILED))
    {
        return BCC3_ERR;
    }
    return BCC3_OK;
}

byte bcc3_pass(byte drive)
{
    //the compile; prints ok, or an error after which no NAME.O is left and
    //NAME.IR stays
    word P;
    byte i;

    poke8(BCC3_DRIVE, drive);
    if(bcc3_open() = BCC3_OK)
    {
        if(bcc3_read() = BCC3_OK)
        {
            bcc3_number();
            bcc3_drive(1);
            bdio_fdelete(BCC3_OUT);
            bcc3_drive(0);
            poke8(BCC3_READ, 1);
            if(bofw_open(BCC3_BOFW, drive, BCC3_OUT, BCC3_MOD) = BOFW_OK)
            {
                i <- 0;
                while(i < peek8(BCC3_NADDR))
                {
                    P <- BCC3_ADDRS + (i * 3);
                    bofw_addr(BCC3_BOFW, peek8(P), #(P + 1));
                    i <- i + 1;
                }
                if(bcc3_open() = BCC3_OK)
                {
                    bcc3_read();
                }
            }
            else
            {
                poke8(BCC3_FAILED, 1);
            }
        }
    }
    bcc3_close();
    if(peek8(BCC3_BOFW + BOFW_C_OPEN))
    {
        if(bofw_end(BCC3_BOFW) != BOFW_OK)
        {
            poke8(BCC3_FAILED, 1);
        }
    }
    bcc3_drive(1);
    if(peek8(BCC3_FAILED))
    {
        bdio_fdelete(BCC3_OUT);
    }
    else
    {
        bdio_fdelete(BCC3_NAME);
    }
    bcc3_drive(0);
    if(peek8(BCC3_FAILED) = 0)
    {
        putsnl("ok");
    }
}

byte main()
{
    word Pargs;
    byte i;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        bcc3_usage();
        return 0;
    }

    mzero(BCC3_STATE, BCC3_STATEEND - BCC3_STATE);
    mzero(BCC3_BOFW, BOFW_CTX_LEN);
    mfill(BCC3_RTNUM, BCC3_RTMAX << 1, 0xff);
    mfill(BCC3_LOFS, BCC3_LMAX << 1, 0xff);
    poke16(BCC3_CUR, BCC3_NONE);
    i <- argfile(Pargs, BCC3_NAME);
    memcpy(BCC3_NAME, BCC3_OUT, 8);
    memcpy("IR ", BCC3_NAME + 8, 3);
    memcpy("O  ", BCC3_OUT + 8, 3);

    //the module name: NAME without the spaces
    memcpy(BCC3_NAME, BCC3_MOD, 8);
    Pargs <- BCC3_MOD + 8;
    while((Pargs > BCC3_MOD) && (peek8(Pargs - 1) = ' '))
    {
        Pargs <- Pargs - 1;
    }
    poke8(Pargs, NULLCHAR);
    bcc3_pass(i);
}
