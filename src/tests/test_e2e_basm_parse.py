"""E2E: pass 1 of the assembler, BASM.PRG, turns every statement kind into its .BAI record (#119 T2, area bcc64).

basm.bdd is drive A and a copy of utils.bdd the work disc B. The .BAI is read back from the disc image and decoded here
with a small reader of the format of src/bcc64/basmi.h: records (kind, length, payload); a STMT is line number,
label, kind (a form id of bc818x_isa.FORMS below 0x80, a directive 0x80..0x87, 0xff label only), operand count and
the operands (VALUE word, or REF / HI / LO / NAME / STR text). The all-forms source is generated from FORMS, so a
form added on the host without BASM support fails here (D3).
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
import bc818x_isa as isa

ASM_DISK = os.path.join(h.SRC, "basm.bdd")
# BASM parses the bc8183 forms (BASM is a bc8183 tool, #300); they are the first part of FORMS, so a form id is the
# index in FORMS.
BC8183_FORMS = tuple(form for form in isa.FORMS if form.cpu == isa.CPU_BC8183)
MAX_INSTRUCTIONS = 900000000

K_FILE, K_NEED, K_STMT, K_END = 1, 2, 3, 4
O_VALUE, O_REF, O_HI, O_LO, O_NAME, O_STR = 1, 2, 3, 4, 5, 6
D_ORG, D_DB, D_MV, D_DEF, D_GLOBAL, D_EXTERN, D_SECT, D_ASSERT, D_NONE = 0x80, 0x81, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0xff


def decode_bai(data):
    """The records of a .BAI up to END: ("FILE", catname), ("NEED", name), (line, label, kind, [operands]), ("END",).

    An operand is an int (VALUE) or a (type, text) pair."""
    records = []
    pos = 0
    while True:
        kind, length = data[pos], data[pos + 1]
        payload = data[pos + 2:pos + 2 + length]
        pos += 2 + length
        if kind == K_FILE:
            records.append(("FILE", payload.decode()))
        elif kind == K_NEED:
            records.append(("NEED", payload[1:1 + payload[0]].decode()))
        elif kind == K_STMT:
            line = payload[0] | payload[1] << 8
            at = 3 + payload[2]
            label = payload[3:at].decode()
            stmt_kind, count = payload[at], payload[at + 1]
            at += 2
            operands = []
            for _ in range(count):
                op_type = payload[at]
                if op_type == O_VALUE:
                    operands.append(payload[at + 1] | payload[at + 2] << 8)
                    at += 3
                else:
                    size = payload[at + 1]
                    operands.append((op_type, payload[at + 2:at + 2 + size].decode()))
                    at += 2 + size
            if at != len(payload):
                raise AssertionError("STMT payload not used up: %r" % payload)
            records.append((line, label, stmt_kind, operands))
        elif kind == K_END:
            records.append(("END",))
            return records
        else:
            raise AssertionError("bad .BAI record kind %d in %r" % (kind, records))


def pair(name):
    high, low = isa.PAIRS[name]
    return high << 4 | low


def form_line(form):
    """A source line for an emitted form and the operands its STMT record must carry."""
    texts, values = [], []
    for position, operand in enumerate(form.operands):
        if operand == "pair":
            if form.key == "jrx.pair":
                # jrx t, pair names the pair by its high register (the grammar takes one register)
                texts.append("cs")
                values.append(isa.REGISTERS["cs"])
                continue
            name = "sssi" if form.key == "clr.pair" else ("dsdi" if position == 1 else "csci")
            texts.append(name)
            values.append(pair(name))
        elif operand == "#pair":
            texts.append("#dsdi")
            values.append(pair("dsdi"))
        elif operand in ("reg", "#reg"):
            name = "cs" if form.key == "out.reg" and operand == "#reg" else "ci"
            texts.append(("#" if operand == "#reg" else "") + name)
            values.append(isa.REGISTERS[name])
        elif operand == "a":
            texts.append("a")
            values.append(isa.REGISTERS["a"])
        elif operand == "imm8":
            texts.append("0x12")
            values.append(0x12)
        elif operand == "imm16":
            texts.append("0x1234")
            values.append(0x1234)
        elif operand == "#imm4":
            texts.append("#0x5")
            values.append(5)
        elif operand == "cond":
            texts.append("nz")
            values.append(isa.CONDITIONS["nz"])
        elif operand == "label":
            texts.append(":lbl")
            values.append((O_REF, "lbl"))
        else:
            raise AssertionError("no sample for operand %r of %s" % (operand, form.key))
    line = form.mnemonic + (" " + ", ".join(texts) if texts else "")
    return line, values


class BasmParseTests(unittest.TestCase):
    def session(self, files, commands):
        """Runs the commands on A (basm.bdd) with the files on B; returns (printer output, {name: bytes} of B)."""
        found = {}

        def inspect(paths):
            for entry in h.read_catalog(paths["b"]):
                name = "%s.%s" % (entry.name, entry.ext)
                if name.endswith(".BAI"):
                    found[name] = h.read_file(paths["b"], name)[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            for name, data in files:
                h.disc_put(disk_b, name, data)
            path = os.path.join(tmp, "session.txt")
            with open(path, "wb") as handle:
                handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
            out = h.run_session("basm_parse", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        return out, found

    def test_every_emitted_form_gives_its_form_id_and_operands(self):
        lines, expected = [], [("FILE", "FORMS   BAS")]
        for index, form in enumerate(BC8183_FORMS):
            if not form.emitted:
                continue
            text, values = form_line(form)
            lines.append(text)
            expected.append((len(lines), "", index, values))
        lines.append("lbl:")
        expected.append((len(lines), "lbl", D_NONE, []))
        expected.append(("END",))

        out, found = self.session([("FORMS.BAS", ("\n".join(lines) + "\n").encode())], ["basm b:forms"])
        self.assertNotIn(b"error", out)
        self.assertEqual(expected, decode_bai(found["FORMS.BAI"]))

    def test_directives_labels_defines_includes_and_comments(self):
        header = (b"// dev.h: the defines of the module\n#define LED 0x2a\n#define N 10\n#define CH 'A'\n"
                  b"#define BASE 0x1234\n#link bdioh\n\nbyte f(word x)\nword g()\n")
        reloc = (b"; a relocatable module\n"
                 b"#include dev.h\n"
                 b".extern ext\n"
                 b".global start\n"
                 b".global k\n"
                 b".def k, BASE\n"
                 b".def n, N\n"
                 b"\n"
                 b".sect code\n"
                 b"start:  mov a, LED      ; a define\n"
                 b"        mov ci, N\n"
                 b"        mov di, CH\n"
                 b"        cal :ext\n"
                 b"loop:\n"
                 b"        jmr nz, :loop\n"
                 b"        mov csci, :msg\n"
                 b"        .db hi(:msg), lo( :msg ), :start\n"
                 b"        .assert :start < 0x1000\n"
                 b"done:   .assert :start < 0x1000\n"
                 b"msg:    .db 'a;b,c', 0x0a, 'x', 0x00   ; text\n"
                 b"   \t  ; only a comment\n")
        absolute = b".def base, 0x0100\n.org 0x0200\n\tnop\nend:\n"
        out, found = self.session([("DEV.H", header), ("RELOC.BAS", reloc), ("ABS.BAS", absolute)],
                                  ["basm b:reloc", "basm b:abs"])

        self.assertNotIn(b"error", out)
        self.assertNotIn(b"warning", out)
        self.assertEqual([
            ("FILE", "RELOC   BAS"),
            ("FILE", "DEV     H  "),
            ("NEED", "BDIOH"),
            ("FILE", "RELOC   BAS"),
            (3, "", D_EXTERN, [(O_NAME, "ext")]),
            (4, "", D_GLOBAL, [(O_NAME, "start")]),
            (5, "", D_GLOBAL, [(O_NAME, "k")]),
            (6, "", D_DEF, [(O_NAME, "k"), 0x1234]),
            (7, "", D_DEF, [(O_NAME, "n"), 10]),
            (9, "", D_SECT, [(O_NAME, "code")]),
            (10, "start", 1, [isa.REGISTERS["a"], 0x2a]),
            (11, "", 1, [isa.REGISTERS["ci"], 10]),
            (12, "", 1, [isa.REGISTERS["di"], ord("A")]),
            (13, "", 57, [(O_REF, "ext")]),
            (14, "loop", D_NONE, []),
            (15, "", 53, [isa.CONDITIONS["nz"], (O_REF, "loop")]),
            (16, "", D_MV, [pair("csci"), (O_REF, "msg")]),
            (17, "", D_DB, [(O_HI, "msg"), (O_LO, "msg"), (O_REF, "start")]),
            (18, "", D_ASSERT, [(O_REF, "start"), 0x1000, 2, (O_STR, ":start < 0x1000")]),
            (19, "done", D_ASSERT, [(O_REF, "start"), 0x1000, 2, (O_STR, ":start < 0x1000")]),
            (20, "msg", D_DB, [(O_STR, "a;b,c"), 0x0a, ord("x"), 0x00]),
            ("END",),
        ], decode_bai(found["RELOC.BAI"]))
        self.assertEqual([
            ("FILE", "ABS     BAS"),
            (1, "", D_DEF, [(O_NAME, "base"), 0x0100]),
            (2, "", D_ORG, [0x0200]),
            (3, "", 0, []),
            (4, "end", D_NONE, []),
            ("END",),
        ], decode_bai(found["ABS.BAI"]))

    def test_assert_operators_and_operands_make_assert_records(self):
        cases = [
            (".assert :a = :b", [(O_REF, "a"), (O_REF, "b"), 0, (O_STR, ":a = :b")]),
            (".assert :a=:b", [(O_REF, "a"), (O_REF, "b"), 0, (O_STR, ":a = :b")]),
            (".assert :a != 5", [(O_REF, "a"), 5, 1, (O_STR, ":a != 5")]),
            (".assert 5!=:a", [5, (O_REF, "a"), 1, (O_STR, "5 != :a")]),
            (".assert 7 < 0x10", [7, 0x10, 2, (O_STR, "7 < 0x10")]),
            (".assert 7<0x10", [7, 0x10, 2, (O_STR, "7 < 0x10")]),
            (".assert 0xff <= 255", [0xff, 255, 3, (O_STR, "0xff <= 255")]),
            (".assert 0xff<=255", [0xff, 255, 3, (O_STR, "0xff <= 255")]),
            (".assert 'a' > 0x60", [ord("a"), 0x60, 4, (O_STR, "'a' > 0x60")]),
            (".assert 'a'>0x60", [ord("a"), 0x60, 4, (O_STR, "'a' > 0x60")]),
            (".assert 0x1234  >=   4660   ; c", [0x1234, 4660, 5, (O_STR, "0x1234 >= 4660")]),
            (".assert 0x1234>=4660", [0x1234, 4660, 5, (O_STR, "0x1234 >= 4660")]),
            ("lbl:   .assert :lbl < 'z'", [(O_REF, "lbl"), ord("z"), 2, (O_STR, ":lbl < 'z'")]),
        ]
        source = "".join(text + "\n" for text, _ in cases)
        out, found = self.session([("ASRT.BAS", source.encode())], ["basm b:asrt"])
        self.assertNotIn(b"error", out)
        self.assertNotIn(b"warning", out)
        expected = [("FILE", "ASRT    BAS")]
        for number, (text, operands) in enumerate(cases, 1):
            expected.append((number, "lbl" if text.startswith("lbl:") else "", D_ASSERT, operands))
        expected.append(("END",))
        self.assertEqual(expected, decode_bai(found["ASRT.BAI"]))

    def test_assert_does_not_count_as_code_before_org(self):
        out, found = self.session([("ASRT.BAS", b".assert 1 = 1\n.org 0x0100\n")], ["basm b:asrt"])
        self.assertNotIn(b"error", out)
        self.assertEqual([
            ("FILE", "ASRT    BAS"),
            (1, "", D_ASSERT, [1, 1, 0, (O_STR, "1 = 1")]),
            (2, "", D_ORG, [0x0100]),
            ("END",),
        ], decode_bai(found["ASRT.BAI"]))

    def test_labelled_assert_or_code_then_assert_before_org_is_rejected(self):
        for source in [b"x: .assert 1 = 1\n.org 0x0100\n", b"nop\n.assert 1 = 1\n.org 0x0100\n"]:
            with self.subTest(source=source):
                out, found = self.session([("ORG.BAS", source)], ["basm b:org"])
                h.assert_markers(out, [b"ORG.BAS:%d: error: .org must come before any code or label" % (source.count(b"\n"))])
                self.assertNotIn("ORG.BAI", found)

    def test_malformed_assert_is_a_pass_1_error(self):
        for number, text in enumerate([".assert 1 2", ".assert 1 == 2", ".assert 1 ! 2", ".assert 1 =", ".assert = 2",
                                       ".assert a = 2", ".assert 1 = 2 3", ".assert 1 = 2,", ".assert", ".assert 1 =< 2",
                                       ".assert #a = 2", ".assert 0x = 1"]):
            with self.subTest(text=text):
                out, found = self.session([("BAD.BAS", ("nop\n" + text + "\n").encode())], ["basm b:bad"])
                h.assert_markers(out, [b"BAD.BAS:2: error: malformed .assert"])
                self.assertNotIn("BAD.BAI", found)


if __name__ == "__main__":
    unittest.main()
