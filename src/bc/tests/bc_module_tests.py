"""Flat-mode `#link NAME` loads NAME.basm library modules (#122, C14)."""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import bc
from bc_grammar import program
from tests.bc_codegen_tests import compile_source

MODULE = """; a test module
.extern sys_heaphead
.global F_modget
.global F_modput
.sect F_modget
F_modget:   mov ci, 0x07
            ret
.sect F_modput
F_modput:   mov ci, 0x09
            ret
"""

PROG = """#link tmod
byte modget()
byte modput()
byte main() { return modget(); }
"""


def write(folder, name, text):
    with open(os.path.join(folder, name), 'w', encoding='utf8') as f:
        f.write(text)


def compile_in(source, folder, verbose=False):
    '''Compile like bc.py does for a main file in `folder`; returns (basm, stdout).'''
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        text = bc.preprocess(source, verbose, folder, asm_extensions=True)
        basm = bc.compile(program.parse(text), verbose, asm_extensions=True)
    return basm, out.getvalue()


def compile_error(source, folder):
    '''Compile and expect exit 1; returns stderr.'''
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        with unittest.TestCase().assertRaises(SystemExit) as caught:
            text = bc.preprocess(source, False, folder)
            bc.compile(program.parse(text), False)
    assert caught.exception.code == 1, caught.exception.code
    return err.getvalue()


class ModuleLoadingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.main = os.path.join(self.tmp.name, 'main')
        self.lib = os.path.join(self.tmp.name, 'lib')
        os.mkdir(self.main)
        os.mkdir(self.lib)
        patcher = mock.patch.object(bc, 'LIBRARY_DIR', self.lib)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_module_in_main_folder_gives_prototype_its_label(self):
        write(self.main, 'tmod.basm', MODULE)
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('cal :F_modget', basm)
        self.assertIn('F_modget:   mov ci, 0x07', basm)
        self.assertNotIn('FMODGET', basm)

    def test_module_in_library_folder(self):
        write(self.lib, 'tmod.basm', MODULE)
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('F_modget:   mov ci, 0x07', basm)

    def test_main_folder_wins_over_library_folder(self):
        write(self.lib, 'tmod.basm', MODULE)
        write(self.main, 'tmod.basm', MODULE.replace('0x07', '0x05'))
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('F_modget:   mov ci, 0x05', basm)
        self.assertNotIn('0x07', basm)

    def test_module_not_found_has_no_effect(self):
        source = '#link tmod\nbyte main() { return 1; }\n'
        basm, out = compile_in(source, self.main, verbose=True)
        self.assertEqual(compile_source('byte main() { return 1; }\n', self.main), basm)
        self.assertIn('no tmod.basm module', out)

    def test_not_found_prototype_keeps_numbered_label(self):
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('cal :FMODGET', basm)
        self.assertNotIn('F_modget', basm)

    def test_unused_module_routine_is_dropped(self):
        write(self.main, 'tmod.basm', MODULE)
        basm, _ = compile_in(PROG, self.main)
        self.assertNotIn('F_modput', basm)
        self.assertNotIn('0x09', basm)

    def test_preamble_is_never_emitted(self):
        write(self.main, 'tmod.basm', MODULE)
        basm, _ = compile_in(PROG, self.main)
        self.assertNotIn('.global', basm)
        self.assertNotIn('.extern', basm)
        self.assertNotIn('.sect', basm)
        self.assertNotIn('a test module', basm)

    def test_module_routine_pulls_in_runtime_routine_and_own_section(self):
        write(self.main, 'tmod.basm', """.global F_modget
.sect F_modget
F_modget:   cal :tmod_helper
            ret
.sect tmod_helper
tmod_helper: cal :printhex8
            ret
""")
        source = '#link tmod\nbyte modget()\nbyte main() { asm "nop"; modget(); }\n'
        plain, _ = compile_in('byte main() { asm "nop"; }\n', self.main)
        self.assertNotIn('\nprinthex8:', plain)
        basm, _ = compile_in(source, self.main)
        self.assertIn('tmod_helper: cal :printhex8', basm)
        self.assertIn('\nprinthex8:', basm)
        # module fragments come after the runtime fragments, before the program tail
        self.assertLess(basm.index('\nprinthex8:'), basm.index('F_modget:'))
        self.assertLess(basm.index('F_modget:'), basm.index('tmod_helper:'))
        self.assertLess(basm.index('tmod_helper:'), basm.index('sys_heaphead:'))

    def test_modules_emitted_in_link_order(self):
        write(self.main, 'amod.basm', '.global F_aget\n.sect F_aget\nF_aget: ret\n')
        write(self.main, 'bmod.basm', '.global F_bget\n.sect F_bget\nF_bget: ret\n')
        source = '#link bmod\n#link amod\nbyte aget()\nbyte bget()\nbyte main() { aget(); bget(); }\n'
        basm, _ = compile_in(source, self.main)
        self.assertLess(basm.index('F_bget:'), basm.index('F_aget:'))

    def test_define_and_included_header_names_are_substituted(self):
        write(self.main, 'thdr.h', '#define TPORT 0x08\nbyte proto(byte a)\n')
        write(self.main, 'tmod.basm', """#include thdr.h
#define TVAL 0x2a
.global F_modget
.sect F_modget
F_modget:   mov ci, TPORT ; TPORT stays in the comment
            mov a, TVAL
            ret
""")
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('F_modget:   mov ci, 0x08 ; TPORT stays in the comment', basm)
        self.assertIn('mov a, 0x2a', basm)
        self.assertNotIn('TVAL', basm)
        self.assertNotIn('#include', basm)
        self.assertNotIn('#define', basm)

    def test_header_next_to_library_module(self):
        write(self.lib, 'thdr.h', '#define TPORT 0x0b\n')
        write(self.lib, 'tmod.basm', '#include thdr.h\n.global F_modget\n.sect F_modget\nF_modget: mov ci, TPORT\n ret\n')
        basm, _ = compile_in(PROG, self.main)
        self.assertIn('F_modget: mov ci, 0x0b', basm)

    def test_body_and_module_export_is_an_error(self):
        write(self.main, 'tmod.basm', MODULE)
        err = compile_error('#link tmod\nbyte modget() { return 1; }\nbyte main() { return modget(); }\n', self.main)
        self.assertIn('error: Function modget has a body', err)
        self.assertIn('tmod.basm', err)

    def test_prototype_then_body_and_module_export_is_an_error(self):
        write(self.main, 'tmod.basm', MODULE)
        err = compile_error(PROG + 'byte modget() { return 1; }\n', self.main)
        self.assertIn('error: Function modget has a body', err)

    def test_two_modules_exporting_one_name_is_an_error(self):
        write(self.main, 'tmod.basm', MODULE)
        write(self.main, 'umod.basm', '.global F_modget\n.sect F_modget\nF_modget: ret\n')
        err = compile_error('#link umod\n' + PROG, self.main)
        self.assertIn('error: F_modget is exported by two modules', err)
        self.assertIn('tmod.basm', err)
        self.assertIn('umod.basm', err)

    def test_malformed_modules_are_errors_naming_the_file(self):
        cases = {
            'no section': '.global F_modget\nF_modget: ret\n',
            'bad sect': '.sect F_modget extra\nF_modget: ret\n',
            'duplicate section': '.sect F_modget\nF_modget: ret\n.sect F_modget\n',
            'undefined export': '.global F_modget\n.global F_nope\n.sect F_modget\nF_modget: ret\n',
            'bad define': '#define\n.sect F_modget\nF_modget: ret\n',
            'missing include': '#include nothere.h\n.sect F_modget\nF_modget: ret\n',
        }
        for case, text in cases.items():
            with self.subTest(case=case):
                write(self.main, 'tmod.basm', text)
                err = compile_error(PROG, self.main)
                self.assertIn('error:', err)
                self.assertIn('tmod.basm', err)

    def test_obj_mode_ignores_modules(self):
        write(self.main, 'tmod.basm', MODULE)
        source = '#heap 0xf000\n' + PROG
        with contextlib.redirect_stdout(io.StringIO()):
            text = bc.preprocess(source, False, self.main)
            with_module = bc.compile(program.parse(text), False, obj=True)
        os.remove(os.path.join(self.main, 'tmod.basm'))
        with contextlib.redirect_stdout(io.StringIO()):
            text = bc.preprocess(source, False, self.main)
            without = bc.compile(program.parse(text), False, obj=True)
        self.assertEqual(without, with_module)
        self.assertIn('.extern F_modget', with_module)
        self.assertNotIn('mov ci, 0x07', with_module)


if __name__ == '__main__':
    unittest.main()
