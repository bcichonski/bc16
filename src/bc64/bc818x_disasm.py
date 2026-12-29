"""Decode the instruction at the CPU window's PC without touching the CPU."""
from typing import NamedTuple

import bc818x_isa as isa


class Instruction(NamedTuple):
    length: int
    bytes: bytes
    text: str
    decoded: bool


_MAX_LENGTH = max(form.length for form in isa.FORMS)


def _fields(form, data):
    """Collect repeated layout letters into big-endian values, e.g. 'ii' is a byte."""
    fields = {}
    for index, key in enumerate(form.nibbles):
        if key in isa.LAYOUT_FIELDS:
            byte = data[index // 2]
            nibble = byte & 0xf if index % 2 else byte >> 4
            if key == 'T':
                nibble &= ~isa.LAYOUT_FIXED_BITS[key][0]
                key = 't'
            elif key == 'u':
                key = 'r'
            fields[key] = fields.get(key, 0) << 4 | nibble
    return fields


def _names(form, fields, cpu):
    """Resolve the register and pair fields, rejecting invalid combinations."""
    registers = {number: name for name, number in isa.registers_of(cpu).items()}
    pairs = isa.pairs_of(cpu)
    high = {hi: name for name, (hi, lo) in pairs.items()}
    names = {}
    for key, number in fields.items():
        if key in 'rs':
            names[key] = registers.get(number)
        elif key in 'pq':
            if form.key == 'jrx.pair':
                # Either half selects the pair. Keep the actual register spelling.
                if not any(number in pair for pair in pairs.values()):
                    return None
                names[key] = registers.get(number)
            else:
                names[key] = high.get(number)
    if None in names.values():
        return None
    if 'w' in fields and fields['w'] != pairs[names['p']][1]:
        return None
    if form.operands == ('pair', 'pair'):
        if isa.ALU16_IMPLIED_PAIR.get(fields['p']) != fields['q']:
            return None
    if isa.FRAME_BASE_PAIR_NAME in form.operands:
        if names['p'] not in isa.FRAME_XSXI_PAIR_NAMES:
            return None
    if any('[' in operand for operand in form.operands):
        for key, name in names.items():
            allowed = isa.FRAME_REGISTER_NAMES if key in 'rs' else isa.FRAME_PAIR_NAMES
            if name not in allowed:
                return None
    return names


def _signed(value, sign):
    magnitude = value & (sign - 1)
    return -magnitude if value & sign else magnitude


def _target(form, fields, address):
    if form.mnemonic == 'jmp':
        return f"cs:0x{fields['l']:02x}"
    if form.mnemonic == 'jmr':
        target = address + _signed(fields['d'], isa.FRAME_OFFSET_SHORT_SIGN)
    else:
        target = fields['h'] << 8 | fields['l']
        if form.mnemonic != 'cal':
            # Both clr and jrx measure from the last byte of the instruction.
            target = address + form.length - 1 + _signed(target, isa.FRAME_OFFSET_LONG_SIGN)
    return f'0x{target & 0xffff:04x}'


def _frame_offset(fields, names):
    if 's' in names or 'q' in names:
        return '+' + (names['s'] if 's' in names else names['q'])
    if 'o' in fields:
        offset = _signed(fields['o'], isa.FRAME_OFFSET_SHORT_SIGN)
        width = 2
    else:
        offset = _signed(fields['m'] << 8 | fields['n'], isa.FRAME_OFFSET_LONG_SIGN)
        width = 4
    sign = '-' if offset < 0 else '+'
    return f'{sign}0x{abs(offset):0{width}x}'


def _text(form, fields, names, address):
    operands = []
    # A standalone register or pair uses r or p first. Frame offsets use
    # s or q separately, even when the memory operand comes first.
    registers = iter(('r', 's'))
    pairs = iter(('p', 'q'))
    for operand in form.operands:
        prefix = '#' if operand.startswith('#') else ''
        kind = operand.removeprefix('#')
        if kind == 'reg':
            value = names[next(registers)]
        elif kind == 'pair':
            value = names[next(pairs)]
        elif kind == 'cond':
            value = isa.CONDITION_NAMES_BY_CODE[fields['t']]
        elif kind == 'label':
            value = _target(form, fields, address)
        elif kind == 'imm4':
            value = f"0x{fields['x']:x}"
        elif kind == 'imm8':
            value = f"0x{fields['i']:02x}"
        elif kind == 'imm16':
            value = f"0x{fields['h']:02x}{fields['l']:02x}"
        elif kind.startswith('['):
            value = f'[{isa.FRAME_BASE_PAIR_NAME}{_frame_offset(fields, names)}]'
        else:
            value = kind  # literal accumulator, frame base or block count pair
        operands.append(prefix + value)
    return form.mnemonic + (' ' + ', '.join(operands) if operands else '')


def decode(memory, address, cpu):
    """Read one instruction from memory at address, wrapping at the 64 KiB boundary."""
    end = address + _MAX_LENGTH
    data = bytes(memory[address:end])
    if end > 0x10000:
        data += bytes(memory[:end - 0x10000])
    features = isa.cpu_features(cpu)
    candidates = (form for form in isa.FORMS
                  if form.cpu in features and form.opcode == data[0] >> 4)
    form = isa.form_for_bytes(data, candidates)
    if form is not None:
        fields = _fields(form, data)
        names = _names(form, fields, cpu)
        if names is not None:
            return Instruction(form.length, data[:form.length], _text(form, fields, names, address), True)
    return Instruction(1, data[:1], f'.db 0x{data[0]:02x}', False)
