"""E2E: #stack and #overlay through the machine compiler and assembler (#367)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_bcc_corpus_lib as lib
import e2e_harness as h
import ftool_text


BASM_DISK = Path(h.SRC) / "basm.bdd"
ASMC = Path(h.SRC) / "bc81asmc" / "bc81asmc.py"

# Put #stack after main so the stub needs the whole module's directives.
SOURCES = {
    "root": b"""#code 0x4000
#link banked
word value();
word main() { return value(); }
#stack c123
#heap 0xf000
""",
    "banked": b"""#overlay 0x8000
word value() { return 42; }
""",
}
ASM = b"""#overlay 8000
#link runtime
.sect code
start: ret
#stack 0xc123
"""


class PlacementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.disk = shutil.copyfile(lib.WORK_DISK, self.folder / "work.bdd")

    def session(self, name, tools, commands):
        # Keep each pass's actual disc for the next pass, which deletes its input.
        saved = self.folder / (name + ".bdd")
        script = self.folder / "keys.txt"
        script.write_bytes((commands + "exit\n").encode("ascii"))
        out = h.run_session("placement_" + name, script, disks={"a": tools, "b": self.disk},
                            max_instructions=lib.SESSION_MAX_INSTRUCTIONS,
                            inspect=lambda paths: shutil.copyfile(paths["b"], saved))
        self.disk = saved
        return out

    def compare(self, tool, mode, source, ext):
        subprocess.run([sys.executable, tool, mode, source], cwd=self.folder,
                       stdin=subprocess.DEVNULL, check=True, timeout=300)
        path = (self.folder / source).with_suffix("." + ext)
        expected = path.read_bytes()
        actual = h.read_file(self.disk, path.name.upper())[1]
        self.assertEqual(expected + bytes(-len(expected) % h.SECTOR_SIZE), actual, path.name)

    def test_compiler_passes_match_host(self):
        for name, data in SOURCES.items():
            (self.folder / (name + ".b")).write_bytes(data)
            h.disc_put(self.disk, name.upper() + ".B", ftool_text.encode_text(data)[0], attributes=lib.ATTR_RW)
        for tool, mode, ext in (("bcc", "--tok", "tok"), ("bcc2", "--ir", "ir"), ("bcc3", "--obj", "o")):
            commands = "".join(f"{tool} b:{name} -s\n" for name in SOURCES)
            out = self.session(tool, lib.BCC_DISK, commands)
            self.assertNotIn(b"error", out)
            for name in SOURCES:
                with self.subTest(tool=tool, module=name):
                    self.compare(lib.BC, mode, name + ".b", ext)

    def test_assembler_object_matches_host(self):
        (self.folder / "placed.basm").write_bytes(ASM)
        h.disc_put(self.disk, "PLACED.BAS", ASM, attributes=lib.ATTR_RW)
        out = self.session("basm", BASM_DISK, "basm b:placed\nbasm2 b:placed\n")
        self.assertNotIn(b"error", out)
        self.compare(ASMC, "--obj", "placed.basm", "o")

    def test_bcc3_and_bofw_reject_kind_five(self):
        # IR v1 and BAI streams with an ADDR of kind 5 followed by END.
        h.disc_put(self.disk, "BAD.IR", b"I\x01\x04\x05\x00\x80\x00", attributes=lib.ATTR_RW)
        h.disc_put(self.disk, "BAD.BAI", b"\x01\x0bBAD     BAS\x05\x03\x05\x00\x80\x04\x00",
                   attributes=lib.ATTR_RW)
        for tool, disk, message in (("bcc3", lib.BCC_DISK, b"unknown ADDR kind"),
                                    ("basm2", BASM_DISK, b"bad ADDR kind")):
            command = "bcc3 b:bad -s\n" if tool == "bcc3" else "basm2 b:bad\n"
            out = self.session("bad_" + tool, disk, command)
            self.assertIn(message, out)
            self.assertNotIn("BAD.O", [e.name + "." + e.ext for e in h.read_catalog(self.disk)])


if __name__ == "__main__":
    unittest.main()
