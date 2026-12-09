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

