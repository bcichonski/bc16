"""E2E: BLINK links on the BC64 what blink.py links (#105 T3, area bcc64).

A = bcc.bdd (BLINK.PRG, RUNTIME.O, the library objects), B = a copy of work.bdd with the objects of the program,
built on the host with `bc --obj`. After `b:`, `blink NAME` writes NAME.PRG on B; its bytes must equal the image
blink.py links from the same objects (G17) and the report line must carry the oracle's size, kept and dropped counts.
- two modules joined by #link (MAIN + UTIL): the sections nothing reaches are dropped;
- an existing disc program (CHA, only CHA.O on B) equals the built src/bdos/cha.prg.
bdio prints a progress dot every 8 sectors, so the report line is found by pattern.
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
import test_e2e_bcc64_blink as base

MAIN_B = b"""#code 0x6000
#heap 0xf000

#include std.b
#include stdio.b
#include util.h

byte main()
{
    putsnl("main calls util");
    putdecwnl(twice(21));
}
"""
UTIL_H = b"""#link util

word twice(word value)
"""
UTIL_B = b"""#include util.h

word twice(word value)
{
    return value + value;
}

word unused(word value)
{
    return value * 3;
}
"""
REPORT = re.compile(rb"blink: (\w+) -> \w+\.PRG, (\d+) bytes, (\d+) sections kept, (\d+) dropped")
PROGRAM = "cha"


def host_build(tmp, files, names):
    """Compile each of `names` in a source folder holding `files` and the bdos headers with bc --obj;
    return (source folder, library folder, {NAME.O: bytes})."""
    src = os.path.join(tmp, "src")
    lib = os.path.join(tmp, "lib")
    os.makedirs(src)
    os.makedirs(lib)
    for name in os.listdir(base.BDOS):
        if name.endswith(".h"):
            shutil.copy(os.path.join(base.BDOS, name), src)
        if name.endswith(".o"):
            shutil.copy(os.path.join(base.BDOS, name), lib)
    shutil.copy(base.RUNTIME_O, lib)
    for name, data in files.items():
        with open(os.path.join(src, name), "wb") as handle:
            handle.write(data)
    objects = {}
    for name in names:
        result = subprocess.run([sys.executable, base.BC, "--obj", name + ".b"], cwd=src,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc --obj %s.b failed:\n%s" % (name, result.stdout.decode("latin-1")[-2000:]))
        with open(os.path.join(src, name + ".o"), "rb") as handle:
            objects[name.upper() + ".O"] = handle.read()
    return src, lib, objects


def link_on_bc64(tmp, scenario, name, objects):
    """Run `blink name` on the BC64 with `objects` on B; return (output, (entry, data) of NAME.PRG)."""
    kept = {}

    def keep(paths):
        kept["prg"] = h.read_file(paths["b"], name.upper() + ".PRG")

    out = base.session(tmp, scenario, ("b:\nblink %s\nexit\n" % name).encode(),
                       base.work_disc(tmp, objects), inspect=keep)
    return out, kept["prg"]


class BlinkLinkTests(unittest.TestCase):
    def check_identity(self, out, prg, name, image, kept, dropped):
        self.assertNotIn(b"error", out)
        report = REPORT.search(out)
        self.assertIsNotNone(report, h._tail(out))
        self.assertEqual(name.upper().encode(), report.group(1))
        self.assertEqual((len(image), kept, dropped), tuple(int(n) for n in report.groups()[1:]))
        entry, data = prg
        self.assertEqual(image, data[:len(image)])
        self.assertEqual(-(-len(image) // h.SECTOR_SIZE), entry.length)
        self.assertEqual(base.ATTR_RWX, entry.attributes)

    def test_two_modules_main_and_util_equal_blink_py(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, lib, objects = host_build(tmp, {"main.b": MAIN_B, "util.h": UTIL_H, "util.b": UTIL_B},
                                           ["util", "main"])
            link = blink.link_program(os.path.join(src, "main"), lib)
            self.assertTrue(link.ok, link.errors)
            self.assertGreater(len(link.dropped), 0)
            out, prg = link_on_bc64(tmp, "bcc64_blink_pair", "main", objects)
        self.check_identity(out, prg, "main", link.image, len(link.kept), len(link.dropped))

    def test_disc_program_cha_equals_built_prg(self):
        oracle = base.h.read_bytes(os.path.join(base.BDOS, PROGRAM + ".prg"))
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(base.BDOS, PROGRAM + ".o"), "rb") as handle:
                objects = {PROGRAM.upper() + ".O": handle.read()}
            _, lib, _ = host_build(tmp, {}, [])
            link = blink.link_program(os.path.join(base.BDOS, PROGRAM), lib)
            self.assertTrue(link.ok, link.errors)
            self.assertEqual(oracle, link.image[:len(oracle)])
            out, prg = link_on_bc64(tmp, "bcc64_blink_" + PROGRAM, PROGRAM, objects)
        self.check_identity(out, prg, PROGRAM, link.image, len(link.kept), len(link.dropped))
        self.assertEqual(oracle, prg[1][:len(oracle)])


if __name__ == "__main__":
    unittest.main()
