"""Static checks of the fatal-escape variables in src/bdos/bdioh.h (#136): inside the bdio variable area
0x0d80..0x0dd1, after the file descriptor tables and apart from each other."""
import unittest

from test_bdioh_codes import defines

AREA_START = 0x0d80
FATAL_WORDS = ("BDIO_VAR_FATAL_SP", "BDIO_VAR_FATAL_STACKHEAD", "BDIO_VAR_FATAL_ORIG")


class BdiohFatalVarsTests(unittest.TestCase):
    def setUp(self):
        self.d = dict(defines())

    def test_words_fit_below_the_command_line(self):
        for name in FATAL_WORDS:
            addr = self.d[name]
            self.assertGreaterEqual(addr, AREA_START, name)
            self.assertLessEqual(addr + 2, self.d["BDIO_CMDPROMPTADDR"], name)

    def test_words_follow_the_descriptor_tables(self):
        # read handles 0..BDIO_FDESCRIPTOR_READ_MAX, BDIO_FDESCRIPTOR_LEN bytes each
        table_end = self.d["BDIO_VAR_FDESCTAB_READ"] + \
            (self.d["BDIO_FDESCRIPTOR_READ_MAX"] + 1) * self.d["BDIO_FDESCRIPTOR_LEN"]
        for name in FATAL_WORDS:
            self.assertGreaterEqual(self.d[name], table_end, name)

    def test_words_do_not_overlap(self):
        addrs = sorted(self.d[name] for name in FATAL_WORDS)
        for low, high in zip(addrs, addrs[1:]):
            self.assertGreaterEqual(high, low + 2)

    def test_fatal_slot_is_os_metatab_entry_0x14(self):
        self.assertEqual(0x000c + 2 * 0x14, self.d["BDIO_BCOS_FATALSLOT"])


if __name__ == "__main__":
    unittest.main()
