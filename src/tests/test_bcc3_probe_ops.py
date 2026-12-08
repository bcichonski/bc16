"""Host-only check of the BCC3 op probe (#108 D12): `bc --ir` of the probe contains every op of bc_ir's op table.

The table is the input: no count is pinned. The only exception is END, the terminator of the file: decode does not
list it, so it is checked as the last byte instead.
"""
import os
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc3_probe

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "bc"))

import bc_ir  # noqa: E402

# op names that decode never returns, with the reason
NOT_LISTED = {"END": "the terminator of the file, checked as the last byte"}


def probe_ir():
    with open(os.path.join(SRC, "bdos", "std.h"), "rb") as handle:
        sources = e2e_bcc3_probe.probe_sources(handle.read())
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in sources.items():
            with open(os.path.join(tmp, name), "wb") as handle:
                handle.write(data)
        result = subprocess.run([sys.executable, os.path.join(SRC, "bc", "bc.py"), "--ir", "probe.b"], cwd=tmp,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc --ir failed:\n%s" % result.stderr.decode("latin-1")[-2000:])
        with open(os.path.join(tmp, "probe.ir"), "rb") as handle:
            return handle.read()


class Bcc3ProbeOpsTests(unittest.TestCase):
    def test_probe_ir_has_every_op_of_the_table(self):
        data = probe_ir()
        seen = {name for name, _ in bc_ir.decode(data)}
        self.assertEqual(0, data[-1])
        self.assertEqual([], sorted(set(bc_ir.OPS) - seen - set(NOT_LISTED)))

    def test_probe_has_the_forms_of_d12(self):
        ops = bc_ir.decode(probe_ir())
        by_name = {}
        for name, payload in ops:
            by_name.setdefault(name, []).append(payload)
        self.assertTrue(any(p[0] >= 127 for p in by_name["ENTER"]))
        self.assertTrue(any(p[0] >= 127 for p in by_name["LEAVE"]))
        self.assertTrue(any(p[0] <= -127 for p in by_name["LDVW"] + by_name["STVW"]))
        self.assertEqual({0, 1, 2}, {p[0] for p in by_name["ADDR"]})
        self.assertEqual({0, 1, 2, 3}, {kind for p in by_name["ASMB"] for kind, _ in p[0]})
        self.assertIn("os_metacall", [p[0] for p in by_name["SYMA"]])
        # a string in at least two functions, a local function (FUNC with the second field 0) and a backward jump
        current, owners = None, set()
        for name, payload in ops:
            if name == "FUNC":
                current = payload[0]
            elif name in ("LDS", "LDSD"):
                owners.add(current)
        self.assertGreaterEqual(len(owners), 2)
        self.assertTrue(any(p[1] == 0 for p in by_name["FUNC"]))
        self.assertTrue(any(p[1] == 1 for p in by_name["FUNC"]))
        self.assertTrue(by_name.get("JMP"))
        self.assertTrue(all(len(p[0]) <= 254 for p in by_name["LDS"] + by_name["LDSD"]))


if __name__ == "__main__":
    unittest.main()
