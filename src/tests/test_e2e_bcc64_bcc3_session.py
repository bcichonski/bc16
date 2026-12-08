"""E2E: the full machine session (#108 T4, AC 3 and AC 6, D7, area bcc64).

TextEd types the helloworld source on B (saved as HELLO.B, blank lines left out because an empty line ends the insert),
then `bcc b:hello`, `bcc2 b:hello`, `bcc3 b:hello`, `blink b:hello`, `hello`. HELLO.O must equal the host `.o` of the same text.
Budgets by counted sessions (#107 D6 method): compile share (session up to bcc3 minus the TextEd-only session) <= 30 M,
link share (session with blink and hello minus the session up to bcc3) <= 15 M.
"""
import os
import re
import shutil
import tempfile
import unittest

import e2e_bcc3_lib as lib3
import e2e_bcc_corpus_lib as lib
import e2e_harness as h

LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e_count_launcher.py")
COMPILE_BUDGET = 30000000
LINK_BUDGET = 15000000
SOURCE_LINES = [line for line in lib.read_source("helloworld.b").decode("ascii").splitlines() if line.strip()]
TEXTED = "b:\ntexted\ni 10 10\n" + "\n".join(SOURCE_LINES) + "\n\ns hello.b\nq\n"
COMPILE = "bcc b:hello\nbcc2 b:hello\nbcc3 b:hello\n"
LINK = "blink b:hello\nhello\n"
REPORT = re.compile(rb"blink: HELLO -> HELLO\.PRG, (\d+) bytes, (\d+) sections kept, (\d+) dropped")


def counted(scenario, keys, inspect=None):
    """One counted session with `keys` on A = bcc.bdd, B = work.bdd; returns (output, instructions)."""
    with tempfile.TemporaryDirectory() as tmp:
        count_file = os.path.join(tmp, "count.txt")
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write((keys + "exit\n").encode("ascii"))
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": lib.WORK_DISK},
                            max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect, launcher=LAUNCHER,
                            extra_env={"BC64_TEST_COUNT_FILE": count_file}, timeout=1800)
        with open(count_file) as handle:
            return out, int(handle.read())


class Bcc3SessionTests(unittest.TestCase):
    def test_texted_bcc_bcc2_bcc3_blink_hello_within_budgets(self):
        kept = {}

        def keep(paths):
            names = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            kept["names"] = names
            kept["o"] = h.read_file(paths["b"], "HELLO.O")[1] if "HELLO.O" in names else None
            kept["prg"] = h.read_file(paths["b"], "HELLO.PRG")[1] if "HELLO.PRG" in names else None

        sources = lib3.corpus_sources("hello", "helloworld.b")
        sources["hello.b"] = ("\n".join(SOURCE_LINES) + "\n").encode("ascii")
        with tempfile.TemporaryDirectory() as tmp:
            _, expected = lib3.host_outputs(tmp, sources, "hello.b")
        _, texted_only = counted("bcc3_session_texted", TEXTED)
        _, to_bcc3 = counted("bcc3_session_bcc3", TEXTED + COMPILE)
        out, full = counted("bcc3_session_full", TEXTED + COMPILE + LINK, inspect=keep)
        self.assertNotIn(b"error", out)
        self.assertEqual(3, out.count(b"ok"), h._tail(out))
        self.assertIsNotNone(kept["o"], "HELLO.O missing")
        if expected != kept["o"][:len(expected)]:
            self.fail("HELLO.O differs from bc --obj:\n%s" % lib3.object_diff(expected, kept["o"]))
        self.assertIsNotNone(REPORT.search(out), h._tail(out))
        self.assertIsNotNone(kept["prg"], "HELLO.PRG missing")
        h.assert_markers(out, [b"B>hello", b"Hello world!", b"10", b"B>exit"])
        self.assertLessEqual(to_bcc3 - texted_only, COMPILE_BUDGET, "compile share %d" % (to_bcc3 - texted_only))
        self.assertLessEqual(full - to_bcc3, LINK_BUDGET, "link share %d" % (full - to_bcc3))


if __name__ == "__main__":
    unittest.main()
