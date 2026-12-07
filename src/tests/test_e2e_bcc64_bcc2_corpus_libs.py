"""E2E: BCC2 identity corpus, libraries std stdio strings stdmem bdostls bdosargs bdosh bdioh random (#107 T3, AC 1, area bcc64): NAME.IR equals `bc --ir` on the host's .TOK."""
import unittest

import e2e_bcc2_lib as lib2


class Bcc2CorpusLibsTests(unittest.TestCase):
    def test_ir_equals_bc_ir(self):
        for name, file_name in (("std", "std.b"), ("stdio", "stdio.b"), ("strings", "strings.b"), ("stdmem", "stdmem.b"), ("bdostls", "bdostls.b"), ("bdosargs", "bdosargs.b"), ("bdosh", "bdosh.b"), ("bdioh", "bdioh.b"), ("random", "random.b")):
            with self.subTest(source=name):
                lib2.check_identity(self, name, file_name)


if __name__ == "__main__":
    unittest.main()
