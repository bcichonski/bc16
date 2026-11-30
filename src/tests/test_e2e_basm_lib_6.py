"""E2E: basm + basm2 assemble the library module bdioa like bc81asmc --obj (#119 T8, A3, area bcc64).

bdioa #includes bdioh.h, whose 132 #defines take 3,545 bytes of the PRE define table of pass 1 (BASM_TABLELEN). The module
is copied to the work disc (BDIOA.BAS) with the header, assembled on the BC64 and compared with bc81asmc --obj up to END.
"""
import unittest

from e2e_basm_lib import assemble_modules


class BasmLib6Tests(unittest.TestCase):
    def test_library_modules_are_identical_to_bc81asmc_obj(self):
        assemble_modules(self, "basm_lib_6", ["bdioa"], ["bdioh.h"])


if __name__ == "__main__":
    unittest.main()
