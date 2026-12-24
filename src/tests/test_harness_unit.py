"""Unit tests of the build-free helpers of src/tests/e2e_harness.py (golden compare, disc masks).

Silent; temp dirs only, never the real testdata. They need no build output, so they run in the unit
group; the tests that boot the emulator or read a build output stay in test_e2e_harness.py.
"""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import e2e_harness as h


def write(path, data):
    with open(path, "wb") as handle:
        handle.write(data)


class TempCase(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(h.UPDATE_ENV, None)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def path(self, name):
        return os.path.join(self.tmp, name)


class GoldenTests(TempCase):
    def test_pass_fail_and_diff(self):
        golden = self.path("g.golden.txt")
        write(golden, b"line1\nline2\n")
        h.check_golden(golden, b"line1\nline2\n", markers=[b"line2"])
        with self.assertRaises(AssertionError) as caught:
            h.check_golden(golden, b"line1\nlineX\n", scenario="demo")
        message = str(caught.exception)
        self.assertIn("-line2", message)
        self.assertIn("+lineX", message)
        self.assertIn(h.UPDATE_ENV, message)
        self.assertIn("demo", message)

    def test_missing_golden_fails(self):
        with self.assertRaises(AssertionError):
            h.check_golden(self.path("none.txt"), b"x")

    def test_exact_bytes_crlf_matters(self):
        golden = self.path("g.txt")
        write(golden, b"a\r\nb\r\n")
        with self.assertRaises(AssertionError):
            h.check_golden(golden, b"a\nb\n")

    def test_update_mode_writes_golden_silently_on_stdout(self):
        golden = os.path.join(self.tmp, "sub", "new.golden.txt")
        with mock.patch.dict(os.environ, {h.UPDATE_ENV: "1", h.MACHINE_ENV: "bc64"}), mock.patch("sys.stderr"):
            h.check_golden(golden, b"fresh\n", markers=[b"fresh"])
            write(golden + ".old", b"")
        self.assertEqual(b"fresh\n", h.read_bytes(golden))
        with mock.patch.dict(os.environ, {h.UPDATE_ENV: "1", h.MACHINE_ENV: "bc64"}), mock.patch("sys.stderr"):
            h.check_golden(golden, b"changed\n")
        self.assertEqual(b"changed\n", h.read_bytes(golden))

    def test_update_mode_does_not_write_when_markers_missing(self):
        golden = self.path("m.txt")
        with mock.patch.dict(os.environ, {h.UPDATE_ENV: "1"}), mock.patch("sys.stderr"):
            with self.assertRaises(AssertionError):
                h.check_golden(golden, b"", markers=[b"needed"])
        self.assertFalse(os.path.exists(golden))

    def test_masks_apply_to_both_sides(self):
        golden = self.path("mask.txt")
        write(golden, b"time 12:00:01 ok\n")
        masks = [(rb"\d\d:\d\d:\d\d", b"HH:MM:SS")]
        h.check_golden(golden, b"time 23:59:59 ok\n", masks=masks)
        self.assertEqual(b"x HH:MM:SS", h.apply_masks(b"x 01:02:03", masks))

    def test_assert_markers(self):
        h.assert_markers(b"abc", [b"a", b"c"])
        with self.assertRaises(AssertionError):
            h.assert_markers(b"abc", [b"zz"])

    def test_golden_dir_is_testdata_e2e(self):
        self.assertTrue(h.GOLDEN_DIR.endswith(os.path.join("bc64", "testdata", "e2e")))
        self.assertTrue(h.golden_path("x").endswith("x.golden.txt"))


LS_HEAD = b"\rlisting files of drive A:\n"


def ls_row(name, attrs="-R-X", numbers="0700 0F 0A 0E"):
    return ("\r%s %s %s\n" % (name, attrs, numbers)).encode("latin-1")


class DiscMasksTests(TempCase):
    def golden_with(self, data):
        path = self.path("m.golden.txt")
        write(path, data)
        return path

    def check(self, golden_data, actual):
        h.check_golden(self.golden_with(golden_data), actual, masks=h.DISC_MASKS)

    def assert_differs(self, golden_data, actual):
        with self.assertRaises(AssertionError):
            self.check(golden_data, actual)

    def test_masks_only_layout_numbers_of_an_ls_line(self):
        masked = h.apply_masks(ls_row("HELLOWRD.PRG"), h.DISC_MASKS)
        self.assertEqual(b"\rHELLOWRD.PRG -R-X SIZE TT SS LL\n", masked)
        self.assertEqual(masked, h.apply_masks(masked, h.DISC_MASKS))

    def test_masks_free_sector_figure_only(self):
        line = b"\rEA catalog entries free; 0120 sectors free...\n"
        self.assertEqual(b"\rEA catalog entries free; XXXX sectors free...\n",
                         h.apply_masks(line, h.DISC_MASKS))

    def test_masks_dot_only_lines(self):
        self.assertEqual(b"\r<dots>\n", h.apply_masks(b"\r.......\n", h.DISC_MASKS))
        self.assertEqual(b"\r<dots>\n\r<dots>\n", h.apply_masks(b"\r..\n\r.\n", h.DISC_MASKS))

    def test_masks_leave_other_text_untouched(self):
        text = (b"bcOS 1.2\nbooting from FDDlding\n\rbDOS 1.1 shell\n\r9FF5 bytes free\n"
                b"\rwith options 10...\n\rA>ls -a\n\rlisting files of drive A:\n")
        self.assertEqual(text, h.apply_masks(text, h.DISC_MASKS))

    def test_equal_up_to_layout_numbers_passes(self):
        a = LS_HEAD + ls_row("HELLOWRD.PRG") + b"\r..\n\rEA catalog entries free; 0120 sectors free...\n"
        b = (LS_HEAD + ls_row("HELLOWRD.PRG", numbers="0F00 20 03 1E")
             + b"\r.........\n\rEA catalog entries free; 0042 sectors free...\n")
        self.check(a, b)

    def test_missing_ls_line_fails(self):
        two = LS_HEAD + ls_row("HELLOWRD.PRG") + ls_row("TEXTED  .PRG")
        self.assert_differs(two, LS_HEAD + ls_row("HELLOWRD.PRG"))

    def test_wrong_attribute_fails(self):
        self.assert_differs(LS_HEAD + ls_row("HELLOWRD.PRG"),
                            LS_HEAD + ls_row("HELLOWRD.PRG", attrs="SR-X"))

    def test_renamed_file_fails(self):
        self.assert_differs(LS_HEAD + ls_row("HELLOWRD.PRG"), LS_HEAD + ls_row("HELLOWR2.PRG"))

    def test_changed_order_fails(self):
        a = ls_row("HELLOWRD.PRG")
        b = ls_row("TEXTED  .PRG")
        self.assert_differs(LS_HEAD + a + b, LS_HEAD + b + a)

    def test_removed_dot_line_fails(self):
        self.assert_differs(b"\rA>ls -a\n\r.......\n" + LS_HEAD, b"\rA>ls -a\n" + LS_HEAD)

    def test_changed_free_entries_count_fails(self):
        self.assert_differs(b"\rEA catalog entries free; 0120 sectors free...\n",
                            b"\rE9 catalog entries free; 0120 sectors free...\n")

    def test_changed_untouched_text_fails(self):
        self.assert_differs(b"\r9FF5 bytes free\n", b"\r9FF4 bytes free\n")


class WallCeilingTests(unittest.TestCase):
    def test_never_below_the_call_timeout(self):
        self.assertEqual(900, h.wall_ceiling(1000, timeout=900))
        self.assertEqual(h.DEFAULT_TIMEOUT, h.wall_ceiling(1))

    def test_scales_with_the_instruction_budget(self):
        budget = 10 * h.DEFAULT_TIMEOUT * h.FLOOR_RATE
        self.assertEqual(10 * h.DEFAULT_TIMEOUT, h.wall_ceiling(budget))
        self.assertGreater(h.wall_ceiling(2 * budget), h.wall_ceiling(budget))

    def test_default_budget_gets_more_than_the_default_timeout(self):
        self.assertGreater(h.wall_ceiling(h.DEFAULT_MAX_INSTRUCTIONS), h.DEFAULT_TIMEOUT)

    def test_wall_stop_names_the_wall_limit_and_the_budget(self):
        timeout = subprocess.TimeoutExpired(["bc64.py"], 1)
        with mock.patch.object(h.subprocess, "run", side_effect=timeout):
            with self.assertRaises(AssertionError) as caught:
                h.run_session("demo", os.devnull, max_instructions=123456, no_floppy=True)
        message = str(caught.exception)
        self.assertIn("wall limit (%d s" % h.DEFAULT_TIMEOUT, message)
        self.assertIn("instruction budget 123456", message)
