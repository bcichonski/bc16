"""E2E: BASM2.PRG lays out the promoted bc8186 forms from the generated table (#300 T3, area bcc64).

The inputs are hand-made .BAI files on the work disc B (they do not need pass 1): a STMT whose form id is in the
generated table (in its first or a later part) or the constant move (kind BAI_D_MV with a VALUE second
operand, one 4-byte unit) gets its bytes, and a STMT whose id is in no table (the first id past FORMS, and one far
past it) is the error "bad intermediate file: unknown form id" with no .O left and the .BAI kept.
"""
import os
import shutil
import tempfile
import unittest

import bc818x_isa as isa
import e2e_harness as h

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
MAX_INSTRUCTIONS = 900000000
BAI_D_MV = 0x82
BAI_K_FILE, BAI_K_STMT, BAI_K_END = 1, 3, 4
O_VALUE = 1


def form_id(key):
    return [form.key for form in isa.FORMS].index(key)


def bai(name, kind, operands, line=1):
    """A .BAI with one statement: operands are 16-bit values."""
    def record(k, payload):
        return bytes([k, len(payload)]) + payload

    stmt = bytes([line & 0xff, line >> 8, 0, kind, len(operands)])
    for value in operands:
        stmt += bytes([O_VALUE, value & 0xff, value >> 8])
    data = record(BAI_K_FILE, name.ljust(8).encode() + b"BAS") + record(BAI_K_STMT, stmt) + record(BAI_K_END, b"")
    return data.ljust(h.SECTOR_SIZE, b"\0")


# (name, kind, operands, the bytes found in the object)
GOOD = (
    ("G1", form_id("mov.frame_load8.short"), (0x03, 0x85), b"\xe3\x30\x85"),
    ("G2", form_id("mov.frame_store16.short"), (0x05, 0x23), b"\xe3\x2c\x05"),
    ("G3", BAI_D_MV, (0x45, 0x1234), b"\x14\x12\x15\x34"),
    ("G4", form_id("mov.frame_const16.long"), (0x8123, 0x4567), b"\xe5\x11\x81\x23\x45\x67"),
    ("G5", form_id("mov.frame_addr.pair"), (0x95, 0x84), b"\xe4\x93\x80"),
    ("G6", form_id("mov.xsxi_get"), (0x84, 0x73), b"\xe6\x18"),
    ("G7", form_id("fil"), (0x62,), b"\xea\x60"),
)
# (name, kind): ids that are in no table
BAD = (
    ("B1", len(isa.FORMS)),
    ("B2", len(isa.FORMS) + 20),
)


class Basm2GeneratedFormsTests(unittest.TestCase):
    def test_promoted_forms_get_their_bytes_and_unknown_ids_fail(self):
        found = {}

        def inspect(paths):
            found["b"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            for name, _, _, _ in GOOD:
                if name + ".O" in found["b"]:
                    found[name] = h.read_file(paths["b"], name + ".O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            commands = []
            for name, kind, operands, _ in GOOD:
                h.disc_put(disk_b, name + ".BAI", bai(name, kind, operands))
                commands.append(b"basm2 b:" + name.lower().encode())
            for name, kind in BAD:
                h.disc_put(disk_b, name + ".BAI", bai(name, kind, (0x03, 0x05)))
                commands.append(b"basm2 b:" + name.lower().encode())
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm2_forms_generated", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

        h.assert_markers(out, [b"%s.BAS:1: error: bad intermediate file: unknown form id" % name.encode()
                               for name, _ in BAD])
        self.assertEqual(len(BAD), out.count(b": error: "))
        for name, _, _, expected in GOOD:
            with self.subTest(good=name):
                self.assertIn(name + ".O", found["b"])
                self.assertNotIn(name + ".BAI", found["b"])
                self.assertIn(expected, found[name])
        for name, _ in BAD:
            with self.subTest(bad=name):
                self.assertNotIn(name + ".O", found["b"])
                self.assertIn(name + ".BAI", found["b"])


if __name__ == "__main__":
    unittest.main()
