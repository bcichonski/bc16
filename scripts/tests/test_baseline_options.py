"""Tests of the --root, --workload and --repeat options of scripts/measurements/baseline.py (#303 T2).
No build, emulator session, browser or network: the workloads are replaced.
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SCRIPTS, 'measurements'))
sys.path.insert(0, os.path.join(os.path.dirname(SCRIPTS), 'src'))
import baseline  # noqa: E402

BOOT = 'Boot to `A>`'
LINK = '`BDOS.SYS` link with BLINK'
TOTAL = '`texted.b` compile, total'


class OptionTests(unittest.TestCase):
    def test_defaults_are_all_workloads_of_this_tree_once(self):
        args = baseline.parse_args([])
        self.assertEqual(['boot', 'compile', 'link'], args.workload)
        self.assertIsNone(args.root)
        self.assertIsNone(args.repeat)

    def test_workloads_are_selected_in_the_fixed_order_without_duplicates(self):
        args = baseline.parse_args(['--workload', 'link', '--workload', 'boot', '--workload', 'link'])
        self.assertEqual(['boot', 'link'], args.workload)

    def test_root_and_repeat(self):
        args = baseline.parse_args(['--root', 'some/tree', '--repeat', '3'])
        self.assertEqual(('some/tree', 3), (args.root, args.repeat))

    def test_unknown_workload_and_zero_repeats_are_usage_errors(self):
        for argv in (['--workload', 'sort'], ['--repeat', '0'], ['--repeat', 'x']):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    baseline.parse_args(argv)
                self.assertEqual(2, caught.exception.code)

    def test_root_is_read_before_the_full_parse(self):
        self.assertEqual('a', baseline.root_argument(['--repeat', '2', '--root', 'a']))
        self.assertEqual('b', baseline.root_argument(['--root=b', '--workload', 'link']))
        self.assertIsNone(baseline.root_argument(['--workload', 'link']))


class RepeatTableTests(unittest.TestCase):
    def test_every_value_and_the_medians(self):
        runs = [[(LINK, 800, seconds, 1000, load)] for seconds, load in ((4.0, '1.00'), (1.0, '2.00'), (2.0, '3.00'))]
        text = baseline.format_repeats(runs, 'bc64+', '2026-12-28', 'abc', '3.14.0')
        self.assertIn('3 run(s).', text)
        self.assertIn('| %s | 800 | 1,000 | 4.00 / 1.00 / 2.00 | 2.00 | 250 / 1,000 / 500 | 500 '
                      '| 1.00 / 2.00 / 3.00 |' % LINK, text)

    def test_median_of_an_even_count_is_the_middle_mean(self):
        runs = [[(BOOT, 100, seconds, 100, 'n/a')] for seconds in (1.0, 2.0)]
        text = baseline.format_repeats(runs, 'bc64+', '2026-12-28', 'abc', '3.14.0')
        self.assertIn('| 1.00 / 2.00 | 1.50 | 100 / 50 | 75 |', text)

    def test_different_instruction_counts_fail(self):
        runs = [[(BOOT, 100, 1.0, 100, 'n/a')], [(BOOT, 101, 1.0, 101, 'n/a')]]
        with self.assertRaises(baseline.BaselineError):
            baseline.format_repeats(runs, 'bc64+', '2026-12-28', 'abc', '3.14.0')


class MainTests(unittest.TestCase):
    """main() with the three workloads replaced; the table they feed is the real one."""

    def setUp(self):
        self.called = []

        def boot(m):
            self.called.append('boot')
            return baseline.SessionResult(100, 0.5, baseline.END_INPUT, b'A>')

        def texted(m, outputs=None, executed=None):
            self.called.append('compile')
            executed[TOTAL] = 900
            return [(TOTAL, 700, 3.0)]

        def link(m, executed=None):
            self.called.append('link')
            executed[LINK] = 600
            return [(LINK, 400, 2.0)]

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for patcher in (mock.patch.object(baseline, 'Measure'), mock.patch.object(baseline, 'check_tree'),
                        mock.patch.object(baseline, 'boot_workload', boot),
                        mock.patch.object(baseline, 'texted_workload', texted),
                        mock.patch.object(baseline, 'link_workload', link),
                        mock.patch.object(baseline, 'load_average', lambda: '0.50'),
                        mock.patch.object(baseline, 'SRC', baseline.SRC),
                        mock.patch.object(baseline, 'CODE_SIZE_CSV', os.path.join(self.temp.name, 'none.csv'))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = baseline.main(list(argv) + ['--commit', 'abc'])
        return code, out.getvalue(), err.getvalue()

    def test_without_new_options_the_table_keeps_its_form(self):
        code, out, _ = self.run_main()
        self.assertEqual(0, code)
        self.assertEqual(['boot', 'compile', 'link'], self.called)
        self.assertIn('| Workload | Guest instructions | Native seconds |\n| :--- | ---: | ---: |\n'
                      '| %s | 100 | 0.5 |\n| %s | 700 | 3.0 |\n| %s | 400 | 2.0 |\n' % (BOOT, TOTAL, LINK), out)
        self.assertNotIn('Median', out)
        self.assertNotIn('Load', out)

    def test_only_the_selected_workload_runs(self):
        code, out, _ = self.run_main('--workload', 'link')
        self.assertEqual(0, code)
        self.assertEqual(['link'], self.called)
        self.assertIn('| %s | 400 | 2.0 |' % LINK, out)
        self.assertNotIn(BOOT, out)

    def test_repeats_interleave_the_workloads_and_use_executed_instructions(self):
        code, out, _ = self.run_main('--workload', 'boot', '--workload', 'link', '--repeat', '2')
        self.assertEqual(0, code)
        self.assertEqual(['boot', 'link', 'boot', 'link'], self.called)
        self.assertIn('| %s | 100 | 100 | 0.50 / 0.50 | 0.50 | 200 / 200 | 200 | 0.50 / 0.50 |' % BOOT, out)
        self.assertIn('| %s | 400 | 600 | 2.00 / 2.00 | 2.00 | 300 / 300 | 300 | 0.50 / 0.50 |' % LINK, out)

    def test_one_repeat_still_gives_the_repeat_form(self):
        code, out, _ = self.run_main('--workload', 'link', '--repeat', '1')
        self.assertEqual(0, code)
        self.assertIn('Median instructions/s', out)

    def test_root_selects_the_tree(self):
        os.makedirs(os.path.join(self.temp.name, 'src'))
        open(os.path.join(self.temp.name, 'src', 'bc64.py'), 'w').close()
        code, _, _ = self.run_main('--root', self.temp.name, '--workload', 'link')
        self.assertEqual(0, code)
        self.assertEqual(os.path.join(os.path.abspath(self.temp.name), 'src'), baseline.SRC)
        baseline.check_tree.assert_called_once_with(baseline.SRC)

    def test_root_without_a_tree_fails(self):
        code, out, err = self.run_main('--root', self.temp.name)
        self.assertEqual((1, ''), (code, out))
        self.assertIn('not a tree', err)
        self.assertEqual([], self.called)

    def test_unfinished_workload_prints_no_table(self):
        with mock.patch.object(baseline, 'link_workload', side_effect=baseline.BaselineError('link: stopped')):
            code, out, err = self.run_main()
        self.assertEqual((1, ''), (code, out))
        self.assertIn('link: stopped', err)


class ExecutedInstructionTests(unittest.TestCase):
    """The compile rows report the instructions their sessions executed beside the net count."""

    def test_compile_rows_and_total(self):
        counts = iter((100, 1100, 2100, 3100))     # boot-and-exit, then the three passes
        m = mock.MagicMock()
        m.lib.HEADERS = ()
        m.ftool_text.encode_text.return_value = (b'', None)
        m.run.side_effect = lambda *args: baseline.SessionResult(
            next(counts), 1.0, baseline.END_HALT, b'A>ok', ['TEXTED.TOK', 'TEXTED.IR', 'TEXTED.O'])
        executed = {}
        rows = baseline.texted_workload(m, executed=executed)
        self.assertEqual([1000, 2000, 3000, 6000], [row[1] for row in rows])
        self.assertEqual([1100, 2100, 3100, 6300], [executed[row[0]] for row in rows])


class LoadAverageTests(unittest.TestCase):
    def test_the_stub_of_pyodide_is_not_reported(self):
        with mock.patch.object(baseline.sys, 'platform', 'emscripten'):
            self.assertEqual('n/a', baseline.load_average())


class TreeCheckTests(unittest.TestCase):
    def test_emulator_of_another_tree_is_rejected(self):
        import bc64
        baseline.check_tree(os.path.dirname(os.path.dirname(bc64.__file__)))
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(baseline.BaselineError):
            baseline.check_tree(tmp)


if __name__ == '__main__':
    unittest.main()
