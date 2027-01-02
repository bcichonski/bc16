"""E2E: #stack and #overlay in BLINK, the linker on the machine (#367, area bcc64).

A = bcc.bdd (BLINK.PRG, RUNTIME.O, the library objects), B = a copy of work.bdd with host-built objects.
- the two programs of test_e2e_placement and a small assembly program with relative calls between areas give the
  files of blink.py, and the overlay program runs on the machine that linked it;
- the errors: every line blink.py reports for the rules and the areas also comes from BLINK. An existing X.OVR
  and a disc full on the second or third file leave the disc as it was.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import blink
import blink_tool_link
import e2e_harness as h
import test_e2e_bcc64_blink as base
import test_e2e_bcc64_blink_errors as errors
import test_e2e_placement as placement

ASMC = Path(h.SRC) / "bc81asmc" / "bc81asmc.py"
OLD_OVR = bytes(range(128))


def section(name, body="", refs=()):
    """A global function `name`: the .extern lines of `refs`, `body`, ret."""
    return "".join(".extern %s\n" % ref for ref in refs) + ".global %s\n.sect %s\n%s:\n%s                ret\n" % (
        name, name, name, body)


def call(name, op="cal"):
    return "                %s :%s\n" % (op, name)


def padded(name, size):
    """A function of `size` bytes."""
    return section(name, errors.zeros(size - 1))


# an overlay with relative calls in both directions, and one with nothing kept
GOOD = {
    "good": "#link near\n#link unused\n#stack 0xc000\n" + section("F_main", call("near", "clr"), ["near"])
            + section("back"),
    "near": "#overlay 0x8000\n" + section("near", call("back", "clr"), ["back"]),
    "unused": "#overlay 0x9000\n" + section("unused"),
}

# each main module here breaks several rules at once
BAD = {
    # the module rules
    "rules": "#link low\n#link twice\n#link other\n#overlay 0x8000\n#stack 0xc000\n" + section("F_main"),
    "low": "#overlay 0x3f80\n" + section("low"),
    "twice": "#overlay 0x8000\n#overlay 0x9000\n" + section("twice"),
    "other": "#stack 0xd000\n" + section("other"),
    # the area rules: too full, in the root, #stack and #heap in the last sector's unused bytes
    "areas": "#link full\n#link common\n#link inroot\n#link inside\n#stack 0x90ff\n#heap 0x90f0\n"
             + section("F_main", "".join(call(n) for n in ("full", "common", "inroot", "inside")),
                       ["full", "common", "inroot", "inside"]),
    "full": "#overlay 0xbf80\n" + padded("full", 129),
    "common": "#overlay 0xf780\n" + padded("common", 129),
    "inroot": "#overlay 0x4010\n" + section("inroot"),
    "inside": "#overlay 0x9000\n" + padded("inside", 129),
    # more than 32 KB apart
    "far": "#link away\n" + section("F_main", call("away", "clr"), ["away"]),
    "away": "#overlay 0xd000\n" + section("away"),
    # clean links that cannot be written: X.OVR exists, the second or the third file does not fit
    "exmain": "#link ovex\n" + section("F_main", call("ovex"), ["ovex"]),
    "ovex": "#overlay 0x8000\n" + section("ovex"),
    "second": "#link large\n" + section("F_main", call("large"), ["large"]),
    "third": "#link small\n#link large\n" + section("F_main", call("small") + call("large"), ["small", "large"]),
    "small": "#overlay 0x8000\n" + section("small"),
    "large": "#overlay 0x8000\n" + padded("large", 1200),
}
SAME_ERRORS = {"rules": 5, "areas": 6}  # main module: the number of lines blink.py reports


def assemble(folder, sources):
    shutil.copy(base.RUNTIME_O, folder)
    for name, text in sources.items():
        (folder / (name + ".basm")).write_text(text, encoding="ascii")
        result = subprocess.run([sys.executable, str(ASMC), "--obj", name + ".basm"], cwd=folder,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        if result.returncode:
            raise AssertionError((name, (result.stdout + result.stderr).decode("latin-1")[-2000:]))


def own_objects(link):
    """{NAME.O: bytes} of the modules of `link` that disc A does not hold."""
    provided = blink_tool_link.disc_a_objects()
    names = {module.name.upper() + ".O": module.path for module in link.modules}
    return {name: h.read_bytes(path) for name, path in names.items() if name not in provided}


class BlinkPlacementTests(unittest.TestCase):
    def check_file(self, disk, name, expected, attributes):
        entry, data = h.read_file(disk, name)
        self.assertEqual(expected, data[:len(expected)], name)
        self.assertEqual(-(-len(expected) // h.SECTOR_SIZE), entry.length, name)
        self.assertEqual(attributes, entry.attributes, name)

    def test_placed_programs_equal_blink_py_and_run(self):
        links = {}
        objects = {}
        with tempfile.TemporaryDirectory() as tmp:
            folders = {name: Path(tmp) / name for name in ("large", "calls", "good")}
            for folder in folders.values():
                folder.mkdir()
            placement.host_link(folders["large"], "large",
                                {"large.b": placement.LARGE, "high.basm": placement.HIGH})
            sources = {stem + ".b": body for stem, body in placement.OVERLAYS.items()}
            placement.host_link(folders["calls"], "calls", dict(sources, **{"calls.b": placement.ROOT}))
            assemble(folders["good"], GOOD)
            for name, folder in folders.items():
                links[name] = blink.link_program(str(folder / name), str(folder))
                self.assertTrue(links[name].ok, links[name].errors)
                objects.update(own_objects(links[name]))
            self.assertEqual([("calls", 3), ("good", 1), ("large", 0)], sorted(
                (name, sum(1 for o in link.overlays if o.size)) for name, link in links.items()))

            def inspect(paths):
                for name, link in links.items():
                    self.check_file(paths["b"], name.upper() + ".PRG", link.image, base.ATTR_RWX)
                    for overlay in link.overlays:
                        if overlay.size:
                            self.check_file(paths["b"], overlay.name + ".OVR", overlay.image, 0x03)
                self.assertNotIn("UNUSED.OVR", ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])])

            out = base.session(tmp, "bcc64_blink_placement", b"b:\nblink large\nblink calls\nblink good\ncalls\nexit\n",
                               base.work_disc(tmp, objects), inspect=inspect)
        self.assertNotIn(b"error", out)
        text = out.decode("latin-1").replace("\r", "")
        for name, link in links.items():
            self.assertRegex(text, r"blink: %s -> %s\.PRG, %d bytes, %d sections kept, %d dropped\n" % (
                name.upper(), name.upper(), link.size, len(link.kept), len(link.dropped)))
            for overlay in link.overlays:
                target = overlay.name + ".OVR" if overlay.size else "no file"
                self.assertIn("blink: %s -> %s, %d bytes at %04X\n" % (
                    overlay.name, target, overlay.size, overlay.address), text)
        self.assertRegex(text, r"five 5007 map 0123\nfive 500B map 0143\n"
                               r"four 5015 map 0123\nthree 3009 map 0123")

    def test_errors_leave_the_disc_as_it_was(self):
        mains = ("rules", "areas", "far", "exmain", "second", "third")
        kept = {}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            assemble(folder, BAD)
            links = {name: blink.link_program(str(folder / name), tmp) for name in mains}
            for name, link in links.items():
                expected = SAME_ERRORS.get(name, 1 if name == "far" else 0)
                self.assertEqual(expected, len(link.errors), link.errors)
            objects = {name.upper() + ".O": (folder / (name + ".o")).read_bytes() for name in BAD}
            objects["OVEX.OVR"] = OLD_OVR
            work = base.work_disc(tmp, objects)
            self.assertGreater(errors.fragment(work), 20)
            before = errors.catalog(work)

            def inspect(paths):
                kept["catalog"] = errors.catalog(paths["b"])
                kept["old"] = h.read_file(paths["b"], "OVEX.OVR")[1]

            keys = b"b:\n" + b"".join(b"blink %s\n" % name.encode() for name in mains) + b"exit\n"
            out = base.session(tmp, "bcc64_blink_placement_errors", keys, work, inspect=inspect)
        for name in SAME_ERRORS:
            for error in links[name].errors:
                self.assertIn(error.upper().encode(), out.upper(), name)
        self.assertRegex(out, rb"blink: error: relative jump to away out of range \(used by module FAR\)")
        self.assertIn(b"blink: error: OVEX.OVR exists, delete it first", out)
        full = b"blink: error: disc full: LARGE.OVR needs 10 sectors, the largest free gap is 8"
        self.assertEqual(2, out.count(full), h._tail(out))
        self.assertNotIn(b"sections kept", out)
        self.assertEqual(before, kept["catalog"])
        self.assertEqual(OLD_OVR, kept["old"])


if __name__ == "__main__":
    unittest.main()
