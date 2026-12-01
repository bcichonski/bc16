"""E2E: basm + basm2 assemble the library modules stdmema, bdosa, fddtesta like bc81asmc --obj (#119 T8, A3, area bcc64).

The modules of src/bdos (#122) are copied to the work disc (STEM.BAS) with the headers they #include, assembled on the
BC64 and compared with bc81asmc --obj up to END. The library modules are split over several test modules so that they
run in parallel (pass 1 takes about 1.9 s of emulator time per line of source, pass 2 more).
"""
import unittest

from e2e_basm_lib import assemble_modules


class BasmLib4Tests(unittest.TestCase):
    def test_library_modules_are_identical_to_bc81asmc_obj(self):
        assemble_modules(self, "basm_lib_4", ["stdmema", "bdosa", "fddtesta"], [])


if __name__ == "__main__":
    unittest.main()
