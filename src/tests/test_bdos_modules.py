"""Static and tool checks of the assembly library modules src/bdos/*a.basm (#122, C14).

The library routines (they used to be B functions with `asm` text) are separate .basm
modules: the B sources keep only prototypes, every routine is its own `.sect F_name`
exported with `.global F_name`, and the modules assemble to objects that blink links.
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
BDOS = os.path.join(SRC, "bdos")
BC = os.path.join(SRC, "bc", "bc.py")
ASMC = os.path.join(SRC, "bc81asmc", "bc81asmc.py")
BLINK = os.path.join(SRC, "blink.py")
RUNTIME = os.path.join(SRC, "bc", "runtime.basm")
if SRC not in sys.path:
    sys.path.append(SRC)

import bof

MODULES = {
    "stda": ("peek8", "peek16", "poke8", "poke16", "mfill", "memcpy"),
    "stdioa": ("putdigit", "putb", "putc", "putw", "putwnl", "putnl", "puts", "putsnl", "readsn", "printf"),
    "stringsa": ("strpeek8", "strpoke8", "strnlen8", "strcpy", "strncpy", "upchar", "strnextword"),
    "stdmema": ("mhead", "mseeknode", "mstackptr"),
    "bdosha": ("bdio_call",),
    "bdioa": ("bdio_getstate", "bdio_rngbyte", "bdio_get_procstackhead", "bdio_get_sysstackhead",
              "bdio_fddout", "bdio_run", "bdio_install"),
    "bdosa": ("eject", "bdos_halt"),
    "fddtesta": ("getFddPing",),
}
ALL_FUNCTIONS = [name for names in MODULES.values() for name in names]

PROGRAM = """#code 0x6000
#heap 0xf000
#include std.b
#include stdio.b
#include strings.b
#include stdmem.b

byte main()
{
    word buf;
    buf <- mhead();
    strcpy("abc", buf);
    putsnl(buf);
    putwnl(strnlen8(buf, 8) + peek8(buf));
}
"""


def read(path):
    with open(path, encoding="latin-1") as handle:
        return handle.read()


def run_py(cwd, *args):
    return subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=300)


def b_sources():
    return sorted(glob.glob(os.path.join(BDOS, "*.b")))


class BdosModulesTests(unittest.TestCase):
    def test_no_routine_is_listed_twice(self):
        # MODULES is a lower bound (the routines that must be exported); a new routine needs no entry
        self.assertEqual(sorted(ALL_FUNCTIONS), sorted(set(ALL_FUNCTIONS)))

    def test_stdmem_b_has_no_asm(self):
        # #124: the allocator is B only; stores go through poke16, register values come back from
        # the stdmema helpers as call results. No asm statement (text or raw-byte) in stdmem.b.
        text = read(os.path.join(BDOS, "stdmem.b"))
        lines = [n for n, line in enumerate(text.splitlines(), 1) if "asm" in line]
        self.assertEqual(lines, [], "stdmem.b has asm on lines %s" % lines)

    def test_no_b_source_defines_a_body_for_printf(self):
        # the body regex above does not match the `***` variadic signature, so check printf explicitly
        for path in b_sources():
            body = re.search(r"^[ \t]*(?:byte|word)[ \t]+printf[ \t]*\([^)]*\)[ \t]*(?:\*\*\*)?[ \t]*\r?\n?[ \t]*\{",
                             read(path), re.M)
            self.assertIsNone(body, "%s defines a body for printf" % os.path.basename(path))

    def test_no_b_source_defines_a_body_for_a_module_routine(self):
        for path in b_sources():
            text = read(path)
            for name in ALL_FUNCTIONS:
                if (os.path.basename(path), name) == ("bdio.b", "bdio_call"):
                    continue  # the system-side bdio_call is a B function; the program-side wrapper is in bdosh
                body = re.search(r"^[ \t]*(?:byte|word)[ \t]+%s[ \t]*\([^)]*\)[ \t]*(?://[^\n]*)?\r?\n?[ \t]*\{" % name,
                                 text, re.M)
                self.assertIsNone(body, "%s defines a body for %s" % (os.path.basename(path), name))

    def test_each_routine_is_exported_by_exactly_one_module_with_its_own_section(self):
        texts = {stem: read(os.path.join(BDOS, stem + ".basm")) for stem in MODULES}
        for stem, names in MODULES.items():
            for name in names:
                holders = [m for m, text in texts.items()
                           if re.search(r"^\.global[ \t]+F_%s[ \t]*(?:;.*)?$" % name, text, re.M)]
                self.assertEqual(holders, [stem], "F_%s exported by %s" % (name, holders))
                self.assertEqual(len(re.findall(r"^\.sect[ \t]+F_%s[ \t]*(?:;.*)?$" % name, texts[stem], re.M)), 1,
                                 "%s: .sect F_%s" % (stem, name))

    def test_every_module_assembles_to_an_object_of_global_f_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path in glob.glob(os.path.join(BDOS, "*.h")):
                shutil.copy(path, tmp)
            for stem, names in MODULES.items():
                shutil.copy(os.path.join(BDOS, stem + ".basm"), tmp)
                res = run_py(tmp, ASMC, "--obj", stem + ".basm")
                self.assertEqual(res.returncode, 0, "%s: %s%s" % (stem, res.stdout, res.stderr))
                with open(os.path.join(tmp, stem + ".o"), "rb") as handle:
                    records = bof.read_records(handle.read())
                sections = [r.fields["name"] for r in records if r.tag == bof.TAG_SECTSTAT]
                globals_ = [r.fields["name"] for r in records if r.tag == bof.TAG_GLOBL]
                self.assertEqual(set(), {"F_" + n for n in names} - set(sections), stem)
                self.assertEqual(set(sections), set(globals_), stem)
                self.assertEqual(len(sections), len(set(sections)), "%s: a section record appears twice" % stem)
                self.assertEqual(len(globals_), len(set(globals_)), "%s: a global record appears twice" % stem)

    def test_object_program_using_module_routines_links_without_unresolved_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path in glob.glob(os.path.join(BDOS, "*.h")) + glob.glob(os.path.join(BDOS, "*.b")):
                shutil.copy(path, tmp)
            shutil.copy(RUNTIME, os.path.join(tmp, "runtime.basm"))
            for stem in ["runtime"] + list(MODULES):
                if stem != "runtime":
                    shutil.copy(os.path.join(BDOS, stem + ".basm"), tmp)
                res = run_py(tmp, ASMC, "--obj", stem + ".basm")
                self.assertEqual(res.returncode, 0, "%s: %s%s" % (stem, res.stdout, res.stderr))
            for stem in ("std", "stdio", "strings", "stdmem"):  # libraries are linked, not pasted (C13)
                res = run_py(tmp, BC, "--obj", stem + ".b")
                self.assertEqual(res.returncode, 0, "%s: %s%s" % (stem, res.stdout, res.stderr))
            with open(os.path.join(tmp, "modprog.b"), "w", newline="\n") as handle:
                handle.write(PROGRAM)
            res = run_py(tmp, BC, "--obj", "modprog.b")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            res = run_py(tmp, BLINK, "modprog", "--lib", tmp)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("unresolved", (res.stdout + res.stderr).lower())
            self.assertTrue(os.path.exists(os.path.join(tmp, "modprog.prg")))


if __name__ == "__main__":
    unittest.main()
