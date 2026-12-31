"""Placement directives through the host compiler, IR expander and assembler."""
from pathlib import Path
import tempfile
import unittest

import bc_ir
import bc_tok
import bof
from tests.bc_ir_expand_tests import ASMC, BC, run


MAIN = '#code 4000\n#heap 0xf000\nword main() { return 0; }\n'


class PlacementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / 'prog.b'

    def compile(self, source, *flags, status=0):
        self.source.write_text(source, encoding='utf8')
        result = run([BC, *flags, str(self.source)])
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def object_routes(self, source):
        self.compile(source, '--obj')
        direct = self.source.with_suffix('.o').read_bytes()
        self.compile(source, '--ir')
        ir = self.source.with_suffix('.ir').read_bytes()
        self.assertEqual(bc_ir.encode(bc_ir.decode(ir)), ir)
        expanded = bc_ir.expand(ir)
        basm = self.source.with_suffix('.basm')
        basm.write_text(expanded, encoding='utf8')
        self.source.with_suffix('.o').unlink()
        result = run([ASMC, '--obj', str(basm)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.source.with_suffix('.o').read_bytes(), direct)
        return expanded, ir, bof.read_records(direct)

    def test_records_in_source_order_with_repeats(self):
        source = ('#code 4000\n#stack 0XC123\n#heap f000\n#overlay 8000\n'
                  '#codelimit 7000\n#stack 0xc123\nword f() { return 1; }\n')
        expected = [(0, 0x4000), (3, 0xc123), (1, 0xf000), (4, 0x8000),
                    (2, 0x7000), (3, 0xc123)]
        self.compile(source, '--tok')
        tokens = bc_tok.decode(self.source.with_suffix('.tok').read_bytes())
        self.assertEqual([v for k, v in tokens if k == 'ADDR'], expected)
        text, ir, records = self.object_routes(source)
        self.assertEqual([v for k, v in bc_ir.decode(ir) if k == 'ADDR'], expected)
        self.assertIn('ADDR stack 0xc123', bc_ir.dump(ir))
        self.assertIn('ADDR overlay 0x8000', bc_ir.dump(ir))
        self.assertEqual([(r.fields['kind'], r.fields['value']) for r in records
                          if r.tag == bof.TAG_ADDR], expected)
        self.assertNotIn('__stack', text)

    def test_entry_stub_in_both_routes(self):
        for directive, head, unused in [('', '__end', '__stack'), ('#stack c123\n', '__stack', '__end')]:
            with self.subTest(head=head):
                text, _, records = self.object_routes(MAIN + directive)
                externs = [r.fields['name'] for r in records if r.tag == bof.TAG_EXTRN]
                self.assertIn(head, externs)
                self.assertNotIn(unused, externs)
                self.assertIn('mov csci, :' + head + '\n                mov xsxi, csci', text)
                self.assertIn('mov csci, :__heap', text)

    def flat(self, source):
        self.compile(source)
        return self.source.with_suffix('.basm').read_text(encoding='utf8')

    def test_flat_ignores_overlay_and_sets_literal_stack_head(self):
        plain = self.flat(MAIN)
        self.assertEqual(self.flat(MAIN + '#overlay 8000\n'), plain)
        placed = self.flat(MAIN + '#stack c123\n#overlay 8000\n')
        self.assertIn('mov cs, 0xc1\n                mov ci, 0x23\n                mov xsxi, csci', placed)
        self.assertIn('.assert :sys_codeend < 0xc123', placed)
        self.assertIn('.assert :sys_codeend < 0xf000', placed)
        self.assertNotIn('.assert :sys_codeend < 0x8000', placed)
        basm = str(self.source.with_suffix('.basm'))
        self.assertEqual(run([ASMC, basm]).returncode, 0)
        self.flat(MAIN + '#stack 4000\n')
        result = run([ASMC, basm])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('sys_codeend', result.stdout + result.stderr)

    def test_malformed_addresses_like_heap(self):
        for flags in ((), ('--obj',), ('--ir',), ('--tok',)):
            for name in ('stack', 'overlay'):
                with self.subTest(flags=flags, name=name):
                    line = '  #' + name + ' xyz'
                    result = self.compile(line + '\n' + MAIN, *flags, status=1)
                    self.assertIn('prog.b:1:3: error: malformed address: ' + line.strip(), result.stderr)

    def test_unknown_address_kind(self):
        with self.assertRaises(bc_tok.TokError):
            bc_tok.encode([('A.B', 10, ('ADDR', (5, 0)))])
        with self.assertRaises(bc_tok.TokFormatError):
            bc_tok.decode(b'T\x01\x08\x05\x00\x00\x00')
        with self.assertRaises(bc_ir.IrError):
            bc_ir.encode([('ADDR', (5, 0))])
        with self.assertRaises(bc_ir.IrFormatError):
            bc_ir.expand(b'I\x01\x04\x05\x00\x00\x00')
