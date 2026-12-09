#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdmem.b

// Allocates, writes, frees, compacts and re-allocates; prints name=value lines (decimal).
// test_e2e_stdmem.py asserts the relations between the values, not absolute addresses.

byte show(word name, word value)
{
    puts(name);
    puts("=");
    putdecw(value);
    putnl();
}

byte main()
{
    word a;
    word b;
    word c;
    word x;
    word d;
    word e;
    word f;
    word g;
    word h;
    word i;

    show("t0", mtotal());

    a <- malloc(10);
    show("a", a);
    show("t1", mtotal());
    b <- malloc(20);
    show("b", b);
    show("t2", mtotal());
    c <- malloc(30);
    show("c", c);
    show("t3", mtotal());
    x <- malloc(8);
    show("x", x);
    show("t4", mtotal());

    poke16(a, 0x1111);
    poke16(a + 8, 0x2222);
    poke16(b, 0x3333);
    poke16(c, 0x5555);
    poke16(c + 28, 0x6666);
    poke16(x, 0x7777);
    poke16(x + 6, 0x8888);

    // free the second chunk: mtotal unchanged, an allocation that fits its gap reuses the address
    mfree(b);
    show("t5", mtotal());
    d <- malloc(16);
    show("d", d);
    show("t6", mtotal());
    poke16(d, 0x9999);
    poke16(d + 14, 0xaaaa);
    show("rd0", #d);
    show("rd14", #(d + 14));
    show("ra0", #a);
    show("ra8", #(a + 8));
    show("rc0", #c);
    show("rc28", #(c + 28));
    show("rx0", #x);
    show("rx6", #(x + 6));

    // free c, then d: the compaction merges both gaps (20 + 4 + 30), mtotal unchanged
    mfree(c);
    show("t7", mtotal());
    mfree(d);
    show("t8", mtotal());
    e <- malloc(50);
    show("e", e);
    show("t9", mtotal());
    poke16(e, 0xbbbb);
    poke16(e + 48, 0xcccc);
    // the heap end: lowers mtotal by size + 4
    f <- malloc(5);
    show("f", f);
    show("t10", mtotal());
    show("re0", #e);
    show("re48", #(e + 48));
    show("ra0b", #a);
    show("ra8b", #(a + 8));
    show("rx0b", #x);
    show("rx6b", #(x + 6));
    // out of memory: a chunk that would reach the CPU stack is refused (NULL),
    // mtotal unchanged; a size near 0xffff must not wrap around the check
    g <- malloc(mtotal());
    show("g", g);
    h <- malloc(0xfff0);
    show("h", h);
    show("t11", mtotal());
    // a chunk that leaves the stack reserve free still goes to the heap end
    i <- malloc(mtotal() - 0x0200);
    show("i", i);
    show("t12", mtotal());
    putsnl("done");
}
