word malloc(word size)
{
    return size;
}

byte free(word Phandle, word size)
{
    return 0;
}

byte peek8(word Paddr)
{
    Paddr;
    asm 0x31, 0x80;
    asm 0x18, 0x00;
    asm 0x24, 0x10;
}

byte peek16(word Paddr)
{
    Paddr;
    asm 0x29, 0x80;
    asm 0x25, 0x40;
    asm 0xa8, :peek16;
}

byte poke8(word Paddr, byte value) {
    value;
    asm 0x21, 0x40;
    Paddr;
    asm 0x48, 0x10;
}

byte poke16(word Paddr, word value) {
    Paddr;
    asm 0x29, 0x80;
    asm 0x25, 0x40;
    value;
    asm 0xa8, :poke16;
}