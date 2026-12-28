"""E2E: both profiles run the same bcOS monitor, but only bc64+ runs the bc8186 system disc.

Each scenario boots both profiles explicitly, whatever BC64_E2E_MACHINE says.
Needs the built ROM and src/os.bdd.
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

    def test_smoke_session_on_os_disc_runs_on_bc64_plus_and_stops_on_bc64(self):
        printer, _ = self.boot("bc64+", False, SESSION)
        for marker in (b"bDOS 1.1 shell", b"Hello world!", b"A>exit", b"bye!"):
            self.assertIn(marker, printer)

        # Capture stderr too: the bc8183 must stop at BDOS.SYS's entry stub.
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            disk_b = os.path.join(tmp, "b.bdd")
            output = os.path.join(tmp, "out.txt")
            shutil.copyfile(h.OS_DISK, disk_a)
            h.write_blank_disc(disk_b)
            cmd = [sys.executable, h.BC64_PY, h.ROM, "--machine", "bc64", "--input", SESSION,
                   "--output", output, "--disk-a", disk_a, "--disk-b", disk_b,
                   "--max-instructions", str(h.DEFAULT_MAX_INSTRUCTIONS)]
            result = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertRegex(result.stderr, rb"^mov xsxi, pair at 0f[0-9a-f]{2} is a bc8186 instruction; "
                                            rb"bc8183 CPU stopped\r?\n\Z")
            self.assertEqual(os.path.getsize(os.path.join(tmp, "bc64.dmp")), 0x10000)
            self.assertNotIn(b"bDOS 1.1 shell", h.read_bytes(output))

    def test_no_floppy_monitor_session_is_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            keys = os.path.join(tmp, "keys.txt")
            with open(keys, "wb") as handle:
                handle.write(b"q\n")
            self.assert_identical(True, keys, b"bcOS")


if __name__ == "__main__":
    unittest.main()
