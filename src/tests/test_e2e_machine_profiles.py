"""E2E: the bc64 and bc64+ profiles are byte-identical on the real ROM and discs (decision D-7 of #299).

Each scenario boots the emulator once per profile (explicit --machine, whatever BC64_E2E_MACHINE says) and
compares the printer output and the bc64.dmp memory dump. Needs the built ROM and src/os.bdd.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

SESSION = os.path.join(h.TESTDATA, "smoke_session.txt")
PROFILES = ("bc64", "bc64+")


class ProfileIdentityTests(unittest.TestCase):
    def boot(self, machine, no_floppy, keys):
        """Run one profile; return (printer bytes, bc64.dmp bytes). The source discs are never touched."""
        with tempfile.TemporaryDirectory() as tmp:
            output = os.path.join(tmp, "out.txt")
            cmd = [sys.executable, h.BC64_PY, h.ROM, "--machine", machine, "--input", keys, "--output", output,
                   "--max-instructions", str(h.DEFAULT_MAX_INSTRUCTIONS)]
            if no_floppy:
                cmd.append("--no-floppy")
            else:
                disk_a = os.path.join(tmp, "a.bdd")
                disk_b = os.path.join(tmp, "b.bdd")
                shutil.copyfile(h.OS_DISK, disk_a)
                h.write_blank_disc(disk_b)
                cmd += ["--disk-a", disk_a, "--disk-b", disk_b]
            result = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
            self.assertEqual(result.returncode, 0, "%s: %s" % (machine, result.stderr.decode(errors="replace")))
            dump = os.path.join(tmp, "bc64.dmp")
            self.assertTrue(os.path.exists(dump), "%s: no bc64.dmp" % machine)
            return h.read_bytes(output), h.read_bytes(dump)

    def assert_identical(self, no_floppy, keys, marker):
        runs = {machine: self.boot(machine, no_floppy, keys) for machine in PROFILES}
        self.assertIn(marker, runs["bc64"][0])
        self.assertEqual(runs["bc64"][0], runs["bc64+"][0], "printer output differs between the profiles")
        self.assertEqual(runs["bc64"][1], runs["bc64+"][1], "bc64.dmp differs between the profiles")

    def test_smoke_session_on_os_disc_is_identical(self):
        self.assert_identical(False, SESSION, b"bDOS 1.1 shell")

    def test_no_floppy_monitor_session_is_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys = os.path.join(tmp, "keys.txt")
            with open(keys, "wb") as handle:
                handle.write(b"q\n")
            self.assert_identical(True, keys, b"bcOS")


if __name__ == "__main__":
    unittest.main()
