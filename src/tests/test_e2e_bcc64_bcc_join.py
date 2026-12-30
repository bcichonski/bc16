"""E2E: BCC joins adjacent string literals (#260 T2, area bcc64).

A = bcc.bdd (BCC.PRG), B = a copy of work.bdd with the sources as TextEd files. One session compiles every
source. Each joined source must give a .TOK equal to `bc --tok` on the host (the oracle, C25): one STR per
joined literal under its first piece's LINE marker. Each error source must print
"NAME.B:line: error: text" and leave no NAME.TOK; the host rejects it with the same text.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h
import ftool_text

MAX_INSTRUCTIONS = 900000000


def piece(char, count):
    return b'    "' + char * count + b'"\n'


# 254 bytes in four pieces of at most 64 (each line 70 characters)
LONG = b"P <- \"" + b"a" * 64 + b"\"\n" + piece(b"b", 64) + b"\n// gap\n" + piece(b"c", 64) + piece(b"d", 62) \
    + b"    ;\n"
# 256 bytes in four pieces: one too many
TOO_LONG = b"P <- \"" + b"a" * 64 + b"\"\n" + piece(b"b", 64) + piece(b"c", 64) + piece(b"d", 64) + b";\n"

# (name, source): BCC's .TOK must equal bc --tok's
JOINS = (
    ("jone", b"word P;\nP <- \"abc  \" \"def\" \"\";\nP <- \"x\";\n"),
    ("jlines", b"word P;\nP <- \"abc  \"\n\n// between\n   \"def\" // after\n\n  \"gh\";\n"
               b"P <- 1;\nP <- \"i\"\n\"j\" + 1;\n"),
    ("jlong", LONG),
    ("jdef", b"#define T \"abc\"\nP <- T \"x\"\n#define U 1\n  T;\nP <- U;\n"),
    ("jmany", b"word P;\nP <- \"a\" \"b\";\nf(\"c\"\n  \"d\", \"e\" \"f\");\nreturn \"g\"\n\"h\";\n"),
    ("jlink", b"#link stdio\nP <- \"a\"\n  \"b\"\n#link mylib\n\"c\"\n#link stdio\n\"d\" \"e\"\n"
              b"#heap 0xc000\n\"f\";\n"),
    ("jend", b"word P;\nP <- 1;\n\"a\"\n\n  \"b\" \"c\"\n"),
)

# (name, source, the expected BCC diagnostic, the host's message)
JOIN = b"only string literals can be joined"
ERRORS = (
    ("jestrid", b"word x;\nP <- \"a\" x;\n", rb"JESTRID\.B:20: error: " + JOIN, JOIN),
    ("jeidstr", b"word x;\nP <- x\n\n  \"a\";\n", rb"JEIDSTR\.B:40: error: " + JOIN, JOIN),
    ("jestrnum", b"P <- \"a\" 1;\n", rb"JESTRNUM\.B:10: error: " + JOIN, JOIN),
    ("jenumstr", b"P <- 0x10\n\"a\";\n", rb"JENUMSTR\.B:20: error: " + JOIN, JOIN),
    ("jestrchr", b"P <- \"a\"\n  'c';\n", rb"JESTRCHR\.B:20: error: " + JOIN, JOIN),
    ("jechrstr", b"P <- 'c' \"a\";\n", rb"JECHRSTR\.B:10: error: " + JOIN, JOIN),
    ("jelong", TOO_LONG, rb"JELONG\.B:40: error: string longer than 254 bytes", b"string longer than 254 bytes"),
)


def host_error(tmp, name, source):
    """bc --tok on the source; returns (exit code, stderr, whether a .tok was written)."""
    folder = os.path.join(tmp, "host_" + name)
    os.makedirs(folder)
    with open(os.path.join(folder, name + ".b"), "wb") as handle:
        handle.write(source)
    result = subprocess.run([sys.executable, lib.BC, "--tok", name + ".b"], cwd=folder,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    return result.returncode, result.stderr, os.path.exists(os.path.join(folder, name + ".tok"))


class BccJoinTests(unittest.TestCase):
    def test_joined_literals_equal_bc_tok_and_errors_leave_no_tok(self):
        found = {}

        def inspect(paths):
            names = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            found["names"] = names
            for name, _ in JOINS:
                tok_name = name.upper() + ".TOK"
                if tok_name in names:
                    found[name] = h.read_file(paths["b"], tok_name)[1]

        with tempfile.TemporaryDirectory() as tmp:
            expected = {name: lib.host_tok(os.path.join(tmp, name), {name + ".b": source}, name + ".b")
                        for name, source in JOINS}
            hosts = {name: host_error(tmp, name, source) for name, source, _, _ in ERRORS}
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            for name, source in JOINS + tuple((e[0], e[1]) for e in ERRORS):
                h.disc_put(disk_b, name.upper() + ".B", ftool_text.encode_text(source)[0], attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            names = [name for name, _ in JOINS] + [e[0] for e in ERRORS]
            with open(session, "wb") as handle:
                handle.write(b"".join(b"bcc b:" + name.encode() + b" -s\n" for name in names) + b"exit\n")
            out = h.run_session("bcc_join", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        self.assertEqual(len(JOINS), out.count(b"ok"))
        self.assertEqual(len(ERRORS), out.count(b": error: "))
        for name, _ in JOINS:
            self.assertIn(name, found, name + ".TOK missing")
            tok = found[name]
            self.assertEqual(expected[name], tok[:len(expected[name])], name)
            self.assertEqual(bytes(len(tok) - len(expected[name])), tok[len(expected[name]):], name)
        for name, _, pattern, message in ERRORS:
            self.assertRegex(out, pattern, name)
            code, stderr, written = hosts[name]
            self.assertEqual(1, code, name)
            self.assertIn(message, stderr, name)
            self.assertFalse(written, name)
            self.assertNotIn(name.upper() + ".TOK", found["names"])


if __name__ == "__main__":
    unittest.main()
