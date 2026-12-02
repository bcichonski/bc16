"""E2E: a tool on the compiler disc works on files of the work disc (#129 T4, area bdos).

Session with A = bcc.bdd and B = work.bdd: after `b:` the shell finds texted, cp, ls and rm on A (search path, D14)
while they work on B. texted saves a file on B, cp copies it on B, ls lists B, rm removes the original. The files
are read from the B image after the session; the A image stays unchanged (the harness also checks the sources).
"""
import os
import tempfile
import unittest

import e2e_harness as h
import ftool_text

LIMIT = 900000000
BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
LINES = [b"first line", b"second line", b"third line"]


class BccWorkSessionTests(unittest.TestCase):
    def test_texted_cp_ls_rm_from_a_work_on_b(self):
        kept = {}

        def keep(paths):
            kept["b"] = [("%s.%s" % (e.name, e.ext), e) for e in h.read_catalog(paths["b"])]
            kept["names"] = [name for name, _ in kept["b"]]
            kept["copy"] = h.read_file(paths["b"], "COPY.TXT")[1]
            kept["a"] = h.read_bytes(paths["a"])

        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "bcc_work.txt")
            with open(script, "wb") as handle:
                handle.write(b"b:\ntexted\ni 10 10\n" + b"".join(line + b"\n" for line in LINES)
                             + b"\ns note.txt\nq\ncp note.txt copy.txt\nls\nrm note.txt\nexit\n")
            out = h.run_session("bcc_work", script, disks={"a": BCC_DISK, "b": WORK_DISK},
                                max_instructions=LIMIT, inspect=keep)
        h.assert_markers(out, [b"B>texted", b"texted>s note.txt", b"%04d lines saved" % len(LINES),
                               b"B>cp note.txt copy.txt", b"B>ls", b"NOTE", b"COPY", b"B>rm note.txt", b"B>exit"])
        self.assertNotIn(b"error", out)
        self.assertIn("COPY.TXT", kept["names"])
        self.assertNotIn("NOTE.TXT", kept["names"])
        expected = ftool_text.encode_text(b"".join(line + b"\n" for line in LINES))[0]
        self.assertEqual(expected, kept["copy"])
        self.assertEqual(h.read_bytes(BCC_DISK), kept["a"])


if __name__ == "__main__":
    unittest.main()
