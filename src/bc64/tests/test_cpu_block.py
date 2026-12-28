"""The bc8186 block instructions E8-EA: cpl, cpr and fil with the count in esei (#302 T1).

One execution moves one byte; PC stays on the instruction until the count is 0, so n bytes are n executions and
a count of 0 is one execution that changes only PC. No flag changes. The encodings are written out here on
purpose, so a changed value in the ISA module fails a test.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

import bc818x_isa
from bc64 import bc64_env
from bc64 import bc64_machine
from bc64 import bc64_mem
from bc64 import bc64_web
from bc64 import bc8183_cpu

SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")
BC8183 = bc818x_isa.CPU_BC8183
BC8186 = bc818x_isa.CPU_BC8186
CPL = [0xE8, 0x60]
CPR = [0xE9, 0x60]
FIL = [0xEA, 0x60]
BLOCK = {'cpl': CPL, 'cpr': CPR, 'fil': FIL}
KIL = 0xF0
AT = 0x0200             # the instruction; KIL after it
FLAG_VALUES = (0x00, 0x05, 0x0A, 0x0F)
PAIRS = ('csci', 'dsdi', 'esei', 'xsxi', 'sssi')
DATA = bytes(range(0x41, 0x49))


def prepare(cpu, code, a=0x00, flags=0x0A, memory=None, **pairs):
    """Put `code` and KIL at AT and set PC, a, the flags, memory blocks and pairs."""
    for i, byte in enumerate(list(code) + [KIL]):
        cpu.membus.write_byte(AT + i, byte)
    for start, data in (memory or {}).items():
        for i, byte in enumerate(data):
            cpu.membus.write_byte((start + i) & 0xffff, byte)
    for name, value in pairs.items():
        high, low = bc818x_isa.pairs_of(BC8186)[name]
        cpu.regs[high].set(value >> 8)
        cpu.regs[low].set(value & 0xff)
    cpu.a.set(a)
    for bit in range(4):
        cpu.f.set_flag(bit, flags >> bit & 1)
    cpu.pc.set(AT)
    cpu.inc_pc(0)
    return cpu


def make_cpu(code, size=0x10000, cpu=BC8186, **setup):
    mem = bc64_mem.MemBus(bc64_env.Environment(False), size)
    return prepare(bc8183_cpu.Bc8183(mem, None, False, cpu=cpu), code, **setup)


def make_machine(code, **setup):
    computer = bc64_machine.Bc64(bc64_env.Environment(False), False, no_floppy=True)
    prepare(computer.cpu, code, **setup)
    return computer


def pair(cpu, name):
    high, low = bc818x_isa.pairs_of(BC8186)[name]
    return cpu.regs[high].get() << 8 | cpu.regs[low].get()


def read(cpu, start, length):
    return bytes(cpu.membus.read_byte((start + i) & 0xffff) for i in range(length))


def state(cpu):
    """Everything the program can see: registers (PC too) and memory."""
    return {n: r.get() for n, r in cpu.regs.items()}, bytes(cpu.membus.mem)


def step(cpu, count=1):
    """Run `count` executions; returns the stderr text."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        for _ in range(count):
            cpu.run_next_opcode()
    return err.getvalue()


class BlockFormTests(unittest.TestCase):
    def test_the_forms_and_their_ids(self):
        for form_id, (name, code) in enumerate(BLOCK.items(), 0x61):
            with self.subTest(form=name):
                form = bc818x_isa.FORMS[form_id]
                self.assertEqual((form.key, form.mnemonic, form.syntax), (name, name, name + ' esei'))
                self.assertEqual(form.operands, ('esei',))
                self.assertEqual((form.length, form.cpu, form.emitted), (2, BC8186, True))
                self.assertIs(bc818x_isa.form_for_bytes(bytes(code)), form)

    def test_another_operand_byte_matches_no_form(self):
        for code in BLOCK.values():
            for operand in (0x00, 0x20, 0x61, 0x70, 0x80):
                self.assertIsNone(bc818x_isa.form_for_bytes(bytes([code[0], operand])))


class BlockTestBase(unittest.TestCase):
    def run_block(self, cpu, count):
        """Run the instruction to its end: exactly max(count, 1) executions, PC on it until the last."""
        executions = max(count, 1)
        flags, a = cpu.f.get(), cpu.a.get()
        untouched = pair(cpu, 'xsxi'), pair(cpu, 'sssi')
        for done in range(1, executions + 1):
            self.assertEqual(cpu.pc.get(), AT)
            self.assertEqual(step(cpu), '')
            self.assertFalse(cpu.kill)
            self.assertEqual(pair(cpu, 'esei'), max(count - done, 0))
            self.assertEqual(cpu.f.get(), flags)
            self.assertEqual(cpu.a.get(), a)
        self.assertEqual(cpu.pc.get(), AT + 2)
        self.assertEqual((pair(cpu, 'xsxi'), pair(cpu, 'sssi')), untouched)

    def copy(self, code, source, target, data=DATA):
        cpu = make_cpu(code, a=0x5A, memory={source: data}, csci=source, dsdi=target, esei=len(data),
                       xsxi=0x1234, sssi=0xF000)
        self.run_block(cpu, len(data))
        if code == CPL:
            ends = (source + len(data)) & 0xffff, (target + len(data)) & 0xffff
        else:
            ends = source, target
        self.assertEqual((pair(cpu, 'csci'), pair(cpu, 'dsdi')), ends)
        return cpu


class CopyTests(BlockTestBase):
    def test_no_overlap(self):
        for code in (CPL, CPR):
            with self.subTest(code=bytes(code).hex()):
                cpu = self.copy(code, 0x1000, 0x2000)
                self.assertEqual(read(cpu, 0x1FFF, len(DATA) + 2), b'\0' + DATA + b'\0')
                self.assertEqual(read(cpu, 0x0FFF, len(DATA) + 2), b'\0' + DATA + b'\0')

    def test_overlap_in_the_right_direction(self):
        for code, source, target in ((CPL, 0x1003, 0x1000), (CPR, 0x1000, 0x1003)):
            with self.subTest(code=bytes(code).hex()):
                cpu = self.copy(code, source, target)
                self.assertEqual(read(cpu, target, len(DATA)), DATA)

    def test_overlap_in_the_wrong_direction_smears(self):
        cpu = self.copy(CPL, 0x1000, 0x1001)
        self.assertEqual(read(cpu, 0x1000, len(DATA) + 1), DATA[:1] * (len(DATA) + 1))
        cpu = self.copy(CPR, 0x1001, 0x1000)
        self.assertEqual(read(cpu, 0x1000, len(DATA) + 1), DATA[-1:] * (len(DATA) + 1))

    def test_the_order_of_the_bytes(self):
        for code, first in ((CPL, 0), (CPR, len(DATA) - 1)):
            with self.subTest(code=bytes(code).hex()):
                cpu = make_cpu(code, memory={0x1000: DATA}, csci=0x1000, dsdi=0x2000, esei=len(DATA))
                step(cpu)
                expected = bytearray(len(DATA))
                expected[first] = DATA[first]
                self.assertEqual(read(cpu, 0x2000, len(DATA)), bytes(expected))

    def test_count_one(self):
        for code in (CPL, CPR):
            with self.subTest(code=bytes(code).hex()):
                cpu = self.copy(code, 0x1000, 0x2000, b'\x99')
                self.assertEqual(read(cpu, 0x1FFF, 3), b'\0\x99\0')

    def test_source_and_target_wrap_at_64k(self):
        for code in (CPL, CPR):
            for source, target in ((0xFFFD, 0x2000), (0x1000, 0xFFFD)):
                with self.subTest(code=bytes(code).hex(), source=source):
                    cpu = self.copy(code, source, target)
                    self.assertEqual(read(cpu, target, len(DATA)), DATA)

    def test_a_count_above_255(self):
        data = bytes(i * 7 & 0xff for i in range(0x203))
        for code in (CPL, CPR):
            with self.subTest(code=bytes(code).hex()):
                cpu = self.copy(code, 0x10F0, 0x20F8, data)
                self.assertEqual(read(cpu, 0x20F8, len(data)), data)


class FillTests(BlockTestBase):
    def fill(self, target, count, a=0x5A):
        cpu = make_cpu(FIL, a=a, csci=0x3456, dsdi=target, esei=count, xsxi=0x1234, sssi=0xF000)
        self.run_block(cpu, count)
        self.assertEqual(pair(cpu, 'csci'), 0x3456)
        self.assertEqual(pair(cpu, 'dsdi'), (target + count) & 0xffff)
        self.assertEqual(read(cpu, target - 1, count + 2), b'\0' + bytes([a]) * count + b'\0')

    def test_fill(self):
        for count in (1, 5, 0x102):
            with self.subTest(count=count):
                self.fill(0x20FE, count)

    def test_fill_wraps_at_64k(self):
        self.fill(0xFFFD, 6)


class CommonTests(BlockTestBase):
    def test_count_zero_is_one_execution_that_changes_only_pc(self):
        for name, code in BLOCK.items():
            with self.subTest(form=name):
                cpu = make_cpu(code, a=0x5A, memory={0x1000: DATA}, csci=0x1000, dsdi=0x2000, esei=0)
                registers, memory = state(cpu)
                self.run_block(cpu, 0)
                registers[bc818x_isa.REG_PC] = AT + 2
                self.assertEqual(state(cpu), (registers, memory))

    def test_every_flag_value_is_kept(self):
        for name, code in BLOCK.items():
            for flags in FLAG_VALUES:
                with self.subTest(form=name, flags=flags):
                    cpu = make_cpu(code, flags=flags, csci=0x1000, dsdi=0x2000, esei=2)
                    self.assertEqual(cpu.f.get(), flags)
                    self.run_block(cpu, 2)

    def test_a_block_over_the_instruction_runs_the_new_bytes(self):
        # The first byte written replaces the opcode with KIL: the next fetch stops the CPU there.
        cpu = make_cpu(FIL, a=KIL, dsdi=AT, esei=3)
        self.assertEqual(step(cpu, 2), '')
        self.assertTrue(cpu.kill)
        self.assertEqual((cpu.pc.get(), pair(cpu, 'esei'), pair(cpu, 'dsdi')), (AT, 2, AT + 1))


class CountAndResumeTests(unittest.TestCase):
    COUNT = len(DATA)

    def setup_values(self):
        return dict(a=0x5A, memory={0x1000: DATA}, csci=0x1000, dsdi=0x1003, esei=self.COUNT)

    def finished(self, code):
        computer = make_machine(code, **self.setup_values())
        self.assertTrue(computer.run(max_instructions=100))
        self.assertEqual(computer.instructions_executed, self.COUNT + 1)     # KIL is the one more
        return state(computer.cpu)

    def test_one_instruction_is_counted_per_byte_and_a_stopped_run_continues(self):
        for name, code in BLOCK.items():
            with self.subTest(form=name):
                expected = self.finished(code)
                computer = make_machine(code, **self.setup_values())
                self.assertFalse(computer.run(max_instructions=3))
                self.assertEqual(computer.instructions_executed, 3)
                cpu = computer.cpu
                self.assertEqual(cpu.pc.get(), AT)
                self.assertEqual(pair(cpu, 'esei'), self.COUNT - 3)
                self.assertEqual(pair(cpu, 'csci'), 0x1003 if name == 'cpl' else 0x1000)
                self.assertEqual(pair(cpu, 'dsdi'), 0x1003 if name == 'cpr' else 0x1006)
                self.assertTrue(computer.run(max_instructions=100))
                self.assertEqual(computer.instructions_executed, self.COUNT - 3 + 1)
                self.assertEqual(state(cpu), expected)

    def test_web_machine_slices_give_the_same_result(self):
        for name, code in BLOCK.items():
            for size in (1, 3):
                with self.subTest(form=name, slice=size):
                    # The web machine starts with KIL at 0xffff, so the reference has it too.
                    reference = make_machine(code, **self.setup_values())
                    reference.write_top_kil()
                    self.assertTrue(reference.run(max_instructions=100))
                    web = bc64_web.WebMachine(None, 0x0123, 0x0456)
                    prepare(web.computer.cpu, code, **self.setup_values())
                    slices = 1
                    while web.step(size)[0] == bc64_web.STATUS_RUNNING:
                        slices += 1
                        self.assertLess(slices, 100)
                    self.assertEqual(web.status, bc64_web.STATUS_HALTED)
                    self.assertEqual(slices, -(-(self.COUNT + 1) // size))
                    self.assertEqual(state(web.computer.cpu), state(reference.cpu))


class StopTests(unittest.TestCase):
    def test_a_wrong_operand_byte_stops_cleanly(self):
        for name, code in BLOCK.items():
            for operand in (0x00, 0x20, 0x61, 0x70, 0x80, 0x90):
                for count in (0, 2):
                    with self.subTest(form=name, operand=operand, count=count):
                        cpu = make_cpu([code[0], operand], csci=0x1000, dsdi=0x2000, esei=count)
                        before = state(cpu)
                        err = step(cpu)
                        self.assertTrue(cpu.kill)
                        self.assertEqual(state(cpu), before)
                        self.assertEqual(err, 'EXT at 0200: block sub-opcode 0x%x does not accept the operand '
                                              'byte %02x, CPU stopped\n' % (code[0] & 0xF, operand))

    def test_a_refused_access_leaves_the_pairs_at_the_failed_byte(self):
        # A 0x400-byte memory; cpl and fil reach its end after two bytes, cpr starts beyond it.
        cases = (
            ('cpl write', CPL, 0x0300, 0x03FE, 5, 2, 'write', 0x400),
            ('cpl read', CPL, 0x03FE, 0x0300, 5, 2, 'read', 0x400),
            ('cpr write', CPR, 0x0300, 0x03FE, 5, 0, 'write', 0x402),
            ('cpr read', CPR, 0x03FE, 0x0300, 5, 0, 'read', 0x402),
            ('fil write', FIL, 0x0300, 0x03FE, 5, 2, 'write', 0x400),
        )
        for label, code, source, target, count, done, kind, addr in cases:
            with self.subTest(case=label):
                cpu = make_cpu(code, size=0x400, a=0x5A, csci=source, dsdi=target, esei=count, sssi=0x03F0)
                self.assertEqual(step(cpu, done), '')
                before = state(cpu)
                err = step(cpu)
                self.assertTrue(cpu.kill)
                self.assertEqual(state(cpu), before)
                self.assertEqual(cpu.pc.get(), AT)
                self.assertEqual(pair(cpu, 'esei'), count - done)
                self.assertEqual(pair(cpu, 'csci'), source + (done if code == CPL else 0))
                self.assertEqual(pair(cpu, 'dsdi'), target + done)
                self.assertEqual(err, 'MEM at 0200: %s outside memory at 0x%x, CPU stopped\n' % (kind, addr))

    def test_a_bc8183_stops_with_the_feature_message(self):
        for name, code in BLOCK.items():
            with self.subTest(form=name):
                cpu = make_cpu(code, cpu=BC8183, csci=0x1000, dsdi=0x2000)
                before = state(cpu)
                err = step(cpu)
                self.assertTrue(cpu.kill)
                self.assertEqual(state(cpu), before)
                self.assertEqual(err, '%s esei at 0200 is a bc8186 instruction; bc8183 CPU stopped\n' % name)

    def test_the_bc64_profile_exits_zero_and_dumps(self):
        for name, code in BLOCK.items():
            with self.subTest(form=name), tempfile.TemporaryDirectory(prefix="bc64block") as tmp:
                rom = os.path.join(tmp, "test.rom")
                with open(rom, "wb") as f:
                    f.write(bytes(code + [KIL]))
                result = subprocess.run([sys.executable, BC64_PY, rom, "--machine", "bc64"], input=b"", cwd=tmp,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(b"%s esei at 0000 is a bc8186 instruction; bc8183 CPU stopped" % name.encode(),
                              result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertTrue(os.path.exists(os.path.join(tmp, "bc64.dmp")))

    def test_e7_is_unknown_on_both_cpus(self):
        for cpu_name in (BC8183, BC8186):
            for operand in (0x00, 0x60):
                with self.subTest(cpu=cpu_name, operand=operand):
                    cpu = make_cpu([0xE7, operand], cpu=cpu_name)
                    self.assertEqual(step(cpu), 'EXT at 0200: unknown sub-opcode 0x7, CPU stopped\n')
                    self.assertTrue(cpu.kill)
                    self.assertEqual(cpu.pc.get(), AT)


if __name__ == '__main__':
    unittest.main()
