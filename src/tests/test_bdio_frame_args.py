"""The arguments of a bdio call on both sides of the program boundary (#356): frame loads and stores (`#[xsxi+n]`).

Runs the real routines of bdosha.basm, bdioa.basm and bc128/bdiosect.basm on a bc8186 CPU, headless, with the
harness of test_xsxi_abi. The bdio_call stub is entered with the program's xsxi, so its stores must use the bdos
head; F_bdio_call and F_bdio_run read their arguments through their own head.
Run from src/: python3 -m unittest tests.test_bdio_frame_args
"""
import os
import unittest

from tests.test_xsxi_abi import (BDOS, DRIVER_AT, HEAD, Run, assemble, closure, head_cell, module_fragments, read,
                                 runtime_deps_of, runtime_fragments, parse_module)

STACK = 0x9000           # the CPU stack pointer of every run, clear of the code and both heads
STACK_ROOM = 0x100
CALL_FRAME = 3           # bytes of one `cal` on the CPU stack
FOREIGN = 0x5A00         # the head of another program
OTHER_HEAD = 0x3456
FATAL_SP = 0x0DCC        # BDIO_VAR_FATAL_SP of bdioh.h
FATAL_STACKHEAD = 0x0DCE
FDD_PORT = 0x08


class RecordingBus:
    """An I/O bus that keeps every (port, byte) written to it."""

    def __init__(self):
        self.written = []

    def write_byte(self, port, value):
        self.written.append((port, value))

    def read_byte(self, port):
        raise AssertionError("unexpected read of port 0x%02x" % port)


def build(driver, fragments, header, prefix=""):
    """The image of `driver`, the module `fragments` and the runtime routines they and `poke16` need."""
    names = runtime_deps_of(fragments) + ["peek16", "poke16"]
    source = driver + "".join(f.text for f in fragments) + closure(names, runtime_fragments) + head_cell()
    return assemble("#include " + header + "\n" + prefix + source, headers=(header,))


def sections(name, *wanted):
    return [f for f in module_fragments(name) if f.name in wanted]


class FrameArgsTestCase(unittest.TestCase):
    def new_run(self, image, xsxi=HEAD):
        run = Run(image)
        run.pair("sssi", STACK)
        run.pair("xsxi", xsxi)
        return run

    def assert_balanced(self, run, head=HEAD):
        self.assertEqual(run.pair("sssi"), STACK)
        self.assertEqual(run.pair("xsxi"), head)
        self.assertEqual(run.word(run.labels["sys_stackhead"]), head)


class BdioCallStubTests(FrameArgsTestCase):
    """bdio_call (bdioa) as bcOS enters it: arguments in a, csci and dsdi, xsxi of the caller."""

    @classmethod
    def setUpClass(cls):
        fragments = sections("bdioa", "F_bdio_install")
        org = ".org 0x{0:04x}\n".format(DRIVER_AT)
        call = "run_call: cal :bdio_call\n          kil\n"
        cls.stopped = build(org + call + "F_bdio_dispatch: kil\n", fragments, "bdioh.h")
        # a dispatch whose result depends on every argument: csci + dsdi, with a added to the low byte
        cls.returning = build(org + call
                              + "F_bdio_dispatch: mov csci, #[xsxi+0x01]\n"
                                "                 mov dsdi, #[xsxi+0x03]\n"
                                "                 add csci, dsdi\n"
                                "                 mov ds, 0x00\n"
                                "                 mov di, #[xsxi+0x00]\n"
                                "                 add csci, dsdi\n"
                                "                 ret\n", fragments, "bdioh.h")

    def arguments(self, run, xsxi):
        run.pair("xsxi", xsxi)
        run.cpu.a.set(0x17)
        run.pair("csci", 0x1234)
        run.pair("dsdi", 0xABCD)

    def memory(self, run):
        """All memory but the CPU stack."""
        return {at: run.byte(at) for at in range(0x10000) if not STACK - STACK_ROOM <= at <= STACK}

    def test_only_the_five_argument_bytes_at_the_bdos_head_are_written(self):
        for foreign in (FOREIGN, 0x0000, 0xFFFE, HEAD + 2):
            with self.subTest(foreign=foreign):
                run = self.new_run(self.stopped)
                for base in (HEAD, FOREIGN):
                    for i in range(-8, 16):
                        run.byte(base + i, 0xEE)
                before = self.memory(run)
                self.arguments(run, foreign)
                run.run("run_call")
                after = self.memory(run)
                self.assertEqual({at: value for at, value in after.items() if value != before[at]},
                                 {HEAD: 0x17, HEAD + 1: 0x12, HEAD + 2: 0x34, HEAD + 3: 0xAB, HEAD + 4: 0xCD})

    def test_dispatch_is_entered_with_the_bdos_head_and_a_balanced_stack(self):
        run = self.new_run(self.stopped)
        self.arguments(run, FOREIGN)
        run.run("run_call")
        self.assertEqual(run.cpu.pc.get(), run.labels["F_bdio_dispatch"])
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.word(run.labels["sys_stackhead"]), HEAD)
        self.assertEqual(run.pair("sssi"), STACK - 2 * CALL_FRAME)

    def test_two_calls_in_a_row_give_the_same_result(self):
        run = self.new_run(self.returning)
        for foreign in (FOREIGN, FOREIGN + 0x40):
            with self.subTest(foreign=foreign):
                self.arguments(run, foreign)
                run.cpu.kill = False
                run.run("run_call")
                self.assertEqual(run.pair("csci"), (0x1234 + 0xABCD + 0x17) & 0xFFFF)
                self.assert_balanced(run)


class BdioCallWrapperTests(FrameArgsTestCase):
    """F_bdio_call (bdosha): the program side."""

    @classmethod
    def setUpClass(cls):
        fragments = module_fragments("bdosha")
        call = "run_call: cal :F_bdio_call\n          kil\n"
        cls.stopped = build(".org 0x0008\nfake_meta: kil\n" + call, fragments, "bdosh.h")
        cls.returning = build(".org 0x0008\n"
                              "fake_meta: mov csci, 0x{0:04x}\n"
                              "           mov xsxi, csci\n"
                              "           mov csci, 0x4243\n"
                              "           mov dsdi, 0x9999\n"
                              "           mov a, 0x77\n"
                              "           ret\n".format(FOREIGN) + call, fragments, "bdosh.h")

    def start(self, image):
        run = self.new_run(image)
        self.assertEqual(run.labels["fake_meta"], 0x0008)
        for i, byte in enumerate((0x15, 0x12, 0x34, 0xAB, 0xCD)):
            run.byte(HEAD + i, byte)
        run.run("run_call")
        return run

    def test_the_call_number_and_the_arguments_reach_the_metacall(self):
        run = self.start(self.stopped)
        self.assertEqual(run.cpu.pc.get(), 0x0008)
        self.assertEqual(run.cpu.f.get(), 0x37)
        self.assertEqual(run.cpu.a.get(), 0x15)
        self.assertEqual(run.pair("csci"), 0x1234)
        self.assertEqual(run.pair("dsdi"), 0xABCD)
        self.assertEqual(run.pair("sssi"), STACK - 2 * CALL_FRAME)

    def test_the_result_is_returned_with_the_own_head_and_a_balanced_stack(self):
        run = self.start(self.returning)
        self.assertEqual(run.pair("csci"), 0x4243)
        self.assert_balanced(run)
        self.assertEqual([run.byte(HEAD + i) for i in range(5)], [0x15, 0x12, 0x34, 0xAB, 0xCD])


class BdioFddoutTests(FrameArgsTestCase):
    @classmethod
    def setUpClass(cls):
        driver = ".org 0x{0:04x}\nrun_out: cal :F_bdio_fddout\n         kil\n".format(DRIVER_AT)
        cls.image = build(driver, sections("bdioa", "F_bdio_fddout"), "bdioh.h")

    def test_the_byte_goes_to_the_fdd_port_and_is_returned(self):
        for byte in (0x00, 0x5C, 0xF2):
            with self.subTest(byte=byte):
                run = self.new_run(self.image)
                run.cpu.iobus = bus = RecordingBus()
                run.word(HEAD, byte << 8 | 0x99)
                run.pair("csci", 0x7777)
                run.run("run_out")
                self.assertEqual(bus.written, [(FDD_PORT, byte)])
                self.assertEqual(run.pair("csci"), byte)
                self.assert_balanced(run)


# what the program (or the common code) sees: csci and the recorded stack pointer; then it moves the head cell and xsxi
VISIT = ("           mov dsdi, :got_csci\n"
         "           cal :poke16\n"
         "           mov dsdi, 0x{0:04x}\n"
         "           cal :peek16\n"
         "           mov dsdi, :got_sp\n"
         "           cal :poke16\n"
         "           mov csci, 0x{1:04x}\n"
         "           mov dsdi, :sys_stackhead\n"
         "           cal :poke16\n"
         "           mov csci, 0x{2:04x}\n"
         "           mov xsxi, csci\n"
         "           ret\n"
         "got_csci: .db 0x00, 0x00\n"
         "got_sp: .db 0x00, 0x00\n"
         "run_run: cal :F_bdio_run\n"
         "         kil\n").format(FATAL_SP, OTHER_HEAD, FOREIGN)


class BdioRunTests(FrameArgsTestCase):
    def assert_ended(self, run):
        """The end of both variants: result 0 and no program recorded as running."""
        self.assertEqual(run.pair("csci"), 0x0000)
        self.assertEqual(run.word(FATAL_SP), 0x0000)
        self.assertEqual(run.word(FATAL_STACKHEAD), HEAD)

    def test_the_legacy_variant_starts_the_program_and_leaves_the_head_cell_alone(self):
        image = build(".org 0x{0:04x}\nfake_prog:\n".format(DRIVER_AT) + VISIT,
                      sections("bdioa", "F_bdio_run"), "bdioh.h")
        run = self.new_run(image)
        run.word(HEAD, run.labels["fake_prog"])
        run.run("run_run")
        self.assertEqual(run.word(run.labels["got_csci"]), run.labels["fake_prog"])
        self.assertEqual(run.word(run.labels["got_sp"]), STACK - CALL_FRAME)
        self.assert_ended(run)
        # xsxi follows the cell as the program left it; the cell is not written back
        self.assert_balanced(run, head=OTHER_HEAD)

    def test_the_bdiosect_variant_passes_the_address_on_and_restores_the_head(self):
        _exports, fragments = parse_module(read(os.path.join(BDOS, "bc128", "bdiosect.basm")), "bdiosect")
        # the stand-in for com_run lies at COM_RUN, the address the section calls
        image = build(".org 0x{0:04x}\nfake_run:\n".format(DRIVER_AT) + VISIT,
                      [f for f in fragments if f.name == "F_bdio_run"], "bdioh.h",
                      prefix="#define COM_RUN 0x{0:04x}\n".format(DRIVER_AT))
        run = self.new_run(image)
        self.assertEqual(run.labels["fake_run"], DRIVER_AT)
        run.word(HEAD, 0x6123)
        run.run("run_run")
        self.assertEqual(run.word(run.labels["got_csci"]), 0x6123)
        self.assert_ended(run)
        self.assert_balanced(run)


if __name__ == "__main__":
    unittest.main()
