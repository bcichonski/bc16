"""E2E: BLINK links BASM2 on the BC64 (#207 T2, area bcc64, slow: minutes of emulator time).

A = bcc.bdd, B = a copy of work.bdd with the objects of the link that A lacks (the list comes from blink.py's module
list minus A's manifest). `blink basm2` writes BASM2.PRG on B; its bytes, sector count and attributes must equal
blink.py's link of the same objects and the built src/build/asm/basm2.prg.
"""
import unittest

import blink_tool_link as tool


class BlinkBasm2Tests(unittest.TestCase):
    def test_basm2_link_equals_blink_py_and_built_prg(self):
        tool.check_tool_link(self, "basm2")


if __name__ == "__main__":
    unittest.main()
