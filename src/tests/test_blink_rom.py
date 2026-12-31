"""Unit tests of the ROM link mode of src/blink.py (`--rom`, G18, #252 T7) and the link-time asserts.

Most objects are built with `bof.BofWriter`, so each case is exact. One test assembles a two-module ROM
with `bc81asmc --obj` and compares the linked image with the flat assembly of the same text.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import blink
import bof

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASM_DIR = os.path.join(SRC, 'bc81asmc')
BLINK = os.path.join(SRC, 'blink.py')


def call(w, symbol):
    """`cal :symbol` (3 bytes) through an ABS16 fix."""
    k = w.extrn(symbol)
    w.code(bytes((0xa8, k >> 8, k & 0xff)), [(bof.FIX_ABS16, 1)])


def rom_main(*symbols, address=0x0000, size=0, needs=()):
    """The main object: one SECTABS section at `address` that calls each symbol, `size` filler
    bytes and `ret`; global `start` at its first byte."""
    def build(w):
        for n in needs:
            w.need(n)
        w.sectabs(address, 'ROM')
        w.globl('start')
        for s in symbols:
            call(w, s)
        if size:
            w.code(bytes(size))
        w.code(b'\xb0')
    return build


def module(*sections):
    """A relocatable module: each section is (name, global or None, bytes)."""
    def build(w):
        for name, glob, data in sections:
            w.sectstat(name)
            if glob:
                w.globl(glob)
            w.code(data)
    return build


class RomTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='blink_rom_test_')
        self.main_dir = os.path.join(self.tmp, 'main')
        self.lib_dir = os.path.join(self.tmp, 'lib')
        os.mkdir(self.main_dir)
        os.mkdir(self.lib_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def obj(self, name, build, folder=None):
        w = bof.BofWriter(name)
        build(w)
        w.end()
        with open(os.path.join(folder or self.main_dir, blink.object_file_name(name)), 'wb') as fh:
            fh.write(w.getvalue())

    def rom(self, name='ROM', asserts=None, out=None):
        return blink.link_program(os.path.join(self.main_dir, name.lower()), lib_dir=self.lib_dir,
                                  rom=True, out=out, asserts=asserts)

    def assertOk(self, link):
        self.assertEqual(link.errors, [])

    def assertOneError(self, link, *parts):
        self.assertEqual(len(link.errors), 1, link.errors)
        for p in parts:
            self.assertIn(p, link.errors[0])
        self.assertTrue(link.errors[0].startswith('blink: error: '), link.errors[0])

    def run_blink(self, *args):
        return subprocess.run([sys.executable, BLINK] + list(args), cwd=SRC, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', errors='replace')


class RomLayoutTests(RomTestCase):

    def test_module_list_is_main_then_needs_without_runtime(self):
        self.obj('RUNTIME', module(('rt', 'rt', b'\x11')), self.lib_dir)
        self.obj('ROM', rom_main(needs=('B', 'A')))
        self.obj('B', lambda w: (w.need('A'), w.need('C'), w.need('ROM')))
        self.obj('A', lambda w: w.need('B'))
        self.obj('C', module(), self.lib_dir)
        link = self.rom()
        self.assertOk(link)
        self.assertEqual([m.name for m in link.modules], ['ROM', 'B', 'A', 'C'])

    def test_references_both_ways_between_main_and_module(self):
        self.obj('ROM', rom_main('util', needs=('UTIL',)))
        def util(w):
            w.sectstat('util')
            w.globl('util')
            call(w, 'start')
        self.obj('UTIL', util)
        link = self.rom()
        self.assertOk(link)
        self.assertEqual(link.code, 0x0000)
        self.assertEqual(link.image, b'\xa8\x00\x04\xb0' + b'\xa8\x00\x00')
        self.assertEqual(link.symbols['util'], 0x0004)
        self.assertEqual(link.symbols['start'], 0x0000)

    def test_every_section_is_kept_in_module_then_section_order(self):
        self.obj('ROM', rom_main(needs=('A', 'B')))
        self.obj('A', module(('a1', None, b'\x01'), ('a2', None, b'\x02\x02')))
        self.obj('B', module(('b1', 'b1', b'\x03')))
        link = self.rom()
        self.assertOk(link)
        self.assertEqual([(s.module.name, s.name) for s in link.kept],
                         [('ROM', 'ROM'), ('A', 'a1'), ('A', 'a2'), ('B', 'b1')])
        self.assertEqual(link.dropped, [])
        self.assertEqual(link.image, b'\xb0\x01\x02\x02\x03')
        self.assertEqual(link.symbols['b1'], 0x0004)

    def test_image_starts_at_the_org_address_and_end_is_defined(self):
        self.obj('ROM', rom_main(address=0x0e00, needs=('A',)))
        self.obj('A', module(('a', 'a', b'\x01\x02')))
        link = self.rom()
        self.assertOk(link)
        self.assertEqual((link.code, link.end, link.size), (0x0e00, 0x0e03, 3))
        self.assertEqual(link.symbols['a'], 0x0e01)
        self.assertEqual(link.symbols['__end'], 0x0e03)
        self.assertNotIn('__heap', link.symbols)

    def test_program_limits_do_not_apply(self):
        def main(w):
            w.addr(bof.ADDR_HEAP, 0x0100)
            w.addr(bof.ADDR_CODELIMIT, 0x0100)
            w.addr(bof.ADDR_CODE, 0x6000)
            rom_main(size=33000)(w)
        self.obj('ROM', main)
        link = self.rom()
        self.assertOk(link)
        self.assertEqual(link.code, 0x0000)
        self.assertEqual(len(link.image), 33001)

    def test_heap_symbol_is_not_defined(self):
        self.obj('ROM', rom_main('__heap'))
        self.assertOneError(self.rom(), 'undefined symbol __heap')


class RomGcTests(RomTestCase):

    def test_gc_compacts_transitive_modules_and_omits_dropped_symbols_from_map(self):
        def util(w):
            w.need('HELPER')
            w.sectstat('unused')
            w.globl('unused')
            w.code(b'\xff')
            w.sectstat('util')
            w.globl('util')
            call(w, 'helper')

        self.obj('ROM', rom_main('util', address=0x1000, needs=('UTIL',)))
        self.obj('UTIL', util)
        self.obj('HELPER', module(('helper', 'helper', b'\xb0'), ('extra', 'extra', b'\x01')))
        name = os.path.join(self.main_dir, 'rom')
        path = name + '.map'
        result = self.run_blink('--rom', '--gc', name, '--map', path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'blink: rom -> rom.b81, 8 bytes, 3 sections kept, 2 dropped\n')
        with open(name + '.b81', 'rb') as f:
            self.assertEqual(f.read(), b'\xa8\x10\x04\xb0\xa8\x10\x07\xb0')
        with open(path) as f:
            self.assertEqual(f.read().splitlines()[1:], [
                '; org 0x1000 end 0x1008', '0x1000 label start', '0x1004 label util',
                '0x1007 label helper', '0x1008 label __end'])

        plain = self.rom()
        self.assertOk(plain)
        self.assertEqual(plain.image, b'\xa8\x10\x05\xb0\xff\xa8\x10\x08\xb0\x01')
        self.assertEqual(plain.report(), 'blink: rom -> rom.b81, 10 bytes, 5 sections kept, 0 dropped')

    def test_only_reached_undefined_references_fail_with_gc(self):
        def util(w):
            w.sectstat('bad')
            w.globl('bad')
            call(w, 'missing')

        self.obj('UTIL', util)
        self.obj('ROM', rom_main(needs=('UTIL',)))
        name = os.path.join(self.main_dir, 'rom')
        self.assertOneError(self.rom(), 'undefined symbol missing')
        link = blink.link_program(name, rom=True, gc=True)
        self.assertOk(link)
        self.assertEqual(link.image, b'\xb0')
        self.assertEqual([s.name for s in link.dropped], ['bad'])

        self.obj('ROM', rom_main('bad', needs=('UTIL',)))
        self.assertOneError(blink.link_program(name, rom=True, gc=True),
                            'undefined symbol missing (used by module UTIL)')

    def test_gc_needs_rom(self):
        result = self.run_blink('--gc', 'rom')
        self.assertEqual(result.returncode, 2)
        self.assertIn('--gc needs --rom', result.stderr)


class RomErrorTests(RomTestCase):

    def test_main_without_absolute_section(self):
        self.obj('ROM', module(('code', 'start', b'\xb0')))
        link = self.rom()
        self.assertOneError(link, 'main module ROM has no absolute section')
        self.assertIsNone(link.image)

    def test_second_absolute_section(self):
        self.obj('ROM', rom_main(needs=('BOOT',)))
        def boot(w):
            w.sectabs(0x0e00, 'BOOT')
            w.code(b'\x01')
        self.obj('BOOT', boot)
        self.assertOneError(self.rom(), 'second absolute section', "'BOOT' of module BOOT", '0e00')

    def test_image_past_ffff(self):
        self.obj('ROM', rom_main(address=0xff00, needs=('A',)))
        self.obj('A', module(('a', None, bytes(0x100))))
        self.assertOneError(self.rom(), 'image end 10001 is beyond the address space')

    def test_image_ending_at_ffff_is_fine(self):
        self.obj('ROM', rom_main(address=0xff00, needs=('A',)))
        self.obj('A', module(('a', None, bytes(0xff))))
        link = self.rom()
        self.assertOk(link)
        self.assertEqual(link.end, 0x10000)

    def test_undefined_symbol(self):
        self.obj('ROM', rom_main('nowhere'))
        self.assertOneError(self.rom(), 'undefined symbol nowhere (used by module ROM)')

    def test_duplicate_global(self):
        self.obj('ROM', rom_main(needs=('A',)))
        self.obj('A', module(('a', 'start', b'\x01')))
        self.assertOneError(self.rom(), 'duplicate symbol start', 'module ROM', 'module A')

    def test_jump_out_of_range(self):
        def main(w):
            w.need('FAR')
            w.sectabs(0x0000, 'ROM')
            k = w.extrn('far')
            w.code(b'\x70\x00', [(bof.FIX_REL7, 1, k)])
        self.obj('ROM', main)
        self.obj('FAR', module(('pad', None, bytes(200)), ('far', 'far', b'\xb0')))
        self.assertOneError(self.rom(), 'relative jump to far out of range')

    def test_missing_module(self):
        self.obj('ROM', rom_main(needs=('GONE',)))
        self.assertOneError(self.rom(), 'module GONE not found')


class RomOutputTests(RomTestCase):

    def std(self):
        self.obj('ROM', rom_main('a', needs=('A',)))
        self.obj('A', module(('a', 'a', b'\x01')))

    def test_cli_writes_name_b81_and_map(self):
        self.std()
        map_path = os.path.join(self.tmp, 'rom.map')
        completed = self.run_blink(os.path.join(self.main_dir, 'rom'), '--rom', '--lib', self.lib_dir,
                                   '--map', map_path)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stdout, 'blink: rom -> rom.b81, 5 bytes, 2 sections kept, 0 dropped\n')
        with open(os.path.join(self.main_dir, 'rom.b81'), 'rb') as fh:
            self.assertEqual(fh.read(), b'\xa8\x00\x04\xb0\x01')
        self.assertFalse(os.path.exists(os.path.join(self.main_dir, 'rom.prg')))
        with open(map_path) as fh:
            self.assertEqual(fh.read(), '; bc81asmc map rom.b81 (linked by blink)\n'
                                        '; org 0x0000 end 0x0005\n'
                                        '0x0000 label start\n'
                                        '0x0004 label a\n'
                                        '0x0005 label __end\n')

    def test_cli_out_names_the_output_and_the_map_header(self):
        self.std()
        out = os.path.join(self.tmp, 'bcos_v9.b81')
        map_path = os.path.join(self.tmp, 'rom.map')
        completed = self.run_blink(os.path.join(self.main_dir, 'rom'), '--rom', '--out', out,
                                   '--lib', self.lib_dir, '--map', map_path)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        with open(out, 'rb') as fh:
            self.assertEqual(fh.read(), b'\xa8\x00\x04\xb0\x01')
        with open(map_path) as fh:
            self.assertEqual(fh.readline(), '; bc81asmc map bcos_v9.b81 (linked by blink)\n')

    def test_cli_out_needs_rom(self):
        self.std()
        completed = self.run_blink(os.path.join(self.main_dir, 'rom'), '--out', os.path.join(self.tmp, 'x'))
        self.assertEqual(completed.returncode, 2)
        self.assertIn('--out needs --rom', completed.stderr)

    def test_cli_error_writes_nothing(self):
        self.obj('ROM', rom_main('nowhere'))
        map_path = os.path.join(self.tmp, 'rom.map')
        completed = self.run_blink(os.path.join(self.main_dir, 'rom'), '--rom', '--lib', self.lib_dir,
                                   '--map', map_path)
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout, '')
        self.assertIn('blink: error: undefined symbol nowhere', completed.stderr)
        self.assertEqual(os.listdir(self.main_dir), ['rom.o'])
        self.assertFalse(os.path.exists(map_path))

    def test_program_mode_output_is_unchanged(self):
        link = blink.Link('HELLO', self.main_dir, self.lib_dir)
        self.assertEqual(link.output_path, os.path.join(self.main_dir, 'hello.prg'))


class LinkAssertTests(RomTestCase):

    def std(self):
        self.obj('ROM', rom_main(needs=('A',)))
        def a(w):
            w.sectstat('a')
            w.code(b'\x00\x00')
            w.globl('user_mem')
            w.code(b'\x01')
            w.abs_symbol(0x0008, 'os_metacall')
        self.obj('A', a)

    def test_passing_asserts(self):
        self.std()
        link = self.rom(asserts=[blink.LinkAssert(':user_mem <= 0x0d80'),
                                 blink.LinkAssert(':user_mem = 0x0003'),
                                 blink.LinkAssert(':start < :user_mem'),
                                 blink.LinkAssert(':os_metacall != 0x09'),
                                 blink.LinkAssert(':__end > :user_mem')])
        self.assertOk(link)

    def test_failed_assert_is_an_error(self):
        self.std()
        link = self.rom(asserts=[blink.LinkAssert(':user_mem <= 0x0002')])
        self.assertOneError(link, 'assertion failed: :user_mem <= 0x0002 (0x0003 <= 0x0002) (the command line)')

    def test_unknown_name_is_an_error(self):
        self.std()
        link = self.rom(asserts=[blink.LinkAssert(':local_only = 0x0000', 'x.basm:3')])
        self.assertOneError(link, ':local_only is not a global symbol of the link', 'x.basm:3')

    def test_malformed_assert_is_an_error(self):
        self.std()
        self.assertOneError(self.rom(asserts=[blink.LinkAssert(':user_mem << 0x0d80')]), 'bad assert')

    def test_assert_file_reads_asserts_and_defs(self):
        self.std()
        path = os.path.join(self.tmp, 'rom.basm')
        with open(path, 'w', newline='\r\n') as fh:
            fh.write('                   .org 0x0000\n'
                     '                   .def limit, 0x0002 ; the limit\n'
                     '; .assert :user_mem = 0x0000 is a comment\n'
                     'here:              .assert :start = 0x0000\n'
                     '                   .assert :user_mem <= :limit ; contract\n')
        asserts = blink.read_assert_file(path)
        self.assertEqual([(a.text, a.where) for a in asserts],
                         [(':start = 0x0000', 'rom.basm:4'), (':user_mem <= :limit', 'rom.basm:5')])
        link = self.rom(asserts=asserts)
        self.assertOneError(link, 'assertion failed: :user_mem <= :limit (0x0003 <= 0x0002) (rom.basm:5)')

    def test_cli_assert_and_assert_file(self):
        self.std()
        path = os.path.join(self.tmp, 'contract.basm')
        with open(path, 'w') as fh:
            fh.write('                   .assert :user_mem <= 0x0d80\n')
        args = [os.path.join(self.main_dir, 'rom'), '--rom', '--lib', self.lib_dir, '--assert-file', path]
        completed = self.run_blink(*args, '--assert', ':os_metacall = 0x0008')
        self.assertEqual(completed.returncode, 0, completed.stderr)
        os.remove(os.path.join(self.main_dir, 'rom.b81'))
        completed = self.run_blink(*args, '--assert', ':os_metacall = 0x0009')
        self.assertEqual(completed.returncode, 1)
        self.assertIn('assertion failed: :os_metacall = 0x0009', completed.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.main_dir, 'rom.b81')))

    def test_cli_missing_assert_file(self):
        self.std()
        completed = self.run_blink(os.path.join(self.main_dir, 'rom'), '--rom', '--lib', self.lib_dir,
                                   '--assert-file', os.path.join(self.tmp, 'nope.basm'))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('blink: error: cannot read', completed.stderr)

    def test_asserts_work_in_program_mode(self):
        self.obj('RUNTIME', module(('entry', None, b'\x11')), self.lib_dir)
        self.obj('HELLO', module(('F_main', 'F_main', b'\xb0')))
        link = blink.link_program(os.path.join(self.main_dir, 'hello'), lib_dir=self.lib_dir,
                                  asserts=[blink.LinkAssert(':F_main = 0x4001'),
                                           blink.LinkAssert(':__end <= 0x4001')])
        self.assertOneError(link, 'assertion failed: :__end <= 0x4001 (0x4002 <= 0x4001)')


ROM_MAIN = ("#link romb\n"
            "                   .org 0x0000\n"
            "                   .global start\n"
            "                   .extern sub\n"
            "                   .extern data\n"
            "start:             cal :sub\n"
            "                   jmr z, :sub\n"
            "                   jrx z, :sub\n"
            "                   clr :data\n"
            "                   mov csci, :data\n"
            "                   .db :data, hi(:data), lo(:data)\n"
            "loop:              jmp z, :loop\n"
            "                   ret\n")

ROM_MODULE = ("                   .global sub\n"
              "                   .global data\n"
              "                   .extern start\n"
              "sub:               cal :start\n"
              "                   jmr z, :start\n"
              "                   jrx nz, :start\n"
              "                   mov dsdi, :start\n"
              "                   ret\n"
              ".sect tables\n"
              "data:              .db 0x01, 0x02, :sub\n")


class RomAssemblerEquivalenceTests(RomTestCase):
    """A two-module ROM assembled with --obj and linked equals the flat assembly of the same text."""

    def run_quiet(self, args, cwd):
        return subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding='utf-8', errors='replace')

    def write(self, name, text):
        path = os.path.join(self.main_dir, name)
        with open(path, 'w', newline='\n') as fh:
            fh.write(text)
        return path

    def test_linked_rom_equals_flat_assembly(self):
        for name, text in (('rom.basm', ROM_MAIN), ('romb.basm', ROM_MODULE)):
            completed = self.run_quiet([sys.executable, os.path.join(ASM_DIR, 'bc81asmc.py'), '--obj',
                                        self.write(name, text)], ASM_DIR)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        link = self.rom()
        self.assertOk(link)
        flat_text = ''.join(l + '\n' for l in (ROM_MAIN + ROM_MODULE).splitlines()
                            if not l.startswith(('#link', '.sect')) and '.global' not in l and '.extern' not in l)
        flat = self.write('flat.basm', flat_text)
        completed = self.run_quiet(
            [sys.executable, '-c', 'import bc81asmc\n'
                                   'c = bc81asmc.assemble_text(open(%r).read(), %r)\n'
                                   'print("BYTES %%04x %%s" %% (c.startaddr, bytes(c.bytes).hex()))\n'
                                   % (flat, flat)], ASM_DIR)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        line = [l for l in completed.stdout.splitlines() if l.startswith('BYTES ')][0]
        _, start, data = line.split()
        self.assertEqual(int(start, 16), link.code)
        self.assertEqual(link.image, bytes.fromhex(data))
        self.assertEqual([s.name for s in link.kept], ['ROM', 'ROMB', 'tables'])


if __name__ == '__main__':
    unittest.main()
