"""E2E: pass 1 of the assembler, BASM.PRG, on the promoted bc8186 frame forms and `mov pp` (#300 T2, area bcc64).

basm.bdd is drive A and a copy of utils.bdd the work disc B. The .BAI is read back from the disc image (decode_bai of
test_e2e_basm_parse). A promoted form is a STMT with its FORMS index as kind and its operands in FORMS order; the
short frame operand is one VALUE, the encoded offset byte (sign 0x80 | magnitude, -0x00 is 0x00). `mov pp, :label`
is the `.mv` statement (kind 0x82, the pair and a REF), `mov pp, 0xHHHH` the same kind with a VALUE. A #define'd
offset is the literal by the time BASM parses the line (D-10). The base error and the unpromoted forms leave no .BAI.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
import bc818x_isa as isa
from test_e2e_basm_parse import ASM_DISK, MAX_INSTRUCTIONS, D_MV, D_NONE, O_REF, decode_bai

FORM_ID = {form.key: index for index, form in enumerate(isa.FORMS)}
LOAD8, LOAD16 = FORM_ID["mov.frame_load8.short"], FORM_ID["mov.frame_load16.short"]
STORE8, STORE16 = FORM_ID["mov.frame_store8.short"], FORM_ID["mov.frame_store16.short"]
XSXI_SET = FORM_ID["mov.xsxi_set"]
REGISTERS = dict(isa.REGISTERS, **isa.BC8186_REGISTERS)
PAIRS = dict(isa.PAIRS, **isa.BC8186_PAIRS)


def reg(name):
    return REGISTERS[name]


def pair(name):
    high, low = PAIRS[name]
    return high << 4 | low


def offset(sign, magnitude):
    """The encoded short offset byte (G5): sign-magnitude, -0x00 is 0x00."""
    return (isa.FRAME_OFFSET_SHORT_SIGN if sign == "-" and magnitude else 0) | magnitude


# (source line, expected kind, expected operands); the #define line comes first in the source
GOOD = (
    ("mov a, #[xsxi+0x05]", LOAD8, [reg("a"), offset("+", 0x05)]),
    ("mov es, #[xsxi-0x02]", LOAD8, [reg("es"), offset("-", 0x02)]),
    ("mov ds, #[xsxi-0x00]", LOAD8, [reg("ds"), offset("-", 0x00)]),
    ("mov ei, #[xsxi+0x7f]", LOAD8, [reg("ei"), offset("+", 0x7f)]),
    ("mov csci, #[xsxi+0x7f]", LOAD16, [pair("csci"), offset("+", 0x7f)]),
    ("mov esei, #[xsxi-0x7f]", LOAD16, [pair("esei"), offset("-", 0x7f)]),
    ("mov #[xsxi+0x05], ci", STORE8, [offset("+", 0x05), reg("ci")]),
    ("mov #[xsxi-0x02], dsdi", STORE16, [offset("-", 0x02), pair("dsdi")]),
    ("mov xsxi, sssi", XSXI_SET, [pair("xsxi"), pair("sssi")]),
    ("mov xsxi, esei", XSXI_SET, [pair("xsxi"), pair("esei")]),
    ("mov di, #[xsxi+OFF]", LOAD8, [reg("di"), offset("+", 0x2a)]),
    ("mov csci, :lbl", D_MV, [pair("csci"), (O_REF, "lbl")]),
    ("mov af, :lbl", D_MV, [pair("af"), (O_REF, "lbl")]),
    ("mov sssi, 0x1234", D_MV, [pair("sssi"), 0x1234]),
    ("mov dsdi, 0x0012", D_MV, [pair("dsdi"), 0x0012]),
    ("mov a, #dsdi", FORM_ID["mov.reg_mem"], [reg("a"), pair("dsdi")]),
    ("mov #dsdi, a", FORM_ID["mov.mem_reg"], [pair("dsdi"), reg("a")]),
    ("mov csci, 0xffff", D_MV, [pair("csci"), 0xffff]),
    ("mov sssi, 65535", D_MV, [pair("sssi"), 0xffff]),
    ("mov esei, 0x1234", D_MV, [pair("esei"), 0x1234]),
    ("mov xsxi, :lbl", D_MV, [pair("xsxi"), (O_REF, "lbl")]),
    ("mov esei, :lbl", D_MV, [pair("esei"), (O_REF, "lbl")]),
    ("mov xsxi, 0x00ff", D_MV, [pair("xsxi"), 0x00ff]),
)
DEFINE = "#define OFF 0x2a"

BASE_ERROR = "only xsxi is a base: "
BAD_OPERAND = "bad operand: "
# (source line, the error text before the line)
ERRORS = (
    ("mov csci, #dsdi", BASE_ERROR),
    ("mov #dsdi, esei", BASE_ERROR),
    ("mov a, #[dsdi+0x02]", BASE_ERROR),
    ("mov #[csci-0x01], dsdi", BASE_ERROR),
    ("mov #[xsxi+0x0005], a", BAD_OPERAND),
    ("mov a, #[xsxi+0x80]", BAD_OPERAND),
    ("mov a, #[xsxi+5]", BAD_OPERAND),
    ("mov a, #[xsxi+dsdi]", BAD_OPERAND),
    ("mov f, #[xsxi+0x01]", BAD_OPERAND),
    ("mov csci, xsxi", BAD_OPERAND),
    ("mov a, ei", BAD_OPERAND),
    ("mov csci, #esei", BASE_ERROR),
    ("mov #xsxi, dsdi", BASE_ERROR),
    ("mov esei, #af", BASE_ERROR),
    ("mov a, #esei", BAD_OPERAND),
    ("mov a, #[xsxi+0x0@]", BAD_OPERAND),
    ("mov a, #[xsxi-0x`1]", BAD_OPERAND),
    ("mov csci, 0x10000", BAD_OPERAND),
    ("mov dsdi, 65536", BAD_OPERAND),
    ("mov csci, 1x1234", BAD_OPERAND),
    ("mov csci, 0y12", BAD_OPERAND),
    ("mov esei, 9x0012", BAD_OPERAND),
)
# the removed `.mv` pseudo-mnemonic (#300 T8): (source line, the whole error text after "NAME.BAS:2: ")
GONE = ((".mv csci, :x", "error: unknown mnemonic: .mv"),)


class BasmFrameTests(unittest.TestCase):
    def session(self, files, commands):
        """Runs the commands on A (basm.bdd) with the files on B; returns (output, {name: bytes} of each .BAI on B)."""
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
            out = h.run_session("basm_frame", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        return out, found

    def test_promoted_forms_and_mov_pp_give_their_statements(self):
        lines = [DEFINE] + [line for line, _, _ in GOOD] + ["lbl:"]
        expected = [("FILE", "FRAME   BAS")]
        expected += [(number + 2, "", kind, operands) for number, (_, kind, operands) in enumerate(GOOD)]
        expected += [(len(lines), "lbl", D_NONE, []), ("END",)]

        out, found = self.session([("FRAME.BAS", ("\n".join(lines) + "\n").encode())], ["basm b:frame"])
        self.assertNotIn(b"error", out)
        self.assertEqual(expected, decode_bai(found["FRAME.BAI"]))

    def test_base_error_and_unpromoted_forms_leave_no_bai(self):
        files, commands, markers = [], [], []
        for number, (line, error) in enumerate(ERRORS):
            name = "F%d" % number
            files.append((name + ".BAS", ("nop\n" + line + "\n").encode()))
            commands.append("basm b:" + name.lower())
            markers.append(("%s.BAS:2: error: %s%s" % (name, error, line)).encode())
        for line, text in GONE:
            name = "F%d" % len(files)
            files.append((name + ".BAS", ("nop\n" + line + "\n").encode()))
            commands.append("basm b:" + name.lower())
            markers.append(("%s.BAS:2: %s" % (name, text)).encode())

        out, found = self.session(files, commands)
        h.assert_markers(out, markers)
        self.assertEqual({}, found)


if __name__ == "__main__":
    unittest.main()
