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

SESSION_TIMEOUT = 3000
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
        for name, source in sources.items():
            h.disc_put(disk_b, name + ".BAS", source)

        def session(tool, name, disk, after):
            path = os.path.join(tmp, tool + ".txt")
            with open(path, "wb") as handle:
                handle.write(("%s b:%s\nexit\n" % (tool, name.lower())).encode())

            def keep(paths):
                shutil.copyfile(paths["b"], after)
                inspect(paths)

            start = time.time()
            result = h.run_session(session_name, path, disks={"a": ASM_DISK, "b": disk},
                                   max_instructions=MAX_INSTRUCTIONS, inspect=keep, timeout=SESSION_TIMEOUT)
            print("%s %s %s: %.0f s" % (session_name, tool, name, time.time() - start), file=sys.stderr)
            return result

        # Two sessions per module (basm, then basm2 on the work disc basm left): the .BAI of each module is
        # removed by basm2 before the next module, as in a single session, so the disc does not fill up.
        out = b""
        current = disk_b
        for name in sources:
            out += session("basm", name, current, os.path.join(tmp, "after1.bdd"))
            out += session("basm2", name, os.path.join(tmp, "after1.bdd"), os.path.join(tmp, "after2.bdd"))
            shutil.copyfile(os.path.join(tmp, "after2.bdd"), os.path.join(tmp, "next.bdd"))
            current = os.path.join(tmp, "next.bdd")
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
