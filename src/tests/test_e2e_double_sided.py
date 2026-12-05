"""Logically double-sided discs (issue #216) on the headless emulator: 128 tracks, 256 KB.

  * a file created after the first side (tracks 0..63) is full starts on track 64 or later, sits
    at that offset of the image, and reads back identical on the BC64 (it runs, `cp` copies it);
  * `ls` of a disc with only system files shows 1856 minus the used allocatable sectors free.
Positions are derived from the built disc, never pinned.
"""
import os
import re
import shutil
import tempfile
import unittest

import e2e_harness as h
from test_e2e_alloc_gap import ALLOC_FIRST, ALLOC_SECTORS, end, fill_tail, find, run, start

SIDE_SECTORS = 64 * h.SECTORS_PER_TRACK   # first side: tracks 0..63
FREE_LINE = re.compile(rb"([0-9A-F]{2}) catalog entries free; ([0-9A-F]{4}) sectors free\.\.\.")


class DoubleSidedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.disc = os.path.join(self.tmp.name, "os.bdd")
        shutil.copyfile(h.OS_DISK, self.disc)

    def test_file_after_full_first_side_lives_on_second_side(self):
        self.assertEqual(128, h.TRACKS)
        hello = find(h.read_catalog(self.disc), "hellowrd.prg")
        fill_tail(self.disc, 2048 - SIDE_SECTORS)   # the used area now ends at track 64
        before = h.read_bytes(self.disc)

        out, catalog, image = run("double_sided_file", self.disc,
                                  ["cp hellowrd.prg side2.prg", "side2", "cp side2.prg back.prg"])

        self.assertNotIn(b"error", out)
        self.assertIn(b"Hello world!", out.split(b"A>side2", 1)[1])
        new = find(catalog, "side2.prg")
        self.assertGreaterEqual(new.track, 64)
        self.assertEqual(SIDE_SECTORS, start(new))
        self.assertEqual(hello.length, new.length)
        content = before[start(hello) * 128:end(hello) * 128]
        self.assertEqual(content, image[start(new) * 128:end(new) * 128])
        back = find(catalog, "back.prg")
        self.assertGreaterEqual(back.track, 64)
        self.assertEqual(content, image[start(back) * 128:end(back) * 128])
        self.assertEqual(len(before), len(image))

    def test_ls_free_count_of_system_only_disc(self):
        out, catalog, _ = run("double_sided_ls", self.disc, ["ls"])
        used = sum(max(0, min(end(e), 2048) - max(start(e), ALLOC_FIRST)) for e in catalog)
        match = FREE_LINE.search(out.split(b"A>ls", 1)[1])
        self.assertIsNotNone(match, h._tail(out))
        self.assertEqual(ALLOC_SECTORS - used, int(match.group(2), 16))
        self.assertGreater(int(match.group(2), 16), 1024)   # more than a single side could hold


if __name__ == "__main__":
    unittest.main()
