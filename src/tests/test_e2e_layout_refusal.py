"""E2E: programs of the 128 layout and of the legacy layout refuse each other (#307).

A 128 program on the frozen legacy disc (legacy_disc) prints its own message; the 128 shell refuses a legacy
program and a system image. After every refusal the prompt is back and `ls` runs.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import e2e_harness as h
import legacy_disc

BDOS = os.path.join(h.SRC, "bdos")
LIMIT = 50000000
NEEDS_128 = b"needs bDOS 1.5 (bc128)"
NOT_128 = b"error: F5 not a bc128 program"
LS_OUTPUT = b"catalog entries free"
PROGRAM = """#code 0x4000
#heap 0x8000
#include std.b
#include bdosh.b
#include stdio.b
byte main()
{
    putsnl("it runs");
}
"""


class LayoutRefusalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = folder.name

    def path(self, name):
        return os.path.join(self.tmp, name)

    def session(self, keys, disks, machine="bc128"):
        script = self.path("session.in.txt")
        with open(script, "w", newline="\n") as handle:
            handle.write(keys)
        with mock.patch.dict(os.environ, {h.MACHINE_ENV: machine}):
            return h.run_session("layout_refusal", script, disks=disks, max_instructions=LIMIT)

    def after(self, out, command):
        """What the shell printed after `command`, up to the next prompt."""
        _, found, rest = out.partition(b"A>" + command + b"\n")
        self.assertTrue(found, "%r was not typed at a prompt:\n%s" % (command, out.decode("latin-1")[-1500:]))
        text, found, _ = rest.partition(b"A>")
        self.assertTrue(found, "no prompt after %r:\n%s" % (command, out.decode("latin-1")[-1500:]))
        return text

    def assert_refused_then_ls(self, out, message, *commands):
        for command in commands:
            self.assertIn(message, self.after(out, command))
            self.assertNotIn(b"Hello world!", self.after(out, command))
        h.assert_markers(out, [message] * len(commands) + [b"A>ls", LS_OUTPUT, b"bye!"])

    def check_legacy_system(self, machine):
        legacy = legacy_disc.unpack_to(self.path("legacy.bdd"))
        out = self.session("b:hellowrd\nb:texted\nls\nexit\n", {"a": legacy, "b": h.UTILS_DISK}, machine)
        self.assertIn(b"bDOS 1.1 shell", out)
        self.assert_refused_then_ls(out, NEEDS_128, b"b:hellowrd", b"b:texted")

    def test_128_programs_refuse_the_legacy_system_on_bc64_plus(self):
        self.check_legacy_system("bc64+")

    def test_128_programs_refuse_the_legacy_system_on_bc128(self):
        self.check_legacy_system("bc128")

    def test_shell_refuses_legacy_programs(self):
        legacy = legacy_disc.unpack_to(self.path("legacy.bdd"))
        # the 128 program first: its descriptor must not stand in for the missing one
        out = self.session("hellowrd\nb:ls\nb:hellowrd\nls\nexit\n", {"a": h.OS_DISK, "b": legacy})
        self.assertIn(b"Hello world!", self.after(out, b"hellowrd"))
        self.assert_refused_then_ls(out, NOT_128, b"b:ls", b"b:hellowrd")

    def test_shell_refuses_a_system_image(self):
        # the kernel holds the descriptor of the 128 layout, but is linked below the program address
        image = h.read_bytes(os.path.join(BDOS, "bdos.prg"))
        self.assertEqual(b"BP\x01\x28", image[4:8])
        disk = self.path("a.bdd")
        shutil.copyfile(h.OS_DISK, disk)
        h.disc_put(disk, "KERNEL.PRG", image)
        self.assert_refused_then_ls(self.session("kernel\nls\nexit\n", {"a": disk}), NOT_128, b"kernel")

    def test_programs_run_on_the_128_disc(self):
        out = self.session("ls\nb:texted\nq\nexit\n", {"a": h.OS_DISK, "b": h.UTILS_DISK})
        h.assert_markers(out, [b"bDOS 1.5 shell", b"A>ls", LS_OUTPUT, b"A>b:texted", b"TextEd", b"texted>q",
                               b"A>exit", b"bye!"])
        self.assertNotIn(b"error", out)

    def run_tool(self, tool, *args):
        result = subprocess.run([sys.executable, os.path.join(h.SRC, tool)] + list(args), cwd=self.tmp,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_a_flat_and_a_linked_program_run(self):
        for pattern in ("*.b", "*.h", "*.o"):
            for path in glob.glob(os.path.join(BDOS, pattern)):
                shutil.copy(path, self.tmp)
        with open(self.path("e2eprog.b"), "w", newline="\n") as handle:
            handle.write(PROGRAM)
        self.run_tool("bc/bc.py", "--obj", "e2eprog.b")
        self.run_tool("blink.py", "e2eprog", "--lib", os.path.join(h.SRC, "bc"))
        self.run_tool("bc/bc.py", "e2eprog.b")
        self.run_tool("bc81asmc/bc81asmc.py", "--btap", "e2eprog.basm")
        self.run_tool("ftool.py", "btap2bin", "e2eprog.btap", "e2eprog.bin")
        disk = self.path("a.bdd")
        shutil.copyfile(h.OS_DISK, disk)
        h.disc_put(disk, "LINKED.PRG", h.read_bytes(self.path("e2eprog.prg")))
        h.disc_put(disk, "FLAT.PRG", h.read_bytes(self.path("e2eprog.bin")))
        out = self.session("linked\nflat\nexit\n", {"a": disk})
        for command in (b"linked", b"flat"):
            self.assertIn(b"it runs", self.after(out, command))


if __name__ == "__main__":
    unittest.main()
