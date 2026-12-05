"""E2E: the errors of pass 2 of the assembler, BASM2.PRG (#119 T3, area bcc64).

Each source passes pass 1 (basm) and has one error that only pass 2 sees: here the names never defined (reported at
the end of its first read, at the line of the first occurrence), the name classes (declarations may come in any order,
#188) and a relative jump to a label of the same section that is out of range (filled in place by pass 2, so it is an
assembler error with the flat wording); more rules are in test_e2e_basm2_order.
BASM2 prints "NAME.EXT:line: error: text" with the wording of bc81asmc --obj (checked here against the host too),
stops, deletes the unfinished NAME.O and leaves NAME.BAI on the work disc B. basm.bdd is drive A.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
MAX_INSTRUCTIONS = 900000000

# (name, source, line, the expected text)
CASES = (
    ("U1", b"nop\ncal :nowhere\nret\n", 2, b"undefined label ':nowhere'"),
    ("G1", b".global gone\nnop\n", 1, b"'.global gone' is never defined"),
    ("X1", b".extern ext\next: nop\n", 2, b"'ext' is declared .extern (line 1) and must not be defined in this module"),
    ("X2", b"ext: nop\n.extern ext\n", 1, b"'ext' is declared .extern (line 2) and must not be defined in this module"),
    ("F1", b"jmr z, :far\n.db '" + b"a" * 70 + b"'\n.db '" + b"b" * 70 + b"'\nfar: ret\n", 1,
     b"label ':far' too far away for relative 7bit jump (142 bytes)"),
)


def oracle_errors(name, source):
    """The diagnostics bc81asmc --obj prints for the source."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name.lower() + ".basm")
        with open(path, "wb") as handle:
            handle.write(source)
        result = subprocess.run([sys.executable, ASMC, "--obj", path], cwd=tmp, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        return result.returncode, result.stdout + result.stderr


class Basm2ErrorMixin:
    """The cases of CASES on the host and on the BC64 (shared with test_e2e_basm2_order)."""
    CASES = ()

    def test_the_host_reports_the_same_errors(self):
        for name, source, line, text in self.CASES:
            with self.subTest(case=name):
                code, out = oracle_errors(name, source)
                self.assertNotEqual(0, code)
                self.assertIn(b"%s.basm:%d:" % (name.lower().encode(), line), out)
                self.assertIn(b": error: " + text, out)

    def test_each_error_prints_its_line_and_leaves_no_object(self):
        found = {}

        def inspect(paths):
            found["b"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            commands = []
            for name, source, _, _ in self.CASES:
                h.disc_put(disk_b, name + ".BAS", source)
                commands += [b"basm b:" + name.lower().encode(), b"basm2 b:" + name.lower().encode()]
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm2_errors", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        h.assert_markers(out, [b"%s.BAS:%d: error: %s" % (name.encode(), line, text)
                               for name, _, line, text in self.CASES])
        self.assertEqual(len(self.CASES), out.count(b": error: "))
        for name, _, _, _ in self.CASES:
            self.assertNotIn(name + ".O", found["b"])
            self.assertIn(name + ".BAI", found["b"])


class Basm2ErrorTests(Basm2ErrorMixin, unittest.TestCase):
    CASES = CASES


if __name__ == "__main__":
    unittest.main()
