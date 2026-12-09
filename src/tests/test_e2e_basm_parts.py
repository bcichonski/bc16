"""E2E: BASM pastes an included NAME.BAS as assembler lines, as bc81asmc pastes NAME.basm (#252 T8, A17, area bcc64).

A main .BAS includes a header (.H: only prototypes and defines) and a part (.BAS), and the part includes a second part,
so the include stack is full (RDR_MAXDEPTH 3). Labels, .def, #link and #heap cross the file boundaries. BASM + BASM2
on the BC64 must write the .o that bc81asmc --obj writes for the same files on the host, where the parts are named
.basm (the catalog extension has 3 characters, so on the BC64 the include line names NAME.BAS). A part included from a
header is read as a header, and an error in a part names the part and its own line.
"""
import os
import shutil
import tempfile
import unittest

import bof
import e2e_harness as h
from test_e2e_basm_obj import ASM_DISK, MAX_INSTRUCTIONS
from test_e2e_basm_obj_addr import oracle, up_to_end

HEADER = b"// parts.h: a header\n#define _N 0x10\nbyte f(word x)\n"

MAIN = b"""\
; the main file: a header, then a part in the middle of the code
#include parts.h
.global start
.extern ext
.sect code
start:  mov a, _N
        cal :helper
#include part1.bas
        jmr nz, :start
.sect data
msg:    .db 'hi', 0x00
"""

PART1 = b"""\
; part 1: labels and a .def used across the files, a #link and a #heap
.def k, 0x1234
#heap 0xe000
helper: cal :ext
        .mv csci, :msg
        .db hi(:k), lo(:start), :inner
#link bdioh
#include part2.bas
        ret
"""

PART2 = b"""\
; part 2, included by part 1
inner:  nop
        jrx z, :helper
"""

# a part included from a header is read as a header
HDRP = b"#include hdrp.h\nnop\n"
HDRPH = b"// hdrp.h\n#include hdrp2.bas\n"
HDRP2 = b"// hdrp2: read as a header\nnop\n"

# an error in a part names the part and its own line
PERR = b"nop\n#include perr1.bas\nnop\n"
PERR1 = b"; perr1\nfoo a\n"


def host(source):
    return source.replace(b".bas\n", b".basm\n")


class BasmPartsTests(unittest.TestCase):
    def test_parts_are_pasted_and_headers_keep_their_rule(self):
        files = [("PARTS.H", HEADER), ("PART1.BAS", PART1), ("PART2.BAS", PART2), ("HDRP.BAS", HDRP),
                 ("HDRP.H", HDRPH), ("HDRP2.BAS", HDRP2), ("PERR.BAS", PERR), ("PERR1.BAS", PERR1),
                 ("MAIN.BAS", MAIN)]
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "MAIN.O" in found["names"]:
                found["o"] = h.read_file(paths["b"], "MAIN.O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            for name, data in files:
                h.disc_put(disk_b, name, data)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"basm b:main\nbasm2 b:main\nbasm b:hdrp\nbasm b:perr\nexit\n")
            out = h.run_session("basm_parts", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        with self.subTest(case="parts"):
            extra = [("PARTS.H", HEADER), ("PART1.BASM", host(PART1)), ("PART2.BASM", PART2)]
            code, text, expected = oracle("MAIN", host(MAIN), extra)
            self.assertEqual(0, code, text)
            self.assertNotIn("MAIN.BAI", found["names"])
            got = found["o"]
            self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
            self.assertEqual(expected, got[:len(expected)])
            self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])

        with self.subTest(case="part of a header"):
            extra = [("HDRP.H", host(HDRPH)), ("HDRP2.BASM", HDRP2)]
            code, text, _ = oracle("HDRP", HDRP, extra)
            self.assertNotEqual(0, code)
            self.assertIn(b"unexpected line in a header", text)
            h.assert_markers(out, [b"HDRP2.BAS:2: error: unexpected line in a header"])
            self.assertNotIn("HDRP.BAI", found["names"])

        with self.subTest(case="error in a part"):
            h.assert_markers(out, [b"PERR1.BAS:2: error: unknown mnemonic: foo"])
            self.assertNotIn("PERR.BAI", found["names"])
        self.assertEqual(2, out.count(b"error"))


if __name__ == "__main__":
    unittest.main()
