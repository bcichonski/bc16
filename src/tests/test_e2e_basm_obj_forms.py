"""E2E: pass 2 of the assembler, BASM2.PRG, encodes a form of every layout family like bc81asmc --obj (#119 T3, area bcc64).

The source is a sample of the lines of the all-forms source of test_e2e_basm_parse (the full list of FORMS with label
references of every fix kind is T4's test). basm + basm2 on the BC64 and bc81asmc --obj on the host must give the same
object up to END (see test_e2e_basm_obj).
"""
import unittest

import bc8183_isa as isa
from test_e2e_basm_obj import BasmObjMixin
from test_e2e_basm_parse import form_line

# a few forms of every layout family (the full list of FORMS is T4's test)
SPOT_FORMS = ("nop", "mov.imm8", "mov.reg", "mov.reg_mem", "mov.mem_reg", "psh", "pop", "add.imm8", "sub.reg",
              "shr.reg", "not", "dec", "add16.imm16", "mul16.reg", "xor16.imm16", "shl16.imm8", "shr16.reg",
              "inc16", "not16", "jmp.pair", "jmp.label", "jmr.label", "jmr.reg", "jrx.label", "jrx.pair",
              "cal.label", "cal.pair", "clr.label", "clr.pair", "ret", "kil", "in.imm4", "in.reg", "out.reg",
              "out.imm8")


def spot_forms_source():
    lines = [form_line(isa.FORMS_BY_KEY[key])[0] for key in SPOT_FORMS]
    return ("\n".join(lines) + "\nlbl:\n").encode()


class BasmObjFormsTests(BasmObjMixin, unittest.TestCase):
    def test_a_form_of_every_layout_is_identical_to_bc81asmc_obj(self):
        self.assert_identical([("FORMS", spot_forms_source())])


if __name__ == "__main__":
    unittest.main()
