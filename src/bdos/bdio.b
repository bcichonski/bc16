#include bdio.h
#include bdioh.b
#include std.h
#include strings.h
#include stdio.h
#link bdioa
#link std
#link strings
#link stdio

byte bdio_getstate()

byte bdio_fddout(byte value)

byte bdio_run(word Paddr)

byte bdio_install()

byte bdio_checkstate()
{
    //checks the fdd state
    //returns FDD_RESULT_OK if ok
    //stores last error in BDIO_VAR_LASTERROR

    byte fddstate;
    fddstate <- bdio_getstate();
    poke8(BDIO_VAR_LASTERROR, fddstate);
    byte fddresult;
    fddresult <- FDD_RESULT_OK;
    if (fddstate != FDD_STATE_READY)
    {
        fddresult <- fddstate;
    }
    return fddresult;
}

byte bdio_configure(word Pmembuf)
{
    //sets fdd dma address to Pmembuf
    //returns fdd state

    bdio_fddout(FDD_CMD_CONFIG);
    bdio_fddout(Pmembuf >> 8);
    //a byte argument keeps the low byte
    bdio_fddout(Pmembuf);

    return bdio_checkstate();
}

word bdio_get_procstackhead()

word bdio_get_sysstackhead()

byte bdio_iosec(byte fddcmd, byte track, byte sector, word Pmembuf) 
{
    //low level function to configure dma and read or write sector there
    //returns fdd state

    byte result;
    result <- bdio_configure(Pmembuf);

    if (result = FDD_RESULT_OK)
    {
        bdio_fddout(fddcmd);
        bdio_fddout(track);
        bdio_fddout(sector);

        result <- bdio_checkstate();
    }

    return result;
}

byte bdio_getdrive()
{
    byte drv;
    // returns active drive as os remembers
    drv <- peek8(BDIO_VAR_ACTIVEDRV);

    //printf("drv: %x%n", drv);
    return drv;
}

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

byte bdio_setdrive(byte drive, byte silent)
{
    // sets active drive
    // stores current active drive to BDIO_VAR_ACTIVEDRV
    // returns fdd state

    byte fdddrivecmd;
    fdddrivecmd <- FDD_CMD_SETDRVA + drive;

    bdio_fddout(fdddrivecmd);

    byte result;

    result <- bdio_checkstate();

    if((!silent) && (result = FDD_RESULT_OK))
    {
        result <- bdio_fcat_read();
        poke8(BDIO_VAR_ACTIVEDRV, drive);
    }

    return result;
}

// completes a new file descriptor: the caller has already stored the values
// of the descriptor (the "struct" is the descriptor itself, at Pfdesc, with
// the BDIO_FDESCRIPTOROFF_* fields; there are too many values for parameters):
// CURRTRACK, CURRSECT, SEQLEN, FCATENTRYNO, FCATTRACK, FCATSECT, ACCESSMODE.
// this sets the number (fdescNo | fdescMode), CURRSEQ = 0 and BUFFCOUNTER = 0
// and returns the number
byte bdio_new_fdesc(word Pfdesc, byte fdescNo, byte fdescMode)
{
    fdescNo <- fdescNo | fdescMode;

    poke8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER, fdescNo);
    poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSEQ, 0x00);
    poke8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER, 0x00);

    return fdescNo;
}

byte bdio_getfree_fdesc_internal(word Pfcat, word Pfdesc, byte maxfd, byte mode)
{
    byte fdescNo;
    byte fdescNumber;

    fdescNumber <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);
    fdescNo <- 0;

    while((fdescNo < maxfd) && (fdescNumber != BDIO_FDESCRIPTOR_NUMBERFREE))
    {
        Pfdesc <- Pfdesc + BDIO_FDESCRIPTOR_LEN;
        fdescNumber <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);
        
        fdescNo <- fdescNo + 1;
    }

    if(fdescNumber = BDIO_FDESCRIPTOR_NUMBERFREE)
    {
        byte track;
        byte sector;
        byte sectlen;
        byte fcatEntryNo;
        byte fcattrack;
        byte fcatsector;
        byte fdescMode;
        word tracksector;

        fcatEntryNo <- peek8(Pfcat + BDIO_FCAT_ENTRYOFF_NUMBER);
        fcattrack <- peek8(BDIO_VAR_FCAT_SCAN_TRACK);
        fcatsector <- peek8(BDIO_VAR_FCAT_SCAN_SECT);
        track <- peek8(Pfcat + BDIO_FCAT_ENTRYOFF_STARTTRACK);
        sector <- peek8(Pfcat + BDIO_FCAT_ENTRYOFF_STARTSECTOR);

        if(Pfdesc = BDIO_VAR_FDESCTAB_WRITE)
        {
            fdescMode <- BDIO_FDESCRIPTOR_NUMBERWRITE;
            sectlen <- 0x00;
            poke8(BDIO_VAR_DISCFULL, 0);
        }
        else
        {
            fdescMode <- BDIO_FDESCRIPTOR_NUMBERREAD;
            sectlen <- peek8(Pfcat + BDIO_FCAT_ENTRYOFF_SECTLEN);
        }

        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRTRACK, track);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSECT, sector);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN, sectlen);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATENTRYNO, fcatEntryNo);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATTRACK, fcattrack);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATSECT, fcatsector);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_ACCESSMODE, mode);
        fdescNumber <- bdio_new_fdesc(Pfdesc, fdescNo, fdescMode);
        fdescNo <- fdescNumber;
    }
    else
    {
        fdescNo <- BDIO_FDESCRIPTOR_NUMBERFULL;
    }

    return fdescNo;
}

byte bdio_fcat_checkattribs(word PfcatEntry, byte attribs)
{
    byte fcatattribs;
    fcatattribs <- peek8(PfcatEntry + BDIO_FCAT_ENTRYOFF_ATTRIBS);

    return ((fcatattribs & attribs) = attribs);
}

word bdio_getfdesc_addr(byte fhandle)
{
    word Pfdesc;
    Pfdesc <- BDIO_NULL;

    if(fhandle & BDIO_FDESCRIPTOR_NUMBERWRITE)
    {
        Pfdesc <- BDIO_VAR_FDESCTAB_WRITE;
    }

    if(fhandle & BDIO_FDESCRIPTOR_NUMBERREAD)
    {
        Pfdesc <- BDIO_VAR_FDESCTAB_READ + ((fhandle &
            0x0f) * BDIO_FDESCRIPTOR_LEN);
    }
    
    return Pfdesc;
}

word bdio_fbinbuf_getbufaddr(byte fhandle)
{
    word bufaddr;
    if((fhandle & BDIO_FDESCRIPTOR_NUMBERWRITE) = BDIO_FDESCRIPTOR_NUMBERWRITE)
    {
        fhandle <- fhandle & 0x0f;
    }
    else
    {
        fhandle <- (fhandle & 0x0f) + 1;
    }

    bufaddr <- BDIO_FDESCBUF_ADDR + fhandle * BDIO_SECTBUF_LEN;

    return bufaddr;
}

byte bdio_fbinopen_internal(word Pfnameext, byte testattrib, byte mode)
{
    //allocates file descriptor for the given file name
    //and prepares it to be read sequentially
    byte fhandle;
    byte fddres;

    fhandle <- BDIO_FOPEN_FDD_NOT_READY;
    //1. check drive state
    fddres <- bdio_checkstate();

    if(fddres = FDD_RESULT_OK)
    {
        //find file first
        word PfcatEntry;
        fhandle <- BDIO_FOPEN_FNAME_NOTFOUND;
        PfcatEntry <- bdio_ffindfile(Pfnameext);

        if(PfcatEntry != BDIO_FNAME_NOTFOUND)
        {
            fhandle <- testattrib;
            if(testattrib = BDIO_FOPEN_ATTR_NOREAD)
            {
                if(bdio_fcat_checkattribs(PfcatEntry, BDIO_FILE_ATTRIB_READ))
                {
                    fhandle <- bdio_getfree_fdesc_internal(PfcatEntry,
                        BDIO_VAR_FDESCTAB_READ, BDIO_FDESCRIPTOR_READ_MAX,
                        mode);
                }
            }
            else
            {
                if(bdio_fcat_checkattribs(PfcatEntry, BDIO_FILE_ATTRIB_WRITE))
                {
                    fhandle <- bdio_getfree_fdesc_internal(PfcatEntry,
                        BDIO_VAR_FDESCTAB_WRITE, BDIO_FDESCRIPTOR_WRITE_MAX,
                        mode);
                }
            }

            if((mode = BDIO_FOPEN_MODE_BUFFERED) &&
                    (fhandle < BDIO_FOPEN_FNAME_NOTFOUND))
            {
                //only a valid handle has a buffer; a read handle starts "used
                //up"
                word Pbuf;
                Pbuf <- bdio_fbinbuf_getbufaddr(fhandle);
                mzero(Pbuf, BDIO_SECTBUF_LEN);

                if(fhandle & BDIO_FDESCRIPTOR_NUMBERREAD)
                {
                    word Pfdesc;
                    Pfdesc <- bdio_getfdesc_addr(fhandle);
                    poke8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER,
                        BDIO_SECTBUF_LEN);
                }
            }
        }
    }

    return fhandle;
}

byte bdio_fbin_internal(byte fhandle, word Pmembuf, byte sectors, byte descMode)
{
    //reads (writes) at most specified number of sectors for open fhandle into
    //(from) given Pmembuf
    //returns number of actually read sectors (EOF may be reached first)
    //or written sectors (a write stops at BDIO_VAR_FCAT_GAPEND or at a failed
    //sector write, and stores
    //BDIO_FILE_DISC_FULL or BDIO_FILE_WRITEERR in BDIO_VAR_DISCFULL, the first
    //stop wins)
    byte result;
    result <- 0;

    if(fhandle & descMode)
    {
        word Pfdesc;
        byte sectorscount;
        byte currSeq;
        byte seqLen;
        byte track;
        byte sector;
        word tracksector;

        Pfdesc <- bdio_getfdesc_addr(fhandle);
        sectorscount <- 0;
        currSeq <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSEQ);
        seqLen <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN);
        track <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRTRACK);
        sector <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSECT);
        byte discfull;
        byte wres;
        discfull <- 0;
        if(descMode = BDIO_FDESCRIPTOR_NUMBERWRITE)
        {
            discfull <- peek8(BDIO_VAR_DISCFULL);
        }
        
        while((sectorscount < sectors) && (!discfull) &&
                ((descMode = BDIO_FDESCRIPTOR_NUMBERWRITE) ||
                (currSeq < seqLen)))
        {
            if(descMode = BDIO_FDESCRIPTOR_NUMBERREAD)
            {
                bdio_iosec(FDD_CMD_READ, track, sector, Pmembuf);
                tracksector <- bdio_tracksector_add(track, sector, 1);
            }
            else
            {
                if(((track << 8) | sector) < #(BDIO_VAR_FCAT_GAPEND))
                {
                    //printf("iowrite %x %x %w%n", track, sector, Pmembuf);
                    wres <- bdio_iosec(FDD_CMD_WRITE, track, sector, Pmembuf);
                    if(wres = FDD_RESULT_OK)
                    {
                        tracksector <- bdio_getfreesect();
                        poke16(BDIO_VAR_FCAT_TOTALFREE,
                            (#(BDIO_VAR_FCAT_TOTALFREE)) - 1);
                    }
                    else
                    {
                        //an FDD status is mapped to a bdio code, never passed
                        //on
                        discfull <- BDIO_FILE_WRITEERR;
                        poke8(BDIO_VAR_DISCFULL, BDIO_FILE_WRITEERR);
                    }
                }
                else
                {
                    discfull <- BDIO_FILE_DISC_FULL;
                    poke8(BDIO_VAR_DISCFULL, BDIO_FILE_DISC_FULL);
                }
            }

            if(!discfull)
            {
                Pmembuf <- Pmembuf + BDIO_SECTBUF_LEN;
                sectorscount <- sectorscount + 1;
                currSeq <- currSeq + 1;

                track <- tracksector >> 8;
                sector <- tracksector & 0xff;

                if((currSeq & 0x07) = 0x07)
                {
                    puts(".");
                }
            }
        }

        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSEQ, currSeq);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRTRACK, track);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_CURRSECT, sector);

        if(descMode != BDIO_FDESCRIPTOR_NUMBERREAD)
        {
            poke8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN, currSeq);   
        }
        
        result <- sectorscount;
    }

    return result;
}

//word printbins(word Pstart, word len, word Preladdr)
//{
//    word curr;
//    curr <- len;
//
//    printf("%w: ", Preladdr);
//
//    while(curr)
//    {
//        putb(peek8(Pstart));
//        puts(" ");
//
//        Pstart <- Pstart + 1;
//        curr <- curr - 1;
//    }
//
//    putnl();
//
//    return len;
//}

byte bdio_fclose(byte fhandle)
{
    word Pfdesc;
    byte result;
    byte fdescNo;

    result <- BDIO_FCLOSE_FDESC_NOTFOUND;
    Pfdesc <- bdio_getfdesc_addr(fhandle);
    fdescNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);

    //printf("fclose: %x%n", fhandle);

    if(fdescNo != BDIO_FDESCRIPTOR_NUMBERFREE)
    {
        result <- fdescNo;

        if(fhandle & BDIO_FDESCRIPTOR_NUMBERWRITE)
        {
            //we need to update fcat entry based on fdesc
            byte fcatNo;
            byte fcattrack;
            byte fcatsector;
            byte fcatseclen;
            word PfcatEntry;
            byte mode;

            mode <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_ACCESSMODE);  
            if(mode = BDIO_FOPEN_MODE_BUFFERED)
            {
                byte bufcounter;
                word Pbuf;

                bufcounter <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER);

                if(bufcounter)
                {
                    Pbuf <- bdio_fbinbuf_getbufaddr(fhandle);
                    mzero(Pbuf + bufcounter, BDIO_SECTBUF_LEN - bufcounter);

                    result <- bdio_fbin_internal(fhandle, Pbuf, 1,
                        BDIO_FDESCRIPTOR_NUMBERWRITE);
                }
            } 

            fcatNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATENTRYNO);
            fcattrack <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATTRACK);
            fcatsector <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATSECT);
            fcatseclen <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN);

            result <- bdio_iosec(FDD_CMD_READ, fcattrack, fcatsector,
                BDIO_TMP_SECTBUF);

            if(result = FDD_RESULT_OK)
            {
                bdio_fcat_var(fcattrack, fcatsector);
                PfcatEntry <- (fcatNo & 0x07) << 4;
                PfcatEntry <- BDIO_TMP_SECTBUF + PfcatEntry;

                poke8(PfcatEntry + BDIO_FCAT_ENTRYOFF_SECTLEN, fcatseclen);

                result <- bdio_iosec(FDD_CMD_WRITE, fcattrack, fcatsector,
                    BDIO_TMP_SECTBUF);
                if(result = FDD_RESULT_OK)
                {
                    result <- fdescNo;
                    if(peek8(BDIO_VAR_DISCFULL))
                    {
                        result <- peek8(BDIO_VAR_DISCFULL);
                    }
                }
                else
                {
                    result <- BDIO_FCLOSE_FCAT_SAVEERR;
                }
            }
            else
            {
                result <- BDIO_FCLOSE_FCAT_READERR;
            }
        }

        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER, BDIO_FDESCRIPTOR_NUMBERFREE);
        poke8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN, 0x00);
    }

    return result;
}

word bdio_freemem()
{
    //returns how much free memory we are leaving for the user
    //this is estimated value based on the difference
    //between the BDIO_USERMEM and tip of the system stack

    word Pprocstackhead;

    Pprocstackhead <- bdio_get_procstackhead();
    return (Pprocstackhead - BDIO_USERMEM);
}

byte bdio_load(word Pfnameext)
{
    //looks for file of given name on the active drive
    //if exists check if it has exec attribute
    //if so loads the file into memory (it has to be sufficient!)
    //returns BDIO_FEXEC_OK when loaded; the caller runs it with
    //bdio_run(BDIO_USERMEM)
    //(split from running so the shell can reselect the drive in between)

    byte result;
    byte fhandle;

    fhandle <- bdio_fbinopen_internal(Pfnameext, BDIO_FOPEN_ATTR_NOREAD,
        BDIO_FOPEN_MODE_SECTOR);

    if(fhandle < BDIO_FOPEN_FNAME_NOTFOUND)
    {
        word Pfdesc;
        byte fdescfcatEntryNo;
        byte fcatEntryNo;
        word PfcatEntry;
        byte fclosed;

        fclosed <- FALSE;
        Pfdesc <- bdio_getfdesc_addr(fhandle);
        
        if(Pfdesc != BDIO_NULL)
        {
            fdescfcatEntryNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_FCATENTRYNO);
            PfcatEntry <- #(BDIO_VAR_FCAT_PLASTFOUND);
            fcatEntryNo <- peek8(PfcatEntry + BDIO_FCAT_ENTRYOFF_NUMBER);
            result <- BDIO_FEXEC_FDESCFCAT_ERR;
            
            if(fdescfcatEntryNo = fcatEntryNo)
            {
                result <- BDIO_FEXEC_ATTR_NOEXEC;
                if(bdio_fcat_checkattribs(PfcatEntry, BDIO_FILE_ATTRIB_EXEC))
                {
                    word userspace;
                    byte filesectlen;
                    byte filesectread;

                    userspace <- bdio_freemem() / BDIO_SECTBUF_LEN;
                    filesectlen <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_SEQLEN);
                    result <- BDIO_FEXEC_OUTOFMEM;

                    if(filesectlen < userspace)
                    {
                        filesectread <- bdio_fbin_internal(fhandle,
                            BDIO_USERMEM, filesectlen,
                            BDIO_FDESCRIPTOR_NUMBERREAD);
                        result <- BDIO_FEXEC_SECTFAIL;

                        if(filesectread = filesectlen)
                        {
                            bdio_fclose(fhandle);
                            fclosed <- TRUE;
                            result <- BDIO_FEXEC_OK;
                        }
                    }
                }
            }
        }

        if(!fclosed)
        {
            bdio_fclose(fhandle);
        }
    }
    else
    {
        result <- fhandle;
    }

    return result;
}

byte bdio_fcat_delete(word PfcatEntry, byte track, byte sector)
{
    //deletes the entry found in BDIO_TAB_SCANSECTBUF (sector track/sector) and
    //keeps the catalog compact:
    //the last used entry (fresh scan) moves into its row (all but the number
    //byte), the last row gets length 0
    //leaves BDIO_VAR_FCAT_FREEENTRY at the new end, returns fdd state
    byte result;
    byte last;
    word tracksector;
    word Pbuf;
    word Plast;

    result <- bdio_fcat_scan(FALSE);
    if(result = BDIO_RESULT_ENDOFCAT)
    {
        poke8(BDIO_VAR_FCAT_FREEENTRY, BDIO_FCAT_LASTENTRY + 1);
        result <- FDD_RESULT_OK;
    }

    last <- peek8(BDIO_VAR_FCAT_FREEENTRY) - 1;
    Pbuf <- BDIO_TAB_SCANSECTBUF;

    if(result = FDD_RESULT_OK)
    {
        if((last >> 3) != (peek8(PfcatEntry + BDIO_FCAT_ENTRYOFF_NUMBER) >> 3))
        {
            Pbuf <- BDIO_TMP_SECTBUF;
            tracksector <- bdio_tracksector_add(BDIO_FCAT_STARTTRACK,
                BDIO_FCAT_STARTSECTOR, last >> 3);
            result <- bdio_iosec(FDD_CMD_READ, tracksector >> 8, tracksector &
                0xff, Pbuf);
        }
    }

    if(result = FDD_RESULT_OK)
    {
        Plast <- Pbuf + ((last & 0x07) << 4);
        memcpy(Plast + 1, PfcatEntry + 1, BDIO_FCAT_ENTRY_LENGTH - 1);
        poke8(Plast + BDIO_FCAT_ENTRYOFF_SECTLEN, 0x00);
        result <- bdio_iosec(FDD_CMD_WRITE, track, sector,
            BDIO_TAB_SCANSECTBUF);
    }

    if((result = FDD_RESULT_OK) && (Pbuf != BDIO_TAB_SCANSECTBUF))
    {
        result <- bdio_iosec(FDD_CMD_WRITE, tracksector >> 8, tracksector &
            0xff, Pbuf);
    }

    if(result = FDD_RESULT_OK)
    {
        poke8(BDIO_VAR_FCAT_FREEENTRY, last);
    }

    return result;
}

byte bdio_finternal(word Pfnameext, byte mode, byte attribs)
{
    word PfcatEntry;
    byte fhandle;
    byte fddres;
    byte fcattrack;
    byte fcatsector;

    fhandle <- BDIO_FILE_FDD_NOT_READY;
    //1. check drive state
    fddres <- bdio_checkstate();

    if(fddres = FDD_RESULT_OK)
    {
        //find file first
        PfcatEntry <- bdio_ffindfile(Pfnameext);
        fhandle <- BDIO_FILE_FNAME_NOTFOUND;

        if(PfcatEntry != BDIO_FNAME_NOTFOUND)
        {
            fhandle <- BDIO_FILE_SAVEERR;
            fcattrack <- peek8(BDIO_VAR_FCAT_SCAN_TRACK);
            fcatsector <- peek8(BDIO_VAR_FCAT_SCAN_SECT);

            if(mode = BDIO_FILE_INTERNALMODE_DELETE)
            {
                fddres <- bdio_fcat_delete(PfcatEntry, fcattrack, fcatsector);
            }
            else
            {
                if(mode = BDIO_FILE_INTERNALMODE_SETATTR)
                {
                    poke8(PfcatEntry + BDIO_FCAT_ENTRYOFF_ATTRIBS, attribs);
                }

                fddres <- bdio_iosec(FDD_CMD_WRITE, fcattrack, fcatsector,
                    BDIO_TAB_SCANSECTBUF);
            }

            if(fddres = FDD_RESULT_OK)
            {
                fhandle <- BDIO_FILE_OK;
            }
        }
    }

    return fhandle;
}

byte bdio_fcreate(word Pfnameext, byte attribs)
{
    word PfcatEntry;
    byte fhandle;
    byte fddres;
    byte fcattrack;
    byte fcatsector;

    fhandle <- BDIO_FCREATE_FDD_NOT_READY;
    //1. check drive state
    fddres <- bdio_checkstate();

    if(fddres = FDD_RESULT_OK)
    {
        //find file first
        PfcatEntry <- bdio_ffindfile(Pfnameext);
        fhandle <- BDIO_FCREATE_FNAME_FOUND;

        if(PfcatEntry = BDIO_FNAME_NOTFOUND)
        {
            //fresh catalog scan + used-sector map, then the largest free gap
            fddres <- bdio_fcat_scan(TRUE);
            fhandle <- BDIO_FCREATE_READERR;

            if(fddres = FDD_RESULT_OK)
            {
                fhandle <- BDIO_FILE_DISC_FULL;

                if(bdio_findgap())
                {
                    fddres <- bdio_new_fcat(Pfnameext, attribs);
                    fhandle <- BDIO_FCREATE_READERR;

                    if(fddres = FDD_RESULT_OK)
                    {
                        fcattrack <- peek8(BDIO_VAR_FCAT_SCAN_TRACK);
                        fcatsector <- peek8(BDIO_VAR_FCAT_SCAN_SECT);

                        fhandle <- BDIO_FCREATE_SAVEERR;
                        fddres <- bdio_iosec(FDD_CMD_WRITE, fcattrack,
                            fcatsector, BDIO_TMP_SECTBUF);

                        if(fddres = FDD_RESULT_OK)
                        {
                            fhandle <- BDIO_FCREATE_OK;
                        }
                    }
                }
            }
        }
    }

    return fhandle;
}

word bdio_fbinbufread(byte fhandle, word Pmembuf, word length)
{
    //copies up to length bytes of an open buffered read handle into Pmembuf
    //BUFFCOUNTER = bytes of the buffer already consumed (BDIO_SECTBUF_LEN =
    //used up)
    //returns bytes copied; fewer than length only at the end of the file, 0 at
    //the end
    word Pfdesc;
    word result;

    result <- BDIO_FBINBUFREAD_ERROR;

    if(fhandle & BDIO_FDESCRIPTOR_NUMBERREAD)
    {
        byte fdescNo;
        byte mode;

        Pfdesc <- bdio_getfdesc_addr(fhandle);
        fdescNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);
        mode <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_ACCESSMODE);

        if((fdescNo = fhandle) && (mode = BDIO_FOPEN_MODE_BUFFERED))
        {
            word bufcounter;
            word chunk;
            word Pbuf;
            byte binres;

            result <- 0;
            binres <- 1;
            bufcounter <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER);
            Pbuf <- bdio_fbinbuf_getbufaddr(fhandle);

            while((length > 0) && (binres > 0))
            {
                if(bufcounter = BDIO_SECTBUF_LEN)
                {
                    binres <- bdio_fbin_internal(fhandle, Pbuf, 1,
                        BDIO_FDESCRIPTOR_NUMBERREAD);
                    if(binres > 0)
                    {
                        bufcounter <- 0;
                    }
                }

                if(binres > 0)
                {
                    chunk <- BDIO_SECTBUF_LEN - bufcounter;
                    if(length < chunk)
                    {
                        chunk <- length;
                    }

                    memcpy(Pbuf + bufcounter, Pmembuf, chunk);

                    bufcounter <- bufcounter + chunk;
                    Pmembuf <- Pmembuf + chunk;
                    length <- length - chunk;
                    result <- result + chunk;
                }
            }

            poke8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER, bufcounter);
        }
    }

    return result;
}

word bdio_fbinbufwrite(byte fhandle, word Pmembuf, word length)
{
    //takes length bytes from Pmembuf into an open buffered write handle
    //BUFFCOUNTER = bytes pending in the buffer (0..127 between calls);
    //a full buffer is written to the disc at once, the rest by bdio_fclose
    //returns bytes taken
    word Pfdesc;
    word result;

    result <- BDIO_FBINBUFWRITE_ERROR;

    if(fhandle & BDIO_FDESCRIPTOR_NUMBERWRITE)
    {
        byte fdescNo;
        byte mode;

        Pfdesc <- bdio_getfdesc_addr(fhandle);
        fdescNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);
        mode <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_ACCESSMODE);

        if((fdescNo = fhandle) && (mode = BDIO_FOPEN_MODE_BUFFERED))
        {
            word bufcounter;
            word chunk;
            word Pbuf;
            byte bufdiscfull;

            result <- 0;
            bufcounter <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER);
            Pbuf <- bdio_fbinbuf_getbufaddr(fhandle);
            //after disc full the handle takes nothing more
            bufdiscfull <- peek8(BDIO_VAR_DISCFULL);

            while((length > 0) && (!bufdiscfull))
            {
                chunk <- BDIO_SECTBUF_LEN - bufcounter;
                if(length < chunk)
                {
                    chunk <- length;
                }

                memcpy(Pmembuf, Pbuf + bufcounter, chunk);

                bufcounter <- bufcounter + chunk;
                Pmembuf <- Pmembuf + chunk;
                length <- length - chunk;
                result <- result + chunk;

                if(bufcounter = BDIO_SECTBUF_LEN)
                {
                    if(bdio_fbin_internal(fhandle, Pbuf, 1,
                            BDIO_FDESCRIPTOR_NUMBERWRITE) = 0)
                    {
                        //disc full: this call's bytes of the lost sector were
                        //not taken
                        result <- result - chunk;
                        bufdiscfull <- TRUE;
                    }
                    bufcounter <- 0;
                }
            }

            poke8(Pfdesc + BDIO_FDESCRIPTOROFF_BUFFCOUNTER, bufcounter);
        }
    }

    return result;
}

byte bdio_rngbyte()

word bdio_random(word max)
{
    //returns a random word (first byte high)
    //max = 0: the whole word, otherwise word % max (0..max-1)

    word hi;
    word lo;
    hi <- bdio_rngbyte();
    lo <- bdio_rngbyte();
    word value;
    value <- (hi << 8) | lo;
    if(max != 0)
    {
        value <- value % max;
    }
    return value;
}

word bdio_dispatch(byte regA, word regCSCI, word regDSDI)
{
    //the bdio calls of user programs: the bdio_call stub of bdioa (bcOS slot
    //0x37)
    //passes A, CSCI and DSDI and returns the result in CSCI
    word result;
    result <- BDIO_NULL;
    byte regCS;
    byte regDS;
    byte regCI;

    if(regA = BDIO_FBINOPENR)
    {
        result <- bdio_fbinopen_internal(regCSCI, BDIO_FOPEN_ATTR_NOREAD,
            regDSDI);
    }
    else
    if(regA = BDIO_FBINOPENW)
    {
        result <- bdio_fbinopen_internal(regCSCI, BDIO_FOPEN_ATTR_NOWRITE,
            regDSDI);
    }
    else
    regDS <- regDSDI >> 8;

    if(regA = BDIO_FCREATE)
    {
        result <- bdio_fcreate(regCSCI, regDS);
    }
    else
    if(regA = BDIO_FDELETE)
    {
        result <- bdio_finternal(regCSCI, BDIO_FILE_INTERNALMODE_DELETE, 0x00);
    }
    else
    if(regA = BDIO_FSETATTR)
    {
        result <- bdio_finternal(regCSCI, BDIO_FILE_INTERNALMODE_SETATTR,
            regDS);
    }

    regCS <- regCSCI >> 8;
    regCI <- regCSCI & 0x00ff;

    if(regA = BDIO_FBINREAD)
    {
        result <- bdio_fbin_internal(regCS, regDSDI, regCI,
            BDIO_FDESCRIPTOR_NUMBERREAD);
    }
    else
    if(regA = BDIO_FBINWRITE)
    {
        result <- bdio_fbin_internal(regCS, regDSDI, regCI,
            BDIO_FDESCRIPTOR_NUMBERWRITE);
    }
    else
    if(regA = BDIO_FCLOSE)
    {
        result <- bdio_fclose(regCI);
    }
    else
    if(regA = BDIO_SETDRIVE)
    {
        result <- bdio_setdrive(regCS, regDS);
    }
    else
    if(regA = BDIO_GETDRIVE)
    {
        result <- bdio_getdrive();
    }
    else
    if(regA = BDIO_READSECTOR)
    {
        result <- bdio_iosec(FDD_CMD_READ, regCS, regCI, regDSDI);
    }
    else
    if(regA = BDIO_WRITESECTOR)
    {
        result <- bdio_iosec(FDD_CMD_WRITE, regCS, regCI, regDSDI);
    }

    word PmembufLen;
    PmembufLen <- peek16(BDIO_VAR_PMEMBUF_LEN);

    if(regA = BDIO_FBINBUFREAD)
    {
        result <- bdio_fbinbufread(regCS, regDSDI, PmembufLen);
    }
    else
    if(regA = BDIO_FBINBUFWRITE)
    {
        result <- bdio_fbinbufwrite(regCS, regDSDI, PmembufLen);
    }
    else
    if(regA = BDIO_RANDOM)
    {
        result <- bdio_random(regCSCI);
    }

    return result;
}
