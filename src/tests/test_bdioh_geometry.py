"""The boot loader and drive share the default geometry."""
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from bc64.bc64_io import FloppyDriveV1
from tests import test_bdioh_codes as codes

BDOS = Path(codes.BDIOH).resolve().parent
ASM_DIR = str(BDOS.parent / 'bc81asmc')
if ASM_DIR not in sys.path:
    sys.path.insert(0, ASM_DIR)
import bc81asmc

GEOMETRY_80X32 = {
    'FDD_TRACKS': '0x50', 'FDD_SECTORS': '0x20',
    'FDD_SECTSHIFT': '0x05', 'FDD_SECTMASK': '0x1f',
    'BDIO_DISC_SECTORS': '0x0a00', 'BDIO_DISC_ALLOCSECTORS': '0x0940',
    'BDIO_USEDMAP_ADDR': '0x3e90', 'BDIO_USEDMAP_LEN': '0x0140',
}


class BdiohGeometryTests(unittest.TestCase):
    def test_default_geometry(self):
        d = dict(codes.defines())
        self.assertEqual(d['FDD_TRACKS'], FloppyDriveV1.TRACKS)
        self.assertEqual(d['FDD_SECTORS'], FloppyDriveV1.SECTORS)
        self.assertEqual(1 << d['FDD_SECTSHIFT'], d['FDD_SECTORS'])
        self.assertEqual(d['FDD_SECTMASK'], d['FDD_SECTORS'] - 1)

    def test_80x32_changes_only_shift_and_mask_operands(self):
        source = (BDOS / 'boot.basm').read_text(encoding='ascii')
        header = codes.read_text()
        for name, value in GEOMETRY_80X32.items():
            header, count = re.subn(rf'^#define {name} 0x[0-9a-fA-F]+$', f'#define {name} {value}',
                                    header, flags=re.M)
            self.assertEqual(count, 1, name)

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            (Path(tmp) / 'bdioh.h').write_text(header, encoding='ascii')
            default = bc81asmc.assemble_text(source, str(BDOS / 'boot.basm'), cpu='bc8183')
            other = bc81asmc.assemble_text(source, str(Path(tmp) / 'boot.basm'), cpu='bc8183')

        expected = bytearray(default.bytes)
        self.assertEqual(len(expected), 128)
        self.assertEqual(expected[0x3c:0x3e], bytes.fromhex('11 bf'))
        self.assertEqual(expected[0x7c:], bytes.fromhex('bd 05 01 01'))
        # Both instructions encode their immediate in the last byte.
        lines = source.splitlines()
        for name in ('FDD_SECTSHIFT', 'FDD_SECTMASK'):
            offsets = [r.end - default.startaddr - 1 for r in default.line_records
                       if name in lines[r.lineno - 1] and r.end > r.start]
            self.assertEqual(len(offsets), 1, name)
            self.assertEqual(expected[offsets[0]], dict(codes.defines())[name])
            expected[offsets[0]] = int(GEOMETRY_80X32[name], 16)
        self.assertEqual(bytes(other.bytes), expected)

    def test_sources_name_no_retired_position_define(self):
        retired = re.compile(r'\b(BDIO_FCAT_(STARTTRACK|STARTSECTOR|ENDTRACK)|BDIO_DISC_ENDTRACKSECT'
                             r'|BDIO_VAR_FCAT_(SCAN_TRACK|SCAN_SECT|FREETRACK)'
                             r'|BDIO_FDESCRIPTOROFF_(CURRTRACK|FCATTRACK)|bdio_tracksector_add)\b')
        sources = sorted(p for pattern in ('bdio*.b', 'bdio*.h', 'bdioa.basm', 'bdosh.[bh]')
                         for p in BDOS.glob(pattern))
        sources += [BDOS / 'format.b', BDOS / 'boot.basm', BDOS.parent / 'bcc64' / 'blink.b']
        for path in sources:
            comment = ';' if path.suffix == '.basm' else '//'
            with self.subTest(source=path.name):
                code = [line.split(comment, 1)[0] for line in path.read_text(encoding='ascii').splitlines()]
                self.assertEqual([], [line for line in code if retired.search(line)])
