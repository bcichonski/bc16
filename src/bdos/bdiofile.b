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
        fdescNo <- bdio_new_fdesc(Pfdesc, fdescNo, fdescMode);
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

byte bdio_fclose(byte fhandle)
{
    word Pfdesc;
    byte result;
    byte fdescNo;

    result <- BDIO_FCLOSE_FDESC_NOTFOUND;
    Pfdesc <- bdio_getfdesc_addr(fhandle);
    fdescNo <- peek8(Pfdesc + BDIO_FDESCRIPTOROFF_NUMBER);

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

                    bdio_fbin_internal(fhandle, Pbuf, 1,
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
    //returns the size of the memory of a program: from BDIO_USERMEM to the
    //common area

    return (COM_BASE - BDIO_USERMEM);
}

// program descriptor, written by the runtime's entry section (runtime.basm):
//   'BP', the layout and the address the image was linked for
#define BDIO_PROGOFF_MARK 4
#define BDIO_PROGOFF_LAYOUT 6
#define BDIO_PROGOFF_ADDR 8
#define BDIO_PROG_MARK 0x4250
#define BDIO_PROG_LAYOUT 0x0128

byte bdio_load(word Pfnameext)
{
    //looks for file of given name on the active drive
    //if exists check if it has exec attribute
    //if so loads the file into memory (it has to be sufficient!)
    //and refuses an image that is not a program of this layout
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
                            result <- BDIO_FEXEC_NOTBC128;
                            if(((#(BDIO_USERMEM + BDIO_PROGOFF_MARK)) =
                                    BDIO_PROG_MARK) &&
                                    ((#(BDIO_USERMEM + BDIO_PROGOFF_LAYOUT)) =
                                    BDIO_PROG_LAYOUT) &&
                                    ((#(BDIO_USERMEM + BDIO_PROGOFF_ADDR)) =
                                    BDIO_USERMEM))
                            {
                                result <- BDIO_FEXEC_OK;
                            }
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

