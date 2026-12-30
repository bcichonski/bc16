"""Static check of the disc manifests (build config): every program on a disc is a blink-linked .prg (#126).

Every .PRG file of disc.bddmanifest, utils.bddmanifest and basm.bddmanifest must name a `.prg` image as its
source, and that image must come from a B program: a `.b` with a `main` function of the same stem beside it
(`build/asm/` is the staging folder of `src/bcc64/`, see buildasm). BDOS.SYS is the image that bdos128.py
composes. Nothing else on a disc is a `.prg`. Silent; reads the manifests through ftool_mkdisc's parser, builds nothing.
"""
import os
import re
import unittest

import bdos128
import ftool_mkdisc

SRC = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
MANIFESTS = ("disc.bddmanifest", "utils.bddmanifest", "basm.bddmanifest")
# folders whose .prg images are linked from sources kept elsewhere (buildasm stages src/bcc64 there)
STAGED = {"build/asm": "bcc64"}
MAIN = re.compile(r"^\s*\w+\s+main\s*\(", re.M)


def program_lines(manifest):
    """(manifest line, source relative to src/ with '/') for BDOS.SYS and the .PRG files of one manifest."""
    path = os.path.join(SRC, manifest)
    for line in ftool_mkdisc.parse_manifest(path):
        if line.source is None:
            continue
        rel = os.path.relpath(line.source, SRC).replace(os.sep, "/")
        yield line, rel


def is_program(line):
    return line.role == "system" or line.ext == "PRG"


def b_source(rel):
    """The .b a linked image `folder/name.prg` comes from (relative to src/)."""
    folder, _, name = rel.rpartition("/")
    folder = STAGED.get(folder, folder)
    return "%s/%s.b" % (folder, name[:-len(".prg")])


class DiscManifestSourceTests(unittest.TestCase):
    def test_every_program_source_is_a_prg_from_a_b_with_main(self):
        seen = 0
        for manifest in MANIFESTS:
            for line, rel in program_lines(manifest):
                if not is_program(line) or line.role == "system":
                    continue
                seen += 1
                with self.subTest(manifest=manifest, file=line.disc_name):
                    self.assertTrue(rel.endswith(".prg"), rel)
                    source = os.path.join(SRC, b_source(rel))
                    self.assertTrue(os.path.isfile(source), b_source(rel))
                    with open(source, encoding="latin-1") as handle:
                        self.assertRegex(handle.read(), MAIN)
        self.assertGreater(seen, 0)

    def test_bdos_sys_is_the_composed_image_on_every_disc(self):
        composed = os.path.relpath(os.path.join(bdos128.DEFAULT_OUT, bdos128.SYSTEM), SRC).replace(os.sep, "/")
        for manifest in MANIFESTS + ("bcc.bddmanifest", "work.bddmanifest"):
            systems = [rel for line, rel in program_lines(manifest) if line.role == "system"]
            with self.subTest(manifest=manifest):
                self.assertEqual(systems, [composed])

    def test_only_programs_are_prg_images(self):
        for manifest in MANIFESTS:
            for line, rel in program_lines(manifest):
                if is_program(line):
                    continue
                with self.subTest(manifest=manifest, file=line.disc_name):
                    self.assertFalse(rel.endswith(".prg"), rel)


if __name__ == "__main__":
    unittest.main()
