"""Conditions branch on the CPU flags (#213, C22).

In `if`/`while` a comparison is one 16-bit `sub` and one `jrx` to the false label (no helper call, no word
conversion); `!` negates the jump; a top-level `&&`/`||` jumps on its own flags; anything else keeps the
`mov a, cs` / `or ci` / `jrx z` truth test. Constant-left comparisons are swapped. Value contexts are
unchanged (except the `=`/`!=` constant-left swap, same value).

The shape tests read the generated code; CpuConditionTests assembles the emitted condition code with the
real assembler and runs it on the CPU for a truth table (nothing needs a built disc or ROM).
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from bc_ast import (Context, EXPRESSION_BINARY, EXPRESSION_CONSTANT, EXPRESSION_TERM, EXPRESSION_UNARY,
                    Instruction, emit_condition, emit_condition_jump)
from tests.bc_codegen_tests import CodegenTestCase, main_lines

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..')
ASM_DIR = os.path.join(SRC, 'bc81asmc')

COMPARISONS = ('=', '!=', '<', '<=', '>', '>=')
HELPER_CALLS = ('cal :eq16', 'cal :gt16', 'cal :gteq16')
TRUTH = {
    '=': lambda l, r: l == r,
    '!=': lambda l, r: l != r,
    '<': lambda l, r: l < r,
    '<=': lambda l, r: l <= r,
    '>': lambda l, r: l > r,
    '>=': lambda l, r: l >= r,
}


def jumps(lines):
    return [l for l in lines if l.startswith('jrx ')]


class ConditionShapeTestCase(CodegenTestCase):
    def assertBranchesOnce(self, lines, test):
        '''Exactly one jrx, with the given test, to a label defined after it; no helper call or re-test.'''
        found = jumps(lines)
        self.assertEqual(1, len(found), found)
        self.assertTrue(found[0].startswith('jrx {0}, :'.format(test)), found[0])
        label = found[0].split(':')[1]
        self.assertGreater(lines.index(label + ':'), lines.index(found[0]))
        for call in HELPER_CALLS:
            self.assertNotIn(call, lines)
        self.assertNotIn('mov ci, a', lines)


class TestIfWhileComparisonRegisterForm(ConditionShapeTestCase):
    EXPECTED = {
        # L in dsdi, R in csci (pop di / pop ds after R)
        '=': ('sub dsdi, csci', 'nz'),
        '!=': ('sub dsdi, csci', 'z'),
        '<': ('sub dsdi, csci', 'nc'),
        '>=': ('sub dsdi, csci', 'c'),
        '>': ('sub csci, dsdi', 'nc'),
        '<=': ('sub csci, dsdi', 'c'),
    }

    def test_if_on_two_variables_is_one_sub_and_one_jump(self):
        for oper, (sub, test) in self.EXPECTED.items():
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; word b; a <- 1; b <- 2; if (a {0} b) {{ a <- 3; }} return a; }}'
                                   .format(oper))
                self.assertBranchesOnce(lines, test)
                self.assertContiguous(lines, ['pop di', 'pop ds', sub, jumps(lines)[0]])
                self.assertNotIn('mov a, cs', lines)

    def test_while_on_two_variables_is_one_sub_and_one_exit_jump(self):
        for oper, (sub, test) in self.EXPECTED.items():
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; word b; a <- 1; b <- 2; while (a {0} b) {{ a <- a + 1; }} '
                                   'return a; }}'.format(oper))
                exit_jump = next(l for l in lines if l.startswith('jrx {0}, :'.format(test)))
                self.assertContiguous(lines, [sub, exit_jump])
                start = next(l for l in lines if l.startswith('LABEL') and l.endswith(':'))
                self.assertContiguous(lines, ['xor a', 'jrx z, :' + start[:-1], exit_jump.split(':')[1] + ':'])
                self.assertEqual(2, len(jumps(lines)))
                for call in HELPER_CALLS:
                    self.assertNotIn(call, lines)
                self.assertNotIn('mov ci, a', lines)


class TestConditionImmediateForm(ConditionShapeTestCase):
    def test_numeric_constant_is_immediate_sub(self):
        for oper, sub, test in (('=', 'sub csci, 0x0023', 'nz'), ('!=', 'sub csci, 0x0023', 'z'),
                                ('<', 'sub csci, 0x0023', 'nc'), ('>=', 'sub csci, 0x0023', 'c'),
                                ('>', 'sub csci, 0x0024', 'c'), ('<=', 'sub csci, 0x0024', 'nc')):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (x {0} 0x23) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertBranchesOnce(lines, test)
                self.assertContiguous(lines, [sub, jumps(lines)[0]])
                self.assertNotIn('psh cs', lines)
                self.assertNotIn('mov di, 0x23', lines)

    def test_while_immediate(self):
        lines = main_lines('byte main() { word x; x <- 0; while (x < 10) { x <- x + 1; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0x000a', next(l for l in lines if l.startswith('jrx nc, :'))])
        for call in HELPER_CALLS:
            self.assertNotIn(call, lines)

    def test_char_constant_is_immediate(self):
        lines = main_lines("byte main() { word x; x <- 1; if (x = 'A') { x <- 2; } return x; }")
        self.assertContiguous(lines, ['sub csci, 0x0041', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nz')

    def test_k_plus_one_edge_below_ffff(self):
        lines = main_lines('byte main() { word x; x <- 1; if (x > 0xfffe) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0xffff', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'c')
        lines = main_lines('byte main() { word x; x <- 1; if (x <= 0xfffe) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0xffff', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nc')

    def test_ffff_uses_register_form_for_greater_and_less_equal(self):
        for oper, test in (('>', 'nc'), ('<=', 'c')):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (x {0} 0xffff) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertContiguous(lines, ['mov ds, 0xff', 'mov di, 0xff', 'sub dsdi, csci', jumps(lines)[0]])
                self.assertBranchesOnce(lines, test)
                self.assertNotIn('psh cs', lines)

    def test_ffff_stays_immediate_for_other_operators(self):
        for oper in ('=', '!=', '<', '>='):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (x {0} 0xffff) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertIn('sub csci, 0xffff', lines)

    def test_string_constant_loads_dsdi_and_uses_register_form(self):
        lines = main_lines('byte main() { word x; x <- 1; if (x = "hi") { x <- 2; } return x; }')
        self.assertContiguous(lines, ['mov dsdi, :DATA0002', 'sub csci, dsdi', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nz')
        self.assertNotIn('psh cs', lines)


class TestConditionZeroShortForms(ConditionShapeTestCase):
    def test_zero_keeps_truth_test(self):
        for oper, test in (('=', 'nz'), ('<=', 'nz'), ('!=', 'z'), ('>', 'z')):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (x {0} 0) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertContiguous(lines, ['mov a, cs', 'or ci', jumps(lines)[0]])
                self.assertBranchesOnce(lines, test)
                self.assertFalse(any(l.startswith('sub ') for l in lines))

    def test_greater_equal_zero_never_jumps(self):
        lines = main_lines('byte main() { word x; x <- 1; if (x >= 0) { x <- 2; } return x; }')
        self.assertEqual([], jumps(lines))
        self.assertIn('mov #[xsxi-0x02], 0x0002', lines)

    def test_negated_greater_equal_zero_always_jumps(self):
        lines = main_lines('byte main() { word x; x <- 1; if (!(x >= 0)) { x <- 2; } return x; }')
        self.assertEqual(1, len(jumps(lines)))
        self.assertContiguous(lines, ['xor a', jumps(lines)[0]])

    def test_less_than_zero_general_form(self):
        lines = main_lines('byte main() { word x; x <- 1; if (x < 0) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0x0000', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nc')


class TestConditionNegation(ConditionShapeTestCase):
    def test_not_inverts_comparison_jump(self):
        for oper, test in (('=', 'z'), ('!=', 'nz'), ('<', 'c'), ('>=', 'nc'), ('>', 'nc'), ('<=', 'c')):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (!(x {0} 0x23)) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertBranchesOnce(lines, test)
                self.assertNotIn('and csci, 0x0001', lines)

    def test_double_not_restores_jump(self):
        lines = main_lines('byte main() { word x; x <- 1; if (!!(x = 0x23)) { x <- 2; } return x; }')
        self.assertBranchesOnce(lines, 'nz')
        self.assertContiguous(lines, ['sub csci, 0x0023', jumps(lines)[0]])

    def test_not_of_variable_jumps_on_nz(self):
        lines = main_lines('byte main() { word x; x <- 1; if (!x) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['mov a, cs', 'or ci', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nz')
        self.assertNotIn('mov ci, f', lines)

    def test_not_in_while(self):
        lines = main_lines('byte main() { word x; x <- 0; while (!(x = 5)) { x <- x + 1; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0x0005', next(l for l in lines if l.startswith('jrx z, :'))])


class TestConditionLogic(ConditionShapeTestCase):
    def test_and_jumps_on_its_own_flags(self):
        lines = main_lines('byte main() { word a; word b; a <- 1; b <- 2; if (a && b) { a <- 3; } return a; }')
        self.assertContiguous(lines, ['not a', 'and 0x01', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'z')

    def test_or_jumps_on_its_own_flags(self):
        lines = main_lines('byte main() { word a; word b; a <- 1; b <- 2; if (a || b) { a <- 3; } return a; }')
        self.assertContiguous(lines, ['or csci, dsdi', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'z')
        self.assertNotIn('mov a, cs', lines)

    def test_negated_and_or(self):
        for oper, last in (('&&', 'and 0x01'), ('||', 'or csci, dsdi')):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; word b; a <- 1; b <- 2; if (!(a {0} b)) {{ a <- 3; }} '
                                   'return a; }}'.format(oper))
                self.assertContiguous(lines, [last, jumps(lines)[0]])
                self.assertBranchesOnce(lines, 'nz')

    def test_chain_ending_in_and_keeps_earlier_or_value(self):
        lines = main_lines('byte main() { word a; word b; word c; a <- 1; b <- 2; c <- 3; '
                           'while ((a || b) && c) { a <- 0; } return a; }')
        self.assertSequence(lines, ['or csci, dsdi', 'and 0x01'])
        self.assertContiguous(lines, ['and 0x01', next(l for l in lines if l.startswith('jrx z, :LABEL0003'))])

    def test_comparison_operands_of_and_keep_value_path(self):
        lines = main_lines('byte main() { word a; word b; a <- 1; b <- 2; if ((a = 1) && (b = 2)) { a <- 3; } '
                           'return a; }')
        self.assertEqual(2, lines.count('cal :eq16'))
        self.assertContiguous(lines, ['and 0x01', jumps(lines)[0]])

    def test_value_and_keeps_word_conversion(self):
        lines = main_lines('byte main() { word a; word b; a <- 1; b <- 2; return a && b; }')
        self.assertContiguous(lines, ['not a', 'and 0x01', 'mov cs, 0x00', 'mov ci, a'])


class TestConditionFallback(ConditionShapeTestCase):
    def test_arithmetic_condition_keeps_truth_test(self):
        lines = main_lines('byte main() { word a; a <- 1; if (a + 1) { a <- 2; } return a; }')
        self.assertContiguous(lines, ['add csci, dsdi', 'mov a, cs', 'or ci', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'z')

    def test_chained_comparison_keeps_value_path(self):
        lines = main_lines('byte main() { word a; word b; word c; a <- 1; b <- 2; c <- 3; '
                           'if (a = b = c) { a <- 2; } return a; }')
        self.assertEqual(2, lines.count('cal :eq16'))
        self.assertContiguous(lines, ['mov ci, a', 'mov a, cs', 'or ci', jumps(lines)[0]])

    def test_call_condition_keeps_truth_test(self):
        lines = main_lines('byte f() { return 1; } byte main() { if (f()) { return 2; } return 3; }')
        self.assertContiguous(lines, ['mov a, cs', 'or ci', next(l for l in lines if l.startswith('jrx z, :'))])

    def test_parenthesised_comparison_is_unwrapped(self):
        lines = main_lines('byte main() { word x; x <- 1; if (((x = 7))) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['sub csci, 0x0007', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'nz')


class TestConstantLeftOperand(ConditionShapeTestCase):
    def test_condition_mirrors_operator(self):
        for oper, sub, test in (('=', 'sub csci, 0x0005', 'nz'), ('!=', 'sub csci, 0x0005', 'z'),
                                ('<', 'sub csci, 0x0006', 'c'),      # 5 < x  <=> x > 5
                                ('>', 'sub csci, 0x0005', 'nc'),     # 5 > x  <=> x < 5
                                ('<=', 'sub csci, 0x0005', 'c'),     # 5 <= x <=> x >= 5
                                ('>=', 'sub csci, 0x0006', 'nc')):   # 5 >= x <=> x <= 5
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; if (5 {0} x) {{ x <- 2; }} return x; }}'
                                   .format(oper))
                self.assertContiguous(lines, [sub, jumps(lines)[0]])
                self.assertBranchesOnce(lines, test)
                self.assertNotIn('psh cs', lines)
                self.assertNotIn('pop ds', lines)

    def test_condition_constant_zero_left_uses_short_form(self):
        lines = main_lines('byte main() { word x; x <- 1; if (0 < x) { x <- 2; } return x; }')
        self.assertContiguous(lines, ['mov a, cs', 'or ci', jumps(lines)[0]])
        self.assertBranchesOnce(lines, 'z')

    def test_value_context_equality_swapped_without_stack(self):
        for oper, tail in (('=', ['cal :eq16', 'mov cs, 0x00', 'mov ci, a']),
                           ('!=', ['cal :eq16', 'mov cs, 0x00', 'dec a', 'mov ci, a'])):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; return 5 {0} x; }}'.format(oper))
                self.assertContiguous(lines, ['mov ds, 0x00', 'mov di, 0x05'] + tail)
                self.assertNotIn('psh cs', lines)
                self.assertNotIn('pop ds', lines)

    def test_value_context_zero_left_not_equal_keeps_value(self):
        lines = main_lines('byte main() { word x; x <- 1; return 0 != x; }')
        self.assertContiguous(lines, ['mov ds, 0x00', 'mov di, 0x00', 'cal :eq16', 'mov cs, 0x00', 'dec a',
                                      'mov ci, a'])

    def test_value_context_relational_not_swapped(self):
        for oper in ('<', '<=', '>', '>='):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word x; x <- 1; return 5 {0} x; }}'.format(oper))
                self.assertContiguous(lines, ['mov cs, 0x00', 'mov ci, 0x05', 'psh cs', 'psh ci'])


class TestValueContextUnchanged(CodegenTestCase):
    TAILS = {
        '=': ['pop di', 'pop ds', 'cal :eq16', 'mov cs, 0x00', 'mov ci, a'],
        '!=': ['pop di', 'pop ds', 'cal :eq16', 'mov cs, 0x00', 'dec a', 'mov ci, a'],
        '>=': ['mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs', 'cal :gteq16', 'mov cs, 0x00', 'mov ci, a'],
        '<': ['mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs', 'cal :gteq16', 'dec a', 'mov cs, 0x00', 'mov ci, a'],
        '>': ['mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs', 'cal :gt16', 'mov cs, 0x00', 'mov ci, a'],
        '<=': ['mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs', 'cal :gt16', 'dec a', 'mov cs, 0x00', 'mov ci, a'],
    }

    def test_return_comparison(self):
        for oper, tail in self.TAILS.items():
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; word b; a <- 1; b <- 2; return a {0} b; }}'.format(oper))
                self.assertContiguous(lines, tail)
                self.assertNotIn('jrx', ' '.join(lines))

    def test_assignment_comparison(self):
        for oper, tail in self.TAILS.items():
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; word b; a <- 1; b <- 2; a <- a {0} b; return a; }}'
                                   .format(oper))
                self.assertContiguous(lines, tail)

    def test_argument_comparison(self):
        for oper, tail in self.TAILS.items():
            with self.subTest(oper=oper):
                lines = main_lines('byte f(word v) {{ return v; }} byte main() {{ word a; word b; a <- 1; b <- 2; '
                                   'return f(a {0} b); }}'.format(oper))
                self.assertContiguous(lines, tail)

    def test_value_constant_right_unchanged(self):
        for oper, tail in (('=', ['mov ds, 0x00', 'mov di, 0x23', 'cal :eq16']),
                           ('<', ['mov ds, 0x00', 'mov di, 0x23', 'cal :gteq16', 'dec a']),
                           ('>', ['mov ds, 0x00', 'mov di, 0x23', 'cal :gt16'])):
            with self.subTest(oper=oper):
                lines = main_lines('byte main() {{ word a; a <- 1; return a {0} 0x23; }}'.format(oper))
                self.assertContiguous(lines, tail)


# --- truth table on the CPU -------------------------------------------------------------------------------

ASSEMBLE_ALL = ('import contextlib, io, json, sys, bc81asmc\n'
                'out = []\n'
                'for path in sys.argv[1:]:\n'
                '    text = open(path, encoding="utf8", newline="").read()\n'
                '    with contextlib.redirect_stdout(io.StringIO()):\n'
                '        context = bc81asmc.assemble_text(text, path)\n'
                '    out.append([context.startaddr, bytes(context.bytes).hex()])\n'
                'sys.stdout.write(json.dumps(out))\n')

PROGRAM_AT = 0x2000
MEMSIZE = 0x4000


class Reg(Instruction):
    '''A non-constant operand: loads a value into csci (not seen as a constant by the compiler).'''
    def __init__(self, value):
        self.value16 = value

    def emit(self, context):
        context.emit("""
                {0}""".format(context.load_csci(self.value16)))


def const(value):
    return EXPRESSION_TERM(EXPRESSION_CONSTANT(value))


def compare(left, oper, right):
    return EXPRESSION_BINARY(left, [[oper, right]])


def condition_source(expr):
    '''The condition code + jump; A = 1 on the true path, 0 on the false one.'''
    context = Context()
    test = emit_condition(context, expr)
    emit_condition_jump(context, test, 'false')
    return ('.org 0x{0:04x}\n{1}\n        mov a, 0x01\n        kil\nfalse:  mov a, 0x00\n        kil\n'
            .format(PROGRAM_AT, context.basm.strip('\n')))


VALUES = (0x0000, 0x0001, 0x00ff, 0x0100, 0x1234, 0x1235, 0x8000, 0xffff)
IMMEDIATES = (0x0000, 0x0001, 0x0100, 0x1234, 0x8000, 0xfffe, 0xffff)


def truth_cases():
    '''(name, expr, expected truth) for every condition form.'''
    cases = []
    for oper, truth in TRUTH.items():
        for l in VALUES:
            for r in (0x0000, 0x0001, 0x0100, 0x1234, 0x1235, 0xffff):
                cases.append(('reg {0:04x} {1} {2:04x}'.format(l, oper, r), compare(Reg(l), oper, Reg(r)), truth(l, r)))
                cases.append(('not reg {0:04x} {1} {2:04x}'.format(l, oper, r),
                              EXPRESSION_UNARY('!', compare(Reg(l), oper, Reg(r))), not truth(l, r)))
            for k in IMMEDIATES:
                cases.append(('imm {0:04x} {1} {2:04x}'.format(l, oper, k), compare(Reg(l), oper, const(k)), truth(l, k)))
                cases.append(('not imm {0:04x} {1} {2:04x}'.format(l, oper, k),
                              EXPRESSION_UNARY('!', compare(Reg(l), oper, const(k))), not truth(l, k)))
                cases.append(('left {0:04x} {1} {2:04x}'.format(k, oper, l), compare(const(k), oper, Reg(l)), truth(k, l)))
    for a in (0x0000, 0x0001, 0x0100, 0xffff):
        for b in (0x0000, 0x0001, 0x0100):
            for oper, truth in (('&&', lambda x, y: x != 0 and y != 0), ('||', lambda x, y: x != 0 or y != 0)):
                expr = EXPRESSION_BINARY(Reg(a), [[oper, Reg(b)]])
                cases.append(('{0:04x} {1} {2:04x}'.format(a, oper, b), expr, truth(a, b)))
                cases.append(('not {0:04x} {1} {2:04x}'.format(a, oper, b), EXPRESSION_UNARY('!', expr), not truth(a, b)))
    for v in (0x0000, 0x0001, 0x0100, 0xffff):
        cases.append(('truth {0:04x}'.format(v), Reg(v), v != 0))
        cases.append(('not truth {0:04x}'.format(v), EXPRESSION_UNARY('!', Reg(v)), v == 0))
    return cases


class CpuConditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        cls.cases = truth_cases()
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, (_, expr, _) in enumerate(cls.cases):
                path = os.path.join(tmp, 'c{0}.basm'.format(i))
                with open(path, 'w', encoding='utf8', newline='') as f:
                    f.write(condition_source(expr))
                paths.append(path)
            res = subprocess.run([sys.executable, '-c', ASSEMBLE_ALL] + paths, cwd=ASM_DIR,
                                 capture_output=True, text=True)
        if res.returncode != 0:
            raise AssertionError('assembly failed: ' + res.stdout + res.stderr)
        cls.images = [(start, bytes.fromhex(data)) for start, data in json.loads(res.stdout)]

    def run_image(self, start, data):
        from bc64 import bc64_env, bc64_mem, bc818x_cpu
        env = bc64_env.Environment(False)
        mem = bc64_mem.MemBus(env, MEMSIZE)
        for i, b in enumerate(data):
            mem.write_byte(start + i, b)
        cpu = bc818x_cpu.Bc818x(mem, None, False, cpu='bc8186')
        cpu.pc.set(start)
        with contextlib.redirect_stdout(io.StringIO()):
            cpu.run()
        return cpu.a.get()

    def test_condition_branch_matches_comparison_truth(self):
        for (name, _, expected), (start, data) in zip(self.cases, self.images):
            self.assertEqual(1 if expected else 0, self.run_image(start, data), name)


if __name__ == '__main__':
    unittest.main()
