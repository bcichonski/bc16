"""Contract of the compare helpers gt16, gteq16, eq16 (#213, D4): A = 1/0 and Z = 1 iff A = 0.

Runs the real path on the CPU: the runtime wrapper (runtime.basm) -> os_metacall -> the ROM routine of
bcos.basm, assembled from source with the real assembler (nothing needs a built disc or ROM).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from bc_stdlib import runtime_fragments

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..')
ASM_DIR = os.path.join(SRC, 'bc81asmc')
BCOS = os.path.join(ASM_DIR, 'bcOS', 'bcos.basm')
DRIVER_AT = 0x2000
MEMSIZE = 0x4000

ASSEMBLE = ('import contextlib, io, json, sys, bc81asmc\n'
            'text = open(sys.argv[1], encoding="utf8", newline="").read()\n'
            'with contextlib.redirect_stdout(io.StringIO()):\n'
            '    context = bc81asmc.assemble_text(text, sys.argv[1])\n'
            'sys.stdout.write(json.dumps([context.startaddr, bytes(context.bytes).hex(), context.label_addresses]))\n')

# (csci, dsdi, csci > dsdi, csci >= dsdi, csci == dsdi); high byte differs, 0x0000 and 0xffff included
CASES = [
    (0x0000, 0x0000), (0x0000, 0x0001), (0x0001, 0x0000), (0x0000, 0xffff), (0xffff, 0x0000),
    (0xffff, 0xffff), (0x00ff, 0x0100), (0x0100, 0x00ff), (0x0100, 0x0100), (0x1234, 0x1234),
    (0x1234, 0x1235), (0x1235, 0x1234), (0x01ff, 0x0200), (0x8000, 0x7fff), (0x7fff, 0x8000),
    (0xff00, 0x00ff), (0x00ff, 0xff00), (0xfffe, 0xffff), (0xffff, 0xfffe),
]
HELPERS = {
    'gt16': lambda c, d: c > d,
    'gteq16': lambda c, d: c >= d,
    'eq16': lambda c, d: c == d,
}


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


def wrapper_source():
    '''The runtime os_metacall + the three wrapper fragments, each followed by a stub `cal :NAME` + kil.'''
    texts = {f.name: f.text for f in runtime_fragments}
    parts = ['.org 0x{0:04x}\n'.format(DRIVER_AT), texts['os_metacall']]
    for name in HELPERS:
        parts.append(texts[name])
    for name in HELPERS:
        parts.append('run_{0}: cal :{0}\n        kil\n'.format(name))
    return ''.join(parts)


class CompareHelpersFlagsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if SRC not in sys.path:
            sys.path.append(SRC)
        import bcos_rom  # the ROM text: bcos.basm and its modules joined (D-14)
        cls.rom = assemble_image(bcos_rom.joined_text())
        cls.driver = assemble_image(wrapper_source())

    def run_helper(self, name, csci, dsdi):
        from bc64 import bc64_env, bc64_mem, bc818x_cpu
        env = bc64_env.Environment(False)
        mem = bc64_mem.MemBus(env, MEMSIZE)
        for start, data, _ in (self.rom, self.driver):
            for i, b in enumerate(data):
                mem.write_byte(start + i, b)
        cpu = bc818x_cpu.Bc818x(mem, None, False, cpu='bc8186')
        cpu.cs.set(csci >> 8)
        cpu.ci.set(csci & 0xff)
        cpu.ds.set(dsdi >> 8)
        cpu.di.set(dsdi & 0xff)
        cpu.pc.set(self.driver[2]['run_' + name])
        cpu.run()
        return cpu.a.get(), cpu.f.get_flag(bc818x_cpu.FlagsRegister.ZERO)

    def test_helpers_return_a_and_z_iff_a_is_zero(self):
        for name, expected in HELPERS.items():
            for csci, dsdi in CASES:
                a, z = self.run_helper(name, csci, dsdi)
                want = 1 if expected(csci, dsdi) else 0
                msg = '{0}(0x{1:04x}, 0x{2:04x})'.format(name, csci, dsdi)
                self.assertEqual(a, want, msg + ' a')
                self.assertEqual(z, want == 0, msg + ' z')


if __name__ == '__main__':
    unittest.main()
