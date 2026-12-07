"""E2E: the BCC2 op probe (#107 T3, D8, area bcc64): NAME.IR equals `bc --ir`, long forms and every op included."""
import unittest

import e2e_bcc2_lib as lib2
import e2e_bcc2_probe as probe


class Bcc2ProbeTests(unittest.TestCase):
    def test_probe_ir_equals_bc_ir(self):
        expected, ir, names, out, _ = lib2.run_bcc2("bcc2_probe", "probe", {"probe.b": probe.probe_source()},
                                                    "probe.b")
        lib2.check_ir(self, expected, ir, names, out, "probe")


if __name__ == "__main__":
    unittest.main()
