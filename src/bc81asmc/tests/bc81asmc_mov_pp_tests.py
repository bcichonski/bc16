"""`mov pp, :label` and `mov pp, 0xHHHH` (#300): the pair load as one 4-byte unit. Expected values are explicit
`mov hi, 0xHH` / `mov lo, 0xLL` lines, never the text of another spelling."""
import contextlib
import io
import unittest

import bc81asmc
import bc81asmc_listing
import bof
from bc81asmc_diag import AssemblerError
from bc81asmc_grammar import program

PAIRS = (('csci', 'cs', 'ci'), ('dsdi', 'ds', 'di'), ('af', 'a', 'f'), ('sssi', 'ss', 'si'))


def build(source, cpu='bc8183'):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(source, 'prog.basm', cpu=cpu)


def code(source, cpu='bc8183'):
    return list(build(source, cpu).bytes)


def errors_of(source, cpu='bc8183'):
    with unittest.TestCase().assertRaises(AssemblerError) as cm:
        build(source, cpu)
    return [d.message for d in cm.exception.diagnostics]


def explicit(first, second, value):
    return "mov {0}, 0x{1:02x}\nmov {2}, 0x{3:02x}\n".format(first, value >> 8, second, value & 0xff)


class TestMovPairLabel(unittest.TestCase):
    def test_every_pair_backward_label(self):
        for pair, first, second in PAIRS:
            self.assertEqual(code(".org 0x1234\nx: nop\nmov {0}, :x\n".format(pair)),
                             code(".org 0x1234\nx: nop\n" + explicit(first, second, 0x1234)), pair)

    def test_every_pair_forward_label(self):
        for pair, first, second in PAIRS:
            self.assertEqual(code(".org 0x0200\nmov {0}, :x\nx: nop\n".format(pair)),
                             code(".org 0x0200\n" + explicit(first, second, 0x0204) + "x: nop\n"), pair)

    def test_label_at_zero(self):
        self.assertEqual(code("x: mov csci, :x\n"), code("x: " + explicit('cs', 'ci', 0)))
        self.assertEqual(code("x: mov af, :x\n"), code("x: mov a, 0x00\nmov f, 0x00\n"))

    def test_def_name_as_label(self):
        self.assertEqual(code(".def k, 0x0abc\nmov dsdi, :k\n"), code(explicit('ds', 'di', 0x0abc)))

    def test_af_registers(self):
        data = code(".org 0x0102\nx: mov af, :x\n")
        self.assertEqual(data, code(".org 0x0102\nx: mov a, 0x01\nmov f, 0x02\n"))
        self.assertEqual(len(data), 4)

    def test_hilo_fix_in_object(self):
        with contextlib.redirect_stdout(io.StringIO()):
            data = bc81asmc.assemble_text("x: nop\nmov dsdi, :x\n", 'prog.basm', obj=True).object_bytes
        found = []
        body = b''
        for r in bof.read_records(data):
            if r.tag == bof.TAG_CODE:
                body = r.fields['bytes']
            elif r.tag == bof.FIX_HILO:
                found.extend((r.tag, o, t) for o, t in r.fields['entries'])
        self.assertEqual(found, [(bof.FIX_HILO, 2, 0x8000)])
        self.assertEqual((body[2], body[4]), (0, 0))
        self.assertEqual(len(body), 5)

    def test_listing_row_is_four_bytes(self):
        src = ".org 0x0100\nmov csci, :x\nx: nop\n"
        ctx = build(src)
        rows = [r for r in bc81asmc_listing.format_listing(src, ctx).split('\n') if 'mov' in r]
        self.assertEqual(len(rows), 1)
        expected = ' '.join('%02x' % b for b in code(".org 0x0100\n" + explicit('cs', 'ci', 0x0104) + "x: nop\n")[:4])
        self.assertEqual(rows[0][6:17].strip(), expected)

    def test_bc8186_pairs_on_bc8186(self):
        self.assertEqual(code(".org 0x0200\nx: mov esei, :x\n", 'bc8186'),
                         code(".org 0x0200\nx: " + explicit('es', 'ei', 0x0200), 'bc8186'))
        self.assertEqual(code(".org 0x0200\nx: mov xsxi, :x\n", 'bc8186'),
                         code(".org 0x0200\nx: " + explicit('xs', 'xi', 0x0200), 'bc8186'))

    def test_bc8186_pairs_rejected_on_bc8183(self):
        for pair in ('esei', 'xsxi'):
            messages = errors_of("x: mov {0}, :x\n".format(pair))
            self.assertEqual(len(messages), 1, messages)
            self.assertIn('bc8183', messages[0])
            self.assertIn(pair[:2], messages[0])


class TestMovPairConstant(unittest.TestCase):
    def test_every_pair(self):
        for pair, first, second in PAIRS:
            self.assertEqual(code("mov {0}, 0xa1b2\n".format(pair)), code(explicit(first, second, 0xa1b2)), pair)
            self.assertEqual(len(code("mov {0}, 0xa1b2\n".format(pair))), 4)

    def test_af_is_a_and_f(self):
        self.assertEqual(code("mov af, 0x1234\n"), code("mov a, 0x12\nmov f, 0x34\n"))

    def test_zero(self):
        self.assertEqual(code("mov csci, 0x0000\n"), code("mov cs, 0x00\nmov ci, 0x00\n"))

    def test_defined_name(self):
        self.assertEqual(code("#define K 0x5678\nmov dsdi, K\n"), code("mov ds, 0x56\nmov di, 0x78\n"))

    def test_no_fix_in_object(self):
        with contextlib.redirect_stdout(io.StringIO()):
            data = bc81asmc.assemble_text("mov dsdi, 0x1234\n", 'prog.basm', obj=True).object_bytes
        self.assertEqual([r.tag for r in bof.read_records(data) if r.tag == bof.FIX_HILO], [])

    def test_listing_row_is_four_bytes(self):
        src = ".org 0x0100\nmov csci, 0x1234\n"
        rows = [r for r in bc81asmc_listing.format_listing(src, build(src)).split('\n') if 'mov' in r]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0:4], '0100')

    def test_bc8186_pairs(self):
        self.assertEqual(code("mov esei, 0x1234\n", 'bc8186'), code("mov es, 0x12\nmov ei, 0x34\n", 'bc8186'))
        self.assertEqual(code("mov xsxi, 0x1234\n", 'bc8186'), code("mov xs, 0x12\nmov xi, 0x34\n", 'bc8186'))

    def test_bc8186_pairs_rejected_on_bc8183(self):
        for pair in ('esei', 'xsxi'):
            messages = errors_of("mov {0}, 0x1234\n".format(pair))
            self.assertEqual(len(messages), 1, messages)
            self.assertIn('bc8183', messages[0])


class TestOtherMovFormsUnchanged(unittest.TestCase):
    def test_register_and_memory_forms(self):
        self.assertEqual(len(code("mov a, 0x12\n")), 2)
        self.assertEqual(len(code("mov a, ci\n")), 2)
        self.assertEqual(len(code("mov a, #dsdi\n")), 2)
        self.assertEqual(len(code("mov #dsdi, a\n")), 2)

    def test_xsxi_forms(self):
        self.assertEqual(len(code("mov xsxi, dsdi\n", 'bc8186')), 2)
        self.assertEqual(len(code("mov dsdi, xsxi\n", 'bc8186')), 2)
        self.assertEqual(len(code("mov dsdi, [xsxi+0x04]\n", 'bc8186')), 3)

    def test_frame_forms(self):
        self.assertEqual(len(code("mov a, #[xsxi+0x04]\n", 'bc8186')), 3)
        self.assertEqual(len(code("mov #[xsxi+0x04], a\n", 'bc8186')), 3)

    def test_mv_is_rejected(self):
        for source in (".mv dsdi, :x\nx: nop\n", ".mv af, :x\nx: nop\n", "x: .mv csci, :x\n"):
            self.assertTrue(errors_of(source), source)
            self.assertTrue(errors_of(source, 'bc8186'), source)


class TestMovPairWholeWord(unittest.TestCase):
    def test_define_named_like_pair_prefix(self):
        for name in ('xsxiValue', 'xsxi2', 'xsxi_'):
            for cpu in ('bc8183', 'bc8186'):
                self.assertEqual(code("#define {0} 0x1234\nmov csci, {0}\n".format(name), cpu),
                                 code(explicit('cs', 'ci', 0x1234)), (name, cpu))
            self.assertEqual(code("#define {0} 0x1234\nmov csci, 0x1234\n".format(name)),
                             code("mov csci, 0x1234\n"))

    def test_define_named_like_two_registers(self):
        # `aci` is a, ci written together but no pair name: a defined `aci` is an immediate for `mov xsxi, aci`
        self.assertEqual(code("#define aci 0x1234\nmov xsxi, aci\n", 'bc8186'),
                         code(explicit('xs', 'xi', 0x1234), 'bc8186'))
        self.assertEqual(code("#define aci 0x1234\nmov csci, aci\n", 'bc8186'),
                         code(explicit('cs', 'ci', 0x1234), 'bc8186'))
        # a real pair name is still the pair
        self.assertEqual(code("mov xsxi, csci\n", 'bc8186'), code("mov xsxi, csci\n", 'bc8186'))
        self.assertTrue(errors_of("mov xsxi, af\n", 'bc8186'))


if __name__ == '__main__':
    unittest.main()
