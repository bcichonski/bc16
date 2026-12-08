"""bc_ir.expand (#131, T3): a small program's `.ir`, expanded to object `.basm` and assembled with `bc81asmc --obj`
under the source's module name, gives the same `.o` bytes as `bc --obj`; plus the `--expand` CLI."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BC_DIR = os.path.normpath(os.path.join(HERE, '..'))
BC = os.path.join(BC_DIR, 'bc.py')
BC_IR = os.path.join(BC_DIR, 'bc_ir.py')
ASMC = os.path.normpath(os.path.join(HERE, '..', '..', 'bc81asmc', 'bc81asmc.py'))
BDOS = os.path.normpath(os.path.join(HERE, '..', '..', 'bdos'))
if BC_DIR not in sys.path:
    sys.path.append(BC_DIR)

import bc_ir
from bc_ir import IrFormatError


def run(args):
    return subprocess.run([sys.executable] + args, stdin=subprocess.DEVNULL, capture_output=True, text=True)


def big_function(words):
    decls = ''.join('word v{0}; '.format(i) for i in range(words))
    return ('word f(word n) {{ {0}v0 <- n; v{1} <- n; return v0; }}\n').format(decls, words - 1)


class IrExpandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='irexpand')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def objects(self, source, name='prog'):
        '''(bc --obj's .o, the .o of the expanded bc --ir, the expanded text) of `source`.'''
        path = os.path.join(self.tmp, name + '.b')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(source)
        result = run([BC, '--obj', path])
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run([BC, '--ir', path])
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(self.tmp, name + '.ir'), 'rb') as handle:
            text = bc_ir.expand(handle.read())
        folder = os.path.join(self.tmp, 'expanded')
        os.makedirs(folder, exist_ok=True)
        basm = os.path.join(folder, name + '.basm')
        with open(basm, 'w', encoding='utf-8') as handle:
            handle.write(text)
        result = run([ASMC, '--obj', basm])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr + text)
        with open(os.path.join(self.tmp, name + '.o'), 'rb') as handle:
            expected = handle.read()
        with open(os.path.join(folder, name + '.o'), 'rb') as handle:
            actual = handle.read()
        return expected, actual, text

    def assertSameObject(self, source, name='prog'):
        expected, actual, text = self.objects(source, name)
        self.assertEqual(expected, actual, text)
        return text

    def test_main_with_heap_and_code(self):
        text = self.assertSameObject('#code 0x6000\n#heap 0x3000\nword main() { word a; a <- 3; return a + 1; }\n')
        self.assertIn('.global F_main', text)
        self.assertIn('.global sys_stackhead', text)
        self.assertIn('#heap 0x3000', text)

    def test_library_without_main(self):
        text = self.assertSameObject('word add(word a, word b) { return a + b; }\n'
                                     'word twice(word a) { return add(a, a); }\n', 'lib')
        self.assertNotIn('sys_stackhead', text)
        self.assertIn('.global F_twice', text)

    def test_prototype_only_functions_are_externs_in_declaration_order(self):
        text = self.assertSameObject('#heap 0x3000\nword zeta(word s);\nword puts(word s);\nword unused(word x);\n'
                                     'word main() { puts("hi"); zeta(1); return 0; }\n')
        self.assertLess(text.index('.extern F_zeta'), text.index('.extern F_puts'))
        self.assertLess(text.index('.extern F_puts'), text.index('.extern F_unused'))
        self.assertLess(text.index('.extern F_unused'), text.index('.extern poke16'))

    def test_raw_asm_names_hi_lo(self):
        self.assertSameObject('#heap 0x3000\nword g() { return 1; }\n'
                              'word main() { asm 0xea, :F_g, hi(:ext_tab), lo(:ext_tab), :F_main; return g(); }\n')

    def test_strings_short_long_and_in_dsdi(self):
        long = 'x' * 254
        self.assertSameObject('#heap 0x3000\nword puts(word s);\n'
                              'word main() {{ puts("a"); puts("{0}"); return "b" + (1 + "d"); }}\n'
                              'word other() {{ puts("c"); return 0; }}\n'.format(long))

    def test_long_offset_variables(self):
        self.assertSameObject('#heap 0x3000\n' + big_function(70) + 'word main() { f(1); return 0; }\n')

    def test_nested_call_and_control_flow(self):
        self.assertSameObject('#heap 0x3000\nword f(word a, word b) { return a - b; }\n'
                              'word g(word a) { while (a > 2) { if (a = 5) { return 1; } else { a <- a - 1; } } '
                              'return a; }\n'
                              'word main() { return f(g(1), f(2, g(3))) / 7 % f(1, 1); }\n')

    def test_library_with_link_and_globals_kept(self):
        shutil.copy(os.path.join(BDOS, 'std.h'), self.tmp)
        self.assertSameObject('#include std.b\nword mine(word a) { return a; }\n', 'withlink')

    def test_expand_rejects_op_outside_a_function(self):
        with self.assertRaises(IrFormatError):
            bc_ir.expand(bc_ir.encode([('RET', ())]))

    def test_expand_rejects_unclosed_function(self):
        with self.assertRaises(IrFormatError):
            bc_ir.expand(bc_ir.encode([('SYM', ('f',)), ('FUNC', (0, 1))]))

    def test_expand_rejects_undeclared_symbol(self):
        with self.assertRaises(IrFormatError):
            bc_ir.expand(bc_ir.encode([('FUNC', (0, 1)), ('ENDF', ())]))

    def test_cli_expand_writes_basm_beside_the_ir(self):
        path = os.path.join(self.tmp, 'p.b')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('#heap 0x3000\nword main() { return 0; }\n')
        self.assertEqual(run([BC, '--ir', path]).returncode, 0)
        irfile = os.path.join(self.tmp, 'p.ir')
        result = run([BC_IR, '--expand', irfile])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('p.ir.basm', result.stdout)
        with open(irfile, 'rb') as handle:
            data = handle.read()
        with open(irfile + '.basm', encoding='utf-8') as handle:
            self.assertEqual(handle.read(), bc_ir.expand(data, 'p.ir'))

    def test_cli_expand_bad_file_exit_1(self):
        bad = os.path.join(self.tmp, 'bad.ir')
        with open(bad, 'wb') as handle:
            handle.write(b'XX')
        result = run([BC_IR, '--expand', bad])
        self.assertEqual(result.returncode, 1)
        self.assertIn('bad header', result.stderr)
        self.assertFalse(os.path.exists(bad + '.basm'))

    def test_cli_needs_dump_or_expand(self):
        self.assertEqual(run([BC_IR]).returncode, 2)
        self.assertEqual(run([BC_IR, '--dump', 'a.ir', '--expand', 'a.ir']).returncode, 2)


if __name__ == '__main__':
    unittest.main()
