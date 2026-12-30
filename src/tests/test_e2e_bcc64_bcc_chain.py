"""E2E: where the BCC chain stops, as seen at the prompt and on drive B (#132)."""
from pathlib import Path
import shutil
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h
import ftool_text

LAUNCHER = Path(__file__).resolve().with_name("e2e_fail_write_launcher.py")
PROGRAM = b"#code 0x6000\n#heap 0xf000\nbyte main() { return 0; }\n"


class BccChainTests(unittest.TestCase):
    def session(self, scenario, files, keys, prompts, expected, fail_sector=None):
        """Check all prompt lines (including queued exit) and all non-system files on B."""
        catalog = {}

        def inspect(paths):
            for entry in h.read_catalog(paths["b"]):
                catalog[entry.name + "." + entry.ext] = entry

        with tempfile.TemporaryDirectory() as tmp:
            disk = shutil.copyfile(lib.WORK_DISK, Path(tmp) / "b.bdd")
            system = {e.name + "." + e.ext for e in h.read_catalog(disk)}
            for name, data in files.items():
                if name.endswith(".B"):
                    data = ftool_text.encode_text(data)[0]
                h.disc_put(disk, name, data, attributes=lib.ATTR_RW)
            script = Path(tmp) / "keys.txt"
            script.write_bytes((keys + "\nexit\n").encode("ascii"))
            kwargs = {}
            if fail_sector is not None:
                kwargs = {"launcher": LAUNCHER, "extra_env": {"BC64_TEST_FAIL_SECTOR": str(fail_sector)}}
            out = h.run_session(scenario, script, disks={"a": lib.BCC_DISK, "b": disk},
                                max_instructions=lib.SESSION_MAX_INSTRUCTIONS, inspect=inspect, **kwargs)

        lines = out.decode("latin-1").splitlines()
        self.assertEqual(prompts, [line for line in lines if line.startswith(("A>", "B>"))], h._tail(out))
        self.assertEqual(expected, catalog.keys() - system, h._tail(out))
        return out, catalog

    def test_errors_stop_at_the_failing_pass_and_keep_its_input(self):
        files = {"LEX.B": b"@\n", "UNDECL.B": b"byte main() { return y; }\n",
                 "BROKEN.IR": b"invalid header",
                 "UNDEF.B": b"#code 0x6000\n#heap 0xf000\nbyte missing();\nbyte main() { return missing(); }\n"}
        out, _ = self.session(
            "bcc_chain_errors", files, "bcc b:lex\nbcc b:undecl\nbcc3 b:broken\nbcc b:undef",
            ["A>bcc b:lex", "A>bcc b:undecl", "A>bcc2 B:UNDECL", "A>bcc3 b:broken",
             "A>bcc b:undef", "A>bcc2 B:UNDEF", "A>bcc3 B:UNDEF", "A>blink B:UNDEF", "A>exit"],
            set(files) | {"UNDECL.TOK", "UNDEF.O"})
        h.assert_markers(out, [b"A>bcc b:lex", b"LEX.B:10: error: character starts no token",
                               b"A>bcc2 B:UNDECL", b"UNDECL.B:10: error: undeclared variable y",
                               b"A>bcc3 b:broken", b"BROKEN.IR: error: not an IR file of version 1",
                               b"A>blink B:UNDEF", b"blink: error: undefined symbol F_missing", b"A>exit"])

    def test_single_pass_and_failed_last_tok_write(self):
        files = {"HELLO.B": PROGRAM}
        out, catalog = self.session("bcc_chain_single", files, "bcc b:hello -s",
                                    ["A>bcc b:hello -s", "A>exit"], {"HELLO.B", "HELLO.TOK"})
        self.assertIn(b"ok", out.splitlines())
        tok = catalog["HELLO.TOK"]
        last = tok.track * h.SECTORS_PER_TRACK + tok.sector + tok.length - 1
        out, _ = self.session("bcc_chain_close", files, "bcc b:hello",
                              ["A>bcc b:hello", "A>exit"], {"HELLO.B"}, fail_sector=last)
        h.assert_markers(out, [b"A>bcc b:hello", b"error: cannot close file", b"A>exit"])
        self.assertNotIn(b"ok", out.splitlines())

    def test_compile_only_then_manual_bcc2_links_another_program(self):
        out, _ = self.session(
            "bcc_chain_switches", {"MOD.B": PROGRAM, "NEXT.B": PROGRAM},
            "b:\nbcc mod -c\nbcc next -s\nbcc2 next",
            ["A>b:", "B>bcc mod -c", "B>bcc2 B:MOD -c", "B>bcc3 B:MOD -c",
             "B>bcc next -s", "B>bcc2 next", "B>bcc3 B:NEXT", "B>blink B:NEXT", "B>exit"],
            {"MOD.B", "MOD.O", "NEXT.B", "NEXT.O", "NEXT.PRG"})
        self.assertNotIn(b"error", out)
        self.assertIn(b"blink: NEXT -> NEXT.PRG", out)

    def test_longer_words_are_not_switches(self):
        for name, word in (("ONE", "-silent"), ("TWO", "-cx")):
            with self.subTest(word=word):
                typed = f"bcc b:{name.lower()} {word}"
                out, _ = self.session(
                    "bcc_chain_unknown_" + name.lower(), {name + ".B": PROGRAM}, typed,
                    ["A>" + typed] + [f"A>{command} B:{name}" for command in ("bcc2", "bcc3", "blink")]
                    + ["A>exit"], {name + ".B", name + ".O", name + ".PRG"})
                self.assertNotIn(b"error", out)
                self.assertIn(f"blink: {name} -> {name}.PRG".encode("ascii"), out)

    def test_switches_followed_by_another_word(self):
        out, _ = self.session(
            "bcc_chain_switch_word", {"MOD.B": PROGRAM, "NEXT.B": PROGRAM},
            "bcc b:mod -c more\nbcc b:next -s more",
            ["A>bcc b:mod -c more", "A>bcc2 B:MOD -c", "A>bcc3 B:MOD -c", "A>bcc b:next -s more", "A>exit"],
            {"MOD.B", "MOD.O", "NEXT.B", "NEXT.TOK"})
        self.assertNotIn(b"error", out)

    def test_full_chain_preserves_active_drive(self):
        for drive, keys, start in (("A", "bcc b:hello", ["A>bcc b:hello"]),
                                   ("B", "b:\nbcc hello", ["A>b:", "B>bcc hello"])):
            with self.subTest(drive=drive):
                prompts = start + [drive + ">" + command for command in
                                   ("bcc2 B:HELLO", "bcc3 B:HELLO", "blink B:HELLO", "exit")]
                out, _ = self.session("bcc_chain_" + drive, {"HELLO.B": PROGRAM}, keys, prompts,
                                      {"HELLO.B", "HELLO.O", "HELLO.PRG"})
                self.assertNotIn(b"error", out)
                self.assertIn(b"blink: HELLO -> HELLO.PRG", out)


if __name__ == "__main__":
    unittest.main()
