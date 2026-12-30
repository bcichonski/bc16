"""Unit tests of the system disc manifest for the 128 layout (#306, T3): src/disc128.bddmanifest mirrors
src/disc.bddmanifest. The same names, order and attributes, the same boot sector and the same options; only the
sources of BDOS.SYS and of the .prg files change, to the images bdos128.py writes to build/bdos128/.
No disc is built here (that is build128, covered by the e2e tests). Only the manifests are read.
Run from src/: python3 -m unittest tests.test_disc128_manifest
"""
import os
import unittest

import bdos128

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEGACY = os.path.join(SRC, 'disc.bddmanifest')
SYSTEM128 = os.path.join(SRC, 'disc128.bddmanifest')
BUILD128 = 'build/bdos128/'


def read_rows(path):
    """The data rows of a manifest as (name, source, attributes, options) tuples, in file order."""
    rows = []
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            text = line.strip()
            if not text or text.startswith('#'):
                continue
            columns = text.split()
            name, source, attributes = columns[0], columns[1], columns[2]
            rows.append((name, source, attributes, tuple(columns[3:])))
    return rows


class Disc128ManifestTests(unittest.TestCase):
    def setUp(self):
        self.legacy = read_rows(LEGACY)
        self.system = read_rows(SYSTEM128)

    def test_same_names_in_the_same_order(self):
        self.assertEqual([row[0] for row in self.system], [row[0] for row in self.legacy])

    def test_same_attributes_and_options(self):
        for legacy, system in zip(self.legacy, self.system):
            with self.subTest(name=legacy[0]):
                self.assertEqual(system[2], legacy[2])
                self.assertEqual(system[3], legacy[3])

    def test_boot_sector_and_catalog_are_the_same_inputs(self):
        for name in ('BOOTSECT.BIN', 'DISC.CAT', 'TEST.B'):
            with self.subTest(name=name):
                legacy = next(row for row in self.legacy if row[0] == name)
                system = next(row for row in self.system if row[0] == name)
                self.assertEqual(system[1], legacy[1])

    def test_bdos_and_utilities_come_from_the_128_build_folder(self):
        for legacy, system in zip(self.legacy, self.system):
            with self.subTest(name=legacy[0]):
                if legacy[1].endswith('.prg'):
                    self.assertTrue(system[1].startswith(BUILD128), system[1])
                    self.assertEqual(system[1].rsplit('/', 1)[1], legacy[1].rsplit('/', 1)[1].replace(
                        'bdos.prg', 'bdos128.prg'))
                else:
                    self.assertEqual(system[1], legacy[1])

    def test_build_folder_names_are_the_builder_outputs(self):
        built = {row[1][len(BUILD128):] for row in self.system if row[1].startswith(BUILD128)}
        expected = {bdos128.SYSTEM} | {name + '.prg' for name in bdos128.PROGRAMS}
        self.assertEqual(built, expected)


if __name__ == '__main__':
    unittest.main()
