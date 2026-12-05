"""E2E: BASM.PRG rejects cal, jmp and jrx with an a:f or a non-pair target (#160 T2, area bcc64).

Same rule as bc81asmc (A16): cal/jmp take csci, dsdi or sssi, jrx one register of those pairs. A rejected line is the
error "NAME.BAS:1: error: bad operand: <line>" and leaves no .BAI on the work disc B; the accepted lines get a .BAI.
basm.bdd is drive A.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
MAX_INSTRUCTIONS = 900000000

# (file, source line), each rejected
REJECTED = (
    ("R1.BAS", b"cal af"),
    ("R2.BAS", b"jmp z, af"),
    ("R3.BAS", b"jrx z, a"),
    ("R4.BAS", b"jrx nz, f"),
    ("R5.BAS", b"jrx z, pc"),
    ("R6.BAS", b"cal ssci"),
    ("R7.BAS", b"jmp z, aci"),
)

# accepted: the pair forms and registers of the pairs
ACCEPTED = (
    ("A1.BAS", b"jrx z, ci\ncal sssi\njmp z, dsdi\n"),
    ("A2.BAS", b"jrx nc, ss\njrx c, cs\njrx n, di\njrx o, ds\njrx no, si\ncal csci\ncal dsdi\njmp nz, csci\njmp z, sssi\n"),
)


class BasmAfPairTests(unittest.TestCase):
    def test_a_f_and_non_pair_targets_are_bad_operands(self):
        found = {}

        def inspect(paths):
            found["b"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        names = [name for name, _ in REJECTED] + [name for name, _ in ACCEPTED]
        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            for name, line in REJECTED:
                h.disc_put(disk_b, name, line + b"\n")
            for name, data in ACCEPTED:
                h.disc_put(disk_b, name, data)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(b"basm b:" + name.split(".")[0].encode() + b"\n" for name in names) + b"exit\n")
            out = h.run_session("basm_af_pairs", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        h.assert_markers(out, [name.encode() + b":1: error: bad operand: " + line for name, line in REJECTED])
        self.assertEqual(len(REJECTED), out.count(b": error: "))
        bai = [name for name in found["b"] if name.endswith(".BAI")]
        self.assertEqual(sorted(name.replace(".BAS", ".BAI") for name, _ in ACCEPTED), sorted(bai))


if __name__ == "__main__":
    unittest.main()
