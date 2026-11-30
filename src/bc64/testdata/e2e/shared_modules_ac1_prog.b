#code 0x6000
#heap 0xe100

#include std.b
#include bdosh.b
#include rdr.b
#include pre.b
#include bofw.b

#define PCTX 0xd000
#define TABLE 0xd400
#define BCTX 0xd800
#define FIXES 0xe000

byte putwhere(word Pctx)
{
    rdr_putname(rdr_catname(Pctx));
    putc(':');
    putdecw(rdr_lineno(Pctx));
    putc(':');
}

// A line becomes one code unit: its text bytes, an f1 fix at offset 0 and an f8 fix at offset 2 (target: the
// line number). The test replays the same records with bof.BofWriter (keep the two in step).
byte lineunit(word Ptext, word lineno)
{
    word len;

    len <- pre_len(Ptext);
    poke8(FIXES, BOFW_F_ABS16);
    poke8(FIXES + 1, 0);
    poke16(FIXES + 2, 0);
    poke8(FIXES + 4, BOFW_F_HI8);
    poke8(FIXES + 5, 2);
    poke16(FIXES + 6, lineno);
    return bofw_code(BCTX, Ptext, len, FIXES, 2);
}

byte main()
{
    byte result;
    byte running;
    word lineno;

    bofw_open(BCTX, BDIO_DRIVEB, "TEST    O  ", "ac1");
    bofw_extrn(BCTX, "ext1");
    bofw_sectstat(BCTX, "data");
    bofw_globl(BCTX, "main");
    bofw_label(BCTX, 1);

    running <- 0;
    if(pre_open(PCTX, TABLE, 0x0400, BDIO_DRIVEB, "MAIN    TXT") = PRE_OK)
    {
        running <- 1;
    }
    while(running)
    {
        result <- pre_next(PCTX);
        lineno <- rdr_lineno(PCTX);
        if(result = PRE_LINE)
        {
            putwhere(PCTX);
            putsnl(pre_text(PCTX));
            lineunit(pre_text(PCTX), lineno);
        }
        else
        {
            if(result = PRE_EV_LINK)
            {
                putwhere(PCTX);
                puts("link ");
                putsnl(pre_text(PCTX));
                bofw_need(BCTX, pre_text(PCTX));
            }
            else
            {
                if((result >= PRE_EV_CODE) && (result <= PRE_EV_CODELIMIT))
                {
                    putwhere(PCTX);
                    puts("addr ");
                    putdecw(result - PRE_EV_CODE);
                    puts(" ");
                    putwnl(pre_value(PCTX));
                    bofw_addr(BCTX, result - PRE_EV_CODE, pre_value(PCTX));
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
    pre_close(PCTX);
    bofw_end(BCTX);
    if(rdr_depth(PCTX) != 0)
    {
        putsnl("depth bad");
    }
    putsnl("done");
}
