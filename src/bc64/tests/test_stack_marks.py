"""Small ROMs for the opt-in stack observer, independent of the built discs."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from zlib import crc32

from bc64.bc64_env import Environment
from bc64.bc64_machine import Bc64, STACK_TOP
from bc64.bc64_marks import StackMarks
from bc64.tests.test_bc64_cli import BC64_PY, load_bc64_module


KIL = b'\xf0'
PUSH = b'\x81'  # psh a
POP = b'\x91'
RET = b'\xb0'
RUN = b'\x18\x40\x14\x00\xa0\x80'  # mov csci, 0x4000; cal csci
METACALL = b'\xa8\x00\x08'
BDOS_CALL = b'\x1b\x37' + METACALL


def head(value):
    # mov csci, value; mov xsxi, csci
    return bytes([0x18, value >> 8, 0x14, value & 0xff, 0xe6, 0x08])


def machine(shell, program=b'', service=b'', profile='bc64+'):
    computer = Bc64(Environment(False), False, no_floppy=True, machine=profile)
    for start, code in ((8, service), (0x0280, shell), (0x4000, program)):
        computer.mem.mem[start:start + len(code)] = code
    computer.cpu.pc.set(0x0280)
    return computer


def measure(computer):
    marks = StackMarks(computer.cpu)
    if not computer.run(200):
        raise AssertionError('test ROM did not halt')
    return marks.finish()


class StackMarksTests(unittest.TestCase):
    def test_push_call_and_relative_call_in_both_loops(self):
        # psh ci; cal 0x0285; kil; clr +2; ret; psh a; pop a; ret
        code = bytes.fromhex('84 a8 02 85 f0 a9 00 02 b0 81 91 b0')
        plain = machine(code)
        self.assertTrue(plain.run(200))
        for traced in (False, True):
            with self.subTest(traced=traced):
                computer = machine(code)
                if traced:
                    computer.cpu.run_next_opcode = mock.Mock(wraps=computer.cpu.run_next_opcode)
                record = measure(computer)
                self.assertEqual(record['min_sssi'], STACK_TOP - 10)
                self.assertEqual(computer.instructions_executed, plain.instructions_executed)
                self.assertEqual(computer.cpu.cells, plain.cpu.cells)
                self.assertEqual(computer.mem.mem, plain.mem.mem)
                if traced:
                    self.assertEqual(computer.cpu.run_next_opcode.call_count, plain.instructions_executed)

    def test_stopped_push_does_not_set_a_minimum(self):
        # Set SS:SI to zero directly, so the first push stops.
        with contextlib.redirect_stderr(io.StringIO()) as err:
            record = measure(machine(bytes.fromhex('1d 00 1c 00') + PUSH))
        self.assertIn('PSH', err.getvalue())
        self.assertEqual(record['min_sssi'], STACK_TOP)

    def test_first_heads_identify_images_and_later_heads_measure_bdos(self):
        shell = head(0x02a0) + head(0x02b0) + RUN + KIL
        program = head(0x4020) + head(0x4100) + PUSH + BDOS_CALL + POP + RET
        service = head(0x3ed1) + PUSH * 2 + POP * 2 + RET
        record = measure(machine(shell, program, service))
        bdos = record['bdos']
        self.assertEqual(bdos['image'], dict(end=0x02a0, crc32=crc32(shell.ljust(32, b'\0'))))
        self.assertEqual(bdos['max_head'], 0x3ed1)
        self.assertEqual(bdos['entry_sssi'], STACK_TOP)
        self.assertEqual(bdos['min_sssi'], STACK_TOP)
        window, = record['programs']
        self.assertEqual(window['image'], dict(end=0x4020, crc32=crc32(program.ljust(32, b'\0'))))
        self.assertEqual(window['entry_sssi'], STACK_TOP - 3)
        self.assertEqual(window['min_sssi_without_bdos'], STACK_TOP - 5)
        self.assertEqual(window['min_sssi'], STACK_TOP - 12)
        self.assertEqual(record['min_sssi'], STACK_TOP - 12)
        self.assertEqual(record['calls'], dict(count=1, max_head=0x3ed1,
                         deepest=dict(entry_sssi=STACK_TOP - 8, min_sssi=STACK_TOP - 12)))

    def test_return_resumes_program_then_shell(self):
        shell = head(0x02a0) + RUN + PUSH * 6 + KIL
        program = BDOS_CALL + PUSH * 3 + POP * 3 + RET
        record = measure(machine(shell, program, RET))
        window, = record['programs']
        self.assertIsNone(window['image'])
        self.assertEqual(window['min_sssi_without_bdos'], STACK_TOP - 9)
        self.assertEqual(window['min_sssi'], STACK_TOP - 9)
        self.assertEqual(record['bdos']['min_sssi'], STACK_TOP - 12)

    def test_fatal_escape_closes_both_windows(self):
        shell = head(0x02a0) + RUN + PUSH * 7 + KIL
        # Restore the program entry SS:SI and return directly to the shell.
        service = PUSH + bytes.fromhex('1d ff 1c fb') + RET
        record = measure(machine(shell, BDOS_CALL + KIL, service))
        self.assertEqual(record['programs'][0]['min_sssi'], STACK_TOP - 8)
        self.assertEqual(record['calls']['deepest']['min_sssi'], STACK_TOP - 8)
        self.assertEqual(record['bdos']['min_sssi'], STACK_TOP - 14)

    def test_halt_in_call_closes_open_windows_and_merges_calls(self):
        # First call goes deeper relative to entry. The second reaches a
        # lower absolute SS:SI because the program has pushed four bytes.
        program = BDOS_CALL + PUSH * 2 + BDOS_CALL
        computer = machine(head(0x02a0) + RUN, program, PUSH * 2 + POP * 2 + RET)
        marks = StackMarks(computer.cpu)
        self.assertFalse(computer.run(100, stop_at=0x4000 + len(BDOS_CALL)))
        computer.mem.mem[8:10] = PUSH + KIL
        self.assertTrue(computer.run(100))
        record = marks.finish()
        self.assertEqual(record['calls']['count'], 2)
        self.assertEqual(record['calls']['deepest'], dict(entry_sssi=STACK_TOP - 6, min_sssi=STACK_TOP - 10))
        self.assertEqual(record['programs'][0]['min_sssi'], STACK_TOP - 12)

    def test_a_call_relayed_by_the_common_area_counts_once(self):
        # The first pass goes on to the common area, which repeats the metacall as com_call does.
        computer = machine(head(0x02a0) + RUN + KIL, BDOS_CALL + RET, bytes.fromhex('a8 fe 40') + RET)
        computer.mem.mem[0xfe40:0xfe44] = METACALL + RET
        marks = StackMarks(computer.cpu)
        self.assertFalse(computer.run(100, stop_at=0xfe40))
        computer.mem.mem[8:11] = PUSH + POP + RET
        self.assertTrue(computer.run(100))
        record = marks.finish()
        self.assertEqual(record['calls']['count'], 1)
        window = record['calls']['deepest']
        self.assertEqual(window['entry_sssi'] - window['min_sssi'], 8)

    def test_first_head_is_sampled_before_the_image_changes(self):
        shell = head(0x02a0) + RUN
        program = head(0x4020) + KIL
        computer = machine(shell, program)
        marks = StackMarks(computer.cpu)
        self.assertFalse(computer.run(100, stop_at=0x4000))
        computer.mem.mem[0x0280] = 0
        computer.mem.mem[0x4010] = 1
        self.assertFalse(computer.run(3))
        computer.mem.mem[0x4010] = 2
        self.assertTrue(computer.run(10))
        record = marks.finish()
        self.assertEqual(record['bdos']['image']['crc32'], crc32(shell.ljust(32, b'\0')))
        expected = bytearray(program.ljust(32, b'\0'))
        expected[0x10] = 1
        self.assertEqual(record['programs'][0]['image']['crc32'], crc32(expected))

    def test_stopped_frame_move_on_bc8183_has_no_bdos_image(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            record = measure(machine(head(0x02a0) + KIL, profile='bc64'))
        self.assertTrue(err.getvalue())
        self.assertIsNone(record['bdos'])

    def test_other_metacall_is_program_work(self):
        program = b'\x1b\x36' + METACALL
        record = measure(machine(head(0x02a0) + RUN, program, PUSH + KIL))
        self.assertEqual(record['calls']['count'], 0)
        self.assertEqual(record['programs'][0]['min_sssi_without_bdos'], STACK_TOP - 8)

    def test_no_program_before_bdos(self):
        for profile in ('bc64', 'bc64+'):
            with self.subTest(profile=profile), contextlib.redirect_stderr(io.StringIO()):
                record = measure(machine(PUSH + RUN + KIL, head(0x4010) + RET, profile=profile))
                self.assertIsNone(record['bdos'])
                self.assertEqual(record['programs'], [])
                self.assertEqual(record['min_sssi'], STACK_TOP - 5)


class StackMarksCliTests(unittest.TestCase):
    def test_option_alone_keeps_console(self):
        cli = load_bc64_module()
        with mock.patch.object(cli, 'stdin_is_tty', return_value=True):
            self.assertFalse(cli.is_headless(cli.parse_args(['--stack-marks', 'marks.json'])))

    def test_unmarked_run_keeps_handlers_and_exception_writes_marks(self):
        cli = load_bc64_module()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'marks.json')
            for marked in (False, True):
                computer = machine(PUSH + KIL)
                original = computer.cpu.handlers.copy()

                def fail(limit):
                    if not marked:
                        self.assertEqual(computer.cpu.handlers, original)
                    self.assertFalse(Bc64.run(computer, 1))
                    raise RuntimeError('device failure')

                computer.run = fail
                args = ['bc64.py', '--no-floppy']
                if marked:
                    args.extend(['--stack-marks', str(path)])
                with mock.patch.object(cli, 'Bc64', return_value=computer):
                    with self.assertRaisesRegex(RuntimeError, 'device failure'):
                        cli.main(args)
                self.assertEqual(path.exists(), marked)
            self.assertEqual(json.loads(path.read_bytes())['min_sssi'], STACK_TOP - 2)

    def test_cli_halt_end_of_input_and_limit(self):
        print_x = bytes.fromhex('15 01 11 58 d8 51')
        for end, status in ((KIL, 0), (b'\xc0\x10', 0), (b'\x00' * 20, 3)):
            with self.subTest(end=end), tempfile.TemporaryDirectory() as tmp:
                rom = Path(tmp, 'rom')
                rom.write_bytes(PUSH + print_x + end)
                path = Path(tmp, 'marks.json')
                dump = Path(tmp, 'bc64.dmp')
                runs = []
                for options in ([], ['--stack-marks', str(path)]):
                    result = subprocess.run([sys.executable, BC64_PY, str(rom), '--max-instructions', '10', *options],
                                            cwd=tmp, input=b'', capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(result.stdout, b'X')
                    self.assertEqual(dump.exists(), end == KIL)
                    runs.append((result.stderr, dump.read_bytes() if dump.exists() else None))
                    dump.unlink(missing_ok=True)
                self.assertEqual(runs[0], runs[1])
                self.assertEqual(json.loads(path.read_bytes())['min_sssi'], STACK_TOP - 2)
