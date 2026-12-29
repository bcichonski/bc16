"""Harness for end-to-end tests on the headless emulator (plain module, not a test).

Provides a session runner (boots bc64.py on temp copies of the discs), a byte-exact golden
compare with an update mode, regex masks, marker assertions, a
catalog reader and a disc-put helper. Imports are flat: run from src/ (as run_tests.py does).
"""
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import namedtuple

import ftool_mkdisc
from bc64 import bc64_io
from bc64.bc64_machine import DEFAULT_MACHINE

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BC64_PY = os.path.join(SRC, "bc64.py")
ROM = os.path.join(SRC, "bc81asmc", "bcOS", "bcos_v1_3_0.b81")
OS_DISK = os.path.join(SRC, "os.bdd")
MANIFEST = os.path.join(SRC, "disc.bddmanifest")
UTILS_DISK = os.path.join(SRC, "utils.bdd")
UTILS_MANIFEST = os.path.join(SRC, "utils.bddmanifest")
TESTDATA = os.path.join(SRC, "bc64", "testdata")
GOLDEN_DIR = os.path.join(TESTDATA, "e2e")
DEFAULT_MAX_INSTRUCTIONS = 200000000
DEFAULT_TIMEOUT = 600
# Floor rate of the wall ceiling (guest instructions per second): one tenth of the emulator speed
# measured on the build machine (about 430,000 instructions per second, docs/test-review/harness.md).
FLOOR_RATE = 40000
UPDATE_ENV = "BC64_UPDATE_GOLDEN"
MACHINE_ENV = "BC64_E2E_MACHINE"
STACK_MARKS_ENV = "BC64_E2E_STACK_MARKS"
EXIT_INSTRUCTION_LIMIT = 3
TAIL = 3000
DIFF_CAP = 4000

SECTOR_SIZE = 128
SECTORS_PER_TRACK = 16
TRACKS = bc64_io.FloppyDriveV1.TRACKS
CAT_FIRST_SECTOR = 1          # linear sector: track 0 sector 1
CAT_SECTORS = 31
ENTRY_SIZE = 16
ATTR_R = 0x01
ATTR_X = 0x04
ATTR_RX = ATTR_R | ATTR_X

CatalogEntry = namedtuple("CatalogEntry", "name ext attributes track sector length")


def selected_machine():
    """The machine profile the e2e run selects (BC64_E2E_MACHINE), or None when it is unset or empty."""
    return os.environ.get(MACHINE_ENV) or None


def machine_args():
    """['--machine', NAME] when BC64_E2E_MACHINE is set, else [] (the command line is then unchanged)."""
    name = selected_machine()
    return ["--machine", name] if name else []


def golden_update_refusal():
    """The failure text when a golden write is asked for on a non-default profile, else None."""
    name = selected_machine()
    if os.environ.get(UPDATE_ENV) == "1" and name not in (None, DEFAULT_MACHINE):
        return (f"refusing to write a golden on machine {name}: unset {MACHINE_ENV} "
                f"or use the default profile {DEFAULT_MACHINE}")
    return None


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def golden_path(scenario, kind="golden"):
    """Path of the script (kind='in') or golden (kind='golden') of a scenario in GOLDEN_DIR."""
    return os.path.join(GOLDEN_DIR, "%s.%s.txt" % (scenario, kind))


def wall_ceiling(max_instructions, timeout=DEFAULT_TIMEOUT):
    """Wall seconds after which run_session stops the emulator: the instruction budget divided by
    the floor rate, never below the call's timeout. The instruction budget is the test limit; a
    wall stop therefore means a hung host process, not a slow machine."""
    return max(timeout, max_instructions / FLOOR_RATE)


def _tail(data, limit=TAIL):
    text = data.decode("latin-1") if isinstance(data, bytes) else data
    return text[-limit:]


def write_blank_disc(path):
    """Write an all-zero disc image (an empty catalog) to path."""
    with open(path, "wb") as handle:
        handle.write(bytes(ftool_mkdisc.IMAGE_SIZE))


def run_session(scenario, session, rom=ROM, disks=None, tape_dir=False, no_floppy=False,
                max_instructions=DEFAULT_MAX_INSTRUCTIONS, inspect=None, seed=None, timeout=DEFAULT_TIMEOUT,
                tapes=None, launcher=None, extra_env=None):
    """Boot the emulator headless with the keys of the session file; return the printer bytes.

    disks: {"a": path, "b": path}; each image is copied to a temp dir and the copy is used. Without
    a "b" (and without no_floppy) a blank disc is mounted in B, so the shell's search of the other
    drive (D14) never stops at the "Disk B name:" prompt.
    tape_dir: pass a temp tape directory (--tape-dir). no_floppy: pass --no-floppy (no disks).
    inspect: optional callable(paths) run before cleanup; paths has "tmp", "a", "b", "tape".
    When BC64_E2E_STACK_MARKS names a directory, paths["stack_marks"] is the session's JSON file there.
    An emulator that ends without writing marks (it never ran the machine) leaves no file.
    seed: optional int passed as --random-seed (reproducible port 0x05 random numbers).
    timeout: minimum wall seconds before the emulator subprocess is stopped (default 600); the real
    ceiling is wall_ceiling(max_instructions, timeout), so it grows with a large instruction budget.
    tapes: optional {name: bytes} of tape files (.btap, one byte per bit) put in the tape dir before
    the run; implies tape_dir.
    launcher: optional test-only script run instead of bc64.py (same arguments), e.g. to inject a host
    failure with a monkeypatch; extra_env: optional {name: value} added to the emulator's environment.
    Raises AssertionError on an instruction-limit stop (exit 3) or any other non-zero exit,
    and when a source image changed or a cpudebug.log appeared.
    """
    disks = dict(disks or {})
    before = {name: read_bytes(path) for name, path in disks.items()}
    with tempfile.TemporaryDirectory() as tmp:
        paths = {"tmp": tmp}
        output = os.path.join(tmp, "out.txt")
        cmd = [sys.executable, launcher or BC64_PY, rom, "--input", session, "--output", output,
               "--max-instructions", str(max_instructions)] + machine_args()
        if seed is not None:
            cmd += ["--random-seed", str(seed)]
        if no_floppy:
            cmd.append("--no-floppy")
        for name in sorted(disks):
            copy = os.path.join(tmp, "disk_%s.bdd" % name)
            shutil.copyfile(disks[name], copy)
            paths[name] = copy
            cmd += ["--disk-" + name, copy]
        if not no_floppy and "b" not in disks:
            paths["b"] = os.path.join(tmp, "disk_b.bdd")
            write_blank_disc(paths["b"])
            cmd += ["--disk-b", paths["b"]]
        if tape_dir or tapes:
            paths["tape"] = os.path.join(tmp, "tapes")
            os.makedirs(paths["tape"])
            for name, data in (tapes or {}).items():
                with open(os.path.join(paths["tape"], name), "wb") as handle:
                    handle.write(data)
            cmd += ["--tape-dir", paths["tape"]]
        marks_dir = os.environ.get(STACK_MARKS_ENV)
        if marks_dir:
            # Reserve the name across parallel workers. The child runs in a different directory.
            prefix = re.sub(r"[^a-zA-Z0-9_-]", "_", scenario)[:120]
            fd, path = tempfile.mkstemp(dir=marks_dir, prefix=prefix + "-", suffix=".json")
            os.close(fd)
            paths["stack_marks"] = path
            cmd += ["--stack-marks", path]
        env = dict(os.environ, **extra_env) if extra_env else None
        wall = wall_ceiling(max_instructions, timeout)
        try:
            result = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL, capture_output=True,
                                    timeout=wall, env=env)
        except subprocess.TimeoutExpired:
            raise AssertionError(
                "scenario %r stopped by the wall limit (%.0f s; instruction budget %s allows %.0f s at the "
                "floor rate of %d instructions per second); the host process hung."
                % (scenario, wall, max_instructions, max_instructions / FLOOR_RATE, FLOOR_RATE)) from None
        finally:
            # Drop a reserved name the emulator never wrote to; a partly written file stays, as an error to see.
            marks = paths.get("stack_marks")
            if marks and os.path.exists(marks) and os.path.getsize(marks) == 0:
                os.remove(marks)
                del paths["stack_marks"]
        actual = read_bytes(output) if os.path.exists(output) else b""
        if result.returncode == EXIT_INSTRUCTION_LIMIT:
            raise AssertionError(
                "scenario %r stopped by the instruction limit (--max-instructions %s, exit 3); "
                "the system hung or the limit is too low. Output tail:\n%s"
                % (scenario, max_instructions, _tail(actual)))
        if result.returncode != 0:
            raise AssertionError("scenario %r: bc64.py exited with %d. stderr tail:\n%s"
                                 % (scenario, result.returncode, _tail(result.stderr)))
        if os.path.exists(os.path.join(tmp, "cpudebug.log")):
            raise AssertionError("scenario %r: cpudebug.log appeared (trace was on?)" % scenario)
        if inspect is not None:
            inspect(paths)
    for name, path in disks.items():
        if before[name] != read_bytes(path):
            raise AssertionError("source disc image %s was modified" % path)
    return actual


def apply_masks(data, masks=None):
    """Apply (regex, replacement) pairs (bytes) to data, in order."""
    for pattern, replacement in masks or []:
        if isinstance(pattern, str):
            pattern = pattern.encode("latin-1")
        if isinstance(replacement, str):
            replacement = replacement.encode("latin-1")
        data = re.sub(pattern, replacement, data)
    return data


# Standard masks for sessions that load programs from the system disc (os.bdd): they hide only
# the layout numbers (size/track/sector/length of an `ls` line, the free-sector figure and the
# number of progress dots), never names, attributes, order or presence of a line.
DISC_MASKS = [
    # `NAME    .EXT ATTR SIZE TT SS LL` -> keep name, extension and attributes.
    (rb"(?m)^(\r?[A-Z0-9 ]{8}\.[A-Z0-9 ]{3} [S-][R-][W-][X-]) [0-9A-F]{4} [0-9A-F]{2} [0-9A-F]{2} [0-9A-F]{2}(?=\n|\Z)",
     rb"\1 SIZE TT SS LL"),
    # `NN catalog entries free; HHHH sectors free...` -> only the 4 hex digits.
    (rb"(catalog entries free; )[0-9A-F]{4}( sectors free)", rb"\1XXXX\2"),
    # a line of nothing but progress dots
    (rb"(?m)^(\r?)\.+(?=\n|\Z)", rb"\1<dots>"),
]


def planned_entries(manifest=MANIFEST):
    """All entries of the disc planned from the manifest (ftool_mkdisc.plan_disc), in order."""
    return ftool_mkdisc.plan_disc(manifest)


def planned_entry(name, manifest=MANIFEST):
    """The planned entry called 'NAME.EXT' (case-insensitive); KeyError if it is not planned."""
    base, _, ext = name.upper().partition(".")
    for entry in planned_entries(manifest):
        if entry.name == base and entry.ext == ext:
            return entry
    raise KeyError("no planned entry %r in %s" % (name, manifest))


def ls_line(entry):
    """The line `ls` prints for a planned entry (without the leading CR and trailing LF)."""
    attributes = "".join(letter if entry.attribs & ftool_mkdisc.ATTRIBUTES[letter] else "-"
                         for letter in "SRWX")
    return "%-8s.%-3s %s %04X %02X %02X %02X" % (
        entry.name, entry.ext, attributes, entry.length * SECTOR_SIZE,
        entry.track, entry.sector, entry.length)


def assert_markers(actual, markers):
    """Every marker (bytes) must occur in actual, so an empty or truncated output can't pass."""
    for marker in markers:
        if marker not in actual:
            raise AssertionError("marker %r missing in output:\n%s" % (marker, _tail(actual)))


def check_golden(golden, actual, masks=None, markers=(), scenario=""):
    """Compare actual with the golden file byte for byte (after masks).

    BC64_UPDATE_GOLDEN=1 writes the golden and passes (note on stderr only).
    Raises AssertionError with a unified diff and regeneration hint on mismatch.
    """
    assert_markers(actual, markers)
    actual = apply_masks(actual, masks)
    if os.environ.get(UPDATE_ENV) == "1":
        refusal = golden_update_refusal()
        if refusal:
            raise AssertionError(refusal)
        os.makedirs(os.path.dirname(golden), exist_ok=True)
        with open(golden, "wb") as handle:
            handle.write(actual)
        sys.stderr.write("[e2e] golden written: %s (review the git diff)\n" % golden)
        return
    if not os.path.exists(golden):
        raise AssertionError("golden %s does not exist. Create it with %s=1 and review it."
                             % (golden, UPDATE_ENV))
    expected = apply_masks(read_bytes(golden), masks)
    if actual == expected:
        return
    diff = "\n".join(difflib.unified_diff(
        expected.decode("latin-1").splitlines(), actual.decode("latin-1").splitlines(),
        "golden", "actual", lineterm="", n=2))
    raise AssertionError(
        "scenario %s: printer output differs from golden %s\n%s\n"
        "If the change is intended, regenerate with %s=1 (e.g. `cd src && %s=1 python3 -m unittest "
        "<module>`), inspect the git diff by eye and commit it."
        % (scenario, golden, diff[:DIFF_CAP], UPDATE_ENV, UPDATE_ENV))


def _name_field(name):
    """Split 'name.ext' into the 8-byte name and 3-byte extension fields (upper case, padded)."""
    base, _, ext = name.upper().partition(".")
    if not base or len(base) > 8 or len(ext) > 3 or "." in ext:
        raise ValueError("not an 8.3 name: %r" % name)
    return base.ljust(8).encode("latin-1"), ext.ljust(3).encode("latin-1")


def _entries(image):
    for index in range(CAT_SECTORS * SECTOR_SIZE // ENTRY_SIZE):
        offset = CAT_FIRST_SECTOR * SECTOR_SIZE + index * ENTRY_SIZE
        yield index, offset, image[offset:offset + ENTRY_SIZE]


def read_catalog(image_path):
    """Parse the catalog of a disc image into CatalogEntry rows (used entries only)."""
    image = read_bytes(image_path)
    rows = []
    for _, _, entry in _entries(image):
        if entry[3] > 0:
            rows.append(CatalogEntry(entry[5:13].decode("latin-1").rstrip(),
                                     entry[13:16].decode("latin-1").rstrip(),
                                     entry[4], entry[1], entry[2], entry[3]))
    return rows


def disc_put(image_path, name, data, attributes=ATTR_RX):
    """Add a file to a (temp!) disc image, the way bdos allocates.

    Uses the first free catalog entry (first entry with length 0) and the first free sector
    after the used area (the end of the used entries before it, as bdio_fcat_scanmem does).
    Raises ValueError for a duplicate name, a bad name, a full catalog or a full disc.
    Returns the CatalogEntry.
    """
    name_field, ext_field = _name_field(name)
    image = bytearray(read_bytes(image_path))
    free_sector = 0
    free_offset = None
    for _, offset, entry in _entries(image):
        if entry[3] == 0:
            if free_offset is None:
                free_offset = offset
            continue
        if entry[5:13] == name_field and entry[13:16] == ext_field:
            raise ValueError("file already exists: %s" % name)
        if free_offset is None:
            free_sector = max(free_sector, entry[1] * SECTORS_PER_TRACK + entry[2] + entry[3])
    if free_offset is None:
        raise ValueError("catalog is full")
    count = max(1, -(-len(data) // SECTOR_SIZE))
    if count > 255 or free_sector + count > TRACKS * SECTORS_PER_TRACK:
        raise ValueError("disc is full")
    start = free_sector * SECTOR_SIZE
    image[start:start + count * SECTOR_SIZE] = data.ljust(count * SECTOR_SIZE, b"\x00")
    track, sector = divmod(free_sector, SECTORS_PER_TRACK)
    image[free_offset + 1:free_offset + 5] = bytes([track, sector, count, attributes])
    image[free_offset + 5:free_offset + 16] = name_field + ext_field
    with open(image_path, "wb") as handle:
        handle.write(image)
    return CatalogEntry(name_field.decode().rstrip(), ext_field.decode().rstrip(), attributes,
                        track, sector, count)


def read_file(image_path, name):
    """Return (CatalogEntry, bytes) of the file 'NAME.EXT' of a disc image.

    The bytes are the whole sectors of the file (length * SECTOR_SIZE), found through the
    catalog entry. Raises KeyError if the file is not in the catalog.
    """
    base, _, ext = name.upper().partition(".")
    image = read_bytes(image_path)
    for entry in read_catalog(image_path):
        if entry.name == base and entry.ext == ext:
            start = (entry.track * SECTORS_PER_TRACK + entry.sector) * SECTOR_SIZE
            return entry, image[start:start + entry.length * SECTOR_SIZE]
    raise KeyError("no file %r in %s" % (name, image_path))
