"""Tests of scripts/make_source_discs.py: disc names and the choice of sources (no build needed).
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import fnmatch
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import make_source_discs as msd  # noqa: E402
import ftool_text  # noqa: E402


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


class SourceDiscPatternTests(unittest.TestCase):
    def test_pre_assembly_module_is_on_both_toolchain_discs(self):
        from unittest.mock import patch

        path = os.path.join(msd.SRC, "bcc64", "prea.basm")
        self.assertIsNone(msd.text_error(path))
        with patch.object(msd, "tracked_files", return_value=["prea.basm"]):
            for disc in ("srcbasm", "srcbcc"):
                self.assertIn((path, "PREA.BAS"), msd.disc_sources(disc), disc)

    def test_srcbcc_takes_the_split_compiler_files(self):
        names = {name for _, name in msd.disc_sources("srcbcc")}
        for want in ("BCC2.B", "BCC2.H", "BCC3.B", "BCC3.H", "BCC2EXPR.B", "BCC3CODE.B"):
            self.assertIn(want, names)

    def test_srcblink_takes_the_linker_sources_and_srcbcc_takes_none(self):
        blink = {name for _, name in msd.disc_sources("srcblink")}
        bcc = {name for _, name in msd.disc_sources("srcbcc")}
        for want in ("BLINK.B", "BLINK.H", "BLINKLAY.B"):
            self.assertIn(want, blink)
            self.assertNotIn(want, bcc)

    def test_a_future_blink_part_file_matches_srcblink_without_an_edit(self):
        patterns = dict(msd.DISCS["srcblink"])["bcc64"]
        for entry in ("blink4.b", "blink4.h", "blinkpart.b"):
            self.assertTrue(any(fnmatch.fnmatch(entry, p) for p in patterns), entry)

    def test_every_tracked_bcc64_source_is_on_a_source_disc(self):
        on_a_disc = {os.path.normpath(host) for disc in msd.DISCS for host, _ in msd.disc_sources(disc)}
        for name in msd.tracked_files("bcc64"):
            if name.endswith((".b", ".h", ".basm")):
                self.assertIn(os.path.normpath(os.path.join(msd.SRC, "bcc64", name)), on_a_disc, name)

    def test_a_future_numbered_compiler_source_matches_without_an_edit(self):
        patterns = dict(msd.DISCS["srcbcc"])["bcc64"]
        for entry in ("bcc4.b", "bcc4.h", "bcc4part.b"):
            self.assertTrue(any(fnmatch.fnmatch(entry, p) for p in patterns), entry)

    def test_no_source_is_excluded(self):
        self.assertEqual(msd.EXCLUDED, {})

    def test_no_disc_source_fails_the_text_rules(self):
        for disc in msd.DISCS:
            for host, name in msd.disc_sources(disc):
                self.assertIsNone(msd.text_error(host), "{} ({})".format(host, disc))


class SectorGuardTests(unittest.TestCase):
    """Every tracked source must encode to at most one disc file (255 sectors)."""

    FOLDERS = ("bdos", "bcc64", "bc81asmc/bcOS")
    SUFFIXES = (".b", ".h", ".basm")

    def guarded_files(self):
        files = ["bc/runtime.basm"]
        for folder in self.FOLDERS:
            files += [folder + "/" + n for n in msd.tracked_files(folder) if n.endswith(self.SUFFIXES)]
        return files

    def test_guard_covers_bcos_and_its_modules(self):
        files = self.guarded_files()
        self.assertIn("bc81asmc/bcOS/bcos.basm", files)
        self.assertIn("bdos/bdio.b", files)
        self.assertIn("bcc64/blink.b", files)

    def test_no_tracked_source_is_over_255_sectors(self):
        for rel in self.guarded_files():
            with open(os.path.join(msd.SRC, rel), "rb") as f:
                try:
                    ftool_text.encode_text(f.read())
                except ftool_text.TextError as e:
                    self.assertNotIn("sectors, a file holds", str(e), rel)


if __name__ == "__main__":
    unittest.main()
