#include basm2.h

#code 0x6000
#heap 0xe000

#include std.b
#include bdosh.b
#include strings.b
#include bdostools.b
#include bdosargs.b
#include bofw.b
#include basmi.b

byte basm2_usage()
{
    printusage("basm2: assemble NAME.BAI to NAME.O (pass 2)",
        "usage: basm2 [d:]name",
        "run basm [d:]name first");
}

byte basm2_stmt(word Pbai)
{
    //one statement record: the encoder goes here (issue 119, T3)
    return BASM2_OK;
}

byte basm2_pass(byte drive)
{
    //returns BASM2_OK, or BASM2_ERR after an error that was printed
    byte kind;
    byte status;
    byte done;

    if(basmi_ropen(BASM2_BAI, drive, BASM2_NAME) != BAI_OK)
    {
        return BASM2_ERR;
    }

    basmi_delete(drive, BASM2_OUT);
    status <- bofw_open(BASM2_BOFW, drive, BASM2_OUT, BASM2_MOD);
    done <- 0;
    while((done = 0) && (status = BASM2_OK))
    {
        kind <- basmi_rnext(BASM2_BAI);
        if(kind = 0)
        {
            status <- BASM2_ERR;
        }
        if(kind = BAI_K_FILE)
        {
            basmi_rbytes(BASM2_BAI, BASM2_FILE, 11);
        }
        if(kind = BAI_K_NEED)
        {
            basmi_rstr(BASM2_BAI, BASM2_TMP);
            status <- bofw_need(BASM2_BOFW, BASM2_TMP);
        }
        if(kind = BAI_K_STMT)
        {
            status <- basm2_stmt(BASM2_BAI);
        }
        if(kind = BAI_K_END)
        {
            done <- 1;
        }
    }

    basmi_close(BASM2_BAI);
    if(status = BASM2_OK)
    {
        status <- bofw_end(BASM2_BOFW);
    }
    else
    {
        bofw_end(BASM2_BOFW);
    }

    if(status = BASM2_OK)
    {
        basmi_delete(drive, BASM2_NAME);
    }
    else
    {
        basmi_delete(drive, BASM2_OUT);
    }
    return status;
}

byte main()
{
    word Pargs;
    byte drive;
    byte i;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        basm2_usage();
        return 0;
    }

    drive <- argfile(Pargs, BASM2_NAME);
    memcpy("BAI", BASM2_NAME + 8, 3);
    memcpy(BASM2_NAME, BASM2_OUT, 11);
    memcpy("O  ", BASM2_OUT + 8, 3);
    poke8(BASM2_NAME + 11, NULLCHAR);
    poke8(BASM2_OUT + 11, NULLCHAR);

    i <- 8;
    memcpy(BASM2_NAME, BASM2_MOD, 8);
    while((i > 0) && (peek8(BASM2_MOD + i - 1) = ' '))
    {
        i <- i - 1;
    }
    poke8(BASM2_MOD + i, NULLCHAR);

    basm2_pass(drive);
}
