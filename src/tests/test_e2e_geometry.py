"""Boot and exercise a system built for 80 tracks of 32 sectors (#40)."""
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import bdos128
import e2e_geometry_lib as geometry
import e2e_harness as h

LAUNCHER = Path(__file__).with_name("e2e_geometry_launcher.py").resolve()
SECTORS = 80 * 32
IMAGE_SIZE = SECTORS * h.SECTOR_SIZE


def start(entry):
    return entry.track * 32 + entry.sector


def contents(disc, name):
    entry, = [e for e in h.read_catalog(disc) if e.name + "." + e.ext == name]
    offset = start(entry) * h.SECTOR_SIZE
    return disc.read_bytes()[offset:offset + entry.length * h.SECTOR_SIZE]


def free(output):
    figures = re.findall(rb"([0-9A-F]{4}) sectors free", output)
    return [int(n, 16) for n in figures]


class GeometryMapTests(unittest.TestCase):
    def test_used_map_fits_bank_and_covers_disc(self):
        d = bdos128.read_defines(geometry.geometry_header().decode("ascii"))
        address = d["BDIO_USEDMAP_ADDR"]
        size = d["BDIO_USEDMAP_LEN"]
        self.assertGreaterEqual(address, d["BDOS7_CODELIMIT"])
        self.assertLessEqual(address + size, d["FNAMETEMP_ADDR"])
        self.assertEqual(size * 8, d["BDIO_DISC_SECTORS"])
        self.assertEqual(d["BDIO_DISC_SECTORS"], SECTORS)
        self.assertEqual(d["FDD_TRACKS"] * d["FDD_SECTORS"], SECTORS)


class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        geometry.build(cls.root)
        cls.system = cls.root / "os.bdd"
        cls.blank = cls.root / "blank.bdd"
        cls.blank.write_bytes(bytes(IMAGE_SIZE))

    def session(self, keys, a=None, b=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        script = folder / "keys.txt"
        script.write_bytes((keys + "\nexit\n").encode())
        disks = {"a": a or self.system, "b": b or self.blank}

        def inspect(paths):
            for drive in disks:
                shutil.copyfile(paths[drive], folder / drive)

        out = h.run_session(
            self.id(), script, rom=self.root / Path(h.ROM).relative_to(h.SRC),
            disks=disks, launcher=LAUNCHER, inspect=inspect,
            max_instructions=400000000)
        h.assert_markers(out, [b"bDOS 1.5 shell", b"A>exit", b"bye!"])
        return out, folder / "a", folder / "b"

    def test_boot_and_catalog_positions(self):
        self.assertEqual(self.system.stat().st_size, IMAGE_SIZE)
        out, _, _ = self.session("ls -a")
        self.assertIn(b"listing files of drive A:", out)
        lines = out.splitlines()
        for e in h.read_catalog(self.system):
            name = f"{e.name:<8}.{e.ext:<3} ".encode()
            row, = [line for line in lines if line.startswith(name)]
            position = f"{e.track:02X} {e.sector:02X} {e.length:02X}"
            self.assertTrue(row.endswith(position.encode()), row)

    def test_run_program_and_copy_on_both_drives(self):
        out, a, b = self.session(
            "hellowrd\ncp ls.prg local.prg\ncp ls.prg b:remote.prg",
            b=self.system)
        self.assertIn(b"Hello world!", out)
        original = contents(self.system, "LS.PRG")
        self.assertEqual(contents(a, "LOCAL.PRG"), original)
        self.assertEqual(contents(b, "REMOTE.PRG"), original)

    def test_full_format_blank_b_then_boot_it_in_a(self):
        out, _, formatted = self.session("format b:\ny")
        self.assertIn(b"formatting disc B...", out)
        self.assertNotIn(b"format error:", out)
        out, _, _ = self.session("ls -a", a=formatted)
        h.assert_markers(out, [b"listing files of drive A:", b"BDOS    .SYS",
                               b"LS      .PRG"])

    def test_allocate_and_read_past_sector_2048_without_overlap(self):
        filled = geometry.fill_to(self.root, 2100)
        _, a, _ = self.session("cp ls.prg high.prg\ncp high.prg back.prg",
                               a=filled)
        original = contents(filled, "LS.PRG")
        self.assertEqual(contents(a, "HIGH.PRG"), original)
        self.assertEqual(contents(a, "BACK.PRG"), original)
        entries = h.read_catalog(a)
        for old in h.read_catalog(filled):
            self.assertIn(old, entries)
        end = 0
        for e in sorted(entries, key=start):
            self.assertLess(e.sector, 32)
            self.assertGreaterEqual(start(e), end, e)
            end = start(e) + e.length
            self.assertLessEqual(end, SECTORS)
            if e.name == "HIGH":
                self.assertGreater(start(e), 2048)
        # Only the catalog and newly allocated tail may have changed.
        used = slice(32 * h.SECTOR_SIZE, 2100 * h.SECTOR_SIZE)
        self.assertEqual(a.read_bytes()[used], filled.read_bytes()[used])

    def test_forced_remove_returns_copy_sectors(self):
        out, a, _ = self.session(
            "ls\ncp ls.prg temp.prg\nls -a\nrm -f temp.prg\nls")
        self.assertIn(b"TEMP    .PRG S", out)
        before, copied, removed = free(out)
        length = len(contents(self.system, "LS.PRG")) // h.SECTOR_SIZE
        self.assertEqual(before - copied, length)
        self.assertEqual(removed, before)
        self.assertEqual(h.read_catalog(a), h.read_catalog(self.system))

    def test_quick_format_clears_allocatable_area(self):
        out, _, b = self.session("format -q b:\ny\nls b:", b=self.system)
        self.assertNotIn(b"format error:", out)
        self.assertEqual([(e.name, e.ext) for e in h.read_catalog(b)],
                         [("BOOT", "BIN"), ("DISC", "CAT"), ("BDOS", "SYS")])
        self.assertEqual(free(out), [SECTORS - 0xc0])

    def test_ls_free_matches_catalog(self):
        out, a, _ = self.session("cp ls.prg extra.prg\nls")
        used = sum(e.length for e in h.read_catalog(a) if start(e) >= 0xc0)
        self.assertEqual(free(out), [SECTORS - 0xc0 - used])
