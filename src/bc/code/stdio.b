byte putb(byte value)
{
    value;
    asm 0x21, 0x40;
    asm 0xa8, :printhex8;
    return 0;
}

byte putw(word value)
{
    value;
    asm 0xa8, :printhex16;
    return 0;
}

byte putnl()
{
    asm 0xa8, :print_newline;
    return 0;
}

byte puts(word Pstr)
{
    //result of this expression is value of Pstr in csci registers
    Pstr;
    asm 0x29, 0x80;
    asm 0x25, 0x40;
    asm 0xa8, :printstr;
    return 0;
}