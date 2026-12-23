"""Host `bc --obj --cpu bc8186` (#215 T4, AC-4): the frame templates, the entry stub, `RT8186`.

The bc8186 code text of a variable access is one frame instruction (`#[xsxi+o]`, short or long by the written
digits); the frame moves call RT8186's `fhrll8` / `fhroll`, which also set `xsxi` to the new head; the entry stub
sets `xsxi` and pushes nothing. The recorded IR is the same for both CPUs, and the default output is unchanged.
The routines and a linked program run on an in-process bc8186 CPU (no ROM, no bdos). Nothing is printed.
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
ASM_DIR = os.path.join(SRC, 'bc81asmc')
ASMC = os.path.join(ASM_DIR, 'bc81asmc.py')
BLINK = os.path.join(SRC, 'blink.py')
RUNTIME = os.path.join(SRC, 'bc', 'runtime.basm')
RT8186 = os.path.join(SRC, 'bc', 'bc8186', 'rt8186.basm')
BC8183 = bc_ir.CPU_BC8183
BC8186 = bc_ir.CPU_BC8186

MEMSIZE = 0x10000
CODE = 0x6000
DRIVER_AT = 0x0100
HEAD = 0x7000           # the stack head the routine tests start from

# flat assembly in-process (the driver): (start, bytes, labels)
ASSEMBLE = ('import contextlib, io, json, sys, bc81asmc\n'
            'text = open(sys.argv[1], encoding="utf8", newline="").read()\n'
            'with contextlib.redirect_stdout(io.StringIO()):\n'
            '    context = bc81asmc.assemble_text(text, sys.argv[1])\n'
            'sys.stdout.write(json.dumps([context.startaddr, bytes(context.bytes).hex(), context.label_addresses]))\n')

# a recursive function with arguments and locals, calls nested in argument lists, and a frame over 127 bytes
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
word big(word v)
{
''' + ''.join('    word w{0};\n'.format(i) for i in range(70)) + '''    w0 <- v;
    w69 <- w0 + 3;
    w35 <- w69 + w0;
    return w35;
}
word main()
{
    word a;
    a <- sum(10, 2);
    a <- a + add3(add3(1, 2, 3), add3(sum(3, 1), 5, 6), 7);
    return a + big(100);
}
'''
# sum(10, 2) = 2 + 55; add3(1,2,3) = 6, sum(3,1) = 7, add3(7,5,6) = 18, add3(6,18,7) = 31; big(100) = 203
PROGRAM_RESULT = 57 + 31 + 203


def compile_obj(source, cpu, defaultdir='.'):
    '''(object .basm text, Context) of an in-process object-mode compile for `cpu`.'''
    saved = (bc.codeSegment, bc.heapSegment)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            text = bc.preprocess(source, False, defaultdir, obj=True)
            output = bc.compile(program.parse(text), False, obj=True, cpu=cpu)
    finally:
        bc.codeSegment, bc.heapSegment = saved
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


class TemplateTests(unittest.TestCase):
    def render(self, name, *payload):
        return code_lines(bc_ir.render(name, payload, cpu=BC8186))

    def test_word_load_and_store_are_one_frame_instruction(self):
        self.assertEqual(self.render('LDVW', -2), ['mov csci, #[xsxi-0x02]'])
        self.assertEqual(self.render('STVW', 4), ['mov #[xsxi+0x04], csci'])
        self.assertEqual(self.render('STVW', 0), ['mov #[xsxi+0x00], csci'])

    def test_byte_load_clears_cs_and_byte_store_writes_ci(self):
        self.assertEqual(self.render('LDVB', -1), ['mov ci, #[xsxi-0x01]', 'mov cs, 0x00'])
        self.assertEqual(self.render('STVB', 2), ['mov #[xsxi+0x02], ci'])

    def test_offset_127_is_short_and_128_is_long(self):
        self.assertEqual(self.render('LDVW', 127), ['mov csci, #[xsxi+0x7f]'])
        self.assertEqual(self.render('LDVW', -127), ['mov csci, #[xsxi-0x7f]'])
        self.assertEqual(self.render('LDVW', 128), ['mov csci, #[xsxi+0x0080]'])
        self.assertEqual(self.render('STVB', -0x140), ['mov #[xsxi-0x0140], ci'])

    def test_an_offset_beyond_the_long_range_is_an_error(self):
        with self.assertRaises(ValueError):
            bc_ir.render('LDVW', (-0x8000,), cpu=BC8186)

    def test_short_moves_call_fhrll8(self):
        self.assertEqual(self.render('ENTER', 6), ['mov a, 0x06', 'cal :fhrll8'])
        self.assertEqual(self.render('LEAVE', 6), ['mov a, 0x86', 'cal :fhrll8'])
        self.assertEqual(self.render('ENTER', 0), [])

    def test_long_moves_call_fhroll_and_keep_csci_themselves(self):
        self.assertEqual(self.render('ENTER', 0x8c),
                         ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8c', 'xor a', 'cal :fhroll', 'pop ci', 'pop cs'])
        self.assertEqual(self.render('LEAVE', 0x8c),
                         ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8c', 'mov a, 0x01', 'cal :fhroll',
                          'pop ci', 'pop cs'])

    def test_the_move_forms_switch_where_the_bc8183_ones_do(self):
        for n in (bc_ir.SHORT_MOVE_LIMIT - 1, bc_ir.SHORT_MOVE_LIMIT):
            with self.subTest(n=n):
                old = bc_ir.render('ENTER', (n,))
                new = bc_ir.render('ENTER', (n,), cpu=BC8186)
                self.assertEqual(new, old.replace('stackheadrll8', 'fhrll8').replace('stackheadroll', 'fhroll'))

    def test_every_other_op_keeps_its_bc8183_template(self):
        samples = {'u16': 0x1234, 's16': -3, 'u8': 1, 'name': 'x', 'sym': 0, 'label': 0, 'str': b'ab',
                   'items': ((0, 1),)}
        for name, op in bc_ir.OPS.items():
            if name in bc_ir.BC8186_TEMPLATES:
                continue
            payload = tuple(samples[kind] for kind in op.payload)
            with self.subTest(op=name):
                self.assertEqual(bc_ir.render(name, payload, 'R', cpu=BC8186), bc_ir.render(name, payload, 'R'))

    def test_an_unknown_cpu_is_an_error(self):
        with self.assertRaises(ValueError):
            bc_ir.render('RET', cpu='bc9999')


class ProgramTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.context = compile_obj(PROGRAM, BC8186)
        cls.old_text, cls.old_context = compile_obj(PROGRAM, BC8183)

    def test_no_runtime_variable_access_or_head_move_is_left(self):
        refs = set(re.findall(r':([A-Za-z_][A-Za-z0-9_]*)', self.text))
        for name in refs:
            self.assertFalse(name.startswith(('stackvar', 'stackhead', 'vg', 'vs')), name)
        self.assertIn('fhrll8', refs)
        self.assertIn('fhroll', refs)

    def test_own_variables_are_negative_and_arguments_positive(self):
        add3 = section(self.text, 'F_add3')
        # frame F = 7: x at -7, y at -5, z at -3, t at -2
        self.assertIn('mov csci, #[xsxi-0x07]', add3)
        self.assertIn('mov csci, #[xsxi-0x05]', add3)
        self.assertIn('mov #[xsxi-0x02], csci', add3)
        self.assertIn('mov ci, #[xsxi-0x03]', add3)
        main = section(self.text, 'F_main')
        self.assertIn('mov #[xsxi+0x00], csci', main)
        self.assertIn('mov #[xsxi+0x02], ci', main)

    def test_a_frame_over_127_bytes_uses_long_offsets_and_fhroll(self):
        big = section(self.text, 'F_big')
        self.assertIn('mov #[xsxi-0x008c], csci', big)       # w0 <- v: v at -142, w0 at -140
        self.assertIn('mov csci, #[xsxi-0x008e]', big)
        # in the same frame a small offset keeps the short form: w69 <- w0 + 3 (w69 at -2)
        self.assertIn('mov #[xsxi-0x02], csci', big[big.index('mov csci, #[xsxi-0x008c]'):])
        call = big.index('cal :fhroll')
        self.assertEqual(big[call - 5:call + 3],
                         ['psh cs', 'psh ci', 'mov cs, 0x00', 'mov ci, 0x8e', 'xor a', 'cal :fhroll', 'pop ci', 'pop cs'])

    def test_the_entry_sets_xsxi_and_pushes_nothing(self):
        main = section(self.text, 'F_main')
        entry = main[:main.index('F_main:')]
        start = entry.index('mov csci, :__end')
        self.assertEqual(entry[start + 1], 'mov xsxi, csci')
        self.assertFalse([line for line in entry if line.startswith(('psh', 'pop'))])
        old_main = section(self.old_text, 'F_main')
        old_entry = old_main[:old_main.index('F_main:')]
        self.assertEqual([line for line in entry if line != 'mov xsxi, csci'], old_entry)

    def test_the_object_links_rt8186_once(self):
        self.assertEqual(self.text.splitlines().count('#link ' + bc_ir.RT8186), 1)
        self.assertNotIn('#link ' + bc_ir.RT8186, self.old_text)
        self.assertIn('.extern fhrll8', self.text.splitlines())

    def test_the_recorded_ops_are_the_bc8183_ones(self):
        self.assertEqual(self.context.ir_functions, self.old_context.ir_functions)
        self.assertEqual(bc_ir.encode_context(self.context), bc_ir.encode_context(self.old_context))


class CorpusTests(unittest.TestCase):
    '''The bdos programs and libraries: the same IR for both CPUs, and the default is the bc8183.'''

    def sources(self):
        for name in PROGRAMS + LIBRARIES:
            path = os.path.join(BDOS, name + '.b')
            with open(path, encoding='utf8') as handle:
                yield name, handle.read()

    def test_the_ir_of_a_bc8186_compile_equals_the_bc8183_one(self):
        for name, source in self.sources():
            with self.subTest(source=name):
                new_text, new = compile_obj(source, BC8186, BDOS)
                old_text, old = compile_obj(source, BC8183, BDOS)
                self.assertEqual(bc_ir.encode_context(new), bc_ir.encode_context(old))
                self.assertNotIn('stackvar', new_text)

    def test_the_default_cpu_is_the_bc8183(self):
        for name, source in self.sources():
            with self.subTest(source=name):
                saved = (bc.codeSegment, bc.heapSegment)
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        text = bc.preprocess(source, False, BDOS, obj=True)
                        default = bc.compile(program.parse(text), False, obj=True)
                finally:
                    bc.codeSegment, bc.heapSegment = saved
                self.assertEqual(default, compile_obj(source, BC8183, BDOS)[0])


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='bc8186cli')
        cls.tmp = cls._tmp.name
        for path in os.listdir(BDOS):
            if path.endswith(('.b', '.h')):
                shutil.copy(os.path.join(BDOS, path), cls.tmp)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def bc(self, *args):
        return run_py(self.tmp, BC, *args)

    def outputs(self, name, *args):
        '''The bytes of every file `bc ARGS name.b` writes for name (after removing the old ones).'''
        suffixes = ('.basm', '.obj.basm', '.o', '.tok', '.ir', '.btap')
        for suffix in suffixes:
            path = os.path.join(self.tmp, name + suffix)
            if os.path.exists(path):
                os.remove(path)
        res = self.bc(*(args + (name + '.b',)))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        found = {}
        for suffix in suffixes:
            path = os.path.join(self.tmp, name + suffix)
            if os.path.exists(path):
                with open(path, 'rb') as handle:
                    found[suffix] = handle.read()
        return found

    def test_bc8186_needs_obj(self):
        for args in ((), ('--tok',), ('--ir',), ('--btap',)):
            with self.subTest(args=args):
                res = self.bc('--cpu', BC8186, *(args + ('helloworld.b',)))
                self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
                self.assertIn('--cpu bc8186 needs --obj', res.stderr)

    def test_an_unknown_cpu_is_a_usage_error(self):
        res = self.bc('--cpu', 'bc9999', '--obj', 'helloworld.b')
        self.assertEqual(res.returncode, 2)

    def test_the_cpu_choices_are_the_isa_cpu_names(self):
        res = self.bc('--help')
        self.assertEqual(res.returncode, 0)
        self.assertIn('{' + ','.join(bc_ir.CPU_NAMES) + '}', res.stdout)

    def test_cpu_bc8183_writes_exactly_what_no_option_writes(self):
        for mode in (('--obj',), ('--tok',), ('--ir',), ()):
            with self.subTest(mode=mode):
                default = self.outputs('cat', *mode)
                self.assertTrue(default)
                self.assertEqual(self.outputs('cat', *(mode + ('--cpu', BC8183))), default)

    def test_bc8186_object_assembles_with_the_frame_forms(self):
        found = self.outputs('cat', '--obj', '--cpu', BC8186)
        self.assertIn('.o', found)
        self.assertIn(b'#[xsxi', found['.obj.basm'])
        self.assertNotEqual(found['.o'], self.outputs('cat', '--obj')['.o'])


class LinkedRunTests(unittest.TestCase):
    '''RT8186 and a linked bc8186 program on an in-process bc8186 CPU (no ROM, no bdos).'''

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix='bc8186run')
        cls.tmp = cls._tmp.name
        shutil.copy(RUNTIME, cls.tmp)
        shutil.copy(RT8186, cls.tmp)
        for args in (('--obj', 'runtime.basm'), ('--obj', '--cpu', BC8186, 'rt8186.basm')):
            res = run_py(cls.tmp, ASMC, *args)
            assert res.returncode == 0, res.stdout + res.stderr
        cls.images = {}
        for cpu in (BC8183, BC8186):
            name = 'p' + cpu[-2:]
            with open(os.path.join(cls.tmp, name + '.b'), 'w', encoding='utf8', newline='\n') as handle:
                handle.write(PROGRAM)
            args = ('--obj', name + '.b') if cpu == BC8183 else ('--obj', '--cpu', cpu, name + '.b')
            res = run_py(cls.tmp, BC, *args)
            assert res.returncode == 0, res.stdout + res.stderr
            res = run_py(cls.tmp, BLINK, name, '--lib', cls.tmp, '--map', name + '.map')
            assert res.returncode == 0, res.stdout + res.stderr
            with open(os.path.join(cls.tmp, name + '.prg'), 'rb') as handle:
                image = handle.read()
            with open(os.path.join(cls.tmp, name + '.map'), encoding='utf8') as handle:
                labels = {parts[2]: int(parts[0], 16) for parts in (line.split() for line in handle)
                          if len(parts) == 3 and not parts[0].startswith(';')}
            cls.images[cpu] = (image, labels)
        labels = cls.images[BC8186][1]
        cls.driver = cls.assemble(''.join([
            '.org 0x{0:04x}\n'.format(DRIVER_AT),
            '.def prog, 0x{0:04x}\n'.format(CODE),
            '.def fhrll8, 0x{0:04x}\n'.format(labels['fhrll8']),
            '.def fhroll, 0x{0:04x}\n'.format(labels['fhroll']),
            'run_prog: cal :prog\n        kil\n',
            'run_fhrll8: cal :fhrll8\n        kil\n',
            'run_fhroll: cal :fhroll\n        kil\n']))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def assemble(cls, source):
        path = os.path.join(cls.tmp, 'driver.basm')
        with open(path, 'w', encoding='utf8', newline='') as handle:
            handle.write(source)
        res = subprocess.run([sys.executable, '-c', ASSEMBLE, path], cwd=ASM_DIR, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        assert res.returncode == 0, res.stdout + res.stderr
        start, data, labels = json.loads(res.stdout)
        return start, bytes.fromhex(data), labels

    def make_cpu(self, cpu):
        from bc64 import bc64_env, bc64_mem, bc8183_cpu
        mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
        image = self.images[cpu][0]
        start, data, _ = self.driver
        for base, chunk in ((CODE, image), (start, data)):
            for i, value in enumerate(chunk):
                mem.write_byte(base + i, value)
        return bc8183_cpu.Bc8183(mem, None, False, cpu=cpu)

    def pair(self, machine, high, low):
        return machine.regs[high].get() << 8 | machine.regs[low].get()

    def set_pair(self, machine, high, low, value):
        machine.regs[high].set(value >> 8)
        machine.regs[low].set(value & 0xff)

    def call(self, routine, a, csci, head=HEAD, xsxi=0x0bad):
        from bc64.bc8183_cpu import Bc8183
        machine = self.make_cpu(BC8186)
        cell = self.images[BC8186][1]['sys_stackhead']
        machine.membus.write_byte(cell, head >> 8)
        machine.membus.write_byte(cell + 1, head & 0xff)
        machine.a.set(a)
        self.set_pair(machine, Bc8183.CS, Bc8183.CI, csci)
        self.set_pair(machine, Bc8183.XS, Bc8183.XI, xsxi)
        machine.pc.set(self.driver[2]['run_' + routine])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            machine.run()
        self.assertEqual(err.getvalue(), '')
        stored = machine.membus.read_byte(cell) << 8 | machine.membus.read_byte(cell + 1)
        return (self.pair(machine, Bc8183.CS, Bc8183.CI), self.pair(machine, Bc8183.DS, Bc8183.DI),
                self.pair(machine, Bc8183.XS, Bc8183.XI), stored, cell)

    def test_fhrll8_keeps_csci_and_sets_xsxi_to_the_new_head(self):
        for a, head in ((0x06, HEAD + 6), (0x86, HEAD - 6), (0x7e, HEAD + 0x7e), (0x80, HEAD)):
            with self.subTest(a=a):
                csci, dsdi, xsxi, stored, cell = self.call('fhrll8', a, 0x1234)
                self.assertEqual(csci, 0x1234)
                self.assertEqual(dsdi, cell)
                self.assertEqual(stored, head)
                self.assertEqual(xsxi, head)

    def test_fhroll_returns_the_new_head_in_csci_and_xsxi(self):
        for a, move, head in ((0x00, 0x0140, HEAD + 0x140), (0x01, 0x0140, HEAD - 0x140), (0x00, 0x007f, HEAD + 0x7f)):
            with self.subTest(a=a, move=move):
                csci, dsdi, xsxi, stored, cell = self.call('fhroll', a, move)
                self.assertEqual(csci, head)
                self.assertEqual(dsdi, cell)
                self.assertEqual(stored, head)
                self.assertEqual(xsxi, head)

    def run_program(self, cpu):
        from bc64.bc8183_cpu import Bc8183
        machine = self.make_cpu(cpu)
        machine.pc.set(self.driver[2]['run_prog'])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            machine.run()
        self.assertEqual(err.getvalue(), '')
        labels = self.images[cpu][1]
        cell = labels['sys_stackhead']
        head = machine.membus.read_byte(cell) << 8 | machine.membus.read_byte(cell + 1)
        xsxi = self.pair(machine, Bc8183.XS, Bc8183.XI) if cpu == BC8186 else None
        return (self.pair(machine, Bc8183.CS, Bc8183.CI), head, labels['__end'], xsxi,
                self.pair(machine, Bc8183.SS, Bc8183.SI))

    def test_the_bc8186_program_computes_what_the_bc8183_program_computes(self):
        new_result, new_head, new_end, xsxi, new_sp = self.run_program(BC8186)
        old_result, old_head, old_end, _, old_sp = self.run_program(BC8183)
        self.assertEqual(new_result, PROGRAM_RESULT)
        self.assertEqual(old_result, PROGRAM_RESULT)
        # every frame is given back: the head is __end again, and xsxi mirrors it
        self.assertEqual(new_head, new_end)
        self.assertEqual(old_head, old_end)
        self.assertEqual(xsxi, new_end)
        # the entry stub pushes nothing: the CPU stack ends where the bc8183 build's ends
        self.assertEqual(new_sp, old_sp)


class Rt8186SourceTests(unittest.TestCase):
    def test_rt8186_assembles_only_for_the_bc8186(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(RT8186, tmp)
            res = run_py(tmp, ASMC, '--obj', 'rt8186.basm')
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertFalse(os.path.exists(os.path.join(tmp, 'rt8186.o')))
            res = run_py(tmp, ASMC, '--obj', '--cpu', BC8186, 'rt8186.basm')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            res = run_py(tmp, ASMC, '--dump', 'rt8186.o')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("module 'RT8186'", res.stdout)
            for name in ('fhrll8', 'fhroll'):
                self.assertRegex(res.stdout, r"GLOBL\s+'{0}'".format(name))

    def test_rt8186_keeps_the_source_line_rules(self):
        with open(RT8186, encoding='ascii', newline='') as handle:
            lines = handle.read().splitlines()
        for number, line in enumerate(lines, 1):
            with self.subTest(line=number):
                self.assertLessEqual(len(line), 80)
                self.assertTrue(line.strip())
                self.assertTrue(all(ch == '\t' or ' ' <= ch <= '~' for ch in line))


if __name__ == '__main__':
    unittest.main()
