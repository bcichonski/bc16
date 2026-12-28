"""Static checks of the PRE work areas in BCC and BASM (#249)."""
from pathlib import Path
import re
import unittest

BCC64 = Path(__file__).resolve().parents[1] / "bcc64"
DEFINE = re.compile(r"^#define\s+(\w+)\s+(0x[0-9a-fA-F]+|\d+)", re.M)


def defines(module):
    header = (BCC64 / (module + ".h")).read_text(encoding="latin-1")
    return {name: int(value, 0) for name, value in DEFINE.findall(header)}


class PreMapTests(unittest.TestCase):
    def test_context_and_table_fit_between_heap_and_next_area(self):
        pre = defines("pre")
        self.assertEqual(128, pre["PRE_HEADSLEN"])
        for program, following in (("bcc", "BCC_IDS"), ("basm", "BASM_BAI")):
            with self.subTest(program=program):
                source = (BCC64 / (program + ".b")).read_text(encoding="latin-1")
                heap = re.search(r"^#heap\s+(\w+)", source, re.M)
                d = defines(program)
                prefix = program.upper()
                context = d[prefix + "_PRE"]
                table = d[prefix + "_TABLE"]
                capacity = d[prefix + "_TABLELEN"]
                self.assertGreaterEqual(context, int(heap[1], 0))
                self.assertLessEqual(context + pre["PRE_CTX_LEN"], table)
                self.assertGreater(capacity, pre["PRE_HEADSLEN"])
                self.assertLessEqual(table + capacity, d[following])


if __name__ == "__main__":
    unittest.main()
