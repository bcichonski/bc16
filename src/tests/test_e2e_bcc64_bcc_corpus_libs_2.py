"""E2E: BCC identity corpus, libraries bdosargs bdosh (#106 T4, AC 1, area bcc64): NAME.TOK equals `bc --tok`."""
import unittest

import e2e_bcc_corpus_lib as lib


class BccCorpusLibs2Tests(unittest.TestCase):
    def test_tok_equals_bc_tok(self):
        for name in ("bdosargs", "bdosh",):
            with self.subTest(source=name):
                lib.check_identity(self, name, name + ".b")


if __name__ == "__main__":
    unittest.main()
