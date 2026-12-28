"""Each B library compiles alone with `bc --obj` and its object names the libraries it calls (#126).

The bdos and bcc64 libraries are copied to a temp folder and compiled one by one. A call is a foreign library
function (a prototype of another library's header) that the library source calls; its owner library must be in the
object's NEED records, directly or through the NEEDs of the needed objects (blink follows `de` records).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BC = os.path.join(SRC, "bc", "bc.py")
if SRC not in sys.path:
    sys.path.append(SRC)

import bof

BDOS_LIBS = ("std", "stdio", "strings", "stdmem", "bdostls", "bdosargs", "bdosh", "bdioh", "bdio", "random")
BCC64_LIBS = ("rdr", "pre", "bofw", "basmi")
PART_INCLUDE = re.compile(r"^#include[ \t]+(\w+\.b)[ \t]*$", re.M)
PROTOTYPE = re.compile(r"^(?:byte|word)[ \t]+(\w+)[ \t]*\(", re.M)


def read(path):
    with open(path, encoding="latin-1") as f:
        return f.read()


def code_of(source):
    """The source without comments and string literals."""
    source = re.sub(r'"[^"\n]*"', '""', source)
    return re.sub(r"//[^\n]*", "", source)


class LibraryNeedsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.mkdtemp(prefix="libneeds_")
        cls.addClassCleanup(shutil.rmtree, cls.temp, True)
        for folder, libs in (("bdos", BDOS_LIBS), ("bcc64", BCC64_LIBS)):
            for lib in libs:
                for ext in (".b", ".h"):
                    shutil.copy(os.path.join(SRC, folder, lib + ext), cls.temp)
                for part in PART_INCLUDE.findall(read(os.path.join(SRC, folder, lib + ".b"))):
                    if not any(os.path.exists(os.path.join(SRC, f, part[:-2] + ".h"))
                               for f in ("bdos", "bcc64")):
                        shutil.copy(os.path.join(SRC, folder, part), cls.temp)
        cls.needs = {}
        for lib in BDOS_LIBS + BCC64_LIBS:
            result = subprocess.run([sys.executable, BC, "--obj", lib + ".b"], cwd=cls.temp,
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
            if result.returncode != 0:
                raise AssertionError("bc --obj %s.b failed:\n%s%s" % (
                    lib, result.stdout.decode("latin-1")[-2000:], result.stderr.decode("latin-1")[-2000:]))
            with open(os.path.join(cls.temp, lib + ".o"), "rb") as f:
                records = bof.read_records(f.read())
            cls.needs[lib] = {r.fields["name"].lower() for r in records if r.tag == bof.TAG_NEED}
        cls.owners = {}
        cls.own = {}
        for lib in BDOS_LIBS + BCC64_LIBS:
            cls.own[lib] = set(PROTOTYPE.findall(read(os.path.join(cls.temp, lib + ".h"))))
            for name in cls.own[lib]:
                cls.owners.setdefault(name, set()).add(lib)

    def closure(self, lib):
        seen, todo = set(), [lib]
        while todo:
            for need in self.needs.get(todo.pop(), ()):
                if need not in seen:
                    seen.add(need)
                    todo.append(need)
        return seen

    def test_every_library_compiles_alone_to_an_object(self):
        for lib in BDOS_LIBS + BCC64_LIBS:
            with self.subTest(library=lib):
                self.assertTrue(os.path.exists(os.path.join(self.temp, lib + ".o")))

    def test_objects_need_the_libraries_they_call(self):
        for lib in BDOS_LIBS + BCC64_LIBS:
            code = code_of(read(os.path.join(self.temp, lib + ".b")))
            reached = self.closure(lib)
            for name in sorted(self.owners):
                if name in self.own[lib] or not re.search(r"\b%s[ \t]*\(" % name, code):
                    continue
                with self.subTest(library=lib, calls=name):
                    self.assertTrue(self.owners[name] & reached,
                                    "%s calls %s but needs none of %s" % (lib, name, sorted(self.owners[name])))

    def test_objects_need_only_known_libraries_and_not_themselves(self):
        known = set(BDOS_LIBS + BCC64_LIBS) | {"stda", "stdioa", "stringsa", "stdmema", "bdosha", "bdioa", "bdosa", "prea"}
        for lib in BDOS_LIBS + BCC64_LIBS:
            with self.subTest(library=lib):
                self.assertLessEqual(self.needs[lib], known)
                self.assertNotIn(lib, self.needs[lib])


if __name__ == "__main__":
    unittest.main()
