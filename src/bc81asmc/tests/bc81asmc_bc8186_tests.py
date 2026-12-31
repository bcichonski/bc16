"""bc8186 in the assembler (#215): the registers es ei xs xi, the pairs esei xsxi and the frame forms
`mov` with `#[xsxi+o]` (E3-E6); `--cpu bc8183` rejects them with positioned diagnostics (D-7, D-18).

The reference bytes are pinned here in test code (D-6). Nothing is printed.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

import bc81asmc
import bc818x_isa as isa
from bc81asmc_diag import AssemblerError

ASM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.dirname(ASM_DIR)
SCRIPT = os.path.join(ASM_DIR, 'bc81asmc.py')
BC8183 = isa.CPU_BC8183
BC8186 = isa.CPU_BC8186
CPUS = (BC8183, BC8186)
BC8186_NAMES = ('es', 'ei', 'xs', 'xi', 'esei', 'xsxi')

# source line -> its bytes on the bc8186 (01-machine.md's examples and more)
REFERENCE = {
    'mov csci, #[xsxi-0x02]': 'e3 84 82',
    'mov #[xsxi+0x05], a': 'e3 18 05',
    'mov a, #[xsxi+ci]': 'e3 12 40',
    'mov #[xsxi+dsdi], esei': 'e3 6f 90',
    'mov dsdi, [xsxi-0x04]': 'e4 90 84',
    'mov #[xsxi+dsdi], 0xffdd': 'e5 13 90 ff dd',
    'mov xsxi, csci': 'e6 08',
    'mov sssi, xsxi': 'e6 1d',
    'mov ci, #[xsxi+0x0140]': 'e3 41 01 40',
    'mov #[xsxi-0x0140], dsdi': 'e3 9d 81 40',
    'mov es, #[xsxi+esei]': 'e3 63 60',
    'mov #[xsxi+ei], ds': 'e3 9a 20',
    'mov esei, [xsxi+0x7fff]': 'e4 61 7f ff',
    'mov #[xsxi+0x00], 0x5a': 'e5 00 00 5a',
    'mov #[xsxi-0x7f], 0x5a': 'e5 00 ff 5a',
    'mov #[xsxi+di], 0x0001': 'e5 12 50 00 01',
    # the new registers and pairs in the bc8183 forms
    'mov ei, 0x01': '12 01',
    'mov a, xi': '21 30',
    'mov xs, es': '27 60',
    'mov a, #esei': '31 60',
    'mov #xsxi, a': '47 10',
    'psh es': '86',
    'pop xi': '93',
    'add ei': '58 20',
    'add esei, 0x0001': '5f a0 60 00 01',
    'inc xsxi': '5f ad 70',
    'not esei': '5f b7 60',
    'jmp z, esei': '60 06',
    'cal xsxi': 'a0 70',
    'jrx z, es': 'e2 86',
}


def assemble(source, cpu, obj=False):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(source, 'prog.basm', obj=obj, cpu=cpu)


def code(source, cpu=BC8186):
    return bytes(assemble(source, cpu).bytes)


def errors(source, cpu, obj=False):
    try:
        assemble(source, cpu, obj)
    except AssemblerError as error:
        return [(d.line, d.column, d.message) for d in error.diagnostics]
    raise AssertionError('no error for {0!r} with --cpu {1}'.format(source, cpu))


class ReferenceBytesTests(unittest.TestCase):
    def test_default_cpu_accepts_frame_moves_in_flat_and_object_mode(self):
        line = 'mov csci, #[xsxi-0x02]'
        source = '.global main\n.sect main\nmain: ' + line + '\n'
        with contextlib.redirect_stdout(io.StringIO()):
            flat = bc81asmc.assemble_text(line + '\n', 'prog.basm')
            obj = bc81asmc.assemble_text(source, 'prog.basm', obj=True)
            direct = bc81asmc.compile_object(bc81asmc.program.parse(source), False, 'PROG')
        self.assertEqual(bytes(flat.bytes).hex(' '), REFERENCE[line])
        self.assertIn(bytes(flat.bytes), bytes(obj.object_bytes))
        self.assertEqual(direct.object_bytes, obj.object_bytes)

    def test_every_reference_line_assembles_to_its_bytes(self):
        for line, want in REFERENCE.items():
            with self.subTest(line):
                self.assertEqual(code(line + '\n').hex(' '), want)

    def test_object_mode_gives_the_same_bytes(self):
        lines = ''.join('  ' + line + '\n' for line in REFERENCE)
        flat = code(lines)
        obj = assemble('.global main\n.sect main\nmain: nop\n' + lines, BC8186, obj=True)
        self.assertIn(flat, bytes(obj.object_bytes))

    def test_mv_takes_a_bc8186_pair(self):
        self.assertEqual(code('mov esei, :x\nx: nop\n').hex(' '), '16 00 12 04 00')

    def test_written_digits_select_the_width(self):
        self.assertEqual(code('mov a, #[xsxi+0x05]\n').hex(' '), 'e3 10 05')
        self.assertEqual(code('mov a, #[xsxi+0x0005]\n').hex(' '), 'e3 11 00 05')
        self.assertEqual(code('mov #[xsxi+0x01], 0x05\n').hex(' '), 'e5 00 01 05')
        self.assertEqual(code('mov #[xsxi+0x01], 0x0005\n').hex(' '), 'e5 10 01 00 05')

    def test_minus_zero_is_zero(self):
        self.assertEqual(code('mov a, #[xsxi-0x00]\n'), code('mov a, #[xsxi+0x00]\n'))

    def test_plus_zero_and_plus_0x2a_offsets_of_every_agreement_register_and_pair(self):
        # the offsets the BC64 agreement test no longer samples (#319 T11): same registers and pairs as it covers
        registers = ('a', 'ci', 'cs', 'di', 'ds', 'es', 'ei')
        pairs = ('csci', 'dsdi', 'esei')
        for name in registers + pairs:
            for template in ('mov {0}, #[xsxi{1}]\n', 'mov #[xsxi{1}], {0}\n'):
                with self.subTest(template.format(name, '+o')):
                    base = code(template.format(name, '+0x05'))
                    plus_zero = code(template.format(name, '+0x00'))
                    self.assertEqual(plus_zero[:-1], base[:-1])
                    self.assertEqual(plus_zero[-1], 0x00)
                    self.assertEqual(code(template.format(name, '-0x00')), plus_zero)
                    plus_2a = code(template.format(name, '+0x2a'))
                    self.assertEqual(plus_2a[:-1], base[:-1])
                    self.assertEqual(plus_2a[-1], 0x2a)

    def test_a_frame_line_with_a_label_and_a_comment(self):
        context = assemble('lbl: mov csci, #[xsxi-0x02] ; load\n  jmp z, :lbl\n', BC8186)
        self.assertEqual(bytes(context.bytes).hex(' '), 'e3 84 82 68 00')


class JrxPairSpellingTests(unittest.TestCase):
    """`jrx t, esei` / `jrx t, xsxi` (2.4: `jrx t, pair`): the whole pair name, encoded as its segment register."""

    def test_the_whole_pair_name_assembles_to_the_segment_register_number(self):
        self.assertEqual(code('jrx z, esei\n').hex(' '), 'e2 86')
        self.assertEqual(code('jrx nz, xsxi\n').hex(' '), 'e2 c7')

    def test_the_whole_pair_name_gives_the_same_bytes_as_its_segment_register(self):
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair):
                self.assertEqual(code('jrx c, {0}\n'.format(pair)), code('jrx c, {0}\n'.format(pair[:2])))

    def test_the_whole_pair_name_with_a_label_and_a_comment(self):
        context = assemble('lbl: jrx z, xsxi ; jump\n  jmp z, :lbl\n', BC8186)
        self.assertEqual(bytes(context.bytes).hex(' '), 'e2 87 68 00')

    def test_bc8183_rejects_the_whole_pair_name_with_a_positioned_pair_error(self):
        for pair in ('esei', 'xsxi'):
            with self.subTest(pair):
                found = errors('x: nop\n  jrx z, {0}\n'.format(pair), BC8183)
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][:2], (2, 3))
                self.assertIn("'{0}' is a bc8186 register pair".format(pair), found[0][2])
                self.assertIn('--cpu bc8183', found[0][2])

    def test_the_bc8183_pairs_stay_unaccepted_as_whole_names(self):
        for line in ('jrx z, csci\n', 'jrx z, af\n'):
            for cpu in CPUS:
                with self.subTest(line=line, cpu=cpu):
                    errors(line, cpu)


class EncodeErrorTests(unittest.TestCase):
    """Each rejected operand is a positioned `cannot encode` diagnostic on both CPUs."""
    CASES = {
        'mov a, #[xsxi+0x80]': 'out of range',
        'mov a, #[xsxi-0x80]': 'out of range',
        'mov a, #[xsxi+0x8000]': 'out of range',
        'mov #[xsxi-0xffff], 0x01': 'out of range',
        'mov a, #[xsxi-ci]': 'only + is allowed',
        'mov a, #[xsxi-dsdi]': 'only + is allowed',
        'mov a, #[dsdi+0x01]': 'only xsxi is a base',
        'mov #[csci+0x01], a': 'only xsxi is a base',
        'mov csci, [esei+0x01]': 'only xsxi is a base',
        'mov csci, #dsdi': 'only xsxi is a base',
        'mov esei, #csci': 'only xsxi is a base',
        'mov si, #[xsxi+0x01]': 'not a frame data register',
        'mov #[xsxi+0x01], f': 'not a frame data register',
        'mov #[xsxi+0x01], xs': 'not a frame data register',
        'mov sssi, #[xsxi+0x01]': 'not a frame data register',
        'mov #[xsxi+0x01], af': 'not a frame data register',
        'mov #[xsxi+0x01], xsxi': 'not a frame data register',
        'mov a, #[xsxi+si]': 'not a frame offset register',
        'mov a, #[xsxi+xi]': 'not a frame offset register',
        'mov a, #[xsxi+sssi]': 'not a frame offset register',
        'mov a, #[xsxi+xsxi]': 'not a frame offset register',
        'mov sssi, [xsxi+0x01]': 'not a pair for the frame address',
        'mov xsxi, [xsxi+0x01]': 'not a pair for the frame address',
        'mov xsxi, af': 'not a pair for mov with xsxi',
        'mov xsxi, xsxi': 'not a pair for mov with xsxi',
        'mov af, xsxi': 'not a pair for mov with xsxi',
        'in ei, #0x5': 'does not take the bc8186 register ei',
        'in a, #xi': 'does not take the bc8186 register xi',
        'out #es, a': 'does not take the bc8186 register es',
        'out #ci, xs': 'does not take the bc8186 register xs',
        'jmr z, ei': 'does not take the bc8186 register ei',
        'clr esei': "'esei' is not a pair for clr",
        'clr xsxi': "'xsxi' is not a pair for clr",
        'add esei, csci': "'esei' is not a 16-bit pair",
        'add csci, esei': "'esei' is not a 16-bit pair",
        'cal sssi': None,     # accepted today: a control line, not an error
    }

    def test_each_rejected_operand_is_a_positioned_error_on_both_cpus(self):
        for line, text in self.CASES.items():
            if text is None:
                continue
            for cpu in CPUS:
                with self.subTest(line=line, cpu=cpu):
                    found = errors('nop\n   ' + line + '\n', cpu)
                    self.assertEqual(len(found), 1, found)
                    self.assertEqual(found[0][:2], (2, 4))
                    self.assertIn("cannot encode '{0}'".format(line), found[0][2])
                    self.assertIn(text, found[0][2])

    def test_the_control_line_assembles(self):
        self.assertEqual(code('cal sssi\n', BC8183), code('cal sssi\n', BC8186))


class DefinedNameTests(unittest.TestCase):
    def test_a_bc8186_name_cannot_be_defined_on_either_cpu(self):
        for name in BC8186_NAMES:
            for cpu in CPUS:
                with self.subTest(name=name, cpu=cpu):
                    found = errors('#define {0} 0x01\nnop\n'.format(name), cpu)
                    self.assertEqual([m for _, _, m in found],
                                     ["'{0}' is a register name and cannot be #defined".format(name)])

    def test_a_defined_name_in_a_frame_constant_is_the_d18_error(self):
        for line in ('mov a, #[xsxi+OFS]', 'mov #[xsxi-OFS], csci', 'mov csci, [xsxi+OFS]',
                     'mov #[xsxi+OFS], 0x01', 'mov #[xsxi+0x01], OFS', 'mov #[xsxi+0x01], esc'):
            with self.subTest(line):
                found = errors('#define OFS 0x05\n#define esc 0x05\n  ' + line + '\n', BC8186)
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][:2], (3, 3))
                self.assertIn('write the constant as 0xHH or 0xHHHH', found[0][2])

    def test_defined_names_keep_working_where_they_work_today(self):
        source = '#define ESC 0x1b\n#define WORD 0x1234\nmov a, ESC\nadd csci, WORD\nadd esei, WORD\n'
        self.assertEqual(code(source).hex(' '), '11 1b 5f a0 80 12 34 5f a0 60 12 34')
        self.assertEqual(code(source.replace('add esei, WORD\n', ''), BC8183).hex(' '), '11 1b 5f a0 80 12 34')


class RegisterGuardTests(unittest.TestCase):
    """--cpu bc8183: a line naming a bc8186 register or pair is one positioned diagnostic, no bytes."""

    def test_each_bc8186_name_in_an_old_form_is_rejected_on_bc8183(self):
        lines = ['mov ei, 0x01', 'mov a, xi', 'mov xs, es', 'mov a, #esei', 'mov #xsxi, a', 'psh es', 'pop xi',
                 'add ei', 'add esei, 0x0001', 'inc xsxi', 'dec esei', 'not xsxi', 'jmp z, esei', 'cal xsxi',
                 'jrx z, ei', 'mov xsxi, :x']
        names = ['ei', 'xi', 'xs', 'esei', 'xsxi', 'es', 'xi', 'ei', 'esei', 'xsxi', 'esei', 'xsxi', 'esei',
                 'xsxi', 'ei', 'xsxi']
        for line, name in zip(lines, names):
            with self.subTest(line):
                found = errors('x: nop\n  ' + line + '\n', BC8183)
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][:2], (2, 3))
                self.assertIn("'{0}' is a bc8186 register".format(name), found[0][2])
                self.assertIn('bc8183', found[0][2])
                self.assertIn('--cpu bc8183', found[0][2])

    def test_a_frame_line_gets_one_diagnostic_on_bc8183(self):
        for line in REFERENCE:
            with self.subTest(line):
                found = errors(line + '\n', BC8183)
                self.assertEqual(len(found), 1, found)
                self.assertEqual(found[0][:2], (1, 1))
                self.assertIn('bc8186', found[0][2])

    def test_every_line_is_reported_and_a_labelled_line_at_its_label(self):
        source = 'nop\n  psh es\nlbl: mov a, #[xsxi+0x01]\n  nop\n  inc xsxi\n'
        self.assertEqual([(l, c) for l, c, _ in errors(source, BC8183)], [(2, 3), (3, 1), (5, 3)])

    def test_object_mode_reports_the_same_diagnostics(self):
        source = '.global main\n.sect main\nmain: nop\n  psh es\nlbl: cal xsxi\n  ret\n'
        found = errors(source, BC8183, obj=True)
        self.assertEqual([(l, c) for l, c, _ in found], [(4, 3), (5, 1)])
        self.assertIn("'es' is a bc8186 register", found[0][2])
        self.assertIn("'xsxi' is a bc8186 register pair", found[1][2])

    def test_object_mode_accepts_them_on_bc8186(self):
        source = '.global main\n.sect main\nmain: psh es\n  cal xsxi\n  mov a, #[xsxi+0x01]\n  ret\n'
        obj = assemble(source, BC8186, obj=True)
        self.assertIn(bytes.fromhex('86 a0 70 e3 10 01'), bytes(obj.object_bytes))

    def test_db_bytes_are_never_checked(self):
        source = '.db 0xe3, 0x18, 0x05, 0x86\nnop\n'
        self.assertEqual(code(source, BC8183).hex(' '), 'e3 18 05 86 00')

    def test_label_names_and_comments_are_no_register(self):
        source = 'es_loop: nop ; psh es\n  jmp z, :es_loop\n'
        self.assertEqual(code(source, BC8183), code(source, BC8186))


class MixedSpellingTests(unittest.TestCase):
    """A bc8186 register written together with another register (`esci`, `esa`) is no pair but a name, as before
    #215: a defined name stays an immediate (D-18), and `mov pp` with such a spelling is no instruction (D-7)."""

    MIXED = ('esci', 'csei', 'xsa', 'aes', 'esxi', 'xsci', 'eic', 'xsf')

    def test_defined_mixed_names_are_immediates_on_both_cpus(self):
        defines = '#define esci 0x1234\n#define csei 0x0042\n#define xsa 0x12\n#define eic 0x34\n#define aes 0x56\n'
        lines = 'add csci, esci\nand dsdi, csei\nmov a, xsa\nmov a, eic\nadd aes\nout #a, xsa\n'
        literal = 'add csci, 0x1234\nand dsdi, 0x0042\nmov a, 0x12\nmov a, 0x34\nadd 0x56\nout #a, 0x12\n'
        for cpu in CPUS:
            with self.subTest(cpu):
                self.assertEqual(code(defines + lines, cpu).hex(' '),
                                 '5f a0 80 12 34 5f b2 90 00 42 11 12 11 34 50 56 d1 12')
                self.assertEqual(code(defines + lines, cpu), code(literal, cpu))

    def test_mv_with_a_mixed_spelling_is_rejected_on_both_cpus(self):
        for regs in self.MIXED:
            for cpu in CPUS:
                with self.subTest(regs=regs, cpu=cpu):
                    found = errors('x: nop\n  mov {0}, :x\n'.format(regs), cpu)
                    self.assertEqual(len(found), 1, found)
                    self.assertEqual(found[0][:2], (2, 6))

    def test_mv_with_xsxi_is_accepted_on_bc8186_and_rejected_on_bc8183(self):
        self.assertEqual(code('mov xsxi, :x\nx: nop\n').hex(' '), '17 00 13 04 00')
        found = errors('mov xsxi, :x\nx: nop\n', BC8183)
        self.assertEqual(len(found), 1, found)
        self.assertIn("'xsxi' is a bc8186 register pair", found[0][2])

    def test_the_guard_checks_the_parsed_registers_of_a_pair_operand(self):
        from bc81asmc_ast import MV, RegisterPair, foreign_names_in
        self.assertEqual(foreign_names_in(MV(RegisterPair('esa', ('es', 'a')), ':x'), BC8183), ['es'])
        self.assertEqual(foreign_names_in(MV(RegisterPair('axi', ('a', 'xi')), ':x'), BC8183), ['xi'])
        self.assertEqual(foreign_names_in(MV(RegisterPair('csci', ('cs', 'ci')), ':x'), BC8183), [])
        self.assertEqual(foreign_names_in(MV(RegisterPair('esa', ('es', 'a')), ':x'), BC8186), [])

    def test_a_register_is_never_the_prefix_of_a_longer_name(self):
        defines = '#define xsq 0x09\n#define eic 0x07\n#define esei_x 0x0102\n'
        lines = 'mov a, xsq\nadd eic\nadd csci, esei_x\n'
        literal = 'mov a, 0x09\nadd 0x07\nadd csci, 0x0102\n'
        for cpu in CPUS:
            with self.subTest(cpu):
                self.assertEqual(code(defines + lines, cpu), code(literal, cpu))


class RealSourceTests(unittest.TestCase):
    """The runtime and the bdos modules that keep xsxi (ABI v2, #301) are bc8186 code: they assemble for
    the default CPU and the bc8183 rejects them. Every other real assembly source gives the same object
    with either --cpu."""
    SOURCES = [os.path.join('bc', 'runtime.basm')] + [
        os.path.join('bdos', name) for name in sorted(os.listdir(os.path.join(SRC_DIR, 'bdos')))
        if name.endswith('a.basm')]
    XSXI_SOURCES = (os.path.join('bc', 'runtime.basm'), os.path.join('bdos', 'bdioa.basm'),
                    os.path.join('bdos', 'stdioa.basm'), os.path.join('bdos', 'stringsa.basm'),
                    os.path.join('bdos', 'stdmema.basm'),
                    os.path.join('bdos', 'banka.basm'),
                    os.path.join('bdos', 'bdosha.basm'), os.path.join('bdos', 'stda.basm'))

    def test_runtime_and_the_bdos_modules_are_identical_under_both_cpus(self):
        for relative in self.SOURCES:
            path = os.path.join(SRC_DIR, relative)
            with open(path, encoding='utf8') as handle:
                text = handle.read()
            with self.subTest(relative):
                if relative in self.XSXI_SOURCES:
                    with contextlib.redirect_stdout(io.StringIO()):
                        bc81asmc.assemble_text(text, path, obj=True)
                        with self.assertRaises(AssemblerError):
                            bc81asmc.assemble_text(text, path, obj=True, cpu=BC8183)
                    continue
                objects = []
                for cpu in CPUS:
                    with contextlib.redirect_stdout(io.StringIO()):
                        objects.append(bytes(bc81asmc.assemble_text(text, path, obj=True, cpu=cpu).object_bytes))
                self.assertEqual(objects[0], objects[1])


class CliTests(unittest.TestCase):
    def run_asm(self, source, *flags):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(os.path.join(folder.name, 'p.basm'), 'w', newline='') as handle:
            handle.write(source)
        result = subprocess.run([sys.executable, SCRIPT, *flags, 'p.basm'], cwd=folder.name,
                                capture_output=True, text=True)
        return result, sorted(os.listdir(folder.name))

    def test_bc8183_writes_no_output_and_reports_every_line(self):
        source = '.global main\n.sect main\nmain: psh es\n  mov a, #[xsxi+0x01]\n  ret\n'
        for flags in (('--cpu', 'bc8183'), ('--cpu', 'bc8183', '--obj')):
            with self.subTest(flags):
                result, files = self.run_asm(source if '--obj' in flags else source.split('\n', 2)[2], *flags)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(files, ['p.basm'])
                self.assertEqual(result.stderr.count(': error: '), 2, result.stderr)

    def test_default_assembles_bc8186(self):
        result, files = self.run_asm('main: psh es\n  mov a, #[xsxi+0x01]\n  ret\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(files, ['p.basm', 'p.btap'])

    def test_bc8186_assembles(self):
        result, files = self.run_asm('psh es\nmov a, #[xsxi+0x01]\n', '--cpu', 'bc8186')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(files, ['p.basm', 'p.btap'])


if __name__ == '__main__':
    unittest.main()
