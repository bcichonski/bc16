"""E2E: BASM agrees with bc81asmc --obj --cpu bc8186 on the promoted forms and `mov pp` (#300 T4, area bcc64).

The frame forms come from FORMS filtered by bc818x_isa.PROMOTED_FORM_KEYS, so a newly promoted form is covered when
its operand kinds are known here. basm + basm2 on the BC64 must give the same object up to END as the host assembler
with --cpu bc8186 (D-10: every source bc81asmc accepts gives the same bytes). `mov pp, :label` and `mov pp, 0xHHHH` are
tried with the open CODE record at 252 and 253 bytes (the 4-byte unit must not be split differently, D-5). The
rejections leave no .BAI. basm.bdd is drive A and a copy of utils.bdd the work disc B.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h
import bc818x_isa as isa
import bof
from test_e2e_basm_obj import ASMC, MAX_INSTRUCTIONS, BasmObjMixin, up_to_end
from test_e2e_basm_parse import ASM_DISK

# what bc81asmc takes in each operand slot of the promoted forms (probed on the host)
DATA_REGISTERS = ("a", "ci", "cs", "di", "ds", "es", "ei")
FRAME_PAIRS = ("csci", "dsdi", "esei")
SET_PAIRS = ("csci", "dsdi", "sssi", "esei")
# mov pp: the bc8183 pairs, and esei xsxi, which --cpu bc8186 takes too (D-10)
MOV_PP_PAIRS = ("csci", "dsdi", "sssi", "af", "esei", "xsxi")
# both extremes and minus zero; +0x00 and +0x2a of every register and pair used here are pinned on the host by
# bc81asmc_bc8186_tests.py::test_plus_zero_and_plus_0x2a_offsets_of_every_agreement_register_and_pair, and
# test_e2e_basm_frame.py stays the BASM sign-magnitude pin (-0x00, +0x7f, -0x7f, a defined name)
OFFSETS = ("-0x00", "+0x7f", "-0x7f")
# the other offset kinds (#318): the written limits, every offset register and pair
FRAME_OFFSETS = {
    "imm8": OFFSETS + ("+0x00",),
    "imm16": ("+0x0000", "-0x0000", "+0x7fff", "-0x7fff", "+0x0005"),
    "reg": tuple("+" + name for name in DATA_REGISTERS),
    "pair": tuple("+" + name for name in FRAME_PAIRS),
}
# a word constant below 0x100 stays a word: the digits decide
CONSTANTS = {"imm8": ("0x00", "0x12", "0xff"), "imm16": ("0x0000", "0x0005", "0x1234", "0xffff")}
BOUNDARY = (252, 253)
RECORD = 255                # the bytes a CODE record holds
# the units of 3 to 6 bytes of the frame forms: (length, line)
UNITS = (
    (3, "mov #[xsxi+dsdi], esei"),
    (4, "mov dsdi, [xsxi-0x1234]"),
    (4, "mov #[xsxi-0x05], 0x12"),
    (5, "mov #[xsxi+ci], 0xffdd"),
    (5, "mov #[xsxi+0x0102], 0x34"),
    (6, "mov #[xsxi-0x0102], 0x3456"),
)


def oracle8186(name, source):
    """The bytes bc81asmc --obj --cpu bc8186 writes for the source."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name.lower() + ".basm")
        with open(path, "wb") as handle:
            handle.write(source)
        result = subprocess.run([sys.executable, ASMC, "--obj", "--cpu", "bc8186", path], cwd=tmp,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc81asmc --cpu bc8186 %s failed:\n%s\n%s" % (
                name, result.stdout.decode("latin-1")[-2000:], result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(tmp, name.lower() + ".o"), "rb") as handle:
            return handle.read()


def operand_names(kind, key):
    if kind == "reg":
        return DATA_REGISTERS
    if kind == "pair":
        return SET_PAIRS if key in ("mov.xsxi_set", "mov.xsxi_get") else FRAME_PAIRS
    if kind in CONSTANTS:
        return CONSTANTS[kind]
    raise AssertionError("no sample names for operand %r of %s" % (kind, key))


def promoted_lines(form):
    """The source lines of one promoted form: each register, pair or constant with each offset of its kind."""
    lines = []
    if form.operands == ("esei",):
        return [form.mnemonic + " esei"]
    if form.key == "mov.xsxi_set":
        return ["mov xsxi, " + name for name in SET_PAIRS]
    if form.key == "mov.xsxi_get":
        return ["mov %s, xsxi" % name for name in SET_PAIRS]
    place = 0 if "[xsxi+" in form.operands[0] else 1
    head, kind = form.operands[place].rstrip("]").split("+")
    for offset in FRAME_OFFSETS[kind]:
        frame = head + offset + "]"
        if place == 0:
            names = operand_names(form.operands[1], form.key)
            lines += ["mov %s, %s" % (frame, name) for name in names]
        else:
            names = operand_names(form.operands[0], form.key)
            lines += ["mov %s, %s" % (name, frame) for name in names]
    return lines


def lines_source(lines):
    return ("\n".join(lines) + "\n").encode()


def pad(count):
    """COUNT zero bytes as .db lines of 14 values (a statement per 4-byte unit would cost a BASM line each)."""
    lines = [".db " + ",".join(["0x00"] * 14) for _ in range(count // 14)]
    return lines + ([".db " + ",".join(["0x00"] * (count % 14))] if count % 14 else [])


class Bc8186AgreementTests(BasmObjMixin, unittest.TestCase):
    def assert_agree(self, sources):
        out, names, objects = self.assemble(sources)
        self.assertNotIn(b"error", out)
        for name, source in sources:
            with self.subTest(module=name):
                self.assertNotIn(name + ".BAI", names)
                self.assertIn(name, objects)
                expected = oracle8186(name, source)
                got = objects[name]
                self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
                self.assertEqual(expected, got[:len(expected)])
                self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])

    def test_every_promoted_form_is_identical_to_bc81asmc_cpu_bc8186(self):
        forms = [isa.FORMS_BY_KEY[key] for key in isa.PROMOTED_FORM_KEYS]
        self.assertTrue(forms)
        sources = [("PF%d" % number, lines_source(promoted_lines(form))) for number, form in enumerate(forms)]
        self.assert_agree(sources)

    def test_mov_pp_label_and_literal_are_identical_to_bc81asmc(self):
        lines = ["back:"]
        lines += ["mov %s, :back" % pair for pair in MOV_PP_PAIRS]
        lines += ["mov %s, :fwd" % pair for pair in MOV_PP_PAIRS]
        lines += ["mov %s, %s" % (pair, value) for pair in MOV_PP_PAIRS for value in ("0x0000", "0x1234", "0xfffe")]
        lines += ["fwd:", "nop"]
        self.assert_agree([("MOVPP", lines_source(lines))])

    def test_mov_pp_at_the_record_boundary_is_identical_to_bc81asmc(self):
        sources = []
        for count in BOUNDARY:
            sources.append(("BI%d" % count, lines_source(pad(count) + ["mov csci, 0x1234"] + pad(3))))
            sources.append(("BL%d" % count, lines_source(["back:"] + pad(count) + ["mov dsdi, :back", "mov af, :fwd"]
                                                         + pad(2) + ["fwd:", "nop"])))
        self.assert_agree(sources)

    def test_frame_units_at_the_record_boundary_are_identical_to_bc81asmc(self):
        # the unit fills the open record to its last byte, then is one byte too long for it
        sources = []
        for number, (length, line) in enumerate(UNITS):
            for over in (0, 1):
                source = lines_source(pad(RECORD - length + over) + [line] + pad(2))
                name = "BU%d%d" % (number, over)
                code = [r for r in bof.read_records(oracle8186(name, source)) if r.tag == bof.TAG_CODE]
                full = RECORD - length + 1 if over else RECORD
                self.assertEqual([full, len(b"".join(r.content for r in code)) - full], [len(r.content) for r in code])
                sources.append((name, source))
        self.assert_agree(sources)

    def test_bad_block_operands_are_rejected_without_a_bai(self):
        lines = ("cpl csci", "cpr a", "fil", "cpl esei, dsdi", "fil #[dsdi+0x02]")
        found = []

        def inspect(paths):
            found.extend(e.name for e in h.read_catalog(paths["b"]) if e.ext == "BAI")

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            commands, markers = [], []
            for number, line in enumerate(lines):
                name = "B%d" % number
                h.disc_put(disk_b, name + ".BAS", lines_source(["nop", line]))
                commands.append("basm b:" + name.lower())
                markers.append(("%s.BAS:2: error: bad operand: %s" % (name, line)).encode())
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(lines_source(commands + ["exit"]))
            out = h.run_session("basm_block_rej", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        h.assert_markers(out, markers)
        self.assertEqual([], found)

    def test_unpromoted_and_malformed_forms_are_rejected_without_a_bai(self):
        base, bad = "only xsxi is a base: ", "bad operand: "
        errors = (
            ("mov csci, #dsdi", base),
            ("mov a, #[dsdi+0x02]", base),
            ("mov csci, [dsdi+0x02]", base),
            ("mov #[xsxi+0x8000], a", bad),
            ("mov a, #[xsxi-dsdi]", bad),
            ("mov a, #[xsxi+si]", bad),
            ("mov a, [xsxi+0x05]", bad),
            ("mov #[xsxi+0x05], 0x123", bad),
            ("mov af, xsxi", bad),
            ("mov a, #[xsxi+0x80]", bad),
            ("mov #[xsxi-0x80], csci", bad),
        )
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            commands, markers = [], []
            for number, (line, error) in enumerate(errors):
                name = "R%d" % number
                h.disc_put(disk_b, name + ".BAS", ("nop\n" + line + "\n").encode())
                commands.append("basm b:" + name.lower())
                markers.append(("%s.BAS:2: error: %s%s" % (name, error, line)).encode())
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm_bc8186_rej", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        h.assert_markers(out, markers)
        self.assertEqual([], [name for name in found["names"] if name.endswith((".BAI", ".O"))])


if __name__ == "__main__":
    unittest.main()
