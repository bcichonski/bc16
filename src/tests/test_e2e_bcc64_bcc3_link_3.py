"""E2E: link on the BC64 (#108 T4, AC 2, D6, area bcc64): programs cha cat."""
import unittest

import e2e_bcc3_link_lib as link


class Bcc3Link3Tests(unittest.TestCase):
    def test_prg_equals_built_image(self):
        for name in ("cha", "cat"):
            with self.subTest(program=name):
                link.link_session(self, "bcc3_link_" + name, name, name + ".b")


if __name__ == "__main__":
    unittest.main()
