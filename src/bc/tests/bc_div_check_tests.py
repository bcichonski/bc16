"""Checked division (#136, C23): `/` and `%` with a divisor that may be 0 call the runtime routine divc / modc.

Codegen tests compile B text; the runtime tests assemble runtime.basm fragments with the real ROM and run them on the
CPU headless (no disc, no bdos): a zero divisor ends in the bcOS fatal error 0xfd.
"""
import os
import sys
import unittest

from bc_stdlib import runtime_fragments
from tests.bc_codegen_tests import compile_source
from tests.bc_compare_helpers_flags_tests import DRIVER_AT, MEMSIZE, SRC, assemble_image


def division_lines(expression):
    basm = compile_source('byte main() {{ word x; word y; x = 1; y = 2; x = {0}; return 1; }}'.format(expression))
    start = basm.index(';FUNCTION main\n')
    end = basm.index(';END OF FUNCTION main')
    return [line.strip() for line in basm[start:end].splitlines() if line.strip()]


class CheckedDivisionCodegenTests(unittest.TestCase):
    def test_variable_divisor_calls_the_checked_routine(self):
        for expression, entry, inline in (('x / y', 'divc', 'div csci, dsdi'), ('x % y', 'modc', 'mod csci, dsdi')):
            lines = division_lines(expression)
            self.assertIn('cal :' + entry, lines, expression)
            self.assertNotIn(inline, lines, expression)

    def test_expression_divisor_is_checked(self):
        self.assertIn('cal :divc', division_lines('x / (y + 1)'))
        self.assertIn('cal :modc', division_lines('x % (y - 1)'))

    def test_constant_zero_divisor_is_checked(self):
        self.assertIn('cal :divc', division_lines('x / 0'))
        self.assertIn('cal :modc', division_lines('x % 0'))

    def test_non_zero_constant_char_and_string_divisors_stay_inline(self):
        for expression in ('x / 7', 'x % 16', "x / 'a'", 'x % "ab"', 'x / 0x100'):
            lines = division_lines(expression)
            inline = 'div csci, dsdi' if '/' in expression else 'mod csci, dsdi'
            self.assertIn(inline, lines, expression)
            self.assertNotIn('cal :divc', lines, expression)
            self.assertNotIn('cal :modc', lines, expression)

    def test_other_operators_are_unchanged(self):
        lines = division_lines('x * y + x - y')
        self.assertNotIn('cal :divc', lines)
        self.assertNotIn('cal :modc', lines)

    def test_checked_routine_is_pulled_in_only_when_used(self):
        used = compile_source('byte main() { word x; x = 1; x = x / x; return 1; }')
        self.assertIn('divc:', used)
        self.assertNotIn('modc:', used)
        modded = compile_source('byte main() { word x; x = 1; x = x % x; return 1; }')
        self.assertIn('modc:', modded)
        self.assertNotIn('divc:', modded)
        self.assertIn('fatal:', used)
        unused = compile_source('byte main() { word x; x = 1; x = x / 3; return 1; }')
        self.assertNotIn('divc:', unused)
        self.assertNotIn('divc_zero:', unused)


class CheckedDivisionRuntimeSectionTests(unittest.TestCase):
    def test_section_exports_both_entries_and_raises_0xfd(self):
        fragments = {f.name: f for f in runtime_fragments}
        for entry in ('divc', 'modc'):
            fragment = fragments[entry]
            self.assertIn(entry + ':', fragment.text)
            self.assertIn('0xfd', fragment.text)
            self.assertIn(':fatal', fragment.text)
            self.assertIn('fatal', fragment.deps)
        with open(os.path.join(SRC, 'bc', 'runtime.basm'), encoding='utf8', newline='') as f:
            text = f.read()
        self.assertIn('.global divc', text)
        self.assertIn('.global modc', text)


def driver_source():
    texts = {f.name: f.text for f in runtime_fragments}
    parts = ['.org 0x{0:04x}\n'.format(DRIVER_AT), texts['os_metacall'], texts['fatal'], texts['printhex4'],
             texts['divc'], texts['modc']]
    for entry in ('divc', 'modc'):
        parts.append('run_{0}: cal :{0}\n        kil\n'.format(entry))
    return ''.join(parts)


class CheckedDivisionRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        import bcos_rom  # the ROM text: bcos.basm and its modules joined (D-14)
        cls.rom = assemble_image(bcos_rom.joined_text())
        cls.driver = assemble_image(driver_source())

    def run_entry(self, entry, csci, dsdi):
        from bc64 import bc64_env, bc64_io, bc64_mem, bc818x_cpu

        class Capture(bc64_env.Environment):
            def __init__(self):
                super().__init__(False)
                self.printed = bytearray()

            def write_char(self, byte):
                self.printed.append(byte)

        env = Capture()
        mem = bc64_mem.MemBus(env, MEMSIZE)
        for start, data, _ in (self.rom, self.driver):
            for i, b in enumerate(data):
                mem.write_byte(start + i, b)
        iobus = bc64_io.IOBus()
        iobus.add_device(bc64_io.TerminalPrinter(env))
        cpu = bc818x_cpu.Bc818x(mem, iobus, False, cpu='bc8186')
        cpu.cs.set(csci >> 8)
        cpu.ci.set(csci & 0xff)
        cpu.ds.set(dsdi >> 8)
        cpu.di.set(dsdi & 0xff)
        cpu.pc.set(self.driver[2]['run_' + entry])
        cpu.run()
        return (cpu.cs.get() << 8) | cpu.ci.get(), bytes(env.printed)

    def test_non_zero_divisor_returns_quotient_and_remainder(self):
        for csci, dsdi in ((100, 7), (7, 100), (0, 5), (0xffff, 2), (0x1234, 0x0100), (9, 9)):
            quotient, printed = self.run_entry('divc', csci, dsdi)
            self.assertEqual(quotient, csci // dsdi, (csci, dsdi))
            self.assertEqual(printed, b'')
            remainder, printed = self.run_entry('modc', csci, dsdi)
            self.assertEqual(remainder, csci % dsdi, (csci, dsdi))
            self.assertEqual(printed, b'')

    def test_zero_divisor_stops_with_fatal_error_fd(self):
        for entry in ('divc', 'modc'):
            _, printed = self.run_entry(entry, 1234, 0)
            self.assertIn(b'fatal error', printed, entry)
            self.assertIn(b'FD', printed.upper(), entry)


if __name__ == '__main__':
    unittest.main()
