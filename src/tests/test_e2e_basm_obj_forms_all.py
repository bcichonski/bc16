"""E2E: basm + basm2 assemble every emitted form of bc8183_isa.FORMS like bc81asmc --obj (#119 T4, area bcc64).

The source is generated from FORMS, one line per emitted form (a form added on the host without BASM support fails
here, D3), with the label forms pointing at a label before and after them. basm + basm2 on the BC64 and bc81asmc --obj
on the host must give the same object up to END (see test_e2e_basm_obj). The label fix kinds are in
test_e2e_basm_obj_fixkinds.
"""
import unittest

import bc8183_isa as isa
from test_e2e_basm_obj import BasmObjMixin
from test_e2e_basm_parse import form_line


def all_forms_source():
    lines = ["back:"] + [form_line(form)[0] for form in isa.FORMS if form.emitted] + ["lbl:"]
    return ("\n".join(lines) + "\n").encode()


class BasmObjAllFormsTests(BasmObjMixin, unittest.TestCase):
    def test_every_emitted_form_is_identical_to_bc81asmc_obj(self):
        source = all_forms_source()
        self.assertGreaterEqual(source.count(b"\n"), 60)
        self.assert_identical([("ALLFORMS", source)])


if __name__ == "__main__":
    unittest.main()
