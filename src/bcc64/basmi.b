#include basmi.h
#include std.h
#include strings.h
#include bdosh.h
#include bdioh.h
#include stdio.h
#link std
#link bdosh
#link stdio

byte basmi_putname(word Pcatname)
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

byte basmi_fail(word Pctx, word Ptext)
{
    //prints the diagnostic once and makes the context fail for good
    if(peek8(Pctx + BAI_C_ERR) = 0)
    {
        basmi_putname(Pctx + BAI_C_NAME);
        putc(':');
        puts("0: error: ");
        putsnl(Ptext);
    }
    poke8(Pctx + BAI_C_ERR, 1);
    return BAI_ERR;
}

byte basmi_enter(byte drive)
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

byte basmi_leave(byte entry, byte drive)
{
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }
}

byte basmi_delete(byte drive, word Pcatname)
{
    byte entry;
    byte result;

    entry <- basmi_enter(drive);
    result <- bdio_fdelete(Pcatname);
    basmi_leave(entry, drive);
    return result;
}

byte basmi_close(word Pctx)
{
    //closes the handle (after an error too); returns BAI_OK or BAI_ERR
    byte entry;
    byte drive;
    byte status;

    if(peek8(Pctx + BAI_C_OPEN))
    {
        drive <- peek8(Pctx + BAI_C_DRIVE);
        entry <- basmi_enter(drive);
        status <- bdio_fclose(peek8(Pctx + BAI_C_HANDLE));
        basmi_leave(entry, drive);
        poke8(Pctx + BAI_C_OPEN, 0);
        if(status = BDIO_FILE_DISC_FULL)
        {
            basmi_fail(Pctx, "disc full");
        }
    }
    status <- BAI_OK;
    if(peek8(Pctx + BAI_C_ERR))
    {
        status <- BAI_ERR;
    }
    return status;
}

byte basmi_wopen(word Pctx, byte drive, word Pcatname)
{
    byte entry;
    byte result;
    byte handle;

    mzero(Pctx, BAI_CTX_LEN);
    memcpy(Pcatname, Pctx + BAI_C_NAME, 11);
    poke8(Pctx + BAI_C_DRIVE, drive);

    entry <- basmi_enter(drive);
    bdio_fdelete(Pctx + BAI_C_NAME);
    result <- bdio_fcreate(Pctx + BAI_C_NAME,
        BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE);
    handle <- BDIO_FOPEN_FNAME_NOTFOUND;
    if(result = BDIO_FCREATE_OK)
    {
        handle <- bdio_fbinopenw(Pctx + BAI_C_NAME, BDIO_FOPEN_MODE_BUFFERED);
    }
    basmi_leave(entry, drive);

    if(result != BDIO_FCREATE_OK)
    {
        if(result = BDIO_FILE_DISC_FULL)
        {
            return basmi_fail(Pctx, "disc full");
        }
        return basmi_fail(Pctx, "cannot create file");
    }
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return basmi_fail(Pctx, "cannot open file");
    }

    poke8(Pctx + BAI_C_HANDLE, handle);
    poke8(Pctx + BAI_C_OPEN, 1);
    return BAI_OK;
}

byte basmi_wbegin(word Pctx, byte kind)
{
    poke8(Pctx + BAI_C_KIND, kind);
    poke8(Pctx + BAI_C_LEN, 0);
}

byte basmi_w8(word Pctx, byte value)
{
    //appends one byte to the payload that is being built
    byte len;

    len <- peek8(Pctx + BAI_C_LEN);
    if(len = BAI_MAXPAY)
    {
        return basmi_fail(Pctx, "record too long");
    }
    poke8(Pctx + BAI_C_PAY + len, value);
    poke8(Pctx + BAI_C_LEN, len + 1);
    return BAI_OK;
}

byte basmi_w16(word Pctx, word value)
{
    basmi_w8(Pctx, value & 0xff);
    return basmi_w8(Pctx, value >> 8);
}

byte basmi_wbytes(word Pctx, word Psrc, word len)
{
    while(len)
    {
        basmi_w8(Pctx, peek8(Psrc));
        Psrc <- Psrc + 1;
        len <- len - 1;
    }
    return peek8(Pctx + BAI_C_ERR);
}

byte basmi_wstr(word Pctx, word Pstr)
{
    //a name or string: the length byte, then the characters
    word len;

    len <- 0;
    while(peek8(Pstr + len))
    {
        len <- len + 1;
    }
    if(len > BAI_MAXPAY - 1)
    {
        return basmi_fail(Pctx, "name too long");
    }
    basmi_w8(Pctx, len);
    return basmi_wbytes(Pctx, Pstr, len);
}

byte basmi_wend(word Pctx)
{
    //writes the record that was started: kind, length, payload
    byte entry;
    byte drive;
    word done;
    word total;

    if(peek8(Pctx + BAI_C_ERR))
    {
        return BAI_ERR;
    }
    if(peek8(Pctx + BAI_C_OPEN) = 0)
    {
        return basmi_fail(Pctx, "file not open");
    }

    total <- peek8(Pctx + BAI_C_LEN) + 2;
    drive <- peek8(Pctx + BAI_C_DRIVE);
    entry <- basmi_enter(drive);
    done <- bdio_fbinbufwrite(peek8(Pctx + BAI_C_HANDLE),
        Pctx + BAI_C_KIND, total);
    basmi_leave(entry, drive);
    if(done != total)
    {
        return basmi_fail(Pctx, "disc full");
    }
    return BAI_OK;
}

byte basmi_wfile(word Pctx, word Pcatname)
{
    basmi_wbegin(Pctx, BAI_K_FILE);
    basmi_wbytes(Pctx, Pcatname, 11);
    return basmi_wend(Pctx);
}

byte basmi_wneed(word Pctx, word Pname)
{
    basmi_wbegin(Pctx, BAI_K_NEED);
    basmi_wstr(Pctx, Pname);
    return basmi_wend(Pctx);
}

byte basmi_wstmt(word Pctx, word lineno, word Plabel, byte kind)
{
    basmi_wbegin(Pctx, BAI_K_STMT);
    basmi_w16(Pctx, lineno);
    if(Plabel)
    {
        basmi_wstr(Pctx, Plabel);
    }
    else
    {
        basmi_w8(Pctx, 0);
    }
    basmi_w8(Pctx, kind);
    poke8(Pctx + BAI_C_NOPS, peek8(Pctx + BAI_C_LEN));
    return basmi_w8(Pctx, 0);
}

byte basmi_wop(word Pctx, byte type)
{
    //starts an operand: counts it in the statement and writes its type byte
    word Pcount;

    Pcount <- Pctx + BAI_C_PAY + peek8(Pctx + BAI_C_NOPS);
    poke8(Pcount, peek8(Pcount) + 1);
    return basmi_w8(Pctx, type);
}

byte basmi_wopval(word Pctx, word value)
{
    basmi_wop(Pctx, BAI_O_VALUE);
    return basmi_w16(Pctx, value);
}

byte basmi_wopstr(word Pctx, byte type, word Pstr)
{
    basmi_wop(Pctx, type);
    return basmi_wstr(Pctx, Pstr);
}

byte basmi_wfinish(word Pctx)
{
    //the END record, then the file is closed
    basmi_wbegin(Pctx, BAI_K_END);
    basmi_wend(Pctx);
    return basmi_close(Pctx);
}

byte basmi_ropen(word Pctx, byte drive, word Pcatname)
{
    byte entry;
    byte handle;

    mzero(Pctx, BAI_CTX_LEN);
    memcpy(Pcatname, Pctx + BAI_C_NAME, 11);
    poke8(Pctx + BAI_C_DRIVE, drive);

    entry <- basmi_enter(drive);
    handle <- bdio_fbinopenr(Pctx + BAI_C_NAME, BDIO_FOPEN_MODE_BUFFERED);
    basmi_leave(entry, drive);

    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        if(handle = BDIO_FOPEN_FNAME_NOTFOUND)
        {
            return basmi_fail(Pctx, "file not found");
        }
        return basmi_fail(Pctx, "cannot open file");
    }

    poke8(Pctx + BAI_C_HANDLE, handle);
    poke8(Pctx + BAI_C_OPEN, 1);
    return BAI_OK;
}

byte basmi_rnext(word Pctx)
{
    //reads the next record into the payload buffer; returns its kind, 0 after
    //an error
    byte entry;
    byte drive;
    byte kind;
    word len;
    word got;

    if(peek8(Pctx + BAI_C_ERR) || (peek8(Pctx + BAI_C_OPEN) = 0))
    {
        return 0;
    }

    drive <- peek8(Pctx + BAI_C_DRIVE);
    entry <- basmi_enter(drive);
    got <- bdio_fbinbufread(peek8(Pctx + BAI_C_HANDLE), Pctx + BAI_C_KIND, 2);
    kind <- peek8(Pctx + BAI_C_KIND);
    len <- peek8(Pctx + BAI_C_LEN);
    if((got = 2) && len)
    {
        got <- bdio_fbinbufread(peek8(Pctx + BAI_C_HANDLE),
            Pctx + BAI_C_PAY, len);
        if(got != len)
        {
            got <- 0;
        }
        else
        {
            got <- 2;
        }
    }
    basmi_leave(entry, drive);

    poke8(Pctx + BAI_C_POS, 0);
    if(got != 2)
    {
        basmi_fail(Pctx, "unexpected end of file");
        return 0;
    }
    if((kind = 0) || (kind > BAI_MAXKIND))
    {
        basmi_fail(Pctx, "bad intermediate file");
        return 0;
    }
    return kind;
}

byte basmi_rleft(word Pctx)
{
    return peek8(Pctx + BAI_C_LEN) - peek8(Pctx + BAI_C_POS);
}

byte basmi_rbytes(word Pctx, word Pdest, word n)
{
    //copies n payload bytes to Pdest; a read past the end of the payload copies
    //nothing and returns 0
    byte pos;

    pos <- peek8(Pctx + BAI_C_POS);
    if(n > basmi_rleft(Pctx))
    {
        return 0;
    }
    if(n)
    {
        memcpy(Pctx + BAI_C_PAY + pos, Pdest, n);
        poke8(Pctx + BAI_C_POS, pos + n);
    }
    return 1;
}

byte basmi_r8(word Pctx)
{
    byte pos;
    byte value;

    value <- 0;
    pos <- peek8(Pctx + BAI_C_POS);
    if(basmi_rleft(Pctx))
    {
        value <- peek8(Pctx + BAI_C_PAY + pos);
        poke8(Pctx + BAI_C_POS, pos + 1);
    }
    return value;
}

word basmi_r16(word Pctx)
{
    word value;

    value <- basmi_r8(Pctx);
    return value | (basmi_r8(Pctx) << 8);
}

byte basmi_rstr(word Pctx, word Pdest)
{
    //a name or string: copied to Pdest and NUL-terminated; returns its length
    byte len;

    len <- basmi_r8(Pctx);
    if(basmi_rbytes(Pctx, Pdest, len) = 0)
    {
        len <- 0;
    }
    poke8(Pdest + len, NULLCHAR);
    return len;
}
