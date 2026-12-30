"""Shared helper of the BCC3 identity tests (#108 T3, area bcc64).

A = bcc.bdd (BCC3.PRG), B = a copy of work.bdd with NAME.IR. The bytes of the .IR are what `bc --ir` writes for the
source on the host (D5: BCC2's own .IR is proven by #107), `bcc3 b:<name>` writes NAME.O on B and deletes NAME.IR, and
the .O must equal what `bc --obj` writes for the same text (D1: the host object is the oracle). The corpus is D4: the
programs helloworld (as HELLO) ls cp rm cha cat texted and the libraries std stdio strings stdmem bdostls bdosargs
bdosh bdioh random; e2e_bcc3_probe.py has the op probe.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

sys.path.insert(0, h.SRC)
import bof  # noqa: E402

BCC3_MAX_INSTRUCTIONS = 8000000


def host_outputs(tmp, sources, main):
    """bc --ir and bc --obj on one temp copy of the sources ({name: bytes}); returns (ir, o) bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    for name, data in sources.items():
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(data)
    out = {}
    for mode, ext in (("--ir", ".ir"), ("--obj", ".o")):
        result = subprocess.run([sys.executable, lib.BC, mode, main], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=600)
        if result.returncode != 0:
            raise AssertionError("bc %s %s failed:\n%s" % (mode, main, result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(folder, os.path.splitext(main)[0] + ext), "rb") as handle:
            out[ext] = handle.read()
    return out[".ir"], out[".o"]


def corpus_sources(source_name, file_name):
    sources = {source_name + ".b": lib.read_source(file_name)}
    for header in lib.HEADERS:
        sources[header] = lib.read_source(header)
    return sources


def object_diff(expected, actual):
    """A short bof dump diff of two .O byte strings (the first differing lines only)."""
    import difflib
    lines = list(difflib.unified_diff(bof.dump(expected).splitlines(), bof.dump(actual).splitlines(),
                                      "bc --obj", "bcc3", lineterm="", n=2))
    return "\n".join(lines[:40])


def run_bcc3(scenario, name, ir, expected_sources=None, main=None, old_o=None, command=None,
             max_instructions=lib.SESSION_MAX_INSTRUCTIONS, timeout=600, launcher=None, extra_env=None):
    """Put ir on B as NAME.IR (when not None) and run `bcc3 b:name -s` (no link; or command).

    expected_sources/main: when given, the text for the host oracle (bc --ir and bc --obj; ir None then takes the
    host's .ir). Returns (expected, o, names, out, seconds): the host .o bytes (None without a host source), the
    NAME.O bytes read back from B (None when absent), the catalog names of B, the printer output and the wall
    seconds of the emulator session.
    """
    found = {}
    upper = name.upper()

    def inspect(paths):
        found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        if upper + ".O" in found["names"]:
            found["o"] = h.read_file(paths["b"], upper + ".O")[1]

    expected = None
    with tempfile.TemporaryDirectory() as tmp:
        if expected_sources is not None:
            host_ir, expected = host_outputs(tmp, expected_sources, main or name + ".b")
            if ir is None:
                ir = host_ir
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(lib.WORK_DISK, disk_b)
        if ir is not None:
            h.disc_put(disk_b, upper + ".IR", ir, attributes=lib.ATTR_RW)
        if old_o is not None:
            h.disc_put(disk_b, upper + ".O", old_o, attributes=lib.ATTR_RW)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write((command or ("bcc3 b:%s -s" % name)).encode("ascii") + b"\nexit\n")
        start = time.time()
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": disk_b},
                            max_instructions=max_instructions, inspect=inspect, timeout=timeout,
                            launcher=launcher, extra_env=extra_env)
        seconds = time.time() - start
    return expected, found.get("o"), found["names"], out, seconds


def check_object(case, expected, o, names, out, name):
    """The common assertions: ok printed, no error, NAME.IR gone, NAME.O equals the host's up to the padding."""
    case.assertIn(b"ok", out)
    case.assertNotIn(b"error", out)
    case.assertNotIn(name.upper() + ".IR", names)
    case.assertIsNotNone(o, name.upper() + ".O missing")
    if expected != o[:len(expected)]:
        case.fail("%s.O differs from bc --obj:\n%s" % (name, object_diff(expected, o)))
    case.assertEqual(bytes(len(o) - len(expected)), o[len(expected):], name)


def check_identity(case, source_name, file_name, **kwargs):
    """BCC3 on the host's .IR of one corpus file; returns the session seconds."""
    expected, o, names, out, seconds = run_bcc3("bcc3_corpus_" + source_name, source_name, None,
                                                corpus_sources(source_name, file_name), source_name + ".b",
                                                **kwargs)
    check_object(case, expected, o, names, out, source_name)
    return seconds
