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

