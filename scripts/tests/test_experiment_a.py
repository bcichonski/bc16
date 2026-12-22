"""Tests of scripts/measurements/experiment_a.py (#215 T7): the parts that need no build and no emulator session.
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""
import contextlib
import io
import os
import sys
import types
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SCRIPTS, 'measurements'))
sys.path.insert(0, os.path.join(os.path.dirname(SCRIPTS), 'src'))
import experiment_a as exp  # noqa: E402


def outputs(**changes):
    data = {'TEXTED.TOK': b'tok', 'TEXTED.IR': b'ir', 'TEXTED.O': b'obj'}
    data.update(changes)
    return data


class ArgumentTests(unittest.TestCase):
    def test_defaults(self):
        args = exp.parse_args([])
        self.assertEqual((None, 4), (args.commit, args.jobs))

    def test_commit_and_jobs(self):
        args = exp.parse_args(['--commit', 'abc', '--jobs', '1'])
        self.assertEqual(('abc', 1), (args.commit, args.jobs))

    def test_zero_jobs_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            exp.parse_args(['--jobs', '0'])
        self.assertEqual(2, caught.exception.code)


class DeltaTests(unittest.TestCase):
    def test_delta_and_percent(self):
        self.assertEqual((-25, -25.0), exp.delta(100, 75))

    def test_delta_of_zero_base_has_no_percent(self):
        self.assertEqual((5, None), exp.delta(0, 5))

    def test_format_delta(self):
        self.assertEqual('-1,000 (-10.00 %)', exp.format_delta(10000, 9000))
        self.assertEqual('+5', exp.format_delta(0, 5))


class CheckTests(unittest.TestCase):
    def test_equal_outputs_pass(self):
        exp.check_outputs(outputs(), outputs())

    def test_differing_output_fails(self):
        with self.assertRaises(exp.ExperimentError):
            exp.check_outputs(outputs(), outputs(**{'TEXTED.IR': b'other'}))

    def test_missing_output_fails(self):
        partial = outputs()
        del partial['TEXTED.O']
        with self.assertRaises(exp.ExperimentError):
            exp.check_outputs(outputs(), partial)

    def test_link_workload_image_check_rejects_differing_image(self):
        # run_job measures the link with baseline.link_workload; drive that workload on a fake machine
        baseline = exp.baseline
        self.assertEqual(1, len(baseline.link_workload(FakeMachine(b'abc', b'abc'))))
        with self.assertRaises(baseline.BaselineError):
            baseline.link_workload(FakeMachine(b'abd', b'abc'))


class FakeHarness:
    SECTOR_SIZE = 128
    ATTR_R = 1

    def __init__(self, image):
        self.image = image

    def read_bytes(self, path):
        return b'oracle' if path == 'oracle.prg' else b'obj'

    def read_file(self, disc, name):
        return types.SimpleNamespace(length=-(-len(self.image) // self.SECTOR_SIZE)), self.image


class FakeMachine:
    """A baseline.Measure stand-in: sessions are instant and finish well; the linked BDOS.PRG is `image`."""
    oracle = 'oracle.prg'
    bcc_disk = 'bcc.bdd'

    def __init__(self, image, oracle_bytes):
        self.h = FakeHarness(image)
        self.h.read_bytes = lambda path: oracle_bytes if path == self.oracle else b'obj'
        self.lib = None

    def with_files(self, files, attr):
        return 'b.bdd'

    def run(self, disc, b_path, keys, limit):
        baseline = exp.baseline
        return baseline.SessionResult(10, 0.0, baseline.END_HALT, b'A>blink: BDOS', ['BDOS.PRG'], 'b.bdd')


class FormatTests(unittest.TestCase):
    def test_workload_table(self):
        base = [('Boot', 1000, 1.0), ('Link', 2000, 2.0)]
        other = [('Boot', 900, 0.9), ('Link', 1000, 1.5)]
        text = exp.format_workloads(base, other, '2026-01-02', 'abc', '3.14')
        self.assertIn('commit abc', text)
        self.assertIn('| Boot | 1,000 | 900 | -100 (-10.00 %) | 1.0 | 0.9 |', text)
        self.assertIn('| Link | 2,000 | 1,000 | -1,000 (-50.00 %) | 2.0 | 1.5 |', text)

    def test_different_workloads_fail(self):
        with self.assertRaises(exp.ExperimentError):
            exp.format_workloads([('A', 1, 1.0)], [('B', 1, 1.0)], 'd', 'c', 'p')

    def test_size_table(self):
        text = exp.format_sizes([('BDOS.SYS', 2000, 1500)])
        self.assertIn('| `BDOS.SYS` | 2,000 | 1,500 | -500 (-25.00 %) |', text)


class ReferenceNoteTests(unittest.TestCase):
    def test_match_and_difference(self):
        label = 'Boot to `A>`'
        same = exp.reference_note([(label, exp.REFERENCE_299[label], 0.1)])
        self.assertIn('reproduces', same)
        differs = exp.reference_note([(label, exp.REFERENCE_299[label] + 1, 0.1)])
        self.assertIn('DIFFERS', differs)


class StaticCountTests(unittest.TestCase):
    def test_frame_forms_and_calls(self):
        text = '\n'.join([
            '; comment', 'mov a, 0x0c', 'cal :fhrll8', 'mov csci, #[xsxi-0x0c]', 'mov ci, #[xsxi+0x05]',
            'mov csci, #[xsxi+0x0140]', 'mov #[xsxi-0x02], csci', 'mov #[xsxi+0x0140], ci', 'cal :fhroll',
            'cal :fhrll8'])
        counts = exp.static_counts([text])
        self.assertEqual((2, 1, 1, 1), (counts['load_short'], counts['load_long'], counts['store_short'],
                                        counts['store_long']))
        self.assertEqual((2, 1), (counts['fhrll8'], counts['fhroll']))

    def test_constant_store_candidates(self):
        text = '\n'.join([
            'mov cs, 0x00', 'mov ci, 0x07', 'mov #[xsxi-0x02], csci',
            'mov ds, 0x00', 'mov di, 0x01', 'mov #[xsxi-0x04], csci',
            'mov cs, 0x00', 'mov ci, #[xsxi-0x06]', 'mov #[xsxi-0x08], csci'])
        counts = exp.static_counts([text])
        self.assertEqual((1, 1), (counts['ldc_store'], counts['ldcd_store']))

    def test_empty_text(self):
        self.assertTrue(all(value == 0 for value in exp.static_counts(['']).values()))

    def test_count_table_has_every_row(self):
        text = exp.format_counts(exp.static_counts(['mov csci, #[xsxi+0x01]']))
        self.assertIn('| frame loads, short form | 1 |', text)


if __name__ == '__main__':
    unittest.main()
