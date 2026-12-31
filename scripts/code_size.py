#!/usr/bin/env python3
"""Measure the code size of every B program and track it in src/bc/code_size.csv.

Code-size tracking is metrics only: it never fails CI or the unit suite. Sizes are reported and
recorded; the only non-zero exits are for a program that fails to build (or the optional --check).

Usage (from any directory):
    python3 scripts/code_size.py            report: a Markdown table of program, start, bytes,
                                            hex size and the change against the CSV. Also appended
                                            to $GITHUB_STEP_SUMMARY when that is set. Exit 0 even
                                            when sizes differ from the CSV; exit 1 only if a
                                            program fails to build (its name goes to stderr).
    python3 scripts/code_size.py --check    optional local command, not run by CI or the unit suite: like
                                            the report, but exit 1 when any program differs from its
                                            latest CSV row (size or code), has no row, or a row names a
                                            program that no longer exists.
    python3 scripts/code_size.py --record   append a row for every changed or new program (and an
                                            empty-bytes row for a removed one) dated today (UTC).
                                            Nothing is appended when nothing changed.
    --csv FILE and --root DIR (the folder holding src/) override the defaults; for tests.

A program is a .b file directly in src/bdos/, src/bc/code/ or src/bcc64/ that defines main (the other files
are include libraries). Ids look like bdos/ls, code/funrec and bcc64/basm. The shared B modules in MODULES (src/bcc64: module/rdr, module/pre,
module/bofw) are measured too, as rows like the programs'. A module's bytes are those of a probe
program (#code 0x4000, the module's includes, a main that calls every function prototyped in the
module's .h with zero arguments behind a condition that is false at run time) minus the same
probe without the calls; dead-code elimination makes the difference the module's own code. The
probes are generated in the temp copy only, start is 0x4000 and basm_sha is that of the probe with
the calls. A --root without a module's .b and .h skips the module. Every program is compiled by a
fresh bc.py process and assembled in a temp copy of the sources, so the repo tree is never
written to. The size is len(context.bytes) of the assembler, i.e. the codelen of the .btap.

Besides the flat programs, every disc program is measured as linked (#126): ids prg/<stem> (prg/bdos,
prg/ls, prg/basm ...) come from the .prg sources the manifests src/disc.bddmanifest,
src/utils.bddmanifest and src/basm.bddmanifest name (a root without them has no prg/ ids). The
images are built in the temp copy of src/ by the real scripts (./buildos && ./buildtools &&
./buildapps, run through bash on LF copies of the scripts), never in the repo tree. For a prg/
row start is the #code of the blink map (the org line), bytes is the length of the linked image
and basm_sha is the first 12 hex digits of the SHA-256 of the image itself. The composed BDOS.SYS
(prg/bdos128, build/bdos128/bdos128.prg from src/bdos128.py) has no map of its own: its start is the
org line of bdosinst.map beside it, the installer, the first part of the image; the image must begin
with the bytes of bdosinst.bin, or the row fails. Its bytes and hash cover the whole image.

The CSV is an append-only log, header date,program,start,bytes,basm_sha. basm_sha is the first
12 hex digits of the SHA-256 of the LF-normalised .basm (of the .prg image for a prg/ row), so a
code change of the same size is caught too. For each program the last row is its expected state. Standard library only
(Python >= 3.10); bc and the assembler need parsy.
"""

import argparse
import contextlib
import csv
import datetime
import hashlib
import importlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)
CSV_REL = os.path.join("src", "bc", "code_size.csv")
HEADER = ["date", "program", "start", "bytes", "basm_sha"]
RECORD_COMMAND = "python3 scripts/code_size.py --record"

# (id prefix, folder relative to the root)
SOURCE_DIRS = (("bdos", os.path.join("src", "bdos")),
               ("code", os.path.join("src", "bc", "code")))

# Programs of the BC64 toolchain in src/bcc64 (BASM, BASM2): ids bcc64/basm and bcc64/basm2. They include the bdos
# libraries, so they are built in the temp folder that holds the bdos sources and the bcc64 sources together.
PROGRAM_DIRS = (("bcc64", os.path.join("src", "bcc64")),)

# Shared B modules of the BC64 toolchain: (name in src/bcc64, includes the probe needs before the module, #heap of the probe)
MODULES = (("rdr", ("std.b", "bdosh.b"), 0xe100),
           ("pre", ("std.b", "bdosh.b", "rdr.b"), 0xe100),
           ("bofw", ("std.b", "bdosh.b"), 0xe100))
MODULE_DIR = os.path.join("src", "bcc64")
PROTO_RE = re.compile(r"^\s*(?:byte|word)\s+(\w+)\s*\(([^)]*)\)\s*$", re.MULTILINE)

# Manifests (relative to src/) naming the linked .prg images of the disc programs, and the scripts that build them
PRG_MANIFESTS = ("disc.bddmanifest", "utils.bddmanifest", "basm.bddmanifest")
PRG_BUILD = "./buildos && ./buildtools && ./buildapps"
# not copied into the temp src/: tests and build outputs (the scripts rebuild them)
PRG_COPY_IGNORE = shutil.ignore_patterns("__pycache__", "tests", "build", "node_modules", "*.o", "*.prg", "*.map",
                                         "*.btap", "*.lst", "*.bdd", "*.dmp")
MAIN_RE = re.compile(r"^\s*\w+\s+main\s*\(", re.MULTILINE)
# Composed images without a map of their own (src/bdos128.py writes bdos128.prg, BDOS.SYS): image name -> its first part,
# whose map beside the image gives the start address (#307, A1). The part's map is that of the installer, at 0x0f00.
COMPOSED_IMAGES = {"bdos128.prg": "bdosinst"}


class Measurement:
    def __init__(self, start, size, sha):
        self.start = start
        self.size = size
        self.sha = sha


def discover(root):
    """Return {program id: path of its .b} for every .b with a main, sorted by id."""
    found = {}
    for prefix, rel in SOURCE_DIRS + PROGRAM_DIRS:
        folder = os.path.join(root, rel)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not name.endswith(".b") or not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf8") as handle:
                if MAIN_RE.search(handle.read()):
                    found["%s/%s" % (prefix, name[:-2])] = path
    return dict(sorted(found.items()))


def discover_prg(root):
    """Return {prg/<stem>: path of the .prg relative to src/} from the .prg sources of the manifests."""
    found = {}
    for manifest in PRG_MANIFESTS:
        path = os.path.join(root, "src", manifest)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf8") as handle:
            for line in handle:
                columns = line.split("#", 1)[0].split()
                if len(columns) >= 2 and columns[1].endswith(".prg"):
                    found.setdefault("prg/" + os.path.basename(columns[1])[:-4], columns[1])
    return dict(sorted(found.items()))


def measure_image(prg_path):
    """Measure a linked image: start = org of its blink map, bytes = image length, sha = hash of the image.

    An image without a map of its own is measured only when it is a composed image of COMPOSED_IMAGES: its start is
    the org of the map of its first part, beside it, after a check that the image begins with that part's bytes.
    """
    name = os.path.basename(prg_path)
    with open(prg_path, "rb") as handle:
        image = handle.read()
    map_path = prg_path[:-4] + ".map"
    if not os.path.isfile(map_path) and name in COMPOSED_IMAGES:
        part = COMPOSED_IMAGES[name]
        folder = os.path.dirname(prg_path)
        map_path = os.path.join(folder, part + ".map")
        binary = os.path.join(folder, part + ".bin")
        if not os.path.isfile(map_path) or not os.path.isfile(binary):
            raise ValueError("%s has no map; its first part %s.map or %s.bin is missing" % (name, part, part))
        with open(binary, "rb") as handle:
            head = handle.read()
        if not image.startswith(head):
            raise ValueError("%s does not begin with the bytes of %s.bin" % (name, part))
    with open(map_path, "r", encoding="utf8") as handle:
        match = re.search(r"^;\s*org\s+0x([0-9a-fA-F]+)", handle.read(), re.MULTILINE)
    if match is None:
        raise ValueError("no org line in the map of " + name)
    return Measurement(int(match.group(1), 16), len(image), hashlib.sha256(image).hexdigest()[:12])


def build_linked(root, tmp):
    """Build the linked images in a temp copy of root/src (tmp/src); return (that src folder, error or None)."""
    src = os.path.join(tmp, "src")
    shutil.copytree(os.path.join(root, "src"), src, ignore=PRG_COPY_IGNORE)
    for name in os.listdir(src):  # the worktree may show CRLF scripts: bash needs LF, and the exec bit
        path = os.path.join(src, name)
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                data = handle.read()
            if data.startswith(b"#!"):
                with open(path, "wb") as handle:
                    handle.write(data.replace(b"\r\n", b"\n"))
                os.chmod(path, 0o755)
    completed = subprocess.run(["bash", "-c", PRG_BUILD], cwd=src, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        return src, "link build failed: " + (completed.stderr.strip() or completed.stdout.strip())[-500:]
    return src, None


def discover_modules(root):
    """Return {module id: (name, includes, heap)} for the MODULES whose .b and .h exist under root."""
    folder = os.path.join(root, MODULE_DIR)
    return {"module/" + name: (name, includes, heap) for name, includes, heap in MODULES
            if os.path.isfile(os.path.join(folder, name + ".b"))
            and os.path.isfile(os.path.join(folder, name + ".h"))}


def prototypes(header_text):
    """Return [(function name, parameter count)] for the prototypes in a module header."""
    found = []
    for match in PROTO_RE.finditer(header_text):
        params = match.group(2).strip()
        found.append((match.group(1), len(params.split(",")) if params else 0))
    return found


def probe_source(name, includes, heap, header_text, with_calls, dependency_headers=()):
    """The probe program text: the includes and the module, and main with (or without) the calls.
    The functions of the dependency modules (their headers) are called in both variants, so the code
    the module reaches in them is not counted as the module's own."""
    lines = ["#code 0x4000", "#heap 0x%04x" % heap, ""]
    lines += ["#include " + include for include in includes]
    lines += ["#include %s.b" % name, "", "byte main()", "{"]
    calls = [prototype for text in dependency_headers for prototype in prototypes(text)]
    if with_calls:
        calls += prototypes(header_text)
    if calls:
        lines += ["    if(peek16(0) = 0x1234)", "    {"]
        for function, count in calls:
            lines.append("        %s(%s);" % (function, ", ".join(["0"] * count)))
        lines.append("    }")
    lines += ["    return 0;", "}", ""]
    return "\n".join(lines)


def basm_sha(text):
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf8")).hexdigest()[:12]


_ASSEMBLER = None


def load_assembler():
    folder = os.path.join(ROOT, "src", "bc81asmc")
    if folder not in sys.path:
        sys.path.append(folder)
    # Load bc81asmc.py by path: with src/ on sys.path (editable install) the package
    # src/bc81asmc/__init__.py would shadow the module of the same name.
    global _ASSEMBLER
    if _ASSEMBLER is None:
        spec = importlib.util.spec_from_file_location(
            "_code_size_bc81asmc", os.path.join(folder, "bc81asmc.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _ASSEMBLER = module
    return _ASSEMBLER, importlib.import_module("bc81asmc_grammar")


def assemble(basm_text):
    """Assemble the text; return (start address, byte count)."""
    asm, grammar = load_assembler()
    with contextlib.redirect_stdout(io.StringIO()):  # the assembler prints a summary line
        context = asm.compile(grammar.program.parse(basm_text), False)
    return context.startaddr, len(context.bytes)


def measure_all(root, ids=None):
    """Measure the programs under root in a temp copy.

    Return (results {id: Measurement}, failures {id: message}). ids limits the programs.
    """
    programs = discover(root)
    if ids is not None:
        programs = {key: value for key, value in programs.items() if key in ids}
    results, failures = {}, {}
    bc_py = os.path.join(ROOT, "src", "bc", "bc.py")
    with tempfile.TemporaryDirectory(prefix="code_size_") as tmp:
        for prefix, rel in SOURCE_DIRS:
            folder = os.path.join(root, rel)
            if not os.path.isdir(folder):
                continue
            os.makedirs(os.path.join(tmp, prefix))
            for name in os.listdir(folder):
                if name.endswith((".b", ".h")) or (
                        # hand-written .basm library modules (#link NAME); a .basm next to a .b is compiler output
                        name.endswith(".basm") and not os.path.isfile(os.path.join(folder, name[:-5] + ".b"))):
                    shutil.copyfile(os.path.join(folder, name), os.path.join(tmp, prefix, name))
        # the module probes are built in tmp/bdos, next to the bdos libraries they include
        module_folder = os.path.join(root, MODULE_DIR)
        if os.path.isdir(module_folder) and os.path.isdir(os.path.join(tmp, "bdos")):
            for name in os.listdir(module_folder):
                if name.endswith((".b", ".h")) or (
                        # hand-written .basm modules of BASM/BASM2 and PRE (basma, basm2a, prea), as above
                        name.endswith(".basm") and not os.path.isfile(os.path.join(module_folder, name[:-5] + ".b"))):
                    shutil.copyfile(os.path.join(module_folder, name), os.path.join(tmp, "bdos", name))

        def build(source):
            """Compile and assemble a .b; return (text, start, size, error message or None)."""
            completed = subprocess.run(
                [sys.executable, bc_py, source], cwd=os.path.join(ROOT, "src", "bc"),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace")
            if completed.returncode != 0:
                return None, 0, 0, "bc failed: " + (completed.stderr.strip() or completed.stdout.strip())
            with open(source[:-2] + ".basm", "r", encoding="utf8") as handle:
                text = handle.read()
            try:
                start, size = assemble(text)
            except Exception as error:  # parse and assembler errors; the name is what matters
                return None, 0, 0, "assembler failed: %s: %s" % (type(error).__name__, error)
            return text, start, size, None

        for program in programs:
            source = os.path.join(tmp, *program.split("/")) + ".b"
            if program.split("/")[0] in dict(PROGRAM_DIRS):
                source = os.path.join(tmp, "bdos", program.split("/")[1] + ".b")
            text, start, size, error = build(source)
            if error:
                failures[program] = error
                continue
            results[program] = Measurement(start, size, basm_sha(text))
        modules = discover_modules(root)
        if ids is not None:
            modules = {key: value for key, value in modules.items() if key in ids}
        for module, (name, includes, heap) in modules.items():
            with open(os.path.join(root, MODULE_DIR, name + ".h"), "r", encoding="utf8") as handle:
                header_text = handle.read()
            dependency_headers = []
            for include in includes:
                if include.endswith(".b") and include[:-2] in [known for known, _, _ in MODULES]:
                    dependency = os.path.join(root, MODULE_DIR, include[:-2] + ".h")
                    if os.path.isfile(dependency):
                        with open(dependency, "r", encoding="utf8") as handle:
                            dependency_headers.append(handle.read())
            measured = {}
            for with_calls in (True, False):
                source = os.path.join(tmp, "bdos", "_probe_%s_%s.b" % (name, "calls" if with_calls else "none"))
                with open(source, "w", encoding="utf8", newline="\n") as handle:
                    handle.write(probe_source(name, includes, heap, header_text, with_calls, dependency_headers))
                measured[with_calls] = build(source)
            error = measured[True][3] or measured[False][3]
            if error:
                failures[module] = error
                continue
            text, start, size, _ = measured[True]
            results[module] = Measurement(start, size - measured[False][2], basm_sha(text))
        images = discover_prg(root)
        if ids is not None:
            images = {key: value for key, value in images.items() if key in ids}
        if images:
            src, error = build_linked(root, tmp)
            for image, rel in images.items():
                if error:
                    failures[image] = error
                    continue
                try:
                    results[image] = measure_image(os.path.join(src, *rel.split("/")))
                except (OSError, ValueError) as problem:
                    failures[image] = "linked image not measured: %s" % problem
    return results, failures


def read_log(path):
    """Return {program: latest row dict} (a row with empty bytes means the program is gone)."""
    latest = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("program"):
                    latest[row["program"]] = row
    return latest


def expected(latest):
    """Programs a check expects: the latest row has a size."""
    return {key: row for key, row in latest.items() if row.get("bytes")}


def compare(results, latest, present=None):
    """Return a list of (program, kind, old row or None) for every mismatch, sorted by program.

    kind is "size", "code" (same size, other hash), "new" or "removed". present is the set of
    program ids that still exist (default: the measured ones); a failed build is not removed.
    """
    want = expected(latest)
    present = set(results) if present is None else present
    changes = []
    for program, found in results.items():
        row = want.get(program)
        if row is None:
            changes.append((program, "new", None))
        elif int(row["bytes"]) != found.size:
            changes.append((program, "size", row))
        elif row["basm_sha"] != found.sha:
            changes.append((program, "code", row))
    for program, row in want.items():
        if program not in present:
            changes.append((program, "removed", row))
    return sorted(changes, key=lambda change: change[0])


def describe(change, results):
    program, kind, row = change
    if kind == "new":
        return "%s: new program, %d bytes" % (program, results[program].size)
    if kind == "size":
        return "%s: %s -> %d bytes" % (program, row["bytes"], results[program].size)
    if kind == "code":
        return "%s: code changed, same size (%s bytes)" % (program, row["bytes"])
    return "%s: removed (was %s bytes)" % (program, row["bytes"])


def append_rows(path, rows):
    """Append rows (lists of strings) to the CSV, writing the header first if it is new."""
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    lead = ""
    if not new_file:
        with open(path, "rb") as handle:
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                lead = "\n"
    with open(path, "a", encoding="utf8", newline="") as handle:
        if lead:
            handle.write(lead)
        writer = csv.writer(handle, lineterminator="\n")
        if new_file:
            writer.writerow(HEADER)
        writer.writerows(rows)


def record(path, results, changes, today):
    """Append the rows for the changes; return how many were written."""
    rows = []
    for program, kind, _ in changes:
        if kind == "removed":
            rows.append([today, program, "", "", ""])
        else:
            found = results[program]
            rows.append([today, program, "0x%04x" % found.start, str(found.size), found.sha])
    if rows:
        append_rows(path, rows)
    return len(rows)


def report_table(results, latest):
    """Return the Markdown table of the measurements with the change against the log."""
    want = expected(latest)
    lines = ["| program | start | bytes | hex | change |",
             "| :--- | :--- | ---: | ---: | ---: |"]
    total, total_delta = 0, 0
    for program, found in results.items():
        row = want.get(program)
        if row is None:
            change = "new"
        else:
            delta = found.size - int(row["bytes"])
            total_delta += delta
            if delta:
                change = "%+d" % delta
            elif row["basm_sha"] != found.sha:
                change = "0 (code changed)"
            else:
                change = "0"
        total += found.size
        lines.append("| %s | 0x%04x | %d | 0x%04x | %s |" % (program, found.start, found.size,
                                                                found.size, change))
    lines.append("| **total** | | **%d** | 0x%04x | %+d |" % (total, total, total_delta))
    return "\n".join(lines) + "\n"


def today_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure and track the code size of the B programs.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="optional local check: exit 1 when a program differs from its latest CSV row")
    mode.add_argument("--record", action="store_true",
                      help="append rows for the changed, new and removed programs")
    parser.add_argument("--csv", help="the size log (default: %s)" % CSV_REL)
    parser.add_argument("--root", default=ROOT, help="the folder holding src/ with the sources")
    args = parser.parse_args(argv)
    csv_path = args.csv or os.path.join(args.root, CSV_REL)

    results, failures = measure_all(args.root)
    for program, message in failures.items():
        sys.stderr.write("%s: %s\n" % (program, message))
    latest = read_log(csv_path)
    changes = compare(results, latest, set(discover(args.root)) | set(discover_modules(args.root)) | set(discover_prg(args.root)))

    if args.record:
        if failures:
            sys.stderr.write("not recording: %d program(s) failed to build\n" % len(failures))
            return 1
        count = record(csv_path, results, changes, today_utc())
        for change in changes:
            print(describe(change, results))
        print("recorded %d row(s) in %s" % (count, csv_path))
        return 0

    table = report_table(results, latest)
    sys.stdout.write(table)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf8", newline="") as handle:
            handle.write("### Code size\n\n" + table + "\n")
    if failures:
        return 1
    if args.check and changes:
        sys.stderr.write("code size differs from %s:\n" % CSV_REL)
        for change in changes:
            sys.stderr.write("  " + describe(change, results) + "\n")
        sys.stderr.write("if the change is intended, run: %s\n" % RECORD_COMMAND)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
