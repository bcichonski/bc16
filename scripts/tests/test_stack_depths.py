"""Small synthetic build and session records for the stack report."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zlib import crc32

from measurements import stack_depths as sd


def image(data, start):
    return dict(end=start + len(data), crc32=crc32(data))


def window(data, entry, low, without):
    return dict(image=image(data, sd.PROGRAM) if data else None, entry_sssi=sd.CPU_STACK_TOP - entry,
                min_sssi=sd.CPU_STACK_TOP - low, min_sssi_without_bdos=sd.CPU_STACK_TOP - without)


class StackDepthTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name)
        self.bdos = self.src / 'bdos'
        self.bdos.mkdir()
        (self.src / 'bc').mkdir()
        self.data = b'abcdefghij'
        (self.bdos / 'bdos.prg').write_bytes(self.data)
        (self.src / 'build/bdos128').mkdir(parents=True)
        (self.src / sd.SYSTEM).write_bytes(b'loader!' + self.data)
        (self.bdos / 'bdos.map').write_text(
            '; org 0x0280 end 0x028a\n0x0282 label main\n0x0284 label driver\n'
            '0x0287 label helper\n0x0289 label run\n0x028a label __end\n0x4000 label __heap\n')
        self.obj('BDOS', ['main'], ['BDIO'])
        self.obj('BDIO', ['driver'], ['BDOSA'])
        self.obj('BDOSA', ['run'], ['BDIO'])
        self.obj('RUNTIME', ['helper'])
        self.key = sd.image_key(self.data, sd.BDOS)

    def obj(self, name, symbols, needs=()):
        writer = sd.bof.BofWriter(name)
        for module in needs:
            writer.need(module)
        for symbol in symbols:
            writer.globl(symbol)
        writer.end()
        folder = self.src / 'bc' if name == 'RUNTIME' else self.bdos
        (folder / (name.lower() + '.o')).write_bytes(writer.getvalue())

    def test_split_follows_needs_and_charges_stub_to_shell(self):
        sizes = sd.split_size(self.src, len(self.data))
        self.assertEqual(sizes, dict(BDOS=4, BDIO=3, RUNTIME=2, BDOSA=1))
        table = sd.size_table(sizes, len(self.data) + 7)
        self.assertIn('| shell | 5 |', table)
        self.assertIn('| bdio | 3 |', table)
        self.assertIn('| libraries | 2 |', table)
        self.assertIn('| installer, common code, page 0 | 7 |', table)
        self.assertIn('| BDOS.SYS | 17 |', table)

    def test_missing_and_duplicate_owner(self):
        self.obj('RUNTIME', [])
        with self.assertRaisesRegex(ValueError, 'helper'):
            sd.split_size(self.src, len(self.data))
        self.obj('RUNTIME', ['helper', 'driver'])
        with self.assertRaisesRegex(ValueError, 'driver'):
            sd.split_size(self.src, len(self.data))

    def test_wrong_sum(self):
        with self.assertRaisesRegex(ValueError, 'sum'):
            sd.split_size(self.src, len(self.data) + 1)

    def manifests(self):
        roles = ('BOOT.BIN boot R role=boot at=0/0 max=1\n'
                 'DISC.CAT - SR role=catalog at=0/1 max=31\n'
                 'BDOS.SYS build/bdos128/bdos128.prg SR role=system at=2/0 max=160\n')
        for stem in ('disc', 'utils', 'bcc', 'basm', 'work'):
            entries = 'TOOL.PRG actual.prg RX\n' if stem in ('disc', 'bcc') else ''
            if stem == 'utils':
                entries += 'IDLE.PRG idle.prg RX\n'
            (self.src / (stem + '.bddmanifest')).write_text(roles + entries)
        (self.src / 'actual.prg').write_bytes(b'abc')
        (self.src / 'idle.prg').write_bytes(b'xyz')

    def session(self, scenario, programs, head=2, data=None):
        bdos = image(data or self.data, sd.BDOS)
        marks = dict(min_sssi=sd.CPU_STACK_TOP - 40,
                     bdos=dict(image=bdos, max_head=bdos['end'] + head, min_sssi=sd.CPU_STACK_TOP - 4),
                     calls=dict(deepest=dict(entry_sssi=100, min_sssi=93)), programs=programs)
        (self.src / (scenario + '-abc12345.json')).write_text(json.dumps(marks))

    def test_images_maxima_and_deepest_scenario(self):
        self.manifests()
        images, discs = sd.disc_programs(self.src)
        self.session('first', [window(b'abc', 10, 25, 16), window(b'bad', 4, 17, 7)], head=6)
        self.session('second', [window(b'abc', 5, 23, 14), window(None, 3, 9, 8)])
        self.session('foreign', [window(b'abc', 1, 39, 38)], head=20, data=b'0123456789')
        self.session('grown', [], data=self.data + b'x')
        used, left, maxima, depths = sd.aggregate(self.src, self.key, images)
        self.assertEqual((used, left), (2, 2))
        table = sd.stack_tables(maxima, depths, discs)
        self.assertIn('| TOOL.PRG | os, bcc | 2 | 25 | 18 | 9 | first |', table)
        self.assertIn('| IDLE.PRG | utils | 0 | not measured |', table)
        self.assertIn('| other programs |  | 2 | 17 | 13 | 5 | first |', table)
        self.assertIn('| bdos variable stack | 6 | first |', table)
        self.assertIn('| bdos CPU, shell | 4 |', table)
        self.assertIn('| bdos CPU, in a call | 7 |', table)
        self.assertIn('| Session CPU, total | 40 |', table)

    def test_size_only_reads_the_composed_system_file(self):
        out = io.StringIO()
        with patch.object(sd, 'SRC', self.src), patch.object(sd.run_tests, 'git_head', return_value='test'), \
                redirect_stdout(out):
            self.assertEqual(sd.main(['--size-only']), 0)
        self.assertIn('| BDOS.SYS | 17 |', out.getvalue())
        (self.src / sd.SYSTEM).write_bytes(b'stale')
        self.check_failure(['--size-only'], 'build again')

    def test_child_environment_and_selection(self):
        inherited = {'BC64_E2E_MACHINE': 'bc64', 'BC64_UPDATE_GOLDEN': '1', 'BC16_TEST_SLOTS': '3'}
        with patch.dict(os.environ, inherited), patch.object(sd.subprocess, 'run') as run, \
                patch.object(sd.run_tests.E2E_AREAS, 'SLOW', ('test_corpus_example', 'test_slow')):
            run.return_value.returncode = 0
            sd.run_sessions(self.src, 'quick', 3)
        commands = []
        jobs = 0
        for call in run.call_args_list:
            env = call.kwargs['env']
            self.assertNotIn('BC64_E2E_MACHINE', env)
            self.assertNotIn('BC64_UPDATE_GOLDEN', env)
            self.assertEqual(env['BC64_E2E_STACK_MARKS'], str(self.src.resolve()))
            self.assertEqual(env['BC16_TEST_SLOTS'], '3')
            command = call.args[0]
            self.assertEqual(command[1:5], ['run_tests.py', '--group', 'e2e', '--no-build'])
            jobs += int(command[command.index('--jobs') + 1])
            commands.append(command[-2:])
        self.assertEqual(jobs, 3)
        self.assertCountEqual(commands, [['--tier', 'quick'], ['--module', 'test_corpus_example']])

    def check_failure(self, args, message):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sd, 'SRC', self.src), patch.object(sd.run_tests, 'git_head', return_value='test'), \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(sd.main(args), 1)
        self.assertEqual(out.getvalue(), '')
        self.assertIn(message, err.getvalue())

    def test_failing_run(self):
        self.manifests()
        with patch.object(sd.subprocess, 'run') as run:
            run.return_value.returncode = 1
            run.return_value.stdout = 'runner failed'
            self.check_failure(['--tier', 'full'], 'runner failed')
            run.assert_called_once()

    def test_empty_and_unreadable_marks(self):
        self.manifests()
        self.check_failure(['--from', str(self.src)], 'no usable sessions')
        self.session('good', [])
        (self.src / 'bad.json').write_text('{')
        self.check_failure(['--from', str(self.src)], 'bad.json')
