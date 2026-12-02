"""E2E: the assembler tool basm reads a header that is a TextEd file on drive A (#129 T4, area bcc64).

basm is BASM.PRG (pass 1) and BASM2.PRG (pass 2). A = basm.bdd (the assembler disc) carries them and STDIO.H as TextEd. B holds NAME.BAS (put on as TextEd), which `#include stdio.h` (bare name: PRE
finds it on the other drive, A) and uses a #define of stdio.h in an instruction. `basm b:name` and `basm2 b:name` write
NAME.O on B, which equals the object bc81asmc --obj writes (with the header beside the source) up to END.
"""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h
import ftool_text
from e2e_basm_lib import SESSION_TIMEOUT, read
from test_e2e_basm_obj import ASM_DISK, MAX_INSTRUCTIONS
from test_e2e_basm_obj_addr import oracle, up_to_end

SOURCE = b"\n".join([b"#include stdio.h",
                     b".global F_name",
                     b"F_name: mov a, PRINTF_FORMATCHAR",
                     b"        ret"]) + b"\n"


class BasmHeaderOnAsmDiscTests(unittest.TestCase):
    def test_header_from_a_is_found_and_the_object_equals_the_oracle(self):
        kept = {}

        def keep(paths):
            kept["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
            if "NAME.O" in kept["names"]:
                kept["o"] = h.read_file(paths["b"], "NAME.O")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk = os.path.join(tmp, "work_b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk)
            h.disc_put(disk, "NAME.BAS", ftool_text.encode_text(SOURCE)[0])
            script = os.path.join(tmp, "s.txt")
            with open(script, "wb") as handle:
                handle.write(b"basm b:name\nbasm2 b:name\nexit\n")
            out = h.run_session("basm_disc_headers", script, disks={"a": ASM_DISK, "b": disk},
                                max_instructions=MAX_INSTRUCTIONS, inspect=keep, timeout=SESSION_TIMEOUT)
        self.assertNotIn(b"error", out)
        self.assertIn("NAME.O", kept["names"])
        self.assertNotIn("NAME.BAI", kept["names"])
        code, text, expected = oracle("NAME", SOURCE, [("STDIO.H", read("stdio.h"))])
        self.assertEqual(0, code, text)
        self.assertEqual(expected, up_to_end(kept["o"])[:len(expected)])


if __name__ == "__main__":
    unittest.main()
