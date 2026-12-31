"""BASM and BASM2 must assemble PRE's hot loops byte-for-byte like bc81asmc --obj."""
import os
import unittest

import e2e_harness as h
from test_e2e_basm_obj import BasmObjMixin


class BasmPreaTests(BasmObjMixin, unittest.TestCase):
    def test_prea_is_identical_to_bc81asmc_obj(self):
        with open(os.path.join(h.SRC, "bcc64", "prea.basm"), "rb") as handle:
            self.assert_identical([("PREA", handle.read())])

    def test_basma_is_identical_to_bc81asmc_obj(self):
        with open(os.path.join(h.SRC, "bcc64", "basma.basm"), "rb") as handle:
            self.assert_identical([("BASMA", handle.read())])

    def test_basm2a_is_identical_to_bc81asmc_obj(self):
        with open(os.path.join(h.SRC, "bcc64", "basm2a.basm"), "rb") as handle:
            self.assert_identical([("BASM2A", handle.read())])


if __name__ == "__main__":
    unittest.main()
