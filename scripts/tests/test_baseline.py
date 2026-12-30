"""Tests of scripts/measurements/baseline.py (#299 T6): the parts that need no build and no emulator session.
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""
import os
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SCRIPTS, 'measurements'))
sys.path.insert(0, os.path.join(os.path.dirname(SCRIPTS), 'src'))
import baseline  # noqa: E402


def result(instructions=1000, end=baseline.END_HALT, output=b'A>ok', names=(), seconds=1.5):
    return baseline.SessionResult(instructions, seconds, end, output, names)


class ArgumentTests(unittest.TestCase):
    def test_default_machine_is_bc64_plus(self):
        self.assertEqual('bc64+', baseline.parse_args([]).machine)

    def test_machine_and_commit(self):
        args = baseline.parse_args(['--machine', 'bc64+', '--commit', 'abc'])
        self.assertEqual(('bc64+', 'abc'), (args.machine, args.commit))

    def test_unknown_machine_is_a_usage_error(self):
        with self.assertRaises(SystemExit) as caught:
            baseline.parse_args(['--machine', 'bc128'])
        self.assertEqual(2, caught.exception.code)


class ShareTests(unittest.TestCase):
    def test_share_is_session_minus_boot(self):
        self.assertEqual(750, baseline.share(result(instructions=1000), result(instructions=250)))


class CompletionTests(unittest.TestCase):
    def test_finished_session_passes(self):
        baseline.check_session('s', result(names=['TEXTED.TOK']), markers=(b'A>',), files=('TEXTED.TOK',), ok_count=1)

    def test_limit_stop_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(end=baseline.END_LIMIT))

    def test_error_in_output_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(output=b'A>error ok'))

    def test_missing_prompt_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(output=b'ok'), markers=(b'A>',))

    def test_missing_ok_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(output=b'A>'), ok_count=1)

    def test_wrong_end_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(end=baseline.END_HALT), end=baseline.END_INPUT)
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(end=baseline.END_INPUT), end=baseline.END_HALT)

    def test_expected_end_passes(self):
        baseline.check_session('s', result(end=baseline.END_INPUT), end=baseline.END_INPUT)
        baseline.check_session('s', result(end=baseline.END_HALT), end=baseline.END_HALT)

    def test_missing_output_file_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_session('s', result(names=['OTHER.O']), files=('TEXTED.O',))


class LinkImageTests(unittest.TestCase):
    def test_exact_image_passes(self):
        baseline.check_link_image(2, b'x' * 200, b'x' * 129, 128)

    def test_prefix_with_extra_sectors_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_link_image(3, b'x' * 384, b'x' * 129, 128)

    def test_other_prefix_fails(self):
        with self.assertRaises(baseline.BaselineError):
            baseline.check_link_image(2, b'y' * 256, b'x' * 129, 128)


class TableTests(unittest.TestCase):
    def test_table_rows_and_header(self):
        text = baseline.format_table([('Boot', 1234567, 2.2)], 'bc64', '2026-12-21', 'abc', '3.14.0')
        self.assertIn('Profile `bc64`, 2026-12-21, commit abc, Python 3.14.0.', text)
        self.assertIn('| Boot | 1,234,567 | 2.2 |', text)
        self.assertIn('| Workload | Guest instructions | Native seconds |', text)


class SizeTests(unittest.TestCase):
    def test_latest_row_wins_and_missing_is_not_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'code_size.csv')
            with open(path, 'w', newline='') as handle:
                handle.write('date,program,start,bytes,basm_sha\n'
                             '2026-01-01,prg/a,0x6000,100,x\n'
                             '2026-02-01,prg/a,0x6000,120,y\n'
                             '2026-01-01,prg/b,0x6000,7,z\n')
            sizes = baseline.latest_sizes(path, ('prg/a', 'prg/c'))
        self.assertEqual({'prg/a': ('2026-02-01', 120)}, sizes)
        text = baseline.format_sizes(sizes, ('prg/a', 'prg/c'))
        self.assertIn('| `prg/a` | 2026-02-01 | linked image | 120 |', text)
        self.assertIn('| `prg/c` | not recorded | - | not recorded |', text)

    def test_kind_flat_for_compiler_rows(self):
        self.assertEqual('flat build', baseline.size_kind('bcc64/bcc'))
        self.assertEqual('linked image', baseline.size_kind('prg/basm'))



class PassKeysTests(unittest.TestCase):
    def test_each_compiler_pass_is_typed_with_the_single_pass_switch(self):
        self.assertEqual(b'bcc b:texted -s\nexit\n', baseline.pass_keys('bcc'))
        self.assertEqual(b'bcc2 b:texted -s\nexit\n', baseline.pass_keys('bcc2'))
        self.assertEqual(b'bcc3 b:texted -s\nexit\n', baseline.pass_keys('bcc3'))


if __name__ == '__main__':
    unittest.main()
