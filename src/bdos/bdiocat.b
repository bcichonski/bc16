byte bdio_fcat_readsect(word sector, word PsectorBuf)
{
    // reads a catalog sector to PsectorBuf
    // stores its linear number in BDIO_VAR_FCAT_SCANSECT
    // returns fdd state

    byte result;

    result <- bdio_iosec(FDD_CMD_READ, sector, PsectorBuf);

    if (result = FDD_RESULT_OK)
    {
        poke16(BDIO_VAR_FCAT_SCANSECT, sector);
    }

    return result;
}

byte bdio_fcat_scanfirst(word PsectorBuf)
{
    // method that initiates catalog scan
    // reads first sector to PsectorBuf
    // returns fdd state

    return bdio_fcat_readsect(BDIO_DISC_FCATFIRSTSECT, PsectorBuf);
}

byte bdio_fcat_scannext(word PsectorBuf)
{
    // method continues catalog read
    // reads the sector after BDIO_VAR_FCAT_SCANSECT to PsectorBuf
    // returns fdd state or BDIO_RESULT_ENDOFCAT

    word sector;

    sector <- (#(BDIO_VAR_FCAT_SCANSECT)) + 1;

    if(sector > BDIO_DISC_FCATLASTSECT)
    {
        return BDIO_RESULT_ENDOFCAT;
    }

    return bdio_fcat_readsect(sector, PsectorBuf);
}

word bdio_markused(word first, word end)
{
    //marks the sectors first..end-1 (linear) as used in the used-sector map
    //whole map bytes at once where the range covers them
    word Pmapbyte;

    while(first < end)
    {
        Pmapbyte <- BDIO_USEDMAP_ADDR + (first >> 3);
        if(((first & 0x07) = 0) && ((first + 8) <= end))
        {
            poke8(Pmapbyte, 0xff);
            first <- first + 8;
        }
        else
        {
            poke8(Pmapbyte, peek8(Pmapbyte) | (0x80 >> (first & 0x07)));
            first <- first + 1;
        }
    }

    return first;
}

byte bdio_fcat_scanmem(word PsectorBuf, byte mark)
{
    byte freeentry;
    word Pentry;
    word PlastAddr;
    byte currentry;
    byte currsectlen;
    byte firstempty;
    word extfirst;
    word extend;

    freeentry <- peek8(BDIO_VAR_FCAT_FREEENTRY);

    Pentry <- PsectorBuf;
    PlastAddr <- PsectorBuf + BDIO_SECTBUF_LEN;
    firstempty <- FALSE;

    while((Pentry < PlastAddr) && !firstempty)
    {
        currsectlen <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_SECTLEN);
        currentry <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_NUMBER);

        if(currsectlen > 0)
        {
            extfirst <- bdio_getstart(Pentry);
            extend <- extfirst + currsectlen;

            if((#(BDIO_VAR_FCAT_FREESECT)) < extend)
            {
                poke16(BDIO_VAR_FCAT_FREESECT, extend);
            }

            //the extent's part inside the allocatable area (clipped to the
            //disc, never wraps)
            if(extend > BDIO_DISC_SECTORS)
            {
                extend <- BDIO_DISC_SECTORS;
            }
            if(extfirst < BDIO_DISC_ALLOCFIRSTSECT)
            {
                extfirst <- BDIO_DISC_ALLOCFIRSTSECT;
            }
            if(extfirst < extend)
            {
                poke16(BDIO_VAR_FCAT_TOTALFREE, (#(BDIO_VAR_FCAT_TOTALFREE)) -
                    (extend - extfirst));
                if(mark)
                {
                    bdio_markused(extfirst, extend);
                }
            }
        }
        else
        {
            if (currentry < freeentry)
            {
                freeentry <- currentry;
                poke8(BDIO_VAR_FCAT_FREEENTRY, freeentry);
            }
            firstempty <- TRUE;
        }

        Pentry <- Pentry + BDIO_FCAT_ENTRY_LENGTH;
    }

    return !firstempty;
}

word bdio_fcat_ffindmem(word Pfnameext, word PsectorBuf)
{
    //looks in loaded to memory at PsectorBuf fcat sector 
    //a fcat entry with given name
    //returns BDIO_FNAME_NOTFOUND or address of the matching entry
    word Pentry;
    word PlastAddr;
    byte currsectlen;
    word Pcurrfnameext;
    byte strcmp;
    byte found;
    
    Pentry <- PsectorBuf;
    PlastAddr <- PsectorBuf + BDIO_SECTBUF_LEN;
    found <- FALSE;

    while((Pentry < PlastAddr) && !found)
    {
        currsectlen <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_SECTLEN);
        found <- BDIO_FNAME_EOC;

        if(currsectlen > 0)
        {
            Pcurrfnameext <- Pentry + BDIO_FCAT_ENTRYOFF_FNAME;

            strcmp <- strncmp(Pfnameext, Pcurrfnameext,
                BDIO_FCAT_ENTRY_NAMELEN);

            found <- (strcmp = STRCMP_EQ);
        }

        Pentry <- Pentry + BDIO_FCAT_ENTRY_LENGTH;
    }

    if(found)
    {
        if(found = TRUE)
        {
            Pentry <- Pentry - BDIO_FCAT_ENTRY_LENGTH;
        }
        else
        {
            Pentry <- BDIO_FNAME_ENDOFCAT;
        }
    }
    else
    {
        Pentry <- BDIO_FNAME_NOTFOUND;
    }
    
    return Pentry;
}

byte bdio_fcat_scan(byte mark)
{
    //reads file catalog
    //initializes variables BDIO_VAR_FCAT_FREEENTRY, BDIO_VAR_FCAT_FREESECT
    //(highest used end) and BDIO_VAR_FCAT_TOTALFREE (free sectors of the
    //allocatable area)
    //mark: also build the used-sector map at BDIO_USEDMAP_ADDR (reserved
    //sectors always used)

    byte result;

    poke8(BDIO_VAR_FCAT_FREEENTRY, BDIO_FCAT_FREEENTRY_FULL);
    poke16(BDIO_VAR_FCAT_FREESECT, 0x0000);
    poke16(BDIO_VAR_FCAT_TOTALFREE, BDIO_DISC_ALLOCSECTORS);

    if(mark)
    {
        mzero(BDIO_USEDMAP_ADDR, BDIO_USEDMAP_LEN);
        mfill(BDIO_USEDMAP_ADDR, BDIO_USEDMAP_RESERVEDLEN, 0xff);
    }

    result <- bdio_fcat_scanfirst(BDIO_TMP_SECTBUF);
    while(result = FDD_RESULT_OK)
    {
        result <- BDIO_RESULT_ENDOFCAT;
        if(bdio_fcat_scanmem(BDIO_TMP_SECTBUF, mark))
        {
            result <- bdio_fcat_scannext(BDIO_TMP_SECTBUF);
        }
    }

    if(result = BDIO_RESULT_ENDOFCAT)
    {
        result <- FDD_RESULT_OK;
    }

    if(peek8(BDIO_VAR_FCAT_FREEENTRY) = BDIO_FCAT_FREEENTRY_FULL)
    {
        result <- BDIO_RESULT_ENDOFCAT;
    }

    return result;
}

byte bdio_fcat_read()
{
    //reads file catalog (see bdio_fcat_scan), no used-sector map
    //a write handle opened without fcreate may write up to the disc end
    byte result;

    result <- bdio_fcat_scan(FALSE);
    poke16(BDIO_VAR_FCAT_GAPEND, BDIO_DISC_SECTORS);

    return result;
}

byte bdio_findgap()
{
    //picks the largest free run of the used-sector map in the allocatable area
    //(the tail of the disc counts; on a tie the lowest start wins)
    //sets BDIO_VAR_FCAT_FREESECT to its start and BDIO_VAR_FCAT_GAPEND to its
    //end
    //returns TRUE when a free sector was found
    word sect;
    word step;
    byte mapbyte;
    byte isfree;
    word runstart;
    word runlen;
    word beststart;
    word bestlen;

    sect <- BDIO_DISC_ALLOCFIRSTSECT;
    runstart <- 0;
    runlen <- 0;
    beststart <- 0;
    bestlen <- 0;

    while(sect <= BDIO_DISC_SECTORS)
    {
        isfree <- FALSE;
        step <- 1;

        if(sect < BDIO_DISC_SECTORS)
        {
            mapbyte <- peek8(BDIO_USEDMAP_ADDR + (sect >> 3));
            if(((sect & 0x07) = 0) && ((mapbyte = 0x00) || (mapbyte = 0xff)))
            {
                step <- 8;
                isfree <- (mapbyte = 0x00);
            }
            else
            {
                isfree <- ((mapbyte & (0x80 >> (sect & 0x07))) = 0);
            }
        }

        if(isfree)
        {
            if(runlen = 0)
            {
                runstart <- sect;
            }
            runlen <- runlen + step;
        }
        else
        {
            if(runlen > bestlen)
            {
                beststart <- runstart;
                bestlen <- runlen;
            }
            runlen <- 0;
        }

        sect <- sect + step;
    }

    if(bestlen)
    {
        poke16(BDIO_VAR_FCAT_FREESECT, beststart);
        poke16(BDIO_VAR_FCAT_GAPEND, beststart + bestlen);
    }

    return (bestlen != 0);
}

word bdio_ffindfile(word Pfnameext)
{
    //reads file catalog
    //looking for fcat entry with given file name
    //returns BDIO_FNAME_NOTFOUND if no file found
    //or address where the fcat entry resides in loaded fcat sector

    byte fddres;
    word result;

    result <- BDIO_FNAME_NOTFOUND;
    fddres <- bdio_fcat_scanfirst(BDIO_TAB_SCANSECTBUF);

    while((fddres = FDD_RESULT_OK) && (result = BDIO_FNAME_NOTFOUND))
    {
        result <- bdio_fcat_ffindmem(Pfnameext, BDIO_TAB_SCANSECTBUF);

        if(result = BDIO_FNAME_NOTFOUND)
        {
            fddres <- bdio_fcat_scannext(BDIO_TAB_SCANSECTBUF);
        }
    }

    if(result = BDIO_FNAME_ENDOFCAT)
    {
        result <- BDIO_FNAME_NOTFOUND;
    }

    poke16(BDIO_VAR_FCAT_PLASTFOUND, result);
    return result;
}

word bdio_getfreesect()
{
    //takes the next free linear sector
    word sector;

    sector <- #(BDIO_VAR_FCAT_FREESECT);
    poke16(BDIO_VAR_FCAT_FREESECT, sector + 1);

    return sector;
}

byte bdio_new_fcat(word Pfnameext, byte attribs)
{
    //creates a new entry in fcat table
    //and reads the proper sector of fcat table to BDIO_TMP_SECTBUF
    //(BDIO_VAR_FCAT_SCANSECT is that sector)
    //the file starts at the sector in BDIO_VAR_FCAT_FREESECT
    //returns fdd state

    byte result;
    byte entryNo;
    word Pentry;

    result <- BDIO_RESULT_ENDOFCAT;
    entryNo <- peek8(BDIO_VAR_FCAT_FREEENTRY);

    if(entryNo != BDIO_FCAT_FREEENTRY_FULL)
    {
        result <- bdio_fcat_readsect(BDIO_DISC_FCATFIRSTSECT + (entryNo >> 3),
            BDIO_TMP_SECTBUF);

        if(result = FDD_RESULT_OK)
        {
            Pentry <- (entryNo & 0x07) << 4;
            Pentry <- BDIO_TMP_SECTBUF + Pentry;

            mzero(Pentry, BDIO_FCAT_ENTRY_LENGTH);

            poke8(Pentry + BDIO_FCAT_ENTRYOFF_NUMBER, entryNo);
            bdio_setstart(Pentry, bdio_getfreesect());
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_SECTLEN, 0x01);

            attribs <- attribs | BDIO_FILE_ATTRIB_WRITE;
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_ATTRIBS, attribs);
            strncpy(Pfnameext, Pentry + BDIO_FCAT_ENTRYOFF_FNAME,
                BDIO_FCAT_ENTRY_NAMELEN);

            poke8(BDIO_VAR_FCAT_FREEENTRY, entryNo + 1);
        }
    }

    return result;
}

