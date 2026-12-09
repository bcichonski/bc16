"""E2E: the BDOS heap allocator stdmem.b (malloc / mfree / mcompact / mtotal) on a booted machine (#124, area bdos).

One session runs a B program that allocates, writes, frees, compacts and re-allocates and prints the pointers and
mtotal(). The test asserts the relations between the printed values (an allocation at the heap end lowers mtotal by
size + 4, mfree and compaction leave it unchanged, a fitting allocation reuses the freed address, written data
survives, a chunk that would reach the CPU stack is refused with NULL), not absolute
addresses.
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

BDOS_DIR = os.path.join(h.SRC, "bdos")
PROGRAM = os.path.join(h.GOLDEN_DIR, "stdmem_prog.b")
SCENARIO = "stdmem_run"
SECTION = re.compile(rb"A>e2eprog[^\n]*\n(.*?)(?=A>)", re.S)
MAX_INSTRUCTIONS = 100000000


class StdmemTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def run_program(self):
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            for lib in glob.glob(os.path.join(BDOS_DIR, "*.b")) + glob.glob(os.path.join(BDOS_DIR, "*.h")) \
                    + glob.glob(os.path.join(BDOS_DIR, "*.basm")):
                shutil.copy(lib, tmp)
            shutil.copy(PROGRAM, os.path.join(tmp, "prog.b"))
            self.run_tool(tmp, os.path.join(h.SRC, "bc", "bc.py"), "--btap", "prog.b")
            self.run_tool(tmp, os.path.join(h.SRC, "bc81asmc", "bc81asmc.py"), "--btap", "prog.basm")
            self.run_tool(tmp, os.path.join(h.SRC, "ftool.py"), "btap2bin", "prog.btap", "prog.sectors")
            with open(os.path.join(tmp, "prog.sectors"), "rb") as handle:
                h.disc_put(disk_a, "E2EPROG.PRG", handle.read())
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"e2eprog\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk_a}, max_instructions=MAX_INSTRUCTIONS)
        match = SECTION.search(out)
        self.assertIsNotNone(match, "no program output:\n%s" % out.decode("latin-1")[-1500:])
        body = match.group(1)
        self.assertIn(b"done", body)
        return {k.decode(): int(v) for k, v in re.findall(rb"(\w+)=(\d+)", body)}

    def test_allocate_free_compact_total(self):
        v = self.run_program()
        # an allocation at the heap end lowers mtotal by size + 4 and the chunks follow each other
        self.assertEqual(10 + 4, v["t0"] - v["t1"])
        self.assertEqual(20 + 4, v["t1"] - v["t2"])
        self.assertEqual(30 + 4, v["t2"] - v["t3"])
        self.assertEqual(8 + 4, v["t3"] - v["t4"])
        self.assertEqual(v["a"] + 10 + 4, v["b"])
        self.assertEqual(v["b"] + 20 + 4, v["c"])
        self.assertEqual(v["c"] + 30 + 4, v["x"])
        # mfree leaves mtotal unchanged; an allocation that fits the freed chunk returns its address
        self.assertEqual(v["t4"], v["t5"])
        self.assertEqual(v["b"], v["d"])
        self.assertEqual(v["t4"], v["t6"])
        # compaction (c, then d freed) leaves mtotal unchanged; the merged gap of 54 bytes holds 50
        self.assertEqual(v["t4"], v["t7"])
        self.assertEqual(v["t4"], v["t8"])
        self.assertEqual(v["b"], v["e"])
        self.assertEqual(v["t4"], v["t9"])
        # an allocation that fits no gap goes to the heap end and lowers mtotal by size + 4
        self.assertEqual(v["x"] + 8 + 4, v["f"])
        self.assertEqual(5 + 4, v["t9"] - v["t10"])
        # data written into a chunk reads back after other allocations
        self.assertEqual((0x9999, 0xaaaa), (v["rd0"], v["rd14"]))
        self.assertEqual((0x1111, 0x2222), (v["ra0"], v["ra8"]))
        self.assertEqual((0x5555, 0x6666), (v["rc0"], v["rc28"]))
        self.assertEqual((0x7777, 0x8888), (v["rx0"], v["rx6"]))
        self.assertEqual((0xbbbb, 0xcccc), (v["re0"], v["re48"]))
        self.assertEqual((0x1111, 0x2222), (v["ra0b"], v["ra8b"]))
        self.assertEqual((0x7777, 0x8888), (v["rx0b"], v["rx6b"]))
        # out of memory: malloc returns NULL for a chunk that would reach the CPU stack, a huge size does
        # not wrap around the check, and nothing is allocated; a chunk that leaves the stack reserve free still is
        self.assertEqual(0, v["g"])
        self.assertEqual(0, v["h"])
        self.assertEqual(v["t10"], v["t11"])
        self.assertEqual(v["f"] + 5 + 4, v["i"])
        self.assertEqual(v["t11"] - 0x0200 + 4, v["t11"] - v["t12"])


if __name__ == "__main__":
    unittest.main()
