"""Tests of measurements/pre_lookup.py (#249). No build or emulator session."""
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS / 'measurements'))
sys.path.insert(0, str(SCRIPTS.parent / 'src'))
import baseline  # noqa: E402
import pre_lookup  # noqa: E402


class MapTests(unittest.TestCase):
    def test_exact_label_address(self):
        symbols = '; org 0x6000 end 0xad2e\n0x9600 label F_pre_lookup_loop\n0x9617 label F_pre_lookup\n'
        self.assertEqual(0x9617, pre_lookup.address(symbols, 'F_pre_lookup'))

    def test_missing_symbol_fails(self):
        with self.assertRaisesRegex(baseline.BaselineError, 'F_pre_lookup'):
            pre_lookup.address('0x9600 label F_pre_lookup_loop', 'F_pre_lookup')


class CounterTests(unittest.TestCase):
    def test_counts_entry_through_return_including_callees_on_two_calls(self):
        counter = pre_lookup.LookupCounter(main=100, lookup=200)
        trace = [(200, 80), (100, 90), (110, 90),  # boot alias, main, caller
                 (200, 87), (201, 87), (300, 84), (301, 84), (202, 87),  # includes nested call
                 (113, 90), (114, 88),
                 (200, 85), (201, 85), (117, 88)]
        for pc, sp in trace:
            counter.step(pc, sp)
        counter.check()
        self.assertEqual((2, 7), (counter.calls, counter.instructions))

    def test_missing_and_unfinished_calls_fail(self):
        counter = pre_lookup.LookupCounter(100, 200)
        counter.step(100, 90)
        with self.assertRaises(baseline.BaselineError):
            counter.check()
        counter.step(200, 87)
        with self.assertRaises(baseline.BaselineError):
            counter.check()


class DiscTests(unittest.TestCase):
    def test_basm_uses_header_on_a_and_raw_source_on_copy_of_utils(self):
        runner = mock.Mock()
        runner.h.SRC = 'src'
        runner.h.UTILS_DISK = 'utils.bdd'
        runner.fresh.return_value = 'copy.bdd'
        runner.lib.read_source.return_value = b'#include bdosh.h\r\n'
        with mock.patch.object(pre_lookup.shutil, 'copyfile') as copy:
            a, b, stem, output = pre_lookup.discs(runner, 'bdosha')
        self.assertEqual(Path('src/basm.bdd'), Path(a))
        self.assertEqual(('copy.bdd', 'bdosha', 'BDOSHA.BAI'), (b, stem, output))
        copy.assert_called_once_with('utils.bdd', b)
        runner.lib.read_source.assert_called_once_with('bdosha.basm')
        runner.h.disc_put.assert_called_once_with(b, 'BDOSHA.BAS', b'#include bdosh.h\r\n')


class ReportTests(unittest.TestCase):
    def test_sizes_and_lookup_share_of_net(self):
        report = pre_lookup.format_report({'bcc': 19758, 'basm': 26053},
                                          [('ls', 20000, 2500, 1234, 1.25, '0.60')])
        self.assertIn('`BCC.PRG` 19,758', report)
        self.assertIn('`BASM.PRG` 26,053', report)
        self.assertIn('| `bcc` `ls` | 20,000 | 2,500 | 12.50% | 1,234 | 1.25 | 0.60 |', report.splitlines())


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.runner = mock.Mock()
        self.boot = baseline.SessionResult(100, 1, 'halt', b'A>')
        self.plain = baseline.SessionResult(900, 6, 'halt', b'A>ok', ['LS.TOK'])
        self.counter = pre_lookup.LookupCounter(100, 200)

    def run_ls(self):
        with mock.patch.object(pre_lookup, 'discs', return_value=('a', 'b', 'ls', 'LS.TOK')), \
                mock.patch.object(pre_lookup, 'load_average', return_value='1.20'):
            return pre_lookup.measure(self.runner, 'ls', self.counter)

    def test_net_uses_plain_session_only(self):
        self.runner.run.side_effect = [self.boot, self.plain, baseline.SessionResult(900, 10, 'halt', b'A>ok', ['LS.TOK'])]
        for pc, sp in [(100, 90), (200, 87), (201, 87), (110, 90)]:
            self.counter.step(pc, sp)
        self.assertEqual(('ls', 800, 2, 1, 5, '1.20'), self.run_ls())
        self.assertEqual(self.runner.run.call_args_list[1], self.runner.run.call_args_list[2])

    def test_limit_error_and_missing_output_fail_in_plain_and_stepped_sessions(self):
        for failure, message in [(baseline.SessionResult(900, 6, 'limit', b'A>ok', ['LS.TOK']), 'limit'),
                                 (baseline.SessionResult(900, 6, 'halt', b'A>ok error', ['LS.TOK']), 'error'),
                                 (baseline.SessionResult(900, 6, 'halt', b'A>ok', ['LS.B']), 'LS.TOK')]:
            for sessions in ([self.boot, failure], [self.boot, self.plain, failure]):
                with self.subTest(message=message, session=len(sessions)):
                    self.runner.run.side_effect = sessions
                    with self.assertRaisesRegex(baseline.BaselineError, message):
                        self.run_ls()

    def test_missing_symbol_on_second_selection_exits_one_without_partial_table(self):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as root:
            asm = Path(root) / 'src' / 'build' / 'asm'
            asm.mkdir(parents=True)
            for tool in ('bcc', 'basm'):
                (asm / (tool + '.prg')).touch()
            (asm / 'bcc.map').write_text('0x6028 label F_main\n0x9617 label F_pre_lookup\n')
            (asm / 'basm.map').write_text('0x6028 label F_main\n')
            with mock.patch.object(baseline, 'Measure'), mock.patch.object(pre_lookup, 'measure') as measure, \
                    mock.patch.object(sys, 'stdout', out), mock.patch.object(sys, 'stderr', err):
                code = pre_lookup.main(['--root', root, '--workload', 'ls', '--workload', 'bdioa'])
        self.assertEqual('ls', measure.call_args.args[1])
        self.assertEqual(1, code)
        self.assertEqual('', out.getvalue())
        self.assertIn('F_pre_lookup', err.getvalue())



class TypedKeysTests(unittest.TestCase):
    def test_bcc_workloads_type_the_single_pass_switch(self):
        self.assertEqual(b'bcc b:hello -s\nexit\n', pre_lookup.typed_keys('helloworld', 'hello'))
        self.assertEqual(b'bcc b:ls -s\nexit\n', pre_lookup.typed_keys('ls', 'ls'))
        self.assertEqual(b'bcc b:texted -s\nexit\n', pre_lookup.typed_keys('texted', 'texted'))

    def test_basm_workloads_type_no_switch(self):
        self.assertEqual(b'basm b:bdioa\nexit\n', pre_lookup.typed_keys('bdioa', 'bdioa'))
        self.assertEqual(b'basm b:bdosha\nexit\n', pre_lookup.typed_keys('bdosha', 'bdosha'))

    def test_measured_command_session_gets_the_switch(self):
        runner = mock.Mock()
        runner.run.side_effect = [baseline.SessionResult(100, 1, 'halt', b'A>'),
                                  baseline.SessionResult(900, 6, 'halt', b'A>ok', ['LS.TOK']),
                                  baseline.SessionResult(900, 6, 'halt', b'A>ok', ['LS.TOK'])]
        counter = pre_lookup.LookupCounter(100, 200)
        for pc, sp in [(100, 90), (200, 87), (110, 90)]:
            counter.step(pc, sp)
        with mock.patch.object(pre_lookup, 'discs', return_value=('a', 'b', 'ls', 'LS.TOK')):
            pre_lookup.measure(runner, 'ls', counter)
        self.assertEqual(b'bcc b:ls -s\nexit\n', runner.run.call_args_list[1].args[2])


if __name__ == '__main__':
    unittest.main()
