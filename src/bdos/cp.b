#code 0x6000
#heap 0xf000

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h
#link stdio

#define FILEBUFSECT_ADDR 0xa000
#define FILEBUFSECT_LEN 0x40
#define INFILEBDIONAME_ADDR 0xf0f0
#define OUTFILEBDIONAME_ADDR 0xf0e0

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

        result <- bdio_fcreate(Ptgtfileext, fAttribsIn);
        if(!result)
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
                if(result = BDIO_FILE_DISC_FULL)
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

    //leave the shell on the drive that was active on entry, on every path
    bdio_setdrive(activeDrive, FALSE);
}

byte main()
{
    word Pargs;
    word result;
    word PtgtArgs;
    byte sourcedrv;
    byte targetdrv;
    byte len;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);

    //help only for a word that is exactly -H (end of line right after it)
    if((getswitch(Pargs, "H") = 1) && (peek8(Pargs + 2) = NULLCHAR))
    {
        printusage("copy file",
            "[d:]srcfname.ext",
            "[d:]dstfname.ext");
    }
    else
    {
        //take the target before argfile terminates the source word;
        //terminating before it keeps the old result for a missing target
        PtgtArgs <- strnextword(Pargs);
        poke8(PtgtArgs - 1, NULLCHAR);

        result <- argfile(Pargs, INFILEBDIONAME_ADDR);
        sourcedrv <- result;

        result <- argfile(PtgtArgs, OUTFILEBDIONAME_ADDR);
        targetdrv <- result;

        copy(sourcedrv, INFILEBDIONAME_ADDR, targetdrv, OUTFILEBDIONAME_ADDR);
    }

    putnl();
}