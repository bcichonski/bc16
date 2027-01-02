"""Build the 80x32 system in a disposable source directory (#40)."""
from pathlib import Path
import re
import shutil
import subprocess
import sys

import e2e_harness as h

SRC = Path(h.SRC)
GEOMETRY = {
    "FDD_TRACKS": "0x50", "FDD_SECTORS": "0x20",
    "FDD_SECTSHIFT": "0x05", "FDD_SECTMASK": "0x1f",
    "BDIO_DISC_SECTORS": "0x0a00", "BDIO_DISC_ALLOCSECTORS": "0x0940",
    "BDIO_USEDMAP_ADDR": "0x3e90", "BDIO_USEDMAP_LEN": "0x0140",
}
FTOOL = (sys.executable, SRC / "ftool.py", "--geometry", "80x32")


def geometry_header():
    """Replace only the marked block, preserving even the line endings."""
    header = (SRC / "bdos/bdioh.h").read_bytes()
    begin = header.index(b"// Disc geometry (begin)")
    end = header.index(b"// Disc geometry (end)", begin)
    block = header[begin:end]
    for name, value in GEOMETRY.items():
        pattern = rf"^#define {name} 0x[0-9a-fA-F]+(?=\r?$)"
        replacement = f"#define {name} {value}".encode()
        block, count = re.subn(pattern.encode(), replacement, block, flags=re.M)
        if count != 1:
            raise ValueError(f"expected one {name} in the geometry block")
    return header[:begin] + block + header[end:]


def run(root, *args):
    result = subprocess.run(args, cwd=root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        output = result.stdout.decode(errors="replace")
        raise AssertionError(f"{args} failed:\n{output}")


def build(root):
    # Positive list only. The temporary directory may itself be in src/build.
    for pattern in (
        "bc/*.py", "bc/runtime.basm", "bc81asmc/*.py",
        "bc81asmc/bcOS/bcos*.basm",
        "bc818x_isa.py", "bcos_rom.py", "bdos128.py", "blink.py", "bof.py",
        "bdos/bdio*.b", "bdos/bdos*.b", "bdos/std*.b", "bdos/strings.b",
        "bdos/bank.b", "bdos/random.b", "bdos/helloworld.b", "bdos/ls.b",
        "bdos/cp.b", "bdos/format.b", "bdos/rm.b", "bdos/cha.b", "bdos/cat.b",
        "bdos/*.h", "bdos/*a.basm", "bdos/boot.basm",
        "bdos/bc128/*.basm", "bdos/testb.sectors", "disc.bddmanifest",
    ):
        for source in SRC.glob(pattern):
            dest = root / source.relative_to(SRC)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
    for script in ("buildos", "buildtools", "bcl"):
        dest = root / script
        dest.write_bytes((SRC / script).read_bytes().replace(b"\r\n", b"\n"))
        dest.chmod(0o755)
    (root / "bdos/bdioh.h").write_bytes(geometry_header())
    run(root, "bash", "./buildos")
    run(root, "bash", "./buildtools")
    run(root, "bash", "./bcl", "bdos/helloworld")
    run(root, *FTOOL, "btap2bin", "bdos/boot.btap", "bdos/boot.sector")
    run(root, *FTOOL, "mkdisc", "disc.bddmanifest", "os.bdd")


def fill_to(root, sector):
    """Extend the manifest with contiguous v1 files up to sector (exclusive)."""
    entries = h.read_catalog(root / "os.bdd")
    first = max(e.track * 32 + e.sector + e.length for e in entries)
    manifest = (root / "disc.bddmanifest").read_bytes()
    for i, start in enumerate(range(first, sector, 255)):
        name = f"FILL{i}.DAT"
        count = min(255, sector - start)
        (root / name).write_bytes(bytes([i + 1]) * count * h.SECTOR_SIZE)
        manifest += f"\n{name} {name} R\n".encode()
    (root / "filled.bddmanifest").write_bytes(manifest)
    run(root, *FTOOL, "mkdisc", "filled.bddmanifest", "filled.bdd")
    return root / "filled.bdd"
