"""Assembler-emitted bc8186 encodings that must stop a bc8183 cleanly, and a frame store that reads its operand
before it writes (#215 T2 rework).

- `jrx t, ei` and `jrx t, xi` (E2 t2 / E2 t3) name a pair by its index register; a bc8183 stops on them, taken or
  not, with the bc8183 stop message instead of a TypeError.
- `div esei, 0x0000` and `mod xsxi, 0x0000`: the zero divisor does not hide the pair a bc8183 lacks.
- `mov #[xsxi+o], 0xHHHH` reads both constant bytes before its first write, which may hit the constant itself.
"""
import contextlib
import io
import unittest

import bc818x_isa
from bc64 import bc818x_cpu
from bc64.tests import test_cpu_bc8186_registers as regs

BC8183 = bc818x_isa.CPU_BC8183
BC8186 = bc818x_isa.CPU_BC8186
FR = bc818x_cpu.FlagsRegister
KIL = regs.KIL
HEAD = [0x14, 0x07]          # mov ci, 0x07: the instruction under test is at 0002
AT = len(HEAD)


def alu16_code(op, pair_name, word):
    group, code = bc818x_isa.ALU16_OPS[op]
    pair = bc818x_isa.pairs_of(BC8186)[pair_name][0]
    return [0x5F, group << 4 | code, pair << 4, word >> 8, word & 0xff]


def jrx_code(test, register_name):
    # E2 (t+8)r, as the assembler emits `jrx t, r`.
    test_nibble = bc818x_isa.CONDITIONS[test] | bc818x_isa.JRX_REGISTER_MARK
    return [0xE2, test_nibble << 4 | bc818x_isa.registers_of(BC8186)[register_name]]


class Bc8183StopGapTests(unittest.TestCase):
    def run_stop(self, data, flags=()):
        cpu = regs.make_cpu(HEAD + data + [KIL], BC8183)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cpu.inc_pc(0)
            cpu.run_next_opcode()
            for flag in flags:
                cpu.f.set_flag(flag, 1)
            before = regs.state(cpu)
            cpu.run_next_opcode()
        return cpu, before, err.getvalue()

    def assert_clean_stop(self, data, what, group, flags=()):
        cpu, before, err = self.run_stop(data, flags)
        self.assertTrue(cpu.kill)
        self.assertEqual(cpu.pc.get(), AT)
        self.assertEqual(cpu.nextbyte, data[0])
        self.assertEqual(regs.state(cpu), before)
        self.assertEqual(err, '%s at %04x names the bc8186 %s; bc8183 CPU stopped\n' % (group, AT, what))

    def test_jrx_with_an_index_register_stops_taken_or_not(self):
        for register, pair in (('ei', 'esei'), ('xi', 'xsxi')):
            for test in ('z', 'nz'):
                with self.subTest(jrx=test + ', ' + register):
                    self.assert_clean_stop(jrx_code(test, register), 'pair ' + pair, 'EXT', flags=(FR.ZERO,))

    def test_div_and_mod_by_zero_still_stop_on_a_bc8186_pair(self):
        for op, pair in (('div', 'esei'), ('mod', 'xsxi')):
            with self.subTest(op=op, pair=pair):
                self.assert_clean_stop(alu16_code(op, pair, 0x0000), 'pair ' + pair, 'CLC')

    def test_div_and_mod_by_zero_on_a_bc8183_pair_set_overflow_as_before(self):
        for op in ('div', 'mod'):
            with self.subTest(op=op):
                cpu = regs.make_cpu(alu16_code(op, 'dsdi', 0x0000) + [KIL], BC8183)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.f.get_flag(FR.OVERFLOW), 1)


def index_number(pair_name):
    # The index register's number, which selects the pair in a pair field on a bc8186.
    return bc818x_isa.pairs_of(BC8186)[pair_name][1]


def alias_cases(pair_name):
    """(label, bytes, group, flags) for each pair-field form, the field holding the pair's index number."""
    p = index_number(pair_name)
    z = bc818x_isa.CONDITIONS['z']
    cases = [
        ('cal', [0xA0, p << 4], 'CAL', ()),
        ('jmp z taken', [bc818x_isa.OP_JMP << 4 | z, p], 'JMP', (FR.ZERO,)),
        ('mov a, #pair', [bc818x_isa.OP_MOV_REG_MEM << 4 | bc818x_isa.REG_A, p << 4], 'MOV', ()),
        ('mov #pair, a', [bc818x_isa.OP_MOV_MEM_REG << 4 | p, bc818x_isa.REG_A << 4], 'MOV', ()),
    ]
    for op in bc818x_isa.ALU16_UNARY_OP_NAMES:
        group, code = bc818x_isa.ALU16_OPS[op]
        cases.append((op, [0x5F, group << 4 | code, p << 4], 'CLC', ()))
    for op in ('add', 'div', 'shl', 'xor'):
        group, code = bc818x_isa.ALU16_OPS[op]
        cases.append((op + ' immediate', [0x5F, group << 4 | code, p << 4, 0x12, 0x34], 'CLC', ()))
        cases.append((op + ' register form',
                      [0x5F, group << 4 | code | bc818x_isa.ALU16_REGISTER_FORM, p << 4], 'CLC', ()))
    return cases


class Bc8183PairAliasStopTests(unittest.TestCase):
    """A pair field holding the index number of a bc8186 pair (2 = esei, 3 = xsxi) stops a bc8183 cleanly."""

    run_stop = Bc8183StopGapTests.run_stop
    assert_clean_stop = Bc8183StopGapTests.assert_clean_stop

    def test_each_pair_field_form_with_an_index_number_stops_cleanly(self):
        for pair in ('esei', 'xsxi'):
            for label, data, group, flags in alias_cases(pair):
                with self.subTest(pair=pair, case=label):
                    self.assert_clean_stop(data, 'pair ' + pair, group, flags=flags)

    def test_cal_through_an_index_number_pushes_no_frame(self):
        cpu, before, err = self.run_stop([0xA0, index_number('esei') << 4])
        self.assertTrue(cpu.kill)
        self.assertEqual(regs.state(cpu), before)
        self.assertIn('CAL at 0002 names the bc8186 pair esei', err)

    def test_a_jmp_not_taken_falls_through_on_an_index_number(self):
        # As before #215 (test_cpu_control pins jmp c, 0x03 not taken); the segment numbers 6 and 7 still stop.
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair=pair):
                code = [bc818x_isa.OP_JMP << 4 | bc818x_isa.CONDITIONS['nz'], index_number(pair), 0x15, 0x44, KIL]
                cpu = regs.make_cpu(code, BC8183)
                cpu.f.set_flag(FR.ZERO, 1)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.di.get(), 0x44)
                self.assertEqual(cpu.pc.get(), 4)


class Bc8186CounterpartTests(unittest.TestCase):
    def test_jrx_with_an_index_register_jumps_on_a_bc8186(self):
        for register, pair in (('ei', 'esei'), ('xi', 'xsxi')):
            with self.subTest(register=register):
                cpu = regs.make_cpu(jrx_code('z', register) + [KIL] + [0x00] * 8 + [KIL], BC8186)
                regs.set_pair(cpu, pair, 0x000A)
                cpu.f.set_flag(FR.ZERO, 1)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.pc.get(), 0x000B)

    def test_div_and_mod_by_zero_set_overflow_on_a_bc8186_pair(self):
        for op, pair in (('div', 'esei'), ('mod', 'xsxi')):
            with self.subTest(op=op):
                cpu = regs.make_cpu(alu16_code(op, pair, 0x0000) + [KIL], BC8186)
                regs.set_pair(cpu, pair, 0x1234)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.f.get_flag(FR.OVERFLOW), 1)
                self.assertEqual(regs.get_pair(cpu, pair), 0x1234)

    def test_word_constant_store_over_its_own_operand_stores_the_whole_constant(self):
        # mov #[xsxi+0x00], 0x1234 (E5 10 00 12 34) at 0000 with xsxi = 0004: the first write hits the 34.
        cpu = regs.make_cpu([0xE5, 0x10, 0x00, 0x12, 0x34], BC8186)
        regs.set_pair(cpu, 'xsxi', 0x0004)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cpu.inc_pc(0)
            cpu.run_next_opcode()
        self.assertEqual(err.getvalue(), '')
        self.assertFalse(cpu.kill)
        self.assertEqual((cpu.membus.read_byte(4), cpu.membus.read_byte(5)), (0x12, 0x34))
        self.assertEqual(cpu.pc.get(), 5)


class Bc8186PairAliasTests(unittest.TestCase):
    def test_cal_through_an_index_number_calls_the_pair_on_a_bc8186(self):
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair=pair):
                cpu = regs.make_cpu([0xA0, index_number(pair) << 4, KIL] + [0x00] * 5 + [KIL], BC8186)
                regs.set_pair(cpu, pair, 0x0008)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.pc.get(), 0x0008)

    def test_mov_through_an_index_number_reads_the_pair_on_a_bc8186(self):
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair=pair):
                cpu = regs.make_cpu([0x31, index_number(pair) << 4, KIL, 0x5A], BC8186)
                regs.set_pair(cpu, pair, 0x0003)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(cpu.a.get(), 0x5A)


def alu16_forms(pair_number):
    """(label, bytes) for the one-pair and immediate 16-bit ALU forms with `pair_number` in the pair field.

    The register form has no implied second pair for `esei`/`xsxi` (D-9), so it is not one of them."""
    forms = []
    for op, (group, code) in bc818x_isa.ALU16_OPS.items():
        if op in bc818x_isa.ALU16_UNARY_OP_NAMES:
            forms.append((op, [0x5F, group << 4 | code, pair_number << 4]))
            continue
        forms.append((op + ' immediate', [0x5F, group << 4 | code, pair_number << 4, 0x00, 0x03]))
    return forms


class Alu16RegisterPairTests(unittest.TestCase):
    """The register form derives its second pair from the first on both CPUs (#315)."""

    def check_stop(self, model, code, operand, message):
        cpu = regs.make_cpu(HEAD + [0x5F, code, operand, KIL], model)
        cpu.inc_pc(0)
        cpu.run_next_opcode()
        cpu.f.set_flag(FR.CARRY, 1)
        before = regs.state(cpu)
        logged = []
        cpu.debug = True
        cpu.filelog = logged.extend
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cpu.run_next_opcode()
        self.assertTrue(cpu.kill)
        self.assertEqual((cpu.pc.get(), cpu.nextbyte), (AT, 0x5F))
        self.assertEqual(regs.state(cpu), before)
        self.assertTrue(cpu.f.get_flag(FR.CARRY))
        self.assertEqual(err.getvalue(), message + '\n')
        self.assertEqual(logged.count(message + '\n'), 1)

    def test_pairs_without_a_partner_stop_on_the_instruction(self):
        for op in bc818x_isa.ALU16_BINARY_OP_NAMES:
            code = bc818x_isa.ALU16_CODES[op] | bc818x_isa.ALU16_REGISTER_FORM
            for pair, numbers in bc818x_isa.BC8186_PAIRS.items():
                for p in numbers:
                    with self.subTest(op=op, p=p):
                        operand = p << 4 | bc818x_isa.REG_CS
                        self.check_stop(BC8183, code, operand,
                                        f'CLC at {AT:04x} names the bc8186 pair {pair}; bc8183 CPU stopped')
                        self.check_stop(BC8186, code, operand,
                                        f'CLC at {AT:04x}: no implied second pair for {pair}, CPU stopped')

    def test_reserved_pair_field_and_unknown_code(self):
        self.check_stop(BC8186, 0xA8, 0x08, 'CLC at 0002: no implied second pair for pair number 0, CPU stopped')
        self.check_stop(BC8186, 0xAF, 0x68, 'CLC at 0002: unknown 16-bit ALU code 5f af, CPU stopped')

    def test_fast_loop_stops_before_the_next_instruction(self):
        cpu = regs.make_cpu([0x5F, 0xA8, 0x68] + HEAD + [KIL], BC8186)
        before = regs.state(cpu)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(cpu.run_slice(3))
        self.assertEqual((cpu.executed, cpu.pc.get(), cpu.nextbyte), (1, 0, 0x5F))
        self.assertEqual(regs.state(cpu), before)
        self.assertEqual(err.getvalue(), 'CLC at 0000: no implied second pair for esei, CPU stopped\n')

    def test_second_nibble_is_still_ignored(self):
        # 5F A8 86 adds dsdi to csci even when the CPU has esei.
        for model in (BC8183, BC8186):
            with self.subTest(cpu=model):
                cpu = regs.make_cpu([0x5F, 0xA8, 0x86, KIL], model)
                regs.set_pair(cpu, 'csci', 0x1234)
                regs.set_pair(cpu, 'dsdi', 0x0001)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(regs.get_pair(cpu, 'csci'), 0x1235)


class Bc8186Alu16PairAliasTests(unittest.TestCase):
    """On a bc8186 a 16-bit ALU op on `esei`/`xsxi` gives the same result whether the pair field holds the
    segment number (6/7) or the index number (2/3)."""

    def run_form(self, code, pair):
        cpu = regs.make_cpu(code + [KIL], BC8186)
        regs.set_pair(cpu, 'esei', 0x0102)
        regs.set_pair(cpu, 'xsxi', 0x0304)
        regs.set_pair(cpu, pair, 0x1234)
        err = regs.run_cpu(cpu)
        # The registers and PC only: the memory holds the code, whose pair byte differs.
        return err, regs.state(cpu)[0], cpu.pc.get()

    def test_each_alu16_form_on_an_index_number_matches_the_segment_number(self):
        for pair in ('esei', 'xsxi'):
            segment = bc818x_isa.pairs_of(BC8186)[pair][0]
            by_index = dict(alu16_forms(index_number(pair)))
            for label, code in alu16_forms(segment):
                with self.subTest(pair=pair, form=label):
                    self.assertEqual(self.run_form(by_index[label], pair), self.run_form(code, pair))

    def test_inc_through_an_index_number_writes_the_pair(self):
        # 5F AD 20 / 5F AD 30: inc esei / inc xsxi by the index number.
        group, code = bc818x_isa.ALU16_OPS['inc']
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair=pair):
                cpu = regs.make_cpu([0x5F, group << 4 | code, index_number(pair) << 4, KIL], BC8186)
                regs.set_pair(cpu, pair, 0x12FF)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(regs.get_pair(cpu, pair), 0x1300)
                self.assertEqual(cpu.pc.get(), 3)

    def test_add_immediate_through_an_index_number_writes_the_pair(self):
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair=pair):
                code = alu16_code('add', pair, 0x0101)
                code[2] = index_number(pair) << 4
                cpu = regs.make_cpu(code + [KIL], BC8186)
                regs.set_pair(cpu, pair, 0x1234)
                self.assertEqual(regs.run_cpu(cpu), '')
                self.assertEqual(regs.get_pair(cpu, pair), 0x1335)

if __name__ == '__main__':
    unittest.main()
