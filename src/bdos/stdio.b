#include stdio.h
#link stdioa

byte putdecw(word value)
{
    byte digit;
    word divisor;
    byte nonzero;

    divisor <- 10000;
    nonzero <- 0;

    while(divisor) 
    {
        digit <- value / divisor;
        value <- value % divisor;

        if(digit || (divisor = 1)) 
        {
            nonzero <- 1;
        }

        if(nonzero) {
            putdigit(digit);
        }
        
        divisor <- divisor / 10;
    }
}

byte putdecwnl(word value)
{
    putdecw(value);
    asm "cal :print_newline";
}

byte printf(word PformatStr)***
{
    PformatStr;
    asm "inc dsdi";
    asm "mov cs, ds";
    asm "mov ci, di";
    asm ".mv dsdi, :sys_stdprntf";
    asm "cal :poke16";
    
    while(PformatStr)
    {
        PformatStr;
        asm "mov a, #csci";
        asm "psh a";
        asm ".mv csci, :stdprntf_end";
        asm "jmp z, csci";

        asm "mov ci, PRINTF_FORMATCHAR";
        asm "sub ci";
        asm "jmr z, :stdprntf_frmt";
        asm "pop a";
        asm "mov cs, 0x01";
        asm "out #cs, a";
        asm ".mv csci, :stdprntf_next";
        asm "xor a";
        asm "jmp z, csci";

        asm "stdprntf_frmt: pop a";
        PformatStr <- PformatStr + 1;
        asm "mov a, #csci";
        asm "psh a";

        asm "mov ci, PRINTF_FORMATCHAR";
        asm "sub ci";
        asm "jmr nz, :stdprntf_nprc";
        asm "pop a";
        asm "mov cs, 0x01";
        asm "out #cs, a";
        asm ".mv csci, :stdprntf_next";
        asm "xor a";
        asm "jmp z, csci";

        asm "stdprntf_nprc:";
        PRINTF_NEWLINECHAR;
        asm "pop a";
        asm "psh a";
        asm "sub ci";
        asm "jmr nz, :stdprntf_nnwl";
        asm "cal :print_newline";
        asm ".mv csci, :stdprntf_nxtf";
        asm "xor a";
        asm "jmp z, csci";

        asm "stdprntf_nnwl:";
        PRINTF_HEX8;
        asm "pop a";
        asm "psh a";
        asm "sub ci";
        asm "jmr nz, :stdprntf_nh8";
        
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :peek16";
        asm "mov ds, cs";
        asm "mov di, ci";
        asm "cal :peek16";
        asm "psh ci";
        
        asm "inc dsdi";
        asm "mov cs, ds";
        asm "mov ci, di";
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :poke16";

        asm "pop a";
        asm "cal :printhex8";
        asm ".mv csci, :stdprntf_nxtf";
        asm "xor a";
        asm "jmp z, csci";

        asm "stdprntf_nh8:";
        PRINTF_HEX16;
        asm "pop a";
        asm "psh a";
        asm "sub ci";
        asm "jmr nz, :stdprntf_nh16";
       
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :peek16";
        asm "mov ds, cs";
        asm "mov di, ci";
        asm "cal :peek16";
        asm "psh ci";
        asm "psh cs";
        
        asm "inc dsdi";
        asm "mov cs, ds";
        asm "mov ci, di";
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :poke16";

        asm "pop cs";
        asm "pop ci";
        asm "cal :printhex16";
        asm ".mv csci, :stdprntf_nxtf";
        asm "xor a";
        asm "jmp z, csci";

        asm "stdprntf_nh16:";
        PRINTF_STRING;
        asm "pop a";
        asm "psh a";
        asm "sub ci";
        asm "jmr nz, :stdprntf_nxtf";
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :peek16";
        asm "mov ds, cs";
        asm "mov di, ci";
        asm "cal :peek16";
        asm "psh ci";
        asm "psh cs";

        asm "inc dsdi";
        asm "mov cs, ds";
        asm "mov ci, di";
        asm ".mv dsdi, :sys_stdprntf";
        asm "cal :poke16";

        asm "pop ds";
        asm "pop di";
        asm "cal :printstr";

        asm "stdprntf_nxtf: pop a";
        asm "xor a";
        asm "jmr z, :stdprntf_next";

        asm "stdprntf_end: pop a";
        PformatStr <- 0;
        asm "xor a";
        asm "jmr z, :stdprntf_cont";

        asm "stdprntf_next:";
        PformatStr <- PformatStr + 1;

        asm "stdprntf_cont:";
    }

    return 0;
}
