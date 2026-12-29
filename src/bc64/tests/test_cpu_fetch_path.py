"""The fetch is inline in the handlers (#303): PC wrap, faults, the prefetch rule and the keyboard rewind.

A handler reads its bytes straight from memory and moves PC once. What a program, a device or a stop can see of
the byte-by-byte fetch before it must stay: every case runs on the 64 KB `MemBus`, most also on a bus that
the CPU only knows by `read_byte` and `write_byte`.
"""
import contextlib
import dataclasses
import io
import os
import tempfile
import unittest

import bc818x_isa as isa
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem
from bc64.bc64_web import WebMachine
from bc64.bc8183_cpu import Bc8183

FULL = 0x10000
SMALL = 0x100
HOME = 0x4000           # where an instruction runs for comparison, far from the wrap
DATA = 0x8040           # csci in every test
STACK = 0x9000
CPUS = (isa.CPU_BC8183, isa.CPU_BC8186)
BC8186_ONLY = (isa.CPU_BC8186,)
KIL = isa.KIL_BYTE
NOP = isa.OP_NOP << 4
A, CI, CS, DS, DI, PC = isa.REG_A, isa.REG_CI, isa.REG_CS, isa.REG_DS, isa.REG_DI, isa.REG_PC
PUSH, CALL = isa.STACKFRAME_PUSH, isa.STACKFRAME_CALL
FLAG_NUMBERS = (isa.FLAG_ZERO, isa.FLAG_CARRY, isa.FLAG_NEGATIVE, isa.FLAG_OVERFLOW)


class PlainBus:
    """A bus that is no MemBus: only `size`, `read_byte` and `write_byte`, which count their calls."""

    def __init__(self, size):
        self.size = size
        self.inner = bc64_mem.MemBus(None, size)
        self.mem = None
        self.calls = 0

    def read_byte(self, addr):
        self.calls += 1
        return self.inner.read_byte(addr)

    def write_byte(self, addr, val):
        self.calls += 1
        self.inner.write_byte(addr, val)


class Port(bc64_io.IODevice):
    """Port 0: reads 0x5A and records the PC each access sees."""

    def __init__(self):
        self.io_port = 0
        self.cpu = None
        self.seen = []

    def read_byte(self):
        self.seen.append(self.cpu.pc.get())
        return 0x5A

    def write_byte(self, byte):
        self.seen.append(self.cpu.pc.get())


def op(opcode, low=0):
    return opcode << 4 | low


def full_bus():
    return bc64_mem.MemBus(bc64_env.Environment(False), FULL)


BUSES = {'MemBus': full_bus, 'other bus': lambda: PlainBus(FULL)}


def contents(bus):
    return bytes(bus.mem if bus.mem is not None else bus.inner.mem)


def put(bus, at, data):
    for offset, byte in enumerate(data):
        bus.write_byte((at + offset) & 0xffff, byte)


def make_cpu(code, at, cpu=isa.CPU_BC8186, bus=None, stack=STACK, regs=None):
    bus = full_bus() if bus is None else bus
    put(bus, at, code)
    port = Port()
    iobus = bc64_io.IOBus()
    iobus.add_device(port)
    machine = Bc8183(bus, iobus, False, stack_top=stack, cpu=cpu)
    port.cpu = machine
    machine.port = port
    for name, value in dict({'cs': DATA >> 8, 'ci': DATA & 0xff, 'ds': 0x81, 'di': 0x02}, **(regs or {})).items():
        getattr(machine, name).set(value)
    if cpu == isa.CPU_BC8186:
        machine.xs.set(0x82)
        machine.xi.set(0x10)
        machine.es.set(0x83)
        machine.ei.set(0x03)
    machine.pc.set(at)
    machine.inc_pc(0)
    return machine


def step(cpu, count=1):
    """Run `count` instructions; returns (stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        for _ in range(count):
            cpu.run_next_opcode()
    return out.getvalue(), err.getvalue()


def registers(cpu):
    """Every register but PC, and the condition flags."""
    regs = {number: reg.get() for number, reg in cpu.regs.items() if number != PC}
    regs['flags'] = tuple(cpu.f.get_flag(flag) for flag in FLAG_NUMBERS)
    return regs


def pair_at(cpu, high, low):
    return high.get() << 8 | low.get()


JRX, FRAME, ADDR, CONST = (op(isa.OP_EXT, sub) for sub in (
    isa.EXT_JRX_ADDR, isa.EXT_FRAME_MOV, isa.EXT_FRAME_ADDR, isa.EXT_FRAME_CONST))
JRX_REG, XSXI, CPL, CPR, FIL = (op(isa.OP_EXT, sub) for sub in (
    isa.EXT_JRX_REG, isa.EXT_FRAME_XSXI, isa.EXT_BLOCK_CPL, isa.EXT_BLOCK_CPR, isa.EXT_BLOCK_FIL))
CLC16 = op(isa.OP_CLC, isa.CLC_EXT)
ALU16 = isa.ALU16_CODES
WORD_LOAD, WORD_STORE = isa.FRAME_WORD, isa.FRAME_WORD | isa.FRAME_STORE

# Instructions that go on to the next one: (bytes, CPUs). Z is set at the start, so the `nz` and `c` jumps are not taken.
STRAIGHT = [
    ([NOP], CPUS),
    ([op(isa.OP_CLC, isa.ALU_INC)], CPUS),
    ([op(isa.OP_CLC, isa.ALU_NOT)], CPUS),
    ([op(isa.OP_PSH, CI)], CPUS),
    ([op(isa.OP_POP, A)], CPUS),
    ([op(isa.OP_MOV_IMM, A), 0x85], CPUS),
    ([op(isa.OP_MOV_IMM, DS), 0x85], CPUS),
    ([op(isa.OP_MOV_REG, A), CS << 4], CPUS),
    ([op(isa.OP_MOV_REG_MEM, A), CS << 4], CPUS),
    ([op(isa.OP_MOV_REG_MEM, DI), CS << 4], CPUS),
    ([op(isa.OP_MOV_MEM_REG, CS), DI << 4], CPUS),
    ([op(isa.OP_CLC, isa.ALU_SUB), 0x01], CPUS),
    ([op(isa.OP_CLC, isa.CLC_REGISTER_FORM), CS << 4 | isa.ALU_XOR], CPUS),
    ([op(isa.OP_CLC, isa.CLC_REGISTER_FORM | isa.ALU_OR), CI << 4], CPUS),
    ([op(isa.OP_JMP, isa.COND_NZ | isa.JMP_SHORT), 0x33], CPUS),
    ([op(isa.OP_JMP, isa.COND_NZ), CS], CPUS),
    ([op(isa.OP_JMR, isa.COND_C), 0x33], CPUS),
    ([op(isa.OP_JMR, isa.COND_C | isa.JMR_REGISTER), CI << 4], CPUS),
    ([op(isa.OP_IN), DI << 4], CPUS),
    ([op(isa.OP_OUT, A), 0x41], CPUS),
    ([op(isa.OP_OUT, isa.OUT_REGISTER), A << 4 | CS], CPUS),
    ([CLC16, ALU16['inc'], CS << 4], CPUS),
    ([CLC16, ALU16['add'] | isa.ALU16_REGISTER_FORM, CS << 4], CPUS),
    ([JRX, isa.COND_NZ << 4, 0x12, 0x34], CPUS),
    ([CLC16, ALU16['sub'], DS << 4, 0x12, 0x34], CPUS),
    ([FRAME, CS << 4 | WORD_LOAD, 0x82], BC8186_ONLY),
    ([FRAME, A << 4, 0x05], BC8186_ONLY),
    ([FRAME, DS << 4 | WORD_STORE | isa.FRAME_OFFSET_LONG, 0x01, 0x02], BC8186_ONLY),
    ([ADDR, CS << 4, 0x7f], BC8186_ONLY),
    ([CONST, isa.FRAME_CONST_WORD << 4 | isa.FRAME_OFFSET_LONG, 0x00, 0x20, 0xAB, 0xCD], BC8186_ONLY),
]


class PcWrapTests(unittest.TestCase):
    NEXT = 0x3C

    def after(self, code, at, cpu, bus):
        machine = make_cpu(code + [self.NEXT], at, cpu, bus())
        put(machine.membus, DATA, [0x96])
        put(machine.membus, 0x8210 - 2, [0x21, 0x43, 0, 0, 0, 0, 0, 0x80])
        put(machine.membus, STACK + 1, [PUSH, 0x77])
        self.assertEqual(step(machine), ('', ''))
        self.assertFalse(machine.kill)
        memory = bytearray(contents(machine.membus))
        for offset in range(len(code) + 1):         # the program itself is the only planned difference
            memory[(at + offset) & 0xffff] = 0
        return registers(machine), memory, machine.pc.get(), machine.nextbyte, \
            [(pc - at) & 0xffff for pc in machine.port.seen]

    def test_an_instruction_of_every_length_runs_the_same_across_0xffff(self):
        self.assertEqual({len(code) for code, _ in STRAIGHT}, {1, 2, 3, 4, 5, 6})
        for code, cpus in STRAIGHT:
            for cpu in cpus:
                for name, bus in BUSES.items():
                    home = self.after(code, HOME, cpu, bus)
                    self.assertEqual(home[2:4], (HOME + len(code), self.NEXT))
                    # from "the next byte is the last of memory" to "only the first byte is there"
                    for at in range(0xffff - len(code), FULL):
                        with self.subTest(code=bytes(code).hex(), cpu=cpu, bus=name, at=hex(at)):
                            result = self.after(code, at, cpu, bus)
                            self.assertEqual(result[:2], home[:2])
                            self.assertEqual(result[2:4], ((at + len(code)) & 0xffff, self.NEXT))
                            self.assertEqual(result[4], home[4])

    def jump(self, code, at, target, **options):
        """Run the jump `code` at `at`; it must arrive at `target`, with the byte there prefetched."""
        for cpu in CPUS:
            for name, bus in BUSES.items():
                with self.subTest(code=bytes(code).hex(), at=hex(at), cpu=cpu, bus=name):
                    machine = make_cpu([], at, cpu, bus(), **options)
                    put(machine.membus, target, [0xB7])
                    put(machine.membus, at, code)
                    machine.inc_pc(0)
                    self.assertEqual(step(machine), ('', ''))
                    self.assertEqual(machine.pc.get(), target)
                    self.assertEqual(machine.nextbyte, machine.membus.read_byte(target))
                    yield machine

    def test_jumps_to_and_across_0xffff(self):
        top = {'cs': 0xff, 'ci': 0xff}
        for code, at, target, regs in (
                ([op(isa.OP_JMP, isa.COND_Z | isa.JMP_SHORT), 0xff], HOME, 0xffff, top),
                ([op(isa.OP_JMP, isa.COND_Z | isa.JMP_SHORT), 0x34], 0xffff, 0x1234, {'cs': 0x12}),
                ([op(isa.OP_JMP, isa.COND_Z), CS], HOME, 0xffff, top),
                ([op(isa.OP_JMP, isa.COND_Z), CS], 0xffff, DATA, {}),
                ([op(isa.OP_JMR, isa.COND_Z), 0x05], 0xfffe, 0x0003, {}),
                ([op(isa.OP_JMR, isa.COND_Z), 0x85], 0x0003, 0xfffe, {}),
                ([op(isa.OP_JMR, isa.COND_Z), 0x05], 0xffff, 0x0004, {}),
                ([op(isa.OP_JMR, isa.COND_Z | isa.JMR_REGISTER), CI << 4], 0xffff, 0x000f, {'ci': 0x10}),
                ([JRX, isa.COND_Z << 4, 0x00, 0x10], 0xfffd, 0x0010, {}),
                ([JRX, isa.COND_Z << 4, 0x80, 0x10], 0x0004, 0xfff7, {}),
                ([op(isa.OP_EXT, isa.EXT_JRX_REG), (isa.COND_Z | isa.JRX_REGISTER_MARK) << 4 | CS],
                 0xffff, 0x0101, {'cs': 0x01, 'ci': 0x01})):
            for _ in self.jump(code, at, target, regs=regs):
                pass

    def test_calls_to_from_and_across_0xffff(self):
        direct, clr = op(isa.OP_CAL, isa.CAL_DIRECT), op(isa.OP_CAL, isa.CLR_DIRECT)
        by_pair = op(isa.OP_CAL)
        for code, at, target, back, regs in (
                ([direct, 0xff, 0xff], HOME, 0xffff, HOME + 3, {}),
                ([direct, 0x12, 0x34], 0xfffc, 0x1234, 0xffff, {}),
                ([direct, 0x12, 0x34], 0xfffd, 0x1234, 0x0000, {}),
                ([direct, 0x12, 0x34], 0xffff, 0x1234, 0x0002, {}),
                ([clr, 0x00, 0x10], 0xfffe, 0x0010, 0x0001, {}),
                ([clr, 0x80, 0x10], 0x0002, 0xfff4, 0x0005, {}),
                ([by_pair, CS << 4], 0xffff, 0xffff, 0x0001, {'cs': 0xff, 'ci': 0xff})):
            for cpu in self.jump(code, at, target, regs=regs):
                self.assertEqual(contents(cpu.membus)[STACK - 2:STACK + 1], bytes([CALL, back >> 8, back & 0xff]))
                self.assertEqual(pair_at(cpu, cpu.ss, cpu.si), STACK - 3)

    def test_returns_to_and_from_0xffff(self):
        for frame, used in (([CALL, 0xff, 0xff], 3), ([PUSH, 0xff, PUSH, 0xff], 4)):
            for at in (HOME, 0xffff, 0xfffe):
                for cpu_name in CPUS:
                    for name, bus in BUSES.items():
                        with self.subTest(frame=frame, at=hex(at), cpu=cpu_name, bus=name):
                            cpu = make_cpu([op(isa.OP_RET)], at, cpu_name, bus())
                            put(cpu.membus, STACK + 1, frame)
                            self.assertEqual(step(cpu), ('', ''))
                            self.assertEqual(cpu.pc.get(), 0xffff)
                            self.assertEqual(cpu.nextbyte, cpu.membus.read_byte(0xffff))
                            self.assertEqual(pair_at(cpu, cpu.ss, cpu.si), STACK + used)


class DirectMemoryTests(unittest.TestCase):
    """On the 64 KB machine a handler goes to memory itself."""

    def test_no_handler_calls_the_bus_or_inc_pc(self):
        def refuse(*args):
            raise AssertionError('called')
        call = ([op(isa.OP_CAL, isa.CAL_DIRECT), 0x12, 0x34], CPUS)
        for code, cpus in STRAIGHT + [call]:
            for cpu_name in cpus:
                with self.subTest(code=bytes(code).hex(), cpu=cpu_name):
                    cpu = make_cpu(code, HOME, cpu_name)
                    cpu.membus.read_byte = cpu.membus.write_byte = cpu.inc_pc = refuse
                    self.assertEqual(step(cpu), ('', ''))
                    self.assertFalse(cpu.kill)

    def test_another_bus_is_reached_by_its_methods_only(self):
        cpu = make_cpu([op(isa.OP_MOV_REG_MEM, A), CS << 4], HOME, bus=PlainBus(FULL))
        put(cpu.membus, DATA, [0x42])
        before = cpu.membus.calls
        step(cpu)
        self.assertEqual(cpu.a.get(), 0x42)
        self.assertEqual(cpu.membus.calls - before, 3)      # the operand, the next byte, the load

    def test_a_program_loaded_or_changed_through_the_bus_later_is_seen(self):
        cpu = make_cpu([NOP, NOP], HOME)
        put(cpu.membus, HOME + 1, [op(isa.OP_MOV_IMM, A), 0x42])
        step(cpu, 2)
        self.assertEqual(cpu.a.get(), 0x42)

    def refuse_bus(self, cpu):
        def refuse(*args):
            raise AssertionError('called')
        cpu.membus.read_byte = cpu.membus.write_byte = refuse

    def test_the_feature_guard_does_not_call_the_bus(self):
        lacking = ('add16.imm16', 'jmr.label')
        forms = tuple(dataclasses.replace(form, cpu=isa.CPU_BC8186) if form.key in lacking else form
                      for form in isa.FORMS)
        for code, stops in (([CLC16, ALU16['add'], CS << 4, 0x12, 0x34], True), ([op(isa.OP_JMR), 0x05], True),
                            ([CLC16, ALU16['inc'], CS << 4], False)):       # matched, but the CPU has it
            with self.subTest(code=bytes(code).hex()):
                plain = make_cpu(code, HOME, isa.CPU_BC8183)
                cpu = Bc8183(plain.membus, plain.iobus, False, stack_top=STACK, cpu=isa.CPU_BC8183, forms=forms)
                cpu.pc.set(HOME)
                cpu.inc_pc(0)
                self.refuse_bus(cpu)
                self.assertEqual('is a bc8186 instruction' in step(cpu)[1], stops)
                self.assertEqual((cpu.kill, cpu.pc.get()), (stops, HOME if stops else HOME + len(code)))

    def test_the_stops_of_a_bc8183_on_bc8186_code_do_not_call_the_bus(self):
        for text, cpu_name, frame, _, stop in OTHER_ACCESSES:
            if cpu_name != isa.CPU_BC8183 or 'bc8186' not in stop and 'pair' not in stop and 'register' not in stop:
                continue
            with self.subTest(code=text):
                cpu = make_cpu(list(bytes.fromhex(text)), HOME, cpu_name)
                put(cpu.membus, STACK + 1, frame)
                self.refuse_bus(cpu)
                self.assertIn(stop, step(cpu)[1])
                self.assertEqual((cpu.kill, cpu.pc.get()), (True, HOME))

    def test_a_jump_not_taken_through_a_foreign_pair_does_not_call_the_bus(self):
        for number in (isa.REG_EI, isa.REG_XI):
            with self.subTest(number=number):
                cpu = make_cpu([op(isa.OP_JMP, isa.COND_NZ), number], HOME, isa.CPU_BC8183)
                self.refuse_bus(cpu)
                self.assertEqual(step(cpu), ('', ''))
                self.assertEqual((cpu.kill, cpu.pc.get()), (False, HOME + 2))


class LogBus(PlainBus):
    """A `PlainBus` that logs its accesses: (address, None) for a read, (address, value) for a write."""

    def __init__(self, size):
        super().__init__(size)
        self.log = []

    def read_byte(self, addr):
        self.log.append((addr, None))
        return super().read_byte(addr)

    def write_byte(self, addr, val):
        self.log.append((addr, val))
        super().write_byte(addr, val)

    def text(self):
        """The log as in `ACCESSES`."""
        words = []
        for addr, val in self.log:
            if val is not None:
                words.append('w{0:04x}={1:02x}'.format(addr, val))
            elif HOME <= addr < HOME + 8:
                words.append('+{0}'.format(addr - HOME))
            else:
                words.append('r{0:04x}'.format(addr))
        return ' '.join(words)


# Every access an instruction makes, in order, as recorded from the CPU before #303, which went to the bus for each byte:
# `+n` reads the byte n of the instruction, `r` reads an address, `w` writes one. A condition is met with Z
# set: `nz` is the form not taken. The instruction starts with its first byte fetched already.
ACCESSES = [
    ('00', '+1'),                                            # nop
    ('1455', '+1 +2'),                                       # mov r, 0xHH
    ('2480', '+1 +2'),                                       # mov r1, r2
    ('3480', '+1 +2 r8040'),                                 # mov r, #pair
    ('4840', '+1 +2 w8040=40'),                              # mov #pair, r
    ('84', 'w8fff=10 w9000=40 +1'),                          # psh r
    ('94', 'r9002 +1'),                                      # pop r
    ('5055', '+1 +2'),                                       # add 0xHH
    ('5840', '+1 +2'),                                       # add r
    ('5155', '+1 +2'),                                       # sub 0xHH
    ('5841', '+1 +2'),                                       # sub r
    ('5255', '+1 +2'),                                       # and 0xHH
    ('5842', '+1 +2'),                                       # and r
    ('5355', '+1 +2'),                                       # or 0xHH
    ('5843', '+1 +2'),                                       # or r
    ('5455', '+1 +2'),                                       # xor 0xHH
    ('5844', '+1 +2'),                                       # xor r
    ('5555', '+1 +2'),                                       # shl 0xHH
    ('5845', '+1 +2'),                                       # shl r
    ('5655', '+1 +2'),                                       # shr 0xHH
    ('5846', '+1 +2'),                                       # shr r
    ('57', '+1'),                                            # not a
    ('5D', '+1'),                                            # inc a
    ('5E', '+1'),                                            # dec a
    ('5940', '+1 +2'),                                       # sub r
    ('5A40', '+1 +2'),                                       # and r
    ('5B40', '+1 +2'),                                       # or r
    ('5C40', '+1 +2'),                                       # xor r
    ('5FA0801122', '+1 +2 +3 +4 +5'),                        # add pair, 0xHHHH
    ('5FA889', '+1 +2 +3'),                                  # add pair, pair2
    ('5FA1801122', '+1 +2 +3 +4 +5'),                        # sub pair, 0xHHHH
    ('5FA989', '+1 +2 +3'),                                  # sub pair, pair2
    ('5FA2801122', '+1 +2 +3 +4 +5'),                        # mul pair, 0xHHHH
    ('5FAA89', '+1 +2 +3'),                                  # mul pair, pair2
    ('5FA3801122', '+1 +2 +3 +4 +5'),                        # div pair, 0xHHHH
    ('5FAB89', '+1 +2 +3'),                                  # div pair, pair2
    ('5FA4801122', '+1 +2 +3 +4 +5'),                        # mod pair, 0xHHHH
    ('5FAC89', '+1 +2 +3'),                                  # mod pair, pair2
    ('5FB2801122', '+1 +2 +3 +4 +5'),                        # and pair, 0xHHHH
    ('5FBA89', '+1 +2 +3'),                                  # and pair, pair2
    ('5FB3801122', '+1 +2 +3 +4 +5'),                        # or pair, 0xHHHH
    ('5FBB89', '+1 +2 +3'),                                  # or pair, pair2
    ('5FB4801122', '+1 +2 +3 +4 +5'),                        # xor pair, 0xHHHH
    ('5FBC89', '+1 +2 +3'),                                  # xor pair, pair2
    ('5FB5800055', '+1 +2 +3 +4 +5'),                        # shl pair, 0xHH
    ('5FBD89', '+1 +2 +3'),                                  # shl pair, pair2
    ('5FB6800055', '+1 +2 +3 +4 +5'),                        # shr pair, 0xHH
    ('5FBE89', '+1 +2 +3'),                                  # shr pair, pair2
    ('5FAD80', '+1 +2 +3'),                                  # inc pair
    ('5FAE80', '+1 +2 +3'),                                  # dec pair
    ('5FB780', '+1 +2 +3'),                                  # not pair
    ('6008', '+1 r8040'),                                    # jmp t, pair
    ('6408', '+1 +2'),                                       # jmp t, pair
    ('6822', '+1 r8022'),                                    # jmp t, :label
    ('6C22', '+1 +2'),                                       # jmp t, :label
    ('7006', '+1 +6'),                                       # jmr t, :label
    ('7406', '+1 +2'),                                       # jmr t, :label
    ('7840', '+1 r4040'),                                    # jmr t, r
    ('7C40', '+1 +2'),                                       # jmr t, r
    ('E1001122', '+1 +2 +3 +4 r5125'),                       # jrx t, :label
    ('E1401122', '+1 +2 +3 +4'),                             # jrx t, :label
    ('E288', '+1 +2 r3fc1'),                                 # jrx t, pair
    ('E2C8', '+1 +2'),                                       # jrx t, pair
    ('A81122', '+1 +2 +3 w9000=03 w8fff=40 w8ffe=c0 r1122'), # cal :label
    ('A080', '+1 +2 w9000=02 w8fff=40 w8ffe=c0 r8040'),      # cal pair
    ('A91122', '+1 +2 +3 w9000=03 w8fff=40 w8ffe=c0 r5124'), # clr :label
    ('A184', '+1 +2 w9000=02 w8fff=40 w8ffe=c0 r3fc2'),      # clr pair
    ('B0', 'r9001 r9002 r9003 r1234'),                       # ret
    ('F0', ''),                                              # kil
    ('C040', '+1 +2'),                                       # in r, #0xH
    ('C851', '+1 +2'),                                       # in r, #r2
    ('D814', '+1 +2'),                                       # out #r, r2
    ('D155', '+1 +2'),                                       # out #r, 0xHH
    ('E34011', '+1 +2 r8221 +3'),                            # mov r, #[xsxi+0xHH]
    ('E3410033', '+1 +2 +3 r8243 +4'),                       # mov r, #[xsxi+0xHHHH]
    ('E34280', '+1 +2 r8290 +3'),                            # mov r, #[xsxi+r2]
    ('E34390', '+1 +2 r0312 +3'),                            # mov r, #[xsxi+pair2]
    ('E38411', '+1 +2 r8221 r8222 +3'),                      # mov pair, #[xsxi+0xHH]
    ('E3850033', '+1 +2 +3 r8243 r8244 +4'),                 # mov pair, #[xsxi+0xHHHH]
    ('E38680', '+1 +2 r8290 r8291 +3'),                      # mov pair, #[xsxi+r2]
    ('E38790', '+1 +2 r0312 r0313 +3'),                      # mov pair, #[xsxi+pair2]
    ('E34811', '+1 +2 w8221=40 +3'),                         # mov #[xsxi+0xHH], r
    ('E3490033', '+1 +2 +3 w8243=40 +4'),                    # mov #[xsxi+0xHHHH], r
    ('E34A80', '+1 +2 w8290=40 +3'),                         # mov #[xsxi+r2], r
    ('E34B90', '+1 +2 w0312=40 +3'),                         # mov #[xsxi+pair2], r
    ('E38C11', '+1 +2 w8221=80 w8222=40 +3'),                # mov #[xsxi+0xHH], pair
    ('E38D0033', '+1 +2 +3 w8243=80 w8244=40 +4'),           # mov #[xsxi+0xHHHH], pair
    ('E38E80', '+1 +2 w8290=80 w8291=40 +3'),                # mov #[xsxi+r2], pair
    ('E38F90', '+1 +2 w0312=80 w0313=40 +3'),                # mov #[xsxi+pair2], pair
    ('E48011', '+1 +2 +3'),                                  # mov pair, [xsxi+0xHH]
    ('E4810033', '+1 +2 +3 +4'),                             # mov pair, [xsxi+0xHHHH]
    ('E48280', '+1 +2 +3'),                                  # mov pair, [xsxi+r2]
    ('E48390', '+1 +2 +3'),                                  # mov pair, [xsxi+pair2]
    ('E5001155', '+1 +2 +3 w8221=55 +4'),                    # mov #[xsxi+0xHH], 0xHH
    ('E501003355', '+1 +2 +3 +4 w8243=55 +5'),               # mov #[xsxi+0xHHHH], 0xHH
    ('E5028055', '+1 +2 +3 w8290=55 +4'),                    # mov #[xsxi+r2], 0xHH
    ('E5039055', '+1 +2 +3 w0312=55 +4'),                    # mov #[xsxi+pair2], 0xHH
    ('E510111122', '+1 +2 +3 +4 w8221=11 w8222=22 +5'),      # mov #[xsxi+0xHH], 0xHHHH
    ('E51100331122', '+1 +2 +3 +4 +5 w8243=11 w8244=22 +6'), # mov #[xsxi+0xHHHH], 0xHHHH
    ('E512801122', '+1 +2 +3 +4 w8290=11 w8291=22 +5'),      # mov #[xsxi+r2], 0xHHHH
    ('E513901122', '+1 +2 +3 +4 w0312=11 w0313=22 +5'),      # mov #[xsxi+pair2], 0xHHHH
    ('E608', '+1 +2'),                                       # mov xsxi, pair
    ('E618', '+1 +2'),                                       # mov pair, xsxi
    ('E860', '+1 r8040 w8102=00 +0'),                        # cpl esei
    ('E960', '+1 r0342 w0404=00 +0'),                        # cpr esei
    ('EA60', '+1 w8102=00 +0'),                              # fil esei
]
# What lies above the stack pointer for the forms that read it.
FRAMES = {'pop': [PUSH, 0x77], 'ret': [CALL, 0x12, 0x34]}
# The same for operands that go another way: (bytes, CPU, frame, accesses, the line on stderr has this).
OTHER_ACCESSES = [
    ('B0', isa.CPU_BC8183, [PUSH, 0x12, PUSH, 0x34], 'r9001 r9003 r9002 r9004 r1234', ''),
    ('B0', isa.CPU_BC8183, [PUSH, 0x12], 'r9001 r9003', 'single push frame'),
    ('B0', isa.CPU_BC8183, [0x33], 'r9001', 'no call or push frame'),
    ('8F', isa.CPU_BC8183, [], 'w8fff=10 w9000=4000', 'is not a byte'),
    ('1F10', isa.CPU_BC8183, [], '+1 r0011', ''),                           # mov pc, 0x10
    ('24F0', isa.CPU_BC8183, [], '+1 +2', ''),                              # mov ci, pc
    ('34A0', isa.CPU_BC8183, [], '+1 +2', ''),                              # no such pair
    ('4A40', isa.CPU_BC8183, [], '+1 +2', ''),
    ('640A', isa.CPU_BC8183, [], '+1 +2', ''),
    ('5F0080', isa.CPU_BC8183, [], '+1 +2 +3 +4 +5 +0 +1 +0', 'unknown 16-bit ALU code'),
    ('EF', isa.CPU_BC8186, [], '', 'unknown sub-opcode'),
    ('E3A000', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte a0'),
    ('E3A3', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte a3'),
    ('E342F0', isa.CPU_BC8186, [], '+1 +2', 'does not accept the operand byte f0'),
    ('E4A000', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte a0'),
    ('E5F000', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte f0'),
    ('E6F0', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte f0'),
    ('E800', isa.CPU_BC8186, [], '+1', 'does not accept the operand byte 00'),
    # a bc8183 stops on what only the bc8186 has
    ('E34011', isa.CPU_BC8183, [], '+0 +1 +2 +3 +4 +5', 'is a bc8186 instruction'),
    ('2420', isa.CPU_BC8183, [], '+1 +0', 'register ei'),
    ('3420', isa.CPU_BC8183, [], '+1 +2 +0', 'pair esei'),
    ('4240', isa.CPU_BC8183, [], '+1 +2 +0', 'pair esei'),
    ('5FAD20', isa.CPU_BC8183, [], '+1 +2 +3 +0 +0', 'pair esei'),
    ('5FA0201234', isa.CPU_BC8183, [], '+1 +2 +3 +4 +5 +2 +0', 'pair esei'),
    ('6002', isa.CPU_BC8183, [], '+1 +0 +0', 'pair esei'),
    ('6402', isa.CPU_BC8183, [], '+1 +0 +2', ''),
    ('82', isa.CPU_BC8183, [], '+0', 'register ei'),
    ('92', isa.CPU_BC8183, [PUSH, 0x05], 'r9002 +0', 'register ei'),
    ('A020', isa.CPU_BC8183, [], '+1 +0', 'pair esei'),
    ('E282', isa.CPU_BC8183, [], '+1 +0', 'pair esei'),
    ('C021', isa.CPU_BC8183, [], '+1 +0', 'register ei'),
    ('D821', isa.CPU_BC8183, [], '+1 +0', 'register ei'),
]


class AccessOrderTests(unittest.TestCase):
    """A bus other than the 64 KB `MemBus` sees each access once and in the order it always had."""

    def start(self, code, cpu_name, frame, size=FULL):
        cpu = make_cpu(code, HOME, cpu_name, LogBus(size))
        put(cpu.membus, STACK + 1, frame)
        cpu.membus.log.clear()
        return cpu

    def test_every_form(self):
        seen = set()
        for text, accesses in ACCESSES:
            code = list(bytes.fromhex(text))
            form = isa.form_for_bytes(bytes(code))
            seen.add(form.key)
            for cpu_name in CPUS if form.cpu == isa.CPU_BC8183 else BC8186_ONLY:
                for size in (FULL, FULL + 1):
                    with self.subTest(form=form.syntax, code=text, cpu=cpu_name, size=hex(size)):
                        cpu = self.start(code, cpu_name, FRAMES.get(form.key, []), size)
                        self.assertEqual(step(cpu), ('', ''))
                        self.assertEqual(cpu.membus.text(), accesses)
        self.assertEqual([form.key for form in isa.FORMS if form.key not in seen], [], 'forms without a case')

    def test_other_operands_and_stops(self):
        for text, cpu_name, frame, accesses, stop in OTHER_ACCESSES:
            with self.subTest(code=text, cpu=cpu_name, frame=frame):
                cpu = self.start(list(bytes.fromhex(text)), cpu_name, frame)
                out, err = step(cpu)
                self.assertEqual((out, bool(err)), ('', bool(stop)))
                self.assertIn(stop, err)
                self.assertEqual(cpu.membus.text(), accesses)

    def test_a_call_through_a_number_that_names_no_pair(self):
        frame = '+1 +2 w9000=02 w8fff=40 w8ffe=c0'
        for text in ('A0A0', 'A1A0'):
            for cpu_name in CPUS:
                with self.subTest(code=text, cpu=cpu_name):
                    cpu = self.start(list(bytes.fromhex(text)), cpu_name, [])
                    self.assertRaises(TypeError, step, cpu)
                    # the report of the exception reads the stack afterwards
                    self.assertEqual(cpu.membus.text().split()[:5], frame.split())


class WideBusStackTests(unittest.TestCase):
    """Above 64 KB the stack bounds let SS:SI pass 0xffff: it wraps, as SS holds 8 bits."""

    def test_pop_and_ret_wrap_the_stack_pointer(self):
        for code, stack, frame, target in (
                ([op(isa.OP_POP, DI)], 0xfffe, [PUSH, 0x77], HOME + 1),
                ([op(isa.OP_RET)], 0xfffd, [CALL, 0x12, 0x34], 0x1234),
                ([op(isa.OP_RET)], 0xfffc, [PUSH, 0x12, PUSH, 0x34], 0x1234)):
            for cpu_name in CPUS:
                with self.subTest(code=bytes(code).hex(), stack=hex(stack), cpu=cpu_name):
                    cpu = make_cpu(code, HOME, cpu_name, PlainBus(FULL + 1), stack)
                    for offset, byte in enumerate(frame):
                        cpu.membus.write_byte(stack + 1 + offset, byte)
                    self.assertEqual(step(cpu), ('', ''))
                    self.assertEqual((cpu.pc.get(), cpu.ss.get(), cpu.si.get()), (target, 0, 0))

    def test_a_stopped_pop_puts_the_stack_pointer_back(self):
        cpu = make_cpu([op(isa.OP_POP, isa.REG_EI)], HOME, isa.CPU_BC8183, PlainBus(FULL + 1), 0xfffe)
        self.assertIn('names the bc8186 register ei', step(cpu)[1])
        self.assertEqual((cpu.ss.get(), cpu.si.get()), (0xff, 0xfe))


class StackCheckTests(unittest.TestCase):
    def test_a_stack_access_inside_memory_does_not_call_stack_fault(self):
        def refuse(*args):
            raise AssertionError('called')
        for code, frame in (([op(isa.OP_PSH, CI)], []), ([op(isa.OP_PSH, PC)], []), ([op(isa.OP_POP, DI)], [PUSH, 1]),
                            ([op(isa.OP_CAL, isa.CAL_DIRECT), 0x12, 0x34], []), ([op(isa.OP_RET)], [CALL, 0x12, 0x34]),
                            ([op(isa.OP_RET)], [PUSH, 0x12, PUSH, 0x34])):
            for cpu_name in CPUS:
                for name, bus in BUSES.items():
                    with self.subTest(code=bytes(code).hex(), frame=frame, cpu=cpu_name, bus=name):
                        cpu = make_cpu(code, 0x20, cpu_name, bus())     # a PC that fits a byte
                        put(cpu.membus, STACK + 1, frame)
                        cpu.stack_fault = refuse
                        self.assertEqual(step(cpu), ('', ''))
                        self.assertFalse(cpu.kill)


class SmallBusFaultTests(unittest.TestCase):
    """Memory ends inside or right after the instruction: the stop names PC, on the byte that is not there."""

    # The effect each instruction has had when only the fetch of the NEXT byte faults (none for the others).
    REGS = {'cs': 0x00, 'ci': 0x20, 'ds': 0x00, 'di': 0x30}
    STACK = 0x80
    FILLED = range(0x20, 0x70)          # data, each byte its address + 0x80
    # these read their operands with PC still on their first byte
    PC_STAYS = (FRAME, ADDR, CONST, XSXI, CPL, CPR, FIL)

    def cases(self):
        yield [NOP], CPUS, {}
        yield [op(isa.OP_CLC, isa.ALU_INC)], CPUS, {}           # the ALU runs after the fetch
        yield [op(isa.OP_CLC, isa.ALU_ADD), 1], CPUS, {}
        yield [op(isa.OP_CLC, isa.CLC_REGISTER_FORM), CI << 4], CPUS, {}
        yield [op(isa.OP_MOV_IMM, A), 0x85], CPUS, {A: 0x85, isa.REG_F: 1 << isa.FLAG_NEGATIVE}
        yield [op(isa.OP_MOV_IMM, DI), 0x85], CPUS, {DI: 0x85}
        yield [op(isa.OP_MOV_REG, DI), CI << 4], CPUS, {DI: 0x20}
        yield [op(isa.OP_MOV_REG_MEM, DI), CS << 4], CPUS, {}   # fetches before the load
        yield [op(isa.OP_MOV_MEM_REG, CS), DI << 4], CPUS, {}   # and before the store
        yield [op(isa.OP_JMR, isa.COND_NZ), 5], CPUS, {}
        yield [op(isa.OP_JMP, isa.COND_NZ), CS], CPUS, {}
        yield [op(isa.OP_IN), DI << 4], CPUS, {DI: 0x5A}
        yield [op(isa.OP_OUT, A), 0x41], CPUS, {}
        yield [op(isa.OP_CAL, isa.CAL_DIRECT), 0x00, 0x10], CPUS, {}    # before the frame is written
        yield [op(isa.OP_CAL), CS << 4], CPUS, {}
        yield [CLC16, ALU16['inc'], CS << 4], CPUS, {}
        yield [CLC16, ALU16['add'], CS << 4, 0, 1], CPUS, {}
        yield [JRX, isa.COND_Z << 4, 0x80, 0x10], CPUS, {}      # also for a jump taken
        yield [op(isa.OP_POP, DI)], CPUS, {isa.REG_SI: self.STACK + 2, DI: 0x00}
        yield [ADDR, CS << 4, 0x02], BC8186_ONLY, {CS: 0x82, CI: 0x12}
        yield [ADDR, CS << 4 | isa.FRAME_OFFSET_LONG, 0, 2], BC8186_ONLY, {CS: 0x82, CI: 0x12}
        for condition in (isa.COND_Z, isa.COND_NZ):             # taken or not
            yield [JRX_REG, (condition | isa.JRX_REGISTER_MARK) << 4 | CS], CPUS, {}
        yield [op(isa.OP_IN, isa.IN_REGISTER), DI << 4 | A], CPUS, {DI: 0x5A}
        yield [op(isa.OP_OUT, isa.OUT_REGISTER), A << 4 | CI], CPUS, {}
        yield [XSXI, isa.FRAME_XSXI_SET << 4 | CS], BC8186_ONLY, {isa.REG_XS: 0x00, isa.REG_XI: 0x20}
        yield [XSXI, isa.FRAME_XSXI_GET << 4 | DS], BC8186_ONLY, {DS: 0x82, DI: 0x10}

    def cases_with_state(self):
        """(bytes, CPUs, changed registers, changed memory, registers set before the step)."""
        negative = 1 << isa.FLAG_NEGATIVE
        yield [op(isa.OP_PSH, CI)], CPUS, {isa.REG_SI: self.STACK - 2}, {self.STACK - 1: PUSH, self.STACK: 0x20}, {}
        yield [op(isa.OP_OUT, isa.OUT_REGISTER), CS << 4 | A], CPUS, {isa.REG_F: negative}, {}, {A: 0x85}

        frame = {isa.REG_XS: 0x00, isa.REG_XI: 0x40}
        offsets = (([0x02], isa.FRAME_OFFSET_SHORT, 0x42), ([0x82], isa.FRAME_OFFSET_SHORT, 0x3E),
                   ([0x00, 0x02], isa.FRAME_OFFSET_LONG, 0x42), ([0x80, 0x02], isa.FRAME_OFFSET_LONG, 0x3E),
                   ([CI << 4], isa.FRAME_OFFSET_REG, 0x60), ([CS << 4], isa.FRAME_OFFSET_PAIR, 0x60))
        for offset, kind, at in offsets:
            value = at | 0x80
            for code, after, stored in (
                    ([FRAME, A << 4 | kind], {A: value, isa.REG_F: negative}, {}),
                    ([FRAME, DI << 4 | kind], {DI: value}, {}),
                    ([FRAME, DS << 4 | WORD_LOAD | kind], {DS: value, DI: value + 1}, {}),
                    ([FRAME, DI << 4 | isa.FRAME_STORE | kind], {}, {at: 0x30}),
                    ([FRAME, DS << 4 | WORD_STORE | kind], {}, {at: 0x00, at + 1: 0x30})):
                yield code + offset, BC8186_ONLY, after, stored, frame
            yield [CONST, kind] + offset + [0x77], BC8186_ONLY, {}, {at: 0x77}, frame
            # both bytes of a word constant are read before the first is written
            yield [CONST, isa.FRAME_CONST_WORD << 4 | kind] + offset + [0x12, 0x34], BC8186_ONLY, {}, \
                {at: 0x12, at + 1: 0x34}, frame

        # a block instruction goes on to the next byte when the count is 0, before or after its one byte
        last, none = {isa.REG_ES: 0, isa.REG_EI: 1, A: 0x77}, {isa.REG_ES: 0, isa.REG_EI: 0, A: 0x77}
        for code, after, stored in ((CPL, {CI: 0x21, DI: 0x31}, {0x30: 0xA0}), (CPR, {}, {0x30: 0xA0}),
                                    (FIL, {DI: 0x31}, {0x30: 0x77})):
            yield [code, isa.BLOCK_OPERAND], BC8186_ONLY, {**after, isa.REG_EI: 0}, stored, last
            yield [code, isa.BLOCK_OPERAND], BC8186_ONLY, {}, {}, none

    def test_a_fetch_that_leaves_memory_at_each_byte(self):
        cases = [case + ({}, {}) for case in self.cases()] + list(self.cases_with_state())
        for code, cpus, effect, stored, start in cases:
            for cpu_name in cpus:
                for inside in range(1, len(code) + 1):
                    with self.subTest(code=bytes(code).hex(), cpu=cpu_name, inside=inside, start=start):
                        at = SMALL - inside
                        bus = bc64_mem.MemBus(bc64_env.Environment(False), SMALL)
                        put(bus, self.FILLED.start, [address | 0x80 for address in self.FILLED])
                        cpu = make_cpu(code[:inside], at, cpu_name, bus, self.STACK, self.REGS)
                        for number, value in start.items():
                            cpu.regs[number].set(value)
                        before, memory = registers(cpu), bytearray(contents(bus))
                        out, err = step(cpu)
                        complete = inside == len(code)
                        pc = at if code[0] in self.PC_STAYS and not complete else SMALL
                        self.assertEqual((out, err), (
                            '', 'MEM at {0:04x}: read outside memory at 0x100, CPU stopped\n'.format(pc)))
                        self.assertTrue(cpu.kill)
                        self.assertEqual(cpu.pc.get(), pc)
                        if complete:
                            before.update(effect)
                            if isa.REG_F in effect:
                                before['flags'] = tuple(effect[isa.REG_F] >> flag & 1 for flag in FLAG_NUMBERS)
                            for address, value in stored.items():
                                memory[address] = value
                        self.assertEqual(registers(cpu), before)
                        self.assertEqual(contents(bus), bytes(memory))

    def test_a_jump_out_of_memory_stops_at_its_target(self):
        for code, regs in (([op(isa.OP_JMP, isa.COND_Z | isa.JMP_SHORT), 0x10], {'cs': 0x02}),
                           ([op(isa.OP_JMP, isa.COND_Z), CS], {'cs': 0x02, 'ci': 0x10})):
            for cpu_name in CPUS:
                with self.subTest(code=bytes(code).hex(), cpu=cpu_name):
                    cpu = make_cpu(code, 0x20, cpu_name, bc64_mem.MemBus(None, SMALL), self.STACK, regs)
                    self.assertEqual(step(cpu)[1], 'MEM at 0210: read outside memory at 0x210, CPU stopped\n')
                    self.assertEqual(cpu.pc.get(), 0x0210)

    def test_a_refused_call_target_leaves_the_frame(self):
        cpu = make_cpu([op(isa.OP_CAL, isa.CAL_DIRECT), 0x02, 0x10], 0x20, isa.CPU_BC8183,
                       bc64_mem.MemBus(None, SMALL), self.STACK)
        self.assertEqual(step(cpu)[1], 'MEM at 0210: read outside memory at 0x210, CPU stopped\n')
        self.assertEqual(contents(cpu.membus)[self.STACK - 2:self.STACK + 1], bytes([CALL, 0x00, 0x23]))
        self.assertEqual(cpu.si.get(), self.STACK - 3)

    def test_load_and_store_faults_have_pc_after_the_instruction(self):
        for code, kind in (([op(isa.OP_MOV_REG_MEM, DI), CS << 4], 'read'),
                           ([op(isa.OP_MOV_REG_MEM, A), CS << 4], 'read'),
                           ([op(isa.OP_MOV_MEM_REG, CS), DI << 4], 'write')):
            for cpu_name in CPUS:
                with self.subTest(code=bytes(code).hex(), cpu=cpu_name):
                    cpu = make_cpu(code + [NOP], 0x20, cpu_name, bc64_mem.MemBus(None, SMALL), self.STACK)
                    before, memory = registers(cpu), contents(cpu.membus)
                    self.assertEqual(step(cpu), (
                        '', 'MEM at 0022: {0} outside memory at 0x8040, CPU stopped\n'.format(kind)))
                    self.assertEqual((cpu.pc.get(), cpu.kill), (0x22, True))
                    self.assertEqual((registers(cpu), contents(cpu.membus)), (before, memory))

    def test_frame_access_faults_have_pc_on_the_instruction(self):
        for mode, kind in ((WORD_LOAD, 'read'), (WORD_STORE, 'write'), (0, 'read')):
            with self.subTest(mode=mode):
                cpu = make_cpu([FRAME, CS << 4 | mode, 0x02], 0x20, bus=bc64_mem.MemBus(None, SMALL), stack=self.STACK)
                before, memory = registers(cpu), contents(cpu.membus)
                self.assertEqual(step(cpu)[1], 'MEM at 0020: {0} outside memory at 0x8212, CPU stopped\n'.format(kind))
                self.assertEqual((cpu.pc.get(), registers(cpu), contents(cpu.membus)), (0x20, before, memory))


class PcValueFaultTests(unittest.TestCase):
    """PC is the one register that can hold more than a byte: the bus refuses to store it."""

    def test_psh_pc(self):
        for cpu_name in CPUS:
            for name, bus in BUSES.items():
                with self.subTest(cpu=cpu_name, bus=name):
                    cpu = make_cpu([op(isa.OP_PSH, PC)], HOME, cpu_name, bus())
                    before = registers(cpu)
                    self.assertEqual(step(cpu), (
                        '', 'MEM at 4000: write of 0x4000 at 0x9000 is not a byte, CPU stopped\n'))
                    self.assertEqual((cpu.pc.get(), cpu.kill, registers(cpu)), (HOME, True, before))
                    # the tag is written before the value is refused
                    self.assertEqual(contents(cpu.membus)[STACK - 1:STACK + 1], bytes([PUSH, 0x00]))

    def test_mov_pair_pc(self):
        for cpu_name in CPUS:
            for name, bus in BUSES.items():
                with self.subTest(cpu=cpu_name, bus=name):
                    cpu = make_cpu([op(isa.OP_MOV_MEM_REG, CS), PC << 4], HOME, cpu_name, bus())
                    before, memory = registers(cpu), contents(cpu.membus)
                    self.assertEqual(step(cpu), (
                        '', 'MEM at 4002: write of 0x4002 at 0x8040 is not a byte, CPU stopped\n'))
                    self.assertEqual((cpu.pc.get(), cpu.kill), (HOME + 2, True))
                    self.assertEqual((registers(cpu), contents(cpu.membus)), (before, memory))

    def test_a_pc_that_fits_a_byte_is_stored(self):
        for cpu_name in CPUS:
            with self.subTest(cpu=cpu_name):
                cpu = make_cpu([op(isa.OP_PSH, PC), op(isa.OP_MOV_MEM_REG, CS), PC << 4], 0x20, cpu_name)
                self.assertEqual(step(cpu, 2), ('', ''))
                self.assertEqual(cpu.membus.read_byte(STACK), 0x20)
                self.assertEqual(cpu.membus.read_byte(DATA), 0x23)      # the PC after the `mov`


class PrefetchTests(unittest.TestCase):
    """An instruction overwrites the first byte of the next one."""
    AT = 0x0200
    INC_A = op(isa.OP_CLC, isa.ALU_INC)

    def run_two(self, cpu, length):
        """Step over the store; returns the prefetched byte, the byte in memory, and whether KIL ran next."""
        self.assertEqual(step(cpu), ('', ''))
        self.assertEqual(cpu.pc.get(), self.AT + length)
        seen = cpu.nextbyte, cpu.membus.read_byte(self.AT + length)
        step(cpu)
        return seen + (cpu.kill,)

    def test_mov_to_memory_runs_the_old_byte(self):
        for cpu_name in CPUS:
            for name, bus in BUSES.items():
                with self.subTest(cpu=cpu_name, bus=name):
                    cpu = make_cpu([op(isa.OP_MOV_MEM_REG, CS), DI << 4, self.INC_A], self.AT, cpu_name, bus(),
                                   regs={'cs': 0x02, 'ci': 0x02, 'di': KIL})
                    self.assertEqual(self.run_two(cpu, 2), (self.INC_A, KIL, False))
                    self.assertEqual(cpu.a.get(), 1)

    def test_a_new_slice_after_the_mov_fetches_again(self):
        cpu = make_cpu([op(isa.OP_MOV_MEM_REG, CS), DI << 4, self.INC_A], self.AT,
                       regs={'cs': 0x02, 'ci': 0x02, 'di': KIL})
        step(cpu)
        cpu.inc_pc(0)
        self.assertEqual(cpu.nextbyte, KIL)

    def test_psh_runs_the_new_byte(self):
        for cpu_name in CPUS:
            for name, bus in BUSES.items():
                with self.subTest(cpu=cpu_name, bus=name):
                    cpu = make_cpu([op(isa.OP_PSH, DI), self.INC_A], self.AT, cpu_name, bus(), self.AT + 1,
                                   {'di': KIL})
                    self.assertEqual(self.run_two(cpu, 1), (KIL, KIL, True))
                    self.assertEqual(cpu.a.get(), 0)

    def test_cal_runs_the_new_byte_at_its_target(self):
        for cpu_name in CPUS:
            with self.subTest(cpu=cpu_name):
                # the frame lies on the target: its lowest byte, the tag, is what runs there
                cpu = make_cpu([op(isa.OP_CAL, isa.CAL_DIRECT), 0x90, 0x00], HOME, cpu_name, stack=0x9002)
                step(cpu)
                self.assertEqual((cpu.pc.get(), cpu.nextbyte), (0x9000, CALL))

    def test_a_frame_store_runs_the_new_byte(self):
        for name, bus in BUSES.items():
            for code in ([FRAME, DI << 4 | isa.FRAME_STORE, 0x03],
                         [FRAME, DS << 4 | WORD_STORE, 0x02],
                         [CONST, 0x00, 0x04, KIL]):
                with self.subTest(code=bytes(code).hex(), bus=name):
                    cpu = make_cpu(code + [self.INC_A], self.AT, bus=bus(), regs={'ds': 0x03, 'di': KIL})
                    cpu.xs.set(self.AT >> 8)
                    cpu.xi.set(self.AT & 0xff)
                    self.assertEqual(self.run_two(cpu, len(code)), (KIL, KIL, True))

    def test_floppy_dma_runs_the_new_byte(self):
        drive_type = bc64_io.FloppyDriveV1
        sector = bytes([KIL]) * drive_type.SECTOR_SIZE
        with tempfile.TemporaryDirectory() as folder:
            disc = os.path.join(folder, 'a.bdd')
            with open(disc, 'wb') as handle:
                handle.write(sector.ljust(drive_type.TRACKS * drive_type.SECTORS * drive_type.SECTOR_SIZE, b'\0'))
            for cpu_name in CPUS:
                for code in ([op(isa.OP_OUT, A), 0x00],                         # out #a, 0x00
                             [op(isa.OP_OUT, isa.OUT_REGISTER), A << 4 | DI]):  # out #a, di
                    with self.subTest(code=bytes(code).hex(), cpu=cpu_name):
                        cpu = make_cpu(code + [self.INC_A], self.AT, cpu_name,
                                       regs={'a': drive_type.DEFAULT_IO_PORT, 'di': 0x00})
                        drive = drive_type(bc64_env.Environment(False), cpu.membus)
                        self.addCleanup(drive.eject, 'A')
                        drive.insert('A', disc)
                        cpu.iobus.add_device(drive)
                        for byte in (drive.CMD_CFG, self.AT >> 8, self.AT & 0xff, drive.CMD_READSECT, 0x00):
                            drive.write_byte(byte)
                        # the last byte of the command, the sector number, makes the drive write memory
                        self.assertEqual(self.run_two(cpu, 2), (KIL, KIL, True))
                        self.assertEqual(drive.state, drive.STATE_READY)
                        drive.eject('A')


class DevicePcTests(unittest.TestCase):
    def test_a_device_sees_pc_on_the_second_byte(self):
        for code in ([op(isa.OP_IN), DI << 4], [op(isa.OP_IN, isa.IN_REGISTER), DI << 4 | A],
                     [op(isa.OP_OUT, A), 0x41], [op(isa.OP_OUT, isa.OUT_REGISTER), A << 4 | CI]):
            for cpu_name in CPUS:
                for name, bus in BUSES.items():
                    for at in (HOME, 0xfffe, 0xffff):
                        with self.subTest(code=bytes(code).hex(), cpu=cpu_name, bus=name, at=hex(at)):
                            cpu = make_cpu(code, at, cpu_name, bus())
                            self.assertEqual(step(cpu), ('', ''))
                            self.assertEqual(cpu.port.seen, [(at + 1) & 0xffff])
                            self.assertEqual(cpu.pc.get(), (at + 2) & 0xffff)


class KeyboardRewindTests(unittest.TestCase):
    """`in` without a key: the web machine goes back to the instruction and runs it again later."""

    def machine(self, code, at, name):
        web = WebMachine(None, 0x0123, 0x0456, machine=name)
        put(web.computer.mem, at, code + [KIL])
        cpu = web.computer.cpu
        for index, number in enumerate(sorted(set(cpu.regs) - {PC, isa.REG_F})):
            cpu.regs[number].set(0x31 + index)
        cpu.ci.set(0x00)                                # the port of the register form
        for flag in (isa.FLAG_CARRY, isa.FLAG_NEGATIVE):
            cpu.f.set_flag(flag, 1)
        cpu.f.set(0x5A)                                 # F and the flags differ: neither may be rebuilt
        cpu.pc.set(at)
        cpu.inc_pc(0)
        return web, cpu

    def test_waiting_changes_nothing_and_a_key_goes_on(self):
        forms = ([op(isa.OP_IN), DI << 4], [op(isa.OP_IN, isa.IN_REGISTER), DI << 4 | CI])
        for code in forms:
            for at in (0x0000, HOME, 0xfffd, 0xfffe, 0xffff):
                for name in ('bc64', 'bc64+'):
                    with self.subTest(code=bytes(code).hex(), at=hex(at), machine=name):
                        web, cpu = self.machine(code, at, name)
                        before = registers(cpu), cpu.pc.get(), cpu.nextbyte, contents(cpu.membus)
                        self.assertEqual(before[1:3], (at, code[0]))
                        for _ in range(4):
                            self.assertEqual(web.step(100), ('wait', b''))
                            self.assertEqual(
                                (registers(cpu), cpu.pc.get(), cpu.nextbyte, contents(cpu.membus)), before)
                        web.type_keys(b'k')
                        self.assertEqual(web.step(100), ('halted', b''))
                        self.assertEqual(registers(cpu), {**before[0], DI: ord('k')})
                        self.assertEqual(cpu.pc.get(), (at + 2) & 0xffff)


if __name__ == '__main__':
    unittest.main()
