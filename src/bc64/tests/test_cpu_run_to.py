"""Stop addresses in the fast, traced and replaced-step loops."""
import contextlib
import io
import unittest
from unittest import mock

import bc818x_isa as isa
from bc64 import bc818x_cpu
from bc64.tests.test_cpu_block import AT, BLOCK, pair, prepare
from bc64.tests.test_cpu_run_loops import KIL, NOP, collect_trace, counting, make_machine, op, state


class RunToTests(unittest.TestCase):
    def test_stop_before_target_even_on_last_step(self):
        code = [NOP, NOP, op(isa.OP_MOV_IMM, isa.REG_A), 42, KIL]
        reference = make_machine(code)
        reference.run(2)
        for limit in (2, 10, None):
            for mode in ('fast', 'traced', 'replaced'):
                with self.subTest(limit=limit, mode=mode):
                    computer = make_machine(code, debug=mode == 'traced')
                    trace = collect_trace(computer)
                    if mode == 'replaced':
                        seen = counting(computer)
                    with mock.patch.object(bc818x_cpu, 'UNLIMITED_CHUNK', 1):
                        self.assertFalse(computer.run(limit, stop_at=2))
                    self.assertEqual(state(computer), state(reference))
                    self.assertEqual(computer.cpu.executed, 2)
                    self.assertEqual(computer.instructions_executed, None if limit is None else 2)
                    if mode == 'replaced':
                        self.assertEqual(seen, [0, 1])
                    if mode == 'traced':
                        self.assertEqual(sum(line.startswith('PC: ') for line in trace), 3)
                        self.assertFalse(any('KILL at' in line for line in trace))
                    self.assertTrue(computer.run(2))
                    self.assertEqual(computer.cpu.a.get(), 42)

    def test_current_pc_requires_a_return_and_unreachable_target_uses_limit(self):
        for debug in (False, True):
            with self.subTest(debug=debug):
                computer = make_machine([NOP, op(isa.OP_JMR, isa.COND_NZ), 0x81], debug)
                collect_trace(computer)
                computer.cpu.f.set_flag(isa.FLAG_ZERO, 0)
                self.assertFalse(computer.run(9, stop_at=0))
                self.assertEqual((computer.instructions_executed, computer.cpu.pc.get()), (2, 0))
                self.assertFalse(computer.run(9, stop_at=0xffff))
                self.assertEqual((computer.instructions_executed, computer.cpu.pc.get()), (9, 1))

    def test_block_returns_to_its_address_only_while_bytes_remain(self):
        for name, code in BLOCK.items():
            for count in (0, 1, 3):
                for debug in (False, True):
                    with self.subTest(block=name, count=count, debug=debug):
                        computer = make_machine([], debug)
                        collect_trace(computer)
                        cpu = prepare(computer.cpu, code, esei=count, dsdi=0x8000, csci=0x9000)
                        for remaining in range(count - 1, 0, -1):
                            self.assertFalse(computer.run(10, stop_at=AT))
                            self.assertEqual((cpu.executed, cpu.pc.get(), pair(cpu, 'esei')), (1, AT, remaining))
                        # The last (or zero-count) step falls through to KIL.
                        self.assertTrue(computer.run(10, stop_at=AT))
                        self.assertEqual((cpu.executed, cpu.pc.get(), pair(cpu, 'esei')), (2, AT + 2, 0))

    def test_clean_stop_at_target_is_a_counted_halt(self):
        for debug in (False, True):
            computer = make_machine([op(isa.OP_MOV_IMM, isa.REG_ES), 1], debug, machine='bc64')
            collect_trace(computer)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertTrue(computer.run(1, stop_at=0))
            self.assertIn('CPU stopped', err.getvalue())
            self.assertEqual((computer.instructions_executed, computer.cpu.pc.get()), (1, 0))

    def test_fault_is_reported_and_not_counted(self):
        for debug in (False, True):
            computer = make_machine([NOP, KIL], debug)
            collect_trace(computer)
            computer.cpu.instructions[isa.OP_KIL] = mock.Mock(side_effect=RuntimeError('fault'))
            with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaisesRegex(RuntimeError, 'fault'):
                computer.run(10, stop_at=2)
            self.assertIn('exception at 0001', out.getvalue())
            self.assertEqual(computer.instructions_executed, 1)

    def test_invalid_address_does_not_execute(self):
        computer = make_machine([KIL])
        for address in (-1, 0x10000):
            with self.assertRaises(ValueError):
                computer.run(1, stop_at=address)
            self.assertEqual(computer.instructions_executed, 0)
            self.assertFalse(computer.cpu.kill)
