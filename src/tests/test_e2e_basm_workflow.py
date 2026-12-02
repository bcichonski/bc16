"""E2E: the whole assembler workflow on the BC64 (#119 T5, area bcc64).

A small program is typed in texted and saved as HELLO.BAS on a work disc (session 1: A=os.bdd, B=a copy of
utils.bdd), assembled with `basm b:hello` and `basm2 b:hello` (session 2: A=basm.bdd, B=the work disc), its HELLO.O is
read from the disc image, equals the object bc81asmc --obj writes up to END, is linked by blink.py against runtime.o on
the host, and the HELLO.PRG runs on the BC64 (session 3).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import test_e2e_basm_obj as obj

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
BLINK = os.path.join(h.SRC, "blink.py")
RUNTIME = os.path.join(h.SRC, "bc", "runtime.basm")
MAX_INSTRUCTIONS = 900000000

HELLO_LINES = [
    b".extern printstr",
    b".global F_main",
    b"F_main: .mv dsdi, :msg",
    b"        cal :printstr",
    b"        ret",
    b"msg:    .db 'a', 's', 'm', ' ', 'o', 'k', 0x00",
]
HELLO_SOURCE = b"".join(line + b"\n" for line in HELLO_LINES)


def run_host(cwd, *args):
    result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if result.returncode != 0:
        raise AssertionError("%s failed:\n%s\n%s" % (os.path.basename(args[0]),
                             result.stdout.decode("latin-1")[-2000:], result.stderr.decode("latin-1")[-2000:]))


class BasmWorkflowTests(unittest.TestCase):
    def test_texted_basm_basm2_blink_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            # session 1: type the program in texted, save it as HELLO.BAS on the work disc
            work = os.path.join(tmp, "work.bdd")
            shutil.copyfile(h.UTILS_DISK, work)
            kept = {}

            def keep(paths):
                shutil.copyfile(paths["b"], os.path.join(tmp, "kept1.bdd"))

            script = os.path.join(tmp, "s1.txt")
            with open(script, "wb") as handle:
                handle.write(b"b:\ntexted\ni 10 10\n" + b"".join(l + b"\n" for l in HELLO_LINES)
                             + b"\ns hello.bas\nq\nexit\n")
            out1 = h.run_session("basm_workflow_texted", script, disks={"a": h.OS_DISK, "b": work},
                                 max_instructions=MAX_INSTRUCTIONS, inspect=keep)
            h.assert_markers(out1, [b"texted>s hello.bas", b"%04d lines saved" % len(HELLO_LINES)])

            # session 2: basm + basm2 from basm.bdd
            script = os.path.join(tmp, "s2.txt")
            with open(script, "wb") as handle:
                handle.write(b"basm b:hello\nbasm2 b:hello\nexit\n")

            def fetch(paths):
                kept["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
                kept["o"] = h.read_file(paths["b"], "HELLO.O")[1]

            out2 = h.run_session("basm_workflow_asm", script,
                                 disks={"a": ASM_DISK, "b": os.path.join(tmp, "kept1.bdd")},
                                 max_instructions=MAX_INSTRUCTIONS, inspect=fetch)
            self.assertNotIn(b"error", out2)
            self.assertIn("HELLO.O", kept["names"])
            self.assertNotIn("HELLO.BAI", kept["names"])
            expected = obj.oracle("HELLO", HELLO_SOURCE)
            self.assertEqual(expected, kept["o"][:len(expected)])

            # host: link the BC64's object with the runtime
            lib = os.path.join(tmp, "lib")
            os.makedirs(lib)
            shutil.copy(RUNTIME, os.path.join(lib, "runtime.basm"))
            run_host(lib, obj.ASMC, "--obj", "runtime.basm")
            with open(os.path.join(lib, "hello.o"), "wb") as handle:
                handle.write(kept["o"])
            run_host(lib, BLINK, "hello", "--lib", lib)
            prg = os.path.join(lib, "hello.prg")
            self.assertTrue(os.path.exists(prg), os.listdir(lib))

            # session 3: run the program
            disk = os.path.join(tmp, "run.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            with open(prg, "rb") as handle:
                h.disc_put(disk, "HELLO.PRG", handle.read())
            script = os.path.join(tmp, "s3.txt")
            with open(script, "wb") as handle:
                handle.write(b"hello\nexit\n")
            out3 = h.run_session("basm_workflow_run", script, disks={"a": disk},
                                 max_instructions=MAX_INSTRUCTIONS)
        h.assert_markers(out3, [b"A>hello", b"asm ok"])
        self.assertGreater(out3.rindex(b"A>"), out3.index(b"asm ok"))


if __name__ == "__main__":
    unittest.main()
