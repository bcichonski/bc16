"""E2E: a failed host write of a data sector during `cp` prints `F4 write error` (issue #60).

The host write of one sector of the copy fails (a test-only launcher, e2e_fail_write_launcher.py, makes
the emulator's host write return 0 bytes once; the shipped emulator is unchanged). The copy stops at that
sector, fclose reports `write error` (0xf4), and the shell keeps working. The sector is derived from a
baseline run on the same disc, never pinned.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
from test_e2e_alloc_gap import find, start

LIMIT = 150000000
LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e_fail_write_launcher.py")
SOURCE_SECTORS = 6
FAIL_INDEX = 2                # the third data sector of the copy fails
WRITE_ERROR = b"error: F4 write error"


def run(scenario, disc, commands, fail_sector=None):
    """Run commands on a copy of disc as A; return (output, catalog of A)."""
    seen = {}

    def inspect(paths):
        seen["catalog"] = h.read_catalog(paths["a"])

    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, scenario + ".in.txt")
        with open(script, "w", newline="\n") as handle:
            handle.write("\n".join(list(commands) + ["exit"]) + "\n")
        kwargs = {}
        if fail_sector is not None:
            kwargs = {"launcher": LAUNCHER, "extra_env": {"BC64_TEST_FAIL_SECTOR": str(fail_sector)}}
        out = h.run_session(scenario, script, disks={"a": disc}, max_instructions=LIMIT,
                            inspect=inspect, **kwargs)
    h.assert_markers(out, [("A>%s" % c).encode("latin-1") for c in commands] + [b"bye!"])
    return out, seen["catalog"]


class WriteErrorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.disc = os.path.join(self.tmp.name, "os.bdd")
        shutil.copyfile(h.OS_DISK, self.disc)
        h.disc_put(self.disc, "SRC.DAT",
                   bytes((i * 7 + 3) & 0xff or 1 for i in range(SOURCE_SECTORS * h.SECTOR_SIZE)))

    def test_failed_data_sector_write_prints_write_error_and_shell_continues(self):
        out, catalog = run("write_error_baseline", self.disc, ["cp src.dat new.dat"])
        self.assertNotIn(b"error", out)
        new = find(catalog, "new.dat")
        self.assertEqual(SOURCE_SECTORS, new.length)
        fail_sector = start(new) + FAIL_INDEX

        out, catalog = run("write_error", self.disc, ["cp src.dat new.dat", "ls"], fail_sector)

        h.assert_markers(out, [b"A>cp src.dat new.dat", WRITE_ERROR, b"A>ls", b"bye!"])
        self.assertEqual(1, out.count(WRITE_ERROR))
        new = find(catalog, "new.dat")
        self.assertEqual(FAIL_INDEX, new.length)
        self.assertIn(b"NEW     .DAT", out[out.index(b"A>ls"):].upper())


if __name__ == "__main__":
    unittest.main()
