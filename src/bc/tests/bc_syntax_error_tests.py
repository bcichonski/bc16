"""Syntax diagnostics refer to the original source, even inside pasted files."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from parsy import ParseError

from bc_source import syntax_error_message

BC = Path(__file__).resolve().parents[1] / 'bc.py'
JOIN_ERROR = 'only string literals can be joined'
MISSING_SEMICOLON = '// lib\n\nword f() {\n  word x;\n\tx <- 1  \n  return x;\n}\n'


class SyntaxErrorTests(unittest.TestCase):
    def assertDiagnostic(self, source, file, line, column, message, flags=(), includes=None):
        with tempfile.TemporaryDirectory() as tmp:
            files = {'prog.b': source, **(includes or {})}
            for name, text in files.items():
                Path(tmp, name).write_text(text, encoding='utf8')
            result = subprocess.run([sys.executable, BC, 'prog.b', *flags], cwd=tmp,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            original = files[file].splitlines()[line - 1]
            caret = ''.join('\t' if c == '\t' else ' ' for c in original[:column - 1]) + '^'
            self.assertEqual(result.stderr, f'{file}:{line}:{column}: error: {message}\n{original}\n{caret}\n')
            self.assertEqual(result.stdout, '')
            for suffix in ('.basm', '.obj.basm', '.o', '.ir', '.tok'):
                self.assertFalse(Path(tmp, 'prog' + suffix).exists())

    def test_missing_semicolon_in_included_function(self):
        for flags, name in [((), 'lib.b'), (('--obj',), 'lib.h'), (('--ir',), 'lib.h')]:
            with self.subTest(flags=flags):
                self.assertDiagnostic('#include lib.b\nword main() { return f(); }', name, 5, 8,
                                      'syntax error: unexpected end of line', flags, {name: MISSING_SEMICOLON})

    def test_missing_semicolon_in_nested_include(self):
        self.assertDiagnostic('#include outer.h', 'inner.h', 5, 8, 'syntax error: unexpected end of line',
                              includes={'outer.h': '#include inner.h', 'inner.h': MISSING_SEMICOLON})

    def test_missing_semicolon_in_object_part(self):
        self.assertDiagnostic('#include part.b', 'part.b', 5, 8, 'syntax error: unexpected end of line',
                              ('--obj',), {'part.b': MISSING_SEMICOLON})

    def test_after_define_expansion(self):
        self.assertDiagnostic('#define N 12345\nword f() {\n  return N @;\n}', 'prog.b', 3, 12,
                              "syntax error: unexpected '@'")

    def test_missing_right_parenthesis(self):
        self.assertDiagnostic('word f() {\n  return (1;\n}', 'prog.b', 2, 12, "syntax error: unexpected ';'")

    def test_unclosed_block_at_eof(self):
        self.assertDiagnostic('word f() {\n  return 1;   \n\n', 'prog.b', 2, 12,
                              'syntax error: unexpected end of file')

    def test_top_level_garbage(self):
        self.assertDiagnostic('// comment\n  @@@', 'prog.b', 2, 3,
                              'syntax error: expected EOF, function declaration or global variable declaration')

    def test_expected_list_limit(self):
        items = frozenset('edcba')
        self.assertEqual(syntax_error_message(ParseError(items, 'oops;', 0)),
                         'syntax error: expected a, b, c, d or e')
        self.assertEqual(syntax_error_message(ParseError(items | {'f'}, 'oops;', 0)),
                         "syntax error: unexpected 'oops'")

    def test_unexpected_nonbreaking_space(self):
        self.assertEqual(syntax_error_message(ParseError(frozenset('abcdef'), '\u00a0x', 0)),
                         "syntax error: unexpected '\u00a0'")

    def test_bare_hex_prefix_in_include(self):
        self.assertDiagnostic('#include lib.b', 'lib.b', 2, 12, 'syntax error: expected hexadecimal digit',
                              includes={'lib.b': 'word f() {\n  return 0x;\n}'})

    def test_join_blames_second_token_on_same_line(self):
        self.assertDiagnostic('word f() {\n  puts("a"   b);\n}', 'prog.b', 2, 14, JOIN_ERROR)

    def test_join_blames_string_after_comment_and_line_break(self):
        self.assertDiagnostic('word f() {\n  puts(b // note\n\n // more\n   "a");\n}', 'prog.b', 5, 4, JOIN_ERROR)

    def test_join_across_include_agrees_with_tok(self):
        for flags in ((), ('--obj',), ('--ir',), ('--tok',)):
            with self.subTest(flags=flags):
                self.assertDiagnostic('word f() {\n  puts("a"\n#include next.h\n}', 'next.h', 2, 3,
                                      JOIN_ERROR, flags, {'next.h': '// continued\n  b);'})


if __name__ == '__main__':
    unittest.main()
