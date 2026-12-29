"""The generated BASM tables of the promoted bc8186 forms (#300 T1): src/basmtab.py, src/bcc64/basmtab.b and basm2tab.b.

The committed files are what the generator writes, every pass 2 layout is the form's layout from bc818x_isa.FORMS and every
pass 1 entry names the form id (the FORMS index) and one shape code per operand kind. A form with no BASM mapping makes the
generator fail before it writes anything."""
import dataclasses
import os
import re
import tempfile
import unittest

import basmtab
import bc818x_isa as isa

# The pass 1 shape code of each operand kind of a promoted form (the alphabet in the docstring of basmtab.py).
SHAPES = {
    'mov.frame_load8.short': 'GI',
    'mov.frame_load16.short': 'KI',
    'mov.frame_store8.short': 'IG',
    'mov.frame_store16.short': 'IK',
    'mov.frame_load8.long': 'G1',
    'mov.frame_load8.reg': 'G2',
    'mov.frame_load8.pair': 'G3',
    'mov.frame_load16.long': 'K1',
    'mov.frame_load16.reg': 'K2',
    'mov.frame_load16.pair': 'K3',
    'mov.frame_store8.long': '1G',
    'mov.frame_store8.reg': '2G',
    'mov.frame_store8.pair': '3G',
    'mov.frame_store16.long': '1K',
    'mov.frame_store16.reg': '2K',
    'mov.frame_store16.pair': '3K',
    'mov.frame_addr.short': 'K4',
    'mov.frame_addr.long': 'K5',
    'mov.frame_addr.reg': 'K6',
    'mov.frame_addr.pair': 'K7',
    'mov.frame_const8.short': 'Ib',
    'mov.frame_const8.long': '1b',
    'mov.frame_const8.reg': '2b',
    'mov.frame_const8.pair': '3b',
    'mov.frame_const16.short': 'Iw',
    'mov.frame_const16.long': '1w',
    'mov.frame_const16.reg': '2w',
    'mov.frame_const16.pair': '3w',
    'mov.xsxi_set': 'UF',
    'mov.xsxi_get': 'FU',
    'cpl': 'k',
    'cpr': 'k',
    'fil': 'k',
}


def layout_from_fields(form):
    """The layout of the form in the notation of basm2_form, derived from its nibble fields."""
    def code(operand, shift):
        return chr(ord('a') + operand + 2 * (shift // 4))

    ops = form.operands
    reg = ops.index('reg') if 'reg' in ops else None
    pair = ops.index('pair') if 'pair' in ops else None
    offset = next((i for i, o in enumerate(ops) if '[xsxi+' in o), None)
    value = next((i for i, o in enumerate(ops) if o in ('imm8', 'imm16')), None)
    out = []
    nibbles = form.nibbles
    i = 0
    while i < len(nibbles):
        c = nibbles[i]
        if c == 'r':
            out.append(code(reg, 0))
        elif c == 'p':
            out.append(code(pair, 4))
        elif c == 'o':
            out += [code(offset, 4), code(offset, 0)]
            i += 1
        elif c == 'm':
            out += [code(offset, 12), code(offset, 8), code(offset, 4), code(offset, 0)]
            i += 3
        elif c == 's':
            out.append(code(offset, 0))
        elif c == 'q':
            out.append(code(offset, 4))
        elif c == 'i':
            out += [code(value, 4), code(value, 0)]
            i += 1
        elif c == 'h':
            out += [code(value, 12), code(value, 8), code(value, 4), code(value, 0)]
            i += 3
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def entries(text, width):
    return [text[i:i + width] for i in range(0, len(text), width)]


def joined_literal(source):
    """The string the `return "..." "...";` of a generated function joins to."""
    return ''.join(part.split('"')[1] for part in source.splitlines() if part.lstrip().startswith(('return "', '"')))


def parts(source):
    """The string of each part of a generated function: its `return "..." "...";` statements, joined one by one."""
    return [''.join(re.findall(r'"([^"]*)"', run)) for run in re.findall(r'return ((?:"[^"]*"\s*)+);', source)]


class BasmTabTests(unittest.TestCase):
    def setUp(self):
        self.outputs = basmtab.render()
        self.chosen = basmtab.promoted()

    def test_committed_files_are_current(self):
        self.assertEqual([], basmtab.stale(self.outputs))
        for name in self.outputs:
            self.assertTrue(os.path.isfile(os.path.join(basmtab.OUT_DIR, name)), name)

    def test_check_names_a_stale_file(self):
        with tempfile.TemporaryDirectory() as folder:
            basmtab.write(self.outputs, folder)
            self.assertEqual([], basmtab.stale(self.outputs, folder))
            with open(os.path.join(folder, basmtab.PASS2_FILE), 'a', newline='\n') as handle:
                handle.write('//\n')
            self.assertEqual([basmtab.PASS2_FILE], basmtab.stale(self.outputs, folder))
            os.remove(os.path.join(folder, basmtab.PASS1_FILE))
            self.assertEqual([basmtab.PASS1_FILE, basmtab.PASS2_FILE], basmtab.stale(self.outputs, folder))

    def test_every_promoted_key_is_a_bc8186_form_of_forms(self):
        for key in isa.PROMOTED_FORM_KEYS:
            with self.subTest(key=key):
                self.assertIn(key, isa.FORMS_BY_KEY)
                self.assertEqual(isa.CPU_BC8186, isa.FORMS_BY_KEY[key].cpu)
        self.assertEqual(sorted(isa.PROMOTED_FORM_KEYS, key=lambda k: isa.FORMS.index(isa.FORMS_BY_KEY[k])),
                         list(isa.PROMOTED_FORM_KEYS))

    def test_pass2_layout_of_each_form_is_the_forms_layout(self):
        found = {entry[:2]: entry[2:].rstrip() for entry in entries(joined_literal(self.outputs[basmtab.PASS2_FILE]),
                                                                      basmtab.PASS2_WIDTH)}
        for index, form in self.chosen:
            with self.subTest(form=form.key):
                self.assertEqual(layout_from_fields(form), found['%02X' % index])
        self.assertEqual({'%02X' % index for index, _ in self.chosen}, set(found))

    def test_pass1_entry_has_the_form_id_and_one_shape_per_operand(self):
        found = {entry[3:5]: (entry[:3], entry[5:].rstrip()) for entry in
                 entries(joined_literal(self.outputs[basmtab.PASS1_FILE]), basmtab.PASS1_WIDTH)}
        for index, form in self.chosen:
            with self.subTest(form=form.key):
                self.assertEqual(index, isa.FORMS.index(form))
                self.assertEqual((form.mnemonic, SHAPES[form.key]), found['%02X' % index])
                self.assertEqual(len(form.operands), len(found['%02X' % index][1]))

    def test_generated_files_follow_the_source_rules(self):
        for name, text in self.outputs.items():
            with self.subTest(file=name):
                self.assertTrue(text.startswith('// %s - generated by basmtab.py from bc818x_isa.py - do not edit.' % name))
                for line in text.splitlines():
                    self.assertLessEqual(len(line), 80)
                    self.assertTrue(all(c == '\t' or 32 <= ord(c) < 127 for c in line), line)
                    self.assertNotEqual(' ', line)
                self.assertTrue(parts(text))
                for literal in parts(text):
                    self.assertLessEqual(len(literal), 254)

    def test_a_long_table_is_split_between_entries_and_ends_with_an_empty_part(self):
        for keys in (isa.PROMOTED_FORM_KEYS, isa.PROMOTED_FORM_KEYS * 4):
            outputs = basmtab.render(keys=keys)
            chosen = basmtab.promoted(keys=keys)
            for name, width, entry in ((basmtab.PASS1_FILE, basmtab.PASS1_WIDTH, basmtab.pass1_entry),
                                       (basmtab.PASS2_FILE, basmtab.PASS2_WIDTH, basmtab.pass2_entry)):
                with self.subTest(file=name, forms=len(keys)):
                    found = parts(outputs[name])
                    self.assertGreater(len(found), 2)
                    self.assertEqual('', found[-1])
                    for number, part in enumerate(found[:-1]):
                        self.assertTrue(part)
                        self.assertLessEqual(len(part), 254)
                        self.assertEqual(0, len(part) % width)
                        self.assertIn('if(part = %d)' % number, outputs[name])
                    self.assertEqual([entry(index, form) for index, form in chosen],
                                     entries(''.join(found), width))

    def test_split_parts_keeps_whole_entries(self):
        self.assertEqual([], basmtab.split_parts([], 8))
        full = ['%08d' % i for i in range(31)]     # 248 characters: a 32nd entry would be 256
        self.assertEqual([''.join(full)], basmtab.split_parts(full, 8))
        self.assertEqual([''.join(full), 'x' * 8], basmtab.split_parts(full + ['x' * 8], 8))

    def test_an_unmapped_operand_or_field_writes_nothing(self):
        const = isa.FORMS_BY_KEY['mov.frame_const16.long']
        bad = (
            dataclasses.replace(const, operands=('#[xsxi+imm32]', 'imm16')),
            dataclasses.replace(const, operands=('#[xsxi+imm16]', 'cond')),
            dataclasses.replace(const, layout='E5 11 mm nn hh xx'),
            dataclasses.replace(const, layout='E5 11 mm nn hh'),
            dataclasses.replace(const, layout='E5 11 s0 hh ll'),
            dataclasses.replace(const, layout='E5 11 mm nn hh ll 00'),
        )
        for form in bad:
            with self.subTest(operands=form.operands, layout=form.layout):
                forms = tuple(form if f is const else f for f in isa.FORMS)
                with self.assertRaises(basmtab.BasmTabError):
                    basmtab.render(forms)

    def test_many_promoted_forms_wrap_within_the_source_rules(self):
        keys = list(isa.PROMOTED_FORM_KEYS) * 2
        chosen = [(index, form) for index, form in basmtab.promoted(keys=keys)]
        self.assertGreater(len(chosen), 12)
        outputs = basmtab.render(keys=keys)
        for name, text in outputs.items():
            with self.subTest(file=name):
                lines = text.splitlines()
                self.assertGreater(sum(1 for line in lines if line.lstrip().startswith(('return "', '"'))), 1)
                for line in lines:
                    self.assertLessEqual(len(line), 80, line)
                self.assertEqual(len(chosen), len(joined_literal(text)) // (
                    basmtab.PASS1_WIDTH if name == basmtab.PASS1_FILE else basmtab.PASS2_WIDTH))

    def test_unmappable_form_fails_loudly(self):
        odd_form = dataclasses.replace(isa.FORMS_BY_KEY['mov.frame_load8.long'], key='mov.frame_load8.odd',
                                       operands=('reg', '#[xsxi+imm32]'))
        with self.assertRaises(basmtab.BasmTabError):
            basmtab.render(isa.FORMS + (odd_form,), ('mov.frame_load8.short', 'mov.frame_load8.odd'))
        with self.assertRaises(basmtab.BasmTabError):
            basmtab.shape_code(odd_form, 1)
        odd = dataclasses.replace(isa.FORMS_BY_KEY['mov.frame_load8.short'], layout='E3 r0 xx')
        with self.assertRaises(basmtab.BasmTabError):
            basmtab.layout(odd)

    def test_offset_field_must_be_two_nibbles(self):
        short = isa.FORMS_BY_KEY['mov.frame_load8.short']
        for bad in ('E3 r0 ox', 'E3 r0 o'):
            with self.assertRaises(basmtab.BasmTabError, msg=bad):
                basmtab.layout(dataclasses.replace(short, layout=bad))

    def test_unknown_and_bc8183_keys_are_rejected(self):
        with self.assertRaises(basmtab.BasmTabError):
            basmtab.render(isa.FORMS, ('no.such.form',))
        with self.assertRaises(basmtab.BasmTabError):
            basmtab.render(isa.FORMS, ('mov.imm8',))


if __name__ == '__main__':
    unittest.main()
