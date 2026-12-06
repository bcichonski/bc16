"""E2E: BASM + BASM2 check .assert as bc81asmc --obj does (#198, area bcc64).

Pass 1 (basm) writes an .assert as a statement; pass 2 (basm2) checks it in its second read with the rules of
bc81asmc --obj: a .def (local or .global, declared before or after) is its value, a label in an .org file its address
(forward labels too); an .extern or a label outside an .org file is relocatable, so the assert is skipped with the
warning ".assert not checked with --obj: ':x' is relocatable" (the first relocatable operand) and the .o is written; a
name that is none of these is "undefined label ':x'"; a false compare is "assertion failed: <text> (0xLLLL op 0xRRRR)",
and basm2 stops and deletes the unfinished NAME.O. An assert makes no reference, so the .o is the one the host writes.
Each source is also run through the host (bc81asmc --obj) for the same result. basm.bdd is drive A, a copy of
utils.bdd the work disc B; the sources of each test share one BC64 session.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bof
import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
ASMC = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
MAX_INSTRUCTIONS = 900000000

# passing asserts of local and .global .defs (declared before and after the assert) and literals, every operator,
# one on a labelled line
PASSDEFS = b"""\
.global gk
.global start
.def early, 0x0005
.assert :k = 0x0010
.assert :gk != :k
start:  nop
.def gk, 0x1234
.assert :k < :gk
.assert :early <= :k
.assert :early <= 0x05
.assert :gk > 0x10
.assert 0x20 >= 0x20
.assert :gk >= :k
        cal :start
        cal :here
.def k, 0x0010
here:   .assert 0x0001 < 0xff00
        ret
"""

# an .org file: labels are absolute, a forward label too
ORGPASS = b"""\
.def k, 0x0003
.org 0x0100
start:  nop
.assert :start = 0x0100
.assert :fwd > :start
.assert :fwd = 0x0104
.assert :k < :start
        cal :fwd
fwd:    ret
.assert :fwd != 0x0105
"""

# (name, source, line, the relocatable operand): skipped with a warning, the .o is still written; the only use of
# :only is an assert (no LABEL record), :nothere is undefined but the assert is skipped first
WARNS = (
    ("WLOCAL", b"start:  nop\nonly:   ret\n.assert :only < 0x1000\n", 3, b":only"),
    ("WGLOBAL", b".global g\ng:      nop\n.assert :k < :g\n.def k, 0x0001\n", 3, b":g"),
    ("WEXTERN", b".extern e\n        nop\n.assert :nothere = :e\n", 3, b":e"),
)

# (name, source, line, the expected error text)
FAILS = (
    ("FDEF", b".def k, 0x0010\n        nop\n.assert :k = 0x11\n", 3,
     b"assertion failed: :k = 0x11 (0x0010 = 0x0011)"),
    ("FGLOBAL", b".global g\n.assert :g <= 0x00ff\n.def g, 0x0100\n", 2,
     b"assertion failed: :g <= 0x00ff (0x0100 <= 0x00ff)"),
    ("FLIT", b"        nop\n.assert 0x0001 >= 0xff00\n", 2, b"assertion failed: 0x0001 >= 0xff00 (0x0001 >= 0xff00)"),
    ("FORG", b".org 0x0100\nstart:  nop\n.assert :fwd = 0x0101\n.assert :fwd = 0x0102\nfwd:    nop\n", 4,
     b"assertion failed: :fwd = 0x0102 (0x0101 = 0x0102)"),
    ("FUNDEF", b"        nop\n.assert :k = 0x01\n.assert :zz = 0x01\n.def k, 0x0001\n", 3, b"undefined label ':zz'"),
)


def host(name, source):
    """bc81asmc --obj on the source (file name.basm): (return code, output, .o bytes or None)."""
    with tempfile.TemporaryDirectory() as tmp:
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


def warning(operand):
    return b".assert not checked with --obj: '%s' is relocatable" % operand


def assemble(sources):
    """basm + basm2 for each (NAME, source) on B in one session: (printer output, catalog names, {NAME: .O bytes})."""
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
            commands += [b"basm b:" + name.lower().encode(), b"basm2 b:" + name.lower().encode()]
        path = os.path.join(tmp, "session.txt")
        with open(path, "wb") as handle:
            handle.write(b"".join(c + b"\n" for c in commands) + b"exit\n")
        out = h.run_session("basm_assert", path, disks={"a": ASM_DISK, "b": disk_b},
                            max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
    return out, found["names"], found["o"]


def up_to_end(data):
    """The bytes of a .o up to and including its END record (BOFW pads the last sector with zeros)."""
    end = list(bof.read_records(data))[-1]
    if end.tag != bof.TAG_END:
        raise AssertionError("no END record")
    return data[:end.offset + 2]


class BasmAssertTests(unittest.TestCase):
    def assert_same_object(self, name, got, expected):
        self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
        self.assertEqual(expected, got[:len(expected)])
        self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])

    def test_passing_and_relocatable_asserts_give_the_host_object(self):
        passing = [("PASSDEFS", PASSDEFS), ("ORGPASS", ORGPASS)]
        expected = {}
        for name, source in passing:
            code, out, data = host(name, source)
            self.assertEqual(0, code, out)
            self.assertNotIn(b"warning", out)
            expected[name] = data
        for name, source, line, operand in WARNS:
            code, out, data = host(name, source)
            self.assertEqual(0, code, out)
            self.assertIn(b"%s.basm:%d:" % (name.lower().encode(), line), out)
            self.assertIn(b": warning: " + warning(operand), out)
            expected[name] = data
        self.assertNotIn(bof.TAG_LABEL, [r.tag for r in bof.read_records(expected["WLOCAL"])])

        out, names, objects = assemble(passing + [(name, source) for name, source, _, _ in WARNS])
        self.assertNotIn(b"error", out)
        for name, _ in passing:
            self.assertNotIn(name.encode() + b".BAS:", out)
        h.assert_markers(out, [b"%s.BAS:%d: warning: %s" % (name.encode(), line, warning(operand))
                               for name, _, line, operand in WARNS])
        self.assertEqual(len(WARNS), out.count(b": warning: "))
        for name in expected:
            with self.subTest(module=name):
                self.assertNotIn(name + ".BAI", names)
                self.assertIn(name, objects)
                self.assert_same_object(name, objects[name], expected[name])

    def test_failing_and_undefined_asserts_fail_as_on_the_host(self):
        for name, source, line, text in FAILS:
            with self.subTest(host=name):
                code, out, data = host(name, source)
                self.assertNotEqual(0, code)
                self.assertIsNone(data)
                self.assertIn(b"%s.basm:%d:" % (name.lower().encode(), line), out)
                self.assertIn(b": error: " + text + b"\n", out)

        out, names, _ = assemble([(name, source) for name, source, _, _ in FAILS])
        h.assert_markers(out, [b"%s.BAS:%d: error: %s" % (name.encode(), line, text) for name, _, line, text in FAILS])
        self.assertEqual(len(FAILS), out.count(b": error: "))
        for name, _, _, _ in FAILS:
            with self.subTest(bc64=name):
                self.assertNotIn(name + ".O", names)
                self.assertIn(name + ".BAI", names)


if __name__ == "__main__":
    unittest.main()
