"""The op probe of BCC2 (#107 D8): one B source written for the tests, not part of the corpus.

It is meant to reach every op of the C27 table (src/bc/bc_ir.py) and the forms the corpus may not reach: raw asm with
all four item kinds, a string of 254 bytes (the longest literal, D17), variable
offsets and an ENTER/LEAVE of 127 or more, a variadic call, byte variables, `else if`, nested blocks that reuse
slots, and the three ADDR kinds. Used by test_e2e_bcc64_bcc2_probe (on the BC64) and test_bcc2_probe_ops (host only).
"""

LONG_STRING = "0123456789abcdef" * 15 + "0123456789abcd"   # 254 bytes, the longest literal (D17)
BIG_WORDS = 64                          # 128 bytes of frame (the locals table holds 64): offsets and ENTER/LEAVE of 127+


def probe_source():
    """The probe as bytes (plain text; the tests copy it as PROBE.B)."""
    declarations = "\n".join("    word v%d;" % i for i in range(BIG_WORDS))
    last = BIG_WORDS - 1
    text = """#link std
#heap 0xc000
#code 0x6000
#codelimit 0xb000

word vari(word n) ***;
word two(word a, byte b);

word big()
{
%(declarations)s
    v0 <- 1;
    v%(last)d <- v0 + 2;
    return v%(last)d;
}

word ops(word a, word b, byte c)
{
    word r;
    byte d;
    r <- a * b + a / b - a %% b;
    r <- (a & b) | (a << 2);
    r <- a >> 1;
    r <- a / 3 + a %% 5;
    r <- (a <= b) + (a >= b) + (a > b) + (a < b) + (a = b) + (a != b);
    r <- (a && b) + (a || b);
    r <- !a + ~a + #a + #0x1234;
    r <- (a >= 0) + (a != 0) + (a > 0);
    r <- a + "ab";
    r <- 7 - a;
    r <- a - 7;
    r <- two(a + 1, c) + two(b, 2);
    r <- vari(a, b, "x", "yz");
    d <- c + 1;
    c <- d;
    if(a >= 0) { r <- 1; }
    if(a != 0) { r <- 2; }
    if(a > 0) { r <- 3; }
    if(a < b) { r <- 4; }
    else if(a = b) { r <- 5; }
    else if(a && b) { r <- 6; }
    else { r <- 7; }
    if(a || b) { r <- 8; }
    if(!a) { r <- 9; }
    if(#a) { r <- 9; }
    if(a > 7) { r <- 9; }
    if(7 > a) { r <- 9; }
    if(a > b + 1) { r <- 9; }
    while(r < 10)
    {
        word q;
        q <- r;
        r <- q + 1;
    }
    if(r) { word s; s <- 1; }
    if(r) { byte t; t <- 2; }
    asm 0x01, 0x02;
    asm :F_ops, hi(:F_two), lo(:F_two), 0x03;
    asm :sys_stackhead, hi(:sys_stackhead), lo(:F_big);
    r <- "%(long_string)s";
    return r;
}

byte main()
{
    word x;
    x <- ops(1, 2, 3) + big();
    return 0;
}
""" % {"declarations": declarations, "last": last, "long_string": LONG_STRING}
    return text.encode("ascii")
