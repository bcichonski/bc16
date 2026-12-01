"""The emulator speed-up (#200, T4) keeps the CPU's behaviour: no debug work when debug is off, the same
trace when it is on, and the same flags semantics (including FlagsRegister.set() vs set_flag)."""
import random
import unittest
from unittest import mock
from bc64 import bc8183_cpu
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem

FR = bc8183_cpu.FlagsRegister
ALL_FLAGS = (FR.ZERO, FR.CARRY, FR.NEGATIVE, FR.OVERFLOW, FR.B4, FR.B5, FR.B6, FR.B7)

# MOV F, 0xa5 writes F through regs (FlagsRegister.set); the following set_flag calls rebuild F from the
# per-flag bits, so the trace shows the quirk too.
PROGRAM = [
    0x1b, 0xa5,  # MOV F, 0xa5
    0x11, 0x80,  # MOV A, 0x80
    0x14, 0x12,  # MOV CI, 0x12
    0x5c, 0x10,  # XOR A, A
    0x5d,        # INC A
    0x24, 0x10,  # MOV CI, A
    0xff         # KIL
]


def create_cpu(code, debug):
    environment = bc64_env.Environment(False)
    mem = bc64_mem.MemBus(environment, 0x0100)
    for i, b in enumerate(code):
        mem.write_byte(i, b)
    mem.write_byte(0xff, 0xff)  # ultimate KIL
    return bc8183_cpu.Bc8183(mem, None, debug)


def state(cpu):
    return (cpu.pc.get(), cpu.a.get(), cpu.f.get(), cpu.ci.get(), cpu.di.get(), cpu.cs.get(), cpu.ds.get(),
            cpu.ss.get(), cpu.si.get(), tuple(cpu.f.get_flag(flag) for flag in ALL_FLAGS),
            bytes(cpu.membus.read_byte(i) for i in range(cpu.membus.size)), cpu.kill)


def context_lines(cpu):
    """The five context lines (plus the empty one) as the base version formats them."""
    return ['\n',
            "PC: 0x{0:04x} next: 0x{1:02x}\n".format(cpu.pc.get(), cpu.nextbyte),
            "SS: 0x{0:02x} SI: 0x{1:02x}\n".format(cpu.ss.get(), cpu.si.get()),
            "A:  0x{0:02x} F:  0b{1:08b}\n".format(cpu.a.get(), cpu.f.get()),
            "CS: 0x{0:02x} CI: 0x{1:02x}\n".format(cpu.cs.get(), cpu.ci.get()),
            "DS: 0x{0:02x} DI: 0x{1:02x}\n".format(cpu.ds.get(), cpu.di.get())]


class OldFlagsModel:
    """The base version's FlagsRegister: F is a plain register, set_flag rebuilds it from the flag bits."""

    def __init__(self):
        self.bits = {flag: Register(0x1) for flag in ALL_FLAGS}
        self.bits[FR.ZERO].set(1)
        self.f = Register(0xff, self.flagsval())

    def flagsval(self):
        val = 0
        for pos, flag in enumerate(ALL_FLAGS):
            val |= self.bits[flag].get() << pos
        return val

    def set(self, val):
        self.f.set(val)

    def set_flag(self, flag, val):
        self.bits[flag].set(int(val))
        self.f.set(self.flagsval())

    def get(self):
        return self.f.get()

    def get_flag(self, flag):
        return bool(self.bits[flag].get())


class Register:
    """The base version's Register (wrap by adding max_value + 1 while negative, then mask)."""

    def __init__(self, max_value, val=0):
        self.max_value = max_value
        self.val = val

    def set(self, val):
        while val < 0:
            val += self.max_value + 1
        self.val = val & self.max_value

    def get(self):
        return self.val


class DebugOffTests(unittest.TestCase):
    def test_debug_off_run_does_no_context_formatting(self):
        cpu = create_cpu(PROGRAM, False)
        with mock.patch.object(bc8183_cpu.Bc8183, 'print_context', autospec=True) as print_context, \
                mock.patch.object(bc8183_cpu.Bc8183, 'filelog', autospec=True) as filelog:
            cpu.run()
        # run() itself prints the context once before the loop (base behaviour); never per instruction.
        self.assertLessEqual(print_context.call_count, 1)
        filelog.assert_not_called()
        self.assertEqual(cpu.mesglog, [])

    def test_debug_off_run_next_opcode_never_formats(self):
        cpu = create_cpu(PROGRAM, False)
        cpu.inc_pc(0)
        with mock.patch.object(bc8183_cpu.Bc8183, 'print_context', autospec=True) as print_context:
            while not cpu.kill:
                cpu.run_next_opcode()
        print_context.assert_not_called()

    def test_debug_off_and_on_end_in_the_same_state(self):
        off = create_cpu(PROGRAM, False)
        off.run()
        on = create_cpu(PROGRAM, True)
        with mock.patch.object(on, 'filelog'):
            on.run()
        self.assertEqual(state(off), state(on))
        self.assertEqual(off.a.get(), 0x01)
        self.assertEqual(off.ci.get(), 0x01)


class DebugOnTraceTests(unittest.TestCase):
    def expected_trace(self, code):
        """Steps a debug-off CPU and formats the context after each instruction like the base version."""
        cpu = create_cpu(code, False)
        cpu.inc_pc(0)
        lines = context_lines(cpu)
        while not cpu.kill:
            cpu.run_next_opcode()
            lines += context_lines(cpu)
        lines.append(f"====================== KILL at {cpu.pc.get():04x}\n")
        return lines

    def test_trace_lines_are_unchanged(self):
        cpu = create_cpu(PROGRAM, True)
        written = []
        with mock.patch.object(cpu, 'filelog', side_effect=written.extend):
            cpu.run()
        self.assertEqual(written, self.expected_trace(PROGRAM))

    def test_trace_is_flushed_after_every_instruction(self):
        cpu = create_cpu(PROGRAM, True)
        calls = []
        with mock.patch.object(cpu, 'filelog', side_effect=lambda messages: calls.append(list(messages))):
            cpu.run()
        # one flush for the start context, one per instruction (6 + KIL), and the final one with the KILL line
        self.assertEqual(len(calls), 1 + 7 + 1)
        self.assertTrue(all(len(c) == 6 for c in calls[:-1]))
        self.assertEqual(len(calls[-1]), 1)


class FlagsRegisterSemanticsTests(unittest.TestCase):
    def assert_same(self, model, register, where):
        self.assertEqual(model.get(), register.get(), where)
        for flag in ALL_FLAGS:
            self.assertEqual(model.get_flag(flag), register.get_flag(flag), (where, flag))

    def test_initial_value_has_zero_set(self):
        register = FR(0xff)
        self.assert_same(OldFlagsModel(), register, 'initial')
        self.assertEqual(register.get(), 0x01)

    def test_set_of_f_then_set_flag_rebuilds_f_from_the_flag_bits(self):
        model, register = OldFlagsModel(), FR(0xff)
        for target in (model, register):
            target.set(0xa5)
        self.assert_same(model, register, 'after set')
        self.assertEqual(register.get(), 0xa5)
        self.assertFalse(register.get_flag(FR.CARRY))  # set() does not touch the flag bits
        for target in (model, register):
            target.set_flag(FR.CARRY, 1)
        self.assert_same(model, register, 'after set_flag')
        self.assertEqual(register.get(), 0x03)  # ZERO (initial) + CARRY, the 0xa5 is gone

    def test_random_mixed_set_and_set_flag_sequences(self):
        rng = random.Random(200)
        values = (0, 1, True, False, 2, 3, -1, -2)
        for run in range(50):
            model, register = OldFlagsModel(), FR(0xff)
            for step in range(60):
                if rng.random() < 0.3:
                    val = rng.randint(-300, 600)
                    model.set(val)
                    register.set(val)
                else:
                    flag = rng.choice(ALL_FLAGS)
                    val = rng.choice(values)
                    model.set_flag(flag, val)
                    register.set_flag(flag, val)
                self.assert_same(model, register, (run, step))

    def test_write_to_f_through_regs_then_alu_flags(self):
        cpu = create_cpu([0x1b, 0xa5, 0xff], False)  # MOV F, 0xa5; KIL
        cpu.run()
        self.assertEqual(cpu.f.get(), 0xa5)
        cpu = create_cpu([0x1b, 0xa5, 0x11, 0x80, 0xff], False)  # MOV F, 0xa5; MOV A, 0x80; KIL
        cpu.run()
        # ZERO cleared and NEGATIVE set from the flag bits; the 0xa5 written to F is replaced
        self.assertEqual(cpu.f.get(), 0b0100)

    def test_flags_register_as_tape_state_register(self):
        tape = bc64_io.TapeRecorder(bc64_env.Environment(False))
        self.assertEqual(tape.read_byte(), bc64_io.TapeRecorder.READY)
        self.assertTrue(tape.state.get_flag(bc64_io.TapeRecorder.F_READY))
        self.assertFalse(tape.state.get_flag(bc64_io.TapeRecorder.F_DX))


if __name__ == '__main__':
    unittest.main()
