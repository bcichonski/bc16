"""bc part files (#252, C31): in object, IR and token mode `#include X.b` with no `X.h` pastes `X.b` as a part
of the including module (no link; its functions are the module's own, global ones)."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
BC = os.path.join(SRC, 'bc', 'bc.py')
if SRC not in sys.path:
    sys.path.append(SRC)
if os.path.join(SRC, 'bc') not in sys.path:
    sys.path.insert(0, os.path.join(SRC, 'bc'))

import bc
import bof
from bc_tok import decode

HEAD = """#define TWO 2
word helper(word v);
"""
PART1 = """word helper(word v)
{
    return v + TWO;
}
"""
PART2 = """word other(word a)
{
    return helper(a) + 1;
}
"""
TAIL = """word last()
{
    return other(3);
}
"""
LIB_B = """word libtwice(word v)
{
    return v + v;
}
"""
LIB_H = 'word libtwice(word v);\n'
PROG_HEAD = '#code 0x6000\n#heap 0xf000\n'
MAIN = """byte main()
{
    word r;
    r <- libtwice(helper(1));
}
"""


class PartIncludeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, rel, text):
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf8', newline='\n') as f:
            f.write(text)
        return path

    def bc(self, path, *flags):
        return subprocess.run([sys.executable, BC] + list(flags) + [path], cwd=os.path.dirname(path),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def build(self, path, *flags):
        res = self.bc(path, *flags)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def read_bytes(self, path):
        with open(path, 'rb') as f:
            return f.read()

    def split_and_whole(self, files, main_text):
        """Writes `files` + `main_text` (with #include lines of parts) to split/, and to whole/ the main text
        with each part pasted plus the library files; returns the two main paths."""
        for name, text in files.items():
            self.write(os.path.join('split', name), text)
        whole = main_text
        for name, text in files.items():
            if name.endswith('.b') and name[:-2] + '.h' not in files:
                whole = whole.replace('#include {}\n'.format(name), text)
        for name, text in files.items():
            if not name.endswith('.b') or name[:-2] + '.h' in files:
                self.write(os.path.join('whole', name), text)
        return (self.write(os.path.join('split', 'mod.b'), main_text),
                self.write(os.path.join('whole', 'mod.b'), whole))

    def records(self, path):
        return bof.read_records(self.read_bytes(path))

    def names(self, path, tag):
        return [r.fields['name'] for r in self.records(path) if r.tag == tag]

    def test_split_module_gives_the_same_object_as_one_file(self):
        split, whole = self.split_and_whole({'modp1.b': PART1, 'modp2.b': PART2},
                                            HEAD + '#include modp1.b\n#include modp2.b\n' + TAIL)
        self.build(split, '--obj')
        self.build(whole, '--obj')
        self.assertEqual(self.read_bytes(whole[:-2] + '.o'), self.read_bytes(split[:-2] + '.o'))

    def test_part_functions_are_global_and_need_nothing(self):
        split, _ = self.split_and_whole({'modp1.b': PART1, 'modp2.b': PART2},
                                        HEAD + '#include modp1.b\n#include modp2.b\n' + TAIL)
        self.build(split, '--obj')
        obj = split[:-2] + '.o'
        self.assertEqual(sorted(self.names(obj, bof.TAG_GLOBL)), ['F_helper', 'F_last', 'F_other'])
        self.assertEqual(self.names(obj, bof.TAG_NEED), [])

    def test_main_may_be_in_a_part_with_a_library_include(self):
        files = {'modp1.b': PART1, 'modp2.b': '#include lib.b\n' + MAIN, 'lib.b': LIB_B, 'lib.h': LIB_H}
        split, whole = self.split_and_whole(files, PROG_HEAD + HEAD + '#include modp1.b\n#include modp2.b\n')
        self.build(split, '--obj')
        self.build(whole, '--obj')
        obj = split[:-2] + '.o'
        self.assertEqual(self.read_bytes(whole[:-2] + '.o'), self.read_bytes(obj))
        self.assertIn('F_main', self.names(obj, bof.TAG_GLOBL))
        self.assertIn('F_libtwice', self.names(obj, bof.TAG_EXTRN))
        self.assertEqual(self.names(obj, bof.TAG_NEED), ['LIB'])

    def test_nested_part_is_pasted_too(self):
        files = {'modp1.b': PART1 + '#include modp2.b\n', 'modp2.b': PART2}
        split = self.write(os.path.join('split', 'mod.b'), HEAD + '#include modp1.b\n' + TAIL)
        for name, text in files.items():
            self.write(os.path.join('split', name), text)
        whole = self.write(os.path.join('whole', 'mod.b'), HEAD + PART1 + PART2 + TAIL)
        self.build(split, '--obj')
        self.build(whole, '--obj')
        self.assertEqual(self.read_bytes(whole[:-2] + '.o'), self.read_bytes(split[:-2] + '.o'))

    def test_header_present_still_links_and_does_not_paste(self):
        self.write('lib.b', LIB_B)
        self.write('lib.h', LIB_H)
        user = self.write('user.b', '#include lib.b\nword f()\n{\n    return libtwice(1);\n}\n')
        self.build(user, '--obj')
        self.assertEqual(self.names(os.path.join(self.tmp, 'user.o'), bof.TAG_NEED), ['LIB'])
        self.assertEqual(self.names(os.path.join(self.tmp, 'user.o'), bof.TAG_GLOBL), ['F_f'])

    def test_ir_of_a_split_source_equals_the_ir_of_one_file(self):
        files = {'modp1.b': PART1, 'modp2.b': '#include lib.b\n' + MAIN, 'lib.b': LIB_B, 'lib.h': LIB_H}
        split, whole = self.split_and_whole(files, PROG_HEAD + HEAD + '#include modp1.b\n#include modp2.b\n')
        self.build(split, '--ir')
        self.build(whole, '--ir')
        self.assertEqual(self.read_bytes(whole[:-2] + '.ir'), self.read_bytes(split[:-2] + '.ir'))

    def test_flat_mode_output_is_unchanged_by_the_split(self):
        files = {'modp1.b': PART1, 'modp2.b': '#include lib.b\n' + MAIN, 'lib.b': LIB_B}
        split = self.write(os.path.join('split', 'mod.b'), PROG_HEAD + HEAD + '#include modp1.b\n#include modp2.b\n')
        for name, text in files.items():
            self.write(os.path.join('split', name), text)
        whole = self.write(os.path.join('whole', 'mod.b'), PROG_HEAD + HEAD + PART1 + LIB_B + MAIN)
        self.build(split)
        self.build(whole)
        self.assertEqual(self.read_bytes(whole[:-2] + '.basm'), self.read_bytes(split[:-2] + '.basm'))

    def test_neither_file_is_an_error_in_ir_mode(self):
        user = self.write('user.b', '#include gone.b\nword f()\n{\n    return 1;\n}\n')
        res = self.bc(user, '--ir')
        self.assertEqual(res.returncode, 1)
        self.assertIn('#include gone.b: neither gone.h nor gone.b found', res.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'user.ir')))

    def test_part_cycle_is_an_error_and_writes_no_object(self):
        cases = {
            'self': {'user.b': '#include user.b\nword f()\n{\n    return 1;\n}\n'},
            'pair': {'user.b': '#include pa.b\n', 'pa.b': '#include pb.b\n', 'pb.b': '#include pa.b\n'},
        }
        for case, files in cases.items():
            with self.subTest(case):
                folder = os.path.join(self.tmp, case)
                for name, text in files.items():
                    self.write(os.path.join(case, name), text)
                res = self.bc(os.path.join(folder, 'user.b'), '--obj')
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn('#include cycle through', res.stderr)
                self.assertFalse(os.path.exists(os.path.join(folder, 'user.o')))


class PartTokenModeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w', encoding='utf8', newline='\n') as f:
            f.write(text)
        return path

    def tokenize_fails(self, name):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            bc.tokenize(os.path.join(self.tmp, name))
        self.assertEqual(1, ctx.exception.code)
        return err.getvalue()

    def test_part_has_its_own_file_and_line_markers_and_no_link(self):
        self.write('mp1.b', '\nx;\n')
        main = self.write('m.b', 'a;\n#include mp1.b\nb;\n')
        toks = decode(bc.tokenize(main))
        self.assertEqual([('FILE', 'M.B'), ('LINE', 10), ('ID', 'a'), ('SYM', ';'),
                          ('FILE', 'MP1.B'), ('LINE', 20), ('ID', 'x'), ('SYM', ';'),
                          ('FILE', 'M.B'), ('LINE', 30), ('ID', 'b'), ('SYM', ';')], toks)

    def test_header_present_still_gives_a_link(self):
        self.write('lib.b', 'z;\n')
        self.write('lib.h', 'y;\n')
        toks = decode(bc.tokenize(self.write('m.b', '#include lib.b\n')))
        self.assertIn(('LINK', 'lib'), toks)
        self.assertIn(('FILE', 'LIB.H'), toks)
        self.assertNotIn(('FILE', 'LIB.B'), toks)

    def test_neither_file_is_an_error(self):
        self.write('m.b', '#include gone.b\n')
        self.assertIn('#include gone.b: neither gone.h nor gone.b found', self.tokenize_fails('m.b'))

    def test_part_cycle_is_an_error(self):
        self.write('pa.b', '#include pb.b\n')
        self.write('pb.b', '#include pa.b\n')
        self.write('m.b', '#include pa.b\n')
        self.assertIn('#include cycle through pa.b', self.tokenize_fails('m.b'))


if __name__ == '__main__':
    unittest.main()
