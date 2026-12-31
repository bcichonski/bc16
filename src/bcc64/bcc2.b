#include bcc2.h
#link stdio

#code 0x4000
#heap 0xb800

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h

byte bcc2_usage()
{
    printusage("bcc2: compile the token stream NAME.TOK to the IR NAME.IR"
        " (pass 2)",
        "usage: bcc2 [d:]name [-c|-s]",
        "-c: do not link, -s: only this pass");
}

byte bcc2_putcount(word P)
{
    //prints a counted name (length, characters)
    byte n;

    n <- peek8(P);
    while(n)
    {
        P <- P + 1;
        putc(peek8(P));
        n <- n - 1;
    }
}

byte bcc2_say(word Pkind, word Ptext)
{
    //prints "NAME.EXT:line:", Pkind (" error: " or " warning: "), Ptext and the
    //name of BCC2_SAYID for the current token
    word id;

    bcc2_putcount(BCC2_FILE);
    putc(':');
    putdecw(#(BCC2_LINE));
    putc(':');
    puts(Pkind);
    puts(Ptext);
    id <- #(BCC2_SAYID);
    if(id)
    {
        putc(' ');
        bcc2_putcount(bcc2_name(id - 1));
    }
    putnl();
}

byte bcc2_fail(word Ptext)
{
    //prints the first error only; the compile stops (bcc2_next returns 0 from
    //now on)
    if(peek8(BCC2_FAILED) = 0)
    {
        bcc2_say(" error: ", Ptext);
    }
    poke8(BCC2_FAILED, 1);
    return BCC2_ERR;
}

byte bcc2_failn(word Ptext, word id)
{
    //an error that names identifier id
    poke16(BCC2_SAYID, id + 1);
    return bcc2_fail(Ptext);
}

byte bcc2_warn(word Ptext, word id)
{
    //a warning that names identifier id; the compile goes on
    poke16(BCC2_SAYID, id + 1);
    bcc2_say(" warning: ", Ptext);
    poke16(BCC2_SAYID, 0);
}

byte bcc2_drive(byte on)
{
    //selects the drive of the files silently (on) or the active drive again
    //(off), around each bdio file call
    byte active;
    byte target;

    active <- bdio_getdrive();
    target <- active;
    if(on)
    {
        target <- peek8(BCC2_DRIVE);
    }
    if(peek8(BCC2_DRIVE) != active)
    {
        bdio_setdrive(target, TRUE);
    }
}

byte bcc2_get()
{
    //the next byte of the .TOK, 0 after an error
    word got;
    byte pos;

    if(peek8(BCC2_FAILED))
    {
        return 0;
    }
    pos <- peek8(BCC2_INPOS);
    if(pos = peek8(BCC2_INEND))
    {
        bcc2_drive(1);
        got <- bdio_fbinbufread(peek8(BCC2_IH), BCC2_IN, BCC2_INLEN);
        bcc2_drive(0);
        if((got = 0) || (got > BCC2_INLEN))
        {
            bcc2_fail("unexpected end of file");
            return 0;
        }
        poke8(BCC2_INEND, got);
        pos <- 0;
    }
    poke8(BCC2_INPOS, pos + 1);
    return peek8(BCC2_IN + pos);
}

word bcc2_get16()
{
    //big-endian, as both formats have it
    word value;

    value <- bcc2_get() << 8;
    return value | bcc2_get();
}

byte bcc2_getn(word Pdest, word len)
{
    while(len)
    {
        poke8(Pdest, bcc2_get());
        Pdest <- Pdest + 1;
        len <- len - 1;
    }
}

byte bcc2_flush()
{
    //writes the bytes in BCC2_OBUF to the .IR (nothing after an error)
    word len;

    len <- peek8(BCC2_OPOS);
    poke8(BCC2_OPOS, 0);
    if(len && (peek8(BCC2_FAILED) = 0))
    {
        bcc2_drive(1);
        len <- len - bdio_fbinbufwrite(peek8(BCC2_OH), BCC2_OBUF, len);
        bcc2_drive(0);
        if(len)
        {
            return bcc2_fail("disc full");
        }
    }
    return BCC2_OK;
}

byte bcc2_put(byte value)
{
    byte pos;

    pos <- peek8(BCC2_OPOS);
    poke8(BCC2_OBUF + pos, value);
    pos <- pos + 1;
    poke8(BCC2_OPOS, pos);
    if(pos = BCC2_OBUFLEN)
    {
        return bcc2_flush();
    }
    return BCC2_OK;
}

byte bcc2_put16(word value)
{
    bcc2_put(value >> 8);
    return bcc2_put(value & 0xff);
}

byte bcc2_putn(word Psrc, word len)
{
    while(len)
    {
        bcc2_put(peek8(Psrc));
        Psrc <- Psrc + 1;
        len <- len - 1;
    }
    return BCC2_OK;
}

byte bcc2_op16(byte code, word value)
{
    //an op with one 16-bit payload
    bcc2_put(code);
    return bcc2_put16(value);
}

byte bcc2_file()
{
    //a FILE marker: the file of the next tokens; BCC2_INMAIN 1 in a .B file:
    //the main file NAME.B or a part of it (C31), not a header
    byte len;

    len <- bcc2_get();
    if((len = 0) || (len > BCC2_FILEMAX))
    {
        return bcc2_fail("bad token file");
    }
    poke8(BCC2_FILE, len);
    bcc2_getn(BCC2_FILE + 1, len);
    poke8(BCC2_INMAIN, 0);
    if((peek8(BCC2_FILE + len - 1) = '.') && (peek8(BCC2_FILE + len) = 'B'))
    {
        poke8(BCC2_INMAIN, 1);
    }
    return BCC2_OK;
}

byte bcc2_next()
{
    //the next token (see bcc2.h), 0 at the end of the stream and after an error
    word code;
    word n;
    word P;
    word Plimits;

    if(peek8(BCC2_BACK))
    {
        poke8(BCC2_BACK, 0);
        return peek8(BCC2_TOK);
    }
    n <- #(BCC2_PEND);
    poke16(BCC2_PEND, 0);
    while(n && (peek8(BCC2_FAILED) = 0))
    {
        bcc2_get();
        n <- n - 1;
    }
    code <- bcc2_get();
    while((code = BCC2_T_LINE) || (code = BCC2_T_FILE))
    {
        if(code = BCC2_T_LINE)
        {
            poke16(BCC2_LINE, bcc2_get16());
        }
        else
        {
            bcc2_file();
        }
        code <- bcc2_get();
    }
    if(code >= BCC2_T_ID)
    {
        n <- code - BCC2_T_ID;
        code <- BCC2_T_IDW;
    }
    else
    {
        if(code = BCC2_T_IDW)
        {
            n <- bcc2_get16();
        }
    }
    if(code = BCC2_T_IDW)
    {
        code <- BCC2_T_ID;
        if(n >= #(BCC2_IDNEXT))
        {
            bcc2_fail("bad token file");
        }
    }
    if(code = BCC2_T_NEWID)
    {
        //appends the name to the identifier table
        code <- BCC2_T_ID;
        n <- #(BCC2_IDNEXT);
        P <- BCC2_NAMES + (#(BCC2_NAMEUSED));
        Plimits <- bcc2_get();
        if((n >= BCC2_IDMAX) ||
            ((P + Plimits + 1) > (BCC2_NAMES + BCC2_NAMESLEN)))
        {
            bcc2_fail("identifier table full");
        }
        else
        {
            poke8(P, Plimits);
            bcc2_getn(P + 1, Plimits);
            poke16(BCC2_IDX + (n << 1), P);
            poke16(BCC2_NAMEUSED, (P - BCC2_NAMES) + Plimits + 1);
            poke16(BCC2_IDNEXT, n + 1);
        }
    }
    if(code = BCC2_T_NUM)
    {
        n <- bcc2_get16();
    }
    if(code = BCC2_T_STR)
    {
        n <- bcc2_get();
        poke16(BCC2_PEND, n);
    }
    if(code = BCC2_T_STRW)
    {
        code <- BCC2_T_STR;
        n <- bcc2_get16();
        poke16(BCC2_PEND, n);
    }
    if(code = BCC2_T_LINK)
    {
        n <- bcc2_get();
        poke8(BCC2_TEXT, n);
        bcc2_getn(BCC2_TEXT + 1, n);
    }
    if(code = BCC2_T_ADDR)
    {
        poke8(BCC2_KIND, bcc2_get());
        n <- bcc2_get16();
    }
    if((code > BCC2_T_STRW) && (code < BCC2_T_ID))
    {
        //keywords 10-16, punctuation 20-28, unary 30-32, binary 40-50 (C25)
        Plimits <- "682?0";
        if((code < 0x10) || (code > 0x50))
        {
            bcc2_fail("bad token file");
        }
        else
        {
            if((code & 0x0f) > (peek8(Plimits + (code >> 4) - 1) - '0'))
            {
                bcc2_fail("bad token file");
            }
        }
    }
    if(peek8(BCC2_FAILED))
    {
        code <- BCC2_T_EOF;
    }
    poke16(BCC2_VAL, n);
    poke8(BCC2_TOK, code);
    return code;
}

#include bcc2expr.b
#include bcc2stmt.b
byte bcc2_body()
{
    //read 2: the statements of a body or block up to its closing brace;
    //BCC2_RETLAST tells whether the last was a return
    byte t;

    t <- bcc2_next();
    while((t != BCC2_S_RBRACE) && (peek8(BCC2_FAILED) = 0))
    {
        poke8(BCC2_RETLAST, bcc2_statement());
        t <- bcc2_next();
    }
}

byte bcc2_function()
{
    //a function head and its body: read 1 adds the entry (and its parameter
    //names), the frame size; read 2 writes
    //the body's ops
    word E;
    word P;
    word frame;
    word types;
    word id;
    byte n;
    byte i;

    if(bcc2_head() != BCC2_OK)
    {
        return BCC2_ERR;
    }
    id <- #(BCC2_HID);
    n <- peek8(BCC2_IDFN + id);
    if(n = 0)
    {
        //bcc2_head has checked the table room and the parameter names
        n <- peek8(BCC2_NFUNC);
        E <- BCC2_FUNCS + (n * BCC2_F_LEN);
        poke16(E + BCC2_F_ID, id);
        poke8(E + BCC2_F_FLAGS, peek8(BCC2_HFLAGS) & BCC2_FL_STAR);
        poke8(E + BCC2_F_N, peek8(BCC2_HN));
        poke16(E + BCC2_F_TYPES, #(BCC2_HTYPES));
        n <- n + 1;
        poke8(BCC2_NFUNC, n);
        poke8(BCC2_IDFN + id, n);
        //the parameter names of this first declaration, each one once (checked
        //by bcc2_head)
        P <- BCC2_POOL + #(BCC2_POOLUSED);
        i <- 0;
        while(i < peek8(BCC2_HN))
        {
            poke8(P + i, #(BCC2_HPAR + (i << 1)));
            i <- i + 1;
        }
        poke16(BCC2_POOLUSED, (P + i) - BCC2_POOL);
    }
    if((peek8(BCC2_HFLAGS) & BCC2_FL_BODY) = 0)
    {
        return BCC2_OK;
    }
    n <- n - 1;
    E <- BCC2_FUNCS + (n * BCC2_F_LEN);
    types <- #(E + BCC2_F_TYPES);
    if(peek8(BCC2_READ) = 0)
    {
        //the frame: the hidden count word of a variadic function and the
        //parameters of the first declaration
        frame <- 0;
        if(peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR)
        {
            frame <- 2;
        }
        id <- peek8(E + BCC2_F_N);
        while(id)
        {
            frame <- frame + 1 + (types & 1);
            types <- types >> 1;
            id <- id - 1;
        }
        poke16(E + BCC2_F_FRAME, bcc2_skip(frame));
        return BCC2_OK;
    }
    bcc2_put(BCC2_I_FUNC);
    bcc2_put16(n);
    bcc2_put(peek8(BCC2_HFLAGS) & BCC2_FL_GLOBAL);
    frame <- #(E + BCC2_F_FRAME);
    poke16(BCC2_FRAME, frame);
    bcc2_move(BCC2_I_ENTER, frame);
    //the frame scope: the hidden count word, the parameters (offsets from 0 -
    //frame up), then the locals
    poke16(BCC2_SBASE, 0);
    poke16(BCC2_SOFF, 0 - frame);
    poke8(BCC2_SKIND, 0);
    poke8(BCC2_NLOC, 0);
    poke8(BCC2_DEPTH, 1);
    if(peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR)
    {
        bcc2_local(0xffff, 1, BCC2_L_PARAM);
    }
    P <- BCC2_POOL;
    while(E != BCC2_FUNCS)
    {
        E <- E - BCC2_F_LEN;
        P <- P + peek8(E + BCC2_F_N);
    }
    i <- peek8(BCC2_FUNCS + (n * BCC2_F_LEN) + BCC2_F_N);
    while(i)
    {
        bcc2_local(peek8(P), types & 1, BCC2_L_PARAM);
        types <- types >> 1;
        P <- P + 1;
        i <- i - 1;
    }
    poke8(BCC2_RETLAST, 0);
    bcc2_body();
    if(peek8(BCC2_RETLAST) = 0)
    {
        bcc2_move(BCC2_I_LEAVE, frame);
        bcc2_put(BCC2_I_RET);
    }
    return bcc2_put(BCC2_I_ENDF);
}

byte bcc2_read()
{
    //one read of the open .TOK after its header, closed at the end: read 1
    //(BCC2_READ 0) or read 2 (1)
    byte t;

    poke16(BCC2_IDNEXT, 0);
    poke16(BCC2_NAMEUSED, 0);
    t <- bcc2_next();
    while(t)
    {
        if(t = BCC2_T_LINK)
        {
            if(peek8(BCC2_READ) = 0)
            {
                bcc2_put(BCC2_I_LINK);
                bcc2_putn(BCC2_TEXT, peek8(BCC2_TEXT) + 1);
            }
        }
        else
        {
            if(t = BCC2_T_ADDR)
            {
                if(peek8(BCC2_READ) = 0)
                {
                    bcc2_put(BCC2_I_ADDR);
                    bcc2_put(peek8(BCC2_KIND));
                    bcc2_put16(#(BCC2_VAL));
                }
            }
            else
            {
                if((t = BCC2_S_WORD) || (t = BCC2_S_BYTE))
                {
                    bcc2_function();
                }
                else
                {
                    bcc2_fail("unexpected token");
                }
            }
        }
        t <- bcc2_next();
    }
    return bcc2_close();
}

byte bcc2_open()
{
    //opens NAME.TOK and checks its header 54 01
    byte handle;

    poke8(BCC2_INPOS, 0);
    poke8(BCC2_INEND, 0);
    poke8(BCC2_BACK, 0);
    poke16(BCC2_PEND, 0);
    bcc2_drive(1);
    handle <- bdio_fbinopenr(BCC2_NAME, BDIO_FOPEN_MODE_BUFFERED);
    bcc2_drive(0);
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return bcc2_fail("file not found");
    }
    poke8(BCC2_IH, handle);
    poke8(BCC2_IOPEN, 1);
    if(bcc2_get() != 'T')
    {
        return bcc2_fail("not a token file of version 1");
    }
    if(bcc2_get() != 1)
    {
        return bcc2_fail("not a token file of version 1");
    }
    return BCC2_OK;
}

byte bcc2_close()
{
    //closes NAME.TOK; returns BCC2_OK, or BCC2_ERR after an error
    if(peek8(BCC2_IOPEN))
    {
        poke8(BCC2_IOPEN, 0);
        bcc2_drive(1);
        bdio_fclose(peek8(BCC2_IH));
        bcc2_drive(0);
    }
    if(peek8(BCC2_FAILED))
    {
        return BCC2_ERR;
    }
    return BCC2_OK;
}

byte bcc2_pass(byte drive)
{
    //the compile; prints ok and returns BCC2_OK, or BCC2_ERR after an
    //error, when no NAME.IR is left and NAME.TOK stays
    word E;
    byte handle;
    byte result;

    poke8(BCC2_DRIVE, drive);
    if(bcc2_open() = BCC2_OK)
    {
        bcc2_drive(1);
        bdio_fdelete(BCC2_OUT);
        handle <- BDIO_FOPEN_FNAME_NOTFOUND;
        if(bdio_fcreate(BCC2_OUT,
            BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE) = BDIO_FCREATE_OK)
        {
            handle <- bdio_fbinopenw(BCC2_OUT, BDIO_FOPEN_MODE_BUFFERED);
        }
        bcc2_drive(0);
        if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
        {
            bcc2_fail("cannot create file");
        }
        else
        {
            poke8(BCC2_OH, handle);
            poke8(BCC2_OOPEN, 1);
            bcc2_put('I');
            bcc2_put(1);
            if(bcc2_read() = BCC2_OK)
            {
                //one SYM per function in table order
                E <- BCC2_FUNCS;
                while(E < (BCC2_FUNCS + (peek8(BCC2_NFUNC) * BCC2_F_LEN)))
                {
                    bcc2_put(BCC2_I_SYM);
                    bcc2_putn(bcc2_name(#(E + BCC2_F_ID)),
                        peek8(bcc2_name(#(E + BCC2_F_ID))) + 1);
                    E <- E + BCC2_F_LEN;
                }
                poke8(BCC2_READ, 1);
                if(bcc2_open() = BCC2_OK)
                {
                    bcc2_read();
                }
            }
            bcc2_put(BCC2_I_END);
            bcc2_flush();
        }
    }
    bcc2_close();
    bcc2_drive(1);
    if(peek8(BCC2_OOPEN))
    {
        result <- bdio_fclose(handle);
        if(result != handle)
        {
            if(result = BDIO_FILE_DISC_FULL)
            {
                bcc2_fail("disc full");
            }
            else
            {
                bcc2_fail("cannot close file");
            }
        }
        if(peek8(BCC2_FAILED))
        {
            bdio_fdelete(BCC2_OUT);
        }
    }
    if(peek8(BCC2_FAILED) = 0)
    {
        bdio_fdelete(BCC2_NAME);
    }
    bcc2_drive(0);
    if(peek8(BCC2_FAILED))
    {
        return BCC2_ERR;
    }
    putsnl("ok");
    return BCC2_OK;
}

byte main()
{
    word Pargs;
    word Pd;
    word Pswitch;
    byte drive;
    byte option;
    byte i;
    byte char;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        bcc2_usage();
        return 0;
    }

    mzero(BCC2_STATE, BCC2_STATEEND - BCC2_STATE);
    mzero(BCC2_IDFN, BCC2_IDMAX);
    mzero(BCC2_IDSY, BCC2_IDMAX);
    //read the switch first: argfile ends the command line at the name
    option <- getexactswitch(strnextword(Pargs), "CS");
    drive <- argfile(Pargs, BCC2_NAME);
    memcpy(BCC2_NAME, BCC2_OUT, 8);
    memcpy("TOK", BCC2_NAME + 8, 3);
    memcpy("IR ", BCC2_OUT + 8, 3);

    //the file of the diagnostics before the first FILE marker: NAME.TOK
    Pd <- BCC2_FILE + 1;
    i <- 0;
    while(i < 8)
    {
        char <- peek8(BCC2_NAME + i);
        if(char != ' ')
        {
            poke8(Pd, char);
            Pd <- Pd + 1;
        }
        i <- i + 1;
    }
    memcpy(".TOK", Pd, 4);
    poke8(BCC2_FILE, (Pd - BCC2_FILE) + 3);
    //-s stops here, -c goes on to the next pass; BCC2_OBUF is free once the
    //files are closed
    if((bcc2_pass(drive) = BCC2_OK) && (option != 2))
    {
        Pswitch <- 0;
        if(option)
        {
            Pswitch <- "-c";
        }
        argchain(BCC2_OBUF, "bcc3", drive, BCC2_NAME, Pswitch);
    }
}
