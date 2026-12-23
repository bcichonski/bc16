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
    if((kind >= BAI_FORMS) && (kind < 0x80))
    {
        //a promoted form (the generated table); any other id is an error
        if(basm2_gen(kind, Pname) = 0)
        {
            return basm2_fail(line, "bad intermediate file: unknown form id",
                0, 0);
        }
    }
    if(kind = BAI_D_MV)
    {
        //mov pp, :label (a name) or mov pp, 0xHHHH (no name: a VALUE)
        if(Pname = 0)
        {
            basm2_form(BAI_FORMS + 1, 0);
        }
        else
        {
            basm2_form(BAI_FORMS, Pname);
        }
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

