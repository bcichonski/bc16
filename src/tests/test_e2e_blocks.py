"""E2E (#212): inner { } blocks are scopes in the function's frame. One program, built flat and with
`bc --obj` + blink, runs from the shell and checks that sibling-block locals sharing a slot leave the
outer locals alone, shadowing of a local and of a parameter, a nested call and recursion inside blocks,
and an early return from a nested block."""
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
SCENARIO = "blocks_run"
MAX_INSTRUCTIONS = 300000000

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

word tri(word n)
{
    if(n = 0)
    {
        return 0;
    }
    if(n > 0)
    {
        word rest;
        rest <- tri(n - 1);
        return rest + n;
    }
    return 0xEEEE;
}

word pick(byte k)
{
    word outer;
    outer <- 0x1111;
    if(k = 1)
    {
        word a;
        a <- 0x2222;
        outer <- outer + a;
    }
    else
    {
        byte b;
        b <- 0x44;
        while(b > 0x40)
        {
            word c;
            c <- b;
            if(c = 0x42)
            {
                return outer + c;
            }
            b <- b - 1;
        }
    }
    return outer;
}

word shadow(word x)
{
    word y;
    word r;
    y <- 0x0100;
    if(x > 0)
    {
        word y;
        word x;
        x <- 0x0007;
        y <- 0x0030;
        r <- x + y;
    }
    return r + y + x;
}

word calls(word n)
{
    word keep;
    keep <- 0x00AB;
    if(n > 0)
    {
        word t;
        t <- sum2(n, twice(n));
        keep <- keep + t;
    }
    if(n > 0)
    {
        word u;
        u <- 0xFFFF;
    }
    word last;
    last <- 0x0F00;
    return keep + last;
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
    if(x > 0)
    {
        word t;
        t <- tri(10);
        putwnl(t);
    }
    if(z > 0)
    {
        byte s;
        s <- 1;
        putwnl(pick(s));
        putwnl(pick(s + 1));
    }
    putwnl(shadow(5));
    putwnl(calls(3));
    after <- get_stackhead();
    putwnl(x);
    putwnl(z);
    putwnl(before);
    putwnl(after);
    putsnl("done");
    return 0;
}
"""

# tri(10) = 55, pick(1) = 0x1111 + 0x2222, pick(2) returns early at c = 0x42 (0x1111 + 0x42),
# shadow(5) = 0x37 + 0x100 + 5 (inner x/y do not touch the outer ones), calls(3) = 0xAB + 3 + 6 + 0xF00,
# then main's x and z unchanged
EXPECTED = ["0037", "3333", "1153", "013C", "0FB4", "0011", "0100"]


class BlockScopeTests(unittest.TestCase):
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

    def test_block_scopes_flat_and_object_mode(self):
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
