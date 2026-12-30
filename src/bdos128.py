"""bdos128 - compose BDOS.SYS for the 128 layout of the bc128 (#306, #307).

bdos lives in bank 7 and is switched into slot 0 for each call; its data, the CPU stack and the switching code are in
the common area at the top of bank 3. `bdos/bdioh.h` holds every address. `build()` (`main()` on the command line):

1. assembles the three parts in `bdos/bc128/` to objects beside their sources and links each at its address, with a
   map: `bdosinst` (installer, at the boot loader's 0x0f00), `bdoscom` (common code) and `bdos7` (page 0 of bank 7,
   the system-call entry with copies of bcOS routines, linked from the bcOS module objects);
2. reads the kernel (shell, bdio, libraries), the linked `bdos/bdos.prg` with its map;
3. writes `bdos128.prg`, the BDOS.SYS of every disc: installer and common code in INST_LEN bytes, page 0 up to
   BDOS7_CODE bytes, then the kernel.

`./buildos` runs it last, after the ROM (`bcos_rom.py`) and the kernel (`./bcl ./bdos/bdos`), whose outputs it needs.
Any failing step stops the build with its messages. Run from any directory:
`python3 bdos128.py [--out DIR]` (default `src/build/bdos128/`; exit 0 = built).
"""

import argparse
import os
import re
import subprocess
import sys

import bcos_rom

SRC = bcos_rom.SRC
DEFAULT_OUT = os.path.join(SRC, 'build', 'bdos128')

# input folders, relative to the source root
BDOS = 'bdos'
BC128 = os.path.join('bdos', 'bc128')
BCOS = os.path.join('bc81asmc', 'bcOS')

KERNEL = 'bdos'
PAGE0 = 'bdos7'
COMMON = 'bdoscom'
INSTALLER = 'bdosinst'
SYSTEM = 'bdos128.prg'

SECTOR_SIZE = 128
SYSTEM_SECTORS = 160                    # the BDOS.SYS slot of the disc, 2/0..11/15
DEFINE_RE = re.compile(r'^[ \t]*#define[ \t]+(\w+)[ \t]+(\S+)', re.M)


class BuildError(Exception):
    """A failed step; the text holds its messages."""


class Build:
    """The result of `build()`: `ok`, the composed `image` (bytes, None on failure), `maps` (part name ->
    (org, end, {name: address})) and every step's `messages`."""

    def __init__(self):
        self.ok = False
        self.image = None
        self.maps = {}
        self.messages = []

    @property
    def text(self):
        return '\n'.join(self.messages)


# --- the layout ------------------------------------------------------------------------------------------------------

class Layout(dict):
    """{name: value} of the numeric `#define`s; a missing name is a BuildError."""

    def __missing__(self, name):
        raise BuildError('bdos128: %s is not defined' % name)


def read_defines(text):
    """The numeric `#define` lines of a B or assembler source as a `Layout` (a character value is left out)."""
    layout = Layout()
    for name, value in DEFINE_RE.findall(text):
        try:
            layout[name] = int(value, 0)
        except ValueError:
            pass
    return layout


def check_installer(layout, installer):
    """The constants the installer repeats because the assembler has no arithmetic."""
    for name, expected in (('COM_DATALEN', layout['COM_CODE'] - layout['COM_DATA']),
                           ('COM_CODELEN', layout['COM_CODE_END'] - layout['COM_CODE']),
                           ('BDOS7_SRC', layout['INST_CODE'] + layout['INST_LEN'])):
        if installer[name] != expected:
            raise BuildError('bdos128: %s is 0x%04x in %s.basm, bdioh.h gives 0x%04x'
                             % (name, installer[name], INSTALLER, expected))


def check_buffers(layout):
    """The file buffers hold every handle that bdio gives out, the name buffer the longest command word + PRG."""
    start = layout['BDIO_FDESCBUF_ADDR']
    room = layout['BDIO_CHAINADDR'] - start
    needed = (1 + layout['BDIO_FDESCRIPTOR_READ_MAX'] + 1) * layout['BDIO_SECTBUF_LEN']
    if room < needed:
        raise BuildError('bdos128: the file buffers at 0x%04x have %d bytes, the handles need %d'
                         % (start, room, needed))
    start = layout['FNAMETEMP_ADDR']
    room = layout['BDOS7_HEAP'] - start
    needed = layout['BDIO_CMDPROMPTLEN'] + len('PRG')           # the length counts the NUL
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
        self.layout = read_defines(self.source(BDOS, 'bdioh.h'))

    def source(self, folder, name):
        return bcos_rom.read_text(os.path.join(self.src, folder, name))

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

    def part(self, name, *options, cpu=None):
        """Assemble the `.org` part `name` and link it to its bytes (its own asserts are checked by the assembler)."""
        module = os.path.join(self.src, BC128, name)
        self.run(bcos_rom.ASM, *(('--cpu', cpu) if cpu else ()), '--obj', module + '.basm')
        self.run(bcos_rom.BLINK, '--rom', *options, module, '--lib', os.path.join(self.src, BCOS), '--out',
                 self.path(name + '.bin'), '--map', self.path(name + '.map'))
        self.result.maps[name] = bcos_rom.read_map(self.path(name + '.map'))
        with open(self.path(name + '.bin'), 'rb') as f:
            return f.read()

    def kernel(self):
        """The bytes of the linked kernel; its map must agree with the layout."""
        path = os.path.join(self.src, BDOS, KERNEL)
        for suffix in ('.prg', '.map'):
            if not os.path.isfile(path + suffix):
                raise BuildError('bdos128: %s%s is missing, build it first (./buildos)' % (KERNEL, suffix))
        org, end, symbols = bcos_rom.read_map(path + '.map')
        self.result.maps[KERNEL] = (org, end, symbols)
        if org != self.layout['BDOS7_CODE']:
            raise BuildError('bdos128: the kernel starts at 0x%04x, BDOS7_CODE is 0x%04x'
                             % (org, self.layout['BDOS7_CODE']))
        if end >= self.layout['BDOS7_CODELIMIT']:
            raise BuildError('bdos128: the kernel ends at 0x%04x, BDOS7_CODELIMIT is 0x%04x'
                             % (end, self.layout['BDOS7_CODELIMIT']))
        with open(path + '.prg', 'rb') as f:
            return f.read()

    def build(self):
        layout = self.layout
        check_installer(layout, read_defines(self.source(BC128, INSTALLER + '.basm')))
        check_buffers(layout)
        installer = self.part(INSTALLER)
        common = self.part(COMMON)
        lead = layout['INST_LEN']
        if len(installer) + len(common) > lead:
            raise BuildError('bdos128: installer (%d) and common code (%d) exceed INST_LEN, %d bytes'
                             % (len(installer), len(common), lead))
        page0_size = layout['BDOS7_CODE']
        page0 = self.part(PAGE0, '--gc', '--assert', ':__end <= 0x%04x' % page0_size, cpu=bcos_rom.ROM_CPU)
        kernel = self.kernel()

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


def _remove_outputs(out):
    """Remove the results of an earlier build, so a failed one leaves nothing that looks built."""
    names = [SYSTEM] + [name + suffix for name in (INSTALLER, COMMON, PAGE0) for suffix in ('.bin', '.map')]
    for name in names:
        path = os.path.join(out, name)
        if os.path.exists(path):
            os.remove(path)


def build(out=DEFAULT_OUT, src=SRC, python=None):
    """Build into the folder `out` from the sources and the built kernel under the source root `src`. Returns a
    `Build`."""
    result = Build()
    out = os.path.abspath(out)
    try:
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
    parser = argparse.ArgumentParser(prog='bdos128.py', description='compose BDOS.SYS for the 128 layout (#306, #307)')
    parser.add_argument('--out', metavar='DIR', default=DEFAULT_OUT, help='the output folder (default: %(default)s)')
    args = parser.parse_args(argv)
    result = build(args.out)
    print(result.text)
    return 0 if result.ok else 1


if __name__ == '__main__':
    sys.exit(main())
