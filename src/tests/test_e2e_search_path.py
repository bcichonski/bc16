"""The bdos shell search path (D14): a program is looked up on the active drive first, then on the
other drive. From B the fallback is always A. From A the fallback is B, but only once B was selected
successfully in the session. A drive-prefixed name (X:NAME) runs from drive X only. The program always
starts with the original active drive. os.bdd is in A and utils.bdd in B (the harness copies the discs)."""
import os
import tempfile
import unittest

import e2e_harness as h

LIMIT = 50000000


def _session(name, lines):
    with tempfile.TemporaryDirectory() as tmp:
        script = os.path.join(tmp, name + ".in.txt")
        with open(script, "w", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))
        return h.run_session(name, script, disks={"a": h.OS_DISK, "b": h.UTILS_DISK}, max_instructions=LIMIT)


def _after(out, marker):
    """The part of the output after the first occurrence of marker."""
    index = out.index(marker)
    return out[index + len(marker):]


class SearchPathTests(unittest.TestCase):
    def test_ls_from_b_runs_from_a_and_lists_b(self):
        out = _session("search_ls_b", ["b:", "ls", "exit"])
        h.assert_markers(out, [b"B>ls", b"TEXTED", b"B>exit"])
        listing = _after(out, b"B>ls")
        self.assertNotIn(b"FORMAT", listing)
        self.assertNotIn(b"error:", out)

    def test_program_on_active_drive_wins_over_the_one_on_a(self):
        out = _session("search_active_wins", ["b:", "cp a:hellowrd.prg ls.prg", "b:", "ls", "exit"])
        h.assert_markers(out, [b"B>ls", b"Hello world!", b"B>exit"])
        listing = _after(out, b"B>ls")
        self.assertNotIn(b"TEXTED", listing)

    def test_not_found_anywhere_keeps_the_active_drive(self):
        out = _session("search_notfound", ["b:", "nosuch", "exit"])
        h.assert_markers(out, [b"B>nosuch", b"error: E0 file not found", b"B>exit"])

    def test_prefix_runs_from_the_named_drive_and_returns_to_a(self):
        out = _session("search_prefix_b", ["b:hellowrd", "exit"])
        h.assert_markers(out, [b"A>b:hellowrd", b"Hello world!", b"A>exit"])

    def test_prefix_does_not_fall_back_to_a(self):
        out = _session("search_prefix_nofallback", ["b:ls", "exit"])
        h.assert_markers(out, [b"A>b:ls", b"error: E0 file not found", b"A>exit"])
        self.assertNotIn(b"HELLOWRD", out)

    def test_prefix_a_from_b_runs_from_a_and_keeps_b(self):
        out = _session("search_prefix_a", ["b:", "a:ls", "exit"])
        h.assert_markers(out, [b"B>a:ls", b"TEXTED", b"B>exit"])

    def test_program_only_on_b_runs_from_a_prompt_once_b_was_selected(self):
        out = _session("search_only_on_b", ["b:", "a:", "calc", "q", "exit"])
        h.assert_markers(out, [b"A>calc", b"calc v1.1", b"calc>q", b"bye", b"A>exit"])
        self.assertNotIn(b"error:", out)

    def test_unknown_name_with_only_a_mounted_is_one_e0(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "search_only_a.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("nosuch\nexit\n")
            out = h.run_session("search_only_a", script, disks={"a": h.OS_DISK}, max_instructions=LIMIT)
        h.assert_markers(out, [b"A>nosuch", b"error: E0 file not found", b"A>exit", b"bye!"])
        self.assertEqual(1, out.count(b"error:"))
        self.assertEqual(1, out.count(b"A>nosuch"))
        self.assertNotIn(b"B>", out)
        self.assertNotIn(b"Disk B", out)

    def test_b_never_selected_is_not_searched(self):
        out = _session("search_b_unselected", ["calc", "exit"])
        h.assert_markers(out, [b"A>calc", b"error: E0 file not found", b"A>exit", b"bye!"])
        self.assertEqual(1, out.count(b"error:"))
        self.assertNotIn(b"calc v1.1", out)

    def test_bare_drive_letters_still_switch(self):
        out = _session("search_bare", ["b:", "a:", "b:", "exit"])
        h.assert_markers(out, [b"A>b:", b"B>a:", b"A>b:", b"B>exit"])


if __name__ == "__main__":
    unittest.main()
