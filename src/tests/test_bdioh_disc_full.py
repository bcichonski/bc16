"""Static checks of the disc-full code and the reserved-area constants in src/bdos/bdioh.b (#41)."""
import os
import re
import unittest

from tests import test_bdioh_codes as codes


class BdiohDiscFullTests(unittest.TestCase):
    def test_disc_full_code_is_f3(self):
        self.assertEqual(0xf3, dict(codes.defines())["BDIO_FILE_DISC_FULL"])
        self.assertEqual(0xf3, codes.error_codes()["BDIO_FILE_DISC_FULL"])

    def test_disc_full_has_a_message(self):
        body = codes.printexecres_body()
        self.assertRegex(body, r"execres\s*=\s*BDIO_FILE_DISC_FULL\)\s*\{\s*errorMessage\s*<-\s*\"disc full\"")

    def test_header_comment_lists_disc_full_and_free_range(self):
        text = codes.read_text()
        self.assertRegex(text, r"(?m)^//.*disc full\s+0xf3")
        self.assertRegex(text, r"(?m)^//.*0xf4 write error")
        self.assertRegex(text, r"(?m)^//.*0xf5\.\.0xfe free")

    def test_reserved_area_constants(self):
        d = dict(codes.defines())
        self.assertEqual(0x20, d["BDIO_DISC_BDOSFIRSTSECT"])
        self.assertEqual(0xbf, d["BDIO_DISC_BDOSLASTSECT"])
        self.assertEqual(d["BDIO_DISC_BDOSLASTSECT"] + 1, d["BDIO_DISC_ALLOCFIRSTSECT"])
        self.assertEqual(d["FDD_TRACKS"] * d["FDD_SECTORS"], d["BDIO_DISC_SECTORS"])
        self.assertEqual(d["BDIO_DISC_SECTORS"] - d["BDIO_DISC_ALLOCFIRSTSECT"],
                         d["BDIO_DISC_ALLOCSECTORS"])
        self.assertEqual(d["BDIO_DISC_ALLOCFIRSTSECT"] // 8, d["BDIO_USEDMAP_RESERVEDLEN"])
        self.assertEqual(d["BDIO_DISC_SECTORS"] // 8, d["BDIO_USEDMAP_LEN"])
        self.assertEqual(d["FDD_TRACKS"] << 8, d["BDIO_DISC_ENDTRACKSECT"])
        # the map sits in bank 7, between the kernel and the shell's name buffer
        self.assertGreaterEqual(d["BDIO_USEDMAP_ADDR"], d["BDOS7_CODELIMIT"])
        self.assertLessEqual(d["BDIO_USEDMAP_ADDR"] + d["BDIO_USEDMAP_LEN"], d["FNAMETEMP_ADDR"])

    def test_used_map_does_not_overlap_the_file_buffers(self):
        d = dict(codes.defines())
        # the map is in bank 7, the buffers (the write handle and four read handles) in the common area
        self.assertLess(d["BDIO_USEDMAP_ADDR"] + d["BDIO_USEDMAP_LEN"], d["COM_BASE"])
        self.assertGreaterEqual(d["BDIO_FDESCBUF_ADDR"], d["COM_DATA"])
        self.assertLessEqual(d["BDIO_FDESCBUF_ADDR"] + 5 * d["BDIO_SECTBUF_LEN"], d["BDIO_CHAINADDR"])

    def test_bdos_memory_directives_are_the_bank_7_addresses(self):
        d = dict(codes.defines())
        path = os.path.join(os.path.dirname(codes.BDIOH), "bdos.b")
        with open(path, encoding="utf8") as f:
            found = dict(re.findall(r"(?m)^#(code|heap|codelimit)\s+(0x[0-9a-fA-F]+)", f.read()))
        self.assertEqual({"code": d["BDOS7_CODE"], "heap": d["BDOS7_HEAP"], "codelimit": d["BDOS7_CODELIMIT"]},
                         {name: int(value, 16) for name, value in found.items()})


if __name__ == "__main__":
    unittest.main()
