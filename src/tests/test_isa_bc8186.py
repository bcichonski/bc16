"""Unit tests of the bc8186 additions to src/bc818x_isa.py (#215 T1): registers, pairs, frame forms.

The expected numbers and the reference bytes are written out here on purpose (D-6), so a changed value in the
module fails a test.
"""
import unittest

import bc818x_isa as isa

BC8183_FORMS = tuple(form for form in isa.FORMS if form.cpu == isa.CPU_BC8183)
BC8186_FORMS = tuple(form for form in isa.FORMS if form.cpu == isa.CPU_BC8186)


class Bc8186RegisterTests(unittest.TestCase):
    def test_new_register_numbers(self):
        self.assertEqual((isa.REG_EI, isa.REG_XI, isa.REG_ES, isa.REG_XS), (0x2, 0x3, 0x6, 0x7))
        self.assertEqual(isa.BC8186_REGISTERS, {'es': 0x6, 'ei': 0x2, 'xs': 0x7, 'xi': 0x3})

    def test_new_pairs_are_segment_and_index(self):
        self.assertEqual(isa.BC8186_PAIRS, {'esei': (0x6, 0x2), 'xsxi': (0x7, 0x3)})

    def test_new_numbers_are_free_on_the_bc8183(self):
        self.assertFalse(set(isa.BC8186_REGISTERS.values()) & set(isa.REGISTERS.values()))
        self.assertFalse(set(isa.BC8186_REGISTERS) & set(isa.REGISTERS))
        self.assertFalse(set(isa.BC8186_PAIRS) & set(isa.PAIRS))

    def test_number_zero_and_the_third_couple_stay_free(self):
        used = set(isa.registers_of(isa.CPU_BC8186).values())
        for number in (0x0, 0xA, 0xE):
            self.assertNotIn(number, used)

    def test_bc8183_has_exactly_its_own_registers_and_pairs(self):
        self.assertEqual(isa.registers_of(isa.CPU_BC8183), isa.REGISTERS)
        self.assertEqual(isa.pairs_of(isa.CPU_BC8183), isa.PAIRS)

    def test_bc8186_registers_and_pairs_are_a_superset(self):
        registers = isa.registers_of(isa.CPU_BC8186)
        pairs = isa.pairs_of(isa.CPU_BC8186)
        self.assertEqual(registers, {**isa.REGISTERS, **isa.BC8186_REGISTERS})
        self.assertEqual(pairs, {**isa.PAIRS, **isa.BC8186_PAIRS})
        self.assertLessEqual(isa.REGISTERS.items(), registers.items())
        self.assertLessEqual(isa.PAIRS.items(), pairs.items())

    def test_unknown_cpu_is_an_error(self):
        with self.assertRaises(ValueError):
            isa.registers_of('bc9000')
        with self.assertRaises(ValueError):
            isa.pairs_of('bc9000')

    def test_new_pair_names_are_two_register_names(self):
        names = {number: name for name, number in isa.registers_of(isa.CPU_BC8186).items()}
        for name, (high, low) in isa.BC8186_PAIRS.items():
            self.assertEqual(name, names[high] + names[low])


class FrameConstantTests(unittest.TestCase):
    def test_frame_sub_opcodes(self):
        self.assertEqual((isa.EXT_FRAME_MOV, isa.EXT_FRAME_ADDR, isa.EXT_FRAME_CONST, isa.EXT_FRAME_XSXI),
                         (0x3, 0x4, 0x5, 0x6))
        self.assertEqual(isa.EXT_FRAME_SUBOPS, (0x3, 0x4, 0x5, 0x6))
        self.assertFalse(set(isa.EXT_FRAME_SUBOPS) & set(isa.EXT_SUBOPS))

    def test_mode_bits(self):
        self.assertEqual((isa.FRAME_STORE, isa.FRAME_WORD, isa.FRAME_CONST_WORD), (0x8, 0x4, 0x1))
        self.assertEqual((isa.FRAME_XSXI_SET, isa.FRAME_XSXI_GET), (0x0, 0x1))

    def test_offset_kinds(self):
        self.assertEqual(isa.FRAME_OFFSET_KINDS, {'short': 0, 'long': 1, 'reg': 2, 'pair': 3})
        self.assertEqual((isa.FRAME_OFFSET_SHORT, isa.FRAME_OFFSET_LONG, isa.FRAME_OFFSET_REG,
                          isa.FRAME_OFFSET_PAIR), (0, 1, 2, 3))
        self.assertEqual(isa.FRAME_OFFSET_KIND_MASK, 0x3)

    def test_accepted_registers_and_pairs(self):
        self.assertEqual(isa.FRAME_BASE_PAIR_NAME, 'xsxi')
        self.assertEqual(isa.FRAME_REGISTER_NAMES, ('a', 'ci', 'cs', 'di', 'ds', 'ei', 'es'))
        self.assertEqual(isa.FRAME_PAIR_NAMES, ('csci', 'dsdi', 'esei'))
        self.assertEqual(isa.FRAME_XSXI_PAIR_NAMES, ('csci', 'dsdi', 'esei', 'sssi'))
        registers = isa.registers_of(isa.CPU_BC8186)
        pairs = isa.pairs_of(isa.CPU_BC8186)
        for name in isa.FRAME_REGISTER_NAMES:
            self.assertIn(name, registers)
        for name in isa.FRAME_XSXI_PAIR_NAMES + (isa.FRAME_BASE_PAIR_NAME,):
            self.assertIn(name, pairs)


class FrameFormTableTests(unittest.TestCase):
    def test_bc8183_forms_come_first_and_keep_their_index(self):
        self.assertEqual(isa.FORMS[:len(BC8183_FORMS)], BC8183_FORMS)
        self.assertEqual(isa.FORMS[0].key, 'nop')
        self.assertEqual(isa.FORMS.index(isa.FORMS_BY_KEY['out.imm8']), 66)
        self.assertEqual(isa.FORMS.index(isa.FORMS_BY_KEY['jrx.label']), 55)

    def test_every_frame_form_is_bc8186_emitted_and_on_ext(self):
        frame_forms = [form for form in BC8186_FORMS if int(form.nibbles[1], 16) not in isa.EXT_BLOCK_SUBOPS]
        self.assertTrue(frame_forms)
        for form in frame_forms:
            with self.subTest(form=form.key):
                self.assertTrue(form.emitted)
                self.assertEqual(form.mnemonic, 'mov')
                self.assertEqual(form.opcode, isa.OP_EXT)
                self.assertIn(int(form.nibbles[1], 16), isa.EXT_FRAME_SUBOPS)

    def test_every_form_on_a_frame_sub_opcode_is_bc8186(self):
        for form in isa.FORMS:
            if form.opcode == isa.OP_EXT and int(form.nibbles[1], 16) in isa.EXT_FRAME_SUBOPS:
                self.assertEqual(form.cpu, isa.CPU_BC8186, form.key)

    def test_pinned_layouts_and_lengths(self):
        expected = {
            'mov.frame_load8.short': ('E3 r0 oo', 3),
            'mov.frame_load8.long': ('E3 r1 mm nn', 4),
            'mov.frame_load8.reg': ('E3 r2 s0', 3),
            'mov.frame_load8.pair': ('E3 r3 q0', 3),
            'mov.frame_load16.short': ('E3 p4 oo', 3),
            'mov.frame_load16.long': ('E3 p5 mm nn', 4),
            'mov.frame_store8.short': ('E3 r8 oo', 3),
            'mov.frame_store16.pair': ('E3 pF q0', 3),
            'mov.frame_addr.short': ('E4 p0 oo', 3),
            'mov.frame_addr.long': ('E4 p1 mm nn', 4),
            'mov.frame_addr.pair': ('E4 p3 q0', 3),
            'mov.frame_const8.short': ('E5 00 oo ii', 4),
            'mov.frame_const8.long': ('E5 01 mm nn ii', 5),
            'mov.frame_const16.short': ('E5 10 oo hh ll', 5),
            'mov.frame_const16.long': ('E5 11 mm nn hh ll', 6),
            'mov.frame_const16.pair': ('E5 13 q0 hh ll', 5),
            'mov.xsxi_set': ('E6 0p', 2),
            'mov.xsxi_get': ('E6 1p', 2),
        }
        for key, (layout, length) in expected.items():
            with self.subTest(form=key):
                form = isa.FORMS_BY_KEY[key]
                self.assertEqual(form.layout, layout)
                self.assertEqual(form.length, length)
                self.assertEqual(form.cpu, isa.CPU_BC8186)

    def test_pinned_syntax_and_operands(self):
        expected = {
            'mov.frame_load16.short': ('mov pair, #[xsxi+0xHH]', ('pair', '#[xsxi+imm8]')),
            'mov.frame_store8.reg': ('mov #[xsxi+r2], r', ('#[xsxi+reg]', 'reg')),
            'mov.frame_addr.long': ('mov pair, [xsxi+0xHHHH]', ('pair', '[xsxi+imm16]')),
            'mov.frame_const16.pair': ('mov #[xsxi+pair2], 0xHHHH', ('#[xsxi+pair]', 'imm16')),
            'mov.xsxi_set': ('mov xsxi, pair', ('xsxi', 'pair')),
            'mov.xsxi_get': ('mov pair, xsxi', ('pair', 'xsxi')),
        }
        for key, (syntax, operands) in expected.items():
            with self.subTest(form=key):
                self.assertEqual(isa.FORMS_BY_KEY[key].syntax, syntax)
                self.assertEqual(isa.FORMS_BY_KEY[key].operands, operands)

    def test_every_frame_form_has_its_m_or_k_nibble_from_the_constants(self):
        for form in BC8186_FORMS:
            sub = int(form.nibbles[1], 16)
            with self.subTest(form=form.key):
                if sub == isa.EXT_FRAME_MOV:
                    m = int(form.nibbles[3], 16)
                    self.assertEqual(bool(m & isa.FRAME_STORE), '_store' in form.key)
                    self.assertEqual(bool(m & isa.FRAME_WORD), '16.' in form.key)
                    kind = m & isa.FRAME_OFFSET_KIND_MASK
                elif sub == isa.EXT_FRAME_ADDR:
                    kind = int(form.nibbles[3], 16)
                elif sub == isa.EXT_FRAME_CONST:
                    self.assertEqual(int(form.nibbles[2], 16) == isa.FRAME_CONST_WORD, '16.' in form.key)
                    kind = int(form.nibbles[3], 16)
                else:
                    continue
                self.assertEqual(isa.FRAME_OFFSET_KINDS[form.key.rsplit('.', 1)[1]], kind)

    def test_frame_layout_letters_are_known_fields(self):
        for letter in 'omn':
            self.assertIn(letter, isa.LAYOUT_FIELDS)
        for form in BC8186_FORMS:
            for char in form.nibbles:
                self.assertIn(char, isa.LAYOUT_FIELDS + '0123456789ABCDEF', form.key)

    def test_no_two_emitted_forms_share_their_fixed_nibbles(self):
        seen = {}
        for form in isa.FORMS:
            if form.emitted:
                self.assertNotIn(form.fixed, seen, (form.key, seen.get(form.fixed)))
                seen[form.fixed] = form.key

    def test_frame_forms_are_unavailable_only_on_the_bc8183(self):
        self.assertEqual(isa.forms_unavailable_on(isa.CPU_BC8183), BC8186_FORMS)
        self.assertEqual(isa.forms_unavailable_on(isa.CPU_BC8186), ())


class FrameFormForBytesTests(unittest.TestCase):
    # The reference bytes of the Encoding sketch (docs/analysis/01-machine.md), written out here (D-6).
    REFERENCE = (
        ('mov csci, #[xsxi-0x02]', [0xE3, 0x84, 0x82], 'mov.frame_load16.short'),
        ('mov #[xsxi+0x05], a', [0xE3, 0x18, 0x05], 'mov.frame_store8.short'),
        ('mov a, #[xsxi+ci]', [0xE3, 0x12, 0x40], 'mov.frame_load8.reg'),
        ('mov #[xsxi+dsdi], esei', [0xE3, 0x6F, 0x90], 'mov.frame_store16.pair'),
        ('mov dsdi, [xsxi-0x04]', [0xE4, 0x90, 0x84], 'mov.frame_addr.short'),
        ('mov #[xsxi+dsdi], 0xffdd', [0xE5, 0x13, 0x90, 0xFF, 0xDD], 'mov.frame_const16.pair'),
        ('mov xsxi, csci', [0xE6, 0x08], 'mov.xsxi_set'),
    )

    def test_reference_bytes_decode_to_their_form(self):
        for text, data, key in self.REFERENCE:
            with self.subTest(line=text):
                self.assertEqual(isa.form_for_bytes(bytes(data)).key, key)

    def test_more_frame_encodings(self):
        cases = (
            ([0xE3, 0x85, 0x01, 0x40], 'mov.frame_load16.long'),
            ([0xE3, 0x1B, 0x80], 'mov.frame_store8.pair'),
            ([0xE4, 0x92, 0x40], 'mov.frame_addr.reg'),
            ([0xE5, 0x00, 0x82, 0x05], 'mov.frame_const8.short'),
            ([0xE5, 0x11, 0x81, 0x40, 0x12, 0x34], 'mov.frame_const16.long'),
            ([0xE6, 0x19], 'mov.xsxi_get'),
        )
        for data, key in cases:
            with self.subTest(form=key):
                self.assertEqual(isa.form_for_bytes(bytes(data)).key, key)

    def test_every_frame_form_decodes_from_its_fixed_nibbles(self):
        for form in BC8186_FORMS:
            nibbles = [0] * (2 * form.length)
            for index, mask, value in form.fixed:
                nibbles[index] = value
            data = bytes(nibbles[i] << 4 | nibbles[i + 1] for i in range(0, len(nibbles), 2))
            with self.subTest(form=form.key):
                self.assertEqual(isa.form_for_bytes(data), form)

    def test_unused_ext_sub_opcodes_match_no_form(self):
        for sub in (0x0, 0x7, 0x8, 0xB, 0xF):
            with self.subTest(sub=sub):
                self.assertIsNone(isa.form_for_bytes(bytes([0xE0 | sub, 0x00, 0x00, 0x00, 0x00, 0x00])))

    def test_a_bc8183_only_table_matches_no_frame_bytes(self):
        self.assertIsNone(isa.form_for_bytes(bytes([0xE3, 0x84, 0x82]), BC8183_FORMS))


if __name__ == '__main__':
    unittest.main()
