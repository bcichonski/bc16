"""Disc programs using bank.b on bc128, including direct bdos file I/O."""
from pathlib import Path
import shutil
import tempfile
import unittest

import e2e_harness as h
from tests.test_e2e_bdos_chain import build

HEADER = """#code 0x4000
#heap 0xc000
#codelimit 0x7c00
#include std.b
#include bdosh.b
#include stdio.b
#include bank.b
"""

STORE = """
byte main()
{
    byte n;
    word saved;
    saved <- bank_get();
    n <- BANK_FIRST;
    while(n <= BANK_LAST)
    {
        bank_map(2, n);
        poke8(BANK_WINDOW, n);
        poke8(BANK_WINDOW + BANK_SIZE - 1, n + 16);
        n <- n + 1;
    }
    n <- BANK_FIRST;
    while(n <= BANK_LAST)
    {
        bank_map(2, n);
        printf("data %w %x %x%n", bank_get(), peek8(BANK_WINDOW),
            peek8(BANK_WINDOW + BANK_SIZE - 1));
        n <- n + 1;
    }
    bank_restore(saved);
    printf("restored %w%n", bank_get());
    return 0;
}
"""

TRANSFER = """
byte check(byte status)
{
    printf("io %x %w%n", status, bank_get());
    return status;
}

byte main()
{
    byte handle;
    word i;
    bank_map(2, 5);
    check(bdio_fbinopenr("MISSING DAT", 0));
    handle <- check(bdio_fbinopenr("INPUT   DAT", 0));
    check(bdio_fbinread(handle, BANK_WINDOW, 2));
    check(bdio_fclose(handle));

    bank_map(2, 4);
    mzero(BANK_WINDOW, 256);
    bank_map(2, 5);
    i <- 0;
    while(i < 256)
    {
        putb(peek8(BANK_WINDOW + i));
        i <- i + 1;
    }
    putnl();
    poke8(BANK_WINDOW, 0xab);
    check(bdio_fcreate("OUTPUT  DAT", 3));
    handle <- check(bdio_fbinopenw("OUTPUT  DAT", 0));
    check(bdio_fbinwrite(handle, BANK_WINDOW, 2));
    check(bdio_fclose(handle));
    printf("normal end %w%n", bank_get());
    return 0;
}
"""

CRASH = """
byte main()
{
    bank_map(2, 6);
    printf("before fatal %w%n", bank_get());
    asm 0x11, 0x5a, 0xa8, :fatal;
    putsnl("unreachable");
    return 0;
}
"""

PROBE = """
byte main()
{
    printf("entry %w%n", bank_get());
    return 0;
}
"""


class BankProgramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src = Path(h.SRC)
            for pattern in ("*.h", "*.o"):
                for lib in (src / "bdos").glob(pattern):
                    shutil.copy(lib, folder)
            shutil.copy(src / "bc/runtime.o", folder)
            disk = shutil.copyfile(h.OS_DISK, folder / "bank.bdd")
            for name, body in (("store", STORE), ("transfer", TRANSFER),
                               ("crash", CRASH), ("probe", PROBE)):
                image = build(folder, name, HEADER + body)
                h.disc_put(disk, name.upper() + ".PRG", image)
            cls.data = bytes(range(256))
            h.disc_put(disk, "INPUT.DAT", cls.data, attributes=1)

            def inspect(paths):
                cls.written = h.read_file(paths["a"], "OUTPUT.DAT")[1]

            keys = folder / "keys.txt"
            keys.write_bytes(b"store\ntransfer\nprobe\ncrash\nprobe\nexit\n")
            out = h.run_session("bank", keys, disks={"a": disk},
                                inspect=inspect, max_instructions=15000000)
            cls.text = out.decode("latin-1").replace("\r", "")

    def test_independent_banks_and_restore(self):
        self.assertIn("data 0143 04 14\ndata 0153 05 15\ndata 0163 06 16\n"
                      "restored 0123", self.text)

    def test_file_calls_preserve_mapping_and_transfer_both_sectors(self):
        self.assertIn("io E0 0153\nio 20 0153\nio 02 0153\nio 20 0153\n"
                      + self.data.hex().upper() + "\n"
                      "io 00 0153\nio 10 0153\nio 02 0153\nio 10 0153",
                      self.text)
        self.assertEqual(self.written, b"\xab" + self.data[1:])

    def test_next_program_after_normal_return(self):
        self.assertRegex(self.text,
                         r"normal end 0153\s+A>probe[.\s]+entry 0123")

    def test_next_program_after_fatal_error(self):
        self.assertNotIn("unreachable", self.text)
        self.assertRegex(self.text, r"before fatal 0163\s+fatal error 5A at "
                         r"[0-9A-F]{4}\s+A>probe[.\s]+entry 0123")
