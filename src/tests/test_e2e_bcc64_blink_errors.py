"""E2E: the errors of BLINK, the linker on the BC64 (#105 T2, area bcc64).

A = bcc.bdd (BLINK.PRG, RUNTIME.O), B = a copy of work.bdd with tiny objects built on the host with
`bc81asmc --obj`. Each `blink X` must print a `blink: error: ...` line naming the symbol, module or file, and leave
no X.PRG on B: the catalog after the session equals the one before. Each case is checked with blink.py first, so the
objects really carry the error the test expects (blink.py is the specification, G17).

- an existing EX.PRG is refused and its bytes are unchanged (BLINK never touches a file it did not create);
- disc full: the free sectors of B are gaps of GAP sectors with more free sectors in all than DF.PRG needs, so the
  gap bdio_fcreate chooses is too small; the empty DF.PRG it created is deleted again;
- a relative jump (jmr) to a label in another section that the layout puts out of range is found before writing;
- program too big (two objects of 16.5 KB) is a module of its own case, the slowest one.
bdio prints a progress dot every 8 sectors, so the lines are found by pattern.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import blink
import bof
import e2e_harness as h

BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
ASM = os.path.join(h.SRC, "bc81asmc", "bc81asmc.py")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
MAX_INSTRUCTIONS = 900000000
DISC_SECTORS = h.TRACKS * h.SECTORS_PER_TRACK
GAP = 8
OLD_PRG = bytes(range(256)) * 2
MAIN = ".global F_main\n.sect F_main\nF_main:\n                ret\n"


def zeros(n):
    """n zero bytes as .db lines of 16."""
    lines = []
    while n > 0:
        k = min(n, 16)
        lines.append("                .db " + ", ".join(["0x00"] * k) + "\n")
        n -= k
    return "".join(lines)


SOURCES = {
    "dup": "#link dup2\n" + MAIN + ".global twice\n.sect twice\ntwice:\n                ret\n",
    "dup2": ".global twice\n.sect twice\ntwice:\n                ret\n",
    "undef": ".extern nowhere\n.global F_main\n.sect F_main\nF_main:\n                cal :nowhere\n"
             "                ret\n",
    "conf": "#link conf2\n#heap 0xc000\n" + MAIN,
    "conf2": "#heap 0xd000\n.global other\n.sect other\nother:\n                ret\n",
    "heap": "#heap 0x4010\n.global F_main\n.sect F_main\nF_main:\n" + zeros(32) + "                ret\n",
    "climit": "#codelimit 0x4010\n.global F_main\n.sect F_main\nF_main:\n" + zeros(32) + "                ret\n",
    "rel": ".global F_main\n.sect F_main\nF_main:\n                xor a\n                jmr z, :far\n"
           "                ret\n.sect away\n" + zeros(200) + "far:\n                ret\n",
    "ex": MAIN,
    "df": MAIN + zeros(1200),
    "big": "#link big2\n.extern half\n.global F_main\n.sect F_main\nF_main:\n                cal :half\n"
           + zeros(16500) + "                ret\n",
    "big2": ".global half\n.sect half\nhalf:\n" + zeros(16500) + "                ret\n",
}

# the error blink.py reports for each main module (None: a clean link), and the pattern BLINK's line must match
EXPECTED = {
    "dup": ("duplicate symbol twice", rb"blink: error: duplicate symbol twice: defined by module DUP and module DUP2"),
    "undef": ("undefined symbol nowhere", rb"blink: error: undefined symbol nowhere \(used by module UNDEF\)"),
    "conf": ("conflicting #heap", rb"blink: error: conflicting #heap: C000 in module CONF, D000 in module CONF2"),
    "heap": ("reaches #heap", rb"blink: error: image end 4068 reaches #heap 4010"),
    "climit": ("reaches #codelimit", rb"blink: error: image end 4068 reaches #codelimit 4010"),
    "rel": ("relative jump to REL label 0 out of range",
            rb"blink: error: relative jump to REL label 0 out of range \(used by module REL\)"),
    "ex": (None, rb"blink: error: EX\.PRG exists, delete it first"),
    "df": (None, rb"blink: error: disc full: DF\.PRG needs 10 sectors, the largest free gap is 8"),
    "big": ("program too big: 33076 bytes", rb"blink: error: program too big: 33076 bytes, at most 32640"),
}


def build_objects(tmp, names):
    """{NAME.O: bytes} for the given sources, assembled with bc81asmc --obj; each main module checked by blink.py."""
    objects = {}
    for name in names:
        path = os.path.join(tmp, name + ".basm")
        with open(path, "w") as handle:
            handle.write(SOURCES[name])
        result = subprocess.run([sys.executable, ASM, "--obj", path], cwd=tmp, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            raise AssertionError("bc81asmc --obj %s failed:\n%s" % (name, result.stdout.decode("latin-1")[-2000:]))
        with open(os.path.join(tmp, name + ".o"), "rb") as handle:
            objects[name.upper() + ".O"] = handle.read()
    shutil.copy(RUNTIME_O, tmp)
    for name in names:
        if name not in EXPECTED:
            continue
        link = blink.link_program(os.path.join(tmp, name), tmp)
        expected = EXPECTED[name][0]
        if expected is None:
            if not link.ok:
                raise AssertionError("blink.py %s: %s" % (name, link.errors))
        elif not any(expected in error for error in link.errors):
            raise AssertionError("blink.py %s: %s, expected %r" % (name, link.errors, expected))
    return objects


def put_at(path, name, first, count):
    """A catalog entry for NAME.EXT at linear sector first, count sectors long, in the first free entry (zeros)."""
    image = bytearray(h.read_bytes(path))
    base, ext = h._name_field(name)
    for _, offset, entry in h._entries(image):
        if entry[3] == 0:
            track, sector = divmod(first, h.SECTORS_PER_TRACK)
            image[offset + 1:offset + 5] = bytes([track, sector, count, h.ATTR_R])
            image[offset + 5:offset + 16] = base + ext
            break
    with open(path, "wb") as handle:
        handle.write(image)


def fragment(path):
    """Fills the free part of the disc after the last file with 8-sector files and GAP-sector holes between them.
    Returns the free sectors in all."""
    end = max(e.track * h.SECTORS_PER_TRACK + e.sector + e.length for e in h.read_catalog(path))
    free = 0
    pos = end
    index = 0
    while pos < DISC_SECTORS:
        hole = min(GAP, DISC_SECTORS - pos)
        free += hole
        pos += hole
        if pos >= DISC_SECTORS:
            break
        count = min(8, DISC_SECTORS - pos)
        put_at(path, "FILL%d.DAT" % index, pos, count)
        pos += count
        index += 1
    return free


def session(tmp, name, keys, work, inspect=None):
    script = os.path.join(tmp, name + ".txt")
    with open(script, "wb") as handle:
        handle.write(keys)
    return h.run_session(name, script, disks={"a": BCC_DISK, "b": work}, max_instructions=MAX_INSTRUCTIONS,
                         inspect=inspect)


def catalog(path):
    return sorted("%s.%s %d/%d %d" % (e.name, e.ext, e.track, e.sector, e.length) for e in h.read_catalog(path))


class BlinkErrorTests(unittest.TestCase):
    def run_errors(self, names, mains, fragmented):
        kept = {}

        def keep(paths):
            kept["catalog"] = catalog(paths["b"])
            kept["ex"] = h.read_file(paths["b"], "EX.PRG")[1]

        with tempfile.TemporaryDirectory() as tmp:
            objects = build_objects(tmp, names)
            work = os.path.join(tmp, "work.bdd")
            shutil.copyfile(WORK_DISK, work)
            for name, data in objects.items():
                h.disc_put(work, name, data, attributes=h.ATTR_R)
            h.disc_put(work, "EX.PRG", OLD_PRG, attributes=h.ATTR_RX)
            if fragmented:
                free = fragment(work)
                self.assertGreater(free, 10)
            before = catalog(work)
            keys = b"b:\n" + b"".join(b"blink %s\n" % m.encode() for m in mains) + b"exit\n"
            out = session(tmp, "bcc64_blink_errors_" + mains[0], keys, work, inspect=keep)
        for main in mains:
            self.assertRegex(out, EXPECTED[main][1], main)
        self.assertNotIn(b"sections kept", out)
        self.assertEqual(before, kept["catalog"])
        self.assertEqual(OLD_PRG, kept["ex"][:len(OLD_PRG)])
        h.assert_markers(out, [b"B>blink %s" % m.encode() for m in mains] + [b"B>exit"])

    def test_link_errors_existing_prg_and_disc_full_change_nothing(self):
        self.run_errors(["dup", "dup2", "undef", "conf", "conf2", "heap", "climit", "rel", "ex", "df"],
                        ["dup", "undef", "conf", "heap", "climit", "rel", "ex", "df"], fragmented=True)

    def test_program_too_big(self):
        self.run_errors(["big", "big2"], ["big"], fragmented=False)

    def test_legacy_object_is_refused(self):
        kept = {}

        def keep(paths):
            kept["catalog"] = catalog(paths["b"])

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "old.basm")
            with open(path, "w") as handle:
                handle.write(MAIN)
            subprocess.run([sys.executable, ASM, "--obj", path], cwd=tmp, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=300, check=True)
            with open(os.path.join(tmp, "old.o"), "rb") as handle:
                data = handle.read()
            legacy = data[:2] + bytes([bof.LEGACY_VERSION]) + data[3:]
            with open(os.path.join(tmp, "old.o"), "wb") as handle:
                handle.write(legacy)
            shutil.copy(RUNTIME_O, tmp)
            errors = blink.link_program(os.path.join(tmp, "old"), tmp).errors
            self.assertTrue(any("legacy layout, compile it again" in e for e in errors), errors)
            work = os.path.join(tmp, "work.bdd")
            shutil.copyfile(WORK_DISK, work)
            h.disc_put(work, "OLD.O", legacy, attributes=h.ATTR_R)
            before = catalog(work)
            out = session(tmp, "bcc64_blink_errors_old", b"b:\nblink old\nexit\n", work, inspect=keep)
        self.assertRegex(out, rb"blink: error: module OLD: OLD\.O is for the legacy layout, compile it again")
        self.assertEqual(before, kept["catalog"])


if __name__ == "__main__":
    unittest.main()
