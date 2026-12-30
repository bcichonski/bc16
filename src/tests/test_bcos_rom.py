"""Unit tests of the bcOS ROM built from modules (G18, #252 T5): src/bcos_rom.py assembles bcos.basm (the absolute
.org file) and the modules it names by #link with `bc81asmc --obj`, links them with `blink.py --rom` and checks the
flat assembly of the joined text against the linked image (D-14). Every build runs on a temp copy of the sources.
Run from src/: python3 -m unittest tests.test_bcos_rom
"""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import blink
import bof
import bcos_rom
from bc64 import bc64_mem
import ftool_mkdisc
import ftool_text

# the ROM contract of G2/G18: the addresses boot, bdos and the runtime hard-code
CONTRACT = {'os_metacall': 0x0008, 'os_metatab': 0x000c, 'os_bdiocall_slot': 0x007a, 'os_vartab': 0x007c}
USER_MEM_LIMIT = 0x0d80


def temp_copy(case):
    folder = tempfile.mkdtemp(prefix='test_bcos_rom_')
    case.addCleanup(shutil.rmtree, folder, True)
    return bcos_rom.copy_sources(folder)


def edit_source(folder, label, text):
    """Insert `text` before the line that defines `label`, in whichever source holds it (CRLF or LF kept)."""
    for path in bcos_rom.source_paths(folder):
        with open(path, 'rb') as f:
            data = f.read()
        eol = b'\r\n' if b'\r\n' in data else b'\n'
        lines = data.split(eol)
        hits = [i for i, line in enumerate(lines) if line.startswith(label.encode('ascii') + b':')]
        if hits:
            lines[hits[0]:hits[0]] = text.encode('ascii').split(b'\n')
            with open(path, 'wb') as f:
                f.write(eol.join(lines))
            return os.path.basename(path)
    raise AssertionError('no source defines ' + label)


class LinkedRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='test_bcos_rom_')
        bcos_rom.copy_sources(cls.folder)
        cls.build = bcos_rom.build(cls.folder)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, True)

    def test_build_succeeds_and_writes_rom_map_and_listing(self):
        self.assertTrue(self.build.ok, self.build.text)
        for name in (bcos_rom.ROM_NAME, bcos_rom.MAP_NAME, bcos_rom.LST_NAME):
            self.assertTrue(os.path.isfile(os.path.join(self.folder, name)), name)
        with open(os.path.join(self.folder, bcos_rom.ROM_NAME), 'rb') as f:
            self.assertEqual(f.read(), self.build.image)

    def test_linked_image_equals_flat_assembly_of_joined_text(self):
        flat = bcos_rom.assemble_flat(bcos_rom.joined_text(self.folder), os.path.join(self.folder, 'bcos.basm'))
        self.assertEqual(flat.startaddr, self.build.org)
        self.assertEqual(bytes(flat.bytes), self.build.image)

    def test_map_gives_the_contract_addresses(self):
        for name, address in CONTRACT.items():
            self.assertEqual(self.build.symbols.get(name), address, name)
        self.assertEqual(self.build.org, 0x0000)
        self.assertLessEqual(self.build.symbols['user_mem'], USER_MEM_LIMIT)
        self.assertLessEqual(self.build.end, USER_MEM_LIMIT)

    def test_image_runs_from_org_to_end_and_user_mem_is_its_last_byte(self):
        self.assertEqual(len(self.build.image), self.build.end - self.build.org)
        self.assertEqual(self.build.symbols['user_mem'], self.build.end - 1)

    def test_map_has_the_labels_tests_read(self):
        # fatal: test_e2e_bdos_fatal; the os_metatab routines and variables are module globals
        for name in ('fatal', 'error', 'printstr', 'var_promptbuf', 'os_init', 'mem_xcpy'):
            self.assertIn(name, self.build.symbols)


    def test_map_has_readstr_loop_at_the_keyboard_in(self):
        # the web machine (bc64_web) reads this address from bcos.map
        loop = self.build.symbols['readstr_loop']
        start = self.build.symbols['readstr']
        self.assertGreater(loop, start)
        self.assertLess(loop - start, 0x10)
        # IN a, #0x0 (opcode OP_IN, port 0) is the first instruction after the pushes
        self.assertEqual(self.build.image[loop - self.build.org:][:2], bytes([0xc0, 0x10]))

    def test_page_zero_routines_link_without_monitor_or_help(self):
        roots = ('os_call', 'print_newline', 'printstr', 'printhex8', 'printhex16', 'readstr',
                 'upchar', 'nextword', 'str_len8', 'gt16', 'gteq16', 'eq16', 'strncpy', 'os_version')
        w = bof.BofWriter('PAGE')
        for module in ('BCOSLIB', 'BCOSMEM', 'BCOSMON'):
            w.need(module)
        w.sectabs(0, 'PAGE')
        w.globl('os_metatab')
        for name in roots:
            w.code(w.extrn(name).to_bytes(2, 'big'), [(bof.FIX_ABS16, 0)])
        w.end()
        path = os.path.join(self.folder, 'page.o')
        with open(path, 'wb') as f:
            f.write(w.getvalue())

        link = blink.link_program(path, rom=True, gc=True)
        self.assertEqual(link.errors, [])
        helpers = ('printhex4', 'poke16', 'var_oscall', 'var_oscalladdr')
        self.assertEqual(set(link.symbols), set(roots + helpers + ('os_metatab', 'readstr_loop', '__end')))
        self.assertEqual(len(link.placed), len(roots + helpers))
        stub = link.symbols['var_oscall']
        self.assertEqual(link.symbols['var_oscalladdr'], stub + 1)
        self.assertEqual(link.image[stub:stub + 4], b'\xa8\x00\x00\xb0')

    def test_default_rom_protect_ranges_match_built_bcos_map(self):
        map_path = os.path.join(self.folder, bcos_rom.MAP_NAME)
        self.assertEqual(bc64_mem.rom_ranges_from_map(map_path), bc64_mem.DEFAULT_ROM_RANGES)


class SourceTests(unittest.TestCase):
    def test_main_first_then_modules_in_link_order(self):
        names = bcos_rom.module_names()
        self.assertEqual(names[0], 'bcos')
        self.assertGreater(len(names), 1)
        self.assertEqual(len(set(names)), len(names))
        for name in names[1:]:
            self.assertTrue(name.startswith('bcos'), name)
            self.assertLessEqual(len(name), 8, name)
            self.assertFalse(name.endswith('a'), name)        # the *a.basm names are B library modules

    def test_every_source_fits_a_texted_file(self):
        for path in bcos_rom.source_paths():
            with self.subTest(path=os.path.basename(path)):
                with open(path, 'rb') as f:
                    data = f.read()
                encoded, _ = ftool_text.encode_text(data)        # line length and bytes checked too
                self.assertLessEqual(len(encoded) // ftool_mkdisc.SECTOR_SIZE, ftool_mkdisc.MAX_FILE_SECTORS)

    def test_joined_text_is_every_source_in_link_order_with_link_lines_as_comments(self):
        expected = []
        for path in bcos_rom.source_paths():
            for line in bcos_rom.read_text(path).splitlines():
                expected.append('; ' + line.strip() if line.strip().startswith('#link') else line)
        self.assertEqual(bcos_rom.joined_text(), '\n'.join(expected) + '\n')
        self.assertNotIn('\n#link', '\n' + bcos_rom.joined_text())


class ContractFailureTests(unittest.TestCase):
    """A violated contract check fails the build, also one that names a module's label (checked at link)."""

    def assert_fails(self, build, *words):
        self.assertFalse(build.ok)
        self.assertIsNone(build.image)
        for word in words:
            self.assertIn(word, build.text)

    def test_user_mem_past_0x0d80_fails_at_link_and_writes_no_rom(self):
        folder = temp_copy(self)
        owner = edit_source(folder, 'user_mem', '\n'.join(['                 nop'] * 0x400))
        self.assertNotEqual(owner, 'bcos.basm')     # user_mem is a module's label: only the link can check it
        build = bcos_rom.build(folder)
        self.assert_fails(build, 'assertion failed', 'user_mem')
        self.assertFalse(os.path.exists(os.path.join(folder, bcos_rom.ROM_NAME)))

    def test_byte_before_os_metacall_fails(self):
        folder = temp_copy(self)
        self.assertEqual(edit_source(folder, 'os_metacall', '                 nop'), 'bcos.basm')
        self.assert_fails(bcos_rom.build(folder), 'os_metacall')

    def test_extra_link_assert_is_checked(self):
        folder = temp_copy(self)
        self.assert_fails(bcos_rom.build(folder, asserts=[':user_mem < 0x0100']), 'assertion failed', 'user_mem')

    def test_flat_text_that_differs_from_the_linked_rom_fails_and_removes_the_rom(self):
        folder = temp_copy(self)
        real = bcos_rom.assemble_flat

        def doctored(text, path):
            context = real(text, path)
            context.bytes[-1] ^= 0xff
            return context

        with mock.patch.object(bcos_rom, 'assemble_flat', doctored):
            build = bcos_rom.build(folder)
        self.assert_fails(build, 'differs from the linked ROM')
        self.assertFalse(os.path.exists(os.path.join(folder, bcos_rom.ROM_NAME)))


if __name__ == '__main__':
    unittest.main()
