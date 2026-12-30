"""Unit tests of the 128 bdos build (#306): src/bdos128.py stages the bdos sources with bc128/layout.h and links
the installer, the common code, page 0, the kernel and the utilities. Every build runs on a temp copy of the sources
and writes to a temp folder. What the booted disc does is covered by the e2e tests.
Run from src/: python3 -m unittest tests.test_bdos128_build
"""
import contextlib
import io
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

import bcos_rom
import bdos128

LAYOUT = os.path.join('bdos', 'bc128', 'layout.h')
BDIOH = os.path.join('bdos', 'bdioh.h')
SHELL = os.path.join('bdos', 'bdos.b')
BDIOA = os.path.join('bdos', 'bdioa.basm')


def temp_folder(case):
    folder = tempfile.mkdtemp(prefix='test_bdos128_')
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def edit(root, relative, pattern, replacement):
    """Replace the one match of `pattern` in a source of the copy."""
    path = os.path.join(root, relative)
    text, count = re.subn(pattern, lambda match: replacement, bcos_rom.read_text(path), flags=re.M)
    if count != 1:
        raise AssertionError('%s matches %d times in %s' % (pattern, count, relative))
    with open(path, 'w', encoding='ascii', newline='\n') as f:
        f.write(text)


def snapshot(root):
    files = {}
    for folder, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            with open(path, 'rb') as f:
                files[os.path.relpath(path, root)] = f.read()
    return files


class BuiltTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='test_bdos128_')
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        cls.src = bdos128.copy_sources(os.path.join(cls.folder, 'src'))
        cls.before = snapshot(cls.src)
        cls.out = os.path.join(cls.folder, 'out')
        cls.build = bdos128.build(cls.out, cls.src)
        if not cls.build.ok:
            raise AssertionError(cls.build.text)
        text = bcos_rom.read_text(os.path.join(cls.src, LAYOUT))
        cls.layout = {name: int(value, 0) for name, value in bdos128.read_defines(text).items()}

    def read(self, name):
        with open(os.path.join(self.out, name), 'rb') as f:
            return f.read()

    def test_composed_file_has_the_parts_at_their_fixed_offsets(self):
        image = self.build.image
        self.assertEqual(self.read(bdos128.SYSTEM), image)
        installer, common = self.read('bdosinst.bin'), self.read('bdoscom.bin')
        page0, kernel = self.read('bdos7.bin'), self.read('bdos.prg')
        lead, page0_room = self.layout['INST_LEN'], self.layout['BDOS7_CODE']
        self.assertEqual(image[:lead], (installer + common).ljust(lead, b'\0'))
        self.assertEqual(image[lead:lead + page0_room], page0.ljust(page0_room, b'\0'))
        self.assertEqual(image[lead + page0_room:], kernel)

    def test_composed_file_fits_the_disc_slot(self):
        self.assertLessEqual(len(self.build.image), bdos128.SYSTEM_SECTORS * bdos128.SECTOR_SIZE)

    def test_maps_have_the_layout_addresses(self):
        layout, maps = self.layout, self.build.maps
        org, end, symbols = maps['bdosinst']
        self.assertEqual(org, layout['INST_CODE'])
        self.assertEqual(symbols['inst_common'], end)
        org, end, symbols = maps['bdoscom']
        self.assertEqual(org, layout['COM_CODE'])
        self.assertLessEqual(end, layout['COM_CODE_END'])
        for entry in ('CALL', 'START', 'RUN', 'EJECT', 'FATAL'):
            self.assertEqual(symbols['com_' + entry.lower()], layout['COM_' + entry], entry)
        org, end, symbols = maps['bdos7']
        self.assertEqual(org, 0x0000)
        self.assertLessEqual(end, layout['BDOS7_CODE'])
        self.assertEqual((symbols['os_metacall'], symbols['os_metatab'], symbols['os_bdiocall_slot']),
                         (0x0008, 0x000c, 0x007a))
        org, end, _symbols = maps['bdos']
        self.assertEqual(org, layout['BDOS7_CODE'])
        self.assertLessEqual(end, layout['BDOS7_CODELIMIT'])
        for name in bdos128.PROGRAMS:
            self.assertEqual(maps[name][0], 0x6000, name)

    def test_page_zero_routes_fatal_and_eject_to_the_common_area(self):
        page0 = self.read('bdos7.bin')
        symbols = self.build.maps['bdos7'][2]

        def slot(number):
            at = 0x000c + 2 * number
            return page0[at] << 8 | page0[at + 1]

        self.assertEqual(slot(0x14), self.layout['COM_FATAL'])
        self.assertEqual(slot(0x2d), self.layout['COM_EJECT'])
        for number, name in ((0x02, 'printstr'), (0x0d, 'readstr'), (0x18, 'str_len8'), (0x21, 'gt16'),
                             (0x33, 'strncpy'), (0x34, 'os_version')):
            self.assertEqual(slot(number), symbols[name], name)
        # a removed call: `mov a, 0xce`, never a zero slot (a jump to reset)
        self.assertEqual(page0[slot(0x09):][:2], bytes([0x11, 0xce]))
        self.assertEqual(slot(0x37), slot(0x09))

    def test_installer_runs_where_the_boot_loader_jumps(self):
        boot = bcos_rom.read_text(os.path.join(bdos128.SRC, 'bdos', 'boot.basm'))
        self.assertEqual(int(re.search(r'\.def bd_shell, (0x\w+)', boot).group(1), 16), self.layout['INST_CODE'])

    def test_staged_headers_hold_the_layout(self):
        staged = bdos128.read_defines(bcos_rom.read_text(os.path.join(self.out, 'bdioh.h')))
        for name, value in self.layout.items():
            self.assertEqual(int(staged[name], 0), value, name)
        for name, value in staged.items():
            self.assertNotIn(bdos128.number(value), range(0x5c00, 0x6000), name)
        self.assertEqual(int(staged['BDIO_USERMEM'], 0), 0x6000)

    def test_programs_maps_and_objects_are_written(self):
        for name in bdos128.PROGRAMS:
            for suffix in ('.prg', '.map', '.o'):
                self.assertTrue(os.path.isfile(os.path.join(self.out, name + suffix)), name + suffix)
        for name in ('runtime.o', 'bdosh.o', 'bdosh.h'):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)

    def test_source_tree_is_not_written_to(self):
        self.assertEqual(snapshot(self.src), self.before)


class FailureTests(unittest.TestCase):
    def setUp(self):
        self.src = bdos128.copy_sources(os.path.join(temp_folder(self), 'src'))
        self.out = temp_folder(self)

    def assert_fails(self, *words):
        # a system file of an earlier build must not survive a failed one
        stale = os.path.join(self.out, bdos128.SYSTEM)
        with open(stale, 'wb') as f:
            f.write(b'old')
        build = bdos128.build(self.out, self.src)
        self.assertFalse(build.ok)
        self.assertIsNone(build.image)
        self.assertFalse(os.path.exists(stale))
        for word in words:
            self.assertIn(word, build.text)

    def set_layout(self, name, value):
        edit(self.src, LAYOUT, r'^#define %s \S+$' % name, '#define %s %s' % (name, value))

    def test_new_legacy_address_without_an_override_fails(self):
        edit(self.src, BDIOH, r'^#define BDIO_NULL 0x00$', '#define BDIO_NULL 0x00\n#define BDIO_NEWVAR 0x5f80')
        self.assert_fails('does not override', 'BDIO_NEWVAR')

    def test_removed_override_fails(self):
        edit(self.src, LAYOUT, r'^#define BDIO_CHAINADDR \S+\n', '')
        self.assert_fails('does not override', 'BDIO_CHAINADDR')

    def test_stale_override_fails(self):
        edit(self.src, LAYOUT, r'^#define COM_BASE ', '#define BDIO_VAR_GONE 0xfa7f\n#define COM_BASE ')
        self.assert_fails('BDIO_VAR_GONE', 'found 0 times')

    def test_changed_shell_directive_fails(self):
        edit(self.src, SHELL, r'^#codelimit \S+$', '')
        self.assert_fails('#codelimit', 'found 0 times')

    def test_repeated_name_buffer_define_fails(self):
        edit(self.src, SHELL, r'^#define FNAMETEMP_SIZE', '#define FNAMETEMP_ADDR 0x5fe0\n#define FNAMETEMP_SIZE')
        self.assert_fails('FNAMETEMP_ADDR', 'found 2 times')

    def test_renamed_bdioa_section_fails(self):
        edit(self.src, BDIOA, r'^\.sect F_bdio_run$', '.sect F_bdio_go')
        self.assert_fails('.sect F_bdio_run', 'found 0 times')

    def test_missing_bdio_call_entry_fails(self):
        edit(self.src, BDIOA, r'^bdio_call:', 'bdio_entry:')
        self.assert_fails('bdio_call:', 'found 0 times')

    def test_page_zero_over_its_limit_fails(self):
        self.set_layout('BDOS7_CODE', '0x0180')
        self.assert_fails('assertion failed', '__end')

    def test_common_code_over_its_limit_fails(self):
        self.set_layout('COM_CODE_END', '0xff00')
        self.assert_fails('assertion failed', 'com_end')

    def test_wrong_common_entry_constant_fails(self):
        self.set_layout('COM_RUN', '0xfe6e')
        self.assert_fails('assertion failed', 'com_run')

    def test_installer_and_common_code_over_their_room_fail(self):
        self.set_layout('INST_LEN', '0x0180')
        self.assert_fails('exceed INST_LEN')

    def test_too_few_file_buffers_fail(self):
        # room for four of the five buffers
        self.set_layout('BDIO_CHAINADDR', '0xfd80')
        self.assert_fails('file buffers')

    def test_one_more_read_handle_needs_one_more_buffer(self):
        edit(self.src, BDIOH, r'^#define BDIO_FDESCRIPTOR_READ_MAX \S+', '#define BDIO_FDESCRIPTOR_READ_MAX 0x04')
        self.assert_fails('file buffers')

    def test_short_name_buffer_fails(self):
        self.set_layout('FNAMETEMP_ADDR', '0x3fd1')
        self.assert_fails('name buffer')

    def test_output_folder_that_holds_sources_is_refused(self):
        before = snapshot(self.src)
        build = bdos128.build(os.path.join(self.src, 'bdos'), self.src)
        self.assertFalse(build.ok)
        self.assertIn('holds sources', build.text)
        self.assertEqual(snapshot(self.src), before)

    def test_main_prints_the_message_and_returns_1(self):
        failed = bdos128.Build()
        failed.messages.append('step failed')
        output = io.StringIO()
        with mock.patch.object(bdos128, 'build', return_value=failed) as build, contextlib.redirect_stdout(output):
            self.assertEqual(bdos128.main(['--out', self.out]), 1)
        build.assert_called_once_with(self.out)
        self.assertIn('step failed', output.getvalue())


if __name__ == '__main__':
    unittest.main()
