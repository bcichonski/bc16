"""The entry section of the runtime (#307): start-up check, program descriptor and refusal.

The entry of a linked and of a flat program, and the entry run at the address where a legacy shell loads a
program, on a bc64 (bc8183 CPU) with the real bcOS.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bcos_rom
from bc64.bc64_env import Environment
from bc64.bc64_machine import Bc64

SRC = bcos_rom.SRC
BC = os.path.join(SRC, "bc", "bc.py")
ASM_DIR = os.path.join(SRC, "bc81asmc")
RUNTIME = os.path.join(SRC, "bc", "runtime.basm")
BLINK = os.path.join(SRC, "blink.py")
PROGRAM_ADDR = 0x4000
LEGACY_ADDR = 0x6000                    # where a legacy shell loads every program
DRIVER_ADDR = 0x5000
SLOT = 0x007a                           # slot 0x37 of the bcOS system table
MARK = b"BP\x01\x28"
MESSAGE = "needs bDOS 1.5 (bc128)"
SOURCE = "#code 0x%04x\n#heap 0xf000\nbyte main()\n{\n    return 7;\n}\n"

# flat assembly in its own process: [start address, bytes, labels]
ASSEMBLE = ("import contextlib, io, json, sys, bc81asmc\n"
            "with contextlib.redirect_stdout(io.StringIO()):\n"
            "    context = bc81asmc.assemble_text(sys.stdin.read(), 'entry.basm', cpu=sys.argv[1])\n"
            "print(json.dumps([context.startaddr, bytes(context.bytes).hex(), context.label_addresses]))\n")


def tool(*command, cwd=ASM_DIR, text=None):
    result = subprocess.run([sys.executable] + list(command), cwd=cwd, input=text or "", capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result.stdout


def assemble(text, cpu="bc8186"):
    start, data, labels = json.loads(tool("-c", ASSEMBLE, cpu, text=text))
    return start, bytes.fromhex(data), labels


def entry_text():
    """The text of the first section of runtime.basm."""
    lines = bcos_rom.read_text(RUNTIME).splitlines(True)
    heads = [i for i, line in enumerate(lines) if line.startswith(".sect")]
    return "".join(lines[heads[0] + 1:heads[1]])


def assemble_entry(cpu, address=PROGRAM_ADDR):
    return assemble(".org 0x%04x\n.def os_metacall, 0x0008\n%s" % (address, entry_text()), cpu)[1]


class ProgramEntryTests(unittest.TestCase):
    """The first bytes of built programs."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.tmp = folder.name
        shutil.copy(RUNTIME, cls.tmp)
        tool(os.path.join(ASM_DIR, "bc81asmc.py"), "--obj", "runtime.basm", cwd=cls.tmp)

    def write(self, address):
        with open(os.path.join(self.tmp, "prog.b"), "w", newline="\n") as handle:
            handle.write(SOURCE % address)

    def linked(self, address):
        self.write(address)
        tool(BC, "--obj", "prog.b", cwd=self.tmp)
        tool(BLINK, "prog", "--lib", self.tmp, cwd=self.tmp)
        with open(os.path.join(self.tmp, "prog.prg"), "rb") as handle:
            return handle.read()

    def flat_text(self, address):
        self.write(address)
        tool(BC, "prog.b", cwd=self.tmp)
        return bcos_rom.read_text(os.path.join(self.tmp, "prog.basm"))

    def test_linked_program_starts_with_the_entry(self):
        image = self.linked(PROGRAM_ADDR)
        entry = assemble_entry("bc8186")
        self.assertEqual(entry, image[:len(entry)])
        self.assertEqual(MARK + b"\x40\x00", image[4:10])

    def test_system_image_names_its_own_address(self):
        image = self.linked(0x0280)
        self.assertEqual(MARK + b"\x02\x80", image[4:10])

    def test_flat_program_starts_with_the_same_entry(self):
        start, image, _ = assemble(self.flat_text(PROGRAM_ADDR))
        entry = assemble_entry("bc8186")
        self.assertEqual(PROGRAM_ADDR, start)
        self.assertEqual(entry, image[:len(entry)])

    def test_flat_output_at_another_address_has_no_entry(self):
        for address in (0x3000, LEGACY_ADDR):
            text = self.flat_text(address)
            self.assertNotIn("runtime_start", text)
            self.assertEqual(4, text.count("mov a, 0xff"))
            self.assertNotIn(MARK, assemble(text)[1])


class EntryRunTests(unittest.TestCase):
    """The entry on a bc64, called like bdos calls a program."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        bcos_rom.copy_sources(folder.name)
        build = bcos_rom.build(folder.name)
        if not build.ok:
            raise AssertionError(build.text)
        cls.rom = build.image
        cls.entry = assemble_entry("bc8183")
        # the program behind the entry marks that it ran: a = 0x5a
        cls.program = assemble(".org 0x4000\n mov a, 0x5a\n ret\n", "bc8183")[1]
        _, cls.driver, _ = assemble(".org 0x%04x\n.def prog, 0x%04x\n cal :prog\n kil\n" % (DRIVER_ADDR, LEGACY_ADDR),
                                    "bc8183")
        cls.driver_128 = assemble(".org 0x%04x\n.def prog, 0x%04x\n cal :prog\n kil\n" % (DRIVER_ADDR, PROGRAM_ADDR),
                                  "bc8183")[1]

    def run_entry(self, address, driver, slot):
        """Call entry + program at `address` with `slot` in the system table: (printed text, a)."""
        env = Environment(False)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()) as errors:
            computer = Bc64(env, debug=False, no_floppy=True, machine="bc64")
            for base, data in ((0, self.rom), (SLOT, slot.to_bytes(2, "big")), (DRIVER_ADDR, driver),
                               (address, self.entry + self.program)):
                for i, value in enumerate(data):
                    computer.mem.write_byte(base + i, value)
            cpu = computer.cpu
            cpu.pc.set(DRIVER_ADDR)
            stack = (cpu.regs[cpu.SS].get(), cpu.regs[cpu.SI].get())
            self.assertTrue(computer.run(100000), "the entry did not come back")
        self.assertEqual("", errors.getvalue())
        self.assertEqual(stack, (cpu.regs[cpu.SS].get(), cpu.regs[cpu.SI].get()))
        return printed.getvalue(), cpu.regs[cpu.A].get()

    def test_entry_assembles_for_the_bc8183_to_the_same_bytes(self):
        self.assertEqual(self.entry, assemble_entry("bc8186"))
        self.assertEqual(MARK + b"\x40\x00", self.entry[4:10])

    def test_legacy_system_gets_the_message_and_the_return(self):
        for slot in (0x0f80, 0x0000, 0xf7ff):
            with self.subTest(slot=hex(slot)):
                text, a = self.run_entry(LEGACY_ADDR, self.driver, slot)
                self.assertEqual(MESSAGE, text.strip("\r\n"))
                self.assertNotEqual(0x5a, a)

    def test_common_area_address_starts_the_program(self):
        for slot in (0xf800, 0xfe40):
            with self.subTest(slot=hex(slot)):
                self.assertEqual(("", 0x5a), self.run_entry(PROGRAM_ADDR, self.driver_128, slot))


if __name__ == "__main__":
    unittest.main()
