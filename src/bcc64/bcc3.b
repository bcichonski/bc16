#include bcc3.h
#link stdio

#code 0x4000
#heap 0xb000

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
        "usage: bcc3 [d:]name [-c|-s]",
        "-c: do not link, -s: only this pass");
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
         "stackheadroll stackvarget8 stackvarget16 stackvarset8 "
         "stackvarset16";
    if(id >= BCC3_RT_GT16)
    {
        P <- "gt16 gteq16 eq16 divc modc peek16 __stack";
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

#include bcc3code.b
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
    //the compile; prints ok and returns BCC3_OK, or BCC3_ERR after an
    //error, when no NAME.O is left and NAME.IR stays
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
    if(peek8(BCC3_FAILED))
    {
        return BCC3_ERR;
    }
    putsnl("ok");
    return BCC3_OK;
}

byte main()
{
    word Pargs;
    byte i;
    byte option;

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
    //read the switch first: argfile ends the command line at the name
    option <- getexactswitch(strnextword(Pargs), "CS");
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
    //-c and -s both stop here; BCC3_IN is free once the files are closed
    if((bcc3_pass(i) = BCC3_OK) && (option = 0))
    {
        argchain(BCC3_IN, "blink", i, BCC3_NAME, 0);
    }
}
