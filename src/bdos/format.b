#code 0x4000
#heap 0xd800

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h
#link stdio

#define FILEBUFSECT_ADDR 0x8000
#define FILEBUFSECT_LEN 0x60
#define FORMATMODE_QUICK 0x10
#define FORMATMODE_HELP 0x20

#define CHECK_BDOS_SIG_OFFSET 0x007c
#define CHECK_BDOS_SIG_PATTERN 0xbd05

#define CHECKERROR_BOOTBINREADERROR 0xe0
#define CHECKERROR_BADBOOTSECTOR 0xe1
#define CHECKERROR_NOBDOSSYS 0xe2

byte copy(byte srcdrive, word Psrcfileext, byte tgtdrive, word Ptgtfileext)
{
    byte currentDrive;
    byte fHandleIn;
    byte fHandleOut;
    byte sectorsread;
    byte fAttribsIn;
    byte result;
    word Pfcatentry;
    byte nowritemask;

    printf("%ncopying %s:%s to %s:%s%n", getdriveletter(srcdrive), Psrcfileext,
        getdriveletter(tgtdrive), Ptgtfileext);

    currentDrive <- bdio_getdrive();
    currentDrive <- changeDriveIfNeeded(currentDrive, srcdrive, FALSE);
    result <- FALSE;
    nowritemask <- BDIO_FILE_ATTRIB_EXEC | BDIO_FILE_ATTRIB_SYSTEM |
        BDIO_FILE_ATTRIB_READ;

    fHandleIn <- bdio_fbinopenr(Psrcfileext, BDIO_FOPEN_MODE_SECTOR);
    if(fHandleIn < BDIO_FOPEN_FNAME_NOTFOUND)
    {
        Pfcatentry <- #(BDIO_VAR_FCAT_PLASTFOUND);
        fAttribsIn <- peek8(Pfcatentry + BDIO_FCAT_ENTRYOFF_ATTRIBS);
       
        currentDrive <- changeDriveIfNeeded(currentDrive, tgtdrive, FALSE);

        result <- bdio_fcreate(Ptgtfileext, fAttribsIn);
        if(!result)
        {
            fHandleOut <- bdio_fbinopenw(Ptgtfileext, BDIO_FOPEN_MODE_SECTOR);

            if(fHandleOut < BDIO_FOPEN_FNAME_NOTFOUND)
            {
                currentDrive <- changeDriveIfNeeded(currentDrive, srcdrive,
                    TRUE);
                sectorsread <- bdio_fbinread(fHandleIn, FILEBUFSECT_ADDR,
                    FILEBUFSECT_LEN);
                result <- 1;

                while(sectorsread && result)
                {
                    currentDrive <- changeDriveIfNeeded(currentDrive, tgtdrive,
                        TRUE);

                    result <- bdio_fbinwrite(fHandleOut, FILEBUFSECT_ADDR,
                        sectorsread);

                    if(result)
                    {
                        currentDrive <- changeDriveIfNeeded(currentDrive,
                            srcdrive, TRUE);
                        sectorsread <- bdio_fbinread(fHandleIn,
                            FILEBUFSECT_ADDR, FILEBUFSECT_LEN);
                    }
                    else
                    {
                        printf("error writing sectors%n");
                    }
                }

                currentDrive <- changeDriveIfNeeded(currentDrive, tgtdrive,
                    TRUE);
                result <- bdio_fclose(fHandleOut);
                if(result >= 0xe0)
                {
                    bdio_printexecres(result);
                }
                bdio_fsetattr(Psrcfileext, fAttribsIn & nowritemask);
                result <- FALSE;
            }
            else
            {
                bdio_printexecres(fHandleOut);
            }
        }
        else
        {
            bdio_printexecres(result);
        }

        currentDrive <- changeDriveIfNeeded(currentDrive, srcdrive, FALSE);
        bdio_fclose(fHandleIn);
    }
    else
    {
        bdio_printexecres(fHandleIn);
    }

    return result;
}

byte getoptions(word Poptions)
{
    byte result;
    byte option;

    result <- 0;
    option <- getswitch(Poptions, "QH");

    if(option = 1)
    {
        result <- FORMATMODE_QUICK;
    }

    if(option = 2)
    {
        result <- FORMATMODE_HELP;
    }

    return result;
}

byte checksourcedrive()
{
    byte result;
    byte fhandle;
    word bdosSignature;

    //0 means a system disc, anything else is an error code
    //1. it must be a bdos disc
    //meaning boot sector should have bdos signature

    result <- bdio_readsect(BDIO_DISC_BOOTSECT, FILEBUFSECT_ADDR);
    if(result = FDD_RESULT_OK)
    {
        bdosSignature <- #(FILEBUFSECT_ADDR + CHECK_BDOS_SIG_OFFSET);
        result <- CHECKERROR_BADBOOTSECTOR;
        if(bdosSignature = CHECK_BDOS_SIG_PATTERN)
        {
            //2. it must have BDOS.SYS present
            result <- CHECKERROR_NOBDOSSYS;

            fhandle <- bdio_fbinopenr("BDOS    SYS", BDIO_FOPEN_MODE_SECTOR);
            if(fhandle < BDIO_FOPEN_FNAME_NOTFOUND)
            {
                result <- FDD_RESULT_OK;
                bdio_fclose(fhandle);
            }
        }
    }
    else
    {
        result <- CHECKERROR_BOOTBINREADERROR;
    }

    return result;
}

byte formatcatmem(word Pfcatmembuf, byte fcatEntryNo)
{
    word Plast;
    byte fcatNo;
    fcatNo <- fcatEntryNo;
    Plast <- Pfcatmembuf + BDIO_SECTBUF_LEN;

    while(Pfcatmembuf < Plast)
    {
        poke8(Pfcatmembuf + BDIO_FCAT_ENTRYOFF_NUMBER, fcatNo);
        poke8(Pfcatmembuf + BDIO_FCAT_ENTRYOFF_SECTLEN, 0x00);

        fcatNo <- fcatNo + 1;
        Pfcatmembuf <- Pfcatmembuf + BDIO_FCAT_ENTRY_LENGTH;
    }

    return fcatNo;
}

byte newfcatentry(word Pent, byte no, word sector, byte len, word Pfile)
{
    poke8(Pent + BDIO_FCAT_ENTRYOFF_NUMBER, no);
    bdio_setstart(Pent, sector);
    poke8(Pent + BDIO_FCAT_ENTRYOFF_SECTLEN, len);
    poke8(Pent + BDIO_FCAT_ENTRYOFF_ATTRIBS, BDIO_FILE_ATTRIB_SYSTEM |
        BDIO_FILE_ATTRIB_READ);
    strncpy(Pfile, Pent + BDIO_FCAT_ENTRYOFF_FNAME,
        BDIO_FCAT_ENTRY_NAMELEN);
}

//bdoslen > 0 adds a BDOS.SYS entry that starts at the linear sector bdossector
byte createcatalog(word bdossector, byte bdoslen)
{
    word sector;
    byte result;
    byte fcatEntryNo;

    sector <- BDIO_DISC_FCATFIRSTSECT;
    fcatEntryNo <- 0;
    result <- FDD_RESULT_OK;
    puts("creating catalogue");

    while((sector <= BDIO_DISC_FCATLASTSECT) && (result = FDD_RESULT_OK))
    {
        result <- bdio_readsect(sector, FILEBUFSECT_ADDR);
        if(result = FDD_RESULT_OK)
        {
            fcatEntryNo <- formatcatmem(FILEBUFSECT_ADDR, fcatEntryNo);

            if(sector = BDIO_DISC_FCATFIRSTSECT)
            {
                newfcatentry(FILEBUFSECT_ADDR, 0x00, BDIO_DISC_BOOTSECT, 0x01,
                    "BOOT    BIN");
                newfcatentry(FILEBUFSECT_ADDR + BDIO_FCAT_ENTRY_LENGTH, 0x01,
                    BDIO_DISC_FCATFIRSTSECT, BDIO_DISC_FCATLASTSECT -
                    BDIO_DISC_FCATFIRSTSECT + 1, "DISC    CAT");
                if(bdoslen)
                {
                    newfcatentry(FILEBUFSECT_ADDR + 2 * BDIO_FCAT_ENTRY_LENGTH,
                        0x02, bdossector, bdoslen, "BDOS    SYS");
                }
            }

            result <- bdio_writesect(sector, FILEBUFSECT_ADDR);
        }

        if(result = FDD_RESULT_OK)
        {
            //a progress dot after the first sector and then every 8 sectors
            if((sector = BDIO_DISC_FCATFIRSTSECT) || ((sector & 0x07) = 0x07))
            {
                puts(".");
            }
            sector <- sector + 1;
        }
    }

    return result;
}

byte format(byte sourcedrive, byte targetdrive, byte options)
{
    byte currentDrive;
    byte result;
    byte fhandle;
    word bdossector;
    byte bdoslen;
    byte count;
    word Pfname;
    word Pfcatentry;

    currentDrive <- bdio_getdrive();
    result <- TRUE;

    if(options & FORMATMODE_QUICK)
    {
        currentDrive <- changeDriveIfNeeded(currentDrive, targetdrive, FALSE);
        result <- checksourcedrive();
        if(!result)
        {
            //remember where BDOS.SYS is, the new catalog must keep it
            fhandle <- bdio_fbinopenr("BDOS    SYS", BDIO_FOPEN_MODE_SECTOR);
            Pfcatentry <- #(BDIO_VAR_FCAT_PLASTFOUND);
            bdossector <- bdio_getstart(Pfcatentry);
            bdoslen <- peek8(Pfcatentry + BDIO_FCAT_ENTRYOFF_SECTLEN);
            bdio_fclose(fhandle);

            result <- createcatalog(bdossector, bdoslen);
        }
        else
        {
            printf("error: drive %s: is not a system disc%n",
                getdriveletter(targetdrive));
        }
        currentDrive <- changeDriveIfNeeded(currentDrive, sourcedrive, FALSE);
    }
    else
    {
        //normal wipe mode
        //sourcedrive must be a system disk
        currentDrive <- changeDriveIfNeeded(currentDrive, sourcedrive, FALSE);
        result <- checksourcedrive();
        if(!result)
        {
            //BDOS.SYS goes to the fixed sectors the boot loader reads, remember
            //its source place
            fhandle <- bdio_fbinopenr("BDOS    SYS", BDIO_FOPEN_MODE_SECTOR);
            Pfcatentry <- #(BDIO_VAR_FCAT_PLASTFOUND);
            bdossector <- bdio_getstart(Pfcatentry);
            bdoslen <- peek8(Pfcatentry + BDIO_FCAT_ENTRYOFF_SECTLEN);
            bdio_fclose(fhandle);

            //copy bootsector
            printf("copying bootsector...%n");

            result <- bdio_readsect(BDIO_DISC_BOOTSECT,
                FILEBUFSECT_ADDR);
            currentDrive <- changeDriveIfNeeded(currentDrive, targetdrive,
                TRUE);

            if(result = FDD_RESULT_OK)
            {
                result <- bdio_writesect(BDIO_DISC_BOOTSECT,
                    FILEBUFSECT_ADDR);
            }

            //we need to create empty DISC.CAT
            if(result = FDD_RESULT_OK)
            {
                result <- createcatalog(BDIO_DISC_BDOSFIRSTSECT, bdoslen);
            }
            currentDrive <- changeDriveIfNeeded(currentDrive, sourcedrive,
                FALSE);

            if(result = FDD_RESULT_OK)
            {
                //now that we have the catalog we can start copying files
                count <- 0;
                printf("%ncopying BDOS.SYS%n");
                while((count < bdoslen) && (result = FDD_RESULT_OK))
                {
                    result <- bdio_readsect(bdossector + count,
                        FILEBUFSECT_ADDR);
                    if(result = FDD_RESULT_OK)
                    {
                        currentDrive <- changeDriveIfNeeded(currentDrive,
                            targetdrive, TRUE);
                        result <- bdio_writesect(BDIO_DISC_BDOSFIRSTSECT +
                            count, FILEBUFSECT_ADDR);
                        currentDrive <- changeDriveIfNeeded(currentDrive,
                            sourcedrive, TRUE);
                    }
                    count <- count + 1;
                }
                if(!result)
                {
                    Pfname <- "LS      PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
                if(!result)
                {
                    Pfname <- "CP      PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
                if(!result)
                {
                    Pfname <- "FORMAT  PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
                if(!result)
                {
                    Pfname <- "RM      PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
                if(!result)
                {
                    Pfname <- "CHA     PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
                if(!result)
                {
                    Pfname <- "CAT     PRG";
                    result <- copy(sourcedrive, Pfname, targetdrive, Pfname);
                }
            }
        }
        else
        {
            printf("error: drive %s: is not a system disc%n",
                getdriveletter(sourcedrive));
        }
    }

    return result;
}

byte printformatusage()
{
    printusage("format disc",
        "d: drive",
        "-q quick");
}

byte main()
{
    word Pargs;
    word result;
    word Poptions;
    byte sourcedrv;
    byte targetdrv;
    byte options;
    byte answer;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    poke8(Pargs - 1, NULLCHAR);

    Poptions <- Pargs;
    options <- getoptions(Poptions);

    if(options = FORMATMODE_HELP)
    {
        printformatusage();
        return 0;
    }

    if(options & FORMATMODE_QUICK)
    {
        Pargs <- strnextword(Pargs);
    }

    //the drive must be given explicitly as A: or B:
    result <- getdrive(Pargs);
    if(!(result & DRIVEPRESENT))
    {
        printformatusage();
        return 0;
    }

    targetdrv <- result & 0xff;
    if(targetdrv = bdio_getdrive())
    {
        putsnl("error: cannot format the current drive");
        return 0;
    }

    if(options & FORMATMODE_QUICK)
    {
        printf("quick format drive %s: (y/n)? ", getdriveletter(targetdrv));
    }
    else
    {
        printf("format drive %s: (y/n)? ", getdriveletter(targetdrv));
    }
    readsn(FILEBUFSECT_ADDR, 2);
    answer <- peek8(FILEBUFSECT_ADDR);
    if((answer != 'y') && (answer != 'Y'))
    {
        putsnl("format cancelled");
        return 0;
    }

    sourcedrv <- BDIO_DRIVEB - targetdrv;

    printf("formatting disc %s...%n", getdriveletter(targetdrv));
    result <- format(sourcedrv, targetdrv, options);
    if(result > 0)
    {
        printf("format error: %x", result);
    }
    putnl();
}