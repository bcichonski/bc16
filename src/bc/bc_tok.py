"""`.TOK` token stream (#130): the lexer, the writer (`encode`) and the reader (`decode`).

`bc --tok f.b` writes `f.tok`, the oracle BCC (#106) is compared with byte for byte. The token-mode
preprocessing (defines, includes, #link, address directives, file and line of every line) is in
`bc.py` (`tokenize`), with the compiler's own preprocessing rules; this module only lexes the text that
comes out of it and writes / reads the bytes.

A token is a `(kind, value)` pair:
    ('SYM', text)            keyword, punctuation or operator: 'word', '(', '<-', '!=', ...
    ('ID', name)             identifier
    ('NUM', value)           number (decimal, 0x hex or 'c'), 0..0xffff
    ('STR', text)            string literal without the quotes: STR (0-255 bytes) or STRW (256+, #130 D11)
    ('LINK', name)           a #link (or the link of an object-mode #include X.b)
    ('ADDR', (kind, value))  #code (kind 0), #heap (1), #codelimit (2), #stack (3), #overlay (4)
`decode` also returns the markers ('FILE', name) and ('LINE', number).
"""
import re

HEADER = b'T\x01'  # 'T', version 1

EOF = 0x00
LINE = 0x01
FILE = 0x02
LINK = 0x03
NEWID = 0x04
IDW = 0x05
NUM = 0x06
STR = 0x07
ADDR = 0x08
STRW = 0x09  # a string of 256 bytes or more: 09 len(2) bytes (#130 D11)
ID_BASE = 0x80  # 80+n: identifier n, n < 128

KEYWORDS = ('word', 'byte', 'if', 'else', 'while', 'return', 'asm')  # 10-16
PUNCTUATION = ('(', ')', '{', '}', ',', ';', ':', '<-', '***')  # 20-28
UNARY = ('#', '!', '~')  # 30-32
# 40-4f in this order, then '!=' = 50 (17 operators, #130 D3)
BINARY = ('*', '/', '%', '+', '-', '&', '|', '<<', '>>', '<=', '>=', '>', '<', '&&', '||', '=', '!=')

ADDR_NAMES = ('code', 'heap', 'codelimit', 'stack', 'overlay')
ADDR_KINDS = {name: kind for kind, name in enumerate(ADDR_NAMES)}

SYMBOL_CODES = {}
SYMBOL_CODES.update({text: 0x10 + i for i, text in enumerate(KEYWORDS)})
SYMBOL_CODES.update({text: 0x20 + i for i, text in enumerate(PUNCTUATION)})
SYMBOL_CODES.update({text: 0x30 + i for i, text in enumerate(UNARY)})
SYMBOL_CODES.update({text: 0x40 + i for i, text in enumerate(BINARY)})
CODE_SYMBOLS = {code: text for text, code in SYMBOL_CODES.items()}

# punctuation and operators, longest first: '<-' before '<=' / '<<' / '<', '&&' before '&', '***' before '*'
SYMBOLS = sorted(PUNCTUATION + UNARY + BINARY, key=len, reverse=True)

IDENT = re.compile(r'[A-Za-z][A-Za-z0-9_]*')
NUMBER_TOKEN = re.compile(r'[0-9][A-Za-z0-9_]*')
HEX = re.compile(r'0x[0-9a-fA-F]+')
DECIMAL = re.compile(r'[1-9][0-9]*|0')

MAX_WORD = 0xffff
MAX_LEN = 255  # one-byte length: names, short strings
MAX_STRING = 0xffff  # two-byte length: STRW
MAX_LITERAL = 254  # longest string literal of the language (D17, #108); the formats keep the wider bounds


class TokError(Exception):
    """A lexical error, or a value the format cannot hold (reported by bc.py, exit 1)."""


class TokFormatError(ValueError):
    """A malformed `.tok` file (raised by `decode`)."""


def _number(text):
    if HEX.fullmatch(text):
        value = int(text[2:], 16)
    elif DECIMAL.fullmatch(text):
        # No leading zeroes. Reject oversized decimals before Python's int digit limit.
        if len(text) > len(str(MAX_WORD)):
            raise TokError('number {0} is above 0xffff'.format(text))
        value = int(text)
    else:
        raise TokError('malformed number {0}'.format(text))
    if value > MAX_WORD:
        raise TokError('number {0} is above 0xffff'.format(text))
    return value


def _bytes(text, what, limit=MAX_LEN):
    try:
        data = text.encode('latin-1')
    except UnicodeEncodeError:
        raise TokError('{0} has a character above 0xff: {1}'.format(what, text))
    if len(data) > limit:
        raise TokError('{0} is longer than {1} bytes'.format(what, limit))
    return data


def lex(text):
    """The tokens of one line of source text (after #define substitution). Raises TokError."""
    tokens = []
    pos = 0
    length = len(text)
    while pos < length:
        c = text[pos]
        if c in ' \t':
            pos += 1
        elif text.startswith('//', pos):
            break
        elif IDENT.match(text, pos):
            word = IDENT.match(text, pos).group(0)
            tokens.append(('SYM', word) if word in KEYWORDS else ('ID', word))
            pos += len(word)
        elif NUMBER_TOKEN.match(text, pos):
            match = NUMBER_TOKEN.match(text, pos)
            tokens.append(('NUM', _number(match.group(0))))
            pos = match.end()
        elif c == "'":
            if pos + 2 >= length or text[pos + 2] != "'":
                raise TokError('unterminated char literal: {0}'.format(text[pos:]))
            value = ord(text[pos + 1])
            if value > MAX_WORD:
                raise TokError('char literal above 0xffff: {0}'.format(text[pos:pos + 3]))
            tokens.append(('NUM', value))
            pos += 3
        elif c == '"':
            end = text.find('"', pos + 1)
            if end < 0:
                raise TokError('unterminated string: {0}'.format(text[pos:]))
            literal = text[pos + 1:end]
            if len(_bytes(literal, 'string', MAX_STRING)) > MAX_LITERAL:
                raise TokError('string longer than {0} bytes'.format(MAX_LITERAL))
            tokens.append(('STR', literal))
            pos = end + 1
        else:
            for symbol in SYMBOLS:
                if text.startswith(symbol, pos):
                    tokens.append(('SYM', symbol))
                    pos += len(symbol)
                    break
            else:
                raise TokError("character '{0}' starts no token".format(c))
    return tokens


def _word(value):
    return bytes(((value >> 8) & 0xff, value & 0xff))


def _counted(text, what):
    data = _bytes(text, what)
    if not data:
        raise TokError('{0} is empty'.format(what))
    return bytes((len(data),)) + data


def encode(items):
    """`.TOK` bytes of `items`, each `(file name, texted line number, token)` in stream order.

    Identifiers are numbered in order of first appearance (NEWID, then 80+n or IDW n). A FILE marker
    (then LINE) is written before a token whose file differs from the last FILE written, else a LINE
    when its line differs from the last LINE (lazy markers, #130 D4). Raises TokError."""
    out = bytearray(HEADER)
    names = {}
    last_file = None
    last_line = None
    for file_name, line, token in items:
        if line < 0 or line > MAX_WORD:
            raise TokError('{0}: line number {1} is above 65535'.format(file_name, line))
        if file_name != last_file:
            out.append(FILE)
            out += _counted(file_name, 'file name')
            last_file = file_name
            last_line = None
        if line != last_line:
            out.append(LINE)
            out += _word(line)
            last_line = line
        kind, value = token
        if kind == 'SYM':
            out.append(SYMBOL_CODES[value])
        elif kind == 'ID':
            number = names.get(value)
            if number is None:
                if len(names) > MAX_WORD:
                    raise TokError('more than 65536 identifiers')
                names[value] = len(names)
                out.append(NEWID)
                out += _counted(value, 'identifier')
            elif number < 0x80:
                out.append(ID_BASE + number)
            else:
                out.append(IDW)
                out += _word(number)
        elif kind == 'NUM':
            out.append(NUM)
            out += _word(value)
        elif kind == 'STR':
            data = _bytes(value, 'string', MAX_STRING)
            if len(data) <= MAX_LEN:
                out.append(STR)
                out.append(len(data))
            else:
                out.append(STRW)
                out += _word(len(data))
            out += data
        elif kind == 'LINK':
            out.append(LINK)
            out += _counted(value, 'link name')
        elif kind == 'ADDR':
            addr_kind, address = value
            if addr_kind not in ADDR_KINDS.values():
                raise TokError('unknown ADDR kind {0}'.format(addr_kind))
            if address > MAX_WORD:
                raise TokError('address 0x{0:x} is above 0xffff'.format(address))
            out.append(ADDR)
            out.append(addr_kind)
            out += _word(address)
        else:
            raise ValueError('unknown token kind {0}'.format(kind))
    out.append(EOF)
    return bytes(out)


def decode(data):
    """The tokens of a `.tok` file, with the FILE / LINE markers, identifiers resolved to their text by
    rebuilding the name table from NEWID (as BCC2 will). Raises TokFormatError on a bad header, an unknown
    byte, an unknown identifier number, a truncated payload, a missing EOF or bytes after it."""
    data = bytes(data)
    if data[:2] != HEADER:
        raise TokFormatError('bad header: expected 54 01')
    pos = 2
    names = []
    tokens = []

    def take(count):
        nonlocal pos
        if pos + count > len(data):
            raise TokFormatError('truncated payload at offset {0}'.format(pos))
        chunk = data[pos:pos + count]
        pos += count
        return chunk

    def word():
        chunk = take(2)
        return (chunk[0] << 8) | chunk[1]

    def counted():
        return take(take(1)[0]).decode('latin-1')

    def identifier(number):
        if number >= len(names):
            raise TokFormatError('unknown identifier number {0} at offset {1}'.format(number, pos - 1))
        return names[number]

    while True:
        if pos >= len(data):
            raise TokFormatError('missing EOF')
        code = data[pos]
        pos += 1
        if code == EOF:
            if pos != len(data):
                raise TokFormatError('bytes after EOF at offset {0}'.format(pos))
            return tokens
        if code == LINE:
            tokens.append(('LINE', word()))
        elif code == FILE:
            tokens.append(('FILE', counted()))
        elif code == LINK:
            tokens.append(('LINK', counted()))
        elif code == NEWID:
            name = counted()
            names.append(name)
            tokens.append(('ID', name))
        elif code == IDW:
            tokens.append(('ID', identifier(word())))
        elif code == NUM:
            tokens.append(('NUM', word()))
        elif code == STR:
            tokens.append(('STR', counted()))
        elif code == STRW:
            tokens.append(('STR', take(word()).decode('latin-1')))
        elif code == ADDR:
            kind = take(1)[0]
            if kind >= len(ADDR_NAMES):
                raise TokFormatError('unknown ADDR kind {0}'.format(kind))
            tokens.append(('ADDR', (kind, word())))
        elif code >= ID_BASE:
            tokens.append(('ID', identifier(code - ID_BASE)))
        elif code in CODE_SYMBOLS:
            tokens.append(('SYM', CODE_SYMBOLS[code]))
        else:
            raise TokFormatError('unknown byte 0x{0:02x} at offset {1}'.format(code, pos - 1))
