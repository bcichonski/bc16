"""Host `bc` targets the bc8186 (#301 T3): the bc8186 template set of the shipped build.

`bc.py` (flat and `--obj`) and `bc_ir.expand` emit bc8186 code: a variable access with |offset| <= 127 is one short
frame instruction (`#[xsxi±0xHH]`, E3), from 128 it keeps the bc8183 long runtime form (M5, D-2); `ENTER`/`LEAVE`
keep the one template (the runtime's head moves set `xsxi`, D-3); the object entry stub and the flat main entry set
`xsxi` (E6) and push nothing; no `#link rt8186`; there is no `--cpu`. The recorded IR does not depend on the CPU, and
the Python API keeps the bc8183 reference set as its default (D-6). Linked and flat programs run on an in-process
bc8186 CPU (no ROM, no bdos). Nothing is printed.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import bc
import bc_ir
from bc_grammar import program
from tests.bc_tok_corpus_tests import BDOS, LIBRARIES, PROGRAMS

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, '..', '..'))
BC = os.path.join(SRC, 'bc', 'bc.py')
BC_IR = os.path.join(SRC, 'bc', 'bc_ir.py')
ASM_DIR = os.path.join(SRC, 'bc81asmc')
ASMC = os.path.join(ASM_DIR, 'bc81asmc.py')
BLINK = os.path.join(SRC, 'blink.py')
RUNTIME = os.path.join(SRC, 'bc', 'runtime.basm')
BC8183 = bc_ir.CPU_BC8183
BC8186 = bc_ir.CPU_BC8186

MEMSIZE = 0x10000
CODE = 0x6000
DRIVER_AT = 0x0100

# in-process assembly (flat): (start, bytes, labels)
ASSEMBLE = ('import contextlib, io, json, sys, bc81asmc\n'
            'text = open(sys.argv[1], encoding="utf8", newline="").read()\n'
            'with contextlib.redirect_stdout(io.StringIO()):\n'
            '    context = bc81asmc.assemble_text(text, sys.argv[1], cpu=sys.argv[2])\n'
            'sys.stdout.write(json.dumps([context.startaddr, bytes(context.bytes).hex(), context.label_addresses]))\n')

# recursion with arguments and locals, calls nested in argument lists, byte variables, and a frame over 127 bytes
# whose far variables (offsets from 128) take the long runtime form
PROGRAM = '''#code 0x6000
#heap 0xf000
word sum(word n, byte k)
{
    word r;
    byte b;
    b <- k;
    if (n = 0)
    {
        return b;
    }
    r <- sum(n - 1, k) + n;
    return r;
}
word add3(word x, word y, byte z)
{
    word t;
    t <- x + y;
    return t + z;
}
word big(word v, byte c)
{
''' + ''.join('    word w{0};\n'.format(i) for i in range(70)) + '''    byte e;
    w0 <- v;
    e <- c;
    w69 <- w0 + 3;
    w35 <- w69 + w0;
    return w35 + e;
}
word main()
{
    word a;
    a <- sum(10, 2);
    a <- a + add3(add3(1, 2, 3), add3(sum(3, 1), 5, 6), 7);
    return a + big(100, 4);
}
'''
# sum(10, 2) = 2 + 55; add3(1,2,3) = 6, sum(3,1) = 7, add3(7,5,6) = 18, add3(6,18,7) = 31; big(100, 4) = 203 + 4
PROGRAM_RESULT = 57 + 31 + 207


def quiet_compile(source, cpu, obj=True, defaultdir='.'):
    '''(.basm text, Context) of an in-process compile for `cpu` (object mode by default).'''
    saved = (bc.codeSegment, bc.heapSegment, bc.codeLimit, list(bc.linkNames))
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            text = bc.preprocess(source, False, defaultdir, obj=obj)
            output = bc.compile(program.parse(text), False, obj=obj, cpu=cpu)
    finally:
        bc.codeSegment, bc.heapSegment, bc.codeLimit, bc.linkNames[:] = saved
    return output, bc.lastContext


def code_lines(text):
    '''The instruction lines of a code text: stripped, comments and blank lines dropped.'''
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith(';')]


def section(text, label):
    '''The code lines of `.sect label` in an object .basm.'''
    lines = text.splitlines()
    start = lines.index('.sect ' + label) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith('.sect ')), len(lines))
    return code_lines('\n'.join(lines[start:end]))


def run_py(cwd, *args):
    return subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)


def referenced(text):
    return set(re.findall(r':([A-Za-z_][A-Za-z0-9_]*)', text))


class TemplateTests(unittest.TestCase):
    def render(self, name, *payload):
        return code_lines(bc_ir.render(name, payload, cpu=BC8186))

    def long_form(self, routine, offset):
        return ['mov ds, 0x{0:02x}'.format(abs(offset) >> 8), 'mov di, 0x{0:02x}'.format(abs(offset) & 0xff),
                'mov a, 0x01' if offset < 0 else 'xor a', 'cal :' + routine]

    def test_short_offsets_are_one_frame_instruction(self):
        for offset, operand in ((0, '#[xsxi+0x00]'), (1, '#[xsxi+0x01]'), (-1, '#[xsxi-0x01]'),
                                (127, '#[xsxi+0x7f]'), (-127, '#[xsxi-0x7f]')):
            with self.subTest(offset=offset):
                self.assertEqual(self.render('LDVW', offset), ['mov csci, ' + operand])
                self.assertEqual(self.render('LDVB', offset), ['mov ci, ' + operand, 'mov cs, 0x00'])
                self.assertEqual(self.render('STVW', offset), ['mov {0}, csci'.format(operand)])
                self.assertEqual(self.render('STVB', offset), ['mov {0}, ci'.format(operand)])

    def test_offsets_from_128_keep_the_bc8183_long_runtime_form(self):
        for offset in (128, -128, 0x140, -0x140):
            for name, routine in (('LDVW', 'stackvarget16'), ('LDVB', 'stackvarget8'),
                                  ('STVW', 'stackvarset16'), ('STVB', 'stackvarset8')):
                with self.subTest(offset=offset, op=name):
                    self.assertEqual(self.render(name, offset), self.long_form(routine, offset))
                    self.assertEqual(bc_ir.render(name, (offset,), cpu=BC8186), bc_ir.render(name, (offset,)))

    def test_the_long_form_starts_at_127_on_the_bc8183_and_128_on_the_bc8186(self):
        self.assertFalse(bc_ir.is_long_offset(127, BC8186))
        self.assertFalse(bc_ir.is_long_offset(-127, BC8186))
        self.assertTrue(bc_ir.is_long_offset(128, BC8186))
        self.assertTrue(bc_ir.is_long_offset(-128, BC8186))
        self.assertFalse(bc_ir.is_long_offset(126, BC8183))
        self.assertTrue(bc_ir.is_long_offset(127, BC8183))

    def test_a_short_frame_operand_beyond_127_is_an_error(self):
        for offset in (128, -128):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                bc_ir.frame_operand(offset)

    def test_no_variable_access_calls_the_runtime_for_short_offsets(self):
        for offset in range(-127, 128):
            for name in ('LDVW', 'LDVB', 'STVW', 'STVB'):
                self.assertNotIn('cal ', bc_ir.render(name, (offset,), cpu=BC8186))

    def test_enter_and_leave_keep_the_one_template(self):
        for n in (0, 6, bc_ir.SHORT_MOVE_LIMIT - 1, bc_ir.SHORT_MOVE_LIMIT, 0x8c):
            for name in ('ENTER', 'LEAVE'):
                with self.subTest(n=n, op=name):
                    self.assertEqual(bc_ir.render(name, (n,), cpu=BC8186), bc_ir.render(name, (n,)))
        self.assertEqual(self.render('ENTER', 6), ['mov a, 0x06', 'cal :stackheadrll8'])

    def test_every_other_op_keeps_its_bc8183_template(self):
        samples = {'u16': 0x1234, 's16': -3, 'u8': 1, 'name': 'x', 'sym': 0, 'label': 0, 'str': b'ab',
                   'items': ((0, 1),)}
        self.assertEqual(set(bc_ir.BC8186_TEMPLATES), {'LDVB', 'LDVW', 'STVB', 'STVW'})
        for name, op in bc_ir.OPS.items():
            if name in bc_ir.BC8186_TEMPLATES:
                continue
            payload = tuple(samples[kind] for kind in op.payload)
            with self.subTest(op=name):
                self.assertEqual(bc_ir.render(name, payload, 'R', cpu=BC8186), bc_ir.render(name, payload, 'R'))

    def test_the_api_default_is_the_bc8183_reference_set(self):
        self.assertEqual(bc_ir.render('LDVW', (-2,)), bc_ir.render('LDVW', (-2,), cpu=BC8183))
        self.assertNotIn('xsxi', bc_ir.render('LDVW', (-2,)))
        self.assertEqual(bc_ir.TARGET_CPU, BC8186)

    def test_an_unknown_cpu_is_an_error(self):
        with self.assertRaises(ValueError):
            bc_ir.render('RET', cpu='bc9999')


CONSTANT_PROGRAM = """#code 0x6000
#heap 0xf000
word v(word fmt) *** { return fmt; }
word main()
{
    byte b;
    word w;
    w <- 0x1234;
    b <- 0xabcd;
    v(7, 0x1234);
    return w + b;
}
"""


class ConstantStoreTests(unittest.TestCase):
    def assert_templates(self, ops, expected):
        context = bc.Context(cpu=BC8186)
        for name, payload in ops:
            context.op(name, *payload, ref='__irL0' if name == 'LABEL' else None)
        self.assertEqual(context.ir_loose, ops)
        self.assertEqual(code_lines(context.basm), expected)
        data = bc_ir.encode([('SYM', ('x',)), ('FUNC', (0, 1))] + ops + [('ENDF', ())])
        self.assertEqual(section(bc_ir.expand(data), 'F_x'), ['F_x:'] + expected)

    def test_short_constant_stores_select_width_by_store_op(self):
        for offset, operand in ((0, '+0x00'), (1, '+0x01'), (-1, '-0x01'), (127, '+0x7f'), (-127, '-0x7f')):
            for name, value, immediate in (('STVB', 0xabcd, '0xcd'), ('STVW', 7, '0x0007')):
                with self.subTest(offset=offset, op=name):
                    self.assert_templates([('LDC', (value,)), (name, (offset,))],
                                          ['mov #[xsxi{0}], {1}'.format(operand, immediate)])

    def test_far_constant_stores_keep_the_load_and_runtime_call(self):
        for offset in (-128, 128):
            for name, routine in (('STVB', 'stackvarset8'), ('STVW', 'stackvarset16')):
                with self.subTest(offset=offset, op=name):
                    self.assert_templates([('LDC', (0x1234,)), (name, (offset,))],
                                          ['mov cs, 0x12', 'mov ci, 0x34', 'mov ds, 0x00', 'mov di, 0x80',
                                           'mov a, 0x01' if offset < 0 else 'xor a', 'cal :' + routine])

    def test_label_empty_template_and_computation_break_adjacency(self):
        for op, lines in ((('LABEL', (0,)), ['__irL0:']), (('ENTER', (0,)), []), (('INV', ()), ['not csci'])):
            with self.subTest(op=op):
                self.assert_templates([('LDC', (1,)), op, ('STVW', (-2,))],
                                      ['mov cs, 0x00', 'mov ci, 0x01'] + lines + ['mov #[xsxi-0x02], csci'])

    def test_comments_survive_fusion_but_host_assembly_prevents_it(self):
        context = bc.Context(cpu=BC8186)
        context.op('LDC', 1)
        context.emit('\n; comment')
        context.op('STVW', 0)
        self.assertIn('; comment\n', context.basm)
        context.op('LDC', 2)
        context.emit_host('\n                not csci')
        context.op('STVW', 1)
        self.assertEqual(code_lines(context.basm), [
            'mov #[xsxi+0x00], 0x0001', 'mov cs, 0x00', 'mov ci, 0x02', 'not csci', 'mov #[xsxi+0x01], csci'])

    def test_assignments_variadic_count_and_arguments_keep_the_reference_ir(self):
        text, context = quiet_compile(CONSTANT_PROGRAM, BC8186)
        old, reference = quiet_compile(CONSTANT_PROGRAM, BC8183)
        self.assertEqual(bc_ir.encode_context(context), bc_ir.encode_context(reference))
        lines = section(text, 'F_main')
        call = lines.index('cal :F_v')
        self.assertEqual(lines[call-5:call], [
            'mov #[xsxi-0x02], 0x1234', 'mov #[xsxi-0x03], 0xcd',
            'mov #[xsxi+0x00], 0x0002', 'mov #[xsxi+0x02], 0x0007', 'mov #[xsxi+0x04], 0x1234'])
        lines = section(old, 'F_main')
        call = lines.index('cal :F_v')
        self.assertEqual(lines[call-18:call], [
            'mov cs, 0x12', 'mov ci, 0x34', 'mov a, 0x82', 'cal :stackvar8st16',
            'mov cs, 0xab', 'mov ci, 0xcd', 'mov a, 0x83', 'cal :stackvar8st8',
            'mov cs, 0x00', 'mov ci, 0x02', 'cal :vs16_0',
            'mov cs, 0x00', 'mov ci, 0x07', 'cal :vs16_2',
            'mov cs, 0x12', 'mov ci, 0x34', 'mov a, 0x04', 'cal :stackvar8st16'])


class ProgramTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.context = quiet_compile(PROGRAM, BC8186)
        cls.old_text, cls.old_context = quiet_compile(PROGRAM, BC8183)

    def test_short_accesses_are_frame_instructions_and_far_ones_the_long_form(self):
        refs = referenced(self.text)
        for name in refs:
            self.assertFalse(name.startswith(('stackvar8', 'vg', 'vs')), name)
        add3 = section(self.text, 'F_add3')
        # frame F = 7: x at -7, y at -5, z at -3, t at -2
        self.assertIn('mov csci, #[xsxi-0x07]', add3)
        self.assertIn('mov csci, #[xsxi-0x05]', add3)
        self.assertIn('mov #[xsxi-0x02], csci', add3)
        self.assertIn('mov ci, #[xsxi-0x03]', add3)
        self.assertFalse([line for line in add3 if line.startswith('cal :stackvar')])
        big = section(self.text, 'F_big')
        # v at -144, c at -142 (arguments), w0 at -141: the long form; e at -1, w69 at -3: frame instructions
        self.assertIn('cal :stackvarget16', big)
        self.assertIn('cal :stackvarset16', big)
        self.assertIn('cal :stackvarget8', big)
        self.assertIn('mov #[xsxi-0x01], ci', big)
        self.assertIn('mov ci, #[xsxi-0x01]', big)
        self.assertFalse([line for line in big if re.search(r'#\[xsxi[+-]0x[0-9a-f]{4}\]', line)])

    def test_the_frame_moves_are_the_runtime_head_moves(self):
        refs = referenced(self.text)
        self.assertIn('stackheadrll8', refs)
        self.assertIn('stackheadroll', refs)
        self.assertFalse({'fhrll8', 'fhroll'} & refs)

    def test_the_object_links_no_rt8186(self):
        self.assertFalse([line for line in self.text.splitlines() if line.startswith('#link')])
        self.assertNotIn('rt8186', self.text.lower())

    def test_the_object_entry_sets_xsxi_and_pushes_nothing(self):
        main = section(self.text, 'F_main')
        entry = main[:main.index('F_main:')]
        start = entry.index('mov csci, :__end')
        self.assertEqual(entry[start + 1], 'mov xsxi, csci')
        self.assertFalse([line for line in entry if line.startswith(('psh', 'pop'))])
        old_main = section(self.old_text, 'F_main')
        old_entry = old_main[:old_main.index('F_main:')]
        self.assertEqual([line for line in entry if line != 'mov xsxi, csci'], old_entry)

    def test_the_flat_main_entry_sets_xsxi_after_the_head_is_computed(self):
        flat, _ = quiet_compile(PROGRAM, BC8186, obj=False)
        old_flat, _ = quiet_compile(PROGRAM, BC8183, obj=False)
        lines = code_lines(flat)
        at = lines.index('add csci, dsdi')
        self.assertEqual(lines[at + 1], 'mov xsxi, csci')
        self.assertEqual(lines[at + 2:at + 4], ['mov dsdi, :sys_stackhead', 'cal :poke16'])
        # the rest of the entry is the bc8183 one: only the xsxi line is added, and nothing is pushed
        entry = lines[:lines.index('ret')]
        old_lines = code_lines(old_flat)
        self.assertEqual([line for line in entry if line != 'mov xsxi, csci'],
                         old_lines[:old_lines.index('ret')])
        self.assertFalse([line for line in entry if line.startswith(('psh', 'pop'))])

    def test_the_recorded_ops_do_not_depend_on_the_cpu(self):
        self.assertEqual(self.context.ir_functions, self.old_context.ir_functions)
        self.assertEqual(bc_ir.encode_context(self.context), bc_ir.encode_context(self.old_context))


class CorpusIrTests(unittest.TestCase):
    '''The bdos programs and libraries: the bc8186 compile records the IR of the bc8183 reference set.'''

    def test_the_ir_of_every_corpus_source_is_the_reference_ir(self):
        for name in PROGRAMS + LIBRARIES:
            with open(os.path.join(BDOS, name + '.b'), encoding='utf8') as handle:
                source = handle.read()
            with self.subTest(source=name):
                new_text, new = quiet_compile(source, BC8186, defaultdir=BDOS)
                _, old = quiet_compile(source, BC8183, defaultdir=BDOS)
                self.assertEqual(bc_ir.encode_context(new), bc_ir.encode_context(old))
                self.assertNotIn('stackvar8', new_text)


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='bc8186cli')
        cls.tmp = cls._tmp.name
        for path in os.listdir(BDOS):
            if path.endswith(('.b', '.h')):
                shutil.copy(os.path.join(BDOS, path), cls.tmp)
        with open(os.path.join(cls.tmp, 'prog.b'), 'w', encoding='utf8', newline='\n') as handle:
            handle.write(PROGRAM)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def bc(self, *args):
        return run_py(self.tmp, BC, *args)

    def read(self, name, mode='rb'):
        with open(os.path.join(self.tmp, name), mode) as handle:
            return handle.read()

    def test_cpu_is_a_usage_error(self):
        for cpu in (BC8183, BC8186):
            with self.subTest(cpu=cpu):
                res = self.bc('--cpu', cpu, '--obj', 'cat.b')
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn('unrecognized arguments', res.stderr)
        res = self.bc('--help')
        self.assertEqual(res.returncode, 0)
        self.assertNotIn('--cpu', res.stdout)

    def test_the_object_is_bc8186_code(self):
        res = self.bc('--obj', 'prog.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = self.read('prog.obj.basm', 'r')
        self.assertEqual(text.split('\n', 1)[1], quiet_compile(PROGRAM, BC8186)[0])
        self.assertIn('mov xsxi, csci', text)
        dump = run_py(self.tmp, ASMC, '--dump', 'prog.o')
        self.assertEqual(dump.returncode, 0, dump.stdout + dump.stderr)
        self.assertNotIn("'stackvar8", dump.stdout)
        self.assertNotIn('LINK', dump.stdout)

    def test_the_flat_build_is_bc8186_code_and_assembles_for_the_bc8186_only(self):
        res = self.bc('prog.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = self.read('prog.basm', 'r')
        self.assertIn('#[xsxi', text)
        self.assertIn('mov xsxi, csci', text)
        for cpu, code in ((BC8186, 0), (BC8183, 1)):
            with self.subTest(cpu=cpu), tempfile.TemporaryDirectory() as tmp:
                shutil.copy(os.path.join(self.tmp, 'prog.basm'), tmp)
                res = run_py(tmp, ASMC, '--cpu', cpu, 'prog.basm')
                self.assertEqual(res.returncode, code, res.stdout + res.stderr)

    def test_the_ir_is_the_reference_ir(self):
        res = self.bc('--ir', 'prog.b')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        _, context = quiet_compile(PROGRAM, BC8183)
        self.assertEqual(self.read('prog.ir'), bc_ir.encode_context(context))

    def test_expanded_constant_stores_assemble_to_the_bytes_of_bc_obj(self):
        with open(os.path.join(self.tmp, 'stores.b'), 'w', encoding='utf8') as handle:
            handle.write(CONSTANT_PROGRAM)
        for option in ('--obj', '--ir'):
            res = self.bc(option, 'stores.b')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        expanded = bc_ir.expand(self.read('stores.ir'))
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'stores.basm'), 'w', encoding='utf8') as handle:
                handle.write(expanded)
            res = run_py(tmp, ASMC, '--obj', 'stores.basm')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            with open(os.path.join(tmp, 'stores.o'), 'rb') as handle:
                self.assertEqual(handle.read(), self.read('stores.o'))

    def test_expand_assembles_to_the_bytes_of_bc_obj(self):
        for args in (('--obj', 'prog.b'), ('--ir', 'prog.b')):
            res = self.bc(*args)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = bc_ir.expand(self.read('prog.ir'), 'prog.ir')
        self.assertIn('#[xsxi', text)
        self.assertIn('mov xsxi, csci', text)
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'prog.basm'), 'w', encoding='utf8', newline='\n') as handle:
                handle.write(text)
            res = run_py(tmp, ASMC, '--obj', 'prog.basm')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            with open(os.path.join(tmp, 'prog.o'), 'rb') as handle:
                self.assertEqual(handle.read(), self.read('prog.o'))


class RunTests(unittest.TestCase):
    '''A linked and a flat bc8186 program on an in-process bc8186 CPU (no ROM, no bdos).'''

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='bc8186run')
        cls.tmp = cls._tmp.name
        shutil.copy(RUNTIME, cls.tmp)
        res = run_py(cls.tmp, ASMC, '--obj', 'runtime.basm')
        assert res.returncode == 0, res.stdout + res.stderr
        with open(os.path.join(cls.tmp, 'prog.b'), 'w', encoding='utf8', newline='\n') as handle:
            handle.write(PROGRAM)
        for args in (('--obj', 'prog.b'), ('prog.b',)):
            res = run_py(cls.tmp, BC, *args)
            assert res.returncode == 0, res.stdout + res.stderr
        res = run_py(cls.tmp, BLINK, 'prog', '--lib', cls.tmp, '--map', 'prog.map')
        assert res.returncode == 0, res.stdout + res.stderr
        with open(os.path.join(cls.tmp, 'prog.prg'), 'rb') as handle:
            image = handle.read()
        with open(os.path.join(cls.tmp, 'prog.map'), encoding='utf8') as handle:
            labels = {parts[2]: int(parts[0], 16) for parts in (line.split() for line in handle)
                      if len(parts) == 3 and not parts[0].startswith(';')}
        cls.linked = (CODE, image, labels)
        cls.flat = cls.assemble(os.path.join(cls.tmp, 'prog.basm'))
        driver = os.path.join(cls.tmp, 'driver.basm')
        with open(driver, 'w', encoding='utf8', newline='') as handle:
            handle.write('.org 0x{0:04x}\n.def prog, 0x{1:04x}\nrun_prog: cal :prog\n        kil\n'.format(
                DRIVER_AT, CODE))
        cls.driver = cls.assemble(driver)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @staticmethod
    def assemble(path):
        res = subprocess.run([sys.executable, '-c', ASSEMBLE, path, BC8186], cwd=ASM_DIR,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True)
        assert res.returncode == 0, res.stdout + res.stderr
        start, data, labels = json.loads(res.stdout)
        return start, bytes.fromhex(data), labels

    def pair(self, machine, high, low):
        return machine.regs[high].get() << 8 | machine.regs[low].get()

    def run_image(self, built):
        from bc64 import bc64_env, bc64_mem, bc818x_cpu
        from bc64.bc818x_cpu import Bc818x
        start, image, labels = built
        self.assertEqual(start, CODE)
        mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
        driver_start, driver, driver_labels = self.driver
        for base, chunk in ((start, image), (driver_start, driver)):
            for i, value in enumerate(chunk):
                mem.write_byte(base + i, value)
        machine = bc818x_cpu.Bc818x(mem, None, False, cpu=BC8186)
        machine.pc.set(driver_labels['run_prog'])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            machine.run()
        self.assertEqual(err.getvalue(), '')
        cell = labels['sys_stackhead']
        head = mem.read_byte(cell) << 8 | mem.read_byte(cell + 1)
        return self.pair(machine, Bc818x.CS, Bc818x.CI), head, self.pair(machine, Bc818x.XS, Bc818x.XI)

    def test_constant_byte_store_preserves_adjacent_word_in_linked_and_flat_code(self):
        with open(os.path.join(self.tmp, 'stores.b'), 'w', encoding='utf8') as handle:
            handle.write(CONSTANT_PROGRAM)
        for args in (('--obj', 'stores.b'), ('stores.b',)):
            res = run_py(self.tmp, BC, *args)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for path in ('stores.basm', 'stores.obj.basm'):
            with open(os.path.join(self.tmp, path), encoding='utf8') as handle:
                self.assertIn('mov #[xsxi-0x03], 0xcd', handle.read())
        flat = self.assemble(os.path.join(self.tmp, 'stores.basm'))
        self.assertEqual(self.run_image(flat)[0], 0x1234 + 0xcd)
        res = run_py(self.tmp, BLINK, 'stores', '--lib', self.tmp, '--map', 'stores.map')
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with open(os.path.join(self.tmp, 'stores.prg'), 'rb') as handle:
            image = handle.read()
        with open(os.path.join(self.tmp, 'stores.map'), encoding='utf8') as handle:
            labels = {parts[2]: int(parts[0], 16) for parts in (line.split() for line in handle)
                      if len(parts) == 3 and not parts[0].startswith(';')}
        self.assertEqual(self.run_image((CODE, image, labels))[0], 0x1234 + 0xcd)
    def test_the_linked_program_computes_the_expected_value(self):
        result, head, xsxi = self.run_image(self.linked)
        self.assertEqual(result, PROGRAM_RESULT)
        # every frame is given back: the head is __end again, and xsxi mirrors it
        self.assertEqual(head, self.linked[2]['__end'])
        self.assertEqual(xsxi, head)

    def test_the_flat_program_computes_the_expected_value(self):
        result, head, xsxi = self.run_image(self.flat)
        self.assertEqual(result, PROGRAM_RESULT)
        self.assertEqual(xsxi, head)


if __name__ == '__main__':
    unittest.main()
