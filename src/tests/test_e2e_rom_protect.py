"""E2E: normal bdos + bcOS sessions produce zero ROM write-protection warnings or stops (#36)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

SESSION_BDOS = "\n".join([
    "ls",
    "cat -c test.b",
    "cp test.b copy.b",
    "cat -c copy.b",
    "rm copy.b",
    "b:",
    "ls",
    "texted",
    "i 10 10",
    "hello rom protect",
    "",
    "p 0 65535",
    "s note.txt",
    "q",
    "cat -c note.txt",
    "exit",
]) + "\n"

SESSION_BCOS_RETURN = "ls\nbcos\nh\nd 0000 0010\nq\n"


def run_protected(script_text, rom_path, *extra_args):
    with tempfile.TemporaryDirectory(prefix="bc64_e2e_romprot_") as tmp:
        disk_a = os.path.join(tmp, "os.bdd")
        disk_b = os.path.join(tmp, "utils.bdd")
        shutil.copyfile(h.OS_DISK, disk_a)
        shutil.copyfile(h.UTILS_DISK, disk_b)
        inp = os.path.join(tmp, "keys.txt")
        out = os.path.join(tmp, "out.txt")
        with open(inp, "w", encoding="ascii", newline="\n") as handle:
            handle.write(script_text)
        cmd = [
            sys.executable, h.BC64_PY, rom_path,
            "--disk-a", disk_a, "--disk-b", disk_b,
            "--input", inp, "--output", out,
            "--max-instructions", "50000000",
            *h.machine_args(),
            *extra_args,
        ]
        result = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        output = h.read_bytes(out) if os.path.exists(out) else b""
        return result.returncode, output, result.stderr


class RomProtectE2ETests(unittest.TestCase):
    def test_bdos_session_with_ls_cat_cp_texted_produces_no_warnings_or_stops(self):
        rc_off, out_off, err_off = run_protected(SESSION_BDOS, h.ROM)
        self.assertEqual(rc_off, 0, err_off)
        self.assertEqual(err_off, b"")
        # Verify each guest command actually succeeded (not just echoed input).
        self.assertIn(b"printing A:TEST    B   with options 10...", out_off)
        self.assertIn(b"printing A:COPY    B   with options 10...", out_off)
        self.assertIn(b"10 first line !ln", out_off)
        self.assertIn(b"TextEd", out_off)
        self.assertIn(b"10 hello rom protect", out_off)
        self.assertIn(b"printing B:NOTE    TXT with options 10...", out_off)
        self.assertIn(b"Bye!", out_off)
        self.assertIn(b"bye!", out_off)
        lowered = out_off.lower()
        for bad in (b"error", b"not found", b"unknown"):
            self.assertNotIn(bad, lowered)

        for mode in ("warn", "stop"):
            with self.subTest(mode=mode):
                rc, out, err = run_protected(SESSION_BDOS, h.ROM, "--protect-rom=" + mode)
                self.assertEqual(rc, 0, err)
                self.assertEqual(err, b"")
                self.assertEqual(out, out_off)

        # Without a sibling .map file, DEFAULT_ROM_RANGES also produces zero warnings or stops.
        with tempfile.TemporaryDirectory(prefix="bc64_e2e_nomap_") as rom_tmp:
            standalone_rom = os.path.join(rom_tmp, "standalone.b81")
            shutil.copyfile(h.ROM, standalone_rom)
            rc, out, err = run_protected(SESSION_BDOS, standalone_rom, "--protect-rom=stop")
            self.assertEqual(rc, 0, err)
            self.assertEqual(err, b"")
            self.assertEqual(out, out_off)

    def test_bcos_command_restoring_fatal_slot_produces_no_stop(self):
        rc, out, err = run_protected(SESSION_BCOS_RETURN, h.ROM, "--protect-rom=stop")
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, b"")
        self.assertIn(b"type h for help", out)
        self.assertIn(b"commands:", out)
        self.assertIn(b"fatal error F0", out)


if __name__ == "__main__":
    unittest.main()
