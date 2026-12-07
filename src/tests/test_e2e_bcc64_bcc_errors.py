"""E2E: the errors of BCC, pass 1 of the B compiler on the BC64 (#106 T5, area bcc64).

A = bcc.bdd (BCC.PRG), B = a copy of work.bdd with sources as TextEd files. Each `bcc b:name` must print
"FILE.EXT:line: error: text" naming the file and the line of the offending line (TextEd numbers
line n as 10 n; the main file that is not found is line 0), and leave no NAME.TOK on B: the
catalog after the session has no .TOK file, also for the case where an old .TOK existed before (it is deleted too).
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
import ftool_text

BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
MAX_INSTRUCTIONS = 900000000
ATTR_RW = 0x03
DEFINES = 120
# 120 entries of 70 bytes overflow the 5,120 byte define table; few long entries keep the lookups cheap
VALUE = b"x" * 60

# (main name, {file: text}, the expected diagnostic line)
CASES = (
    ("nomain", {}, rb"NOMAIN\.B:0: error: file not found"),
    ("noinc", {"noinc.b": b"word x;\n\n#include nothere.h\n"}, rb"NOINC\.B:30: error: file not found: NOTHERE\.H"),
    ("deep", {"deep.b": b"// main\n#include l1.h\n", "l1.h": b"#include l1.h\n"},
     rb"L1\.H:10: error: include nested too deep"),
    ("chr", {"chr.b": b"word x;\nx <- 'a;\n"}, rb"CHR\.B:20: error: unterminated char literal"),
    ("bad", {"bad.b": b"word x;\n\nx <- 1 @ 2;\n"}, rb"BAD\.B:30: error: character starts no token"),
    ("many", {"many.b": b"".join(b"#define D%04d " % n + VALUE + b"\n" for n in range(DEFINES))},
     rb"MANY\.B:\d+: error: define table full"),
    # Must stay the LAST case: it deletes an old STR.TOK that is the last catalog entry. BDOS bdio_fdelete leaves a
    # zero-length hole in the catalog instead of compacting, and scans stop at the first hole, so any later
    # compile would not find its files (issue #247, not fixed in #106).
    ("str", {"str.b": b"word x;\nx <- 1;\nprintf(\"abc);\n", "str.tok": b"\x54\x01old\x00"},
     rb"STR\.B:30: error: unterminated string"),
)


class BccErrorTests(unittest.TestCase):
    def test_each_error_prints_its_line_and_leaves_no_tok(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(WORK_DISK, disk_b)
            for _, files, _ in CASES:
                for name, data in files.items():
                    if not name.endswith(".tok"):
                        h.disc_put(disk_b, name.upper(), ftool_text.encode_text(data)[0], attributes=ATTR_RW)
            # the old .TOK goes in last so it is the last catalog entry (see the note at the last case, #247)
            for _, files, _ in CASES:
                for name, data in files.items():
                    if name.endswith(".tok"):
                        h.disc_put(disk_b, name.upper(), data, attributes=ATTR_RW)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(b"bcc b:" + name.encode() + b"\n" for name, _, _ in CASES) + b"exit\n")
            out = h.run_session("bcc_errors", path, disks={"a": BCC_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        for name, _, pattern in CASES:
            self.assertRegex(out, pattern, name)
        self.assertEqual(len(CASES), out.count(b": error: "))
        self.assertNotIn(b"\nok", out)
        self.assertEqual([], [name for name in found["names"] if name.endswith(".TOK")])


if __name__ == "__main__":
    unittest.main()
