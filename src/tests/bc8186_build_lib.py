"""The experiment A build (#215): all-bc8186 BDOS.SYS, libraries and tools, and the bc8186 discs (test support).

Not a test module. A pure host build into a folder the caller gives; nothing is written in the source tree. It
mirrors `buildos` / `buildasm` / `bcl` with the file lists written out here (not parsed from the shell scripts):

* `build_objects` / `build_program`: one flat staging folder per CPU, `<folder>/bc8183` or `<folder>/bc8186`,
  holding copies of the sources, the objects (the assembly modules with `bc81asmc --obj`, the B libraries with
  `bc --obj [--cpu]`) and the linked programs (`blink.py`). The bc8186 folder also has `RT8186` and the bc8186
  variant of `BDIOA` (src/bc/bc8186/bdioa.basm); the bc8183 folder has the normal `BDIOA`. A bc8186 program links
  only bc8186 B objects (G21, no mixed link); the assembly modules and `RUNTIME` are the same sources.
* `build_experiment`: the whole thing (BDOS.SYS, BCC, BCC2, BCC3, BLINK as bc8186) and then
* `build_discs`: copies of os.bdd and bcc.bdd, made by `ftool_mkdisc` from staged copies of the manifests in which
  only BDOS.SYS (both discs) and the four tools (bcc.bdd) come from the bc8186 build. Every other file is the
  normal build's, so those outputs (`buildos`, `buildtools`, `buildapps`, `makedisc`) must exist: the library
  fails with a `BuildError` naming the missing files.

The API takes the output folder explicitly and returns paths. The normal tree is read only.
"""
import dataclasses
import os
import shutil
import subprocess
import sys

import ftool_mkdisc

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BC = os.path.join(SRC, "bc", "bc.py")
ASMC = os.path.join(SRC, "bc81asmc", "bc81asmc.py")
BLINK = os.path.join(SRC, "blink.py")
BDOS_DIR = os.path.join(SRC, "bdos")
BCC64_DIR = os.path.join(SRC, "bcc64")
RUNTIME_BASM = os.path.join(SRC, "bc", "runtime.basm")
RT8186_BASM = os.path.join(SRC, "bc", "bc8186", "rt8186.basm")
BDIOA_VARIANT = os.path.join(SRC, "bc", "bc8186", "bdioa.basm")

CPU_8183 = "bc8183"
CPU_8186 = "bc8186"
CPUS = (CPU_8183, CPU_8186)

# bdos (src/bdos): B libraries, assembly modules, and the BDOS.SYS main program (buildos)
BDOS_LIBRARIES = ("std", "stdio", "strings", "stdmem", "bdostls", "bdosargs", "bdosh", "bdioh", "bdio", "random")
BDOS_ASM = ("stda", "stdioa", "stringsa", "stdmema", "bdosha", "bdioa", "bdosa")
BDOS_MAIN = "bdos"
# bcc64 (src/bcc64): B libraries, assembly modules and the four tools linked for the bcc disc (buildasm)
BCC_LIBRARIES = ("rdr", "pre", "bofw", "basmi")
BCC_ASM = ("basma", "basm2a")
BCC_TOOLS = ("bcc", "bcc2", "bcc3", "blink")

# the disc files that come from the bc8186 build, per manifest (everything else is the normal build's)
SWAP_OS = ("BDOS.SYS",)
SWAP_BCC = ("BDOS.SYS", "BCC.PRG", "BCC2.PRG", "BCC3.PRG", "BLINK.PRG")
MANIFEST_OS = "disc.bddmanifest"
MANIFEST_BCC = "bcc.bddmanifest"


class BuildError(Exception):
    """A step of the experiment build failed, or an input it needs is missing."""


@dataclasses.dataclass
class Experiment:
    """What `build_experiment` made (all paths absolute, under the given folder)."""
    folder: str
    bdos_sys: str = ""
    tools: dict = dataclasses.field(default_factory=dict)       # 'bcc' -> .../bcc.prg
    objects: dict = dataclasses.field(default_factory=dict)     # 'std' -> .../std.o (the bc8186 objects)
    basm_texts: dict = dataclasses.field(default_factory=dict)  # 'std' -> .../std.obj.basm (generated text)
    discs: dict = dataclasses.field(default_factory=dict)       # 'os' / 'bcc' -> image path
    maps: dict = dataclasses.field(default_factory=dict)        # 'bdos' -> .../bdos.map
    program_objects: dict = dataclasses.field(default_factory=dict)  # 'bdos' / 'bcc' -> .../bcc.o (BDOS + the tools)
    program_texts: dict = dataclasses.field(default_factory=dict)    # 'bdos' / 'bcc' -> .../bcc.obj.basm


def run_tool(command, cwd=None):
    """Runs a host tool with stdin closed; raises BuildError with the output tail when it fails."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run([sys.executable] + command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        tail = (result.stderr + result.stdout)[-2000:]
        raise BuildError("%s failed (exit %d):\n%s" % (" ".join(command[1:]), result.returncode, tail))
    return result


def check_cpu(cpu):
    if cpu not in CPUS:
        raise BuildError("unknown cpu %r (expected one of %s)" % (cpu, ", ".join(CPUS)))


def cpu_dir(folder, cpu):
    """The flat staging folder of one CPU's build."""
    check_cpu(cpu)
    return os.path.join(os.path.abspath(folder), cpu)


def _copy(path, folder, name=None):
    shutil.copyfile(path, os.path.join(folder, name or os.path.basename(path)))


def stage_sources(folder, cpu, bcc=False):
    """Copies the sources of a CPU's build into its staging folder (created, not cleaned) and returns it:
    the bdos .b/.h files, the bdos assembly modules, runtime.basm and, for bc8186, rt8186.basm and the BDIOA
    variant as bdioa.basm; with bcc=True the bcc64 sources and its assembly modules too."""
    work = cpu_dir(folder, cpu)
    os.makedirs(work, exist_ok=True)
    for name in sorted(os.listdir(BDOS_DIR)):
        if name.endswith((".b", ".h")):
            _copy(os.path.join(BDOS_DIR, name), work)
    for module in BDOS_ASM:
        if cpu == CPU_8186 and module == "bdioa":
            _copy(BDIOA_VARIANT, work, "bdioa.basm")
        else:
            _copy(os.path.join(BDOS_DIR, module + ".basm"), work)
    _copy(RUNTIME_BASM, work)
    if cpu == CPU_8186:
        _copy(RT8186_BASM, work)
    if bcc:
        for name in sorted(os.listdir(BCC64_DIR)):
            if name.endswith((".b", ".h")):
                _copy(os.path.join(BCC64_DIR, name), work)
        for module in BCC_ASM:
            _copy(os.path.join(BCC64_DIR, module + ".basm"), work)
    return work


def assemble(work, name, cpu):
    """bc81asmc --obj on work/name.basm (bc8186 only for modules that need it); returns the .o path."""
    command = [ASMC, "--obj"] + (["--cpu", cpu] if cpu == CPU_8186 else []) + [os.path.join(work, name + ".basm")]
    run_tool(command)
    return os.path.join(work, name + ".o")


def compile_b(work, name, cpu):
    """bc --obj [--cpu bc8186] work/name.b; returns (.o path, generated .obj.basm path)."""
    command = [BC, "--obj"] + (["--cpu", cpu] if cpu == CPU_8186 else []) + [os.path.join(work, name + ".b")]
    run_tool(command)
    return os.path.join(work, name + ".o"), os.path.join(work, name + ".obj.basm")


def link(work, name):
    """blink.py work/name (the objects and RUNTIME are found in work); returns (.prg path, .map path)."""
    prg = os.path.join(work, name + ".prg")
    map_path = os.path.join(work, name + ".map")
    run_tool([BLINK, os.path.join(work, name), "--lib", work, "--map", map_path])
    return prg, map_path


def build_objects(folder, cpu, libraries=BDOS_LIBRARIES, asm_modules=None, bcc_libraries=(), bcc=False):
    """Stages the sources and builds the objects of one CPU: RUNTIME, `RT8186` (bc8186), the assembly modules
    (default: the bdos ones, plus the bcc64 ones with bcc=True), the B libraries and `bcc_libraries` (bcc64).
    Returns (staging folder, {name: .o path}, {name: generated .obj.basm path})."""
    check_cpu(cpu)
    work = stage_sources(folder, cpu, bcc=bcc or bool(bcc_libraries))
    if asm_modules is None:
        asm_modules = BDOS_ASM + (BCC_ASM if bcc else ())
    objects = {"runtime": assemble(work, "runtime", CPU_8183)}
    if cpu == CPU_8186:
        objects["rt8186"] = assemble(work, "rt8186", CPU_8186)
    for module in asm_modules:
        objects[module] = assemble(work, module, CPU_8186 if (cpu == CPU_8186 and module == "bdioa") else CPU_8183)
    texts = {}
    for library in tuple(libraries) + tuple(bcc_libraries):
        objects[library], texts[library] = compile_b(work, library, cpu)
    return work, objects, texts


def build_program(folder, cpu, name, text=None):
    """Compiles and links the B program `name` in the CPU's staging folder against the objects built there
    (build_objects first). `text` (str) writes `name.b` there first; without it `name.b` must be staged
    already. Returns the .prg path."""
    work = cpu_dir(folder, cpu)
    if text is not None:
        with open(os.path.join(work, name + ".b"), "w", newline="\n") as handle:
            handle.write(text)
    if not os.path.isfile(os.path.join(work, name + ".b")):
        raise BuildError("%s.b is not in %s (stage it, or pass its text)" % (name, work))
    compile_b(work, name, cpu)
    return link(work, name)[0]


def _resolve_manifest(text, manifest_dir, swaps):
    """[(raw line, columns, resolved source path or None)] of a manifest: every source path absolute (relative
    paths are relative to `manifest_dir`), the files named in `swaps` ({DISC NAME: path}) taken from there. The
    catalog line (`-`) and lines that are no file lines have no path. A name in `swaps` the manifest does not
    list is a BuildError."""
    entries = []
    swapped = []
    for raw in text.splitlines():
        columns = raw.partition("#")[0].split()
        path = None
        if len(columns) >= 3:
            name = columns[0].upper()
            if name in swaps:
                path = os.path.abspath(swaps[name])
                swapped.append(name)
            elif columns[1] != "-":
                path = os.path.abspath(os.path.join(manifest_dir, columns[1]))
        entries.append((raw, columns, path))
    missing = sorted(set(swaps) - set(swapped))
    if missing:
        raise BuildError("the manifest does not list %s" % ", ".join(missing))
    return entries, swapped


def _write_manifest(entries, source_of):
    """The manifest text of `entries` with the source column of each file line given by source_of(columns, path)."""
    out = []
    for raw, columns, path in entries:
        if path is None:
            out.append(raw)
            continue
        comment = raw.partition("#")[1:]
        out.append("  ".join([columns[0], source_of(columns, path)] + columns[2:]) + "".join(comment))
    return "\n".join(out) + "\n"


def stage_manifest(text, manifest_dir, swaps):
    """The text of a staged copy of a disc manifest: every source path made absolute (relative paths are
    relative to `manifest_dir`), and the files named in `swaps` ({DISC NAME: path}) taken from there. The
    catalog line (`-`) stays. Returns (staged text, [the NAMEs swapped]); a name in `swaps` the manifest does not
    list is a BuildError. (Paths with whitespace cannot be written into a manifest column: build_disc copies
    the sources then, see `build_disc`.)"""
    entries, swapped = _resolve_manifest(text, manifest_dir, swaps)
    return _write_manifest(entries, lambda columns, path: path), swapped


def staged_sources(staged_text):
    """[(DISC NAME, source path)] of a staged manifest (the catalog's `-` excluded)."""
    found = []
    for raw in staged_text.splitlines():
        columns = raw.split("#", 1)[0].split()
        if len(columns) >= 3 and columns[1] != "-":
            found.append((columns[0].upper(), columns[1]))
    return found


def missing_sources(staged_text):
    """The sources of a staged manifest that do not exist (a normal-build output that was not built)."""
    return [(name, path) for name, path in staged_sources(staged_text) if not os.path.isfile(path)]


def build_disc(folder, manifest_name, image_name, swaps, src=SRC):
    """Builds one bc8186 disc image `folder/image_name` from the staged copy of `src/manifest_name`. Manifest
    columns are whitespace-delimited: when a source path contains whitespace the sources are copied to
    `folder/files/NAME` and named there by that relative path (ftool_mkdisc resolves it against the manifest)."""
    manifest = os.path.join(src, manifest_name)
    with open(manifest, "r", encoding="utf-8") as handle:
        text = handle.read()
    entries, _ = _resolve_manifest(text, src, swaps)
    missing = [(columns[0].upper(), path) for _, columns, path in entries if path and not os.path.isfile(path)]
    if missing:
        names = ", ".join("%s (%s)" % (name, os.path.relpath(path, src)) for name, path in missing)
        raise BuildError("normal build outputs missing for %s: %s; run src/buildos, buildtools, buildapps "
                         "and makedisc first" % (manifest_name, names))
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    if any(len(path.split()) != 1 or path != path.strip() for _, _, path in entries if path):
        files = os.path.join(folder, "files")
        os.makedirs(files, exist_ok=True)

        def relocate(columns, path):
            shutil.copyfile(path, os.path.join(files, columns[0].upper()))
            return "files/" + columns[0].upper()

        staged = _write_manifest(entries, relocate)
    else:
        staged = _write_manifest(entries, lambda columns, path: path)
    staged_path = os.path.join(folder, manifest_name)
    with open(staged_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(staged)
    image = os.path.join(folder, image_name)
    try:
        ftool_mkdisc.mkdisc(staged_path, image)
    except ftool_mkdisc.MkdiscError as error:
        raise BuildError("mkdisc %s: %s" % (manifest_name, error))
    return image


def build_experiment(folder, discs=True):
    """The whole experiment build into `folder` (which must not be inside the source tree's build outputs):
    the bc8186 BDOS.SYS and tools, the bc8186 objects and, with discs=True, the two disc images."""
    folder = os.path.abspath(folder)
    work, objects, texts = build_objects(folder, CPU_8186, bcc_libraries=BCC_LIBRARIES, bcc=True)
    result = Experiment(folder, objects=objects, basm_texts=texts)
    result.program_objects[BDOS_MAIN], result.program_texts[BDOS_MAIN] = compile_b(work, BDOS_MAIN, CPU_8186)
    result.bdos_sys, result.maps[BDOS_MAIN] = link(work, BDOS_MAIN)
    for tool in BCC_TOOLS:
        result.program_objects[tool], result.program_texts[tool] = compile_b(work, tool, CPU_8186)
        result.tools[tool], result.maps[tool] = link(work, tool)
    if discs:
        disc_folder = os.path.join(folder, "discs")
        swaps_os = {"BDOS.SYS": result.bdos_sys}
        swaps_bcc = dict(swaps_os, **{"%s.PRG" % tool.upper(): path for tool, path in result.tools.items()})
        result.discs["os"] = build_disc(disc_folder, MANIFEST_OS, "os.bdd", swaps_os)
        result.discs["bcc"] = build_disc(disc_folder, MANIFEST_BCC, "bcc.bdd", swaps_bcc)
    return result
