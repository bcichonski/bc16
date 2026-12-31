#include bdioh.h
#include std.h
#include stdio.b
#link std

word bdio_getstart(word Pentry)
{
    //returns the linear start sector of the catalog entry at Pentry
    return (peek8(Pentry + BDIO_FCAT_ENTRYOFF_STARTTRACK) << FDD_SECTSHIFT) +
        peek8(Pentry + BDIO_FCAT_ENTRYOFF_STARTSECTOR);
}

byte bdio_setstart(word Pentry, word sector)
{
    //stores the linear start sector in the catalog entry at Pentry
    poke8(Pentry + BDIO_FCAT_ENTRYOFF_STARTTRACK, sector >> FDD_SECTSHIFT);
    poke8(Pentry + BDIO_FCAT_ENTRYOFF_STARTSECTOR, sector & FDD_SECTMASK);
}

byte bdio_printexecres(byte execres)
{
    word errorMessage;
    errorMessage <- "unknown error";

    if(execres = BDIO_FOPEN_FDD_NOT_READY)
    {
        errorMessage <- "fdd not ready";
    }
    if(execres = BDIO_FOPEN_ATTR_NOREAD)
    {
        errorMessage <- "reading not allowed";
    }
    if(execres = BDIO_FOPEN_FNAME_NOTFOUND)
    {
        errorMessage <- "file not found";
    }
    if(execres = BDIO_FEXEC_ATTR_NOEXEC)
    {
        errorMessage <- "execution not allowed";
    }
    if(execres = BDIO_FEXEC_FDESCFCAT_ERR)
    {
        errorMessage <- "cat and file handle mismatch";
    }
    if(execres = BDIO_FEXEC_OUTOFMEM)
    {
        errorMessage <- "not enough user memory";
    }
    if(execres = BDIO_FEXEC_SECTFAIL)
    {
        errorMessage <- "not all sectors loaded";
    }
    if(execres = BDIO_FEXEC_NOTBC128)
    {
        errorMessage <- "not a bc128 program";
    }
    if(execres = BDIO_FCLOSE_FCAT_SAVEERR)
    {
        errorMessage <- "cat save error";
    }
    if(execres = BDIO_FILE_DISC_FULL)
    {
        errorMessage <- "disc full";
    }
    if(execres = BDIO_FILE_WRITEERR)
    {
        errorMessage <- "write error";
    }

    printf("error: %x %s%n", execres, errorMessage);
}