"""The form ids of the .BAI format (src/bcc64/basmi.h, #119) are the indexes into bc818x_isa.FORMS."""
import os
import re
import unittest

import bc818x_isa

HEADER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bcc64", "basmi.h")
DEFINE = re.compile(r"^#define[ \t]+(\w+)[ \t]+(\w+)", re.M)
# The .BAI form ids are the indexes of the bc8183 forms (BASM is a bc8183 tool, #300); the bc8186
# forms come after them in FORMS, so these indexes are unchanged.
BC8183_FORMS = tuple(form for form in bc818x_isa.FORMS if form.cpu == bc818x_isa.CPU_BC8183)


def defines():
    with open(HEADER, encoding="latin-1") as handle:
        return {name: int(value, 0) for name, value in DEFINE.findall(handle.read())}


class BasmiFormsTests(unittest.TestCase):
    def test_every_form_has_its_index_as_id(self):
        found = defines()
        for index, form in enumerate(BC8183_FORMS):
            name = "BAI_F_" + form.key.upper().replace(".", "_")
            with self.subTest(form=form.key):
                self.assertEqual(index, found.get(name))

    def test_no_other_form_defines_and_the_count(self):
        found = defines()
        forms = {n for n in found if n.startswith("BAI_F_")}
        self.assertEqual(len(BC8183_FORMS), len(forms))
        self.assertEqual(len(BC8183_FORMS), found["BAI_FORMS"])

    def test_directive_kinds_do_not_overlap_form_ids(self):
        found = defines()
        for name, value in found.items():
            if name.startswith("BAI_D_"):
                self.assertGreaterEqual(value, 0x80, name)
        self.assertLess(found["BAI_FORMS"], 0x80)


if __name__ == "__main__":
    unittest.main()
