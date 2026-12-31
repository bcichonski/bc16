"""A host-built program leaves one command for the bdos prompt (#132)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

SRC = Path(h.SRC)
FULL = "show " + "x" * 39
HEADER = """#code 0x4000
#heap 0x8000
#include std.b
#include bdosh.b
#include stdio.b
#include bdioh.h
"""
NEXT = HEADER + """
byte main()
{
    byte mode;
    word line;
    byte kept;

    mode <- peek8(BDIO_CMDPROMPTADDR + 5);
    if(bdio_chain("show stale") != 10)
    {
        putsnl("initial chain failed");
        return 0;
    }
    if(mode = 'K')
    {
        asm 0x11, 0x5a, 0xa8, :fatal;
    }

    line <- "";
    if(mode = 'D') { line <- "b:"; }
    if(mode = 'P') { line <- "a:show One two"; }
    if(mode = 'F') { line <- "@FULL@"; }
    if(mode = 'L') { line <- "@FULL@y"; }
    if(mode = 'M') { line <- "nosuch"; }

    poke8(BDIO_VAR_LASTERROR, 0xab);
    kept <- bdio_chain(line);
    poke8(line, 0x00);
    printf("kept=%x last=%x%n", kept, peek8(BDIO_VAR_LASTERROR));
    return 0;
}
""".replace("@FULL@", FULL)

SHOW = HEADER + """
byte main()
{
    printf("ran [%s] pending=%x%n", BDIO_CMDPROMPTADDR, peek8(BDIO_CHAINADDR));
    return 0;
}
"""


def build(folder, name, source):
    (folder / (name + ".b")).write_text(source, encoding="ascii")
    for args in ((SRC / "bc/bc.py", "--obj", name + ".b"),
                 (SRC / "blink.py", name, "--lib", folder)):
        subprocess.run([sys.executable, *args], cwd=folder, check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       timeout=300)
    return (folder / (name + ".prg")).read_bytes()


class BdosChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for pattern in ("*.h", "*.o"):
                for lib in (SRC / "bdos").glob(pattern):
                    shutil.copy(lib, folder)
            shutil.copy(SRC / "bc/runtime.o", folder)
            disk = shutil.copyfile(h.OS_DISK, folder / "chain.bdd")
            h.disc_put(disk, "NEXT.PRG", build(folder, "next", NEXT))
            h.disc_put(disk, "SHOW.PRG", build(folder, "show", SHOW))
            keys = folder / "keys.txt"
            keys.write_bytes(b"next drive\nnext prefix\nnext full\nnext long\n"
                             b"next empty\nnext kill\nnext missing\nshow ok\n"
                             b"exit\n")
            out = h.run_session("bdos_chain", keys, disks={"a": disk},
                                max_instructions=10000000)
        # The loader prints progress dots for larger programs.
        cls.lines = [s for s in out.decode("latin-1").splitlines()
                     if s.strip(".")]

    def between(self, start, end):
        first = self.lines.index(start)
        return self.lines[first + 1:self.lines.index(end, first + 1)]

    def test_chained_drive_change_precedes_queued_keys(self):
        self.assertEqual(["kept=02 last=AB", "A>b:"],
                         self.between("A>next drive", "B>next prefix"))

    def test_last_call_wins_and_prefixed_command_runs_once(self):
        self.assertEqual(["kept=0E last=AB", "B>a:show One two",
                          "ran [A:SHOW ONE TWO] pending=00"],
                         self.between("B>next prefix", "B>next full"))

    def test_full_line_copied_and_run_from_other_drive(self):
        self.assertEqual(["kept=2C last=AB", "B>" + FULL,
                          "ran [" + FULL.upper() + "] pending=00"],
                         self.between("B>next full", "B>next long"))

    def test_too_long_drops_earlier_command(self):
        self.assertEqual(["kept=00 last=AB"],
                         self.between("B>next long", "B>next empty"))

    def test_empty_cancels(self):
        self.assertEqual(["kept=00 last=AB"],
                         self.between("B>next empty", "B>next kill"))

    def test_fatal_drops_pending_command(self):
        lines = self.between("B>next kill", "B>next missing")
        self.assertRegex("\n".join(lines), r"^fatal error 5A at [0-9A-F]{4}$")

    def test_missing_command_errors_once_then_typed_command_runs(self):
        self.assertEqual(["kept=06 last=AB", "B>nosuch",
                          "error: E0 file not found", "B>show ok",
                          "ran [SHOW OK] pending=00"],
                         self.between("B>next missing", "B>exit"))


if __name__ == "__main__":
    unittest.main()
