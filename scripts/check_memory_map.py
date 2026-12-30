#!/usr/bin/env python3
"""Check the fixed memory map (design decision G2) against the symbol maps of a built tree.

Usage (from any directory):
    python3 scripts/check_memory_map.py [--root DIR]

--root DIR is the folder holding src/ (default: the repo root). The script only reads the built
symbol maps and, for the 128 build, src/bdos/bc128/layout.h. It never builds or writes.
One line per violation goes to stdout and the exit code is 1; otherwise a short OK summary is
printed and the exit code is 0.

Checked (the values live here, not in the docs):
    bcos.map   org 0x0000, os_metacall = 0x0008, os_metatab = 0x000c, user_mem <= 0x0d80,
               image end <= 0x0d80
    boot.map   org 0x0e00, bd_end <= 0x0e80
    bdos.map   org 0x0f00, sys_codeend < 0x5c00; a linked map (blink.py --map, no sys_codeend)
               is checked by __end < 0x5c00 instead
    every other src/bdos/*.map is a program: org 0x6000 (at least one must exist)
    when src/build/bdos128/ exists, check the installer, page 0, kernel, common code,
    utility origins and the bank 7 and common memory reservations (D24)

Map format (bc81asmc_listing.py): header lines "; bc81asmc map <source>" and
"; org 0xHHHH end 0xHHHH", then one "0xHHHH <label|def> <name>" line per symbol.
Standard library only.
"""

import argparse
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)

BCOS_MAP = os.path.join("src", "bc81asmc", "bcOS", "bcos.map")
BDOS_DIR = os.path.join("src", "bdos")
BOOT_MAP = os.path.join(BDOS_DIR, "boot.map")
BDOS_MAP = os.path.join(BDOS_DIR, "bdos.map")

PROGRAM_ORG = 0x6000

BDOS128_DIR = os.path.join("src", "build", "bdos128")
LAYOUT128 = os.path.join(BDOS_DIR, "bc128", "layout.h")
PROGRAMS128 = ("ls", "cp", "rm", "cat", "cha", "format", "helloworld")
KERNEL_ORG = 0x0280
KERNEL_LIMIT = 0x3ad0
COMMON_ORG = 0xfe40
COMMON_END = 0xffff       # exclusive: leave the start-up KIL alone
INSTALLER_ORG = 0x0f00
INSTALLER_ROOM = 0x0300   # includes the common code in BDOS.SYS
PAGE0_ENTRIES = {"os_metacall": 0x0008, "os_metatab": 0x000c, "os_bdiocall_slot": 0x007a}
COMMON_ENTRIES = {"com_call": COMMON_ORG, "com_start": 0xfe62, "com_run": 0xfe6d,
                  "com_eject": 0xfe90, "com_fatal": 0xfebf}

# In address order, with the space needed by each item (padding is allowed).
COMMON_DATA = (
    ("BDIO_VAR_LASTERROR", 1), ("BDIO_VAR_ACTIVEDRV", 1),
    ("BDIO_VAR_FCAT_SCAN_TRACK", 1), ("BDIO_VAR_FCAT_SCAN_SECT", 1),
    ("BDIO_VAR_FCAT_FREEENTRY", 1), ("BDIO_VAR_FCAT_FREETRACK", 1),
    ("BDIO_VAR_FCAT_FREESECT", 1), ("BDIO_VAR_DISCFULL", 1),
    ("BDIO_VAR_FCAT_PLASTFOUND", 2), ("BDIO_VAR_FCAT_GAPEND", 2),
    ("BDIO_VAR_FCAT_TOTALFREE", 2), ("BDIO_VAR_FCAT_NEWENTRYADDR", 2),
    ("BDIO_VAR_PMEMBUF_LEN", 2), ("BDIO_VAR_FDESCTAB_WRITE", 10),
    ("BDIO_VAR_FDESCTAB_READ", 4 * 10), ("BDIO_VAR_FATAL_SP", 2),
    ("BDIO_VAR_FATAL_STACKHEAD", 2), ("BDIO_VAR_FATAL_ORIG", 2),
    ("BDIO_CMDPROMPTADDR", 45), ("BDIO_TMP_SECTBUF", 128),
    ("BDIO_TAB_SCANSECTBUF", 128), ("BDIO_FDESCBUF_ADDR", 5 * 128),
    ("BDIO_CHAINADDR", 45),
)


def read_map(path):
    """Return (org, end, {name: value}) of a map file; raise ValueError when it is malformed."""
    org = end = None
    symbols = {}
    with open(path, "r", encoding="utf8") as handle:
        for number, raw in enumerate(handle.read().splitlines(), 1):
            row = raw.strip()
            if not row:
                continue
            if row.startswith(";"):
                parts = row[1:].split()
                if len(parts) == 4 and parts[0] == "org" and parts[2] == "end":
                    org, end = int(parts[1], 16), int(parts[3], 16)
                continue
            parts = row.split()
            if len(parts) != 3 or parts[1] not in ("label", "def"):
                raise ValueError("bad line %d: %r" % (number, raw))
            symbols[parts[2]] = int(parts[0], 16)
    if org is None:
        raise ValueError("org/end header missing")
    return org, end, symbols


def _load(root, rel, violations):
    path = os.path.join(root, rel)
    shown = rel.replace(os.sep, "/")
    if not os.path.isfile(path):
        violations.append("%s: map missing (build first)" % shown)
        return None
    try:
        return read_map(path)
    except (ValueError, OSError) as error:
        violations.append("%s: unreadable map: %s" % (shown, error))
        return None


def _expect_eq(violations, shown, what, expected, actual):
    if actual != expected:
        violations.append("%s: %s expected 0x%04x, found %s"
                          % (shown, what, expected, "0x%04x" % actual if actual is not None else "missing"))


def _expect_le(violations, shown, what, limit, actual, strict=False):
    if actual is None:
        violations.append("%s: %s missing" % (shown, what))
    elif actual > limit or (strict and actual == limit):
        violations.append("%s: %s expected %s 0x%04x, found 0x%04x"
                          % (shown, what, "<" if strict else "<=", limit, actual))


def _check_layout128(root, violations):
    shown = LAYOUT128.replace(os.sep, "/")
    values = {}
    try:
        with open(os.path.join(root, LAYOUT128), encoding="utf8") as handle:
            for line in handle:
                fields = line.split("//", 1)[0].split()
                if fields and fields[0] == "#define":
                    _, name, value = fields
                    if name in values:
                        raise ValueError("duplicate " + name)
                    values[name] = int(value, 0)
    except (OSError, ValueError) as error:
        violations.append("%s: unreadable layout: %s" % (shown, error))
        return

    # The last 304 bytes of bank 7 are fully occupied, above the 1 KB variable stack.
    used_map = KERNEL_LIMIT + 1024
    fixed = {"BDOS7_CODE": KERNEL_ORG, "BDOS7_CODELIMIT": KERNEL_LIMIT,
             "BDIO_USEDMAP_ADDR": used_map, "FNAMETEMP_ADDR": used_map + 256,
             "BDOS7_HEAP": 0x4000, "COM_BASE": 0xf800, "COM_STACKTOP": 0xf9ff,
             "COM_DATA": 0xfa00, "COM_CODE": COMMON_ORG, "COM_CODE_END": COMMON_END,
             "INST_CODE": INSTALLER_ORG, "INST_LEN": INSTALLER_ROOM}
    fixed.update((name.upper(), address) for name, address in COMMON_ENTRIES.items())
    for name, expected in fixed.items():
        _expect_eq(violations, shown, name, expected, values.get(name))

    # Data starts above the CPU stack and must fit before the common code.
    previous = "COM_STACKTOP"
    first_free = fixed["COM_DATA"]
    for name, size in COMMON_DATA:
        if name not in values:
            violations.append("%s: %s missing" % (shown, name))
            continue
        start = values[name]
        if start < first_free:
            violations.append("%s: %s expected >= 0x%04x after %s, found 0x%04x"
                              % (shown, name, first_free, previous, start))
        previous = name
        first_free = start + size
    _expect_le(violations, shown, previous + " end", COMMON_ORG, first_free)


def _check128(root, violations):
    folder = os.path.join(root, BDOS128_DIR)
    if not os.path.isdir(folder):
        return "128 layout not built"

    _check_layout128(root, violations)
    # Part name -> origin, exclusive end limit, required entry addresses.
    parts = {"bdos7": (0, KERNEL_ORG, PAGE0_ENTRIES),
             "bdos": (KERNEL_ORG, KERNEL_LIMIT, {}),
             "bdoscom": (COMMON_ORG, COMMON_END, COMMON_ENTRIES),
             "bdosinst": (INSTALLER_ORG, INSTALLER_ORG + INSTALLER_ROOM, {})}
    names = {name + ".map" for name in (*parts, *PROGRAMS128)}
    names.update(name for name in os.listdir(folder) if name.endswith(".map"))
    sizes = {}
    for filename in sorted(names):
        rel = os.path.join(BDOS128_DIR, filename)
        shown = rel.replace(os.sep, "/")
        loaded = _load(root, rel, violations)
        if not loaded:
            continue
        org, end, symbols = loaded
        name = filename[:-4]
        if name not in parts:
            _expect_eq(violations, shown, "org", PROGRAM_ORG, org)
            continue
        expected, limit, entries = parts[name]
        _expect_eq(violations, shown, "org", expected, org)
        _expect_le(violations, shown, "end", limit, end)
        if end <= max(entries.values(), default=org):
            violations.append("%s: end 0x%04x does not cover the image entries" % (shown, end))
        for entry, address in entries.items():
            _expect_eq(violations, shown, entry, address, symbols.get(entry))
        if name == "bdos":
            _expect_le(violations, shown, "__end", KERNEL_LIMIT, symbols.get("__end"), strict=True)
        for label in ("__end", "inst_common", "com_end"):
            if label in symbols:
                _expect_eq(violations, shown, label, end, symbols[label])
        sizes[name] = end - org

    if "bdosinst" in sizes and "bdoscom" in sizes:
        _expect_le(violations, "bdosinst.map + bdoscom.map", "combined size", INSTALLER_ROOM,
                   sizes["bdosinst"] + sizes["bdoscom"])
    return "128 layout OK: %d maps checked" % len(names)


def check(root):
    """Return (violations, summary) for the maps of the tree under root."""
    violations = []
    checked = []

    shown = BCOS_MAP.replace(os.sep, "/")
    loaded = _load(root, BCOS_MAP, violations)
    if loaded:
        org, end, symbols = loaded
        _expect_eq(violations, shown, "org", 0x0000, org)
        _expect_eq(violations, shown, "os_metacall", 0x0008, symbols.get("os_metacall"))
        _expect_eq(violations, shown, "os_metatab", 0x000c, symbols.get("os_metatab"))
        _expect_le(violations, shown, "user_mem", 0x0d80, symbols.get("user_mem"))
        _expect_le(violations, shown, "end", 0x0d80, end)
        checked.append("bcos")

    shown = BOOT_MAP.replace(os.sep, "/")
    loaded = _load(root, BOOT_MAP, violations)
    if loaded:
        org, end, symbols = loaded
        _expect_eq(violations, shown, "org", 0x0e00, org)
        _expect_le(violations, shown, "bd_end", 0x0e80, symbols.get("bd_end"))
        checked.append("boot")

    shown = BDOS_MAP.replace(os.sep, "/")
    loaded = _load(root, BDOS_MAP, violations)
    if loaded:
        org, end, symbols = loaded
        _expect_eq(violations, shown, "org", 0x0f00, org)
        if "sys_codeend" in symbols or "__end" not in symbols:
            _expect_le(violations, shown, "sys_codeend", 0x5c00, symbols.get("sys_codeend"), strict=True)
        else:
            _expect_le(violations, shown, "__end", 0x5c00, symbols.get("__end"), strict=True)
        checked.append("bdos")

    folder = os.path.join(root, BDOS_DIR)
    programs = []
    if os.path.isdir(folder):
        programs = sorted(name for name in os.listdir(folder)
                          if name.endswith(".map") and name not in ("boot.map", "bdos.map"))
    if not programs:
        violations.append("%s/*.map: no program map found (build first)" % BDOS_DIR.replace(os.sep, "/"))
    for name in programs:
        rel = os.path.join(BDOS_DIR, name)
        loaded = _load(root, rel, violations)
        if loaded:
            _expect_eq(violations, rel.replace(os.sep, "/"), "org", PROGRAM_ORG, loaded[0])
            checked.append(name[:-4])

    summary = "memory map OK: %d maps checked (%s)" % (len(checked), ", ".join(checked))
    summary += "; " + _check128(root, violations)
    return violations, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the G2 fixed memory map against built symbol maps.")
    parser.add_argument("--root", default=ROOT, help="the folder holding src/ with the built maps")
    args = parser.parse_args(argv)
    violations, summary = check(args.root)
    if violations:
        for line in violations:
            print(line)
        print("memory map check FAILED: %d violation(s)" % len(violations))
        return 1
    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
