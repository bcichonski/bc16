"""The bc8186 registers ei, xi, es, xs and the pairs esei, xsxi in the bc8183 forms (#215 T2, AC-2, D-10).

On a bc8186 they work in `mov`, `psh`/`pop`, `58 ro`, as memory pairs, as `cal`/`jmp`/`jrx` targets and in the
16-bit ALU immediate and one-pair forms, exactly as the bc8183 registers and pairs do. On a bc8183 the same bytes
stop the CPU cleanly before the instruction runs: one stderr and trace line naming the address and the bc8186
register or pair, PC on the instruction, registers and memory untouched, no `exception at`.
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
STEP_LIMIT = 1000
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")
BC8183 = bc818x_isa.CPU_BC8183
BC8186 = bc818x_isa.CPU_BC8186
FR = bc818x_cpu.FlagsRegister
KIL = 0xF0


def make_cpu(code, cpu):
    env = bc64_env.Environment(False)
    mem = bc64_mem.MemBus(env, MEMSIZE)
    for i, b in enumerate(code):
        mem.write_byte(i, b)
    return bc818x_cpu.Bc818x(mem, None, False, cpu=cpu)


def set_pair(cpu, name, value):
    high, low = bc818x_isa.pairs_of(BC8186)[name]
    cpu.regs[high].set(value >> 8)
    cpu.regs[low].set(value & 0xff)


def get_pair(cpu, name):
    high, low = bc818x_isa.pairs_of(BC8186)[name]
    return cpu.regs[high].get() << 8 | cpu.regs[low].get()


def run_cpu(cpu):
    """Run until kill; returns the stderr text. Fails instead of hanging."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        cpu.inc_pc(0)
        steps = 0
        while not cpu.kill:
            steps += 1
            if steps > STEP_LIMIT:
                raise AssertionError("program did not stop")
            cpu.run_next_opcode()
    return err.getvalue()


def state(cpu):
    regs = tuple(reg.get() for number, reg in sorted(cpu.regs.items()) if number != bc818x_isa.REG_PC)
    memory = bytes(cpu.membus.read_byte(addr) for addr in range(MEMSIZE))
    return regs, memory


class Bc8186RegisterTests(unittest.TestCase):
    def test_the_new_registers_exist_and_reset_to_zero(self):
        cpu = make_cpu([KIL], BC8186)
        for name, number in bc818x_isa.BC8186_REGISTERS.items():
            with self.subTest(register=name):
                self.assertEqual(cpu.regs[number].get(), 0)
        self.assertIs(cpu.regs[bc818x_isa.REG_XS], cpu.xs)
        self.assertIs(cpu.regs[bc818x_isa.REG_XI], cpu.xi)

    def test_a_bc8183_has_no_new_register(self):
        cpu = make_cpu([KIL], BC8183)
        for number in bc818x_isa.BC8186_REGISTERS.values():
            self.assertNotIn(number, cpu.regs)

    def test_mov_immediate_and_register_forms(self):
        # mov ei, 0x81 ; mov a, ei ; mov es, a ; mov xs, 0x02 ; mov xi, es ; kil
        cpu = make_cpu([0x12, 0x81, 0x21, 0x20, 0x26, 0x10, 0x17, 0x02, 0x23, 0x60, KIL], BC8186)
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual((cpu.ei.get(), cpu.a.get(), cpu.es.get(), cpu.xs.get(), cpu.xi.get()),
                         (0x81, 0x81, 0x81, 0x02, 0x81))
        self.assertTrue(cpu.f.get_flag(FR.NEGATIVE))     # mov a, ei sets N like any mov into a

    def test_psh_and_pop(self):
        # mov es, 0x5a ; psh es ; pop xi ; kil
        cpu = make_cpu([0x16, 0x5A, 0x86, 0x93, KIL], BC8186)
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual(cpu.xi.get(), 0x5A)
        self.assertEqual(get_pair(cpu, 'sssi'), MEMSIZE - 1)

    def test_alu_register_form(self):
        # mov a, 0x10 ; mov es, 0x05 ; add a, es (58 60) ; kil
        cpu = make_cpu([0x11, 0x10, 0x16, 0x05, 0x58, 0x60, KIL], BC8186)
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual(cpu.a.get(), 0x15)

    def test_memory_pairs(self):
        # mov a, #esei (31 60) ; mov #xsxi, a (47 10) ; mov ci, #xsxi (34 70) ; kil
        cpu = make_cpu([0x31, 0x60, 0x47, 0x10, 0x34, 0x70, KIL], BC8186)
        set_pair(cpu, 'esei', 0x0300)
        set_pair(cpu, 'xsxi', 0x0301)
        cpu.membus.write_byte(0x0300, 0x99)
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual(cpu.a.get(), 0x99)
        self.assertEqual(cpu.membus.read_byte(0x0301), 0x99)
        self.assertEqual(cpu.ci.get(), 0x99)


class PairTargetTests(unittest.TestCase):
    """esei and xsxi behave like csci as jump, call and 16-bit ALU pairs: same PC, values and flags."""

    TARGET = 0x0200

    def compare(self, make_code, value, flags=()):
        results = {}
        for name in ('csci', 'esei', 'xsxi'):
            number = bc818x_isa.pairs_of(BC8186)[name][0]
            cpu = make_cpu(make_code(number), BC8186)
            cpu.membus.write_byte(self.TARGET, KIL)
            set_pair(cpu, name, value)
            for flag in flags:
                cpu.f.set_flag(flag, 1)
            self.assertEqual(run_cpu(cpu), '', name)
            results[name] = (cpu.pc.get(), get_pair(cpu, name), cpu.f.get(), get_pair(cpu, 'sssi'))
        self.assertEqual(results['esei'], results['csci'])
        self.assertEqual(results['xsxi'], results['csci'])
        return results['csci']

    def test_jmp_pair_taken_and_not_taken(self):
        self.assertEqual(self.compare(lambda p: [0x60, p, KIL], self.TARGET, (FR.ZERO,))[0], self.TARGET)
        self.assertEqual(self.compare(lambda p: [0x61, p, KIL], self.TARGET)[0], 0x0002)

    def test_cal_pair(self):
        pc, _, _, sssi = self.compare(lambda p: [0xA0, p << 4, KIL], self.TARGET)
        self.assertEqual(pc, self.TARGET)
        self.assertEqual(sssi, MEMSIZE - 1 - 3)

    def test_jrx_pair(self):
        # jrx z, pp (E2 8p) at 0000: the target is 0000 + offset + 1.
        pc = self.compare(lambda p: [0xE2, 0x80 | p, KIL], self.TARGET - 1, (FR.ZERO,))[0]
        self.assertEqual(pc, self.TARGET)

    def test_alu16_immediate_and_one_pair_forms(self):
        for label, make_code, value in (
                ('add 0x0001', lambda p: [0x5F, 0xA0, p << 4, 0x00, 0x01, KIL], 0xFFFF),
                ('sub 0x5f5f', lambda p: [0x5F, 0xA1, p << 4, 0x5F, 0x5F, KIL], 0x1234),
                ('xor 0x00ff', lambda p: [0x5F, 0xB4, p << 4, 0x00, 0xFF, KIL], 0x12FF),
                ('inc', lambda p: [0x5F, 0xAD, p << 4, KIL], 0x7FFF),
                ('dec', lambda p: [0x5F, 0xAE, p << 4, KIL], 0x0000),
                ('not', lambda p: [0x5F, 0xB7, p << 4, KIL], 0x00FF)):
            with self.subTest(op=label):
                self.compare(make_code, value)


# A bc8183 meeting a bc8186 register or pair: (label, prelude, bytes, message text after the address).
STOP_CASES = (
    ('mov ei, 0x01', [], [0x12, 0x01], 'MOV', 'register ei'),
    ('mov a, ei', [], [0x21, 0x20], 'MOV', 'register ei'),
    ('mov es, a', [], [0x26, 0x10], 'MOV', 'register es'),
    ('mov xi, #csci', [], [0x33, 0x80], 'MOV', 'register xi'),
    ('psh es', [], [0x86], 'PSH', 'register es'),
    ('pop xi', [0x84], [0x93], 'POP', 'register xi'),
    ('add a, es', [], [0x58, 0x60], 'CLC', 'register es'),
    ('sub a, xs (short alias)', [], [0x59, 0x70], 'CLC', 'register xs'),
    ('mov a, #esei', [], [0x31, 0x60], 'MOV', 'pair esei'),
    ('mov #xsxi, a', [], [0x47, 0x10], 'MOV', 'pair xsxi'),
    ('jmp z, esei', [], [0x60, 0x06], 'JMP', 'pair esei'),
    ('jmp nz, xsxi (not taken)', [], [0x64, 0x07], 'JMP', 'pair xsxi'),
    ('cal xsxi', [], [0xA0, 0x70], 'CAL', 'pair xsxi'),
    ('jrx z, esei', [], [0xE2, 0x86], 'EXT', 'pair esei'),
    ('add esei, 0x0001', [], [0x5F, 0xA0, 0x60, 0x00, 0x01], 'CLC', 'pair esei'),
    ('add esei, 0x5f5f', [], [0x5F, 0xA0, 0x60, 0x5F, 0x5F], 'CLC', 'pair esei'),
    ('inc xsxi', [], [0x5F, 0xAD, 0x70], 'CLC', 'pair xsxi'),
    ('add esei, csci (register form)', [], [0x5F, 0xA8, 0x68], 'CLC', 'pair esei'),
    ('out #a, ei', [], [0xD8, 0x12], 'OUT', 'register ei'),
)


class Bc8183StopTests(unittest.TestCase):
    def run_case(self, prelude, data):
        # mov ci, 0x07 and the prelude, then the instruction, then KIL.
        head = [0x14, 0x07] + prelude
        cpu = make_cpu(head + data + [KIL], BC8183)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cpu.inc_pc(0)
            for _ in range(1 + len(prelude)):
                cpu.run_next_opcode()
            before = state(cpu)
            cpu.run_next_opcode()
        return cpu, len(head), before, err.getvalue()

    def test_each_old_form_with_a_bc8186_register_or_pair_stops_cleanly(self):
        for label, prelude, data, group, what in STOP_CASES:
            with self.subTest(case=label):
                cpu, at, before, err = self.run_case(prelude, data)
                self.assertTrue(cpu.kill)
                self.assertEqual(cpu.pc.get(), at)
                self.assertEqual(cpu.nextbyte, data[0])
                self.assertEqual(state(cpu), before)
                self.assertEqual(err, '%s at %04x names the bc8186 %s; bc8183 CPU stopped\n' % (group, at, what))

    def test_the_same_bytes_run_on_a_bc8186(self):
        for label, prelude, data, group, what in STOP_CASES:
            if group in ('JMP', 'CAL', 'EXT') or label.startswith('add esei, csci'):
                continue        # jump targets are covered by PairTargetTests; D-9 keeps the register form
            with self.subTest(case=label):
                cpu = make_cpu([0x14, 0x07] + prelude + data + [KIL], BC8186)
                cpu.iobus = None if group != 'OUT' else _Sink()
                self.assertEqual(run_cpu(cpu), '')
                self.assertEqual(cpu.pc.get(), 2 + len(prelude) + len(data))

    def test_the_stop_goes_to_the_debug_trace(self):
        cpu = make_cpu([0x12, 0x01, KIL], BC8183)
        cpu.debug = True
        logged = []
        cpu.filelog = logged.extend
        run_cpu(cpu)
        self.assertTrue(any('MOV at 0000 names the bc8186 register ei; bc8183 CPU stopped' in line
                            for line in logged))
        self.assertFalse(any('exception at' in line for line in logged))

    def test_a_non_pair_register_keeps_the_mem_access_kill(self):
        # mov a, #pc (31 F0): not a pair on either CPU, still the MEM ACCESS TROUBLE kill, no message.
        for name in (BC8183, BC8186):
            with self.subTest(cpu=name):
                cpu = make_cpu([0x31, 0xF0, KIL], name)
                self.assertEqual(run_cpu(cpu), '')
                self.assertTrue(cpu.kill)


class _Sink:
    """An I/O bus that takes every byte."""

    def write_byte(self, port, val):
        pass


class CliRegisterStopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bc64reg")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_a_bc8186_register_on_the_bc64_exits_zero_and_dumps(self):
        rom = os.path.join(self.tmp, "test.rom")
        with open(rom, "wb") as f:
            f.write(bytes([0x14, 0x07, 0x12, 0x01, KIL]))      # mov ci, 0x07 ; mov ei, 0x01 ; kil
        result = subprocess.run([sys.executable, BC64_PY, rom, "--machine", "bc64"], input=b"", cwd=self.tmp,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"MOV at 0002 names the bc8186 register ei; bc8183 CPU stopped", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"exception at", result.stdout + result.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "bc64.dmp")))


if __name__ == '__main__':
    unittest.main()
