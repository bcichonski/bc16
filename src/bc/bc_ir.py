"""The `.IR` op layer (#131): the stack-machine IR op table and code templates.

`Context.op` in `bc_ast.py` records each `(op, payload)` even when two ops share one
bc8186 constant-store instruction (#318). Comment lines are not ops.

Payload as recorded by `Context.op` (one tuple per op, fields in the order of `Op.payload`):
  'u8' / 'u16'  an int; 's16' a signed int (variable offsets)
  'name'        a str (#link names, symbol names)
  'sym'         the symbol's name: the B function name for FUNC/CALL (the encoder numbers the symbols)
  'label'       the local label's IR number (0, 1, 2... per module in allocation order)
  'str'         the string's bytes
  'items'       raw asm items: (0, byte) or (1, name) / (2, name) / (3, name) for :name / hi(:name) / lo(:name)
A template also takes `ref`, the text name of what the op refers to (the label of a jump or label op, the
called function's label, the string's data label, the function's label for FUNC): the host passes its own
spelling (`LABEL0003`, `DATA0004`, `F_main`); the expander may pass any.
"""

from dataclasses import dataclass
import os as _os
import sys as _sys

# bc runs with src/bc/ first on sys.path: append the parent src/ folder (never insert it at the front) so that
# the shared ISA table (the CPU names and the frame offset range, #215) is found.
_SRC = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _SRC not in _sys.path:
    _sys.path.append(_SRC)

import bc818x_isa as isa

CPU_BC8183 = isa.CPU_BC8183
CPU_BC8186 = isa.CPU_BC8186
CPU_NAMES = isa.CPU_NAMES
# the CPU of every `bc.py` build (flat and object) and of `expand` (#301, D-5); the Python API (`render`,
# `bc.compile`, `Context`) keeps its `cpu` keyword with the bc8183 default, the frozen reference set (D-6)
TARGET_CPU = CPU_BC8186

# Short variable access (#214, C21): the one table of the runtime entries in runtime.basm. Per shared
# routine: (entry prefix, lowest offset, highest offset). An access whose offset is in the range is
# `cal :<prefix>_<k>` (k decimal, `m<n>` for a negative offset); the entry loads the encoded offset into a
# and runs its own copy of the shared routine. Other offsets keep `mov a, k` + `cal :<routine>`.
# The ranges are capped (D2, A6: at most 8 entries, and the BDOS.SYS link fills each BLINK table to at most 80 %;
# measured by scripts/measurements/varaccess.py); a routine without a range has no entries.
SHORT_VAR_ENTRIES = {
    'stackvar8gt16': ('vg16', -2, -2),
    'stackvar8gt8': ('vg8', -1, -1),
    'stackvar8st16': ('vs16', 0, 2),
    'stackvar8st8': ('vs8', 0, 2),
}

# variable access: |offset| below this is the short form (entry or `mov a, k` + `cal :stackvar8*`)
SHORT_OFFSET_LIMIT = 127
# STACKHEAD += / -= n: n below this is the short form (`cal :stackheadrll8`)
SHORT_MOVE_LIMIT = 127


def offset8(offset):
    '''The 8-bit offset of the stackvar8* routines (G16): bit 7 = negative, the magnitude in bits 0-6.'''
    return -offset | 0x80 if offset < 0 else offset


def short_var_entry_name(prefix, offset):
    return '{0}_{1}{2}'.format(prefix, 'm' if offset < 0 else '', abs(offset))


def short_var_entry(routine, offset):
    '''The runtime entry for an access through `routine` at `offset`, or None when the offset is not in its set.'''
    if routine not in SHORT_VAR_ENTRIES:
        return None
    prefix, lo, hi_ = SHORT_VAR_ENTRIES[routine]
    if lo <= offset <= hi_:
        return short_var_entry_name(prefix, offset)
    return None


def _hi(value):
    return (value >> 8) & 0xff


def _lo(value):
    return value & 0xff


def load_a(i8):
    return 'mov a, 0x{0:02x}'.format(i8)


def load_csci(i16):
    return 'mov cs, 0x{0:02x}\n                mov ci, 0x{1:02x}'.format(_hi(i16), _lo(i16))


def load_dsdi(i16):
    return 'mov ds, 0x{0:02x}\n                mov di, 0x{1:02x}'.format(_hi(i16), _lo(i16))


def _lines(*instructions, indent=16):
    '''Code text: each instruction on its own line, each line preceded by a newline (the host's layout).'''
    return ''.join('\n' + ' ' * indent + instruction for instruction in instructions)


def short_var_text(routine, offset):
    '''The code of an access with |offset| < 127: the entry call when the offset is in the set, else the 5-byte form.'''
    entry = short_var_entry(routine, offset)
    if entry is not None:
        return _lines('cal :' + entry)
    return _lines(load_a(offset8(offset)), 'cal :' + routine)


def _long_var_text(long_routine, offset):
    '''The long form of a variable access: the 16-bit offset magnitude in dsdi, the sign in a, `cal :stackvar*`.'''
    oper = 'mov a, 0x01' if offset < 0 else 'xor a'
    return _lines(load_dsdi(abs(offset)), oper, 'cal :' + long_routine, indent=12)


def _var_text(short_routine, long_routine, offset):
    '''A variable access by its offset (C21): entry / short 5-byte form / long stackvar*(16-bit offset) form.'''
    if abs(offset) < SHORT_OFFSET_LIMIT:
        return short_var_text(short_routine, offset)
    return _long_var_text(long_routine, offset)


def _move_text(n, down):
    '''STACKHEAD += n (ENTER) or -= n (LEAVE); nothing for 0; csci is preserved.'''
    if n <= 0:
        return ''
    if n < SHORT_MOVE_LIMIT:
        return _lines(load_a(n | 0x80 if down else n & 0x7f), 'cal :stackheadrll8', indent=20)
    return _lines('psh cs', 'psh ci', load_csci(n), 'mov a, 0x01' if down else 'xor a', 'cal :stackheadroll',
                  'pop ci', 'pop cs', indent=20)


# bc8186 (#301, #318): E3 and E5 use short frame offsets through this magnitude.
# BASM also accepts long offsets, but the compilers keep the long runtime calls from 128 on.
FRAME_SHORT_LIMIT = isa.FRAME_OFFSET_SHORT_MAX


def is_long_offset(offset, cpu = CPU_BC8183):
    '''True when a variable access at `offset` takes the long runtime form (`stackvar*` with a 16-bit offset)
    on `cpu`: from 127 on the bc8183 (C21), from 128 on the bc8186.'''
    if cpu == CPU_BC8186:
        return abs(offset) > FRAME_SHORT_LIMIT
    return abs(offset) >= SHORT_OFFSET_LIMIT


def frame_operand(offset):
    '''The bc8186 short frame operand of a variable at `offset` from the stack head, which `xsxi` mirrors (ABI v2):
    `#[xsxi+0x05]`, `#[xsxi-0x02]`. ValueError when |offset| > 127 (that access keeps the long runtime form).'''
    if abs(offset) > FRAME_SHORT_LIMIT:
        raise ValueError('variable offset {0} does not fit a short frame operand'.format(offset))
    return '#[xsxi{0}0x{1:02x}]'.format('-' if offset < 0 else '+', abs(offset))


def _frame_load_byte(offset):
    # the byte result as on the bc8183: ci = the value, cs = 0
    return _lines('mov ci, ' + frame_operand(offset), 'mov cs, 0x00')


def _frame_load_word(offset):
    return _lines('mov csci, ' + frame_operand(offset))


def _frame_store_byte(offset):
    return _lines('mov {0}, ci'.format(frame_operand(offset)))


def _frame_store_word(offset):
    return _lines('mov {0}, csci'.format(frame_operand(offset)))


def constant_store(previous, name, payload, cpu):
    '''The E5 template for an adjacent LDC and short frame store, or None for separate templates.'''
    if cpu != CPU_BC8186 or name not in ('STVB', 'STVW') or not previous or previous[0] != 'LDC':
        return None
    offset = payload[0]
    if is_long_offset(offset, cpu):
        return None
    value = previous[1][0]
    immediate = '0x{0:02x}'.format(_lo(value)) if name == 'STVB' else '0x{0:04x}'.format(value)
    return _lines('mov {0}, {1}'.format(frame_operand(offset), immediate))


def _frame_var(frame_text, long_routine):
    '''The bc8186 template of a variable access: one frame instruction up to |offset| 127, else the long form.'''
    def template(payload, ref, indent):
        offset = payload[0]
        if is_long_offset(offset, CPU_BC8186):
            return _long_var_text(long_routine, offset)
        return frame_text(offset)
    return template


def _asm_item(item):
    kind, value = item
    if kind == 0:
        return '0x{0:02x}'.format(value)
    if kind == 1:
        return ':' + value
    return '{0}(:{1})'.format('hi' if kind == 2 else 'lo', value)


AND_TEXT = _lines('mov a, cs', 'or ci', 'mov ci, f', 'mov a, ds', 'or di', 'mov a, f', 'or ci', 'not a', 'and 0x01')
OR_VALUE_TEXT = _lines('mov a, cs', 'or ci', 'mov ci, f', 'not csci', 'and csci, 0x0001')

# value-context binary operators in .TOK order (C25): code 0x40 + index; template text
BINARY_OPERATORS = (
    ('*', _lines('mul csci, dsdi')),
    ('/', _lines('div csci, dsdi')),
    ('%', _lines('mod csci, dsdi')),
    ('+', _lines('add csci, dsdi')),
    ('-', _lines('sub csci, dsdi')),
    ('&', _lines('and csci, dsdi')),
    ('|', _lines('or csci, dsdi')),
    ('<<', _lines('shl csci, dsdi')),
    ('>>', _lines('shr csci, dsdi')),
    ('<=', _lines('cal :gt16', 'dec a', 'mov cs, 0x00', 'mov ci, a')),
    ('>=', _lines('cal :gteq16', 'mov cs, 0x00', 'mov ci, a', indent=20)),
    ('>', _lines('cal :gt16', 'mov cs, 0x00', 'mov ci, a', indent=20)),
    ('<', _lines('cal :gteq16', 'dec a', 'mov cs, 0x00', 'mov ci, a')),
    ('&&', AND_TEXT + _lines('mov cs, 0x00', 'mov ci, a')),
    ('||', _lines('or csci, dsdi')),
    ('=', _lines('cal :eq16', 'mov cs, 0x00', 'mov ci, a')),
    ('!=', _lines('cal :eq16', 'mov cs, 0x00', 'dec a', 'mov ci, a', indent=20)),
)


def binary_op(operator):
    '''The op name of a value-context binary operator.'''
    return 'BIN ' + operator


@dataclass(frozen=True)
class Op:
    code: int
    name: str
    payload: tuple      # field kinds, see the module docstring
    template: object    # template(payload, ref, indent) -> code text

    def render(self, payload = (), ref = None, indent = None):
        return self.template(tuple(payload), ref, indent)


def _fixed(text):
    return lambda payload, ref, indent: text


def _push(payload, ref, indent):
    # host layout only: the same instructions are written with 16 or 20 spaces at different sites
    return _lines('psh cs', 'psh ci', indent=indent or 16)


def _popd(payload, ref, indent):
    return _lines('pop di', 'pop ds', indent=indent or 16)


_OPS = [
    Op(0x00, 'END', (), _fixed('')),
    Op(0x01, 'SYM', ('name',), _fixed('')),
    Op(0x02, 'SYMA', ('name',), _fixed('')),
    Op(0x03, 'LINK', ('name',), lambda p, ref, indent: '#link {0}\n'.format(p[0])),
    Op(0x04, 'ADDR', ('u8', 'u16'), lambda p, ref, indent: '#{0} 0x{1:04x}\n'.format(ADDR_KINDS[p[0]], p[1])),
    Op(0x10, 'FUNC', ('sym', 'u8'), lambda p, ref, indent: '\n{0}:'.format(ref)),
    Op(0x11, 'ENDF', (), _fixed('')),
    Op(0x12, 'RET', (), _fixed(_lines('ret'))),
    Op(0x20, 'LDC', ('u16',), lambda p, ref, indent: _lines(load_csci(p[0]))),
    Op(0x21, 'LDCD', ('u16',), lambda p, ref, indent: _lines(load_dsdi(p[0]))),
    Op(0x22, 'LDS', ('str',), lambda p, ref, indent: _lines('mov csci, :' + ref)),
    Op(0x23, 'LDSD', ('str',), lambda p, ref, indent: _lines('mov dsdi, :' + ref)),
    Op(0x24, 'LDVB', ('s16',), lambda p, ref, indent: _var_text('stackvar8gt8', 'stackvarget8', p[0])),
    Op(0x25, 'LDVW', ('s16',), lambda p, ref, indent: _var_text('stackvar8gt16', 'stackvarget16', p[0])),
    Op(0x26, 'STVB', ('s16',), lambda p, ref, indent: _var_text('stackvar8st8', 'stackvarset8', p[0])),
    Op(0x27, 'STVW', ('s16',), lambda p, ref, indent: _var_text('stackvar8st16', 'stackvarset16', p[0])),
    Op(0x30, 'PUSH', (), _push),
    Op(0x31, 'POPD', (), _popd),
    Op(0x32, 'SWAP', (), _fixed(_lines('mov ds, cs', 'mov di, ci', 'pop ci', 'pop cs'))),
] + [Op(0x40 + index, binary_op(operator), (), _fixed(text))
     for index, (operator, text) in enumerate(BINARY_OPERATORS)] + [
    Op(0x51, 'DIVC', (), _fixed(_lines('cal :divc', indent=20))),
    Op(0x52, 'MODC', (), _fixed(_lines('cal :modc', indent=20))),
    Op(0x53, 'GEZ', (), _fixed(_lines('mov cs, 0x00', 'mov ci, 0x01', indent=20))),
    Op(0x54, 'NEZ', (), _fixed('')),
    Op(0x55, 'GTZ', (), _fixed('')),
    Op(0x56, 'ORV', (), _fixed(OR_VALUE_TEXT)),
    Op(0x57, 'ANDF', (), _fixed(AND_TEXT)),
    Op(0x60, 'DEREF', (), _fixed(_lines('mov ds, cs', 'mov di, ci', 'cal :peek16'))),
    Op(0x61, 'PEEK', (), _fixed(_lines('cal :peek16'))),
    Op(0x62, 'NOT', (), _fixed(_lines('mov a, cs', 'or  ci', 'mov ci, f', 'and csci, 0x0001'))),
    Op(0x63, 'INV', (), _fixed(_lines('not csci'))),
    Op(0x64, 'TEST', (), _fixed(_lines('mov a, cs', 'or ci'))),
    Op(0x65, 'CMP', (), _fixed(_lines('sub csci, dsdi'))),
    Op(0x66, 'CMPR', (), _fixed(_lines('sub dsdi, csci'))),
    Op(0x67, 'CMPK', ('u16',), lambda p, ref, indent: _lines('sub csci, 0x{0:04x}'.format(p[0]))),
    Op(0x70, 'ENTER', ('u16',), lambda p, ref, indent: _move_text(p[0], False)),
    Op(0x71, 'LEAVE', ('u16',), lambda p, ref, indent: _move_text(p[0], True)),
    Op(0x72, 'CALL', ('sym',), lambda p, ref, indent: _lines('cal :' + ref)),
    Op(0x80, 'LABEL', ('label',), lambda p, ref, indent: '\n{0}:'.format(ref)),
    Op(0x81, 'JZ', ('label',), lambda p, ref, indent: _lines('jrx z, :' + ref)),
    Op(0x82, 'JNZ', ('label',), lambda p, ref, indent: _lines('jrx nz, :' + ref)),
    Op(0x83, 'JC', ('label',), lambda p, ref, indent: _lines('jrx c, :' + ref)),
    Op(0x84, 'JNC', ('label',), lambda p, ref, indent: _lines('jrx nc, :' + ref)),
    Op(0x85, 'JMP', ('label',), lambda p, ref, indent: _lines('xor a', 'jrx z, :' + ref)),
    Op(0x90, 'ASMB', ('items',), lambda p, ref, indent: _lines('.db ' + ', '.join(_asm_item(i) for i in p[0]))),
]

# bc8186 (#301): the ops whose code text differs on the bc8186. ENTER/LEAVE keep the one template: the runtime's
# stackheadrll8 / stackheadroll also set xsxi to the new head (D-3). The recorded ops and payloads are the same
# for both CPUs
BC8186_TEMPLATES = {
    'LDVB': _frame_var(_frame_load_byte, 'stackvarget8'),
    'LDVW': _frame_var(_frame_load_word, 'stackvarget16'),
    'STVB': _frame_var(_frame_store_byte, 'stackvarset8'),
    'STVW': _frame_var(_frame_store_word, 'stackvarset16'),
}

# ADDR kinds, as in .TOK
ADDR_KINDS = ('code', 'heap', 'codelimit')

OPS = {op.name: op for op in _OPS}           # name -> Op
OPS_BY_CODE = {op.code: op for op in _OPS}   # code -> Op

# the jump op to the false label for an emit_condition test
JUMP_OPS = {'z': 'JZ', 'nz': 'JNZ', 'c': 'JC', 'nc': 'JNC', 'always': 'JMP'}


def string_text(label, value):
    '''The data line of a string operand (LDS/LDSD): `label: .db '...', 0x00`; value is a str or its bytes.'''
    if not isinstance(value, str):
        value = bytes(value).decode('latin-1')
    return """
{0}:      .db '{1}', 0x00""".format(label, value)


def render(name, payload = (), ref = None, indent = None, cpu = CPU_BC8183):
    '''The code text of op `name` for the CPU `cpu` (KeyError for an unknown op, ValueError for an unknown CPU).'''
    op = OPS[name]
    if cpu == CPU_BC8183:
        return op.render(payload, ref, indent)
    if cpu != CPU_BC8186:
        raise ValueError('unknown CPU {0!r}'.format(cpu))
    template = BC8186_TEMPLATES.get(name)
    if template is None:
        return op.render(payload, ref, indent)
    return template(tuple(payload), ref, indent)


def is_code_text(text):
    '''True when text holds anything but blank and comment lines (a comment starts with ;).'''
    return any(line.strip() and not line.strip().startswith(';') for line in text.split('\n'))


# ---------------------------------------------------------------------------------------------
# The `.IR` v1 file (#131): header 49 01 ('I', version 1), the ops, END (00). Two-byte payloads are
# big-endian, offsets signed 16-bit (two's complement). Payload encodings by field kind:
#   'u8' 1 byte; 'u16' / 'label' / 'sym' 2 bytes; 's16' 2 bytes signed;
#   'name' len(1) bytes; 'str' len(2) bytes; 'items' count(1) then 00 byte | 01/02/03 sym(2)
# Here (encode/decode) a symbol is its number: the position among the SYM and SYMA ops of the file
# (SYM first, in declaration order; SYMA at its first use, numbered on).
# ---------------------------------------------------------------------------------------------

import argparse
import os
import sys

MAGIC = b'\x49\x01'
MAX_NAME = 255
MAX_STRING = 0xffff
MAX_ITEMS = 255


class IrError(Exception):
    '''A value that does not fit the `.IR` format (encode).'''


class IrFormatError(Exception):
    '''Bytes that are not a valid `.IR` file (decode).'''


def _word(value, signed = False):
    low, high = (-0x8000, 0x7fff) if signed else (0, 0xffff)
    if not isinstance(value, int) or not low <= value <= high:
        raise IrError('value {0!r} does not fit {1}'.format(value, '16 bits signed' if signed else '16 bits'))
    return (value & 0xffff).to_bytes(2, 'big')


def _name(value):
    data = value.encode('latin-1', 'replace') if isinstance(value, str) else bytes(value)
    if len(data) > MAX_NAME:
        raise IrError('name longer than {0} bytes'.format(MAX_NAME))
    return bytes([len(data)]) + data


def _encode_payload(op, payload):
    if len(payload) != len(op.payload):
        raise IrError('{0} takes {1} payload field(s), got {2}'.format(op.name, len(op.payload), len(payload)))
    out = bytearray()
    for kind, value in zip(op.payload, payload):
        if kind == 'u8':
            if not isinstance(value, int) or not 0 <= value <= 255:
                raise IrError('value {0!r} does not fit 8 bits'.format(value))
            out.append(value)
        elif kind in ('u16', 'label', 'sym'):
            out += _word(value)
        elif kind == 's16':
            out += _word(value, True)
        elif kind == 'name':
            out += _name(value)
        elif kind == 'str':
            data = bytes(value)
            if len(data) > MAX_STRING:
                raise IrError('string longer than {0} bytes'.format(MAX_STRING))
            out += _word(len(data)) + data
        elif kind == 'items':
            if len(value) > MAX_ITEMS:
                raise IrError('raw asm with more than {0} items'.format(MAX_ITEMS))
            out.append(len(value))
            for item_kind, item in value:
                if item_kind == 0:
                    if not 0 <= item <= 255:
                        raise IrError('raw asm byte {0!r} does not fit 8 bits'.format(item))
                    out += bytes([0, item])
                elif item_kind in (1, 2, 3):
                    out += bytes([item_kind]) + _word(item)
                else:
                    raise IrError('unknown raw asm item kind {0!r}'.format(item_kind))
        else:
            raise IrError('unknown payload kind {0}'.format(kind))
    return bytes(out)


def encode(ops):
    '''The `.IR` bytes of a list of (op name, payload tuple); symbols are numbers. END is added.'''
    out = bytearray(MAGIC)
    for name, payload in ops:
        if name not in OPS or name == 'END':
            raise IrError('unknown op {0!r}'.format(name))
        op = OPS[name]
        out.append(op.code)
        out += _encode_payload(op, payload)
    out.append(OPS['END'].code)
    return bytes(out)


def decode(data):
    '''The list of (op name, payload tuple) of `.IR` bytes (without END); symbols stay numbers.
    IrFormatError for a bad header, an unknown op, a truncated file or bytes after END.'''
    if len(data) < 2 or data[:2] != MAGIC:
        raise IrFormatError('not an .IR v1 file (bad header)')
    pos = 2
    ops = []

    def take(count):
        nonlocal pos
        if pos + count > len(data):
            raise IrFormatError('truncated file at offset {0}'.format(pos))
        chunk = data[pos:pos + count]
        pos += count
        return chunk

    def word(signed = False):
        return int.from_bytes(take(2), 'big', signed = signed)

    while True:
        if pos >= len(data):
            raise IrFormatError('missing END')
        code = data[pos]
        pos += 1
        if code not in OPS_BY_CODE:
            raise IrFormatError('unknown op 0x{0:02x} at offset {1}'.format(code, pos - 1))
        op = OPS_BY_CODE[code]
        if op.name == 'END':
            if pos != len(data):
                raise IrFormatError('bytes after END at offset {0}'.format(pos))
            return ops
        payload = []
        for kind in op.payload:
            if kind == 'u8':
                payload.append(take(1)[0])
            elif kind in ('u16', 'label', 'sym'):
                payload.append(word())
            elif kind == 's16':
                payload.append(word(True))
            elif kind == 'name':
                payload.append(take(take(1)[0]).decode('latin-1'))
            elif kind == 'str':
                payload.append(take(word()))
            else:  # items
                items = []
                for _ in range(take(1)[0]):
                    item_kind = take(1)[0]
                    if item_kind == 0:
                        items.append((0, take(1)[0]))
                    elif item_kind in (1, 2, 3):
                        items.append((item_kind, word()))
                    else:
                        raise IrFormatError('unknown raw asm item kind {0} at offset {1}'.format(item_kind, pos - 1))
                payload.append(tuple(items))
        ops.append((op.name, tuple(payload)))


def ops_from_context(context):
    '''The `.IR` op list of an object-mode compile (Context after emit): SYM per declared function in declaration
    order, LINK and ADDR (context.ir_directives, source order), then every function's ops FUNC..ENDF in emission
    order; a SYMA precedes the first raw asm that uses a label. Symbols are numbers (see encode).'''
    if context.text_asm:
        raise IrError('asm "{0}" has no .IR form'.format(context.text_asm[0]))
    numbers = {name: index for index, name in enumerate(context.function_dict)}
    ops = list(context.ir_directives) + [('SYM', (name,)) for name in context.function_dict]
    labels = {}
    next_number = len(numbers)

    def sym(name):
        if name not in numbers:
            raise IrError('call of undeclared function {0}'.format(name))
        return numbers[name]

    for function in context.ir_functions:
        for name, payload in function['ops']:
            if name in ('FUNC', 'CALL'):
                payload = (sym(payload[0]),) + tuple(payload[1:])
            elif name == 'ASMB':
                items = []
                for kind, value in payload[0]:
                    if kind != 0:
                        if value not in labels:
                            labels[value] = next_number
                            next_number += 1
                            ops.append(('SYMA', (value,)))
                        value = labels[value]
                    items.append((kind, value))
                payload = (tuple(items),)
            ops.append((name, payload))
    return ops


def encode_context(context):
    '''The `.IR` bytes of an object-mode compile (IrError when it has no .IR form).'''
    return encode(ops_from_context(context))


def dump(data):
    '''One line per op with its payload (decode errors raise IrFormatError); symbols show their names.'''
    ops = decode(data)
    names = []
    for name, payload in ops:
        if name in ('SYM', 'SYMA'):
            names.append(payload[0])

    def symbol(number):
        return '#{0} {1}'.format(number, names[number]) if number < len(names) else '#{0}'.format(number)

    lines = []
    for name, payload in ops:
        fields = []
        for kind, value in zip(OPS[name].payload, payload):
            if kind == 'name':
                fields.append(value)
            elif kind == 'sym':
                fields.append(symbol(value))
            elif kind == 'label':
                fields.append('L{0}'.format(value))
            elif kind == 'u8' and name == 'FUNC':
                fields.append('global' if value & 1 else 'local')
            elif kind == 'u8' and name == 'ADDR':
                fields.append(ADDR_KINDS[value] if value < len(ADDR_KINDS) else str(value))
            elif kind == 'u16':
                fields.append('0x{0:04x}'.format(value))
            elif kind == 's16':
                fields.append(str(value))
            elif kind == 'str':
                fields.append('{0} {1!r}'.format(len(value), value.decode('latin-1')))
            else:
                fields.append('[' + ', '.join(
                    '0x{0:02x}'.format(v) if k == 0 else (':' if k == 1 else 'hi(:' if k == 2 else 'lo(:')
                    + (names[v] if v < len(names) else '#{0}'.format(v)) + ('' if k == 1 else ')')
                    for k, v in value) + ']')
        lines.append((name + ' ' + ' '.join(fields)).rstrip())
    return '\n'.join(lines) + '\n'


def expand(data, source = None):
    '''The object-mode `.basm` text of `.IR` bytes (#131, AC1): assembled with `bc81asmc --obj` under the
    module name of the source stem, it gives the same `.o` as `bc --obj`. Mirrors `Context.object_basm`:
    declarations (`object_declarations`), then one `.sect F_name` per FUNC with the op templates of this
    module for the bc8186 (`TARGET_CPU`, the CPU of `bc --obj`, #301), the `main` entry stub + cells at the
    head of F_main's section and the function's strings after its code. Labels are spelled `__irL<n>` (jumps) and `__irS<n>` (strings); they are local, so the spelling
    does not reach the object. IrFormatError for bytes that are not a valid file or ops out of place.'''
    import bc_ast  # lazy: bc_ast imports this module
    ops = decode(data)
    symbols = []          # symbol number -> label (SYM: F_name, SYMA: the raw asm label)
    names = []            # symbol number -> B name (SYM) or None (SYMA)
    addr_directives = []
    link_names = []
    defined_functions = set()
    sections = []
    globals_ = []
    function = None       # (name, label, global, code parts, data parts) of the open FUNC
    strings = 0

    def symbol(number):
        if number >= len(symbols):
            raise IrFormatError('symbol #{0} is not declared'.format(number))
        return symbols[number]

    def function_name(number):
        symbol(number)
        if names[number] is None:
            raise IrFormatError('symbol #{0} is not a function'.format(number))
        return names[number]

    for index, (name, payload) in enumerate(ops):
        if name == 'SYM':
            symbols.append('F_' + payload[0])
            names.append(payload[0])
        elif name == 'SYMA':
            symbols.append(payload[0])
            names.append(None)
        elif name == 'LINK':
            link_names.append(payload[0])
        elif name == 'ADDR':
            if payload[0] >= len(ADDR_KINDS):
                raise IrFormatError('unknown ADDR kind {0}'.format(payload[0]))
            addr_directives.append((ADDR_KINDS[payload[0]], payload[1]))
        elif name == 'FUNC':
            if function is not None:
                raise IrFormatError('FUNC inside a function')
            fname = function_name(payload[0])
            if fname in defined_functions:
                raise IrFormatError('function {0} defined twice'.format(fname))
            defined_functions.add(fname)
            label = symbol(payload[0])
            function = (fname, label, payload[1] & 1, [render('FUNC', payload, label, cpu=TARGET_CPU)], [])
        elif function is None:
            raise IrFormatError('{0} outside a function'.format(name))
        elif name == 'ENDF':
            fname, label, global_, code, strings_text = function
            head = ''
            if fname == 'main':
                head = bc_ast.object_entry_text(label, TARGET_CPU)
                globals_ += [label, bc_ast.STACKHEAD, bc_ast.HEAPHEAD]
            elif global_:
                globals_.append(label)
            sections.append(bc_ast.object_section(label, head, ''.join(code).lstrip('\n'), ''.join(strings_text)))
            function = None
        else:
            ref = None
            if name in ('LDS', 'LDSD'):
                ref = '__irS{0}'.format(strings)
                strings += 1
                function[4].append(string_text(ref, payload[0]))
            elif name == 'CALL':
                ref = 'F_' + function_name(payload[0])
            elif OPS[name].payload == ('label',):
                ref = '__irL{0}'.format(payload[0])
            elif name == 'ASMB':
                payload = (tuple((kind, value if kind == 0 else symbol(value)) for kind, value in payload[0]),)
            store = constant_store(ops[index - 1], name, payload, TARGET_CPU)
            if store is not None:
                function[3][-1] = store  # replace the preceding LDC
            else:
                function[3].append(render(name, payload, ref, cpu=TARGET_CPU))
    if function is not None:
        raise IrFormatError('function {0} has no ENDF'.format(function[0]))
    text = ''.join(sections)
    externs = ['F_' + fname for fname in names if fname is not None and fname not in defined_functions]
    header = '; expanded by bc_ir from {0} - do not edit\n'.format(source) if source else ''
    return header + bc_ast.object_declarations(text, addr_directives, link_names, globals_, externs) + text


def expand_output(path):
    '''The file `--expand` writes for FILE.ir: FILE.ir.basm beside it.'''
    return str(path) + '.basm'


def main(argv = None):
    parser = argparse.ArgumentParser(description='.IR (#131) tools')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--dump', metavar='FILE.ir', help='print one op per line with its payload')
    group.add_argument('--expand', metavar='FILE.ir',
                       help='write the object-mode .basm of the IR to FILE.ir.basm (assemble a copy named NAME.basm '
                            'with bc81asmc --obj: the module is named after the file stem)')
    args = parser.parse_args(argv)
    path = args.dump or args.expand
    try:
        with open(path, 'rb') as handle:
            data = handle.read()
        if args.dump:
            sys.stdout.write(dump(data))
        else:
            out = expand_output(path)
            text = expand(data, os.path.basename(path))
            with open(out, 'w', encoding='utf-8', newline='\n') as handle:
                handle.write(text)
            sys.stdout.write('bc_ir: {0} -> {1}\n'.format(path, out))
    except (OSError, IrFormatError) as ex:
        sys.stderr.write('bc_ir: {0}: {1}\n'.format(path, ex))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
