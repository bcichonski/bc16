#code 0x0f00
#heap 0x5fd0
#link bdosa
// Code must end below BDIO_FDESCBUF_ADDR (0x5c00); checked at assembly time
#codelimit 0x5c00

#include std.b
#include strings.b
#include bdio.b
#include bdosh.h
#include bdioh.h
#include stdio.h

#define BCOS_VERSION_SLOT 0x0074
// Keep the required version in the startup message in sync with this word.
#define BCOS_MIN_VERSION 0x0103

#define FNAMETEMP_ADDR 0x5fe0
#define FNAMETEMP_SIZE 0x0b

byte printdrive(byte drive)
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

    printf("%s>", driveLetter);
}

byte printhelp()
{
    printf("%s%n%s%n%s%n%s%n%s%n",
      "exit - stops entire system",
      "bcos - goes back to BCOS",
      "a:,b: - selects active drive",
      "help - prints this",
      "anything else - execute program from disk");
}

byte eject()

word bdos_romver()

byte bdos_halt()

byte changedrive(byte drivechar)
{
    byte currentDrive;
    byte wantedDrive;
    byte result;

    currentDrive <- bdio_getdrive();
    if(drivechar = 'A')
    {
        wantedDrive <- BDIO_DRIVEA;
    }
    else
    {
        wantedDrive <- BDIO_DRIVEB;
    }

    result <- FDD_RESULT_OK;
    if(currentDrive != wantedDrive)
    {
        result <- bdio_setdrive(wantedDrive, FALSE);
    }

    return result;
}

byte execute(word Pfnameext, byte origdrive, byte curdrive, byte otherdrive)
{
    // runs "NAME args" or "X:NAME args" (D14); the drive to search first
    // (curdrive) is
    // already selected by the caller, origdrive is the active drive of the user
    // when NAME is not found there and otherdrive is a drive (not 0xff) it is
    // searched too
    // the program is loaded from the found drive, then origdrive is
    // reselected and only then the program runs, so it sees the original drive

    byte result;
    byte len;
    word tokenpos;
    word Pname;
    byte restored;

    len <- strnlen8(Pfnameext);
    result <- BDIO_FEXEC_OK;

    if(len > 0) 
    {
        upstring(Pfnameext);

        Pname <- Pfnameext;
        if(peek8(Pfnameext + 1) = ':')
        {
            Pname <- Pfnameext + 2;
        }
        
        tokenpos <- strnextword(Pname);

        len <- tokenpos - Pname;

        strncpy(Pname, FNAMETEMP_ADDR, len);

        while(len < 8)
        {
            poke8(FNAMETEMP_ADDR + len, 0x20);
            len <- len + 1;
        }

        strncpy("PRG", FNAMETEMP_ADDR + len, 3);
        poke8(FNAMETEMP_ADDR + FNAMETEMP_SIZE, NULLCHAR);

        result <- bdio_load(FNAMETEMP_ADDR);

        if((result = BDIO_FOPEN_FNAME_NOTFOUND) && (otherdrive != 0xff))
        {
            curdrive <- otherdrive;
            if(bdio_setdrive(otherdrive, FALSE) = FDD_RESULT_OK)
            {
                result <- bdio_load(FNAMETEMP_ADDR);
            }
        }

        if(curdrive != origdrive)
        {
            restored <- bdio_setdrive(origdrive, FALSE);
            if(result = BDIO_FEXEC_OK)
            {
                result <- restored;
            }
        }

        if(result = BDIO_FEXEC_OK)
        {
            putnl();
            bdio_run(BDIO_USERMEM);
        }
    }

    return result;
}

byte prefixdrive(word Pline)
{
    // the drive of an "X:NAME" command line (A, or B for any other letter);
    // 0xff for a plain NAME

    byte drive;

    drive <- 0xff;
    if(peek8(Pline + 1) = ':')
    {
        drive <- BDIO_DRIVEB;
        if(upchar(peek8(Pline)) = 'A')
        {
            drive <- BDIO_DRIVEA;
        }
    }

    return drive;
}

byte main()
{
    byte res;
    byte loop;
    byte drive;
    byte hardkill;
    word romver;

    // Calling an empty slot on bcOS 1.2 would jump to reset.
    romver <- 0;
    if((#(BCOS_VERSION_SLOT)) != 0)
    {
        romver <- bdos_romver();
    }
    if(romver < BCOS_MIN_VERSION)
    {
        printf("%nbDOS needs bcOS 1.3 or newer, this ROM is older%n");
        bdos_halt();
    }

    bdio_install();

    printf("%nbDOS 1.1 shell%n%w bytes free%nreading disc...", bdio_freemem());

    poke8(BDIO_VAR_ACTIVEDRV, 0xff);
    res <- bdio_setdrive(BDIO_DRIVEA, FALSE);

    if(res != FDD_RESULT_OK)
    {
        printf("error: 0x%x%n", res);
    }

    loop <- TRUE;
    hardkill <- TRUE;
    putnl();

    while(loop)
    {
        byte promptlen;

        drive <- bdio_getdrive();
        printdrive(drive);
        
        // Consume a chained line before running it or reading queued keys.
        promptlen <- strnlen8(BDIO_CHAINADDR, BDIO_CMDPROMPTLEN);
        if(promptlen)
        {
            memcpy(BDIO_CHAINADDR, BDIO_CMDPROMPTADDR, promptlen + 1);
            poke8(BDIO_CHAINADDR, NULLCHAR);
            putsnl(BDIO_CMDPROMPTADDR);
        }
        else
        {
            promptlen <- readsn(BDIO_CMDPROMPTADDR, BDIO_CMDPROMPTLEN);
        }
        if(promptlen)
        {
            byte handled;
            handled <- FALSE;

            res <- strncmp(BDIO_CMDPROMPTADDR, "exit", 4);
            if(res = STRCMP_EQ)
            {
                loop <- FALSE;
                handled <- TRUE;
                hardkill <- TRUE;
            }
            
            res <- strncmp(BDIO_CMDPROMPTADDR, "help", 4);
            if(res = STRCMP_EQ)
            {
                printhelp();
                handled <- TRUE;
            }

            res <- strncmp(BDIO_CMDPROMPTADDR, "bcos", 5);
            if(res = STRCMP_EQ)
            {
                loop <- FALSE;
                hardkill <- FALSE;
                handled <- TRUE;
            }

            // "a:" / "b:" (nothing after the colon but spaces) changes the
            // drive;
            // "X:NAME" is a program name and goes to execute
            res <- peek8(BDIO_CMDPROMPTADDR + 1) = ':';
            if(res)
            {
                res <- peek8(BDIO_CMDPROMPTADDR + 2);
                res <- (res = NULLCHAR) || (res = 0x20);
            }

            if(res)
            {
                res <- upchar(peek8(BDIO_CMDPROMPTADDR));
                
                changedrive(res);
                handled <- TRUE;
            }

            if(!handled)
            {
                // plain NAME: the active drive, then the other one. X:NAME:
                // only drive X (D14)
                byte origdrive;
                byte seldrive;
                byte otherdrive;
                byte pdrive;

                origdrive <- drive;
                pdrive <- prefixdrive(BDIO_CMDPROMPTADDR);
                seldrive <- origdrive;
                otherdrive <- 0xff;
                res <- FDD_RESULT_OK;

                if(pdrive != 0xff)
                {
                    seldrive <- pdrive;
                    if(pdrive != origdrive)
                    {
                        res <- bdio_setdrive(pdrive, FALSE);
                    }
                }
                else
                {
                    if(origdrive = BDIO_DRIVEB)
                    {
                        otherdrive <- BDIO_DRIVEA;
                    }
                    else
                    {
                        otherdrive <- BDIO_DRIVEB;
                    }
                }

                if(res = FDD_RESULT_OK)
                {
                    res <- execute(BDIO_CMDPROMPTADDR, origdrive, seldrive,
                        otherdrive);
                }
                else
                {
                    bdio_setdrive(origdrive, FALSE);
                }
                
                if(res != BDIO_FEXEC_OK)
                {
                    bdio_printexecres(res);
                }
            }
        }
    }

    putsnl("bye!");

    if(hardkill)
    {
        bdos_halt();
    }
    
    // back to bcOS: its fatal goes into slot 0x14 again (bdio_install)
    memcpy(BDIO_VAR_FATAL_ORIG, BDIO_BCOS_FATALSLOT, 2);
    eject();
}