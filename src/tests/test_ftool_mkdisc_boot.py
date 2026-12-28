"""mkdisc patches the boot loader's last sector without changing the system slot."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import ftool_mkdisc as mk

SRC = Path(__file__).resolve().parents[1]
ASM_DIR = str(SRC / 'bc81asmc')
if ASM_DIR not in sys.path:
    sys.path.insert(0, ASM_DIR)
import bc81asmc

MANIFEST = ('BOOTSECT.BIN boot.sector SR role=boot at=0/0 max=1\n'
            'DISC.CAT - SR role=catalog at=0/1 max=31\n'
            'BDOS.SYS bdos.prg SR role=system at=2/0 max=160\n')


class MkdiscBootTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / 'disc.manifest'
        self.manifest.write_text(MANIFEST, encoding='ascii')

    def make_disc(self, boot, size):
        source = self.root / 'boot.sector'
        source.write_bytes(boot)
        system = self.root / 'bdos.prg'
        system.write_bytes(b'K' * size)
        entries = mk.plan_disc(self.manifest)
        out = self.root / 'out.bdd'
        mk.mkdisc(self.manifest, out)
        sector = out.read_bytes()[:128]
        self.assertEqual(entries[0].data, sector)
        self.assertEqual(entries[2].length, 160)
        self.assertEqual(source.read_bytes(), boot)
        self.assertEqual(system.read_bytes(), b'K' * size)
        return sector

    def test_only_operand_changes_with_system_size(self):
        boot = bytearray(range(124)) + mk.BOOT_SIGNATURE
        boot[0x3c:0x3e] = b'\x11\xbf'
        for size, last in ((1, 0x20), (128, 0x20), (129, 0x21), (160 * 128, 0xbf)):
            with self.subTest(size=size):
                expected = boot.copy()
                expected[0x3d] = last
                self.assertEqual(self.make_disc(boot, size), expected)

    def test_other_opcode_or_operand_is_copied_unchanged(self):
        for instruction in (b'\x00\xbf', b'\x11\xbe'):
            with self.subTest(instruction=instruction):
                boot = bytearray(124) + mk.BOOT_SIGNATURE
                boot[0x3c:0x3e] = instruction
                self.assertEqual(self.make_disc(boot, 1), boot)

    def test_real_bc8183_loader(self):
        path = SRC / 'bdos' / 'boot.basm'
        with redirect_stdout(io.StringIO()):
            context = bc81asmc.assemble_text(path.read_text(encoding='ascii'), str(path), cpu='bc8183')
        boot = bytes(context.bytes)
        self.assertEqual(boot[0x3c:0x3e], b'\x11\xbf')
        self.assertEqual(self.make_disc(boot, 257), boot[:0x3d] + b'\x22' + boot[0x3e:])


if __name__ == '__main__':
    unittest.main()
