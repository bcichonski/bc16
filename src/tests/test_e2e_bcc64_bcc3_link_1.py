"""E2E: link on the BC64 (#108 T4, AC 2, D6, area bcc64): hello (live run) and ls (live run)."""
import unittest

import e2e_bcc3_link_lib as link
import e2e_harness as h


class Bcc3Link1Tests(unittest.TestCase):
    def test_hello_prg_equals_built_image_and_runs(self):
        out, _ = link.link_session(self, "bcc3_link_hello", "hello", "helloworld.b", commands=["b:hello"])
        h.assert_markers(out, [b"blink: HELLO -> HELLO.PRG", b"Hello world!", b"10"])

    def test_ls_prg_equals_built_image_and_runs(self):
        out, _ = link.link_session(self, "bcc3_link_ls", "ls", "ls.b", commands=["b:ls"])
        h.assert_markers(out, [b"blink: LS -> LS.PRG", b"LS"])


if __name__ == "__main__":
    unittest.main()
