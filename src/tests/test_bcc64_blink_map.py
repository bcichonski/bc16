"""Static checks of the memory map of BLINK (#207): src/bcc64/blink.h (silent; the header is only read)."""
import os
import re
import unittest

HEADER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bcc64", "blink.h")
DEFINE = re.compile(r"^#define\s+(\w+)\s+(0x[0-9a-fA-F]+|\d+)", re.M)
# the tables in address order: (name, end symbol)
TABLES = (("BL_VARS", "BL_HASH"), ("BL_HASH", "BL_HDR"), ("BL_HDR", "BL_REC"), ("BL_REC", "BL_CODE"),
          ("BL_CODE", "BL_RBUF"), ("BL_RBUF", "BL_MODS"), ("BL_MODS", "BL_SECS"), ("BL_SECS", "BL_SYMS"),
          ("BL_SYMS", "BL_SYMSEND"), ("BL_LABS", "BL_LABSEND"), ("BL_REFS", "BL_REFSEND"),
          ("BL_NAMES", "BL_NAMESEND"))


def defines():
    with open(HEADER, encoding="latin-1") as handle:
        return {name: int(value, 0) for name, value in DEFINE.findall(handle.read())}


class BlinkMapTests(unittest.TestCase):
    def test_tables_are_contiguous_and_end_at_the_cpu_stack(self):
        d = defines()
        self.assertLessEqual(d["BL_NAMESEND"], 0xf800)  # the common area, which holds the CPU stack
        self.assertEqual(d["BL_SYMSEND"], d["BL_LABS"])
        self.assertEqual(d["BL_LABSEND"], d["BL_REFS"])
        self.assertEqual(d["BL_REFSEND"], d["BL_NAMES"])
        self.assertEqual(0xdc00, d["BL_NAMESEND"])
        previous = d["BL_VARS"]
        for start, end in TABLES:
            with self.subTest(table=start):
                self.assertEqual(previous, d[start])
                self.assertLess(d[start], d[end])
                previous = d[end]

    def test_sized_tables_fit_their_rooms(self):
        d = defines()
        self.assertLessEqual(d["BL_MODS"] + d["BL_MAXMOD"] * d["BL_MLEN"], d["BL_SECS"])
        self.assertLessEqual(d["BL_SECS"] + d["BL_MAXSEC"] * d["BL_SLEN"], d["BL_SYMS"])
        self.assertLessEqual(d["BL_WORK"] + d["BL_MAXSEC"], d["BL_MODS"])
        self.assertLessEqual(d["BL_RPT"] + d["BL_MAXRPT"] * 4, d["BL_WORK"])
        self.assertGreaterEqual(d["BL_REFSEND"] - d["BL_REFS"], d["BL_BUFLEN"])
        self.assertLessEqual(d["BL_MAXSEC"], 0xfd + 1)
        self.assertLess(d["BL_MAXMOD"], 0xff)

    def test_state_variables_lie_inside_bl_vars(self):
        d = defines()
        for name, address in d.items():
            if name.startswith("BL_V_"):
                with self.subTest(name=name):
                    self.assertGreaterEqual(address, d["BL_VARS"])
                    self.assertLess(address + 1, d["BL_VARS"] + d["BL_VARSLEN"])

    def test_overlay_table_lies_between_the_names_and_the_common_area(self):
        d = defines()
        self.assertEqual(0xdc00, d["BL_OVLS"])
        self.assertGreaterEqual(d["BL_OVLS"], d["BL_NAMESEND"])
        self.assertLessEqual(d["BL_OVLS"] + d["BL_OVLSLEN"], 0xf800)
        self.assertEqual(d["BL_MAXMOD"] * d["BL_OLEN"], d["BL_OVLSLEN"])  # cleared as a whole

    def test_stack_flags_have_a_byte_per_module(self):
        d = defines()
        self.assertGreaterEqual(d["BL_V_STKS"], d["BL_V_STACK"] + 4)
        self.assertLessEqual(d["BL_V_STKS"] + d["BL_MAXMOD"], d["BL_VARS"] + d["BL_VARSLEN"])


if __name__ == "__main__":
    unittest.main()
