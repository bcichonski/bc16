"""Static checks of the BC64 toolchain modules src/bcc64/*.h|b (#118): the same header rules as src/bdos (D13 of #114)."""
import glob
import os
import re
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BCC64 = os.path.join(SRC, "bcc64")
BDOS = os.path.join(SRC, "bdos")
DEFINE = re.compile(r"^[ \t]*#define[ \t]+(\w+)", re.M)
FUNCTION = re.compile(r"^(?:byte|word)[ \t]+(\w+)[ \t]*\(", re.M)


def read(path):
    with open(path, encoding="latin-1") as f:
        return f.read()


def headers(folder=BCC64):
    return sorted(glob.glob(os.path.join(folder, "*.h")))


class Bcc64HeadersTests(unittest.TestCase):
    def test_every_header_has_its_b_source(self):
        self.assertTrue(headers(), "no header in src/bcc64 (the per-header tests would be vacuous)")
        for path in headers():
            with self.subTest(header=os.path.basename(path)):
                self.assertTrue(os.path.exists(os.path.splitext(path)[0] + ".b"))

    def test_each_module_starts_by_including_its_header(self):
        for path in headers():
            stem = os.path.splitext(os.path.basename(path))[0]
            with self.subTest(module=stem):
                source = os.path.join(BCC64, stem + ".b")
                self.assertTrue(os.path.exists(source))
                first = [l.strip() for l in read(source).splitlines() if l.strip()][0]
                self.assertEqual("#include %s.h" % stem, first)

    def test_defines_live_only_in_headers(self):
        for path in sorted(glob.glob(os.path.join(BCC64, "*.b"))):
            with self.subTest(source=os.path.basename(path)):
                self.assertEqual([], DEFINE.findall(read(path)))

    def test_no_define_is_in_two_headers_of_bcc64_and_bdos(self):
        seen = {}
        for path in headers(BDOS) + headers():
            for name in DEFINE.findall(read(path)):
                self.assertNotIn(name, seen, "%s is defined in %s and %s" % (name, seen.get(name), os.path.basename(path)))
                seen[name] = os.path.basename(path)

    def test_no_function_name_clashes_with_a_bdos_library(self):
        bdos_functions = set()
        for path in glob.glob(os.path.join(BDOS, "*.b")):
            bdos_functions.update(FUNCTION.findall(read(path)))
        for path in sorted(glob.glob(os.path.join(BCC64, "*.b"))):
            with self.subTest(source=os.path.basename(path)):
                # main is every program's entry point, not a library function: BASM and BASM2 are programs
                self.assertEqual(set(), (set(FUNCTION.findall(read(path))) & bdos_functions) - {"main"})

    def test_module_changes_trigger_the_bcc64_area(self):
        # #319: a bcc64 source selects bcc64 modules (and the bcc.bdd/basm.bdd inspectors), never every area
        from tests import e2e_areas
        for path in sorted(glob.glob(os.path.join(BCC64, "*.[bh]"))):
            rel = "src/bcc64/" + os.path.basename(path)
            with self.subTest(path=rel):
                selected = e2e_areas.modules_for_paths([rel])
                self.assertTrue([m for m in selected if e2e_areas.area_of_module(m) == "bcc64"])
                found = e2e_areas.areas_for_path(rel)
                self.assertIn("bcc64", found)
                self.assertEqual(set(), found & {"emulator", "assembler", "bcos"})


if __name__ == "__main__":
    unittest.main()
