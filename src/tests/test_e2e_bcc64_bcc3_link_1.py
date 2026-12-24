"""E2E: link on the BC64 (#108 T4, AC 2, D6, area bcc64): hello (BCC3 then BLINK, live run) and ls (live run).

hello is the end-to-end path: bcc3 compiles the program and its libraries on the BC64, blink links them. ls links the host
objects (the BCC3 corpus tests prove them equal to the BCC3 objects, #319 T10).
"""
import unittest

import e2e_bcc3_link_lib as link
import e2e_harness as h


class Bcc3Link1Tests(unittest.TestCase):
    def test_hello_prg_equals_built_image_and_runs(self):
        out, _ = link.link_session(self, "bcc3_link_hello", [("hello", "helloworld.b")],
                                   commands=["b:hello"], via_bcc3=("hello",))
        h.assert_markers(out, [b"blink: HELLO -> HELLO.PRG", b"Hello world!", b"10"])

    def test_ls_prg_equals_built_image_and_runs(self):
        out, _ = link.link_session(self, "bcc3_link_ls", [("ls", "ls.b")], commands=["b:ls"])
        h.assert_markers(out, [b"blink: LS -> LS.PRG", b"LS"])


if __name__ == "__main__":
    unittest.main()
