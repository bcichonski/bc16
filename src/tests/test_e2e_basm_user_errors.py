"""E2E: the four errors of the issue (#119 T5, AC 3, area bcc64): unknown mnemonic, bad operand, undefined label, include
not found, from a texted source and plain sources in one basm.bdd session (A=basm.bdd, B=work disc). Each prints
NAME.EXT:line: error: ... (texted: the line number of the record) and no .O is left on the work disc."""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
MAX_INSTRUCTIONS = 900000000


class BasmUserErrorTests(unittest.TestCase):
    def test_the_four_errors_from_texted_and_plain_sources(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            work = os.path.join(tmp, "work.bdd")
            shutil.copyfile(h.UTILS_DISK, work)
            script = os.path.join(tmp, "s1.txt")
            with open(script, "wb") as handle:
                handle.write(b"b:\ntexted\ni 10 10\nnop\nfoo a\n\ns u1.bas\nq\nexit\n")
            h.run_session("basm_errors_texted", script, disks={"a": h.OS_DISK, "b": work},
                          max_instructions=MAX_INSTRUCTIONS, inspect=lambda p: shutil.copyfile(
                              p["b"], os.path.join(tmp, "kept.bdd")))
            kept = os.path.join(tmp, "kept.bdd")
            h.disc_put(kept, "U2.BAS", b"mov a, 0x100\n")
            h.disc_put(kept, "U3.BAS", b"nop\njmp z, :nowhere\nret\n")
            h.disc_put(kept, "U4.BAS", b"nop\n#include nofile.h\n")
            script = os.path.join(tmp, "s2.txt")
            with open(script, "wb") as handle:
                handle.write(b"basm b:u1\nbasm b:u2\nbasm b:u3\nbasm2 b:u3\nbasm b:u4\nexit\n")
            out = h.run_session("basm_errors_user", script, disks={"a": ASM_DISK, "b": kept},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        h.assert_markers(out, [b"U1.BAS:20: error: unknown mnemonic: foo",
                               b"U2.BAS:1: error: bad operand: mov a, 0x100",
                               b"U3.BAS:2: error: undefined label ':nowhere'",
                               b"U4.BAS:2: error: file not found: NOFILE.H"])
        self.assertEqual(4, out.count(b": error: "))
        # no object file anywhere; pass 1 left no .BAI for its three errors, pass 2 keeps U3.BAI (its error)
        self.assertEqual([], [n for n in found["names"] if n.endswith(".O")], found["names"])
        self.assertEqual(["U3.BAI"], [n for n in found["names"] if n.endswith(".BAI")], found["names"])

if __name__ == "__main__":
    unittest.main()
