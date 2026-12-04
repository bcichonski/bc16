'''G16 v2 (#211): the callee moves the frame. A function moves sys_stackhead by its own frame in its
prologue and back before each ret; call sites store the arguments at stackhead + n and cal; a call
nested in another call's arguments is wrapped by the bytes already stored.'''
import unittest

from bc_ast import FUNCTION_DECLARATION
from bc_grammar import program
from tests.bc_codegen_tests import CodegenTestCase, compile_source, function_lines

MOVES = ('cal :stackheadrll8', 'cal :stackheadroll')


def code_lines(source, name):
    '''Instruction lines of one function, comments dropped.'''
    return [line for line in function_lines(compile_source(source), name) if not line.startswith(';')]


def body(lines):
    '''The lines after the label.'''
    return lines[1:]


def moves(lines):
    return [i for i, line in enumerate(lines) if line in MOVES]


def big_function(words):
    decls = ''.join('word v{0}; '.format(i) for i in range(words))
    return ('word f(word n) {{ {0}v0 <- n; v{1} <- n; return v0; }} '
            'byte main() {{ f(1); return 0; }}').format(decls, words - 1)


class TestPrologueEpilogue(CodegenTestCase):
    def test_empty_frame_has_no_prologue_or_epilogue(self):
        lines = code_lines('word f() { return 7; } byte main() { return f(); }', 'f')
        self.assertEqual([], moves(lines))
        self.assertEqual(body(lines), ['mov cs, 0x00', 'mov ci, 0x07', 'ret'])

    def test_empty_frame_falling_off_the_end_is_a_bare_ret(self):
        lines = code_lines('word f() { } byte main() { f(); return 0; }', 'f')
        self.assertEqual(body(lines), ['ret'])

    def test_small_frame_prologue_at_entry_and_epilogue_before_ret(self):
        lines = code_lines('word f(word a, byte b) { word x; x <- a; return x; } '
                           'byte main() { return f(1, 2); }', 'f')
        self.assertEqual(body(lines)[:2], ['mov a, 0x05', 'cal :stackheadrll8'])   # 2 + 1 + 2
        self.assertEqual(lines[-3:], ['mov a, 0x85', 'cal :stackheadrll8', 'ret'])
        self.assertEqual(2, len(moves(lines)))

    def test_falling_off_the_end_gets_the_epilogue(self):
        lines = code_lines('byte f(byte a) { byte b; b <- a; } byte main() { f(1); return 0; }', 'f')
        self.assertEqual(body(lines)[:2], ['mov a, 0x02', 'cal :stackheadrll8'])
        self.assertEqual(lines[-3:], ['mov a, 0x82', 'cal :stackheadrll8', 'ret'])

    def test_frame_counts_locals_declared_in_nested_blocks(self):
        lines = code_lines('byte f(byte a) { if (a) { word w; w <- 1; } else { while (a) { byte c; a <- 0; } } '
                           'byte d; d <- 0; return d; } byte main() { return f(1); }', 'f')
        self.assertEqual(body(lines)[:2], ['mov a, 0x05', 'cal :stackheadrll8'])   # a + w + c + d
        self.assertSequence(lines, ['mov a, 0x84', 'cal :stackvar8st16'])           # w at 1 - 5
        self.assertSequence(lines, ['mov a, 0x81', 'cal :stackvar8gt8', 'mov a, 0x85', 'cal :stackheadrll8', 'ret'])

    def test_every_return_gets_its_own_epilogue(self):
        lines = code_lines('byte f(byte a) { while (a) { if (a) { return 1; } a <- a - 1; } return 2; } '
                           'byte main() { return f(1); }', 'f')
        rets = [i for i, line in enumerate(lines) if line == 'ret']
        self.assertEqual(2, len(rets))
        for i in rets:
            self.assertEqual(lines[i - 2:i], ['mov a, 0x81', 'cal :stackheadrll8'])
        self.assertEqual(3, len(moves(lines)))

    def test_return_value_is_loaded_before_the_epilogue(self):
        lines = code_lines('word f(word a) { return a; } byte main() { return f(1); }', 'f')
        self.assertEqual(lines[-5:], ['mov a, 0x82', 'cal :stackvar8gt16',
                                      'mov a, 0x82', 'cal :stackheadrll8', 'ret'])

    def test_large_frame_uses_long_forms(self):
        lines = code_lines(big_function(70), 'f')        # 2 + 140 = 142 bytes
        self.assertEqual(body(lines)[:8], ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8e',
                                           'xor a', 'cal :stackheadroll', 'pop ci', 'pop cs'])
        # n at 0 - 142 and v0 at 2 - 142: long form, negative
        self.assertSequence(lines, ['mov ds, 0x00', 'mov di, 0x8e', 'mov a, 0x01', 'cal :stackvarget16'])
        self.assertSequence(lines, ['mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarset16'])
        # v69 at 140 - 142: short form
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8st16'])
        self.assertEqual(lines[-9:], ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8e',
                                      'mov a, 0x01', 'cal :stackheadroll', 'pop ci', 'pop cs', 'ret'])
        self.assertEqual(2, len(moves(lines)))

    def test_frame_of_126_bytes_is_the_last_short_form(self):
        lines = code_lines(big_function(62), 'f')        # 2 + 124 = 126 bytes
        self.assertEqual(body(lines)[:2], ['mov a, 0x7e', 'cal :stackheadrll8'])
        lines = code_lines(big_function(63), 'f')        # 128 bytes
        self.assertIn('cal :stackheadroll', body(lines)[:8])

    def test_frame_size_from_declarations(self):
        source = 'word f(word a, byte b) { word x; if (a) { byte y; } } byte main() { return 0; }'
        decl = program.parse(source).functions[0]
        self.assertIsInstance(decl, FUNCTION_DECLARATION)
        data = {'paramstar': False, 'params': [{'type': 'word'}, {'type': 'byte'}]}
        self.assertEqual(6, decl.frame_size(data))
        self.assertEqual(8, decl.frame_size(dict(data, paramstar=True)))   # + the hidden count word


class TestCallSites(CodegenTestCase):
    SOURCE = ('word g(word p) { return p; } '
              'word f(word a, byte b, word c) { return a; } '
              'word v(word fmt) *** { return fmt; } ')

    def test_call_site_stores_arguments_at_positive_offsets_and_does_not_move(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(x, 2, 3); return 0; }', 'main')
        call = lines.index(next(line for line in lines if line.startswith('cal :FF')))
        self.assertSequence(lines[:call], [
            'mov a, 0x82', 'cal :stackvar8gt16', 'mov a, 0x00', 'cal :stackvar8st16',   # x -> +0
            'mov ci, 0x02', 'mov a, 0x02', 'cal :stackvar8st8',                          # 2 -> +2
            'mov ci, 0x03', 'mov a, 0x03', 'cal :stackvar8st16'])                        # 3 -> +3
        self.assertEqual([2, len(lines) - 2], moves(lines))   # prologue and epilogue only

    def test_variadic_call_stores_the_count_word_first(self):
        lines = code_lines(self.SOURCE + 'byte main() { v(1, 2, 3); return 0; }', 'main')
        self.assertSequence(lines, [
            'mov ci, 0x03', 'mov a, 0x00', 'cal :stackvar8st16',     # count word -> +0
            'mov ci, 0x01', 'mov a, 0x02', 'cal :stackvar8st16',     # fmt -> +2
            'mov ci, 0x02', 'mov a, 0x04', 'cal :stackvar8st16',
            'mov ci, 0x03', 'mov a, 0x06', 'cal :stackvar8st16'])
        self.assertEqual([], moves(lines))

    def test_variadic_callee_frame_includes_the_count_word(self):
        lines = code_lines(self.SOURCE + 'byte main() { v(1); return 0; }', 'v')
        self.assertEqual(body(lines)[:2], ['mov a, 0x04', 'cal :stackheadrll8'])
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8gt16'])   # fmt at 2 - 4

    def test_call_as_first_argument_is_not_wrapped(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(g(x), 2, 3); return 0; }', 'main')
        self.assertEqual([2, len(lines) - 2], moves(lines))
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8gt16', 'mov a, 0x00', 'cal :stackvar8st16',
                                    'cal :FG0001', 'mov a, 0x00', 'cal :stackvar8st16'])

    def test_nested_call_is_wrapped_by_the_bytes_already_stored(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(x, 2, g(x)); return 0; }', 'main')
        self.assertSequence(lines, [
            'mov a, 0x00', 'cal :stackvar8st16',              # x -> +0
            'mov a, 0x02', 'cal :stackvar8st8',               # 2 -> +2
            'mov a, 0x03', 'cal :stackheadrll8',              # wrap: stackhead += 3
            'mov a, 0x85', 'cal :stackvar8gt16',              # x at 0 - 2 - 3
            'mov a, 0x00', 'cal :stackvar8st16',              # g's argument -> +0 of the wrap
            'cal :FG0001',
            'mov a, 0x83', 'cal :stackheadrll8',              # unwrap: stackhead -= 3
            'mov a, 0x03', 'cal :stackvar8st16',              # result -> +3
            'cal :FF0002'])
        self.assertEqual(4, len(moves(lines)))

    def test_nested_call_in_variadic_arguments_skips_count_and_format(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; v(5, g(x)); return 0; }', 'main')
        self.assertSequence(lines, [
            'mov a, 0x04', 'cal :stackheadrll8',              # count word + fmt stored
            'mov a, 0x86', 'cal :stackvar8gt16',              # x at 0 - 2 - 4
            'cal :FG0001',
            'mov a, 0x84', 'cal :stackheadrll8',
            'mov a, 0x04', 'cal :stackvar8st16'])

    def test_doubly_nested_calls_shift_by_both_wraps(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(x, 2, f(x, 3, g(x))); return 0; }',
                           'main')
        self.assertSequence(lines, [
            'mov a, 0x03', 'cal :stackheadrll8',              # outer f: 3 bytes stored
            'mov a, 0x85', 'cal :stackvar8gt16',              # x for the inner f
            'mov a, 0x03', 'cal :stackheadrll8',              # inner f: 3 bytes stored
            'mov a, 0x88', 'cal :stackvar8gt16',              # x for g at 0 - 2 - 3 - 3
            'cal :FG0001',
            'mov a, 0x83', 'cal :stackheadrll8',
            'cal :FF0002',
            'mov a, 0x83', 'cal :stackheadrll8'])

    def test_nested_call_in_a_large_frame_uses_the_long_read(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(70))
        lines = code_lines(self.SOURCE + 'byte main() {{ {0}v0 <- 1; f(v0, 2, g(v0)); return 0; }}'.format(decls),
                           'main')
        self.assertSequence(lines, ['mov a, 0x03', 'cal :stackheadrll8',
                                    'mov ds, 0x00', 'mov di, 0x8f', 'mov a, 0x01', 'cal :stackvarget16',
                                    'cal :FG0001', 'mov a, 0x83', 'cal :stackheadrll8'])


class TestRecursion(CodegenTestCase):
    def test_recursive_function_moves_its_own_frame_per_activation(self):
        lines = code_lines('word fact(word n) { if (n < 2) { return 1; } return n * fact(n - 1); } '
                           'byte main() { return fact(5); }', 'fact')
        self.assertEqual(body(lines)[:2], ['mov a, 0x02', 'cal :stackheadrll8'])
        call = lines.index('cal :FFACT0001')
        first_ret = lines.index('ret')
        self.assertNotIn('cal :stackheadrll8', lines[first_ret:call])   # the call site moves nothing
        self.assertSequence(lines[call - 2:call], ['mov a, 0x00', 'cal :stackvar8st16'])
        rets = [i for i, line in enumerate(lines) if line == 'ret']
        for i in rets:
            self.assertEqual(lines[i - 2:i], ['mov a, 0x82', 'cal :stackheadrll8'])
        self.assertEqual(1 + len(rets), len(moves(lines)))


if __name__ == '__main__':
    unittest.main()
