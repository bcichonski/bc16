"""A bus refusal (#63) stops the CPU cleanly: MemoryAccessError from an access ends in one `MEM at` line."""
import contextlib
import importlib.util
import io
import os
import unittest

from bc64 import bc8183_cpu
from bc64 import bc64_env
from bc64 import bc64_mem

PSH_PC = 0x8f
LOAD_A_FROM_CSCI = [0x31, 0x40]      # mov a, #cics
STORE_A_TO_CSCI = [0x44, 0x10]       # mov #cics, a
MOV_CS_1 = [0x18, 0x01]
MOV_A_5A = [0x11, 0x5a]
MOV_PAIR_PC = [0x44, 0xf0]           # mov #cics, pc
JMP_C_PAIR_2 = [0x61, 0x02]          # carry clear: not taken, names pair number 2 (bc8186 only)
PSH_TAG = bc8183_cpu.Bc8183.STACKFRAME_TYPE_PUSH


def load_bc64_main():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "bc64.py")
    spec = importlib.util.spec_from_file_location("bc64_main_membus_stop", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bc64_main = load_bc64_main()


def small_cpu(placed, size=0x100):
    """A CPU on a `size` bus; `placed` maps address to a list of bytes."""
    mem = bc64_mem.MemBus(bc64_env.Environment(False), size)
    for start, code in placed.items():
        for i, b in enumerate(code):
            mem.write_byte(start + i, b)
    return bc8183_cpu.Bc8183(mem, None, False)


def full_cpu(placed):
    computer = bc64_main.Bc64(bc64_env.Environment(False), False, no_floppy=True)
    for start, code in placed.items():
        for i, b in enumerate(code):
            computer.mem.write_byte(start + i, b)
    computer.write_top_kil()
    return computer.cpu


def run(cpu, limit=1000):
    """Run to kill from the CPU's current PC; returns (stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        cpu.inc_pc(0)
        steps = 0
        while not cpu.kill:
            steps += 1
            if steps > limit:
                raise AssertionError("did not stop")
            cpu.run_next_opcode()
    return out.getvalue(), err.getvalue()


class SmallBusStopTests(unittest.TestCase):
    def assertMemStop(self, cpu, out, err, line):
        self.assertTrue(cpu.kill)
        self.assertEqual(out, "")
        self.assertEqual(err, line + "\n")

    def test_load_through_a_pair_past_the_end_stops(self):
        cpu = small_cpu({0: MOV_CS_1 + LOAD_A_FROM_CSCI})
        cpu.a.set(0x77)
        out, err = run(cpu)
        self.assertMemStop(cpu, out, err, "MEM at 0004: read outside memory at 0x100, CPU stopped")
        self.assertEqual(cpu.a.get(), 0x77)

    def test_store_through_a_pair_past_the_end_stops(self):
        cpu = small_cpu({0: MOV_CS_1 + MOV_A_5A + STORE_A_TO_CSCI})
        before = bytes(cpu.membus.mem)
        out, err = run(cpu)
        self.assertMemStop(cpu, out, err, "MEM at 0006: write outside memory at 0x100, CPU stopped")
        self.assertEqual(bytes(cpu.membus.mem), before)

    def test_fetch_past_the_end_stops(self):
        cpu = small_cpu({0xff: [0x00]})
        cpu.pc.set(0xff)
        out, err = run(cpu)
        self.assertMemStop(cpu, out, err, "MEM at 0100: read outside memory at 0x100, CPU stopped")

    def test_not_taken_jmp_with_a_foreign_pair_fetching_past_the_end_stops(self):
        for pair_byte in (0x02, 0x03):
            with self.subTest(pair=pair_byte):
                cpu = small_cpu({0xfe: [JMP_C_PAIR_2[0], pair_byte]})
                cpu.pc.set(0xfe)
                out, err = run(cpu)
                self.assertMemStop(cpu, out, err, "MEM at 0100: read outside memory at 0x100, CPU stopped")

    def test_unrelated_exception_still_propagates(self):
        cpu = small_cpu({0: [0x00]})

        def boom():
            raise RuntimeError("not a bus error")

        cpu.instructions[0] = boom
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cpu.inc_pc(0)
            with self.assertRaises(RuntimeError):
                cpu.run_next_opcode()
        self.assertIn("exception at", out.getvalue())
        self.assertFalse(cpu.kill)
        self.assertNotIn("MEM at", err.getvalue())

    def test_stop_goes_to_the_debug_trace(self):
        cpu = small_cpu({0: MOV_CS_1 + LOAD_A_FROM_CSCI})
        cpu.debug = True
        cpu.flush_debug = lambda: None
        cpu.filelog = lambda messages: None
        run(cpu)
        self.assertIn("MEM at 0004: read outside memory at 0x100, CPU stopped\n", cpu.mesglog)

    def test_run_returns_after_the_stop(self):
        cpu = small_cpu({0: MOV_CS_1 + LOAD_A_FROM_CSCI})
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            cpu.run()
        self.assertTrue(cpu.kill)
        self.assertIn("MEM at 0004", err.getvalue())


class FullBusValueFaultTests(unittest.TestCase):
    def test_psh_pc_above_0xff_stops_with_the_tag_written(self):
        cpu = full_cpu({0x100: [PSH_PC, 0xf0]})
        cpu.pc.set(0x100)
        ss_si = (cpu.ss.get(), cpu.si.get())
        out, err = run(cpu)
        self.assertTrue(cpu.kill)
        self.assertEqual(out, "")
        self.assertEqual(err, "MEM at 0100: write of 0x100 at 0xfffe is not a byte, CPU stopped\n")
        self.assertEqual(cpu.membus.mem[0xfffd], PSH_TAG)
        self.assertEqual((cpu.ss.get(), cpu.si.get()), ss_si)
        self.assertEqual(cpu.pc.get(), 0x100)       # Decision 4: PC stays on the instruction

    def test_mov_pair_pc_above_0xff_stops_with_memory_unchanged(self):
        cpu = full_cpu({0x100: MOV_PAIR_PC + [0xf0]})
        cpu.pc.set(0x100)
        cpu.cs.set(0x02)
        before = bytes(cpu.membus.mem)
        out, err = run(cpu)
        self.assertTrue(cpu.kill)
        self.assertEqual(out, "")
        self.assertEqual(err, "MEM at 0102: write of 0x102 at 0x200 is not a byte, CPU stopped\n")
        self.assertEqual(bytes(cpu.membus.mem), before)
        self.assertEqual(cpu.pc.get(), 0x102)       # Decision 4: not rewound, as at the fault

    def test_machine_run_returns_true_after_the_stop(self):
        computer = bc64_main.Bc64(bc64_env.Environment(False), False, no_floppy=True)
        computer.mem.write_byte(0x100, PSH_PC)
        computer.write_top_kil()
        computer.cpu.pc.set(0x100)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(computer.run(max_instructions=50))
        self.assertTrue(computer.cpu.kill)


if __name__ == "__main__":
    unittest.main()
