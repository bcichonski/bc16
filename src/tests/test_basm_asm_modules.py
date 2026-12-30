"""Run the assembly loops of BASM and BASM2 on a headless bc8186."""
import os
import unittest

from tests.test_xsxi_abi import DRIVER_AT, HEAD, SRC, Run, assemble, closure, parse_module, read

TABLE = 0x40f8
TEXT = 0x70fe
STACK = 0x9000


def key(name):
    return bytes([len(name)]) + name + b"\0"


class BasmAsmModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fragments = []
        for stem in ("basma", "basm2a"):
            _, sections = parse_module(read(os.path.join(SRC, "bcc64", stem + ".basm")), stem)
            fragments.extend(sections)
        routines = ("basm_scan", "basm_strip", "basm2_look")
        driver = f".org 0x{DRIVER_AT:04x}\n"
        for name in routines:
            driver += f"{name}: cal :F_{name}\n{name}_done: kil\n"
        cls.image = assemble(driver + closure(["F_" + name for name in routines], fragments))

    def call(self, routine, args, buffers, expected):
        run = Run(self.image)
        for address, data in buffers.items():
            for i, byte in enumerate(data):
                run.byte(address + i, byte)
        for i, arg in enumerate(args):
            run.word(HEAD + 2 * i, arg)
        run.pair("xsxi", HEAD)
        run.pair("sssi", STACK)
        run.cpu.pc.set(run.labels[routine])
        run.cpu.inc_pc(0)
        for _ in range(2000):
            run.cpu.run_next_opcode()
            if run.cpu.kill:
                break
        else:
            self.fail(f"{routine} did not return")
        self.assertEqual(run.cpu.pc.get(), run.labels[routine + "_done"])
        self.assertEqual(run.pair("csci"), expected)
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.pair("sssi"), STACK)
        return run

    def test_scan_matches_whole_words_only(self):
        for word, position in ((b"mov", 0), (b"add", 1), (b"ret", 2), (b"mo", 0xff), (b"nop", 0xff)):
            with self.subTest(word=word):
                self.call("basm_scan", (TABLE, TEXT), {TABLE: b"mov add ret\0", TEXT: word + b"\0"}, position)

    def test_strip_cuts_at_last_nonblank_and_returns_scan_position(self):
        for kept, blanks, comment in ((b"ret", b"  ", b"; done"), (b"nop", b" \t", b""),
                                      (b".db 'a;b'", b"\t ", b"; text")):
            with self.subTest(kept=kept):
                line = kept + blanks + comment + b"\0"
                run = self.call("basm_strip", (TEXT,), {TEXT: line}, TEXT + len(kept + blanks))
                self.assertEqual(bytes(run.byte(TEXT + i) for i in range(len(kept) + 1)), kept + b"\0")

    def test_look_distinguishes_common_prefixes_and_returns_end_on_miss(self):
        # Each length-prefixed, NUL-terminated name has 17 bytes of fields (basm2.h).
        first = key(b"loop") + bytes(17)
        second = key(b"loop1") + bytes(17)
        third = key(b"loop2") + bytes(17)
        entries = first + second + third
        for name, offset in ((b"loop", 0), (b"loop1", len(first)), (b"loop2", len(first + second)),
                             (b"loop3", len(entries))):
            with self.subTest(name=name):
                self.call("basm2_look", (TEXT, TABLE), {TEXT: key(name), TABLE: entries + b"\0"}, TABLE + offset)


if __name__ == "__main__":
    unittest.main()
