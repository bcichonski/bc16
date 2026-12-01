"""E2E: the A14 order errors of pass 2 of the assembler, BASM2.PRG (#119 T3, area bcc64).

The same check as test_e2e_basm2_errors for more rules: a .def used before its .def (reported at the use), a duplicate
section, and a relative jump to a local constant in a relocatable module.
"""
import unittest

from test_e2e_basm2_errors import Basm2ErrorMixin

CASES = (
    ("D1", b"cal :k\n.def k, 0x0005\n", 1, b"'k' is used before its .def (line 2); with --obj a .def must come first"),
    ("S1", b".sect a\nnop\n.sect a\n", 3, b"duplicate section 'a' (first started at line 1)"),
    ("R1", b".def k, 0x0005\njmr z, :k\n", 2, b"relative jump to the constant ':k' needs an .org file with --obj"),
)


class Basm2OrderTests(Basm2ErrorMixin, unittest.TestCase):
    CASES = CASES


if __name__ == "__main__":
    unittest.main()
