#include bcc.h
#link stdio

#code 0x4000
#heap 0xa800

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include rdr.b
#include pre.b
#include bdioh.h
#include stdio.h

byte bcc_usage()
{
    printusage("bcc: compile NAME.B to the token stream NAME.TOK (pass 1)",
        "usage: bcc [d:]name [-c|-s]",
        "-c: do not link, -s: only this pass");
}

byte bcc_fail(word Ptext)
{
    //prints the error for the current line once; the compile stops
    if(peek8(BCC_FAILED) = 0)
    {
        rdr_error(BCC_PRE, Ptext);
    }
    poke8(BCC_FAILED, 1);
    return BCC_ERR;
}

byte bcc_drive(byte on)
{
    //selects the drive of the .TOK silently (on) or the active drive again
    //(off), around each bdio file call
    byte active;
    byte target;

    active <- bdio_getdrive();
    target <- active;
    if(on)
    {
        target <- peek8(BCC_DRIVE);
    }
    if(peek8(BCC_DRIVE) != active)
    {
        bdio_setdrive(target, TRUE);
    }
}

byte bcc_flush()
{
    //writes the bytes in BCC_BUF to the .TOK (nothing after an error)
    word len;

    len <- peek8(BCC_POS);
    poke8(BCC_POS, 0);
    if(len && (peek8(BCC_FAILED) = 0))
    {
        bcc_drive(1);
        len <- len - bdio_fbinbufwrite(peek8(BCC_HANDLE), BCC_BUF, len);
        bcc_drive(0);
        if(len)
        {
            return bcc_fail("disc full");
        }
    }
    return BCC_OK;
}

byte bcc_put(byte value)
{
    byte pos;

    pos <- peek8(BCC_POS);
    poke8(BCC_BUF + pos, value);
    pos <- pos + 1;
    poke8(BCC_POS, pos);
    if(pos = BCC_BUFLEN)
    {
        return bcc_flush();
    }
    return BCC_OK;
}

byte bcc_put16(word value)
{
    //big-endian, as the .TOK format has it
    bcc_put(value >> 8);
    return bcc_put(value & 0xff);
}

byte bcc_putn(word Psrc, word len)
{
    while(len)
    {
        bcc_put(peek8(Psrc));
        Psrc <- Psrc + 1;
        len <- len - 1;
    }
    return BCC_OK;
}

byte bcc_mark()
{
    //the lazy markers before a token: FILE (then LINE) for another file, else
    //LINE for another line
    word Pcat;
    word Pd;
    word line;
    byte i;
    byte char;
    byte force;

    Pcat <- rdr_catname(BCC_PRE);
    line <- rdr_lineno(BCC_PRE);
    force <- 0;
    if(pre_same(Pcat, BCC_FILE, 11) = 0)
    {
        //the catalog name as NAME.EXT (no dot when the extension is blank)
        memcpy(Pcat, BCC_FILE, 11);
        Pd <- BCC_FNAME + 1;
        i <- 0;
        while(i < 11)
        {
            char <- peek8(Pcat + i);
            if((i = 8) && (char != ' '))
            {
                poke8(Pd, '.');
                Pd <- Pd + 1;
            }
            if(char != ' ')
            {
                poke8(Pd, char);
                Pd <- Pd + 1;
            }
            i <- i + 1;
        }
        poke8(BCC_FNAME, (Pd - BCC_FNAME) - 1);
        bcc_put(BCC_T_FILE);
        bcc_putn(BCC_FNAME, Pd - BCC_FNAME);
        force <- 1;
    }
    if(force || (line != (#(BCC_LINE))))
    {
        poke16(BCC_LINE, line);
        bcc_put(BCC_T_LINE);
        bcc_put16(line);
    }
}

byte bcc_jflush()
{
    //writes the pending joined literal (#260) as one STR
    byte len;

    len <- peek8(BCC_JLEN);
    poke8(BCC_JLEN, 0);
    bcc_put(BCC_T_STR);
    bcc_put(len);
    return bcc_putn(BCC_JBUF, len);
}

byte bcc_begin(byte kind)
{
    //before a token of the kind (BCC_K_*): the join check, the pending
    //literal and the lazy markers. A STR after a STR adds to it (no marker)
    byte last;

    last <- peek8(BCC_LAST);
    if((last | kind) = (BCC_K_NAME | BCC_K_STR))
    {
        return bcc_fail("only string literals can be joined");
    }
    poke8(BCC_LAST, kind);
    if(last = BCC_K_STR)
    {
        if(kind = BCC_K_STR)
        {
            return BCC_OK;
        }
        bcc_jflush();
    }
    if(peek8(BCC_MARKED) = 0)
    {
        bcc_mark();
        poke8(BCC_MARKED, 1);
    }
    return BCC_OK;
}

byte bcc_hash(word P, word len)
{
    //the chain of a name: its length plus the sum of its characters, 6 bits
    byte h;

    h <- len;
    while(len)
    {
        len <- len - 1;
        h <- h + peek8(P + len);
    }
    return h & 0x3f;
}

word bcc_newid(word P, word len, word number)
{
    //adds the name (len characters at P) with its number to the identifier
    //table; the entry, or 0 when full
    word Phead;
    word Pent;
    word used;

    used <- #(BCC_IDUSED);
    if((used + len + 5) > BCC_IDSLEN)
    {
        bcc_fail("identifier table full");
        return 0;
    }
    Phead <- BCC_HASH + (bcc_hash(P, len) * 2);
    Pent <- BCC_IDS + used;
    poke16(Pent, #(Phead));
    poke16(Phead, Pent);
    poke16(Pent + 2, number);
    poke8(Pent + 4, len);
    memcpy(P, Pent + 5, len);
    poke16(BCC_IDUSED, used + len + 5);
    return Pent;
}

word bcc_lookup(word P, word len)
{
    //the identifier table entry of the name (len characters at P), or 0
    word Pent;

    Pent <- #(BCC_HASH + (bcc_hash(P, len) * 2));
    while(Pent)
    {
        if(peek8(Pent + 4) = len)
        {
            if(pre_same(P, Pent + 5, len))
            {
                return Pent;
            }
        }
        Pent <- #(Pent);
    }
    return 0;
}

byte bcc_ident(word P, word len)
{
    //a keyword, or an identifier: NEWID the first time, then 80+n or IDW n
    word Pent;
    word n;

    Pent <- bcc_lookup(P, len);
    if(Pent = 0)
    {
        if(bcc_begin(BCC_K_NAME))
        {
            return BCC_ERR;
        }
        n <- #(BCC_IDNEXT);
        if(bcc_newid(P, len, n) = 0)
        {
            return BCC_ERR;
        }
        poke16(BCC_IDNEXT, n + 1);
        bcc_put(BCC_T_NEWID);
        bcc_put(len);
        return bcc_putn(P, len);
    }
    n <- #(Pent + 2);
    if(n & BCC_KEY)
    {
        bcc_begin(BCC_K_OTHER);
        return bcc_put(n & 0xff);
    }
    if(bcc_begin(BCC_K_NAME))
    {
        return BCC_ERR;
    }
    if(n < 0x80)
    {
        return bcc_put(BCC_T_ID + n);
    }
    bcc_put(BCC_T_IDW);
    return bcc_put16(n);
}

byte bcc_link(word Pname)
{
    //LINK name, once per compile in first-seen order
    word P;
    word Pend;
    word len;

    len <- pre_len(Pname);
    P <- BCC_LINKS;
    Pend <- BCC_LINKS + (#(BCC_LINKUSED));
    while(P < Pend)
    {
        if(peek8(P) = len)
        {
            if(pre_same(P + 1, Pname, len))
            {
                return BCC_OK;
            }
        }
        P <- P + 1 + peek8(P);
    }
    if((Pend + len + 1) > (BCC_LINKS + BCC_LINKSLEN))
    {
        return bcc_fail("link table full");
    }
    poke8(Pend, len);
    memcpy(Pname, Pend + 1, len);
    poke16(BCC_LINKUSED, (Pend - BCC_LINKS) + len + 1);
    bcc_begin(BCC_K_OTHER);
    bcc_put(BCC_T_LINK);
    return bcc_putn(Pend, len + 1);
}

byte bcc_number(word P, word Pend)
{
    //NUM of the number token P..Pend: decimal (no leading zero) or 0x and hex
    //digits, at most 0xffff
    word value;
    byte base;
    byte digit;

    base <- 10;
    if((peek8(P) = '0') && ((Pend - P) > 1))
    {
        if((peek8(P + 1) != 'x') || ((Pend - P) = 2))
        {
            return bcc_fail("malformed number");
        }
        base <- 16;
        P <- P + 2;
    }
    value <- 0;
    while(P < Pend)
    {
        digit <- (peek8(P) | 0x20) - '0';
        if(digit > 9)
        {
            digit <- digit - 39;
        }
        if(digit >= base)
        {
            return bcc_fail("malformed number");
        }
        if(value > ((0xffff - digit) / base))
        {
            return bcc_fail("number above 0xffff");
        }
        value <- (value * base) + digit;
        P <- P + 1;
    }
    if(bcc_begin(BCC_K_NAME))
    {
        return BCC_ERR;
    }
    bcc_put(BCC_T_NUM);
    return bcc_put16(value);
}

word bcc_symbol(word P)
{
    //the symbol at P by longest match: (length << 8) | its code, or 0. Entries:
    //length, text, code + 0x20
    word T;
    byte n;
    byte char;

    T <- "3***H2<-G2<<g2>>h2<=i2>=j2&&m2||n2!=p1"
         "(@1)A1{B1}C1,D1;E1:F1#P1!Q1~R1*`1/a1%b1"
         "+c1-d1&e1|f1>k1<l1=o";
    char <- peek8(P);
    while(peek8(T))
    {
        n <- peek8(T) - '0';
        if(peek8(T + 1) = char)
        {
            if(pre_same(P, T + 1, n))
            {
                return (n << 8) | (peek8(T + 1 + n) - 0x20);
            }
        }
        T <- T + n + 2;
    }
    return 0;
}

byte bcc_line(word P)
{
    //lexes one expanded line (bc_tok.lex) and writes its tokens
    word Pend;
    word code;
    word len;
    word n;
    byte char;

    while(peek8(BCC_FAILED) = 0)
    {
        char <- peek8(P);
        if((char = ' ') || (char = PRE_CH_TAB))
        {
            P <- P + 1;
        }
        else
        {
            if((char = 0) || ((char = '/') && (peek8(P + 1) = '/')))
            {
                return BCC_OK;
            }
            Pend <- P + 1;
            if(pre_isident(char) && (char != '_'))
            {
                while(pre_isident(peek8(Pend)))
                {
                    Pend <- Pend + 1;
                }
                if(char > '9')
                {
                    bcc_ident(P, Pend - P);
                }
                else
                {
                    bcc_number(P, Pend);
                }
            }
            else
            {
                if(char = PRE_CH_QUOTE)
                {
                    if((peek8(P + 1) = 0) || (peek8(P + 2) != PRE_CH_QUOTE))
                    {
                        return bcc_fail("unterminated char literal");
                    }
                    if(bcc_begin(BCC_K_NAME))
                    {
                        return BCC_ERR;
                    }
                    bcc_put(BCC_T_NUM);
                    bcc_put16(peek8(P + 1));
                    Pend <- P + 3;
                }
                else
                {
                    if(char = PRE_CH_DQUOTE)
                    {
                        while(peek8(Pend) != PRE_CH_DQUOTE)
                        {
                            if(peek8(Pend) = 0)
                            {
                                return bcc_fail("unterminated string");
                            }
                            Pend <- Pend + 1;
                        }
                        //held in BCC_JBUF: adjacent literals join (#260)
                        if(bcc_begin(BCC_K_STR))
                        {
                            return BCC_ERR;
                        }
                        len <- (Pend - P) - 1;
                        n <- peek8(BCC_JLEN);
                        if((n + len) > BCC_JMAX)
                        {
                            return bcc_fail("string longer than 254 bytes");
                        }
                        memcpy(P + 1, BCC_JBUF + n, len);
                        poke8(BCC_JLEN, n + len);
                        Pend <- Pend + 1;
                    }
                    else
                    {
                        code <- bcc_symbol(P);
                        if(code = 0)
                        {
                            return bcc_fail("character starts no token");
                        }
                        bcc_begin(BCC_K_OTHER);
                        bcc_put(code & 0xff);
                        Pend <- P + (code >> 8);
                    }
                }
            }
            P <- Pend;
        }
    }
    return BCC_ERR;
}

byte bcc_pass(byte drive)
{
    //the compile; prints ok and returns BCC_OK, or BCC_ERR after an
    //error, when no NAME.TOK is left
    word P;
    word Pend;
    word n;
    byte handle;
    byte result;

    //the keywords are identifier entries with the number BCC_KEY | their code
    //(10-16)
    P <- "word byte if else while return asm";
    n <- BCC_KEY | 0x10;
    while(peek8(P))
    {
        Pend <- pre_wordend(P);
        bcc_newid(P, Pend - P, n);
        n <- n + 1;
        P <- pre_skipblanks(Pend);
    }

    poke8(BCC_DRIVE, drive);
    bcc_drive(1);
    bdio_fdelete(BCC_OUT);
    bcc_drive(0);
    poke8(BCC_FAILED, 1);
    if(pre_open(BCC_PRE, BCC_TABLE, BCC_TABLELEN, drive, BCC_NAME) = PRE_OK)
    {
        poke8(BCC_FAILED, 0);
        pre_objmode(BCC_PRE, 1);
        handle <- BDIO_FOPEN_FNAME_NOTFOUND;
        bcc_drive(1);
        if(bdio_fcreate(BCC_OUT,
            BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE) = BDIO_FCREATE_OK)
        {
            handle <- bdio_fbinopenw(BCC_OUT, BDIO_FOPEN_MODE_BUFFERED);
        }
        bcc_drive(0);
        if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
        {
            bcc_fail("cannot create file");
        }
        else
        {
            poke8(BCC_HANDLE, handle);
            bcc_put('T');
            bcc_put(1);
            result <- PRE_LINE;
            while((result != PRE_EOF) && (peek8(BCC_FAILED) = 0))
            {
                result <- pre_next(BCC_PRE);
                poke8(BCC_MARKED, 0);
                if(result = PRE_ERR)
                {
                    poke8(BCC_FAILED, 1);
                }
                if(result = PRE_LINE)
                {
                    bcc_line(pre_text(BCC_PRE));
                }
                if(result = PRE_EV_LINK)
                {
                    bcc_link(pre_text(BCC_PRE));
                }
                if(result >= PRE_EV_CODE)
                {
                    //ADDR kind value: PRE address events in BOF order
                    bcc_begin(BCC_K_OTHER);
                    bcc_put(BCC_T_ADDR);
                    bcc_put(result - PRE_EV_CODE);
                    bcc_put16(pre_value(BCC_PRE));
                }
            }
            if(peek8(BCC_LAST) = BCC_K_STR)
            {
                bcc_jflush();
            }
            bcc_put(BCC_T_EOF);
            bcc_flush();
            bcc_drive(1);
            result <- bdio_fclose(handle);
            if(result != handle)
            {
                if(result = BDIO_FILE_DISC_FULL)
                {
                    bcc_fail("disc full");
                }
                else
                {
                    bcc_fail("cannot close file");
                }
            }
            if(peek8(BCC_FAILED))
            {
                bdio_fdelete(BCC_OUT);
            }
            bcc_drive(0);
        }
        pre_close(BCC_PRE);
    }
    if(peek8(BCC_FAILED))
    {
        return BCC_ERR;
    }
    putsnl("ok");
    return BCC_OK;
}

byte main()
{
    word Pargs;
    word Pswitch;
    byte drive;
    byte option;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        bcc_usage();
        return 0;
    }

    mzero(BCC_HASH, BCC_VARSEND - BCC_HASH);
    //read the switch first: argfile ends the command line at the name
    option <- getexactswitch(strnextword(Pargs), "CS");
    drive <- argfile(Pargs, BCC_NAME);
    memcpy(BCC_NAME, BCC_OUT, 8);
    memcpy("B  ", BCC_NAME + 8, 3);
    memcpy("TOK", BCC_OUT + 8, 3);
    //-s stops here, -c goes on to the next pass; BCC_BUF is free once the
    //files are closed
    if((bcc_pass(drive) = BCC_OK) && (option != 2))
    {
        Pswitch <- 0;
        if(option)
        {
            Pswitch <- "-c";
        }
        argchain(BCC_BUF, "bcc2", drive, BCC_NAME, Pswitch);
    }
}
