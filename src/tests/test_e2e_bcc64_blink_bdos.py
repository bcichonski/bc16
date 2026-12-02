"""E2E: BLINK links BDOS.SYS on the BC64 (#105 T3, area bcc64, slow: minutes of emulator time).

A = bcc.bdd, B = a copy of work.bdd with BDOS.O, BDIO.O, BDIOA.O and BDOSA.O (the libraries come from A). `blink bdos`
writes BDOS.PRG on B; its bytes (and sector count) must equal the built src/bdos/bdos.prg, the image BDOS.SYS is made from.
"""
import os
import tempfile
import unittest

import blink
import e2e_harness as h
import test_e2e_bcc64_blink as base
import test_e2e_bcc64_blink_link as link_tests

MODULES = ("bdos", "bdio", "bdioa", "bdosa")


class BlinkBdosTests(unittest.TestCase):
    def test_bdos_sys_link_equals_built_prg(self):
        oracle = h.read_bytes(os.path.join(base.BDOS, "bdos.prg"))
        with tempfile.TemporaryDirectory() as tmp:
            _, lib, _ = link_tests.host_build(tmp, {}, [])
            link = blink.link_program(os.path.join(base.BDOS, "bdos"), lib)
            self.assertTrue(link.ok, link.errors)
            self.assertEqual(oracle, link.image[:len(oracle)])
            objects = {}
            for name in MODULES:
                with open(os.path.join(base.BDOS, name + ".o"), "rb") as handle:
                    objects[name.upper() + ".O"] = handle.read()
            out, prg = link_tests.link_on_bc64(tmp, "bcc64_blink_bdos", "bdos", objects)
        link_tests.BlinkLinkTests().check_identity(out, prg, "bdos", link.image, len(link.kept), len(link.dropped))
        self.assertEqual(oracle, prg[1][:len(oracle)])
        self.assertEqual(-(-len(oracle) // h.SECTOR_SIZE), prg[0].length)


if __name__ == "__main__":
    unittest.main()
