"""E2E (#215 T6): the bc8186 frame instructions on the booted system (bc64+), against the bc8183 build on bc64.

The module builds once (host tools, temp folders only): the bc8186 `BDOS.SYS` disc (bc8186_build_lib) and three B
programs, the frame program (recursion, nested arguments, a frame over 127 bytes), the file I/O program (bdio calls
with printing) and the fatal program (a division by zero in nested calls). The frame and file programs are built for
both CPUs; every comparison is on the program's own output, the text between its command and the next prompt. The
boot banner (its `... bytes free` figure included) is compared apart and must be the same with either `BDOS.SYS`.
Needs the normal build outputs (buildos, buildtools, buildapps, makedisc).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import bc8186_build_lib as lib
import e2e_harness as h

MAX_INSTRUCTIONS = 200000000
BIG_LOCALS = 70       # 140 bytes of locals: every offset beyond 127 is a long form
FATAL = "fatal error FD at [0-9A-F]{4}"

FRAME_PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

word sum(word n, byte k)
{
    word r;
    byte b;
    b <- k;
    if(n = 0)
    {
        return b;
    }
    r <- sum(n - 1, k) + n;
    return r;
}

word add3(word x, word y, byte z)
{
    word t;
    t <- x + y;
    return t + z;
}

word bigrec(word n)
{
%s
    w0 <- n;
    w69 <- n + 1;
    if(n = 0)
    {
        return 7;
    }
    w35 <- bigrec(n - 1);
    return w35 + w69 + w0;
}

byte main()
{
    putdecwnl(sum(0, 9));
    putdecwnl(sum(1, 2));
    putdecwnl(sum(10, 2));
    putdecwnl(sum(40, 3));
    putdecwnl(add3(add3(1, 2, 3), add3(sum(3, 1), 5, 6), 7));
    putdecwnl(add3(sum(2, 1), add3(add3(1, 1, 1), sum(1, 1), 2), add3(0, 0, 4)));
    putdecwnl(bigrec(0));
    putdecwnl(bigrec(6));
    putsnl("frame done");
    return 0;
}
""" % "\n".join("    word w%d;" % i for i in range(BIG_LOCALS))

FILE_PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include bdioh.h
#include stdio.b

#define SRC 0xb000
#define DST 0xc000
#define LEN 300

byte main()
{
    word i;
    word total;
    word n;
    byte h;

    i <- 0;
    while(i < LEN)
    {
        poke8(SRC + i, (5 * i + 1) & 0xff);
        i <- i + 1;
    }
    mfill(DST, 0x0200, 0);
    putsnl("file start");
    bdio_fcreate("FIOTEST DAT", BDIO_FILE_ATTRIB_READ | BDIO_FILE_ATTRIB_WRITE);
    h <- bdio_fbinopenw("FIOTEST DAT", BDIO_FOPEN_MODE_BUFFERED);
    n <- bdio_fbinbufwrite(h, SRC, LEN);
    bdio_fclose(h);
    putdecwnl(n);
    h <- bdio_fbinopenr("FIOTEST DAT", BDIO_FOPEN_MODE_BUFFERED);
    n <- bdio_fbinbufread(h, DST, LEN);
    bdio_fclose(h);
    putdecwnl(n);
    total <- 0;
    i <- 0;
    while(i < LEN)
    {
        total <- total + peek8(DST + i);
        i <- i + 1;
    }
    putdecwnl(total);
    putsnl("file done");
    return 0;
}
"""

FATAL_PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

word divide(word a, word b)
{
    word q;
    q <- a / b;
    return q;
}

word nest(word depth, word b)
{
    if(depth > 0)
    {
        return nest(depth - 1, b) + 1;
    }
    return divide(100, b);
}

byte main()
{
    putsnl("fatal start");
    putdecwnl(nest(3, 5));
    putdecwnl(nest(3, 0));
    putsnl("not reached");
    return 0;
}
"""

PROMPT_SECTION = re.compile(r"A>([^\n]*)\n(.*?)(?=A>|\Z)", re.S)


def sum_(n, k):
    return k + n * (n + 1) // 2


def add3(x, y, z):
    return x + y + z


def bigrec(n):
    return 7 if n == 0 else bigrec(n - 1) + n + 1 + n


EXPECTED_FRAME = [sum_(0, 9), sum_(1, 2), sum_(10, 2), sum_(40, 3),
                  add3(add3(1, 2, 3), add3(sum_(3, 1), 5, 6), 7),
                  add3(sum_(2, 1), add3(add3(1, 1, 1), sum_(1, 1), 2), add3(0, 0, 4)),
                  bigrec(0), bigrec(6)]
EXPECTED_FILE_LENGTH = 300
EXPECTED_FILE_SUM = sum((5 * i + 1) & 0xff for i in range(300))


def numbers(body):
    return [int(token) for token in re.findall(r"^\s*(\d+)\s*$", body, re.M)]


def split_session(out):
    """(banner, [(command, body)]) of a printer capture: the text before the first prompt, then the
    program output between each command and the next prompt."""
    text = out.decode("latin-1").replace("\r", "")
    first = text.index("A>")
    return text[:first], [(m.group(1).strip(), m.group(2)) for m in PROMPT_SECTION.finditer(text)]


def run_emulator(machine, disc, commands):
    """Boots `machine` on a temp copy of `disc` with the keys `commands`; returns the printer bytes."""
    with tempfile.TemporaryDirectory() as tmp:
        keys = os.path.join(tmp, "session.txt")
        with open(keys, "wb") as handle:
            handle.write(("\n".join(commands) + "\nexit\n").encode("ascii"))
        output = os.path.join(tmp, "out.txt")
        copy = os.path.join(tmp, "disk_a.bdd")
        blank = os.path.join(tmp, "disk_b.bdd")
        shutil.copyfile(disc, copy)
        h.write_blank_disc(blank)
        cmd = [sys.executable, h.BC64_PY, h.ROM, "--machine", machine, "--input", keys, "--output", output,
               "--max-instructions", str(MAX_INSTRUCTIONS), "--disk-a", copy, "--disk-b", blank]
        result = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=900)
        data = h.read_bytes(output) if os.path.exists(output) else b""
        if result.returncode != 0:
            raise AssertionError("%s session exited with %d (3 = instruction limit). Output tail:\n%s\n%s" % (
                machine, result.returncode, data.decode("latin-1")[-1500:],
                result.stderr.decode("latin-1")[-1500:]))
    return data


class Bc8186FrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = os.path.join(cls.tmp.name, "build")
        experiment = lib.build_experiment(folder)
        lib.build_objects(folder, lib.CPU_8183)
        cls.programs = {}
        for cpu in lib.CPUS:
            for name, text in (("frameprg", FRAME_PROGRAM), ("fileprg", FILE_PROGRAM)):
                cls.programs[(cpu, name)] = lib.build_program(folder, cpu, name, text)
        cls.programs[(lib.CPU_8186, "fatalprg")] = lib.build_program(folder, lib.CPU_8186, "fatalprg", FATAL_PROGRAM)
        cls.discs = {"normal": h.OS_DISK, "bc8186": experiment.discs["os"]}
        cls.cache = {}

    def disc_with(self, base, cpu, names):
        """A disc image in the temp folder: `base` plus the programs `names` of one CPU's build."""
        path = os.path.join(self.tmp.name, "%s_%s_%s.bdd" % (os.path.basename(self.discs[base]), cpu, "_".join(names)))
        shutil.copyfile(self.discs[base], path)
        for name in names:
            with open(self.programs[(cpu, name)], "rb") as handle:
                h.disc_put(path, name.upper() + ".PRG", handle.read())
        return path

    def session(self, machine, base, cpu, commands):
        """(banner, {command: [bodies]}) of one session; the programs frameprg and fileprg of `cpu` are on
        the disc (and fatalprg for bc8186)."""
        key = (machine, base, cpu, tuple(commands))
        if key not in self.cache:
            names = ["frameprg", "fileprg"] + (["fatalprg"] if cpu == lib.CPU_8186 else [])
            out = run_emulator(machine, self.disc_with(base, cpu, names), commands)
            banner, sections = split_session(out)
            bodies = {}
            for command, body in sections:
                bodies.setdefault(command, []).append(body)
            self.cache[key] = (banner, bodies)
        return self.cache[key]

    def reference(self):
        """The bc8183 programs on the normal build on bc64."""
        return self.session("bc64", "normal", lib.CPU_8183, ["frameprg", "fileprg"])

    def test_recursion_nested_arguments_and_long_offsets(self):
        _, reference = self.reference()
        _, bodies = self.session("bc64+", "bc8186", lib.CPU_8186, ["frameprg", "fileprg"])
        body = bodies["frameprg"][0]
        self.assertEqual(EXPECTED_FRAME, numbers(body))
        self.assertIn("frame done", body)
        self.assertEqual(reference["frameprg"][0], body)

    def test_bdio_calls_in_all_three_pairings(self):
        _, reference = self.reference()
        expected = [EXPECTED_FILE_LENGTH, EXPECTED_FILE_LENGTH, EXPECTED_FILE_SUM]
        pairings = {
            "bc8186 program on bc8186 BDOS.SYS": ("bc8186", lib.CPU_8186),
            "bc8183 program on bc8186 BDOS.SYS": ("bc8186", lib.CPU_8183),
            "bc8186 program on normal BDOS.SYS": ("normal", lib.CPU_8186),
        }
        self.assertEqual(expected, numbers(reference["fileprg"][0]))
        for label, (base, cpu) in pairings.items():
            with self.subTest(label):
                _, bodies = self.session("bc64+", base, cpu, ["frameprg", "fileprg"])
                self.assertEqual(reference["fileprg"][0], bodies["fileprg"][0])
                self.assertEqual(expected, numbers(bodies["fileprg"][0]))
                self.assertIn("file done", bodies["fileprg"][0])
                self.assertEqual(reference["frameprg"][0], bodies["frameprg"][0])

    def test_boot_banner_is_the_same_with_either_bdos_sys(self):
        banner_reference, _ = self.reference()
        self.assertRegex(banner_reference, r"[0-9A-F]{4} bytes free")
        for base in ("normal", "bc8186"):
            with self.subTest(bdos=base):
                banner, _ = self.session("bc64+", base, lib.CPU_8186, ["frameprg", "fileprg"])
                self.assertEqual(banner_reference, banner)

    def test_fatal_in_nested_calls_returns_to_the_shell(self):
        _, reference = self.reference()
        commands = ["fatalprg", "frameprg", "fatalprg", "ls"]
        _, bodies = self.session("bc64+", "bc8186", lib.CPU_8186, commands)
        self.assertEqual(2, len(bodies["fatalprg"]))
        for body in bodies["fatalprg"]:
            self.assertRegex(body, r"^\s*fatal start\s+23\s+" + FATAL + r"\s*$")
            self.assertNotIn("not reached", body)
        # the program after the fatal runs as before it, and ls lists the disc
        self.assertEqual(reference["frameprg"][0], bodies["frameprg"][0])
        self.assertIn("listing files of drive A:", bodies["ls"][0])
        for name in ("FATALPRG", "FRAMEPRG", "FILEPRG"):
            self.assertIn(name, bodies["ls"][0].upper())


if __name__ == "__main__":
    unittest.main()
