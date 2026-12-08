"""E2E: BLINK, the linker on the BC64 (#105 T1, area bcc64).

A = bcc.bdd (BLINK.PRG, RUNTIME.O, the library objects), B = a copy of work.bdd with HELLO.O, built on the host from a
small hello.b with `bc --obj`; its main section, with a 254-byte string, ends with two CODE records back to back.
After `b:`, `blink hello` writes HELLO.PRG on B. It must equal the image blink.py links from the same
objects (G17, Decision 3 of the plan), and the report line must carry blink.py's size, kept and dropped counts.
bdio prints a progress dot every 8 sectors, so the report and error lines are found by pattern.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import blink
import e2e_harness as h

BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
BC = os.path.join(h.SRC, "bc", "bc.py")
BDOS = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
MAX_INSTRUCTIONS = 900000000
ATTR_RWX = 0x07
HELLO = b"""#code 0x6000
#heap 0xf000

#include std.b
#include stdio.b

byte main()
{
    putsnl("hello from blink");
    putdecwnl(42);
    puts(LONG);
}
""".replace(b"LONG", b'"' + b"0123456789" * 25 + b"0123" + b'"')
REPORT = re.compile(rb"blink: HELLO -> HELLO\.PRG, (\d+) bytes, (\d+) sections kept, (\d+) dropped")


def build_hello(tmp):
    """hello.o from HELLO with bc --obj, and blink.py's Link of it against the objects that bcc.bdd holds."""
    src = os.path.join(tmp, "src")
    lib = os.path.join(tmp, "lib")
    os.makedirs(src)
    os.makedirs(lib)
    for name in os.listdir(BDOS):
        if name.endswith(".h"):
            shutil.copy(os.path.join(BDOS, name), src)
        if name.endswith(".o"):
            shutil.copy(os.path.join(BDOS, name), lib)
    shutil.copy(RUNTIME_O, lib)
    with open(os.path.join(src, "hello.b"), "wb") as handle:
        handle.write(HELLO)
    result = subprocess.run([sys.executable, BC, "--obj", "hello.b"], cwd=src, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if result.returncode != 0:
        raise AssertionError("bc --obj hello.b failed:\n%s\n%s" % (result.stdout.decode("latin-1")[-2000:],
                                                                   result.stderr.decode("latin-1")[-2000:]))
    link = blink.link_program(os.path.join(src, "hello"), lib)
    if not link.ok:
        raise AssertionError("blink.py: %s" % link.errors)
    with open(os.path.join(src, "hello.o"), "rb") as handle:
        return handle.read(), link


def work_disc(tmp, files):
    """A copy of work.bdd with the given {NAME.EXT: bytes} files (read-only, like a host-built object)."""
    path = os.path.join(tmp, "work.bdd")
    shutil.copyfile(WORK_DISK, path)
    for name, data in files.items():
        h.disc_put(path, name, data, attributes=h.ATTR_R)
    return path


def session(tmp, name, keys, work, inspect=None):
    script = os.path.join(tmp, name + ".txt")
    with open(script, "wb") as handle:
        handle.write(keys)
    return h.run_session(name, script, disks={"a": BCC_DISK, "b": work}, max_instructions=MAX_INSTRUCTIONS,
                         inspect=inspect)


class BlinkHelloTests(unittest.TestCase):
    def test_blink_hello_equals_blink_py_and_runs(self):
        kept = {}

        def keep(paths):
            kept["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            kept["prg"] = h.read_file(paths["b"], "HELLO.PRG")

        with tempfile.TemporaryDirectory() as tmp:
            obj, link = build_hello(tmp)
            out = session(tmp, "bcc64_blink_hello", b"b:\nblink hello\nhello\nexit\n",
                          work_disc(tmp, {"HELLO.O": obj}), inspect=keep)
        self.assertNotIn(b"error", out)
        report = REPORT.search(out)
        self.assertIsNotNone(report, h._tail(out))
        self.assertEqual((link.size, len(link.kept), len(link.dropped)), tuple(int(n) for n in report.groups()))
        entry, data = kept["prg"]
        self.assertEqual(link.image, data[:len(link.image)])
        self.assertEqual(-(-len(link.image) // h.SECTOR_SIZE), entry.length)
        self.assertEqual(ATTR_RWX, entry.attributes)
        h.assert_markers(out, [b"B>blink hello", b"blink: HELLO -> HELLO.PRG", b"B>hello", b"hello from blink",
                               b"42", b"B>exit"])


class BlinkCommandTests(unittest.TestCase):
    def test_usage_and_missing_main_object(self):
        kept = {}

        def keep(paths):
            kept["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            out = session(tmp, "bcc64_blink_cmd", b"b:\nblink\nblink nothere\nexit\n", work_disc(tmp, {}),
                          inspect=keep)
        h.assert_markers(out, [b"B>blink", b"usage: blink [d:]name", b"B>blink nothere", b"B>exit"])
        self.assertRegex(out, rb"blink: error: module NOTHERE not found \(NOTHERE\.O, needed by the command line\)")
        self.assertNotIn(b"sections kept", out)
        self.assertNotIn("NOTHERE.PRG", kept["names"])


if __name__ == "__main__":
    unittest.main()
