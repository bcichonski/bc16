"""C operator precedence, unary scope and the 0/1 value of `||` (B 1.5, #18).

Tightest to loosest: unary `#` `!` `~` > `* / %` > `+ -` > `<< >>` > `< <= > >=` > `= !=` > `&` > `|` > `&&` > `||`,
every binary level left-associative. A unary operator applies to one operand. `||` gives 0/1 where its value is
used, normalised once per chain; the top-level `||` of a condition and a `||` chain that is directly an operand
of `&&`, `||` or `!` keep the raw `or csci, dsdi`.

The grammar tests print the parsed tree fully parenthesised (`shape`); the codegen tests read the generated code;
CpuOrValueTests runs the emitted value code on the CPU.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from bc_ast import (Context, EXPRESSION_BINARY, EXPRESSION_CALL, EXPRESSION_CONSTANT, EXPRESSION_TERM,
                    EXPRESSION_UNARY, VARIABLE_ASSIGNEMENT)
from bc_grammar import expression, statement
from tests.bc_codegen_tests import CodegenTestCase, main_lines
from tests.bc_condition_tests import ASM_DIR, ASSEMBLE_ALL, MEMSIZE, PROGRAM_AT, SRC, Reg

LEVELS = (
    ('*', '/', '%'),
    ('+', '-'),
    ('<<', '>>'),
    ('<', '<=', '>', '>='),
    ('=', '!='),
    ('&',),
    ('|',),
    ('&&',),
    ('||',),
)

OR_VALUE = ['or csci, dsdi', 'mov a, cs', 'or ci', 'mov ci, f', 'not csci', 'and csci, 0x0001']


def shape(node):
    '''The tree as a fully parenthesised string: binary (l op r), unary (op x), terms bare.'''
    if isinstance(node, EXPRESSION_BINARY):
        text = shape(node.operand1)
        for oper, operand in node.arguments:
            text = '({0} {1} {2})'.format(text, oper, shape(operand))
        return text
    if isinstance(node, EXPRESSION_UNARY):
        return '({0}{1})'.format(node.operator, shape(node.operand))
    if isinstance(node, EXPRESSION_TERM):
        return shape(node.term)
    if isinstance(node, EXPRESSION_CONSTANT):
        return str(node.i16)
    if isinstance(node, EXPRESSION_CALL):
        return '{0}({1})'.format(node.function_name, ', '.join(shape(p) for p in node.params))
    if isinstance(node, str):
        return node
    raise AssertionError('unexpected node {0!r}'.format(node))


def parse(text):
    return shape(expression.parse(text))


class TestPrecedenceLevels(unittest.TestCase):
    def test_adjacent_levels_tighter_nests_inside_looser(self):
        for tighter, looser in zip(LEVELS, LEVELS[1:]):
            for t in tighter:
                for l in looser:
                    with self.subTest(tighter=t, looser=l):
                        self.assertEqual('(a {0} (b {1} c))'.format(l, t), parse('a {0} b {1} c'.format(l, t)))
                        self.assertEqual('((a {0} b) {1} c)'.format(t, l), parse('a {0} b {1} c'.format(t, l)))

    def test_unary_binds_tighter_than_factor(self):
        for u in ('#', '!', '~'):
            for f in LEVELS[0]:
                with self.subTest(unary=u, oper=f):
                    self.assertEqual('(({0}a) {1} b)'.format(u, f), parse('{0}a {1} b'.format(u, f)))
                    self.assertEqual('(a {1} ({0}b))'.format(u, f), parse('a {1} {0}b'.format(u, f)))

    def test_every_level_is_left_associative(self):
        for level in LEVELS:
            for o1 in level:
                for o2 in level:
                    with self.subTest(o1=o1, o2=o2):
                        self.assertEqual('((a {0} b) {1} c)'.format(o1, o2), parse('a {0} b {1} c'.format(o1, o2)))

    def test_subtraction_chain(self):
        self.assertEqual('(((a - b) - c) - d)', parse('a - b - c - d'))

    def test_parentheses_override(self):
        self.assertEqual('((a + b) * c)', parse('(a + b) * c'))
        self.assertEqual('((a || b) && c)', parse('(a || b) && c'))

    def test_issue_examples(self):
        self.assertEqual('((a < b) && (c < d))', parse('a < b && c < d'))
        self.assertEqual('(x & (1 = 0))', parse('x & 1 = 0'))
        self.assertEqual('((x & 1) = 0)', parse('(x & 1) = 0'))
        self.assertEqual('(a || (b && c))', parse('a || b && c'))
        self.assertEqual('((hi << 8) | lo)', parse('hi << 8 | lo'))
        self.assertEqual('((hi << 8) | (lo = w))', parse('hi << 8 | lo = w'))


class TestUnaryScope(unittest.TestCase):
    def test_unary_takes_one_operand(self):
        self.assertEqual('((!x) + 1)', parse('!x + 1'))
        self.assertEqual('((#p) + 1)', parse('#p + 1'))
        self.assertEqual('((~x) & y)', parse('~x & y'))
        self.assertEqual('((!x) = 0)', parse('!x = 0'))

    def test_unary_nests(self):
        self.assertEqual('(!(!x))', parse('!!x'))
        self.assertEqual('(#(~x))', parse('#~x'))
        self.assertEqual('(~(#(!p)))', parse('~#!p'))

    def test_unary_of_parenthesised_expression(self):
        self.assertEqual('(!(x + 1))', parse('!(x + 1)'))
        self.assertEqual('(#(p + 1))', parse('#(p + 1)'))

    def test_unary_on_call_and_constant(self):
        self.assertEqual('((#f(a, (b + 1))) + 2)', parse('#f(a, b + 1) + 2'))
        self.assertEqual('((~0) & m)', parse('~0 & m'))


class TestOperatorTokens(unittest.TestCase):
    def test_and_and_bitand(self):
        self.assertEqual('(a && b)', parse('a && b'))
        self.assertEqual('(a && b)', parse('a&&b'))
        self.assertEqual('(a & b)', parse('a & b'))
        self.assertEqual('((a & b) && c)', parse('a&b&&c'))
        self.assertEqual('(a && (b & c))', parse('a && b & c'))

    def test_or_or_and_bitor(self):
        self.assertEqual('(a || b)', parse('a || b'))
        self.assertEqual('(a || b)', parse('a||b'))
        self.assertEqual('(a | b)', parse('a | b'))
        self.assertEqual('(a || (b | c))', parse('a||b|c'))
        self.assertEqual('((a | b) || c)', parse('a | b || c'))

    def test_shift_and_comparison_tokens(self):
        self.assertEqual('((a << b) < c)', parse('a<<b<c'))
        self.assertEqual('((a >> b) >= c)', parse('a >> b >= c'))
        self.assertEqual('((a <= b) != (c > d))', parse('a <= b != c > d'))

    def test_assignment_of_comparison(self):
        node = statement.parse('x <- a < b;')
        self.assertIsInstance(node, VARIABLE_ASSIGNEMENT)
        self.assertEqual('x', node.varname)
        self.assertEqual('(a < b)', shape(node.expr))

    def test_assignment_of_shift_and_le(self):
        node = statement.parse('x <- a <= b << 1;')
        self.assertIsInstance(node, VARIABLE_ASSIGNEMENT)
        self.assertEqual('(a <= (b << 1))', shape(node.expr))


PRELUDE = 'byte f(word v) { return v; } byte main() { word a; word b; word c; word x; a <- 1; b <- 2; c <- 3; '


def or_lines(body):
    return main_lines(PRELUDE + body + ' return x; }')


class TestOrValueCodegen(CodegenTestCase):
    def test_assignment_normalises(self):
        lines = or_lines('x <- a || b;')
        self.assertContiguous(lines, OR_VALUE)

    def test_return_normalises(self):
        lines = main_lines('byte main() { word a; word b; a <- 1; b <- 2; return a || b; }')
        self.assertContiguous(lines, OR_VALUE)

    def test_argument_normalises(self):
        lines = or_lines('x <- f(a || b);')
        self.assertContiguous(lines, OR_VALUE)

    def test_arithmetic_and_comparison_operands_normalise(self):
        for body in ('x <- (a || b) + 1;', 'x <- (a || b) = 1;', 'x <- c < (a || b);'):
            with self.subTest(body=body):
                lines = or_lines(body)
                self.assertContiguous(lines, OR_VALUE)
                self.assertEqual(1, lines.count('not csci'))

    def test_chain_normalised_once(self):
        lines = or_lines('x <- a || b || c;')
        self.assertEqual(2, lines.count('or csci, dsdi'))
        self.assertEqual(1, lines.count('not csci'))
        self.assertContiguous(lines, OR_VALUE)

    def test_parenthesised_or_operand_of_or_normalised_once(self):
        lines = or_lines('x <- (a || b) || c;')
        self.assertEqual(2, lines.count('or csci, dsdi'))
        self.assertEqual(1, lines.count('not csci'))

    def test_bitwise_or_not_normalised(self):
        lines = or_lines('x <- a | b;')
        self.assertIn('or csci, dsdi', lines)
        self.assertNotIn('not csci', lines)

    def test_condition_keeps_raw_or(self):
        for body in ('if (a || b) { x <- 1; }', 'while (a || b || c) { a <- 0; b <- 0; c <- 0; }',
                     'if ((a || b)) { x <- 1; }'):
            with self.subTest(body=body):
                lines = or_lines(body)
                self.assertNotIn('not csci', lines)
                jump = next(l for l in lines if l.startswith('jrx z, :'))
                self.assertContiguous(lines, ['or csci, dsdi', jump])

    def test_operand_of_and_keeps_raw_or(self):
        for body in ('x <- (a || b) && c;', 'x <- c && (a || b);', 'if (c && (a || b)) { x <- 1; }'):
            with self.subTest(body=body):
                lines = or_lines(body)
                self.assertIn('or csci, dsdi', lines)
                self.assertNotIn('not csci', lines)

    def test_operand_of_not_keeps_raw_or(self):
        lines = or_lines('x <- !(a || b);')
        self.assertNotIn('not csci', lines)
        self.assertContiguous(lines, ['or csci, dsdi', 'mov a, cs', 'or  ci', 'mov ci, f', 'and csci, 0x0001'])

    def test_not_in_condition_keeps_raw_or(self):
        lines = or_lines('if (!(a || b)) { x <- 1; }')
        self.assertNotIn('not csci', lines)
        self.assertContiguous(lines, ['or csci, dsdi', next(l for l in lines if l.startswith('jrx nz, :'))])

    def test_and_with_or_operand_inside_value_or(self):
        # a || (b && c): the && is a value 0/1, the || chain is normalised
        lines = or_lines('x <- a || b && c;')
        self.assertSequence(lines, ['and 0x01', 'mov cs, 0x00', 'mov ci, a'] + OR_VALUE)


def value_source(expr):
    '''The value code of expr (result in csci), then kil.'''
    context = Context()
    expr.emit(context)
    return '.org 0x{0:04x}\n{1}\n        kil\n'.format(PROGRAM_AT, context.basm.strip('\n'))


def or_chain(*values):
    return EXPRESSION_BINARY(Reg(values[0]), [['||', Reg(v)] for v in values[1:]])


def value_cases():
    '''(name, expr, expected csci) for || values on the CPU.'''
    cases = []
    vals = (0x0000, 0x0001, 0x0100, 0x8000, 0xffff)
    for a in vals:
        for b in vals:
            cases.append(('{0:04x} || {1:04x}'.format(a, b), or_chain(a, b), 1 if a or b else 0))
            cases.append(('!({0:04x} || {1:04x})'.format(a, b), EXPRESSION_UNARY('!', or_chain(a, b)),
                          0 if a or b else 1))
            for c in (0x0000, 0x0100):
                cases.append(('{0:04x} || {1:04x} || {2:04x}'.format(a, b, c), or_chain(a, b, c),
                              1 if a or b or c else 0))
                cases.append(('({0:04x} || {1:04x}) && {2:04x}'.format(a, b, c),
                              EXPRESSION_BINARY(EXPRESSION_TERM(or_chain(a, b)), [['&&', Reg(c)]]),
                              1 if (a or b) and c else 0))
    return cases


class CpuOrValueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        cls.cases = value_cases()
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, (_, expr, _) in enumerate(cls.cases):
                path = os.path.join(tmp, 'v{0}.basm'.format(i))
                with open(path, 'w', encoding='utf8', newline='') as f:
                    f.write(value_source(expr))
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
        return (cpu.cs.get() << 8) | cpu.ci.get()

    def test_or_values_are_zero_or_one(self):
        for (name, _, expected), (start, data) in zip(self.cases, self.images):
            self.assertEqual(expected, self.run_image(start, data), name)


if __name__ == '__main__':
    unittest.main()
