"""Cross-check the CPU window against the assembler and a single CPU step."""
from itertools import product
import unittest

from .bc81asmc_opcode_agreement_tests import (
    assemble, execute, BWD_TEMPLATE, FWD_TEMPLATE, LOGIC_TESTS,
)
import bc818x_isa as isa
from bc64.bc818x_disasm import decode


def frame_operands(kind):
    offsets = {
        'imm8': ('+0x00', '-0x05', '+0x7f', '-0x7f'),
        'imm16': ('+0x0000', '-0x0005', '+0x1234', '+0x7fff', '-0x7fff'),
        'reg': tuple('+' + name for name in isa.FRAME_REGISTER_NAMES),
        'pair': tuple('+' + name for name in isa.FRAME_PAIR_NAMES),
    }
    base, suffix = kind.split('+')
    return [base + offset + ']' for offset in offsets[suffix[:-1]]]


def operand_choices(form, kind, cpu):
    """All register, pair, condition and port choices, with width and boundary cases for literals."""
    registers = isa.registers_of(cpu)
    pairs = isa.pairs_of(cpu)
    if '[' in kind:
        return frame_operands(kind)
    if kind == 'cond':
        return isa.CONDITION_NAMES
    if kind == '#imm4':
        return [f'#0x{port:x}' for port in range(16)]
    if kind == 'imm8':
        return ('0x00', '0x05', '0xab', '0xff')
    if kind == 'imm16':
        return ('0x0000', '0x0005', '0xabcd', '0xffff')
    if kind in ('reg', '#reg'):
        if form.key.startswith('mov.frame_'):
            registers = isa.FRAME_REGISTER_NAMES
        elif form.mnemonic in ('in', 'out', 'jmr'):
            registers = isa.REGISTERS
        if form.key == 'out.imm8':
            registers = [name for name, number in registers.items() if number <= isa.OUT_PORT_MASK]
        return [('#' if kind == '#reg' else '') + name for name in registers]
    if kind in ('pair', '#pair'):
        if form.key.startswith('mov.frame_'):
            return isa.FRAME_PAIR_NAMES
        if form.key.startswith('mov.xsxi_'):
            return isa.FRAME_XSXI_PAIR_NAMES
        if form.key == 'clr.pair':
            return isa.MEMORY_PAIR_NAMES
        if form.key == 'jrx.pair':
            halves = {number for name, pair in pairs.items() if name != 'af' for number in pair}
            return ([name for name, number in registers.items() if number in halves]
                    + [name for name in pairs if name in isa.BC8186_PAIRS])
        if form.mnemonic in isa.ALU16_OPS:
            return [name for name in pairs if name in isa.ALU16_PAIR_NAMES or name in isa.BC8186_PAIRS]
        return [('#' if kind == '#pair' else '') + name for name in pairs if name != 'af']
    return (kind,)  # literal operand


def sources(form, cpu):
    if form.operands == ('pair', 'pair'):
        combinations = isa.ALU16_IMPLIED_PAIR_NAME.items()
    else:
        combinations = product(*(operand_choices(form, kind, cpu) for kind in form.operands))
    for operands in combinations:
        yield (form.mnemonic + ' ' + ', '.join(operands)).rstrip()


class DisasmAgreementTests(unittest.TestCase):
    def test_emitted_forms_round_trip(self):
        for cpu in isa.CPU_NAMES:
            for form in isa.FORMS:
                if not form.emitted or 'label' in form.operands or form.cpu not in isa.cpu_features(cpu):
                    continue
                lines = list(sources(form, cpu))
                with self.subTest(cpu=cpu, form=form.key):
                    self.assertTrue(lines)
                    ast, code, _ = assemble(lines, cpu)
                    decoded = []
                    for line, node in zip(lines, ast, strict=True):
                        instruction = decode(code, node.addr, cpu)
                        self.assertTrue(instruction.decoded, line)
                        self.assertEqual(instruction.length, form.length, line)
                        self.assertEqual(instruction.bytes, code[node.addr:node.addr + form.length], line)
                        self.assertEqual(isa.form_for_bytes(instruction.bytes), form, line)
                        decoded.append(instruction.text)
                    self.assertEqual(assemble(decoded, cpu)[1], code)

    def test_label_targets_match_taken_cpu_step(self):
        for form in isa.FORMS:
            if 'label' not in form.operands or form.key == 'jmp.label':
                continue
            for condition in (isa.CONDITION_NAMES if 'cond' in form.operands else ('',)):
                flags = {}
                if condition:
                    flag, bit = LOGIC_TESTS[condition]
                    flags[flag] = bit
                prefix = form.mnemonic + ' ' + (condition + ', ' if condition else '')
                for template in (FWD_TEMPLATE, BWD_TEMPLATE):
                    lines, index = template(prefix + ':tgt')
                    with self.subTest(form=form.key, condition=condition, index=index):
                        ast, code, labels = assemble(lines, form.cpu)
                        start = ast[index].addr
                        instruction = decode(code, start, form.cpu)
                        self.assertTrue(instruction.decoded)
                        self.assertEqual(instruction.length, form.length)
                        cpu, _, _ = execute(code, start, labels, form.length, {}, flags, {}, {}, form.cpu)
                        self.assertEqual(cpu.pc.get(), labels['tgt'])
                        self.assertEqual(instruction.text, prefix + f'0x{cpu.pc.get():04x}')
