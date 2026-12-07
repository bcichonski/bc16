"""A line break (and blanks) is accepted right after any binary operator (B 1.5, D14, #106); nowhere else."""
import unittest

import parsy

from tests.bc_codegen_tests import compile_source

OPERATORS = ('*', '/', '%', '+', '-', '<<', '>>', '<', '<=', '>', '>=', '=', '!=', '&', '|', '&&', '||')


def program(expr):
    return 'byte f(byte a, byte b) {\n' + expr + '\n}\nbyte main() { return f(1, 2); }'


class TestLineBreakAfterBinaryOperator(unittest.TestCase):
    def assertSameCode(self, one_line, broken):
        self.assertEqual(compile_source(one_line), compile_source(broken))

    def test_every_operator_accepts_a_break_after_it(self):
        for op in OPERATORS:
            with self.subTest(op=op):
                self.assertSameCode(program('return a {0} b;'.format(op)),
                                    program('return a {0}\nb;'.format(op)))

    def test_break_with_trailing_and_leading_blanks(self):
        self.assertSameCode(program('return a + b;'), program('return a +  \t\n   b;'))

    def test_assignment_split_over_lines(self):
        self.assertSameCode(program('byte c; c <- a | b | 4; return c;'),
                            program('byte c; c <- a |\nb |\n4; return c;'))

    def test_condition_split_over_lines(self):
        self.assertSameCode(program('if (a = 1 ||\nb = 2 &&\na != b) { return 1; } return 0;'),
                            program('if (a = 1 || b = 2 && a != b) { return 1; } return 0;'))
        self.assertSameCode(program('while (a <\nb) { a <- a + 1; } return a;'),
                            program('while (a < b) { a <- a + 1; } return a;'))

    def test_break_after_operator_inside_call_arguments(self):
        self.assertSameCode(program('return f(a +\nb, b *\n2);'),
                            program('return f(a + b, b * 2);'))

    def test_chain_of_breaks_in_return(self):
        self.assertSameCode(program('return a +\nb -\n1;'), program('return a + b - 1;'))

    def test_break_before_an_operator_is_a_syntax_error(self):
        with self.assertRaises(parsy.ParseError):
            compile_source(program('return a\n+ b;'))

    def test_break_inside_an_operator_or_after_a_unary_operator_is_a_syntax_error(self):
        for expr in ('return a <\n< b;', 'return a & \n& b;', 'return #\na;', 'return a <\n- b;'):
            with self.subTest(expr=expr):
                with self.assertRaises(parsy.ParseError):
                    compile_source(program(expr))

    def test_break_before_the_assignment_arrow_is_a_syntax_error(self):
        with self.assertRaises(parsy.ParseError):
            compile_source(program('byte c; c\n<- 1; return c;'))


if __name__ == '__main__':
    unittest.main()
