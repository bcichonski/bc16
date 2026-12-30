#include bdosargs.h
#include std.h
#include strings.h
#include bdosh.h
#include bdostls.h
#include bdioh.h
#include stdio.h
#link std
#link strings
#link bdosh
#link bdostls
#link stdio

// bdosargs.b - shared command-line argument helpers of the bdos utilities
// (issue 43, D10).
//
// Opt-in include (D7). Flat build (bc): include it after its dependencies:
//   #include std.b
//   #include bdosh.b
//   #include strings.b
//   #include bdostls.b
//   #include bdosargs.b
// Object build (bc --obj): #include bdosargs.b reads bdosargs.h and links
// bdosargs.o; bdosargs.b names its own dependencies.
// The compiler links every function of every include (no dead-code
// elimination, #16),
// so a tool pays for all helpers below even when it calls only some of them.
//
// The command line is upper-cased by the caller (upstring) before any helper
// is used.
//
// getdriveletter(drive)        "A", "B" or "?" for any other drive.
// getdrive(Pword)              word starting with "A:" -> BDIO_DRIVEA |
//                              DRIVEPRESENT, "B:" -> BDIO_DRIVEB |
//                              DRIVEPRESENT, else bdio_getdrive() without
//                              the flag. Storing it in a byte drops the flag.
// changeDriveIfNeeded(current, target, silent)
//                              switches to target when it differs from
//                              current; returns the drive that is now active.
// getswitch(Pword, Pletters)   1-based position of the word's second character
//                              in the NUL-terminated letter list when the word
//                              starts with '-', else 0. Only the first two
//                              characters are looked at; the NUL terminator
//                              never matches (a bare "-" gives 0).
// getexactswitch(Pword, Pletters)
//                              getswitch for a word of exactly two characters
//                              (a space or NUL follows); a longer word such as
//                              "-silent" gives 0.
// argfile(Pword, Pcatname)     parses one [d:]name.ext word: drive via
//                              getdrive, skips the d: prefix, terminates the
//                              word in place at its first space, writes the
//                              11-character catalog name to Pcatname with
//                              bdio_fnormalize; returns the getdrive result.
//                              Take the address of a later word with
//                              strnextword BEFORE calling argfile.
// argcopy(Pdest, Psrc, max)    copies at most max characters of Psrc, up to its
//                              first space or NUL, and terminates the copy;
//                              returns the address of the written NUL.
// argchain(Pbuf, Pcmd, drive, Pname, Pswitch)
//                              the counterpart of argfile: writes the command
//                              line "cmd d:name[ switch]" to Pbuf and chains
//                              it with bdio_chain (the shell runs it when the
//                              program returns). Pcmd: at most 8 characters;
//                              drive: BDIO_DRIVEA or BDIO_DRIVEB; Pname: a
//                              catalog name, its 8 name characters are used
//                              without the padding; Pswitch: 2 characters
//                              ("-c"), or 0 for none. Pbuf is the caller's
//                              work buffer of at least 23 bytes. Returns the
//                              characters kept, 0 when nothing is chained.
// printusage(Ptitle, Pline1, Pline2)
//                              prints each non-zero string followed by a
//                              newline, title first; 0 skips a line.

word getdriveletter(byte drive)
{
    word driveLetter;
    driveLetter <- "?";
    if(drive = BDIO_DRIVEA)
    {
        driveLetter <- "A";
    }
    else
    {
        if(drive = BDIO_DRIVEB)
        {
            driveLetter <- "B";
        }
    }

    return driveLetter;
}

word getdrive(word Pword)
{
    word result;

    if(strncmp(Pword, "A:", 2) = STRCMP_EQ)
    {
        result <- BDIO_DRIVEA | DRIVEPRESENT;
    }
    else
    {
        if(strncmp(Pword, "B:", 2) = STRCMP_EQ)
        {
            result <- BDIO_DRIVEB | DRIVEPRESENT;
        }
        else
        {
            result <- bdio_getdrive();
        }
    }
    return result;
}

byte changeDriveIfNeeded(byte currentDrive, byte targetDrive, byte silent)
{
    if(currentDrive != targetDrive)
    {
        bdio_setdrive(targetDrive, silent);
        currentDrive <- targetDrive;
    }
    return currentDrive;
}

byte getswitch(word Pword, word Pletters)
{
    byte result;
    byte option;
    byte letter;
    byte pos;

    result <- 0;

    if(peek8(Pword) = '-')
    {
        option <- peek8(Pword + 1);
        pos <- 1;
        letter <- peek8(Pletters);

        while(letter && (result = 0))
        {
            if(letter = option)
            {
                result <- pos;
            }

            pos <- pos + 1;
            Pletters <- Pletters + 1;
            letter <- peek8(Pletters);
        }
    }

    return result;
}

byte getexactswitch(word Pword, word Pletters)
{
    byte result;

    result <- getswitch(Pword, Pletters);
    // Nested, as && evaluates both sides: without a match Pword + 2 can be past
    // the end of the command line. The mask gives 0 for a NUL and a space only.
    if(result)
    {
        if(peek8(Pword + 2) & 0xdf)
        {
            result <- 0;
        }
    }
    return result;
}

word argfile(word Pword, word Pcatname)
{
    word result;
    word Pend;
    byte char;

    result <- getdrive(Pword);
    if(result & DRIVEPRESENT)
    {
        Pword <- Pword + 2;
    }

    Pend <- Pword;
    char <- peek8(Pend);
    while(char && (char != ' '))
    {
        Pend <- Pend + 1;
        char <- peek8(Pend);
    }
    poke8(Pend, NULLCHAR);

    bdio_fnormalize(Pword, Pcatname);

    return result;
}

word argcopy(word Pdest, word Psrc, byte max)
{
    byte char;

    char <- peek8(Psrc);
    while(max && char && (char != ' '))
    {
        poke8(Pdest, char);
        Pdest <- Pdest + 1;
        Psrc <- Psrc + 1;
        max <- max - 1;
        char <- peek8(Psrc);
    }
    poke8(Pdest, NULLCHAR);
    return Pdest;
}

byte argchain(word Pbuf, word Pcmd, byte drive, word Pname, word Pswitch)
{
    word Pend;

    Pend <- argcopy(Pbuf, Pcmd, 8);
    poke8(Pend, ' ');
    Pend <- argcopy(Pend + 1, getdriveletter(drive), 1);
    poke8(Pend, ':');
    Pend <- argcopy(Pend + 1, Pname, 8);
    if(Pswitch)
    {
        poke8(Pend, ' ');
        argcopy(Pend + 1, Pswitch, 2);
    }
    return bdio_chain(Pbuf);
}

byte printusage(word Ptitle, word Pline1, word Pline2)
{
    if(Ptitle)
    {
        putsnl(Ptitle);
    }
    if(Pline1)
    {
        putsnl(Pline1);
    }
    if(Pline2)
    {
        putsnl(Pline2);
    }
}
