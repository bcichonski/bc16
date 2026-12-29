"""Web slices with an optional, per-call stop address."""
import unittest
from unittest import mock

import bc818x_isa as isa
from bc64.tests.test_web import LOOP, SHELL, at_loop, make


class WebRunToTests(unittest.TestCase):
    def test_stop_in_a_later_slice_including_exact_boundary(self):
        for size in (1, 2, 3, 5, 6, 7):
            with self.subTest(size=size):
                machine = make([0x00] * 12 + [isa.KIL_BYTE])
                for _ in range(11 // size):
                    self.assertEqual(machine.step(size, stop_at=12), ('running', b''))
                    self.assertEqual(machine.computer.instructions_executed, size)
                machine.env.write_char(ord('Z'))
                self.assertEqual(machine.step(size, stop_at=12), ('stopped', b'Z'))
                self.assertEqual(machine.computer.instructions_executed, 11 % size + 1)
                self.assertEqual(machine.computer.cpu.pc.get(), 12)
                self.assertEqual(machine.step(1), ('halted', b''))

    def test_a_slice_without_a_target_forgets_the_previous_one(self):
        machine = make([0x00, 0x00, isa.KIL_BYTE])
        self.assertEqual(machine.step(1, stop_at=2)[0], 'running')
        self.assertEqual(machine.step(10)[0], 'halted')

    def test_halt_beats_stop_and_limit_and_is_sticky(self):
        machine = make([isa.KIL_BYTE])
        self.assertEqual(machine.step(1, stop_at=0), ('halted', b''))
        self.assertEqual(machine.computer.instructions_executed, 1)
        with mock.patch.object(machine.computer, 'run', side_effect=AssertionError):
            self.assertEqual(machine.step(10, stop_at=1), ('halted', b''))

    def test_wait_at_target_rewinds_and_a_return_to_it_stops_before_reading(self):
        machine = at_loop(SHELL)
        cpu = machine.computer.cpu
        cpu.f.set_flag(isa.FLAG_ZERO, 0)
        machine.computer.mem.write_byte(LOOP + 2, isa.OP_JMR << 4 | isa.COND_NZ)
        machine.computer.mem.write_byte(LOOP + 3, 0x82)
        self.assertEqual(machine.step(10, stop_at=LOOP), ('wait', b''))
        self.assertEqual((cpu.pc.get(), cpu.nextbyte, cpu.executed), (LOOP, 0xc0, 0))
        self.assertEqual(machine.at_prompt(), 'shell')
        machine.type_keys(b'x')
        self.assertEqual(machine.step(10, stop_at=LOOP), ('stopped', b''))
        self.assertEqual((cpu.pc.get(), cpu.a.get(), cpu.executed), (LOOP, ord('x'), 2))
        self.assertIsNone(machine.at_prompt())
        self.assertEqual(machine.step(1)[0], 'wait')

    def test_wait_on_port_byte_does_not_count_the_in(self):
        machine = make([0x00, 0xc0, 0x10])
        self.assertEqual(machine.step(10, stop_at=2)[0], 'wait')
        self.assertEqual(machine.computer.instructions_executed, 1)
        self.assertEqual(machine.computer.cpu.pc.get(), 1)

    def test_invalid_target_or_run_failure_clears_old_wait(self):
        for address in (-1, 0x10000):
            machine = at_loop(SHELL)
            with self.assertRaises(ValueError):
                machine.step(1, stop_at=address)
            self.assertIsNone(machine.at_prompt())
        machine = at_loop(SHELL)
        with mock.patch.object(machine.computer, 'run', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                machine.step(1, stop_at=LOOP)
        self.assertIsNone(machine.at_prompt())
