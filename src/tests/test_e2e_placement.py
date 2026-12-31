"""Host-linked B stack and code placement on a booted bc128 (#367)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bc81asmc.bc81asmc_listing import read_map
import e2e_harness as h
from tests.test_e2e_bank import HEADER, PROBE
from tests.test_e2e_bdos_chain import build

SRC = Path(h.SRC)

# Name the assembly implementations directly so they precede HIGH even
# though BANK and STD normally bring them in transitively.
LARGE = """#code 0x4000
#stack 0xc000
#heap 0xe000
#include bank.b
#include std.b
#include stdio.b
#link banka
#link stda
#link high
word high()

byte main()
{
    word before;
    word after;
    word saved;
    word mapped;
    byte first;
    byte last;
    byte pattern;
    before <- high();
    saved <- bank_get();
    pattern <- 0xa5;
    bank_map(2, 6);
    mfill(BANK_WINDOW, BANK_SIZE, pattern);
    first <- peek8(BANK_WINDOW);
    last <- peek8(BANK_WINDOW + BANK_SIZE - 1);
    mapped <- bank_get();
    bank_restore(saved);
    after <- high();
    printf("frames %w %w%n", before, after);
    printf("data %w %x %x %x restored %w%n", mapped, pattern, first, last,
        bank_get());
    return 0;
}
"""

# Keep the padding in the same section as the function. Return the live
# frame address so the output checks the entry stub as well as the map.
HIGH = """.global F_high
.sect F_high
""" + (".db '" + "x" * 64 + "'\n") * 256 + """F_high:
    mov csci, [xsxi+0x00]
    ret
"""

OVERLAYS = {
    "four": """#overlay 0x8000
word callfive(word x)

word four(word x)
{
    return callfive(x + 1) + x;
}
""",
    "five": """#overlay 0x8000
word five(word x)
{
    return x + 0x5000;
}
""",
    "three": """#overlay 0xd000
word three(word x)
{
    return x + 0x3000;
}
""",
}

ROOT = HEADER + """
#link four
#link five
#link three
word four(word x)
word five(word x)
word three(word x)

byte load(word name, word addr, byte sectors)
{
    byte handle;
    byte count;
    handle <- bdio_fbinopenr(name, 0);
    if(handle >= 0xe0) { return 0; }
    count <- bdio_fbinread(handle, addr, sectors);
    bdio_fclose(handle);
    return count = sectors;
}

byte loadall()
{
    word saved;
    byte ok;
    saved <- bank_get();
    bank_map(2, 4);
    ok <- load("FOUR    OVR", BANK_WINDOW, 1);
    bank_map(2, 5);
    ok <- ok && load("FIVE    OVR", BANK_WINDOW, 1);
    bank_restore(saved);
    return ok && load("THREE   OVR", 0xd000, 1);
}

word callfive(word x)
{
    word saved;
    word result;
    saved <- bank_get();
    bank_map(2, 5);
    result <- five(x);
    bank_restore(saved);
    printf("five %w map %w%n", result, bank_get());
    return result;
}

byte main()
{
    word saved;
    word result;
    if(!loadall()) { putsnl("load failed"); return 1; }
    callfive(7);
    saved <- bank_get();
    bank_map(2, 4);
    result <- four(10);
    bank_restore(saved);
    printf("four %w map %w%n", result, bank_get());
    result <- three(9);
    printf("three %w map %w%n", result, bank_get());
    return 0;
}
"""


def host_link(folder, name, sources):
    """Build the fixture objects and maps together in a temporary directory."""
    for pattern in ("*.h", "*.o"):
        for lib in (SRC / "bdos").glob(pattern):
            shutil.copy(lib, folder)
    shutil.copy(SRC / "bc/runtime.o", folder)

    def run(*args):
        result = subprocess.run([sys.executable, *args], cwd=folder,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=300)
        if result.returncode:
            raise AssertionError((result.stdout + result.stderr).decode("latin-1"))

    for filename, source in sources.items():
        (folder / filename).write_text(source, encoding="ascii")
        tool = "bc/bc.py" if filename.endswith(".b") else "bc81asmc/bc81asmc.py"
        run(SRC / tool, "--obj", filename)
    run(SRC / "blink.py", name, "--lib", folder, "--map", name + ".map")
    return (folder / (name + ".prg")).read_bytes()


def symbols(folder, name):
    return read_map((folder / (name + ".map")).read_text(encoding="ascii"))


class PlacementTests(unittest.TestCase):
    def run_program(self, folder, name, image, overlays=()):
        disk = shutil.copyfile(h.OS_DISK, folder / "placement.bdd")
        h.disc_put(disk, name.upper() + ".PRG", image)
        for stem in overlays:
            data = (folder / (stem + ".ovr")).read_bytes()
            self.assertLessEqual(len(data), h.SECTOR_SIZE, stem)
            h.disc_put(disk, stem.upper() + ".OVR", data, attributes=3)
        h.disc_put(disk, "PROBE.PRG", build(folder, "probe", HEADER + PROBE))
        keys = folder / "keys.txt"
        keys.write_text(name + "\nprobe\nexit\n", encoding="ascii")
        out = h.run_session(name, keys, disks={"a": disk}, max_instructions=15000000)
        return out.decode("latin-1").replace("\r", "")

    def check_fixed(self, root, *functions):
        for name in ("main", "bank_map", "bank_restore", "bank_get", *functions):
            self.assertLess(root.value_of("F_" + name), 0x8000, name)

    def test_stack_above_large_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            image = host_link(folder, "large", {"large.b": LARGE, "high.basm": HIGH})
            root = symbols(folder, "large")
            self.check_fixed(root, "peek8", "mfill")
            self.assertGreater(len(image), 0x4000)
            self.assertGreater(root.value_of("F_high"), 0x8000)
            self.assertLess(root.end, 0xc000)
            self.assertEqual(root.value_of("__stack"), 0xc000)
            self.assertGreater(root.value_of("__heap"), 0xc000)
            text = self.run_program(folder, "large", image)
        self.assertRegex(text, r"frames (C[0-9A-F]{3}) \1\n"
                         r"data 0163 A5 A5 A5 restored 0123\s+A>probe[.\s]+entry 0123")

    def test_overlay_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            sources = {stem + ".b": body for stem, body in OVERLAYS.items()}
            sources["calls.b"] = ROOT
            image = host_link(folder, "calls", sources)
            self.check_fixed(symbols(folder, "calls"), "loadall", "callfive")
            for name, addr in (("four", 0x8000), ("five", 0x8000), ("three", 0xd000)):
                self.assertEqual(symbols(folder, name).value_of("F_" + name), addr)
            text = self.run_program(folder, "calls", image, OVERLAYS)
        self.assertRegex(text, r"five 5007 map 0123\nfive 500B map 0143\n"
                         r"four 5015 map 0123\nthree 3009 map 0123\s+"
                         r"A>probe[.\s]+entry 0123")
