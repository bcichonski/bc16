import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from bc64 import bc64_env, bc64_io, bc64_mem
from bc64.bc64_machine import Bc64
from bc64.tests.test_bc64_cli import load_bc64_module


class FloppyGeometryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'disk.bdd'
        self.env = bc64_env.Environment(debug=False)
        self.mem = bc64_mem.MemBus(self.env, 0x1000)

    def transfer(self, drive, cmd, track, sector, select=0xfa):
        for byte in (select, 0xf1, 0, 0, cmd, track, sector):
            drive.write_byte(byte)
        return drive.read_byte()

    def test_blank_and_last_sector(self):
        drive = bc64_io.FloppyDriveV1(self.env, self.mem, tracks=80, sectors=32)
        drive.insert('A', self.path)
        self.addCleanup(drive.eject, 'A')
        self.assertEqual(self.transfer(drive, 0xf2, 79, 31), 0x10)
        self.assertEqual(self.path.read_bytes(), bytes(327680))

        data = bytes(range(128))
        for i, byte in enumerate(data):
            self.mem.write_byte(i, byte)
        self.assertEqual(self.transfer(drive, 0xf3, 79, 31), 0x10)
        drive.eject('A')
        self.assertEqual(self.path.read_bytes(), bytes(327680 - 128) + data)

        drive.insert('B', self.path)
        self.addCleanup(drive.eject, 'B')
        for i in range(128):
            self.mem.write_byte(i, 0)
        self.assertEqual(self.transfer(drive, 0xf2, 79, 31, 0xfb), 0x10)
        self.assertEqual(bytes(self.mem.read_byte(i) for i in range(128)), data)

    def test_cli_geometry_and_default_drive_have_independent_limits(self):
        cli = load_bc64_module()
        args = cli.parse_args(['--floppy-geometry', '80x32'])
        machine = Bc64(self.env, False, floppy_geometry=args.floppy_geometry)
        drive = machine.floppydrive
        default = bc64_io.FloppyDriveV1(self.env, self.mem)
        for device in (drive, default):
            device.insert('A', self.path)
            self.addCleanup(device.eject, 'A')
        self.assertEqual(self.transfer(drive, 0xf2, 79, 31), 0x10)
        self.assertEqual(self.transfer(default, 0xf2, 0, 16), 0xe2)
        for track, sector in ((80, 0), (0, 32)):
            with self.subTest(track=track, sector=sector):
                self.assertEqual(self.transfer(drive, 0xf2, track, sector),
                                 0xe2)
                self.assertEqual(self.transfer(drive, 0xf3, track, sector),
                                 0xe3)

    def test_cli_passes_geometry_to_machine(self):
        cli = load_bc64_module()
        with patch.object(cli, 'make_env', return_value=self.env), \
                patch.object(cli, 'Bc64') as machine, \
                patch.object(cli, 'dump_mem'):
            cli.main(['bc64.py', '--floppy-geometry', '255x128'])
        self.assertEqual(machine.call_args.kwargs['floppy_geometry'],
                         (255, 128))

    def test_cli_usage_errors(self):
        cli = load_bc64_module()
        for args in ([], ['80X32'], ['256x32'], ['0x16'], ['80x24'],
                     ['80x32', '--no-floppy']):
            with self.subTest(args=args), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    cli.parse_args(['--floppy-geometry', *args])
                self.assertEqual(error.exception.code, 2)
