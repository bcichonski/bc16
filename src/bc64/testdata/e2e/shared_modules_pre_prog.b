#code 0x6000
#heap 0xbf00

#include std.b
#include bdosh.b
#include rdr.b
#include pre.b

#define CTX 0xc000
#define TABLE 0xc400

byte putwhere(word Pctx)
{
    rdr_putname(rdr_catname(Pctx));
    putc(':');
    putdecw(rdr_lineno(Pctx));
    putc(':');
}

// Runs one main file through PRE (define table of capacity bytes) and prints every expanded line as
// NAME.EXT:<line>:<text> and every event as NAME.EXT:<line>:link <name> or NAME.EXT:<line>:addr <kind> <value>.
byte scan(byte drive, word Pname, word capacity)
{
    byte entry;
    byte result;
    byte running;

    puts("== ");
    rdr_putname(Pname);
    putnl();

    entry <- bdio_getdrive();
    result <- pre_open(CTX, TABLE, capacity, drive, Pname);
    running <- 0;
    if(result = PRE_OK)
    {
        running <- 1;
    }

    while(running)
    {
        result <- pre_next(CTX);
        if(result = PRE_LINE)
        {
            putwhere(CTX);
            putsnl(pre_text(CTX));
        }
        else
        {
            if(result = PRE_EV_LINK)
            {
                putwhere(CTX);
                puts("link ");
                putsnl(pre_text(CTX));
            }
            else
            {
                if((result >= PRE_EV_CODE) && (result <= PRE_EV_CODELIMIT))
                {
                    putwhere(CTX);
                    puts("addr ");
                    putdecw(result - PRE_EV_CODE);
                    putc(' ');
                    putwnl(pre_value(CTX));
                }
                else
                {
                    running <- 0;
                    if(result = PRE_EOF)
                    {
                        putsnl("-- eof");
                    }
                    else
                    {
                        putsnl("-- stop");
                    }
                }
            }
        }
    }

    pre_close(CTX);
    if(rdr_depth(CTX) != 0)
    {
        putsnl("depth bad");
    }
    if(bdio_getdrive() != entry)
    {
        putsnl("drive changed");
    }
}

byte main()
{
    scan(BDIO_DRIVEB, "PMAIN   TXT", 0x0400);
    scan(BDIO_DRIVEA, "PRULES  TXT", 0x0400);
    scan(BDIO_DRIVEA, "PTABLE  TXT", 148);
    scan(BDIO_DRIVEA, "PLONG   TXT", 0x0400);
    scan(BDIO_DRIVEA, "EDEF1   TXT", 0x0400);
    scan(BDIO_DRIVEA, "EDEF2   TXT", 0x0400);
    scan(BDIO_DRIVEA, "EDEF3   TXT", 0x0400);
    scan(BDIO_DRIVEA, "EDEF4   TXT", 0x0400);
    scan(BDIO_DRIVEA, "ELINK1  TXT", 0x0400);
    scan(BDIO_DRIVEA, "ELINK2  TXT", 0x0400);
    scan(BDIO_DRIVEA, "ELINK3  TXT", 0x0400);
    scan(BDIO_DRIVEA, "EADDR1  TXT", 0x0400);
    scan(BDIO_DRIVEA, "EADDR2  TXT", 0x0400);
    scan(BDIO_DRIVEA, "EADDR3  TXT", 0x0400);
    scan(BDIO_DRIVEA, "EINC1   TXT", 0x0400);
    scan(BDIO_DRIVEB, "EINC2   TXT", 0x0400);
    scan(BDIO_DRIVEA, "EINC3   TXT", 0x0400);
    putsnl("done");
}
