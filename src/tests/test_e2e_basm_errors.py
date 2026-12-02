"""E2E: the errors of pass 1 of the assembler, BASM.PRG (#119 T2, area bcc64).

Each source has one error. BASM prints "NAME.EXT:line: error: text" for the first error, stops and deletes the
unfinished NAME.BAI, so no .BAI is left on the work disc B. basm.bdd is drive A.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
MAX_INSTRUCTIONS = 900000000

# (file, source, the expected diagnostic line)
CASES = (
    ("E1.BAS", b"nop\nfoo a\n", b"E1.BAS:2: error: unknown mnemonic: foo"),
    ("E2.BAS", b"mov a, 0x100\n", b"E2.BAS:1: error: bad operand: mov a, 0x100"),
    ("E3.BAS", b"  add af, csci ; the flags would be lost (A8)\n", b"E3.BAS:1: error: bad operand: add af, csci"),
    ("E4.BAS", b"sub csci, csci\n", b"E4.BAS:1: error: bad operand: sub csci, csci"),
    ("E5.BAS", b"out #cs, 0x41\n", b"E5.BAS:1: error: bad operand: out #cs, 0x41"),
    ("E6.BAS", b"x: .def k\n", b"E6.BAS:1: error: malformed .def"),
    ("E7.BAS", b"nop\n#include nofile.h\n", b"E7.BAS:2: error: file not found: NOFILE.H"),
    ("E8.BAS", b"#include bad.h\nnop\n", b"BAD.H:2: error: unexpected line in a header"),
    ("E9.BAS", b".def k, 0x0001\nnop\n.org 0x0100\n", b"E9.BAS:3: error: .org must come before any code or label"),
)


class BasmErrorTests(unittest.TestCase):
    def test_each_error_prints_its_line_and_leaves_no_bai(self):
        found = {}

        def inspect(paths):
            found["b"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            h.disc_put(disk_b, "BAD.H", b"// a header\nmov a, 0x01\n")
            for name, data, _ in CASES:
                h.disc_put(disk_b, name, data)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(b"basm b:" + name.split(".")[0].encode() + b"\n" for name, _, _ in CASES)
                             + b"exit\n")
            out = h.run_session("basm_errors", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        h.assert_markers(out, [line for _, _, line in CASES])
        self.assertEqual(len(CASES), out.count(b": error: "))
        self.assertEqual([], [name for name in found["b"] if name.endswith(".BAI")])


if __name__ == "__main__":
    unittest.main()
