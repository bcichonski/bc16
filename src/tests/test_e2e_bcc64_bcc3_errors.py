"""E2E: the errors of BCC3, pass 3 of the B compiler on the BC64 (#108 T3, area bcc64).

A = bcc.bdd (BCC3.PRG), B = a copy of work.bdd with one NAME.IR per case (the bad ones built by hand with bc_ir.encode).
Each `bcc3 b:name` must print "NAME.IR: error: [function: ]text", leave no NAME.O and keep NAME.IR (a missing
NAME.IR stays missing). The cases: no .IR, a bad header, a truncated .IR (a function without ENDF) and a capacity
limit (the strings of one function over the pool).
"""
import os
import shutil
import sys
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

sys.path.insert(0, os.path.join(h.SRC, "bc"))
import bc_ir  # noqa: E402

HEAD = [("LINK", ("std",)), ("ADDR", (0, 0x6000)), ("ADDR", (1, 0xc000)), ("ADDR", (2, 0xb000)),
        ("SYM", ("main",))]
GOOD = bc_ir.encode(HEAD + [("FUNC", (0, 1)), ("LDC", (1,)), ("RET", ()), ("ENDF", ())])
# 10 strings of 200 bytes in the one function main: 2,020 bytes over the 1,536 of the pool
TOO_MANY_STRINGS = bc_ir.encode(HEAD + [("FUNC", (0, 1))] + [("LDS", (b"s" * 200,))] * 10
                                + [("RET", ()), ("ENDF", ())])

# one string of 255 bytes: over the 254 of D17 (the pool is not the reason)
LONG_STRING = bc_ir.encode(HEAD + [("FUNC", (0, 1)), ("LDS", (b"s" * 255,)), ("RET", ()), ("ENDF", ())])

# (name, the .IR bytes or None, the expected diagnostic line)
ERRORS = (
    ("nofile", None, rb"NOFILE\.IR: error: file not found"),
    ("badhdr", b"this is not an IR file" * 20, rb"BADHDR\.IR: error: not an IR file of version 1"),
    ("trunc", GOOD[:len(GOOD) - 2], rb"TRUNC\.IR: error: main: no ENDF"),
    ("ldcend", bc_ir.encode(HEAD + [("FUNC", (0, 1)), ("LDC", (0xabcd,))])[:-1],
     rb"LDCEND\.IR: error: main: no ENDF"),
    ("cap", TOO_MANY_STRINGS, rb"CAP\.IR: error: main: too many strings"),
    ("lstr", LONG_STRING, rb"LSTR\.IR: error: main: string longer than 254 bytes"),
)


class Bcc3ErrorTests(unittest.TestCase):
    def test_each_error_prints_its_text_writes_no_o_and_keeps_ir(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            for name, data, _ in ERRORS:
                if data is not None:
                    h.disc_put(disk_b, name.upper() + ".IR", data, attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"".join(b"bcc3 b:" + name.encode() + b"\n" for name, _, _ in ERRORS) + b"exit\n")
            out = h.run_session("bcc3_errors", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)

        for name, data, pattern in ERRORS:
            self.assertRegex(out, pattern, name)
            self.assertNotIn(name.upper() + ".O", found["names"], name)
            if data is not None:
                self.assertIn(name.upper() + ".IR", found["names"], name)
        self.assertEqual(len(ERRORS), out.count(b": error: "))
        self.assertNotIn(b"ok", out.replace(b"error", b""))


if __name__ == "__main__":
    unittest.main()
