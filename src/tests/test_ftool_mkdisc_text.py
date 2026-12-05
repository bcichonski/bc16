import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from bc64 import bc64_env

import ftool_mkdisc as mk
import ftool_text


def _import_ftool():
    # ftool.py has no __main__ guard: importing it runs main(); see tests/test_ftool.py.
    saved_argv = sys.argv
    sys.argv = ['ftool.py', 'noop']
    try:
        with mock.patch.object(bc64_env.Environment, 'log'):
            import ftool
    finally:
        sys.argv = saved_argv
    return ftool


ftool = _import_ftool()

BOOT = bytes(124) + bytes([0xbd, 0x05, 0x01, 0x01])
HEAD = ('BOOTSECT.BIN boot.bin SR role=boot at=0/0 max=1\n'
        'DISC.CAT - SR role=catalog at=0/1 max=31\n'
        'BDOS.SYS bdos.prg SR role=system at=2/0 max=160\n')


class MkdiscTextTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.write('boot.bin', BOOT)
        self.write('bdos.prg', b'\x01' * 300)

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, data):
        with open(self.path(name), 'wb') as f:
            f.write(data)

    def manifest(self, tail):
        self.write('disc.manifest', (HEAD + tail).encode('ascii'))
        return self.path('disc.manifest')

    def assert_refused(self, tail, text):
        out = self.path('out.bdd')
        with self.assertRaises(mk.MkdiscError) as ctx:
            mk.mkdisc(self.manifest(tail), out)
        self.assertIn(text, str(ctx.exception))
        self.assertFalse(os.path.exists(out))
        return str(ctx.exception)


class KindTextTest(MkdiscTextTestCase):
    def test_text_file_is_encoded_like_importtext(self):
        host = b'hello\r\n\n\tworld\n' + b'x' * 80 + b'\n'
        self.write('a.txt', host)
        entries = mk.plan_disc(self.manifest('A.TXT a.txt RW kind=text\n'))
        encoded, _ = ftool_text.encode_text(host)
        self.assertEqual(entries[3].data, encoded)
        self.assertEqual(entries[3].length, len(encoded) // mk.SECTOR_SIZE)

    def test_image_holds_encoded_bytes(self):
        host = b'one\ntwo\n'
        self.write('a.txt', host)
        entries = mk.plan_disc(self.manifest('A.TXT a.txt RW kind=text\n'))
        image = mk.build_image(self.path('disc.manifest'))
        encoded, _ = ftool_text.encode_text(host)
        start = entries[3].start * mk.SECTOR_SIZE
        self.assertEqual(image[start:start + len(encoded)], encoded)

    def test_without_kind_source_is_raw(self):
        self.write('a.txt', b'abc\n')
        entries = mk.plan_disc(self.manifest('A.TXT a.txt RW\n'))
        self.assertEqual(entries[3].data, b'abc\n')

    def test_long_line_is_refused_naming_the_line(self):
        self.write('a.txt', b'ok\n' + b'x' * 81 + b'\n')
        message = self.assert_refused('A.TXT a.txt RW kind=text\n', 'disc.manifest:4')
        self.assertIn('line 2', message)

    def test_forbidden_byte_is_refused(self):
        self.write('a.txt', b'a\x01b\n')
        self.assert_refused('A.TXT a.txt RW kind=text\n', 'not allowed')

    def test_one_space_line_is_refused(self):
        self.write('a.txt', b'a\n \nb\n')
        self.assert_refused('A.TXT a.txt RW kind=text\n', 'one space')

    def test_unknown_kind_is_refused(self):
        self.write('a.txt', b'a\n')
        self.assert_refused('A.TXT a.txt RW kind=binary\n', 'kind')

    def test_kind_with_role_is_refused(self):
        self.write('a.txt', b'a\n')
        self.write('disc.manifest', ('BOOTSECT.BIN boot.bin SR role=boot at=0/0 max=1 kind=text\n').encode('ascii'))
        with self.assertRaises(mk.MkdiscError) as ctx:
            mk.parse_manifest(self.path('disc.manifest'))
        self.assertIn('role', str(ctx.exception))


class FreeSectorsTest(MkdiscTextTestCase):

    def test_free_sectors_without_gap(self):
        self.write('a.bin', bytes(130))  # 2 sectors
        entries = mk.plan_disc(self.manifest('A.BIN a.bin RW\n'))
        # boot 1 + catalog 31 + system 160 + 2 = 194 used
        self.assertEqual(mk.free_sectors(entries), mk.DISC_SECTORS - 194)

    def test_gap_from_at_is_free(self):
        self.write('a.bin', bytes(130))
        entries = mk.plan_disc(self.manifest('A.BIN a.bin RW at=13/0\n'))
        # slots: 0 (1), 1..31, 32..191, then 13*16=208 .. 209; sectors 192..207 are free
        self.assertEqual(mk.free_sectors(entries), mk.DISC_SECTORS - 194)
        self.assertEqual(mk.free_sectors(entries), 1854)

    def test_image_agrees_with_plan(self):
        self.write('a.bin', bytes(130))
        path = self.manifest('A.BIN a.bin RW at=13/0\n')
        self.assertEqual(mk.free_sectors_of_image(mk.build_image(path)), mk.free_sectors(mk.plan_disc(path)))


class CommandTest(MkdiscTextTestCase):
    def run_ftool(self, *args):
        saved, saved_env = ftool.argv, ftool.env
        ftool.argv = ['ftool.py'] + list(args)
        ftool.env = bc64_env.Environment(debug=True)
        out, err = io.StringIO(), io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                ftool.main()
        finally:
            ftool.argv, ftool.env = saved, saved_env
        return out.getvalue(), err.getvalue()

    def test_mkdisc_prints_free_sector_summary(self):
        self.write('a.bin', bytes(130))
        out_path = self.path('out.bdd')
        out, _ = self.run_ftool('mkdisc', self.manifest('A.BIN a.bin RW\n'), out_path)
        self.assertIn('mkdisc: {}: {} free sectors\n'.format(out_path, mk.DISC_SECTORS - 194), out)


if __name__ == '__main__':
    unittest.main()
