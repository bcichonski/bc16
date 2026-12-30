"""E2E: BCC and bc --tok agree across PRE collisions and redefinitions (#249, area bcc64)."""
from itertools import permutations
import os
import shutil
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h
import ftool_text


def collision_source():
    # Two chains of anagrams. Appending Pp adds 192, so each prefix and
    # its longer name share a chain. AADD and ABDE miss on those chains.
    names = ["N_" + "".join(p) for letters in ("ABCD", "ABCF") for p in permutations(letters)]
    names.extend(["N_ABCDPp", "N_ABCFPp"])
    lines = [f"#define {name} {i}" for i, name in enumerate(names, 1)]
    probes = names + ["N_AADD", "N_ABDE", "N_ABCDPpPp"]
    uses = ["x <- " + " + ".join(probes[i:i + 5]) + ";" for i in range(0, len(probes), 5)]
    lines.extend(uses)
    # Replace the last, first and middle entries, change the middle name
    # again, then repeat its value silently. Probe all chains after each move.
    for name, value in ((names[-1], 800), (names[0], 91), (names[25], 1234),
                        (names[25], 7), (names[25], 7)):
        lines.append(f"#define {name} {value}")
        lines.extend(uses)
    return ("\n".join(lines) + "\n").encode("ascii")


class PreHashTests(unittest.TestCase):
    def test_collisions_and_redefinitions_equal_bc_tok(self):
        sources = {"chains": collision_source(), "empty": b"x <- N_ABCD + N_ABCFPp;\n"}
        actual = {}

        def inspect(paths):
            for name in sources:
                actual[name] = h.read_file(paths["b"], name.upper() + ".TOK")[1]

        with tempfile.TemporaryDirectory() as tmp:
            disk = os.path.join(tmp, "b.bdd")
            shutil.copyfile(lib.WORK_DISK, disk)
            expected = {}
            for name, data in sources.items():
                main = name + ".b"
                expected[name] = lib.host_tok(os.path.join(tmp, name), {main: data}, main)
                h.disc_put(disk, main.upper(), ftool_text.encode_text(data)[0], attributes=lib.ATTR_RW)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"bcc b:chains -s\nbcc b:empty -s\nexit\n")
            out = h.run_session("pre_hash", session, disks={"a": lib.BCC_DISK, "b": disk},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect)

        self.assertNotIn(b": error:", out)
        warnings = [line.split(b"warning: ")[1] for line in out.splitlines() if b"warning: " in line]
        self.assertEqual([b"redefined: N_ABCFPp", b"redefined: N_ABCD",
                          b"redefined: N_ABFC", b"redefined: N_ABFC"], warnings)
        for name, tok in expected.items():
            with self.subTest(name=name):
                self.assertEqual(tok, actual[name][:len(tok)])
                self.assertEqual(bytes(len(actual[name]) - len(tok)), actual[name][len(tok):])


if __name__ == "__main__":
    unittest.main()
