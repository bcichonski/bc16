"""`#code`, `#heap` and `#codelimit` lines (A15): the pre-pass accepts them, `--obj` writes one `ad` record each
in source order (repeats included), flat mode drops them, and a malformed one is a positioned error."""
import contextlib
import io
import os
import tempfile
import unittest

import bc81asmc
import bc81asmc_pre as pre
import bof
from bc81asmc_diag import AssemblerError

BODY = "start: nop\nkil\n"


class AddrCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, 'prog.basm')

    def assemble(self, text, obj=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return bc81asmc.assemble_text(text, self.path, obj=obj)

    def object_records(self, text):
        return bof.read_records(self.assemble(text, obj=True).object_bytes)

    def addr_records(self, text):
        return [(r.fields['kind'], r.fields['value']) for r in self.object_records(text) if r.tag == bof.TAG_ADDR]

    def raises(self, text, obj=False):
        with self.assertRaises(AssemblerError) as raised:
            self.assemble(text, obj=obj)
        return raised.exception.diagnostics


class TestAddrRecords(AddrCase):
    def test_code_writes_addr_record(self):
        self.assertEqual(self.addr_records("#code 0x6000\n" + BODY), [(bof.ADDR_CODE, 0x6000)])

    def test_heap_writes_addr_record(self):
        self.assertEqual(self.addr_records("#heap 0xf000\n" + BODY), [(bof.ADDR_HEAP, 0xf000)])

    def test_codelimit_writes_addr_record(self):
        self.assertEqual(self.addr_records("#codelimit 0x5d00\n" + BODY), [(bof.ADDR_CODELIMIT, 0x5d00)])

    def test_all_three_in_source_order(self):
        text = "#heap 0xf000\n#codelimit 0x5d00\n#code 0x6000\n" + BODY
        self.assertEqual(self.addr_records(text), [(bof.ADDR_HEAP, 0xf000), (bof.ADDR_CODELIMIT, 0x5d00),
                                                   (bof.ADDR_CODE, 0x6000)])

    def test_repeats_are_all_written_in_order(self):
        text = "#code 0x6000\n#heap 0xf000\n#code 0x7000\n#code 0x6000\n" + BODY
        self.assertEqual(self.addr_records(text), [(bof.ADDR_CODE, 0x6000), (bof.ADDR_HEAP, 0xf000),
                                                   (bof.ADDR_CODE, 0x7000), (bof.ADDR_CODE, 0x6000)])

    def test_spellings_of_the_b_compiler_give_the_same_value(self):
        for spelling in ("0x6000", "0X6000", "6000", "0x6000 ; note", "0x0000006000"):
            with self.subTest(spelling=spelling):
                self.assertEqual(self.addr_records("#code " + spelling + "\n" + BODY), [(bof.ADDR_CODE, 0x6000)])

    def test_upper_bound_is_0xffff(self):
        self.assertEqual(self.addr_records("#heap 0xffff\n" + BODY), [(bof.ADDR_HEAP, 0xffff)])
        self.assertIn("malformed #heap", self.raises("#heap 0x10000\n" + BODY)[0].message)

    def test_addr_records_come_before_the_code_they_precede(self):
        tags = [r.tag for r in self.object_records("#code 0x6000\n" + BODY)]
        self.assertLess(tags.index(bof.TAG_ADDR), tags.index(bof.TAG_CODE))

    def test_interleaved_with_link_need_records_in_source_order(self):
        text = "#link stdio\n#code 0x6000\nstart: nop\n#link runtime\n#heap 0xf000\nkil\n"
        records = [(r.tag, r.fields.get('name', r.fields.get('kind'))) for r in self.object_records(text)
                   if r.tag in (bof.TAG_NEED, bof.TAG_ADDR)]
        self.assertEqual(records, [(bof.TAG_NEED, 'STDIO'), (bof.TAG_ADDR, bof.ADDR_CODE),
                                   (bof.TAG_NEED, 'RUNTIME'), (bof.TAG_ADDR, bof.ADDR_HEAP)])

    def test_dump_shows_addr_lines(self):
        data = self.assemble("#code 0x6000\n#codelimit 0x5d00\n" + BODY, obj=True).object_bytes
        text = bof.dump(data)
        self.assertIn('ADDR     #code 6000', text)
        self.assertIn('ADDR     #codelimit 5d00', text)

    def test_object_with_org_file_still_gets_addr_records(self):
        text = "#code 0x6000\n.org 0x0100\n" + BODY
        self.assertEqual(self.addr_records(text), [(bof.ADDR_CODE, 0x6000)])

    def test_prepass_lists_each_directive_in_reading_order(self):
        with contextlib.redirect_stdout(io.StringIO()):
            result = pre.prepass("#code 0x6000\nnop\n#code 0x7000\n#codelimit 0x5d00\n", self.path)
        self.assertEqual([(d.kind, d.value, d.line) for d in result.addr_directives],
                         [(bof.ADDR_CODE, 0x6000, 1), (bof.ADDR_CODE, 0x7000, 3), (bof.ADDR_CODELIMIT, 0x5d00, 4)])
        self.assertEqual(result.text, ";\nnop\n;\n;\n")


class TestMalformed(AddrCase):
    def test_missing_value_is_positioned_error(self):
        diags = self.raises("#code\n" + BODY)
        self.assertEqual(len(diags), 1)
        self.assertEqual((diags[0].line, diags[0].column), (1, 1))
        self.assertEqual(diags[0].message, 'malformed #code (expected: #code 0xHHHH, an address up to 0xffff)')

    def test_bad_digits_and_extra_operands_are_errors(self):
        for line in ("#code 0x", "#code 0xzz", "#heap 1 2", "#codelimit 0x6000 0x7000", "#codelimit 0x6g00"):
            with self.subTest(line=line):
                diags = self.raises(line + "\n" + BODY)
                self.assertEqual(len(diags), 1)
                self.assertEqual(diags[0].line, 1)
                self.assertTrue(diags[0].message.startswith('malformed #'), diags[0].message)

    def test_error_position_is_the_line_and_the_hash_column(self):
        diags = self.raises("nop\n   #heap 0x1ffff\nkil\n")
        self.assertEqual((diags[0].line, diags[0].column), (2, 4))

    def test_malformed_is_an_error_in_flat_mode_too(self):
        diags = self.raises("#codelimit\n" + BODY)
        self.assertEqual(diags[0].line, 1)

    def test_addr_line_in_a_header_is_not_a_directive(self):
        header = os.path.join(self._tmp.name, 'a.h')
        with open(header, 'w', encoding='utf8', newline='') as f:
            f.write("#code 0x6000\n")
        diags = self.raises("#include a.h\n" + BODY)
        self.assertEqual(diags[0].file, header)
        self.assertIn('unexpected line in a header', diags[0].message)


class TestFlatMode(AddrCase):
    def test_flat_bytes_identical_with_and_without_the_lines(self):
        plain = self.assemble(BODY)
        with_lines = self.assemble("#code 0x6000\n#heap 0xf000\n#codelimit 0x5d00\n#code 0x6000\n" + BODY)
        self.assertEqual(bytes(with_lines.bytes), bytes(plain.bytes))
        self.assertEqual(with_lines.startaddr, plain.startaddr)
        self.assertEqual(with_lines.label_addresses, plain.label_addresses)

    def test_flat_line_is_a_blank_comment_line_with_no_address(self):
        with_line = self.assemble("nop\n#code 0x6000\nkil\n")
        self.assertEqual(bytes(with_line.bytes), bytes(self.assemble("nop\nkil\n").bytes))

    def test_flat_mode_writes_no_object_records(self):
        self.assertFalse(hasattr(self.assemble("#code 0x6000\n" + BODY), 'object_bytes'))


if __name__ == '__main__':
    unittest.main()
