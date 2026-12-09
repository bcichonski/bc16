#include bofw.h
#include std.h
#include bdosh.h
#include bdioh.h
#include stdio.h
#link std
#link bdosh
#link stdio

word bofw_fixaddr(word Pctx, word index)
{
    return Pctx + BOFW_C_FIXES + (index << 2);
}

byte bofw_fixspan(byte kind)
{
    //bytes a fix patches, counted from its offset (0 = not a fix kind)
    byte span;

    span <- 0;
    if((kind = BOFW_F_ABS16) || (kind = BOFW_F_REL15))
    {
        span <- 2;
    }
    if((kind = BOFW_F_HI8) || (kind = BOFW_F_LO8) || (kind = BOFW_F_REL7))
    {
        span <- 1;
    }
    if(kind = BOFW_F_HILO)
    {
        span <- 3;
    }
    return span;
}

byte bofw_fixgt(word Pent, byte kind, byte offset, word target)
{
    //1 when the stored entry sorts after (kind, offset, target)
    byte a;
    word t;
    byte result;

    result <- 0;
    a <- peek8(Pent);
    if(a != kind)
    {
        if(a > kind)
        {
            result <- 1;
        }
        return result;
    }
    a <- peek8(Pent + 1);
    if(a != offset)
    {
        if(a > offset)
        {
            result <- 1;
        }
        return result;
    }
    t <- #(Pent + 2);
    if(t > target)
    {
        result <- 1;
    }
    return result;
}

byte bofw_putname(word Pcatname)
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

byte bofw_fail(word Pctx, word Ptext)
{
    //prints the diagnostic once and makes the context fail for good
    if(peek8(Pctx + BOFW_C_ERR) = 0)
    {
        bofw_putname(Pctx + BOFW_C_NAME);
        putc(':');
        putc('0');
        putc(':');
        putc(' ');
        puts("error");
        putc(':');
        putc(' ');
        putsnl(Ptext);
    }
    poke8(Pctx + BOFW_C_ERR, 1);
    return BOFW_ERR;
}

byte bofw_write(word Pctx, word Pdata, word len)
{
    //writes len bytes through the handle; a short write is disc full
    byte entry;
    byte drive;
    word done;

    if(peek8(Pctx + BOFW_C_ERR))
    {
        return BOFW_ERR;
    }

    drive <- peek8(Pctx + BOFW_C_DRIVE);
    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    done <- bdio_fbinbufwrite(peek8(Pctx + BOFW_C_HANDLE), Pdata, len);
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }

    if(done != len)
    {
        return bofw_fail(Pctx, "disc full");
    }
    return BOFW_OK;
}

byte bofw_rec(word Pctx, byte tag, byte plen, word Pname)
{
    //writes tag, length, the plen prefix bytes at TMP+2 and then the name
    //(Pname = 0: no name)
    word nlen;
    word total;
    word Ptmp;
    byte result;

    Ptmp <- Pctx + BOFW_C_TMP;
    nlen <- 0;
    if(Pname)
    {
        while(peek8(Pname + nlen))
        {
            nlen <- nlen + 1;
        }
        if(nlen = 0)
        {
            return bofw_fail(Pctx, "empty name");
        }
    }
    total <- plen + nlen;
    if(total > BOFW_MAXREC)
    {
        return bofw_fail(Pctx, "name too long");
    }

    poke8(Ptmp, tag);
    poke8(Ptmp + 1, total);
    result <- bofw_write(Pctx, Ptmp, plen + 2);
    if((result = BOFW_OK) && nlen)
    {
        result <- bofw_write(Pctx, Pname, nlen);
    }
    return result;
}

byte bofw_flush(word Pctx)
{
    //writes the open CODE record and its fix records (tag order, offsets
    //ascending, 255 bytes a record)
    word codelen;
    word n;
    word i;
    word j;
    word cnt;
    word k;
    word Pent;
    word target;
    word Ptmp;
    byte kind;
    byte size;
    byte per;

    codelen <- peek8(Pctx + BOFW_C_CODELEN);
    if((codelen = 0) || peek8(Pctx + BOFW_C_ERR))
    {
        return peek8(Pctx + BOFW_C_ERR);
    }

    Ptmp <- Pctx + BOFW_C_TMP;
    n <- #(Pctx + BOFW_C_NFIX);
    poke8(Ptmp, BOFW_T_CODE);
    poke8(Ptmp + 1, codelen);
    bofw_write(Pctx, Ptmp, 2);
    bofw_write(Pctx, Pctx + BOFW_C_CODE, codelen);

    i <- 0;
    while(i < n)
    {
        kind <- peek8(bofw_fixaddr(Pctx, i));
        size <- 3;
        per <- 85;
        if((kind = BOFW_F_ABS16) || (kind = BOFW_F_REL15))
        {
            size <- 1;
            per <- 255;
        }

        j <- i;
        while((j < n) && (peek8(bofw_fixaddr(Pctx, j)) = kind))
        {
            j <- j + 1;
        }

        while(i < j)
        {
            cnt <- j - i;
            if(cnt > per)
            {
                cnt <- per;
            }
            poke8(Ptmp, kind);
            poke8(Ptmp + 1, cnt * size);
            bofw_write(Pctx, Ptmp, 2);

            k <- 0;
            while(k < cnt)
            {
                Pent <- bofw_fixaddr(Pctx, i + k);
                poke8(Ptmp, peek8(Pent + 1));
                if(size = 3)
                {
                    target <- #(Pent + 2);
                    poke8(Ptmp + 1, target >> 8);
                    poke8(Ptmp + 2, target & 0xff);
                }
                bofw_write(Pctx, Ptmp, size);
                k <- k + 1;
            }
            i <- i + cnt;
        }
    }

    poke8(Pctx + BOFW_C_CODELEN, 0);
    poke16(Pctx + BOFW_C_NFIX, 0);
    return peek8(Pctx + BOFW_C_ERR);
}

byte bofw_begin(word Pctx)
{
    //common start of every non-CODE record: the open CODE record is written
    //first
    if(peek8(Pctx + BOFW_C_OPEN) = 0)
    {
        return bofw_fail(Pctx, "file not open");
    }
    return bofw_flush(Pctx);
}

byte bofw_open(word Pctx, byte drive, word Pcatname, word Pmodule)
{
    byte entry;
    byte result;
    byte handle;

    mzero(Pctx, BOFW_CTX_LEN);
    memcpy(Pcatname, Pctx + BOFW_C_NAME, 11);
    poke8(Pctx + BOFW_C_DRIVE, drive);

    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    result <- bdio_fcreate(Pctx + BOFW_C_NAME,
        BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE);
    handle <- BDIO_FOPEN_FNAME_NOTFOUND;
    if(result = BDIO_FCREATE_OK)
    {
        handle <- bdio_fbinopenw(Pctx + BOFW_C_NAME, BDIO_FOPEN_MODE_BUFFERED);
    }
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }

    if(result != BDIO_FCREATE_OK)
    {
        if(result = BDIO_FILE_DISC_FULL)
        {
            return bofw_fail(Pctx, "disc full");
        }
        return bofw_fail(Pctx, "cannot create file");
    }
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return bofw_fail(Pctx, "cannot open file");
    }

    poke8(Pctx + BOFW_C_HANDLE, handle);
    poke8(Pctx + BOFW_C_OPEN, 1);
    poke8(Pctx + BOFW_C_TMP + 2, BOFW_VERSION);
    return bofw_rec(Pctx, BOFW_T_HEADER, 1, Pmodule);
}

word bofw_extrn(word Pctx, word Pname)
{
    word k;

    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_NONE;
    }
    if(bofw_rec(Pctx, BOFW_T_EXTRN, 0, Pname) != BOFW_OK)
    {
        return BOFW_NONE;
    }
    k <- #(Pctx + BOFW_C_NSYM);
    poke16(Pctx + BOFW_C_NSYM, k + 1);
    return k;
}

byte bofw_need(word Pctx, word Pmodule)
{
    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    return bofw_rec(Pctx, BOFW_T_NEED, 0, Pmodule);
}

byte bofw_addr(word Pctx, byte kind, word value)
{
    word Ptmp;

    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    if(kind > BOFW_ADDR_CODELIMIT)
    {
        return bofw_fail(Pctx, "bad ADDR kind");
    }
    Ptmp <- Pctx + BOFW_C_TMP;
    poke8(Ptmp + 2, kind);
    poke8(Ptmp + 3, value >> 8);
    poke8(Ptmp + 4, value & 0xff);
    return bofw_rec(Pctx, BOFW_T_ADDR, 3, 0);
}

byte bofw_sectstat(word Pctx, word Pname)
{
    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    return bofw_rec(Pctx, BOFW_T_SECTSTAT, 0, Pname);
}

byte bofw_sectabs(word Pctx, word address, word Pname)
{
    word Ptmp;

    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    Ptmp <- Pctx + BOFW_C_TMP;
    poke8(Ptmp + 2, address >> 8);
    poke8(Ptmp + 3, address & 0xff);
    return bofw_rec(Pctx, BOFW_T_SECTABS, 2, Pname);
}

byte bofw_globl(word Pctx, word Pname)
{
    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    return bofw_rec(Pctx, BOFW_T_GLOBL, 0, Pname);
}

byte bofw_label(word Pctx, word n)
{
    word Ptmp;

    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    if(n > BOFW_MAXLABEL)
    {
        return bofw_fail(Pctx, "label number out of range");
    }
    Ptmp <- Pctx + BOFW_C_TMP;
    poke8(Ptmp + 2, n >> 8);
    poke8(Ptmp + 3, n & 0xff);
    return bofw_rec(Pctx, BOFW_T_LABEL, 2, 0);
}

byte bofw_abs(word Pctx, word value, word Pname)
{
    word Ptmp;

    if(bofw_begin(Pctx) != BOFW_OK)
    {
        return BOFW_ERR;
    }
    Ptmp <- Pctx + BOFW_C_TMP;
    poke8(Ptmp + 2, value >> 8);
    poke8(Ptmp + 3, value & 0xff);
    return bofw_rec(Pctx, BOFW_T_ABS, 2, Pname);
}

byte bofw_code(word Pctx, word Pdata, word len, word Pfixes, word nfix)
{
    //appends a unit of 1..255 bytes with its fix entries (kind, offset, target
    //word)
    word codelen;
    word Pent;
    word Pnew;
    word target;
    word pos;
    word n;
    word i;
    byte kind;
    byte offset;
    byte span;

    if(peek8(Pctx + BOFW_C_OPEN) = 0)
    {
        return bofw_fail(Pctx, "file not open");
    }
    if(peek8(Pctx + BOFW_C_ERR))
    {
        return BOFW_ERR;
    }
    if(len > BOFW_MAXREC)
    {
        return bofw_fail(Pctx, "code unit too long");
    }

    i <- 0;
    while(i < nfix)
    {
        Pent <- Pfixes + (i << 2);
        span <- bofw_fixspan(peek8(Pent));
        if(span = 0)
        {
            return bofw_fail(Pctx, "bad fix kind");
        }
        if((peek8(Pent + 1) + span) > len)
        {
            return bofw_fail(Pctx, "fix outside the unit");
        }
        i <- i + 1;
    }
    if(len = 0)
    {
        return BOFW_OK;
    }

    codelen <- peek8(Pctx + BOFW_C_CODELEN);
    if((codelen + len) > BOFW_MAXREC)
    {
        if(bofw_flush(Pctx) != BOFW_OK)
        {
            return BOFW_ERR;
        }
        codelen <- 0;
    }
    n <- #(Pctx + BOFW_C_NFIX);
    if((n + nfix) > BOFW_MAXFIX)
    {
        return bofw_fail(Pctx, "too many fixes in a code record");
    }

    memcpy(Pdata, Pctx + BOFW_C_CODE + codelen, len);
    poke8(Pctx + BOFW_C_CODELEN, codelen + len);

    //sorted insert by (kind, offset, target): units usually come in order, so
    //nothing moves
    i <- 0;
    while(i < nfix)
    {
        Pent <- Pfixes + (i << 2);
        kind <- peek8(Pent);
        offset <- peek8(Pent + 1) + codelen;
        target <- 0;
        if((kind != BOFW_F_ABS16) && (kind != BOFW_F_REL15))
        {
            target <- #(Pent + 2);
        }

        pos <- n;
        while((pos > 0) &&
            (bofw_fixgt(bofw_fixaddr(Pctx, pos - 1), kind, offset, target) = 1))
        {
            memcpy(bofw_fixaddr(Pctx, pos - 1), bofw_fixaddr(Pctx, pos),
                BOFW_FIX_LEN);
            pos <- pos - 1;
        }
        Pnew <- bofw_fixaddr(Pctx, pos);
        poke8(Pnew, kind);
        poke8(Pnew + 1, offset);
        poke16(Pnew + 2, target);
        n <- n + 1;
        i <- i + 1;
    }
    poke16(Pctx + BOFW_C_NFIX, n);
    return BOFW_OK;
}

byte bofw_end(word Pctx)
{
    //flushes, writes ed 00 and closes the file (the file is closed after an
    //error too)
    byte entry;
    byte drive;
    byte handle;
    byte result;
    byte status;

    if(peek8(Pctx + BOFW_C_OPEN) = 0)
    {
        return bofw_fail(Pctx, "file not open");
    }

    if(bofw_begin(Pctx) = BOFW_OK)
    {
        bofw_rec(Pctx, BOFW_T_END, 0, 0);
    }

    drive <- peek8(Pctx + BOFW_C_DRIVE);
    handle <- peek8(Pctx + BOFW_C_HANDLE);
    entry <- bdio_getdrive();
    if(drive != entry)
    {
        bdio_setdrive(drive, TRUE);
    }
    result <- bdio_fclose(handle);
    if(drive != entry)
    {
        bdio_setdrive(entry, TRUE);
    }
    poke8(Pctx + BOFW_C_OPEN, 0);

    if(result != handle)
    {
        if(result = BDIO_FILE_DISC_FULL)
        {
            bofw_fail(Pctx, "disc full");
        }
        else
        {
            bofw_fail(Pctx, "cannot close file");
        }
    }
    status <- BOFW_OK;
    if(peek8(Pctx + BOFW_C_ERR))
    {
        status <- BOFW_ERR;
    }
    return status;
}
