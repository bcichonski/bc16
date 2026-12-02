"""Flat-mode modules call B functions as F_name (#125, C17)."""
import os
import re
import tempfile
import unittest
from unittest import mock

import bc
import bc_ast
from tests.bc_module_tests import compile_in, write

MODULE = """.extern F_target
.global F_modcall
.global F_modidle
.sect F_modcall
F_modcall:  cal :F_target
            ret
.sect F_modidle
F_modidle:  cal :F_other
            ret
"""

PROG = """#link tmod
byte modcall()
byte modidle()
byte target() { return 7; }
byte other() { return 8; }
byte plain() { return 9; }
byte caller() { return target(); }
byte main() { return modcall() + plain() + caller(); }
"""


class ModuleCallsBFunctionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(bc, 'LIBRARY_DIR', self.tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        write(self.tmp.name, 'tmod.basm', MODULE)

    def compile(self, source=PROG):
        return compile_in(source, self.tmp.name)[0]

    def test_referenced_function_is_labelled_f_name_at_definition_and_calls(self):
        basm = self.compile()
        self.assertEqual(1, len(re.findall(r'^F_target:', basm, re.M)))
        self.assertEqual(2, len(re.findall(r'cal :F_target\b', basm)))  # module + B call site
        self.assertNotRegex(basm, r'FTARGET\d')

    def test_unreferenced_functions_keep_numbered_labels(self):
        basm = self.compile()
        self.assertRegex(basm, r'FPLAIN[0-9a-f]{4}:')
        self.assertRegex(basm, r'FCALLER[0-9a-f]{4}:')

    def test_numbering_of_other_labels_is_unchanged(self):
        with_reference = self.compile()
        write(self.tmp.name, 'tmod.basm', MODULE.replace(':F_target', ':F_modidle'))
        without_reference = self.compile()
        numbers = lambda text: re.findall(r'F(?:PLAIN|CALLER|MAIN)([0-9a-f]{4}):', text)
        self.assertEqual(numbers(without_reference), numbers(with_reference))
        self.assertRegex(without_reference, r'FTARGET[0-9a-f]{4}:')

    def test_function_reachable_only_through_module_fragment_is_kept(self):
        source = PROG.replace('modcall() + plain() + caller()', 'modcall() + plain()').replace(
            'byte caller() { return target(); }\n', '')
        basm = self.compile(source)
        self.assertIn('F_target:', basm)

    def test_function_is_dropped_when_the_referencing_fragment_is_unused(self):
        source = PROG.replace('modcall() + plain() + caller()', 'plain()').replace(
            'byte caller() { return target(); }\n', '')
        basm = self.compile(source)
        self.assertNotIn('F_target:', basm)
        self.assertNotIn('F_modcall', basm)

    def test_function_used_by_unkept_fragment_only_by_b_call_is_kept(self):
        basm = self.compile(PROG.replace('modcall() + plain()', 'plain()'))
        self.assertIn('F_target:', basm)
        self.assertNotIn('F_modcall', basm)

    def test_function_referenced_by_unused_other_fragment_is_not_kept(self):
        basm = self.compile()
        self.assertNotIn('F_other:', basm)
        self.assertNotIn('F_modidle', basm)

    def test_obj_mode_label_is_unchanged(self):
        context = bc_ast.Context(obj=True)
        self.assertEqual('F_target', context.get_function_call_label('target'))
        self.assertEqual('F_other', context.get_function_call_label('other'))
