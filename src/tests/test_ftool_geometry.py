import io
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import ftool
from bc64 import bc64_env
from tests.test_ftool import MkdiscTestCase


class FtoolGeometryTests(MkdiscTestCase):
    def command(self, *args):
        output = io.StringIO()
        env = bc64_env.Environment(debug=True)
        with patch.object(ftool, 'env', env), redirect_stdout(output):
            ftool.main(['ftool', '--geometry', '80x32', *args])
        return output.getvalue()

    def test_bad_geometry_is_a_usage_error(self):
        for value in ('0x16', '256x16', '80x8', '80x48', '80x256', '80X32',
                      '80x', '+80x32', '80x32 ', '8_0x32', '80x0x20'):
            with self.subTest(value=value), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    ftool.main(['ftool', '--geometry', value, 'createbdd',
                                self.path('bad.bdd')])
                self.assertEqual(error.exception.code, 2)

    def test_create_and_raw_sector_commands(self):
        path = self.path('blank.bdd')
        data = bytes(range(128))
        source = self.write_file('in.bin', data)
        self.command('createbdd', path)
        self.assertEqual(self.read_file('blank.bdd'), bytes(327680))
        self.command('importsector', source, path, '79', '31')
        self.assertEqual(self.read_file('blank.bdd')[-128:], data)
        self.command('exportsector', path, self.path('out.bin'), '79', '31')
        self.assertEqual(self.read_file('out.bin'), data)
        dump = self.command('dumpsector', path, '79', '31', '1')
        self.assertIn('00 01 02 03 04 05', dump)

    def test_manifest_positions_are_linear_in_both_geometries(self):
        self.write_file('a.bin', b'first')
        self.write_file('b.bin', b'second')
        manifest = self.write_manifest('A a.bin R', 'B b.bin R at=13/15')
        log = self.command('mkdisc', manifest, self.path('wide.bdd'))
        self.assertIn('2366 free sectors', log)
        wide = self.read_file('wide.bdd')
        ftool.main(['ftool', 'mkdisc', manifest, self.path('default.bdd')])
        default = self.read_file('default.bdd')
        for image, sectors in ((default, 16), (wide, 32)):
            with self.subTest(sectors=sectors):
                for number, start in enumerate((0, 1, 32, 192, 223)):
                    self.assertEqual(self.entry(image, number)[1:3],
                                     bytes(divmod(start, sectors)))
                self.assertEqual(image[32 * 128:32 * 128 + 300], self.system)
                self.assertEqual(image[192 * 128:192 * 128 + 5], b'first')
                self.assertEqual(image[223 * 128:223 * 128 + 6], b'second')
        self.assertEqual(len(default), 262144)
        self.assertEqual(len(wide), 327680)

    def test_manifest_can_place_file_in_last_sector(self):
        self.write_file('last.bin', b'x' * 128)
        manifest = self.write_manifest('LAST last.bin R at=159/15')
        self.command('mkdisc', manifest, self.path('wide.bdd'))
        image = self.read_file('wide.bdd')
        self.assertEqual(self.entry(image, 3)[1:4], bytes([79, 31, 1]))
        self.assertEqual(image[-128:], b'x' * 128)

    def test_text_round_trip_above_default_capacity(self):
        self.write_file('block.bin', bytes(240 * 128))
        manifest = self.write_manifest(
            *(f'BLOCK{i} block.bin R' for i in range(8)))
        path = self.path('wide.bdd')
        self.command('mkdisc', manifest, path)
        text = b'first line\n\nlast line\n'
        source = self.write_file('in.txt', text)
        self.command('importtext', path, source, 'FILE.TXT')
        image = self.read_file('wide.bdd')
        self.assertEqual(self.entry(image, 11)[1:4], bytes([66, 0, 1]))
        self.assertTrue(image.startswith(b'10 first line', 2112 * 128))
        self.command('exporttext', path, 'FILE.TXT', self.path('out.txt'))
        self.assertEqual(self.read_file('out.txt'), text)
