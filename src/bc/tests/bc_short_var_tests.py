'''Short variable access (#214, C21): an access whose offset is in the entry set is one `cal :<entry>`; the
entry in runtime.basm loads the encoded offset and runs its own copy of the shared stackvar8* routine.'''
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import bc
import bc_ir
from bc_ast import SHORT_VAR_ENTRIES, offset8, short_var_entry
from bc_labels import strip_asm_comment
from bc_grammar import program
from bc_stdlib import RUNTIME_PATH, runtime_fragments
from tests.bc_codegen_tests import CodegenTestCase, compile_source, function_lines
from tests.bc_runtime_tests import fragment_names

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
BC = os.path.join(SRC, 'bc', 'bc.py')
ASMC = os.path.join(SRC, 'bc81asmc', 'bc81asmc.py')
BLINK = os.path.join(SRC, 'blink.py')
ENTRY_NAME = re.compile(r'^v[gs](8|16)_m?\d+$')


def table_entries():
    '''(routine, offset, entry name) of every entry in the compiler's table.'''
    for routine, (_, lo, hi) in SHORT_VAR_ENTRIES.items():
        for k in range(lo, hi + 1):
            yield routine, k, short_var_entry(routine, k)


def instructions(text, label):
    '''Instruction lines of a fragment: comments and blank lines dropped, its `label:` removed.'''
    out = []
    for line in text.splitlines():
        line = strip_asm_comment(line).strip()
        if line.startswith(label + ':'):
            line = line[len(label) + 1:].strip()
        if line:
            out.append(line)
    return out


def same_call(line):
    '''A relative call of a shared routine as its entry copy calls it: `clr :x` -> `cal :x` (same size, D4/A3).'''
    return 'cal ' + line[4:] if line.startswith('clr ') else line


def fragment(name):
    return next((f for f in runtime_fragments if f.name == name), None)


def code(source, name='main'):
    return [line for line in function_lines(compile_source(source), name) if not line.startswith(';')]


def entry_calls(lines):
    return [line for line in lines if ENTRY_NAME.match(line[len('cal :'):] if line.startswith('cal :') else '')]


class TestShortForm(CodegenTestCase):
    def test_byte_read_in_the_set_is_an_entry_call(self):
        lines = code('byte main() { byte b; b <- 3; return b; }')               # b at 0 - 1
        self.assertContiguous(lines, ['mov ci, 0x03', 'mov a, 0x81', 'cal :stackvar8st8', 'cal :vg8_m1'])
        self.assertNotIn('cal :stackvar8gt8', lines)

    def test_word_argument_store_in_the_set_is_an_entry_call(self):
        lines = code('word f(word p) { return p; } byte main() { f(7); return 0; }')
        self.assertSequence(lines, ['mov ci, 0x07', 'cal :vs16_0', 'cal :FF0001'])
        self.assertNotIn('cal :stackvar8st16', lines)

    def test_word_read_in_the_set_is_an_entry_call(self):
        lines = code('byte main() { word a; a <- 0x0102; return a; }')          # a at 0 - 2
        self.assertContiguous(lines, ['mov cs, 0x01', 'mov ci, 0x02', 'mov a, 0x82', 'cal :stackvar8st16',
                                      'cal :vg16_m2'])
        self.assertNotIn('cal :stackvar8gt16', lines)

    def test_argument_stores_in_the_set_are_entry_calls(self):
        lines = code('word f(word p, byte q, word r) { return p; } byte main() { f(7, 8, 9); return 0; }')
        self.assertSequence(lines, ['mov ci, 0x07', 'cal :vs16_0', 'mov ci, 0x08', 'cal :vs8_2',
                                    'mov ci, 0x09', 'mov a, 0x03', 'cal :stackvar8st16', 'cal :FF0001'])

    def test_word_access_outside_the_set_keeps_the_five_byte_form(self):
        lines = code('byte main() { word a; word b; b <- 1; a <- b; return a; }')   # a at -4, b at -2
        self.assertSequence(lines, ['mov a, 0x82', 'cal :stackvar8st16', 'cal :vg16_m2',
                                    'mov a, 0x84', 'cal :stackvar8st16', 'mov a, 0x84', 'cal :stackvar8gt16'])

    def test_byte_access_outside_the_set_keeps_the_five_byte_form_for_reads_too(self):
        lines = code('byte main() { byte a; byte b; b <- 1; return a; }')       # a at -2, b at -1
        self.assertSequence(lines, ['mov a, 0x81', 'cal :stackvar8st8', 'mov a, 0x82', 'cal :stackvar8gt8'])

    def test_argument_store_outside_the_set_keeps_the_five_byte_form(self):
        lines = code('word v(word fmt) *** { return fmt; } byte main() { v(1, 2, 3); return 0; }')
        self.assertSequence(lines, ['mov ci, 0x03', 'mov a, 0x06', 'cal :stackvar8st16'])   # 4th word -> +6

    def test_byte_access_outside_the_set_keeps_the_five_byte_form(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(7))                # b at 0 - 15
        lines = code('byte main() {{ byte b; {0}b <- 1; return b; }}'.format(decls))
        self.assertSequence(lines, ['mov a, 0x8f', 'cal :stackvar8st8', 'mov a, 0x8f', 'cal :stackvar8gt8'])

    def test_offsets_of_127_and_more_keep_the_long_form(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(70))               # 140 bytes: v0 at -140
        lines = code('byte main() {{ {0}v0 <- 1; return v0; }}'.format(decls))
        self.assertSequence(lines, ['mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarset16',
                                    'mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarget16'])
        self.assertEqual([], entry_calls(lines))


class TestEntryTable(unittest.TestCase):
    def test_an_entry_is_named_after_its_offset(self):
        self.assertEqual('vg8_m1', short_var_entry('stackvar8gt8', -1))
        self.assertEqual('vs16_0', short_var_entry('stackvar8st16', 0))
        self.assertEqual('vg16_m2', short_var_entry('stackvar8gt16', -2))

    def test_a_routine_without_a_range_has_no_entry(self):
        for routine in ('stackvar8gt16', 'stackvar8gt8', 'stackvar8st16', 'stackvar8st8'):
            if routine not in SHORT_VAR_ENTRIES:
                for k in range(-126, 127):
                    self.assertIsNone(short_var_entry(routine, k))

    def test_offsets_just_outside_a_range_have_no_entry(self):
        for routine, (_, lo, hi) in SHORT_VAR_ENTRIES.items():
            with self.subTest(routine=routine):
                self.assertIsNotNone(short_var_entry(routine, lo))
                self.assertIsNotNone(short_var_entry(routine, hi))
                self.assertIsNone(short_var_entry(routine, lo - 1))
                self.assertIsNone(short_var_entry(routine, hi + 1))

    def test_ranges_stay_in_the_short_offset_range(self):
        for routine, (_, lo, hi) in SHORT_VAR_ENTRIES.items():
            self.assertTrue(-127 < lo <= hi < 127, routine)

    def test_offset_encoding_sets_bit_7_for_negative_offsets(self):
        self.assertEqual(0x00, offset8(0))
        self.assertEqual(0x04, offset8(4))
        self.assertEqual(0x83, offset8(-3))
        self.assertEqual(0xfe, offset8(-126))


class TestRuntimeEntries(unittest.TestCase):
    '''D4: the compiler's table and runtime.basm agree.'''

    def setUp(self):
        with open(RUNTIME_PATH, 'r', encoding='utf-8', newline=None) as f:
            lines = f.read().splitlines()
        first = min(i for i, line in enumerate(lines) if line.startswith('.sect'))
        self.globals = {line.split()[1] for line in lines[:first] if line.startswith('.global')}

    def test_every_table_entry_is_a_global_section_loading_its_offset_then_the_shared_body(self):
        for routine, k, name in table_entries():
            with self.subTest(entry=name):
                entry = fragment(name)
                self.assertIsNotNone(entry, 'no section ' + name)
                self.assertIn(name, self.globals)
                load = 'xor a' if k == 0 else 'mov a, 0x{0:02x}'.format(offset8(k))
                shared = [same_call(i) for i in instructions(fragment(routine).text, routine)]
                self.assertEqual([load] + shared, instructions(entry.text, name))

    def test_entries_call_other_sections_with_absolute_calls(self):
        for _, _, name in table_entries():
            for line in instructions(fragment(name).text, name):
                self.assertFalse(line.startswith(('clr ', 'jr')), '{0}: {1}'.format(name, line))

    def test_no_entry_section_outside_the_table(self):
        names = {name for _, _, name in table_entries()}
        for f in runtime_fragments:
            if ENTRY_NAME.match(f.name):
                self.assertIn(f.name, names)

    def test_no_section_copies_a_shared_body_outside_the_table(self):
        names = {name for _, _, name in table_entries()}
        bodies = {tuple(same_call(i) for i in instructions(fragment(r).text, r)): r for r in SHORT_VAR_ENTRIES}
        for f in runtime_fragments:
            ins = instructions(f.text, f.name)
            if f.name not in names and ins and tuple(ins[1:]) in bodies and ins[0].split(',')[0] in ('mov a', 'xor a'):
                self.fail('{0} copies {1} but is not in the table'.format(f.name, bodies[tuple(ins[1:])]))

    def test_an_entry_does_not_depend_on_its_shared_routine(self):
        for routine, _, name in table_entries():
            self.assertNotIn(routine, fragment(name).deps, name)


class TestEntryDeadCodeFlat(unittest.TestCase):
    def test_one_used_entry_is_kept_with_its_callees_and_no_other_entry(self):
        present = fragment_names(compile_source('byte main() { byte b; return b; }'))
        self.assertIn('vg8_m1', present)
        self.assertIn('stackoffsclc8', present)
        self.assertEqual({'vg8_m1'}, {n for n in present if ENTRY_NAME.match(n)})
        self.assertNotIn('stackvar8gt8', present)

    def test_shared_routine_is_kept_when_the_five_byte_form_is_also_used(self):
        present = fragment_names(compile_source('byte main() { byte b; b <- 1; return b; }'))
        self.assertIn('stackvar8st8', present)                                   # b at -1: not in the set
        self.assertIn('vg8_m1', present)

    def test_program_without_variables_keeps_no_entry(self):
        present = fragment_names(compile_source('byte main() { return 1; }'))
        self.assertEqual(set(), {n for n in present if ENTRY_NAME.match(n)})


class TestEntryDeadCodeObj(unittest.TestCase):
    '''--obj: the object names the entries as externs; blink keeps only the referenced entry sections.'''

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.tmp = cls._tmp.name
        shutil.copy(RUNTIME_PATH, os.path.join(cls.tmp, 'runtime.basm'))
        res = cls.run_py(ASMC, '--obj', 'runtime.basm')
        assert res.returncode == 0, res.stdout + res.stderr

    @classmethod
    def run_py(cls, *args):
        return subprocess.run([sys.executable] + list(args), cwd=cls.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def link_labels(self, name, source):
        with open(os.path.join(self.tmp, name + '.b'), 'w', encoding='utf8', newline='\n') as f:
            f.write('#code 0x6000\n#heap 0xf000\n' + source)
        res = self.run_py(BC, '--obj', name + '.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res = self.run_py(BLINK, name, '--lib', self.tmp, '--map', name + '.map')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with open(os.path.join(self.tmp, name + '.map'), encoding='utf8') as f:
            return {line.split()[2] for line in f if not line.startswith(';') and len(line.split()) == 3}

    def write_source(self, name, source):
        with open(os.path.join(self.tmp, name + '.b'), 'w', encoding='utf8', newline='\n') as f:
            f.write('#code 0x6000\n#heap 0xf000\n' + source)

    def link_map(self, name):
        res = self.run_py(BLINK, name, '--lib', self.tmp, '--map', name + '.map')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with open(os.path.join(self.tmp, name + '.map'), encoding='utf8') as f:
            return {line.split()[2] for line in f if not line.startswith(';') and len(line.split()) == 3}

    def link_labels_bc8183(self, name, source):
        '''The bc8183 API path (#301: the CLI is bc8186 only): the object is compiled and assembled in
        process for the bc8183, then linked with blink against runtime.o.'''
        self.write_source(name, source)
        path = Path(self.tmp, name + '.b')
        saved = (bc.codeSegment, bc.heapSegment, bc.codeLimit, list(bc.linkNames))
        try:  # the compiler's #code/#heap globals do not leak into later in-process compiles
            with contextlib.redirect_stdout(io.StringIO()):
                text = bc.preprocess(bc.read_input_file(str(path)), False, self.tmp, True)
                output = bc.compile(program.parse(text), False, True, cpu=bc_ir.CPU_BC8183)
        finally:
            bc.codeSegment, bc.heapSegment, bc.codeLimit, bc.linkNames[:] = saved
        basm = path.with_name(name + '.obj.basm')
        bc.save_output_file(basm, '; generated by bc from {0} - do not edit\n'.format(path.name) + output)
        bc.assemble_object(basm, path.with_suffix('.o'), cpu=bc_ir.CPU_BC8183)
        return self.link_map(name)

    def test_one_used_entry_is_linked_and_no_other_entry(self):
        labels = self.link_labels_bc8183('one', 'byte main()\n{\n    byte b;\n    return b;\n}\n')
        self.assertIn('vg8_m1', labels)
        self.assertIn('stackoffsclc8', labels)
        self.assertEqual({'vg8_m1'}, {n for n in labels if ENTRY_NAME.match(n)})
        self.assertNotIn('stackvar8gt8', labels)

    def test_bc8186_cli_short_byte_read_links_no_entry(self):
        labels = self.link_labels('one86', 'byte main()\n{\n    byte b;\n    return b;\n}\n')
        self.assertIn('F_main', labels)
        self.assertEqual(set(), {n for n in labels if ENTRY_NAME.match(n)})
        self.assertNotIn('stackvar8gt8', labels)

    def test_program_without_variables_links_no_entry(self):
        labels = self.link_labels('none', 'byte main()\n{\n    return 1;\n}\n')
        self.assertEqual(set(), {n for n in labels if ENTRY_NAME.match(n)})


if __name__ == '__main__':
    unittest.main()
