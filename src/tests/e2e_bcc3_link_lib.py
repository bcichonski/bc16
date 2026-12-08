"""Shared helper of the link-on-the-BC64 tests (#108 T4, AC 2, D6, area bcc64).

A = bcc.bdd, B = a copy of work.bdd holding the host `.IR` of a program and of each B library it links (the closure of its
`#link X` and `#include X.b` lines over the src/bdos sources). One session runs `bcc3 b:<each>` and then `blink b:<name>`:
BLINK finds the objects BCC3 wrote on B first, the assembly objects and RUNTIME.O on A. NAME.PRG on B must equal the
host-built src/bdos/<name>.prg byte for byte; `hello` and `ls` are also run live.
"""
import os
import re
import tempfile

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


def link_session(case, scenario, name, file_name, commands=(), launcher=None, extra_env=None, count_file=None):
    """Compile with bcc3 on B every IR of the program and its libraries, link, run `commands`; check the link.

    Returns (output, seconds). `name` is the B name of the program (hello for helloworld.b); the expected image is
    src/bdos/<file_name without .b>.prg.
    """
    libraries = closure(file_name)
    oracle = h.read_bytes(os.path.join(lib.BDOS, os.path.splitext(file_name)[0] + ".prg"))
    kept = {}

    def inspect(paths):
        kept["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        for module in libraries + [name]:
            kept[module] = h.read_file(paths["b"], module.upper() + ".O")[1] if \
                module.upper() + ".O" in kept["names"] else None
            kept[module + ".a"] = h.read_file(paths["a"], module.upper() + ".O")[1] if \
                module != name else None
        kept["prg"] = h.read_file(paths["b"], name.upper() + ".PRG") if name.upper() + ".PRG" in kept["names"] \
            else None

    with tempfile.TemporaryDirectory() as tmp:
        import shutil
        import time
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(lib.WORK_DISK, disk_b)
        h.disc_put(disk_b, name.upper() + ".IR", host_ir(name, file_name), attributes=lib.ATTR_RW)
        for module in libraries:
            h.disc_put(disk_b, module.upper() + ".IR", host_ir(module, module + ".b"), attributes=lib.ATTR_RW)
        keys = ["bcc3 b:%s" % module for module in libraries + [name]] + ["blink b:%s" % name] + list(commands)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write(("\n".join(keys) + "\nexit\n").encode("ascii"))
        start = time.time()
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": disk_b},
                            max_instructions=MAX_INSTRUCTIONS, inspect=inspect, launcher=launcher,
                            extra_env=extra_env, timeout=1800)
        seconds = time.time() - start
    case.assertNotIn(b"error", out)
    report = REPORT.search(out)
    case.assertIsNotNone(report, h._tail(out))
    case.assertEqual(name.upper().encode(), report.group(1))
    case.assertIsNotNone(kept["prg"], name.upper() + ".PRG missing")
    entry, data = kept["prg"]
    case.assertEqual(oracle, data[:len(oracle)], name + ".PRG differs from the built image")
    case.assertEqual(bytes(len(data) - len(oracle)), data[len(oracle):], name)
    case.assertEqual(len(oracle), int(report.group(3)))
    for module in libraries:
        # BLINK took the objects BCC3 wrote on B: they exist there and equal the library objects of A
        case.assertIsNotNone(kept[module], module.upper() + ".O missing on B")
        a_copy = kept[module + ".a"]
        case.assertEqual(a_copy, kept[module][:len(a_copy)], module)
    for module in libraries + [name]:
        case.assertNotIn(module.upper() + ".IR", kept["names"])
    return out, seconds
