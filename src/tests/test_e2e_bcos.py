"""End-to-end scenarios of the bcOS monitor on the headless emulator (--no-floppy).

Scripts and goldens live in bc64/testdata/e2e/ (bcos_*.in.txt, bcos_*.golden.txt).
Regenerate goldens with BC64_UPDATE_GOLDEN=1, then inspect the diff by eye.
`q` and a bad-argument command followed by more commands end the session (exit 0): `q` via a bcOS
fatal error and KIL, a bad-argument command via an empty-stack RET. So scripts use them only as the last command.
"""
import os
import unittest

import e2e_harness as h

# about 10x the measured need (the scenarios take well under 1M instructions)
LIMIT = 20000000


class BcosMonitorTests(unittest.TestCase):
    def run_scenario(self, scenario, **kwargs):
        return h.run_session(scenario, h.golden_path(scenario, "in"), no_floppy=True,
                             max_instructions=LIMIT, **kwargs)

    def test_boot_and_unknown_command(self):
        out = self.run_scenario("bcos_unknown")
        h.check_golden(h.golden_path("bcos_unknown"), out, scenario="bcos_unknown",
                       markers=[b"bcOS 1.2", b"type h for help", b"> z", b"error 01"])

    def test_dump_write_print(self):
        out = self.run_scenario("bcos_dump_write_print")
        h.check_golden(h.golden_path("bcos_dump_write_print"), out, scenario="bcos_dump_write_print",
                       markers=[b"> d 0000 0010", b"2000 68 65 6C 6C 6F", b"> p 2000 0005",
                                b"2000 hello"])

    # `l 3000` still prints "load 3000 for 2000": bcOS reads the saved address as the length (bug
    # #239). It loads the 5 bytes, then the tape ends and `l` stops with "load error bad data"
    # (the emulator no longer crashes at the tape end, #62). No golden is committed, because the
    # output is still wrong; only markers are asserted.
    def test_tape_round_trip(self):
        out = self.run_scenario("bcos_tape", tape_dir=True)
        h.assert_markers(out, [b"> s 2000 0005 hello.txt", b"> l 3000", b"> p 3000 0005",
                               b"3000 hello"])

    def test_exec_run_exe_and_save(self):
        # `x` enters two tiny programs that each store a marker byte (the first at 2100, the second
        # at 2101). `r` and `e` run them and return to the prompt; `s` writes a non-empty tape
        # file. `l` is left out.
        tapes = {}

        def inspect(paths):
            for name in os.listdir(paths["tape"]):
                with open(os.path.join(paths["tape"], name), "rb") as f:
                    tapes[name] = f.read()

        out = self.run_scenario("bcos_exec_save", tape_dir=True, inspect=inspect)
        h.check_golden(h.golden_path("bcos_exec_save"), out, scenario="bcos_exec_save",
                       markers=[b"> r 2000", b"> e 2020", b"> s 2100 0002 mark.bin"])
        # marker bytes appear only after the matching run, and the prompt is back after each
        self.assertIn(b"2100 00 00", out)
        self.assertIn(b"2100 5A 00", out)
        self.assertIn(b"2100 5A 6B", out)
        self.assertTrue(any(len(data) > 0 for data in tapes.values()), tapes)

    def test_load_past_end_of_tape_reports_bad_data(self):
        # a tape whose header announces 0x20 bytes but holds 3: `l` reaches the end of the tape,
        # reports the error, and the monitor keeps working
        header = bytes([0xFF, 0x00, 0xFF, 0x00, 0xBC, 0x05, 0x30, 0x00, 0x00, 0x20, 0x00]) \
            + b"short.bin".ljust(13, b"\x00")
        raw = header + b"abc"
        tape = b"".join(bytes((byte >> bit) & 1 for bit in range(8)) for byte in raw)
        out = self.run_scenario("bcos_tape_end", tapes={"short.btap": tape})
        h.assert_markers(out, [b"> l", b"load error bad data", b"load 3000 for 0020 short.bin", b"> p 3000 0002", b"3000 ab"])
        self.assertNotIn(b"Traceback", out)

    def test_quit_ends_session_cleanly(self):
        out = self.run_scenario("bcos_quit")
        h.check_golden(h.golden_path("bcos_quit"), out, scenario="bcos_quit",
                       markers=[b"bcOS 1.2", b"> q", b"fatal error F0"])

    def test_bad_argument_ends_session_cleanly(self):
        out = self.run_scenario("bcos_bad_arg")
        h.check_golden(h.golden_path("bcos_bad_arg"), out, scenario="bcos_bad_arg",
                       markers=[b"bcOS 1.2", b"> d 00", b"error 03"])
        self.assertNotIn(b"> d 0000 0010", out)


if __name__ == "__main__":
    unittest.main()
