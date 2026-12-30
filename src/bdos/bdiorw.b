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

byte bdio_chain(word Pcmdline)
{
    // Replace the pending line even when this one is empty or too long.
    byte len;
    poke8(BDIO_CHAINADDR, NULLCHAR);
    len <- strnlen8(Pcmdline, BDIO_CMDPROMPTLEN);
    if(len = BDIO_CMDPROMPTLEN)
    {
        return 0;
    }
    memcpy(Pcmdline, BDIO_CHAINADDR, len + 1);
    return len;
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
    else
    if(regA = BDIO_CHAIN)
    {
        result <- bdio_chain(regCSCI);
    }

    return result;
}
