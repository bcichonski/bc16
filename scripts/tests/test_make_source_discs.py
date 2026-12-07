"""Tests of scripts/make_source_discs.py: disc names and the choice of sources (no build needed).
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import make_source_discs as msd  # noqa: E402


class DiscNameTests(unittest.TestCase):
    def test_extensions_map_to_disc_extensions(self):
        self.assertEqual(msd.disc_name("src/bdos/cat.b"), "CAT.B")
        self.assertEqual(msd.disc_name("src/bdos/bdosh.h"), "BDOSH.H")
        self.assertEqual(msd.disc_name("src/bdos/stdioa.basm"), "STDIOA.BAS")

    def test_long_stem_uses_its_alias(self):
        self.assertEqual(msd.disc_name("src/bdos/helloworld.b"), "HELLOWRD.B")

    def test_unknown_extension_is_an_error(self):
        with self.assertRaises(msd.SourceDiscError):
            msd.disc_name("src/bdos/bdos.md")

    def test_stem_over_eight_characters_without_alias_is_an_error(self):
        with self.assertRaises(msd.SourceDiscError):
            msd.disc_name("src/bdos/toolongname.b")


class SourceChoiceTests(unittest.TestCase):
    def tracked(self):
        out = subprocess.run(["git", "ls-files"], cwd=msd.SRC, capture_output=True, check=True, text=True).stdout
        return {os.path.normpath(os.path.join(msd.SRC, p)) for p in out.splitlines()}

    def test_every_source_is_tracked_and_not_excluded(self):
        tracked = self.tracked()
        excluded = {os.path.normpath(os.path.join(msd.SRC, p)) for p in msd.EXCLUDED}
        for disc in msd.DISCS:
            for host, _ in msd.disc_sources(disc):
                self.assertIn(os.path.normpath(host), tracked, disc)
                self.assertNotIn(os.path.normpath(host), excluded, disc)

    def test_standard_headers_are_not_on_srcbdos(self):
        names = {name for _, name in msd.disc_sources("srcbdos")}
        self.assertIn("STD.H", msd.standard_headers())
        self.assertFalse(names & msd.standard_headers())
        self.assertIn("BDIO.H", names)

    def test_generated_basm_beside_b_is_not_taken(self):
        names = {name for _, name in msd.disc_sources("srcbdos")}
        self.assertIn("STDA.BAS", names)       # hand-written module
        self.assertNotIn("CAT.BAS", names)     # would be bc output of cat.b

    def test_text_error_names_long_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.b")
            with open(path, "w") as f:
                f.write("ok\n" + "x" * 81 + "\n")
            self.assertIn("81 characters", msd.text_error(path))
            with open(path, "w") as f:
                f.write("ok\n")
            self.assertIsNone(msd.text_error(path))


if __name__ == "__main__":
    unittest.main()
