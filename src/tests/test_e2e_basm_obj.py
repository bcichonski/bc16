"""E2E: pass 2 of the assembler, BASM2.PRG, writes the object that bc81asmc --obj writes (#119 T3, area bcc64).

Each source is assembled on the BC64 by basm + basm2 (basm.bdd in A, a copy of utils.bdd as the work disc B) and on the
host by bc81asmc --obj. The two .o files must be identical up to and including the END record: BOFW writes whole
sectors, so the BC64 file ends with zero padding after END. The sources cover the name classes (globals, externs, local
labels, local and exported .defs, a global used in its own module), sections (.sect and the implicit module section),
the fix kinds, #link, and .org files (relative jumps to a .def patched in place, an .org file without bytes).
A form of every layout is in test_e2e_basm_obj_forms.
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

RELOC = b"""\
; a relocatable module
#link runtime
.extern ext
.extern unused
.global start
.global k
.global helper
.def k, 0x1234
.def n, 0x0110
.sect code
start:  mov a, 0x2a
        cal :ext
        cal :helper
loop:   jmr nz, :loop
        jmp z, :fwd
        jrx c, :fwd
        clr :start
        .mv csci, :msg
        .mv dsdi, :n
        .db hi(:msg), lo(:msg), :start, :k, :n, :ext
        cal :n
        jmp nz, :n
fwd:    ret
helper: psh a
        pop a
        cal :ext
        ret
.sect data
msg:    .db 'hi', 0x0a, 0x00
        .db hi(:k), lo(:n), :later
later:  nop
"""

MOD2 = b"""\
.global main
.extern print
main:   .mv csci, :text
        cal :print
        jrx z, :main
        ret
#link bdioh
text:   .db 'ok', 0x00
"""

ABSF = b"""\
.def near, 0x0210
.def back, 0x01f8
.def far, 0x1000
.org 0x0200
start:  mov a, 0x01
        jmr nz, :near
        jmr z, :back
        jrx z, :far
        clr :back
        jrx nz, :start
        cal :far
        jmp z, :start
        .db :near, hi(:far), lo(:start)
        .mv dsdi, :far
end:    kil
"""

EMPTY = b".def x, 0x0001\n.org 0x0300\n"

# #188: declarations after the uses and definitions they name
ANYORD = b"""\
start:  cal :helper
        cal :ext
        jmr z, :start
        .db :k, hi(:n), lo(:n)
        .mv csci, :n
helper: ret
.global start
.global k
.extern ext
.def k, 0x1234
.def n, 0x0110
.global helper
"""

# #188: relative jumps filled within a section, fixes and LABEL records across sections and for absolute references;
# unreferenced labels and labels reached only from their own section get no LABEL
XSECT = b"""\
.sect one
a1:     nop
a2:     jmr z, :a1
        jrx nz, :a3
        jmr c, :b2
        jrx z, :b1
a3:     ret
.sect two
b1:     jmr nz, :b2
b2:     jrx c, :a2
        jmr z, :b1
        cal :b3
b3:     ret
unused: nop
"""

# #188: an .org file fills every reference to a local label in place (no fix, no LABEL)
ORGL = b"""\
.org 0x0400
start:  cal :sub
        jmp z, :start
        .db :data, hi(:data), lo(:data)
        .mv csci, :data
        jmr nz, :sub
        jrx z, :start
sub:    ret
data:   .db 0x01
"""

def oracle(name, source):
    """The bytes bc81asmc --obj writes for the source (file name.basm, so the module name is NAME)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name.lower() + ".basm")
        with open(path, "wb") as handle:
            handle.write(source)
        result = subprocess.run([sys.executable, ASMC, "--obj", path], cwd=tmp, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc81asmc --obj %s failed:\n%s\n%s" % (
                name, result.stdout.decode("latin-1")[-2000:], result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(tmp, name.lower() + ".o"), "rb") as handle:
            return handle.read()


def up_to_end(data):
    """The bytes of a .o up to and including its END record."""
    end = list(bof.read_records(data))[-1]
    if end.tag != bof.TAG_END:
        raise AssertionError("no END record")
    return data[:end.offset + 2]


class BasmObjMixin:
    """basm + basm2 on the BC64 against bc81asmc --obj on the host (shared with test_e2e_basm_obj_forms)."""

    def assemble(self, sources):
        """basm + basm2 for each (NAME, source) on B; returns (printer output, catalog names, {NAME: .O bytes})."""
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
            for name, source in sources:
                h.disc_put(disk_b, name + ".BAS", source)
                commands += ["basm b:" + name.lower(), "basm2 b:" + name.lower()]
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm_obj", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        return out, found["names"], found["o"]

    def assert_identical(self, sources):
        out, names, objects = self.assemble(sources)
        self.assertNotIn(b"error", out)
        for name, source in sources:
            with self.subTest(module=name):
                self.assertNotIn(name + ".BAI", names)
                self.assertIn(name, objects)
                expected = oracle(name, source)
                got = objects[name]
                self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
                self.assertEqual(expected, got[:len(expected)])
                self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])


class BasmObjTests(BasmObjMixin, unittest.TestCase):
    def test_modules_are_identical_to_bc81asmc_obj(self):
        self.assert_identical([("RELOC", RELOC), ("MOD2", MOD2), ("ABSF", ABSF), ("EMPTY", EMPTY)])

    def test_any_order_cross_sections_and_org_fills_are_identical_to_bc81asmc_obj(self):
        xsect = list(bof.read_records(oracle("XSECT", XSECT)))
        self.assertEqual(4, [r.tag for r in xsect].count(bof.TAG_LABEL))
        orgl = {r.tag for r in bof.read_records(oracle("ORGL", ORGL))}
        self.assertFalse(orgl & {bof.TAG_LABEL, bof.TAG_ABS16, bof.TAG_REL7, bof.TAG_REL15, bof.TAG_HILO, bof.TAG_HI8,
                                 bof.TAG_LO8})
        self.assert_identical([("ANYORD", ANYORD), ("XSECT", XSECT), ("ORGL", ORGL)])


if __name__ == "__main__":
    unittest.main()
