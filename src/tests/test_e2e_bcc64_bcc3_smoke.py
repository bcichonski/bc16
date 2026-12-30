"""E2E: BCC3, pass 3 of the B compiler on the BC64 (#108 T1, area bcc64), a smoke test.

A = bcc.bdd (BCC3.PRG), B = a copy of work.bdd with HELLO.IR, the bytes `bc --ir` writes for helloworld. `bcc3 b:hello`
prints ok, writes HELLO.O, which must equal what `bc --obj` writes for the same source (D1: the host object is the
oracle), and deletes HELLO.IR. A second source is a library (no main) with strings and two local functions (bodies in a header),
one of them called: LABEL numbers of strings and local functions in definition order. With no
argument it prints the usage.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

sys.path.insert(0, h.SRC)
import bof  # noqa: E402

# only ops of the frame: a library (no main) whose header loc.h has two function bodies, so they are local functions;
# one is called (a LABEL record at its FUNC), each function has a string (LABEL numbers in definition order)
LIBRARY = b"""#include std.h
#link std
#include loc.h

word first()
{
    helper();
    return "two";
}
"""

LOCAL_HEADER = b"""word helper();
word other()
{
    return "o";
}
word helper()
{
    return "h";
}
"""


def host_outputs(tmp, name, sources):
    """bc --ir and bc --obj on one temp copy of the sources ({file: bytes}); returns (ir, o) bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    for file_name, data in sources.items():
        with open(os.path.join(folder, file_name), "wb") as handle:
            handle.write(data)
    out = {}
    for mode, ext in (("--ir", ".ir"), ("--obj", ".o")):
        result = subprocess.run([sys.executable, lib.BC, mode, name + ".b"], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc %s failed:\n%s" % (mode, result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(folder, name + ext), "rb") as handle:
            out[ext] = handle.read()
    return out[".ir"], out[".o"]


def run_bcc3(scenario, name, ir, command=None):
    """Puts ir on B as NAME.IR and runs `bcc3 b:name -s` (or command); returns (o bytes or None, B names, output)."""
    found = {}
    upper = name.upper()

    def inspect(paths):
        found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        if upper + ".O" in found["names"]:
            found["o"] = h.read_file(paths["b"], upper + ".O")[1]

    with tempfile.TemporaryDirectory() as tmp:
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(lib.WORK_DISK, disk_b)
        if ir is not None:
            h.disc_put(disk_b, upper + ".IR", ir, attributes=lib.ATTR_RW)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write((command or ("bcc3 b:%s -s" % name)).encode("ascii") + b"\nexit\n")
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": disk_b},
                            max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
    return found.get("o"), found["names"], out


class Bcc3SmokeTests(unittest.TestCase):
    def check_object(self, name, expected, o, names, out):
        self.assertIn(b"ok", out)
        self.assertNotIn(b"error", out)
        self.assertNotIn(name.upper() + ".IR", names)
        self.assertIsNotNone(o, name.upper() + ".O missing")
        if expected != o[:len(expected)]:
            self.fail("%s.O differs from bc --obj:\n--- bc --obj\n%s--- bcc3\n%s" % (
                name, bof.dump(expected), bof.dump(o)))
        self.assertEqual(bytes(len(o) - len(expected)), o[len(expected):])

    def test_helloworld_equals_bc_obj_and_ir_is_deleted(self):
        sources = {"hello.b": lib.read_source("helloworld.b")}
        for header in ("std.h", "stdio.h"):
            sources[header] = lib.read_source(header)
        with tempfile.TemporaryDirectory() as tmp:
            ir, expected = host_outputs(tmp, "hello", sources)
        o, names, out = run_bcc3("bcc3_smoke_hello", "hello", ir)
        self.check_object("hello", expected, o, names, out)

    def test_library_strings_and_local_function_equal_bc_obj(self):
        sources = {"smoke.b": LIBRARY, "loc.h": LOCAL_HEADER, "std.h": lib.read_source("std.h")}
        with tempfile.TemporaryDirectory() as tmp:
            ir, expected = host_outputs(tmp, "smoke", sources)
        o, names, out = run_bcc3("bcc3_smoke_library", "smoke", ir)
        self.check_object("smoke", expected, o, names, out)

    def test_no_argument_prints_usage_and_writes_nothing(self):
        o, names, out = run_bcc3("bcc3_usage", "hello", None, command="bcc3")
        self.assertIn(b"usage: bcc3 [d:]name", out)
        self.assertFalse([n for n in names if n.endswith(".O")])


if __name__ == "__main__":
    unittest.main()
