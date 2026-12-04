"""E2E (#211, G16 v2): the callee moves the frame. One program, built flat and with `bc --obj` + blink,
runs from the shell and checks nested calls, recursion, printf with call arguments, early returns and
a frame of 127 bytes or more."""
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
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
BLINK = os.path.join(h.SRC, "blink.py")
FTOOL = os.path.join(h.SRC, "ftool.py")
BDOS_DIR = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
SCENARIO = "frame_run"
MAX_INSTRUCTIONS = 300000000
BIG_LOCALS = 70  # 70 words + the word parameter: a 142-byte frame (long forms)

BIG_DECLS = "".join("    word v{0};\n".format(i) for i in range(BIG_LOCALS))

PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

word get_stackhead()
{
    asm 0x19, hi(:sys_stackhead), 0x15, lo(:sys_stackhead);
    asm 0xa8, :peek16;
}

word twice(word v)
{
    word t;
    t <- v + v;
    return t;
}

word sum2(word a, word b)
{
    return a + b;
}

word mix3(word a, byte b, word c)
{
    return a * 100 + b * 10 + c;
}

word fact(word n)
{
    if(n < 2)
    {
        return 1;
    }
    return n * fact(n - 1);
}

word early(word n)
{
    word r;
    r <- 5;
    while(r < 100)
    {
        if(n = 0)
        {
            return r;
        }
        r <- r + 10;
        n <- n - 1;
    }
    return 0xEEEE;
}

word big(word n)
{
""" + BIG_DECLS + """    v0 <- n;
    v69 <- n + 1;
    v34 <- twice(v0);
    return sum2(v34, twice(v69)) + v0 + fact(3);
}

byte main()
{
    word x;
    word z;
    word before;
    word after;
    x <- 0x0011;
    z <- 0x0100;
    before <- get_stackhead();
    putwnl(sum2(x, twice(z)));
    putwnl(mix3(1, twice(2), sum2(3, twice(4))));
    putwnl(fact(7));
    printf("%w %w", twice(0x1234), sum2(x, sum2(1, 2)));
    putnl();
    putwnl(early(3));
    putwnl(early(20));
    putwnl(big(0x0100));
    after <- get_stackhead();
    putwnl(x);
    putwnl(z);
    putwnl(before);
    putwnl(after);
    putsnl("done");
    return 0;
}
"""

# sum2(x, twice(z)), mix3(1, 4, 11) = 151, fact(7) = 5040, printf, early(3), early(20),
# big(0x100) = 0x200 + 0x202 + 0x100 + 6, then x and z unchanged
EXPECTED = ["0211", "0097", "13B0", "2468 0014", "0023", "EEEE", "0508", "0011", "0100"]


class FrameTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build_flat(self, folder):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.b")) + glob.glob(os.path.join(BDOS_DIR, "*.h")):
            shutil.copy(lib, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(PROGRAM)
        self.run_tool(folder, BC, "--btap", "prog.b")
        self.run_tool(folder, ASMC, "--btap", "prog.basm")
        self.run_tool(folder, FTOOL, "btap2bin", "prog.btap", "prog.sectors")
        with open(os.path.join(folder, "prog.sectors"), "rb") as handle:
            return handle.read()

    def build_obj(self, folder):
        # the library headers and the objects of the fresh build (an #include X.b links X.o, C13)
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(PROGRAM)
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder)
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            return handle.read()

    def program_lines(self, out, command):
        section = re.search(rb"A>" + command + rb"[^\n]*\n(.*?)(?=A>)", out, re.S)
        self.assertIsNotNone(section, "no output of %s:\n%s" % (command, out.decode("latin-1")[-1500:]))
        lines = [l.strip().upper() for l in section.group(1).decode("latin-1").split("\n") if l.strip()]
        # the program output follows a progress-dots line printed by the loader
        count = len(EXPECTED) + 3
        self.assertGreaterEqual(len(lines), count, "output lines of %s: %r" % (command, lines))
        return lines[-count:]

    def test_frames_flat_and_object_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            flat_dir = os.path.join(tmp, "flat")
            obj_dir = os.path.join(tmp, "obj")
            os.mkdir(flat_dir)
            os.mkdir(obj_dir)
            flat = self.build_flat(flat_dir)
            obj = self.build_obj(obj_dir)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EFLAT.PRG", flat)
            h.disc_put(disk, "E2EOBJ.PRG", obj)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eflat\ne2eobj\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk},
                                max_instructions=MAX_INSTRUCTIONS)
        h.assert_markers(out, [b"A>e2eflat", b"done", b"A>e2eobj", b"done"])
        for command in (b"e2eflat", b"e2eobj"):
            lines = self.program_lines(out, command)
            self.assertEqual(lines[:len(EXPECTED)], EXPECTED, command)
            before, after, done = lines[len(EXPECTED):]
            self.assertRegex(before, r"^[0-9A-F]{4}$")
            self.assertEqual(before, after, "sys_stackhead changed across the calls (%s)" % command)
            self.assertEqual(done.lower(), "done")


if __name__ == "__main__":
    unittest.main()
