"""bc8186 block instructions (#302) in flat and object mode."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import bc81asmc
from bc81asmc_diag import AssemblerError
import bof


MNEMONICS = ('cpl', 'cpr', 'fil')


def assemble(source, obj=False):
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(source, 'block.basm', obj=obj)


class BlockInstructionTests(unittest.TestCase):
    def test_flat_and_object_bytes_with_labels_and_comments(self):
        source = ('left:  cpl esei ; copy upwards\n'
                  'right: cpr\tesei; copy downwards\n'
                  'fill:  fil esei ; fill\n')
        expected = bytes.fromhex('e8 60 e9 60 ea 60')
        flat = assemble(source)
        self.assertEqual(bytes(flat.bytes), expected)
        self.assertEqual(flat.label_addresses, {'left': 0, 'right': 2, 'fill': 4})
        records = bof.read_records(assemble(source, obj=True).object_bytes)
        self.assertEqual(b''.join(r.content for r in records if r.tag == bof.TAG_CODE), expected)
        self.assertFalse(any(r.tag in bof.FIX_ORDER for r in records))

    def test_operand_errors_point_to_the_mistake_and_name_esei(self):
        for name in MNEMONICS:
            for suffix, column in ((' csci', 7), (' a', 7), (' esei, a', 11), ('', 6),
                                   (' ; missing', 7), (' eseix', 11)):
                with self.subTest(line=name + suffix):
                    with self.assertRaises(AssemblerError) as caught:
                        assemble('nop\n  ' + name + suffix + '\n')
                    error, = caught.exception.diagnostics
                    self.assertEqual((error.line, error.column), (2, column))
                    self.assertIn('esei', error.message)

    def test_bc8183_cli_rejects_each_form(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'block.basm'
            path.write_text(''.join(f'  {name} esei\n' for name in MNEMONICS))
            result = subprocess.run([sys.executable, bc81asmc.__file__, '--cpu', 'bc8183', str(path)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            for line, name in enumerate(MNEMONICS, 1):
                self.assertIn(f":{line}:3: error: '{name} esei' is not available on the bc8183 "
                              "(it needs the bc8186); assembling with --cpu bc8183", result.stderr)
            self.assertFalse(path.with_suffix('.btap').exists())


if __name__ == '__main__':
    unittest.main()
