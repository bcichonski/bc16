"""Semantic errors and warnings name the original file, line and column (#28)."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import bc
from bc_ast import (CODE_BLOCK, Context, EXPRESSION_CONSTANT, EXPRESSION_TERM, FUNCTION_DECLARATION, PROGRAM,
                    STATEMENT_RETURN, VARIABLE_ASSIGNEMENT, VARIABLE_DECLARATION)
from bc_grammar import program
from bc_source import Location, SourceMap

BC = Path(__file__).resolve().parents[1] / 'bc.py'
HEAP = '#heap 0xf000\n'
OUTPUTS = ('.basm', '.obj.basm', '.o', '.ir')
MODES = ((), ('--obj',), ('--ir',))
OBJECT_MODES = (('--obj',), ('--ir',))


def block(files, file, line, column, message, severity='error'):
    """The three stderr lines of one located diagnostic."""
    original = files[file].splitlines()[line - 1]
    caret = ''.join('\t' if c == '\t' else ' ' for c in original[:column - 1]) + '^'
    return f'{file}:{line}:{column}: {severity}: {message}\n{original}\n{caret}\n'


class DiagnosticTests(unittest.TestCase):
    def run_bc(self, files, flags=()):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                Path(tmp, name).write_text(text, encoding='utf8')
            result = subprocess.run([sys.executable, BC, 'prog.b', *flags], cwd=tmp, stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True)
            return result, [suffix for suffix in OUTPUTS if Path(tmp, 'prog' + suffix).exists()]

    def assertErrors(self, files, *diagnostics, modes=MODES):
        """The run prints exactly these (file, line, column, message) blocks, exits 1 and writes nothing."""
        if isinstance(files, str):
            files = {'prog.b': files}
        for flags in modes:
            with self.subTest(flags=flags):
                result, written = self.run_bc(files, flags)
                self.assertEqual(result.stderr, ''.join(block(files, *d) for d in diagnostics))
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertEqual(written, [])


class PositionTests(DiagnosticTests):
    def test_undeclared_variable_read(self):
        self.assertErrors(HEAP + 'byte main() {\n\n\treturn 1 + (2 * nope);\n}',
                          ('prog.b', 4, 18, 'Undeclared variable nope'))

    def test_undeclared_assignment_target(self):
        self.assertErrors(HEAP + 'byte main() {\n  nope <- 1; // note\n  return 1;\n}',
                          ('prog.b', 3, 3, 'Undeclared variable nope'))

    def test_undeclared_call_argument_on_a_continuation_line(self):
        self.assertErrors(HEAP + 'word f(word a, word b) { return a; }\nbyte main() {\n  return f(1,\n    nope);\n}',
                          ('prog.b', 5, 5, 'Undeclared variable nope'))

    def test_undeclared_variable_after_and_inside_a_define(self):
        self.assertErrors(HEAP + '#define LONGNAME 1\nbyte main() {\n  return LONGNAME + nope;\n}',
                          ('prog.b', 4, 21, 'Undeclared variable nope'))
        self.assertErrors(HEAP + '#define VALUE (1 + nope)\nbyte main() {\n  return 2 + VALUE;\n}',
                          ('prog.b', 4, 14, 'Undeclared variable nope'))

    def test_undeclared_function(self):
        self.assertErrors(HEAP + 'byte main() {\n  return 1 + nope(2);\n}',
                          ('prog.b', 3, 14, 'Undeclared function nope'))

    def test_too_many_arguments(self):
        self.assertErrors(HEAP + 'word f(word a) { return a; }\nbyte main() {\n  return f(1, (2 + 3));\n}',
                          ('prog.b', 4, 15, 'Unrecognized function f parameter ?'))

    def test_variable_defined_twice(self):
        self.assertErrors(HEAP + 'byte main() {\n  if(1) {\n    word a;\n    byte a;\n  }\n  return 1;\n}',
                          ('prog.b', 5, 5, 'Function parameter a was already defined in this scope '))

    def test_parameter_defined_twice(self):
        self.assertErrors(HEAP + 'word f(word a, byte a) { return 1; }\nbyte main() { return 1; }',
                          ('prog.b', 2, 16, 'Function parameter a was already defined in this scope FUNC DEF'))

    def test_prototype_parameter_defined_twice_is_blamed_in_the_header(self):
        files = {'prog.b': HEAP + '#include lib.h\nbyte main() {\n  return f(1, 2);\n}',
                 'lib.h': '// lib\n\n  word f(word a, word a);\n'}
        self.assertErrors(files, ('lib.h', 3, 18, 'Function parameter a was already defined in this scope FCALL PARAM'))

    def test_text_asm_without_the_flag(self):
        for flags in MODES:
            with self.subTest(flags=flags):
                files = {'prog.b': HEAP + 'byte main() {\n\tasm "nop";\n  return 1;\n}'}
                result, _ = self.run_bc(files, flags)
                header, line, caret = result.stderr.splitlines()
                self.assertTrue(header.startswith('prog.b:3:2: error: asm "nop" is not part of B 1.5'), header)
                self.assertEqual((line, caret), ('\tasm "nop";', '\t^'))

    def test_raw_asm_items(self):
        self.assertErrors(HEAP + 'byte main() {\n  asm 1, 256;\n  asm foo;\n  return 1;\n}',
                          ('prog.b', 3, 3, 'raw asm: 256 is out of range (0-255)'),
                          ('prog.b', 4, 3, "raw asm: unknown item 'foo' (expected a number 0-255, :name, hi(:name) or "
                                           "lo(:name))"))

    def test_long_string_is_blamed_at_the_first_piece(self):
        source = HEAP + 'byte main() {\n  word s;\n  s <- "' + 'a' * 200 + '"\n    "' + 'b' * 55 + '";\n  return 1;\n}'
        self.assertErrors(source, ('prog.b', 4, 8, 'string longer than 254 bytes'))

    def test_function_also_defined_by_a_module(self):
        # the prototype comes first so that main can call it; the body is the error
        files = {'prog.b': '#link tmod\nbyte f();\nbyte main() { return f(); }\n  byte f() { return 1; }',
                 'tmod.basm': '.sect F_f\n.global F_f\nF_f:\n                ret\n'}
        result, written = self.run_bc(files)
        header, line, caret = result.stderr.splitlines()
        self.assertRegex(header, r'^prog\.b:4:3: error: Function f has a body, but its routine F_f is also defined by '
                                 r'module .*tmod\.basm$')
        self.assertEqual((line, caret), ('  byte f() { return 1; }', '  ^'))
        self.assertEqual((result.returncode, written), (1, []))

    def test_function_symbol_too_long(self):
        name = 'f' * 254
        self.assertErrors(HEAP + 'byte main() { return 1; }\n word ' + name + '() { return 1; }',
                          ('prog.b', 3, 2, 'Function {0}: the symbol F_ffffffffff... is longer than 255 characters'
                           .format(name)), modes=OBJECT_MODES)

    def test_unknown_type_of_a_node_built_by_hand(self):
        source_map = SourceMap('prog.b')
        source_map.add('byte main() {', Location('prog.b', 1, 1, 'byte main() {'), [])
        source_map.add('long a;', Location('prog.b', 2, 3, '  long a;'), [])
        declaration = VARIABLE_DECLARATION('long', 'a')
        declaration.position = len('byte main() {\n')
        ast = PROGRAM([FUNCTION_DECLARATION('byte', 'main', [], None, CODE_BLOCK([declaration]))])
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            bc.compile(ast, False, source_map=source_map)
        self.assertEqual(err.getvalue(), 'prog.b:2:3: error: Unknown type long\n  long a;\n  ^\n')

    def test_two_errors_have_their_own_blocks(self):
        self.assertErrors(HEAP + 'byte main() {\n  one();\n  return 1 + two();\n}',
                          ('prog.b', 3, 3, 'Undeclared function one'),
                          ('prog.b', 4, 14, 'Undeclared function two'))


class FileTests(DiagnosticTests):
    LIB = '// lib\n#define ONE 1\n\nword f() {\n  word x;\n\tx <- ONE + nope;\n  return gone(x);\n}\n'

    def test_scope_error_in_an_included_file(self):
        self.assertErrors({'prog.b': '#include lib.b\nbyte main() { return f(); }', 'lib.b': self.LIB},
                          ('lib.b', 6, 13, 'Undeclared variable nope'), modes=((),))

    def test_unknown_function_in_an_included_file(self):
        self.assertErrors({'prog.b': '#include lib.b\nbyte main() { return f(); }',
                           'lib.b': self.LIB.replace('nope', '2')},
                          ('lib.b', 7, 10, 'Undeclared function gone'), modes=((),))

    def test_errors_in_a_part(self):
        self.assertErrors({'prog.b': HEAP + '#include part.b\nbyte main() { return f(); }',
                           'part.b': self.LIB.replace('nope', '2')},
                          ('part.b', 7, 10, 'Undeclared function gone'), modes=OBJECT_MODES)

    def test_error_after_an_include_is_in_the_main_file(self):
        self.assertErrors({'prog.b': HEAP + '#include lib.h\n\nbyte main() {\n  return nope;\n}',
                           'lib.h': 'word f();\nword g();\n'},
                          ('prog.b', 5, 10, 'Undeclared variable nope'))


class WarningTests(DiagnosticTests):
    def test_shadowing_warnings_are_located_and_do_not_fail_the_run(self):
        files = {'prog.b': HEAP + 'word f(word p) {\n  word a;\n  if(p) {\n    word a;\n\tbyte p;\n  }\n  return 1;\n}\n'
                                  'byte main() { return f(1); }'}
        for flags in MODES:
            with self.subTest(flags=flags):
                result, written = self.run_bc(files, flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr,
                                 block(files, 'prog.b', 5, 5, 'variable a shadows an outer variable', 'warning')
                                 + block(files, 'prog.b', 6, 2, 'variable p shadows parameter p', 'warning'))
                self.assertNotEqual(written, [])


class UnlocatedTests(DiagnosticTests):
    def assertUnlocated(self, source, message, modes):
        for flags in modes:
            with self.subTest(flags=flags):
                result, written = self.run_bc({'prog.b': source}, flags)
                self.assertEqual(result.stderr, f'prog.b: error: {message}\n')
                self.assertEqual((result.returncode, written), (1, []))

    def test_whole_file_errors(self):
        self.assertUnlocated('word f() { return 1; }', 'Main entry point not found', [()])
        self.assertUnlocated('byte main() { return 1; }',
                             'object mode: a module with main needs #heap (the default heap would lie inside bdos)',
                             OBJECT_MODES)

    def test_compile_without_a_source_map(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            bc.compile(program.parse('byte main() { return nope; }'), False)
        self.assertRegex(err.getvalue(), r'^[^:\n]+: error: Undeclared variable nope\n$')


class OneSourceLine:
    """A source map stand-in: every position is on line 7."""
    @staticmethod
    def lookup(position):
        return Location('x.b', 7, position + 1, 'word a;')


class ContextTests(unittest.TestCase):
    def report(self, method, *args, **kwargs):
        context = Context(source_map=OneSourceLine)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            getattr(context, method)(*args, **kwargs)
        return context, err.getvalue()

    def test_a_check_reports_through_add_error_and_add_warning(self):
        context, err = self.report('add_error', 'boom', 5)
        self.assertEqual(err, 'x.b:7:6: error: boom\nword a;\n     ^\n')
        self.assertEqual(context.errors, ['boom'])
        context, err = self.report('add_warning', 'hm', 0)
        self.assertEqual(err, 'x.b:7:1: warning: hm\nword a;\n^\n')
        self.assertEqual(context.errors, [])

    def test_no_position_falls_back_to_the_unlocated_form(self):
        _, err = self.report('add_error', 'boom')
        self.assertRegex(err, r'^[^:\n]+: error: boom\n$')

    def test_function_data_without_positions(self):
        context = Context(source_map=OneSourceLine)
        params = [{'name': 'a', 'type': 'word'}, {'name': 'a', 'type': 'word'}]
        context.set_function_data('f', {'name': 'f', 'label': 'F_f', 'type': 'word', 'params': params,
                                        'paramstar': False, 'code': False})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            program.parse('byte g() { f(1, 2); }').functions[0].code.statements[0].emit(context)
        self.assertRegex(err.getvalue(), r'^[^:\n]+: error: Function parameter a was already defined')


class NodeTests(unittest.TestCase):
    def test_position_is_not_part_of_a_node_value(self):
        parsed = program.parse('byte main() { word a; a <- 1; return a; }')
        body = parsed.functions[0].code
        declaration = VARIABLE_DECLARATION('word', 'a')
        self.assertEqual(body.statements[0], declaration)
        self.assertEqual(str(body.statements[0]), str(declaration))
        self.assertEqual(repr(body.statements[0]), repr(declaration))
        self.assertEqual([s.position for s in body.statements], [14, 22, 30])
        self.assertIsNone(declaration.position)
        for node, args in ((VARIABLE_ASSIGNEMENT, ('a', EXPRESSION_CONSTANT(1))), (EXPRESSION_TERM, ('a',)),
                           (STATEMENT_RETURN, (EXPRESSION_TERM('a'),))):
            with self.assertRaises(TypeError):
                node(*args, position=1)

    def test_nested_parentheses_at_the_depth_before_positions(self):
        source = 'byte main() { return ' + '(' * 22 + '1' + ')' * 22 + '; }'
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'prog.b').write_text(source, encoding='utf8')
            result = subprocess.run([sys.executable, BC, 'prog.b'], cwd=tmp, capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stderr), (0, ''))


if __name__ == '__main__':
    unittest.main()
