"""E2E: BCC, pass 1 of the B compiler on the BC64 (#106 T3, area bcc64), a smoke test.

A = bcc.bdd (BCC.PRG), B = a copy of work.bdd with HELLO.B (src/bdos/helloworld.b) and the headers it includes
(STD.H, STDIO.H), all TextEd files. `bcc b:hello` prints ok and writes HELLO.TOK on B, which must equal what
`bc --tok` writes for the same text (C25: the host token stream is the oracle). The corpus, speed and error
tests are separate modules.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import ftool_text

BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
BC = os.path.join(h.SRC, "bc", "bc.py")
BDOS = os.path.join(h.SRC, "bdos")
ATTR_RW = 0x03
MAX_INSTRUCTIONS = 60000000
FILES = (("hello.b", "helloworld.b"), ("std.h", "std.h"), ("stdio.h", "stdio.h"))


def host_tok(tmp, sources):
    """bc --tok on a temp copy of the sources (hello.b and its headers); returns the .tok bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    for name, data in sources.items():
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(data)
    result = subprocess.run([sys.executable, BC, "--tok", "hello.b"], cwd=folder, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if result.returncode != 0:
        raise AssertionError("bc --tok hello.b failed:\n%s" % result.stderr.decode("latin-1")[-2000:])
    with open(os.path.join(folder, "hello.tok"), "rb") as handle:
        return handle.read()


class BccSmokeTests(unittest.TestCase):
    def test_bcc_hello_prints_ok_and_equals_bc_tok(self):
        sources = {}
        for name, source in FILES:
            with open(os.path.join(BDOS, source), "rb") as handle:
                sources[name] = handle.read()
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "HELLO.TOK" in found["names"]:
                found["entry"], found["tok"] = h.read_file(paths["b"], "HELLO.TOK")

        with tempfile.TemporaryDirectory() as tmp:
            expected = host_tok(tmp, sources)
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(WORK_DISK, disk_b)
            for name, data in sources.items():
                h.disc_put(disk_b, name.upper(), ftool_text.encode_text(data)[0], attributes=ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc b:hello -s\nexit\n")
            out = h.run_session("bcc_smoke", session, disks={"a": BCC_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"\n\rok\n", out)
        self.assertNotIn(b"error", out)
        self.assertIn("HELLO.TOK", found["names"])
        tok = found["tok"]
        self.assertEqual(expected, tok[:len(expected)])
        self.assertEqual(bytes(len(tok) - len(expected)), tok[len(expected):])


if __name__ == "__main__":
    unittest.main()
