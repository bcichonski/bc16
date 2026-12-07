"""E2E: BCC on helloworld (#106 T4, AC 1 and AC 4, area bcc64): identity with `bc --tok`, speed, usage."""
import os
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h


class BccHelloTests(unittest.TestCase):
    def test_helloworld_equals_bc_tok_within_12_million_instructions(self):
        # D5: boot, shell, bcc and exit together stay within the AC 4 limit.
        lib.check_identity(self, "hello", "helloworld.b", max_instructions=lib.BCC_MAX_INSTRUCTIONS)

    def test_helloworld_with_headers_only_on_a(self):
        lib.check_identity(self, "hello", "helloworld.b", headers_on_b=False)

    def test_old_tok_is_replaced(self):
        old = bytes(range(256)) * 3
        expected, tok, out, _ = lib.run_bcc("bcc_old_tok", "hello", "helloworld.b", old_tok=old)
        self.assertIn(b"ok", out)
        self.assertEqual(expected, tok[:len(expected)])
        self.assertEqual(bytes(len(tok) - len(expected)), tok[len(expected):])

    def test_no_argument_prints_usage_and_writes_nothing(self):
        found = {}

        def inspect(paths):
            found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]

        with tempfile.TemporaryDirectory() as tmp:
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc\nexit\n")
            out = h.run_session("bcc_usage", session, disks={"a": lib.BCC_DISK},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)
        self.assertIn(b"usage: bcc [d:]name", out)
        self.assertFalse([n for n in found["names"] if n.endswith(".TOK")])


if __name__ == "__main__":
    unittest.main()
