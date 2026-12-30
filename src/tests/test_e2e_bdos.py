"""End-to-end bdos shell scenarios on the headless emulator (built os.bdd, temp copy only)."""
import os
import re
import tempfile
import unittest
from pathlib import Path

import bcos_rom
import e2e_harness as h

# ~10x the measured need (about 2M instructions for a handful of commands).
LIMIT = 50000000
# Plain `ls` lines of the non-system files, derived from the manifest plan (not pinned numbers).
CATALOG_LINES = [h.ls_line(h.planned_entry(name)).encode("latin-1")
                 for name in ("HELLOWRD.PRG", "TEST.B")]
TEST_B_TEXT = [b"10 first line !ln", b"20 second line !ln"]


def run(scenario, inspect=None):
    """Run the scenario script on a temp copy of the built os.bdd; return the printer bytes."""
    return h.run_session(scenario, h.golden_path(scenario, "in"), disks={"a": h.OS_DISK},
                         max_instructions=LIMIT, inspect=inspect)


class BdosRomVersionTests(unittest.TestCase):
    VERSION_SLOT = 0x000c + 2 * 0x34

    def check_rejected(self, rom):
        out = h.run_session(self.id(), os.devnull, rom=rom,
                            disks={"a": h.OS_DISK}, max_instructions=1000000)
        self.assertEqual(out.count(b"booting from FDD"), 1)
        self.assertIn(b"\n\rbDOS needs bcOS 1.3 or newer, this ROM is older\n",
                      out)
        self.assertNotIn(b"bDOS 1.1 shell", out)
        self.assertNotIn(b"A>", out)

    def test_empty_version_slot_does_not_reboot(self):
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp, "empty.b81")
            image = bytearray(h.read_bytes(h.ROM))
            slot = self.VERSION_SLOT
            image[slot:slot + 2] = bytes(2)
            rom.write_bytes(image)
            self.check_rejected(rom)

    def test_version_call_reports_1_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            bcos_rom.copy_sources(tmp)
            source = Path(tmp, "bcosmon.basm")
            edited, count = re.subn(
                rb"(os_version:\s+mov cs, )0x\w+(\s+mov ci, )0x\w+",
                rb"\g<1>0x01\g<2>0x02", source.read_bytes())
            self.assertEqual(count, 1)
            source.write_bytes(edited)
            build = bcos_rom.build(tmp)
            self.assertTrue(build.ok, build.text)
            slot = self.VERSION_SLOT
            self.assertNotEqual(build.image[slot:slot + 2], bytes(2))
            self.check_rejected(Path(tmp, bcos_rom.ROM_NAME))


class BdosShellTests(unittest.TestCase):
    def check(self, scenario, markers, inspect=None):
        out = run(scenario, inspect)
        h.check_golden(h.golden_path(scenario), out, masks=h.DISC_MASKS, markers=markers,
                      scenario=scenario)
        return out

    def test_boot_prompt_and_exit(self):
        self.check("bdos_boot", [b"bDOS 1.1 shell", b"A>exit", b"bye!"])

    def test_ls_lists_catalog(self):
        self.check("bdos_ls", [b"A>ls"] + CATALOG_LINES + [b"ED catalog entries free"])

    def test_cat_prints_text_file(self):
        self.check("bdos_cat", [b"A>cat -c test.b"] + TEST_B_TEXT)

    def test_hellowrd_prints_greeting(self):
        self.check("bdos_hellowrd", [b"A>hellowrd", b"Hello world!"])

    def test_rm_removes_file_from_ls_and_catalog(self):
        seen = {}

        def inspect(paths):
            seen["names"] = [(e.name, e.ext) for e in h.read_catalog(paths["a"])]
            seen["before"] = [(e.name, e.ext) for e in h.read_catalog(h.OS_DISK)]

        out = self.check("bdos_rm", [b"A>rm test.b", b"A>ls", b"HELLOWRD.PRG"], inspect)
        self.assertNotIn(b"TEST    .B", out)
        self.assertIn(("TEST", "B"), seen["before"])
        self.assertNotIn(("TEST", "B"), seen["names"])
        self.assertEqual([n for n in seen["before"] if n != ("TEST", "B")], seen["names"])

    def test_error_paths(self):
        out = self.check("bdos_errors", [b"A>foo", b"A>cat -c nofile.txt", b"bye!"])
        self.assertEqual(2, out.count(b"error: E0 file not found"))

    def test_cp_then_cat_shows_same_text(self):
        out = run("bdos_cp")
        h.assert_markers(out, [b"A>cp test.b copy.b", b"A>cat -c copy.b"] + TEST_B_TEXT + [b"bye!"])
        copy = out.split(b"A>cat -c copy.b", 1)[1]
        for line in TEST_B_TEXT:
            self.assertIn(line, copy)


class BdosCpRegressionTests(unittest.TestCase):
    """Issue #73: cp must return to the prompt, create the copy and copy every byte."""

    def test_cp_same_drive_creates_identical_copy(self):
        seen = {}

        def inspect(paths):
            seen["catalog"] = h.read_catalog(paths["a"])
            seen["source"] = h.read_file(paths["a"], "TEST.B")
            seen["copy"] = h.read_file(paths["a"], "COPY.B")

        scenario = "bdos_cp_same_drive"
        out = run(scenario, inspect)
        h.check_golden(h.golden_path(scenario), out, masks=h.DISC_MASKS, scenario=scenario,
                       markers=[b"A>cp test.b copy.b", b"A>ls", b"COPY    .B", b"A>cat -c copy.b"]
                       + TEST_B_TEXT + [b"A>exit", b"bye!"])
        self.assertLess(out.index(b"A>cp test.b copy.b"), out.index(b"A>ls"))
        (src_entry, src_bytes), (copy_entry, copy_bytes) = seen["source"], seen["copy"]
        self.assertEqual(src_entry.length, copy_entry.length)
        self.assertEqual(src_bytes, copy_bytes)
        self.assertTrue(src_bytes.startswith(b"10 first line"))
        # cp drops the W attribute (nowritemask) and keeps the rest
        self.assertEqual(src_entry.attributes & ~0x02, copy_entry.attributes)
        original = h.read_catalog(h.OS_DISK)
        self.assertEqual(original, [e for e in seen["catalog"] if (e.name, e.ext) != ("COPY", "B")])

    def test_cp_to_other_drive_creates_identical_copy(self):
        seen = {}

        def inspect(paths):
            seen["a"] = h.read_catalog(paths["a"])
            seen["b"] = h.read_catalog(paths["b"])
            seen["source"] = h.read_file(paths["a"], "TEST.B")
            seen["copy"] = h.read_file(paths["b"], "COPY.B")

        scenario = "bdos_cp_cross_drive"
        out = h.run_session(scenario, h.golden_path(scenario, "in"),
                            disks={"a": h.OS_DISK, "b": h.OS_DISK},
                            max_instructions=LIMIT, inspect=inspect)
        h.check_golden(h.golden_path(scenario), out, masks=h.DISC_MASKS, scenario=scenario,
                       markers=[b"A>cp test.b b:copy.b", b"A>ls b:", b"COPY    .B",
                                b"A>cat -c b:copy.b"] + TEST_B_TEXT + [b"A>exit", b"bye!"])
        (src_entry, src_bytes), (copy_entry, copy_bytes) = seen["source"], seen["copy"]
        self.assertEqual(src_entry.length, copy_entry.length)
        self.assertEqual(src_bytes, copy_bytes)
        original = h.read_catalog(h.OS_DISK)
        self.assertEqual(original, seen["a"])
        self.assertNotIn(("COPY", "B"), [(e.name, e.ext) for e in seen["a"]])
        self.assertEqual(original, [e for e in seen["b"] if (e.name, e.ext) != ("COPY", "B")])

    def run_cp_session(self, lines, inspect=None, disks=None, limit=LIMIT):
        """Run a cp session on temporary discs, by default A=os.bdd and B=utils.bdd."""
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "bdos_cp_drive.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("\n".join(lines) + "\n")
            return h.run_session("bdos_cp_drive", script, inspect=inspect,
                                 disks=disks or {"a": h.OS_DISK, "b": h.UTILS_DISK}, max_instructions=limit)

    def test_cp_keeps_active_drive_a(self):
        """Issue #165: after any cp the shell is still on the drive that was active before it."""
        out = self.run_cp_session([
            "cp b:hellowrd.prg h2.prg", "ls",
            "cp b:hellowrd.prg a:h3.prg",
            "cp b:hellowrd.prg b:h4.prg",
            "cp test.b b:t.b",
            "cp b:nosuch.x y.x",
            "ls", "exit"])
        h.assert_markers(out, [b"A>cp b:hellowrd.prg h2.prg\n", b"A>ls\n", b"H2      .PRG",
                               b"A>cp b:hellowrd.prg a:h3.prg\n", b"A>cp b:hellowrd.prg b:h4.prg\n",
                               b"A>cp test.b b:t.b\n", b"A>cp b:nosuch.x y.x\n", b"A>exit", b"bye!"])
        self.assertEqual(0, out.count(b"B>"))
        self.assertIn(b"H3      .PRG", out)
        self.assertIn(b"error: E0 file not found", out)

    def test_cp_keeps_active_drive_b(self):
        out = self.run_cp_session(["b:", "cp a:test.b t.b", "ls", "exit"])
        h.assert_markers(out, [b"B>cp a:test.b t.b\n", b"B>ls\n", b"T       .B", b"B>exit", b"bye!"])
        self.assertEqual(0, out.count(b"A>cp"))

    def test_drive_only_targets_on_both_active_drives(self):
        """Issue #354: keep the source name, contents and active drive."""
        original = h.read_file(h.OS_DISK, "TEST.B")[1]
        names = [(e.name, e.ext) for e in h.read_catalog(h.OS_DISK)]

        def inspect(paths):
            for drive in ("a", "b"):
                self.assertCountEqual(names, [(e.name, e.ext) for e in h.read_catalog(paths[drive])])
                self.assertEqual(original, h.read_file(paths[drive], "TEST.B")[1])

        for active in ("A", "B"):
            with self.subTest(active=active):
                first = "cp test.b b:" if active == "A" else "cp a:test.b b:"
                commands = ["rm b:test.b", first, "rm a:test.b", "cp b:test.b a:", "exit"]
                out = self.run_cp_session((["b:"] if active == "B" else []) + commands, inspect,
                                          disks={"a": h.OS_DISK, "b": h.OS_DISK})
                h.assert_markers(out, [(active + ">" + cmd + "\n").encode() for cmd in commands])
                self.assertNotIn(b"error:", out)

    def test_existing_self_and_empty_names_leave_discs_unchanged(self):
        def inspect(paths):
            self.assertEqual(h.read_bytes(h.OS_DISK), h.read_bytes(paths["a"]))
            self.assertEqual(h.read_bytes(h.OS_DISK), h.read_bytes(paths["b"]))

        lines = ["cp test.b a:", "cp test.b b:", "cp test.b a:test.b",
                 "cp test.b b:.", "cp a:. b:", "exit"]
        out = self.run_cp_session(lines, inspect, disks={"a": h.OS_DISK, "b": h.OS_DISK})
        self.assertEqual(out.count(b"file already exists"), 3)
        self.assertEqual(out.count(b"missing file name"), 2)
        h.assert_markers(out, [b"A>" + line.encode() for line in lines])

    def test_unformatted_destination_then_format_and_copy(self):
        def inspect_blank(paths):
            self.assertFalse(any(h.read_bytes(paths["b"])))

        def inspect_formatted(paths):
            self.assertEqual(h.read_file(h.OS_DISK, "TEST.B")[1], h.read_file(paths["b"], "TEST.B")[1])

        # Without a disk B the harness mounts an all-zero image.
        command = "cp a:test.b b:test.b"
        out = self.run_cp_session([command, "exit"], inspect_blank, disks={"a": h.OS_DISK})
        self.assertIn(b"not formatted", out)

        out = self.run_cp_session(["format b:", "y", command, "exit"], inspect_formatted,
                                  disks={"a": h.OS_DISK}, limit=400000000)
        h.assert_markers(out, [b"A>format b:", b"A>cp a:test.b b:test.b", b"A>exit"])
        self.assertNotIn(b"error:", out)


class OsDiscHasNoTextEdTests(unittest.TestCase):
    def test_os_catalog_has_no_texted(self):
        names = {(e.name, e.ext) for e in h.read_catalog(h.OS_DISK)}
        self.assertNotIn(("TEXTED", "PRG"), names)

    def test_texted_command_not_found_with_only_os_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "bdos_no_texted.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("texted\nexit\n")
            out = h.run_session("bdos_no_texted", script, disks={"a": h.OS_DISK}, max_instructions=LIMIT)
        h.assert_markers(out, [b"A>texted", b"error: E0 file not found", b"bye!"])


if __name__ == "__main__":
    unittest.main()
