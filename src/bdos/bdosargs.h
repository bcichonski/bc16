#define DRIVEPRESENT 0x0100

word getdriveletter(byte drive)
word getdrive(word Pword)
byte changeDriveIfNeeded(byte currentDrive, byte targetDrive, byte silent)
byte getswitch(word Pword, word Pletters)
byte getexactswitch(word Pword, word Pletters)
word argfile(word Pword, word Pcatname)
word argcopy(word Pdest, word Psrc, byte max)
byte argchain(word Pbuf, word Pcmd, byte drive, word Pname, word Pswitch)
byte printusage(word Ptitle, word Pline1, word Pline2)
