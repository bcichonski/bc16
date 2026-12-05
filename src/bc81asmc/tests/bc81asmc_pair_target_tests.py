import contextlib
import io
import unittest

import bc81asmc
from bc81asmc_diag import AssemblerError
from bc81asmc_grammar import program


def compile_source(source):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.compile(program.parse(source), False)


def errors_of(source):
    '''(line, column, message) of every diagnostic compile() raises for the source.'''
    with contextlib.redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(AssemblerError) as cm:
            bc81asmc.compile(program.parse(source), False)
    return [(d.line, d.column, d.message) for d in cm.exception.diagnostics]


PAIRS = "(use csci, dsdi or sssi)"


class TestCalJmpPairTarget(unittest.TestCase):
    """#160 (A16): cal and jmp take only the pairs csci, dsdi, sssi."""

    def test_cal_af_rejected_with_position(self):
        self.assertEqual(errors_of("nop\n  cal af\n"), [(2, 3,
            "cannot encode 'cal af': cal af is not allowed: the call address would be read from a:f, "
            "and f holds the flags (use a pair csci, dsdi or sssi)")])

    def test_jmp_af_rejected_with_position(self):
        for test in ('z', 'nz', 'c'):
            with self.subTest(test):
                text = "jmp {0}, af".format(test)
                self.assertEqual(errors_of("nop\n  " + text + "\n"), [(2, 3,
                    "cannot encode '{0}': jmp af is not allowed: the jump address would be read from a:f, "
                    "and f holds the flags (use a pair csci, dsdi or sssi)".format(text))])

    def test_non_pairs_rejected(self):
        for op in ('ssci', 'aci', 'fa', 'cics'):
            for text, mnemonic in (("cal " + op, 'cal'), ("jmp z, " + op, 'jmp')):
                with self.subTest(text):
                    self.assertEqual(errors_of("nop\n  " + text + "\n"), [(2, 3,
                        "cannot encode '{0}': '{1}' is not a pair for {2} {3}".format(text, op, mnemonic, PAIRS))])

    def test_rejected_lines_emit_nothing_and_assembly_goes_on(self):
        errs = errors_of("cal af\nnop\njmp z, af\nkil\ncal ssci\n")
        self.assertEqual([e[:2] for e in errs], [(1, 1), (3, 1), (5, 1)])
        self.assertEqual(list(compile_source("nop\nkil\n").bytes), [0x00, 0xf0])

    def test_valid_pairs_keep_their_bytes(self):
        for text, want in (('cal csci', [0xa0, 0x80]), ('cal dsdi', [0xa0, 0x90]), ('cal sssi', [0xa0, 0xd0]),
                           ('jmp z, csci', [0x60, 0x08]), ('jmp z, dsdi', [0x60, 0x09]),
                           ('jmp z, sssi', [0x60, 0x0d]), ('jmp nz, sssi', [0x64, 0x0d])):
            with self.subTest(text):
                self.assertEqual(list(compile_source(text + "\n").bytes), want)


class TestJrxRegisterTarget(unittest.TestCase):
    """#160 (A16): jrx t, r takes one register of the pairs csci, dsdi, sssi."""

    def test_a_and_f_rejected_with_position(self):
        for reg in ('a', 'f'):
            with self.subTest(reg):
                text = "jrx z, " + reg
                self.assertEqual(errors_of("nop\n  " + text + "\n"), [(2, 3,
                    "cannot encode '{0}': jrx {1} is not allowed: the relative offset would be read from a:f, "
                    "and f holds the flags (use a register of a pair: cs, ds or ss, or ci, di or si)".format(text, reg))])

    def test_pc_rejected(self):
        self.assertEqual(errors_of("jrx z, pc\n"), [(1, 1,
            "cannot encode 'jrx z, pc': 'pc' is not a register of a pair for jrx "
            "(use cs, ds or ss, or ci, di or si)")])

    def test_rejected_lines_emit_nothing_and_assembly_goes_on(self):
        errs = errors_of("jrx z, a\nnop\njrx nz, f\nkil\n")
        self.assertEqual([e[:2] for e in errs], [(1, 1), (3, 1)])

    def test_pair_registers_keep_their_bytes(self):
        for text, want in (('jrx z, cs', [0xe2, 0x88]), ('jrx z, ci', [0xe2, 0x84]),
                           ('jrx nz, ds', [0xe2, 0xc9]), ('jrx z, di', [0xe2, 0x85]),
                           ('jrx z, ss', [0xe2, 0x8d]), ('jrx z, si', [0xe2, 0x8c])):
            with self.subTest(text):
                self.assertEqual(list(compile_source(text + "\n").bytes), want)

    def test_label_forms_unchanged(self):
        self.assertEqual(list(compile_source("jrx z, :x\nx: nop\n").bytes)[0], 0xe1)
        self.assertEqual(list(compile_source("jmp z, :x\ncal :x\nx: nop\n").bytes)[0], 0x68)


if __name__ == '__main__':
    unittest.main()
