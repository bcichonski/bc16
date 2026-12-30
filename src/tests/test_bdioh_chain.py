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
        self.assertEqual(0xfe00, start)
        self.assertEqual(45, size)
        # in the common area: after the five file buffers, before the common code
        self.assertGreaterEqual(start, d["BDIO_FDESCBUF_ADDR"] +
                                5 * d["BDIO_SECTBUF_LEN"])
        self.assertLessEqual(start + size, d["COM_CODE"])
        # the used map stays in bank 7, below the bdos heap
        self.assertLessEqual(d["BDIO_USEDMAP_ADDR"] + d["BDIO_USEDMAP_LEN"],
                             int(heap[1], 0))

    def test_only_chain_dispatches_on_1b(self):
        d = dict(defines())
        source = (BDOS / "bdiorw.b").read_text()
        calls = re.findall(r"regA\s*=\s*(BDIO_\w+)", source)
        self.assertEqual(["BDIO_CHAIN"], [c for c in calls if d[c] == 0x1b])


if __name__ == "__main__":
    unittest.main()
