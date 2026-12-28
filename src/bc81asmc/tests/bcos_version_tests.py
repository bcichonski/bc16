"""Check the bcOS version through the real metacall on the emulated CPU."""
import re
import sys
import unittest

from tests.bcos_upchar_tests import MEMSIZE, SRC, assemble_image

DRIVER = ('run_version:   mov f, 0x34\n'
          '               cal :os_metacall\n'
          '               kil\n')


class VersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        import bcos_rom
        cls.rom_name = bcos_rom.ROM_NAME
        cls.start, cls.image, cls.labels = assemble_image(
            bcos_rom.joined_text() + DRIVER)

    def banner_version(self):
        offset = self.labels['data_os'] - self.start
        banner = self.image[offset:].split(b'\n', 1)[0]
        match = re.fullmatch(rb'bcOS (\d+)\.(\d+)', banner)
        self.assertIsNotNone(match, banner)
        return tuple(map(int, match.groups()))

    def test_rom_name_matches_banner(self):
        major, minor = self.banner_version()
        self.assertEqual(self.rom_name, f'bcos_v{major}_{minor}_0.b81')

    def test_metacall_returns_banner_version_and_preserves_registers(self):
        from bc64 import bc64_env, bc64_mem, bc8183_cpu

        slot = self.labels['os_metatab'] + 2 * 0x34 - self.start
        self.assertEqual(int.from_bytes(self.image[slot:slot + 2], 'big'),
                         self.labels['os_version'])
        self.assertEqual(self.image[slot + 2:slot + 6], bytes(4))

        mem = bc64_mem.MemBus(bc64_env.Environment(False), MEMSIZE)
        for i, byte in enumerate(self.image):
            mem.write_byte(self.start + i, byte)
        cpu = bc8183_cpu.Bc8183(mem, None, False)
        cpu.pc.set(self.labels['run_version'])
        cpu.a.set(0xa5)
        cpu.ds.set(0x12)
        cpu.di.set(0x34)
        stack = cpu.ss.get(), cpu.si.get()
        cpu.run()
        self.assertEqual((cpu.cs.get(), cpu.ci.get()), self.banner_version())
        self.assertEqual(cpu.a.get(), 0xa5)
        self.assertEqual((cpu.ds.get(), cpu.di.get()), (0x12, 0x34))
        self.assertEqual((cpu.ss.get(), cpu.si.get()), stack)


if __name__ == '__main__':
    unittest.main()
