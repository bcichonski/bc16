#code 0x4000
#heap 0xd000

byte main()
{
    word a;

    //mfill(0xd000, 0xff, 0xab);
    
    //memcpy(0xd000, 0xc000, 0xff);

    //a <- "this is test string";

    //strncpy(a, 0xc000, 0xff);

    a <- 0;
    a <- a + 1;
}
