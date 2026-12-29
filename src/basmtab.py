"""Writes BASM's tables for the promoted bc8186 forms (#300, #318) from bc818x_isa.FORMS.

    python3 basmtab.py            (from src/) rewrites bcc64/basmtab.b and bcc64/basm2tab.b
    python3 basmtab.py --check    exits 1 and names every file that is not what would be written

The promoted forms are bc818x_isa.PROMOTED_FORM_KEYS. Each output is a part of its module (C31: a
`.b` with no `.h`, pasted where it is included), committed because BASM is built on the machine
later and its sources must be on the source disc (G12). The generator is the only writer; a form
whose operand or layout field has no mapping below is an error, and nothing is written then.

Form id: the index of the form in FORMS (the `.BAI` rule of src/bcc64/basmi.h), written as two
upper-case hex digits so that it stays printable ASCII (ids go above '0' + 79).

A string literal holds at most 254 characters (D17), so each table is split into parts, always
between two entries. `basm_ptab(part)` and `basm2_ptab(part)` return part 0, 1, ... and an empty
string after the last one.

basmtab.b, `word basm_ptab(byte part)` (pass 1): entries of 8 characters, in FORMS order:
    the mnemonic (3 characters), the form id (2 hex digits), then one shape code per operand
    (up to 3), padded with blanks. One shape code per operand of the FORMS form, in order.
    Shape codes (see src/bcc64/basm.h):
        k  the count pair esei of cpl, cpr and fil               (BLOCK_COUNT_PAIR_NAME)
        G  a frame data register: a ci cs di ds ei es            (FRAME_REGISTER_NAMES)
        K  a frame data pair: csci dsdi esei                     (FRAME_PAIR_NAMES)
        F  the pair of `mov xsxi, pp` and `mov pp, xsxi`: csci dsdi esei sssi
                                                                 (FRAME_XSXI_PAIR_NAMES)
        U  the pair xsxi                                         (FRAME_BASE_PAIR_NAME)
        I 1 2 3  frame memory #[xsxi+o]: short, long, register, pair offset
        4 5 6 7  a frame address [xsxi+o]: the same four offset kinds
        b w  a constant stored in the frame: exactly 0xHH (byte), exactly 0xHHHH (word)
    A frame operand is one operand slot holding its offset: an encoded byte (sign bit 0x80 |
    magnitude) or word (0x8000 | magnitude), -0 being 0, or the number of the register or pair.

basm2tab.b, `word basm2_ptab(byte part)` (pass 2): entries of 14 characters, in FORMS order:
    the form id (2 hex digits), then the byte layout, padded with blanks to 12 characters, in the
    layout notation of basm2_form (src/tests/test_basm2_forms.py): 0-9 A-F a fixed nibble, a-h a
    nibble of an operand value (operand (c - 'a') & 1, shifted right by ((c - 'a') >> 1) * 4).
    The operand positions are those of the FORMS operand tuple (a store has the offset first).
    A data register is the low nibble of its value, a pair is its high nibble (the pair's
    segment register, the number the ISA encodes), a byte is two nibbles and a word four. A
    register or pair offset is encoded like the data register or pair.
"""
import argparse
import os
import sys

import bc818x_isa as isa

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, 'bcc64')
PASS1_FILE = 'basmtab.b'
PASS2_FILE = 'basm2tab.b'

MNEMONIC_WIDTH = 3
MAX_OPERANDS = 3
PASS1_WIDTH = MNEMONIC_WIDTH + 2 + MAX_OPERANDS
PASS2_LAYOUT_WIDTH = 12
PASS2_WIDTH = 2 + PASS2_LAYOUT_WIDTH
MAX_STRING = 254        # D17, of one literal: one part of a table
ENTRIES_PER_LINE = 6
MAX_LINE = 80           # the source-line limit

# frame operand -> its pass 1 shape code (src/bcc64/basm.h)
FRAME_OPERAND_SHAPES = {
    '#[xsxi+imm8]': 'I',
    '#[xsxi+imm16]': '1',
    '#[xsxi+reg]': '2',
    '#[xsxi+pair]': '3',
    '[xsxi+imm8]': '4',
    '[xsxi+imm16]': '5',
    '[xsxi+reg]': '6',
    '[xsxi+pair]': '7',
}
# the other operands of the frame forms, and of `mov xsxi, pp` / `mov pp, xsxi`
FRAME_DATA_SHAPES = {'reg': 'G', 'pair': 'K', 'imm8': 'b', 'imm16': 'w'}
XSXI_SHAPES = {'xsxi': 'U', 'pair': 'F'}

# layout field -> (the operands it can come from, the shift of each of its nibbles)
LAYOUT_FIELDS = {
    'r': (('reg',), (0,)),
    'p': (('pair',), (4,)),
    's': (('#[xsxi+reg]', '[xsxi+reg]'), (0,)),
    'q': (('#[xsxi+pair]', '[xsxi+pair]'), (4,)),
    'oo': (('#[xsxi+imm8]', '[xsxi+imm8]'), (4, 0)),
    'mmnn': (('#[xsxi+imm16]', '[xsxi+imm16]'), (12, 8, 4, 0)),
    'ii': (('imm8',), (4, 0)),
    'hhll': (('imm16',), (12, 8, 4, 0)),
}


class BasmTabError(Exception):
    """A promoted form that has no BASM mapping."""


def promoted(forms=None, keys=None):
    """[(form id, form)] of the promoted forms, in the order of the table."""
    forms = isa.FORMS if forms is None else forms
    keys = isa.PROMOTED_FORM_KEYS if keys is None else keys
    by_key = {form.key: index for index, form in enumerate(forms)}
    result = []
    for key in keys:
        if key not in by_key:
            raise BasmTabError('promoted form %s is not in FORMS' % key)
        form = forms[by_key[key]]
        if form.cpu != isa.CPU_BC8186:
            raise BasmTabError('promoted form %s is not a bc8186 form' % key)
        result.append((by_key[key], form))
    return sorted(result, key=lambda item: item[0])


def shape_code(form, position):
    """The pass 1 shape code of operand `position` of the form."""
    operand = form.operands[position]
    shapes = {}
    if form.key.startswith('mov.frame_'):
        shapes = {**FRAME_OPERAND_SHAPES, **FRAME_DATA_SHAPES}
    elif form.key in ('mov.xsxi_set', 'mov.xsxi_get'):
        shapes = XSXI_SHAPES
    elif operand == isa.BLOCK_COUNT_PAIR_NAME:
        return 'k'
    if operand not in shapes:
        raise BasmTabError('form %s: operand %d (%s) has no BASM shape code' % (form.key, position, operand))
    return shapes[operand]


def layout(form):
    """The pass 2 layout of the form in the notation of basm2_form."""
    out = []
    index = 0
    nibbles = form.nibbles
    while index < len(nibbles):
        if nibbles[index] in '0123456789ABCDEF':
            out.append(nibbles[index])
            index += 1
            continue
        for field, (operands, shifts) in LAYOUT_FIELDS.items():
            found = [i for i, operand in enumerate(form.operands) if operand in operands]
            if found and nibbles.startswith(field, index):
                out += [chr(ord('a') + found[0] + 2 * (shift // 4)) for shift in shifts]
                index += len(field)
                break
        else:
            raise BasmTabError('form %s: layout field %r has no BASM2 code' % (form.key, nibbles[index]))
    text = ''.join(out)
    if len(text) > PASS2_LAYOUT_WIDTH:
        raise BasmTabError('form %s: layout %s is longer than %d' % (form.key, text, PASS2_LAYOUT_WIDTH))
    return text


def pass1_entry(index, form):
    if len(form.mnemonic) != MNEMONIC_WIDTH:
        raise BasmTabError('form %s: mnemonic %s is not %d characters' % (form.key, form.mnemonic, MNEMONIC_WIDTH))
    if len(form.operands) > MAX_OPERANDS:
        raise BasmTabError('form %s has more than %d operands' % (form.key, MAX_OPERANDS))
    shapes = ''.join(shape_code(form, i) for i in range(len(form.operands)))
    return (form.mnemonic + '%02X' % index + shapes).ljust(PASS1_WIDTH)


def pass2_entry(index, form):
    return ('%02X' % index + layout(form)).ljust(PASS2_WIDTH)


def split_parts(entries, width):
    """The table text in parts of whole entries, each at most MAX_STRING characters."""
    count = MAX_STRING // width
    return [''.join(entries[i:i + count]) for i in range(0, len(entries), count)]


def _function(name, entries, width, comment):
    lines = ['word %s(byte part)' % name, '{']
    lines += ['    //' + line for line in comment]
    per_line = max(1, min(ENTRIES_PER_LINE, (MAX_LINE - len('        return "";')) // width))
    for part, text in enumerate(split_parts(entries, width)):
        lines += ['    if(part = %d)' % part, '    {']
        pieces = [text[i:i + width * per_line] for i in range(0, len(text), width * per_line)]
        for number, piece in enumerate(pieces):
            lead = '        return ' if number == 0 else '               '
            tail = ';' if number == len(pieces) - 1 else ''
            lines.append('%s"%s"%s' % (lead, piece, tail))
        lines.append('    }')
    lines += ['    return "";', '}']
    return lines


def _file(name, intro, function_lines):
    lines = ['// %s - generated by basmtab.py from bc818x_isa.py - do not edit.' % name]
    lines += ['// ' + line for line in intro]
    lines.append('')
    lines += function_lines
    return '\n'.join(lines) + '\n'


def render(forms=None, keys=None):
    """{file name: text} for the promoted forms; raises BasmTabError before anything is produced."""
    chosen = promoted(forms, keys)
    entries1 = [pass1_entry(index, form) for index, form in chosen]
    entries2 = [pass2_entry(index, form) for index, form in chosen]
    pass1 = _file(PASS1_FILE, [
        'The promoted bc8186 forms for pass 1 (BASM): entries of %d characters,' % PASS1_WIDTH,
        'in FORMS order: the mnemonic, the form id (2 hex digits), one shape code',
        'per operand, blanks. basm_ptab(part) is part 0, 1, ... of the table, then',
        'an empty string (a literal holds at most %d characters).' % MAX_STRING,
        'Part of basm.b (C31, no header). See src/basmtab.py for the shape codes.'],
        _function('basm_ptab', entries1, PASS1_WIDTH, ['a part of the promoted forms, see the top of the file']))
    pass2 = _file(PASS2_FILE, [
        'The promoted bc8186 forms for pass 2 (BASM2): entries of %d characters,' % PASS2_WIDTH,
        'in FORMS order: the form id (2 hex digits), the layout (the notation of',
        'basm2_form), blanks. basm2_ptab(part) is part 0, 1, ... of the table,',
        'then an empty string (a literal holds at most %d characters).' % MAX_STRING,
        'Part of basm2.b (C31, no header). See src/basmtab.py.'],
        _function('basm2_ptab', entries2, PASS2_WIDTH, ['a part of the promoted layouts, see the top of the file']))
    return {PASS1_FILE: pass1, PASS2_FILE: pass2}


def read_text(path):
    """The file with its line endings normalised (a working tree may have CRLF, the blob has LF)."""
    with open(path, 'r', encoding='latin-1', newline=None) as handle:
        return handle.read()


def stale(outputs, folder=OUT_DIR):
    """Names of the files in the folder that differ from `outputs` (or are missing)."""
    result = []
    for name, text in outputs.items():
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or read_text(path) != text:
            result.append(name)
    return result


def write(outputs, folder=OUT_DIR):
    for name, text in outputs.items():
        with open(os.path.join(folder, name), 'w', encoding='latin-1', newline='\n') as handle:
            handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--check', action='store_true', help='write nothing; exit 1 when a file is stale')
    args = parser.parse_args(argv)
    try:
        outputs = render()
    except BasmTabError as error:
        print('basmtab: %s' % error, file=sys.stderr)
        return 1
    if args.check:
        names = stale(outputs)
        for name in names:
            print('basmtab: bcc64/%s is stale, run python3 basmtab.py' % name, file=sys.stderr)
        return 1 if names else 0
    write(outputs)
    return 0


if __name__ == '__main__':
    sys.exit(main())
