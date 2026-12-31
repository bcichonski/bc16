"""Unit tests of src/bdos128.py (#306, #307): it assembles and links the installer, the common code and page 0 and
composes BDOS.SYS from them and the linked kernel. Every build runs on a temp copy of the sources with a stub kernel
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

BDIOH = os.path.join('bdos', 'bdioh.h')
INSTALLER = os.path.join('bdos', 'bc128', 'bdosinst.basm')
KERNEL = bytes(range(256)) * 4

_fixture = None


def setUpModule():
    """One source tree for all tests: the two headers, the bc128 parts and the assembled bcOS modules."""
    global _fixture
    _fixture = tempfile.mkdtemp(prefix='test_bdos128_')
    unittest.addModuleCleanup(shutil.rmtree, _fixture, True)
    parts = os.path.join(_fixture, bdos128.BC128)
    os.makedirs(parts)
    for name in ('bdioh.h', 'bdosh.h'):
        shutil.copy(os.path.join(bdos128.SRC, bdos128.BDOS, name), os.path.join(_fixture, bdos128.BDOS))
    for name in os.listdir(os.path.join(bdos128.SRC, bdos128.BC128)):
        if name.endswith('.basm'):
            shutil.copy(os.path.join(bdos128.SRC, bdos128.BC128, name), parts)
    rom = os.path.join(_fixture, bdos128.BCOS)
    os.makedirs(rom)
    bcos_rom.copy_sources(rom)
    built = bcos_rom.build(rom)
    if not built.ok:
        raise AssertionError(built.text)
    write_kernel(_fixture)


def temp_folder(case):
    folder = tempfile.mkdtemp(prefix='test_bdos128_')
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def write_kernel(root, org=0x0280, data=KERNEL, end=None):
    """The linked kernel of the copy: `data` at `org`, with a map in blink's format."""
    path = os.path.join(root, bdos128.BDOS, bdos128.KERNEL)
    end = org + len(data) if end is None else end
    with open(path + '.prg', 'wb') as f:
        f.write(data)
    with open(path + '.map', 'w', encoding='ascii') as f:
        f.write('; bc81asmc map bdos\n; org 0x%04x end 0x%04x\n0x%04x label __end\n' % (org, end, end))


def edit(root, relative, pattern, replacement):
    """Replace the one match of `pattern` in a source of the copy."""
    path = os.path.join(root, relative)
    text, count = re.subn(pattern, lambda match: replacement, bcos_rom.read_text(path), flags=re.M)
    if count != 1:
        raise AssertionError('%s matches %d times in %s' % (pattern, count, relative))
    with open(path, 'w', encoding='ascii', newline='\n') as f:
        f.write(text)


class BuiltTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='test_bdos128_')
        cls.addClassCleanup(shutil.rmtree, cls.folder, True)
        cls.src = shutil.copytree(_fixture, os.path.join(cls.folder, 'src'))
        cls.out = os.path.join(cls.folder, 'out')
        cls.build = bdos128.build(cls.out, cls.src)
        if not cls.build.ok:
            raise AssertionError(cls.build.text)
        cls.layout = bdos128.read_defines(bcos_rom.read_text(os.path.join(cls.src, BDIOH)))

    def read(self, name):
        with open(os.path.join(self.out, name), 'rb') as f:
            return f.read()

    def test_composed_file_has_the_parts_at_their_fixed_offsets(self):
        image = self.build.image
        self.assertEqual(self.read(bdos128.SYSTEM), image)
        installer, common = self.read('bdosinst.bin'), self.read('bdoscom.bin')
        page0 = self.read('bdos7.bin')
        lead, page0_room = self.layout['INST_LEN'], self.layout['BDOS7_CODE']
        self.assertEqual(image[:lead], (installer + common).ljust(lead, b'\0'))
        self.assertEqual(image[lead:lead + page0_room], page0.ljust(page0_room, b'\0'))
        self.assertEqual(image[lead + page0_room:], KERNEL)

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
        self.assertEqual((org, end), (layout['BDOS7_CODE'], layout['BDOS7_CODE'] + len(KERNEL)))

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
        # the start-up check of the kernel's runtime reads it before bdio_install fills it
        self.assertEqual(slot(0x37), self.layout['COM_CALL'])

    def test_installer_runs_where_the_boot_loader_jumps(self):
        boot = bcos_rom.read_text(os.path.join(bdos128.SRC, 'bdos', 'boot.basm'))
        self.assertEqual(int(re.search(r'\.def bd_shell, (0x\w+)', boot).group(1), 16), self.layout['INST_CODE'])

class FailureTests(unittest.TestCase):
    def setUp(self):
        self.src = shutil.copytree(_fixture, os.path.join(temp_folder(self), 'src'))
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
        edit(self.src, BDIOH, r'^#define %s \S+' % name, '#define %s %s' % (name, value))

    def test_missing_address_is_named(self):
        edit(self.src, BDIOH, r'^#define COM_DATA \S+.*\n', '')
        self.assert_fails('COM_DATA is not defined')

    def test_missing_kernel_is_named(self):
        os.remove(os.path.join(self.src, 'bdos', 'bdos.prg'))
        self.assert_fails('bdos.prg is missing', './buildos')

    def test_kernel_at_another_address_fails(self):
        write_kernel(self.src, org=0x0300)
        self.assert_fails('kernel starts at 0x0300', 'BDOS7_CODE is 0x0280')

    def test_kernel_reaching_its_limit_fails(self):
        write_kernel(self.src, end=0x3ad0)
        self.assert_fails('kernel ends at 0x3ad0')
        write_kernel(self.src, end=0x3acf)
        self.assertTrue(bdos128.build(self.out, self.src).ok)

    def test_system_file_over_the_disc_slot_fails(self):
        room = bdos128.SYSTEM_SECTORS * bdos128.SECTOR_SIZE - 0x0300 - 0x0280
        write_kernel(self.src, data=bytes(room), end=0x3000)
        self.assertTrue(bdos128.build(self.out, self.src).ok)
        write_kernel(self.src, data=bytes(room + 1), end=0x3000)
        self.assert_fails('20481 bytes', 'disc slot 20480')

    def test_installer_constant_that_differs_from_the_header_fails(self):
        for name in ('COM_DATALEN', 'COM_CODELEN', 'BDOS7_SRC'):
            with self.subTest(name=name):
                source = os.path.join(self.src, INSTALLER)
                before = bcos_rom.read_text(source)
                edit(self.src, INSTALLER, r'^#define %s \S+' % name, '#define %s 0x0123' % name)
                self.assert_fails(name + ' is 0x0123', 'bdosinst.basm')
                with open(source, 'w', encoding='ascii', newline='\n') as f:
                    f.write(before)

    def test_page_zero_over_its_limit_fails(self):
        self.set_layout('BDOS7_CODE', '0x0180')
        self.assert_fails('assertion failed', '__end')

    def test_common_code_over_its_limit_fails(self):
        self.set_layout('COM_CODE_END', '0xff00')
        edit(self.src, INSTALLER, r'^#define COM_CODELEN \S+', '#define COM_CODELEN 0x00c0')
        self.assert_fails('assertion failed', 'com_end')

    def test_wrong_common_entry_constant_fails(self):
        self.set_layout('COM_RUN', '0xfe6e')
        self.assert_fails('assertion failed', 'com_run')

    def test_installer_and_common_code_over_their_room_fail(self):
        self.set_layout('INST_LEN', '0x0180')
        edit(self.src, INSTALLER, r'^#define BDOS7_SRC \S+', '#define BDOS7_SRC 0x1080')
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
