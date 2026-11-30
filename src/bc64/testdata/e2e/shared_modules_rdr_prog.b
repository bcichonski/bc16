#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include rdr.b

#define CTX 0xb000

// Reads one file through RDR and prints every line as NAME.EXT:<line>:<text>.
// A line that starts with '@' is an include: "@A:NAME    EXT" (drive, then the 11-character catalog name).
byte scan(byte drive, word Pname)
{
    byte entry;
    byte result;
    byte running;
    byte target;
    word Ptext;

    puts("== ");
    rdr_putname(Pname);
    putnl();

    entry <- bdio_getdrive();
    result <- rdr_open(CTX, drive, Pname);
    running <- 0;
    if(result = RDR_OK)
    {
        running <- 1;
    }

    while(running)
    {
        result <- rdr_next(CTX);
        if(result = RDR_OK)
        {
            Ptext <- rdr_text(CTX);
            rdr_putname(rdr_catname(CTX));
            putc(':');
            putdecw(rdr_lineno(CTX));
            putc(':');
            putsnl(Ptext);

            if(peek8(Ptext) = '@')
            {
                target <- peek8(Ptext + 1) - 'A';
                result <- rdr_push(CTX, target, Ptext + 3);
                if(result = RDR_NOTFOUND)
                {
                    rdr_notfound(CTX, Ptext + 3);
                    running <- 0;
                }
                if(result = RDR_ERR)
                {
                    running <- 0;
                }
            }
        }
        else
        {
            running <- 0;
            if(result = RDR_EOF)
            {
                putsnl("-- eof");
            }
        }
    }

    rdr_close(CTX);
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
    scan(BDIO_DRIVEA, "TEXTED  TXT");
    scan(BDIO_DRIVEA, "SKIPREC TXT");
    scan(BDIO_DRIVEA, "PLAINLF TXT");
    scan(BDIO_DRIVEA, "PLAINCR TXT");
    scan(BDIO_DRIVEA, "PLAIN13 TXT");
    scan(BDIO_DRIVEA, "PLAINCRLTXT");
    scan(BDIO_DRIVEA, "PADDED  TXT");
    scan(BDIO_DRIVEA, "EMPTY   TXT");
    scan(BDIO_DRIVEB, "MAINB   TXT");
    scan(BDIO_DRIVEA, "DEEP1   TXT");
    scan(BDIO_DRIVEA, "MISS    TXT");
    scan(BDIO_DRIVEA, "NOMAIN  TXT");
    scan(BDIO_DRIVEA, "LONGPL  TXT");
    scan(BDIO_DRIVEA, "LONGTX  TXT");
    putsnl("done");
}
