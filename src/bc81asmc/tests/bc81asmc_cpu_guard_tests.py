"""The `--cpu` guard of pass 1 (#299): a form the CPU lacks is a positioned diagnostic."""
import contextlib
import dataclasses
import io
import os
import subprocess
import sys
import tempfile
import unittest

import bc81asmc
import bc818x_isa as isa
from bc81asmc_diag import AssemblerError

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bc81asmc.py')


def retagged(*keys):
    """The real table with the forms `keys` tagged bc8186."""
    return tuple(dataclasses.replace(f, cpu='bc8186') if f.key in keys else f for f in isa.FORMS)


def assemble(source, cpu, forms, obj=False):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(source, 'prog.basm', obj=obj, cpu=cpu, forms=forms)


def errors_of(source, cpu='bc8183', forms=None, obj=False):
    with self_case().assertRaises(AssemblerError) as cm:
        assemble(source, cpu, forms, obj)
    return [(d.line, d.column, d.message) for d in cm.exception.diagnostics]


def self_case():
    return unittest.TestCase()


SOURCE = "nop\n  psh a\nlbl: pop a\nret\n"
OBJ_SOURCE = ".global main\n.sect main\nmain: nop\n  psh a\nlbl: pop a\n  ret\n"


class TestGuard(unittest.TestCase):
    def test_form_on_bc8183_is_one_positioned_diagnostic(self):
        errors = errors_of(SOURCE, forms=retagged('psh'))
        self.assertEqual(len(errors), 1)
        line, col, message = errors[0]
        self.assertEqual((line, col), (2, 3))
        self.assertIn('bc8183', message)
        self.assertIn('bc8186', message)
        self.assertIn('--cpu', message)

    def test_labelled_line_is_at_the_label_column(self):
        errors = errors_of(SOURCE, forms=retagged('pop'))
        self.assertEqual([(l, c) for l, c, _ in errors], [(3, 1)])

    def test_several_lines_one_diagnostic_each(self):
        errors = errors_of(SOURCE, forms=retagged('psh', 'pop'))
        self.assertEqual([(l, c) for l, c, _ in errors], [(2, 3), (3, 1)])

    def test_other_lines_unaffected(self):
        context = assemble("nop\npsh a\nnop\n", 'bc8183', retagged('pop'))
        self.assertEqual(len(context.bytes), 3)

    def test_db_bytes_that_look_like_the_form_are_data(self):
        context = assemble(".db 0x8a\nnop\n", 'bc8183', retagged('psh'))
        self.assertEqual(bytes(context.bytes)[0], 0x8A)

    def test_bc8186_gives_the_same_bytes_as_no_retag(self):
        plain = assemble(SOURCE, 'bc8183', isa.FORMS)
        for obj, source in ((False, SOURCE), (True, OBJ_SOURCE)):
            base = assemble(source, 'bc8183', isa.FORMS, obj)
            high = assemble(source, 'bc8186', retagged('psh', 'pop'), obj)
            if obj:
                self.assertEqual(high.object_bytes, base.object_bytes)
            else:
                self.assertEqual(bytes(high.bytes), bytes(plain.bytes))

    def test_obj_mode_reports_the_same_diagnostic(self):
        errors = errors_of(OBJ_SOURCE, forms=retagged('psh'), obj=True)
        self.assertEqual([(l, c) for l, c, _ in errors], [(4, 3)])

    def test_mv_line_is_an_instruction_line(self):
        forms = tuple(dataclasses.replace(f, cpu='bc8186') if f.key.startswith('mov.imm8') else f
                      for f in isa.FORMS)
        errors = errors_of("mov csci, :lbl\nlbl: nop\n", forms=forms)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][:2], (1, 1))
        self.assertIn('bc8186', errors[0][2])


class TestCli(unittest.TestCase):
    def run_asm(self, *flags):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        with open(os.path.join(d.name, 'p.basm'), 'w', newline='') as f:
            f.write(SOURCE)
        r = subprocess.run([sys.executable, SCRIPT, *flags, 'p.basm'], cwd=d.name,
                           capture_output=True, text=True)
        out = None
        if r.returncode == 0:
            with open(os.path.join(d.name, 'p.btap'), 'rb') as f:
                out = f.read()
        return r, out

    def test_default_and_both_values_give_identical_output(self):
        r0, a = self.run_asm()
        r1, b = self.run_asm('--cpu', 'bc8183')
        r2, c = self.run_asm('--cpu', 'bc8186')
        self.assertEqual((r0.returncode, r1.returncode, r2.returncode), (0, 0, 0))
        self.assertEqual(a, b)
        self.assertEqual(a, c)

    def test_bad_value_is_exit_2(self):
        r, _ = self.run_asm('--cpu', 'bc9000')
        self.assertEqual(r.returncode, 2)


if __name__ == '__main__':
    unittest.main()
