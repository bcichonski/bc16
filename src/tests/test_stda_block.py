"""Run std's block routines on a bc8186 with the ABI v2 argument frame (#302)."""
import unittest

from tests.test_xsxi_abi import DRIVER_AT, HEAD, Run, assemble, closure, head_cell, module_fragments


class StdBlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = (f".org 0x{DRIVER_AT:04x}\n"
                  "copy: cal :F_memcpy\n"
                  "copy_done: kil\n"
                  "fill: cal :F_mfill\n"
                  "fill_done: kil\n")
        routines = closure(("F_memcpy", "F_mfill"), module_fragments("stda"))
        cls.image = assemble(driver + routines + head_cell())

    def call(self, run, driver, length):
        run.pair("xsxi", HEAD)
        run.pair("sssi", 0x9000)  # keep the return address clear of wrapping blocks
        cpu = run.cpu
        cpu.pc.set(run.labels[driver])
        cpu.inc_pc(0)
        for count in range(1, length + 50):
            cpu.run_next_opcode()
            if cpu.kill:
                break
        else:
            self.fail(f"{driver} did not return")
        self.assertEqual(cpu.pc.get(), run.labels[driver + "_done"])
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.word(run.labels["sys_stackhead"]), HEAD)
        self.assertEqual(run.pair("sssi"), 0x9000)
        return count

    def block(self, run, target, length):
        """Include the byte on each side, even for an empty block."""
        return bytes(run.byte((target + i) & 0xffff) for i in range(-1, length + 1))

    def copy(self, source, target, length):
        run = Run(self.image)
        run.word(HEAD, source)
        run.word(HEAD + 2, target)
        run.word(HEAD + 4, length)
        for i in range(-1, length + 1):
            run.byte((target + i) & 0xffff, 0xab)
        for i in range(length):
            run.byte((source + i) & 0xffff, (i + 1) & 0xff)
        before = self.block(run, target, length)
        snapshot = self.block(run, source, length)[1:-1]
        count = self.call(run, "copy", length)
        self.assertEqual(self.block(run, target, length), before[:1] + snapshot + before[-1:])
        return count

    def test_memcpy_preserves_original_bytes_and_target_neighbors(self):
        for source, target, length in (
                (0x4000, 0x5000, 12), (0x4000, 0x4002, 12), (0x4002, 0x4000, 12),
                (0x4000, 0x4000, 12), (0x4000, 0x400c, 12), (0x400c, 0x4000, 12),
                (0x4000, 0x5000, 0), (0x4000, 0x5000, 1),
                (0xfffe, 0x0000, 4), (0x0000, 0xfffe, 4), (0xfffc, 0xfffe, 8)):
            with self.subTest(source=source, target=target, length=length):
                self.copy(source, target, length)

    def test_memcpy_one_instruction_per_extra_byte_in_both_directions(self):
        for target in (0x5000, 0x4001):
            with self.subTest(target=target):
                short = self.copy(0x4000, target, 2)
                self.assertEqual(self.copy(0x4000, target, 258) - short, 256)

    def test_mfill_changes_only_the_requested_bytes(self):
        for target, length, value in ((0x4000, 0, 5), (0x4000, 1, 0x80),
                                      (0x4000, 258, 0), (0xfffe, 6, 0xfa)):
            with self.subTest(target=target, length=length, value=value):
                run = Run(self.image)
                run.word(HEAD, target)
                run.word(HEAD + 2, length)
                run.byte(HEAD + 4, value)
                for i in range(-1, length + 1):
                    run.byte((target + i) & 0xffff, 0xab)
                self.call(run, "fill", length)
                self.assertEqual(self.block(run, target, length),
                                 b"\xab" + bytes([value]) * length + b"\xab")


if __name__ == "__main__":
    unittest.main()
