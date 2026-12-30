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

    def test_bdiosect_is_identical_to_bc81asmc_obj(self):
        # Supply the layout and declarations normally provided by the staged bdioa module.
        folder = os.path.join(h.SRC, "bdos", "bc128")
        with open(os.path.join(folder, "bdiosect.basm"), "rb") as handle:
            sections = handle.read()
        constants = (b"BDIO_VAR_FATAL_SP", b"BDIO_VAR_FATAL_STACKHEAD", b"COM_RUN")
        with open(os.path.join(folder, "layout.h"), "rb") as handle:
            defines = b"".join(line for line in handle if line.startswith(b"#define ")
                               and line.split()[1] in constants)
        declarations = (b".global F_bdio_run\n.global F_bdio_install\n"
                        b".extern sys_stackhead\n.extern peek16\n.extern poke16\n.extern bdio_call\n")
        if b":stackvar8gt16" in sections:
            declarations += b".extern stackvar8gt16\n"
        self.assert_identical([("BDIOSECT", defines + declarations + sections)])


if __name__ == "__main__":
    unittest.main()
