#include std.h
#link stda

word parsedecw(word Pbuf, byte maxlen)
{
    word value;
    byte digit;

    value <- 0;

    while (maxlen) {
        digit <- peek8(Pbuf);

        if(!digit) {
          maxlen <- 1;
        }

        if(digit) {
          digit <- digit - '0';
          value <- value * 10 + digit;
        }

        Pbuf <- Pbuf + 1;
        maxlen <- maxlen - 1;
    }

    return value;
}

word mzero(word Paddr, word length)
{
    mfill(Paddr, length, 0);
}