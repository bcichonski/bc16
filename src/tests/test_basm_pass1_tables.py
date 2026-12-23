"""Static checks of BASM pass 1 (src/bcc64/basm.b) for the promoted bc8186 forms and `mov pp` (#300 T2).

The generated entries of basmtab.b use shape codes that basm_fits must know, and at most the two shape codes the
matcher of basm_match checks. The hand table of basm_match keeps its groups intact (each group start points at the
entries of its mnemonic, every bc8183 entry names a form of that mnemonic) and lists `mov pp, :label` and
`mov pp, 0xHHHH` in the `mov` group with the index of kind 0x82, so pass 1 writes that statement for them.
`.mv` is not a mnemonic of BASM any more.
"""
import os
import re
import unittest

import bc818x_isa as isa

BCC64 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bcc64")
FORMS_IN_TABLE = 67     # BAI_FORMS: hand-table indexes from here on are the directives .org .db, the `mov pp` statement (69), .def ...
MV_INDEX = FORMS_IN_TABLE + 2     # the index of kind 0x82, the `mov pp` statement
SECOND_LITERAL = 63     # the entry the second literal of basm_match starts with


def read(name):
    with open(os.path.join(BCC64, name), encoding="latin-1") as handle:
        return handle.read()


def function(source, name):
    match = re.search(r"^(?:byte|word) %s\(.*?^}" % name, source, re.S | re.M)
    return match.group(0)


def literals(text):
    """The string literals of a piece of B, adjacent ones joined (C30). B has no escapes in strings."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        parts = re.findall(r'"([^"]*)"', line)
        if not parts or stripped.startswith("//"):
            continue
        if out and stripped.startswith('"'):
            out[-1] += "".join(parts)
        else:
            out.extend(parts)
    return out


def ptab_entries():
    text = "".join(literals(function(read("basmtab.b"), "basm_ptab")))
    return [text[i:i + 8] for i in range(0, len(text), 8)]


def mnemonics():
    line = function(read("basm.b"), "basm_line")
    return literals(line[line.index("basm_find(\"nop"):])[0].split()


def hand_table():
    """(group starts, entries) of basm_match: starts[mn] is the first entry of mnemonic mn."""
    found = literals(function(read("basm.b"), "basm_match"))
    starts, first, second = found[0], found[1], found[2]
    text = first + second
    assert len(first) == SECOND_LITERAL * 4, len(first)
    return [ord(c) - ord("0") for c in starts], [text[i:i + 4] for i in range(0, len(text), 4)]


def operand_classes():
    """The classes basm_operand and basm_frame give an operand slot (a code fits its own class)."""
    source = read("basm.b")
    found = set()
    for name in ("basm_operand", "basm_frame"):
        body = function(source, name)
        found |= set(re.findall(r"class <- '(\w)'", body))
        found |= set("".join(re.findall(r'class <- peek8\("([^"]*)"', body)))
    return found


def fitting_codes():
    """The shape codes basm_fits handles: the special cases, the codes of its fit list and the operand classes."""
    body = function(read("basm.b"), "basm_fits")
    special = set(re.findall(r"code = '(\w)'", body))
    pairs = literals(body[body.index("basm_find("):])[0].split()
    return special | {pair[0] for pair in pairs} | operand_classes()


class BasmPass1TableTests(unittest.TestCase):
    def test_every_generated_shape_code_is_handled_by_basm_fits(self):
        known = fitting_codes()
        for entry in ptab_entries():
            for code in entry[5:].strip():
                with self.subTest(entry=entry, code=code):
                    self.assertIn(code, known)

    def test_generated_entries_have_at_most_two_shape_codes(self):
        # basm_shapes accepts two operands without a blank after them, so a third code would go unchecked
        for entry in ptab_entries():
            with self.subTest(entry=entry):
                shapes = entry[5:].rstrip()
                self.assertLessEqual(len(shapes), 2)
                self.assertNotIn(" ", shapes)

    def test_generated_mnemonics_are_basm_mnemonics(self):
        names = mnemonics()
        for entry in ptab_entries():
            with self.subTest(entry=entry):
                self.assertIn(entry[:3], names)

    def test_each_group_start_points_at_its_mnemonic(self):
        starts, entries = hand_table()
        for mn, start in enumerate(starts):
            with self.subTest(mnemonic=mnemonics()[mn]):
                self.assertEqual(chr(ord("A") + mn), entries[start][0])
                if start:
                    self.assertNotEqual(entries[start][0], entries[start - 1][0])

    def test_hand_entries_name_forms_of_their_mnemonic(self):
        starts, entries = hand_table()
        names = mnemonics()
        for entry in entries:
            index = ord(entry[1]) - ord("0")
            if index >= FORMS_IN_TABLE:
                continue
            with self.subTest(entry=entry):
                self.assertEqual(isa.FORMS[index].mnemonic, names[ord(entry[0]) - ord("A")])

    def test_mov_pp_label_and_constant_are_mov_entries_with_the_mv_index(self):
        starts, entries = hand_table()
        names = mnemonics()
        mov = chr(ord("A") + names.index("mov"))
        self.assertNotIn(".mv", names)
        mv_index = chr(ord("0") + MV_INDEX)
        self.assertIn(mov + mv_index + "YL", entries)
        self.assertIn(mov + mv_index + "YW", entries)


if __name__ == "__main__":
    unittest.main()
