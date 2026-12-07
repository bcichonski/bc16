#include strings.h
#include std.h
#link stringsa
#link std

byte strncmp(word Pstring1, word Pstring2, word maxlen)
{
    byte result;
    byte char1;
    byte char2;
    byte loop;
    word i;

    result <- STRCMP_EQ;
    i <- 0;
    char1 <- strpeek8(Pstring1);
    char2 <- strpeek8(Pstring2);
    loop <- (char1 != NULLCHAR) && (char2 != NULLCHAR) && (maxlen > 0);

    while(loop)
    {
        if(char1 > char2)
        {
            result <- STRCMP_GT;
        }
        else
        {
            if(char1 < char2)
            {
                result <- STRCMP_LT;
            }
        }

        i <- i + 1;
        Pstring1 <- Pstring1 + 1;
        Pstring2 <- Pstring2 + 1;

        char1 <- strpeek8(Pstring1);
        char2 <- strpeek8(Pstring2);
        
        loop <- (result = 0) && (char1 != NULLCHAR) && (char2 != NULLCHAR) &&
            (i < maxlen);
    }

    if((result = 0) && (i < maxlen))
    {
        if(char1 != NULLCHAR)
        {
            result <- STRCMP_GT;
        }
        else 
        {
            if(char2 != NULLCHAR)
            {
                result <- STRCMP_LT;
            }
        }
    }

    return result;
}

word strnposc(word Pstring, byte char, word maxlen)
{
    word i;
    byte loop;
    byte strchar;
    byte found;

    i <- 0;
    loop <- TRUE;
    found <- FALSE;

    while(loop && (i < maxlen))
    {
        strchar <- strpeek8(Pstring);

        if(strchar = char) 
        {
            loop <- FALSE;
            found <- TRUE;
        }
        else
        {
            if(strchar = NULLCHAR)
            {
                loop <- FALSE;
                found <- FALSE;
            }
        }

        i <- i + 1;
        Pstring <- Pstring + 1;
    }

    if (found)
    {
        i <- i - 1;
    }
    else
    {
        i <- STRPOS_NOTFOUND;
    }

    return i;
}

byte upstring(word Pstring)
{
    byte strchar;
    byte reschar;
    
    strchar <- strpeek8(Pstring);
    while (strchar != NULLCHAR)
    {
        reschar <- upchar(strchar);
        if(reschar != strchar)
        {
            strpoke8(Pstring, reschar);
        }

        Pstring <- Pstring + 1;
        strchar <- strpeek8(Pstring);
    }
}

// Returns the address of the next word in the string: the word after the one
// at Pstring and the spaces after it. When there is no next word it returns
// the address of the terminating NUL. It never returns 0. Callers detect a
// missing word by testing the first byte of the result for NULLCHAR, not the
// pointer.
byte strndecw(word value, word Pbuf, byte maxlen)
{
    byte digit;
    word divisor;
    byte nonzero;
    byte i;

    divisor <- 10000;
    nonzero <- 0;
    i <- 0;

    while(divisor && (i < maxlen)) 
    {
        digit <- value / divisor;
        value <- value % divisor;

        if(digit || (divisor = 1)) 
        {
            nonzero <- 1;
        }

        if(nonzero) {
            digit <- '0' + digit;
            strpoke8(Pbuf, digit);
            Pbuf <- Pbuf + 1;
            i <- i + 1;
        }
        
        divisor <- divisor / 10;
    }

    return i;
}