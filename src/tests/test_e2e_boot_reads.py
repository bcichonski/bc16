"""Check the real loader's sector sequence on both profiles and with a longer BDOS.SYS."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import e2e_harness as h
import ftool_mkdisc

LAUNCHER = os.path.join(h.SRC, "tests", "e2e_fdd_reads_launcher.py")
KERNEL = Path(h.SRC) / "bdos" / "bdos.prg"
EXTRA_SECTORS = 7


class BootReadsTests(unittest.TestCase):
    def check_boot(self, machine, disc=h.OS_DISK, extra_sectors=0):
        with tempfile.TemporaryDirectory() as tmp:
            trace = os.path.join(tmp, "reads.txt")
            with patch.dict(os.environ, {h.MACHINE_ENV: machine}):
                printer = h.run_session("boot_reads", h.golden_path("bdos_boot", "in"),
                                        disks={"a": disc}, launcher=LAUNCHER,
                                        extra_env={"BC64_TEST_FDD_READS": trace})
            with open(trace, encoding="ascii") as handle:
                reads = [tuple(map(int, line.split())) for line in handle]
            stderr = h.read_bytes(trace + ".stderr")

        # Exclude the ROM's boot sector and the shell's own disc reads.
        loader = [(sector, addr) for sector, addr in reads if 0x0f00 <= addr < 0x6000]
        count = (KERNEL.stat().st_size + h.SECTOR_SIZE - 1) // h.SECTOR_SIZE + extra_sectors
        self.assertEqual(loader, [(0x20 + i, 0x0f00 + i * h.SECTOR_SIZE) for i in range(count)])
        if machine == "bc64":
            self.assertRegex(stderr, rb"at 0f[0-9a-f]{2} is a bc8186 instruction; bc8183 CPU stopped")
        else:
            h.assert_markers(printer, [b"bDOS 1.1 shell", b"A>exit", b"bye!"])

    def test_os_disc_on_bc64_plus(self):
        self.check_boot("bc64+")

    def test_os_disc_on_bc64_stops_at_kernel(self):
        self.check_boot("bc64")

    def test_longer_kernel_loads_extra_sectors_and_boots(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Mirror the system-only manifest's relative paths under the temporary root.
            manifest = Path(tmp) / "work.bddmanifest"
            shutil.copyfile(Path(h.SRC) / manifest.name, manifest)
            bdos = Path(tmp) / "bdos"
            bdos.mkdir()
            shutil.copyfile(KERNEL.with_name("boot.sector"), bdos / "boot.sector")
            (bdos / KERNEL.name).write_bytes(KERNEL.read_bytes() + bytes(EXTRA_SECTORS * h.SECTOR_SIZE))
            disc = os.path.join(tmp, "padded.bdd")
            ftool_mkdisc.mkdisc(str(manifest), disc)
            self.check_boot("bc64+", disc, EXTRA_SECTORS)


if __name__ == "__main__":
    unittest.main()
