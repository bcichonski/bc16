"""Shared helper of the BCC2 identity tests (#107 T3, area bcc64).

A = bcc.bdd (BCC2.PRG), B = a copy of work.bdd with NAME.TOK. The bytes of the .TOK are what `bc --tok` writes for
the source on the host (D5: BCC's own .TOK is proven by #106), `bcc2 b:<name>` writes NAME.IR on B, and those bytes
must equal what `bc --ir` writes for the same text (C27: the host IR is the oracle). The corpus is D4: the programs
helloworld (as HELLO) ls cp rm cha cat texted and the libraries std stdio strings stdmem bdostls bdosargs bdosh
bdioh random; e2e_bcc2_probe.py has the op probe.
"""
import difflib
import os
import shutil
import subprocess
import sys
import tempfile
import time

import e2e_bcc_corpus_lib as lib
import e2e_harness as h

sys.path.insert(0, os.path.join(h.SRC, "bc"))
import bc_ir  # noqa: E402

BCC2_MAX_INSTRUCTIONS = 10000000


def host_outputs(tmp, sources, main):
    """bc --tok and bc --ir on one temp copy of the sources ({name: bytes}); returns (tok, ir) bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    for name, data in sources.items():
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(data)
    out = {}
    for mode, ext in (("--tok", ".tok"), ("--ir", ".ir")):
        result = subprocess.run([sys.executable, lib.BC, mode, main], cwd=folder, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=600)
        if result.returncode != 0:
            raise AssertionError("bc %s %s failed:\n%s" % (mode, main, result.stderr.decode("latin-1")[-2000:]))
        with open(os.path.join(folder, os.path.splitext(main)[0] + ext), "rb") as handle:
            out[ext] = handle.read()
    return out[".tok"], out[".ir"]


def corpus_sources(source_name, file_name):
    sources = {source_name + ".b": lib.read_source(file_name)}
    for header in lib.HEADERS:
        sources[header] = lib.read_source(header)
    return sources


def dump_diff(expected, actual):
    """A short bc_ir dump diff of two .IR byte strings (the first differing lines only)."""
    try:
        want = bc_ir.dump(expected).splitlines()
    except bc_ir.IrFormatError as error:
        return "host .IR does not decode: %s" % error
    try:
        got = bc_ir.dump(actual).splitlines()
    except bc_ir.IrFormatError as error:
        return "BCC2 .IR does not decode: %s" % error
    lines = list(difflib.unified_diff(want, got, "bc --ir", "bcc2", lineterm="", n=2))
    return "\n".join(lines[:40])


def run_bcc2(scenario, source_name, sources, main, old_ir=None, old_tok=None, command=None, tok=None,
             chain=False, max_instructions=lib.SESSION_MAX_INSTRUCTIONS, timeout=600, launcher=None,
             extra_env=None):
    """Compile with BCC2 on the emulator.

    sources/main: the text for the host oracle. Without chain, tok (default the host's .TOK) is put on B as
    NAME.TOK and the session is `bcc2 b:<name> -s` (this pass only); with chain the sources are put on B as TextEd files and
    the caller gives the commands of both passes. command overrides the session text (without the exit line).
    Returns (expected, ir, names, out, seconds): the host .ir bytes, the NAME.IR bytes read back from B (None
    when absent), the catalog names of B, the printer output and the wall seconds of the emulator session.
    """
    found = {}
    ir_name = source_name.upper() + ".IR"

    def inspect(paths):
        found["names"] = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        if ir_name in found["names"]:
            found["ir"] = h.read_file(paths["b"], ir_name)[1]

    with tempfile.TemporaryDirectory() as tmp:
        host_tok, expected = host_outputs(tmp, sources, main)
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(lib.WORK_DISK, disk_b)
        if chain:
            import ftool_text
            for name, data in sources.items():
                h.disc_put(disk_b, name.upper(), ftool_text.encode_text(data)[0], attributes=lib.ATTR_RW)
        else:
            h.disc_put(disk_b, source_name.upper() + ".TOK", host_tok if tok is None else tok,
                       attributes=lib.ATTR_RW)
        if old_ir is not None:
            h.disc_put(disk_b, ir_name, old_ir, attributes=lib.ATTR_RW)
        if old_tok is not None:
            h.disc_put(disk_b, source_name.upper() + ".TOK", old_tok, attributes=lib.ATTR_RW)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write((command or ("bcc2 b:%s -s" % source_name)).encode("ascii") + b"\nexit\n")
        start = time.time()
        out = h.run_session(scenario, session, disks={"a": lib.BCC_DISK, "b": disk_b},
                            max_instructions=max_instructions, inspect=inspect, timeout=timeout,
                            launcher=launcher, extra_env=extra_env)
        seconds = time.time() - start
    return expected, found.get("ir"), found["names"], out, seconds


def check_ir(case, expected, ir, names, out, source_name):
    """The common assertions: ok printed, no error, NAME.TOK gone, NAME.IR equals the host's up to the padding."""
    case.assertIn(b"ok", out)
    case.assertNotIn(b"error", out)
    case.assertNotIn(source_name.upper() + ".TOK", names)
    case.assertIsNotNone(ir, source_name.upper() + ".IR missing")
    if expected != ir[:len(expected)]:
        case.fail("%s.IR differs from bc --ir:\n%s" % (source_name, dump_diff(expected, ir)))
    case.assertEqual(bytes(len(ir) - len(expected)), ir[len(expected):], source_name)


def check_identity(case, source_name, file_name, **kwargs):
    """BCC2 on the host's .TOK of one corpus file; returns the session seconds."""
    sources = corpus_sources(source_name, file_name)
    expected, ir, names, out, seconds = run_bcc2("bcc2_corpus_" + source_name, source_name, sources,
                                                 source_name + ".b", **kwargs)
    check_ir(case, expected, ir, names, out, source_name)
    return seconds
