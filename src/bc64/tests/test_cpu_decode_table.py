"""The CPU decodes on the full first byte: 256 handlers, each made for what its byte says (#303).

The table must take every byte, also those that are no instruction, and those must keep the ending they had when
the handlers looked at the low nibble themselves. `instructions` stays the 16-entry view of the table.
"""
import contextlib
import dataclasses
import io
import unittest

import bc818x_isa as isa
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem
from bc64.bc64_machine import Bc64
from bc64.bc8183_cpu import Bc8183, FlagsRegister

MEMSIZE = 0x400
AT = 0x0200
CPUS = (isa.CPU_BC8183, isa.CPU_BC8186)
MISSING_REGISTERS = (0x0, 0xA, 0xE)
MISSING_PAIRS = (0x0, 0xA, 0xE, 0xF)
REGISTER_OPCODES = (isa.OP_MOV_IMM, isa.OP_MOV_REG, isa.OP_MOV_REG_MEM, isa.OP_PSH, isa.OP_POP)
JUMPS = (isa.OP_JMP, isa.OP_JMR, isa.OP_CAL, isa.OP_RET, isa.OP_KIL)
FLAG_NUMBERS = (isa.FLAG_ZERO, isa.FLAG_CARRY, isa.FLAG_NEGATIVE, isa.FLAG_OVERFLOW)


class Port(bc64_io.IODevice):
    def __init__(self, port):
        self.io_port = port

    def read_byte(self):
        return 0x5A

    def write_byte(self, byte):
        pass


def op(opcode, low=0):
    return opcode << 4 | low


def make_cpu(code=(), cpu=isa.CPU_BC8186, forms=isa.FORMS, make=Bc8183):
    mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
    for offset, byte in enumerate(code):
        mem.write_byte(AT + offset, byte)
    iobus = bc64_io.IOBus()
    for port in range(0x10):
        iobus.add_device(Port(port))
    machine = make(mem, iobus, False, stack_top=MEMSIZE - 0x10, cpu=cpu, forms=forms)
    machine.pc.set(AT)
    machine.inc_pc(0)
    return machine


def captured(action):
    """(stdout, stderr, exception or None) of a call."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            action()
        except Exception as error:
            return out.getvalue(), err.getvalue(), error
    return out.getvalue(), err.getvalue(), None


def step(cpu):
    return captured(cpu.run_next_opcode)


def state(cpu):
    """Everything but the PC."""
    registers = {number: reg.get() for number, reg in cpu.regs.items() if number != isa.REG_PC}
    return registers, [cpu.f.get_flag(flag) for flag in FLAG_NUMBERS], bytes(cpu.membus.mem)


def first_bytes(form):
    """The first bytes an instruction of `form` can have."""
    fixed = [item for item in form.fixed if item[0] < 2]
    return [byte for byte in range(0x100)
            if all((byte >> 4, byte & 0xf)[index] & mask == value for index, mask, value in fixed)]


def operands(form):
    """The bytes of `form` after the first, with registers, pairs and ports that exist."""
    fields = {'r': isa.REG_CI, 's': isa.REG_CI, 'p': isa.REG_CS, 'q': isa.ALU16_IMPLIED_PAIR[isa.REG_CS]}
    nibbles = [fields.get(char, 0) for char in form.nibbles]
    for index, mask, value in form.fixed:
        nibbles[index] = nibbles[index] & ~mask | value
    return [high << 4 | low for high, low in zip(nibbles[2::2], nibbles[3::2])]


class TracingCpu(Bc8183):
    """Records which `make_<NAME>` made each handler, under the byte it was made for."""

    def __getattribute__(self, name):
        value = super().__getattribute__(name)
        if not name.startswith('make_'):
            return value
        made = self.__dict__.setdefault('made', {})

        def make(low):
            handler = value(low)
            made.setdefault(name[len('make_'):], {})[low] = handler
            return handler
        return make


class TableTests(unittest.TestCase):
    def test_every_first_byte_has_a_handler_and_building_never_raises(self):
        for name in CPUS:
            with self.subTest(cpu=name):
                self.assertEqual(captured(lambda: make_cpu(cpu=name)), ('', '', None))
                cpu = make_cpu(cpu=name)
                self.assertEqual(len(cpu.handlers), 0x100)
                self.assertTrue(all(callable(handler) for handler in cpu.handlers))
                self.assertEqual(cpu.handlers, cpu.base_handlers)

    def test_every_form_reaches_the_handler_made_for_its_opcode_and_low_nibble(self):
        for name in CPUS:
            cpu = make_cpu(cpu=name, make=TracingCpu)
            for form in isa.FORMS:
                self.assertTrue(first_bytes(form))
                for byte in first_bytes(form):
                    with self.subTest(cpu=name, form=form.key, byte=byte):
                        self.assertIs(cpu.handlers[byte], cpu.made[isa.OPCODE_NAMES[form.opcode]][byte & 0xf])

    def test_every_form_that_does_not_jump_moves_the_pc_by_its_length(self):
        for name in CPUS:
            registers = isa.registers_of(name).values()
            for form in isa.FORMS:
                if form.cpu not in isa.cpu_features(name) or form.opcode in JUMPS:
                    continue
                for byte in first_bytes(form):
                    low = byte & 0xf
                    if form.nibbles[1] in 'ru' and (low not in registers or low == isa.REG_PC):
                        continue
                    if form.nibbles[1] == 'p' and low not in isa.PAIR_REGISTER.values():
                        continue
                    with self.subTest(cpu=name, form=form.key, byte=byte):
                        code = [byte] + operands(form)
                        if form.mnemonic == 'jrx':
                            code[1] |= isa.COND_C << 4      # carry is clear: not taken
                        cpu = make_cpu(code, name)
                        self.assertEqual(step(cpu), ('', '', None))
                        self.assertEqual((cpu.pc.get(), cpu.kill), (AT + form.length, False))

    def test_every_condition_of_jmp_and_jmr(self):
        for flags in range(0x10):
            for low in range(0x10):
                holds = bool(flags >> (low & isa.COND_FLAG_MASK) & 1) != bool(low & isa.COND_NEGATE)
                short = low & isa.JMP_SHORT
                register = low & isa.JMR_REGISTER
                cases = (
                    ([op(isa.OP_JMP, low), 0x44 if short else isa.REG_CS], 0x0144 if short else 0x0120),
                    ([op(isa.OP_JMR, low), isa.REG_CI << 4 if register else 0x20], AT + 0x20),
                    ([op(isa.OP_JMR, low), isa.REG_DI << 4 if register else 0x90], AT - 0x10),
                )
                for code, target in cases:
                    with self.subTest(flags=flags, code=code):
                        cpu = make_cpu(code)
                        cpu.cs.set(0x01)
                        cpu.ci.set(0x20)
                        cpu.di.set(0x90)
                        for flag in FLAG_NUMBERS:
                            cpu.f.set_flag(flag, flags >> flag & 1)
                        before = state(cpu)
                        self.assertEqual(step(cpu), ('', '', None))
                        self.assertEqual(cpu.pc.get(), target if holds else AT + 2)
                        self.assertEqual(state(cpu), before)

    def test_every_low_nibble_of_the_8_bit_alu(self):
        a, other = 0x96, 0x03
        results = {
            isa.ALU_ADD: 0x99, isa.ALU_SUB: 0x93, isa.ALU_AND: 0x02, isa.ALU_OR: 0x97, isa.ALU_XOR: 0x95,
            isa.ALU_SHL: 0xB0, isa.ALU_SHR: 0x12, isa.ALU_NOT: 0x69, isa.ALU_INC: 0x97, isa.ALU_DEC: 0x95,
        }
        register = isa.REG_CI << 4
        cases = {}
        for name, code in isa.ALU8_OPS.items():
            if name in isa.ALU8_UNARY_OP_NAMES:
                cases[code] = [], results[code]
            else:
                cases[code] = [other], results[code]
            if name in isa.ALU8_SHORT_ALIAS_OP_NAMES:
                cases[code | isa.CLC_REGISTER_FORM] = [register], results[code]
        cases[isa.CLC_REGISTER_FORM] = [register | isa.ALU_SHL], results[isa.ALU_SHL]
        self.assertEqual(set(cases) | {isa.CLC_EXT}, set(range(0x10)))
        for low, (rest, result) in cases.items():
            with self.subTest(low=low):
                cpu = make_cpu([op(isa.OP_CLC, low)] + rest)
                cpu.a.set(a)
                cpu.ci.set(other)
                self.assertEqual(step(cpu), ('', '', None))
                self.assertEqual((cpu.a.get(), cpu.pc.get()), (result, AT + 1 + len(rest)))


class InvalidFirstByteTests(unittest.TestCase):
    def test_a_register_that_no_cpu_has_is_a_key_error(self):
        for name in CPUS:
            for opcode in REGISTER_OPCODES + (isa.OP_OUT,):
                for number in MISSING_REGISTERS:
                    if opcode == isa.OP_OUT and number & isa.OUT_REGISTER:
                        continue
                    with self.subTest(cpu=name, opcode=opcode, number=number):
                        cpu = make_cpu([op(opcode, number), isa.REG_CS << 4], name)
                        out, err, error = step(cpu)
                        self.assertIs(type(error), KeyError)
                        self.assertEqual(error.args, (number,))
                        self.assertTrue(out.startswith('exception at %04x\n' % cpu.pc.get()))
                        self.assertEqual((err, cpu.kill), ('', False))

    def test_a_register_of_the_bc8186_stops_a_bc8183_on_the_instruction(self):
        for opcode in REGISTER_OPCODES + (isa.OP_OUT,):
            for register, number in isa.BC8186_REGISTERS.items():
                with self.subTest(opcode=opcode, register=register):
                    cpu = make_cpu([op(opcode, number), isa.REG_CS << 4], isa.CPU_BC8183)
                    before = state(cpu)
                    out, err, error = step(cpu)
                    self.assertEqual((out, error), ('', None))
                    self.assertEqual(err, '%s at 0200 names the bc8186 register %s; bc8183 CPU stopped\n'
                                     % (isa.OPCODE_NAMES[opcode].split('_')[0], register))
                    self.assertEqual((cpu.pc.get(), cpu.kill, state(cpu)), (AT, True, before))

    def test_a_store_through_a_number_that_names_no_pair_halts(self):
        for name in CPUS:
            for number in MISSING_PAIRS:
                with self.subTest(cpu=name, number=number):
                    # The source register is not looked at: number 0 is missing too.
                    cpu = make_cpu([op(isa.OP_MOV_MEM_REG, number), 0x00], name)
                    before = state(cpu)
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual((cpu.pc.get(), cpu.kill, state(cpu)), (AT + 2, True, before))

    def test_a_store_through_a_pair_of_the_bc8186_stops_a_bc8183(self):
        for pair, numbers in isa.BC8186_PAIRS.items():
            for number in numbers:
                with self.subTest(pair=pair, number=number):
                    cpu = make_cpu([op(isa.OP_MOV_MEM_REG, number), isa.REG_A << 4], isa.CPU_BC8183)
                    before = state(cpu)
                    self.assertEqual(step(cpu), (
                        '', 'MOV at 0200 names the bc8186 pair %s; bc8183 CPU stopped\n' % pair, None))
                    self.assertEqual((cpu.pc.get(), cpu.kill, state(cpu)), (AT, True, before))

    def test_a_missing_pair_in_a_jump_or_call(self):
        for name in CPUS:
            for number in MISSING_PAIRS:
                for code, pc in (([op(isa.OP_JMP, isa.COND_Z), number], AT + 1),
                                 ([op(isa.OP_CAL), number << 4], AT + 2),
                                 ([op(isa.OP_CAL, isa.CAL_RELATIVE), number << 4], AT + 2),
                                 ([op(isa.OP_EXT, isa.EXT_JRX_REG), isa.COND_NZ << 4 | number], AT + 2)):
                    with self.subTest(cpu=name, number=number, code=code):
                        cpu = make_cpu(code, name)
                        out, err, error = step(cpu)
                        self.assertIs(type(error), TypeError)
                        self.assertTrue(out.startswith('exception at %04x\n' % pc))
                        self.assertEqual((cpu.pc.get(), cpu.kill, err), (pc, False, ''))
                cpu = make_cpu([op(isa.OP_JMP, isa.COND_NZ), number], name)     # not taken: goes on
                self.assertEqual(step(cpu), ('', '', None))
                self.assertEqual((cpu.pc.get(), cpu.kill), (AT + 2, False))

    def test_an_unknown_ext_sub_opcode_stops_on_the_instruction(self):
        known = isa.EXT_SUBOPS + isa.EXT_FRAME_SUBOPS + isa.EXT_BLOCK_SUBOPS
        for name in CPUS:
            for sub in set(range(0x10)) - set(known):
                with self.subTest(cpu=name, sub=sub):
                    cpu = make_cpu([op(isa.OP_EXT, sub)], name)
                    before = state(cpu)
                    self.assertEqual(step(cpu), (
                        '', 'EXT at 0200: unknown sub-opcode 0x%x, CPU stopped\n' % sub, None))
                    self.assertEqual((cpu.pc.get(), cpu.kill, state(cpu)), (AT, True, before))

    def test_every_kil_byte_halts_on_itself(self):
        for name in CPUS:
            for low in range(0x10):
                with self.subTest(cpu=name, low=low):
                    cpu = make_cpu([op(isa.OP_KIL, low)], name)
                    before = state(cpu)
                    self.assertEqual(step(cpu), ('', '', None))
                    self.assertEqual((cpu.pc.get(), cpu.kill, state(cpu)), (AT, True, before))


class InstructionsViewTests(unittest.TestCase):
    def test_an_assigned_entry_covers_the_16_bytes_of_its_nibble_and_no_other(self):
        for nibble in isa.OPCODE_NAMES:
            with self.subTest(nibble=nibble):
                cpu = make_cpu()
                calls = []
                cpu.instructions[nibble] = lambda: calls.append(cpu.nextbyte)
                self.assertEqual(len(cpu.instructions), 0x10)
                for byte in range(0x100):
                    if byte >> 4 == nibble:
                        cpu.nextbyte = byte
                        cpu.run_next_opcode()
                    else:
                        self.assertIs(cpu.handlers[byte], cpu.base_handlers[byte])
                self.assertEqual(calls, list(range(nibble << 4, (nibble + 1) << 4)))

    def test_an_assigned_entry_takes_effect_in_continuous_runs(self):
        code = [op(isa.OP_NOP, 0x7), op(isa.OP_CLC, isa.ALU_INC), op(isa.OP_NOP), op(isa.OP_KIL)]
        for name, run in (('Bc8183.run', lambda computer: computer.cpu.run()),
                          ('Bc64.run', lambda computer: computer.run()),
                          ('Bc64.run with a limit', lambda computer: computer.run(100))):
            with self.subTest(run=name):
                computer = Bc64(bc64_env.Environment(False), False, no_floppy=True)
                for offset, byte in enumerate(code):
                    computer.mem.write_byte(offset, byte)
                cpu = computer.cpu
                calls = []

                def nop():
                    calls.append(cpu.pc.get())
                    cpu.inc_pc(1)

                cpu.instructions[isa.OP_NOP] = nop
                self.assertEqual(captured(lambda: run(computer)), ('', '', None))
                self.assertEqual((calls, cpu.pc.get(), cpu.a.get()), ([0, 2], 3, 1))

    def test_assigning_the_method_back_restores_the_opcode(self):
        cpu = make_cpu([op(isa.OP_MOV_IMM, isa.REG_CI), 0x42])
        cpu.instructions[isa.OP_MOV_IMM] = cpu.op_KIL
        cpu.instructions[isa.OP_MOV_IMM] = cpu.op_MOV_imm
        self.assertEqual(step(cpu), ('', '', None))
        self.assertEqual((cpu.ci.get(), cpu.pc.get(), cpu.kill), (0x42, AT + 2, False))

    def test_a_method_on_another_nibble_runs_its_own_opcode(self):
        cpu = make_cpu([op(isa.OP_NOP, 0x3)])
        cpu.instructions[isa.OP_NOP] = cpu.op_KIL
        step(cpu)
        self.assertTrue(cpu.kill)
        cpu = make_cpu([op(isa.OP_NOP, isa.REG_CI), 0x42])
        cpu.instructions[isa.OP_NOP] = cpu.op_MOV_imm
        step(cpu)
        self.assertEqual((cpu.ci.get(), cpu.pc.get()), (0x42, AT + 2))


class GuardedOpcodeTests(unittest.TestCase):
    def guarded_cpu(self, key, code):
        forms = tuple(dataclasses.replace(form, cpu=isa.CPU_BC8186) if form.key == key else form
                      for form in isa.FORMS)
        return make_cpu(code, isa.CPU_BC8183, forms)

    def test_a_guarded_opcode_stops_the_lacking_form_and_runs_the_others(self):
        lacking = [op(isa.OP_CLC, isa.ALU_ADD), 0x05]
        others = (
            ([op(isa.OP_CLC, isa.ALU_SUB), 0x05], 0x0B),
            ([op(isa.OP_CLC, isa.ALU_INC)], 0x11),
            ([op(isa.OP_CLC, isa.CLC_REGISTER_FORM), isa.REG_CI << 4 | isa.ALU_ADD], 0x12),
        )
        cpu = self.guarded_cpu('add.imm8', lacking)
        cpu.a.set(0x10)
        out, err, error = step(cpu)
        self.assertEqual((out, error, cpu.a.get(), cpu.pc.get(), cpu.kill), ('', None, 0x10, AT, True))
        self.assertIn('is a bc8186 instruction; bc8183 CPU stopped', err)
        for code, result in others:
            with self.subTest(code=code):
                cpu = self.guarded_cpu('add.imm8', code)
                cpu.a.set(0x10)
                cpu.ci.set(0x02)
                self.assertEqual(step(cpu), ('', '', None))
                self.assertEqual((cpu.a.get(), cpu.pc.get(), cpu.kill), (result, AT + len(code), False))

    def test_only_the_guarded_opcode_leaves_the_base_table(self):
        cpu = self.guarded_cpu('add.imm8', [])
        changed = {byte >> 4 for byte in range(0x100) if cpu.handlers[byte] is not cpu.base_handlers[byte]}
        self.assertEqual(changed, {isa.OP_CLC})
        cpu = make_cpu(cpu=isa.CPU_BC8183)
        self.assertEqual(cpu.handlers, cpu.base_handlers)


if __name__ == '__main__':
    unittest.main()
