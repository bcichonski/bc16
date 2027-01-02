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

byte bdio_iosec(byte fddcmd, word sector, word Pmembuf)
{
    //low level function to configure dma and read or write a linear sector
    //the only place that makes a track and a sector for the drive
    //returns fdd state

    byte result;
    byte track;
    result <- bdio_configure(Pmembuf);

    if (result = FDD_RESULT_OK)
    {
        //past the disc end: a track no geometry has, so the drive refuses it
        //(the track byte alone would wrap to a valid track)
        track <- 0xff;
        if (sector < BDIO_DISC_SECTORS)
        {
            track <- sector >> FDD_SECTSHIFT;
        }

        bdio_fddout(fddcmd);
        bdio_fddout(track);
        bdio_fddout(sector & FDD_SECTMASK);

        result <- bdio_checkstate();
    }

    return result;
}

byte bdio_getdrive()
{
    byte drv;
    // returns active drive as os remembers
    drv <- peek8(BDIO_VAR_ACTIVEDRV);

    return drv;
}

#include bdiocat.b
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

#include bdiofile.b
#include bdiorw.b
