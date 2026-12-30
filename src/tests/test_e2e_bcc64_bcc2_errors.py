"""E2E: the errors and the shadowing warning of BCC2, pass 2 of the B compiler on the BC64 (#107 T4, area bcc64).

A = bcc.bdd (BCC2.PRG), B = a copy of work.bdd with one NAME.TOK per case, the bytes host `bc --tok` writes (it only
lexes, so semantic errors pass through). Each `bcc2 b:name` must print "FILE.EXT:line: error: text" naming the file and
the line of the offending line (TextEd numbers line n as 10 n; the main file that is not found is line 0), write no
NAME.IR and keep NAME.TOK. The last case is a shadowing block declaration: a warning with file and line, then ok, and
NAME.IR is written.
"""
import os
import re
import shutil
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

# (name, {file: text}, the expected diagnostic line)
ERRORS = (
    ("undv", {"undv.b": b"byte main()\n{\n    word x;\n    x <- y;\n}\n"},
     rb"UNDV\.B:40: error: undeclared variable y"),
    ("undf", {"undf.b": b"byte main()\n{\n    word x;\n    x <- nofn(1);\n}\n"},
     rb"UNDF\.B:40: error: undeclared function nofn"),
    ("dupp", {"dupp.b": b"byte f(word a, byte a)\n{\n}\n\nbyte main()\n{\n}\n"},
     rb"DUPP\.B:10: error: duplicate parameter a"),
    ("dupl", {"dupl.b": b"byte main()\n{\n    word x;\n    word x;\n}\n"},
     rb"DUPL\.B:40: error: duplicate variable x"),
    ("many", {"many.b": b"byte f(word a)\n{\n}\n\nbyte main()\n{\n    f(1, 2);\n}\n"},
     rb"MANY\.B:70: error: wrong argument count for f"),
    ("few", {"few.b": b"byte f(word a, byte b)\n{\n}\n\nbyte main()\n{\n    f(1);\n}\n"},
     rb"FEW\.B:70: error: wrong argument count for f"),
    ("topv", {"topv.b": b"word x;\n\nbyte main()\n{\n}\n"},
     rb"TOPV\.B:10: error: variable outside a function"),
    ("syn", {"syn.b": b"byte main()\n{\n    word x;\n    x <- ;\n}\n"},
     rb"SYN\.B:40: error: unexpected token"),
    # the error is in a header: its FILE name is in the message, not the main file's
    ("hdr", {"hdr.b": b"#include bad.h\n\nbyte main()\n{\n}\n",
             "bad.h": b"byte hf()\n{\n    word x;\n    x <- zz;\n}\n"},
     rb"BAD\.H:40: error: undeclared variable zz"),
    # no HDR2.TOK is put: the main file is not found
    ("nofile", {}, rb"NOFILE\.TOK:0: error: file not found"),
)

SHADOW = b"""byte f(word a)
{
    word x;
    if(a)
    {
        byte a;
        word x;
        a <- 1;
    }
    return 0;
}

byte main()
{
}
"""


def put_tok(tmp, disk_b, name, files):
    """Host bc --tok on a temp copy of the case's sources; the .tok goes on B as NAME.TOK."""
    main = name + ".b"
    tok = lib.host_tok(os.path.join(tmp, name), files, main)
    h.disc_put(disk_b, name.upper() + ".TOK", tok, attributes=lib.ATTR_RW)


class Bcc2ErrorTests(unittest.TestCase):
    def test_each_error_prints_its_line_keeps_tok_and_writes_no_ir_then_shadowing_warns(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            for name, files, _ in ERRORS:
                if files:
                    put_tok(tmp, disk_b, name, files)
            put_tok(tmp, disk_b, "shadow", {"shadow.b": SHADOW})
            session = os.path.join(tmp, "session.txt")
            # #247 (D11): a bcc2 delete leaves a catalog hole that hides the rows after it for the rest of the
            # session. The failing cases delete only the .IR they have just created (the last catalog entry), and
            # the shadowing case deletes its .TOK, so it runs last.
            commands = [b"bcc2 b:" + name.encode() for name, _, _ in ERRORS] + [b"bcc2 b:shadow -s"]
            with open(session, "wb") as handle:
                handle.write(b"\n".join(commands) + b"\nexit\n")
            out = h.run_session("bcc2_errors", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)

        for name, _, pattern in ERRORS:
            self.assertRegex(out, pattern, name)
            self.assertNotIn(name.upper() + ".IR", found["names"], name)
            if name != "nofile":
                self.assertIn(name.upper() + ".TOK", found["names"], name)
        self.assertEqual(len(ERRORS), out.count(b": error: "))
        self.assertRegex(out, rb"SHADOW\.B:60: warning: shadowing parameter a")
        self.assertRegex(out, rb"SHADOW\.B:70: warning: shadowing variable x")
        self.assertEqual(1, len(re.findall(rb"(?:^|[\r\n])ok(?=[\r\n]|$)", out)))
        self.assertIn("SHADOW.IR", found["names"])
        self.assertNotIn("SHADOW.TOK", found["names"])


if __name__ == "__main__":
    unittest.main()
