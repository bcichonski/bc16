"""The flag bits are one int next to the value of F (#303).

For each instruction family: the flags it sets and those it keeps, from all sixteen states of the four condition
flags with bits 4-7 set. A family that updates a flag replaces F with the flag bits; one that does not leaves
a value written to F in place. Conditions test the bits, never that value.
"""
import unittest

import bc818x_isa as isa
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem
from bc64.bc8183_cpu import Bc8183, FlagsRegister

MEMSIZE = 0x400
PORT = 0x5
DATA = 0x200            # csci points here
WRITTEN_F = 0x5A        # a value of F that no flag bits below give
Z, C, N, O = isa.FLAG_ZERO, isa.FLAG_CARRY, isa.FLAG_NEGATIVE, isa.FLAG_OVERFLOW
HIGH_BITS = 0xF0
STATES = [HIGH_BITS | state for state in range(16)]


class Port(bc64_io.IODevice):
    def __init__(self):
        self.io_port = PORT

    def read_byte(self):
        return 0x80

    def write_byte(self, byte):
        pass


def op(opcode, low=0):
    return opcode << 4 | low


def make_cpu(code, bits, regs=None, data=(), written_f=None):
    """A bc8186 about to run `code` with the flag bits `bits`; `written_f` is then written to F."""
    mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
    for address, byte in enumerate(code):
        mem.write_byte(address, byte)
    for offset, byte in enumerate(data):
        mem.write_byte(DATA + offset, byte)
    iobus = bc64_io.IOBus()
    iobus.add_device(Port())
    cpu = Bc8183(mem, iobus, False, stack_top=MEMSIZE - 0x10, cpu=isa.CPU_BC8186)
    cpu.cs.set(DATA >> 8)
    cpu.ci.set(DATA & 0xff)
    for name, value in (regs or {}).items():
        getattr(cpu, name).set(value)
    for bit in range(8):
        cpu.f.set_flag(bit, bits >> bit & 1)
    if written_f is not None:
        cpu.f.set(written_f)
    cpu.inc_pc(0)
    return cpu


def flag_bits(cpu):
    return sum(cpu.f.get_flag(bit) << bit for bit in range(8))


def with_flags(bits, changes):
    """`bits` with the flags of `changes` (flag -> 0 or 1) applied."""
    for flag, value in changes.items():
        bits = bits & ~(1 << flag) | value << flag
    return bits


def zn(zero, negative):
    return {Z: zero, N: negative}


def zcno(zero, carry, negative, overflow):
    return {Z: zero, C: carry, N: negative, O: overflow}


def alu8(code, *operands):
    return [op(isa.OP_CLC, code), *operands]


def alu16(name, register, word=None):
    code = [op(isa.OP_CLC, isa.CLC_EXT), isa.ALU16_CODES[name], register << 4]
    return code if word is None else code + [word >> 8, word & 0xff]


class FlagCase(unittest.TestCase):
    def check(self, code, changes, regs=None, data=(), expected_regs=None):
        """Run `code` from every flag state. `changes` None: no flag update, so F keeps a value written to it."""
        for bits in STATES:
            with self.subTest(code=bytes(code).hex(), regs=regs, bits=hex(bits)):
                cpu = make_cpu(code, bits, regs, data, WRITTEN_F)
                cpu.run_next_opcode()
                self.assertFalse(cpu.kill)
                after = bits if changes is None else with_flags(bits, changes)
                self.assertEqual(flag_bits(cpu), after)
                self.assertEqual(cpu.f.get(), WRITTEN_F if changes is None else after)
                for name, value in (expected_regs or {}).items():
                    self.assertEqual(getattr(cpu, name).get(), value, name)


class NoFlagUpdateTests(FlagCase):
    def test_moves_that_do_not_target_a(self):
        self.check([op(isa.OP_MOV_IMM, isa.REG_CI), 0x00], None)
        self.check([op(isa.OP_MOV_REG, isa.REG_DI), isa.REG_A << 4], None, {'a': 0x80})
        self.check([op(isa.OP_MOV_REG_MEM, isa.REG_DI), isa.REG_CS << 4], None, data=[0x00])
        self.check([op(isa.OP_MOV_MEM_REG, isa.REG_CS), isa.REG_A << 4], None, {'a': 0x80})
        self.check([op(isa.OP_EXT, isa.EXT_FRAME_MOV), isa.REG_DI << 4 | isa.FRAME_OFFSET_SHORT, 0x20], None)

    def test_stack_port_input_and_jumps(self):
        self.check([op(isa.OP_NOP)], None)
        self.check([op(isa.OP_PSH, isa.REG_A)], None, {'a': 0x00})
        self.check([op(isa.OP_POP, isa.REG_A)], None)
        self.check([op(isa.OP_IN), isa.REG_A << 4 | PORT], None, expected_regs={'a': 0x80})
        self.check([op(isa.OP_OUT, isa.REG_DI), 0x00], None, {'di': PORT})
        self.check([op(isa.OP_JMR, isa.COND_Z), 0x04], None)
        self.check([op(isa.OP_JMP, isa.COND_C), isa.REG_CS], None)


class LoadIntoATests(FlagCase):
    """A load into A sets Z and N from the value and keeps the rest."""

    def test_every_load_into_a(self):
        for value, changes in ((0x00, zn(1, 0)), (0x01, zn(0, 0)), (0x80, zn(0, 1))):
            self.check([op(isa.OP_MOV_IMM, isa.REG_A), value], changes)
            self.check([op(isa.OP_MOV_REG, isa.REG_A), isa.REG_DI << 4], changes, {'di': value})
            self.check([op(isa.OP_MOV_REG_MEM, isa.REG_A), isa.REG_CS << 4], changes, data=[value])
            self.check([op(isa.OP_EXT, isa.EXT_FRAME_MOV), isa.REG_A << 4 | isa.FRAME_OFFSET_SHORT, 0x20],
                       changes, {'xs': DATA >> 8, 'xi': 0}, data=[0] * 0x20 + [value])


class OutRegisterTests(FlagCase):
    def test_the_register_form_clears_c_and_o(self):
        code = [op(isa.OP_OUT, isa.OUT_REGISTER), isa.REG_DI << 4 | isa.REG_CI]
        self.check(code, {C: 0, O: 0}, {'di': PORT, 'ci': 0x00})

    def test_sending_a_also_sets_z_and_n(self):
        code = [op(isa.OP_OUT, isa.OUT_REGISTER), isa.REG_DI << 4 | isa.REG_A]
        for value, changes in ((0x00, zn(1, 0)), (0x80, zn(0, 1))):
            self.check(code, {**changes, C: 0, O: 0}, {'di': PORT, 'a': value})


class Alu8Tests(FlagCase):
    CASES = [
        (alu8(isa.ALU_ADD, 0x01), 0x7f, 0x80, zcno(0, 0, 1, 1)),
        (alu8(isa.ALU_ADD, 0x80), 0x80, 0x00, zcno(1, 1, 0, 1)),
        (alu8(isa.ALU_SUB, 0x01), 0x00, 0xff, zcno(0, 1, 1, 0)),
        (alu8(isa.ALU_AND, 0x0f), 0xf0, 0x00, zcno(1, 0, 0, 0)),
        (alu8(isa.ALU_OR, 0x80), 0x01, 0x81, zcno(0, 0, 1, 0)),
        (alu8(isa.ALU_XOR, 0x01), 0x01, 0x00, zcno(1, 0, 0, 0)),
        (alu8(isa.ALU_NOT), 0x0f, 0xf0, zcno(0, 0, 1, 0)),
        (alu8(isa.ALU_INC), 0xff, 0x00, zcno(1, 1, 0, 0)),
        (alu8(isa.ALU_DEC), 0x80, 0x7f, zcno(0, 0, 0, 1)),
        (alu8(isa.ALU_SHL, 1), 0x80, 0x00, zcno(1, 1, 0, 1)),
        (alu8(isa.ALU_SHL, 0), 0x80, 0x80, zcno(0, 0, 1, 0)),
        (alu8(isa.ALU_SHL, 9), 0x01, 0x00, zcno(1, 0, 0, 1)),
        (alu8(isa.ALU_SHR, 1), 0x01, 0x00, zcno(1, 1, 0, 0)),
        (alu8(isa.ALU_SHR, 0), 0x80, 0x80, zcno(0, 0, 1, 0)),
    ]

    def test_each_operation_sets_the_four_flags_and_keeps_bits_4_to_7(self):
        for code, a, result, changes in self.CASES:
            self.check(code, changes, {'a': a}, expected_regs={'a': result})


class Alu16Tests(FlagCase):
    CASES = [
        ('add', 0x7fff, 1, 0x8000, zcno(0, 0, 1, 1)),
        ('sub', 0x0000, 1, 0xffff, zcno(0, 1, 1, 0)),
        ('mul', 0x8000, 2, 0x0000, zcno(1, 1, 0, 1)),
        ('div', 0x0005, 2, 0x0002, zcno(0, 0, 0, 0)),
        ('mod', 0x0004, 2, 0x0000, zcno(1, 0, 0, 0)),
        ('and', 0xf0f0, 0x8000, 0x8000, zcno(0, 0, 1, 0)),
        ('or', 0x0000, 0x0000, 0x0000, zcno(1, 0, 0, 0)),
        ('xor', 0x1234, 0x0001, 0x1235, zcno(0, 0, 0, 0)),
        ('inc', 0xffff, None, 0x0000, zcno(1, 1, 0, 0)),
        ('dec', 0x8000, None, 0x7fff, zcno(0, 0, 0, 1)),
        ('not', 0x0000, None, 0xffff, zcno(0, 0, 1, 0)),
    ]
    # shift name, value, count, result, flags
    SHIFTS = [
        ('shl', 0x8000, 1, 0x0000, zcno(1, 1, 0, 1)),
        ('shl', 0x8000, 0, 0x8000, zcno(0, 0, 1, 0)),
        ('shr', 0x0001, 1, 0x0000, zcno(1, 1, 0, 0)),
    ]

    def cases(self):
        yield from ((name, value, arg, result, changes) for name, value, arg, result, changes in self.CASES)
        yield from self.SHIFTS

    def code(self, name, register, arg):
        if name in ('shl', 'shr'):
            return [op(isa.OP_CLC, isa.CLC_EXT), isa.ALU16_CODES[name], register << 4, arg >> 8, arg & 0xff]
        return alu16(name, register, arg)

    def test_on_csci(self):
        for name, value, arg, result, changes in self.cases():
            self.check(self.code(name, isa.REG_CS, arg), changes, {'cs': value >> 8, 'ci': value & 0xff},
                       expected_regs={'cs': result >> 8, 'ci': result & 0xff})

    def test_on_af_f_is_the_low_byte_read_and_the_flags_written(self):
        for name, value, arg, result, changes in self.cases():
            for bits in STATES:
                with self.subTest(op=name, value=value, bits=hex(bits)):
                    # F holds the written low byte, which differs from the flag bits.
                    cpu = make_cpu(self.code(name, isa.REG_A, arg), bits, {'a': value >> 8}, written_f=value & 0xff)
                    cpu.run_next_opcode()
                    after = with_flags(bits, changes)
                    self.assertEqual((cpu.a.get(), cpu.f.get(), flag_bits(cpu)), (result >> 8, after, after))

    def test_division_by_zero_sets_o_only_and_keeps_the_destination(self):
        for name in ('div', 'mod'):
            self.check(alu16(name, isa.REG_CS, 0), {O: 1}, {'cs': 0x12, 'ci': 0x34},
                       expected_regs={'cs': 0x12, 'ci': 0x34})
            # With destination af the low byte is F itself, which the flag update then replaces.
            self.check(alu16(name, isa.REG_A, 0), {O: 1}, {'a': 0x12}, expected_regs={'a': 0x12})


class FAsAnOperandTests(FlagCase):
    """A guest reads and writes the value of F; its write leaves the flag bits, so jumps do not see it."""

    def test_mov_to_f(self):
        for bits in STATES:
            for code, regs in (([op(isa.OP_MOV_IMM, isa.REG_F), 0x0f], None),
                               ([op(isa.OP_MOV_REG, isa.REG_F), isa.REG_A << 4], {'a': 0x0f}),
                               ([op(isa.OP_MOV_REG_MEM, isa.REG_F), isa.REG_CS << 4], None),
                               ([op(isa.OP_IN), isa.REG_F << 4 | PORT], None)):
                with self.subTest(code=bytes(code).hex(), bits=hex(bits)):
                    cpu = make_cpu(code, bits, regs, data=[0x0f])
                    cpu.run_next_opcode()
                    self.assertEqual(cpu.f.get(), 0x80 if code[0] >> 4 == isa.OP_IN else 0x0f)
                    self.assertEqual(flag_bits(cpu), bits)

    def test_mov_from_f_reads_the_value_and_a_load_into_a_then_replaces_it(self):
        self.check([op(isa.OP_MOV_REG, isa.REG_DI), isa.REG_F << 4], None, expected_regs={'di': WRITTEN_F})
        self.check([op(isa.OP_MOV_REG, isa.REG_A), isa.REG_F << 4], zn(0, 0), expected_regs={'a': WRITTEN_F})

    def test_psh_and_pop_of_f(self):
        for bits in STATES:
            with self.subTest(bits=hex(bits)):
                cpu = make_cpu([op(isa.OP_PSH, isa.REG_F), op(isa.OP_POP, isa.REG_DI),
                                op(isa.OP_PSH, isa.REG_DI), op(isa.OP_POP, isa.REG_F)], bits, written_f=WRITTEN_F)
                cpu.run_next_opcode()
                cpu.run_next_opcode()
                self.assertEqual(cpu.di.get(), WRITTEN_F)
                cpu.f.set(0)
                cpu.run_next_opcode()
                cpu.run_next_opcode()
                self.assertEqual((cpu.f.get(), flag_bits(cpu)), (WRITTEN_F, bits))

    def test_f_as_an_alu_source(self):
        self.check([op(isa.OP_CLC, isa.CLC_REGISTER_FORM), isa.REG_F << 4 | isa.ALU_ADD], zcno(0, 0, 0, 0),
                   {'a': 1}, expected_regs={'a': WRITTEN_F + 1})

    def test_every_condition_tests_the_bits_and_not_a_written_f(self):
        jumps = {
            'jmr': (lambda cond: [op(isa.OP_JMR, cond), 0x10], 0x10, 2),
            'jmp': (lambda cond: [op(isa.OP_JMP, cond), isa.REG_CS], DATA, 2),
            'jrx': (lambda cond: [op(isa.OP_EXT, isa.EXT_JRX_ADDR), cond << 4, 0x00, 0x10], 0x13, 4),
        }
        for name, (code, target, following) in jumps.items():
            for bits in STATES:
                for flag in (Z, C, N, O):
                    for cond in (flag, isa.COND_NEGATE | flag):
                        # F says the opposite of the bits in every condition flag.
                        cpu = make_cpu(code(cond), bits, written_f=bits ^ 0x0f)
                        cpu.run_next_opcode()
                        taken = bool(bits >> flag & 1) != bool(cond & isa.COND_NEGATE)
                        self.assertEqual(cpu.pc.get(), target if taken else following, (name, hex(bits), cond))


class FlagViewTests(unittest.TestCase):
    def test_a_one_bit_view_changes_its_bit_and_not_f(self):
        for register in (FlagsRegister(0xff), make_cpu([0], 0x01).f):
            before = register.get()
            view = register.flags[FlagsRegister.CARRY]
            view.set(1)
            self.assertEqual((view.get(), view.val, register.get_flag(FlagsRegister.CARRY)), (1, 1, True))
            self.assertEqual(register.get(), before)
            view.inc(1)
            self.assertEqual(view.get(), 0)
            view.set(-1)
            self.assertEqual(view.get(), 1)
            self.assertEqual(register.get_flag(FlagsRegister.ZERO), True)

    def test_each_view_is_one_of_the_eight_flags(self):
        register = FlagsRegister(0xff)
        self.assertEqual(sorted(register.flags), list(range(8)))
        for bit, view in register.flags.items():
            register.set_flag(bit, 1)
            self.assertEqual((view.get(), view.max_value), (1, 1))
        self.assertEqual(register.get(), 0xff)

    def test_an_unknown_flag_raises_key_error(self):
        with self.assertRaises(KeyError):
            FlagsRegister(0xff).set_flag(8, 1)
        with self.assertRaises(KeyError):
            FlagsRegister(0xff).get_flag(-1)


if __name__ == '__main__':
    unittest.main()
