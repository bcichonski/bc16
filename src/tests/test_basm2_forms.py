"""The encoding table of BASM2 (basm2_form in src/bcc64/basm2.b, #119 T3) is bc818x_isa.FORMS in its own notation.

The table has 10 characters per form id (FORMS order, then .mv): 0-9 A-F a fixed nibble, a-h a nibble of an operand
value (operand (c - 'a') & 1, shifted right by ((c - 'a') >> 1) * 4), t operand 0 with bit 3 set, and one character per
reference placeholder: j LO8, k REL7, m REL15, n ABS16, q the first byte of a HILO. The operand values are the ones pass
1 writes in the .BAI (src/bcc64/basmi.h): a register is its number, a pair (high << 4) | low, jrx t, pair names the pair
by its high register. A form added to FORMS without a BASM2 encoding fails here.
"""
import os
import re
import unittest

import bc818x_isa as isa

SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bcc64", "basm2.b")
WIDTH = 10
GENERATED_WIDTH = 14    # an entry of basm2tab.b: the form id (2 hex digits) and 12 characters of layout
MV_LAYOUT = "1cq1a00"
MV_CONST_LAYOUT = "1chf1adb"
# BASM2 is a bc8183 tool (BASM is #300): its table covers the bc8183 forms, the first part of FORMS.
BC8183_FORMS = tuple(form for form in isa.FORMS if form.cpu == isa.CPU_BC8183)


def code(operand, shift):
    return chr(ord("a") + operand + 2 * (shift // 4))


def expected_layout(form):
    ops = form.operands
    regs = [i for i, o in enumerate(ops) if o in ("reg", "#reg", "a")]
    pairs = [i for i, o in enumerate(ops) if o in ("pair", "#pair")]
    nibbles = form.nibbles
    out = []
    i = 0
    while i < len(nibbles):
        c = nibbles[i]
        step = 1
        if c in "0123456789ABCDEF":
            out.append(c)
        elif c == "r":
            out.append(code(regs[0], 0))
        elif c == "s":
            out.append(code(regs[1], 0))
        elif c == "p":
            out.append(code(pairs[0], 0 if form.key == "jrx.pair" else 4))
        elif c == "q":
            out.append(code(pairs[1], 4))
        elif c == "w":
            out.append(code(pairs[0], 0))
        elif c in "tux":
            out.append(code(ops.index({"t": "cond", "u": "#reg", "x": "#imm4"}[c]), 0))
        elif c == "T":
            out.append("t")
        elif c == "i":
            k = ops.index("imm8")
            out += [code(k, 4), code(k, 0)]
            step = 2
        elif c == "h":
            if "imm16" in ops:
                k = ops.index("imm16")
                out += [code(k, 12), code(k, 8), code(k, 4), code(k, 0)]
            else:
                out.append("n" if form.key == "cal.label" else "m")
            step = 4
        elif c == "l":
            out.append("j")
            step = 2
        elif c == "d":
            out.append("k")
            step = 2
        else:
            raise AssertionError("layout field %r of %s has no BASM2 code" % (c, form.key))
        i += step
    return "".join(out)


def table():
    with open(SOURCE, encoding="latin-1") as handle:
        text = handle.read()
    runs = re.findall(r'P <- ((?:"[^"]*"\s*)+)\+\s*\(\(?index( - \d+)?\)? \* 10\);', text)
    pieces = [("".join(re.findall(r'"([^"]*)"', run)), tail) for run, tail in runs]
    if not pieces or not pieces[0][0].startswith("00 "):
        raise AssertionError("the form table of basm2_form was not found in basm2.b")
    return "".join(piece for piece, _ in pieces)


class Basm2FormsTests(unittest.TestCase):
    def test_every_form_has_its_layout_at_its_id(self):
        found = table()
        for index, form in enumerate(BC8183_FORMS):
            with self.subTest(form=form.key):
                self.assertEqual(expected_layout(form), found[index * WIDTH:(index + 1) * WIDTH].rstrip())

    def test_mv_follows_the_forms_and_every_entry_fits(self):
        found = table()
        # .mv, then (D-5) the entry of mov pp, 0xHHHH
        self.assertEqual((len(BC8183_FORMS) + 2) * WIDTH, len(found))
        mv = len(BC8183_FORMS) * WIDTH
        self.assertEqual(MV_LAYOUT, found[mv:mv + WIDTH].rstrip())
        self.assertEqual(MV_CONST_LAYOUT, found[mv + WIDTH:].rstrip())
        for form in BC8183_FORMS:
            self.assertLessEqual(len(expected_layout(form)), WIDTH, form.key)

    def test_the_constant_entry_is_two_imm8_layouts_of_the_halves(self):
        found = table()
        imm8 = expected_layout(isa.FORMS[1])  # mov.imm8: 1 r ii
        self.assertEqual("1adb", imm8)
        # the high register is the pair's high nibble, its byte the constant's high byte; then the low half
        high = "1" + code(0, 4) + code(1, 12) + code(1, 8)
        low = imm8[:1] + code(0, 0) + code(1, 4) + code(1, 0)
        self.assertEqual(high + low, found[(len(BC8183_FORMS) + 1) * WIDTH:].rstrip())

    def test_the_generated_ids_follow_the_hand_table_and_fit(self):
        path = os.path.join(os.path.dirname(SOURCE), "basm2tab.b")
        with open(path, encoding="latin-1") as handle:
            text = handle.read()
        # the table comes in parts, one return each; the last one is empty
        parts = ["".join(re.findall(r'"([^"]*)"', run)) for run in re.findall(r'return ((?:"[^"]*"\s*)+);', text)]
        self.assertEqual("", parts[-1])
        for part in parts:
            self.assertLessEqual(len(part), 254)
            self.assertEqual(0, len(part) % GENERATED_WIDTH)
        entries = "".join(parts)
        self.assertTrue(entries)
        for at in range(0, len(entries), GENERATED_WIDTH):
            entry = entries[at:at + GENERATED_WIDTH]
            form_id = int(entry[:2], 16)
            with self.subTest(entry=entry):
                self.assertGreaterEqual(form_id, len(BC8183_FORMS))
                self.assertLess(form_id, 0x80)
                self.assertRegex(entry[2:], r"^[0-9A-Fa-h]+ *$")


if __name__ == "__main__":
    unittest.main()
