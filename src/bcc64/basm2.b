#include basm2.h
#link basm2a
#link stdio

#code 0x4000
#heap 0xc000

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

#include basm2tab.b

byte basm2_layout(word P, word Pname, byte max)
{
    //the bytes of the layout at P (max characters at most, see basm2.h)
    byte code;
    byte i;
    byte k;
    byte half;
    byte value;
    byte high;

    half <- 0;
    high <- 0;
    i <- 0;
    code <- peek8(P);
    while((i < max) && (code != ' '))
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

byte basm2_gen(byte id, word Pname)
{
    //the bytes of a promoted form: its layout in the generated table
    //(basm2_ptab, 14 characters an entry: the id as 2 hex digits, 12 of
    //layout; the table comes in parts, an empty one ends it); 1 when the id
    //is there, else 0
    word P;
    word Pe;
    byte c;
    byte hi;
    byte lo;
    byte part;

    part <- 0;
    P <- basm2_ptab(0);
    while(peek8(P) != 0)
    {
        c <- peek8(P);
        hi <- c - '0';
        if(c > '9')
        {
            hi <- c - 55;
        }
        c <- peek8(P + 1);
        lo <- c - '0';
        if(c > '9')
        {
            lo <- c - 55;
        }
        if(((hi << 4) | lo) = id)
        {
            basm2_layout(P + 2, Pname, 12);
            return 1;
        }
        P <- P + 14;
        if(peek8(P) = 0)
        {
            part <- part + 1;
            P <- basm2_ptab(part);
        }
    }
    return 0;
}

byte basm2_form(byte index, word Pname)
{
    //the bytes of a hand-tabled form (an id of bc818x_isa.FORMS below
    //BAI_FORMS, BAI_FORMS for mov pp, :label, BAI_FORMS + 1 for
    //mov pp, 0xHHHH) from the operands in BASM2_OPV
    word P;

    //10 characters per form, see basm2.h (src/tests/test_basm2_forms.py checks
    //the table against bc818x_isa.FORMS) the table is split into literals of at
    //most 254 characters: forms 0-24, 25-49 and 50-66, then mov pp forms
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
                 "D8ab      Dadb      1cq1a00   1chf1adb  " +
                    ((index - 50) * 10);
        }
    }
    return basm2_layout(P, Pname, 10);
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

#include basm2stm.b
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
