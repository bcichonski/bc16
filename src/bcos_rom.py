"""bcos_rom - build the bcOS ROM from its modules (G18, #252).

The ROM source is `bc81asmc/bcOS/bcos.basm`, an absolute `.org 0x0000` file holding the contract (the vectors,
`os_metacall`, `os_metatab`, `os_bdiocall_slot`, `os_vartab` and the contract asserts), and the relocatable
modules it names by `#link`, in that order (`bcoslib`, `bcostape`, ...). `build()` (and `./buildos`, through
`main()`) makes the ROM in the sources' folder:

1. `bc81asmc.py --obj` for every source (`bcos.o`, `bcoslib.o`, ...);
2. `blink.py --rom bcos --out bcos_v1_2_0.b81 --map bcos.map --assert-file bcos.basm` links the ROM image and
   checks every `.assert` of `bcos.basm` against the linked addresses (an assert that names a module's label,
   such as `user_mem <= 0x0d80`, is only a warning in step 1);
3. the joined flat text (`joined_text()`: `bcos.basm`, then each module in `#link` order) is assembled flat:
   `.global`, `.extern` and `#link` are no-ops there, so it gives the same bytes. Its listing is `bcos.lst`,
   and the build fails if its bytes differ from the linked ROM (D-14).

Any failing step fails the build; the messages of every step are in `Build.messages`. Tests use the same
functions on a temp copy of the sources (`copy_sources`), so the tree is never written to by a test.
Run from `src/`: `python3 bcos_rom.py [--dir DIR] [--assert EXPR]...` (exit 0 = ROM built).
"""

import argparse
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys

SRC = os.path.dirname(os.path.abspath(__file__))
ASM_DIR = os.path.join(SRC, 'bc81asmc')
BCOS_DIR = os.path.join(ASM_DIR, 'bcOS')
ASM = os.path.join(ASM_DIR, 'bc81asmc.py')
BLINK = os.path.join(SRC, 'blink.py')
MAIN = 'bcos'
ROM_NAME = 'bcos_v1_2_0.b81'
MAP_NAME = 'bcos.map'
LST_NAME = 'bcos.lst'
# The ROM runs on the base CPU: the build assembles for it, so a later CPU's form cannot enter the ROM (#299).
ROM_CPU = 'bc8183'
LINK_RE = re.compile(r'^\s*#link\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:;.*)?$')


class Build:
    """The result of `build()`: `ok`, the ROM `image` (bytes, None on failure), the map `symbols`
    (name -> address of every global of the link), `org`/`end` from the map and every step's `messages`."""

    def __init__(self):
        self.ok = False
        self.image = None
        self.symbols = {}
        self.org = None
        self.end = None
        self.messages = []

    @property
    def text(self):
        return '\n'.join(self.messages)


def read_text(path):
    """A source as text with `\\n` line endings (the files are CRLF)."""
    with open(path, encoding='ascii', newline='') as f:
        return f.read().replace('\r\n', '\n')


def module_names(folder=BCOS_DIR):
    """`bcos`, then the modules named by the `#link` lines of `bcos.basm`, in order, without repeats."""
    names = [MAIN]
    for line in read_text(os.path.join(folder, MAIN + '.basm')).split('\n'):
        m = LINK_RE.match(line)
        if m and m.group(1).lower() not in names:
            names.append(m.group(1).lower())
    return names


def source_paths(folder=BCOS_DIR):
    """The ROM sources in link order: `bcos.basm`, then each module's `.basm`."""
    return [os.path.join(folder, name + '.basm') for name in module_names(folder)]


def joined_text(folder=BCOS_DIR):
    """The joined flat text of the ROM: every source in link order, `\\n` line endings, each `#link NAME`
    line turned into the comment `; #link NAME` (the modules are already in the text), so it is plain assembler
    text that even the bare parser takes. `.global` and `.extern` emit nothing in a flat build, so it assembles
    flat (`bc81asmc.assemble_text`) to the bytes of the linked ROM."""
    lines = []
    for path in source_paths(folder):
        for line in read_text(path).splitlines():
            lines.append('; ' + line.lstrip() if LINK_RE.match(line) else line)
    return '\n'.join(lines) + '\n'


def copy_sources(dest, folder=BCOS_DIR):
    """Copy the ROM sources (unchanged bytes) into `dest`; returns `dest`."""
    os.makedirs(dest, exist_ok=True)
    for path in source_paths(folder):
        shutil.copyfile(path, os.path.join(dest, os.path.basename(path)))
    return dest


def read_map(path):
    """(org, end, {name: address}) of a map file in the `bc81asmc --map` format."""
    org = end = None
    symbols = {}
    with open(path, encoding='utf8') as f:
        for line in f:
            parts = line.split()
            if line.startswith('; org') and len(parts) == 5:
                org, end = int(parts[2], 16), int(parts[4], 16)
            elif len(parts) == 3 and parts[0].startswith('0x'):
                symbols[parts[2]] = int(parts[0], 16)
    return org, end, symbols


def _run(build, command):
    completed = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, encoding='utf-8', errors='replace')
    build.messages += [line for line in completed.stdout.splitlines() if line.strip()]
    return completed.returncode == 0


def assemble_flat(text, path):
    """Flat-assemble the joined `text` (named after `path`, the main source); returns the CodeContext.
    Raises `bc81asmc_diag.AssemblerError` on an error."""
    if ASM_DIR not in sys.path:
        sys.path.insert(0, ASM_DIR)
    import bc81asmc
    with contextlib.redirect_stdout(io.StringIO()):
        return bc81asmc.assemble_text(text, path, cpu=ROM_CPU)


def build(folder=BCOS_DIR, asserts=(), python=None):
    """Build the ROM from the sources in `folder`, writing the objects, `bcos_v1_2_0.b81`, `bcos.map` and
    `bcos.lst` there. `asserts` are extra `blink.py --assert` expressions. Returns a `Build`."""
    python = python or sys.executable
    result = Build()
    for path in source_paths(folder):
        if not _run(result, [python, ASM, '--cpu', ROM_CPU, '--obj', path]):
            return result
    rom = os.path.join(folder, ROM_NAME)
    map_path = os.path.join(folder, MAP_NAME)
    command = [python, BLINK, '--rom', os.path.join(folder, MAIN), '--out', rom, '--map', map_path,
               '--assert-file', os.path.join(folder, MAIN + '.basm')]
    for expression in asserts:
        command += ['--assert', expression]
    if not _run(result, command):
        return result
    with open(rom, 'rb') as f:
        image = f.read()
    result.org, result.end, result.symbols = read_map(map_path)

    if ASM_DIR not in sys.path:
        sys.path.insert(0, ASM_DIR)
    from bc81asmc_diag import AssemblerError, format_diagnostics
    from bc81asmc_listing import format_listing
    main_path = os.path.join(folder, MAIN + '.basm')
    text = joined_text(folder)
    try:
        flat = assemble_flat(text, main_path)
    except AssemblerError as error:
        result.messages += format_diagnostics(error.diagnostics, text, main_path).splitlines()
        result.messages.append('bcos_rom: the joined flat text does not assemble')
        return result
    with open(os.path.join(folder, LST_NAME), 'w', encoding='utf8', newline='\n') as f:
        f.write(format_listing(flat.source_text, flat))
    if bytes(flat.bytes) != image:
        os.remove(rom)
        result.messages.append('bcos_rom: the flat assembly of the joined text differs from the linked ROM %s'
                               % ROM_NAME)
        return result
    result.image = image
    result.ok = True
    result.messages.append('bcos_rom: %s, %d bytes, flat listing %s matches' % (ROM_NAME, len(image), LST_NAME))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='bcos_rom.py', description='build the bcOS ROM from its modules (G18)')
    parser.add_argument('--dir', default=BCOS_DIR, help='the folder of bcos.basm and its modules (default: %(default)s)')
    parser.add_argument('--assert', dest='asserts', metavar='EXPR', action='append', default=[],
                        help='an extra link-time assert for blink.py (repeatable)')
    args = parser.parse_args(argv)
    result = build(args.dir, args.asserts)
    print(result.text)
    return 0 if result.ok else 1


if __name__ == '__main__':
    sys.exit(main())
