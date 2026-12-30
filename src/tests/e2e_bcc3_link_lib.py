"""Shared helper of the link-on-the-BC64 tests (#108 T4, AC 2, D6, area bcc64).

A = bcc.bdd, B = a copy of work.bdd holding the host `.IR` of a program and of each B library it links (the closure of its
`#link X` and `#include X.b` lines over the src/bdos sources). One session links every program of the call with
`blink b:<name>`: BLINK finds the objects on B first, the assembly objects and RUNTIME.O on A. NAME.PRG on B must equal
the host-built src/bdos/<name>.prg byte for byte; the programs named in `commands` are also run live.

The objects on B come from the host build (`src/bdos/<name>.o`) except for the programs in `via_bcc3`: for those the
session puts the host `.IR` on B and runs `bcc3 b:<each>` first (BCC3 on the BC64, then BLINK: the true end-to-end path).
The BCC3 corpus modules (test_e2e_bcc64_bcc3_corpus_*) prove that a BCC3 object equals the host object, so the other
programs skip the repeated BCC3 compiles of the same libraries (#319 T10).
"""
import os
import re
import shutil
import tempfile
import time

import e2e_bcc3_lib as lib3
import e2e_bcc_corpus_lib as lib
import e2e_harness as h

REPORT = re.compile(rb"blink: (\w+) -> (\w+)\.PRG, (\d+) bytes, (\d+) sections kept, (\d+) dropped")
DEPENDENCY = re.compile(rb"^#(?:link\s+(\w+)|include\s+(\w+)\.b)\s*$", re.M)
MAX_INSTRUCTIONS = 900000000


def closure(file_name):
    """The B libraries (names, dependencies first) that the program source src/bdos/<file_name> links."""
    order = []

    def visit(source):
        text = lib.read_source(source)
        for match in DEPENDENCY.finditer(text):
            name = (match.group(1) or match.group(2)).decode("ascii")
            if name in LIBRARY_SET and name not in order:
                visit(name + ".b")
                order.append(name)

    visit(file_name)
    return order


LIBRARY_SET = frozenset(lib.LIBRARIES)


def host_ir(name, file_name, cache=None):
    with tempfile.TemporaryDirectory() as tmp:
        ir, _ = lib3.host_outputs(tmp, lib3.corpus_sources(name, file_name), name + ".b")
    return ir


def host_object(module):
    return h.read_bytes(os.path.join(lib.BDOS, module + ".o"))


def link_session(case, scenario, programs, commands=(), via_bcc3=(), launcher=None, extra_env=None):
    """Link `programs` ([(B name, source file)], `hello` for helloworld.b) in one session; check each link.

    Returns (output, seconds). The expected image of a program is src/bdos/<file without .b>.prg. `commands` run after
    all links. The programs in `via_bcc3` (and the libraries only they link) are compiled by bcc3 on B first
    (`-s`: bcc3 does not chain to blink).
    """
    plans = [(name, file_name, closure(file_name)) for name, file_name in programs]
    compiled = []
    for name, _, libraries in plans:
        if name in via_bcc3:
            compiled += [m for m in libraries if m not in compiled] + [name]
    kept = {}

    def inspect(paths):
        names = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        kept["names"] = names
        for name, _, libraries in plans:
            for module in libraries + [name]:
                kept[module] = h.read_file(paths["b"], module.upper() + ".O")[1] if \
                    module.upper() + ".O" in names else None
                kept[module + ".a"] = h.read_file(paths["a"], module.upper() + ".O")[1] if \
                    module != name else None
            kept[name + ".prg"] = h.read_file(paths["b"], name.upper() + ".PRG") if name.upper() + ".PRG" in names \
                else None

    with tempfile.TemporaryDirectory() as tmp:
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(lib.WORK_DISK, disk_b)
        put = set()
        for name, file_name, libraries in plans:
            for module, source in [(m, m + ".b") for m in libraries] + [(name, file_name)]:
                if module in put:
                    continue
                put.add(module)
                if module in compiled:
                    h.disc_put(disk_b, module.upper() + ".IR", host_ir(module, source), attributes=lib.ATTR_RW)
                else:
                    h.disc_put(disk_b, module.upper() + ".O", host_object(os.path.splitext(source)[0]),
                               attributes=lib.ATTR_RW)
        keys = ["bcc3 b:%s -s" % module for module in compiled] + ["blink b:%s" % name for name, _, _ in plans] \
            + list(commands)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write(("\n".join(keys) + "\nexit\n").encode("ascii"))
        start = time.time()
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": disk_b},
                            max_instructions=MAX_INSTRUCTIONS * len(plans), inspect=inspect, launcher=launcher,
                            extra_env=extra_env, timeout=1800)
        seconds = time.time() - start
    case.assertNotIn(b"error", out)
    reports = {m.group(1): m for m in REPORT.finditer(out)}
    for name, file_name, libraries in plans:
        with case.subTest(program=name):
            oracle = h.read_bytes(os.path.join(lib.BDOS, os.path.splitext(file_name)[0] + ".prg"))
            report = reports.get(name.upper().encode())
            case.assertIsNotNone(report, h._tail(out))
            case.assertIsNotNone(kept[name + ".prg"], name.upper() + ".PRG missing")
            entry, data = kept[name + ".prg"]
            case.assertEqual(oracle, data[:len(oracle)], name + ".PRG differs from the built image")
            case.assertEqual(bytes(len(data) - len(oracle)), data[len(oracle):], name)
            case.assertEqual(len(oracle), int(report.group(3)))
            for module in libraries:
                # BLINK took the objects on B: they exist there and equal the library objects of A
                case.assertIsNotNone(kept[module], module.upper() + ".O missing on B")
                a_copy = kept[module + ".a"]
                case.assertEqual(a_copy, kept[module][:len(a_copy)], module)
            for module in libraries + [name]:
                case.assertNotIn(module.upper() + ".IR", kept["names"])
    return out, seconds
