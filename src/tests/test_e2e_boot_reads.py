"""Check the real loader's sector sequence on both profiles (legacy disc) and with a longer 128 BDOS.SYS on bc128."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import e2e_harness as h
import ftool_mkdisc
import legacy_disc

LAUNCHER = os.path.join(h.SRC, "tests", "e2e_fdd_reads_launcher.py")
KERNEL = Path(h.SRC) / "build" / "bdos128" / "bdos128.prg"
EXTRA_SECTORS = 7
FIRST_KERNEL_SECTOR = 0x20
BOOT_LAST_SECTOR_OFFSET = 0x3d  # operand of the boot loader (bd_dend in boot.basm)


class BootReadsTests(unittest.TestCase):
    def check_boot(self, machine, disc, extra_sectors=0, sectors=None, marker=b"bDOS 1.1 shell"):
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
        if sectors is None:
            sectors = (KERNEL.stat().st_size + h.SECTOR_SIZE - 1) // h.SECTOR_SIZE
        count = sectors + extra_sectors
        self.assertEqual(loader, [(0x20 + i, 0x0f00 + i * h.SECTOR_SIZE) for i in range(count)])
        if machine == "bc64":
            self.assertRegex(stderr, rb"at 0f[0-9a-f]{2} is a bc8186 instruction; bc8183 CPU stopped")
        else:
            h.assert_markers(printer, [marker, b"A>exit", b"bye!"])

    def check_legacy_boot(self, machine):
        with tempfile.TemporaryDirectory() as tmp:
            disc = legacy_disc.unpack_to(os.path.join(tmp, "legacy.bdd"))
            # The catalog holds the whole reserved slot; mkdisc writes the last loaded sector into the boot sector.
            sectors = h.read_bytes(disc)[BOOT_LAST_SECTOR_OFFSET] - FIRST_KERNEL_SECTOR + 1
            self.check_boot(machine, disc, sectors=sectors)

    def test_os_disc_on_bc64_plus(self):
        self.check_legacy_boot("bc64+")

    def test_os_disc_on_bc64_stops_at_kernel(self):
        self.check_legacy_boot("bc64")

    def test_longer_kernel_loads_extra_sectors_and_boots(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Mirror the system-only manifest's relative paths under the temporary root.
            manifest = Path(tmp) / "work.bddmanifest"
            shutil.copyfile(Path(h.SRC) / manifest.name, manifest)
            boot = Path(tmp) / "bdos"
            boot.mkdir()
            shutil.copyfile(Path(h.SRC) / "bdos" / "boot.sector", boot / "boot.sector")
            system = Path(tmp) / KERNEL.relative_to(h.SRC)
            system.parent.mkdir(parents=True)
            system.write_bytes(KERNEL.read_bytes() + bytes(EXTRA_SECTORS * h.SECTOR_SIZE))
            disc = os.path.join(tmp, "padded.bdd")
            ftool_mkdisc.mkdisc(str(manifest), disc)
            self.check_boot("bc128", disc, EXTRA_SECTORS, marker=b"bDOS 1.5 shell")


if __name__ == "__main__":
    unittest.main()
