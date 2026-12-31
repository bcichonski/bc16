"""The 128 memory layout as programs see it (#307, D24): programs from 0x4000, the common area from 0xf800.

The built system disc boots with 0xb800 bytes for a program, and the heap allocator stops at the common area.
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

BDOS = os.path.join(h.SRC, "bdos")
COMMON_AREA = 0xF800
LIMIT = 50000000
# The first request is larger than the free heap; each refusal asks for one byte less, so the first chunk
# is the largest one possible. The program fills it: a chunk in the common area would destroy bdos's data.
PROGRAM = """#code 0x4000
#heap 0x8000
#include std.b
#include bdosh.b
#include stdio.b
#include stdmem.b
byte main()
{
    word size;
    word chunk;
    word total;
    word i;
    total <- mtotal();
    size <- 0x7810;
    chunk <- malloc(size);
    while (chunk = 0)
    {
        size <- size - 1;
        chunk <- malloc(size);
    }
    i <- 0;
    while (i < size)
    {
        poke8(chunk + i, 0xa5);
        i <- i + 1;
    }
    printf("total=%w chunk=%w size=%w%n", total, chunk, size);
    printf("again=%w%n", malloc(1));
}
"""


class MemoryLayoutTests(unittest.TestCase):
    def run_tool(self, folder, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def session(self, keys, disk):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "layout.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write(keys)
            return h.run_session("memory_layout", script, disks={"a": disk}, max_instructions=LIMIT)

    def test_system_disc_boots_with_the_program_area_free_and_runs_ls(self):
        out = self.session("ls\nexit\n", h.OS_DISK)
        h.assert_markers(out, [b"bDOS 1.5 shell", b"B800 bytes free", b"A>ls", b"catalog entries free", b"bye!"])

    def test_largest_chunk_ends_below_the_common_area_and_one_byte_more_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            for pattern in ("*.b", "*.h", "*.o"):
                for path in glob.glob(os.path.join(BDOS, pattern)):
                    shutil.copy(path, tmp)
            with open(os.path.join(tmp, "e2eprog.b"), "w", newline="\n") as handle:
                handle.write(PROGRAM)
            self.run_tool(tmp, os.path.join(h.SRC, "bc", "bc.py"), "--obj", "e2eprog.b")
            self.run_tool(tmp, os.path.join(h.SRC, "blink.py"), "e2eprog", "--lib", os.path.join(h.SRC, "bc"))
            disk = os.path.join(tmp, "a.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "E2EPROG.PRG", h.read_bytes(os.path.join(tmp, "e2eprog.prg")))
            out = self.session("e2eprog\nls\nexit\n", disk)
        found = re.search(rb"total=(\w+) chunk=(\w+) size=(\w+)\s+again=(\w+)", out)
        self.assertIsNotNone(found, out.decode("latin-1")[-1500:])
        total, chunk, size, again = (int(value, 16) for value in found.groups())
        self.assertLess(size, 0x7810, "the first request must be refused")
        end = chunk + size + 4  # the terminal node after the chunk
        self.assertLess(end, COMMON_AREA)
        self.assertGreater(end, COMMON_AREA - 0x10, "the heap must reach up to the common area")
        self.assertLessEqual(total, COMMON_AREA - 0x8000)
        self.assertEqual(0, again)
        # bdos still works after the program filled the chunk
        h.assert_markers(out, [b"total=", b"catalog entries free", b"bye!"])


if __name__ == "__main__":
    unittest.main()
