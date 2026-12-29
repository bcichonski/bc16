"""The CPU registers are ints in one list, `Register` objects are views of them (#303).

Views and CPU must agree in both directions. A register or pair number that names nothing must keep the ending
it had when every register was an object: a plain list would read such a number silently.
"""
import contextlib
import io
import unittest

import bc818x_isa as isa
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem
from bc64.bc818x_cpu import Bc818x, FlagsRegister, Register

MEMSIZE = 0x400
CPUS = (isa.CPU_BC8183, isa.CPU_BC8186)
MISSING_REGISTERS = (0x0, 0xA, 0xE)
MISSING_PAIRS = (0x0, 0xA, 0xE, 0xF)
PAIR_CASES = [(cpu, number) for cpu in CPUS for number in MISSING_PAIRS]
FOREIGN = tuple(isa.BC8186_REGISTERS.items())
PORT = 0x5


def op(opcode, low=0):
    return opcode << 4 | low


class CountingDevice(bc64_io.IODevice):
    def __init__(self):
        self.io_port = PORT
        self.reads = 0
        self.written = []

    def read_byte(self):
        self.reads += 1
        return 0x5A

    def write_byte(self, byte):
        self.written.append(byte)


def make_cpu(code, cpu=isa.CPU_BC8186, at=0, stack_top=MEMSIZE - 0x10, size=MEMSIZE):
    mem = bc64_mem.MemBus(bc64_env.Environment(False), size)
    for offset, byte in enumerate(code):
        mem.write_byte((at + offset) & 0xffff, byte)
    iobus = bc64_io.IOBus()
    machine = Bc818x(mem, iobus, False, stack_top=stack_top, cpu=cpu)
    machine.device = CountingDevice()
    iobus.add_device(machine.device)
    machine.pc.set(at)
    machine.inc_pc(0)
    return machine


def step(cpu, count=1):
    """Run `count` instructions; returns (stdout, stderr, exception or None)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            for _ in range(count):
                cpu.run_next_opcode()
        except Exception as error:
            return out.getvalue(), err.getvalue(), error
    return out.getvalue(), err.getvalue(), None


def values(cpu):
    """Every register but the PC, by number."""
    return {number: reg.get() for number, reg in cpu.regs.items() if number != isa.REG_PC}


def flag_bits(cpu):
    return {flag: view.get() for flag, view in cpu.f.flags.items()}


def register_uses(number):
    """(name, code, PC offset at the lookup) of every operand position that can hold register `number`."""
    first, second = number, number << 4
    cs = isa.REG_CS << 4
    a = isa.REG_A
    uses = [
        ('mov r, imm', [op(isa.OP_MOV_IMM, first), 0x12], 1),
        ('mov r, a', [op(isa.OP_MOV_REG, first), a << 4], 1),
        ('mov a, r', [op(isa.OP_MOV_REG, a), second], 1),
        ('mov r, #csci', [op(isa.OP_MOV_REG_MEM, first), cs], 2),
        ('mov #csci, r', [op(isa.OP_MOV_MEM_REG, isa.REG_CS), second], 2),
        ('add a, r', [op(isa.OP_CLC, isa.CLC_REGISTER_FORM), second | isa.ALU_ADD], 1),
        ('xor a, r (short form)', [op(isa.OP_CLC, isa.CLC_REGISTER_FORM | isa.ALU_XOR), second], 1),
        ('jmr z, r', [op(isa.OP_JMR, isa.JMR_REGISTER | isa.COND_Z), second], 1),
        ('jmr nz, r', [op(isa.OP_JMR, isa.JMR_REGISTER | isa.COND_NZ), second], 1),
        ('psh r', [op(isa.OP_PSH, first)], 0),
        ('pop r', [op(isa.OP_POP, first)], 0),
        ('in r, port', [op(isa.OP_IN), second | PORT], 1),
        ('in r, (ci)', [op(isa.OP_IN, isa.IN_REGISTER), second | isa.REG_CI], 1),
        ('in a, (r)', [op(isa.OP_IN, isa.IN_REGISTER), a << 4 | first], 1),
        ('out (r), a', [op(isa.OP_OUT, isa.OUT_REGISTER), second | a], 1),
        ('out (ci), r', [op(isa.OP_OUT, isa.OUT_REGISTER), isa.REG_CI << 4 | first], 1),
    ]
    if number <= isa.OUT_PORT_MASK:
        uses.append(('out (r), imm', [op(isa.OP_OUT, first), 0x12], 1))
    return uses


class RegisterViewTests(unittest.TestCase):
    def test_a_write_through_a_view_is_seen_by_the_cpu(self):
        for name in CPUS:
            for number in isa.registers_of(name).values():
                if number == isa.REG_PC:
                    continue
                with self.subTest(cpu=name, number=number):
                    cpu = make_cpu([op(isa.OP_PSH, number)], name)
                    top = cpu.get_addr(isa.REG_SI)
                    if number not in (isa.REG_SS, isa.REG_SI):
                        cpu.regs[number].set(0x5A)
                    expected = cpu.regs[number].get()
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual(cpu.membus.read_byte(top), expected)

    def test_a_write_by_the_cpu_is_seen_through_the_view_and_nowhere_else(self):
        for name in CPUS:
            for number in isa.registers_of(name).values():
                if number in (isa.REG_PC, isa.REG_A):     # A also sets the flags
                    continue
                with self.subTest(cpu=name, number=number):
                    cpu = make_cpu([op(isa.OP_MOV_IMM, number), 0xA7], name)
                    expected = values(cpu) | {number: 0xA7}
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual(values(cpu), expected)

    def test_the_mapping_and_the_attribute_are_the_same_object(self):
        for name in CPUS:
            cpu = make_cpu([0], name)
            registers = isa.registers_of(name)
            self.assertEqual(set(cpu.regs), set(registers.values()))
            for register, number in registers.items():
                with self.subTest(cpu=name, register=register):
                    self.assertIs(cpu.regs[number], getattr(cpu, register))
            before = dict(cpu.regs)
            step(cpu)
            for number, view in before.items():
                self.assertIs(cpu.regs[number], view)

    def test_a_bc8183_has_no_attribute_for_a_bc8186_register(self):
        cpu = make_cpu([0], isa.CPU_BC8183)
        for register in isa.BC8186_REGISTERS:
            self.assertFalse(hasattr(cpu, register))

    def test_views_keep_their_width_and_wrap(self):
        for name in CPUS:
            cpu = make_cpu([0], name)
            for number, view in cpu.regs.items():
                top = 0xffff if number == isa.REG_PC else 0xff
                with self.subTest(cpu=name, number=number):
                    self.assertEqual(view.max_value, top)
                    view.set(top)
                    self.assertEqual((view.get(), view.val), (top, top))
                    view.inc(1)
                    self.assertEqual(view.get(), 0)
                    view.inc(-1)
                    self.assertEqual(view.get(), top)
                    view.set(top + 0x13)
                    self.assertEqual(view.get(), 0x12)

    def test_two_cpus_share_no_state(self):
        one, two = make_cpu([0]), make_cpu([0])
        one.a.set(0x77)
        one.f.set_flag(FlagsRegister.CARRY, 1)
        self.assertEqual(two.a.get(), 0)
        self.assertFalse(two.f.get_flag(FlagsRegister.CARRY))

    def test_a_flag_update_changes_the_f_of_the_cpu_only(self):
        cpu = make_cpu([op(isa.OP_MOV_REG, isa.REG_A), isa.REG_F << 4])
        expected = values(cpu)
        cpu.f.set_flag(FlagsRegister.CARRY, 1)
        cpu.f.set_flag(FlagsRegister.ZERO, 0)
        expected[isa.REG_F] = 0x02
        self.assertEqual(values(cpu), expected)
        step(cpu)
        self.assertEqual(cpu.a.get(), 0x02)

    def test_stand_alone_registers_own_their_value(self):
        one, two = Register(0xff, 0x12), Register(0xff)
        flags, other = FlagsRegister(0xff), FlagsRegister(0xff)
        one.inc(1)
        flags.set_flag(FlagsRegister.B7, 1)
        self.assertEqual((one.get(), two.get()), (0x13, 0))
        self.assertEqual((flags.get(), other.get()), (0x81, 0x01))
        self.assertEqual(Register(0xff, None).get(), 0)
        one.val = 0x44
        self.assertEqual(one.get(), 0x44)


class MissingRegisterTests(unittest.TestCase):
    def test_a_missing_register_number_raises_key_error_with_the_number(self):
        for name in CPUS:
            for number in MISSING_REGISTERS:
                for use, code, offset in register_uses(number):
                    with self.subTest(cpu=name, number=number, use=use):
                        cpu = make_cpu(code, name)
                        cpu.ci.set(PORT)
                        before, bits, memory = values(cpu), flag_bits(cpu), bytes(cpu.membus.mem)
                        out, err, error = step(cpu)
                        self.assertIs(type(error), KeyError)
                        self.assertEqual(error.args, (number,))
                        self.assertTrue(out.startswith('exception at %04x\n:::CPU stack:::\n' % offset), out)
                        self.assertEqual(err, '')
                        self.assertFalse(cpu.kill)
                        self.assertEqual(cpu.pc.get(), offset)
                        if use == 'pop r':      # the value is off the stack by then
                            before[isa.REG_SI] += 2
                        self.assertEqual((values(cpu), flag_bits(cpu)), (before, bits))
                        self.assertEqual(bytes(cpu.membus.mem), memory)
                        self.assertEqual((cpu.device.reads, cpu.device.written), (0, []))

    def test_a_foreign_register_stops_a_bc8183_and_changes_nothing(self):
        for register, number in FOREIGN:
            for use, code, _ in register_uses(number):
                with self.subTest(register=register, use=use):
                    cpu = make_cpu(code, isa.CPU_BC8183)
                    cpu.ci.set(PORT)
                    before, bits, memory = values(cpu), flag_bits(cpu), bytes(cpu.membus.mem)
                    out, err, error = step(cpu)
                    self.assertIsNone(error)
                    self.assertEqual(out, '')
                    self.assertIn(' at 0000 names the bc8186 register %s; bc8183 CPU stopped\n' % register, err)
                    self.assertTrue(cpu.kill)
                    self.assertEqual((cpu.pc.get(), cpu.nextbyte), (0, code[0]))
                    self.assertEqual((values(cpu), flag_bits(cpu)), (before, bits))
                    self.assertEqual(bytes(cpu.membus.mem), memory)
                    self.assertEqual((cpu.device.reads, cpu.device.written), (0, []))

    def test_the_same_uses_run_on_a_bc8186(self):
        for register, number in FOREIGN:
            for use, code, _ in register_uses(number):
                if use in ('in a, (r)', 'out (r), a', 'out (r), imm'):
                    port = PORT
                else:
                    port = 1
                with self.subTest(register=register, use=use):
                    cpu = make_cpu(code, isa.CPU_BC8186)
                    cpu.ci.set(PORT)
                    cpu.regs[number].set(port)
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertFalse(cpu.kill)

    def test_of_two_missing_registers_mov_names_the_target(self):
        cpu = make_cpu([op(isa.OP_MOV_REG, 0xA), 0xE0])
        self.assertEqual(step(cpu)[2].args, (0xA,))


class MissingPairTests(unittest.TestCase):
    def assert_type_error(self, cpu, pc):
        out, err, error = step(cpu)
        self.assertIs(type(error), TypeError)
        self.assertTrue(out.startswith('exception at %04x\n' % pc), out)
        self.assertEqual(err, '')
        self.assertFalse(cpu.kill)
        self.assertEqual(cpu.pc.get(), pc)

    def test_memory_moves_halt_like_kil(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                for code in ([op(isa.OP_MOV_REG_MEM, isa.REG_A), number << 4],
                             [op(isa.OP_MOV_MEM_REG, number), isa.REG_A << 4]):
                    cpu = make_cpu(code, name)
                    before, memory = values(cpu), bytes(cpu.membus.mem)
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertTrue(cpu.kill)
                    self.assertEqual(cpu.pc.get(), 2)
                    self.assertEqual((values(cpu), bytes(cpu.membus.mem)), (before, memory))

    def test_jmp(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                cpu = make_cpu([op(isa.OP_JMP, isa.COND_NZ), number], name)
                self.assertEqual(step(cpu), ('', '', None))
                self.assertEqual((cpu.pc.get(), cpu.kill), (2, False))
                self.assert_type_error(make_cpu([op(isa.OP_JMP, isa.COND_Z), number], name), 1)

    def test_cal_and_clr_have_pushed_their_frame(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                for mode in (0, isa.CAL_RELATIVE):
                    cpu = make_cpu([op(isa.OP_CAL, mode), number << 4], name)
                    top = cpu.get_addr(isa.REG_SI)
                    self.assert_type_error(cpu, 2)
                    self.assertEqual(cpu.get_addr(isa.REG_SI), top - 3)
                    self.assertEqual(bytes(cpu.membus.mem[top - 2:top + 1]), bytes([isa.STACKFRAME_CALL, 0, 2]))

    def test_jrx_taken_or_not(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                for condition in (isa.COND_Z, isa.COND_NZ):
                    code = [op(isa.OP_EXT, isa.EXT_JRX_REG), condition << 4 | number]
                    self.assert_type_error(make_cpu(code, name), 2)

    def alu16_codes(self, number):
        """(name, code) of the immediate and the one-pair forms, with a non-zero operand."""
        for name, alu in isa.ALU16_CODES.items():
            code = [op(isa.OP_CLC, isa.CLC_EXT), alu, number << 4]
            if name not in ('inc', 'dec', 'not'):
                code += [0x00, 0x03]
            yield name, code

    def test_alu16(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                for operation, code in self.alu16_codes(number):
                    with self.subTest(operation=operation):
                        cpu = make_cpu(code, name)
                        before, bits = values(cpu), flag_bits(cpu)
                        self.assert_type_error(cpu, len(code))
                        self.assertEqual((values(cpu), flag_bits(cpu)), (before, bits))

    def test_alu16_division_by_zero_only_sets_overflow(self):
        for name, number in PAIR_CASES:
            with self.subTest(cpu=name, number=number):
                for operation in ('div', 'mod'):
                    cpu = make_cpu([op(isa.OP_CLC, isa.CLC_EXT), isa.ALU16_CODES[operation], number << 4, 0, 0], name)
                    expected = values(cpu)
                    expected[isa.REG_F] |= 1 << FlagsRegister.OVERFLOW
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual((cpu.pc.get(), values(cpu)), (5, expected))

    def test_alu16_result_needs_the_first_register_of_a_bc8183_pair(self):
        # The pair is read by either number, but only csci, dsdi and af can be stored, by their first one.
        for name in CPUS:
            for number in (isa.REG_CI, isa.REG_DI, isa.REG_F, isa.REG_SI, isa.REG_SS):
                with self.subTest(cpu=name, number=number):
                    cpu = make_cpu([op(isa.OP_CLC, isa.CLC_EXT), isa.ALU16_CODES['inc'], number << 4], name)
                    before = values(cpu)
                    error = step(cpu)[2]
                    self.assertIs(type(error), KeyError)
                    self.assertEqual(error.args, (number,))
                    self.assertEqual(values(cpu), before)

    def test_alu16_stores_a_bc8186_pair_by_either_register(self):
        for high, low in isa.BC8186_PAIRS.values():
            for number in (high, low):
                with self.subTest(number=number):
                    cpu = make_cpu([op(isa.OP_CLC, isa.CLC_EXT), isa.ALU16_CODES['inc'], number << 4])
                    cpu.regs[high].set(0x12)
                    cpu.regs[low].set(0xFF)
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual((cpu.regs[high].get(), cpu.regs[low].get()), (0x13, 0x00))

    def test_foreign_pairs_stop_a_bc8183(self):
        for register, number in FOREIGN:
            uses = [
                ('mov a, #pair', [op(isa.OP_MOV_REG_MEM, isa.REG_A), number << 4]),
                ('mov #pair, a', [op(isa.OP_MOV_MEM_REG, number), isa.REG_A << 4]),
                ('jmp z, pair', [op(isa.OP_JMP, isa.COND_Z), number]),
                ('cal pair', [op(isa.OP_CAL), number << 4]),
                ('clr pair', [op(isa.OP_CAL, isa.CAL_RELATIVE), number << 4]),
                ('jrx z, pair', [op(isa.OP_EXT, isa.EXT_JRX_REG), isa.COND_Z << 4 | number]),
                ('jrx nz, pair', [op(isa.OP_EXT, isa.EXT_JRX_REG), isa.COND_NZ << 4 | number]),
            ] + list(self.alu16_codes(number))
            for use, code in uses:
                with self.subTest(register=register, use=use):
                    cpu = make_cpu(code, isa.CPU_BC8183)
                    before, bits, memory = values(cpu), flag_bits(cpu), bytes(cpu.membus.mem)
                    out, err, error = step(cpu)
                    self.assertIsNone(error)
                    self.assertEqual(out, '')
                    self.assertIn(' at 0000 names the bc8186 pair ', err)
                    self.assertEqual((cpu.pc.get(), cpu.kill), (0, True))
                    self.assertEqual((values(cpu), flag_bits(cpu)), (before, bits))
                    self.assertEqual(bytes(cpu.membus.mem), memory)


class ProgramCounterOperandTests(unittest.TestCase):
    PC = isa.REG_PC

    def test_mov_from_the_pc_reads_the_low_byte_one_past_the_opcode(self):
        code = [op(isa.OP_MOV_REG, isa.REG_CI), self.PC << 4]
        for at, seen in ((0x0000, 0x01), (0x0234, 0x35), (0x02FF, 0x00)):
            with self.subTest(at=at):
                cpu = make_cpu(code, at=at)
                self.assertEqual(step(cpu), ('', '', None))
                self.assertEqual((cpu.ci.get(), cpu.pc.get()), (seen, at + 2))

    def test_a_write_to_the_pc_is_followed_by_the_normal_advance(self):
        cpu = make_cpu([op(isa.OP_MOV_IMM, self.PC), 0x10], at=0x0200)
        step(cpu)
        self.assertEqual(cpu.pc.get(), 0x11)
        cpu = make_cpu([op(isa.OP_MOV_REG, self.PC), isa.REG_CI << 4], at=0x0200)
        cpu.ci.set(0xFF)
        step(cpu)
        self.assertEqual(cpu.pc.get(), 0x100)
        cpu = make_cpu([op(isa.OP_MOV_REG, self.PC), self.PC << 4], at=0x0200)     # keeps all 16 bits
        step(cpu)
        self.assertEqual(cpu.pc.get(), 0x202)

    def test_pop_into_the_pc(self):
        cpu = make_cpu([op(isa.OP_POP, self.PC)], at=0x0200)
        cpu.membus.write_byte(cpu.get_addr(isa.REG_SI) + 2, 0x20)
        step(cpu)
        self.assertEqual(cpu.pc.get(), 0x21)

    def test_mov_memory_to_the_pc_does_not_advance_again(self):
        cpu = make_cpu([op(isa.OP_MOV_REG_MEM, self.PC), isa.REG_CS << 4], at=0x0200)
        cpu.cs.set(0x03)
        cpu.membus.write_byte(0x0300, 0x44)
        step(cpu)
        self.assertEqual(cpu.pc.get(), 0x44)

    def test_alu_takes_all_16_bits_of_the_pc(self):
        cpu = make_cpu([op(isa.OP_CLC, isa.CLC_REGISTER_FORM), self.PC << 4 | isa.ALU_ADD], at=0x0234)
        cpu.a.set(0x02)
        step(cpu)
        self.assertEqual(cpu.a.get(), 0x37)
        self.assertTrue(cpu.f.get_flag(FlagsRegister.CARRY))

    def test_a_pc_above_0xff_cannot_be_stored(self):
        cpu = make_cpu([op(isa.OP_PSH, self.PC)], at=0x0234)
        top = cpu.get_addr(isa.REG_SI)
        self.assertIn('MEM at 0234: write of 0x234 at 0x3f0 is not a byte', step(cpu)[1])
        self.assertEqual((cpu.pc.get(), cpu.get_addr(isa.REG_SI), cpu.kill), (0x0234, top, True))
        self.assertEqual(cpu.membus.read_byte(top - 1), isa.STACKFRAME_PUSH)

        cpu = make_cpu([op(isa.OP_MOV_MEM_REG, isa.REG_CS), self.PC << 4], at=0x0234)
        self.assertIn('MEM at 0236: write of 0x236 at 0x0 is not a byte', step(cpu)[1])
        self.assertEqual((cpu.pc.get(), cpu.kill), (0x0236, True))

    def test_the_pc_wraps_at_0xffff(self):
        cpu = make_cpu([op(isa.OP_MOV_IMM, isa.REG_CI), 0x42], at=0xFFFF, size=0x10000)
        self.assertEqual(step(cpu), ('', '', None))
        self.assertEqual((cpu.ci.get(), cpu.pc.get()), (0x42, 0x0001))


if __name__ == '__main__':
    unittest.main()
