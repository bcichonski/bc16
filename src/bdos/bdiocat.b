byte bdio_fcat_var(byte track, byte sector)
{
    poke8(BDIO_VAR_FCAT_SCAN_TRACK, track);
    poke8(BDIO_VAR_FCAT_SCAN_SECT, sector);
}

byte bdio_fcat_scanfirst(word PsectorBuf)
{
    // method that initiates catalog scan
    // reads first sector to BDIO_TMP_SECTBUF
    // stores current track and sector in BDIO_VAR_FCAT_SCAN_TRACK and
    // BDIO_VAR_FCAT_SCAN_SECT
    // returns fdd state

    byte track;
    byte sector;
    byte result;

    track <- BDIO_FCAT_STARTTRACK;
    sector <- BDIO_FCAT_STARTSECTOR;

    result <- bdio_iosec(FDD_CMD_READ, track, sector, PsectorBuf);

    if (result = FDD_RESULT_OK) 
    {
        bdio_fcat_var(track, sector);
    }

    return result;
}

byte bdio_fcat_scannext(word PsectorBuf)
{
    // method continues catalog read
    // reads next sector to PsectorBuf
    // stores current track and sector in BDIO_VAR_FCAT_SCAN_TRACK and
    // BDIO_VAR_FCAT_SCAN_SECT
    // returns fdd state or BDIO_RESULT_ENDOFCAT

    byte track;
    byte sector;
    byte result;
    word tracksector;
    
    track <- peek8(BDIO_VAR_FCAT_SCAN_TRACK);
    sector <- peek8(BDIO_VAR_FCAT_SCAN_SECT);
    result <- FDD_RESULT_OK;

    tracksector <- bdio_tracksector_add(track, sector, 1);
    track <- tracksector >> 8;
    sector <- tracksector & 0xff;

    if(track > BDIO_FCAT_ENDTRACK)
    {
        result <- BDIO_RESULT_ENDOFCAT;
    }
    
    if(result = FDD_RESULT_OK)
    {
        result <- bdio_iosec(FDD_CMD_READ, track, sector, PsectorBuf);

        if (result = FDD_RESULT_OK) 
        {
            bdio_fcat_var(track, sector);
        }
    }

    return result;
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
    byte freetrack;
    byte freesector;
    word Pentry;
    word PlastAddr;
    word freetracksector;
    byte currentry;
    byte currtrack;
    byte currsector;
    byte currsectlen;
    word currfreetracksector;
    byte firstempty;
    word extfirst;
    word extend;

    freeentry <- peek8(BDIO_VAR_FCAT_FREEENTRY);
    freetrack <- peek8(BDIO_VAR_FCAT_FREETRACK);
    freesector <- peek8(BDIO_VAR_FCAT_FREESECT);

    freetracksector <- (freetrack << 8) | freesector;

    Pentry <- PsectorBuf;
    PlastAddr <- PsectorBuf + BDIO_SECTBUF_LEN;
    firstempty <- FALSE;

    while((Pentry < PlastAddr) && !firstempty)
    {
        currsectlen <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_SECTLEN);
        currentry <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_NUMBER);

        if(currsectlen > 0)
        {
            currtrack <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_STARTTRACK);
            currsector <- peek8(Pentry + BDIO_FCAT_ENTRYOFF_STARTSECTOR);

            currfreetracksector <- bdio_tracksector_add(currtrack, currsector,
                currsectlen);

            //the extent's part inside the allocatable area (clipped to the
            //disc, never wraps)
            extfirst <- (currtrack << 4) + currsector;
            extend <- extfirst + currsectlen;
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

            if (freetracksector < currfreetracksector)
            {
                freetracksector <- currfreetracksector;
                currtrack <- freetracksector >> 8;
                currsector <- freetracksector & 0x0f;     

                poke8(BDIO_VAR_FCAT_FREETRACK, currtrack);
                poke8(BDIO_VAR_FCAT_FREESECT, currsector);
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
    //initializes variables BDIO_VAR_FCAT_FREEENTRY, BDIO_VAR_FCAT_FREETRACK,
    //BDIO_VAR_FCAT_FREESECT
    //(highest used end) and BDIO_VAR_FCAT_TOTALFREE (free sectors of the
    //allocatable area)
    //mark: also build the used-sector map at BDIO_USEDMAP_ADDR (reserved
    //sectors always used)

    byte result;

    poke8(BDIO_VAR_FCAT_FREEENTRY, BDIO_FCAT_FREEENTRY_FULL);
    poke8(BDIO_VAR_FCAT_FREETRACK, 0x00);
    poke8(BDIO_VAR_FCAT_FREESECT, 0x00);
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

    //printf("free %x%x %x%n", peek8(BDIO_VAR_FCAT_FREETRACK),
    //peek8(BDIO_VAR_FCAT_FREESECT), peek8(BDIO_VAR_FCAT_FREEENTRY));

    return result;
}

byte bdio_fcat_read()
{
    //reads file catalog (see bdio_fcat_scan), no used-sector map
    //a write handle opened without fcreate may write up to the disc end
    byte result;

    result <- bdio_fcat_scan(FALSE);
    poke16(BDIO_VAR_FCAT_GAPEND, BDIO_DISC_ENDTRACKSECT);

    return result;
}

byte bdio_findgap()
{
    //picks the largest free run of the used-sector map in the allocatable area
    //(the tail of the disc counts; on a tie the lowest start wins)
    //sets BDIO_VAR_FCAT_FREETRACK/FREESECT to its start and
    //BDIO_VAR_FCAT_GAPEND to its end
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
        poke8(BDIO_VAR_FCAT_FREETRACK, beststart >> 4);
        poke8(BDIO_VAR_FCAT_FREESECT, beststart & 0x0f);
        runstart <- beststart + bestlen;
        poke16(BDIO_VAR_FCAT_GAPEND, ((runstart >> 4) << 8) | (runstart &
            0x0f));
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
    byte freetrack;
    byte freesector;
    word freetracksector;
    word nextfreetracksector;

    freetrack <- peek8(BDIO_VAR_FCAT_FREETRACK);
    freesector <- peek8(BDIO_VAR_FCAT_FREESECT);

    freetracksector <- (freetrack << 8) | freesector;
    nextfreetracksector <- bdio_tracksector_add(freetrack, freesector, 1);
    freetrack <- nextfreetracksector >> 8;
    freesector <- nextfreetracksector & 0x0f;
    
    poke8(BDIO_VAR_FCAT_FREETRACK, freetrack);
    poke8(BDIO_VAR_FCAT_FREESECT, freesector);

    return freetracksector;
}

byte bdio_new_fcat(word Pfnameext, byte attribs)
{
    //creates a new entry in fcat table
    //and reads the proper sector of fcat table to BDIO_TMP_SECTBUF
    //memory address of that entry is BDIO_VAR_FCAT_NEWENTRYADDR
    //track and sector in which this entry resides is taken from
    //BDIO_VAR_FCAT_FREETRACK and BDIO_VAR_FCAT_FREESECT
    //initializes entry with the start track and sector
    //returns fdd state

    byte result;
    byte entryNo;
    byte track;
    byte sector;
    byte ftrack;
    byte fsector;
    word tracksector;
    word Pentry;

    result <- BDIO_RESULT_ENDOFCAT;
    entryNo <- peek8(BDIO_VAR_FCAT_FREEENTRY);

    if(entryNo != BDIO_FCAT_FREEENTRY_FULL)
    {
        sector <- entryNo >> 3;
        tracksector <- bdio_tracksector_add(BDIO_FCAT_STARTTRACK,
            BDIO_FCAT_STARTSECTOR, sector);
        track <- tracksector >> 8;
        sector <- tracksector & 0xff;

        result <- bdio_iosec(FDD_CMD_READ, track, sector, BDIO_TMP_SECTBUF);

        if(result = FDD_RESULT_OK)
        {
            tracksector <- bdio_getfreesect();
            ftrack <- tracksector >> 8;
            fsector <- tracksector & 0xff; 

            Pentry <- (entryNo & 0x07) << 4;
            Pentry <- BDIO_TMP_SECTBUF + Pentry;

            mzero(Pentry, BDIO_FCAT_ENTRY_LENGTH);

            poke8(Pentry + BDIO_FCAT_ENTRYOFF_NUMBER, entryNo);
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_STARTTRACK, ftrack);
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_STARTSECTOR, fsector);
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_SECTLEN, 0x01);

            attribs <- attribs | BDIO_FILE_ATTRIB_WRITE;
            poke8(Pentry + BDIO_FCAT_ENTRYOFF_ATTRIBS, attribs);
            strncpy(Pfnameext, Pentry + BDIO_FCAT_ENTRYOFF_FNAME,
                BDIO_FCAT_ENTRY_NAMELEN);

            poke16(BDIO_VAR_FCAT_NEWENTRYADDR, Pentry);
            poke8(BDIO_VAR_FCAT_FREEENTRY, entryNo + 1);
            bdio_fcat_var(track, sector);
        }
    }

    return result;
}

