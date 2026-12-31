#!/usr/bin/env python3
"""Build the source discs: the BC64 toolchain and bdos sources as TextEd files on bootable .bdd images.

Usage: `./makesrcdisc` in src/ (or `python3 scripts/make_source_discs.py` from anywhere in a clone);
no arguments. It writes four discs to src/ (*.bdd is ignored by git):

    srcbdos.bdd  src/bdos: the BDOS, its libraries and the disc utilities and applications (*.b, *.basm,
                 the headers that are not on the compiler disc), and the runtime src/bc/runtime.basm
    srcbasm.bdd  src/bcc64: the assembler BASM (basm, basm2, basmi, basma, basm2a) and the libraries it
                 uses (rdr, pre, prea, bofw)
    srcbcc.bdd   src/bcc64: the compiler BCC and the libraries it uses (rdr, pre, prea; bcc3.b also includes bofw.b, which is only on srcbasm.bdd)
    srcblink.bdd src/bcc64: the linker BLINK (blink*.b, blink*.h); it uses no RDR, PRE or BOFW

Every source is stored as a TextEd file (decision D16, `kind=text` of `ftool mkdisc`), read-write
(attributes R W), with its disc name upper-cased: `X.b` -> `X.B`, `X.h` -> `X.H`, `X.basm` -> `X.BAS`
(the extension BASM on the BC64 reads), and `helloworld.b` -> `HELLOWRD.B` (as HELLOWRD.PRG). A library
header that is already on the compiler disc (the `kind=text` lines of src/bcc.bddmanifest) is left out
of srcbdos: those are the standard headers. A disc starts with the boot, catalog and system lines of
src/work.bddmanifest, so it is bootable like work.bdd; it needs the built bdos/boot.sector and
build/bdos128/bdos128.prg, so run the build first: ./buildos && ./makedisc.

Only git-tracked files are taken (build outputs such as a generated X.basm beside X.b are never tracked).
EXCLUDED lists files to leave off on purpose; it is empty since #252, when the oversized sources were split into parts.
A source that breaks a TextEd rule (a line over 80 characters, a line of one space, more than 255
sectors) is left off too and listed as skipped with its first error; the build still succeeds.
Each disc is built by ftool mkdisc from a generated manifest in a temp folder. Any other error (a
missing build output, a full disc) prints one line and exits with code 1.
Standard library only (Python >= 3.10).
"""

import fnmatch
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
sys.path.insert(0, SRC)
import ftool_mkdisc as mk  # noqa: E402
import ftool_text  # noqa: E402

# disc -> (source folder relative to src/, patterns of the files in it); extra files are (path, disc name)
DISCS = {
    "srcbdos": [("bdos", ["*.b", "*.h", "*.basm"]), ("bc", ["runtime.basm"])],
    "srcbasm": [("bcc64", ["basm*.b", "basm*.h", "basm*.basm", "rdr.*", "pre.*", "prea.basm", "bofw.*"])],
    "srcbcc": [("bcc64", ["bcc*.b", "bcc*.h", "rdr.*", "pre.*", "prea.basm"])],
    "srcblink": [("bcc64", ["blink*.b", "blink*.h"])],
}
EXTENSIONS = {".b": "B", ".h": "H", ".basm": "BAS"}
NAME_ALIASES = {"helloworld": "HELLOWRD"}
# Sources left off the discs on purpose: path relative to src/ -> reason (printed on every build).
# Empty since #252: an oversized source is split into part files instead (C31).
EXCLUDED = {}
SYSTEM_MANIFEST = "work.bddmanifest"     # boot, catalog and system lines
STANDARD_HEADERS_MANIFEST = "bcc.bddmanifest"


class SourceDiscError(Exception):
    """A problem that stops the build; the message names the file or the limit."""


def disc_name(path):
    stem, ext = os.path.splitext(os.path.basename(path))
    if ext not in EXTENSIONS:
        raise SourceDiscError("{}: no disc extension for {}".format(path, ext))
    name = NAME_ALIASES.get(stem, stem).upper()
    full = "{}.{}".format(name, EXTENSIONS[ext])
    try:
        mk._parse_name(full, path)
    except mk.MkdiscError as e:
        raise SourceDiscError("{}: {} (add it to NAME_ALIASES)".format(path, e))
    return full


def standard_headers():
    """The disc names of the headers on the compiler disc (its kind=text lines)."""
    return {"{}.{}".format(line.name, line.ext)
            for line in mk.parse_manifest(os.path.join(SRC, STANDARD_HEADERS_MANIFEST))
            if line.kind == "text"}


def system_lines():
    """The boot, catalog and system lines of work.bddmanifest, with absolute sources."""
    lines = []
    with open(os.path.join(SRC, SYSTEM_MANIFEST)) as f:
        for raw in f:
            text = raw.split("#", 1)[0].split()
            if not text:
                continue
            if text[1] != "-":
                text[1] = os.path.join(SRC, text[1])
            lines.append(text)
    return lines


def tracked_files(folder):
    """The names of the git-tracked files directly in src/<folder> (build outputs are never tracked)."""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--", "."], cwd=os.path.join(SRC, folder),
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise SourceDiscError("src/{}: cannot list the tracked files with git ({})".format(folder, e))
    return sorted(name for name in out.decode().split("\0") if name and "/" not in name)


def disc_sources(disc):
    """[(host path, disc name)] of a disc, sorted by disc name; duplicate names are an error."""
    skip = standard_headers() if disc == "srcbdos" else set()
    found = {}
    for folder, patterns in DISCS[disc]:
        base = os.path.join(SRC, folder)
        for entry in tracked_files(folder):
            path = os.path.join(base, entry)
            if not any(fnmatch.fnmatch(entry, p) for p in patterns) or folder + "/" + entry in EXCLUDED:
                continue
            name = disc_name(path)
            if name in skip:
                continue
            if name in found:
                raise SourceDiscError("{} and {} both map to {}".format(found[name], path, name))
            found[name] = path
    return [(found[name], name) for name in sorted(found)]


def text_error(path):
    """The first TextEd error of a host file, or None."""
    try:
        with open(path, "rb") as f:
            ftool_text.encode_text(f.read())
    except ftool_text.TextError as e:
        return str(e)
    return None


def write_manifest(path, disc, sources):
    with open(path, "w", newline="\n") as f:
        f.write("# Source disc {}, generated by scripts/make_source_discs.py.\n".format(disc))
        for columns in system_lines():
            f.write("  ".join(columns) + "\n")
        for host, name in sources:
            f.write("{:<13} {}  RW  kind=text\n".format(name, host))


def build(disc, out_dir):
    sources = disc_sources(disc)
    invalid = [(host, name, err) for host, name in sources for err in [text_error(host)] if err]
    bad = {h for h, _, _ in invalid}
    sources = [(h, n) for h, n in sources if h not in bad]
    out = os.path.join(out_dir, disc + ".bdd")
    with tempfile.TemporaryDirectory() as tmp:
        manifest = os.path.join(tmp, disc + ".bddmanifest")
        write_manifest(manifest, disc, sources)
        mk.mkdisc(manifest, out)
    with open(out, "rb") as f:
        free = mk.free_sectors_of_image(f.read())
    print("{}: {} files, {} free sectors".format(os.path.relpath(out, ROOT), len(sources), free))
    for rel, reason in sorted(EXCLUDED.items()):
        folder, entry = rel.split("/", 1)
        if any(f == folder and any(fnmatch.fnmatch(entry, p) for p in ps) for f, ps in DISCS[disc]):
            print("  excluded src/{}: {}".format(rel, reason))
    for host, name, err in invalid:
        print("  skipped {} ({}): {}".format(os.path.relpath(host, ROOT), name, err))


def main():
    try:
        for disc in DISCS:
            build(disc, SRC)
    except (SourceDiscError, mk.MkdiscError, OSError) as e:
        print("error: {}".format(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
