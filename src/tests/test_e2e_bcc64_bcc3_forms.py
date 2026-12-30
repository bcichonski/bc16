"""E2E: BCC3 template forms (#108 T2, area bcc64).

A synthetic `.IR` (built with bc_ir.encode) reaches every op of the C27 table with the forms a B source hardly reaches:
each variable access at the C21 entries and around the short/long limits (positive and negative), ENTER/LEAVE of 0,
short and long, forward and backward jumps of every kind, raw asm with all four item kinds whose labels alias a
runtime name, a cell, the runtime constant os_metacall, a global and a local function, an extern; a local function
called before its definition and one never referenced. A second module has no main and a local function referenced
only from raw asm. The oracle is the host expansion: `bc_ir.expand` assembled by `bc81asmc --obj` (C27, D1).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc3_lib as bcc3
import e2e_bcc_corpus_lib as lib
import e2e_harness as h

sys.path.insert(0, h.SRC)
sys.path.insert(0, os.path.join(h.SRC, "bc"))
import bc_ir  # noqa: E402
import bof  # noqa: E402

ASM = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
OFFSETS = (-1, -2, 0, 1, 2, 3, 5, -5, 126, -126, 127, -127, 300, -300)
MOVES = (0, 5, 126, 127, 200)
FIXED_OPS = (["PUSH", "POPD", "SWAP"] + [bc_ir.binary_op(o) for o, _ in bc_ir.BINARY_OPERATORS]
             + ["DIVC", "MODC", "GEZ", "NEZ", "GTZ", "ORV", "ANDF", "DEREF", "PEEK", "NOT", "INV", "TEST", "CMP",
                "CMPR"])


def forms_ops():
    """The program: symbols main 0, f 1, loc 2 (local, called before its FUNC), ext 3 (no body), unref 4 (local)."""
    ops = [("LINK", ("std",)), ("ADDR", (0, 0x6000)), ("ADDR", (1, 0xc000)), ("ADDR", (2, 0xb000))]
    ops += [("SYM", (name,)) for name in ("main", "f", "loc", "ext", "unref")]
    ops.append(("FUNC", (1, 1)))
    ops += [("ENTER", (n,)) for n in MOVES]
    ops += [(name, (offset,)) for name in ("LDVB", "LDVW", "STVB", "STVW") for offset in OFFSETS]
    ops.append(("LABEL", (0,)))
    ops += [(name, ()) for name in FIXED_OPS]
    ops += [("CMPK", (0x1234,)), ("LDC", (0xabcd,)), ("LDCD", (0x0102,)), ("RET", ())]
    for jump in ("JZ", "JNZ", "JC", "JNC", "JMP"):
        ops += [(jump, (0,)), (jump, (1,))]
    ops += [("CALL", (2,)), ("CALL", (3,)), ("LDS", (b"hello",)), ("LDSD", (b"x" * 200,))]
    # SYMA 5.. : a runtime constant, a runtime name, a local and a global function, a cell, an extern, a declared
    # function without a body, a runtime helper of a template
    ops += [("SYMA", (name,)) for name in ("os_metacall", "poke16", "F_loc", "F_f", "sys_stackhead", "other_ext",
                                           "F_ext", "gt16")]
    ops.append(("ASMB", (((0, 0xd8), (1, 5), (2, 5), (3, 5), (1, 6), (2, 6), (3, 7), (1, 8), (3, 9), (2, 10),
                          (1, 11), (1, 12), (1, 9), (0, 0)),)))
    ops.append(("LABEL", (1,)))
    ops += [("LEAVE", (n,)) for n in MOVES]
    ops += [("RET", ()), ("ENDF", ())]
    ops += [("FUNC", (2, 0)), ("LDS", (b"loc",)), ("LABEL", (2,)), ("JMP", (2,)), ("RET", ()), ("ENDF", ())]
    ops += [("FUNC", (4, 0)), ("LDS", (b"u",)), ("RET", ()), ("ENDF", ())]
    ops += [("FUNC", (0, 1)), ("CALL", (1,)), ("LDS", (b"m1",)), ("LDSD", (b"m2",)), ("RET", ()), ("ENDF", ())]
    return ops


def library_ops():
    """No main; the local function b is referenced only from raw asm."""
    return [("LINK", ("std",)), ("LINK", ("stdio",)), ("SYM", ("a",)), ("SYM", ("b",)),
            ("FUNC", (0, 1)), ("SYMA", ("F_b",)), ("ASMB", (((1, 2), (0, 1)),)), ("LDS", (b"s",)), ("RET", ()),
            ("ENDF", ()), ("FUNC", (1, 0)), ("LDS", (b"t",)), ("RET", ()), ("ENDF", ())]


def host_object(tmp, name, ir):
    """bc_ir.expand + bc81asmc --obj of the IR, the module named NAME."""
    path = os.path.join(tmp, name + ".basm")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(bc_ir.expand(ir))
    result = subprocess.run([sys.executable, ASM, "--obj", path], cwd=os.path.dirname(ASM), stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if result.returncode != 0:
        raise AssertionError("bc81asmc --obj failed:\n%s" % result.stdout.decode("latin-1")[-2000:])
    with open(os.path.join(tmp, name + ".o"), "rb") as handle:
        return handle.read()


class Bcc3FormsTests(unittest.TestCase):
    def test_constant_stores_and_jumps_equal_the_host_expansion(self):
        ops = [("SYM", ("main",)), ("FUNC", (0, 1)), ("LABEL", (0,)), ("JMP", (1,))]
        for store in ("STVB", "STVW"):
            for offset in (0, 1, -1, 127, -127, 128, -128):
                ops += [("LDC", (0xabcd,)), (store, (offset,))]
        ops += [("LABEL", (1,)), ("JMP", (0,)),
                ("LDC", (0x1234,)), ("LABEL", (2,)), ("STVW", (1,)),
                ("LDC", (0x5678,)), ("LDC", (0x9abc,)), ("STVB", (-1,)),
                ("LDC", (0xdef0,)), ("RET", ()), ("ENDF", ())]
        ir = bc_ir.encode(ops)
        with tempfile.TemporaryDirectory() as tmp:
            expected = host_object(tmp, "stores", ir)
        _, obj, names, out, _ = bcc3.run_bcc3("bcc3_forms_stores", "stores", ir)
        bcc3.check_object(self, expected, obj, names, out, "stores")

    def test_every_op_form_equals_the_host_expansion(self):
        cases = {"forms": bc_ir.encode(forms_ops()), "formlib": bc_ir.encode(library_ops())}
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            for name in cases:
                if name.upper() + ".O" in found["names"]:
                    found[name] = h.read_file(paths["b"], name.upper() + ".O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            expected = {name: host_object(tmp, name, ir) for name, ir in cases.items()}
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            for name, ir in cases.items():
                h.disc_put(disk_b, name.upper() + ".IR", ir, attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(("".join("bcc3 b:%s -s\n" % name for name in cases) + "exit\n").encode("ascii"))
            out = h.run_session("bcc3_forms", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertNotIn(b"error", out)
        for name in cases:
            with self.subTest(module=name):
                self.assertNotIn(name.upper() + ".IR", found["names"])
                o = found.get(name)
                self.assertIsNotNone(o, name.upper() + ".O missing")
                if expected[name] != o[:len(expected[name])]:
                    self.fail("%s.O differs from the host expansion:\n--- host\n%s--- bcc3\n%s" % (
                        name, bof.dump(expected[name]), bof.dump(o)))
                self.assertEqual(bytes(len(o) - len(expected[name])), o[len(expected[name]):])

    def test_frame_limit_offsets_equal_the_host_expansion(self):
        """#301 T4: byte and word loads and stores at 0, +-1, +-127 (frame forms) and +-128, +-129 (long form)."""
        offsets = (0, 1, -1, 127, -127, 128, -128, 129, -129)
        ops = [("SYM", ("main",)), ("FUNC", (0, 1))]
        ops += [(name, (offset,)) for name in ("LDVB", "LDVW", "STVB", "STVW") for offset in offsets]
        ops += [("RET", ()), ("ENDF", ())]
        ir = bc_ir.encode(ops)
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "LIMITS.O" in found["names"]:
                found["o"] = h.read_file(paths["b"], "LIMITS.O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            expected = host_object(tmp, "limits", ir)
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk_b)
            h.disc_put(disk_b, "LIMITS.IR", ir, attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc3 b:limits -s\nexit\n")
            out = h.run_session("bcc3_forms_limits", session, disks={"a": lib.BCC_DISK, "b": disk_b},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertNotIn(b"error", out)
        o = found.get("o")
        self.assertIsNotNone(o, "LIMITS.O missing")
        if expected != o[:len(expected)]:
            self.fail("LIMITS.O differs from the host expansion:\n--- host\n%s--- bcc3\n%s" % (
                bof.dump(expected), bof.dump(o)))
        self.assertEqual(bytes(len(o) - len(expected)), o[len(expected):])


if __name__ == "__main__":
    unittest.main()
