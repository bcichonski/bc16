"""Contract of bcOS routine `upchar` (metacall 0x11).

a-z -> A-Z, every other byte unchanged, ci = old a. Runs the real routine
on the CPU: bcos.basm is assembled from source with the real assembler, a
driver stub `cal :upchar` + kil is appended to the same source (so the label
resolves), and the image is loaded into the emulator's memory. Nothing needs
a built disc or ROM.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, '..')
ASM_DIR = os.path.join(SRC, 'bc81asmc')
BCOS = os.path.join(ASM_DIR, 'bcOS', 'bcos.basm')
MEMSIZE = 0x4000

ASSEMBLE = ('import contextlib, io, json, sys, bc81asmc\n'
            'text = open(sys.argv[1], encoding="utf8", newline="").read()\n'
            'with contextlib.redirect_stdout(io.StringIO()):\n'
            '    context = bc81asmc.assemble_text(text, sys.argv[1])\n'
            'sys.stdout.write(json.dumps([context.startaddr, bytes(context.bytes).hex(), context.label_addresses]))\n')

DRIVER = ('run_upchar:       cal :upchar\n'
          '                  kil\n')

BOUNDARIES = {
    0x60: 0x60, 0x61: 0x41, 0x7a: 0x5a, 0x7b: 0x7b,
    0x7f: 0x7f, 0x80: 0x80, 0xff: 0xff,
}


def expected_upchar(a):
    '''The contract: a-z -> A-Z, every other byte unchanged.'''
    return a - 0x20 if 0x61 <= a <= 0x7a else a


def assemble_image(source):
    '''(start address, bytes, labels) of the source assembled by the real assembler in a temp dir.'''
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'prog.basm')
        with open(path, 'w', encoding='utf8', newline='') as f:
            f.write(source)
        res = subprocess.run([sys.executable, '-c', ASSEMBLE, path], cwd=ASM_DIR, capture_output=True, text=True)
    if res.returncode != 0:
        raise AssertionError('assembly failed: ' + res.stdout + res.stderr)
    start, data, labels = json.loads(res.stdout)
    return start, bytes.fromhex(data), labels


class UpcharTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        import bcos_rom  # the ROM text: bcos.basm and its modules joined (D-14)
        bcos = bcos_rom.joined_text()
        cls.start, cls.image, cls.labels = assemble_image(bcos + DRIVER)
        cls.run_at = cls.labels['run_upchar']

    def run_upchar(self, a):
        '''(a, ci) after running upchar with input a on the CPU.'''
        from bc64 import bc64_env, bc64_mem, bc8183_cpu
        env = bc64_env.Environment(False)
        mem = bc64_mem.MemBus(env, MEMSIZE)
        for i, b in enumerate(self.image):
            mem.write_byte(self.start + i, b)
        cpu = bc8183_cpu.Bc8183(mem, None, False)
        cpu.a.set(a)
        cpu.pc.set(self.run_at)
        cpu.run()
        return cpu.a.get(), cpu.ci.get()

    def test_all_256_inputs_follow_the_contract(self):
        for a in range(256):
            got_a, got_ci = self.run_upchar(a)
            msg = 'upchar(0x{0:02x})'.format(a)
            self.assertEqual(got_a, expected_upchar(a), msg + ' a')
            self.assertEqual(got_ci, a, msg + ' ci')

    def test_boundaries(self):
        for a, want in BOUNDARIES.items():
            got_a, got_ci = self.run_upchar(a)
            msg = 'upchar(0x{0:02x})'.format(a)
            self.assertEqual(got_a, want, msg + ' a')
            self.assertEqual(got_ci, a, msg + ' ci')

    def test_z_is_converted(self):
        self.assertEqual(self.run_upchar(0x7a)[0], 0x5a)

    def test_byte_after_z_is_unchanged(self):
        self.assertEqual(self.run_upchar(0x7b)[0], 0x7b)


if __name__ == '__main__':
    unittest.main()
