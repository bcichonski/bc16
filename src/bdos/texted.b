#code 0x4000
#heap 0xc000
#codelimit 0x7c00

#include std.b
#include bdosh.b
#include stdmem.b
#include strings.b
#include bdostls.b
#include bank.b
#include bdioh.h
#include stdio.h
#link stdio

#define MAXLINELENGTH 80
#define MAXLINENUMBER 0xffff
#define TEVARS_SIZE 14
#define TEVARS_TOTALLINES 0
#define TEVARS_PFIRSTLINE 2
#define TEVARS_ARG1 4
#define TEVARS_ARG2 6
#define TEVARS_UNUSED 8
#define TEVARS_FREE 10
#define TEVARS_LAST 12
#define TELINE_PNEXT 0
#define TELINE_NUMBER 2
#define TELINE_SIZE 4
#define TELINE_TEXT 5
#define TELINE_HEADSIZE 6
#define TEREF_FIRST 0x4000
#define TEREF_OFFSET 0x3fff
#define TEREF_BANK 0xc000
#define MAXFILESIZE 32640
#define MAXFILENAMELEN 12
#define CHAR_LF 0x13

//The lines are in the data banks 4 to 6, seen one at a time in the window at
//BANK_WINDOW. A line is known by its reference, a word: the top two bits
//(1 to 3) select the bank, the other 14 bits are the offset in it. The
//reference 0 means no line and must never reach lineAddr.
//line record: next reference (2), line number (2), size of its place (1),
//text and NULLCHAR (TELINE_HEADSIZE counts the head and the NULLCHAR)
//TEVARS_UNUSED: reference of the space never used, 0 when bank 6 is full
//TEVARS_FREE: list of free places, linked by TELINE_PNEXT
//TEVARS_LAST: the last inserted line, or 0; findPreviousLine starts there

word lineAddr(word line)
{
    //maps the bank of the line, returns the address of its record; every
    //address returned before is wrong when the bank changes
    bank_map(2, (line >> 14) + BANK_FIRST - 1);

    return BANK_WINDOW + (line & TEREF_OFFSET);
}

byte resetLines(word PtextedVars)
{
    //empties the buffer and all banks
    mzero(PtextedVars, TEVARS_SIZE);
    poke16(PtextedVars + TEVARS_UNUSED, TEREF_FIRST);
}

word allocLine(word PtextedVars, byte size)
{
    //returns the first free place of at least size bytes, or a new one;
    //0 when there is none
    word line;
    word prev;
    word next;
    word Paddr;

    prev <- 0;
    line <- #(PtextedVars + TEVARS_FREE);

    while(line)
    {
        Paddr <- lineAddr(line);
        next <- #(Paddr + TELINE_PNEXT);

        if(peek8(Paddr + TELINE_SIZE) >= size)
        {
            Paddr <- PtextedVars + TEVARS_FREE;
            if(prev)
            {
                Paddr <- lineAddr(prev) + TELINE_PNEXT;
            }
            poke16(Paddr, next);

            return line;
        }

        prev <- line;
        line <- next;
    }

    line <- #(PtextedVars + TEVARS_UNUSED);

    //a line never crosses the end of a bank; after bank 6 line wraps to 0
    if(line && (BANK_SIZE - (line & TEREF_OFFSET) < size))
    {
        line <- (line & TEREF_BANK) + BANK_SIZE;
    }

    if(line)
    {
        poke16(PtextedVars + TEVARS_UNUSED, line + size);
        poke8(lineAddr(line) + TELINE_SIZE, size);
    }

    return line;
}

word freeLine(word PtextedVars, word line)
{
    //puts the place of the line on the free list, returns the next line
    word Paddr;
    word next;

    Paddr <- lineAddr(line);
    next <- #(Paddr + TELINE_PNEXT);
    poke16(Paddr + TELINE_PNEXT, #(PtextedVars + TEVARS_FREE));
    poke16(PtextedVars + TEVARS_FREE, line);
    poke16(PtextedVars + TEVARS_LAST, 0);

    return next;
}

byte linkLine(word PtextedVars, word prev, word next)
{
    //makes next the line after prev, or the first line when prev is 0
    word Paddr;

    Paddr <- PtextedVars + TEVARS_PFIRSTLINE;
    if(prev)
    {
        Paddr <- lineAddr(prev) + TELINE_PNEXT;
    }
    poke16(Paddr, next);
}

byte parse2args(word PinputBuf, word PtextedVars)
{
    word arg1;
    word arg2;
    word Pwstart;
    word Pwend;
    byte error;
    error <- 0;

    Pwstart <- strnextword(PinputBuf+1);
    Pwend <- strnextword(Pwstart);

    if(peek8(Pwstart)) {
        if(peek8(Pwend)) {
            poke8(Pwend - 1, 0);
            arg1 <- parsedecw(Pwstart, 5);
            arg2 <- parsedecw(Pwend, 5);

            poke16(PtextedVars + TEVARS_ARG1, arg1);
            poke16(PtextedVars + TEVARS_ARG2, arg2);
        }
        else {
            putsnl("Error. Expected argument <s>.");
            error <- 1;
        }
    }
    else
    {
        putsnl("Error. Expected argument <n>.");
        error <- 1;
    }

    return error;
}

word findPreviousLine(word PtextedVars, word lineNumber)
{
    //returns the last line with a number below lineNumber, or 0
    word line;
    word prev;
    word Paddr;

    prev <- 0;
    line <- #(PtextedVars + TEVARS_LAST);
    if(line)
    {
        if(#(lineAddr(line) + TELINE_NUMBER) >= lineNumber)
        {
            line <- 0;
        }
    }
    if(!line)
    {
        line <- #(PtextedVars + TEVARS_PFIRSTLINE);
    }

    while(line)
    {
        Paddr <- lineAddr(line);
        if(#(Paddr + TELINE_NUMBER) >= lineNumber)
        {
            return prev;
        }
        prev <- line;
        line <- #(Paddr + TELINE_PNEXT);
    }

    return prev;
}

word findNextLine(word PtextedVars, word prev)
{
    //returns the line after prev, or the first line when prev is 0
    if(prev)
    {
        return #(lineAddr(prev) + TELINE_PNEXT);
    }

    return #(PtextedVars + TEVARS_PFIRSTLINE);
}

word findLastByte(word PtextedVars)
{
    //returns the reference of the last byte of the highest line, or 0
    word line;
    word maxLine;

    maxLine <- 0;
    line <- #(PtextedVars + TEVARS_PFIRSTLINE);

    while(line)
    {
        if(maxLine < line)
        {
            maxLine <- line;
        }

        line <- #(lineAddr(line) + TELINE_PNEXT);
    }

    if(maxLine)
    {
        maxLine <- maxLine + TELINE_TEXT +
            strnlen8(lineAddr(maxLine) + TELINE_TEXT, MAXLINELENGTH);
    }

    return maxLine;
}

byte setTotalLines(word PtextedVars, word change, byte inc)
{
    word totalLines;

    totalLines <- #(PtextedVars + TEVARS_TOTALLINES);
    if (inc) 
    {
        totalLines <- totalLines + change;
    }
    else
    {
        totalLines <- totalLines - change;
    }

    poke16(PtextedVars + TEVARS_TOTALLINES, totalLines);
}

byte insertLineBuf(word PinputBuf, word PtextedVars, word lineNumber)
{
    word line;
    word prev;
    word next;
    word Paddr;
    byte replaced;

    if(!#PinputBuf)
    {
        return 0;
    }

    line <- allocLine(PtextedVars,
        strnlen8(PinputBuf, MAXLINELENGTH) + TELINE_HEADSIZE);
    if(!line)
    {
        putsnl("Error. Out of memory.");
        return 0;
    }

    prev <- findPreviousLine(PtextedVars, lineNumber);
    next <- findNextLine(PtextedVars, prev);
    replaced <- 0;

    //a line with the number of the first line goes before it
    if(prev && next)
    {
        if(#(lineAddr(next) + TELINE_NUMBER) = lineNumber)
        {
            next <- freeLine(PtextedVars, next);
            replaced <- 1;
        }
    }

    Paddr <- lineAddr(line);
    poke16(Paddr + TELINE_PNEXT, next);
    poke16(Paddr + TELINE_NUMBER, lineNumber);
    strcpy(PinputBuf, Paddr + TELINE_TEXT);

    linkLine(PtextedVars, prev, line);

    if(!replaced)
    {
        poke16(PtextedVars + TEVARS_LAST, line);
        setTotalLines(PtextedVars, 1, 1);
    }

    return 1;
}

byte insertLine(word PinputBuf, word PtextedVars, word lineNumber) 
{
    poke16(PinputBuf, 0);
    putdecw(lineNumber);
    puts(" ");
    readsn(PinputBuf, MAXLINELENGTH + 1);

    return insertLineBuf(PinputBuf, PtextedVars, lineNumber);   
}

byte insertLines(word PinputBuf, word PtextedVars)
{
    word lineNumber;
    word lineNumberStep;
    byte error;

    error <- parse2args(PinputBuf, PtextedVars);

    if(!error)
    {
        lineNumber <- #(PtextedVars + TEVARS_ARG1);
        lineNumberStep <- #(PtextedVars + TEVARS_ARG2);

        byte continue;
        continue <- 1;

        while(continue) 
        {
            continue <- insertLine(PinputBuf, PtextedVars, lineNumber);
            lineNumber <- lineNumber + lineNumberStep;
        }
    }
}

byte printLines(word PinputBuf, word PtextedVars)
{
    word lineNumberStart;
    word lineNumberEnd;
    byte error;

    error <- parse2args(PinputBuf, PtextedVars);

    if(!error)
    {
        lineNumberStart <- #(PtextedVars + TEVARS_ARG1);
        lineNumberEnd <- #(PtextedVars + TEVARS_ARG2);

        word line;
        word Paddr;

        //the line before the range is printed too
        line <- findPreviousLine(PtextedVars, lineNumberStart);
        if(!line)
        {
            line <- #(PtextedVars + TEVARS_PFIRSTLINE);
        }

        while(line)
        {
            Paddr <- lineAddr(line);
            if(#(Paddr + TELINE_NUMBER) > lineNumberEnd)
            {
                return 0;
            }

            putdecw(#(Paddr + TELINE_NUMBER));
            puts(" ");
            putsnl(Paddr + TELINE_TEXT);

            line <- #(Paddr + TELINE_PNEXT);
        }
    }
}

byte deleteLines(word PinputBuf, word PtextedVars)
{
    word lineNumberStart;
    word lineNumberEnd;
    byte error;

    error <- parse2args(PinputBuf, PtextedVars);

    if(!error)
    {
        lineNumberStart <- #(PtextedVars + TEVARS_ARG1);
        lineNumberEnd <- #(PtextedVars + TEVARS_ARG2);

        word line;
        word prev;
        word removedCount;
        byte loop;

        prev <- findPreviousLine(PtextedVars, lineNumberStart);
        line <- findNextLine(PtextedVars, prev);
        removedCount <- 0;
        loop <- 1;

        while(line && loop)
        {
            if(#(lineAddr(line) + TELINE_NUMBER) <= lineNumberEnd)
            {
                line <- freeLine(PtextedVars, line);
                removedCount <- removedCount + 1;
            }
            else
            {
                loop <- 0;
            }
        }

        linkLine(PtextedVars, prev, line);
        setTotalLines(PtextedVars, removedCount, 0);
        putdecw(removedCount);
        putsnl(" lines removed");
    }
}

byte memStat(word PinputBuf, word PtextedVars)
{
    word firstLineNumber;
    word firstLine;

    firstLineNumber <- 0;
    firstLine <- #(PtextedVars + TEVARS_PFIRSTLINE);
    if(firstLine)
    {
        firstLineNumber <- #(lineAddr(firstLine) + TELINE_NUMBER);
    }

    puts("total lines: "); putdecwnl(#(PtextedVars + TEVARS_TOTALLINES));
    puts("from: ");putdecw(firstLineNumber);
    printf(" (%w) last byte: %w%nestimated free memory: ", firstLine,
        findLastByte(PtextedVars));
    //from the first unused reference up to 0xffff
    putdecw(0 - #(PtextedVars + TEVARS_UNUSED));putsnl(" bytes");
}

word fileSize(word PtextedVars)
{
    //returns the bytes that saveLines writes: number, space, text and
    //CHAR_LF of each line and one NULLCHAR; full banks give less than 64 KB
    word line;
    word number;
    word size;
    word Paddr;

    size <- 1;
    line <- #(PtextedVars + TEVARS_PFIRSTLINE);

    while(line)
    {
        Paddr <- lineAddr(line);
        size <- size + strnlen8(Paddr + TELINE_TEXT, MAXLINELENGTH) + 2;

        number <- #(Paddr + TELINE_NUMBER);
        size <- size + 1;
        while(number > 9)
        {
            number <- number / 10;
            size <- size + 1;
        }

        line <- #(Paddr + TELINE_PNEXT);
    }

    return size;
}

byte saveLines(word PtextedVars, byte fHandleOut, word Ptextbuf)
{
    word line;
    word Paddr;
    word PlineText;
    byte result;
    byte lineLen;
    word i;

    line <- #(PtextedVars + TEVARS_PFIRSTLINE);
    result <- 1;
    i<-0;

    while(line && result)
    {
        //bdos writes from the window and keeps the mapping
        Paddr <- lineAddr(line);
        PlineText <- Paddr + TELINE_TEXT;
        lineLen <- strnlen8(PlineText, MAXLINELENGTH);
        poke8(PlineText + lineLen, CHAR_LF);

        result <- strndecw(#(Paddr + TELINE_NUMBER), Ptextbuf,
            BDIO_FCAT_ENTRY_NAMELEN);
        poke8(Ptextbuf + result, ' ');
        poke8(Ptextbuf + result + 1, NULLCHAR);
        
        result <- bdio_fbinbufwrite(fHandleOut, Ptextbuf, result + 1);
        if(result)
        {
          result <- bdio_fbinbufwrite(fHandleOut, PlineText, lineLen + 1);
        }

        poke8(PlineText + lineLen, NULLCHAR);

        line <- #(Paddr + TELINE_PNEXT);
        i <- i + 1;
    }

    if(i && result)
    {
        //make sure that the null char will be at the end of file
        poke8(Ptextbuf, NULLCHAR);
        result <- bdio_fbinbufwrite(fHandleOut, Ptextbuf, 1);
    }
    printf("%w lines saved%n", i);
}

word fileArg(word PinputBuf, word bufLen, word Pverb)
{
    //parses the <file> argument, prints "<verb> <file>..."
    //returns a new buffer of bufLen bytes holding the normalized file name,
    //or NULL on error
    word Pwstart;
    word Pwend;
    word Pbuf;

    Pbuf <- NULL;
    Pwstart <- strnextword(PinputBuf+1);
    Pwend <- strnextword(Pwstart);

    if(peek8(Pwstart))
    {
        if((Pwend - Pwstart) <= MAXFILENAMELEN)
        {
            poke8(Pwend, NULLCHAR);
            Pbuf <- malloc(bufLen);

            if(Pbuf)
            {
                bdio_fnormalize(Pwstart, Pbuf);

                printf("%s %s...%n", Pverb, Pwstart);
            }
            else
            {
                putsnl("Error. Out of memory.");
            }
        }
        else 
        {
            putsnl("Error. <file> too long.");
        }
    }
    else 
    {
        putsnl("Error. Expected argument <file>.");
    }

    return Pbuf;
}

byte saveFile(word PinputBuf, word PtextedVars)
{
    word Ptextbuf;
    byte fHandleOut;
    byte result;

    Ptextbuf <- fileArg(PinputBuf, BDIO_FCAT_ENTRY_NAMELEN + 1, "saving");

    if(Ptextbuf)
    {
        if(fileSize(PtextedVars) > MAXFILESIZE)
        {
            putsnl("Error. Text does not fit in a file (32640 bytes).");
            mfree(Ptextbuf);
            return 0;
        }

        result <- bdio_fcreate(Ptextbuf,
            BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE);

        if(!result)
        {
            fHandleOut <- bdio_fbinopenw(Ptextbuf, BDIO_FOPEN_MODE_BUFFERED);
            result <- fHandleOut;

            if(fHandleOut < BDIO_FOPEN_FNAME_NOTFOUND)
            {
                saveLines(PtextedVars, fHandleOut, Ptextbuf);
                result <- bdio_fclose(fHandleOut);
                if(result < 0xe0)
                {
                    result <- 0;
                }
            }
        }

        mfree(Ptextbuf);

        if(result)
        {
            bdio_printexecres(result);
        }
    }
}

byte readLines(word PtextedVars, byte fHandleIn, word Pbuf)
{
    //file format: records "<line number> <text>" ended by CHAR_LF,
    //NULLCHAR after the last one
    //records are parsed while the chunks are read, so they may span chunk
    //boundaries
    //textLen is 0 while the line number is parsed, the text is stored from
    //Pline + 1
    word Pline;
    word count;
    word i;
    word lineNumber;
    byte char;
    byte digits;
    byte textLen;
    byte reading;

    Pline <- Pbuf + BDIO_SECTBUF_LEN;
    lineNumber <- 0;
    digits <- 0;
    textLen <- 0;
    reading <- 1;

    while(reading)
    {
        count <- bdio_fbinbufread(fHandleIn, Pbuf, BDIO_SECTBUF_LEN);
        reading <- count;
        i <- 0;

        while(reading && (i < count))
        {
            char <- peek8(Pbuf + i);

            if((char = NULLCHAR) || (char = CHAR_LF))
            {
                //records without a valid line number or without text
                //are skipped
                reading <- char;

                //out of memory: the load stops, the lines read so far stay
                if(digits && (textLen > 1))
                {
                    poke8(Pline + textLen, NULLCHAR);
                    if(!insertLineBuf(Pline + 1, PtextedVars, lineNumber))
                    {
                        reading <- 0;
                    }
                }

                lineNumber <- 0;
                digits <- 0;
                textLen <- 0;
            }
            else
            {
                if(textLen)
                {
                    //longer text is truncated
                    if(textLen <= MAXLINELENGTH)
                    {
                        poke8(Pline + textLen, char);
                        textLen <- textLen + 1;
                    }
                }
                else
                {
                    textLen <- 1;

                    if(char != ' ')
                    {
                        char <- char - '0';

                        if((char > 9) || (lineNumber > 6553) ||
                            ((lineNumber = 6553) && (char > 5)))
                        {
                            digits <- 0;
                        }
                        else
                        {
                            lineNumber <- lineNumber * 10 + char;
                            digits <- 1;
                            textLen <- 0;
                        }
                    }
                }
            }

            i <- i + 1;
        }
    }

    printf("%w lines loaded%n", #PtextedVars);
}

byte loadFile(word PinputBuf, word PtextedVars)
{
    word Pbuf;
    byte fHandleIn;

    //chunk buffer followed by the line buffer, the file name goes first
    Pbuf <- fileArg(PinputBuf, BDIO_SECTBUF_LEN + MAXLINELENGTH + 2,
        "loading");

    if(Pbuf)
    {
        fHandleIn <- bdio_fbinopenr(Pbuf, BDIO_FOPEN_MODE_BUFFERED);

        if(fHandleIn < BDIO_FOPEN_FNAME_NOTFOUND)
        {
            //load replaces the buffer, but only once the file is open
            resetLines(PtextedVars);

            readLines(PtextedVars, fHandleIn, Pbuf);

            bdio_fclose(fHandleIn);
        }
        else
        {
            bdio_printexecres(fHandleIn);
        }

        mfree(Pbuf);
    }
}

byte mainLoop(word PinputBuf, word PtextedVars) 
{
    byte choice;
    byte continue;
    byte knownCommand;

    continue <- 1;
    
    while(continue) {
        puts("texted>");
        readsn(PinputBuf, MAXLINELENGTH - 1);

        choice <- peek8(PinputBuf);
        choice <- upchar(choice);
        knownCommand <- 0;

        if(choice = 'I') {
            insertLines(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'P') {
            printLines(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'D') {
            deleteLines(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'M') {
            memStat(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'S') {
            saveFile(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'L') {
            loadFile(PinputBuf, PtextedVars);
            knownCommand <- 1;
        }

        if(choice = 'H')
        {
            printf("i <n> <s> - insert new lines starting from line number ");
            printf("<n> with step <s>%n");
            printf("p <n> <m> - print lines from <n> to <m>%n");
            printf("d <n> <m> - delete lines from <n> to <m>%n");
            printf("l <fname> - loads file (replaces the buffer)%n");
            printf("s <fname> - saves file%n");
            printf("m - memory stats%nh - help%nq - quit%n");
            knownCommand <- 1;
        }

        if(choice = 'Q')
        {
            continue <- 0;
            knownCommand <- 1;
        }

        if(!knownCommand) {
            putsnl("Unknown command.");
        }
    }
}

byte main()
{
    word PinputBuf;
    word PtextedVars;
    word map;

    map <- bank_get();
    printf("TextEd v1.2%ntype h for help%n");

    PtextedVars <- malloc(TEVARS_SIZE);
    resetLines(PtextedVars);
    PinputBuf <- malloc(MAXLINELENGTH + 1);

    mainLoop(PinputBuf, PtextedVars);

    mfree(PinputBuf);
    mfree(PtextedVars);
    bank_restore(map);
    putsnl("Bye!");
}