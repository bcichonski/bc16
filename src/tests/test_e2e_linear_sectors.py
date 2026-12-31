"""The raw sector calls of bdio take one linear sector number (#40)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import ftool_mkdisc

SRC = Path(h.SRC)
SIZE = h.SECTOR_SIZE
LAST = ftool_mkdisc.DISC_SECTORS - 1
MIDDLE = 0x123
# The disc end, two numbers whose track byte would wrap to track 0, and the largest number.
BAD = (LAST + 1, 0x1000, 0x1008, 0xffff)

HEADER = """#code 0x4000
#heap 0xe000
#include std.b
#include bdosh.b
#include stdio.b
#include bdioh.h
"""

# Copies three sectors of drive B: first -> last, last -> middle, middle -> first.
VALID = """
byte main()
{
    bdio_setdrive(BDIO_DRIVEB, TRUE);
    printf("read %x", bdio_readsect(0x0000, 0x8000));
    printf(" %x", bdio_readsect(@LAST@, 0x8080));
    printf(" %x%n", bdio_readsect(@MIDDLE@, 0x8100));
    printf("write %x", bdio_writesect(@LAST@, 0x8000));
    printf(" %x", bdio_writesect(@MIDDLE@, 0x8080));
    printf(" %x%n", bdio_writesect(0x0000, 0x8100));
    bdio_setdrive(BDIO_DRIVEA, TRUE);
    return 0;
}
"""

INVALID = """
byte probe(word sector)
{
    mfill(0x8000, 128, 0xee);
    printf("%w read %x", sector, bdio_readsect(sector, 0x8000));
    printf(" kept %x", peek8(0x8000));
    printf(" write %x", bdio_writesect(sector, 0x8000));
    printf(" next %x%n", bdio_readsect(@LAST@, 0x8080));
    return 0;
}

byte main()
{
    bdio_setdrive(BDIO_DRIVEB, TRUE);
@PROBES@
    bdio_setdrive(BDIO_DRIVEA, TRUE);
    return 0;
}
"""


def build(folder, name, source):
    source = source.replace("@LAST@", hex(LAST)).replace("@MIDDLE@", hex(MIDDLE))
    (folder / (name + ".b")).write_text(HEADER + source, encoding="ascii")
    for args in ((SRC / "bc/bc.py", "--obj", name + ".b"),
                 (SRC / "blink.py", name, "--lib", folder)):
        subprocess.run([sys.executable, *args], cwd=folder, check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=300)
    return (folder / (name + ".prg")).read_bytes()


class LinearSectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        for pattern in ("*.h", "*.o"):
            for lib in (SRC / "bdos").glob(pattern):
                shutil.copy(lib, cls.folder)
        shutil.copy(SRC / "bc/runtime.o", cls.folder)
        cls.system = shutil.copyfile(h.OS_DISK, cls.folder / "system.bdd")
        probes = "\n".join("    probe(%s);" % hex(sector) for sector in BAD)
        h.disc_put(cls.system, "VALID.PRG", build(cls.folder, "valid", VALID))
        h.disc_put(cls.system, "INVALID.PRG", build(cls.folder, "invalid", INVALID.replace("@PROBES@", probes)))
        # The catalog stays empty; every other sector holds its own number.
        cls.image = b"".join(
            bytes(SIZE) if ftool_mkdisc.CATALOG_START <= sector < ftool_mkdisc.SYSTEM_START
            else sector.to_bytes(2, "big") * (SIZE // 2) for sector in range(LAST + 1))
        cls.scratch = cls.folder / "scratch.bdd"
        cls.scratch.write_bytes(cls.image)

    def run_program(self, name):
        """Run one program; return its output and drive B's image."""
        images = []
        keys = self.folder / (name + ".txt")
        keys.write_bytes(("%s\nexit\n" % name).encode("ascii"))
        out = h.run_session("linear_sectors_" + name, keys,
                            disks={"a": self.system, "b": self.scratch}, max_instructions=10000000,
                            inspect=lambda paths: images.append(h.read_bytes(paths["b"])))
        self.assertIn(b"bye!", out)
        return out.decode("latin-1"), images[0]

    def sector(self, number):
        return self.image[number * SIZE:(number + 1) * SIZE]

    def test_first_last_and_middle_sector_by_linear_number(self):
        out, image = self.run_program("valid")
        self.assertIn("read 00 00 00", out)
        self.assertIn("write 00 00 00", out)
        expected = bytearray(self.image)
        for source, target in ((0, LAST), (LAST, MIDDLE), (MIDDLE, 0)):
            expected[target * SIZE:(target + 1) * SIZE] = self.sector(source)
        self.assertEqual(bytes(expected), image)

    def test_sector_past_the_end_is_a_drive_error_and_changes_nothing(self):
        out, image = self.run_program("invalid")
        for sector in BAD:
            with self.subTest(sector=hex(sector)):
                self.assertIn("%04X read E2 kept EE write E3 next 00" % sector, out)
        self.assertTrue(image == self.image, "drive B changed")


if __name__ == "__main__":
    unittest.main()
