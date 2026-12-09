#include basm2.h
#link basm2a
#link stdio

#code 0x6000
#heap 0xe000

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bofw.b
#include basmi.b
#include bdioh.h
#include stdio.h

byte basm2_usage()
{
    printusage("basm2: assemble NAME.BAI to NAME.O (pass 2)",
        "usage: basm2 [d:]name",
        "run basm [d:]name first");
}

byte basm2_say(word line, word Pkind, word Ptext, word Pname, word n)
{
    //prints "FILE:line:", Pkind (" error: " or " warning: ") and Ptext (% is
    //the name Pname, @ the signed number n, ` a quote)
    byte char;

    basmi_putname(BASM2_FILE);
    putc(':');
    putdecw(line);
    putc(':');
    puts(Pkind);
    char <- peek8(Ptext);
    while(char)
    {
        if(char = '%')
        {
            puts(Pname);
        }
        else
        {
            if(char = '@')
            {
                if(n >= 0x8000)
                {
                    putc('-');
                    n <- 0 - n;
                }
                putdecw(n);
            }
            else
            {
                if(char = '`')
                {
                    char <- 0x27;
                }
                putc(char);
            }
        }
        Ptext <- Ptext + 1;
        char <- peek8(Ptext);
    }
    putnl();
}

byte basm2_fail(word line, word Ptext, word Pname, word n)
{
    //prints "FILE:line: error: text" once (see basm2_say); returns BASM2_ERR
    if(peek8(BASM2_FAILED) = 0)
    {
        poke8(BASM2_FAILED, 1);
        basm2_say(line, " error: ", Ptext, Pname, n);
    }
    return BASM2_ERR;
}

word basm2_name(word Pname)
{
    //the fields of the name Pname (length, characters) in the name table, added
    //when new; BASM2_CUR is its text
    word len;
    word E;

    len <- peek8(Pname);
    memcpy(Pname, BASM2_TMP, len + 1);
    poke8(BASM2_TMP + len + 1, 0);
    E <- basm2_look(BASM2_TMP, BASM2_NAMES);
    if(peek8(E) = 0)
    {
        if((E + len + BASM2_E_LEN + 3) > (BASM2_NAMES + BASM2_NAMESLEN))
        {
            //a full table: the error, and fields that are thrown away
            basm2_fail(#(BASM2_LINE), "too many names", 0, 0);
            E <- BASM2_TMP;
        }
        else
        {
            memcpy(BASM2_TMP, E, len + 2);
        }
        mzero(E + len + 2, BASM2_E_LEN + 1);
    }
    poke16(BASM2_CUR, E + 1);
    return E + len + 2;
}

byte basm2_ref(byte kind, word Pname)
{
    //a reference placeholder (2 bytes for ABS16 and REL15, else 1) and its fix
    //entry (kind, offset, name)
    byte n;
    byte nfix;
    word Pent;

    n <- peek8(BASM2_LEN);
    nfix <- peek8(BASM2_NFIX);
    Pent <- BASM2_FIX + (nfix << 2);
    poke8(Pent, kind);
    poke8(Pent + 1, n);
    poke16(Pent + 2, Pname);
    poke8(BASM2_NFIX, nfix + 1);
    poke8(BASM2_UNIT + n, 0);
    if((kind = BOFW_F_ABS16) || (kind = BOFW_F_REL15))
    {
        n <- n + 1;
        poke8(BASM2_UNIT + n, 0);
    }
    poke8(BASM2_LEN, n + 1);
}

byte basm2_form(byte index, word Pname)
{
    //the bytes of form index (an id of bc8183_isa.FORMS, or BAI_FORMS for .mv)
    //from the operands in BASM2_OPV
    word P;
    byte code;
    byte i;
    byte k;
    byte half;
    byte value;
    byte high;

    //10 characters per form, see basm2.h (src/tests/test_basm2_forms.py checks
    //the table against bc8183_isa.FORMS) the table is split into literals of at
    //most 254 characters: forms 0-24, 25-49 and 50-67 (and .mv)
    if(index < 25)
    {
        P <- "00        1adb      2ab0      3ad0      4cb0      "
             "8a        9a        50ca      58a0      51ca      "
             "58a1      52ca      58a2      53ca      58a3      "
             "54ca      58a4      55ca      58a5      56ca      "
             "58a6      57        5D        5E        59a0      " +
                (index * 10);
    }
    else
    {
        if(index < 50)
        {
            P <- "5Aa0      5Ba0      5Ca0      5FA0c0hfdb5FA8cd    "
                 "5FA1c0hfdb5FA9cd    5FA2c0hfdb5FAAcd    5FA3c0hfdb"
                 "5FABcd    5FA4c0hfdb5FACcd    5FB2c0hfdb5FBAcd    "
                 "5FB3c0hfdb5FBBcd    5FB4c0hfdb5FBCcd    5FB5c000db"
                 "5FBDcd    5FB6c000db5FBEcd    5FADc0    5FAEc0    " +
                    ((index - 25) * 10);
        }
        else
        {
            P <- "5FB7c0    6a0d      6tj       7ak       7tb0      "
                 "E1a0m     E2tb      A8n       A0c0      A9m       "
                 "A1ca      B0        F0        C0ab      C8ab      "
                 "D8ab      Dadb      1cq1a00   " + ((index - 50) * 10);
        }
    }
    half <- 0;
    high <- 0;
    i <- 0;
    code <- peek8(P);
    while((i < 10) && (code != ' '))
    {
        if(code <= '9')
        {
            value <- code - '0';
        }
        else
        {
            if(code <= 'F')
            {
                value <- code - 55;
            }
            else
            {
                if(code <= 'h')
                {
                    k <- code - 'a';
                    value <- ((#(BASM2_OPV + ((k & 1) << 1))) >>
                        ((k >> 1) << 2)) & 0x0f;
                }
                else
                {
                    value <- ((#(BASM2_OPV)) & 0x0f) | 0x08;
                    if(code != 't')
                    {
                        value <- 0xff;
                        k <- BOFW_F_LO8;
                        if(code = 'k')
                        {
                            k <- BOFW_F_REL7;
                        }
                        if(code = 'm')
                        {
                            k <- BOFW_F_REL15;
                        }
                        if(code = 'n')
                        {
                            k <- BOFW_F_ABS16;
                        }
                        if(code = 'q')
                        {
                            k <- BOFW_F_HILO;
                        }
                        basm2_ref(k, Pname);
                    }
                }
            }
        }
        if(value != 0xff)
        {
            if(half)
            {
                poke8(BASM2_UNIT + peek8(BASM2_LEN), high | value);
                poke8(BASM2_LEN, peek8(BASM2_LEN) + 1);
                half <- 0;
            }
            else
            {
                high <- value << 4;
                half <- 1;
            }
        }
        i <- i + 1;
        code <- peek8(P + i);
    }
}

byte basm2_db(word P, byte nops)
{
    //the bytes of a .db: numbers, strings, :name (ABS16), hi(:name) (HI8),
    //lo(:name) (LO8)
    byte i;
    byte type;
    byte len;
    byte n;

    i <- 0;
    while(i < nops)
    {
        type <- peek8(P);
        n <- peek8(BASM2_LEN);
        if(type = BAI_O_VALUE)
        {
            poke8(BASM2_UNIT + n, peek8(P + 1));
            poke8(BASM2_LEN, n + 1);
            P <- P + 3;
        }
        else
        {
            len <- peek8(P + 1);
            if(type = BAI_O_STR)
            {
                memcpy(P + 2, BASM2_UNIT + n, len);
                poke8(BASM2_LEN, n + len);
            }
            if(type = BAI_O_REF)
            {
                basm2_ref(BOFW_F_ABS16, P + 1);
            }
            if(type = BAI_O_HI)
            {
                basm2_ref(BOFW_F_HI8, P + 1);
            }
            if(type = BAI_O_LO)
            {
                basm2_ref(BOFW_F_LO8, P + 1);
            }
            P <- P + 2 + len;
        }
        i <- i + 1;
    }
}

byte basm2_patch(byte kind, byte off, word value)
{
    //a reference to a local .def or a final local label: its value in place
    //(bc81asmc patch_reference)
    word Pat;
    word addr;
    word d;
    word m;

    Pat <- BASM2_UNIT + off;
    if((kind = BOFW_F_ABS16) || (kind = BOFW_F_HILO) || (kind = BOFW_F_HI8))
    {
        poke8(Pat, value >> 8);
        if(kind = BOFW_F_ABS16)
        {
            poke8(Pat + 1, value);
        }
        if(kind = BOFW_F_HILO)
        {
            poke8(Pat + 2, value);
        }
    }
    if(kind = BOFW_F_LO8)
    {
        poke8(Pat, value);
    }
    if((kind = BOFW_F_REL7) || (kind = BOFW_F_REL15))
    {
        addr <- (#(BASM2_ADDR)) + (#(BASM2_SIZE)) + off;
        if(kind = BOFW_F_REL7)
        {
            d <- value - addr + 1;
            m <- d;
            if(d >= 0x8000)
            {
                m <- 0 - d;
            }
            if(m > 0x7f)
            {
                return basm2_fail(#(BASM2_LINE),
                    "label `:%` too far away for relative 7bit jump (@ bytes)",
                    #(BASM2_CUR), d);
            }
            if(d >= 0x8000)
            {
                d <- m | 0x80;
            }
            poke8(Pat, d);
        }
        else
        {
            d <- value - addr - 1;
            m <- d;
            if(d >= 0x8000)
            {
                m <- 0 - d;
            }
            if(m > 0x7fff)
            {
                return basm2_fail(#(BASM2_LINE),
                    "label `:%` too far away for relative 15bit jump (@ bytes)",
                    #(BASM2_CUR), d);
            }
            if(d >= 0x8000)
            {
                d <- m | 0x8000;
            }
            poke8(Pat, d >> 8);
            poke8(Pat + 1, d);
        }
    }
    return BASM2_OK;
}

byte basm2_refs(word line)
{
    //read 1: the first reference line of each name and where it is referenced
    //from (BASM2_E_NUM: 0 none, section + 1 when every reference is a relative
    //jump from that section, else 0xffff). Read 2: EXTRN at the first use of a
    //symbol, a fix to a local label that needs its LABEL, or the value in place
    //(a local .def, a final local label, the fix entry dropped); the kept
    //entries get their target
    word Pent;
    word F;
    word target;
    word n;
    word s;
    byte nfix;
    byte i;
    byte j;
    byte kind;
    byte off;
    byte flags;
    byte keep;
    byte rel;

    nfix <- peek8(BASM2_NFIX);
    i <- 0;
    j <- 0;
    while(i < nfix)
    {
        Pent <- BASM2_FIX + (i << 2);
        kind <- peek8(Pent);
        off <- peek8(Pent + 1);
        F <- basm2_name(#(Pent + 2));
        flags <- peek8(F);
        rel <- 0;
        if((kind = BOFW_F_REL7) || (kind = BOFW_F_REL15))
        {
            rel <- 1;
        }
        if(peek8(BASM2_READ) = 0)
        {
            if((flags & BASM2_N_REF) = 0)
            {
                poke16(F + BASM2_E_REF, line);
                poke8(F, flags | BASM2_N_REF);
            }
            s <- 0xffff;
            if(rel)
            {
                s <- (#(BASM2_SECNO)) + 1;
            }
            n <- #(F + BASM2_E_NUM);
            if(n = 0)
            {
                n <- s;
            }
            if(n != s)
            {
                n <- 0xffff;
            }
            poke16(F + BASM2_E_NUM, n);
        }
        else
        {
            keep <- 1;
            if(flags & (BASM2_N_GLOBAL | BASM2_N_EXTERN))
            {
                if((flags & BASM2_N_SYM) = 0)
                {
                    poke16(F + BASM2_E_NUM,
                        bofw_extrn(BASM2_BOFW, #(BASM2_CUR)));
                    poke8(F, flags | BASM2_N_SYM);
                }
                target <- #(F + BASM2_E_NUM);
            }
            else
            {
                keep <- 0;
                if(peek8(BASM2_ORG) = 0)
                {
                    if(flags & BASM2_N_DEF)
                    {
                        if(rel)
                        {
                            return basm2_fail(line,
                                "relative jump to the constant `:%` "
                                "needs an .org file with --obj",
                                #(BASM2_CUR), 0);
                        }
                    }
                    else
                    {
                        if((rel = 0) ||
                            ((#(F + BASM2_E_LSECT)) != (#(BASM2_SECNO))))
                        {
                            keep <- 1;
                            target <- (#(F + BASM2_E_NUM)) | 0x8000;
                        }
                    }
                }
                if(keep = 0)
                {
                    if(basm2_patch(kind, off, #(F + BASM2_E_VALUE)) != BASM2_OK)
                    {
                        return BASM2_ERR;
                    }
                }
            }
            if(keep)
            {
                if((kind = BOFW_F_ABS16) || (kind = BOFW_F_REL15))
                {
                    poke8(BASM2_UNIT + off, target >> 8);
                    poke8(BASM2_UNIT + off + 1, target);
                }
                Pent <- BASM2_FIX + (j << 2);
                poke8(Pent, kind);
                poke8(Pent + 1, off);
                poke16(Pent + 2, target);
                j <- j + 1;
            }
        }
        i <- i + 1;
    }
    poke8(BASM2_NFIX, j);
    return peek8(BASM2_FAILED);
}

byte basm2_decl(word line, byte kind, word Pname)
{
    //.global or .extern (read 1, in any place of the source): never both on one
    //name
    word F;
    byte flags;
    byte own;
    byte other;

    F <- basm2_name(Pname);
    flags <- peek8(F);
    own <- BASM2_N_GLOBAL;
    other <- BASM2_N_EXTERN;
    if(kind = BAI_D_EXTERN)
    {
        own <- BASM2_N_EXTERN;
        other <- BASM2_N_GLOBAL;
    }
    if(flags & other)
    {
        return basm2_fail(line,
            "`%` is declared both .global and .extern "
            "(other declaration at line @)",
            #(BASM2_CUR), #(F + BASM2_E_DECL));
    }
    if((flags & own) = 0)
    {
        poke16(F + BASM2_E_DECL, line);
        poke8(F, flags | own);
    }
    return BASM2_OK;
}

byte basm2_def(word line, word Pname)
{
    //.def name, value: read 1 keeps the value (a local constant, or an exported
    //one when the name is .global); read 2 writes ABS for a .global one
    word F;
    byte flags;

    F <- basm2_name(Pname);
    flags <- peek8(F);
    if(peek8(BASM2_READ))
    {
        if(flags & BASM2_N_GLOBAL)
        {
            return bofw_abs(BASM2_BOFW, #(F + BASM2_E_VALUE), #(BASM2_CUR));
        }
        return BASM2_OK;
    }
    if(flags & (BASM2_N_LABEL | BASM2_N_DEF))
    {
        return basm2_fail(line,
            "duplicate symbol `%` (first defined at line @)",
            #(BASM2_CUR), #(F + BASM2_E_DEF));
    }
    poke16(F + BASM2_E_DEF, line);
    poke16(F + BASM2_E_VALUE, #(BASM2_OPV + 2));
    poke8(F, flags | BASM2_N_DEF);
    return BASM2_OK;
}

byte basm2_label(word line, word Plab)
{
    //read 1: the address, section and definition order of a label; read 2:
    //GLOBL for a .global name, LABEL for a local label that a fix targets
    word F;
    word last;
    byte flags;

    F <- basm2_name(Plab);
    flags <- peek8(F);
    if(peek8(BASM2_READ))
    {
        if(flags & BASM2_N_GLOBAL)
        {
            return bofw_globl(BASM2_BOFW, #(BASM2_CUR));
        }
        if(flags & BASM2_N_NEED)
        {
            return bofw_label(BASM2_BOFW, #(F + BASM2_E_NUM));
        }
        return BASM2_OK;
    }
    if(flags & BASM2_N_LABEL)
    {
        return basm2_fail(line, "duplicate label `%` (first defined at line @)",
            #(BASM2_CUR), #(F + BASM2_E_DEF));
    }
    if(flags & BASM2_N_DEF)
    {
        return basm2_fail(line,
            "duplicate symbol `%` (first defined at line @)",
            #(BASM2_CUR), #(F + BASM2_E_DEF));
    }
    poke16(F + BASM2_E_DEF, line);
    poke16(F + BASM2_E_VALUE, (#(BASM2_ADDR)) + (#(BASM2_SIZE)));
    poke16(F + BASM2_E_LSECT, #(BASM2_SECNO));
    last <- #(BASM2_LAST);
    if(last)
    {
        poke16(last + BASM2_E_NEXT, F);
    }
    else
    {
        poke16(BASM2_FIRST, F);
    }
    poke16(BASM2_LAST, F);
    poke8(F, flags | BASM2_N_LABEL);
    return BASM2_OK;
}

byte basm2_assert(word line, word P)
{
    //read 2: an .assert (operands at P: left, right, the operator index, the
    //text) as bc81asmc --obj: a .def is its value, a label in an .org file its
    //address; the first .extern or other label skips it with a warning; then an
    //undefined name or a false unsigned compare is the error
    word F;
    word Pundef;
    word Pv;
    word value;
    byte i;
    byte flags;
    byte op;
    byte n;
    byte ok;

    Pundef <- 0;
    i <- 0;
    while(i < 2)
    {
        if(peek8(P) = BAI_O_REF)
        {
            F <- basm2_name(P + 1);
            flags <- peek8(F);
            if(((flags & BASM2_N_DEF) = 0) && ((flags & BASM2_N_EXTERN) ||
                ((flags & BASM2_N_LABEL) && (peek8(BASM2_ORG) = 0))))
            {
                basm2_say(line, " warning: ",
                    ".assert not checked with --obj: `:%` is relocatable",
                    #(BASM2_CUR), 0);
                return BASM2_OK;
            }
            if(flags & (BASM2_N_DEF | BASM2_N_LABEL))
            {
                poke16(BASM2_OPV + (i << 1), #(F + BASM2_E_VALUE));
            }
            else
            {
                if(Pundef = 0)
                {
                    Pundef <- #(BASM2_CUR);
                }
            }
            P <- P + 2 + peek8(P + 1);
        }
        else
        {
            P <- P + 3;
        }
        i <- i + 1;
    }
    if(Pundef)
    {
        return basm2_fail(line, "undefined label `:%`", Pundef, 0);
    }

    //= 0, != 1, < 2, <= 3, > 4, >= 5
    op <- peek8(P + 1);
    value <- #(BASM2_OPV + 2);
    ok <- (#(BASM2_OPV)) = value;
    if(op >= 2)
    {
        ok <- (#(BASM2_OPV)) < value;
        if((op = 3) || (op = 4))
        {
            ok <- ok || ((#(BASM2_OPV)) = value);
        }
    }
    if((op = 1) || (op >= 4))
    {
        ok <- ok = 0;
    }
    if(ok)
    {
        return BASM2_OK;
    }

    //the message "text (0xLLLL op 0xRRRR)" in BASM2_UNIT
    n <- peek8(P + 4);
    memcpy(P + 5, BASM2_UNIT, n);
    Pv <- BASM2_UNIT + n;
    memcpy(" (0x", Pv, 4);
    Pv <- Pv + 4;
    n <- 1 + (op & 1);
    i <- 0;
    while(i < 8)
    {
        value <- #(BASM2_OPV + ((i >> 2) << 1));
        poke8(Pv, peek8("0123456789abcdef" +
            ((value >> (12 - ((i & 3) << 2))) & 0x0f)));
        Pv <- Pv + 1;
        i <- i + 1;
        if(i = 4)
        {
            poke8(Pv, ' ');
            memcpy("=  != <  <= >  >= " + (op * 3), Pv + 1, n);
            memcpy(" 0x", Pv + n + 1, 3);
            Pv <- Pv + n + 4;
        }
    }
    poke8(Pv, ')');
    poke8(Pv + 1, 0);
    return basm2_fail(line, "assertion failed: %", BASM2_UNIT, 0);
}

byte basm2_stmt(word Pbai)
{
    //one STMT record: its records and bytes in the order of bc81asmc_obj;
    //BASM2_OK, or BASM2_ERR (printed)
    word P;
    word Plab;
    word Pops;
    word Pname;
    word F;
    word line;
    byte kind;
    byte nops;
    byte i;
    byte len;

    P <- Pbai + BAI_C_PAY;
    line <- peek8(P) | (peek8(P + 1) << 8);
    poke16(BASM2_LINE, line);
    Plab <- P + 2;
    P <- Plab + peek8(Plab) + 1;
    kind <- peek8(P);
    nops <- peek8(P + 1);
    Pops <- P + 2;

    //the values of the first two operands and the last name
    P <- Pops;
    Pname <- 0;
    i <- 0;
    while(i < nops)
    {
        if(peek8(P) = BAI_O_VALUE)
        {
            if(i < 2)
            {
                poke16(BASM2_OPV + (i << 1),
                    peek8(P + 1) | (peek8(P + 2) << 8));
            }
            P <- P + 3;
        }
        else
        {
            Pname <- P + 1;
            P <- P + 2 + peek8(P + 1);
        }
        i <- i + 1;
    }

    //the bytes and the references
    poke8(BASM2_LEN, 0);
    poke8(BASM2_NFIX, 0);
    if(kind < BAI_FORMS)
    {
        basm2_form(kind, Pname);
    }
    if(kind = BAI_D_MV)
    {
        basm2_form(BAI_FORMS, Pname);
    }
    if(kind = BAI_D_DB)
    {
        basm2_db(Pops, nops);
    }
    len <- peek8(BASM2_LEN);

    if(kind = BAI_D_ORG)
    {
        poke8(BASM2_ORG, 1);
        poke16(BASM2_ADDR, #(BASM2_OPV));
    }
    if(kind = BAI_D_SECT)
    {
        F <- basm2_name(Pname);
        poke16(BASM2_SECNO, (#(BASM2_SECNO)) + 1);
        if(peek8(BASM2_READ))
        {
            bofw_sectstat(BASM2_BOFW, #(BASM2_CUR));
        }
        else
        {
            if(peek8(BASM2_ORG))
            {
                return basm2_fail(line,
                    ".sect is not allowed in an .org file with --obj "
                    "(the file is one absolute section)",
                    0, 0);
            }
            if(peek8(F) & BASM2_N_SECT)
            {
                return basm2_fail(line,
                    "duplicate section `%` (first started at line @)",
                    #(BASM2_CUR),
                    #(F + BASM2_E_SECT));
            }
            poke8(F, peek8(F) | BASM2_N_SECT);
            poke16(F + BASM2_E_SECT, line);
        }
        poke8(BASM2_INSEC, 1);
    }
    if(((peek8(Plab) != 0) || (len != 0)) && (peek8(BASM2_INSEC) = 0))
    {
        //the module's own section at the first label or bytes
        if(peek8(BASM2_READ))
        {
            if(peek8(BASM2_ORG))
            {
                bofw_sectabs(BASM2_BOFW, #(BASM2_ADDR), BASM2_MOD);
            }
            else
            {
                bofw_sectstat(BASM2_BOFW, BASM2_MOD);
            }
        }
        poke8(BASM2_INSEC, 1);
    }
    if(peek8(Plab))
    {
        if(basm2_label(line, Plab) != BASM2_OK)
        {
            return BASM2_ERR;
        }
    }
    if(kind = BAI_D_DEF)
    {
        if(basm2_def(line, Pname) != BASM2_OK)
        {
            return BASM2_ERR;
        }
    }
    if((kind = BAI_D_ASSERT) && peek8(BASM2_READ))
    {
        if(basm2_assert(line, Pops) != BASM2_OK)
        {
            return BASM2_ERR;
        }
    }
    if(((kind = BAI_D_GLOBAL) || (kind = BAI_D_EXTERN)) &&
        (peek8(BASM2_READ) = 0))
    {
        if(basm2_decl(line, kind, Pname) != BASM2_OK)
        {
            return BASM2_ERR;
        }
    }
    if(basm2_refs(line) != BASM2_OK)
    {
        return BASM2_ERR;
    }
    poke16(BASM2_SIZE, (#(BASM2_SIZE)) + len);
    if(len && peek8(BASM2_READ))
    {
        return bofw_code(BASM2_BOFW, BASM2_UNIT, len, BASM2_FIX,
            peek8(BASM2_NFIX));
    }
    return peek8(BASM2_FAILED);
}

byte basm2_finish()
{
    //the end of read 1: the first (lowest line) undefined label, .global never
    //defined or defined .extern; else the numbers of the local labels that a
    //fix targets (not in an .org file), in definition order
    word E;
    word F;
    word best;
    word Pbest;
    word Ptext;
    word nbest;
    word n;
    byte flags;

    best <- 0xffff;
    E <- BASM2_NAMES;
    while(peek8(E))
    {
        F <- E + peek8(E) + 2;
        flags <- peek8(F);
        if((flags & BASM2_N_GLOBAL) &&
            ((flags & (BASM2_N_LABEL | BASM2_N_DEF)) = 0) &&
            ((#(F + BASM2_E_DECL)) < best))
        {
            best <- #(F + BASM2_E_DECL);
            Pbest <- E + 1;
            Ptext <- "`.global %` is never defined";
        }
        if((flags & BASM2_N_REF) &&
            ((flags & (BASM2_N_LABEL | BASM2_N_DEF | BASM2_N_EXTERN)) = 0) &&
            ((#(F + BASM2_E_REF)) < best))
        {
            best <- #(F + BASM2_E_REF);
            Pbest <- E + 1;
            Ptext <- "undefined label `:%`";
        }
        if((flags & BASM2_N_EXTERN) &&
            (flags & (BASM2_N_LABEL | BASM2_N_DEF)) &&
            ((#(F + BASM2_E_DEF)) < best))
        {
            best <- #(F + BASM2_E_DEF);
            Pbest <- E + 1;
            nbest <- #(F + BASM2_E_DECL);
            Ptext <- "`%` is declared .extern (line @) "
                "and must not be defined in this module";
        }
        E <- F + BASM2_E_LEN;
    }
    if(best != 0xffff)
    {
        memcpy(BASM2_MAIN, BASM2_FILE, 11);
        return basm2_fail(best, Ptext, Pbest, nbest);
    }
    if(peek8(BASM2_ORG) = 0)
    {
        F <- #(BASM2_FIRST);
        while(F)
        {
            n <- #(F + BASM2_E_NUM);
            if(((peek8(F) & (BASM2_N_GLOBAL | BASM2_N_EXTERN |
                    BASM2_N_DEF)) = 0) &&
                n && (n != ((#(F + BASM2_E_LSECT)) + 1)))
            {
                poke8(F, peek8(F) | BASM2_N_NEED);
                poke16(F + BASM2_E_NUM, #(BASM2_NLOCAL));
                poke16(BASM2_NLOCAL, (#(BASM2_NLOCAL)) + 1);
            }
            F <- #(F + BASM2_E_NEXT);
        }
    }
    return BASM2_OK;
}

byte basm2_read()
{
    //one read of the open NAME.BAI, closed at the end: the layout (BASM2_READ
    //0) or the object (1); returns BASM2_OK, or BASM2_ERR after an error that
    //was printed
    byte kind;
    byte status;
    byte done;
    byte addr;
    byte write;

    write <- peek8(BASM2_READ);
    poke16(BASM2_SIZE, 0);
    poke16(BASM2_SECNO, 0);
    poke8(BASM2_INSEC, 0);
    status <- BASM2_OK;
    done <- 0;
    while((done = 0) && (status = BASM2_OK))
    {
        kind <- basmi_rnext(BASM2_BAI);
        if(kind = 0)
        {
            status <- BASM2_ERR;
        }
        if(kind = BAI_K_FILE)
        {
            basmi_rbytes(BASM2_BAI, BASM2_FILE, 11);
            if(peek8(BASM2_MAIN) = 0)
            {
                memcpy(BASM2_FILE, BASM2_MAIN, 11);
            }
        }
        if(write && (kind = BAI_K_NEED))
        {
            basmi_rstr(BASM2_BAI, BASM2_TMP);
            status <- bofw_need(BASM2_BOFW, BASM2_TMP);
        }
        if(write && (kind = BAI_K_ADDR))
        {
            addr <- basmi_r8(BASM2_BAI);
            status <- bofw_addr(BASM2_BOFW, addr, basmi_r16(BASM2_BAI));
        }
        if(kind = BAI_K_STMT)
        {
            status <- basm2_stmt(BASM2_BAI);
        }
        if(kind = BAI_K_END)
        {
            if(write)
            {
                if(peek8(BASM2_ORG) && (peek8(BASM2_INSEC) = 0))
                {
                    status <- bofw_sectabs(BASM2_BOFW, #(BASM2_ADDR),
                        BASM2_MOD);
                }
            }
            else
            {
                status <- basm2_finish();
            }
            done <- 1;
        }
    }
    basmi_close(BASM2_BAI);
    return status;
}

byte basm2_pass(byte drive)
{
    //read 1 (the layout) and read 2 (the object) of NAME.BAI; returns BASM2_OK,
    //or BASM2_ERR after an error that was printed
    byte status;

    mzero(BASM2_STATE, BASM2_STATELEN);
    poke8(BASM2_NAMES, 0);
    if(basmi_ropen(BASM2_BAI, drive, BASM2_NAME) != BAI_OK)
    {
        return BASM2_ERR;
    }

    basmi_delete(drive, BASM2_OUT);
    status <- basm2_read();
    if(status = BASM2_OK)
    {
        poke8(BASM2_READ, 1);
        status <- bofw_open(BASM2_BOFW, drive, BASM2_OUT, BASM2_MOD);
        if(status = BASM2_OK)
        {
            status <- basmi_ropen(BASM2_BAI, drive, BASM2_NAME);
        }
        if(status = BASM2_OK)
        {
            status <- basm2_read();
        }
        if(status = BASM2_OK)
        {
            status <- bofw_end(BASM2_BOFW);
        }
        else
        {
            bofw_end(BASM2_BOFW);
        }
    }

    if(status = BASM2_OK)
    {
        basmi_delete(drive, BASM2_NAME);
    }
    else
    {
        basmi_delete(drive, BASM2_OUT);
    }
    return status;
}

byte main()
{
    word Pargs;
    byte drive;
    byte i;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        basm2_usage();
        return 0;
    }

    drive <- argfile(Pargs, BASM2_NAME);
    memcpy("BAI", BASM2_NAME + 8, 3);
    memcpy(BASM2_NAME, BASM2_OUT, 11);
    memcpy("O  ", BASM2_OUT + 8, 3);
    poke8(BASM2_NAME + 11, NULLCHAR);
    poke8(BASM2_OUT + 11, NULLCHAR);

    i <- 8;
    memcpy(BASM2_NAME, BASM2_MOD, 8);
    while((i > 0) && (peek8(BASM2_MOD + i - 1) = ' '))
    {
        i <- i - 1;
    }
    poke8(BASM2_MOD + i, NULLCHAR);

    basm2_pass(drive);
}
