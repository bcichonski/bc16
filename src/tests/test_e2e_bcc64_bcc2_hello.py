"""E2E: BCC2 on helloworld (#107 T3, AC 1 and AC 4, area bcc64): the chain bcc then bcc2, speed, an old .IR."""
import os
import tempfile
import unittest

import e2e_bcc2_lib as lib2
import e2e_bcc_corpus_lib as lib
import e2e_harness as h

LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e_count_launcher.py")


def counted_session(scenario, command, **kwargs):
    """run_bcc2 of the helloworld chain with the instruction counter; returns (result tuple, instructions)."""
    with tempfile.TemporaryDirectory() as tmp:
        count_file = os.path.join(tmp, "count.txt")
        sources = lib2.corpus_sources("hello", "helloworld.b")
        result = lib2.run_bcc2(scenario, "hello", sources, "hello.b", chain=True, command=command,
                               launcher=LAUNCHER, extra_env={"BC64_TEST_COUNT_FILE": count_file}, **kwargs)
        with open(count_file) as handle:
            return result, int(handle.read())


class Bcc2HelloTests(unittest.TestCase):
    def test_helloworld_chain_equals_bc_ir_within_10_million_instructions(self):
        # D6: BCC2's share = the session `bcc` + `bcc2` minus the same session without `bcc2`.
        (expected, ir, names, out, _), both = counted_session(
            "bcc2_hello_chain", "bcc b:hello\nbcc2 b:hello")
        lib2.check_ir(self, expected, ir, names, out, "hello")
        self.assertNotIn("HELLO.TOK", names)
        _, bcc_only = counted_session("bcc2_hello_bcc_only", "bcc b:hello")
        self.assertLessEqual(both - bcc_only, lib2.BCC2_MAX_INSTRUCTIONS, "BCC2 share %d" % (both - bcc_only))

    def test_old_ir_is_replaced(self):
        old = bytes(range(256)) * 3
        expected, ir, names, out, _ = lib2.run_bcc2(
            "bcc2_old_ir", "hello", lib2.corpus_sources("hello", "helloworld.b"), "hello.b", old_ir=old)
        lib2.check_ir(self, expected, ir, names, out, "hello")


if __name__ == "__main__":
    unittest.main()
