"""E2E: BCC3 identity corpus, libraries std stdio strings stdmem bdostls bdosargs bdosh bdioh random (#108 T3, AC 1, area bcc64): NAME.O equals `bc --obj` on the host's .IR."""
import unittest

import e2e_bcc3_lib as lib3


class Bcc3CorpusLibsTests(unittest.TestCase):
    def test_o_equals_bc_obj(self):
        for name, file_name in (("std", "std.b"), ("stdio", "stdio.b"), ("strings", "strings.b"), ("stdmem", "stdmem.b"), ("bdostls", "bdostls.b"), ("bdosargs", "bdosargs.b"), ("bdosh", "bdosh.b"), ("bdioh", "bdioh.b"), ("random", "random.b")):
            with self.subTest(source=name):
                lib3.check_identity(self, name, file_name)


if __name__ == "__main__":
    unittest.main()
