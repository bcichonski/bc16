"""Shared helper of the test_e2e_basm_lib_* modules: assemble library modules src/bdos/*a.basm on the BC64 (#119 T8)."""
import os
import shutil
import sys
import tempfile
import time

import bof
import e2e_harness as h
from test_e2e_basm_obj import ASM_DISK, MAX_INSTRUCTIONS
from test_e2e_basm_obj_addr import oracle, up_to_end

BDOS = os.path.join(h.SRC, "bdos")


def read(name):
    with open(os.path.join(BDOS, name), "rb") as handle:
        return handle.read()


def assemble_modules(test, session_name, stems, headers):
    """Run basm + basm2 on each library module stem on drive b: and compare the .o with bc81asmc --obj up to END."""
    sources = {stem.upper(): read(stem + ".basm") for stem in stems}
    found = {"o": {}}

    def inspect(paths):
        found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        for name in sources:
            if name + ".O" in found["names"]:
                found["o"][name] = h.read_file(paths["b"], name + ".O")[1]

    extra = [(header.upper(), read(header)) for header in headers]
    with tempfile.TemporaryDirectory() as tmp:
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(h.UTILS_DISK, disk_b)
        for name, data in extra:
            h.disc_put(disk_b, name, data)
        commands = []
        for name, source in sources.items():
            h.disc_put(disk_b, name + ".BAS", source)
            commands += ["basm b:" + name.lower(), "basm2 b:" + name.lower()]
        path = os.path.join(tmp, "session.txt")
        with open(path, "wb") as handle:
            handle.write(b"".join(c.encode() + b"\n" for c in commands) + b"exit\n")
        start = time.time()
        out = h.run_session(session_name, path, disks={"a": ASM_DISK, "b": disk_b},
                            max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        print("%s: %.0f s" % (session_name, time.time() - start), file=sys.stderr)
    test.assertNotIn(b"error", out)
    for name, source in sources.items():
        with test.subTest(module=name):
            code, text, expected = oracle(name, source, extra)
            test.assertEqual(0, code, text)
            test.assertNotIn(name + ".BAI", found["names"])
            test.assertIn(name, found["o"])
            got = found["o"][name]
            test.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
            test.assertEqual(expected, got[:len(expected)])
            test.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])
