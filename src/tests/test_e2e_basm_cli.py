"""E2E: the command line, the files and the plumbing of the assembler passes BASM and BASM2 (#119, area bcc64).

asm.bdd is drive A (BASM.PRG, BASM2.PRG) and a copy of utils.bdd is the work disc B. The programs are the built
src/bcc64/basm*.b, so a build (./buildapps, ./makedisc) comes first. The sources here are trivial: pass 1 only reads
them through PRE (the statement parser is T2, the encoder T3), so the tests cover usage, errors, the .BAI records and the
empty-module .O.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
import bof

ASM_DISK = os.path.join(h.SRC, "asm.bdd")
MAX_INSTRUCTIONS = 400000000
BAI_FILE, BAI_NEED, BAI_STMT, BAI_END = 1, 2, 3, 4


def bai_records(data):
    """The (kind, payload) records of a .BAI file up to END; the zero padding after END is ignored."""
    records = []
    pos = 0
    while True:
        kind, length = data[pos], data[pos + 1]
        records.append((kind, data[pos + 2:pos + 2 + length]))
        pos += 2 + length
        if kind == BAI_END:
            return records
        if kind == 0 or pos >= len(data):
            raise AssertionError("bad .BAI: %r" % records)


def names(image):
    return ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(image)]


class BasmCliTests(unittest.TestCase):
    def session(self, commands, files, inspect):
        """Runs the commands on A (asm.bdd) with the files on B; returns the printer output."""
        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            for name, data in files:
                h.disc_put(disk_b, name, data)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
            return h.run_session("basm_cli", path, disks={"a": ASM_DISK, "b": disk_b},
                                 max_instructions=MAX_INSTRUCTIONS, inspect=inspect)

    def test_usage_and_errors_leave_no_output_file(self):
        found = {}

        def inspect(paths):
            found["b"] = names(paths["b"])

        out = self.session(
            ["basm", "basm2", "basm b:nofile", "basm2 b:nofile", "basm b:badcode", "basm2 b:corrupt"],
            [("BADCODE.BAS", b"; fine\n#code 6000\n"), ("CORRUPT.BAI", bytes([1, 11]) + b"CORRUPT    " + bytes([9, 0]))],
            inspect)
        h.assert_markers(out, [
            b"usage: basm [d:]name", b"usage: basm2 [d:]name",
            b"NOFILE.BAS:0: error: file not found", b"NOFILE.BAI:0: error: file not found",
            b"BADCODE.BAS:2: error: #code, #heap and #codelimit are not supported",
            b"CORRUPT.BAI:0: error: bad intermediate file"])
        self.assertNotIn("BADCODE.BAI", found["b"])
        self.assertNotIn("NOFILE.BAI", found["b"])
        self.assertNotIn("CORRUPT.O", found["b"])
        self.assertIn("CORRUPT.BAI", found["b"])

    def test_basm_writes_the_bai_records(self):
        found = {}

        def inspect(paths):
            found["bai"] = h.read_file(paths["b"], "TRIV.BAI")[1]

        out = self.session(["basm b:triv"], [("TRIV.BAS", b"#define X 1\n; a comment\n#link runtime\n")], inspect)
        self.assertNotIn(b"error", out)
        self.assertEqual([(BAI_FILE, b"TRIV    BAS"), (BAI_NEED, b"\x07RUNTIME"), (BAI_END, b"")],
                         bai_records(found["bai"]))

    def test_basm_then_basm2_round_trip_writes_an_empty_module_and_deletes_the_bai(self):
        found = {}

        def inspect(paths):
            found["names"] = names(paths["b"])
            found["o"] = h.read_file(paths["b"], "TRIV.O")[1]

        out = self.session(["basm b:triv", "basm2 b:triv"],
                           [("TRIV.BAS", b"; nothing here\n#link runtime\n")], inspect)
        self.assertNotIn(b"error", out)
        self.assertIn("TRIV.O", found["names"])
        self.assertNotIn("TRIV.BAI", found["names"])
        records = list(bof.read_records(found["o"]))
        self.assertEqual([bof.TAG_HEADER, bof.TAG_NEED, bof.TAG_END], [r.tag for r in records])
        self.assertEqual(b"\x01TRIV", bytes(records[0].content))
        self.assertEqual(b"RUNTIME", bytes(records[1].content))


if __name__ == "__main__":
    unittest.main()
