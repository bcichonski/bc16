"""E2E: `format` asks before it writes and never touches the current drive (issue 158).

Session 1 runs every case that must leave both discs byte-identical to the input images: a missing or
bad drive prints the usage, the current drive is refused, an answer other than y cancels. Session 2
answers `y` to a full format of B and checks the result on B and that A is untouched.
"""
import os
import tempfile
import unittest

import e2e_harness as h

LIMIT = 400000000
USAGE = b"format disc"
REFUSAL = b"error: cannot format the current drive"
CANCELLED = b"format cancelled"

UNTOUCHED_KEYS = ("format\nformat -q\nformat c:\nls b:\n"
                  "format a:\n"
                  "b:\nformat b:\na:\n"
                  "format b:\nn\n"
                  "format -q b:\n\n"
                  "ls\nexit\n")
FORMAT_KEYS = "format b:\ny\nls -a b:\nexit\n"


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def run(scenario, keys, inspect):
    with tempfile.TemporaryDirectory() as tmp:
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write(keys.encode("latin-1"))
        return h.run_session(scenario, session, disks={"a": h.OS_DISK, "b": h.UTILS_DISK},
                             max_instructions=LIMIT, inspect=inspect)


def after(out, command, until):
    """Output between the echoed command line and the next prompt/command."""
    start = out.index(command + b"\n") + len(command) + 1
    return out[start:out.index(until, start)]


class BdosFormatRefusedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checked = {}

        def inspect(paths):
            cls.checked["a"] = read(paths["a"]) == read(h.OS_DISK)
            cls.checked["b"] = read(paths["b"]) == read(h.UTILS_DISK)

        cls.out = run("bdos_format_refused", UNTOUCHED_KEYS, inspect)

    def test_missing_or_bad_drive_prints_usage(self):
        self.assertIn(USAGE, after(self.out, b"A>format", b"A>format -q\n"))
        self.assertIn(USAGE, after(self.out, b"A>format -q", b"A>format c:\n"))
        self.assertIn(USAGE, after(self.out, b"A>format c:", b"A>ls b:\n"))

    def test_next_command_still_runs_on_a(self):
        part = after(self.out, b"A>ls b:", b"A>format a:\n")
        h.assert_markers(part, [b"listing files of drive B:"])

    def test_current_drive_is_refused(self):
        self.assertIn(REFUSAL, after(self.out, b"A>format a:", b"A>b:\n"))
        self.assertIn(REFUSAL, after(self.out, b"B>format b:", b"B>a:\n"))

    def test_no_or_empty_answer_cancels(self):
        self.assertIn(CANCELLED, after(self.out, b"A>format b:", b"A>format -q b:\n"))
        self.assertIn(CANCELLED, after(self.out, b"A>format -q b:", b"A>ls\n"))

    def test_discs_unchanged_and_shell_still_on_a(self):
        self.assertEqual({"a": True, "b": True}, self.checked)
        tail = self.out.rsplit(b"A>ls\n", 1)[1]
        h.assert_markers(tail, [b"listing files of drive A:", b"HELLOWRD.PRG"])


class BdosFormatConfirmedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checked = {}

        def inspect(paths):
            cls.checked["a"] = read(paths["a"]) == read(h.OS_DISK)
            cls.checked["b"] = read(paths["b"]) != read(h.UTILS_DISK)

        cls.out = run("bdos_format_confirmed", FORMAT_KEYS, inspect)

    def test_full_format_copies_system_and_tools(self):
        h.assert_markers(self.out, [b"formatting disc B...", b"listing files of drive B:"])
        listing = self.out.rsplit(b"A>ls -a b:\n", 1)[1]
        h.assert_markers(listing, [b"BDOS    .SYS", b"LS      .PRG", b"CP      .PRG",
                                   b"FORMAT  .PRG", b"RM      .PRG", b"CHA     .PRG",
                                   b"CAT     .PRG"])
        self.assertNotIn(b"HELLOWRD.PRG", listing)

    def test_a_untouched_and_b_rewritten(self):
        self.assertEqual({"a": True, "b": True}, self.checked)


if __name__ == "__main__":
    unittest.main()
