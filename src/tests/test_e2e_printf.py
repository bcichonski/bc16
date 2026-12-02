"""E2E: every printf directive of the F_printf assembly routine (#123) in one booted session."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

BDOS_DIR = os.path.join(h.SRC, "bdos")
SCENARIO = "printf_run"
MAX_INSTRUCTIONS = 200000000

# Each case prints "<" + printf output + ">" and a newline (putc is not a printf directive).
PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

byte main()
{
    byte b;
    byte r;
    b <- 0xAB;
    putc('<'); printf("plain text"); putc('>'); putnl();
    putc('<'); printf("%x", 0x1234); putc('>'); putnl();
    putc('<'); printf("%w", 0x1234); putc('>'); putnl();
    putc('<'); printf("%s", "str"); putc('>'); putnl();
    putc('<'); printf("a%nb"); putc('>'); putnl();
    putc('<'); printf("100%%"); putc('>'); putnl();
    putc('<'); printf("a%qb"); putc('>'); putnl();
    putc('<'); printf("v=%w!", 0xBEEF); putc('>'); putnl();
    putc('<'); printf("%x %w %s %x %w", 0x12, 0x3456, "ok", 0x78, 0x9ABC); putc('>'); putnl();
    putc('<'); printf("%x/%w", b, b); putc('>'); putnl();
    putc('<'); printf("%x%x%x", 0x11); putc('>'); putnl();
    putc('<'); printf("%s|%w|", "one"); putc('>'); putnl();
    putc('<'); printf("end%"); putc('>'); putnl();
    putc('<'); printf("%w%", 0x0102); putc('>'); putnl();
    r <- printf("ret");
    putc('<'); putb(r); putc('>'); putnl();
}
"""

EXPECTED = [
    "<plain text>",
    "<34>",
    "<1234>",
    "<str>",
    "<a",  # %n: newline inside the case
    "b>",
    "<100%>",
    "<ab>",
    "<v=BEEF!>",
    "<12 3456 ok 78 9ABC>",
    "<AB/00AB>",
    "<11>",
    "<one||>",
    "<end>",
    "<0102>",
    "ret<00>",
]


class PrintfTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def test_printf_directives(self):
        with tempfile.TemporaryDirectory() as tmp:
            for lib in glob.glob(os.path.join(BDOS_DIR, "*.b")) + glob.glob(os.path.join(BDOS_DIR, "*.h")):
                shutil.copy(lib, tmp)
            with open(os.path.join(tmp, "prog.b"), "w", newline="\n") as handle:
                handle.write(PROGRAM)
            self.run_tool(tmp, os.path.join(h.SRC, "bc", "bc.py"), "--btap", "prog.b")
            self.run_tool(tmp, os.path.join(h.SRC, "bc81asmc", "bc81asmc.py"), "--btap", "prog.basm")
            self.run_tool(tmp, os.path.join(h.SRC, "ftool.py"), "btap2bin", "prog.btap", "prog.sectors")
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            with open(os.path.join(tmp, "prog.sectors"), "rb") as handle:
                h.disc_put(disk, "E2EPROG.PRG", handle.read())
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk},
                                max_instructions=MAX_INSTRUCTIONS)
        text = out.decode("latin-1").replace("\r", "")
        start = text.find("<plain text>")
        self.assertGreaterEqual(start, 0, "no program output:\n%s" % text[-1500:])
        lines = text[start:].split("\n")
        end = lines.index("ret<00>") + 1 if "ret<00>" in lines else len(lines)
        self.assertEqual([l.strip() for l in lines[:end]], EXPECTED)


if __name__ == "__main__":
    unittest.main()
