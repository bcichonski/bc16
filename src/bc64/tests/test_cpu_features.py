"""CPU feature guard and the clean stop on an unknown 16-bit ALU code (#299, T2).

The shipped form table has no bc8186 form yet, so the guard is proved with an injected table: a copy of
`FORMS` in which one real, executable bc8183 form is retagged bc8186 (D-3). On a bc8183 CPU that form
stops the CPU before it runs; on a bc8186 CPU it runs exactly as today.
"""
import contextlib
import dataclasses
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bc818x_isa
from bc64 import bc8183_cpu
from bc64 import bc64_env
from bc64 import bc64_mem

MEMSIZE = 0x400
STEP_LIMIT = 1000
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")

BC8183 = bc818x_isa.CPU_BC8183
BC8186 = bc818x_isa.CPU_BC8186

# CS:CI = 0x1234, then add cs, 0x0001 (5F A0 80 00 01), then KIL.
ADD16_PROGRAM = [0x18, 0x12, 0x14, 0x34, 0x5f, 0xa0, 0x80, 0x00, 0x01, 0xf0]
ADD16_AT = 0x0004
# CS:CI = 0x1234, DS:DI = 0x0002, add cs, ds (5F A8 89), then KIL.
ADD16_REG_PROGRAM = [0x18, 0x12, 0x14, 0x34, 0x19, 0x00, 0x15, 0x02, 0x5f, 0xa8, 0x89, 0xf0]


def retagged(key, cpu=BC8186):
    """A copy of FORMS with the form `key` tagged as a `cpu` form."""
    return tuple(dataclasses.replace(form, cpu=cpu) if form.key == key else form
                 for form in bc818x_isa.FORMS)


def make_cpu(code, cpu=BC8183, forms=bc818x_isa.FORMS):
    env = bc64_env.Environment(False)
    mem = bc64_mem.MemBus(env, MEMSIZE)
    for i, b in enumerate(code):
        mem.write_byte(i, b)
    return bc8183_cpu.Bc8183(mem, None, False, cpu=cpu, forms=forms)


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


class RealTableTests(unittest.TestCase):
    def test_default_cpu_is_bc8183_over_the_shipped_table(self):
        cpu = make_cpu([0xf0])
        self.assertEqual(cpu.cpu_name, BC8183)
        self.assertEqual(cpu.forms, tuple(bc818x_isa.FORMS))

    def test_no_guard_is_installed_when_no_form_is_lacking(self):
        # D-4: decode is exactly today's, with no wrapper in the dispatch table.
        # The bc8183 lacks the bc8186 frame forms, which stop in op_EXT without a wrapper.
        for name in (BC8183, BC8186):
            with self.subTest(cpu=name):
                cpu = make_cpu([0xf0], cpu=name)
                if name == BC8186:
                    self.assertEqual(cpu.lacking_forms, ())
                for nibble, opname in bc818x_isa.OPCODE_NAMES.items():
                    self.assertEqual(cpu.instructions[nibble], getattr(cpu, 'op_' + opname))

    def test_unknown_cpu_name_is_a_value_error(self):
        with self.assertRaises(ValueError):
            make_cpu([0xf0], cpu='bc9999')

    def test_add16_runs_on_both_cpus(self):
        for name in (BC8183, BC8186):
            with self.subTest(cpu=name):
                cpu = make_cpu(ADD16_PROGRAM, cpu=name)
                self.assertEqual(run_cpu(cpu), '')
                self.assertEqual((cpu.cs.get(), cpu.ci.get()), (0x12, 0x35))


class FeatureGuardTests(unittest.TestCase):
    def test_lacking_form_stops_a_bc8183_cpu_before_it_runs(self):
        cpu = make_cpu(ADD16_PROGRAM, forms=retagged('add16.imm16'))
        err = run_cpu(cpu)
        self.assertTrue(cpu.kill)
        self.assertEqual(cpu.pc.get(), ADD16_AT)
        self.assertEqual((cpu.cs.get(), cpu.ci.get()), (0x12, 0x34))
        self.assertIn('add pair, 0xHHHH at 0004 is a bc8186 instruction; bc8183 CPU stopped', err)
        self.assertEqual(len(err.splitlines()), 1)

    def test_same_program_runs_on_a_bc8186_cpu(self):
        cpu = make_cpu(ADD16_PROGRAM, cpu=BC8186, forms=retagged('add16.imm16'))
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual((cpu.cs.get(), cpu.ci.get()), (0x12, 0x35))
        self.assertEqual(cpu.pc.get(), len(ADD16_PROGRAM) - 1)

    def test_only_the_lacking_form_stops_other_forms_of_its_opcode_run(self):
        # add16.reg shares the first byte 5F with add16.imm16 and stays bc8183.
        cpu = make_cpu(ADD16_REG_PROGRAM, forms=retagged('add16.imm16'))
        self.assertEqual(run_cpu(cpu), '')
        self.assertEqual((cpu.cs.get(), cpu.ci.get()), (0x12, 0x36))

    def test_lacking_control_flow_form_stops(self):
        # jrx z, +3 (E1 00 00 03) at 0000: jumps to 0006 when it runs.
        program = [0xe1, 0x00, 0x00, 0x03, 0xf0, 0x00, 0x11, 0x07, 0xf0]
        forms = retagged('jrx.label')
        stopped = make_cpu(program, forms=forms)
        stopped.f.set_flag(bc8183_cpu.FlagsRegister.ZERO, 1)
        err = run_cpu(stopped)
        self.assertEqual(stopped.pc.get(), 0)
        self.assertIn('jrx t, :label at 0000 is a bc8186 instruction; bc8183 CPU stopped', err)

        ran = make_cpu(program, cpu=BC8186, forms=forms)
        ran.f.set_flag(bc8183_cpu.FlagsRegister.ZERO, 1)
        self.assertEqual(run_cpu(ran), '')
        self.assertEqual(ran.a.get(), 0x07)

    def test_only_affected_opcodes_are_wrapped(self):
        cpu = make_cpu([0xf0], forms=retagged('add16.imm16'))
        clc = bc818x_isa.OP_CLC
        for nibble, opname in bc818x_isa.OPCODE_NAMES.items():
            if nibble != clc:
                self.assertEqual(cpu.instructions[nibble], getattr(cpu, 'op_' + opname))
        self.assertNotEqual(cpu.instructions[clc], cpu.op_CLC)


class UnknownAlu16CodeTests(unittest.TestCase):
    CASES = (
        ('unknown group', [0x5f, 0xc0, 0x80, 0x00, 0x00, 0xf0], '5f c0'),
        ('unknown op in the arithmetic group', [0x5f, 0xa5, 0x80, 0x00, 0x00, 0xf0], '5f a5'),
        ('unknown op in the binary group', [0x5f, 0xb0, 0x80, 0x00, 0x00, 0xf0], '5f b0'),
        ('unknown register-form op', [0x5f, 0xaf, 0x80, 0xf0], '5f af'),
    )

    def test_unknown_code_stops_cleanly_on_both_cpus(self):
        for name in (BC8183, BC8186):
            for label, program, code in self.CASES:
                with self.subTest(cpu=name, case=label):
                    cpu = make_cpu([0x18, 0x12] + program, cpu=name)
                    err = run_cpu(cpu)
                    self.assertTrue(cpu.kill)
                    self.assertEqual(cpu.pc.get(), 2)
                    self.assertEqual(cpu.cs.get(), 0x12)
                    self.assertIn('CLC at 0002: unknown 16-bit ALU code %s, CPU stopped' % code, err)

    def test_message_goes_to_the_debug_trace_too(self):
        cpu = make_cpu([0x5f, 0xc0, 0x80, 0x00, 0x00, 0xf0])
        cpu.debug = True
        logged = []
        cpu.filelog = logged.extend
        run_cpu(cpu)
        self.assertTrue(any('unknown 16-bit ALU code 5f c0' in line for line in logged))


class CliStopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bc64feat")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_unknown_alu16_code_exits_zero_and_dumps(self):
        rom = os.path.join(self.tmp, "test.rom")
        with open(rom, "wb") as f:
            f.write(bytes([0x5f, 0xc0, 0x80, 0x00, 0x00, 0xf0]))
        result = subprocess.run([sys.executable, BC64_PY, rom], input=b"", cwd=self.tmp,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"unknown 16-bit ALU code 5f c0, CPU stopped", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "bc64.dmp")))


if __name__ == '__main__':
    unittest.main()
