"""E2E: basm + basm2 write every label fix kind like bc81asmc --obj (#119 T4, area bcc64).

One module uses ABS16 (jmp, cal, clr, .db :x), REL15 (jmr), REL7 (jrx), HI8 / LO8 (.db hi(:x), lo(:x)) and HILO
(.mv) against a local label before and after the reference, an extern, a .def and a global defined in the module.
The object must equal the bc81asmc --obj one up to END (see test_e2e_basm_obj).
"""
import unittest

import bof
from test_e2e_basm_obj import BasmObjMixin, oracle

FIXES = b"""\
.extern ex
.global gl
.def dd, 0x0123
back:   nop
        jmr nz, :back
        jmr z, :fwd
        jrx c, :back
        jrx nz, :fwd
        jmp z, :back
        jmp nz, :fwd
        jmp c, :ex
        jmp nc, :dd
        cal :back
        cal :fwd
        cal :ex
        cal :dd
        clr :back
        clr :fwd
        clr :ex
        .mv csci, :back
        .mv dsdi, :fwd
        .mv csci, :ex
        .mv dsdi, :dd
        .db :back, :fwd, :ex, :dd, :gl
        .db hi(:back), lo(:back), hi(:ex), lo(:ex)
        .db hi(:dd), lo(:dd)
        .db hi(:fwd), lo(:fwd), hi(:gl), lo(:gl)
gl:     nop
fwd:    ret
"""


class BasmObjFixKindsTests(BasmObjMixin, unittest.TestCase):
    def test_every_fix_kind_is_identical_to_bc81asmc_obj(self):
        kinds = {r.tag for r in bof.read_records(oracle("FIXKINDS", FIXES))}
        for tag in (bof.TAG_ABS16, bof.TAG_REL15, bof.TAG_REL7, bof.TAG_HI8, bof.TAG_LO8, bof.TAG_HILO):
            self.assertIn(tag, kinds)
        self.assert_identical([("FIXKINDS", FIXES)])


if __name__ == "__main__":
    unittest.main()
