#include basm.h
#link basma

#code 0x6000
#heap 0xe000

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include rdr.b
#include pre.b
#include basmi.b
#include bdioh.h
#include basmtab.b

byte basm_usage()
{
    printusage("basm: assemble NAME.BAS to NAME.BAI (pass 1)",
        "usage: basm [d:]name",
        "then run: basm2 [d:]name");
}

byte basm_sync(word Ppre)
{
    //a FILE record when the line comes from another file than the last record
    //did
    word Pname;

    Pname <- rdr_catname(Ppre);
    if(pre_same(Pname, BASM_FILE, 11) = 0)
    {
        memcpy(Pname, BASM_FILE, 11);
        return basmi_wfile(BASM_BAI, BASM_FILE);
    }
    return BAI_OK;
}

byte basm_error(word Ppre, word Ptext)
{
    rdr_error(Ppre, Ptext);
    return BASM_ERR;
}

byte basm_say(word Ppre, word Ptext, word Pword, word len)
{
    //the error Ptext followed by the len characters at Pword
    word n;

    n <- pre_len(Ptext);
    memcpy(Ptext, BASM_MSG, n);
    memcpy(Pword, BASM_MSG + n, len);
    poke8(BASM_MSG + n + len, 0);
    return basm_error(Ppre, BASM_MSG);
}

word basm_find(word Plist, word Pword, word len)
{
    //the position of the word (len characters at Pword) in the blank-separated
    //Plist, or 0xff
    byte saved;
    word n;

    saved <- peek8(Pword + len);
    poke8(Pword + len, 0);
    n <- basm_scan(Plist, Pword);
    poke8(Pword + len, saved);
    return n;
}

word basm_identend(word P)
{
    //the end of the identifier at P (P itself when there is none)
    if(pre_isstart(peek8(P)))
    {
        P <- P + 1;
        while(pre_isident(peek8(P)))
        {
            P <- P + 1;
        }
    }
    return P;
}

word basm_frame(word P, byte family)
{
    //the frame operand xsxi+o] / xsxi-o] (P after the "[") into BASM_CUR: the
    //class of the offset kind in the family (0 memory "#[", 4 address "[")
    //and the offset: 0xHH up to 0x7f or 0xHHHH up to 0x7fff with the sign bit
    //0x80 or 0x8000 for - (-0 is 0), or after a + a frame register or pair.
    //Class Z when the base is not xsxi (the base error), X when the offset is
    //wrong. Returns the end, or 0
    byte class;
    byte sign;
    byte kind;
    word value;

    P <- basm_operand(P);
    if(P = 0)
    {
        return 0;
    }
    class <- peek8(BASM_CUR);
    sign <- peek8(P);
    P <- basm_operand(P + 1);
    if((P = 0) || (peek8(P) != ']'))
    {
        return 0;
    }
    if(class != 'U')
    {
        class <- 'Z';
    }
    else
    {
        //the offset kind: 0 short, 1 long, 2 register, 3 pair, 4 none
        kind <- 0;
        while((kind < 4) && (basm_fits("bwGK" + kind, BASM_CUR) = 0))
        {
            kind <- kind + 1;
        }
        value <- #(BASM_CUR + 2);
        class <- peek8("I1234567" + family + kind);
        if((kind > 3) || (value > 0x7fff) || ((kind = 0) && (value > 0x7f)) ||
            ((sign != '+') && ((sign != '-') || (kind > 1))))
        {
            class <- 'X';
        }
        if((sign = '-') && (value != 0))
        {
            if(kind)
            {
                value <- value | 0x8000;
            }
            else
            {
                value <- value | 0x80;
            }
        }
        poke16(BASM_CUR + 2, value);
    }
    poke8(BASM_CUR, class);
    poke8(BASM_CUR + 1, 0);
    return P + 1;
}

word basm_operand(word P)
{
    //parses one operand at P into BASM_CUR; returns the end of it, or 0
    byte char;
    byte class;
    byte ident;
    byte base;
    byte digit;
    word Pend;
    word Ptext;
    word value;
    word len;
    word n;

    char <- peek8(P);
    if((char = '#') && (peek8(P + 1) = '['))
    {
        return basm_frame(P + 2, 0);
    }
    if(char = '[')
    {
        return basm_frame(P + 1, 4);
    }
    if(char = '#')
    {
        //#register (O when it is a, ci or di), #pair (M when csci, dsdi or
        //sssi, z when af, esei or xsxi), #number (N below 0x10), else X
        P <- basm_operand(P + 1);
        n <- basm_find("A R B P C Y k U", BASM_CUR, 1);
        if(n > 7)
        {
            n <- 8;
        }
        poke8(BASM_CUR, peek8("OHOHNXMMMMzzzzzzXX" + (n * 2) +
            ((#(BASM_CUR + 2)) > (7 + ((n = 2) * 8)))));
        poke8(BASM_CUR + 1, 0);
        return P;
    }
    class <- 'B';
    ident <- 0;
    value <- 0;
    len <- 0;
    Ptext <- P + 1;
    Pend <- 0;
    if((char >= '0') && (char <= '9'))
    {
        //decimal, or 0x and hex digits (only 0x: 1x12 is no number)
        base <- 10;
        if((char = '0') && (peek8(P + 1) = 'x'))
        {
            base <- 16;
            P <- P + 2;
        }
        Ptext <- P;
        digit <- 0;
        while(digit < base)
        {
            digit <- (peek8(P) | 0x20) - '0';
            if(digit > 9)
            {
                //not a digit below a (@ and ` would be 9)
                digit <- digit - 39;
                if(digit < 10)
                {
                    digit <- 0xff;
                }
            }
            if(digit < base)
            {
                if(value > ((0xffff - digit) / base))
                {
                    //above 0xffff: no number
                    len <- 1;
                }
                value <- (value * base) + digit;
                P <- P + 1;
            }
        }
        if((P != Ptext) && (len = 0))
        {
            Pend <- P;
            if(base = 16)
            {
                //the digits as written: the width of a frame constant
                len <- P - Ptext;
            }
        }
        if(value > 0xff)
        {
            class <- 'W';
        }
    }
    if(char = ':')
    {
        class <- 'L';
        Pend <- basm_identend(Ptext);
        len <- Pend - Ptext;
        if(len = 0)
        {
            Pend <- 0;
        }
    }
    if(char = PRE_CH_QUOTE)
    {
        Pend <- Ptext;
        while(peek8(Pend) && (peek8(Pend) != PRE_CH_QUOTE))
        {
            Pend <- Pend + 1;
        }
        len <- Pend - Ptext;
        class <- 'S';
        if(len = 1)
        {
            //'c' is the number of the character
            class <- 'B';
            value <- peek8(Ptext);
        }
        Pend <- Pend + 1;
        if(peek8(Pend - 1) = 0)
        {
            Pend <- 0;
        }
    }
    if(pre_isstart(char))
    {
        Ptext <- P;
        Pend <- basm_identend(P);
        len <- Pend - P;
        ident <- 1;
        n <- basm_find("hi lo", P, len);
        P <- pre_skipblanks(Pend);
        if((n != 0xff) && (peek8(P) = '('))
        {
            //hi(:label) or lo(:label)
            P <- basm_operand(pre_skipblanks(P + 1));
            if((P = 0) || (peek8(BASM_CUR) != 'L'))
            {
                return 0;
            }
            P <- pre_skipblanks(P);
            poke8(BASM_CUR, peek8("hl" + n));
            if(peek8(P) != ')')
            {
                return 0;
            }
            return P + 1;
        }
        //registers, pairs (high << 4 | low) and conditions: the class and the
        //two nibbles of the value; the bc8186 names (ei es esei xsxi) have
        //classes of their own (e k U): the promoted forms and mov pp take them
        n <- basm_find("a ci di cs ds f si ss pc csci dsdi sssi af z c n o nz "
                       "nc nn no ei es esei xsxi", Ptext, len);
        class <- 'n';
        if(n != 0xff)
        {
            class <- peek8("ARRRRRRRRPPCYTTTTTTTTeekU" + n);
            n <- ((peek8("00000000089=1000000000067" + n) - '0') << 4) |
                (peek8("14589;<=?45<;012345672623" + n) - '0');
        }
        value <- n;
    }
    poke8(BASM_CUR, class);
    poke8(BASM_CUR + 1, ident);
    poke16(BASM_CUR + 2, value);
    poke16(BASM_CUR + 4, Ptext);
    poke8(BASM_CUR + 6, len);
    return Pend;
}

byte basm_operands(word P)
{
    //parses the operands at P into BASM_OPS; returns their count, or 0xff
    byte n;

    n <- 0;
    P <- pre_skipblanks(P);
    while(peek8(P))
    {
        P <- basm_operand(P);
        if((P = 0) || (n = BASM_MAXOPS))
        {
            return 0xff;
        }
        memcpy(BASM_CUR, BASM_OPS + (n * BASM_OPLEN), BASM_OPLEN);
        n <- n + 1;
        P <- pre_skipblanks(P);
        if(peek8(P) = ',')
        {
            P <- pre_skipblanks(P + 1);
            if(peek8(P) = 0)
            {
                return 0xff;
            }
        }
        else
        {
            if(peek8(P))
            {
                return 0xff;
            }
        }
    }
    return n;
}

byte basm_assert(word P)
{
    //.assert left op right at P: fills the slots of BASM_OPS with left, right,
    //the operator index (B) and the text 'left op right' (S, in BASM_MSG, each
    //operand as written); returns 4, or 0xff when malformed
    word Pstart;
    word Pt;
    word len;
    byte i;
    byte class;
    byte n;
    byte op;

    Pt <- BASM_MSG;
    op <- 0xff;
    i <- 0;
    while(i < 2)
    {
        P <- pre_skipblanks(P);
        Pstart <- P;
        P <- basm_operand(P);
        class <- peek8(BASM_CUR);
        if((P = 0) || ((class != 'L') && (class != 'B') && (class != 'W')))
        {
            return 0xff;
        }
        len <- P - Pstart;
        if((Pt - BASM_MSG) + len > 120)
        {
            return 0xff;
        }
        memcpy(Pstart, Pt, len);
        Pt <- Pt + len;
        memcpy(BASM_CUR, BASM_OPS + (i * BASM_OPLEN), BASM_OPLEN);
        if(i = 0)
        {
            //the operator: = < > or ! and then =
            P <- pre_skipblanks(P);
            n <- 1;
            if((peek8(P) != '=') && (peek8(P + 1) = '='))
            {
                n <- 2;
            }
            op <- basm_find("= != < <= > >=", P, n);
            if(op = 0xff)
            {
                return 0xff;
            }
            poke8(Pt, ' ');
            memcpy(P, Pt + 1, n);
            poke8(Pt + n + 1, ' ');
            Pt <- Pt + n + 2;
            P <- P + n;
        }
        i <- i + 1;
    }
    if(peek8(pre_skipblanks(P)) != 0)
    {
        return 0xff;
    }
    poke8(BASM_OPS + (2 * BASM_OPLEN), 'B');
    poke16(BASM_OPS + (2 * BASM_OPLEN) + 2, op);
    poke8(BASM_OPS + (3 * BASM_OPLEN), 'S');
    poke16(BASM_OPS + (3 * BASM_OPLEN) + 4, BASM_MSG);
    poke8(BASM_OPS + (3 * BASM_OPLEN) + 6, Pt - BASM_MSG);
    return 4;
}

byte basm_fits(word Pcode, word Pop)
{
    //TRUE when the operand in the slot Pop has the shape code at Pcode (see
    //basm.h)
    byte code;
    byte class;

    code <- peek8(Pcode);
    class <- peek8(Pop);
    if(code = 'D')
    {
        poke8(Pop, 'D');
        return peek8(Pop + 1);
    }
    if(code = 'J')
    {
        //a register of a pair (cs ci ds di ss si): not a, f or pc
        return (class = 'R') && ((#(Pop + 2)) != 11) && ((#(Pop + 2)) != 15);
    }
    if(code = 'Q')
    {
        return (class = 'P') && ((#(Pop + 2)) = (0x119 - (#(BASM_OPS + 2))));
    }
    if((code = 'G') && (class = 'R'))
    {
        //a frame data register: ci cs di ds (and a, ei, es below)
        return (#(Pop + 2)) < 10;
    }
    if((code = 'b') || (code = 'w'))
    {
        //a frame constant: a number written as 0xHH (b) or 0xHHHH (w)
        return ((class = 'B') || (class = 'W')) &&
            (peek8(Pop + 6) = (2 + ((code = 'w') * 2)));
    }
    //the shape code and the class, or a pair of them that fits
    poke8(BASM_KEY, code);
    poke8(BASM_KEY + 1, class);
    return (code = class) ||
        (basm_find("WB RA HO YP YC Yk YU CP VB VS VL Vh Vl GA Ge KP Kk "
        "FP FC Fk",
        BASM_KEY, 2) != 0xff);
}

byte basm_shapes(word Pcode, byte mn, byte nops)
{
    //TRUE when the nops operands fit the shape codes at Pcode: the character
    //before them is not a blank, the one after them is (two need no blank)
    byte ok;
    byte i;
    word P;

    ok <- (mn = BASM_MN_DB) ||
        ((nops < 3) && (peek8(Pcode - 1 + nops) != ' ') &&
        ((nops = 2) || (peek8(Pcode + nops) = ' ')));
    i <- 0;
    while(ok && (i < nops))
    {
        P <- Pcode + i;
        if(mn = BASM_MN_DB)
        {
            P <- "V";
        }
        ok <- basm_fits(P, BASM_OPS + (i * BASM_OPLEN));
        i <- i + 1;
    }
    return ok;
}

byte basm_nib(byte char)
{
    //the value of the hex digit char (0-9 A-F)
    if(char > '9')
    {
        return char - 55;
    }
    return char - '0';
}

byte basm_match(word Pmn, byte mn, byte nops)
{
    //the form id or directive kind whose mnemonic (Pmn, mn) and operand
    //shapes fit the operands, or 0xff
    word P;
    byte index;
    byte part;

    //entries of 4 characters grouped by mnemonic: the mnemonic, '0' + the
    //index, two shape codes or blanks. The index is the form id in FORMS order
    //(24-27 are never emitted), then .org .db (67-68; 69 is the mov pp
    //statement, kind 0x82), .def .global .extern .sect (70-73); mov pp,
    //:label and mov pp, 0xHHHH (Bu) are that statement.
    //The literals are at most 254 characters long, the second one holds
    //the entries from 63 on
    //Only the mnemonics before .assert have a hand table group.
    if(mn < BASM_MN_ASSERT)
    {
        index <- peek8("01789=AEIMQUWY[]_acegiklmoqrstuv" + mn) - '0';
        if(index < 63)
        {
            P <- "A0  B1RBB2RRB3RMB4MRBuYLBuYWC5R D6R E7B E8R ELPWEMPQF9B "
                 "F:R FNPWFOPQG;B G<R GVPWGWPQH=B H>R HXPWHYPQI?B I@R IZPW"
                 "I[PQJAB JBR J\PBJ]PQKCB KDR K^PBK_PQLEA LbP MFA M`P NGA "
                 "NaP OPPWOQPQPRPWPSPQQTPWQUPQRcTCRdTLSeTLSfTRTgTLThTJUiL "
                 "UjC VkL VlC Wm  Xn  YoRNYpRH" + (index * 4);
        }
        else
        {
            P <- "ZqHRZrOB[sW \tV ]vDW^wD _xD `yD " + ((index - 63) * 4);
        }
        while(peek8(P) = (mn + 'A'))
        {
            if(basm_shapes(P + 2, mn, nops))
            {
                index <- peek8(P + 1) - '0';
                if(index >= BAI_FORMS)
                {
                    return index + BAI_D_ORG - BAI_FORMS;
                }
                return index;
            }
            P <- P + 4;
        }
    }
    //the generated entries of the promoted bc8186 forms (basmtab.b): the
    //mnemonic, the form id in two hex digits, the shape codes; the table
    //comes in parts, an empty one ends it
    part <- 0;
    P <- basm_ptab(0);
    while(peek8(P))
    {
        if(pre_same(P, Pmn, 3) && basm_shapes(P + 5, mn, nops))
        {
            return (basm_nib(peek8(P + 3)) << 4) | basm_nib(peek8(P + 4));
        }
        P <- P + 8;
        if(peek8(P) = 0)
        {
            part <- part + 1;
            P <- basm_ptab(part);
        }
    }
    return 0xff;
}

byte basm_base(byte mn, byte nops)
{
    //TRUE for the base error: a frame operand #[base+o] or [base+o] whose
    //base is not xsxi (class Z), or a bare #pair (M, or z: #af #esei #xsxi)
    //with a frame data pair (mov csci, #dsdi)
    byte bad;
    byte i;

    if((nops = 0xff) || (mn > BASM_MN_ASSERT))
    {
        return 0;
    }
    bad <- (mn = BASM_MN_MOV) && (nops = 2) &&
        (basm_shapes("KM", mn, 2) || basm_shapes("MK", mn, 2) ||
        basm_shapes("Kz", mn, 2) || basm_shapes("zK", mn, 2));
    i <- 0;
    while(i < nops)
    {
        bad <- bad || (peek8(BASM_OPS + (i * BASM_OPLEN)) = 'Z');
        i <- i + 1;
    }
    return bad;
}

byte basm_header(word Ppre, word P)
{
    //a line of an included B header: blank, // comment or a byte / word
    //prototype
    if((peek8(P) = 0) || pre_same(P, "//", 2))
    {
        return BASM_OK;
    }
    if(basm_find("byte word", P, pre_wordend(P) - P) != 0xff)
    {
        return BASM_OK;
    }
    return basm_error(Ppre, "unexpected line in a header");
}

byte basm_inhdr(word Ppre)
{
    //TRUE when the line comes from a header: a file below the main file on
    //the include stack is not a NAME.BAS part (parts are pasted, A17)
    byte i;

    i <- rdr_depth(Ppre);
    while(i > 1)
    {
        i <- i - 1;
        if(pre_same(rdr_level(Ppre, i) + RDR_L_NAME + 8, "BAS", 3) = 0)
        {
            return 1;
        }
    }
    return 0;
}

byte basm_line(word Ppre)
{
    //one expanded source line: skipped, or one STMT record; BASM_OK, or
    //BASM_ERR (printed)
    word P;
    word Pmn;
    word Plabel;
    word Pend;
    word Pop;
    byte mn;
    byte nops;
    byte kind;
    byte seen;
    byte i;
    byte type;

    P <- pre_skipblanks(pre_text(Ppre));
    if(basm_inhdr(Ppre))
    {
        return basm_header(Ppre, P);
    }
    basm_strip(P);
    if(peek8(P) = 0)
    {
        return BASM_OK;
    }

    Plabel <- 0;
    Pend <- basm_identend(P);
    if((Pend != P) && (peek8(Pend) = ':'))
    {
        Plabel <- P;
        poke8(Pend, 0);
        P <- pre_skipblanks(Pend + 1);
    }

    kind <- BAI_D_NONE;
    nops <- 0;
    if(peek8(P))
    {
        Pmn <- P;
        P <- pre_wordend(P);
        mn <- basm_find("nop mov psh pop add sub and or xor shl shr not inc "
                        "dec mul div mod jmp jmr jrx cal clr ret kil in out "
                        ".org .db .def .global .extern .sect .assert "
                        "cpl cpr fil",
                        Pmn, P - Pmn);
        if(mn = 0xff)
        {
            return basm_say(Ppre, "unknown mnemonic: ", Pmn, P - Pmn);
        }
        if(mn = BASM_MN_ASSERT)
        {
            nops <- basm_assert(P);
            kind <- BAI_D_ASSERT;
        }
        else
        {
            nops <- basm_operands(P);
            kind <- 0xff;
            if(nops != 0xff)
            {
                kind <- basm_match(Pmn, mn, nops);
            }
        }
        if((kind = 0xff) || (nops = 0xff))
        {
            if(peek8(Pmn) = '.')
            {
                return basm_say(Ppre, "malformed ", Pmn, P - Pmn);
            }
            if(basm_base(mn, nops))
            {
                return basm_say(Ppre, "only xsxi is a base: ", Pmn,
                    pre_len(Pmn));
            }
            return basm_say(Ppre, "bad operand: ", Pmn, pre_len(Pmn));
        }
    }

    //.org comes first: before any code, label, .sect, .global, .extern or
    //another .org (only .def may come before)
    seen <- peek8(BASM_STATE);
    if((kind = BAI_D_ORG) && (seen || (Plabel != 0)))
    {
        return basm_error(Ppre, ".org must come before any code or label");
    }
    poke8(BASM_STATE, seen || (Plabel != 0) ||
        ((kind != BAI_D_DEF) && (kind != BAI_D_ASSERT)));
    basmi_wstmt(BASM_BAI, rdr_lineno(Ppre), Plabel, kind);
    i <- 0;
    while(i < nops)
    {
        Pop <- BASM_OPS + (i * BASM_OPLEN);
        //the class gives the BAI_O_ type: L h l D S are 2 .. 6, every other
        //class is a value (1)
        type <- basm_find("L h l D S", Pop, 1) + 2;
        if(type < BAI_O_REF)
        {
            basmi_wopval(BASM_BAI, #(Pop + 2));
        }
        else
        {
            P <- #(Pop + 4);
            poke8(P + peek8(Pop + 6), 0);
            basmi_wopstr(BASM_BAI, type, P);
        }
        i <- i + 1;
    }
    return basmi_wend(BASM_BAI);
}

byte basm_pass(byte drive)
{
    //returns BASM_OK, or BASM_ERR after an error that was printed
    byte result;
    byte status;
    word Pname;

    if(pre_open(BASM_PRE, BASM_TABLE, BASM_TABLELEN, drive, BASM_NAME) !=
        PRE_OK)
    {
        return BASM_ERR;
    }
    if(basmi_wopen(BASM_BAI, drive, BASM_OUT) != BAI_OK)
    {
        pre_close(BASM_PRE);
        return BASM_ERR;
    }
    memcpy(BASM_NAME, BASM_FILE, 11);
    poke8(BASM_STATE, 0);

    status <- basmi_wfile(BASM_BAI, BASM_FILE);
    result <- PRE_LINE;
    while((result != PRE_EOF) && (status = BASM_OK))
    {
        result <- pre_next(BASM_PRE);
        if(result = PRE_ERR)
        {
            status <- BASM_ERR;
        }
        else
        {
            if(result = PRE_LINE)
            {
                status <- basm_sync(BASM_PRE);
                if(status = BAI_OK)
                {
                    status <- basm_line(BASM_PRE);
                }
            }
            if(result = PRE_EV_LINK)
            {
                Pname <- pre_text(BASM_PRE);
                upstring(Pname);
                status <- basm_sync(BASM_PRE);
                if(status = BAI_OK)
                {
                    status <- basmi_wneed(BASM_BAI, Pname);
                }
            }
            if(result >= PRE_EV_CODE)
            {
                //an ADDR record; in a header ("#") the line is an error as in
                //bc81asmc (the main file or a part: "" is fine)
                status <- basm_header(BASM_PRE,
                    "#" + (basm_inhdr(BASM_PRE) = 0));
                if(status = BASM_OK)
                {
                    basmi_wbegin(BASM_BAI, BAI_K_ADDR);
                    basmi_w8(BASM_BAI, result - PRE_EV_CODE);
                    basmi_w16(BASM_BAI, pre_value(BASM_PRE));
                    status <- basmi_wend(BASM_BAI);
                }
            }
        }
    }

    pre_close(BASM_PRE);
    if(status = BASM_OK)
    {
        status <- basmi_wfinish(BASM_BAI);
    }
    else
    {
        basmi_close(BASM_BAI);
    }
    if(status != BASM_OK)
    {
        basmi_delete(drive, BASM_OUT);
    }
    return status;
}

byte main()
{
    word Pargs;
    byte drive;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        basm_usage();
        return 0;
    }

    drive <- argfile(Pargs, BASM_NAME);
    memcpy("BAS", BASM_NAME + 8, 3);
    memcpy(BASM_NAME, BASM_OUT, 11);
    memcpy("BAI", BASM_OUT + 8, 3);
    poke8(BASM_NAME + 11, NULLCHAR);
    poke8(BASM_OUT + 11, NULLCHAR);

    basm_pass(drive);
}
