"""E2E: BCC3 identity corpus, programs rm cha cat (#108 T3, AC 1, area bcc64): NAME.O equals `bc --obj` on the host's .IR."""
import unittest

import e2e_bcc3_lib as lib3


class Bcc3CorpusPrograms2Tests(unittest.TestCase):
    def test_o_equals_bc_obj(self):
        for name, file_name in (("rm", "rm.b"), ("cha", "cha.b"), ("cat", "cat.b")):
            with self.subTest(source=name):
                lib3.check_identity(self, name, file_name)


if __name__ == "__main__":
    unittest.main()
