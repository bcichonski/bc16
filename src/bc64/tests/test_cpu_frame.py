"""The bc8186 frame instructions E3-E6 on a bc8186 CPU (#215 T2, AC-2, D-5).

`mov` with `#[xsxi+o]`: E3 loads and stores bytes and words, E4 gives the address, E5 stores a constant,
E6 moves `xsxi` to and from a pair. Offsets: short and long constants (sign-magnitude, G5), a register
(zero-extended) and a pair (added modulo 64 K); the address wraps at 64 K; a word is big-endian (G6). Only a
load into `a` sets Z/N. An operand that a frame form does not accept stops the CPU cleanly.

Every program is a raw byte list at 0x0000 in a 64 K memory, so addresses can wrap. Nothing is printed.
"""
import contextlib
import io
import unittest

import bc818x_isa
from bc64 import bc8183_cpu
from bc64 import bc64_env
from bc64 import bc64_machine
from bc64 import bc64_mem

MEMSIZE = 0x10000
STEP_LIMIT = 1000
BC8186 = bc818x_isa.CPU_BC8186
FR = bc8183_cpu.FlagsRegister
KIL = 0xF0
BASE = 0x1000           # xsxi in most tests
FLAGS = 0x0A            # C and O set, Z and N clear: a frame op other than a load into `a` keeps them


def make_cpu(code, cpu=BC8186):
    env = bc64_env.Environment(False)
    mem = bc64_mem.MemBus(env, MEMSIZE)
    for i, b in enumerate(code):
        mem.write_byte(i, b)
    return bc8183_cpu.Bc8183(mem, None, False, cpu=cpu)


def set_pair(cpu, name, value):
    high, low = bc818x_isa.pairs_of(BC8186)[name]
    cpu.regs[high].set(value >> 8)
    cpu.regs[low].set(value & 0xff)


def get_pair(cpu, name):
    high, low = bc818x_isa.pairs_of(BC8186)[name]
    return cpu.regs[high].get() << 8 | cpu.regs[low].get()


def set_flags(cpu, value):
    for bit in (FR.ZERO, FR.CARRY, FR.NEGATIVE, FR.OVERFLOW):
        cpu.f.set_flag(bit, value >> bit & 1)


def step(cpu):
    """Run one instruction from PC 0000; returns the stderr text."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        cpu.inc_pc(0)
        cpu.run_next_opcode()
    return err.getvalue()


def frame_cpu(code, xsxi=BASE, memory=None, **pairs):
    cpu = make_cpu(code)
    set_pair(cpu, 'xsxi', xsxi)
    for name, value in pairs.items():
        set_pair(cpu, name, value)
    for addr, value in (memory or {}).items():
        cpu.membus.write_byte(addr, value)
    set_flags(cpu, FLAGS)
    return cpu


class FrameTestBase(unittest.TestCase):
    def run_one(self, cpu, code):
        """Run the frame instruction `code` at 0000: no stop, no message, PC past the form's length."""
        self.assertEqual(step(cpu), '')
        self.assertFalse(cpu.kill)
        form = bc818x_isa.form_for_bytes(bytes(code))
        self.assertEqual(form.cpu, BC8186)
        self.assertEqual(cpu.pc.get(), form.length)
        self.assertEqual(len(code), form.length)


class FrameLoadTests(FrameTestBase):
    def load_ci(self, code, expected_addr, xsxi=BASE, **pairs):
        cpu = frame_cpu(code, xsxi, {expected_addr: 0x5A}, **pairs)
        self.run_one(cpu, code)
        self.assertEqual(cpu.ci.get(), 0x5A)
        self.assertEqual(cpu.f.get(), FLAGS)
        return cpu

    def test_short_offsets_positive_negative_and_zero(self):
        for label, code, addr in (('+5', [0xE3, 0x40, 0x05], BASE + 5),
                                  ('-2', [0xE3, 0x40, 0x82], BASE - 2),
                                  ('+127', [0xE3, 0x40, 0x7F], BASE + 127),
                                  ('-127', [0xE3, 0x40, 0xFF], BASE - 127),
                                  ('0', [0xE3, 0x40, 0x00], BASE),
                                  ('-0', [0xE3, 0x40, 0x80], BASE)):
            with self.subTest(offset=label):
                self.load_ci(code, addr)

    def test_long_offsets_beyond_127(self):
        for label, code, addr in (('+0x0140', [0xE3, 0x41, 0x01, 0x40], BASE + 0x140),
                                  ('-0x0140', [0xE3, 0x41, 0x81, 0x40], BASE - 0x140),
                                  ('+0x0080', [0xE3, 0x41, 0x00, 0x80], BASE + 0x80),
                                  ('-0x7fff', [0xE3, 0x41, 0xFF, 0xFF], (BASE - 0x7FFF) & 0xFFFF)):
            with self.subTest(offset=label):
                self.load_ci(code, addr)

    def test_register_offset_is_zero_extended(self):
        # mov ci, #[xsxi+di] with di = 0x90: +0x90, not a negative offset.
        cpu = frame_cpu([0xE3, 0x42, 0x50], memory={BASE + 0x90: 0x5A})
        cpu.di.set(0x90)
        self.run_one(cpu, [0xE3, 0x42, 0x50])
        self.assertEqual(cpu.ci.get(), 0x5A)

    def test_each_accepted_offset_register(self):
        for name in bc818x_isa.FRAME_REGISTER_NAMES:
            number = bc818x_isa.registers_of(BC8186)[name]
            code = [0xE3, 0x12, number << 4]        # mov a, #[xsxi+r]
            with self.subTest(register=name):
                cpu = frame_cpu(code, memory={BASE + 0x21: 0x33})
                cpu.regs[number].set(0x21)
                self.run_one(cpu, code)
                self.assertEqual(cpu.a.get(), 0x33)

    def test_pair_offset_wraps_as_a_subtraction(self):
        # mov ci, #[xsxi+dsdi] with dsdi = 0xfffe: xsxi - 2.
        self.load_ci([0xE3, 0x43, 0x90], BASE - 2, dsdi=0xFFFE)

    def test_each_accepted_offset_pair(self):
        for name in bc818x_isa.FRAME_PAIR_NAMES:
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            with self.subTest(pair=name):
                self.load_ci([0xE3, 0x43, number << 4], BASE + 0x0123, **{name: 0x0123})

    def test_the_address_wraps_at_64k(self):
        self.load_ci([0xE3, 0x40, 0x20], 0x0010, xsxi=0xFFF0)
        self.load_ci([0xE3, 0x41, 0x81, 0x00], 0xFF10, xsxi=0x0010)

    def test_word_load_is_big_endian(self):
        # mov csci, #[xsxi-0x02]: CS from the byte at the address, CI from the next.
        code = [0xE3, 0x84, 0x82]
        cpu = frame_cpu(code, memory={BASE - 2: 0x12, BASE - 1: 0x34})
        self.run_one(cpu, code)
        self.assertEqual(get_pair(cpu, 'csci'), 0x1234)
        self.assertEqual(cpu.f.get(), FLAGS)

    def test_word_load_into_each_accepted_pair_and_every_offset_kind(self):
        for name in bc818x_isa.FRAME_PAIR_NAMES:
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            for code in ([0xE3, number << 4 | 0x4, 0x10], [0xE3, number << 4 | 0x5, 0x00, 0x10],
                         [0xE3, number << 4 | 0x6, 0x50], [0xE3, number << 4 | 0x7, 0x90]):
                with self.subTest(pair=name, code=bytes(code).hex()):
                    cpu = frame_cpu(code, memory={BASE + 0x10: 0xAB, BASE + 0x11: 0xCD})
                    cpu.di.set(0x10)
                    cpu.ds.set(0x00)
                    self.run_one(cpu, code)
                    self.assertEqual(get_pair(cpu, name), 0xABCD)

    def test_word_load_wraps_its_second_byte_at_64k(self):
        code = [0xE3, 0x84, 0x00]                   # mov csci, #[xsxi+0x00] at 0xffff
        cpu = frame_cpu(code, xsxi=0xFFFF, memory={0xFFFF: 0x77})
        self.run_one(cpu, code)
        self.assertEqual(cpu.cs.get(), 0x77)
        self.assertEqual(cpu.ci.get(), code[0])     # the byte at 0x0000

    def test_a_load_into_a_sets_z_and_n(self):
        for value, z, n in ((0x00, 1, 0), (0x80, 0, 1), (0x41, 0, 0)):
            with self.subTest(value=value):
                code = [0xE3, 0x10, 0x05]           # mov a, #[xsxi+0x05]
                cpu = frame_cpu(code, memory={BASE + 5: value})
                self.run_one(cpu, code)
                self.assertEqual(cpu.a.get(), value)
                self.assertEqual(cpu.f.get_flag(FR.ZERO), bool(z))
                self.assertEqual(cpu.f.get_flag(FR.NEGATIVE), bool(n))
                self.assertTrue(cpu.f.get_flag(FR.CARRY))
                self.assertTrue(cpu.f.get_flag(FR.OVERFLOW))

    def test_a_load_into_another_register_keeps_the_flags(self):
        for name in bc818x_isa.FRAME_REGISTER_NAMES:
            if name == 'a':
                continue
            number = bc818x_isa.registers_of(BC8186)[name]
            code = [0xE3, number << 4, 0x05]
            with self.subTest(register=name):
                cpu = frame_cpu(code, memory={BASE + 5: 0x00})
                cpu.regs[number].set(0x99)
                self.run_one(cpu, code)
                self.assertEqual(cpu.regs[number].get(), 0x00)
                self.assertEqual(cpu.f.get(), FLAGS)


class FrameStoreTests(FrameTestBase):
    def test_byte_store_short_and_leaves_the_neighbours(self):
        code = [0xE3, 0x18, 0x05]                   # mov #[xsxi+0x05], a
        cpu = frame_cpu(code, memory={BASE + 4: 0x11, BASE + 5: 0x22, BASE + 6: 0x33})
        cpu.a.set(0x00)
        self.run_one(cpu, code)
        self.assertEqual([cpu.membus.read_byte(BASE + i) for i in (4, 5, 6)], [0x11, 0x00, 0x33])
        self.assertEqual(cpu.f.get(), FLAGS)

    def test_byte_store_each_offset_kind(self):
        for code, addr in (([0xE3, 0x48, 0x82], BASE - 2),            # mov #[xsxi-0x02], ci
                           ([0xE3, 0x49, 0x02, 0x00], BASE + 0x200),  # mov #[xsxi+0x0200], ci
                           ([0xE3, 0x4A, 0x50], BASE + 0xF0),         # mov #[xsxi+di], ci
                           ([0xE3, 0x4B, 0x90], BASE - 0x10)):        # mov #[xsxi+dsdi], ci
            with self.subTest(code=bytes(code).hex()):
                cpu = frame_cpu(code, dsdi=0xFFF0)
                cpu.di.set(0xF0)
                cpu.ci.set(0xC3)
                self.run_one(cpu, code)
                self.assertEqual(cpu.membus.read_byte(addr), 0xC3)

    def test_word_store_is_big_endian(self):
        # mov #[xsxi+dsdi], esei (E3 6F 90), dsdi = 0x0004.
        code = [0xE3, 0x6F, 0x90]
        cpu = frame_cpu(code, dsdi=0x0004, esei=0xBEEF)
        self.run_one(cpu, code)
        self.assertEqual(cpu.membus.read_byte(BASE + 4), 0xBE)
        self.assertEqual(cpu.membus.read_byte(BASE + 5), 0xEF)
        self.assertEqual(get_pair(cpu, 'esei'), 0xBEEF)
        self.assertEqual(cpu.f.get(), FLAGS)

    def test_word_store_of_each_pair(self):
        for name in bc818x_isa.FRAME_PAIR_NAMES:
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            code = [0xE3, number << 4 | 0xD, 0x00, 0x08]   # mov #[xsxi+0x0008], pp
            with self.subTest(pair=name):
                cpu = frame_cpu(code, **{name: 0x4321})
                self.run_one(cpu, code)
                self.assertEqual(cpu.membus.read_byte(BASE + 8), 0x43)
                self.assertEqual(cpu.membus.read_byte(BASE + 9), 0x21)


class FrameAddressTests(FrameTestBase):
    def test_address_form_sets_the_pair_and_touches_no_memory(self):
        # mov dsdi, [xsxi-0x04] (E4 90 84).
        code = [0xE4, 0x90, 0x84]
        cpu = frame_cpu(code)
        before = bytes(cpu.membus.mem[BASE - 0x10:BASE + 0x10])
        self.run_one(cpu, code)
        self.assertEqual(get_pair(cpu, 'dsdi'), BASE - 4)
        self.assertEqual(bytes(cpu.membus.mem[BASE - 0x10:BASE + 0x10]), before)
        self.assertEqual(cpu.f.get(), FLAGS)

    def test_address_form_each_offset_kind_and_pair(self):
        for name in bc818x_isa.FRAME_PAIR_NAMES:
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            for code, addr in (([0xE4, number << 4, 0x7F], BASE + 0x7F),
                               ([0xE4, number << 4 | 1, 0x90, 0x00], (BASE - 0x1000) & 0xFFFF),
                               ([0xE4, number << 4 | 2, 0x10], BASE + 0xFF),   # a = 0xff
                               ([0xE4, number << 4 | 3, 0x80], BASE + 0x0300)):  # csci = 0x0300
                with self.subTest(pair=name, code=bytes(code).hex()):
                    cpu = frame_cpu(code, csci=0x0300)
                    cpu.a.set(0xFF)
                    self.run_one(cpu, code)
                    self.assertEqual(get_pair(cpu, name), addr)


class FrameConstantTests(FrameTestBase):
    def test_word_constant_store(self):
        # mov #[xsxi+dsdi], 0xffdd (E5 13 90 ff dd).
        code = [0xE5, 0x13, 0x90, 0xFF, 0xDD]
        cpu = frame_cpu(code, dsdi=0x0020)
        self.run_one(cpu, code)
        self.assertEqual(cpu.membus.read_byte(BASE + 0x20), 0xFF)
        self.assertEqual(cpu.membus.read_byte(BASE + 0x21), 0xDD)
        self.assertEqual(cpu.f.get(), FLAGS)

    def test_byte_constant_store_leaves_the_neighbour(self):
        code = [0xE5, 0x00, 0x83, 0x7E]             # mov #[xsxi-0x03], 0x7e
        cpu = frame_cpu(code, memory={BASE - 3: 0x11, BASE - 2: 0x22, BASE - 4: 0x44})
        self.run_one(cpu, code)
        self.assertEqual([cpu.membus.read_byte(BASE - i) for i in (4, 3, 2)], [0x44, 0x7E, 0x22])

    def test_constant_store_each_offset_kind(self):
        for code, addr, stored in (([0xE5, 0x01, 0x01, 0x40, 0x7E], BASE + 0x140, [0x7E]),
                                   ([0xE5, 0x02, 0x50, 0x7E], BASE + 0x80, [0x7E]),
                                   ([0xE5, 0x03, 0x60, 0x7E], BASE - 1, [0x7E]),
                                   ([0xE5, 0x10, 0x05, 0x12, 0x7E], BASE + 5, [0x12, 0x7E]),
                                   ([0xE5, 0x11, 0x81, 0x40, 0x12, 0x7E], BASE - 0x140, [0x12, 0x7E]),
                                   ([0xE5, 0x12, 0x50, 0x12, 0x7E], BASE + 0x80, [0x12, 0x7E])):
            with self.subTest(code=bytes(code).hex()):
                cpu = frame_cpu(code, esei=0xFFFF)
                cpu.di.set(0x80)
                self.run_one(cpu, code)
                self.assertEqual([cpu.membus.read_byte(addr + i) for i in range(len(stored))], stored)


class XsxiMoveTests(FrameTestBase):
    def test_mov_xsxi_pp_and_back_for_each_accepted_pair(self):
        for name in bc818x_isa.FRAME_XSXI_PAIR_NAMES:
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            with self.subTest(pair=name, direction='xsxi <- pp'):
                code = [0xE6, number]
                cpu = frame_cpu(code, xsxi=0x0000, **{name: 0x2468})
                self.run_one(cpu, code)
                self.assertEqual(get_pair(cpu, 'xsxi'), 0x2468)
                self.assertEqual(get_pair(cpu, name), 0x2468)
                self.assertEqual(cpu.f.get(), FLAGS)
            with self.subTest(pair=name, direction='pp <- xsxi'):
                code = [0xE6, 0x10 | number]
                cpu = frame_cpu(code, xsxi=0x1357, **{name: 0x0000})
                self.run_one(cpu, code)
                self.assertEqual(get_pair(cpu, name), 0x1357)
                self.assertEqual(get_pair(cpu, 'xsxi'), 0x1357)
                self.assertEqual(cpu.f.get(), FLAGS)

    def test_mov_xsxi_csci_reference_bytes(self):
        code = [0xE6, 0x08]
        cpu = frame_cpu(code, xsxi=0x0000, csci=0x0ABC)
        self.run_one(cpu, code)
        self.assertEqual(get_pair(cpu, 'xsxi'), 0x0ABC)


class RejectedOperandTests(unittest.TestCase):
    CASES = (
        ('E3 byte data F', [0xE3, 0xB0, 0x05], 0x3, 0xB0),
        ('E3 byte data SI', [0xE3, 0xC8, 0x05], 0x3, 0xC8),
        ('E3 byte data XI', [0xE3, 0x30, 0x05], 0x3, 0x30),
        ('E3 word data sssi', [0xE3, 0xD4, 0x05], 0x3, 0xD4),
        ('E3 word data xsxi', [0xE3, 0x7C, 0x05], 0x3, 0x7C),
        ('E3 word data ci', [0xE3, 0x44, 0x05], 0x3, 0x44),
        ('E3 offset register PC', [0xE3, 0x42, 0xF0], 0x3, 0xF0),
        ('E3 offset register xs', [0xE3, 0x42, 0x70], 0x3, 0x70),
        ('E3 offset register low nibble', [0xE3, 0x42, 0x51], 0x3, 0x51),
        ('E3 offset pair sssi', [0xE3, 0x43, 0xD0], 0x3, 0xD0),
        ('E4 pair af', [0xE4, 0x10, 0x05], 0x4, 0x10),
        ('E4 pair sssi', [0xE4, 0xD0, 0x05], 0x4, 0xD0),
        ('E4 offset kind 4', [0xE4, 0x84, 0x05], 0x4, 0x84),
        ('E5 width 2', [0xE5, 0x20, 0x05, 0x11], 0x5, 0x20),
        ('E5 offset kind 8', [0xE5, 0x08, 0x05, 0x11], 0x5, 0x08),
        ('E6 pair ci', [0xE6, 0x04], 0x6, 0x04),
        ('E6 pair xsxi', [0xE6, 0x07], 0x6, 0x07),
        ('E6 direction 2', [0xE6, 0x28], 0x6, 0x28),
    )

    def test_a_rejected_operand_stops_cleanly(self):
        for label, data, subop, byte in self.CASES:
            with self.subTest(case=label):
                code = [0x14, 0x07] + data + [KIL]           # mov ci, 0x07 first
                cpu = make_cpu(code)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    cpu.inc_pc(0)
                    cpu.run_next_opcode()
                    before = (tuple(reg.get() for _, reg in sorted(cpu.regs.items()) if reg is not cpu.pc),
                              bytes(cpu.membus.mem))
                    cpu.run_next_opcode()
                self.assertTrue(cpu.kill)
                self.assertEqual(cpu.pc.get(), 0x0002)
                after = (tuple(reg.get() for _, reg in sorted(cpu.regs.items()) if reg is not cpu.pc),
                         bytes(cpu.membus.mem))
                self.assertEqual(after, before)
                self.assertEqual(err.getvalue(), 'EXT at 0002: frame sub-opcode 0x%x does not accept the operand '
                                                 'byte %02x, CPU stopped\n' % (subop, byte))

    def test_the_stop_goes_to_the_debug_trace(self):
        cpu = make_cpu([0xE6, 0x04, KIL])
        cpu.debug = True
        logged = []
        cpu.filelog = logged.extend
        with contextlib.redirect_stderr(io.StringIO()):
            cpu.run()
        self.assertTrue(any('EXT at 0000: frame sub-opcode 0x6' in line for line in logged))


class FrameProgramTests(unittest.TestCase):
    """A small frame program on a Bc64 of profile bc64+, end to end (bc64_machine)."""

    PROGRAM = [
        0x18, 0x12,                     # 0000 mov cs, 0x12
        0x14, 0x34,                     # 0002 mov ci, 0x34
        0xE6, 0x0D,                     # 0004 mov xsxi, sssi          (xsxi = 0xfffe)
        0xE3, 0x8C, 0x90,               # 0006 mov #[xsxi-0x10], csci  (0xffee: 12 34)
        0xE5, 0x00, 0x8E, 0x05,         # 0009 mov #[xsxi-0x0E], 0x05  (0xfff0)
        0xE3, 0x10, 0x8E,               # 000d mov a, #[xsxi-0x0E]
        0x50, 0x01,                     # 0010 add a, 0x01
        0xE3, 0x18, 0x8D,               # 0012 mov #[xsxi-0x0D], a     (0xfff1)
        0xE4, 0x90, 0x90,               # 0015 mov dsdi, [xsxi-0x10]
        0xE3, 0x64, 0x90,               # 0018 mov esei, #[xsxi-0x10]
        0x5F, 0xAD, 0x60,               # 001b inc esei
        0xE6, 0x18,                     # 001e mov csci, xsxi
        0xF0,                           # 0020 kil
    ]

    def machine(self, name):
        computer = bc64_machine.Bc64(bc64_env.Environment(False), False, no_floppy=True, machine=name)
        for i, b in enumerate(self.PROGRAM):
            computer.mem.write_byte(i, b)
        computer.write_top_kil()
        return computer

    def test_frame_program_runs_on_bc64_plus(self):
        computer = self.machine('bc64+')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(computer.run(max_instructions=100))
        self.assertEqual(err.getvalue(), '')
        cpu = computer.cpu
        self.assertEqual(cpu.pc.get(), 0x0020)
        self.assertEqual(cpu.a.get(), 0x06)
        self.assertEqual([computer.mem.read_byte(a) for a in range(0xFFEE, 0xFFF2)], [0x12, 0x34, 0x05, 0x06])
        self.assertEqual(get_pair(cpu, 'dsdi'), 0xFFEE)
        self.assertEqual(get_pair(cpu, 'esei'), 0x1235)
        self.assertEqual(get_pair(cpu, 'csci'), 0xFFFE)
        self.assertEqual(get_pair(cpu, 'xsxi'), 0xFFFE)
        self.assertEqual(computer.instructions_executed, 13)

    def test_the_same_program_stops_a_bc64_at_its_first_frame_instruction(self):
        computer = self.machine('bc64')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(computer.run(max_instructions=100))
        self.assertEqual(err.getvalue(), 'mov xsxi, pair at 0004 is a bc8186 instruction; bc8183 CPU stopped\n')
        self.assertEqual(computer.cpu.pc.get(), 0x0004)


if __name__ == '__main__':
    unittest.main()
