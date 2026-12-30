"""E2E: both profiles run the same bcOS monitor, but only bc64+ runs the bc8186 system disc.

"Both profiles" in that line means bc64 and bc64+. The bc128 tests boot bc64+ and bc128 and compare them:
the printer output and bc64.dmp must be identical for the smoke session on the system disc and for a monitor
session without a floppy, and a system disc boot must execute the same number of instructions until the halt.

Each scenario boots both profiles explicitly, whatever BC64_E2E_MACHINE says.
The system disc is the frozen legacy one of the bc64-v2.0 release (legacy_disc).
Needs the built ROM.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import legacy_disc
from bc64.bc64_env import ScriptedEnvironment
from bc64.bc64_machine import Bc64, import_rom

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
                legacy_disc.unpack_to(disk_a)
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
            legacy_disc.unpack_to(disk_a)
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

    def assert_bc128_matches_bc64_plus(self, no_floppy, keys, markers):
        printer, dump = self.boot("bc64+", no_floppy, keys)
        h.assert_markers(printer, markers)
        self.assertEqual(len(dump), 0x10000)
        banked_printer, banked_dump = self.boot("bc128", no_floppy, keys)
        self.assertEqual(banked_printer, printer, "printer output differs between the profiles")
        self.assertEqual(banked_dump, dump, "bc64.dmp differs between the profiles")

    def test_bc128_smoke_session_matches_bc64_plus(self):
        self.assert_bc128_matches_bc64_plus(False, SESSION,
                                            [b"bDOS 1.1 shell", b"Hello world!", b"A>exit", b"bye!"])

    def test_bc128_no_floppy_monitor_matches_bc64_plus(self):
        self.assert_bc128_matches_bc64_plus(True, h.golden_path("bcos_quit", "in"),
                                            [b"bcOS 1.3", b"> q", b"fatal error F0"])

    def boot_instruction_count(self, machine):
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            disk_b = os.path.join(tmp, "b.bdd")
            legacy_disc.unpack_to(disk_a)
            h.write_blank_disc(disk_b)
            env = ScriptedEnvironment(debug=False, disk_a=disk_a, disk_b=disk_b, input_source=io.BytesIO(b"exit\n"))
            with contextlib.closing(env), contextlib.redirect_stdout(io.StringIO()) as printer:
                computer = Bc64(env, debug=False, machine=machine)
                import_rom(h.ROM, env, computer.mem)
                computer.write_top_kil()
                self.assertTrue(computer.run(h.DEFAULT_MAX_INSTRUCTIONS), machine + " reached the instruction limit")
                self.assertIn("A>exit", printer.getvalue())
                self.assertIn("bye!", printer.getvalue())
                self.assertGreater(computer.instructions_executed, 0)
                return computer.instructions_executed

    def test_bc128_boot_to_halt_instruction_count_matches_bc64_plus(self):
        self.assertEqual(self.boot_instruction_count("bc64+"), self.boot_instruction_count("bc128"))


if __name__ == "__main__":
    unittest.main()
