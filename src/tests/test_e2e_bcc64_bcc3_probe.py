"""E2E: the BCC3 op probe (#108 T3, D12, area bcc64): NAME.O equals `bc --obj`, local functions and raw asm included."""
import unittest

import e2e_bcc3_lib as lib3
import e2e_bcc3_probe as probe
import e2e_bcc_corpus_lib as lib


class Bcc3ProbeTests(unittest.TestCase):
    def test_probe_o_equals_bc_obj(self):
        sources = probe.probe_sources(lib.read_source("std.h"))
        expected, o, names, out, _ = lib3.run_bcc3("bcc3_probe", "probe", None, sources, "probe.b")
        lib3.check_object(self, expected, o, names, out, "probe")


if __name__ == "__main__":
    unittest.main()
