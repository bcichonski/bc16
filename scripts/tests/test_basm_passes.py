"""Tests of scripts/measurements/basm_passes.py (#300 T6): table formatting, difference arithmetic, failure rules.
No build and no emulator session. Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""
import os
import sys
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SCRIPTS, 'measurements'))
sys.path.insert(0, os.path.join(os.path.dirname(SCRIPTS), 'src'))
import baseline  # noqa: E402
import basm_passes  # noqa: E402


def result(instructions=1000, end=baseline.END_HALT, output=b'A>', names=(), seconds=1.5):
    return baseline.SessionResult(instructions, seconds, end, output, names)


class SizeTests(unittest.TestCase):
    def test_room_is_limit_minus_size(self):
        self.assertEqual(7034, basm_passes.room(25606))
        self.assertEqual(0, basm_passes.room(32640))
        self.assertEqual(-1, basm_passes.room(32641))

    def test_size_rows(self):
        self.assertEqual([('BASM.PRG', 25606, 7034), ('BASM2.PRG', 23790, 8850)],
                         basm_passes.size_rows([('BASM.PRG', 25606), ('BASM2.PRG', 23790)]))


class ReportTests(unittest.TestCase):
    def test_report(self):
        text = basm_passes.format_report([('BASM.PRG', 25606), ('BASM2.PRG', 23790)],
                                         [('`basm` on `runtime.basm`', 123456789, 12.34)],
                                         'bc64', '2026-12-22', 'abc1234', '3.12.0')
        lines = text.splitlines()
        self.assertEqual('Profile `bc64`, 2026-12-22, commit abc1234, Python 3.12.0.', lines[0])
        self.assertIn('| `BASM.PRG` | 25,606 | 7,034 |', lines)
        self.assertIn('| `BASM2.PRG` | 23,790 | 8,850 |', lines)
        self.assertIn('| `basm` on `runtime.basm` | 123,456,789 | 12.3 |', lines)
        self.assertTrue(text.endswith('\n'))


class DifferenceTests(unittest.TestCase):
    def test_share_is_session_minus_boot(self):
        self.assertEqual(900, baseline.share(result(instructions=1000), result(instructions=100)))

    def test_seconds_share_is_session_minus_boot(self):
        self.assertAlmostEqual(8.5, basm_passes.seconds_share(result(seconds=10.0), result(seconds=1.5)))


class FailureTests(unittest.TestCase):
    def test_limit_stop_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('basm', result(end=baseline.END_LIMIT), end=baseline.END_HALT)

    def test_missing_output_file_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('basm', result(names=['RUNTIME.BAS']), files=('RUNTIME.BAI',))

    def test_error_in_output_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('basm', result(output=b'A>error'))

    def test_missing_program_fails(self):
        with self.assertRaises(baseline.BaselineError):
            basm_passes.program_size('/nonexistent/basm.prg')


class MainTests(unittest.TestCase):
    def test_unfinished_session_exits_1_without_table(self):
        import io
        from unittest import mock
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(basm_passes, 'program_size', side_effect=baseline.BaselineError('x')), \
                mock.patch.object(sys, 'stdout', out), mock.patch.object(sys, 'stderr', err):
            code = basm_passes.main(['--root', '/nonexistent'])
        self.assertEqual(1, code)
        self.assertEqual('', out.getvalue())
        self.assertIn('basm_passes: x', err.getvalue())


if __name__ == '__main__':
    unittest.main()
