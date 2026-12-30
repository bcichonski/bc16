"""E2E: part files on the BC64 (#252 T2, C31, area bcc64).

A probe written for this test: the main file PROBE.B includes the library std (std.h exists: a LINK) and the
headerless part PROBEP1.B, which includes the library stdio and the nested part PROBEP2.B; the main file ends with
the part PROBEP3.B, so the last FILE marker of the .TOK is a part's. `bcc b:probe` must write the .TOK of
`bc --tok` and `bcc b:probe` then `bcc2 b:probe` the .IR of `bc --ir` (parts give no LINK, their functions are global).
"""
import os
import shutil
import tempfile
import unittest

import e2e_bcc2_lib as lib2
import e2e_bcc_corpus_lib as lib
import e2e_harness as h
import ftool_text

PROBE = b"""#code 0x6000
#heap 0xf000

#include std.b
#include probep1.b

word probe_name();

byte main()
{
    word a;
    a <- probe_add(1, 2);
    putdecwnl(probe_twice(a));
    putsnl(probe_name());
}

#include probep3.b
"""

PROBEP1 = b"""// a part: no probep1.h
#include stdio.b
#include probep2.b

word probe_add(word a, word b)
{
    return a + b;
}
"""

PROBEP2 = b"""word probe_twice(word a)
{
    return a << 1;
}
"""

PROBEP3 = b"""word probe_name()
{
    return "parts";
}
"""


def probe_sources():
    sources = {"probe.b": PROBE, "probep1.b": PROBEP1, "probep2.b": PROBEP2, "probep3.b": PROBEP3}
    for header in ("std.h", "stdio.h"):
        sources[header] = lib.read_source(header)
    return sources


class BccPartsTests(unittest.TestCase):
    def test_probe_tok_equals_bc_tok(self):
        sources = probe_sources()
        found = {}

        def inspect(paths):
            names = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "PROBE.TOK" in names:
                found["tok"] = h.read_file(paths["b"], "PROBE.TOK")[1]

        with tempfile.TemporaryDirectory() as tmp:
            expected = lib.host_tok(tmp, sources, "probe.b")
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            for name, data in sources.items():
                h.disc_put(disk_b, name.upper(), ftool_text.encode_text(data)[0], attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc b:probe -s\nexit\n")
            out = h.run_session("bcc_parts_tok", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"ok", out)
        self.assertNotIn(b"error", out)
        # the parts are pasted under their own FILE markers (upper case) and never linked (no LINK probep*)
        self.assertIn(b"PROBEP2.B", expected)
        self.assertNotIn(b"probep", expected)
        tok = found.get("tok")
        self.assertIsNotNone(tok, "PROBE.TOK missing")
        self.assertEqual(expected, tok[:len(expected)])
        self.assertEqual(bytes(len(tok) - len(expected)), tok[len(expected):])

    def test_probe_ir_equals_bc_ir(self):
        expected, ir, names, out, _ = lib2.run_bcc2(
            "bcc2_parts_chain", "probe", probe_sources(), "probe.b", chain=True,
            command="bcc b:probe -s\nbcc2 b:probe -s")
        lib2.check_ir(self, expected, ir, names, out, "probe")


if __name__ == "__main__":
    unittest.main()
