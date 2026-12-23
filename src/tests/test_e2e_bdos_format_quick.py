"""E2E: `format -q` keeps a system disc a system disc and refuses any other disc (issue 166).

Session 1 mounts a blank disc in B: a quick format must print one error line naming the drive and the
return code, change neither disc and leave the shell on A. Session 2 mounts the utils disc in B:
quick format leaves exactly the three system entries (BDOS.SYS where it was), a second quick format
still works, and a full format prints no error. Neither session uses a bare `format` (D17).
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h

LIMIT = 400000000
ERROR_LINE = b"error: drive B: is not a system disc"
FORMAT_ERROR = b"format error:"
BLANK_KEYS = "format -q b:\ny\nls -a b:\nls\nexit\n"
SYSTEM_KEYS = ("ls -a b:\n"
               "format -q b:\ny\nls b:\nls -a b:\n"
               "format -q b:\ny\nls -a b:\n"
               "format b:\ny\nls -a b:\nexit\n")


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def run(scenario, keys, disk_b, inspect):
    with tempfile.TemporaryDirectory() as tmp:
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write(keys.encode("latin-1"))
        return h.run_session(scenario, session, disks={"a": h.OS_DISK, "b": disk_b},
                             max_instructions=LIMIT, inspect=inspect)


def run_booting(scenario, keys, disk_a):
    with tempfile.TemporaryDirectory() as tmp:
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write(keys.encode("latin-1"))
        return h.run_session(scenario, session, disks={"a": disk_a}, max_instructions=LIMIT)


def steps(out):
    """The session as [(command, output)] in order, split at the `A>` prompts."""
    result = []
    for chunk in out.split(b"A>")[1:]:
        command, _, text = chunk.partition(b"\n")
        result.append((command, text))
    return result


def system_entries(text):
    """The system file lines of an `ls -a` listing, without the counters."""
    lines = [line.strip() for line in text.split(b"\n")]
    return [line for line in lines if line.startswith((b"BOOT", b"DISC", b"BDOS"))]


class BdosFormatQuickRefusedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checked = {}
        with tempfile.TemporaryDirectory() as tmp:
            blank = os.path.join(tmp, "blank.bdd")
            h.write_blank_disc(blank)

            def inspect(paths):
                cls.checked["a"] = read(paths["a"]) == read(h.OS_DISK)
                cls.checked["b"] = read(paths["b"]) == read(blank)

            cls.out = run("bdos_format_quick_refused", BLANK_KEYS, blank, inspect)

    def test_error_line_names_the_drive(self):
        text = dict(steps(self.out))[b"format -q b:"]
        self.assertEqual(1, text.count(ERROR_LINE))
        self.assertIn(FORMAT_ERROR, text)

    def test_discs_unchanged_and_shell_still_on_a(self):
        self.assertEqual({"a": True, "b": True}, self.checked)
        tail = self.out.rsplit(b"A>ls\n", 1)[1]
        h.assert_markers(tail, [b"listing files of drive A:", b"HELLOWRD.PRG"])


class BdosFormatQuickSystemDiscTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.steps = steps(run("bdos_format_quick_system", SYSTEM_KEYS, h.UTILS_DISK, None))

    def command(self, index, name):
        command, text = self.steps[index]
        self.assertEqual(name, command)
        return text

    def test_quick_formats_leave_no_error(self):
        for index in (1, 4):
            text = self.command(index, b"format -q b:")
            h.assert_markers(text, [b"formatting disc B...", b"creating catalogue"])
            self.assertNotIn(FORMAT_ERROR, text)
            self.assertNotIn(ERROR_LINE, text)

    def test_quick_format_empties_the_visible_listing(self):
        text = self.command(2, b"ls b:")
        self.assertNotIn(b".PRG", text)
        self.assertNotIn(b".SYS", text)

    def test_quick_format_keeps_exactly_the_system_entries(self):
        before = system_entries(self.command(0, b"ls -a b:"))
        for index in (3, 5):
            text = self.command(index, b"ls -a b:")
            self.assertNotIn(b".PRG", text)
            now = system_entries(text)
            # A quick format keeps exactly the three fixed system entries (boot, catalog, BDOS.SYS).
            self.assertEqual([b"BOOT", b"DISC", b"BDOS"], [line[:4] for line in now])
            self.assertEqual([line for line in before if line.startswith(b"BDOS")],
                             [line for line in now if line.startswith(b"BDOS")])

    def test_full_format_leaves_no_error(self):
        text = self.command(6, b"format b:")
        h.assert_markers(text, [b"copying bootsector...", b"copying A:CAT     PRG"])
        self.assertNotIn(FORMAT_ERROR, text)


class BdosFormatFullBootTests(unittest.TestCase):
    """A full format keeps BDOS.SYS where the boot loader reads it, so the formatted disc boots."""

    @classmethod
    def setUpClass(cls):
        cls.kept = {}
        with tempfile.TemporaryDirectory() as tmp:
            formatted = os.path.join(tmp, "formatted.bdd")

            def inspect(paths):
                shutil.copyfile(paths["b"], formatted)
                cls.kept["catalog"] = h.read_catalog(paths["b"])
                cls.kept["bdos"] = h.read_file(paths["b"], "BDOS.SYS")
                cls.kept["source"] = h.read_file(h.OS_DISK, "BDOS.SYS")

            cls.out = run("bdos_format_full_boot", "format b:\ny\nexit\n", h.UTILS_DISK, inspect)
            cls.boot = steps(run_booting("bdos_format_full_boot2", "ls\nexit\n", formatted))

    def test_bdos_sys_at_boot_place_with_source_length(self):
        entry, data = self.kept["bdos"]
        source, source_data = self.kept["source"]
        self.assertEqual((2, 0, source.length), (entry.track, entry.sector, entry.length))
        self.assertEqual(source_data, data)

    def test_tools_listed_and_no_error(self):
        names = [entry.name for entry in self.kept["catalog"]]
        for name in ("LS", "CP", "FORMAT", "RM", "CHA", "CAT"):
            self.assertIn(name, names)
        self.assertNotIn(FORMAT_ERROR, self.out)

    def test_formatted_disc_boots(self):
        self.assertEqual(b"ls", self.boot[0][0])
        h.assert_markers(self.boot[0][1], [b"listing files of drive A:", b"sectors free"])


if __name__ == "__main__":
    unittest.main()
