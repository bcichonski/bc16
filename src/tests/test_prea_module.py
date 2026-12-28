"""Run PRE's assembly routines on a bc8186 with a host-built define table."""
import os
import random
import unittest

from tests.test_xsxi_abi import DRIVER_AT, HEAD, SRC, Run, assemble, closure, parse_module, read

TABLE = 0x40e9  # unaligned, with the head array crossing a page boundary
NAME = 0x70fe
OTHER = 0x72ff
STACK = 0x9000


def define_table(names):
    """Return the packed table and an independent name-to-address index."""
    data = bytearray(128)
    entries = {}
    for name in names:
        offset = 2 * (sum(name) % 64)
        value = str(len(entries)).encode()
        entries[name] = TABLE + len(data)
        data.extend(data[offset:offset + 2])
        data.extend((len(name), len(value)))
        data.extend(name + value)
        data[offset:offset + 2] = entries[name].to_bytes(2, "big")
    return data, entries


class PreaModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = read(os.path.join(SRC, "bcc64", "prea.basm"))
        _, fragments = parse_module(source, "prea")
        driver = f".org 0x{DRIVER_AT:04x}\n"
        routines = ("pre_bucket", "pre_find", "pre_same")
        for name in routines:
            driver += f"{name}: cal :F_{name}\n{name}_done: kil\n"
        cls.image = assemble(driver + closure(["F_" + n for n in routines], fragments))

    def call(self, routine, args, expected, buffers):
        run = Run(self.image)
        for address, data in buffers.items():
            for i, byte in enumerate(data):
                run.byte(address + i, byte)
        for i, arg in enumerate(args):
            run.word(HEAD + 2 * i, arg)
        run.pair("xsxi", HEAD)
        run.pair("sssi", STACK)
        cpu = run.cpu
        cpu.pc.set(run.labels[routine])
        cpu.inc_pc(0)
        for count in range(1, 20000):
            cpu.run_next_opcode()
            if cpu.kill:
                break
        else:
            self.fail(f"{routine} did not return")
        self.assertEqual(cpu.pc.get(), run.labels[routine + "_done"])
        self.assertEqual(run.pair("xsxi"), HEAD)
        self.assertEqual(run.pair("sssi"), STACK)
        self.assertEqual(run.pair("csci"), expected)
        for address, data in buffers.items():
            self.assertEqual(bytes(run.byte(address + i) for i in range(len(data))), data)
        return count

    def bucket(self, name):
        return self.call("pre_bucket", (TABLE, NAME, len(name)), TABLE + 2 * (sum(name) % 64),
                         {TABLE: bytes(range(128)), NAME: name})

    def find(self, names, query):
        table, entries = define_table(names)
        return self.call("pre_find", (TABLE, NAME, len(query)), entries.get(query, 0),
                         {TABLE: table, NAME: query})

    def test_bucket_sums_every_character_across_byte_overflow(self):
        for name in (b"A", b"AZBC", b"ABZC", b"ABYC", b"z" * 80, b"w" * 255):
            with self.subTest(name=name):
                self.bucket(name)

    def test_find_empty_and_colliding_chains(self):
        self.find([], b"ABC")
        # All but XYZ hash to the same head. AzE adds 256, and p and 0 differ by 64.
        names = [b"ABC", b"BCA", b"CAB", b"ABCAzE"]
        for query in names + [b"XYZ", b"ACB", b"ABCAzEAzE"]:
            with self.subTest(query=query):
                self.find(names, query)
        self.find([b"ABCAzE"], b"ABC")
        self.find([b"ABC0"], b"ABCp")
        self.find([b"A" * 255], b"A" * 255)

    def test_find_generated_tables(self):
        rng = random.Random(249)
        for size in range(1, 81):
            names = [f"ID{i}_{rng.randrange(10000)}".encode() for i in range(size)]
            with self.subTest(size=size):
                self.find(names, rng.choice(names))
                self.find(names, b"ID_missing")

    def test_same_checks_both_ends_and_accepts_zero_length(self):
        for left, right, length in ((b"abc", b"abc", 3), (b"abc", b"xbc", 3), (b"abc", b"abx", 3),
                                    (b"a", b"x", 0), (b"abc", b"abx", 2), (b"x" * 255, b"x" * 255, 255)):
            with self.subTest(left=left, right=right, length=length):
                self.call("pre_same", (NAME, OTHER, length), int(left[:length] == right[:length]),
                          {NAME: left, OTHER: right})

    def test_bucket_cost_per_extra_character(self):
        self.assertLessEqual(self.bucket(b"A" * 80) - self.bucket(b"A"), 8 * 79)

    def test_find_cost_per_entry_skipped_by_length(self):
        names = [b"A" + b"AzE" * i for i in range(1, 25)]
        self.assertLessEqual(self.find(names, b"A") - self.find([], b"A"), 20 * len(names))


if __name__ == "__main__":
    unittest.main()
