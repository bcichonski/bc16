"""E2E (#247 T1): `bdio_fdelete` keeps the catalog compact, so files listed after the deleted one stay findable.

One disc program (bc --obj + blink) runs three bdio deletes in one session and reads files after each:
  1. a file of catalog sector 1 is deleted while the last entry lives in catalog sector 2 (the last entry moves
     across sectors); the file listed right after the old end and the moved file open and read;
  2. a file of catalog sector 2 is deleted while the last entry is in the same sector;
  3. the last entry is deleted, then a new file is created (it must take the freed last row).
The session disc image is then checked: no zero-length row before the last used one, the expected names in the
expected order, every remaining file of the built disc with the same sectors and bytes, the number byte of every
row equal to its position. Positions are derived from the built disc, never pinned.
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import e2e_harness as h

BC = os.path.join(h.SRC, "bc", "bc.py")
BLINK = os.path.join(h.SRC, "blink.py")
BDOS_DIR = os.path.join(h.SRC, "bdos")
RUNTIME_O = os.path.join(h.SRC, "bc", "runtime.o")
SCENARIO = "bdio_fdelete_compact"
LIMIT = 100000000
ENTRY_SIZE = h.ENTRY_SIZE

# data files put behind the built catalog (their first two bytes are printed by the program)
DATA_FILES = [("T247A.TXT", b"AA"), ("T247B.TXT", b"BB"), ("T247C.TXT", b"CC"), ("T247D.TXT", b"DD")]
FIRST_DELETED = "HELLOWRD.PRG"
NEW_FILE = "T247N.TXT"

PROGRAM = """#code 0x6000
#heap 0xa000

#include std.b
#include bdosh.b
#include stdio.b

#define BUF_ADDR 0xa100
#define NOTFOUND 0xe0

byte show(word Pname)
{
    byte handle;
    puts("open ");
    puts(Pname);
    handle <- bdio_fbinopenr(Pname, 0x00);
    if(handle >= NOTFOUND)
    {
        putsnl(" notfound");
        return 0;
    }
    bdio_fbinread(handle, BUF_ADDR, 0x01);
    puts(" read ");
    putc(peek8(BUF_ADDR));
    putc(peek8(BUF_ADDR + 1));
    putnl();
    bdio_fclose(handle);
    return 0;
}

byte del(word Pname)
{
    puts("del ");
    puts(Pname);
    puts(" ");
    putb(bdio_fdelete(Pname));
    putnl();
    return 0;
}

byte main()
{
    byte handle;
    del("%(first)s");
    show("T247A   TXT");
    show("T247D   TXT");
    del("T247B   TXT");
    show("T247C   TXT");
    del("T247C   TXT");
    putb(bdio_fcreate("%(new)s", 0x03));
    putnl();
    handle <- bdio_fbinopenw("%(new)s", 0x00);
    poke8(BUF_ADDR, 0x4e);
    bdio_fbinwrite(handle, BUF_ADDR, 0x01);
    bdio_fclose(handle);
    putsnl("done");
    return 0;
}
""" % {"first": "HELLOWRDPRG", "new": "T247N   TXT"}


def key(name):
    base, _, ext = name.upper().partition(".")
    return base, ext


def start(entry):
    return entry.track * h.SECTORS_PER_TRACK + entry.sector


def file_bytes(image, entry):
    return image[start(entry) * h.SECTOR_SIZE:(start(entry) + entry.length) * h.SECTOR_SIZE]


def model_delete(names, name):
    """Catalog order after a delete: the last entry moves into the hole of the deleted one."""
    names = list(names)
    index = names.index(key(name))
    last = names.pop()
    if index < len(names):
        names[index] = last
    return names


def catalog_rows(image):
    """(entry number byte, length) of every catalog row of a disc image, in row order."""
    rows = []
    for index in range(h.CAT_SECTORS * h.SECTOR_SIZE // ENTRY_SIZE):
        offset = h.CAT_FIRST_SECTOR * h.SECTOR_SIZE + index * ENTRY_SIZE
        rows.append((image[offset], image[offset + 3]))
    return rows


class BdioFdeleteCompactTests(unittest.TestCase):
    def run_tool(self, cwd, *args):
        result = subprocess.run([sys.executable] + list(args), cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=300)
        if result.returncode != 0:
            self.fail("%s failed (exit %d):\n%s\n%s" % (
                " ".join(os.path.basename(a) for a in args), result.returncode,
                result.stdout.decode("latin-1")[-3000:], result.stderr.decode("latin-1")[-3000:]))

    def build(self, folder):
        for lib in glob.glob(os.path.join(BDOS_DIR, "*.h")) + glob.glob(os.path.join(BDOS_DIR, "*.o")):
            shutil.copy(lib, folder)
        shutil.copy(RUNTIME_O, folder)
        with open(os.path.join(folder, "prog.b"), "w", newline="\n") as handle:
            handle.write(PROGRAM)
        self.run_tool(folder, BC, "--obj", "prog.b")
        self.run_tool(folder, BLINK, "prog", "--lib", folder)
        with open(os.path.join(folder, "prog.prg"), "rb") as handle:
            return handle.read()

    def test_delete_keeps_catalog_compact(self):
        seen = {}

        def inspect(paths):
            seen["image"] = h.read_bytes(paths["a"])
            seen["catalog"] = h.read_catalog(paths["a"])

        with tempfile.TemporaryDirectory() as tmp:
            image = self.build(tmp)
            disk = os.path.join(tmp, "e2e.bdd")
            shutil.copyfile(h.OS_DISK, disk)
            h.disc_put(disk, "T247DEL.PRG", image)
            for name, data in DATA_FILES:
                h.disc_put(disk, name, data, h.ATTR_R)
            original = h.read_catalog(disk)
            original_image = h.read_bytes(disk)
            session = os.path.join(tmp, "session.txt")
            with open(session, "wb") as handle:
                handle.write(b"t247del\nls\nexit\n")
            out = h.run_session(SCENARIO, session, disks={"a": disk}, max_instructions=LIMIT, inspect=inspect)

        names = [(e.name, e.ext) for e in original]
        # the catalog spans two catalog sectors, the deleted file is in the first, the last entry in the second
        per_sector = h.SECTOR_SIZE // ENTRY_SIZE
        self.assertLess(names.index(key(FIRST_DELETED)) // per_sector, (len(names) - 1) // per_sector)
        by_key = {k: e for k, e in zip(names, original)}
        b_index = names.index(key("T247B.TXT"))
        self.assertEqual(b_index // per_sector, (len(names) - 2) // per_sector)  # B and the then-last C share a sector

        h.assert_markers(out, [b"del HELLOWRDPRG 00", b"open T247A   TXT read AA", b"open T247D   TXT read DD",
                               b"del T247B   TXT 00", b"open T247C   TXT read CC", b"del T247C   TXT 00",
                               b"00", b"done", b"A>ls", b"T247N"])
        self.assertNotIn(b"notfound", out)

        expected = model_delete(names, FIRST_DELETED)
        expected = model_delete(expected, "T247B.TXT")
        expected = model_delete(expected, "T247C.TXT")
        expected = expected + [key(NEW_FILE)]
        catalog = seen["catalog"]
        self.assertEqual(expected, [(e.name, e.ext) for e in catalog])

        # no zero-length row before the last used one; every row keeps its own number byte
        rows = catalog_rows(seen["image"])
        used = [i for i, (_, length) in enumerate(rows) if length]
        self.assertEqual(list(range(len(catalog))), used)
        for index, (number, _) in enumerate(rows[:len(catalog) + 2]):
            self.assertEqual(index, number, "number byte of row %d" % index)

        # files of the built disc keep their sectors and bytes
        image = seen["image"]
        for entry in catalog:
            before = by_key.get((entry.name, entry.ext))
            if before is None or (entry.name, entry.ext) == ("DISC", "CAT"):
                continue
            self.assertEqual((before.track, before.sector, before.length, before.attributes),
                             (entry.track, entry.sector, entry.length, entry.attributes), entry.name)
            self.assertEqual(file_bytes(original_image, before), file_bytes(image, entry), entry.name)
        self.assertEqual(b"N", file_bytes(image, catalog[-1])[:1])


if __name__ == "__main__":
    unittest.main()
