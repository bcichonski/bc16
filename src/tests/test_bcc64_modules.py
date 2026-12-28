"""Static and tool checks of the BC64 assembly modules src/bcc64/*a.basm (#125).

basm_scan and basm_strip (basm.b) and basm2_look (basm2.b) are separate .basm modules: the B sources keep only the
prototypes (in the headers) and a #link line, every routine is its own `.sect F_name` exported with `.global F_name`,
and the modules assemble to objects.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BCC64 = os.path.join(SRC, "bcc64")
BDOS = os.path.join(SRC, "bdos")
ASMC = os.path.join(SRC, "bc81asmc", "bc81asmc.py")
if SRC not in sys.path:
    sys.path.append(SRC)

import bof

# module -> (the B source that links it, its routines)
MODULES = {
    "basma": ("basm", ("basm_scan", "basm_strip")),
    "basm2a": ("basm2", ("basm2_look",)),
    "prea": ("pre", ("pre_bucket", "pre_find", "pre_same")),
}


def read(path):
    with open(path, encoding="latin-1") as handle:
        return handle.read()


class Bcc64ModulesTests(unittest.TestCase):
    def test_b_sources_define_no_body_for_a_module_routine(self):
        for stem, (source, names) in MODULES.items():
            text = read(os.path.join(BCC64, source + ".b"))
            for name in names:
                with self.subTest(routine=name):
                    body = re.search(r"^[ \t]*(?:byte|word)[ \t]+%s[ \t]*\([^)]*\)[ \t]*(?://[^\n]*)?\r?\n?[ \t]*\{" % name,
                                     text, re.M)
                    self.assertIsNone(body, "%s.b defines a body for %s" % (source, name))

    def test_b_sources_link_their_module_and_have_no_asm(self):
        for stem, (source, names) in MODULES.items():
            text = read(os.path.join(BCC64, source + ".b"))
            self.assertEqual(len(re.findall(r"^#link[ \t]+%s[ \t]*\r?$" % stem, text, re.M)), 1, source)
            lines = [n for n, line in enumerate(text.splitlines(), 1) if re.match(r"\s*asm\b", line)]
            self.assertEqual(lines, [], "%s.b has asm on lines %s" % (source, lines))

    def test_each_module_exports_its_routines_each_in_its_own_section(self):
        for stem, (source, names) in MODULES.items():
            text = read(os.path.join(BCC64, stem + ".basm"))
            globals_ = re.findall(r"^[ \t]*\.global[ \t]*(\w+)", text, re.M)
            sects = re.findall(r"^[ \t]*\.sect[ \t]*(\w+)", text, re.M)
            # the listed routines are a lower bound: a new routine of the module needs no entry here
            self.assertEqual(set(), {"F_" + n for n in names} - set(globals_), stem)
            self.assertEqual(set(globals_), set(sects), stem)
            # a repeated declaration is merged silently by the assembler, so it is checked here
            self.assertEqual(len(globals_), len(set(globals_)), "%s: a .global is declared twice" % stem)
            self.assertEqual(len(sects), len(set(sects)), "%s: a .sect is declared twice" % stem)
            for name in names:
                self.assertEqual(len(re.findall(r"^F_%s:" % name, text, re.M)), 1, "%s: label F_%s" % (stem, name))

    def test_modules_have_short_lines_and_no_blank_lines(self):
        for stem in MODULES:
            lines = read(os.path.join(BCC64, stem + ".basm")).splitlines()
            self.assertTrue(all(len(line) <= 80 for line in lines), stem)
            self.assertTrue(all(line.strip() for line in lines), stem)

    def test_every_module_assembles_to_an_object_of_global_f_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path in glob.glob(os.path.join(BDOS, "*.h")) + glob.glob(os.path.join(BCC64, "*.h")):
                shutil.copy(path, tmp)
            for stem, (source, names) in MODULES.items():
                shutil.copy(os.path.join(BCC64, stem + ".basm"), tmp)
                res = subprocess.run([sys.executable, ASMC, "--obj", stem + ".basm"], cwd=tmp, stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=300)
                self.assertEqual(res.returncode, 0, "%s: %s%s" % (stem, res.stdout, res.stderr))
                with open(os.path.join(tmp, stem + ".o"), "rb") as handle:
                    records = bof.read_records(handle.read())
                sections = [r.fields["name"] for r in records if r.tag == bof.TAG_SECTSTAT]
                globals_ = [r.fields["name"] for r in records if r.tag == bof.TAG_GLOBL]
                self.assertEqual(set(), {"F_" + n for n in names} - set(sections), stem)
                self.assertEqual(set(sections), set(globals_), stem)
                self.assertEqual(len(sections), len(set(sections)), "%s: a section record appears twice" % stem)
                self.assertEqual(len(globals_), len(set(globals_)), "%s: a global record appears twice" % stem)


if __name__ == "__main__":
    unittest.main()
