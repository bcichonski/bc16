"""E2E (#136 T3): B `/` and `%` with a divisor that is zero at run time end the program with fatal error 0xfd.

Three disc programs differ only in their last statement (nothing, `/ id(0)`, `% id(0)`); the divisor comes from
a call, so the compiler cannot fold it. Each prints a correct quotient and remainder for a non-zero divisor first.
The session checks those results, then the bcOS fatal line with the address right after the `cal :divc`
(resp. `cal :modc`) of the dividing statement (found in the linked image through the .map, not a magic number),
that the program stops there, that the shell prompt comes back and that a following command (ls) runs.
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
SCENARIO = "div_zero"
MAX_INSTRUCTIONS = 100000000
ORG = 0x6000
CODE = 0xfd
CAL = 0xa8

PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

word id(word v)
{
    return v;
}

byte main()
{
    word x;
    x <- 17;
    putdecwnl(x / id(5));
    putdecwnl(x % id(5));
@TAIL@    putsnl("not reached");
    return 0;
}
"""

TAILS = {
    "QOK": "",
    "QDIV": "    putdecwnl(x / id(0));\n",
    "QMOD": "    putdecwnl(x % id(0));\n",
}


def read_map(path):
    symbols = {}
    with open(path, encoding="latin-1") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) == 3 and parts[0].startswith("0x"):
                symbols[parts[2]] = int(parts[0], 16)
    return symbols


class DivZeroTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build(self, tmp, name, tail):
        folder = os.path.join(tmp, name)
        os.mkdir(folder)
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(PROGRAM.replace("@TAIL@", tail))
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder, "--map", "prog.map")
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            image = handle.read()
        return image, read_map(os.path.join(folder, "prog.map"))

    def last_site(self, image, symbols, routine):
        """Address after the second `cal :routine` from main on: main divides by id(5) first, by id(0) second."""
        target = symbols[routine]
        pattern = bytes([CAL, target >> 8, target & 0xff])
        start = symbols["F_main"] - ORG
        sites = [m.start() for m in re.finditer(re.escape(pattern), image[start:], re.S)]
        self.assertGreaterEqual(len(sites), 2, "need two cal :%s in main" % routine)
        return ORG + start + sites[1] + len(pattern)

    def test_zero_divisor_returns_to_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            sites = {}
            for name, tail in TAILS.items():
                image, symbols = self.build(tmp, name, tail)
                h.disc_put(disk, name + ".PRG", image)
                if name == "QDIV":
                    sites[name] = self.last_site(image, symbols, "divc")
                elif name == "QMOD":
                    sites[name] = self.last_site(image, symbols, "modc")
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"qok\nqdiv\nqmod\nls\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk}, max_instructions=MAX_INSTRUCTIONS)
        text = out.decode("latin-1")
        zero = text[text.index("A>qdiv"):text.index("A>qmod")]
        mod = text[text.index("A>qmod"):text.index("A>ls")]
        ok = text[text.index("A>qok"):text.index("A>qdiv")]
        h.assert_markers(out, [b"A>qok", b"A>qdiv", b"A>qmod", b"A>ls", b"listing files of drive A:"])
        # non-zero divisor: 17 / 5 = 3, 17 % 5 = 2, program runs to its end
        self.assertRegex(ok, r"A>qok\s+3\s+2\s+not reached")
        # zero divisor: the fatal line names the address after the division's call
        for part, name in ((zero, "QDIV"), (mod, "QMOD")):
            line = "fatal error %02X at %04X" % (CODE, sites[name])
            self.assertIn(line, part)
            self.assertNotIn("not reached", part)
            self.assertRegex(part, re.escape(line) + r"\s*$")
        # the quotient and remainder of the non-zero divisor were printed before the fatal
        self.assertRegex(zero, r"A>qdiv\s+3\s+2\s+fatal")
        self.assertRegex(mod, r"A>qmod\s+3\s+2\s+fatal")


if __name__ == "__main__":
    unittest.main()
