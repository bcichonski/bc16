#include stdmem.h
#include std.h
#include bdioh.h
#link stdmema
#link std

//heap begins at value stored in SYS_HEAPHEAD (usually 0x3000)
//it consists memory chunks wrapped in records
//each chunk is a node of a linked list, by offset:
//0x0000: chunk length
//0x0002: next chunk address
//0x0004: data(of requested length)
//stores go through poke16 (std.b, include it before this file)

//allocator helpers of the stdmema module (#link above), not library API
//(each returns one value in csci):
//mseeknode(size) - the node the runtime's mseek(size) stops at: a node whose
//gap fits size, or the terminal node
//mstackptr() - the hardware stack pointer as the calling function sees it
word mseeknode(word size)
word mstackptr()

//bytes kept free below the live CPU stack pointer (sssi, read by malloc): the
//functions called after malloc returns push deeper than malloc's own frame
//(TextEd's load: 51 bytes, the bdio sector read)
#define MALLOC_STACKRESERVE 0x0040

word malloc(word size)
{
    //allocates new chunk of given size if possible
    //returns pointer to that chunk(+4 from start of chunk to point straight
    //to data)
    //returns NULL (0) when it is impossible to allocate the given size: a
    //chunk at the end of the heap (with the new terminal node after it) would
    //reach into the common area (COM_BASE) or into MALLOC_STACKRESERVE below
    //the CPU stack pointer, read from sssi (mstackptr)
    word PlastNode;
    word PfirstFree;
    word Plimit;

    //node <- mseeknode(size + 4), next <- #(node + 2):
    //next = 0 (terminal node, end of the heap):
    //PlastNode = PfirstFree = node + 4
    //otherwise (the gap after node fits):
    //PlastNode = node, PfirstFree = next
    PlastNode <- mseeknode(size + 4);
    PfirstFree <- #(PlastNode + 2);
    if (PfirstFree = 0) {
        PlastNode <- PlastNode + 4;
        PfirstFree <- PlastNode;
    }

    if(PfirstFree = PlastNode) {
        //end of the heap: the chunk data and the terminal node after it
        //(4 bytes) must end below COM_BASE and MALLOC_STACKRESERVE below the
        //CPU stack pointer sssi; compared as a difference, so a large size
        //never wraps (the first test keeps the difference >= 1)
        Plimit <- mstackptr() - MALLOC_STACKRESERVE;
        if(Plimit > COM_BASE)
        {
            Plimit <- COM_BASE;
        }
        Plimit <- Plimit - 4;
        if((PfirstFree >= Plimit) || (size >= Plimit - PfirstFree)) {
            return NULL;
        }

        poke16(PfirstFree - 4, size);
        poke16(PfirstFree - 2, PfirstFree + size);
        poke16(PfirstFree + size, 0);
    } 
    else 
    {
        word PcurrNodeLen;
        PcurrNodeLen <- #PlastNode;

        if (PcurrNodeLen) 
        {
            word PnewNodeAddr;
            PnewNodeAddr <- PlastNode + 4 + PcurrNodeLen;

            poke16(PlastNode + 2, PnewNodeAddr);
            poke16(PnewNodeAddr, size);
            poke16(PnewNodeAddr + 2, PfirstFree);

            PfirstFree <- PnewNodeAddr + 4;
        }
        else
        {
            poke16(PlastNode, size);
            poke16(PlastNode + 2, PfirstFree);

            PfirstFree <- PlastNode + 4;
        }
    }

    return PfirstFree;
}

byte mcompact(word Pstart)
{
    word Pnext;
    word nextLen;
    word count;

    Pnext <- #(Pstart + 2);
    nextLen <- #(Pnext);
    count <- 0;

    while(Pnext && !nextLen) 
    {
        Pnext <- #(Pnext + 2);
        nextLen <- #(Pnext);

        count <- count + 1;
    }

    if (Pnext && count > 0) 
    {
        poke16(Pstart + 2, Pnext);
    }
}

byte mfree(word Phandle)
{
    //frees chunk of given pointer
    Phandle <- Phandle - 4;
    poke16(Phandle, 0);

    mcompact(Phandle);
}

word mtotal()
{
    word Pcurr;
    word Plast;

    Pcurr <- mhead();
    Plast <- Pcurr;
    
    while(Pcurr) {
        Plast <- Pcurr;
        Pcurr <- #(Pcurr + 2);
    }

    //the free space ends at the common area or at the CPU stack pointer
    Pcurr <- mstackptr();
    if(Pcurr > COM_BASE)
    {
        Pcurr <- COM_BASE;
    }
    Pcurr <- Pcurr - Plast;

    return Pcurr;
}