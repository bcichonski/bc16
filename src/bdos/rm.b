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

#define INFILEBDIONAME_ADDR 0xf7f0
#define MODE_HELP 0x10
#define MODE_FORCE 0x20

byte remove(byte sourcedrive, word Psourcefileext, byte options)
{
    byte currentDrive;
    byte activeDrive;
    byte fAttribsIn;
    byte fHandleIn;
    byte result;
    word Pfcatentry;

    activeDrive <- bdio_getdrive();
    currentDrive <- changeDriveIfNeeded(activeDrive, sourcedrive, FALSE);

    fHandleIn <- bdio_fbinopenr(Psourcefileext, BDIO_FOPEN_MODE_SECTOR);
    if(fHandleIn < BDIO_FOPEN_FNAME_NOTFOUND)
    {
        Pfcatentry <- #(BDIO_VAR_FCAT_PLASTFOUND);
        fAttribsIn <- peek8(Pfcatentry + BDIO_FCAT_ENTRYOFF_ATTRIBS);
        bdio_fclose(fHandleIn);

        if((options != MODE_FORCE) && (fAttribsIn & BDIO_FILE_ATTRIB_SYSTEM))
        {
            putsnl("error: cannot remove system file");
        }
        else
        {
            result <- bdio_fdelete(Psourcefileext);
            if(result != FDD_RESULT_OK)
            {
                printf("error: %x%n", result);
            }
        }
    }
    else
    {
        bdio_printexecres(fHandleIn);
    }

    poke8(BDIO_VAR_ACTIVEDRV, 0xff);//force cat refresh
    bdio_setdrive(activeDrive, FALSE);
}

byte getoptions(word Poptions)
{
    byte result;
    byte option;

    result <- 0;
    option <- getswitch(Poptions, "FH");

    if(option = 1)
    {
        result <- MODE_FORCE;
    }

    if(option = 2)
    {
        result <- MODE_HELP;
    }

    return result;
}

byte main()
{
    word Pargs;
    word result;
    byte sourcedrv;
    byte len;
    byte options;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    options <- getoptions(Pargs);

    if(options & MODE_HELP)
    {
        printusage("remove file",
            "[-f] force",
            "[d:]srcfname.ext");
    }
    else
    {
        if(options)
        {
            Pargs <- Pargs + 3;
        }

        result <- argfile(Pargs, INFILEBDIONAME_ADDR);
        sourcedrv <- result;

        remove(sourcedrv, INFILEBDIONAME_ADDR, options);
    }
}