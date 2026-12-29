"""The bc8183 CPU stops on the bc8186 frame instructions E3-E6 (#215 T1, AC-2, D-4).

The shipped form table has the bc8186 frame forms. A bc8183 meeting one stops before it runs, with the #299 message
(`<syntax> at XXXX is a bc8186 instruction; bc8183 CPU stopped`), PC on the instruction, registers and memory
untouched. The stop lives in the EXT handler's unknown-sub-opcode branch, so the dispatch table holds the plain
handlers (no wrapper). E0 and E7-EF stay unknown sub-opcodes on both CPUs.
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bc818x_isa
from bc64 import bc818x_cpu
from bc64 import bc64_env
from bc64 import bc64_mem

MEMSIZE = 0x400
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")

BC8183 = bc818x_isa.CPU_BC8183
BC8186 = bc818x_isa.CPU_BC8186

# mov ci, 0x07 first, so the frame instruction is at 0002; KIL after it.
PRELUDE = [0x14, 0x07]
AT = 0x0002
KIL = 0xF0

# One representative per frame sub-opcode, and one long form: bytes, the syntax the stop names.
FRAME_CASES = (
    ('E3 load word short', [0xE3, 0x84, 0x82], 'mov pair, #[xsxi+0xHH]'),
    ('E3 store byte long', [0xE3, 0x19, 0x01, 0x40], 'mov #[xsxi+0xHHHH], r'),
    ('E4 address', [0xE4, 0x90, 0x84], 'mov pair, [xsxi+0xHH]'),
    ('E5 word constant', [0xE5, 0x13, 0x90, 0xFF, 0xDD], 'mov #[xsxi+pair2], 0xHHHH'),
    ('E6 move xsxi', [0xE6, 0x08], 'mov xsxi, pair'),
)


def make_cpu(code, cpu=BC8183):
    env = bc64_env.Environment(False)
    mem = bc64_mem.MemBus(env, MEMSIZE)
    for i, b in enumerate(code):
        mem.write_byte(i, b)
    return bc818x_cpu.Bc818x(mem, None, False, cpu=cpu)


def state(cpu):
    regs = tuple(reg.get() for number, reg in sorted(cpu.regs.items()) if number != bc818x_isa.REG_PC)
    memory = bytes(cpu.membus.read_byte(addr) for addr in range(MEMSIZE))
    return regs, memory


def step_to_kill(cpu, limit=10):
    """Run until kill, at most `limit` instructions; returns the stderr text."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        cpu.inc_pc(0)
        for _ in range(limit):
            if cpu.kill:
                break
            cpu.run_next_opcode()
    if not cpu.kill:
        raise AssertionError("program did not stop")
    return err.getvalue()


class Bc8183FrameStopTests(unittest.TestCase):
    def test_each_frame_sub_opcode_stops_a_bc8183_naming_the_bc8186_syntax(self):
        for label, data, syntax in FRAME_CASES:
            with self.subTest(case=label):
                cpu = make_cpu(PRELUDE + data + [KIL])
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    cpu.inc_pc(0)
                    cpu.run_next_opcode()
                    before = state(cpu)
                    cpu.run_next_opcode()
                self.assertTrue(cpu.kill)
                self.assertEqual(cpu.pc.get(), AT)
                self.assertEqual(state(cpu), before)
                self.assertEqual(cpu.ci.get(), 0x07)
                self.assertEqual(err.getvalue(),
                                 '%s at 0002 is a bc8186 instruction; bc8183 CPU stopped\n' % syntax)

    def test_the_stop_goes_to_the_debug_trace_too(self):
        cpu = make_cpu(PRELUDE + [0xE6, 0x08, KIL])
        cpu.debug = True
        logged = []
        cpu.filelog = logged.extend
        step_to_kill(cpu)
        self.assertTrue(any('mov xsxi, pair at 0002 is a bc8186 instruction' in line for line in logged))

    def test_the_bc8183_dispatch_table_holds_the_plain_handlers(self):
        cpu = make_cpu([KIL])
        self.assertTrue(cpu.lacking_forms)
        for nibble, opname in bc818x_isa.OPCODE_NAMES.items():
            self.assertEqual(cpu.instructions[nibble], getattr(cpu, 'op_' + opname))

    def test_jrx_still_runs_on_a_bc8183(self):
        # jrx z, +3 (E1 00 00 03) with Z set: lands on mov a, 0x07 at 0006.
        cpu = make_cpu([0xE1, 0x00, 0x00, 0x03, KIL, 0x00, 0x11, 0x07, KIL])
        cpu.f.set_flag(bc818x_cpu.FlagsRegister.ZERO, 1)
        self.assertEqual(step_to_kill(cpu), '')
        self.assertEqual(cpu.a.get(), 0x07)


class UnknownExtSubOpcodeTests(unittest.TestCase):
    def test_sub_opcodes_of_no_cpu_stay_unknown_on_both_cpus(self):
        for name in (BC8183, BC8186):
            for sub in (0x0, 0x7, 0xF):
                with self.subTest(cpu=name, sub=sub):
                    cpu = make_cpu(PRELUDE + [0xE0 | sub, 0x00, 0x00, 0x00, 0x00, 0x00, KIL], cpu=name)
                    err = step_to_kill(cpu)
                    self.assertEqual(cpu.pc.get(), AT)
                    self.assertEqual(err, 'EXT at 0002: unknown sub-opcode 0x%x, CPU stopped\n' % sub)


class CliFrameStopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bc64frame")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_frame_instruction_on_the_bc64_exits_zero_and_dumps(self):
        rom = os.path.join(self.tmp, "test.rom")
        with open(rom, "wb") as f:
            f.write(bytes(PRELUDE + [0xE3, 0x84, 0x82, KIL]))
        result = subprocess.run([sys.executable, BC64_PY, rom, "--machine", "bc64"], input=b"", cwd=self.tmp,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"mov pair, #[xsxi+0xHH] at 0002 is a bc8186 instruction; bc8183 CPU stopped",
                      result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"exception at", result.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "bc64.dmp")))


if __name__ == '__main__':
    unittest.main()
