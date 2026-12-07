"""E2E: BCC identity corpus, program texted (#106 T4, AC 1, area bcc64): NAME.TOK equals `bc --tok`."""
import unittest

import e2e_bcc_corpus_lib as lib


class BccCorpusTextedTests(unittest.TestCase):
    def test_tok_equals_bc_tok(self):
        for name in ("texted",):
            with self.subTest(source=name):
                lib.check_identity(self, name, name + ".b", max_instructions=2000000000, timeout=1800)


if __name__ == "__main__":
    unittest.main()
