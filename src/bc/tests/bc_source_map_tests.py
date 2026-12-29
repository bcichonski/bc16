import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import bc
import bc_log
from bc_source import Location


class SourceMapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.main = self.folder / 'main.b'

    def preprocess(self, source, **options):
        return bc.preprocess_with_map(source, False, str(self.folder), filename=str(self.main), **options)

    def test_nested_header_part_and_return_to_main(self):
        header = self.folder / 'lib.h'
        part = self.folder / 'part.b'
        header.write_text('// comment\n\n#define X 1\n  first\n#include part.b\nlast\n', encoding='utf8')
        part.write_text('\n// part\n\tword f() { return X; }\n', encoding='utf8')
        source = '\n#include lib.b\n// skipped\n  end\n'
        text, mapping = self.preprocess(source, obj=True)
        self.assertEqual('first\nword f() { return 1; }\nlast\nend', text)
        self.assertEqual(Location(str(header), 4, 3, '  first'), mapping.lookup(0))
        self.assertEqual(Location(str(part), 3, 2, '\tword f() { return X; }'), mapping.lookup(text.index('word')))
        self.assertEqual(Location(str(header), 6, 1, 'last'), mapping.lookup(text.index('last')))
        self.assertEqual(Location(str(self.main), 4, 3, '  end'), mapping.lookup(text.index('end')))
        self.assertEqual({'f'}, bc.mainFunctions)
        self.assertEqual(text, bc.preprocess(source, False, str(self.folder), obj=True))

    def test_expanded_and_shortened_defines_and_line_ends(self):
        line = '\t x + A + LONG + y  \t'
        source = '#define A 1234\n#define LONG 0\n' + line + '\n  A  \n// dropped\n'
        text, mapping = self.preprocess(source)
        self.assertEqual('x + 1234 + 0 + y\n1234', text)
        for token in ('x', '0', 'y'):
            original = 'LONG' if token == '0' else token
            self.assertEqual(line.index(original) + 1, mapping.lookup(text.index(token)).column)
        for digit in '1234':
            self.assertEqual(line.index('A') + 1, mapping.lookup(text.index(digit)).column)
        self.assertEqual(Location(str(self.main), 3, len(line.rstrip()) + 1, line), mapping.lookup(text.index('\n')))
        self.assertEqual(Location(str(self.main), 4, 3, '  A  '), mapping.lookup(len(text) - 1))
        self.assertEqual(Location(str(self.main), 4, 4, '  A  '), mapping.lookup(len(text)))

    def test_substitutions_across_literals_and_comments(self):
        line = '  asm "mov a, X"; f("X", X); // X'
        text, mapping = self.preprocess('#define X 123\n' + line, asm_extensions=True)
        self.assertEqual('asm "mov a, 123"; f("X", 123); // X', text)
        self.assertEqual(line.index('X') + 1, mapping.lookup(text.index('3')).column)
        self.assertEqual(line.index('X",') + 1, mapping.lookup(text.index('X')).column)
        self.assertEqual(line.index('X)') + 1, mapping.lookup(text.rindex('3')).column)
        self.assertEqual(line.rindex('X') + 1, mapping.lookup(text.rindex('X')).column)

    def test_empty_preprocessed_text_has_a_safe_end_position(self):
        text, mapping = self.preprocess('// no code\n')
        self.assertEqual('', text)
        self.assertEqual(Location(str(self.main), 1, 1, ''), mapping.lookup(0))


class DirectiveTests(unittest.TestCase):
    modes = ((), ('--obj',), ('--ir',), ('--tok',))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.main = self.folder / 'main.b'
        self.header = self.folder / 'lib.h'
        self.addCleanup(bc_log.configure, False, 'bc')

    def check_error(self, flags, path, number, line, message):
        stderr = io.StringIO()
        with patch.object(sys, 'argv', ['bc.py', *flags, str(self.main)]), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as caught:
                bc.main()
        self.assertEqual(1, caught.exception.code)
        lines = stderr.getvalue().splitlines()
        self.assertTrue(lines[0].startswith(f'{path}:{number}:3: error: {message}'), lines)
        self.assertEqual([line, '\t ^'], lines[1:])
        for suffix in ('.basm', '.obj.basm', '.o', '.ir', '.tok'):
            self.assertFalse(self.main.with_suffix(suffix).exists())

    def test_directives_in_main_and_include(self):
        (self.folder / 'invalid.h').write_bytes(b'\xff')
        cases = {
            '#define BAD': 'malformed #define',
            '#link a b': 'malformed #link',
            '#code bad!': 'malformed address',
            '#heap': 'malformed address',
            '#codelimit 0x': 'malformed address',
            '#include absent.h': '#include absent.h not found',
            '#include invalid.h': 'cannot read #include invalid.h',
            '#include main.b': '#include cycle through main.b',
        }
        for flags in self.modes:
            missing = ('object mode: #include missing.b: neither missing.h nor missing.b found'
                       if flags else '#include missing.b not found')
            for directive, message in [*cases.items(), ('#include missing.b', missing)]:
                for path in (self.main, self.header):
                    with self.subTest(flags=flags, directive=directive, path=path):
                        if path == self.header:
                            self.main.write_text('#include lib.h\n', encoding='utf8')
                        line = '\t ' + directive + '  '
                        path.write_text('// skipped\n\n' + line + '\n', encoding='utf8')
                        self.check_error(flags, path, 3, line, message)

    def test_redefinition_warning_uses_the_second_directive(self):
        self.header.write_text('\n\t #define X 2\n', encoding='utf8')
        source = '#define X 1\n#include lib.h\nX'
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            text, _ = bc.preprocess_with_map(source, False, str(self.folder), filename=str(self.main))
        self.assertEqual('2', text)
        self.assertEqual(f"{self.header}:2:3: warning: 'X' redefined: '2' replaces '1'\n\t #define X 2\n\t ^\n",
                         stderr.getvalue())

    def test_tok_lexer_and_encoder_errors_keep_included_origin(self):
        self.main.write_text('a;\n#include lib.h\nb;\n', encoding='utf8')
        for code, message in [('x $ y;', "character '$' starts no token"),
                              ('x' * 256, 'identifier is longer than 255 bytes'),
                              ('#link ' + 'y' * 256, 'link name is longer than 255 bytes'),
                              ('#code 0x10000', 'address above 0xffff')]:
            with self.subTest(message=message):
                line = '\t ' + code
                self.header.write_text('first;\n' + line + '\nlast;\n', encoding='utf8')
                self.check_error(('--tok',), self.header, 2, line, message)

    def test_tok_decimal_above_python_digit_limit_is_a_located_error(self):
        number = '9' * 5000
        self.main.write_text('\t ' + number, encoding='utf8')
        self.check_error(('--tok',), self.main, 1, '\t ' + number, f'number {number} is above 0xffff')

    def test_tok_line_limit_reports_host_line(self):
        self.main.write_text('#include lib.h\n', encoding='utf8')
        self.header.write_text('\n' * 6553 + '\t x;', encoding='utf8')
        self.check_error(('--tok',), self.header, 6554, '\t x;', 'LIB.H: line number 65540 is above 65535')


if __name__ == '__main__':
    unittest.main()
