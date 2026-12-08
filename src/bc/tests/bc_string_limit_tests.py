"""A B string literal is at most 254 bytes in every mode of bc (#108 D17): flat, --obj, --ir and --tok."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BC = os.path.join(HERE, '..', 'bc.py')

SOURCE = '#heap 0x3000\nword puts(word s);\nword main() { puts("%s"); return 0; }\n'
MODES = (('flat', [], '.basm'), ('obj', ['--obj'], '.obj.basm'), ('ir', ['--ir'], '.ir'), ('tok', ['--tok'], '.tok'))


class StringLimitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        with open(os.path.join(self.tmp, 'lit.b'), 'w', encoding='utf8', newline='\n') as f:
            f.write('')

    def run_bc(self, size, flags):
        with open(os.path.join(self.tmp, 'lit.b'), 'w', encoding='utf8', newline='\n') as f:
            f.write(SOURCE % ('x' * size))
        return subprocess.run([sys.executable, BC, 'lit.b'] + flags, cwd=self.tmp, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def test_254_bytes_compile_in_every_mode(self):
        for name, flags, suffix in MODES:
            with self.subTest(name):
                result = self.run_bc(254, flags)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertTrue(os.path.exists(os.path.join(self.tmp, 'lit' + suffix)))

    def test_255_bytes_are_an_error_in_every_mode_and_write_nothing(self):
        for name, flags, suffix in MODES:
            with self.subTest(name):
                result = self.run_bc(255, flags)
                self.assertEqual(1, result.returncode)
                self.assertIn('error', result.stderr)
                self.assertIn('string longer than 254 bytes', result.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.tmp, 'lit' + suffix)))


if __name__ == '__main__':
    unittest.main()
