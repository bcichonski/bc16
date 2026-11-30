"""Identifiers may start with `_` (T5, A2, G17): labels, `.global`, `.extern`, `.def` names and `:name`
references, in flat mode (same bytes as the name without the underscore) and in object mode (EXTRN and
GLOBL records, the fix that refers to the external symbol). Object .basm names the linker symbols
`__end` and `__heap` this way."""
import contextlib
import io
import unittest

import bc81asmc
from bc81asmc_diag import AssemblerError
from bc81asmc_grammar import program

import bof


def assemble(text, obj=False):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(text, 'prog.basm', obj=obj)


def records(data):
    return bof.read_records(data)


class TestGrammar(unittest.TestCase):
    def test_underscore_starts_label_and_directives(self):
        for text in ('_loc: nop', '.global _loc', '.extern __end', '.def _k, 0x1234',
                     '.mv dsdi, :__end', '.db :_loc'):
            program.parse(text + '\n')

    def test_digit_still_cannot_start_a_name(self):
        # a digit still cannot start a name; an underscore is allowed only at the start or inside
        with self.assertRaises(Exception):
            program.parse('9bad: nop\n')


class TestFlatUnderscore(unittest.TestCase):
    def test_label_and_reference_same_bytes_as_plain_name(self):
        plain = assemble('.org 0x0100\nstart: nop\n.mv dsdi, :start\nkil\n')
        under = assemble('.org 0x0100\n_start: nop\n.mv dsdi, :_start\nkil\n')
        self.assertEqual(under.label_addresses, {'_start': 0x0100})
        self.assertEqual(bytes(under.bytes), bytes(plain.bytes))

    def test_def_and_global_and_extern_accepted_in_flat_mode(self):
        context = assemble('.org 0x0100\n.global _entry\n.extern __end\n.def _k, 0x0042\n'
                           '_entry: .mv dsdi, :_k\nkil\n')
        self.assertEqual(context.label_addresses['_entry'], 0x0100)
        self.assertEqual(context.defs['_k'], 0x0042)


class TestObjectUnderscore(unittest.TestCase):
    SOURCE = ('.extern __end\n.global _start\n'
              '_start: .mv dsdi, :__end\n'
              '_loc: nop\n'
              '.mv csci, :_loc\n'
              'kil\n')

    def test_extern_and_global_records(self):
        data = assemble(self.SOURCE, obj=True).object_bytes
        by_tag = {}
        for r in records(data):
            by_tag.setdefault(r.tag, []).append(r)
        self.assertEqual([r.fields['name'] for r in by_tag[bof.TAG_EXTRN]], ['__end'])
        self.assertEqual([r.fields['name'] for r in by_tag[bof.TAG_GLOBL]], ['_start'])

    def test_fix_refers_to_extern_symbol(self):
        data = assemble(self.SOURCE, obj=True).object_bytes
        text = bof.dump(data)
        self.assertIn("HILO     offset 01 -> symbol 0 '__end'", text)
        self.assertIn("HILO     offset 02 -> label 0", text)

    def test_undefined_underscore_reference_is_an_error(self):
        with self.assertRaises(AssemblerError):
            assemble('.org 0x0100\n.mv dsdi, :_missing\nkil\n', obj=False)


if __name__ == '__main__':
    unittest.main()
