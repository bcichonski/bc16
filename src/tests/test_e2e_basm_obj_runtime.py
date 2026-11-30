"""E2E: basm + basm2 assemble src/bc/runtime.basm like bc81asmc --obj (#119 T4, AC 1, area bcc64).

The real runtime source (copied to the work disc as RUNTIME.BAS) is assembled on the BC64. It is the slowest e2e test
(about 0.8 s of emulator time per code line in pass 1, 0.6 s per statement in pass 2), so it has its own module and
runs in parallel with the rest. run_session stops a session after 600 s, which one pass of this file can exceed, so
the session subprocess gets a longer timeout here, and pass 1 and pass 2 are two sessions: the work disc after pass 1
is the work disc of pass 2. The object must equal the bc81asmc --obj one up to END.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import bof
import e2e_harness as h
from test_e2e_basm_obj import ASM_DISK, MAX_INSTRUCTIONS, oracle, up_to_end

RUNTIME = os.path.join(h.SRC, "bc", "runtime.basm")
SESSION_TIMEOUT = 1500
_run = subprocess.run


def run_long(*args, **kwargs):
    kwargs["timeout"] = SESSION_TIMEOUT
    return _run(*args, **kwargs)


class BasmObjRuntimeTests(unittest.TestCase):
    def session(self, tmp, disk_b, command, inspect=None):
        path = os.path.join(tmp, "session.txt")
        with open(path, "wb") as handle:
            handle.write(command.encode() + b"\nexit\n")
        start = time.time()
        with mock.patch.object(h.subprocess, "run", run_long):
            out = h.run_session("basm_runtime", path, disks={"a": ASM_DISK, "b": disk_b},
                                max_instructions=MAX_INSTRUCTIONS, inspect=inspect)
        print("%s: %.0f s" % (command, time.time() - start), file=sys.stderr)
        return out

    def test_runtime_basm_is_identical_to_bc81asmc_obj(self):
        with open(RUNTIME, "rb") as handle:
            source = handle.read()
        with tempfile.TemporaryDirectory() as tmp:
            disk_b = os.path.join(tmp, "b.bdd")
            shutil.copyfile(h.UTILS_DISK, disk_b)
            h.disc_put(disk_b, "RUNTIME.BAS", source)

            def keep(paths):
                shutil.copyfile(paths["b"], os.path.join(tmp, "after1.bdd"))

            out1 = self.session(tmp, disk_b, "basm b:runtime", keep)
            self.assertNotIn(b"error", out1)
            found = {}

            def inspect(paths):
                found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
                if "RUNTIME.O" in found["names"]:
                    found["o"] = h.read_file(paths["b"], "RUNTIME.O")[1]

            out2 = self.session(tmp, os.path.join(tmp, "after1.bdd"), "basm2 b:runtime", inspect)
            self.assertNotIn(b"error", out2)
            self.assertNotIn("RUNTIME.BAI", found["names"])
            self.assertIn("o", found)
            expected = oracle("RUNTIME", source)
            got = found["o"]
            self.assertEqual(bof.dump(expected), bof.dump(up_to_end(got)))
            self.assertEqual(expected, got[:len(expected)])
            self.assertEqual(bytes(len(got) - len(expected)), got[len(expected):])


if __name__ == "__main__":
    unittest.main()
