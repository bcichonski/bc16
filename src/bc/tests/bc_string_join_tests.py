"""Adjacent string literals are one literal (#260, C style): flat, --obj, --ir and --tok, host side."""
import os
import subprocess
import sys
import tempfile
import unittest

import parsy

import bc_grammar
import bc_tok

HERE = os.path.dirname(os.path.abspath(__file__))
BC = os.path.join(HERE, '..', 'bc.py')

HEAD = '#heap 0x3000\nword puts(word s);\nword f(word a, word b);\n'
MODES = (('flat', [], '.basm'), ('obj', ['--obj'], '.obj.basm'), ('ir', ['--ir'], '.ir'), ('tok', ['--tok'], '.tok'))
JOIN_ERROR = 'only string literals can be joined'


def program(body):
    return HEAD + 'word main() { ' + body + ' return 0; }\n'


class StringJoinTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.count = 0

    def compile(self, source, flags, extra=None):
        """Compiles `source` as lit.b in a fresh directory; returns (result, directory)."""
        self.count += 1
        directory = os.path.join(self.tmp, str(self.count))
        os.mkdir(directory)
        for name, text in dict(extra or {}, **{'lit.b': source}).items():
            with open(os.path.join(directory, name), 'w', encoding='utf8', newline='\n') as f:
                f.write(text)
        result = subprocess.run([sys.executable, BC, 'lit.b'] + flags, cwd=directory, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        return result, directory

    def output(self, source, flags, suffix, extra=None):
        result, directory = self.compile(source, flags, extra)
        self.assertEqual(0, result.returncode, result.stderr)
        with open(os.path.join(directory, 'lit' + suffix), 'rb') as f:
            return f.read()

    def assertSameOutput(self, joined, single, extra_joined=None, extra_single=None):
        for name, flags, suffix in MODES:
            with self.subTest(name):
                one = self.output(single, flags, suffix, extra_single)
                two = self.output(joined, flags, suffix, extra_joined)
                if name == 'tok':  # the same tokens; only the LINE markers follow the source layout
                    one, two = ([t for t in bc_tok.decode(data) if t[0] != 'LINE'] for data in (one, two))
                self.assertEqual(one, two)

    def assertJoinError(self, source, message=JOIN_ERROR, extra=None):
        for name, flags, suffix in MODES:
            with self.subTest(name):
                result, directory = self.compile(source, flags, extra)
                self.assertEqual(1, result.returncode)
                self.assertIn(message, result.stderr)
                self.assertFalse(os.path.exists(os.path.join(directory, 'lit' + suffix)))

    def test_pieces_on_one_line_equal_the_one_literal(self):
        self.assertSameOutput(program('puts("ab" "cd" "ef");'), program('puts("abcdef");'))
        self.assertSameOutput(program('puts("ab""cd");'), program('puts("abcd");'))
        self.assertSameOutput(program('puts("ab" \t "cd");'), program('puts("abcd");'))

    def test_pieces_over_a_line_break_equal_the_one_literal(self):
        self.assertSameOutput(program('puts("ab"\n   "cd"\n"ef");'), program('puts("abcdef");'))

    def test_blank_and_comment_lines_between_pieces_in_tok_mode(self):
        tokens = bc_tok.decode(self.output(program('puts("ab"\n\n// note\n   "cd");'), ['--tok'], '.tok'))
        self.assertIn(('STR', 'abcd'), tokens)

    def test_empty_pieces_contribute_nothing(self):
        self.assertSameOutput(program('puts("" "x" "" "y" "");'), program('puts("xy");'))
        self.assertSameOutput(program('puts("" "");'), program('puts("");'))

    def test_define_piece(self):
        joined = '#define T "abc"\n' + program('puts(T "x");') + ''
        self.assertSameOutput(joined, program('puts("abcx");'))
        self.assertSameOutput('#define T "abc"\n' + program('puts("x" T);'), program('puts("xabc");'))

    def test_call_argument_and_assignment(self):
        self.assertSameOutput(program('f("a" "b", 3);'), program('f("ab", 3);'))
        self.assertSameOutput(program('word p; p <- "a" "b";'), program('word p; p <- "ab";'))

    def test_join_binds_tighter_than_operators(self):
        self.assertSameOutput(program('puts("a" "b" + 1);'), program('puts("ab" + 1);'))

    def test_254_bytes_joined_compile_and_255_is_an_error(self):
        pieces = lambda size: ' '.join('"{0}"'.format('x' * n) for n in (100, 100, size - 200))
        single = lambda size: '"{0}"'.format('x' * size)
        self.assertSameOutput(program('puts({0});'.format(pieces(254))), program('puts({0});'.format(single(254))))
        self.assertJoinError(program('puts({0});'.format(pieces(255))), 'string longer than 254 bytes')

    def test_literal_next_to_identifier_number_or_char_is_an_error(self):
        for body in ('puts("a" b);', 'puts(b "a");', 'puts("a" 1);', 'puts(1 "a");', "puts(\"a\" 'c');",
                     "puts('c' \"a\");", 'puts("a"\nb);', 'puts(b\n"a");', 'puts("a" "b" c);', 'puts(0x10 "a");'):
            with self.subTest(body):
                self.assertJoinError(program(body))

    def test_keyword_next_to_a_literal_is_not_the_join_error(self):
        self.assertSameOutput(program('return "a" "b";'), program('return "ab";'))

    def test_blank_comment_and_define_lines_between_pieces_join_in_every_mode(self):
        single = program('puts("abcd");')
        self.assertSameOutput(program('puts("ab"\n\n\n"cd");'), single)
        self.assertSameOutput(program('puts("ab"\n// note\n   // more\n"cd");'), single)
        self.assertSameOutput(program('puts("ab" // trailing\n"cd");'), single)
        self.assertSameOutput(program('puts("ab"\n#define X 1\n"cd");'), single)
        self.assertSameOutput(program('puts("ab"\n\n// c\n#define X 1\n\n"cd");'), single)

    def test_grammar_joins_across_several_line_breaks_and_comments(self):
        bc_grammar.program.parse('word main() { puts("a"\n\n// c\n"b"); }')

    def test_operator_line_break_rule_is_unchanged(self):
        with self.assertRaises(parsy.ParseError):
            bc_grammar.program.parse('word main() { return 1\n+ 2; }')

    def test_join_error_after_blank_and_comment_lines(self):
        self.assertJoinError(program('puts("a"\n\n// c\nb);'))
        self.assertJoinError(program('puts(b\n\n// c\n"a");'))

    def test_tok_joined_literal_carries_the_first_pieces_line(self):
        source = 'word main() {\n  puts("a"\n   "b");\n  return 0;\n}\n'
        data = self.output(source, ['--tok'], '.tok')
        tokens = bc_tok.decode(data)
        position = tokens.index(('STR', 'ab'))
        self.assertEqual(('LINE', 20), tokens[position - 3])
        self.assertEqual([('ID', 'puts'), ('SYM', '(')], tokens[position - 2:position])
        self.assertEqual([('LINE', 30), ('SYM', ')')], tokens[position + 1:position + 3])
        self.assertNotIn(('STR', 'a'), tokens)
        self.assertNotIn(('STR', 'b'), tokens)

    def test_tok_marker_of_the_token_after_the_join_follows_its_own_line(self):
        source = 'P <-\n"a"\n  "b";\n'
        tokens = bc_tok.decode(self.output(source, ['--tok'], '.tok'))
        lines = [t for t in tokens if t[0] == 'LINE']
        self.assertEqual([('LINE', 10), ('LINE', 20), ('LINE', 30)], lines)
        self.assertEqual(('STR', 'ab'), tokens[tokens.index(('LINE', 30)) - 1])

    def test_tok_link_item_ends_the_join(self):
        source = '#link LIB\nword main() { puts("a"\n#link OTHER\n"b"); }\n'
        tokens = bc_tok.decode(self.output(source, ['--tok'], '.tok'))
        self.assertIn(('STR', 'a'), tokens)
        self.assertIn(('STR', 'b'), tokens)
        self.assertNotIn(('STR', 'ab'), tokens)

    def test_tok_the_error_line_is_the_line_that_breaks_the_rule(self):
        result, _ = self.compile('word main() {\n  puts("a"\n  b);\n}\n', ['--tok'])
        self.assertEqual(1, result.returncode)
        self.assertIn('lit.b:3:3: error: ' + JOIN_ERROR, result.stderr)


if __name__ == '__main__':
    unittest.main()
