"""The run loops (#303): a run without a trace takes the handlers straight from the active table (`run_fast`);
with the trace on, or with `run_next_opcode` replaced, it calls that method once per instruction (`run_traced`).

Both must run a program the same way and count the same steps, however the run ends: KIL, a clean stop, the
limit, a device that waits for input, or an exception.
"""
import contextlib
import io
import unittest
from unittest import mock

import bc818x_isa as isa
from bc64 import bc64_env
from bc64 import bc64_machine
from bc64 import bc8183_cpu
from bc64.bc64_web import NeedInput
from bc64.bc8183_cpu import Bc8183

A, CI, CS, DI, DS = isa.REG_A, isa.REG_CI, isa.REG_CS, isa.REG_DI, isa.REG_DS
EI, ES, PC = isa.REG_EI, isa.REG_ES, isa.REG_PC
FILL_AT = 0x8100
FILL_COUNT = 7


def op(opcode, low=0):
    return opcode << 4 | low


NOP = op(isa.OP_NOP)
KIL = isa.KIL_BYTE

# A block fill and then a counted loop with stack traffic: A = 3, loop: psh a, pop ci, dec, jmr nz loop.
PROGRAM = [
    op(isa.OP_MOV_IMM, DS), FILL_AT >> 8,
    op(isa.OP_MOV_IMM, DI), FILL_AT & 0xff,
    op(isa.OP_MOV_IMM, ES), 0,
    op(isa.OP_MOV_IMM, EI), FILL_COUNT,
    op(isa.OP_MOV_IMM, A), 0x5A,
    op(isa.OP_EXT, isa.EXT_BLOCK_FIL), isa.BLOCK_OPERAND,
    op(isa.OP_MOV_IMM, A), 3,
    op(isa.OP_PSH, A),
    op(isa.OP_POP, CI),
    op(isa.OP_CLC, isa.ALU_DEC),
    op(isa.OP_JMR, isa.COND_NZ), 0x83,
    KIL,
]
PROGRAM_STEPS = 5 + FILL_COUNT + 1 + 3 * 4 + 1

# The `mov #csci, a` stores `mov ci, 1` over the `mov di, 1` that follows it and is prefetched already.
NEXT_AT = 6
STORE_ONTO_NEXT = [
    op(isa.OP_MOV_IMM, CI), NEXT_AT,
    op(isa.OP_MOV_IMM, A), op(isa.OP_MOV_IMM, CI),
    op(isa.OP_MOV_MEM_REG, CS), A << 4,
    op(isa.OP_MOV_IMM, DI), 1,
    KIL,
]
STEPS_TO_STORE = 3


def make_machine(code, debug=False, machine=bc64_machine.DEFAULT_MACHINE, at=0, env=None):
    computer = bc64_machine.Bc64(env or bc64_env.Environment(False), debug, True, 1, machine)
    computer.mem.mem[at:at + len(code)] = bytes(code)
    computer.cpu.pc.set(at)
    return computer


def state(computer):
    cpu = computer.cpu
    return (tuple(cpu.cells), cpu.nextbyte, cpu.kill, bytes(computer.mem.mem))


def run(computer, limit=None):
    """`Bc64.run`; returns (result, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        result = computer.run(limit)
    return result, out.getvalue(), err.getvalue()


def collect_trace(computer):
    trace = []
    computer.cpu.filelog = trace.extend
    return trace


def counting(computer):
    """Replace `run_next_opcode` on the instance; returns the list that gets one PC per instruction."""
    cpu, seen = computer.cpu, []
    original = cpu.run_next_opcode

    def step():
        seen.append(cpu.pc.get())
        original()

    cpu.run_next_opcode = step
    return seen


class LoopTestCase(unittest.TestCase):
    def only_fast(self):
        """Fails the test when the stepping loop is chosen."""
        return mock.patch.object(Bc8183, 'run_traced', side_effect=AssertionError('stepping loop'))

    def only_stepping(self):
        return mock.patch.object(Bc8183, 'run_fast', side_effect=AssertionError('fast loop'))


class SameResultTests(LoopTestCase):
    def test_fast_stepped_and_traced_runs_end_in_the_same_state_and_count(self):
        for limit in (None, 1, 9, PROGRAM_STEPS, PROGRAM_STEPS + 100):
            with self.subTest(limit=limit):
                fast, stepped, traced = make_machine(PROGRAM), make_machine(PROGRAM), make_machine(PROGRAM, True)
                seen = counting(stepped)
                trace = collect_trace(traced)
                with self.only_fast():
                    fast_result = run(fast, limit)
                with self.only_stepping():
                    self.assertEqual(run(stepped, limit), fast_result)
                    self.assertEqual(run(traced, limit), fast_result)
                self.assertEqual(state(stepped), state(fast))
                self.assertEqual(state(traced), state(fast))
                count = None if limit is None else min(limit, PROGRAM_STEPS)
                for computer in (fast, stepped, traced):
                    self.assertEqual(computer.instructions_executed, count)
                self.assertEqual(len(seen), count or PROGRAM_STEPS)
                self.assertTrue(trace)

    def test_the_program_fills_the_block_and_halts(self):
        computer = make_machine(PROGRAM)
        self.assertEqual(run(computer), (True, '', ''))
        self.assertEqual(computer.mem.mem[FILL_AT:FILL_AT + FILL_COUNT + 1], b'\x5A' * FILL_COUNT + b'\0')

    def test_the_cpu_run_uses_the_fast_loop(self):
        fast, reference = make_machine(PROGRAM), make_machine(PROGRAM)
        with self.only_fast():
            fast.cpu.run()
        run(reference)
        self.assertEqual(state(fast), state(reference))


class ReplacedStepTests(LoopTestCase):
    def test_a_replaced_method_of_the_instance_sees_every_instruction(self):
        for start in (lambda c: run(c), lambda c: run(c, 1000), lambda c: c.cpu.run()):
            computer = make_machine(PROGRAM)
            seen = counting(computer)
            with self.only_stepping():
                start(computer)
            self.assertEqual(len(seen), PROGRAM_STEPS)

    def test_a_replaced_method_of_the_class_sees_every_instruction(self):
        original = Bc8183.run_next_opcode
        for start in (lambda c: run(c), lambda c: run(c, 1000), lambda c: c.cpu.run()):
            seen = []

            def step(cpu):
                seen.append(cpu.pc.get())
                original(cpu)

            computer = make_machine(PROGRAM)
            with mock.patch.object(Bc8183, 'run_next_opcode', step), self.only_stepping():
                start(computer)
            self.assertEqual(len(seen), PROGRAM_STEPS)

    def test_the_method_put_back_takes_the_fast_loop_again(self):
        computer = make_machine(PROGRAM)
        with mock.patch.object(computer.cpu, 'run_next_opcode'):
            pass
        with self.only_fast():
            self.assertTrue(run(computer)[0])

    def test_debug_switched_on_after_construction_gives_the_full_trace(self):
        late, early = make_machine(PROGRAM), make_machine(PROGRAM, True)
        late_trace, early_trace = collect_trace(late), collect_trace(early)
        late.cpu.debug = True
        with self.only_stepping():
            run(late)
            run(early)
        self.assertEqual(late_trace, early_trace)
        self.assertEqual(sum(line.startswith('PC: ') for line in late_trace), PROGRAM_STEPS + 1)
        self.assertIn('KILL at', late_trace[-1])

    def test_debug_switched_on_between_slices(self):
        computer = make_machine(PROGRAM)
        trace = collect_trace(computer)
        run(computer, 4)
        self.assertEqual(trace, [])
        computer.cpu.debug = True
        run(computer, 4)
        self.assertEqual(sum(line.startswith('PC: ') for line in trace), 4 + 1)


class LimitTests(LoopTestCase):
    CODE = [NOP, NOP, KIL]

    def slices(self, limits):
        computer = make_machine(self.CODE)
        results = []
        with self.only_fast():
            for limit in limits:
                results.append((run(computer, limit)[0], computer.instructions_executed))
        return results

    def test_limits_of_nothing_one_and_up_to_the_kil(self):
        self.assertEqual(self.slices([0, 1, 0, 1, 0, 1, 0, 5]),
                         [(False, 0), (False, 1), (False, 0), (False, 1), (False, 0), (True, 1),
                          (True, 0), (True, 0)])
        self.assertEqual(self.slices([2, 1]), [(False, 2), (True, 1)])
        self.assertEqual(self.slices([3]), [(True, 3)])
        self.assertEqual(self.slices([-1]), [(False, 0)])

    def test_the_kill_line_is_not_written_at_the_limit(self):
        computer = make_machine(self.CODE, True)
        trace = collect_trace(computer)
        run(computer, 2)
        self.assertFalse([line for line in trace if 'KILL' in line])
        run(computer, 1)
        self.assertIn('KILL at 0002', trace[-1])


class SliceTests(LoopTestCase):
    def sliced(self, code, sizes):
        computer = make_machine(code)
        total, index = 0, 0
        with self.only_fast():
            while True:
                halted = run(computer, sizes[index % len(sizes)])[0]
                total += computer.instructions_executed
                index += 1
                if halted:
                    return state(computer), total

    def test_slices_of_any_size_give_the_same_result(self):
        whole = make_machine(PROGRAM)
        run(whole)
        for sizes in ([1], [2], [3], [5], [8], [11], [1, 4, 2, 7], [PROGRAM_STEPS - 1], [PROGRAM_STEPS]):
            with self.subTest(sizes=sizes):
                self.assertEqual(self.sliced(PROGRAM, sizes), (state(whole), PROGRAM_STEPS))

    def test_a_boundary_right_after_a_store_onto_the_next_instruction_runs_the_new_byte(self):
        ci = lambda computer: computer.cpu.ci.get()
        di = lambda computer: computer.cpu.di.get()
        for sizes in ([100], [1, 100], [2, 100], [STEPS_TO_STORE + 1, 100]):
            with self.subTest(sizes=sizes):
                computer = make_machine(STORE_ONTO_NEXT)
                for size in sizes:
                    run(computer, size)
                self.assertTrue(computer.cpu.kill)
                self.assertEqual((di(computer), ci(computer)), (1, NEXT_AT))
        for sizes in ([STEPS_TO_STORE, 100], [1] * 10):
            with self.subTest(sizes=sizes):
                computer = make_machine(STORE_ONTO_NEXT)
                for size in sizes:
                    run(computer, size)
                self.assertTrue(computer.cpu.kill)
                self.assertEqual((di(computer), ci(computer)), (0, 1))


class UnlimitedRunTests(LoopTestCase):
    """An unlimited run asks its loop for one chunk after another until the KIL."""

    def chunked(self, size):
        return mock.patch.object(bc8183_cpu, 'UNLIMITED_CHUNK', size)

    def messages(self, computer):
        """Records every trace message, also those a run without a trace drops."""
        return mock.patch.object(computer.cpu, 'print_debug', wraps=computer.cpu.print_debug)

    def test_the_fast_loop_goes_on_to_the_kil(self):
        whole = make_machine(PROGRAM)
        run(whole)
        for size in (1, 3, PROGRAM_STEPS - 1, PROGRAM_STEPS):
            for start in (run, lambda c: c.cpu.run()):
                with self.subTest(size=size):
                    computer = make_machine(PROGRAM)
                    with self.chunked(size), self.only_fast(), self.messages(computer) as written:
                        start(computer)
                    self.assertEqual(state(computer), state(whole))
                    self.assertEqual(computer.cpu.executed, PROGRAM_STEPS)
                    lines = [call.args[0] for call in written.call_args_list]
                    self.assertEqual(sum(line.startswith('PC: ') for line in lines), 1)
                    self.assertEqual(sum('KILL at' in line for line in lines), 1)

    def test_the_stepping_loop_goes_on_to_the_kil_with_the_same_trace(self):
        whole = make_machine(PROGRAM, True)
        whole_trace = collect_trace(whole)
        run(whole)
        for size in (1, 3, PROGRAM_STEPS - 1, PROGRAM_STEPS):
            with self.subTest(size=size):
                computer = make_machine(PROGRAM, True)
                trace = collect_trace(computer)
                with self.chunked(size), self.only_stepping():
                    self.assertEqual(run(computer), (True, '', ''))
                self.assertEqual(state(computer), state(whole))
                self.assertEqual(computer.cpu.executed, PROGRAM_STEPS)
                self.assertEqual(trace, whole_trace)
                # One start context and one per instruction.
                self.assertEqual(sum(line.startswith('PC: ') for line in trace), PROGRAM_STEPS + 1)
                self.assertEqual(sum('KILL at' in line for line in trace), 1)

    def test_a_store_onto_the_next_instruction_at_a_chunk_boundary_runs_the_old_byte(self):
        for debug in (False, True):
            with self.subTest(debug=debug):
                computer = make_machine(STORE_ONTO_NEXT, debug)
                collect_trace(computer)
                with self.chunked(STEPS_TO_STORE):
                    run(computer)
                self.assertTrue(computer.cpu.kill)
                self.assertEqual((computer.cpu.di.get(), computer.cpu.ci.get()), (1, NEXT_AT))


class EndingTests(LoopTestCase):
    def test_a_device_that_waits_for_input_is_not_counted(self):
        code = [NOP, NOP, op(isa.OP_IN), DI << 4, KIL]
        for error in (NeedInput, bc64_env.EndOfInput):
            for replaced in (False, True):
                with self.subTest(error=error.__name__, replaced=replaced):
                    env = bc64_env.Environment(False)
                    env.get_char = mock.Mock(side_effect=error)
                    computer = make_machine(code, env=env)
                    if replaced:
                        counting(computer)
                    with self.assertRaises(error):
                        run(computer, 100)
                    self.assertEqual(computer.instructions_executed, 2)
                    self.assertEqual(computer.cpu.pc.get(), 3)

    def test_a_not_taken_jmp_with_a_foreign_pair_goes_on(self):
        for pair in ('xsxi', 'esei'):
            index = isa.CPU_PAIRS[isa.CPU_BC8186][pair][1]
            # dec of 1 sets Z, so the `nz` jump is not taken.
            code = [op(isa.OP_MOV_IMM, A), 1, op(isa.OP_CLC, isa.ALU_DEC),
                    op(isa.OP_JMP, isa.COND_NZ), index, op(isa.OP_MOV_IMM, DI), 9, KIL]
            for limit, count in ((None, None), (100, 5)):
                with self.subTest(pair=pair, limit=limit):
                    computer = make_machine(code, machine='bc64')
                    with self.only_fast():
                        self.assertEqual(run(computer, limit), (True, '', ''))
                    self.assertEqual(computer.cpu.di.get(), 9)
                    self.assertEqual(computer.instructions_executed, count)

    def test_a_memory_stop_is_counted(self):
        # A store of PC above 0xff is refused by the bus.
        code = [NOP, op(isa.OP_MOV_MEM_REG, DS), PC << 4]
        computer = make_machine(code, at=0x200)
        with self.only_fast():
            result, out, err = run(computer, 100)
        self.assertTrue(result)
        self.assertIn('MEM at', err)
        self.assertEqual(computer.instructions_executed, 2)

    def test_a_foreign_register_stop_is_counted(self):
        computer = make_machine([NOP, op(isa.OP_MOV_IMM, ES), 1], machine='bc64')
        with self.only_fast():
            result, out, err = run(computer, 100)
        self.assertTrue(result)
        self.assertIn('CPU stopped', err)
        self.assertEqual(computer.cpu.pc.get(), 1)
        self.assertEqual(computer.instructions_executed, 2)

    def test_an_assigned_instruction_takes_effect_and_its_exception_is_reported(self):
        computer = make_machine([op(isa.OP_MOV_IMM, A), 1, NOP, KIL])

        def broken():
            raise ZeroDivisionError('broken instruction')

        computer.cpu.instructions[isa.OP_NOP] = broken
        out = io.StringIO()
        with self.only_fast(), contextlib.redirect_stdout(out), self.assertRaises(ZeroDivisionError):
            computer.run(100)
        self.assertIn('exception at 0002', out.getvalue())
        self.assertIn(':::CPU stack:::', out.getvalue())
        self.assertEqual(computer.instructions_executed, 1)

    def test_an_instruction_assigned_during_a_run_takes_effect(self):
        computer = make_machine([NOP, op(isa.OP_CLC, isa.ALU_INC), KIL])
        cpu, ran = computer.cpu, []
        nop = cpu.instructions[isa.OP_NOP]

        def assign():
            cpu.instructions[isa.OP_CLC] = lambda: (ran.append(True), cpu.inc_pc(1))
            nop()

        cpu.instructions[isa.OP_NOP] = assign
        with self.only_fast():
            run(computer, 100)
        self.assertEqual(ran, [True])
        self.assertEqual(computer.instructions_executed, 3)


if __name__ == '__main__':
    unittest.main()
