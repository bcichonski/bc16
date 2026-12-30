"""bdos128 - build BDOS.SYS and the disc utilities for the 128 layout of the bc128 (#306).

On the 128 layout bdos lives in bank 7 and is switched into slot 0 for each call; its data, the CPU stack and the
switching code are in the common area at the top of bank 3. `bdos/bc128/layout.h` holds every address. `build()`
(`main()` on the command line) is a staged build: it writes only to its output folder.

1. The bdos sources, the runtime and the bcOS modules are copied there (`staged_sources`). The layout replaces the
   address `#define`s of `bdioh.h` and the `#code`, `#heap`, `#codelimit` and name-buffer lines of `bdos.b`, and
   `bdiosect.basm` replaces two sections of `bdioa.basm`. A replacement that does not match exactly once, and an
   address of `bdioh.h` between 0x0d80 and 0x5fff that the layout does not override, fail the build.
2. Four parts are linked, each with a map of its real addresses:
   `bdosinst` (installer, at the boot loader's 0x0f00), `bdoscom` (common code), `bdos7` (page 0 of bank 7, the
   system-call entry with copies of bcOS routines) and `bdos` (the kernel image: shell, bdio, libraries).
3. `BDOS.SYS` is composed as `bdos128.prg`: installer and common code in INST_LEN bytes, page 0 up to BDOS7_CODE
   bytes, then the kernel.
4. The utilities of the system disc are compiled from their unchanged sources against the staged headers.

Any failing step stops the build with its messages. Run from any directory:
`python3 bdos128.py [--out DIR]` (default `src/build/bdos128/`; exit 0 = built). `./buildos` is not needed first.
"""

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys

import bcos_rom

SRC = bcos_rom.SRC
DEFAULT_OUT = os.path.join(SRC, 'build', 'bdos128')
BC = os.path.join(SRC, 'bc', 'bc.py')

# input folders, relative to the source root
BDOS = 'bdos'
BC128 = os.path.join('bdos', 'bc128')
BCOS = os.path.join('bc81asmc', 'bcOS')
RUNTIME = os.path.join('bc', 'runtime.basm')

BCOS_MODULES = ('bcoslib', 'bcosmem', 'bcosmon')
ASM_MODULES = ('stda', 'stdioa', 'stringsa', 'stdmema', 'bdosha', 'bdioa', 'bdosa')
LIBRARIES = ('std', 'stdio', 'strings', 'stdmem', 'bdostls', 'bdosargs', 'bdosh', 'bdioh', 'bdio', 'random')
PROGRAMS = ('ls', 'cp', 'rm', 'cat', 'cha', 'format', 'helloworld')
KERNEL = 'bdos'
PAGE0 = 'bdos7'
COMMON = 'bdoscom'
INSTALLER = 'bdosinst'
SYSTEM = 'bdos128.prg'

SECTOR_SIZE = 128
SYSTEM_SECTORS = 160                    # the BDOS.SYS slot of the disc, 2/0..11/15
LEGACY_ADDRESSES = range(0x0d80, 0x6000)
DEFINE_RE = re.compile(r'^[ \t]*#define[ \t]+(\w+)[ \t]+(\S+)', re.M)
SECT_RE = re.compile(r'^(?=\.sect[ \t])', re.M)


class BuildError(Exception):
    """A failed step; the text holds its messages."""


class Build:
    """The result of `build()`: `ok`, the composed `image` (bytes, None on failure), `maps` (part or program name ->
    (org, end, {name: address})) and every step's `messages`."""

    def __init__(self):
        self.ok = False
        self.image = None
        self.maps = {}
        self.messages = []

    @property
    def text(self):
        return '\n'.join(self.messages)


# --- the layout and the staged sources -------------------------------------------------------------------------------

def read_defines(text):
    """{name: value text} of the `#define` lines of a B source or header."""
    return dict(DEFINE_RE.findall(text))


def number(value):
    """The value of a numeric `#define`, or None (a character)."""
    try:
        return int(value, 0)
    except ValueError:
        return None


def replace_once(text, pattern, replacement, what):
    """`text` with the one line that matches `pattern` replaced; any other number of matches is an error."""
    text, count = re.subn(pattern, lambda match: replacement, text, flags=re.M)
    if count != 1:
        raise BuildError('bdos128: %s found %d times, expected once' % (what, count))
    return text


def replace_define(text, name, value, where):
    return replace_once(text, r'^#define[ \t]+%s[ \t]+\S+' % re.escape(name), '#define %s %s' % (name, value),
                        '#define %s in %s' % (name, where))


def stage_bdioh(text, layout, extra):
    """`bdioh.h` with the addresses of the layout; `extra` constants are added at its end."""
    for name, value in layout.items():
        if name.startswith('BDIO_'):
            text = replace_define(text, name, value, 'bdioh.h')
    missing = [name for name, value in read_defines(text).items()
               if name not in layout and number(value) in LEGACY_ADDRESSES]
    if missing:
        raise BuildError('bdos128: layout.h does not override %s of bdioh.h' % ', '.join(missing))
    lines = ['#define %s %s' % item for item in extra.items()]
    return text.rstrip('\n') + '\n\n// added by bdos128.py (bc128/layout.h)\n' + '\n'.join(lines) + '\n'


def stage_kernel(text, layout):
    """`bdos.b` at the bank 7 addresses."""
    for directive, name in (('code', 'BDOS7_CODE'), ('heap', 'BDOS7_HEAP'), ('codelimit', 'BDOS7_CODELIMIT')):
        text = replace_once(text, r'^#%s[ \t]+\S+' % directive, '#%s %s' % (directive, layout[name]),
                            '#%s in bdos.b' % directive)
    return replace_define(text, 'FNAMETEMP_ADDR', layout['FNAMETEMP_ADDR'], 'bdos.b')


def _bdio_call_entry(section):
    """The `bdio_call` stub (with its comment) of the legacy F_bdio_install section."""
    starts = []
    for label in ('bdio_call', 'bdio_fatal'):
        found = [match.start() for match in re.finditer(r'^%s:' % label, section, re.M)]
        if len(found) != 1:
            raise BuildError('bdos128: %s: in bdioa.basm found %d times, expected once' % (label, len(found)))
        lines = section[:found[0]].splitlines(True)
        while lines and lines[-1].startswith(';'):
            lines.pop()
        starts.append(len(''.join(lines)))
    if starts[0] >= starts[1]:
        raise BuildError('bdos128: bdio_call is not before bdio_fatal in bdioa.basm')
    return section[starts[0]:starts[1]]


def stage_bdioa(text, replacements):
    """`bdioa.basm` with the sections of `bdiosect.basm`; the legacy `bdio_call` entry is kept."""
    parts = SECT_RE.split(text)
    for section in SECT_RE.split(replacements)[1:]:
        name = section.split()[1]
        hits = [i for i, part in enumerate(parts) if part.startswith('.sect') and part.split()[1] == name]
        if len(hits) != 1:
            raise BuildError('bdos128: .sect %s in bdioa.basm found %d times, expected once' % (name, len(hits)))
        if name == 'F_bdio_install':
            section += _bdio_call_entry(parts[hits[0]])
        parts[hits[0]] = section
    return ''.join(parts)


def input_paths(src=SRC):
    """Every input file of the build (absolute paths under the source root `src`)."""
    paths = []
    for pattern in ('*.b', '*.h', '*a.basm'):
        paths += sorted(glob.glob(os.path.join(src, BDOS, pattern)))
    paths += [os.path.join(src, BC128, name) for name in
              ('layout.h', 'bdiosect.basm', PAGE0 + '.basm', COMMON + '.basm', INSTALLER + '.basm')]
    paths += [os.path.join(src, BCOS, name + '.basm') for name in BCOS_MODULES]
    return paths + [os.path.join(src, RUNTIME)]


def copy_sources(dest, src=SRC):
    """Copy the inputs (unchanged bytes) into the source root `dest`; returns `dest`."""
    for path in input_paths(src):
        target = os.path.join(dest, os.path.relpath(path, src))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(path, target)
    return dest


def staged_sources(src=SRC):
    """{file name: text} of the staged tree. Raises BuildError when the sources and the layout do not fit."""
    files = {os.path.basename(path): bcos_rom.read_text(path) for path in input_paths(src)}
    layout = read_defines(files.pop('layout.h'))
    replacements = files.pop('bdiosect.basm')
    shell = read_defines(files['bdos.b'])
    try:
        values = {name: int(value, 0) for name, value in layout.items()}
        extra = {name: value for name, value in layout.items() if not name.startswith('BDIO_')}
        # the lengths follow from the addresses; the assembler has no arithmetic
        extra['COM_DATALEN'] = '0x%04x' % (values['COM_CODE'] - values['COM_DATA'])
        extra['COM_CODELEN'] = '0x%04x' % (values['COM_CODE_END'] - values['COM_CODE'])
        extra['BDOS7_SRC'] = '0x%04x' % (values['INST_CODE'] + values['INST_LEN'])
        # the installer checks the ROM by the rule of the shell
        for name in ('BCOS_VERSION_SLOT', 'BCOS_MIN_VERSION'):
            extra[name] = shell[name]
        files['bdioh.h'] = stage_bdioh(files['bdioh.h'], layout, extra)
        files['bdos.b'] = stage_kernel(files['bdos.b'], layout)
    except KeyError as error:
        raise BuildError('bdos128: %s is not defined' % error.args[0]) from None
    except ValueError as error:
        raise BuildError('bdos128: layout.h: %s' % error) from None
    files['bdioa.basm'] = stage_bdioa(files['bdioa.basm'], replacements)
    check_buffers(files['bdioh.h'], values)
    return files


def check_buffers(bdioh, layout):
    """The file buffers hold every handle that bdio gives out, the name buffer the longest command word + PRG."""
    values = {name: number(value) for name, value in read_defines(bdioh).items()}
    start = layout['BDIO_FDESCBUF_ADDR']
    room = min(value for value in layout.values() if value > start) - start
    needed = (1 + values['BDIO_FDESCRIPTOR_READ_MAX'] + 1) * values['BDIO_SECTBUF_LEN']
    if room < needed:
        raise BuildError('bdos128: the file buffers at 0x%04x have %d bytes, the handles need %d'
                         % (start, room, needed))
    start = layout['FNAMETEMP_ADDR']
    room = min(value for value in layout.values() if value > start) - start
    needed = values['BDIO_CMDPROMPTLEN'] + len('PRG')           # the length counts the NUL
    if room < needed:
        raise BuildError('bdos128: the name buffer at 0x%04x has %d bytes, a full command line needs %d'
                         % (start, room, needed))


# --- the build -------------------------------------------------------------------------------------------------------

class _Builder:
    def __init__(self, out, src, python, result):
        self.out = out
        self.src = src
        self.python = python
        self.result = result
        self.layout = {}

    def path(self, name):
        return os.path.join(self.out, name)

    def run(self, *command):
        completed = subprocess.run([self.python] + list(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, encoding='utf-8', errors='replace')
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        if completed.returncode:
            raise BuildError('\n'.join(lines + ['bdos128: %s failed' % ' '.join(
                os.path.basename(word) for word in command)]))
        self.result.messages += lines

    def assemble(self, name, *options):
        self.run(bcos_rom.ASM, *options, '--obj', self.path(name + '.basm'))

    def compile(self, name):
        self.run(BC, '--obj', self.path(name + '.b'))

    def read(self, name):
        with open(self.path(name), 'rb') as f:
            return f.read()

    def load_map(self, name):
        self.result.maps[name] = bcos_rom.read_map(self.path(name + '.map'))

    def link_flat(self, name, *options):
        """Link the assembled `.org` part `name` to its bytes (its own asserts are checked by the assembler)."""
        self.run(bcos_rom.BLINK, '--rom', *options, self.path(name), '--lib', self.out, '--out',
                 self.path(name + '.bin'), '--map', self.path(name + '.map'))
        self.load_map(name)
        return self.read(name + '.bin')

    def link_program(self, name):
        self.compile(name)
        self.run(bcos_rom.BLINK, self.path(name), '--lib', self.out, '--map', self.path(name + '.map'))
        self.load_map(name)
        return self.read(name + '.prg')

    def stage(self):
        files = staged_sources(self.src)
        header = read_defines(files['bdioh.h'])
        self.layout = {name: number(value) for name, value in header.items()}
        for name, text in files.items():
            with open(self.path(name), 'w', encoding='ascii', newline='\n') as f:
                f.write(text)

    def build(self):
        self.stage()
        installer = self.flat_part(INSTALLER)
        common = self.flat_part(COMMON)
        lead = self.layout['INST_LEN']
        if len(installer) + len(common) > lead:
            raise BuildError('bdos128: installer (%d) and common code (%d) exceed INST_LEN, %d bytes'
                             % (len(installer), len(common), lead))
        page0_size = self.layout['BDOS7_CODE']
        for name in BCOS_MODULES:
            self.assemble(name, '--cpu', bcos_rom.ROM_CPU)
        self.assemble(PAGE0, '--cpu', bcos_rom.ROM_CPU)
        page0 = self.link_flat(PAGE0, '--gc', '--assert', ':__end <= 0x%04x' % page0_size)

        self.assemble('runtime')
        for name in ASM_MODULES:
            self.assemble(name)
        for name in LIBRARIES:
            self.compile(name)
        kernel = self.link_program(KERNEL)
        for name in PROGRAMS:
            self.link_program(name)

        image = (installer + common).ljust(lead, b'\0') + page0.ljust(page0_size, b'\0') + kernel
        if len(image) > SYSTEM_SECTORS * SECTOR_SIZE:
            raise BuildError('bdos128: BDOS.SYS has %d bytes, the disc slot %d'
                             % (len(image), SYSTEM_SECTORS * SECTOR_SIZE))
        with open(self.path(SYSTEM), 'wb') as f:
            f.write(image)
        self.result.messages.append(
            'bdos128: %s, %d bytes (installer %d, common code %d, page 0 %d, kernel %d)'
            % (SYSTEM, len(image), len(installer), len(common), len(page0), len(kernel)))
        return image

    def flat_part(self, name):
        self.assemble(name)
        return self.link_flat(name)


def _remove_outputs(out):
    """Remove the results of an earlier build, so a failed one leaves nothing that looks built."""
    names = [SYSTEM]
    for name in (INSTALLER, COMMON, PAGE0, KERNEL) + PROGRAMS:
        names += [name + '.bin', name + '.prg', name + '.map']
    for name in names:
        path = os.path.join(out, name)
        if os.path.exists(path):
            os.remove(path)


def build(out=DEFAULT_OUT, src=SRC, python=None):
    """Build into the folder `out` from the inputs under the source root `src`. Returns a `Build`."""
    result = Build()
    out = os.path.abspath(out)
    try:
        if os.path.realpath(out) in {os.path.realpath(os.path.dirname(path)) for path in input_paths(src)}:
            raise BuildError('bdos128: the output folder %s holds sources' % out)
        os.makedirs(out, exist_ok=True)
        _remove_outputs(out)
        result.image = _Builder(out, src, python or sys.executable, result).build()
        result.ok = True
    except BuildError as error:
        result.messages += str(error).splitlines()
    except (OSError, UnicodeError) as error:
        result.messages.append('bdos128: %s' % error)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='bdos128.py', description='build bdos for the 128 layout of the bc128 (#306)')
    parser.add_argument('--out', metavar='DIR', default=DEFAULT_OUT, help='the output folder (default: %(default)s)')
    args = parser.parse_args(argv)
    result = build(args.out)
    print(result.text)
    return 0 if result.ok else 1


if __name__ == '__main__':
    sys.exit(main())
