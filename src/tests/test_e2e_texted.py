"""E2E: TextEd save -> restart -> load on the headless emulator (built os.bdd, temp copies only).

Session 1 writes a file with texted and exits; its disc image is copied out and used as the disc
of session 2, a fresh boot, which loads the file again (#47).
"""
import os
import re
import shutil
import tempfile
import unittest

import e2e_harness as h

LIMIT = 100000000
SCENARIO_OWNER = "texted_roundtrip"
OWNER_LINES = [b"10 first line", b"20 second line", b"30 third line"]
# Lines of exactly 80 characters (the longest `i` accepts), distinct, plus short ones; the saved
# file spans several 128-byte sectors and records cross sector boundaries.
LINE80_A = (b"ABCDEFGHIJ" * 8)
LINE80_B = (b"0123456789" * 8)
LINE80_C = (b"klmnopqrst" * 8)
LONG_LINES = [b"short one", LINE80_A, b"x", LINE80_B, b"another short line", LINE80_C,
              b"the end"]
WRAP = re.compile(rb" !catln\d+\n")
DEBUG_TEXT = (b"read md:", b"Pb:")


def insert_script(lines, first=10, step=10):
    """texted `i` command with the given lines; an empty line ends the insert."""
    return b"i %d %d\n" % (first, step) + b"".join(line + b"\n" for line in lines) + b"\n"


def numbered(lines, first=10, step=10):
    return [b"%d %s" % (first + i * step, line) for i, line in enumerate(lines)]


def save_session(script, name, catalogs=None):
    """Run a save session on A=os.bdd, B=utils.bdd; return (printer bytes, B disc image after it).

    catalogs: optional dict filled with the (name, ext) rows of A and B after the session.
    """
    kept = {}

    def inspect(paths):
        kept["disc"] = h.read_bytes(paths["b"])
        if catalogs is not None:
            catalogs["a"] = [(e.name, e.ext) for e in h.read_catalog(paths["a"])]
            catalogs["b"] = [(e.name, e.ext) for e in h.read_catalog(paths["b"])]

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "session.txt")
        with open(path, "wb") as handle:
            handle.write(script)
        out = h.run_session(name + "_save", path, disks={"a": h.OS_DISK, "b": h.UTILS_DISK},
                            max_instructions=LIMIT, inspect=inspect)
    return out, kept["disc"]


def load_session(disc, script, name):
    """Run a fresh boot (a restart) with the B disc image `disc` kept from a save session."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "session.txt")
        with open(path, "wb") as handle:
            handle.write(script)
        disc_path = os.path.join(tmp, "restart.bdd")
        with open(disc_path, "wb") as handle:
            handle.write(disc)
        return h.run_session(name + "_load", path, disks={"a": h.OS_DISK, "b": disc_path},
                             max_instructions=LIMIT)


def run_two_sessions(save_script, load_script, name, catalogs=None):
    """Run save_script, then load_script with session 1's B disc kept (a restart); return both outputs.

    A is a fresh os.bdd copy each session, B (utils.bdd, where texted lives) carries the files.
    catalogs: optional dict filled with the (name, ext) rows of A and B after session 1.
    """
    first, disc = save_session(save_script, name, catalogs)
    return first, load_session(disc, load_script, name)


def section(out, start, end):
    """The bytes after the first `start` up to the next `end` (the prompt of the next command)."""
    return out.split(start, 1)[1].split(end, 1)[0]


def printed_lines(out):
    """The output of `p 0 65535` as a list of lines."""
    return section(out, b"texted>p 0 65535\n", b"texted>").replace(b"\r", b"").splitlines()


def cat_records(out, marker=b"A>cat -c b:"):
    """Text records of a `cat -c` output: wrap markers and line breaks removed, split at ` !ln`.

    Returns (records, tail); tail is whatever follows the last record (the sector's zero padding).
    """
    body = out.replace(b"\r", b"").split(marker, 1)[1].split(b"\nA>", 1)[0]
    body = body.split(b"printing ", 1)[1].split(b"\n", 1)[1]
    body = WRAP.sub(b"", body).replace(b"\n", b"")
    parts = body.split(b" !ln")
    return parts[:-1], parts[-1]


class TextedRoundTripTests(unittest.TestCase):
    """The two save sessions (note.txt, long.txt) run once for the class; each test boots its own restart."""

    @classmethod
    def setUpClass(cls):
        cls.note_catalogs = {}
        cls.note_first, cls.note_disc = save_session(
            b"b:\ntexted\n" + insert_script([b"first line", b"second line", b"third line"]) +
            b"s note.txt\nq\nexit\n", SCENARIO_OWNER, cls.note_catalogs)
        cls.long_first, cls.long_disc = save_session(
            b"b:\ntexted\n" + insert_script(LONG_LINES) + b"s long.txt\nq\nexit\n", "texted_long")

    def assert_no_debug(self, out):
        for text in DEBUG_TEXT:
            self.assertNotIn(text, out)

    def test_save_restart_load_prints_same_lines(self):
        load = b"b:\ntexted\nl note.txt\np 0 65535\nq\nexit\n"
        catalogs = self.note_catalogs
        first, second = self.note_first, load_session(self.note_disc, load, SCENARIO_OWNER)
        self.assertIn(("NOTE", "TXT"), catalogs["b"])
        self.assertNotIn(("NOTE", "TXT"), catalogs["a"])
        h.assert_markers(first, [b"texted>s note.txt", b"0003 lines saved", b"Bye!"])
        h.check_golden(h.golden_path(SCENARIO_OWNER), second, masks=h.DISC_MASKS,
                       markers=[b"texted>l note.txt", b"0003 lines loaded"] + OWNER_LINES,
                       scenario=SCENARIO_OWNER)
        self.assertEqual(OWNER_LINES, printed_lines(second))
        self.assert_no_debug(first)
        self.assert_no_debug(second)

    def test_file_over_one_sector_with_80_character_lines(self):
        expected = numbered(LONG_LINES)
        self.assertGreater(sum(len(line) + 1 for line in expected), 2 * h.SECTOR_SIZE)
        load = b"b:\ntexted\nl long.txt\np 0 65535\nq\nexit\n"
        first, second = self.long_first, load_session(self.long_disc, load, "texted_long")
        h.assert_markers(first, [b"%04d lines saved" % len(LONG_LINES)])
        h.assert_markers(second, [b"%04d lines loaded" % len(LONG_LINES)])
        self.assertEqual(expected, printed_lines(second))
        self.assert_no_debug(second)

    def test_missing_file_prints_error_and_keeps_buffer(self):
        load = b"b:\ntexted\nl note.txt\np 0 65535\nl missing.txt\np 0 65535\nq\nexit\n"
        second = load_session(self.note_disc, load, "texted_missing")
        h.assert_markers(second, [b"texted>l missing.txt", b"error: E0 file not found"])
        self.assertEqual(1, second.count(b"error: E0 file not found"))
        self.assertEqual(1, second.count(b"lines loaded"))
        after_error = second.split(b"texted>l missing.txt\n", 1)[1]
        after = section(after_error, b"texted>p 0 65535\n", b"texted>").replace(b"\r", b"")
        self.assertEqual(OWNER_LINES, after.splitlines())

    def test_load_replaces_a_non_empty_buffer(self):
        # Lines 5 and 20 exist before the load: 5 is not in the file, 20 would be overwritten.
        load = (b"b:\ntexted\ni 5 15\nold five\nold twenty\nold thirty-five\nold fifty\n\n"
                b"p 0 65535\nl note.txt\np 0 65535\nq\nexit\n")
        second = load_session(self.note_disc, load, "texted_replace")
        before = section(second, b"texted>p 0 65535\n", b"texted>l note.txt").replace(b"\r", b"")
        h.assert_markers(before, [b"5 old five", b"20 old twenty", b"35 old thirty-five",
                                  b"50 old fifty"])
        loaded = second.split(b"lines loaded\n", 1)[1]
        after = section(loaded, b"texted>p 0 65535\n", b"texted>").replace(b"\r", b"")
        self.assertEqual(OWNER_LINES, after.splitlines())
        self.assertNotIn(b"old", after)

    def test_cat_c_shows_saved_records_whole(self):
        expected = numbered(LONG_LINES)
        offset = 0
        crossing = 0
        for record in expected:
            end = offset + len(record) + 1
            crossing += offset // h.SECTOR_SIZE != (end - 1) // h.SECTOR_SIZE
            offset = end
        self.assertGreaterEqual(crossing, 2, "the file must have records across sector boundaries")
        load = b"cat -c b:long.txt\nexit\n"
        second = load_session(self.long_disc, load, "texted_cat")
        h.assert_markers(second, [b"A>cat -c b:long.txt", b"printing B:LONG    TXT"])
        records, tail = cat_records(second)
        self.assertEqual(expected, records)
        for record in records:
            self.assertNotIn(b"#00", record)
        # After the last record only the zero padding of its sector follows.
        self.assertEqual(b"", tail.replace(b"#00", b""))
        self.assert_no_debug(second)


if __name__ == "__main__":
    unittest.main()
