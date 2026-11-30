#include basm.h

#code 0x6000
#heap 0xe000

#include std.b
#include bdosh.b
#include strings.b
#include bdostools.b
#include bdosargs.b
#include rdr.b
#include pre.b
#include basmi.b

byte basm_usage()
{
    printusage("basm: assemble NAME.BAS to NAME.BAI (pass 1)",
        "usage: basm [d:]name",
        "then run: basm2 [d:]name");
}

byte basm_sync(word Ppre)
{
    //a FILE record when the line comes from another file than the last record did
    word Pname;

    Pname <- rdr_catname(Ppre);
    if(strncmp(Pname, BASM_FILE, 11) != STRCMP_EQ)
    {
        memcpy(Pname, BASM_FILE, 11);
        return basmi_wfile(BASM_BAI, BASM_FILE);
    }
    return BAI_OK;
}

byte basm_line(word Ppre)
{
    //one expanded source line: the parser of the statements goes here (issue 119, T2)
    return BASM_OK;
}

byte basm_unsupported(word Ppre, word Ptext)
{
    rdr_error(Ppre, Ptext);
    return BASM_ERR;
}

byte basm_pass(byte drive)
{
    //returns BASM_OK, or BASM_ERR after an error that was printed
    byte result;
    byte status;
    word Pname;

    if(pre_open(BASM_PRE, BASM_TABLE, BASM_TABLELEN, drive, BASM_NAME) != PRE_OK)
    {
        return BASM_ERR;
    }
    if(basmi_wopen(BASM_BAI, drive, BASM_OUT) != BAI_OK)
    {
        pre_close(BASM_PRE);
        return BASM_ERR;
    }
    memcpy(BASM_NAME, BASM_FILE, 11);

    status <- basmi_wfile(BASM_BAI, BASM_FILE);
    result <- PRE_LINE;
    while((result != PRE_EOF) && (status = BASM_OK))
    {
        result <- pre_next(BASM_PRE);
        if(result = PRE_ERR)
        {
            status <- BASM_ERR;
        }
        else
        {
            if(result = PRE_LINE)
            {
                status <- basm_sync(BASM_PRE);
                if(status = BAI_OK)
                {
                    status <- basm_line(BASM_PRE);
                }
            }
            if(result = PRE_EV_LINK)
            {
                Pname <- pre_text(BASM_PRE);
                upstring(Pname);
                status <- basm_sync(BASM_PRE);
                if(status = BAI_OK)
                {
                    status <- basmi_wneed(BASM_BAI, Pname);
                }
            }
            if(result >= PRE_EV_CODE)
            {
                status <- basm_unsupported(BASM_PRE, "#code, #heap and #codelimit are not supported");
            }
        }
    }

    pre_close(BASM_PRE);
    if(status = BASM_OK)
    {
        status <- basmi_wfinish(BASM_BAI);
    }
    else
    {
        basmi_close(BASM_BAI);
    }
    if(status != BASM_OK)
    {
        basmi_delete(drive, BASM_OUT);
    }
    return status;
}

byte main()
{
    word Pargs;
    byte drive;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        basm_usage();
        return 0;
    }

    drive <- argfile(Pargs, BASM_NAME);
    memcpy("BAS", BASM_NAME + 8, 3);
    memcpy(BASM_NAME, BASM_OUT, 11);
    memcpy("BAI", BASM_OUT + 8, 3);
    poke8(BASM_NAME + 11, NULLCHAR);
    poke8(BASM_OUT + 11, NULLCHAR);

    basm_pass(drive);
}
