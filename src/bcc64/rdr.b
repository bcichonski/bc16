#include rdr.h
#include std.h
#include bdosh.h
#include bdioh.h
#include stdio.h
#link std
#link bdosh
#link stdio

word rdr_level(word Pctx, byte index)
{
    return Pctx + RDR_C_LEVELS + (index * RDR_LEVEL_LEN);
}

byte rdr_putname(word Pcatname)
{
    byte i;
    byte char;

    i <- 0;
    while(i < 8)
    {
        char <- peek8(Pcatname + i);
        if(char != ' ')
        {
            putc(char);
        }
        i <- i + 1;
    }

    if(peek8(Pcatname + 8) != ' ')
    {
        putc('.');
        while(i < 11)
        {
            char <- peek8(Pcatname + i);
            if(char != ' ')
            {
                putc(char);
            }
            i <- i + 1;
        }
    }
}

byte rdr_diag(word Pcatname, word line, word Pkind, word Ptext)
{
    rdr_putname(Pcatname);
    putc(':');
    putdecw(line);
    putc(':');
    putc(' ');
    puts(Pkind);
    putc(':');
    putc(' ');
    putsnl(Ptext);
}

word rdr_fill(word Plvl)
{
    //reads the next chunk of the level into its buffer, returns the bytes read
    //(0 = end of the file)
    byte entry;
    byte drive;
    word count;

    drive <- peek8(Plvl + RDR_L_DRIVE);
    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    count <- bdio_fbinbufread(peek8(Plvl + RDR_L_HANDLE), Plvl + RDR_L_BUF,
        RDR_BUFLEN);
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }

    poke8(Plvl + RDR_L_POS, 0);
    poke8(Plvl + RDR_L_LEN, count);
    return count;
}

byte rdr_detect(word Plvl)
{
    //texted when the first line is 1..5 digits, a space and then ends in 0x13,
    //all inside the first chunk
    word Pbuf;
    byte len;
    byte i;
    byte char;
    byte running;

    Pbuf <- Plvl + RDR_L_BUF;
    len <- peek8(Plvl + RDR_L_LEN);
    i <- 0;
    while((i < len) && (i < 6) && (peek8(Pbuf + i) >= '0') &&
        (peek8(Pbuf + i) <= '9'))
    {
        i <- i + 1;
    }

    poke8(Plvl + RDR_L_TEXTED, 0);
    if((i >= 1) && (i <= 5) && (i < len))
    {
        if(peek8(Pbuf + i) = ' ')
        {
            running <- 1;
            while(running && (i < len))
            {
                char <- peek8(Pbuf + i);
                if((char = 0x00) || (char = 0x0a) || (char = 0x0d) ||
                    (char = RDR_RECEND))
                {
                    running <- 0;
                    if(char = RDR_RECEND)
                    {
                        poke8(Plvl + RDR_L_TEXTED, 1);
                    }
                }
                i <- i + 1;
            }
        }
    }
}

byte rdr_closelevel(word Plvl)
{
    byte entry;
    byte drive;

    drive <- peek8(Plvl + RDR_L_DRIVE);
    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    bdio_fclose(peek8(Plvl + RDR_L_HANDLE));
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }
}

byte rdr_openlevel(word Pctx, byte index, byte drive, word Pcatname)
{
    //opens the file as level index; RDR_OK, RDR_NOTFOUND or RDR_ERR (nothing
    //printed)
    word Plvl;
    byte entry;
    byte handle;
    byte result;

    Plvl <- rdr_level(Pctx, index);
    mzero(Plvl, RDR_L_BUF);
    memcpy(Pcatname, Plvl + RDR_L_NAME, 11);
    poke8(Plvl + RDR_L_DRIVE, drive);

    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    handle <- bdio_fbinopenr(Plvl + RDR_L_NAME, BDIO_FOPEN_MODE_BUFFERED);
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }

    result <- RDR_OK;
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        result <- RDR_ERR;
        if(handle = BDIO_FOPEN_FNAME_NOTFOUND)
        {
            result <- RDR_NOTFOUND;
        }
    }
    else
    {
        poke8(Plvl + RDR_L_HANDLE, handle);
        if(rdr_fill(Plvl) = 0)
        {
            poke8(Plvl + RDR_L_EOF, 1);
        }
        rdr_detect(Plvl);
        poke8(Pctx + RDR_C_DEPTH, index + 1);
    }
    return result;
}

byte rdr_readline(word Pctx, word Plvl)
{
    //reads the next line of the level into the context's text; RDR_OK, RDR_EOF
    //or RDR_ERR (printed)
    word Pbuf;
    word Ptext;
    word number;
    word line;
    byte pos;
    byte len;
    byte textLen;
    byte digits;
    byte char;
    byte running;
    byte atEnd;
    byte texted;
    byte skiplf;
    byte result;

    if(peek8(Plvl + RDR_L_EOF))
    {
        return RDR_EOF;
    }

    Pbuf <- Plvl + RDR_L_BUF;
    Ptext <- Pctx + RDR_C_TEXT;
    texted <- peek8(Plvl + RDR_L_TEXTED);
    pos <- peek8(Plvl + RDR_L_POS);
    len <- peek8(Plvl + RDR_L_LEN);
    skiplf <- peek8(Plvl + RDR_L_SKIPLF);
    line <- #(Plvl + RDR_L_LINE);
    number <- 0;
    digits <- 0;
    textLen <- 0;
    atEnd <- 0;
    running <- 1;
    result <- RDR_EOF;

    while(running)
    {
        if(pos >= len)
        {
            len <- rdr_fill(Plvl);
            pos <- 0;
            if(len = 0)
            {
                atEnd <- 1;
            }
        }

        if(atEnd)
        {
            char <- 0;
        }
        else
        {
            char <- peek8(Pbuf + pos);
            pos <- pos + 1;
        }

        if(texted)
        {
            //"<number> <text>" ended by RDR_RECEND, text starts at Ptext,
            //textLen counts the separator
            if((char = 0) || (char = RDR_RECEND))
            {
                if(char = 0)
                {
                    poke8(Plvl + RDR_L_EOF, 1);
                }

                if(digits && (textLen > 1))
                {
                    poke8(Ptext + textLen - 1, 0);
                    poke16(Plvl + RDR_L_LINE, number);
                    result <- RDR_OK;
                    running <- 0;
                }
                else
                {
                    //records without a valid line number or without text are
                    //skipped
                    if(char = 0)
                    {
                        running <- 0;
                    }
                    number <- 0;
                    digits <- 0;
                    textLen <- 0;
                }
            }
            else
            {
                if(textLen)
                {
                    if(digits)
                    {
                        if((textLen - 1) >= RDR_MAXLINE)
                        {
                            rdr_diag(Plvl + RDR_L_NAME, number, "error",
                                "line too long");
                            poke8(Plvl + RDR_L_EOF, 1);
                            result <- RDR_ERR;
                            running <- 0;
                        }
                        else
                        {
                            poke8(Ptext + textLen - 1, char);
                            textLen <- textLen + 1;
                        }
                    }
                }
                else
                {
                    textLen <- 1;
                    if(char != ' ')
                    {
                        char <- char - '0';
                        if((char > 9) || (number > 6553) ||
                            ((number = 6553) && (char > 5)))
                        {
                            digits <- 0;
                        }
                        else
                        {
                            number <- (number * 10) + char;
                            digits <- 1;
                            textLen <- 0;
                        }
                    }
                }
            }
        }
        else
        {
            //plain lines end at 0x0a, 0x0d or 0x13; 0x0d 0x0a is one line end
            if(skiplf && (char = 0x0a))
            {
                skiplf <- 0;
            }
            else
            {
                skiplf <- 0;
                if((char = 0) || (char = 0x0a) || (char = 0x0d) ||
                    (char = RDR_RECEND))
                {
                    running <- 0;
                    if(char = 0)
                    {
                        poke8(Plvl + RDR_L_EOF, 1);
                    }

                    //the last line without a line end still counts
                    if((char != 0) || (textLen > 0))
                    {
                        if(char = 0x0d)
                        {
                            skiplf <- 1;
                        }
                        poke8(Ptext + textLen, 0);
                        line <- line + 1;
                        poke16(Plvl + RDR_L_LINE, line);
                        result <- RDR_OK;
                    }
                }
                else
                {
                    if(textLen >= RDR_MAXLINE)
                    {
                        rdr_diag(Plvl + RDR_L_NAME, line + 1, "error",
                            "line too long");
                        poke8(Plvl + RDR_L_EOF, 1);
                        result <- RDR_ERR;
                        running <- 0;
                    }
                    else
                    {
                        poke8(Ptext + textLen, char);
                        textLen <- textLen + 1;
                    }
                }
            }
        }
    }

    poke8(Plvl + RDR_L_POS, pos);
    poke8(Plvl + RDR_L_LEN, len);
    poke8(Plvl + RDR_L_SKIPLF, skiplf);
    return result;
}

byte rdr_open(word Pctx, byte drive, word Pcatname)
{
    byte result;

    mzero(Pctx, RDR_C_LEVELS);
    poke8(Pctx + RDR_C_MAINDRIVE, drive);
    result <- rdr_openlevel(Pctx, 0, drive, Pcatname);
    if(result != RDR_OK)
    {
        if(result = RDR_NOTFOUND)
        {
            rdr_diag(Pcatname, 0, "error", "file not found");
        }
        else
        {
            rdr_diag(Pcatname, 0, "error", "cannot open file");
        }
        result <- RDR_ERR;
    }
    return result;
}

byte rdr_push(word Pctx, byte drive, word Pcatname)
{
    byte depth;
    byte result;

    depth <- peek8(Pctx + RDR_C_DEPTH);
    if(depth >= RDR_MAXDEPTH)
    {
        rdr_error(Pctx, "include nested too deep");
        return RDR_ERR;
    }

    result <- rdr_openlevel(Pctx, depth, drive, Pcatname);
    if(result = RDR_ERR)
    {
        rdr_error(Pctx, "cannot open file");
    }
    return result;
}

byte rdr_next(word Pctx)
{
    byte depth;
    byte result;
    byte running;
    word Plvl;

    result <- RDR_EOF;
    running <- 1;
    while(running)
    {
        depth <- peek8(Pctx + RDR_C_DEPTH);
        if(depth = 0)
        {
            running <- 0;
        }
        else
        {
            Plvl <- rdr_level(Pctx, depth - 1);
            result <- rdr_readline(Pctx, Plvl);
            if(result = RDR_EOF)
            {
                //end of this file: close it and go on in the file that included
                //it
                rdr_closelevel(Plvl);
                poke8(Pctx + RDR_C_DEPTH, depth - 1);
            }
            else
            {
                running <- 0;
                if(result = RDR_OK)
                {
                    poke16(Pctx + RDR_C_LINENO, #(Plvl + RDR_L_LINE));
                    memcpy(Plvl + RDR_L_NAME, Pctx + RDR_C_NAME, 12);
                }
            }
        }
    }
    return result;
}

byte rdr_close(word Pctx)
{
    byte depth;

    depth <- peek8(Pctx + RDR_C_DEPTH);
    while(depth)
    {
        depth <- depth - 1;
        rdr_closelevel(rdr_level(Pctx, depth));
    }
    poke8(Pctx + RDR_C_DEPTH, 0);
}

word rdr_text(word Pctx)
{
    return Pctx + RDR_C_TEXT;
}

word rdr_lineno(word Pctx)
{
    return #(Pctx + RDR_C_LINENO);
}

word rdr_catname(word Pctx)
{
    return Pctx + RDR_C_NAME;
}

byte rdr_depth(word Pctx)
{
    return peek8(Pctx + RDR_C_DEPTH);
}

byte rdr_maindrive(word Pctx)
{
    return peek8(Pctx + RDR_C_MAINDRIVE);
}

byte rdr_error(word Pctx, word Ptext)
{
    rdr_diag(Pctx + RDR_C_NAME, #(Pctx + RDR_C_LINENO), "error", Ptext);
}

byte rdr_warning(word Pctx, word Ptext)
{
    rdr_diag(Pctx + RDR_C_NAME, #(Pctx + RDR_C_LINENO), "warning", Ptext);
}

byte rdr_notfound(word Pctx, word Pcatname)
{
    //"file not found: NAME.EXT" for the current line
    rdr_putname(Pctx + RDR_C_NAME);
    putc(':');
    putdecw(#(Pctx + RDR_C_LINENO));
    putc(':');
    puts(" error: file not found: ");
    rdr_putname(Pcatname);
    putnl();
}
