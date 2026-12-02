"""E2E: #code / #heap / #codelimit (ad records) and names that start with _ in BASM + BASM2 (#119 T7, A3, area bcc64).

Since #121 bc81asmc --obj writes #code, #heap and #codelimit of the main file as ad (ADDR) records, in source order
together with the de (NEED) records of #link, and identifiers may start with _. BASM passes them on as .BAI ADDR records
and BASM2 writes them with bofw_addr; the .o must be identical to bc81asmc --obj up to END (BOFW pads the last sector).
The header of the relocatable module has a #link and a prototype; a #code in a header is an error in both assemblers.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import bof

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
MAX_INSTRUCTIONS = 900000000

HEADER = b"// addrs.h: a header with a #link\n#define _N 0x10\n#link stdio\nbyte _f(word x)\n"

ADDRS = b"""\
#code 0x6000
; the addresses between #link lines, an #include and code
#link runtime
#include addrs.h
#heap 0xe000
.extern _ext
.global _start
.global _k
.def _k, 0x1234
.def _n, _N
.sect _code
_start: mov a, 0x2a
        cal :_ext
_loop:  jmr nz, :_loop
#link bdioh
        .mv csci, :_msg
#codelimit 0x9000
        .db hi(:_msg), lo(:_msg), :_start, :_k, :_n, :_ext
        cal :_local
        jrx z, :_local
#heap 0xe400
_local: ret
.sect _data
_msg:   .db 'hi', 0x00
#code 0x7000
; the end
"""

ORGF = b"""\
.def _far, 0x1000
#heap 0xe000
.org 0x0200
_go:    jmr nz, :_go
        cal :_far
#codelimit 0x0300
"""

BADHDR = b"// bad.h\n#code 0x6000\n"
BAD = b"#include badh.h\nnop\n"


def oracle(name, source, files):
    """(returncode, stdout+stderr, .o bytes or None) of bc81asmc --obj for name.basm with the extra files beside it."""
    with tempfile.TemporaryDirectory() as tmp:
        for fname, data in files:
            with open(os.path.join(tmp, fname.lower()), "wb") as handle:
                handle.write(data)
        path = os.path.join(tmp, name.lower() + ".basm")
        with open(path, "wb") as handle:
            handle.write(source)
        result = subprocess.run([sys.executable, ASMC, "--obj", path], cwd=tmp, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        obj = os.path.join(tmp, name.lower() + ".o")
        data = None
        if os.path.exists(obj):
            with open(obj, "rb") as handle:
                data = handle.read()
        return result.returncode, result.stdout + result.stderr, data


def up_to_end(data):
    end = list(bof.read_records(data))[-1]
    if end.tag != bof.TAG_END:
        raise AssertionError("no END record")
    return data[:end.offset + 2]


class BasmObjAddrTests(unittest.TestCase):
    def test_addr_records_and_underscore_names_are_identical_to_bc81asmc_obj(self):
        sources = [("ADDRS", ADDRS), ("ORGF", ORGF), ("BAD", BAD)]
        extra = [("ADDRS.H", HEADER), ("BADH.H", BADHDR)]
        found = {"o": {}}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            for name, _ in sources:
                if name + ".O" in found["names"]:
                    found["o"][name] = h.read_file(paths["b"], name + ".O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            commands = []
            for name, data in extra:
                h.disc_put(disk_b, name, data)
            for name, source in sources:
                h.disc_put(disk_b, name + ".BAS", source)
                commands += ["basm b:" + name.lower(), "basm2 b:" + name.lower()]
            commands.pop()  # BAD: basm only, it stops at the header
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm_obj_addr", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        for name, source in sources[:2]:
            with self.subTest(module=name):
                code, text, expected = oracle(name, source, extra)
                self.assertEqual(0, code, text)
                self.assertNotIn(name + ".BAI", found["names"])
                got = found["o"][name]
                self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
                self.assertEqual(expected, got[:len(expected)])
                self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])

        with self.subTest(module="ADDRS records"):
            tags = [r.tag for r in bof.read_records(found["o"]["ADDRS"])]
            self.assertEqual(5, tags.count(bof.TAG_ADDR))

        with self.subTest(module="BAD"):
            code, text, _ = oracle("BAD", BAD, extra)
            self.assertNotEqual(0, code)
            self.assertIn(b"unexpected line in a header", text)
            h.assert_markers(out, [b"BADH.H:2: error: unexpected line in a header"])
            self.assertNotIn("BAD.BAI", found["names"])
            self.assertNotIn("BAD.O", found["names"])
        self.assertEqual(1, out.count(b"error"))


if __name__ == "__main__":
    unittest.main()
