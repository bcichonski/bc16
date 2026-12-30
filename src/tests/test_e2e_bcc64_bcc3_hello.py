"""E2E: BCC3 on helloworld (#108 T3, AC 1 and AC 6, area bcc64): speed (D8) and an old .O."""
import os
import tempfile
import unittest

import e2e_bcc3_lib as lib3

LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e_count_launcher.py")


def counted_session(scenario, command, **kwargs):
    """run_bcc3 of helloworld with the instruction counter; returns (result tuple, instructions)."""
    with tempfile.TemporaryDirectory() as tmp:
        count_file = os.path.join(tmp, "count.txt")
        result = lib3.run_bcc3(scenario, "hello", None, lib3.corpus_sources("hello", "helloworld.b"), "hello.b",
                               command=command, launcher=LAUNCHER,
                               extra_env={"BC64_TEST_COUNT_FILE": count_file}, **kwargs)
        with open(count_file) as handle:
            return result, int(handle.read())


class Bcc3HelloTests(unittest.TestCase):
    def test_helloworld_equals_bc_obj_within_8_million_instructions(self):
        # D8: BCC3's share = the session `b:` + `bcc3 b:hello -s` minus the same session without `bcc3`.
        # An old .O (junk, 3 sectors) is on B and must be replaced (check_object: equal to the host's, zero padding
        # after it); its delete adds a few thousand instructions to the share, far below the limit.
        (expected, o, names, out, _), both = counted_session("bcc3_hello_speed", "b:\nbcc3 b:hello -s",
                                                             old_o=bytes(range(256)) * 3)
        lib3.check_object(self, expected, o, names, out, "hello")
        _, boot_only = counted_session("bcc3_hello_boot_only", "b:")
        self.assertLessEqual(both - boot_only, lib3.BCC3_MAX_INSTRUCTIONS, "BCC3 share %d" % (both - boot_only))


if __name__ == "__main__":
    unittest.main()
