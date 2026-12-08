"""E2E: BCC3 identity corpus, programs helloworld ls cp (#108 T3, AC 1, area bcc64): NAME.O equals `bc --obj` on the host's .IR."""
import unittest

import e2e_bcc3_lib as lib3


class Bcc3CorpusPrograms1Tests(unittest.TestCase):
    def test_o_equals_bc_obj(self):
        for name, file_name in (("hello", "helloworld.b"), ("ls", "ls.b"), ("cp", "cp.b")):
            with self.subTest(source=name):
                lib3.check_identity(self, name, file_name)


if __name__ == "__main__":
    unittest.main()
