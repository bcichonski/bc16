"""Layout and call number of the shell's pending command (#132)."""
from pathlib import Path
import re
import unittest

from test_bdioh_codes import BDIOH, defines

BDOS = Path(BDIOH).parent


class BdiohChainTests(unittest.TestCase):
    def test_command_buffer_fits_between_used_map_and_heap(self):
        d = dict(defines())
        start = d["BDIO_CHAINADDR"]
        size = d["BDIO_CMDPROMPTLEN"]  # shared by the two command lines
        heap = re.search(r"^#heap (\w+)", (BDOS / "bdos.b").read_text(), re.M)
        self.assertEqual(0x5f00, start)
        self.assertEqual(45, size)
        self.assertGreaterEqual(start, d["BDIO_USEDMAP_ADDR"] +
                                d["BDIO_USEDMAP_LEN"])
        self.assertLessEqual(start + size, int(heap[1], 0))

    def test_only_chain_dispatches_on_1b(self):
        d = dict(defines())
        source = (BDOS / "bdiorw.b").read_text()
        calls = re.findall(r"regA\s*=\s*(BDIO_\w+)", source)
        self.assertEqual(["BDIO_CHAIN"], [c for c in calls if d[c] == 0x1b])


if __name__ == "__main__":
    unittest.main()
