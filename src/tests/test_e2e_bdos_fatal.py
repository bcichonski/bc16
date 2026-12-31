"""E2E (#136 T1): under bdos the bcOS fatal metacall (0x14) ends the running program and the shell goes on.

One disc program (bc --obj + blink) calls the compiler runtime's `fatal` with a code from inside a nested B call,
through raw asm items. The session checks the bcOS fatal line with that code and the address of the call site
(taken from the program's .map and image), that the program stops there, that the shell prompt comes back and that
a second command (ls) runs. Then `bcos` must have put bcOS's own fatal back into slot 0x14 (bcos.map).
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

BC = os.path.join(h.SRC, "bc", "bc.py")
BLINK = os.path.join(h.SRC, "blink.py")
BDOS_DIR = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
BC81ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
BCOS_MAP = os.path.join(h.SRC, "bc81asmc", "bcOS", "bcos.map")
BDOS_MAP = os.path.join(BDOS_DIR, "bdos.map")
SCENARIO = "bdos_fatal_escape"
MAX_INSTRUCTIONS = 100000000
CODE = 0x5a
ORG = 0x4000
SLOT_FATAL = 0x0034  # os_metatab 0x000c + 2 * 0x14

PROGRAM = """#code 0x4000
#heap 0x8000

#include std.b
#include bdosh.b
#include stdio.b

byte boom(word depth)
{
    if(depth > 0)
    {
        return boom(depth - 1);
    }
    putsnl("boom");
    asm 0x11, 0x%02x, 0xa8, :fatal;
    putsnl("not reached");
    return 0;
}

byte main()
{
    putsnl("start");
    boom(2);
    putsnl("after");
    return 0;
}
""" % CODE

# fallback (no program runs): the program clears BDIO_VAR_FATAL_SP itself, so com_fatal must continue into bcOS's
# own fatal. The reference variant instead writes the saved bcOS fatal (BDIO_VAR_FATAL_ORIG) back into slot 0x14
# (BDIO_BCOS_FATALSLOT, in bank 0, which is in slot 0 while a program runs): the path without the bdos escape.
FALLBACK_PROGRAM = """#code 0x4000
#heap 0x8000

#include std.b
#include bdosh.b
#include stdio.b
#include bdioh.h

byte main()
{
    putsnl("start");
    %s
    asm 0x11, 0x%02x, 0xa8, :fatal;
    putsnl("not reached");
    return 0;
}
"""
FALLBACK_NO_PROGRAM = "poke16(BDIO_VAR_FATAL_SP, 0x0000);"
FALLBACK_ORIGINAL = "memcpy(BDIO_VAR_FATAL_ORIG, BDIO_BCOS_FATALSLOT, 2);"

# The kernel is in bank 7: the program maps it into slot 2 (port 4) to patch it. Its heap is above slot 2.
BANKS = """\
.global F_high
.extern stackvar8gt8
.sect F_high
F_high:         mov a, 0x00
                cal :stackvar8gt8
                mov a, ci
                mov di, 0x04
                out #di, a
                ret
"""
WINDOW = 0x8000  # slot 2

# a fatal raised inside bdos while it services the program's bdio call: the program overwrites the
# start of bdos's bdio_random with `mov a, CODE; cal :fatal` (bdos's own runtime fatal, from bdos.map)
# and then asks bdos for a random number (BDIO_RANDOM through slot 0x37).
SERVICE_PROGRAM = """#code 0x4000
#heap 0xe000

#include std.b
#include bdosh.b
#include stdio.b
#include random.b
#link banks

byte high(byte mapping)

byte main()
{
    putsnl("start");
    high(0x73);
    poke8(0x%04x, 0x11);
    poke8(0x%04x, 0x%02x);
    poke8(0x%04x, 0xa8);
    poke8(0x%04x, 0x%02x);
    poke8(0x%04x, 0x%02x);
    high(0x23);
    random(5);
    putsnl("not reached");
    return 0;
}
"""


def service_program(target, fatal):
    at = WINDOW + target
    return SERVICE_PROGRAM % (at, at + 1, CODE, at + 2, at + 3, fatal >> 8, at + 4, fatal & 0xff)


def read_map(path):
    """name -> address of every symbol line (`0xHHHH kind name`) of a bc81asmc / blink map."""
    symbols = {}
    with open(path, encoding="latin-1") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) == 3 and parts[0].startswith("0x"):
                symbols[parts[2]] = int(parts[0], 16)
    return symbols


class BdosFatalEscapeTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build_obj(self, folder, program=PROGRAM, asm=None):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        if asm:
            with open(os.path.join(folder, "banks.basm"), "w", newline="\n") as handle:
                handle.write(asm)
            self.run_tool(folder, BC81ASMC, "--obj", "banks.basm")
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(program)
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder, "--map", "prog.map")
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            image = handle.read()
        return image, read_map(os.path.join(folder, "prog.map"))

    def site_address(self, image, symbols):
        """The return address of the raw `cal :fatal` in boom: the instruction after it."""
        fatal = symbols["fatal"]
        pattern = bytes([0x11, CODE, 0xa8, fatal >> 8, fatal & 0xff])
        start = symbols["F_boom"] - ORG
        index = image.find(pattern, start)
        self.assertGreaterEqual(index, 0, "raw fatal call not found in boom")
        self.assertEqual(-1, image.find(pattern, index + 1), "raw fatal call found twice")
        return ORG + index + len(pattern)

    def test_fatal_in_program_returns_to_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, symbols = self.build_obj(tmp)
            site = self.site_address(image, symbols)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EFATAL.PRG", image)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2efatal\nls\nbcos\nd 0034 0002\nq\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk}, max_instructions=MAX_INSTRUCTIONS)
        text = out.decode("latin-1")
        line = "fatal error %02X at %04X" % (CODE, site)
        h.assert_markers(out, [b"A>e2efatal", b"start", b"boom", line.encode(), b"A>ls", b"listing files of drive A:", b"A>bcos",
                               b"> d 0034 0002", b"> q"])
        program = text[text.index("A>e2efatal"):text.index("A>ls")]
        self.assertNotIn("not reached", program)
        self.assertNotIn("after", program)
        # the line ends, then the shell prompt follows
        self.assertRegex(program, re.escape(line) + r"\s*$")
        # bcos put bcOS's own fatal back into slot 0x14
        fatal = read_map(BCOS_MAP)["fatal"]
        self.assertIn("%04X %02X %02X" % (SLOT_FATAL, fatal >> 8, fatal & 0xff), text.upper())

    def run_fallback(self, setup):
        """Run the fallback program variant once; return its output from the command on."""
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = self.build_obj(tmp, FALLBACK_PROGRAM % (setup, CODE))
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EFALL.PRG", image)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2efall\nls\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk}, max_instructions=MAX_INSTRUCTIONS)
        text = out.decode("latin-1")
        self.assertIn("A>e2efall", text)
        return text[text.index("A>e2efall"):]

    def test_fatal_without_program_reaches_bcos_fatal(self):
        original = self.run_fallback(FALLBACK_ORIGINAL)
        fallback = self.run_fallback(FALLBACK_NO_PROGRAM)
        for text in (original, fallback):
            # bcOS's fatal: the line, then KIL ends the session (the shell never reads ls)
            self.assertRegex(text, r"start\s*fatal error %02X at [0-9A-F]{4}$" % CODE)
            self.assertNotIn("not reached", text)
            self.assertNotIn("A>ls", text)
        self.assertEqual(original, fallback)

    def test_fatal_in_bdio_service_returns_to_shell(self):
        symbols = read_map(BDOS_MAP)
        target = symbols["F_bdio_random"]
        self.assertLess(target, 0x4000)  # bank 7 is one 16 KB slot
        site = target + 5
        with tempfile.TemporaryDirectory() as tmp:
            image, _ = self.build_obj(tmp, service_program(target, symbols["fatal"]), BANKS)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2ESERV.PRG", image)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eserv\nls\ne2eserv\nls\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk}, max_instructions=MAX_INSTRUCTIONS)
        text = out.decode("latin-1")
        line = "fatal error %02X at %04X" % (CODE, site)
        h.assert_markers(out, [b"A>e2eserv", b"start", line.encode(), b"A>ls", b"listing files of drive A:",
                               b"A>e2eserv", b"start", line.encode(), b"A>ls", b"listing files of drive A:"])
        self.assertNotIn("not reached", text)
        # both runs end at the fatal line, then the shell prompt follows; the second ls lists as the first
        runs = text.split("A>e2eserv")[1:]
        self.assertEqual(2, len(runs))
        first, second = (run[:run.index("A>ls")] for run in runs)
        for program in (first, second):
            self.assertRegex(program, r"^\s*start\s*" + re.escape(line) + r"\s*$")
        listings = [run[run.index("A>ls"):] for run in runs]
        self.assertEqual(listings[0], listings[1][:len(listings[0])])


if __name__ == "__main__":
    unittest.main()
