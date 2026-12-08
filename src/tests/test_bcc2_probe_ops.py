"""Host-only check of the BCC2 op probe (#107 D8): `bc --ir` of the probe contains every op of bc_ir's op table.

The table is the input: no count is pinned. The only exception is END, the terminator of the file: decode does not
list it, so it is checked as the last byte instead.
"""
import os
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc2_probe

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "bc"))

import bc_ir  # noqa: E402

# op names that decode never returns, with the reason
NOT_LISTED = {"END": "the terminator of the file, checked as the last byte"}


def probe_ir():
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "probe.b"), "wb") as handle:
            handle.write(e2e_bcc2_probe.probe_source())
        result = subprocess.run([sys.executable, os.path.join(SRC, "bc", "bc.py"), "--ir", "probe.b"], cwd=tmp,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc --ir failed:\n%s" % result.stderr.decode("latin-1")[-2000:])
        with open(os.path.join(tmp, "probe.ir"), "rb") as handle:
            return handle.read()


class Bcc2ProbeOpsTests(unittest.TestCase):
    def test_probe_ir_has_every_op_of_the_table(self):
        data = probe_ir()
        seen = {name for name, _ in bc_ir.decode(data)}
        self.assertEqual(0, data[-1])
        self.assertEqual([], sorted(set(bc_ir.OPS) - seen - set(NOT_LISTED)))

    def test_probe_has_the_long_and_special_forms(self):
        ops = bc_ir.decode(probe_ir())
        by_name = {}
        for name, payload in ops:
            by_name.setdefault(name, []).append(payload)
        self.assertTrue(any(p[0] >= 127 for p in by_name["ENTER"]))
        self.assertTrue(any(p[0] >= 127 for p in by_name["LEAVE"]))
        self.assertTrue(any(p[0] <= -127 for p in by_name["LDVW"] + by_name["STVW"]))
        self.assertTrue(any(len(p[0]) == 254 for p in by_name["LDS"]))
        self.assertEqual({0, 1, 2}, {p[0] for p in by_name["ADDR"]})
        self.assertEqual({0, 1, 2, 3}, {kind for p in by_name["ASMB"] for kind, _ in p[0]})
        self.assertIn("SYMA", by_name)


if __name__ == "__main__":
    unittest.main()
