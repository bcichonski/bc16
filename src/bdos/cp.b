#code 0x4000
#heap 0xd000

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h
#link stdio

#define FILEBUFSECT_ADDR 0x8000
#define FILEBUFSECT_LEN 0x40
#define INFILEBDIONAME_ADDR 0xd0f0
#define OUTFILEBDIONAME_ADDR 0xd0e0

byte createtarget(word Pname, byte attribs)
{
    byte result;

    // A blank disc has no catalog. Check it as ls does, before fcreate
    // can write to it. The target need not be a bootable system disc.
    result <- bdio_fbinopenr("DISC    CAT", BDIO_FOPEN_MODE_SECTOR);
    if(result = BDIO_FOPEN_FNAME_NOTFOUND)
    {
        putsnl("error: target disc is not formatted");
        return FALSE;
    }
    if(result >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        bdio_printexecres(result);
        return FALSE;
    }
    bdio_fclose(result);

    result <- bdio_fcreate(Pname, attribs);
    if(result = BDIO_FCREATE_FNAME_FOUND)
    {
        printf("error: %x file already exists%n", result);
        return FALSE;
    }
    if(result != BDIO_FCREATE_OK)
    {
        bdio_printexecres(result);
        return FALSE;
    }
    return TRUE;
}

byte copy(byte srcdrive, word Psrcfileext, byte tgtdrive, word Ptgtfileext)
{
    byte currentDrive;
    byte activeDrive;
    byte fHandleIn;
    byte fHandleOut;
    byte sectorsread;
    byte fAttribsIn;
    byte result;
    word Pfcatentry;
    byte nowritemask;

    nowritemask <- BDIO_FILE_ATTRIB_EXEC | BDIO_FILE_ATTRIB_SYSTEM |
        BDIO_FILE_ATTRIB_READ;
    currentDrive <- bdio_getdrive();
    activeDrive <- currentDrive;
    currentDrive <- changeDriveIfNeeded(currentDrive, srcdrive, FALSE);

    fHandleIn <- bdio_fbinopenr(Psrcfileext, BDIO_FOPEN_MODE_SECTOR);
    if(fHandleIn < BDIO_FOPEN_FNAME_NOTFOUND)
    {
        Pfcatentry <- #(BDIO_VAR_FCAT_PLASTFOUND);
        fAttribsIn <- peek8(Pfcatentry + BDIO_FCAT_ENTRYOFF_ATTRIBS);
       
        currentDrive <- changeDriveIfNeeded(currentDrive, tgtdrive, FALSE);

        if(createtarget(Ptgtfileext, fAttribsIn))
        {
            fHandleOut <- bdio_fbinopenw(Ptgtfileext,
                BDIO_FOPEN_MODE_SECTOR);

            if(fHandleOut < BDIO_FOPEN_FNAME_NOTFOUND)
            {
                currentDrive <- changeDriveIfNeeded(currentDrive,
                    srcdrive, TRUE);
                sectorsread <- bdio_fbinread(fHandleIn, FILEBUFSECT_ADDR,
                    FILEBUFSECT_LEN);
                result <- 1;

                while(sectorsread && result)
                {
                    currentDrive <- changeDriveIfNeeded(currentDrive,
                        tgtdrive, TRUE);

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

                currentDrive <- changeDriveIfNeeded(currentDrive,
                    tgtdrive, TRUE);
                result <- bdio_fclose(fHandleOut);
                if(result >= 0xe0)
                {
                    bdio_printexecres(result);
                }

                fAttribsIn <- fAttribsIn & nowritemask;
                bdio_fsetattr(Ptgtfileext, fAttribsIn);
            }
            else
            {
                bdio_printexecres(fHandleOut);
            }
        }
        currentDrive <- changeDriveIfNeeded(currentDrive, srcdrive, FALSE);
        bdio_fclose(fHandleIn);
    }
    else
    {
        bdio_printexecres(fHandleIn);
    }

    //leave the shell on the drive that was active on entry, on every path
    bdio_setdrive(activeDrive, FALSE);
}

byte main()
{
    word Pargs;
    word result;
    word PtgtArgs;
    word PtgtName;
    byte sourcedrv;
    byte targetdrv;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);

    //help only for a word that is exactly -H (end of line right after it)
    if((getswitch(Pargs, "H") = 1) && (peek8(Pargs + 2) = NULLCHAR))
    {
        printusage("copy file",
            "[d:]srcfname.ext",
            "[d:]dstfname.ext or d: to keep the name");
    }
    else
    {
        // Take the target before argfile terminates the source word.
        PtgtArgs <- strnextword(Pargs);
        if(peek8(PtgtArgs) = NULLCHAR)
        {
            bdio_printexecres(BDIO_FOPEN_FNAME_NOTFOUND);
            putnl();
            return 0;
        }

        sourcedrv <- argfile(Pargs, INFILEBDIONAME_ADDR);
        PtgtName <- OUTFILEBDIONAME_ADDR;
        result <- argfile(PtgtArgs, PtgtName);
        targetdrv <- result;
        if(result & DRIVEPRESENT)
        {
            if(peek8(PtgtArgs + 2) = NULLCHAR)
            {
                PtgtName <- INFILEBDIONAME_ADDR;
            }
        }
        if((peek8(INFILEBDIONAME_ADDR) = ' ') || (peek8(PtgtName) = ' '))
        {
            putsnl("error: missing file name");
        }
        else
        {
            copy(sourcedrv, INFILEBDIONAME_ADDR, targetdrv, PtgtName);
        }
    }

    putnl();
}
