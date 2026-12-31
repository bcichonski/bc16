"""Shared helper of the BCC identity tests (#106 T4, area bcc64).

A = bcc.bdd (BCC.PRG, the library headers as TextEd files), B = a copy of work.bdd with the source and its
headers as TextEd files. `bcc b:<name>` writes <NAME>.TOK on B; its bytes must equal what `bc --tok` writes for
the same text on the host (C25: the host token stream is the oracle, D4). The corpus is D3: the programs
helloworld ls cp rm cha cat texted and the libraries std stdio strings stdmem bdostls bdosargs bdosh bdioh random.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

import e2e_harness as h
import ftool_text

BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
BC = os.path.join(h.SRC, "bc", "bc.py")
BDOS = os.path.join(h.SRC, "bdos")
ATTR_RW = 0x03
HEADERS = ("std.h", "stdio.h", "strings.h", "stdmem.h", "bdostls.h", "bdosargs.h", "bdosh.h", "bdioh.h",
           "random.h", "bank.h")
LIBRARIES = ("std", "stdio", "strings", "stdmem", "bdostls", "bdosargs", "bdosh", "bdioh", "random")
PROGRAMS = ("ls", "cp", "rm", "cha", "cat", "texted")
BCC_MAX_INSTRUCTIONS = 12000000
SESSION_MAX_INSTRUCTIONS = 200000000


def read_source(file_name):
    with open(os.path.join(BDOS, file_name), "rb") as handle:
        return handle.read()


def host_tok(tmp, sources, main):
    """bc --tok <main> on a temp copy of the sources ({name: bytes}); returns the .tok bytes."""
    folder = os.path.join(tmp, "host")
    os.makedirs(folder)
    for name, data in sources.items():
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(data)
    result = subprocess.run([sys.executable, BC, "--tok", main], cwd=folder, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=300)
    if result.returncode != 0:
        raise AssertionError("bc --tok %s failed:\n%s" % (main, result.stderr.decode("latin-1")[-2000:]))
    with open(os.path.join(folder, os.path.splitext(main)[0] + ".tok"), "rb") as handle:
        return handle.read()


def run_bcc(scenario, source_name, file_name, headers_on_b=True, old_tok=None,
            max_instructions=SESSION_MAX_INSTRUCTIONS, command=None, timeout=600):
    """Compile file_name (source in src/bdos, copied as source_name.b) with BCC on the emulator (default command `bcc b:<name> -s`:
    this pass only, nothing is chained).

    Returns (expected, actual, out, seconds): the host .tok bytes, the .TOK bytes read back from B (None when
    absent), the printer output and the wall seconds of the emulator session.
    """
    sources = {source_name + ".b": read_source(file_name)}
    for header in HEADERS:
        sources[header] = read_source(header)
    found = {}

    def inspect(paths):
        names = ["%s.%s" % (e.name, e.ext) for e in h.read_catalog(paths["b"])]
        found["names"] = names
        tok_name = source_name.upper() + ".TOK"
        if tok_name in names:
            found["tok"] = h.read_file(paths["b"], tok_name)[1]

    with tempfile.TemporaryDirectory() as tmp:
        expected = host_tok(tmp, sources, source_name + ".b")
        disk_b = os.path.join(tmp, "b.bdd")
        shutil.copyfile(WORK_DISK, disk_b)
        for name, data in sources.items():
            if headers_on_b or not name.endswith(".h"):
                h.disc_put(disk_b, name.upper(), ftool_text.encode_text(data)[0], attributes=ATTR_RW)
        if old_tok is not None:
            h.disc_put(disk_b, source_name.upper() + ".TOK", old_tok, attributes=ATTR_RW)
        session = os.path.join(tmp, "session.txt")
        with open(session, "wb") as handle:
            handle.write((command or ("bcc b:%s -s" % source_name)).encode("ascii") + b"\nexit\n")
        start = time.time()
        out = h.run_session(scenario, session, disks={"a": BCC_DISK, "b": disk_b},
                            max_instructions=max_instructions, inspect=inspect, timeout=timeout)
        seconds = time.time() - start
    return expected, found.get("tok"), out, seconds


def check_identity(case, source_name, file_name, **kwargs):
    """The common assertions: ok printed, no error, the .TOK equals the host's up to the sector padding."""
    expected, tok, out, seconds = run_bcc("bcc_corpus_" + source_name, source_name, file_name, **kwargs)
    case.assertIn(b"ok", out)
    case.assertNotIn(b"error", out)
    case.assertIsNotNone(tok, source_name + ".TOK missing")
    case.assertEqual(expected, tok[:len(expected)], source_name)
    case.assertEqual(bytes(len(tok) - len(expected)), tok[len(expected):], source_name)
    return seconds
