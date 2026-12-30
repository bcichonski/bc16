"""Run the library argument accesses on a bc8186 with the real runtime wrappers."""
import unittest

from tests.test_xsxi_abi import (
    HEAD, Run, assemble, closure, head_cell, module_fragments, runtime_deps_of, runtime_fragments,
)

SOURCE = 0x4567
TARGET = 0x6789
FORMAT = 0x5678


class Console:
    """Keep direct output and wrapper calls in the same trace, in execution order."""

    def __init__(self):
        self.events = []

    def write_byte(self, port, value):
        self.events.append(("out", port, value))

    def metacall(self, run):
        """Record bcOS inputs and supply the results for the sample string 'abc d'."""
        cpu = run.cpu
        number = cpu.f.get()
        a, c, d = cpu.a.get(), run.pair("csci"), run.pair("dsdi")
        if number == 0x00:
            self.events.append(("newline",))
            cpu.a.set(13)
        elif number == 0x02:
            self.events.append(("printstr", d))
            cpu.ci.set(1)
            run.pair("dsdi", d + 5)
            cpu.a.set(0)
        elif number == 0x03:
            self.events.append(("hex4", a))
            cpu.cs.set(1)
        elif number == 0x04:
            self.events.append(("hex8", a))
            cpu.a.set(a & 15)
        elif number == 0x05:
            self.events.append(("hex16", c))
            cpu.a.set(c & 15)
        elif number == 0x0d:
            self.events.append(("readstr", d, c))
            cpu.cs.set(7)
        elif number == 0x11:
            self.events.append(("upchar", a))
            cpu.ci.set(a)
            cpu.a.set(ord("Q"))
        elif number == 0x12:
            self.events.append(("nextword", d))
            run.pair("dsdi", d + 4)
            cpu.a.set(ord("d"))
        elif number in (0x17, 0x33):
            if number == 0x17:
                self.events.append(("str_cpy", d, c))
                length = 5
            else:
                self.events.append(("strncpy", d, c, a))
                length = min(a, 5)
            run.pair("csci", c + length)
            run.pair("dsdi", d + length)
        elif number == 0x18:
            self.events.append(("str_len8", d, cpu.cs.get()))
            cpu.ci.set(5)
        else:
            raise AssertionError(f"unexpected metacall {number:#04x}")


class LibraryFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fragments = [f for name in ("stda", "stdioa", "stringsa", "stdmema")
                     for f in module_fragments(name)]
        drivers = "".join(f"run_{f.name}: cal :{f.name}\ndone_{f.name}: kil\n" for f in fragments)
        source = ("#include stdio.h\n.org 0x0008\nfake_meta: ret\n" + drivers
                  + "".join(f.text for f in fragments)
                  + closure(runtime_deps_of(fragments), runtime_fragments)
                  + head_cell() + "sys_heaphead: .db 0x67, 0x89\n")
        cls.image = assemble(source, headers=("stdio.h",))

    def start(self):
        self.run_cpu = Run(self.image)
        self.run_cpu.cpu.iobus = Console()
        self.put_string(SOURCE, b"abc d")

    def put_string(self, address, data):
        for i, value in enumerate(data + b"\0"):
            self.run_cpu.byte(address + i, value)

    def call(self, name, args, result, events=()):
        run = self.run_cpu
        cpu = run.cpu
        run.pair("csci", 0xface)
        run.pair("dsdi", 0xbeef)
        run.pair("xsxi", HEAD)
        run.pair("sssi", 0x9123)
        for i, value in enumerate(args):
            run.byte(HEAD + i, value)
        cpu.pc.set(run.labels["run_F_" + name])
        cpu.inc_pc(0)
        for _ in range(50000):
            if cpu.pc.get() == 0x0008:
                cpu.iobus.metacall(run)
            cpu.run_next_opcode()
            if cpu.kill:
                break
        else:
            self.fail(f"{name} did not return")
        self.assertEqual(cpu.pc.get(), run.labels["done_F_" + name])
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.word(run.labels["sys_stackhead"]), HEAD)
        self.assertEqual(run.pair("sssi"), 0x9123)
        self.assertEqual(cpu.iobus.events, list(events))
        self.assertEqual(run.pair("csci"), result)

    def test_stdio(self):
        for name, args, result, events in (
                ("putdigit", b"\x0b", 0x010b, [("hex4", 11)]),
                ("putb", b"\xab", 0x00ab, [("hex8", 0xab)]),
                ("putc", b"Z", 0x015a, [("out", 1, 90)]),
                ("putw", b"\x12\x34", 0x1234, [("hex16", 0x1234)]),
                ("putwnl", b"\x12\x34", 0x1234, [("hex16", 0x1234), ("newline",)]),
                ("puts", b"\x45\x67", 0x4501, [("printstr", SOURCE)]),
                ("putsnl", b"\x45\x67", 0x4501, [("printstr", SOURCE), ("newline",)]),
                ("readsn", b"\x45\x67\x19", 0x0719, [("readstr", SOURCE, 0x0019)])):
            with self.subTest(name=name):
                self.start()
                self.call(name, args, result, events)

    def test_string_wrappers(self):
        for name, args, result, event in (
                ("strnlen8", b"\x45\x67\x17", 5, ("str_len8", SOURCE, 0x17)),
                ("strcpy", b"\x45\x67\x67\x89", TARGET + 5, ("str_cpy", SOURCE, TARGET)),
                ("strncpy", b"\x45\x67\x67\x89\x03", TARGET + 3, ("strncpy", SOURCE, TARGET, 3)),
                ("upchar", b"q", 0x0051, ("upchar", ord("q"))),
                ("strnextword", b"\x45\x67", SOURCE + 4, ("nextword", SOURCE))):
            with self.subTest(name=name):
                self.start()
                self.call(name, args, result, [event])

    def test_peeks(self):
        for name, result in (("peek8", 0x61), ("strpeek8", 0x61), ("peek16", 0x6162)):
            with self.subTest(name=name):
                self.start()
                self.call(name, b"\x45\x67", result)

    def test_pokes(self):
        for name, value, result, stored in (
                ("poke8", b"\xab", SOURCE, 0xab62),
                ("strpoke8", b"\xab", SOURCE, 0xab62),
                ("poke16", b"\xab\xcd", 0xabcd, 0xabcd)):
            with self.subTest(name=name):
                self.start()
                self.call(name, b"\x45\x67" + value, result)
                self.assertEqual(self.run_cpu.word(SOURCE), stored)

    def test_mseeknode_passes_size_and_returns_terminal_node(self):
        self.start()
        self.run_cpu.word(TARGET + 2, 0)
        self.call("mseeknode", b"\x12\x34", TARGET)
        self.assertEqual(self.run_cpu.word(self.run_cpu.labels["sys_seektmp"]), 0x1234)

    def printf(self, fmt, words, events, consumed, trailing_percent=False):
        self.start()
        self.put_string(FORMAT, fmt)
        args = (len(words) + 1, FORMAT, *words)
        self.call("printf", b"".join(w.to_bytes(2, "big") for w in args), 0, events)
        self.assertEqual(self.run_cpu.byte(HEAD), 4 + 2 * consumed)
        self.assertEqual(self.run_cpu.byte(HEAD + 1), len(words) - consumed)
        self.assertEqual(self.run_cpu.word(HEAD + 2), FORMAT + len(fmt) - trailing_percent)

    def test_printf_directives_and_unknown_directive(self):
        self.printf(b"A%% %x%n%?%w%s!", [0x12ab, 0x3456, SOURCE, 0x789a],
                    [("out", 1, 65), ("out", 1, 37), ("out", 1, 32), ("hex8", 0xab),
                     ("newline",), ("hex16", 0x3456), ("printstr", SOURCE), ("out", 1, 33)], 3)

    def test_printf_missing_arguments_and_trailing_percent(self):
        self.printf(b"%w%x%w%sZ%", [0x2345], [("hex16", 0x2345), ("out", 1, 90)], 1, trailing_percent=True)

    def test_printf_offsets_7e_and_80(self):
        words = [0x7a10 + i for i in range(63)]
        self.printf(b"%w" * 63, words, [("hex16", w) for w in words], 63)


if __name__ == "__main__":
    unittest.main()
