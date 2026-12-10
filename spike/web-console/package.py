#!/usr/bin/env python3
"""Spike (#263): package the emulator + media from a built tree into dist/.

    python3 package.py [SRC_DIR] [OUT_DIR]     (defaults: ../../src, ./dist)

Writes:
  dist/bc64py.zip        bc8183_isa.py, bc64.py, bc64/*.py (no tests) + spike_web.py
  dist/media/bcos.b81    the ROM
  dist/media/os.bdd      disc A, utils.bdd disc B
  dist/reference.out     printer bytes of a plain console headless run of the same session
                         (printf 'ls\\n' | bc64.py ROM --disk-a A --disk-b B --output ...),
                         run on copies of the discs
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROM = os.path.join("bc81asmc", "bcOS", "bcos_v1_2_0.b81")
SESSION_KEYS = b"ls\n"


def build_zip(src, out_zip):
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(os.path.join(src, "bc8183_isa.py"), "bc8183_isa.py")
        zf.write(os.path.join(src, "bc64.py"), "bc64.py")
        pkg = os.path.join(src, "bc64")
        for name in sorted(os.listdir(pkg)):
            if name.endswith(".py"):
                zf.write(os.path.join(pkg, name), "bc64/" + name)
        zf.write(os.path.join(HERE, "spike_web.py"), "spike_web.py")


def reference_run(src, out_path):
    with tempfile.TemporaryDirectory() as tmp:
        disk_a = os.path.join(tmp, "A.bdd")
        disk_b = os.path.join(tmp, "B.bdd")
        shutil.copyfile(os.path.join(src, "os.bdd"), disk_a)
        shutil.copyfile(os.path.join(src, "utils.bdd"), disk_b)
        result = subprocess.run(
            [sys.executable, "bc64.py", ROM, "--disk-a", disk_a, "--disk-b", disk_b,
             "--output", out_path],
            cwd=src, input=SESSION_KEYS, stdout=subprocess.DEVNULL, check=False)
        if result.returncode != 0:
            raise SystemExit(f"reference run failed: exit {result.returncode}")


def main(argv):
    src = os.path.abspath(argv[1] if len(argv) > 1 else os.path.join(HERE, "..", "..", "src"))
    out = os.path.abspath(argv[2] if len(argv) > 2 else os.path.join(HERE, "dist"))
    for need in (ROM, "os.bdd", "utils.bdd"):
        if not os.path.exists(os.path.join(src, need)):
            raise SystemExit(f"missing {need}: build first (cd src && ./buildos && ./buildtools "
                             "&& ./buildapps && ./makedisc)")
    media = os.path.join(out, "media")
    os.makedirs(media, exist_ok=True)
    build_zip(src, os.path.join(out, "bc64py.zip"))
    shutil.copyfile(os.path.join(src, ROM), os.path.join(media, "bcos.b81"))
    shutil.copyfile(os.path.join(src, "os.bdd"), os.path.join(media, "os.bdd"))
    shutil.copyfile(os.path.join(src, "utils.bdd"), os.path.join(media, "utils.bdd"))
    reference_run(src, os.path.join(out, "reference.out"))
    print(f"packaged into {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
