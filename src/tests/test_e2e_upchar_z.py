"""bcOS upchar converts z (issue 232): a lower-case z typed in a program or file name reaches the
upper-case Z name on the disc. The files are put on a temp copy of os.bdd from the host with
all-upper-case names (a shell cp on the old ROM would itself make a lower-case-z name and hide the bug)."""
import os
import shutil
import tempfile
import unittest

import e2e_harness as h

LIMIT = 50000000
TEXT = b"fizz buzz upchar"


class UpcharZTests(unittest.TestCase):
    def test_lower_case_z_finds_upper_case_z_program_and_file(self):
        _, program = h.read_file(h.OS_DISK, "HELLOWRD.PRG")
        with tempfile.TemporaryDirectory() as tmp:
            disk_a = os.path.join(tmp, "a.bdd")
            shutil.copyfile(h.OS_DISK, disk_a)
            h.disc_put(disk_a, "HELLOZ.PRG", program)
            h.disc_put(disk_a, "FIZZ.TXT", TEXT, attributes=h.ATTR_R)
            script = os.path.join(tmp, "upchar_z.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("helloz\ncat -c fizz.txt\nexit\n")
            out = h.run_session("upchar_z", script, disks={"a": disk_a}, max_instructions=LIMIT)
        h.assert_markers(out, [b"A>helloz", b"Hello world!", b"A>cat -c fizz.txt", TEXT, b"A>exit"])
        self.assertNotIn(b"error:", out)


if __name__ == "__main__":
    unittest.main()
