"""Short frame accesses and the offset-specific entries still shipped in runtime.basm."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from bc_labels import asm_labels, strip_asm_comment
from bc_stdlib import RUNTIME_PATH, runtime_fragments
from tests.bc_codegen_tests import CodegenTestCase, compile_source, function_lines
from tests.bc_runtime_tests import fragment_names

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
BC = os.path.join(SRC, 'bc', 'bc.py')
ASMC = os.path.join(SRC, 'bc81asmc', 'bc81asmc.py')
BLINK = os.path.join(SRC, 'blink.py')
ENTRY_NAME = re.compile(r'^v[gs](8|16)_m?\d+$')


def runtime_entries():
    """Derive the shared routine and signed offset from each runtime entry's section name."""
    for entry in runtime_fragments:
        if ENTRY_NAME.match(entry.name):
            prefix, offset = entry.name.split('_')
            operation = 'gt' if prefix[1] == 'g' else 'st'
            routine = 'stackvar8' + operation + prefix[2:]
            yield routine, int(offset.replace('m', '-')), entry.name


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
    def test_byte_read_at_minus_one_clears_cs(self):
        lines = code('byte main() { byte b; b <- 3; return b; }')
        self.assertContiguous(lines, ['mov #[xsxi-0x01], 0x03', 'mov ci, #[xsxi-0x01]', 'mov cs, 0x00'])
        self.assertNotIn('cal :stackvar8gt8', lines)

    def test_word_argument_store_at_zero(self):
        lines = code('word f(word p) { return p; } byte main() { f(7); return 0; }')
        self.assertSequence(lines, ['mov #[xsxi+0x00], 0x0007', 'cal :FF0001'])
        self.assertNotIn('cal :stackvar8st16', lines)

    def test_word_read_at_minus_two(self):
        lines = code('byte main() { word a; a <- 0x0102; return a; }')
        self.assertContiguous(lines, ['mov #[xsxi-0x02], 0x0102', 'mov csci, #[xsxi-0x02]'])
        self.assertNotIn('cal :stackvar8gt16', lines)

    def test_argument_stores_use_the_declared_widths(self):
        lines = code('word f(word p, byte q, word r) { return p; } byte main() { f(7, 8, 9); return 0; }')
        self.assertSequence(lines, ['mov #[xsxi+0x00], 0x0007', 'mov #[xsxi+0x02], 0x08',
                                    'mov #[xsxi+0x03], 0x0009', 'cal :FF0001'])

    def test_word_copy_between_frame_slots(self):
        lines = code('byte main() { word a; word b; b <- 1; a <- b; return a; }')
        self.assertSequence(lines, ['mov #[xsxi-0x02], 0x0001', 'mov csci, #[xsxi-0x02]',
                                    'mov #[xsxi-0x04], csci', 'mov csci, #[xsxi-0x04]'])

    def test_adjacent_byte_slots_have_distinct_offsets(self):
        lines = code('byte main() { byte a; byte b; b <- 1; return a; }')
        self.assertSequence(lines, ['mov #[xsxi-0x01], 0x01', 'mov ci, #[xsxi-0x02]', 'mov cs, 0x00'])

    def test_variadic_argument_store_at_plus_six(self):
        lines = code('word v(word fmt) *** { return fmt; } byte main() { v(1, 2, 3); return 0; }')
        self.assertIn('mov #[xsxi+0x06], 0x0003', lines)

    def test_byte_access_at_minus_fifteen(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(7))
        lines = code('byte main() {{ byte b; {0}b <- 1; return b; }}'.format(decls))
        self.assertSequence(lines, ['mov #[xsxi-0x0f], 0x01', 'mov ci, #[xsxi-0x0f]', 'mov cs, 0x00'])

    def test_loads_and_stores_use_frame_at_127_and_runtime_at_128(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(63))
        lines = code('byte main() { byte a; byte b; ' + decls + 'a <- 1; b <- a; a <- b; return a; }')
        far = ['mov ds, 0x00', 'mov di, 0x80', 'mov a, 0x01']
        near = ['mov #[xsxi-0x7f], ci', 'mov ci, #[xsxi-0x7f]', 'mov cs, 0x00']
        self.assertContiguous(lines, far + ['cal :stackvarget8'] + near + far + ['cal :stackvarset8'])

    def test_word_access_at_minus_140_keeps_the_long_form(self):
        decls = ''.join('word v{0}; '.format(i) for i in range(70))               # 140 bytes: v0 at -140
        lines = code('byte main() {{ {0}v0 <- 1; return v0; }}'.format(decls))
        self.assertSequence(lines, ['mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarset16',
                                    'mov ds, 0x00', 'mov di, 0x8c', 'mov a, 0x01', 'cal :stackvarget16'])
        self.assertEqual([], entry_calls(lines))


class TestRuntimeEntries(unittest.TestCase):
    def setUp(self):
        self.entries = list(runtime_entries())
        self.assertTrue(self.entries, 'no short variable entry sections in runtime.basm')
        with open(RUNTIME_PATH, 'r', encoding='utf-8', newline=None) as f:
            lines = f.read().splitlines()
        first = min(i for i, line in enumerate(lines) if line.startswith('.sect'))
        self.globals = {line.split()[1] for line in lines[:first] if line.startswith('.global')}

    def test_every_entry_is_a_global_section_loading_its_offset_then_the_shared_body(self):
        for routine, k, name in self.entries:
            with self.subTest(entry=name):
                entry = fragment(name)
                self.assertIn(name, asm_labels(entry.text)[0])
                self.assertIn(name, self.globals)
                self.assertLessEqual(abs(k), 0x7f)
                encoded = abs(k) | (0x80 if k < 0 else 0)
                load = 'xor a' if k == 0 else 'mov a, 0x{0:02x}'.format(encoded)
                shared = [same_call(i) for i in instructions(fragment(routine).text, routine)]
                self.assertEqual([load] + shared, instructions(entry.text, name))

    def test_entries_call_other_sections_with_absolute_calls(self):
        for _, _, name in self.entries:
            for line in instructions(fragment(name).text, name):
                self.assertFalse(line.startswith(('clr ', 'jr')), '{0}: {1}'.format(name, line))

    def test_only_named_entries_copy_a_shared_body(self):
        routines = {f.name for f in runtime_fragments if f.name.startswith('stackvar8')}
        bodies = {tuple(same_call(i) for i in instructions(fragment(r).text, r)): r for r in routines}
        for f in runtime_fragments:
            ins = instructions(f.text, f.name)
            if ins and ins[0].split(',')[0] in ('mov a', 'xor a') and tuple(ins[1:]) in bodies:
                self.assertRegex(f.name, ENTRY_NAME, 'copies ' + bodies[tuple(ins[1:])])

    def test_an_entry_does_not_depend_on_its_shared_routine(self):
        for routine, _, name in self.entries:
            self.assertNotIn(routine, fragment(name).deps, name)


class TestEntryDeadCodeFlat(unittest.TestCase):
    def test_one_used_entry_is_kept_with_its_callees_and_no_other_entry(self):
        present = fragment_names(compile_source('byte main() { byte b; asm "cal :vg8_m1"; return b; }'))
        self.assertIn('vg8_m1', present)
        self.assertIn('stackoffsclc8', present)
        self.assertEqual({'vg8_m1'}, {n for n in present if ENTRY_NAME.match(n)})
        self.assertNotIn('stackvar8gt8', present)

    def test_shared_routine_is_kept_when_also_called_from_asm(self):
        source = ('byte main() { byte b; b <- 1; b; asm "mov a, 0x81"; asm "cal :stackvar8st8"; '
                  'asm "cal :vg8_m1"; return b; }')
        present = fragment_names(compile_source(source))
        self.assertIn('stackvar8st8', present)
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
            f.write('#code 0x4000\n#heap 0xf000\n' + source)
        res = self.run_py(BC, '--obj', name + '.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res = self.run_py(BLINK, name, '--lib', self.tmp, '--map', name + '.map')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with open(os.path.join(self.tmp, name + '.map'), encoding='utf8') as f:
            return {line.split()[2] for line in f if not line.startswith(';') and len(line.split()) == 3}

    def write_source(self, name, source):
        with open(os.path.join(self.tmp, name + '.b'), 'w', encoding='utf8', newline='\n') as f:
            f.write('#code 0x4000\n#heap 0xf000\n' + source)

    def link_map(self, name):
        res = self.run_py(BLINK, name, '--lib', self.tmp, '--map', name + '.map')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with open(os.path.join(self.tmp, name + '.map'), encoding='utf8') as f:
            return {line.split()[2] for line in f if not line.startswith(';') and len(line.split()) == 3}

    def link_labels_with_asm(self, name, source):
        self.write_source(name, source)
        res = self.run_py(BC, '--obj', '--asm-extensions', name + '.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return self.link_map(name)

    def test_one_used_entry_is_linked_and_no_other_entry(self):
        source = 'byte main()\n{\n    byte b;\n    asm "cal :vg8_m1";\n    return b;\n}\n'
        labels = self.link_labels_with_asm('one', source)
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
