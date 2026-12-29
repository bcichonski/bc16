import unittest

import bc818x_isa as isa
from bc64.bc818x_disasm import decode, Instruction


class DisasmTests(unittest.TestCase):
    def check_instruction(self, encoded, text, cpu=isa.CPU_BC8186, address=0):
        data = bytes.fromhex(encoded)
        memory = bytearray(0x10000)
        for offset, byte in enumerate(data):
            memory[(address + offset) & 0xffff] = byte
        self.assertEqual(decode(memory, address, cpu), Instruction(len(data), data, text, True))

    def check_unknown(self, encoded, cpu=isa.CPU_BC8186):
        data = bytes.fromhex(encoded)
        self.assertEqual(decode(data + bytes(6), 0, cpu),
                         Instruction(1, data[:1], f'.db 0x{data[0]:02x}', False))

    def test_unknown_and_noncanonical_encodings(self):
        for encoded in ('03', 'ff', 'e7', 'e8 61', '5f d0', '21 41', '10 55', '31 40', 'e2 8f'):
            with self.subTest(encoded):
                self.check_unknown(encoded)

    def test_feature_and_register_checks(self):
        for encoded, text in [('12 55', 'mov ei, 0x55'), ('31 60', 'mov a, #esei'),
                              ('e3 10 05', 'mov a, #[xsxi+0x05]'), ('e8 60', 'cpl esei')]:
            with self.subTest(encoded):
                self.check_unknown(encoded, isa.CPU_BC8183)
                self.check_instruction(encoded, text)

    def test_cpu_only_operands_and_short_aliases(self):
        self.check_instruction('60 01', 'jmp z, af')
        self.check_instruction('78 20', 'jmr z, ei')
        for form in isa.FORMS:
            if not form.emitted:
                with self.subTest(form.key):
                    self.check_instruction(form.layout.replace('r', f'{isa.REG_A:X}'), form.mnemonic + ' a')

    def test_wrapped_fetch_and_targets(self):
        self.check_instruction('e5 11 81 23 ab cd', 'mov #[xsxi-0x0123], 0xabcd', address=0xffff)
        self.check_instruction('70 82', 'jmr z, 0xfffe')
        self.check_instruction('e1 00 00 05', 'jrx z, 0x0007', address=0xffff)
        self.check_instruction('a9 80 04', 'clr 0xfffe')
        self.check_instruction('a8 ff ab', 'cal 0xffab', address=0xffff)

    def test_short_jump_uses_cs(self):
        self.check_instruction('6f 0a', 'jmp no, cs:0x0a', address=0x4567)

    def test_frame_signed_offsets_preserve_width_and_normalize_negative_zero(self):
        self.check_instruction('e3 10 85', 'mov a, #[xsxi-0x05]')
        self.check_instruction('e3 11 80 05', 'mov a, #[xsxi-0x0005]')
        self.check_instruction('e3 10 80', 'mov a, #[xsxi+0x00]')
        self.check_instruction('e3 11 80 00', 'mov a, #[xsxi+0x0000]')

    def test_frame_operand_restrictions(self):
        for encoded in ('e3 b0 05', 'e3 d4 05', 'e4 70 05', 'e3 12 b0', 'e5 03 d0 55',
                        'e6 07', 'e6 12'):
            with self.subTest(encoded):
                self.check_unknown(encoded)

    def test_jrx_preserves_the_encoded_register(self):
        for encoded, register in [('e2 88', 'cs'), ('e2 84', 'ci'), ('e2 86', 'es'), ('e2 82', 'ei')]:
            self.check_instruction(encoded, 'jrx z, ' + register)

    def test_clr_requires_both_halves_of_one_pair(self):
        self.check_instruction('a1 84', 'clr csci')
        self.check_unknown('a1 85')

    def test_register_alu_requires_the_implied_pair(self):
        self.check_instruction('5f a8 89', 'add csci, dsdi')
        self.check_instruction('5f a8 18', 'add af, csci')
        for encoded in ('5f a8 88', '5f a8 d8', '5f a8 68', '5f a8 78'):
            with self.subTest(encoded):
                self.check_unknown(encoded)
