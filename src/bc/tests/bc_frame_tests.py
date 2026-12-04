'''G16 v2 (#211): the callee moves the frame. A function moves sys_stackhead by its own frame in its
prologue and back before each ret; call sites store the arguments at stackhead + n and cal; a call
nested in another call's arguments is wrapped by the bytes already stored.'''
import contextlib
import io
import unittest
from unittest import mock

from bc_ast import FUNCTION_DECLARATION, SHORT_VAR_ENTRIES, CompilerError, Context, UndeclaredVariableError, short_var_entry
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
        # #212: w and c are in disjoint blocks and d comes after both, so all three share one slot
        self.assertEqual(body(lines)[:2], ['mov a, 0x03', 'cal :stackheadrll8'])   # a + max(w, c, d)
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8st16'])           # w at 1 - 3
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8gt8', 'mov a, 0x83', 'cal :stackheadrll8', 'ret'])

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
        self.assertEqual(lines[-4:], ['cal :vg16_m2',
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
            'cal :vg16_m2', 'cal :vs16_0',                                              # x -> +0
            'mov ci, 0x02', 'cal :vs8_2',                                                # 2 -> +2
            'mov ci, 0x03', 'mov a, 0x03', 'cal :stackvar8st16'])                        # 3 -> +3
        self.assertEqual([2, len(lines) - 2], moves(lines))   # prologue and epilogue only

    def test_variadic_call_stores_the_count_word_first(self):
        lines = code_lines(self.SOURCE + 'byte main() { v(1, 2, 3); return 0; }', 'main')
        self.assertSequence(lines, [
            'mov ci, 0x03', 'cal :vs16_0',                           # count word -> +0
            'mov ci, 0x01', 'cal :vs16_2',                           # fmt -> +2
            'mov ci, 0x02', 'mov a, 0x04', 'cal :stackvar8st16',
            'mov ci, 0x03', 'mov a, 0x06', 'cal :stackvar8st16'])
        self.assertEqual([], moves(lines))

    def test_variadic_callee_frame_includes_the_count_word(self):
        lines = code_lines(self.SOURCE + 'byte main() { v(1); return 0; }', 'v')
        self.assertEqual(body(lines)[:2], ['mov a, 0x04', 'cal :stackheadrll8'])
        self.assertSequence(lines, ['cal :vg16_m2'])                        # fmt at 2 - 4

    def test_call_as_first_argument_is_not_wrapped(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(g(x), 2, 3); return 0; }', 'main')
        self.assertEqual([2, len(lines) - 2], moves(lines))
        self.assertSequence(lines, ['cal :vg16_m2', 'cal :vs16_0',
                                    'cal :FG0001', 'cal :vs16_0'])

    def test_nested_call_is_wrapped_by_the_bytes_already_stored(self):
        lines = code_lines(self.SOURCE + 'byte main() { word x; x <- 1; f(x, 2, g(x)); return 0; }', 'main')
        self.assertSequence(lines, [
            'cal :vs16_0',                                    # x -> +0
            'cal :vs8_2',                                     # 2 -> +2
            'mov a, 0x03', 'cal :stackheadrll8',              # wrap: stackhead += 3
            'mov a, 0x85', 'cal :stackvar8gt16',              # x at 0 - 2 - 3
            'cal :vs16_0',                                    # g's argument -> +0 of the wrap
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
        self.assertSequence(lines[call - 2:call], ['cal :vs16_0'])
        rets = [i for i, line in enumerate(lines) if line == 'ret']
        for i in rets:
            self.assertEqual(lines[i - 2:i], ['mov a, 0x82', 'cal :stackheadrll8'])
        self.assertEqual(1 + len(rets), len(moves(lines)))



ACCESS = {'cal :stackvar8st8': 'st', 'cal :stackvar8st16': 'st', 'cal :stackvar8gt8': 'gt', 'cal :stackvar8gt16': 'gt'}


# #214: the runtime entries with the offset built in, e.g. 'cal :vs16_0' -> ('st', 0)
ENTRY_ACCESS = {'cal :' + short_var_entry(routine, k): (ACCESS['cal :' + routine], k)
                for routine, (_, lo, hi) in SHORT_VAR_ENTRIES.items() for k in range(lo, hi + 1)}


def accesses(lines):
    """(kind 'st'/'gt', signed offset) of every variable access with |offset| < 127 (entry or 5-byte form), in order."""
    out = []
    for i, line in enumerate(lines):
        if line in ENTRY_ACCESS:
            out.append(ENTRY_ACCESS[line])
        elif line in ACCESS and lines[i - 1].startswith('mov a, 0x'):
            a = int(lines[i - 1][len('mov a, '):], 16)
            out.append((ACCESS[line], -(a & 0x7f) if a & 0x80 else a))
    return out


def store_of(lines, value):
    """The offset that the constant `value` (loaded as `mov ci, value`) is stored at."""
    start = lines.index('mov ci, 0x{0:02x}'.format(value))
    return next(offset for kind, offset in accesses(lines[start:]) if kind == 'st')


def frame_of(lines):
    """F from the short-form prologue."""
    assert body(lines)[1] == 'cal :stackheadrll8', body(lines)[:2]
    return int(body(lines)[0][len('mov a, '):], 16)


def emit_errors(source, raises=None):
    context = Context(0x1000, 0x3000, False)
    ast = program.parse(source)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        if raises is None:
            ast.emit(context)
        else:
            with unittest.TestCase().assertRaises(raises):
                ast.emit(context)
    return context.errors


MAIN = ' byte main() { return f(1); }'


class TestBlockScopes(CodegenTestCase):
    """#212: a { } block is a compile-time scope whose locals take slots of the function's frame."""

    def test_if_else_branches_share_a_slot(self):
        lines = code_lines('byte f(byte a) { if (a) { word w; w <- 0x41; } else { word v; v <- 0x42; } '
                           'return a; }' + MAIN, 'f')
        self.assertEqual(store_of(lines, 0x41), store_of(lines, 0x42))
        self.assertEqual(3, frame_of(lines))      # a + one word, not a + two words

    def test_sibling_blocks_share_a_slot(self):
        lines = code_lines('byte f(byte a) { while (a) { byte x; x <- 0x41; a <- 0; } '
                           'if (a) { byte y; y <- 0x42; } return a; }' + MAIN, 'f')
        self.assertEqual(store_of(lines, 0x41), store_of(lines, 0x42))
        self.assertEqual(2, frame_of(lines))

    def test_local_after_a_closed_block_reuses_its_slot(self):
        lines = code_lines('byte f(byte a) { if (a) { word w; w <- 0x41; } word d; d <- 0x42; return a; }' + MAIN, 'f')
        self.assertEqual(store_of(lines, 0x41), store_of(lines, 0x42))
        self.assertEqual(3, frame_of(lines))

    def test_nested_blocks_get_distinct_slots(self):
        lines = code_lines('byte f(byte a) { if (a) { byte x; x <- 0x41; while (a) { byte y; y <- 0x42; '
                           'x <- 0x43; a <- 0; } } return a; }' + MAIN, 'f')
        self.assertNotEqual(store_of(lines, 0x41), store_of(lines, 0x42))
        self.assertEqual(store_of(lines, 0x41), store_of(lines, 0x43))
        self.assertEqual(3, frame_of(lines))

    def test_block_local_does_not_overlap_live_outer_locals(self):
        lines = code_lines('byte f(byte a) { byte x; x <- 0x41; if (a) { byte y; y <- 0x42; } '
                           'byte z; z <- 0x43; return x; }' + MAIN, 'f')
        offsets = [store_of(lines, 0x41), store_of(lines, 0x42)]
        self.assertEqual(2, len(set(offsets)))
        self.assertNotEqual(store_of(lines, 0x41), store_of(lines, 0x43))
        self.assertEqual(3, frame_of(lines))

    def test_name_reused_in_sibling_blocks_compiles(self):
        self.assertEqual([], emit_errors('byte f(byte a) { if (a) { byte t; t <- 0x41; } '
                                         'if (a) { word t; t <- 0x42; } return a; }' + MAIN))
        lines = code_lines('byte f(byte a) { if (a) { byte t; t <- 0x41; } '
                           'if (a) { word t; t <- 0x42; } return a; }' + MAIN, 'f')
        self.assertEqual(store_of(lines, 0x41), store_of(lines, 0x42))

    def test_inner_declaration_shadows_an_outer_local(self):
        with contextlib.redirect_stderr(io.StringIO()):
            lines = code_lines('byte f(byte a) { byte x; x <- 0x41; if (a) { word x; x <- 0x42; } return x; }' + MAIN, 'f')
        outer, inner = store_of(lines, 0x41), store_of(lines, 0x42)
        self.assertNotEqual(outer, inner)
        self.assertIn('cal :stackvar8st16', lines)             # the inner x is the word
        self.assertEqual(('gt', outer), accesses(lines)[-1])   # return x reads the outer byte again
        self.assertEqual(4, frame_of(lines))

    def test_inner_declaration_shadows_a_parameter(self):
        with contextlib.redirect_stderr(io.StringIO()):
            lines = code_lines('byte f(byte a) { if (a) { word a; a <- 0x42; } return a; }' + MAIN, 'f')
        self.assertEqual(3, frame_of(lines))
        self.assertEqual(-2, store_of(lines, 0x42))          # the block's a, after the parameter
        self.assertEqual(('gt', -3), accesses(lines)[-1])   # the parameter again after the block

    def test_redeclaration_in_the_same_block_is_an_error(self):
        errors = emit_errors('byte f(byte a) { if (a) { byte x; word x; } return a; }' + MAIN)
        self.assertEqual(1, len(errors))
        self.assertIn('x was already defined in this scope', errors[0])

    def test_use_after_the_block_is_undeclared(self):
        errors = emit_errors('byte f(byte a) { if (a) { byte x; x <- 1; } return x; }' + MAIN,
                             raises=UndeclaredVariableError)
        self.assertEqual(['Undeclared variable x'], errors)

    def test_blocks_emit_no_stackhead_move(self):
        lines = code_lines('byte f(byte a) { word x; if (a) { word y; while (a) { byte z; a <- 0; } } '
                           'else { byte w; } x <- 1; }' + MAIN, 'f')
        self.assertEqual([2, len(lines) - 2], moves(lines))   # prologue and epilogue only

    def test_return_inside_a_block_emits_only_the_function_epilogue(self):
        lines = code_lines('byte f(byte a) { word x; if (a) { word y; y <- 1; while (a) { byte z; '
                           'return 5; } } return 2; }' + MAIN, 'f')
        self.assertEqual(6, frame_of(lines))
        rets = [i for i, line in enumerate(lines) if line == 'ret']
        self.assertEqual(2, len(rets))
        for i in rets:
            self.assertEqual(lines[i - 2:i], ['mov a, 0x86', 'cal :stackheadrll8'])
        self.assertEqual(1 + len(rets), len(moves(lines)))

    def test_call_inside_a_block_stores_its_arguments_past_the_whole_frame(self):
        lines = code_lines('word g(word p) { return p; } byte f(byte a) { if (a) { byte b; b <- 0x41; g(b); } '
                           'word c; c <- 2; return a; }' + MAIN, 'f')
        self.assertEqual(3, frame_of(lines))                   # the block has 2 bytes live, the frame 3
        call = lines.index('cal :FG0001')
        self.assertEqual([('gt', -2), ('st', 0)], accesses(lines[:call])[-2:])
        self.assertEqual([2, len(lines) - 2], moves(lines))

    def test_nested_call_inside_a_block_is_wrapped_as_in_the_body(self):
        source = ('word g(word p) { return p; } word h(word x, byte y, word z) { return x; } '
                  'byte f(byte a) { if (a) { word x; x <- 1; h(x, 2, g(x)); } return a; }' + MAIN)
        lines = code_lines(source, 'f')
        self.assertSequence(lines, [
            'cal :vs16_0',                                    # x -> +0 (#214 entry)
            'cal :vs8_2',                                     # 2 -> +2
            'mov a, 0x03', 'cal :stackheadrll8',              # wrap: stackhead += 3
            'mov a, 0x85', 'cal :stackvar8gt16',              # x at 1 - 3 - 3
            'cal :FG0001',
            'mov a, 0x83', 'cal :stackheadrll8',              # unwrap
            'mov a, 0x03', 'cal :stackvar8st16'])

    def test_block_local_in_a_large_frame_uses_the_long_form(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(70))
        lines = code_lines('word f(word n) {{ if (n) {{ {0}v0 <- n; v69 <- 0x41; }} '
                           'if (n) {{ word z; z <- n; }} return n; }} '
                           'byte main() {{ f(1); return 0; }}'.format(decls), 'f')
        self.assertEqual(body(lines)[:6], ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8e',   # 2 + 140
                                           'xor a', 'cal :stackheadroll'])
        long_store = ['mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarset16']    # 2 - 142
        self.assertSequence(lines, long_store + long_store)   # v0, then z in the same slot
        self.assertEqual(-2, store_of(lines, 0x41))           # v69 at 140 - 142: short form

    def test_frame_size_is_the_high_water_mark(self):
        source = ('byte f(byte a) { if (a) { word w; } else { byte c; } byte d; '
                  'while (a) { byte e; if (a) { word g; } } } byte main() { return 0; }')
        decl = program.parse(source).functions[0]
        data = {'paramstar': False, 'params': [{'type': 'byte'}]}
        self.assertEqual(5, decl.frame_size(data))   # a + d + e + g; w and c are given back
        self.assertEqual(7, decl.frame_size(dict(data, paramstar=True)))

    def test_frame_size_mismatch_is_an_internal_error(self):
        source = 'byte f(byte a) { if (a) { word w; w <- 1; } return a; }' + MAIN
        context = Context(0x1000, 0x3000, False)
        ast = program.parse(source)
        with mock.patch.object(FUNCTION_DECLARATION, 'frame_size', lambda self, data: 4):
            with self.assertRaises(CompilerError) as caught:
                ast.emit(context)
        self.assertEqual('Frame size error in function f: frame of 4 bytes, 3 bytes used', str(caught.exception))

def warnings_of(source):
    """The compiler's warning lines (stderr) of emitting source, captured."""
    context = Context(0x1000, 0x3000, False)
    ast = program.parse(source)
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        ast.emit(context)
    return [line for line in err.getvalue().splitlines() if ': warning: ' in line]


class TestShadowWarning(CodegenTestCase):
    """#212 (D6): an inner block's declaration that shadows an outer name compiles, with one stderr warning."""

    def test_shadowing_a_local_warns(self):
        messages = [w.split(': ', 1)[1] for w in warnings_of('byte f(byte a) { byte x; x <- 0x41; '
                                                             'if (a) { word x; x <- 0x42; } return x; }' + MAIN)]
        self.assertEqual(['warning: variable x shadows an outer variable'], messages)

    def test_shadowing_a_parameter_warns(self):
        self.assertEqual(['warning: variable a shadows parameter a'],
                         [w.split(': ', 1)[1] for w in warnings_of('byte f(byte a) { if (a) { word a; a <- 0x42; } '
                                                                   'return a; }' + MAIN)])

    def test_each_shadowing_declaration_warns_once(self):
        messages = [w.split(': ', 1)[1] for w in warnings_of('byte f(byte a) { byte x; if (a) { word x; '
                                                             'while (a) { byte x; a <- 0; } } return a; }' + MAIN)]
        self.assertEqual(['warning: variable x shadows an outer variable'] * 2, messages)

    def test_sibling_block_reuse_does_not_warn(self):
        self.assertEqual([], warnings_of('byte f(byte a) { if (a) { byte t; t <- 0x41; } '
                                         'if (a) { word t; t <- 0x42; } return a; }' + MAIN))

    def test_non_shadowing_nested_declaration_does_not_warn(self):
        self.assertEqual([], warnings_of('byte f(byte a) { byte x; if (a) { word y; y <- 0x42; } return x; }' + MAIN))

    def test_same_block_redeclaration_is_an_error_not_a_warning(self):
        source = 'byte f(byte a) { if (a) { byte x; word x; } return a; }' + MAIN
        self.assertEqual([], warnings_of(source))
        errors = emit_errors(source)
        self.assertEqual(1, len(errors))
        self.assertIn('already defined', errors[0])

    def test_warning_leaves_generated_code_unchanged(self):
        shadowing = ('byte f(byte a) { byte x; x <- 0x41; if (a) { word x; x <- 0x42; } return x; }' + MAIN)
        renamed = ('byte f(byte a) { byte x; x <- 0x41; if (a) { word y; y <- 0x42; } return x; }' + MAIN)
        with contextlib.redirect_stderr(io.StringIO()):
            shadow_lines = function_lines(compile_source(shadowing), 'f')
            renamed_lines = function_lines(compile_source(renamed), 'f')
        self.assertEqual(renamed_lines, shadow_lines)

if __name__ == '__main__':
    unittest.main()
