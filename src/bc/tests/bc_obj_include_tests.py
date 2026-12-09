"""bc --obj include rule (#126, C13): `#include X.b` reads X.h and links X.o instead of pasting the body."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
BC = os.path.join(SRC, 'bc', 'bc.py')
ASMC = os.path.join(SRC, 'bc81asmc', 'bc81asmc.py')
RUNTIME = os.path.join(SRC, 'bc', 'runtime.basm')
if SRC not in sys.path:
    sys.path.append(SRC)

import blink
import bof

LIB = """word libtwice(word v)
{
    return v + v;
}
word libunused()
{
    return 7;
}
"""
LIB_H = """word libtwice(word v);
word libunused();
"""
MID_B = """word midfn(word v)
{
    return libtwice(v);
}
"""
MID_H = """#include lib.b
word midfn(word v);
"""
OTHER = """#include lib.b
word otherfn(word a)
{
    return libtwice(a);
}
"""
PROG = """#code 0x6000
#heap 0xf000
#include lib.b
#link other
word otherfn(word a);
byte main()
{
    word r;
    r <- libtwice(otherfn(2));
}
"""


class ObjIncludeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), 'w', encoding='utf8', newline='\n') as f:
            f.write(text)

    def run_py(self, *args):
        return subprocess.run([sys.executable] + list(args), cwd=self.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def bc(self, name, *flags, source=None):
        if source is not None:
            self.write(name + '.b', source)
        return self.run_py(BC, *flags, name + '.b')

    def bc_obj(self, name, source=None):
        res = self.bc(name, '--obj', source=source)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def records(self, name):
        with open(os.path.join(self.tmp, name + '.o'), 'rb') as f:
            return bof.read_records(f.read())

    def names(self, name, tag):
        return [r.fields['name'] for r in self.records(name) if r.tag == tag]

    def basm(self, name):
        with open(os.path.join(self.tmp, name + '.obj.basm'), encoding='utf8') as f:
            return f.read()

    def test_include_b_reads_the_header_and_links_the_library(self):
        self.write('lib.b', LIB)
        self.write('lib.h', LIB_H)
        self.bc_obj('other', OTHER)
        self.assertIn('F_libtwice', self.names('other', bof.TAG_EXTRN))
        self.assertEqual(self.names('other', bof.TAG_NEED), ['LIB'])
        self.assertEqual(self.names('other', bof.TAG_SECTSTAT), ['F_otherfn'])
        self.assertNotIn('F_libtwice:', self.basm('other'))

    def test_header_include_inside_a_header_links_at_any_depth(self):
        self.write('lib.b', LIB)
        self.write('lib.h', LIB_H)
        self.write('mid.b', MID_B)
        self.write('mid.h', MID_H)
        self.bc_obj('user', '#include mid.b\nword userfn()\n{\n    return midfn(1);\n}\n')
        self.assertEqual(self.names('user', bof.TAG_NEED), ['MID', 'LIB'])
        self.assertEqual(self.names('user', bof.TAG_SECTSTAT), ['F_userfn'])

    def test_repeated_include_gives_one_need(self):
        self.write('lib.b', LIB)
        self.write('lib.h', LIB_H)
        self.bc_obj('user', '#include lib.b\n#include lib.b\nword f()\n{\n    return libtwice(1);\n}\n')
        self.assertEqual(self.names('user', bof.TAG_NEED), ['LIB'])

    def test_explicit_and_implicit_links_are_in_first_seen_order_without_repeats(self):
        for name in ('lib', 'mid'):
            self.write(name + '.h', 'word %sfn();\n' % name)
            self.write(name + '.b', 'word %sfn()\n{\n    return 1;\n}\n' % name)
        self.bc_obj('user', '#link zeta\n#include mid.b\n#link lib\n#include lib.b\n#link mid\n#link alpha\n'
                            'word f()\n{\n    return midfn();\n}\n')
        self.assertEqual(self.names('user', bof.TAG_NEED), ['ZETA', 'MID', 'LIB', 'ALPHA'])

    def test_missing_header_is_an_error_and_writes_no_object(self):
        # C31: a headerless lib.b is a part now; the error is for neither lib.h nor lib.b
        res = self.bc('user', '--obj', source='#include lib.b\nword f()\n{\n    return 1;\n}\n')
        self.assertEqual(res.returncode, 1)
        self.assertIn('object mode: #include lib.b: neither lib.h nor lib.b found', res.stderr)
        for name in ('user.o', 'user.obj.basm'):
            self.assertFalse(os.path.exists(os.path.join(self.tmp, name)), name)

    def test_flat_mode_still_pastes_the_body(self):
        self.write('lib.b', LIB)
        res = self.bc('user', source='#code 0x6000\n#heap 0xf000\n#include lib.b\n'
                                     'byte main()\n{\n    word r;\n    r <- libtwice(2);\n}\n')
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(os.path.join(self.tmp, 'user.basm'), encoding='utf8') as f:
            self.assertIn('FLIBTWICE0001:', f.read())

    def test_flat_mode_does_not_need_the_header(self):
        self.write('lib.b', LIB)
        res = self.bc('user', source='#heap 0xf000\n#include lib.b\nbyte main()\n{\n    libtwice(1);\n}\n')
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_a_library_compiled_as_the_main_file_exports_its_functions(self):
        self.write('lib.h', LIB_H)
        self.bc_obj('lib', LIB)
        self.assertEqual(self.names('lib', bof.TAG_GLOBL), ['F_libtwice', 'F_libunused'])
        self.assertEqual(self.names('lib', bof.TAG_SECTSTAT), ['F_libtwice', 'F_libunused'])

    def test_main_file_body_is_never_replaced_by_its_header(self):
        self.write('lib.h', LIB_H)
        self.bc_obj('lib', '#include lib.h\n' + LIB)
        self.assertEqual(self.names('lib', bof.TAG_GLOBL), ['F_libtwice', 'F_libunused'])
        self.assertEqual(self.names('lib', bof.TAG_NEED), [])

    def test_two_modules_including_one_library_link_to_one_copy_of_each_function(self):
        self.write('lib.h', LIB_H)
        self.bc_obj('lib', LIB)
        self.bc_obj('other', OTHER)
        self.bc_obj('prog', PROG)
        shutil.copy(RUNTIME, os.path.join(self.tmp, 'runtime.basm'))
        res = self.run_py(ASMC, '--obj', 'runtime.basm')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        link = blink.link_layout(os.path.join(self.tmp, 'prog'), self.tmp)
        self.assertEqual(link.errors, [])
        kept = [s.name for s in link.kept]
        self.assertEqual(kept.count('F_libtwice'), 1, kept)
        self.assertEqual(kept.count('F_otherfn'), 1, kept)
        self.assertNotIn('F_libunused', kept)


if __name__ == '__main__':
    unittest.main()
