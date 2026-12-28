"""Unit tests of the ISA feature tags and form helpers (#299)."""
import dataclasses
import unittest

import bc818x_isa as isa


def is_frame_form(form):
    """True for a form on an EXT frame (E3-E6) or block (E8-EA) sub-opcode."""
    return (form.opcode == isa.OP_EXT
            and int(form.nibbles[1], 16) in isa.EXT_FRAME_SUBOPS + isa.EXT_BLOCK_SUBOPS)


class CpuTagTests(unittest.TestCase):
    def test_every_form_has_a_known_cpu_tag(self):
        for form in isa.FORMS:
            self.assertIn(form.cpu, isa.CPU_NAMES, form.key)

    def test_every_current_form_is_bc8183(self):
        # Every form outside the bc8186 frame (E3-E6) and block (E8-EA) sub-opcodes is a bc8183 form.
        for form in isa.FORMS:
            if not is_frame_form(form):
                self.assertEqual(form.cpu, 'bc8183', form.key)

    def test_bc8186_is_a_superset_of_bc8183(self):
        self.assertLessEqual(isa.cpu_features('bc8183'), isa.cpu_features('bc8186'))
        self.assertIn('bc8186', isa.cpu_features('bc8186'))
        self.assertNotIn('bc8186', isa.cpu_features('bc8183'))

    def test_unknown_cpu_is_an_error(self):
        with self.assertRaises(ValueError):
            isa.cpu_features('bc9000')
        with self.assertRaises(ValueError):
            isa.forms_unavailable_on('bc9000')

    def test_no_form_is_unavailable_on_a_real_table(self):
        # The bc8183 lacks exactly the bc8186 forms; the bc8186 lacks none.
        bc8186_forms = tuple(form for form in isa.FORMS if form.cpu == 'bc8186')
        self.assertEqual(isa.forms_unavailable_on('bc8183'), bc8186_forms)
        self.assertEqual(isa.forms_unavailable_on('bc8186'), ())

    def test_retagged_form_is_unavailable_only_on_bc8183(self):
        table = tuple(dataclasses.replace(f, cpu='bc8186') if f.key == 'jrx.label' else f
                      for f in isa.FORMS)
        lacking = isa.forms_unavailable_on('bc8183', table)
        self.assertEqual([f.key for f in lacking],
                         ['jrx.label'] + [f.key for f in isa.FORMS if f.cpu == 'bc8186'])
        self.assertEqual(isa.forms_unavailable_on('bc8186', table), ())


class FormForBytesTests(unittest.TestCase):
    def test_representative_encodings(self):
        self.assertEqual(isa.form_for_bytes(bytes([0x00])).key, 'nop')
        self.assertEqual(isa.form_for_bytes(bytes([0x11, 0x42])).key, 'mov.imm8')
        self.assertEqual(isa.form_for_bytes(bytes([0xD1, 0x42])).key, 'out.imm8')

    def test_out_of_table_bytes_match_nothing(self):
        self.assertIsNone(isa.form_for_bytes(bytes([0x00]), forms=()))
        self.assertIsNone(isa.form_for_bytes(b''))

    def test_complete_unused_encoding_matches_no_shipped_form(self):
        self.assertIsNone(isa.form_for_bytes(bytes([0x01, 0x00, 0x00, 0x00, 0x00, 0x00])))

    def test_too_short_bytes_do_not_match_a_longer_form(self):
        self.assertIsNone(isa.form_for_bytes(bytes([0x11])))

    def test_matches_in_given_table_only(self):
        table = tuple(f for f in isa.FORMS if f.key == 'nop')
        self.assertIsNone(isa.form_for_bytes(bytes([0x11, 0x42]), table))
        self.assertEqual(isa.form_for_bytes(bytes([0x00]), table).key, 'nop')


if __name__ == '__main__':
    unittest.main()
