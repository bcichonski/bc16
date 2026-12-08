"""E2E: the file tools on the assembler disc (basm.bdd, area bcc64, D16 of #108 A1).

basm.bdd is drive A. It carries LS.PRG, CP.PRG, RM.PRG and CAT.PRG (from 12/0, before BASM.PRG) and the
library header STD.H as TextEd. A session boots it with an empty drive B, runs `ls` and `cat -c std.h` and
checks the listing and the printed text. Tests print nothing.
"""
import os
import tempfile
import unittest

import e2e_harness as h
import ftool_mkdisc as mk

LIMIT = 50000000
ASM_MANIFEST = os.path.join(h.SRC, "basm.bddmanifest")
ASM_DISK = os.path.join(h.SRC, "basm.bdd")
STD_H = os.path.join(h.SRC, "bdos", "std.h")


def _first_line(path):
    with open(path, "rb") as handle:
        return handle.readline().rstrip(b"\r\n")


class BasmDiscToolsTests(unittest.TestCase):
    def test_ls_and_cat_run_from_the_assembler_disc(self):
        # ls lists the non-system files only (LS.PRG and CAT.PRG are system files, SRX).
        ls_lines = [h.ls_line(h.planned_entry(name, ASM_MANIFEST)).encode("latin-1")
                    for name in ("BASM.PRG", "STD.H")]
        head = _first_line(STD_H)
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "basm_tools.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("ls\ncat -c std.h\nexit\n")
            out = h.run_session("basm_disc_tools", script, disks={"a": ASM_DISK}, max_instructions=LIMIT)
        h.assert_markers(out, [b"bDOS 1.1 shell", b"A>ls"] + ls_lines
                         + [b"A>cat -c std.h", head, b"A>exit", b"bye!"])


if __name__ == "__main__":
    unittest.main()
