#include bcc2.h
#link stdio

#code 0x6000
#heap 0xd800

#include std.b
#include bdosh.b
#include strings.b
#include bdostls.b
#include bdosargs.b
#include bdioh.h
#include stdio.h

byte bcc2_usage()
{
    printusage("bcc2: compile the token stream NAME.TOK to the IR NAME.IR"
        " (pass 2)",
        "usage: bcc2 [d:]name", 0);
}

byte bcc2_putcount(word P)
{
    //prints a counted name (length, characters)
    byte n;

    n <- peek8(P);
    while(n)
    {
        P <- P + 1;
        putc(peek8(P));
        n <- n - 1;
    }
}

byte bcc2_say(word Pkind, word Ptext)
{
    //prints "NAME.EXT:line:", Pkind (" error: " or " warning: "), Ptext and the
    //name of BCC2_SAYID for the current token
    word id;

    bcc2_putcount(BCC2_FILE);
    putc(':');
    putdecw(#(BCC2_LINE));
    putc(':');
    puts(Pkind);
    puts(Ptext);
    id <- #(BCC2_SAYID);
    if(id)
    {
        putc(' ');
        bcc2_putcount(bcc2_name(id - 1));
    }
    putnl();
}

byte bcc2_fail(word Ptext)
{
    //prints the first error only; the compile stops (bcc2_next returns 0 from
    //now on)
    if(peek8(BCC2_FAILED) = 0)
    {
        bcc2_say(" error: ", Ptext);
    }
    poke8(BCC2_FAILED, 1);
    return BCC2_ERR;
}

byte bcc2_failn(word Ptext, word id)
{
    //an error that names identifier id
    poke16(BCC2_SAYID, id + 1);
    return bcc2_fail(Ptext);
}

byte bcc2_warn(word Ptext, word id)
{
    //a warning that names identifier id; the compile goes on
    poke16(BCC2_SAYID, id + 1);
    bcc2_say(" warning: ", Ptext);
    poke16(BCC2_SAYID, 0);
}

byte bcc2_drive(byte on)
{
    //selects the drive of the files silently (on) or the active drive again
    //(off), around each bdio file call
    byte active;
    byte target;

    active <- bdio_getdrive();
    target <- active;
    if(on)
    {
        target <- peek8(BCC2_DRIVE);
    }
    if(peek8(BCC2_DRIVE) != active)
    {
        bdio_setdrive(target, TRUE);
    }
}

byte bcc2_get()
{
    //the next byte of the .TOK, 0 after an error
    word got;
    byte pos;

    if(peek8(BCC2_FAILED))
    {
        return 0;
    }
    pos <- peek8(BCC2_INPOS);
    if(pos = peek8(BCC2_INEND))
    {
        bcc2_drive(1);
        got <- bdio_fbinbufread(peek8(BCC2_IH), BCC2_IN, BCC2_INLEN);
        bcc2_drive(0);
        if((got = 0) || (got > BCC2_INLEN))
        {
            bcc2_fail("unexpected end of file");
            return 0;
        }
        poke8(BCC2_INEND, got);
        pos <- 0;
    }
    poke8(BCC2_INPOS, pos + 1);
    return peek8(BCC2_IN + pos);
}

word bcc2_get16()
{
    //big-endian, as both formats have it
    word value;

    value <- bcc2_get() << 8;
    return value | bcc2_get();
}

byte bcc2_getn(word Pdest, word len)
{
    while(len)
    {
        poke8(Pdest, bcc2_get());
        Pdest <- Pdest + 1;
        len <- len - 1;
    }
}

byte bcc2_flush()
{
    //writes the bytes in BCC2_OBUF to the .IR (nothing after an error)
    word len;

    len <- peek8(BCC2_OPOS);
    poke8(BCC2_OPOS, 0);
    if(len && (peek8(BCC2_FAILED) = 0))
    {
        bcc2_drive(1);
        len <- len - bdio_fbinbufwrite(peek8(BCC2_OH), BCC2_OBUF, len);
        bcc2_drive(0);
        if(len)
        {
            return bcc2_fail("disc full");
        }
    }
    return BCC2_OK;
}

byte bcc2_put(byte value)
{
    byte pos;

    pos <- peek8(BCC2_OPOS);
    poke8(BCC2_OBUF + pos, value);
    pos <- pos + 1;
    poke8(BCC2_OPOS, pos);
    if(pos = BCC2_OBUFLEN)
    {
        return bcc2_flush();
    }
    return BCC2_OK;
}

byte bcc2_put16(word value)
{
    bcc2_put(value >> 8);
    return bcc2_put(value & 0xff);
}

byte bcc2_putn(word Psrc, word len)
{
    while(len)
    {
        bcc2_put(peek8(Psrc));
        Psrc <- Psrc + 1;
        len <- len - 1;
    }
    return BCC2_OK;
}

byte bcc2_op16(byte code, word value)
{
    //an op with one 16-bit payload
    bcc2_put(code);
    return bcc2_put16(value);
}

byte bcc2_file()
{
    //a FILE marker: the file of the next tokens; BCC2_INMAIN 1 when it is the
    //main file
    byte len;

    len <- bcc2_get();
    if((len = 0) || (len > BCC2_FILEMAX))
    {
        return bcc2_fail("bad token file");
    }
    poke8(BCC2_FILE, len);
    bcc2_getn(BCC2_FILE + 1, len);
    poke8(BCC2_INMAIN, 0);
    if(strncmp(BCC2_FILE, BCC2_MAIN, len + 1) = STRCMP_EQ)
    {
        poke8(BCC2_INMAIN, 1);
    }
    return BCC2_OK;
}

byte bcc2_next()
{
    //the next token (see bcc2.h), 0 at the end of the stream and after an error
    word code;
    word n;
    word P;
    word Plimits;

    if(peek8(BCC2_BACK))
    {
        poke8(BCC2_BACK, 0);
        return peek8(BCC2_TOK);
    }
    n <- #(BCC2_PEND);
    poke16(BCC2_PEND, 0);
    while(n && (peek8(BCC2_FAILED) = 0))
    {
        bcc2_get();
        n <- n - 1;
    }
    code <- bcc2_get();
    while((code = BCC2_T_LINE) || (code = BCC2_T_FILE))
    {
        if(code = BCC2_T_LINE)
        {
            poke16(BCC2_LINE, bcc2_get16());
        }
        else
        {
            bcc2_file();
        }
        code <- bcc2_get();
    }
    if(code >= BCC2_T_ID)
    {
        n <- code - BCC2_T_ID;
        code <- BCC2_T_IDW;
    }
    else
    {
        if(code = BCC2_T_IDW)
        {
            n <- bcc2_get16();
        }
    }
    if(code = BCC2_T_IDW)
    {
        code <- BCC2_T_ID;
        if(n >= #(BCC2_IDNEXT))
        {
            bcc2_fail("bad token file");
        }
    }
    if(code = BCC2_T_NEWID)
    {
        //appends the name to the identifier table
        code <- BCC2_T_ID;
        n <- #(BCC2_IDNEXT);
        P <- BCC2_NAMES + (#(BCC2_NAMEUSED));
        Plimits <- bcc2_get();
        if((n >= BCC2_IDMAX) ||
            ((P + Plimits + 1) > (BCC2_NAMES + BCC2_NAMESLEN)))
        {
            bcc2_fail("identifier table full");
        }
        else
        {
            poke8(P, Plimits);
            bcc2_getn(P + 1, Plimits);
            poke16(BCC2_IDX + (n << 1), P);
            poke16(BCC2_NAMEUSED, (P - BCC2_NAMES) + Plimits + 1);
            poke16(BCC2_IDNEXT, n + 1);
        }
    }
    if(code = BCC2_T_NUM)
    {
        n <- bcc2_get16();
    }
    if(code = BCC2_T_STR)
    {
        n <- bcc2_get();
        poke16(BCC2_PEND, n);
    }
    if(code = BCC2_T_STRW)
    {
        code <- BCC2_T_STR;
        n <- bcc2_get16();
        poke16(BCC2_PEND, n);
    }
    if(code = BCC2_T_LINK)
    {
        n <- bcc2_get();
        poke8(BCC2_TEXT, n);
        bcc2_getn(BCC2_TEXT + 1, n);
    }
    if(code = BCC2_T_ADDR)
    {
        poke8(BCC2_KIND, bcc2_get());
        n <- bcc2_get16();
    }
    if((code > BCC2_T_STRW) && (code < BCC2_T_ID))
    {
        //keywords 10-16, punctuation 20-28, unary 30-32, binary 40-50 (C25)
        Plimits <- "682?0";
        if((code < 0x10) || (code > 0x50))
        {
            bcc2_fail("bad token file");
        }
        else
        {
            if((code & 0x0f) > (peek8(Plimits + (code >> 4) - 1) - '0'))
            {
                bcc2_fail("bad token file");
            }
        }
    }
    if(peek8(BCC2_FAILED))
    {
        code <- BCC2_T_EOF;
    }
    poke16(BCC2_VAL, n);
    poke8(BCC2_TOK, code);
    return code;
}

byte bcc2_unget()
{
    //the next bcc2_next returns the current token again
    poke8(BCC2_BACK, 1);
}

word bcc2_name(word id)
{
    //the name (length, characters) of identifier id
    return #(BCC2_IDX + (id << 1));
}

byte bcc2_head()
{
    //a function head after its type: name ( params ) [;] [***] [;], then {
    //(BCC2_FL_BODY) or the next token (given
    //back); sets BCC2_HID, BCC2_HN, BCC2_HTYPES, BCC2_HPAR and BCC2_HFLAGS
    word P;
    word types;
    word bit;
    byte t;
    byte n;
    byte j;
    byte first;
    byte flags;

    if(bcc2_next() != BCC2_T_ID)
    {
        return bcc2_fail("unexpected token");
    }
    poke16(BCC2_HID, #(BCC2_VAL));
    //a first declaration is checked here, at its own tokens (bcc2_function adds
    //its entry after the lookahead)
    first <- peek8(BCC2_IDFN + #(BCC2_VAL)) = 0;
    if(first && (peek8(BCC2_NFUNC) = BCC2_FMAX))
    {
        return bcc2_fail("function table full");
    }
    flags <- peek8(BCC2_INMAIN);
    P <- bcc2_name(#(BCC2_VAL));
    if((peek8(P) = 4) && (strncmp(P + 1, "main", 4) = STRCMP_EQ))
    {
        flags <- BCC2_FL_GLOBAL;
    }
    if(bcc2_next() != BCC2_S_LPAR)
    {
        return bcc2_fail("variable outside a function");
    }
    n <- 0;
    types <- 0;
    bit <- 1;
    t <- bcc2_next();
    if(t != BCC2_S_RPAR)
    {
        bcc2_unget();
        t <- BCC2_S_COMMA;
        while(t = BCC2_S_COMMA)
        {
            t <- bcc2_next();
            if(t = BCC2_S_WORD)
            {
                types <- types | bit;
            }
            if(((t != BCC2_S_WORD) && (t != BCC2_S_BYTE)) ||
                (bcc2_next() != BCC2_T_ID))
            {
                return bcc2_fail("unexpected token");
            }
            if(n = BCC2_PMAX)
            {
                return bcc2_fail("too many parameters");
            }
            if(first)
            {
                j <- 0;
                while(j < n)
                {
                    if(#(BCC2_HPAR + (j << 1)) = #(BCC2_VAL))
                    {
                        return bcc2_failn("duplicate parameter", #(BCC2_VAL));
                    }
                    j <- j + 1;
                }
                if((#(BCC2_POOLUSED) + n) = BCC2_POOLLEN)
                {
                    return bcc2_fail("parameter table full");
                }
            }
            poke16(BCC2_HPAR + (n << 1), #(BCC2_VAL));
            n <- n + 1;
            bit <- bit << 1;
            t <- bcc2_next();
        }
        if(t != BCC2_S_RPAR)
        {
            return bcc2_fail("unexpected token");
        }
    }
    t <- bcc2_next();
    if(t = BCC2_S_SEMI)
    {
        t <- bcc2_next();
    }
    if(t = BCC2_S_STAR3)
    {
        flags <- flags | BCC2_FL_STAR;
        t <- bcc2_next();
    }
    if(t = BCC2_S_SEMI)
    {
        t <- bcc2_next();
    }
    if(t = BCC2_S_LBRACE)
    {
        flags <- flags | BCC2_FL_BODY;
    }
    else
    {
        bcc2_unget();
    }
    poke8(BCC2_HN, n);
    poke16(BCC2_HTYPES, types);
    poke8(BCC2_HFLAGS, flags);
    return BCC2_OK;
}

word bcc2_skip(word live)
{
    //read 1: skips a block up to its closing brace; returns the frame
    //high-water mark (host frame_high_water)
    word high;
    word inner;
    byte t;

    high <- live;
    t <- bcc2_next();
    while(t != BCC2_S_RBRACE)
    {
        if(t = BCC2_T_EOF)
        {
            bcc2_fail("unexpected end of file");
            return high;
        }
        if(t = BCC2_S_LBRACE)
        {
            inner <- bcc2_skip(live);
            if(inner > high)
            {
                high <- inner;
            }
        }
        if(t = BCC2_S_WORD)
        {
            live <- live + 2;
        }
        if(t = BCC2_S_BYTE)
        {
            live <- live + 1;
        }
        if(live > high)
        {
            high <- live;
        }
        t <- bcc2_next();
    }
    return high;
}

byte bcc2_expect(byte t)
{
    if(bcc2_next() != t)
    {
        return bcc2_fail("unexpected token");
    }
    return BCC2_OK;
}

word bcc2_node(byte kind, word a, word b)
{
    //a new node of the expression arena (after an error: the first node again,
    //the compile stops anyway)
    word N;

    N <- #(BCC2_NTOP);
    if(N = (BCC2_NODES + BCC2_NODESLEN))
    {
        bcc2_fail("expression too long");
        N <- BCC2_NODES;
    }
    else
    {
        poke16(BCC2_NTOP, N + BCC2_N_LEN);
    }
    poke8(N, kind);
    poke8(N + 1, 0);
    poke16(N + 2, a);
    poke16(N + 4, b);
    return N;
}

word bcc2_unary()
{
    //a unary operator and its operand, or a term: ( expression ), number,
    //string, variable or call
    word N;
    word P;
    word n;
    byte t;

    bcc2_deeper(1);
    N <- 0;
    t <- bcc2_next();
    n <- #(BCC2_VAL);
    if((t >= BCC2_U_HASH) && (t <= BCC2_U_INV))
    {
        N <- bcc2_node(t, bcc2_unary(), 0);
    }
    if(t = BCC2_S_LPAR)
    {
        N <- bcc2_expr(1, 0);
        bcc2_expect(BCC2_S_RPAR);
    }
    if(t = BCC2_T_NUM)
    {
        N <- bcc2_node(t, n, 0);
    }
    if(t = BCC2_T_STR)
    {
        P <- #(BCC2_STOP);
        if(n > ((BCC2_STRS + BCC2_STRSLEN) - P))
        {
            bcc2_fail("expression too long");
        }
        else
        {
            bcc2_getn(P, n);
            poke16(BCC2_PEND, 0);
            poke16(BCC2_STOP, P + n);
        }
        N <- bcc2_node(t, P, n);
    }
    if(t = BCC2_T_ID)
    {
        N <- bcc2_idterm(n);
    }
    if(N = 0)
    {
        bcc2_fail("unexpected token");
        N <- BCC2_NODES;
    }
    bcc2_deeper(0xff);
    return N;
}

word bcc2_idterm(word id)
{
    //a variable or a call; the identifier id was the last token
    word N;
    word A;
    word T;
    word E;
    word line;
    byte fn;
    byte n;
    byte t;

    line <- #(BCC2_LINE);
    if(bcc2_next() != BCC2_S_LPAR)
    {
        bcc2_unget();
        return bcc2_node(BCC2_T_ID, id, line);
    }
    fn <- peek8(BCC2_IDFN + id);
    if(fn = 0)
    {
        bcc2_failn("undeclared function", id);
        return BCC2_NODES;
    }
    fn <- fn - 1;
    N <- bcc2_node(BCC2_S_LPAR, fn, 0);
    T <- N;
    n <- 0;
    t <- bcc2_next();
    if(t != BCC2_S_RPAR)
    {
        bcc2_unget();
        t <- BCC2_S_COMMA;
        while(t = BCC2_S_COMMA)
        {
            A <- bcc2_node(BCC2_S_COMMA, bcc2_expr(1, 0), 0);
            poke16(T + 4, A);
            T <- A;
            n <- n + 1;
            t <- bcc2_next();
        }
        if(t != BCC2_S_RPAR)
        {
            bcc2_fail("unexpected token");
        }
    }
    poke8(N + 1, n);
    //D7: more or fewer arguments than a non-variadic function has parameters is
    //an error
    E <- BCC2_FUNCS + (fn * BCC2_F_LEN);
    if((peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR) = 0)
    {
        if(n != peek8(E + BCC2_F_N))
        {
            bcc2_failn("wrong argument count for", id);
        }
    }
    return N;
}

word bcc2_expr(byte minp, word L)
{
    //precedence climbing (B 1.5, C24) from the left operand L (0: parse it); a
    //node of the level of the node before
    //it continues that chain (BCC2_N_CHAIN), as the host's EXPRESSION_BINARY
    //with more than one argument
    word R;
    byte t;
    byte p;
    byte last;

    if(L = 0)
    {
        L <- bcc2_unary();
    }
    last <- 0;
    t <- bcc2_next();
    while((t >= BCC2_B_MUL) && (t <= BCC2_B_NE))
    {
        //per operator: its level (low bits) and 0x40 when it is commutative
        p <- peek8("I99H8DC776666BAEE" + (t - BCC2_B_MUL)) & 0x0f;
        if(p < minp)
        {
            bcc2_unget();
            return L;
        }
        R <- bcc2_expr(p + 1, 0);
        L <- bcc2_node(t, L, R);
        if(p = last)
        {
            poke8(L + 1, BCC2_N_CHAIN);
        }
        last <- p;
        t <- bcc2_next();
    }
    bcc2_unget();
    return L;
}

word bcc2_find(word id)
{
    //the innermost local or parameter named id, 0 when there is none
    word E;

    E <- BCC2_LOC + (peek8(BCC2_NLOC) * BCC2_L_LEN);
    while(E != BCC2_LOC)
    {
        E <- E - BCC2_L_LEN;
        if(#(E) = id)
        {
            return E;
        }
    }
    return 0;
}

word bcc2_var(word id, word line)
{
    //the local of a variable use (an error at its line when there is none)
    word E;

    E <- bcc2_find(id);
    if(E = 0)
    {
        poke16(BCC2_LINE, line);
        bcc2_failn("undeclared variable", id);
        E <- BCC2_LOC;
    }
    return E;
}

byte bcc2_local(word id, byte w, byte param)
{
    //a parameter or local (w 1: word) at the next free slot of the current
    //scope (host Scope.add_variable)
    word E;
    byte n;

    E <- bcc2_find(id);
    if(E)
    {
        if(peek8(E + 5) = peek8(BCC2_DEPTH))
        {
            return bcc2_failn("duplicate variable", id);
        }
        //#212: a block's declaration that hides an outer one is a warning only
        if(peek8(BCC2_DEPTH) > 1)
        {
            if(peek8(E + 4) & BCC2_L_PARAM)
            {
                bcc2_warn("shadowing parameter", id);
            }
            else
            {
                bcc2_warn("shadowing variable", id);
            }
        }
    }
    n <- peek8(BCC2_NLOC);
    if(n = BCC2_LOCMAX)
    {
        return bcc2_fail("variable table full");
    }
    E <- BCC2_LOC + (n * BCC2_L_LEN);
    poke16(E, id);
    poke16(E + 2, #(BCC2_SOFF));
    poke8(E + 4, w | param);
    poke8(E + 5, peek8(BCC2_DEPTH));
    poke8(BCC2_NLOC, n + 1);
    poke16(BCC2_SOFF, #(BCC2_SOFF) + 1 + w);
    return BCC2_OK;
}

byte bcc2_isconst(word N)
{
    //host isTermWithConst: a number or a string (parentheses are no nodes)
    return (peek8(N) = BCC2_T_NUM) || (peek8(N) = BCC2_T_STR);
}

byte bcc2_leaf(word N, byte d)
{
    //a number (LDC / LDCD) or a string (LDS / LDSD) into csci (d 0) or straight
    //into dsdi (d 1)
    if(peek8(N) = BCC2_T_NUM)
    {
        return bcc2_op16(BCC2_I_LDC + d, #(N + 2));
    }
    bcc2_op16(BCC2_I_LDS + d, #(N + 4));
    return bcc2_putn(#(N + 2), #(N + 4));
}

byte bcc2_move(byte code, word n)
{
    //ENTER / LEAVE n, nothing for 0
    if(n)
    {
        bcc2_op16(code, n);
    }
}

byte bcc2_call(word N)
{
    //host EXPRESSION_CALL: a call scope at the frame end, moved past the bytes
    //an enclosing call already stored;
    //the hidden count of a variadic function, then each argument stored at its
    //parameter's offset
    word E;
    word A;
    word base;
    word sbase;
    word soff;
    word spend;
    word types;
    word off;
    byte skind;
    byte i;
    byte w;

    E <- BCC2_FUNCS + (#(N + 2) * BCC2_F_LEN);
    sbase <- #(BCC2_SBASE);
    soff <- #(BCC2_SOFF);
    spend <- #(BCC2_SPEND);
    skind <- peek8(BCC2_SKIND);
    base <- sbase;
    if(skind)
    {
        base <- (sbase + soff) - spend;
    }
    bcc2_move(BCC2_I_ENTER, base - sbase);
    poke16(BCC2_SBASE, base);
    poke16(BCC2_SOFF, 0);
    poke8(BCC2_SKIND, 1);
    if(peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR)
    {
        bcc2_op16(BCC2_I_LDC, peek8(N + 1));
        bcc2_op16(BCC2_I_STVB + 1, 0);
        poke16(BCC2_SOFF, 2);
    }
    types <- #(E + BCC2_F_TYPES);
    A <- #(N + 4);
    i <- 0;
    while(A)
    {
        //an argument past the parameters (variadic) is a word
        w <- 1;
        if(i < peek8(E + BCC2_F_N))
        {
            w <- types & 1;
            types <- types >> 1;
        }
        off <- #(BCC2_SOFF);
        poke16(BCC2_SOFF, off + 1 + w);
        poke16(BCC2_SPEND, 1 + w);
        bcc2_emit(#(A + 2), 0);
        poke16(BCC2_SPEND, 0);
        bcc2_op16(BCC2_I_STVB + w, off);
        A <- #(A + 4);
        i <- i + 1;
    }
    bcc2_op16(BCC2_I_CALL, #(N + 2));
    poke16(BCC2_SBASE, sbase);
    poke16(BCC2_SOFF, soff);
    poke16(BCC2_SPEND, spend);
    poke8(BCC2_SKIND, skind);
    return bcc2_move(BCC2_I_LEAVE, base - sbase);
}

byte bcc2_emit(word N, byte mode)
{
    //host Instruction.emit of node N: mode 0 the value, 1 only its truth (an
    //operand of && / || / !), 2 a condition
    word L;
    word R;
    word E;
    byte k;
    byte op;
    byte sub;

    if(peek8(BCC2_FAILED))
    {
        return BCC2_ERR;
    }
    k <- peek8(N);
    L <- #(N + 2);
    R <- #(N + 4);
    if(bcc2_isconst(N))
    {
        return bcc2_leaf(N, 0);
    }
    if(k = BCC2_T_ID)
    {
        E <- bcc2_var(L, R);
        return bcc2_op16(BCC2_I_LDVB + (peek8(E + 4) & 1),
            #(E + 2) - #(BCC2_SBASE));
    }
    if(k = BCC2_S_LPAR)
    {
        return bcc2_call(N);
    }
    if(k = BCC2_U_HASH)
    {
        if(bcc2_isconst(L))
        {
            bcc2_leaf(L, 1);
            return bcc2_put(BCC2_I_PEEK);
        }
        bcc2_emit(L, 0);
        return bcc2_put(BCC2_I_DEREF);
    }
    if(k = BCC2_U_NOT)
    {
        bcc2_emit(L, 1);
        return bcc2_put(BCC2_I_NOT);
    }
    if(k = BCC2_U_INV)
    {
        bcc2_emit(L, 0);
        return bcc2_put(BCC2_I_INV);
    }
    //a binary operator k: = / != with a constant left operand is swapped (#213
    //D2)
    if(((k = BCC2_B_EQ) || (k = BCC2_B_NE)) && bcc2_isconst(L) &&
        (bcc2_isconst(R) = 0))
    {
        bcc2_emit(R, 0);
        bcc2_leaf(L, 1);
        return bcc2_put(k);
    }
    sub <- (k = BCC2_B_AND) || (k = BCC2_B_OR);
    bcc2_emit(L, sub);
    if(bcc2_isconst(R))
    {
        bcc2_leaf(R, 1);
    }
    else
    {
        bcc2_put(BCC2_I_PUSH);
        if(peek8("I99H8DC776666BAEE" + (k - BCC2_B_MUL)) & 0x40)
        {
            bcc2_emit(R, sub);
            bcc2_put(BCC2_I_POPD);
        }
        else
        {
            bcc2_emit(R, 0);
            bcc2_put(BCC2_I_SWAP);
        }
    }
    if((mode = 2) && (k = BCC2_B_AND))
    {
        return bcc2_put(BCC2_I_ANDF);
    }
    op <- k;
    //a divisor that may be 0 is the checked routine (#136, C23)
    if((k = BCC2_B_DIV) || (k = BCC2_B_MOD))
    {
        if((bcc2_isconst(R) = 0) || ((peek8(R) = BCC2_T_NUM) && (#(R + 2) = 0)))
        {
            op <- k + (BCC2_I_DIVC - BCC2_B_DIV);
        }
    }
    if((peek8(R) = BCC2_T_NUM) && (#(R + 2) = 0))
    {
        if(k = BCC2_B_GE)
        {
            op <- BCC2_I_GEZ;
        }
        if(k = BCC2_B_NE)
        {
            op <- BCC2_I_NEZ;
        }
        if(k = BCC2_B_GT)
        {
            op <- BCC2_I_GTZ;
        }
    }
    bcc2_put(op);
    if((k = BCC2_B_OR) && (mode = 0))
    {
        bcc2_put(BCC2_I_ORV);
    }
    return BCC2_OK;
}

byte bcc2_cmp(word L, byte k, word R)
{
    //host emit_compare_condition: L k R as one 16-bit sub; returns the jump op
    //to the false label (0: none)
    word T;
    word v;
    byte j;
    byte num;
    byte swapped;

    if(bcc2_isconst(L) && (bcc2_isconst(R) = 0))
    {
        T <- L;
        L <- R;
        R <- T;
        if((k >= BCC2_B_LE) && (k <= BCC2_B_LT))
        {
            k <- peek8("JILK" + (k - BCC2_B_LE));
        }
    }
    bcc2_emit(L, 0);
    num <- peek8(R) = BCC2_T_NUM;
    v <- #(R + 2);
    if(num && (v = 0) && (k != BCC2_B_LT))
    {
        if(k = BCC2_B_GE)
        {
            return 0;
        }
        bcc2_put(BCC2_I_TEST);
        if((k = BCC2_B_EQ) || (k = BCC2_B_LE))
        {
            return BCC2_I_JZ + 1;
        }
        return BCC2_I_JZ;
    }
    //the jump per operator (<= >= > < && || = !=), JZ + n - 1
    j <- peek8("33440021" + (k - BCC2_B_LE)) + (BCC2_I_JZ - '1');
    swapped <- (k = BCC2_B_GT) || (k = BCC2_B_LE);
    if(num && ((swapped = 0) || (v != 0xffff)))
    {
        if(swapped)
        {
            //L > k is L >= k + 1, L <= k is L < k + 1
            v <- v + 1;
            j <- ((2 * BCC2_I_JZ) + 5) - j;
        }
        bcc2_op16(BCC2_I_CMPK, v);
        return j;
    }
    if(bcc2_isconst(R))
    {
        bcc2_leaf(R, 1);
    }
    else
    {
        bcc2_put(BCC2_I_PUSH);
        bcc2_emit(R, 0);
        bcc2_put(BCC2_I_POPD);
        swapped <- 1 - swapped;
    }
    bcc2_put(BCC2_I_CMP + swapped);
    return j;
}

byte bcc2_cond(word N, byte neg)
{
    //host emit_condition: N as a condition (neg: inverted); returns the jump op
    //to the false label (0: none)
    byte k;
    byte j;

    if(peek8(BCC2_FAILED))
    {
        return 0;
    }
    k <- peek8(N);
    if(k = BCC2_U_NOT)
    {
        return bcc2_cond(#(N + 2), neg = 0);
    }
    j <- BCC2_I_JZ;
    if((((k >= BCC2_B_LE) && (k <= BCC2_B_LT)) || (k = BCC2_B_EQ) ||
        (k = BCC2_B_NE)) && (peek8(N + 1) = 0))
    {
        j <- bcc2_cmp(#(N + 2), k, #(N + 4));
    }
    else
    {
        if((k = BCC2_B_AND) || (k = BCC2_B_OR))
        {
            bcc2_emit(N, 2);
        }
        else
        {
            bcc2_emit(N, 0);
            bcc2_put(BCC2_I_TEST);
        }
    }
    if(neg)
    {
        //JZ <-> JNZ, JC <-> JNC, none <-> JMP
        if(j = 0)
        {
            return BCC2_I_JMP;
        }
        if(j = BCC2_I_JMP)
        {
            return 0;
        }
        if(j & 1)
        {
            return j + 1;
        }
        return j - 1;
    }
    return j;
}

word bcc2_label()
{
    //the next label number of the module
    word L;

    L <- #(BCC2_LABEL);
    poke16(BCC2_LABEL, L + 1);
    return L;
}

byte bcc2_asm()
{
    //raw asm item, ...; (the asm was read): items 00 byte, 01 :name, 02
    //hi(:name), 03 lo(:name), kept in the arena;
    //a SYMA before the ASMB for each label not seen before
    word P;
    word E;
    word v;
    byte t;
    byte kind;
    byte n;

    E <- BCC2_NODES;
    t <- BCC2_S_COMMA;
    while(t = BCC2_S_COMMA)
    {
        t <- bcc2_next();
        kind <- 0;
        if(t = BCC2_T_ID)
        {
            //hi( or lo(
            kind <- 9;
            P <- bcc2_name(#(BCC2_VAL));
            if(peek8(P) = 2)
            {
                if((peek8(P + 1) = 'h') && (peek8(P + 2) = 'i'))
                {
                    kind <- 1;
                }
                if((peek8(P + 1) = 'l') && (peek8(P + 2) = 'o'))
                {
                    kind <- 2;
                }
            }
            if(bcc2_next() != BCC2_S_LPAR)
            {
                kind <- 9;
            }
            t <- bcc2_next();
        }
        v <- #(BCC2_VAL);
        if(t = BCC2_S_COLON)
        {
            kind <- kind + 1;
            if(bcc2_next() != BCC2_T_ID)
            {
                kind <- 9;
            }
            v <- #(BCC2_VAL);
            if((kind = 2) || (kind = 3))
            {
                if(bcc2_next() != BCC2_S_RPAR)
                {
                    kind <- 9;
                }
            }
        }
        else
        {
            if((t != BCC2_T_NUM) || kind)
            {
                kind <- 9;
            }
            else
            {
                if(v > 255)
                {
                    return bcc2_fail("raw asm byte above 255");
                }
            }
        }
        if(kind > 3)
        {
            return bcc2_fail("unknown raw asm item");
        }
        if(E = (BCC2_NODES + BCC2_NODESLEN))
        {
            return bcc2_fail("raw asm too long");
        }
        poke8(E, kind);
        poke16(E + 1, v);
        E <- E + 3;
        t <- bcc2_next();
    }
    if(t != BCC2_S_SEMI)
    {
        return bcc2_fail("unexpected token");
    }
    P <- BCC2_NODES;
    while(P != E)
    {
        v <- #(P + 1);
        if(peek8(P) && (peek8(BCC2_IDSY + v) = 0))
        {
            n <- peek8(BCC2_NSYMA);
            if(n = 0xff)
            {
                return bcc2_fail("label table full");
            }
            poke8(BCC2_NSYMA, n + 1);
            poke8(BCC2_IDSY + v, n + 1);
            bcc2_put(BCC2_I_SYMA);
            bcc2_putn(bcc2_name(v), peek8(bcc2_name(v)) + 1);
        }
        P <- P + 3;
    }
    bcc2_put(BCC2_I_ASMB);
    bcc2_put((E - BCC2_NODES) / 3);
    P <- BCC2_NODES;
    while(P != E)
    {
        kind <- peek8(P);
        v <- #(P + 1);
        bcc2_put(kind);
        if(kind)
        {
            bcc2_put16((peek8(BCC2_NFUNC) + peek8(BCC2_IDSY + v)) - 1);
        }
        else
        {
            bcc2_put(v);
        }
        P <- P + 3;
    }
    return BCC2_OK;
}

byte bcc2_deeper(byte d)
{
    //the parser's recursion: d 1 one level deeper (an error past BCC2_NESTMAX),
    //d 0xff one level back
    byte n;

    n <- peek8(BCC2_NEST) + d;
    poke8(BCC2_NEST, n);
    if(n > BCC2_NESTMAX)
    {
        bcc2_fail("nesting too deep");
    }
}

byte bcc2_block()
{
    //a { } block (its { was read): a scope in the frame whose names and slots
    //are given back at its } (#212)
    word soff;
    byte nloc;

    soff <- #(BCC2_SOFF);
    nloc <- peek8(BCC2_NLOC);
    bcc2_deeper(1);
    poke8(BCC2_DEPTH, peek8(BCC2_DEPTH) + 1);
    bcc2_body();
    poke8(BCC2_DEPTH, peek8(BCC2_DEPTH) - 1);
    bcc2_deeper(0xff);
    poke16(BCC2_SOFF, soff);
    poke8(BCC2_NLOC, nloc);
}

byte bcc2_statement()
{
    //read 2: one statement, its first token is the current one; returns 1 for a
    //return, else 0
    word N;
    word E;
    word id;
    word L;
    word L2;
    byte t;
    byte w;

    poke16(BCC2_NTOP, BCC2_NODES);
    poke16(BCC2_STOP, BCC2_STRS);
    t <- peek8(BCC2_TOK);
    id <- #(BCC2_VAL);
    if((t = BCC2_S_WORD) || (t = BCC2_S_BYTE))
    {
        if(bcc2_next() = BCC2_T_ID)
        {
            bcc2_local(#(BCC2_VAL), t = BCC2_S_WORD, 0);
        }
        else
        {
            bcc2_fail("unexpected token");
        }
        bcc2_expect(BCC2_S_SEMI);
        return 0;
    }
    if(t = BCC2_S_IF)
    {
        bcc2_expect(BCC2_S_LPAR);
        N <- bcc2_expr(1, 0);
        bcc2_expect(BCC2_S_RPAR);
        w <- bcc2_cond(N, 0);
        L <- bcc2_label();
        if(w)
        {
            bcc2_op16(w, L);
        }
        bcc2_expect(BCC2_S_LBRACE);
        bcc2_block();
        if(bcc2_next() = BCC2_S_ELSE)
        {
            L2 <- bcc2_label();
            bcc2_op16(BCC2_I_JMP, L2);
            bcc2_op16(BCC2_I_LABEL, L);
            L <- L2;
            if(bcc2_next() = BCC2_S_LBRACE)
            {
                bcc2_block();
            }
            else
            {
                bcc2_statement();
            }
        }
        else
        {
            bcc2_unget();
        }
        bcc2_op16(BCC2_I_LABEL, L);
        return 0;
    }
    if(t = BCC2_S_WHILE)
    {
        L <- bcc2_label();
        L2 <- bcc2_label();
        bcc2_op16(BCC2_I_LABEL, L);
        bcc2_expect(BCC2_S_LPAR);
        N <- bcc2_expr(1, 0);
        bcc2_expect(BCC2_S_RPAR);
        w <- bcc2_cond(N, 0);
        if(w)
        {
            bcc2_op16(w, L2);
        }
        bcc2_expect(BCC2_S_LBRACE);
        bcc2_block();
        bcc2_op16(BCC2_I_JMP, L);
        bcc2_op16(BCC2_I_LABEL, L2);
        return 0;
    }
    if(t = BCC2_S_ASM)
    {
        bcc2_asm();
        return 0;
    }
    w <- 0;
    N <- 0;
    if(t = BCC2_S_RETURN)
    {
        w <- 1;
    }
    else
    {
        if(t = BCC2_T_ID)
        {
            L <- #(BCC2_LINE);
            if(bcc2_next() = BCC2_S_ASSIGN)
            {
                //x <- expression;
                E <- bcc2_var(id, L);
                w <- 2;
            }
            else
            {
                bcc2_unget();
                N <- bcc2_idterm(id);
            }
        }
        else
        {
            bcc2_unget();
        }
    }
    N <- bcc2_expr(1, N);
    bcc2_expect(BCC2_S_SEMI);
    bcc2_emit(N, 0);
    if(w = 2)
    {
        bcc2_op16(BCC2_I_STVB + (peek8(E + 4) & 1), #(E + 2));
        return 0;
    }
    if(w)
    {
        //return: the frame's LEAVE (block scopes are in the frame, a return is
        //never in a call scope)
        bcc2_move(BCC2_I_LEAVE, #(BCC2_FRAME));
        bcc2_put(BCC2_I_RET);
    }
    return w;
}

byte bcc2_body()
{
    //read 2: the statements of a body or block up to its closing brace;
    //BCC2_RETLAST tells whether the last was a return
    byte t;

    t <- bcc2_next();
    while((t != BCC2_S_RBRACE) && (peek8(BCC2_FAILED) = 0))
    {
        poke8(BCC2_RETLAST, bcc2_statement());
        t <- bcc2_next();
    }
}

byte bcc2_function()
{
    //a function head and its body: read 1 adds the entry (and its parameter
    //names), the frame size; read 2 writes
    //the body's ops
    word E;
    word P;
    word frame;
    word types;
    word id;
    byte n;
    byte i;

    if(bcc2_head() != BCC2_OK)
    {
        return BCC2_ERR;
    }
    id <- #(BCC2_HID);
    n <- peek8(BCC2_IDFN + id);
    if(n = 0)
    {
        //bcc2_head has checked the table room and the parameter names
        n <- peek8(BCC2_NFUNC);
        E <- BCC2_FUNCS + (n * BCC2_F_LEN);
        poke16(E + BCC2_F_ID, id);
        poke8(E + BCC2_F_FLAGS, peek8(BCC2_HFLAGS) & BCC2_FL_STAR);
        poke8(E + BCC2_F_N, peek8(BCC2_HN));
        poke16(E + BCC2_F_TYPES, #(BCC2_HTYPES));
        n <- n + 1;
        poke8(BCC2_NFUNC, n);
        poke8(BCC2_IDFN + id, n);
        //the parameter names of this first declaration, each one once (checked
        //by bcc2_head)
        P <- BCC2_POOL + #(BCC2_POOLUSED);
        i <- 0;
        while(i < peek8(BCC2_HN))
        {
            poke8(P + i, #(BCC2_HPAR + (i << 1)));
            i <- i + 1;
        }
        poke16(BCC2_POOLUSED, (P + i) - BCC2_POOL);
    }
    if((peek8(BCC2_HFLAGS) & BCC2_FL_BODY) = 0)
    {
        return BCC2_OK;
    }
    n <- n - 1;
    E <- BCC2_FUNCS + (n * BCC2_F_LEN);
    types <- #(E + BCC2_F_TYPES);
    if(peek8(BCC2_READ) = 0)
    {
        //the frame: the hidden count word of a variadic function and the
        //parameters of the first declaration
        frame <- 0;
        if(peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR)
        {
            frame <- 2;
        }
        id <- peek8(E + BCC2_F_N);
        while(id)
        {
            frame <- frame + 1 + (types & 1);
            types <- types >> 1;
            id <- id - 1;
        }
        poke16(E + BCC2_F_FRAME, bcc2_skip(frame));
        return BCC2_OK;
    }
    bcc2_put(BCC2_I_FUNC);
    bcc2_put16(n);
    bcc2_put(peek8(BCC2_HFLAGS) & BCC2_FL_GLOBAL);
    frame <- #(E + BCC2_F_FRAME);
    poke16(BCC2_FRAME, frame);
    bcc2_move(BCC2_I_ENTER, frame);
    //the frame scope: the hidden count word, the parameters (offsets from 0 -
    //frame up), then the locals
    poke16(BCC2_SBASE, 0);
    poke16(BCC2_SOFF, 0 - frame);
    poke8(BCC2_SKIND, 0);
    poke8(BCC2_NLOC, 0);
    poke8(BCC2_DEPTH, 1);
    if(peek8(E + BCC2_F_FLAGS) & BCC2_FL_STAR)
    {
        bcc2_local(0xffff, 1, BCC2_L_PARAM);
    }
    P <- BCC2_POOL;
    while(E != BCC2_FUNCS)
    {
        E <- E - BCC2_F_LEN;
        P <- P + peek8(E + BCC2_F_N);
    }
    i <- peek8(BCC2_FUNCS + (n * BCC2_F_LEN) + BCC2_F_N);
    while(i)
    {
        bcc2_local(peek8(P), types & 1, BCC2_L_PARAM);
        types <- types >> 1;
        P <- P + 1;
        i <- i - 1;
    }
    poke8(BCC2_RETLAST, 0);
    bcc2_body();
    if(peek8(BCC2_RETLAST) = 0)
    {
        bcc2_move(BCC2_I_LEAVE, frame);
        bcc2_put(BCC2_I_RET);
    }
    return bcc2_put(BCC2_I_ENDF);
}

byte bcc2_read()
{
    //one read of the open .TOK after its header, closed at the end: read 1
    //(BCC2_READ 0) or read 2 (1)
    byte t;

    poke16(BCC2_IDNEXT, 0);
    poke16(BCC2_NAMEUSED, 0);
    t <- bcc2_next();
    while(t)
    {
        if(t = BCC2_T_LINK)
        {
            if(peek8(BCC2_READ) = 0)
            {
                bcc2_put(BCC2_I_LINK);
                bcc2_putn(BCC2_TEXT, peek8(BCC2_TEXT) + 1);
            }
        }
        else
        {
            if(t = BCC2_T_ADDR)
            {
                if(peek8(BCC2_READ) = 0)
                {
                    bcc2_put(BCC2_I_ADDR);
                    bcc2_put(peek8(BCC2_KIND));
                    bcc2_put16(#(BCC2_VAL));
                }
            }
            else
            {
                if((t = BCC2_S_WORD) || (t = BCC2_S_BYTE))
                {
                    bcc2_function();
                }
                else
                {
                    bcc2_fail("unexpected token");
                }
            }
        }
        t <- bcc2_next();
    }
    return bcc2_close();
}

byte bcc2_open()
{
    //opens NAME.TOK and checks its header 54 01
    byte handle;

    poke8(BCC2_INPOS, 0);
    poke8(BCC2_INEND, 0);
    poke8(BCC2_BACK, 0);
    poke16(BCC2_PEND, 0);
    bcc2_drive(1);
    handle <- bdio_fbinopenr(BCC2_NAME, BDIO_FOPEN_MODE_BUFFERED);
    bcc2_drive(0);
    if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
    {
        return bcc2_fail("file not found");
    }
    poke8(BCC2_IH, handle);
    poke8(BCC2_IOPEN, 1);
    if(bcc2_get() != 'T')
    {
        return bcc2_fail("not a token file of version 1");
    }
    if(bcc2_get() != 1)
    {
        return bcc2_fail("not a token file of version 1");
    }
    return BCC2_OK;
}

byte bcc2_close()
{
    //closes NAME.TOK; returns BCC2_OK, or BCC2_ERR after an error
    if(peek8(BCC2_IOPEN))
    {
        poke8(BCC2_IOPEN, 0);
        bcc2_drive(1);
        bdio_fclose(peek8(BCC2_IH));
        bcc2_drive(0);
    }
    if(peek8(BCC2_FAILED))
    {
        return BCC2_ERR;
    }
    return BCC2_OK;
}

byte bcc2_pass(byte drive)
{
    //the compile; prints ok, or an error after which no NAME.IR is left and
    //NAME.TOK stays
    word E;
    byte handle;

    poke8(BCC2_DRIVE, drive);
    if(bcc2_open() = BCC2_OK)
    {
        bcc2_drive(1);
        bdio_fdelete(BCC2_OUT);
        handle <- BDIO_FOPEN_FNAME_NOTFOUND;
        if(bdio_fcreate(BCC2_OUT,
            BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE) = BDIO_FCREATE_OK)
        {
            handle <- bdio_fbinopenw(BCC2_OUT, BDIO_FOPEN_MODE_BUFFERED);
        }
        bcc2_drive(0);
        if(handle >= BDIO_FOPEN_FNAME_NOTFOUND)
        {
            bcc2_fail("cannot create file");
        }
        else
        {
            poke8(BCC2_OH, handle);
            poke8(BCC2_OOPEN, 1);
            bcc2_put('I');
            bcc2_put(1);
            if(bcc2_read() = BCC2_OK)
            {
                //the main file is the one of the last FILE marker; one SYM per
                //function in table order
                memcpy(BCC2_FILE, BCC2_MAIN, BCC2_FILEMAX + 1);
                E <- BCC2_FUNCS;
                while(E < (BCC2_FUNCS + (peek8(BCC2_NFUNC) * BCC2_F_LEN)))
                {
                    bcc2_put(BCC2_I_SYM);
                    bcc2_putn(bcc2_name(#(E + BCC2_F_ID)),
                        peek8(bcc2_name(#(E + BCC2_F_ID))) + 1);
                    E <- E + BCC2_F_LEN;
                }
                poke8(BCC2_READ, 1);
                if(bcc2_open() = BCC2_OK)
                {
                    bcc2_read();
                }
            }
            bcc2_put(BCC2_I_END);
            bcc2_flush();
        }
    }
    bcc2_close();
    bcc2_drive(1);
    if(peek8(BCC2_OOPEN))
    {
        if(bdio_fclose(peek8(BCC2_OH)) = BDIO_FILE_DISC_FULL)
        {
            bcc2_fail("disc full");
        }
        if(peek8(BCC2_FAILED))
        {
            bdio_fdelete(BCC2_OUT);
        }
    }
    if(peek8(BCC2_FAILED) = 0)
    {
        bdio_fdelete(BCC2_NAME);
    }
    bcc2_drive(0);
    if(peek8(BCC2_FAILED) = 0)
    {
        putsnl("ok");
    }
}

byte main()
{
    word Pargs;
    word Pd;
    byte drive;
    byte i;
    byte char;

    upstring(BDIO_CMDPROMPTADDR);
    Pargs <- strnextword(BDIO_CMDPROMPTADDR);
    if(peek8(Pargs) = NULLCHAR)
    {
        bcc2_usage();
        return 0;
    }

    mzero(BCC2_STATE, BCC2_STATEEND - BCC2_STATE);
    mzero(BCC2_IDFN, BCC2_IDMAX);
    mzero(BCC2_IDSY, BCC2_IDMAX);
    drive <- argfile(Pargs, BCC2_NAME);
    memcpy(BCC2_NAME, BCC2_OUT, 8);
    memcpy("TOK", BCC2_NAME + 8, 3);
    memcpy("IR ", BCC2_OUT + 8, 3);

    //the file of the diagnostics before the first FILE marker: NAME.TOK
    Pd <- BCC2_FILE + 1;
    i <- 0;
    while(i < 8)
    {
        char <- peek8(BCC2_NAME + i);
        if(char != ' ')
        {
            poke8(Pd, char);
            Pd <- Pd + 1;
        }
        i <- i + 1;
    }
    memcpy(".TOK", Pd, 4);
    poke8(BCC2_FILE, (Pd - BCC2_FILE) + 3);
    bcc2_pass(drive);
}
