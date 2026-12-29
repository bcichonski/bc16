"""The op layer (#131, T1): the op table, each op's template text, the recorded ops of a compile and the
strict switch (every piece of code text goes through an op) over the bdos corpus."""
import contextlib
import glob
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import bc
import bc_ir
from bc_ast import CompilerError, Context, EXPRESSION_CONSTANT, EXPRESSION_TERM, emit_condition, emit_condition_jump
from bc_grammar import program
from tests.bc_tok_corpus_tests import BDOS, LIBRARIES, PROGRAMS


def compile_recorded(source, obj=False, strict=True, defaultdir='.'):
    '''Compiles source in-process with a Context whose strict switch is `strict`; returns (output, context).'''
    contexts = []

    def make_context(*args, **kwargs):
        context = Context(*args, **kwargs)
        context.strict_ops = strict
        contexts.append(context)
        return context

    saved = (bc.codeSegment, bc.heapSegment)
    try:
        with mock.patch.object(bc, 'Context', make_context), contextlib.redirect_stdout(io.StringIO()):
            text = bc.preprocess(source, False, defaultdir, obj=obj)
            output = bc.compile(program.parse(text), False, obj=obj)
    finally:
        bc.codeSegment, bc.heapSegment = saved
    return output, contexts[0]


def function_ops(context, name):
    return next(function['ops'] for function in context.ir_functions if function['name'] == name)


def names(ops):
    return [op for op, _ in ops]


class OpTableTests(unittest.TestCase):
    def test_codes_and_names_are_unique(self):
        codes = [op.code for op in bc_ir._OPS]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(bc_ir.OPS), len(bc_ir._OPS))
        for op in bc_ir._OPS:
            self.assertIs(bc_ir.OPS_BY_CODE[op.code], op)
            self.assertTrue(0 <= op.code <= 0xff)

    def test_codes_of_the_decision_lock(self):
        expected = {'END': 0x00, 'SYM': 0x01, 'SYMA': 0x02, 'LINK': 0x03, 'ADDR': 0x04, 'FUNC': 0x10, 'ENDF': 0x11,
                    'RET': 0x12, 'LDC': 0x20, 'LDCD': 0x21, 'LDS': 0x22, 'LDSD': 0x23, 'LDVB': 0x24, 'LDVW': 0x25,
                    'STVB': 0x26, 'STVW': 0x27, 'PUSH': 0x30, 'POPD': 0x31, 'SWAP': 0x32, 'DIVC': 0x51, 'MODC': 0x52,
                    'GEZ': 0x53, 'NEZ': 0x54, 'GTZ': 0x55, 'ORV': 0x56, 'ANDF': 0x57, 'DEREF': 0x60, 'PEEK': 0x61,
                    'NOT': 0x62, 'INV': 0x63, 'TEST': 0x64, 'CMP': 0x65, 'CMPR': 0x66, 'CMPK': 0x67, 'ENTER': 0x70,
                    'LEAVE': 0x71, 'CALL': 0x72, 'LABEL': 0x80, 'JZ': 0x81, 'JNZ': 0x82, 'JC': 0x83, 'JNC': 0x84,
                    'JMP': 0x85, 'ASMB': 0x90}
        for name, code in expected.items():
            with self.subTest(op=name):
                self.assertEqual(bc_ir.OPS[name].code, code)

    def test_binary_operators_in_tok_order(self):
        order = ['*', '/', '%', '+', '-', '&', '|', '<<', '>>', '<=', '>=', '>', '<', '&&', '||', '=', '!=']
        for index, operator in enumerate(order):
            with self.subTest(operator=operator):
                self.assertEqual(bc_ir.OPS[bc_ir.binary_op(operator)].code, 0x40 + index)

    def test_payload_shapes(self):
        self.assertEqual(bc_ir.OPS['LDVW'].payload, ('s16',))
        self.assertEqual(bc_ir.OPS['FUNC'].payload, ('sym', 'u8'))
        self.assertEqual(bc_ir.OPS['CALL'].payload, ('sym',))
        self.assertEqual(bc_ir.OPS['JZ'].payload, ('label',))
        self.assertEqual(bc_ir.OPS['LDS'].payload, ('str',))
        self.assertEqual(bc_ir.OPS['ASMB'].payload, ('items',))
        self.assertEqual(bc_ir.OPS['ADDR'].payload, ('u8', 'u16'))
        self.assertEqual(bc_ir.OPS['PUSH'].payload, ())


def code(text):
    '''The instruction lines of a template text, stripped.'''
    return [line.strip() for line in text.split('\n') if line.strip()]


class TemplateTests(unittest.TestCase):
    def test_load_word_variable_forms(self):
        self.assertEqual(code(bc_ir.render('LDVW', (-2,))), ['mov csci, #[xsxi-0x02]'])
        self.assertEqual(code(bc_ir.render('LDVW', (4,))), ['mov csci, #[xsxi+0x04]'])
        self.assertEqual(code(bc_ir.render('LDVW', (-5,))), ['mov csci, #[xsxi-0x05]'])
        self.assertEqual(code(bc_ir.render('LDVW', (-126,))), ['mov csci, #[xsxi-0x7e]'])
        self.assertEqual(code(bc_ir.render('LDVW', (-300,))),
                         ['mov ds, 0x01', 'mov di, 0x2c', 'mov a, 0x01', 'cal :stackvarget16'])
        self.assertEqual(code(bc_ir.render('LDVW', (127,))), ['mov csci, #[xsxi+0x7f]'])
        self.assertEqual(code(bc_ir.render('LDVW', (128,))),
                         ['mov ds, 0x00', 'mov di, 0x80', 'xor a', 'cal :stackvarget16'])

    def test_load_byte_variable_forms(self):
        self.assertEqual(code(bc_ir.render('LDVB', (-1,))), ['mov ci, #[xsxi-0x01]', 'mov cs, 0x00'])
        self.assertEqual(code(bc_ir.render('LDVB', (-3,))), ['mov ci, #[xsxi-0x03]', 'mov cs, 0x00'])
        self.assertEqual(code(bc_ir.render('LDVB', (-127,))), ['mov ci, #[xsxi-0x7f]', 'mov cs, 0x00'])
        self.assertEqual(code(bc_ir.render('LDVB', (-128,))),
                         ['mov ds, 0x00', 'mov di, 0x80', 'mov a, 0x01', 'cal :stackvarget8'])

    def test_store_variable_forms(self):
        self.assertEqual(code(bc_ir.render('STVW', (2,))), ['mov #[xsxi+0x02], csci'])
        self.assertEqual(code(bc_ir.render('STVW', (-2,))), ['mov #[xsxi-0x02], csci'])
        self.assertEqual(code(bc_ir.render('STVW', (200,))),
                         ['mov ds, 0x00', 'mov di, 0xc8', 'xor a', 'cal :stackvarset16'])
        self.assertEqual(code(bc_ir.render('STVB', (0,))), ['mov #[xsxi+0x00], ci'])
        self.assertEqual(code(bc_ir.render('STVB', (3,))), ['mov #[xsxi+0x03], ci'])
        self.assertEqual(code(bc_ir.render('STVB', (-400,))),
                         ['mov ds, 0x01', 'mov di, 0x90', 'mov a, 0x01', 'cal :stackvarset8'])

    def test_variable_text_layout_is_the_hosts(self):
        self.assertEqual(bc_ir.render('LDVW', (-2,)), '\n                mov csci, #[xsxi-0x02]')
        self.assertEqual(bc_ir.render('LDVW', (-300,)),
                         '\n            mov ds, 0x01\n                mov di, 0x2c\n            mov a, 0x01'
                         '\n            cal :stackvarget16')

    def test_enter_leave_short_and_long(self):
        self.assertEqual(code(bc_ir.render('ENTER', (6,))), ['mov a, 0x06', 'cal :stackheadrll8'])
        self.assertEqual(code(bc_ir.render('LEAVE', (6,))), ['mov a, 0x86', 'cal :stackheadrll8'])
        self.assertEqual(code(bc_ir.render('ENTER', (126,))), ['mov a, 0x7e', 'cal :stackheadrll8'])
        self.assertEqual(code(bc_ir.render('ENTER', (127,))),
                         ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x7f', 'xor a', 'cal :stackheadroll',
                          'pop ci', 'pop cs'])
        self.assertEqual(code(bc_ir.render('LEAVE', (0x0123,))),
                         ['psh cs', 'psh ci', 'mov cs, 0x01', 'mov ci, 0x23', 'mov a, 0x01', 'cal :stackheadroll',
                          'pop ci', 'pop cs'])
        self.assertEqual(bc_ir.render('ENTER', (0,)), '')
        self.assertEqual(bc_ir.render('LEAVE', (0,)), '')

    def test_binary_operator_templates(self):
        expected = {
            '*': ['mul csci, dsdi'], '/': ['div csci, dsdi'], '%': ['mod csci, dsdi'], '+': ['add csci, dsdi'],
            '-': ['sub csci, dsdi'], '&': ['and csci, dsdi'], '|': ['or csci, dsdi'], '<<': ['shl csci, dsdi'],
            '>>': ['shr csci, dsdi'],
            '<=': ['cal :gt16', 'dec a', 'mov cs, 0x00', 'mov ci, a'],
            '>=': ['cal :gteq16', 'mov cs, 0x00', 'mov ci, a'],
            '>': ['cal :gt16', 'mov cs, 0x00', 'mov ci, a'],
            '<': ['cal :gteq16', 'dec a', 'mov cs, 0x00', 'mov ci, a'],
            '&&': ['mov a, cs', 'or ci', 'mov ci, f', 'mov a, ds', 'or di', 'mov a, f', 'or ci', 'not a', 'and 0x01',
                   'mov cs, 0x00', 'mov ci, a'],
            '||': ['or csci, dsdi'],
            '=': ['cal :eq16', 'mov cs, 0x00', 'mov ci, a'],
            '!=': ['cal :eq16', 'mov cs, 0x00', 'dec a', 'mov ci, a'],
        }
        self.assertEqual(set(expected), {operator for operator, _ in bc_ir.BINARY_OPERATORS})
        for operator, lines in expected.items():
            with self.subTest(operator=operator):
                self.assertEqual(code(bc_ir.render(bc_ir.binary_op(operator))), lines)

    def test_other_templates(self):
        self.assertEqual(code(bc_ir.render('LDC', (0x1234,))), ['mov cs, 0x12', 'mov ci, 0x34'])
        self.assertEqual(code(bc_ir.render('LDCD', (0xfffe,))), ['mov ds, 0xff', 'mov di, 0xfe'])
        self.assertEqual(code(bc_ir.render('LDS', (b'hi',), 'DATA0001')), ['mov csci, :DATA0001'])
        self.assertEqual(code(bc_ir.render('LDSD', (b'hi',), 'S0')), ['mov dsdi, :S0'])
        self.assertEqual(code(bc_ir.render('PUSH')), ['psh cs', 'psh ci'])
        self.assertEqual(code(bc_ir.render('POPD')), ['pop di', 'pop ds'])
        self.assertEqual(code(bc_ir.render('SWAP')), ['mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs'])
        self.assertEqual(code(bc_ir.render('DIVC')), ['cal :divc'])
        self.assertEqual(code(bc_ir.render('MODC')), ['cal :modc'])
        self.assertEqual(code(bc_ir.render('GEZ')), ['mov cs, 0x00', 'mov ci, 0x01'])
        self.assertEqual(bc_ir.render('NEZ'), '')
        self.assertEqual(bc_ir.render('GTZ'), '')
        self.assertEqual(code(bc_ir.render('ORV')), ['mov a, cs', 'or ci', 'mov ci, f', 'not csci', 'and csci, 0x0001'])
        self.assertEqual(code(bc_ir.render('ANDF')),
                         ['mov a, cs', 'or ci', 'mov ci, f', 'mov a, ds', 'or di', 'mov a, f', 'or ci', 'not a', 'and 0x01'])
        self.assertEqual(code(bc_ir.render('DEREF')), ['mov ds, cs', 'mov di, ci', 'cal :peek16'])
        self.assertEqual(code(bc_ir.render('PEEK')), ['cal :peek16'])
        self.assertEqual(code(bc_ir.render('NOT')), ['mov a, cs', 'or  ci', 'mov ci, f', 'and csci, 0x0001'])
        self.assertEqual(code(bc_ir.render('INV')), ['not csci'])
        self.assertEqual(code(bc_ir.render('TEST')), ['mov a, cs', 'or ci'])
        self.assertEqual(code(bc_ir.render('CMP')), ['sub csci, dsdi'])
        self.assertEqual(code(bc_ir.render('CMPR')), ['sub dsdi, csci'])
        self.assertEqual(code(bc_ir.render('CMPK', (0x00ff,))), ['sub csci, 0x00ff'])
        self.assertEqual(code(bc_ir.render('CALL', ('puts',), 'F_puts')), ['cal :F_puts'])
        self.assertEqual(code(bc_ir.render('RET')), ['ret'])
        self.assertEqual(bc_ir.render('FUNC', ('main', 1), 'F_main'), '\nF_main:')
        self.assertEqual(bc_ir.render('ENDF'), '')
        self.assertEqual(bc_ir.render('LABEL', (0,), 'LABEL0003'), '\nLABEL0003:')
        self.assertEqual(code(bc_ir.render('JZ', (0,), 'L0')), ['jrx z, :L0'])
        self.assertEqual(code(bc_ir.render('JNZ', (0,), 'L0')), ['jrx nz, :L0'])
        self.assertEqual(code(bc_ir.render('JC', (0,), 'L0')), ['jrx c, :L0'])
        self.assertEqual(code(bc_ir.render('JNC', (0,), 'L0')), ['jrx nc, :L0'])
        self.assertEqual(code(bc_ir.render('JMP', (0,), 'L0')), ['xor a', 'jrx z, :L0'])
        self.assertEqual(code(bc_ir.render('ASMB', (((0, 0x3e), (1, 'tab'), (2, 'tab'), (3, 'tab')),))),
                         ['.db 0x3e, :tab, hi(:tab), lo(:tab)'])
        self.assertEqual(bc_ir.render('LINK', ('STDIO',)), '#link STDIO\n')
        self.assertEqual(bc_ir.render('ADDR', (1, 0x7000)), '#heap 0x7000\n')

    def test_push_popd_host_layout(self):
        self.assertEqual(bc_ir.render('PUSH'), '\n                psh cs\n                psh ci')
        self.assertEqual(bc_ir.render('PUSH', indent=20), '\n                    psh cs\n                    psh ci')
        self.assertEqual(bc_ir.render('POPD', indent=20), '\n                    pop di\n                    pop ds')


class RecordedOpsTests(unittest.TestCase):
    def test_subtraction_of_two_variables(self):
        _, context = compile_recorded('word f(word a, word b) { return a - b; }\nword main() { return f(1, 2); }')
        ops = function_ops(context, 'f')
        self.assertEqual(ops, [('FUNC', ('f', 1)), ('ENTER', (4,)), ('LDVW', (-4,)), ('PUSH', ()), ('LDVW', (-2,)),
                               ('SWAP', ()), ('BIN -', ()), ('LEAVE', (4,)), ('RET', ()), ('ENDF', ())])

    def test_call_constants_and_strings(self):
        _, context = compile_recorded('word puts(word s);\nword main() { puts("hi"); return 0; }')
        ops = function_ops(context, 'main')
        self.assertEqual(ops, [('FUNC', ('main', 1)), ('LDS', (b'hi',)), ('STVW', (0,)), ('CALL', ('puts',)),
                               ('LDC', (0,)), ('RET', ()), ('ENDF', ())])
        self.assertEqual([function['name'] for function in context.ir_functions], ['main'])
        self.assertEqual(context.ir_functions[0]['label'][:5], 'FMAIN')

    def test_labels_get_ir_numbers_in_allocation_order(self):
        _, context = compile_recorded(
            'word main() { word i; i <- 0; while (i < 3) { if (i = 1) { i <- 5; } else { i <- i + 1; } } return i; }')
        ops = [op for op in function_ops(context, 'main') if op[0] in ('LABEL', 'JZ', 'JNZ', 'JC', 'JNC', 'JMP')]
        self.assertEqual(ops, [('LABEL', (0,)), ('JNC', (1,)), ('JNZ', (2,)), ('JMP', (3,)), ('LABEL', (2,)),
                               ('LABEL', (3,)), ('JMP', (0,)), ('LABEL', (1,))])
        self.assertEqual(list(context.ir_labels.values()), [0, 1, 2, 3])

    def test_zero_forms_and_checked_divide(self):
        _, context = compile_recorded(
            'word main() { word a; word b; a <- 4; b <- a >= 0; b <- a != 0; b <- a > 0; b <- a / b; b <- a % 2;'
            ' return b; }')
        ops = names(function_ops(context, 'main'))
        for name in ('GEZ', 'NEZ', 'GTZ', 'DIVC', 'BIN %'):
            self.assertIn(name, ops)

    def test_conditions(self):
        _, context = compile_recorded(
            'word main() { word a; a <- 4; if (a > 2) { a <- 1; } if (a) { a <- 2; } if (a < 7 && a) { a <- 3; }'
            ' return a; }')
        ops = names(function_ops(context, 'main'))
        self.assertIn('CMPK', ops)
        self.assertIn('TEST', ops)
        self.assertIn('ANDF', ops)

    def test_raw_asm_items(self):
        _, context = compile_recorded('word main() { asm 0x3e, 7, :tab, hi(:tab), lo( :tab ); return 0; }')
        ops = function_ops(context, 'main')
        self.assertIn(('ASMB', (((0, 0x3e), (0, 7), (1, 'tab'), (2, 'tab'), (3, 'tab')),)), ops)

    def test_object_mode_function_flags(self):
        _, context = compile_recorded('#heap 0x7000\nword helper() { return 1; }\nword main() { return helper(); }',
                                      obj=True)
        self.assertEqual([(f['name'], f['label'], f['global']) for f in context.ir_functions],
                         [('helper', 'F_helper', True), ('main', 'F_main', True)])

    def test_local_function_flag(self):
        context = Context(obj=True)
        context.main_functions = {'main'}
        self.assertTrue(context.is_global_function('main'))
        self.assertFalse(context.is_global_function('helper'))

    def test_expression_outside_a_function_is_recorded_loose(self):
        context = Context()
        emit_condition_jump(context, emit_condition(context, EXPRESSION_TERM(EXPRESSION_CONSTANT(5))), 'false')
        self.assertEqual(context.ir_loose, [('LDC', (5,)), ('TEST', ()), ('JZ', (0,))])
        self.assertEqual(context.ir_labels, {'false': 0})


class StrictSwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='irops')
        for path in glob.glob(os.path.join(BDOS, '*.b')) + glob.glob(os.path.join(BDOS, '*.h')):
            shutil.copy(path, cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_strict_rejects_code_text_outside_an_op(self):
        context = Context()
        context.strict_ops = True
        context.emit('\n;a comment\n    ;depth 1: STACKHEAD += 2\n')
        with self.assertRaises(CompilerError):
            context.emit('\n                psh cs')

    def test_strict_off_by_default(self):
        context = Context()
        context.emit('\n                psh cs')
        self.assertEqual(context.basm, '\n                psh cs')

    def source(self, name):
        with open(os.path.join(self.folder, name + '.b'), encoding='utf8') as handle:
            return handle.read()

    def test_corpus_object_mode_strict(self):
        for name in PROGRAMS + LIBRARIES:
            with self.subTest(source=name):
                strict_output, context = compile_recorded(self.source(name), obj=True, defaultdir=self.folder)
                loose_output, _ = compile_recorded(self.source(name), obj=True, strict=False, defaultdir=self.folder)
                self.assertEqual(strict_output, loose_output)
                self.assertEqual(context.ir_loose, [])
                self.assertEqual(len(context.ir_functions), len(context.chunks))
                for function in context.ir_functions:
                    self.assertEqual(function['ops'][0][0], 'FUNC')
                    self.assertEqual(function['ops'][-1][0], 'ENDF')

    def test_corpus_flat_mode_strict(self):
        for name in PROGRAMS:
            with self.subTest(source=name):
                _, context = compile_recorded(self.source(name), defaultdir=self.folder)
                self.assertEqual(context.ir_loose, [])

    def test_text_asm_is_host_only(self):
        contexts = []

        def make_context(*args, **kwargs):
            context = Context(*args, **kwargs)
            context.strict_ops = True
            contexts.append(context)
            return context

        with mock.patch.object(bc, 'Context', make_context), contextlib.redirect_stdout(io.StringIO()):
            text = bc.preprocess('word main() { asm "nop"; return 0; }', False, '.', asm_extensions=True)
            output = bc.compile(program.parse(text), False, asm_extensions=True)
        self.assertIn('nop', output)
        self.assertEqual(contexts[0].text_asm, ['nop'])


if __name__ == '__main__':
    unittest.main()
