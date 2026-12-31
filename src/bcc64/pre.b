#include pre.h
#include std.h
#include bdosh.h
#include rdr.h
#include bdioh.h
#link std
#link rdr
#link prea

byte pre_isblank(byte char)
{
    return (char = ' ') || (char = PRE_CH_TAB);
}

byte pre_isstart(byte char)
{
    //a letter or _: the start of an identifier
    if(char > 'z')
    {
        return FALSE;
    }
    if(char >= 'a')
    {
        return TRUE;
    }
    if(char = '_')
    {
        return TRUE;
    }
    if(char > 'Z')
    {
        return FALSE;
    }
    return (char >= 'A');
}

byte pre_isident(byte char)
{
    //a letter, a digit or _
    if(char >= 'A')
    {
        return pre_isstart(char);
    }
    if(char > '9')
    {
        return FALSE;
    }
    return (char >= '0');
}

word pre_skipblanks(word Ptext)
{
    while(pre_isblank(peek8(Ptext)))
    {
        Ptext <- Ptext + 1;
    }
    return Ptext;
}

word pre_wordend(word Ptext)
{
    //the first blank or the NUL after the word at Ptext
    byte char;

    char <- peek8(Ptext);
    while(char && (pre_isblank(char) = 0))
    {
        Ptext <- Ptext + 1;
        char <- peek8(Ptext);
    }
    return Ptext;
}

word pre_len(word Ptext)
{
    word len;

    len <- 0;
    while(peek8(Ptext + len))
    {
        len <- len + 1;
    }
    return len;
}

byte pre_isword(word Pword, word len, word Pkey)
{
    //TRUE when the len characters at Pword are exactly the NUL-terminated Pkey
    if(pre_same(Pword, Pkey, len) = 0)
    {
        return FALSE;
    }
    return (peek8(Pkey + len) = 0);
}

byte pre_isplain(byte char)
{
    //TRUE for a character that pre_expand copies as it is, one by one
    if((char = 0) || (char = PRE_CH_QUOTE) || (char = PRE_CH_DQUOTE) ||
        (char = '/'))
    {
        return FALSE;
    }
    return (pre_isident(char) = 0);
}

byte pre_isname(word Pname, word len)
{
    //TRUE when the len characters at Pname are one identifier
    word i;

    if(len = 0)
    {
        return FALSE;
    }
    if(pre_isstart(peek8(Pname)) = 0)
    {
        return FALSE;
    }
    i <- 1;
    while(i < len)
    {
        if(pre_isident(peek8(Pname + i)) = 0)
        {
            return FALSE;
        }
        i <- i + 1;
    }
    return TRUE;
}

byte pre_say(word Pctx, byte warning, word Ptext, word Pextra, word extraLen)
{
    //prints the diagnostic Ptext followed by extraLen characters of Pextra for
    //the current line
    word Pline;
    word len;

    Pline <- Pctx + PRE_C_LINE;
    len <- pre_len(Ptext);
    memcpy(Ptext, Pline, len);
    memcpy(Pextra, Pline + len, extraLen);
    poke8(Pline + len + extraLen, 0);
    if(warning)
    {
        rdr_warning(Pctx, Pline);
    }
    else
    {
        rdr_error(Pctx, Pline);
    }
}

byte pre_malformed(word Pctx)
{
    //"malformed #word" for the directive of the current line
    word Pword;
    word Pend;

    Pword <- #(Pctx + PRE_C_WORD);
    Pend <- #(Pctx + PRE_C_ARGS);
    pre_say(Pctx, FALSE, "malformed #", Pword, Pend - Pword);
    return PRE_ERR;
}

word pre_entvalue(word Pentry)
{
    //an entry is: next entry, name length, value length, the name, the value
    return Pentry + 4 + peek8(Pentry + 2);
}

word pre_entnext(word Pentry)
{
    return Pentry + 4 + peek8(Pentry + 2) + peek8(Pentry + 3);
}

word pre_lookup(word Pctx, word Pname, word len)
{
    //the table entry of the name (len characters at Pname), or 0
    return pre_find(#(Pctx + PRE_C_TABLE), Pname, len);
}

byte pre_chain(word Ptable, word Pentry)
{
    //puts a finished entry at the front of its chain
    word Phead;

    Phead <- pre_bucket(Ptable, Pentry + 4, peek8(Pentry + 2));
    poke16(Pentry, #(Phead));
    poke16(Phead, Pentry);
}

byte pre_rechain(word Ptable, word used)
{
    //builds all chains again after an entry was dropped
    word Pentry;

    mzero(Ptable, PRE_HEADSLEN);
    Pentry <- Ptable + PRE_HEADSLEN;
    while(Pentry < (Ptable + used))
    {
        pre_chain(Ptable, Pentry);
        Pentry <- pre_entnext(Pentry);
    }
}

byte pre_emit(word Pctx, word Psrc, word len)
{
    //appends len characters to the expanded line, or marks it as too long
    word outLen;

    outLen <- #(Pctx + PRE_C_OUTLEN);
    if((outLen + len) > PRE_MAXLINE)
    {
        poke8(Pctx + PRE_C_OVER, 1);
    }
    else
    {
        memcpy(Psrc, Pctx + PRE_C_LINE + outLen, len);
        poke16(Pctx + PRE_C_OUTLEN, outLen + len);
    }
}

byte pre_expand(word Pctx, word Ptext)
{
    //whole-identifier replacement outside strings, char literals and //
    //comments (#19, no asm exception)
    word Pend;
    word Pentry;
    byte char;

    poke16(Pctx + PRE_C_OUTLEN, 0);
    poke8(Pctx + PRE_C_OVER, 0);
    char <- peek8(Ptext);
    while(char)
    {
        Pend <- Ptext + 1;
        if((char = PRE_CH_QUOTE) && peek8(Ptext + 1) &&
            (peek8(Ptext + 2) = PRE_CH_QUOTE))
        {
            //char literal: may hold a quote or a slash
            Pend <- Ptext + 3;
            pre_emit(Pctx, Ptext, 3);
        }
        else
        {
            if((char = '/') && (peek8(Ptext + 1) = '/'))
            {
                //comment: the rest of the line stays
                Pend <- Ptext + pre_len(Ptext);
                pre_emit(Pctx, Ptext, Pend - Ptext);
            }
            else
            {
                if(char = PRE_CH_DQUOTE)
                {
                    while(peek8(Pend) && (peek8(Pend) != PRE_CH_DQUOTE))
                    {
                        Pend <- Pend + 1;
                    }
                    if(peek8(Pend))
                    {
                        Pend <- Pend + 1;
                    }
                    pre_emit(Pctx, Ptext, Pend - Ptext);
                }
                else
                {
                    if(pre_isident(char))
                    {
                        //an identifier or a number (a token starting with a
                        //digit is skipped whole)
                        while(pre_isident(peek8(Pend)))
                        {
                            Pend <- Pend + 1;
                        }
                        Pentry <- 0;
                        if(pre_isstart(char))
                        {
                            Pentry <- pre_lookup(Pctx, Ptext, Pend - Ptext);
                        }
                        if(Pentry)
                        {
                            pre_emit(Pctx, pre_entvalue(Pentry),
                                peek8(Pentry + 3));
                        }
                        else
                        {
                            pre_emit(Pctx, Ptext, Pend - Ptext);
                        }
                    }
                    else
                    {
                        while(pre_isplain(peek8(Pend)))
                        {
                            Pend <- Pend + 1;
                        }
                        pre_emit(Pctx, Ptext, Pend - Ptext);
                    }
                }
            }
        }
        Ptext <- Pend;
        char <- peek8(Ptext);
    }

    Pend <- #(Pctx + PRE_C_OUTLEN);
    poke8(Pctx + PRE_C_LINE + Pend, 0);
    if(peek8(Pctx + PRE_C_OVER))
    {
        rdr_error(Pctx, "expanded line too long");
        return PRE_ERR;
    }
    return PRE_LINE;
}

byte pre_directive(word Pctx, word Ptext)
{
    //the PRE_D_ code of the line; stores the directive word and the text after
    //it in the context
    word Pword;
    word Pend;
    word len;
    byte char;

    Ptext <- pre_skipblanks(Ptext);
    if(peek8(Ptext) != '#')
    {
        return PRE_D_NONE;
    }
    Pword <- Ptext + 1;
    Pend <- Pword;
    char <- peek8(Pend);
    while((char >= 'a') && (char <= 'z'))
    {
        Pend <- Pend + 1;
        char <- peek8(Pend);
    }
    if(char && (pre_isblank(char) = 0))
    {
        return PRE_D_NONE;
    }

    poke16(Pctx + PRE_C_WORD, Pword);
    poke16(Pctx + PRE_C_ARGS, Pend);
    len <- Pend - Pword;
    if(pre_isword(Pword, len, "include"))
    {
        return PRE_D_INCLUDE;
    }
    if(pre_isword(Pword, len, "define"))
    {
        return PRE_D_DEFINE;
    }
    if(pre_isword(Pword, len, "link"))
    {
        return PRE_D_LINK;
    }
    if(pre_isword(Pword, len, "code"))
    {
        return PRE_D_CODE;
    }
    if(pre_isword(Pword, len, "heap"))
    {
        return PRE_D_HEAP;
    }
    if(pre_isword(Pword, len, "codelimit"))
    {
        return PRE_D_CODELIMIT;
    }
    if(pre_isword(Pword, len, "stack"))
    {
        return PRE_D_STACK;
    }
    if(pre_isword(Pword, len, "overlay"))
    {
        return PRE_D_OVERLAY;
    }
    return PRE_D_NONE;
}

byte pre_define(word Pctx)
{
    //#define NAME value: PRE_OK or PRE_ERR (printed)
    word Pname;
    word nameLen;
    word Pvalue;
    word valueLen;
    word Pentry;
    word Ptable;
    word used;
    word Pnext;

    Pname <- pre_skipblanks(#(Pctx + PRE_C_ARGS));
    nameLen <- pre_wordend(Pname) - Pname;
    Pvalue <- pre_skipblanks(Pname + nameLen);
    valueLen <- pre_len(Pvalue);
    while(valueLen && pre_isblank(peek8(Pvalue + valueLen - 1)))
    {
        valueLen <- valueLen - 1;
    }
    if((valueLen = 0) || (pre_isname(Pname, nameLen) = 0))
    {
        return pre_malformed(Pctx);
    }

    Ptable <- #(Pctx + PRE_C_TABLE);
    used <- #(Pctx + PRE_C_USED);
    Pentry <- pre_lookup(Pctx, Pname, nameLen);
    if(Pentry)
    {
        if((peek8(Pentry + 3) = valueLen) &&
            pre_same(Pvalue, pre_entvalue(Pentry), valueLen))
        {
            return PRE_OK;
        }
        pre_say(Pctx, TRUE, "redefined: ", Pname, nameLen);

        //the new value wins: drop the old entry
        Pnext <- pre_entnext(Pentry);
        memcpy(Pnext, Pentry, Ptable + used - Pnext);
        used <- used - (Pnext - Pentry);
        poke16(Pctx + PRE_C_USED, used);
        pre_rechain(Ptable, used);
    }

    Pnext <- #(Pctx + PRE_C_CAP);
    if((used + nameLen + valueLen + 4) > Pnext)
    {
        rdr_error(Pctx, "define table full");
        return PRE_ERR;
    }
    Pentry <- Ptable + used;
    poke8(Pentry + 2, nameLen);
    poke8(Pentry + 3, valueLen);
    memcpy(Pname, Pentry + 4, nameLen);
    memcpy(Pvalue, Pentry + 4 + nameLen, valueLen);
    pre_chain(Ptable, Pentry);
    poke16(Pctx + PRE_C_USED, used + nameLen + valueLen + 4);
    return PRE_OK;
}

byte pre_link(word Pctx)
{
    //#link NAME: PRE_EV_LINK with the name in pre_text, or PRE_ERR (printed)
    word Pname;
    word nameLen;

    Pname <- pre_skipblanks(#(Pctx + PRE_C_ARGS));
    nameLen <- pre_wordend(Pname) - Pname;
    if((pre_isname(Pname, nameLen) = 0) ||
        peek8(pre_skipblanks(Pname + nameLen)))
    {
        return pre_malformed(Pctx);
    }
    memcpy(Pname, Pctx + PRE_C_LINE, nameLen);
    poke8(Pctx + PRE_C_LINE + nameLen, 0);
    return PRE_EV_LINK;
}

byte pre_hex(word Pctx)
{
    //the hex value of an address directive into the context: PRE_OK or
    //PRE_ERR (printed)
    word Ptext;
    word value;
    byte digits;
    byte char;
    byte running;

    Ptext <- pre_skipblanks(#(Pctx + PRE_C_ARGS));
    if((peek8(Ptext) = '0') &&
        ((peek8(Ptext + 1) = 'x') || (peek8(Ptext + 1) = 'X')))
    {
        Ptext <- Ptext + 2;
    }

    value <- 0;
    digits <- 0;
    running <- 1;
    while(running)
    {
        char <- peek8(Ptext);
        if((char >= '0') && (char <= '9'))
        {
            char <- char - '0';
        }
        else
        {
            if((char >= 'a') && (char <= 'f'))
            {
                char <- char - 'a' + 10;
            }
            else
            {
                if((char >= 'A') && (char <= 'F'))
                {
                    char <- char - 'A' + 10;
                }
                else
                {
                    running <- 0;
                }
            }
        }

        if(running)
        {
            if(value > 0x0fff)
            {
                return pre_malformed(Pctx);
            }
            value <- (value << 4) + char;
            digits <- 1;
            Ptext <- Ptext + 1;
        }
    }

    if((digits = 0) || peek8(pre_skipblanks(Ptext)))
    {
        return pre_malformed(Pctx);
    }
    poke16(Pctx + PRE_C_VALUE, value);
    return PRE_OK;
}

byte pre_include(word Pctx)
{
    //#include [A:|B:]NAME.EXT: pushes the file into RDR; PRE_OK, PRE_ERR
    //(printed) or, in object mode, PRE_EV_LINK
    word Pname;
    word Pend;
    word Pcat;
    byte drive;
    byte explicit;
    byte char;
    byte pos;
    byte limit;
    byte result;
    byte stemLen;
    byte link;
    byte again;
    word Pstem;

    Pname <- pre_skipblanks(#(Pctx + PRE_C_ARGS));
    Pend <- pre_wordend(Pname);
    if(peek8(pre_skipblanks(Pend)))
    {
        return pre_malformed(Pctx);
    }

    explicit <- 0;
    drive <- rdr_maindrive(Pctx);
    if(peek8(Pname + 1) = ':')
    {
        char <- peek8(Pname);
        if((char = 'A') || (char = 'a'))
        {
            drive <- BDIO_DRIVEA;
        }
        else
        {
            if((char = 'B') || (char = 'b'))
            {
                drive <- BDIO_DRIVEB;
            }
            else
            {
                return pre_malformed(Pctx);
            }
        }
        explicit <- 1;
        Pname <- Pname + 2;
    }

    //NAME.EXT to the 11-character catalog name: 1..8 name characters, 0..3
    //extension characters, upper case
    Pcat <- Pctx + PRE_C_INCNAME;
    mfill(Pcat, 11, ' ');
    poke8(Pcat + 11, 0);
    pos <- 0;
    limit <- 8;
    Pstem <- Pname;
    stemLen <- 0;
    while(Pname < Pend)
    {
        char <- peek8(Pname);
        if(char = '.')
        {
            if((limit != 8) || (pos = 0))
            {
                return pre_malformed(Pctx);
            }
            stemLen <- pos;
            pos <- 8;
            limit <- 11;
        }
        else
        {
            if(pos >= limit)
            {
                return pre_malformed(Pctx);
            }
            if((char >= 'a') && (char <= 'z'))
            {
                char <- char - 32;
            }
            poke8(Pcat + pos, char);
            pos <- pos + 1;
        }
        Pname <- Pname + 1;
    }
    if(pos = 0)
    {
        return pre_malformed(Pctx);
    }

    //object mode: X.b reads X.h (link 1), and the link X is reported once the
    //header is pushed; with no X.h, X.b is a part of the module (C31, link 2):
    //read, no link
    link <- 0;
    if(peek8(Pctx + PRE_C_OBJ) && (stemLen != 0) && (peek8(Pcat + 8) = 'B') &&
        (peek8(Pcat + 9) = ' ') && (peek8(Pcat + 10) = ' '))
    {
        poke8(Pcat + 8, 'H');
        link <- 1;
    }

    again <- 1;
    while(again)
    {
        result <- rdr_push(Pctx, drive, Pcat);
        if((result = RDR_NOTFOUND) && (explicit = 0) && (drive != BDIO_DRIVEA))
        {
            result <- rdr_push(Pctx, BDIO_DRIVEA, Pcat);
        }
        again <- 0;
        if((result = RDR_NOTFOUND) && (link = 1))
        {
            poke8(Pcat + 8, 'B');
            link <- 2;
            again <- 1;
        }
    }
    if(result = RDR_NOTFOUND)
    {
        if(link)
        {
            //neither X.H nor X.B: the error names X.H, as before C31
            poke8(Pcat + 8, 'H');
        }
        rdr_notfound(Pctx, Pcat);
    }
    if(result != RDR_OK)
    {
        return PRE_ERR;
    }
    if(link = 1)
    {
        memcpy(Pstem, Pctx + PRE_C_LINE, stemLen);
        poke8(Pctx + PRE_C_LINE + stemLen, 0);
        return PRE_EV_LINK;
    }
    return PRE_OK;
}

byte pre_objmode(word Pctx, byte on)
{
    poke8(Pctx + PRE_C_OBJ, on);
}

byte pre_open(word Pctx, word Ptable, word capacity, byte drive, word Pcatname)
{
    mzero(Pctx + PRE_C_TABLE, PRE_CTX_LEN - PRE_C_TABLE);
    poke16(Pctx + PRE_C_TABLE, Ptable);
    poke16(Pctx + PRE_C_CAP, capacity);
    mzero(Ptable, PRE_HEADSLEN);
    poke16(Pctx + PRE_C_USED, PRE_HEADSLEN);
    if(rdr_open(Pctx, drive, Pcatname) != RDR_OK)
    {
        return PRE_ERR;
    }
    return PRE_OK;
}

byte pre_next(word Pctx)
{
    byte result;
    byte directive;
    word Ptext;

    while(TRUE)
    {
        result <- rdr_next(Pctx);
        if(result = RDR_EOF)
        {
            return PRE_EOF;
        }
        if(result != RDR_OK)
        {
            return PRE_ERR;
        }

        Ptext <- rdr_text(Pctx);
        directive <- pre_directive(Pctx, Ptext);
        if(directive = PRE_D_NONE)
        {
            return pre_expand(Pctx, Ptext);
        }
        if(directive = PRE_D_INCLUDE)
        {
            result <- pre_include(Pctx);
            if(result = PRE_EV_LINK)
            {
                return PRE_EV_LINK;
            }
            if(result != PRE_OK)
            {
                return PRE_ERR;
            }
        }
        if(directive = PRE_D_DEFINE)
        {
            if(pre_define(Pctx) != PRE_OK)
            {
                return PRE_ERR;
            }
        }
        if(directive = PRE_D_LINK)
        {
            return pre_link(Pctx);
        }
        if(directive >= PRE_D_CODE)
        {
            if(pre_hex(Pctx) != PRE_OK)
            {
                return PRE_ERR;
            }
            return PRE_EV_CODE + directive - PRE_D_CODE;
        }
    }
}

byte pre_close(word Pctx)
{
    rdr_close(Pctx);
}

word pre_text(word Pctx)
{
    return Pctx + PRE_C_LINE;
}

word pre_value(word Pctx)
{
    return #(Pctx + PRE_C_VALUE);
}
