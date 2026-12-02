"""E2E (#121): B programs compiled with `bc --obj`, linked by blink against runtime.o, run from the shell.

One boot runs both programs: bdos/helloworld.b, and a two-module program whose modules both
#include the same libraries (std.b, stdio.b) and call the same library function (putsnl).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

BC = os.path.join(h.SRC, "bc", "bc.py")
RUNTIME = os.path.join(h.SRC, "bc", "runtime.basm")
BLINK = os.path.join(h.SRC, "blink.py")
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
BDOS = os.path.join(h.SRC, "bdos")
MAX_INSTRUCTIONS = 300000000
MODULES = ("stda", "stdioa")  # the library modules the programs below #link (#122)

MAIN = """\
#code 0x6000
#heap 0xf000

#include std.b
#include stdio.b
#link other

word otherfn(word a);

byte main()
{
    putsnl("main module");
    putdecwnl(otherfn(20));
}
"""

OTHER = """\
#include std.b
#include stdio.b

word otherfn(word a)
{
    putsnl("other module");
    return a + 22;
}
"""


class BcObjE2ETests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def test_helloworld_and_two_module_program_run_from_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("std.b", "std.h", "stdio.b", "stdio.h", "helloworld.b"):
                shutil.copy(os.path.join(BDOS, name), os.path.join(tmp, name))
            for name, text in (("twomod.b", MAIN), ("other.b", OTHER)):
                with open(os.path.join(tmp, name), "w", newline="\n") as handle:
                    handle.write(text)
            shutil.copy(RUNTIME, os.path.join(tmp, "runtime.basm"))
            self.run_tool(tmp, ASMC, "--obj", "runtime.basm")
            for module in MODULES:
                shutil.copy(os.path.join(BDOS, module + ".basm"), os.path.join(tmp, module + ".basm"))
                self.run_tool(tmp, ASMC, "--obj", module + ".basm")
            for name in ("std", "stdio"):  # libraries are linked, not pasted (C13)
                self.run_tool(tmp, BC, "--obj", name + ".b")
            for name in ("helloworld", "twomod", "other"):
                self.run_tool(tmp, BC, "--obj", name + ".b")
            self.run_tool(tmp, BLINK, "helloworld", "--lib", tmp)
            self.run_tool(tmp, BLINK, "twomod", "--lib", tmp)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            for name in ("helloworld", "twomod"):
                prg = os.path.join(tmp, name + ".prg")
                self.assertTrue(os.path.exists(prg), os.listdir(tmp))
                with open(prg, "rb") as handle:
                    h.disc_put(disk, ("HELLOBC" if name == "helloworld" else "TWOMOD") + ".PRG", handle.read())
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"hellobc\ntwomod\nexit\n")
            out = h.run_session("bc_obj_run", session, disks={"a": disk},
                                max_instructions=MAX_INSTRUCTIONS)
        h.assert_markers(out, [b"A>hellobc", b"Hello world!", b"10", b"A>twomod",
                               b"main module", b"other module", b"42"])
        tail = out[out.index(b"A>twomod"):]
        self.assertGreater(tail.rindex(b"A>"), tail.index(b"42"),
                           "no shell prompt after the program:\n%s" % out.decode("latin-1")[-800:])
        first = out[out.index(b"A>hellobc"):out.index(b"A>twomod") + 2]
        self.assertIn(b"A>", first[first.index(b"10"):], "no prompt after helloworld")


if __name__ == "__main__":
    unittest.main()
