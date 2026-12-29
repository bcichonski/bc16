"""The fetch is inline in the handlers (#303): PC wrap, faults, the prefetch rule and the keyboard rewind.

A handler reads its bytes straight from memory and moves PC once. What a program, a device or a stop can see of
the byte-by-byte fetch before it must stay: every case runs on the 64 KB `MemBus`, most also on a bus that
the CPU only knows by `read_byte` and `write_byte`.
"""
import contextlib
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
