"""The record kinds of the .BAI format (src/bcc64/basmi.h, #119): ADDR (A3) and the bound the reader checks."""
import os
import unittest

import bof
from test_basmi_forms import DEFINE, HEADER, defines

BCC64 = os.path.dirname(HEADER)


class BasmiRecordKindsTests(unittest.TestCase):
    def test_kinds_are_distinct_and_maxkind_is_the_largest(self):
        found = defines()
        kinds = {n: v for n, v in found.items() if n.startswith("BAI_K_")}
        self.assertEqual(len(kinds), len(set(kinds.values())))
        self.assertNotIn(0, kinds.values())
        self.assertEqual(max(kinds.values()), found["BAI_MAXKIND"])

    def test_addr_kind_follows_the_existing_kinds(self):
        found = defines()
        self.assertEqual((1, 2, 3, 4, 5), tuple(found["BAI_K_" + k] for k in ("FILE", "NEED", "STMT", "END", "ADDR")))

    def test_addr_payload_kinds_are_the_bof_addr_kinds(self):
        # pass 1 writes the PRE event - PRE_EV_CODE as the kind, pass 2 hands it to bofw_addr unchanged
        with open(os.path.join(BCC64, "pre.h"), encoding="latin-1") as handle:
            pre = {n: int(v, 0) for n, v in DEFINE.findall(handle.read())}
        base = pre["PRE_EV_CODE"]
        self.assertEqual((bof.ADDR_CODE, bof.ADDR_HEAP, bof.ADDR_CODELIMIT),
                         (0, pre["PRE_EV_HEAP"] - base, pre["PRE_EV_CODELIMIT"] - base))

if __name__ == "__main__":
    unittest.main()
