"""bc --tok (#130): the `.TOK` token stream: lexer, writer (encode), reader (decode), token-mode preprocessing and CLI."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BC = os.path.join(HERE, '..', 'bc.py')
sys.path.insert(0, os.path.join(HERE, '..'))

import bc
import bc_tok
from bc_tok import TokError, TokFormatError, decode, encode, lex

# `word main() { puts("hi"); return 0; }` on texted line 10 of HELLO.B (the design example, pinned here)
HELLO_SOURCE = 'word main() { puts("hi"); return 0; }\n'
HELLO_BYTES = (b'\x54\x01'
               + b'\x02\x07HELLO.B'
               + b'\x01\x00\x0a'
               + b'\x10'
               + b'\x04\x04main'
               + b'\x20\x21\x22'
               + b'\x04\x04puts'
               + b'\x20\x07\x02hi\x21\x25'
               + b'\x15\x06\x00\x00\x25'
               + b'\x23'
               + b'\x00')


def sym(text):
    return ('SYM', text)


def stream(*tokens, file_name='T.B', line=10):
    """encode() of tokens all on one line of one file."""
    return encode([(file_name, line, token) for token in tokens])


def body(data, file_name='T.B', line=10):
    """The token bytes after the header and the first FILE/LINE markers, without the final EOF."""
    prefix = b'T\x01\x02' + bytes((len(file_name),)) + file_name.encode() + b'\x01' + bytes((line >> 8, line & 0xff))
    assert data.startswith(prefix) and data.endswith(b'\x00'), data
    return data[len(prefix):-1]


class LexTests(unittest.TestCase):
    def test_keywords(self):
        words = ['word', 'byte', 'if', 'else', 'while', 'return', 'asm']
        self.assertEqual([sym(w) for w in words], lex(' '.join(words)))
        for i, word in enumerate(words):
            self.assertEqual(bytes((0x10 + i,)), body(stream(sym(word))), word)

    def test_keyword_only_as_whole_identifier(self):
        self.assertEqual([('ID', 'words'), ('ID', 'iff'), ('ID', 'asm2'), ('ID', 'hi'), ('ID', 'lo')],
                         lex('words iff asm2 hi lo'))

    def test_punctuation_codes(self):
        for i, text in enumerate(['(', ')', '{', '}', ',', ';', ':', '<-', '***']):
            self.assertEqual([sym(text)], lex(text), text)
            self.assertEqual(bytes((0x20 + i,)), body(stream(sym(text))), text)

    def test_unary_codes(self):
        for i, text in enumerate(['#', '!', '~']):
            self.assertEqual([sym(text)], lex(text), text)
            self.assertEqual(bytes((0x30 + i,)), body(stream(sym(text))), text)

    def test_binary_codes(self):
        operators = ['*', '/', '%', '+', '-', '&', '|', '<<', '>>', '<=', '>=', '>', '<', '&&', '||', '=']
        for i, text in enumerate(operators):
            self.assertEqual([sym(text)], lex(text), text)
            self.assertEqual(bytes((0x40 + i,)), body(stream(sym(text))), text)

    def test_not_equal_is_0x50(self):
        self.assertEqual([sym('!=')], lex('!='))
        self.assertEqual(b'\x50', body(stream(sym('!='))))

    def test_longest_match(self):
        self.assertEqual([('ID', 'a'), sym('<-'), ('ID', 'b')], lex('a<-b'))
        self.assertEqual([('ID', 'a'), sym('<'), sym('-'), ('NUM', 1)], lex('a< -1'))
        self.assertEqual([sym('<<'), sym('<='), sym('<')], lex('<<<=<'))
        self.assertEqual([sym('&&'), sym('&')], lex('&&&'))
        self.assertEqual([sym('||'), sym('|')], lex('|||'))
        self.assertEqual([sym('!='), sym('!')], lex('!=!'))
        self.assertEqual([sym('***'), sym('*')], lex('****'))
        self.assertEqual([sym('*'), sym('*')], lex('* *'))

    def test_numbers(self):
        self.assertEqual([('NUM', 0), ('NUM', 42), ('NUM', 0xffff), ('NUM', 0xab), ('NUM', 0xAB), ('NUM', 65)],
                         lex("0 42 0xffff 0xab 0xAB 'A'"))
        self.assertEqual(b'\x06\x12\x34', body(stream(('NUM', 0x1234))))

    def test_char_literals_of_quote_and_slash(self):
        self.assertEqual([('NUM', ord('"')), ('NUM', ord('/')), ('NUM', ord(' '))], lex("'\"' '/' ' '"))

    def test_string(self):
        self.assertEqual([('STR', 'a // b')], lex('"a // b"'))
        self.assertEqual([('STR', '')], lex('""'))
        self.assertEqual(b'\x07\x00', body(stream(('STR', ''))))

    def test_string_of_255_bytes_is_str(self):
        text = 'x' * 255
        with self.assertRaises(TokError):
            lex('"' + text + '"')  # D17: the source limit is 254 bytes; the format still holds it
        data = stream(('STR', text))
        self.assertEqual(b'\x07\xff' + text.encode(), body(data))
        self.assertIn(('STR', text), decode(data))

    def test_string_of_256_bytes_is_strw(self):
        text = 'y' * 256
        with self.assertRaises(TokError):
            lex('"' + text + '"')  # D17
        data = stream(('STR', text))
        self.assertEqual(b'\x09\x01\x00' + text.encode(), body(data))
        self.assertIn(('STR', text), decode(data))

    def test_string_of_65535_bytes_is_strw(self):
        text = 'z' * 0xffff
        data = stream(('STR', text))
        self.assertEqual(b'\x09\xff\xff', body(data)[:3])
        self.assertIn(('STR', text), decode(data))

    def test_trailing_comment_dropped(self):
        self.assertEqual([('ID', 'poke8'), sym('('), ('ID', 'X'), sym(','), ('NUM', 0xff), sym(')'), sym(';')],
                         lex('poke8(X, 0xff);//force'))

    def test_asm_text_form_lexes_as_asm_str_semicolon(self):
        self.assertEqual([sym('asm'), ('STR', 'nop'), sym(';')], lex('asm "nop";'))

    def test_raw_asm_items(self):
        self.assertEqual([sym('asm'), ('NUM', 0x12), sym(','), sym(':'), ('ID', 'lbl'), sym(','),
                          ('ID', 'hi'), sym('('), sym(':'), ('ID', 'lbl'), sym(')'), sym(';')],
                         lex('asm 0x12, :lbl, hi(:lbl);'))


class LexErrorTests(unittest.TestCase):
    def test_errors(self):
        cases = {
            'char': 'a $ b',
            'underscore start': '_x',
            'unterminated string': 'puts("abc',
            'unterminated char': "c <- 'a",
            'empty char': "c <- ''",
            'hex without digits': 'x <- 0x;',
            'letters after digits': 'x <- 12ab;',
            'leading zero': 'x <- 012;',
            'number above 0xffff': 'x <- 65536;',
            'hex above 0xffff': 'x <- 0x10000;',
            'string above 65535 bytes': '"' + 'q' * 0x10000 + '"',
        }
        for name, text in cases.items():
            with self.subTest(name):
                with self.assertRaises(TokError):
                    lex(text)

    def test_identifier_above_255_bytes(self):
        lex('a' * 256)  # the lexer reads it; the writer rejects it
        with self.assertRaises(TokError):
            stream(('ID', 'a' * 256))
        self.assertEqual(b'\x04\xff' + b'a' * 255, body(stream(('ID', 'a' * 255))))

    def test_line_above_65535(self):
        with self.assertRaises(TokError):
            encode([('T.B', 65540, sym(';'))])


class InterningTests(unittest.TestCase):
    def test_newid_once_then_one_byte(self):
        data = stream(('ID', 'a'), ('ID', 'b'), ('ID', 'a'), ('ID', 'b'))
        self.assertEqual(b'\x04\x01a\x04\x01b\x80\x81', body(data))

    def test_idw_from_128(self):
        names = ['n{0}'.format(i) for i in range(130)]
        tokens = [('ID', n) for n in names] + [('ID', 'n127'), ('ID', 'n128'), ('ID', 'n129'), ('ID', 'n0')]
        data = stream(*tokens)
        self.assertTrue(body(data).endswith(b'\xff\x05\x00\x80\x05\x00\x81\x80'))
        self.assertEqual([('ID', n) for n in names] + [('ID', 'n127'), ('ID', 'n128'), ('ID', 'n129'), ('ID', 'n0')],
                         [t for t in decode(data) if t[0] == 'ID'])


class EncodeTests(unittest.TestCase):
    def test_hello_example(self):
        items = [('HELLO.B', 10, token) for token in lex(HELLO_SOURCE.strip())]
        self.assertEqual(HELLO_BYTES, encode(items))

    def test_link_and_addr(self):
        data = encode([('T.B', 10, ('LINK', 'std')), ('T.B', 20, ('ADDR', (0, 0x6000))),
                       ('T.B', 30, ('ADDR', (1, 0xf000))), ('T.B', 40, ('ADDR', (2, 0x5c00)))])
        self.assertEqual(b'\x03\x03std\x01\x00\x14\x08\x00\x60\x00\x01\x00\x1e\x08\x01\xf0\x00'
                         b'\x01\x00\x28\x08\x02\x5c\x00', body(data))

    def test_markers_lazy(self):
        data = encode([('A.B', 10, sym(';')), ('A.B', 10, sym(';')), ('A.B', 30, sym(';')),
                       ('B.H', 10, sym(';')), ('A.B', 30, sym(';')), ('A.B', 40, sym(';'))])
        self.assertEqual(b'T\x01\x02\x03A.B\x01\x00\x0a\x25\x25\x01\x00\x1e\x25'
                         b'\x02\x03B.H\x01\x00\x0a\x25'
                         b'\x02\x03A.B\x01\x00\x1e\x25\x01\x00\x28\x25\x00', data)

    def test_empty_stream(self):
        self.assertEqual(b'T\x01\x00', encode([]))


class DecodeTests(unittest.TestCase):
    def test_hello_round_trip(self):
        self.assertEqual([('FILE', 'HELLO.B'), ('LINE', 10), sym('word'), ('ID', 'main'), sym('('), sym(')'), sym('{'),
                          ('ID', 'puts'), sym('('), ('STR', 'hi'), sym(')'), sym(';'), sym('return'), ('NUM', 0),
                          sym(';'), sym('}')], decode(HELLO_BYTES))

    def test_round_trip_of_every_kind(self):
        items = [('A.B', 10, t) for t in lex('word f(byte x) { x <- x != 0x10 && !~#x; asm 1, :f; }')]
        items += [('A.B', 20, ('LINK', 'stdio')), ('H.H', 10, ('ADDR', (2, 0x1234))), ('H.H', 20, ('STR', 's' * 300))]
        expected = [('FILE', 'A.B'), ('LINE', 10)] + [t for _, _, t in items[:-3]]
        expected += [('LINE', 20), ('LINK', 'stdio'), ('FILE', 'H.H'), ('LINE', 10), ('ADDR', (2, 0x1234)),
                     ('LINE', 20), ('STR', 's' * 300)]
        self.assertEqual(expected, decode(encode(items)))

    def test_rejections(self):
        cases = {
            'bad header': b'X\x01\x00',
            'bad version': b'T\x02\x00',
            'empty': b'',
            'unknown byte': b'T\x01\x17\x00',
            'unknown byte 0x51': b'T\x01\x51\x00',
            'unknown identifier': b'T\x01\x80\x00',
            'unknown wide identifier': b'T\x01\x05\x00\x00\x00',
            'truncated NUM': b'T\x01\x06\x00',
            'truncated STR': b'T\x01\x07\x05ab',
            'truncated STRW': b'T\x01\x09\x01\x00ab',
            'truncated NEWID': b'T\x01\x04',
            'truncated LINE': b'T\x01\x01\x00',
            'truncated ADDR': b'T\x01\x08\x00\x60',
            'no EOF': b'T\x01\x25',
            'no EOF after header': b'T\x01',
            'bytes after EOF': b'T\x01\x00\x25',
        }
        for name, data in cases.items():
            with self.subTest(name):
                with self.assertRaises(TokFormatError):
                    decode(data)


class TokenizeTests(unittest.TestCase):
    """bc.tokenize: token-mode preprocessing (object-mode include rule, defines, markers, links, addresses)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w', encoding='utf8', newline='\n') as f:
            f.write(text)
        return path

    def tokenize(self, name, text):
        return bc.tokenize(self.write(name, text))

    def tokens(self, name, text):
        return decode(self.tokenize(name, text))

    def tokenize_fails(self, name, text):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            self.tokenize(name, text)
        self.assertEqual(1, ctx.exception.code)
        self.assertIn('error', err.getvalue())
        return err.getvalue()

    def test_hello_file(self):
        self.assertEqual(HELLO_BYTES, self.tokenize('hello.b', HELLO_SOURCE))

    def test_define_replaced_by_value_tokens(self):
        toks = self.tokens('d.b', '#define MAX 10\n#define CALL f(1, 2)\nx <- MAX; CALL;\n')
        self.assertEqual([('FILE', 'D.B'), ('LINE', 30), ('ID', 'x'), sym('<-'), ('NUM', 10), sym(';'),
                          ('ID', 'f'), sym('('), ('NUM', 1), sym(','), ('NUM', 2), sym(')'), sym(';')], toks)
        self.assertNotIn(('ID', 'MAX'), toks)
        self.assertNotIn(b'MAX', self.tokenize('d2.b', '#define MAX 10\nx <- MAX;\n'))

    def test_define_not_in_string(self):
        toks = self.tokens('d.b', '#define MAX 10\nputs("MAX");\n')
        self.assertIn(('STR', 'MAX'), toks)

    def test_comments_dropped(self):
        toks = self.tokens('c.b', '// a comment line\nx <- 1; // trailing\n  // indented\n')
        self.assertEqual([('FILE', 'C.B'), ('LINE', 20), ('ID', 'x'), sym('<-'), ('NUM', 1), sym(';')], toks)

    def test_line_numbers_count_blank_lines(self):
        toks = self.tokens('l.b', '\n\nx;\n\n   \ny;\n')
        self.assertEqual([('FILE', 'L.B'), ('LINE', 30), ('ID', 'x'), sym(';'), ('LINE', 60), ('ID', 'y'), sym(';')],
                         toks)

    def test_markers_entering_and_leaving_an_include(self):
        self.write('inc.h', 'word g();\n')
        toks = self.tokens('m.b', 'a;\n#include inc.h\nb;\n')
        self.assertEqual([('FILE', 'M.B'), ('LINE', 10), ('ID', 'a'), sym(';'),
                          ('FILE', 'INC.H'), ('LINE', 10), sym('word'), ('ID', 'g'), sym('('), sym(')'), sym(';'),
                          ('FILE', 'M.B'), ('LINE', 30), ('ID', 'b'), sym(';')], toks)

    def test_defines_only_header_writes_no_file(self):
        self.write('defs.h', '#define ONE 1\n\n// only defines\n#define TWO 2\n')
        toks = self.tokens('m.b', '#include defs.h\nx <- ONE + TWO;\n')
        self.assertEqual([('FILE', 'M.B'), ('LINE', 20), ('ID', 'x'), sym('<-'), ('NUM', 1), sym('+'), ('NUM', 2),
                          sym(';')], toks)

    def test_include_b_reads_h_and_links(self):
        self.write('lib.h', 'word lf();\n')
        self.write('lib.b', 'word lf() { return 1; }\n')
        toks = self.tokens('m.b', '#include lib.b\n#link lib\n#link other\n#include lib.b\nlf();\n')
        self.assertEqual([('FILE', 'M.B'), ('LINE', 10), ('LINK', 'lib'),
                          ('FILE', 'LIB.H'), ('LINE', 10), sym('word'), ('ID', 'lf'), sym('('), sym(')'), sym(';'),
                          ('FILE', 'M.B'), ('LINE', 30), ('LINK', 'other'),
                          ('FILE', 'LIB.H'), ('LINE', 10), sym('word'), ('ID', 'lf'), sym('('), sym(')'), sym(';'),
                          ('FILE', 'M.B'), ('LINE', 50), ('ID', 'lf'), sym('('), sym(')'), sym(';')], toks)

    def test_explicit_link_first_then_include_deduplicated(self):
        self.write('lib.h', '\n')
        toks = self.tokens('m.b', '#link lib\n#include lib.b\n')
        self.assertEqual([('FILE', 'M.B'), ('LINE', 10), ('LINK', 'lib')], toks)

    def test_addr_kinds(self):
        toks = self.tokens('a.b', '#code 0x6000\n#heap 0xf000\n#codelimit 0x5c00\n#code 0x7000\n')
        self.assertEqual([('FILE', 'A.B'), ('LINE', 10), ('ADDR', (0, 0x6000)), ('LINE', 20), ('ADDR', (1, 0xf000)),
                          ('LINE', 30), ('ADDR', (2, 0x5c00)), ('LINE', 40), ('ADDR', (0, 0x7000))], toks)

    def test_identifiers_numbered_across_files(self):
        self.write('h.h', 'word a();\n')
        data = self.tokenize('m.b', '#include h.h\nword b() { a(); }\n')
        self.assertIn(b'\x04\x01a', data)
        self.assertIn(b'\x04\x01b\x20\x21\x22\x80', data)

    def test_errors(self):
        self.write('cyc.h', '#include cyc.h\n')
        self.write('a.h', '#include b.h\n')
        self.write('b.h', '#include a.h\n')
        cases = {
            'bad char': 'x $ y;\n',
            'unterminated string': 'puts("abc);\n',
            'unterminated char': "c <- 'a\n",
            'malformed number': 'x <- 12ab;\n',
            'hex without digits': 'x <- 0x;\n',
            'number above 0xffff': 'x <- 70000;\n',
            'long string': 'puts("' + 'q' * 0x10000 + '");\n',
            'long identifier': 'x' * 256 + ';\n',
            'missing include': '#include nothere.h\n',
            'missing header for .b': '#include nothere.b\n',
            'self include': '#include cyc.h\n',
            'include cycle': '#include a.h\n',
            'malformed define': '#define\n',
            'malformed link': '#link a b\n',
            'malformed address': '#code zz\n',
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.tokenize_fails('e.b', text)

    def test_line_above_65535_is_an_error(self):
        self.tokenize_fails('big.b', '\n' * 6553 + 'x;\n')
        self.tokenize('ok.b', '\n' * 6552 + 'x;\n')


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), 'w', encoding='utf8', newline='\n') as f:
            f.write(text)

    def bc(self, *args):
        return subprocess.run([sys.executable, BC] + list(args), cwd=self.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def test_writes_tok_beside_source(self):
        os.mkdir(os.path.join(self.tmp, 'sub'))
        self.write(os.path.join('sub', 'hello.b'), HELLO_SOURCE)
        res = self.bc('--tok', os.path.join('sub', 'hello.b'))
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertEqual('', res.stderr)
        self.assertEqual('bc: {0} -> {1}'.format(os.path.join('sub', 'hello.b'), os.path.join('sub', 'hello.tok')),
                         res.stdout.strip())
        with open(os.path.join(self.tmp, 'sub', 'hello.tok'), 'rb') as f:
            self.assertEqual(HELLO_BYTES, f.read())
        self.assertEqual(['hello.b', 'hello.tok'], sorted(os.listdir(os.path.join(self.tmp, 'sub'))))

    def test_error_exit_1_and_no_tok(self):
        self.write('bad.b', 'x $ y;\n')
        self.write('bad.tok', 'stale')
        res = self.bc('--tok', 'bad.b')
        self.assertEqual(1, res.returncode)
        self.assertIn('bad.b:1:1: error:', res.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'bad.tok')))

    def test_tok_with_obj_or_btap_rejected(self):
        self.write('hello.b', HELLO_SOURCE)
        for flag in ('--obj', '--btap'):
            with self.subTest(flag):
                res = self.bc('--tok', flag, 'hello.b')
                self.assertEqual(2, res.returncode)
                self.assertFalse(os.path.exists(os.path.join(self.tmp, 'hello.tok')))
        self.assertEqual(['hello.b'], os.listdir(self.tmp))

    def test_verbose_and_asm_extensions_accepted(self):
        self.write('hello.b', '#define X 1\nasm "mov a, X";\n')
        res = self.bc('--tok', '--verbose', '--asm-extensions', 'hello.b')
        self.assertEqual(0, res.returncode, res.stderr)
        with open(os.path.join(self.tmp, 'hello.tok'), 'rb') as f:
            self.assertIn(('STR', 'mov a, 1'), decode(f.read()))
        res = self.bc('--tok', 'hello.b')
        with open(os.path.join(self.tmp, 'hello.tok'), 'rb') as f:
            self.assertIn(('STR', 'mov a, X'), decode(f.read()))


if __name__ == '__main__':
    unittest.main()
