"""bc --ir (#131): the `.IR` v1 file: encode, decode, the writer from a compile, --dump and the CLI."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BC = os.path.join(HERE, '..', 'bc.py')
BC_IR = os.path.join(HERE, '..', 'bc_ir.py')
sys.path.insert(0, os.path.join(HERE, '..'))

import bc_ir
from bc_ir import IrError, IrFormatError, decode, encode

# `word main() { puts("hi"); return 0; }` with #heap and a prototype (the design example, pinned here for the v1 table)
HELLO_SOURCE = '#heap 0x3000\nword puts(word s);\nword main() { puts("hi"); return 0; }\n'
HELLO_BYTES = (b'\x49\x01'
               + b'\x04\x01\x30\x00'                  # ADDR heap 0x3000
               + b'\x01\x04puts'                      # SYM 0
               + b'\x01\x04main'                      # SYM 1
               + b'\x10\x00\x01\x01'                  # FUNC #1 global
               + b'\x22\x00\x02hi'                    # LDS "hi"
               + b'\x27\x00\x00'                      # STVW 0 (argument)
               + b'\x72\x00\x00'                      # CALL #0
               + b'\x20\x00\x00'                      # LDC 0
               + b'\x12'                              # RET
               + b'\x11'                              # ENDF
               + b'\x00')                             # END

# one example payload per op: every op of the table round-trips
EXAMPLES = {
    'END': None,
    'SYM': ('main',), 'SYMA': ('lbl',), 'LINK': ('std',), 'ADDR': (1, 0x3000),
    'FUNC': (0, 1), 'ENDF': (), 'RET': (),
    'LDC': (0x1234,), 'LDCD': (0xffff,), 'LDS': (b'abc',), 'LDSD': (b'',),
    'LDVB': (-2,), 'LDVW': (300,), 'STVB': (-300,), 'STVW': (0,),
    'PUSH': (), 'POPD': (), 'SWAP': (),
    'DIVC': (), 'MODC': (), 'GEZ': (), 'NEZ': (), 'GTZ': (), 'ORV': (), 'ANDF': (),
    'DEREF': (), 'PEEK': (), 'NOT': (), 'INV': (), 'TEST': (), 'CMP': (), 'CMPR': (), 'CMPK': (0x00ff,),
    'ENTER': (4,), 'LEAVE': (200,), 'CALL': (3,),
    'LABEL': (0,), 'JZ': (1,), 'JNZ': (2,), 'JC': (3,), 'JNC': (4,), 'JMP': (65535,),
    'ASMB': (((0, 0xea), (1, 2), (2, 3), (3, 4)),),
}


def encoded(name, payload):
    return encode([(name, payload)])


class IrFormatTests(unittest.TestCase):
    def test_empty_file_is_header_and_end(self):
        self.assertEqual(b'\x49\x01\x00', encode([]))
        self.assertEqual([], decode(b'\x49\x01\x00'))

    def test_hello_exact_bytes_from_compile(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, 'hello.b'), 'w') as f:
                f.write(HELLO_SOURCE)
            res = subprocess.run([sys.executable, BC, '--ir', 'hello.b'], cwd=tmp, stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True)
            self.assertEqual(0, res.returncode, res.stderr)
            with open(os.path.join(tmp, 'hello.ir'), 'rb') as f:
                self.assertEqual(HELLO_BYTES, f.read())

    def test_hello_decodes(self):
        ops = decode(HELLO_BYTES)
        self.assertEqual(('ADDR', (1, 0x3000)), ops[0])
        self.assertEqual(['SYM', 'SYM', 'FUNC'], [name for name, _ in ops[1:4]])
        self.assertEqual(('LDS', (b'hi',)), ops[4])
        self.assertEqual(HELLO_BYTES, encode(ops))

    def test_every_op_is_covered_and_round_trips(self):
        for op in bc_ir.OPS_BY_CODE.values():
            if op.name in ('END',) or op.name.startswith('BIN '):
                continue
            self.assertIn(op.name, EXAMPLES, op.name)
        ops = [(name, payload) for name, payload in EXAMPLES.items() if payload is not None]
        ops += [(op.name, ()) for op in bc_ir.OPS_BY_CODE.values() if op.name.startswith('BIN ')]
        for name, payload in ops:
            with self.subTest(name):
                data = encoded(name, payload)
                self.assertEqual(bc_ir.OPS[name].code, data[2])
                self.assertEqual([(name, payload)], decode(data))
        self.assertEqual(ops, decode(encode(ops)))

    def test_payload_bytes(self):
        self.assertEqual(b'\x49\x01\x20\x12\x34\x00', encoded('LDC', (0x1234,)))
        self.assertEqual(b'\x49\x01\x04\x02\xab\xcd\x00', encoded('ADDR', (2, 0xabcd)))
        self.assertEqual(b'\x49\x01\x90\x02\x00\xea\x03\x00\x07\x00', encoded('ASMB', (((0, 0xea), (3, 7)),)))

    def test_signed_offsets(self):
        self.assertEqual(b'\x49\x01\x25\xff\xfe\x00', encoded('LDVW', (-2,)))
        self.assertEqual(b'\x49\x01\x26\x80\x00\x00', encoded('STVB', (-32768,)))
        self.assertEqual(b'\x49\x01\x24\x7f\xff\x00', encoded('LDVB', (32767,)))
        self.assertEqual([('LDVW', (-2,))], decode(b'\x49\x01\x25\xff\xfe\x00'))
        self.assertEqual([('STVB', (-32768,))], decode(b'\x49\x01\x26\x80\x00\x00'))
        for value in (-32769, 32768):
            with self.assertRaises(IrError):
                encoded('LDVW', (value,))

    def test_long_string(self):
        for size in (255, 256, 265, 70000 - 5000):
            with self.subTest(size):
                data = bytes(range(256)) * (size // 256 + 1)
                data = data[:size]
                raw = encoded('LDSD', (data,))
                self.assertEqual(b'\x23' + size.to_bytes(2, 'big') + data, raw[2:-1])
                self.assertEqual([('LDSD', (data,))], decode(raw))
        with self.assertRaises(IrError):
            encoded('LDS', (b'x' * 65536,))

    def test_encode_errors(self):
        for name, payload in (('LDC', (0x10000,)), ('LDC', (-1,)), ('LDC', ()), ('FUNC', (0, 256)),
                              ('SYM', ('x' * 256,)), ('NOPE', ()), ('END', ()), ('ASMB', (((0, 256),),)),
                              ('ASMB', (((9, 1),),))):
            with self.subTest(name, payload=payload):
                with self.assertRaises(IrError):
                    encoded(name, payload)

    def test_decode_errors(self):
        for data in (b'', b'\x49', b'\x54\x01\x00', b'\x49\x02\x00', b'\x49\x01', b'\x49\x01\x20\x00',
                     b'\x49\x01\xff\x00', b'\x49\x01\x00\x00', b'\x49\x01\x22\x00\x05ab\x00',
                     b'\x49\x01\x90\x01\x07\x00\x00', b'\x49\x01\x01\x05ab\x00'):
            with self.subTest(data=data):
                with self.assertRaises(IrFormatError):
                    decode(data)


class IrDumpTests(unittest.TestCase):
    def test_dump_one_op_per_line(self):
        lines = bc_ir.dump(HELLO_BYTES).splitlines()
        self.assertEqual(['ADDR heap 0x3000', 'SYM puts', 'SYM main', 'FUNC #1 main global', "LDS 2 'hi'", 'STVW 0',
                          'CALL #0 puts', 'LDC 0x0000', 'RET', 'ENDF'], lines)

    def test_dump_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'x.ir')
            with open(path, 'wb') as f:
                f.write(HELLO_BYTES)
            res = subprocess.run([sys.executable, BC_IR, '--dump', path], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True)
            self.assertEqual(0, res.returncode, res.stderr)
            self.assertEqual(bc_ir.dump(HELLO_BYTES), res.stdout)
            with open(path, 'wb') as f:
                f.write(b'junk')
            res = subprocess.run([sys.executable, BC_IR, '--dump', path], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True)
            self.assertEqual(1, res.returncode)
            self.assertIn('bad header', res.stderr)


class IrCliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), 'w') as f:
            f.write(text)

    def bc(self, *args):
        return subprocess.run([sys.executable, BC] + list(args), cwd=self.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def test_writes_ir_beside_source_only(self):
        os.mkdir(os.path.join(self.tmp, 'sub'))
        self.write(os.path.join('sub', 'hello.b'), HELLO_SOURCE)
        res = self.bc('--ir', os.path.join('sub', 'hello.b'))
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertEqual('bc: {0} -> {1}'.format(os.path.join('sub', 'hello.b'), os.path.join('sub', 'hello.ir')),
                         res.stdout.strip())
        self.assertEqual(['hello.b', 'hello.ir'], sorted(os.listdir(os.path.join(self.tmp, 'sub'))))

    def test_verbose_writes_only_ir(self):
        self.write('hello.b', HELLO_SOURCE)
        res = self.bc('--ir', '--verbose', 'hello.b')
        self.assertEqual(0, res.returncode, res.stderr)
        self.assertEqual(['hello.b', 'hello.ir'], sorted(os.listdir(self.tmp)))

    def test_link_and_addr_in_source_order_and_symbols(self):
        self.write('x.b', '#heap 0x3000\n#link std\n#code 0x1000\nword f();\nword g() { return 1; }\n'
                          'word main() { asm 1, :f, lo(:zz), :f; return g(); }\n')
        res = self.bc('--ir', 'x.b')
        self.assertEqual(0, res.returncode, res.stderr)
        with open(os.path.join(self.tmp, 'x.ir'), 'rb') as f:
            lines = bc_ir.dump(f.read()).splitlines()
        self.assertEqual(['ADDR heap 0x3000', 'LINK std', 'ADDR code 0x1000', 'SYM f', 'SYM g', 'SYM main'], lines[:6])
        self.assertIn('FUNC #1 g global', lines)
        self.assertEqual(['SYMA f', 'SYMA zz'], [l for l in lines if l.startswith('SYMA')])
        self.assertIn('ASMB [0x01, :f, lo(:zz), :f]', lines)
        self.assertIn('CALL #1 g', lines)

    def test_compile_error_exit_1_no_file_and_stale_removed(self):
        self.write('bad.b', '#heap 0x3000\nword main() { return nope; }\n')
        self.write('bad.ir', 'stale')
        res = self.bc('--ir', 'bad.b')
        self.assertEqual(1, res.returncode)
        self.assertEqual(['bad.b'], os.listdir(self.tmp))

    def test_missing_heap_is_the_object_mode_error(self):
        self.write('x.b', 'word main() { return 0; }\n')
        res = self.bc('--ir', 'x.b')
        self.assertEqual(1, res.returncode)
        self.assertEqual(['x.b'], os.listdir(self.tmp))

    def test_stale_ir_replaced_on_success(self):
        self.write('hello.b', HELLO_SOURCE)
        self.write('hello.ir', 'stale')
        self.assertEqual(0, self.bc('--ir', 'hello.b').returncode)
        with open(os.path.join(self.tmp, 'hello.ir'), 'rb') as f:
            self.assertEqual(HELLO_BYTES, f.read())

    def test_conflicting_options_rejected(self):
        self.write('hello.b', HELLO_SOURCE)
        for flag in ('--obj', '--tok', '--btap'):
            with self.subTest(flag):
                res = self.bc('--ir', flag, 'hello.b')
                self.assertEqual(2, res.returncode)
        self.assertEqual(['hello.b'], os.listdir(self.tmp))

    def test_text_asm_has_no_ir_form(self):
        self.write('t.b', '#heap 0x3000\nword main() { asm "nop"; return 0; }\n')
        res = self.bc('--ir', '--asm-extensions', 't.b')
        self.assertEqual(1, res.returncode)
        self.assertIn('asm "nop" has no .IR form', res.stderr)
        self.assertEqual(['t.b'], os.listdir(self.tmp))

    def test_obj_output_unchanged_by_ir_support(self):
        self.write('hello.b', HELLO_SOURCE)
        self.assertEqual(0, self.bc('--ir', 'hello.b').returncode)
        self.assertEqual(0, self.bc('--obj', 'hello.b').returncode)
        self.assertEqual(['hello.b', 'hello.ir', 'hello.o', 'hello.obj.basm'], sorted(os.listdir(self.tmp)))


if __name__ == '__main__':
    unittest.main()
