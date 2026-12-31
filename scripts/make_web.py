#!/usr/bin/env python3
"""Assemble the static site of the web console from the sources and the build outputs.

Usage (from any directory inside a full clone, after the build):
    python3 scripts/make_web.py [--out DIR]
    python3 -m http.server -d dist/web

Build first (in src/): ./buildos && ./buildtools && ./buildapps && ./makedisc

The site is written to DIR (default dist/web/ in the repo root) and holds:
    page files   the contents of src/web/ (copied recursively; when the folder does not exist
                 a note is printed and the rest is still built)
    bc64py.zip   bc818x_isa.py, bc64.py and the top-level src/bc64/*.py, entries at the zip root
    rom/         the bcOS ROM, bytes unchanged
    discs/       every *.bdd disc image directly in src/ (the release discs first, then the rest)
    manifest.json  generator ("make_web"), commit, build_date, rom{path,version}, discs[{name,path,group}], readstr_loop,
                 var_promptbuf (the two addresses read from bcos.map), page0_readstr_loop (readstr_loop of bdos's
                 page 0, read from build/bdos128/bdos7.map)

The site is staged in a temp folder beside DIR and swapped in only when complete. An existing DIR
is replaced only when it is empty or holds a manifest.json with "generator": "make_web" (written by this script). Build failures
print one line "make_web: error: ..." and exit with code 1; nothing is written.
Standard library only (Python >= 3.10).
"""

import argparse
import datetime
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS)
import make_release  # noqa: E402

MAP_NAME = "bcos.map"
PAGE0_MAP = "src/build/bdos128/bdos7.map"
ROM_NAME_RE = re.compile(r"^bcos_v(\d+)_(\d+)_(\d+)\.b81$")
GENERATOR = "make_web"
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
REQUIRED_SOURCES = ("src/bc818x_isa.py", "src/bc64.py", "src/bc64/__init__.py",
                    "src/bc64/bc64_web.py")


class WebError(Exception):
    """A problem reported to the user as one line."""


def join(root, relative):
    return os.path.join(root, *relative.split("/"))


def rom_path():
    """Repo-relative path of the ROM, from the list of build outputs."""
    for path in make_release.BC64_BUILT_FILES:
        if path.endswith(".b81"):
            return path
    raise WebError("no ROM in the list of build outputs")


def disc_paths(built_root):
    """Repo-relative paths of every .bdd directly in src/: the release discs first, then the rest."""
    required = [p for p in make_release.BC64_BUILT_FILES if p.endswith(".bdd")]
    found = os.listdir(join(built_root, "src")) if os.path.isdir(join(built_root, "src")) else []
    extra = sorted(name for name in found if name.endswith(".bdd")
                   and os.path.isfile(os.path.join(join(built_root, "src"), name))
                   and "src/" + name not in required)
    return required + ["src/" + name for name in extra]


def disc_group(name):
    """The group of a disc in the site picker: system, source or work.

    work.bdd is work; another release disc is system; an extra disc named src* (the source discs of
    make_source_discs.py) is source; any other extra disc is work.
    """
    if name == "work.bdd":
        return "work"
    if "src/" + name in make_release.BC64_BUILT_FILES:
        return "system"
    if name.startswith("src"):
        return "source"
    return "work"


def check_inputs(root, built_root):
    for path in make_release.BC64_BUILT_FILES + (rom_path().rsplit("/", 1)[0] + "/" + MAP_NAME, PAGE0_MAP):
        if not os.path.isfile(join(built_root, path)):
            raise WebError("%s is missing: build first (in src/: %s)"
                           % (path, make_release.BUILD_COMMAND))
    for path in REQUIRED_SOURCES:
        if not os.path.isfile(join(root, path)):
            raise WebError("%s is missing from the sources" % path)


def read_addresses(root, map_file, page0_map):
    """(readstr_loop, var_promptbuf) from bcos.map and readstr_loop from page 0's map, through bc64_web
    (the one parser)."""
    src = join(root, "src")
    # Import from this source root only: modules cached by an earlier call would hide a
    # missing dependency here, so they are set aside and put back afterwards.
    cached = {name: module for name, module in sys.modules.items()
              if name == "bc818x_isa" or name == "bc64" or name.startswith("bc64.")}
    for name in cached:
        del sys.modules[name]
    sys.path.insert(0, src)
    try:
        try:
            bc64_web = importlib.import_module("bc64.bc64_web")
        except (ImportError, SyntaxError) as error:
            raise WebError("cannot import bc64.bc64_web from %s (%s)" % (src, error))
        current = map_file
        try:
            addresses = bc64_web.read_map_addresses(map_file)
            current = page0_map
            return addresses + (bc64_web.read_page0_address(page0_map),)
        except (ValueError, OSError) as error:
            raise WebError("%s: %s" % (current, error))
    finally:
        sys.path.remove(src)
        for name in [n for n in sys.modules
                     if n == "bc818x_isa" or n == "bc64" or n.startswith("bc64.")]:
            del sys.modules[name]
        sys.modules.update(cached)


def rom_version(rom):
    match = ROM_NAME_RE.match(os.path.basename(rom))
    if not match:
        raise WebError("cannot read the ROM version from the file name %s" % rom)
    return ".".join(match.groups())


def check_output(out_dir):
    """Refuse an existing output folder that this script did not write."""
    if not os.path.lexists(out_dir):
        return
    if not os.path.isdir(out_dir):
        raise WebError("%s exists and is not a folder" % out_dir)
    if not os.listdir(out_dir):
        return
    try:
        with open(os.path.join(out_dir, "manifest.json"), "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        ours = isinstance(manifest, dict) and manifest.get("generator") == GENERATOR
    except (OSError, ValueError):
        ours = False
    if not ours:
        raise WebError("%s is not empty and holds no manifest.json written by make_web: not replaced"
                       % out_dir)


def build_zip(root, zip_path):
    entries = {"bc818x_isa.py": join(root, "src/bc818x_isa.py"),
               "bc64.py": join(root, "src/bc64.py")}
    package = join(root, "src/bc64")
    for name in os.listdir(package):
        if name.endswith(".py") and os.path.isfile(os.path.join(package, name)):
            entries["bc64/" + name] = os.path.join(package, name)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(entries[name], "rb") as handle:
                archive.writestr(info, handle.read())


def tracked_page_files(root):
    """Paths (relative to src/web) of the files git tracks there; None when root is no git checkout."""
    try:
        top = make_release.git(root, "rev-parse", "--show-toplevel").strip()
        if os.path.realpath(top) != os.path.realpath(root):
            return None
        listing = make_release.git(root, "ls-files", "-z", "--", "src/web")
    except make_release.ReleaseError:
        return None
    return [path[len("src/web/"):] for path in listing.split("\0") if path.startswith("src/web/")]


def walked_page_files(page):
    """Fallback without git: every file except dot files and Python caches."""
    found = []
    for folder, dirs, files in os.walk(page):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        for name in files:
            if not name.startswith(".") and not name.endswith((".pyc", ".pyo")):
                found.append(os.path.relpath(os.path.join(folder, name), page).replace(os.sep, "/"))
    return found


def copy_page(root, stage):
    """Copy src/web/ into the stage (git-tracked files; contents only, no permission bits).

    Returns False when there is no such folder.
    """
    page = join(root, "src/web")
    if not os.path.isdir(page):
        return False
    files = tracked_page_files(root)
    if files is None:
        files = walked_page_files(page)
    for relative in files:
        source = join(page, relative)
        if not os.path.isfile(source):
            continue
        target = join(stage, relative)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(source, target)
    return True


def stage_site(root, built_root, stage, manifest):
    copy_page(root, stage)
    build_zip(root, os.path.join(stage, "bc64py.zip"))
    os.makedirs(os.path.join(stage, "rom"))
    shutil.copyfile(join(built_root, rom_path()),
                    os.path.join(stage, manifest["rom"]["path"]))
    os.makedirs(os.path.join(stage, "discs"))
    for disc in manifest["discs"]:
        shutil.copyfile(join(built_root, "src/" + disc["name"]),
                        os.path.join(stage, disc["path"]))
    with open(os.path.join(stage, "manifest.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, indent=2)
        handle.write("\n")


def publish(root, built_root, out_dir, manifest):
    """Stage the site beside out_dir, then swap it in (the ownership check is repeated)."""
    parent = os.path.dirname(out_dir)
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".make_web-", dir=parent)
    old = None
    try:
        os.chmod(stage, 0o755)
        stage_site(root, built_root, stage, manifest)
        check_output(out_dir)
        if os.path.lexists(out_dir):
            old = tempfile.mkdtemp(prefix=".make_web-old-", dir=parent)
            os.rmdir(old)
            os.rename(out_dir, old)
        try:
            os.rename(stage, out_dir)
        except OSError as error:
            if old is None:
                raise
            kept, old = old, None
            if not os.path.lexists(out_dir):
                os.rename(kept, out_dir)
                raise
            raise WebError("cannot write the site to %s: %s; the previous site is kept in %s"
                           % (out_dir, error, kept))
        stage = None
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
        if old is not None and stage is None:
            shutil.rmtree(old, ignore_errors=True)


def make_web(root, out_dir, built_root=None, commit=None, build_date=None, note=print):
    """Build the site into out_dir; return out_dir. Raises WebError (nothing written)."""
    built_root = built_root or root
    out_dir = os.path.abspath(out_dir)
    page = os.path.realpath(join(root, "src/web"))
    real_out = os.path.realpath(out_dir)
    if real_out == page or real_out.startswith(page + os.sep):
        raise WebError("%s is inside src/web/ (the page sources): choose another folder" % out_dir)
    check_output(out_dir)
    check_inputs(root, built_root)
    rom = rom_path()
    addresses = read_addresses(root, join(built_root, rom.rsplit("/", 1)[0] + "/" + MAP_NAME),
                               join(built_root, PAGE0_MAP))
    version = rom_version(rom)
    if commit is None:
        try:
            commit = make_release.git(root, "rev-parse", "HEAD").strip()
        except make_release.ReleaseError as error:
            raise WebError(str(error))
    if build_date is None:
        build_date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "generator": GENERATOR,
        "commit": commit,
        "build_date": build_date,
        "rom": {"path": "rom/" + os.path.basename(rom), "version": version},
        "discs": [{"name": os.path.basename(p), "path": "discs/" + os.path.basename(p),
                   "group": disc_group(os.path.basename(p))}
                  for p in disc_paths(built_root)],
        "readstr_loop": addresses[0],
        "var_promptbuf": addresses[1],
        "page0_readstr_loop": addresses[2],
    }
    try:
        publish(root, built_root, out_dir, manifest)
    except OSError as error:
        raise WebError("cannot write the site to %s: %s" % (out_dir, error))
    if not os.path.isdir(join(root, "src/web")):
        note("make_web: note: src/web/ does not exist (the page is added by #279); "
             "the site has no page files")
    return out_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description="Assemble the web console site.")
    parser.add_argument("--out", help="output folder (default: dist/web/ in the repo root)")
    args = parser.parse_args(argv)
    try:
        root = make_release.find_root(SCRIPTS)
        out = args.out or os.path.join(root, "dist", "web")
        print(make_web(root, out))
    except (WebError, make_release.ReleaseError, OSError) as error:
        print("make_web: error: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
