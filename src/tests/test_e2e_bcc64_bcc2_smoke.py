"""E2E: BCC2, pass 2 of the B compiler on the BC64 (#107 T1, area bcc64), a smoke test.

A = bcc.bdd (BCC2.PRG), B = a copy of work.bdd with SMOKE.TOK, the bytes `bc --tok` writes for a source of directives,
prototypes (one variadic) and functions with empty bodies; it starts with a header, as a library does. `bcc2 b:smoke`
prints ok, writes SMOKE.IR, which must equal what `bc --ir` writes for the same source (C27: the host IR is the
oracle), and deletes SMOKE.TOK. With no argument it prints the usage. A second source (#107 T2) has statements,
expressions, conditions, calls and raw asm, and a block declaration that shadows a local: a warning, then ok.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

SOURCE = b"""#include std.h
#include stdio.b
#link std
#heap 0xc000
#code 0x6000
#codelimit 0xb000

byte proto(word a, byte b);
word vari(word n) ***;
byte noargs()
byte empty(word a, byte b)
{
}

word blocks(byte c) ***
{
}

byte main()
{ }
"""

# #107 T2: statements, blocks with slot reuse, else if, while, conditions, calls (nested, variadic), raw asm and a
# shadowing warning (the compile goes on)
STATEMENTS = b"""#include std.h
#heap 0xc000

word vari(word n) ***;
word wf(word a, byte b, word c)
{
    return (a + b) * c;
}

byte main()
{
    word x;
    byte c;
    x <- 5 / x % 3 - #x + #0x10 + !c + ~x;
    c <- (1 = x) + (x != 0) + (x >= 0) + (x > 0) + (x || c) + (x && c) + x / 0;
    if(x > 10 && c || x)
    {
        word x;
        x <- 1;
    }
    else if(10 < x)
    {
        byte d;
        d <- x <= 0xffff;
    }
    else c <- 2;
    while(!(x < c))
    {
        x <- wf(wf(1, 2, 3), c, vari(x, "s", 4));
    }
    asm 0x01, :sys_stackhead, hi(:F_main), lo(:F_main);
    return x;
}
"""


def host_outputs_of(tmp, source):
    """bc --tok and bc --ir on one temp copy of smoke.b (source) and std.h; returns (tok, ir) bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    with open(os.path.join(folder, "smoke.b"), "wb") as handle:
        handle.write(source)
    with open(os.path.join(folder, "std.h"), "wb") as handle:
        handle.write(lib.read_source("std.h"))
    out = {}
    for mode, ext in (("--tok", ".tok"), ("--ir", ".ir")):
        result = subprocess.run([sys.executable, lib.BC, mode, "smoke.b"], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc %s failed:\n%s" % (mode, result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(folder, "smoke" + ext), "rb") as handle:
            out[ext] = handle.read()
    return out[".tok"], out[".ir"]


def host_outputs(tmp):
    """bc --tok and bc --ir on one temp copy of smoke.b and its headers; returns (tok, ir) bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    with open(os.path.join(folder, "smoke.b"), "wb") as handle:
        handle.write(SOURCE)
    for header in ("std.h", "stdio.h"):
        with open(os.path.join(folder, header), "wb") as handle:
            handle.write(lib.read_source(header))
    out = {}
    for mode, ext in (("--tok", ".tok"), ("--ir", ".ir")):
        result = subprocess.run([sys.executable, lib.BC, mode, "smoke.b"], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc %s failed:\n%s" % (mode, result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(folder, "smoke" + ext), "rb") as handle:
            out[ext] = handle.read()
    return out[".tok"], out[".ir"]


class Bcc2SmokeTests(unittest.TestCase):
    def test_empty_bodies_equal_bc_ir_and_tok_is_deleted(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "SMOKE.IR" in found["names"]:
                found["ir"] = h.read_file(paths["b"], "SMOKE.IR")[1]

        with tempfile.TemporaryDirectory() as tmp:
            tok, expected = host_outputs(tmp)
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            h.disc_put(disk_b, "SMOKE.TOK", tok, attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc2 b:smoke -s\nexit\n")
            out = h.run_session("bcc2_smoke", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"ok", out)
        self.assertNotIn(b"error", out)
        self.assertNotIn("SMOKE.TOK", found["names"])
        ir = found.get("ir")
        self.assertIsNotNone(ir, "SMOKE.IR missing")
        self.assertEqual(expected, ir[:len(expected)])
        self.assertEqual(bytes(len(ir) - len(expected)), ir[len(expected):])

    def test_statements_equal_bc_ir_with_a_shadowing_warning(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "SMOKE.IR" in found["names"]:
                found["ir"] = h.read_file(paths["b"], "SMOKE.IR")[1]

        with tempfile.TemporaryDirectory() as tmp:
            tok, expected = host_outputs_of(tmp, STATEMENTS)
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            h.disc_put(disk_b, "SMOKE.TOK", tok, attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc2 b:smoke -s\nexit\n")
            out = h.run_session("bcc2_smoke_statements", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"SMOKE.B:", out)
        self.assertIn(b": warning: shadowing variable x", out)
        self.assertIn(b"ok", out)
        self.assertNotIn(b"error", out)
        ir = found.get("ir")
        self.assertIsNotNone(ir, "SMOKE.IR missing")
        self.assertEqual(expected, ir[:len(expected)])
        self.assertEqual(bytes(len(ir) - len(expected)), ir[len(expected):])

    def test_no_argument_prints_usage_and_writes_nothing(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc2\nexit\n")
            out = h.run_session("bcc2_usage", session, disks={"a": lib.BCC_DISK},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"usage: bcc2 [d:]name", out)
        self.assertFalse([n for n in found["names"] if n.endswith(".IR")])


if __name__ == "__main__":
    unittest.main()
