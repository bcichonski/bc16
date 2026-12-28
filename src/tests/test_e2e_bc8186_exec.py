"""E2E (#301): bc8186 frames and bdos boundaries on the normal build, in one boot."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

SRC = Path(h.SRC)
BDOS = SRC / "bdos"
HEADER = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b
"""

# The argument and first word are beyond the short offset range. The last
# word is near the head and must be read through xsxi after the recursive call.
FRAME = HEADER + """
word bigrec(word n)
{
    word first;
%s
    word last;
    first <- n + 0x100;
    last <- n + 1;
    if(n = 0)
    {
        return first;
    }
    return bigrec(n - 1) + last + first;
}

word mix(word x, byte y, word z)
{
    return x * 100 + y * 10 + z;
}

byte main()
{
    putdecwnl(bigrec(6));
    putdecwnl(mix(mix(1, 2, 3), 4, mix(5, 6, 7)));
    return 0;
}
""" % "\n".join("    word pad%d;" % i for i in range(64))

# Call the frameless wrapper directly. Read the local and argument before
# another ENTER or LEAVE can repair xsxi, and include the metacall result.
BDIO = HEADER + """
#include bdioh.h

word probe(word tag)
{
    word saved;
    word drive;
    saved <- tag + 0x100;
    drive <- bdio_call(BDIO_GETDRIVE, 0, 0);
    return saved + tag + drive;
}

word nested(word tag)
{
    word a;
    word b;
    a <- probe(tag);
    bdio_setdrive(BDIO_DRIVEB, 0);
    b <- probe(tag + 1);
    bdio_setdrive(BDIO_DRIVEA, 0);
    putwnl(a);
    return b;
}

byte main()
{
    putwnl(nested(0x1234));
    return 0;
}
"""

FATAL = HEADER + """
word divide(word depth, word divisor)
{
    if(depth = 0)
    {
        return 100 / divisor;
    }
    return divide(depth - 1, divisor) + 1;
}

byte main()
{
    putdecwnl(divide(3, 5));
    putdecwnl(divide(3, 0));
    putsnl("not reached");
    return 0;
}
"""


def build(folder, name, source):
    (folder / (name + ".b")).write_text(source, encoding="ascii")
    for args in ((SRC / "bc" / "bc.py", "--obj", name + ".b"), (SRC / "blink.py", name)):
        result = subprocess.run([sys.executable, *args], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode:
            raise AssertionError("%s failed:\n%s" % (args, (result.stdout + result.stderr).decode("latin-1")[-3000:]))
    return (folder / (name + ".prg")).read_bytes()


class Bc8186ExecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            disk = folder / "test.bdd"
            shutil.copyfile(h.OS_DISK, disk)
            for pattern in ("*.h", "*.o"):
                for lib in BDOS.glob(pattern):
                    shutil.copy(lib, folder)
            for name, source in (("baddiv", FATAL), ("frames", FRAME), ("drives", BDIO)):
                h.disc_put(disk, name.upper() + ".PRG", build(folder, name, source))
            session = folder / "session.txt"
            session.write_bytes(b"baddiv\nframes\ndrives\nexit\n")
            out = h.run_session("bc8186_exec", session, disks={"a": disk})
        cls.text = out.decode("latin-1").replace("\r", "")

    def body(self, command, following):
        # Ignore the loader's progress dots, which depend on linked size.
        match = re.search(r"A>" + command + r"\n[.\n]*(.*?)(?=A>)", self.text, re.S)
        self.assertIsNotNone(match, self.text)
        self.assertTrue(self.text.startswith("A>" + following + "\n", match.end()), self.text)
        return match.group(1).strip()

    def test_nested_division_by_zero_returns_to_shell(self):
        self.assertRegex(self.body("baddiv", "frames"), r"^23\n\nfatal error FD at [0-9A-F]{4}$")
        self.assertIn("1840", self.body("frames", "drives").splitlines())

    def test_large_recursive_frame_and_nested_arguments(self):
        # 7 * 256 + sum(2*n + 1 for n in 1..6), then 123*100 + 4*10 + 567.
        self.assertEqual(self.body("frames", "drives"), "1840\n12907")

    def test_nested_bdio_preserves_local_argument_and_result(self):
        # saved + tag + drive, first on A (0), then with tag + 1 on B (1).
        self.assertEqual(self.body("drives", "exit"), "2568\n256B")


if __name__ == "__main__":
    unittest.main()
