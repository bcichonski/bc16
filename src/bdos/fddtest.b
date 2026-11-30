#code 0x6000
#heap 0xf000
#link fddtesta

#include std.b
#include stdio.b
#include strings.b

byte getFddPing()

byte testFddPing()
{
    putnl();
    byte ret;
    ret <- getFddPing();
    puts("fdd ping: ");
    putb(ret);
    puts(" --> ");
    if(ret = 0x11)
    {
        puts("ok");
    }
    else
    {
        puts("fail");
    }
    putnl();
}



byte main()
{
    puts("fdd test 1.0");
    testFddPing();
    puts("done");
}