#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include bofw.b

#define CTX 0xb000
#define DATA 0xb800
#define FIXES 0xba00

// Writes OUT.O with every record kind and every flush rule, then two error files.
// The test replays the same calls with bof.BofWriter (keep the two in step).

byte fix(word slot, byte kind, byte offset, word target)
{
    word Pfix;

    Pfix <- FIXES + (slot << 2);
    poke8(Pfix, kind);
    poke8(Pfix + 1, offset);
    poke16(Pfix + 2, target);
}

// unit of len bytes: byte i is (seed + i * 7) & 0xff
byte unit(word len, byte seed, word nfix)
{
    word i;

    i <- 0;
    while(i < len)
    {
        poke8(DATA + i, (seed + (i * 7)) & 0xff);
        i <- i + 1;
    }
    return bofw_code(CTX, DATA, len, FIXES, nfix);
}

byte small(byte seed)
{
    unit(10, seed, 0);
}

byte writeout()
{
    word i;
    word off;
    word k;
    byte r;

    bofw_open(CTX, BDIO_DRIVEA, "OUT     O  ", "demo");
    k <- bofw_extrn(CTX, "alpha");
    puts("k=");
    putdecw(k);
    k <- bofw_extrn(CTX, "beta");
    puts(" ");
    putdecw(k);
    putnl();
    bofw_need(CTX, "runtime");
    bofw_addr(CTX, BOFW_ADDR_CODE, 0x6000);
    bofw_addr(CTX, BOFW_ADDR_HEAP, 0xa000);
    bofw_addr(CTX, BOFW_ADDR_CODELIMIT, 0x5d00);
    bofw_sectabs(CTX, 0x6000, "text");
    bofw_sectstat(CTX, "data");
    bofw_globl(CTX, "main");
    bofw_abs(CTX, 0x1234, "CONST");
    bofw_label(CTX, 1);

    // unit A and B share a record, unit C does not fit and flushes it
    fix(0, BOFW_F_HI8, 5, 0x1234);
    fix(1, BOFW_F_ABS16, 20, 0);
    fix(2, BOFW_F_REL15, 30, 0);
    fix(3, BOFW_F_LO8, 7, 0x00ab);
    fix(4, BOFW_F_HILO, 50, 0xbeef);
    fix(5, BOFW_F_REL7, 90, 0x0102);
    fix(6, BOFW_F_HI8, 2, 0x0001);
    unit(100, 1, 7);
    fix(0, BOFW_F_HI8, 3, 9);
    fix(1, BOFW_F_HI8, 1, 0x8001);
    fix(2, BOFW_F_ABS16, 0, 0);
    fix(3, BOFW_F_HI8, 3, 5);
    unit(100, 2, 4);
    fix(0, BOFW_F_ABS16, 0, 0);
    fix(1, BOFW_F_ABS16, 58, 0);
    unit(60, 3, 2);
    // a non-CODE record after code
    bofw_label(CTX, 2);

    // 55 + 200 bytes reach exactly 255; 104 fixes, 100 of them f8 (two records: 85 + 15), the first three
    // offsets out of order and an f2 that has to move before all of them
    unit(55, 5, 0);
    fix(0, BOFW_F_HI8, 2, 7);
    fix(1, BOFW_F_HI8, 1, 4);
    fix(2, BOFW_F_HI8, 0, 1);
    i <- 3;
    while(i < 100)
    {
        fix(i, BOFW_F_HI8, i, (i * 3) + 1);
        i <- i + 1;
    }
    fix(100, BOFW_F_HILO, 150, 0x0a0b);
    fix(101, BOFW_F_LO8, 199, 7);
    fix(102, BOFW_F_REL7, 10, 5);
    fix(103, BOFW_F_REL15, 100, 0);
    unit(200, 6, 104);

    // 255 bytes again (the full record is flushed first) with unsorted f1 offsets
    i <- 0;
    while(i < 20)
    {
        off <- i * 37;
        while(off >= 250)
        {
            off <- off - 250;
        }
        fix(i, BOFW_F_ABS16, off, 0);
        i <- i + 1;
    }
    unit(255, 7, 20);

    // one more byte does not fit; an empty unit does nothing
    fix(0, BOFW_F_HILO, 1, 0x4242);
    unit(4, 8, 1);
    unit(0, 0, 0);

    k <- bofw_extrn(CTX, "gamma");
    puts("k=");
    putdecw(k);
    putnl();
    small(9);
    bofw_need(CTX, "late");
    small(10);
    bofw_addr(CTX, BOFW_ADDR_HEAP, 0x1111);
    small(11);
    bofw_sectstat(CTX, "bss");
    small(12);
    bofw_sectabs(CTX, 0x7000, "late");
    small(13);
    bofw_globl(CTX, "tail");
    small(14);
    bofw_abs(CTX, 5, "FIVE");
    small(15);
    r <- bofw_end(CTX);
    puts("out end=");
    putdecw(r);
    putnl();
}

byte writeerr()
{
    word k;
    byte r;

    bofw_open(CTX, BDIO_DRIVEA, "ERR1    O  ", "err");
    r <- unit(256, 1, 0);
    puts("long unit=");
    putdecw(r);
    putnl();
    k <- bofw_extrn(CTX, "after");
    puts("extrn=");
    putdecw(k);
    putnl();
    r <- bofw_end(CTX);
    puts("err end=");
    putdecw(r);
    putnl();
}

byte writefull()
{
    byte r;

    r <- bofw_open(CTX, BDIO_DRIVEA, "FULL    O  ", "full");
    puts("full open=");
    putdecw(r);
    putnl();
    unit(200, 1, 0);
    unit(200, 2, 0);
    unit(200, 3, 0);
    unit(200, 4, 0);
    r <- bofw_end(CTX);
    puts("full end=");
    putdecw(r);
    putnl();
}

byte main()
{
    writeout();
    writeerr();
    writefull();
    putsnl("done");
}
