"""The compiler disc (bcc.bdd) (src/bcc.bddmanifest -> bcc.bdd), the library headers on basm.bdd and work.bdd."""
import os
import subprocess
import tempfile
import unittest

import bof
import e2e_harness as h
import ftool_mkdisc as mk
import ftool_text
from tests.test_e2e_disc import _catalog_rows, check_disc_structure
from tests.test_e2e_utils_disc import _bytes_of

LIMIT = 50000000
FTOOL = os.path.join(h.SRC, "ftool")
BCC_MANIFEST = os.path.join(h.SRC, "bcc.bddmanifest")
BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
ASM_MANIFEST = os.path.join(h.SRC, "basm.bddmanifest")
ASM_DISK = os.path.join(h.SRC, "basm.bdd")
WORK_MANIFEST = os.path.join(h.SRC, "work.bddmanifest")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
HEADERS = ("STD", "STDIO", "STRINGS", "STDMEM", "BDOSTLS", "BDOSARGS", "BDOSH", "BDIOH", "RANDOM")
OBJECTS = ("STD", "STDA", "STDIO", "STDIOA", "STRINGS", "STRINGSA", "STDMEM", "STDMEMA", "BDOSTLS",
           "BDOSARGS", "BDOSH", "BDOSHA", "BDIOH", "RANDOM")


def _field(name):
    stem, _, ext = name.partition(".")
    return (stem.ljust(8) + ext.ljust(3)).encode("ascii")


def _file_bytes(image, name):
    return _bytes_of(image, _field(name))


class BccDiscStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.planned = mk.plan_disc(BCC_MANIFEST)
        cls.image = h.read_bytes(BCC_DISK)

    def test_bcc_bdd_matches_manifest(self):
        check_disc_structure(self.image, self.planned)

    def test_catalog_is_exactly_the_planned_list(self):
        expected = ["BOOTSECT.BIN", "DISC.CAT", "BDOS.SYS", "LS.PRG", "CP.PRG", "RM.PRG", "CAT.PRG", "TEXTED.PRG", "BLINK.PRG", "BCC.PRG", "BCC2.PRG", "BCC3.PRG",
                    "RUNTIME.O"] + ["%s.O" % n for n in OBJECTS] + ["%s.H" % n for n in HEADERS]
        names = [r[5] for r in _catalog_rows(self.image)]
        self.assertEqual([_field(n) for n in expected], names)

    def test_library_objects_and_headers_are_read_only(self):
        for name in ["RUNTIME.O"] + ["%s.O" % n for n in OBJECTS] + ["%s.H" % n for n in HEADERS]:
            row = [r for r in _catalog_rows(self.image) if r[5] == _field(name)][0]
            self.assertTrue(row[4] & mk.ATTRIBUTES["R"], name)
            self.assertFalse(row[4] & mk.ATTRIBUTES["W"], name)

    def test_boot_sector_and_system_bytes_equal_those_of_os_bdd(self):
        os_image = h.read_bytes(h.OS_DISK)
        for name in (b"BOOTSECTBIN", b"BDOS    SYS"):
            self.assertEqual(_bytes_of(os_image, name), _bytes_of(self.image, name), name)

    def test_every_header_on_bcc_and_basm_is_texted_equal_to_its_source(self):
        for disk in (BCC_DISK, ASM_DISK):
            image = h.read_bytes(disk)
            for stem in HEADERS:
                with open(os.path.join(h.SRC, "bdos", stem.lower() + ".h"), "rb") as handle:
                    source = handle.read()
                decoded = ftool_text.decode_text(_file_bytes(image, stem + ".H"))
                self.assertEqual(source.replace(b"\r\n", b"\n"), decoded, (disk, stem))

    def test_object_set_is_closed(self):
        on_disc = {}
        for row in _catalog_rows(self.image):
            name = row[5][:8].decode("ascii").strip()
            if row[5][8:] == b"O  ":
                on_disc[name] = _bytes_of(self.image, row[5])
        self.assertIn("RUNTIME", on_disc)
        for name, data in on_disc.items():
            for record in bof.read_records(data):
                if record.name == "NEED":
                    needed = record.fields["name"].upper()
                    self.assertIn(needed, on_disc, "%s needs %s" % (name, needed))

    def test_mkdisc_twice_is_byte_identical_and_equals_built_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            outputs = []
            for index in range(2):
                out = os.path.join(tmp, "bcc%d.bdd" % index)
                subprocess.run([FTOOL, "mkdisc", BCC_MANIFEST, out], cwd=h.SRC,
                               check=True, stdin=subprocess.DEVNULL, capture_output=True)
                outputs.append(h.read_bytes(out))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(self.image, outputs[0])


class WorkDiscTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.planned = mk.plan_disc(WORK_MANIFEST)
        cls.image = h.read_bytes(WORK_DISK)

    def test_work_bdd_matches_manifest(self):
        check_disc_structure(self.image, self.planned)

    def test_catalog_is_exactly_the_three_system_files(self):
        names = [r[5] for r in _catalog_rows(self.image)]
        self.assertEqual([_field(n) for n in ("BOOTSECT.BIN", "DISC.CAT", "BDOS.SYS")], names)

    def test_work_bdd_has_all_data_sectors_free(self):
        self.assertEqual(1856, mk.free_sectors_of_image(self.image))

    def test_boot_sector_and_system_bytes_equal_those_of_os_bdd(self):
        os_image = h.read_bytes(h.OS_DISK)
        for name in (b"BOOTSECTBIN", b"BDOS    SYS"):
            self.assertEqual(_bytes_of(os_image, name), _bytes_of(self.image, name), name)


class DevDiscSessionTests(unittest.TestCase):
    def test_bcc_disc_boots_and_ls_returns_to_the_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "bcc_boot.in.txt")
            with open(script, "w", newline="\n") as handle:
                handle.write("ls\nexit\n")
            out = h.run_session("bcc_boot", script, disks={"a": BCC_DISK}, max_instructions=LIMIT)
        h.assert_markers(out, [b"bDOS 1.1 shell", b"A>ls", b"TEXTED", b"A>exit", b"bye!"])


if __name__ == "__main__":
    unittest.main()
