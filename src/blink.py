"""blink.py, the bc16 reference linker for BOF v1 objects (#117).

It implements the algorithm BLINK uses (docs/07-toolchain-design.md, "What the
linker does" and "Linker algorithm (BLINK)") on top of `bof.read_records` (G15):

1. the module list starts `RUNTIME`, `NAME`; pass 1 reads every module in order and appends each
   `de` (NEED) name not listed yet. `NAME` is the file `name.o`, searched in the main object's
   folder, then in the library folder (`src/bc/`, or `lib_dir`);
2. pass 1 collects the `ad` addresses, sections, globals, local labels and each section's
   references, and keeps every CODE record with its fix records for pass 2;
3. duplicate globals (also `__end`/`__heap`/`__stack`, which the linker defines) and conflicting
   `ad` values are errors;
4. mark: the roots are every SECTABS section, the entry (the first section of the first module)
   and the section defining `F_main` (D3); an undefined symbol used by a kept section is an error;
5. layout from `#code` (default 0x4000, where a program starts; below it is a system image such as
   the bdos kernel, above it is an error): the entry, then `F_main`'s section (D10), then the other
   kept SECTSTAT sections in module-list order, then section order. `__end` is the address after
   the last placed byte, `__heap` the `#heap` address (D12), `__stack` the `#stack` address. Both
   are undefined without their directive;
6. size checks: over 32,640 bytes, or the end reaching `#heap` / `#codelimit` / `#stack`.

Stack placement (`#stack ADDR`, #367): only the module that defines `F_main` may have it, because
only its entry stub loads `__stack`. `#stack` must be below `#heap`. How deep the stack grows is not
checked.

Overlays (`#overlay ADDR`, #367): the directive makes its own module an overlay. "The root" is
everything else: the image `NAME.prg` of step 5.

- symbols, references and the mark step cover the whole link: root and overlays refer to each other
  by name. Whether a called bank is mapped is not checked;
- the kept SECTSTAT sections of an overlay are laid out from its address, in section order. Several
  overlays may have the same address;
- an overlay's area goes from its address to the end of that 16 KB slot, or to 0xf800 in slot 3. A
  loader writes whole sectors, so an overlay occupies its size rounded up to 128 bytes;
- while the `ad` records are collected, an `#overlay` is rejected in RUNTIME, in a ROM link and
  below 0x4000, and a second value in one module is a conflict. After the mark step it is rejected
  in the module that defines `F_main`. A rejected directive is ignored from then on: the module
  belongs to the root. After a conflict the first value counts;
- after the size checks of the root, each overlay with at least one byte is checked, in module-list
  order: the root's end above its address; its area too full; otherwise `#stack`, then `#heap`,
  inside its occupied sectors;
- an overlay is written as `X.ovr` (X = the module) beside `NAME.prg`. One without a kept byte is
  not checked and writes no file.

`link_layout()` runs steps 1-6 and returns a `Link`. Every error found is collected in
`Link.errors` as a complete `blink: error: ...` line (D8); nothing is written by this part.
When a module is missing or unreadable, mark, layout and the size checks are skipped
(`Link.incomplete`): their errors would only follow from the missing module.

Pass 2 (`resolve`, `link_program`) copies every kept section's CODE bytes and applies its fix
records in memory, exactly as the assembler encodes them (`patch_reference` in
bc81asmc/bc81asmc.py): ABS16 is the 2-byte address, HI8/LO8 one byte of it, HILO the high byte
at the offset and the low byte at offset + 2; REL7 (`jmr`) is the distance `target - p + 1` and
REL15 (`jrx`, `clr`) is `target - p - 1`, where p is the address of the placeholder, both
sign-magnitude (G5) within +-127 / +-32767. A jump out of range is an error naming the symbol
(AC-3). `main()` writes `NAME.prg` (lower case, beside the main object, D2) only when the whole
link, pass 2 included, found no error (D5): on error nothing is created and an old file is left
as it was. The `.ovr` files and the maps follow the same rule: all outputs are first written as temp
files, and put in place only when every one of them could be written.

`--map FILE` also writes the global symbols of the link as a symbol map in the `bc81asmc --map`
text format (`map_text`, `write_map`): `; bc81asmc map NAME.prg (linked by blink)`, then
`; org 0xHHHH end 0xHHHH` (org = `#code`, end = `__end`), then one `0xHHHH label NAME` line per
global (`__end`, `__heap` and `__stack` included when defined), sorted by address, then name. It is
written only on a clean link, through a temp file, like the `.prg`. FILE holds the globals of the
root. Each overlay that writes an `X.ovr` gets its own `x.map` beside FILE with its module's globals,
because several overlays may share addresses.

SECTABS sections (D4) are resolved like the others (so their range errors are reported), but a
`.prg` is one raw image loaded at `#code` and cannot hold bytes at another address: a kept
SECTABS section with bytes is an error, an empty one (labels or `.def`s only) is fine.

ROM link mode (`--rom`, `link_layout(..., rom=True)`, G18, #252; host only, BLINK has no such
mode): links a ROM image, such as bcOS, from an absolute main object (an `.org` file, one SECTABS
section) and relocatable modules.

- the module list is the main object `NAME`, then the `de` (NEED) names in first-seen order, as
  above, but there is no `RUNTIME` module and `F_main` is not needed;
- the image starts at the main object's absolute section, followed by the kept relocatable
  sections in module-list order, then section order. All sections are kept by default.
  `--rom --gc` (`rom=True, gc=True`) keeps only the absolute section and the sections reachable
  from it. Dropped sections contribute neither symbols to the map nor undefined-symbol errors;
- `__end` is defined (the address after the last placed byte), `__heap` and `__stack` are not;
- the program limits (32,640 bytes, `#heap`, `#codelimit`, `#stack`) do not apply and `#code` is
  ignored. `#overlay` is an error;
  an image end past 0xffff, an undefined symbol, a duplicate global, a jump out of range and any
  other absolute section (a second `.org` object) are errors;
- the output is the raw image, `NAME.b81` beside the main object or the `--out FILE`, written only
  on a clean link; `--map FILE` writes the map as above (`; bc81asmc map <output file> (linked by
  blink)`, org = the main object's `.org`).

Link-time asserts (`--assert EXPR`, `--assert-file FILE`, both repeatable, both modes): an
`.assert` that names a relocatable label is only a warning in `bc81asmc --obj` (A14), so a link
can check it once the addresses are known. `EXPR` has the `.assert` operand syntax (`:a OP :b`,
`:a OP 0xHHHH`, OP one of `= != < <= > >=`); `--assert-file` takes every `.assert` line of an
assembler source (the file itself, not its `#include` parts). A name is looked up in the link's
globals, then in the `.def name, 0xHHHH` lines of the same file. A failed assert, a name that is
neither, or a malformed `EXPR` is an error, so nothing is written.
"""

import argparse
import os
import re
import sys

import bof

DEFAULT_CODE = 0x4000           # where a program starts; a lower #code links a system image
MAX_IMAGE_SIZE = 32640          # 255 sectors of 128 bytes, the file-system limit
FIRST_MODULE = 'RUNTIME'
MAIN_SYMBOL = 'F_main'
END_SYMBOL = '__end'
HEAP_SYMBOL = '__heap'
STACK_SYMBOL = '__stack'
LINKER_SYMBOLS = (END_SYMBOL, HEAP_SYMBOL, STACK_SYMBOL)
# linker symbols that exist only with their directive: name -> ADDR kind
ADDR_SYMBOLS = {HEAP_SYMBOL: bof.ADDR_HEAP, STACK_SYMBOL: bof.ADDR_STACK}
ROM_LINKER_SYMBOLS = (END_SYMBOL,)
ROM_SUFFIX = '.b81'
OVERLAY_SUFFIX = '.ovr'
MIN_OVERLAY = 0x4000            # below it is bcOS or bdos
SLOT_SIZE = 0x4000              # an overlay's area ends with its 16 KB slot
COMMON_AREA = 0xf800            # ... or here in slot 3
SECTOR_SIZE = 128
ERROR_PREFIX = 'blink: error: '
DEFAULT_LIB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bc')
COMMAND_LINE = 'the command line'


def object_file_name(module):
    """The file holding module `module`: `name.o`, lower case, as `bc81asmc --obj` writes it."""
    return module.lower() + '.o'


class Fix:
    """One fix entry of a CODE record: `kind` (a `bof.FIX_*`), `offset` in the record and the
    16-bit `target` (read from the placeholder for ABS16/REL15)."""

    def __init__(self, kind, offset, target):
        self.kind = kind
        self.offset = offset
        self.target = target

    def __repr__(self):
        return 'Fix(%s, %d, %04x)' % (bof.RECORD_NAMES[self.kind], self.offset, self.target)


class Chunk:
    """One CODE record of a section: its `offset` in the section, its `data` and its `fixes`."""

    def __init__(self, offset, data):
        self.offset = offset
        self.data = bytes(data)
        self.fixes = []


class Section:
    """One section of a module. `absolute` is True for SECTABS (then `address` is fixed by the
    object); for SECTSTAT `address` is assigned by the layout (None while unplaced)."""

    def __init__(self, module, index, name, absolute, address=None):
        self.module = module
        self.index = index
        self.name = name
        self.absolute = absolute
        self.address = address
        self.size = 0
        self.chunks = []
        self.globals = []           # (name, offset)
        self.refs = []              # fix targets in order of first use, no repeats
        self.kept = False

    def __repr__(self):
        return 'Section(%s.%s)' % (self.module.name, self.name)

    def describe(self):
        return "section '%s' of module %s" % (self.name, self.module.name)


class Module:
    """One object read by pass 1."""

    def __init__(self, name, path, needed_by):
        self.name = name            # from the header once read, otherwise the list name
        self.list_name = name       # the name in the module list (command line or NEED)
        self.path = path
        self.needed_by = needed_by
        self.symbols = []           # EXTRN names: symbol k is symbols[k]
        self.sections = []
        self.labels = {}            # local label n -> (section, offset)
        self.needs = []
        self.addrs = []             # (kind, value)
        self.absolutes = []         # (name, value) from ABS records
        self.overlay = None         # its Overlay, or None: the module belongs to the root

    def target_name(self, target):
        """Readable name of a fix target: the symbol name, or `MODULE label n`."""
        if target & bof.LOCAL_LABEL_FLAG:
            return '%s label %d' % (self.name, target & ~bof.LOCAL_LABEL_FLAG & 0xFFFF)
        if target < len(self.symbols):
            return self.symbols[target]
        return '%s symbol %d' % (self.name, target)


class Overlay:
    """The area of a module with `#overlay`: its own address and its own file `X.ovr`."""

    def __init__(self, module, address):
        self.module = module
        self.address = address
        self.size = 0               # bytes of the kept sections; 0: no file is written
        self.image = None           # pass 2: the bytes of the file (set by resolve)

    @property
    def name(self):
        return self.module.name

    @property
    def file_name(self):
        return self.module.list_name.lower() + OVERLAY_SUFFIX

    @property
    def map_name(self):
        return self.module.list_name.lower() + '.map'

    @property
    def end(self):
        return self.address + self.size

    @property
    def sectors(self):
        return (self.size + SECTOR_SIZE - 1) // SECTOR_SIZE

    @property
    def occupied_end(self):
        """The address after the last sector a loader writes."""
        return self.address + self.sectors * SECTOR_SIZE

    @property
    def area_end(self):
        return min((self.address // SLOT_SIZE + 1) * SLOT_SIZE, COMMON_AREA)

    def report(self):
        return 'blink: %s -> %s, %d bytes at %04x' % (
            self.name, self.file_name if self.size else 'no file', self.size, self.address)


class Definition:
    """A global: in `section` at `offset`, or absolute with `value` (ABS record or linker)."""

    def __init__(self, name, module=None, section=None, offset=0, value=None):
        self.name = name
        self.module = module        # None for a linker-defined symbol
        self.section = section
        self.offset = offset
        self.value = value

    def owner(self):
        return 'the linker' if self.module is None else 'module %s' % self.module.name


class Link:
    """The result of `link_layout`. `ok` is True when `errors` is empty."""

    def __init__(self, name, main_dir, lib_dir, rom=False, out=None):
        self.name = name
        self.main_dir = main_dir
        self.lib_dir = lib_dir
        self.rom = rom              # ROM link mode (G18): no RUNTIME, image from the .org section
        self.out = out              # the output file chosen on the command line (ROM mode), or None
        self.modules = []
        self.globals = {}           # name -> Definition
        self.addrs = {}             # ADDR kind -> (value, module name); not #overlay
        self.entry = None
        self.main_section = None
        self.kept = []              # kept sections: SECTSTAT of the root, of the overlays, then SECTABS
        self.dropped = []           # dropped sections, module/section order
        self.code = DEFAULT_CODE
        self.size = 0               # bytes of the appended image (SECTSTAT sections of the root)
        self.end = DEFAULT_CODE     # address after the last placed byte
        self.symbols = {}           # name -> address of every resolved global
        self.errors = []
        self.incomplete = False     # a module is missing or unreadable: no mark/layout was done
        self.image = None           # pass 2: the bytes of the appended image (set by resolve)

    @property
    def ok(self):
        return not self.errors

    @property
    def overlays(self):
        """The overlays in module-list order."""
        return [m.overlay for m in self.modules if m.overlay is not None]

    @property
    def placed(self):
        """The root's kept SECTSTAT sections in image order."""
        return [s for s in self.kept if not s.absolute and s.module.overlay is None]

    def error(self, message):
        self.errors.append(ERROR_PREFIX + message)

    def target_address(self, module, target):
        """Address of fix `target` of `module` after the layout, or None if unresolved."""
        if target & bof.LOCAL_LABEL_FLAG:
            hit = module.labels.get(target & ~bof.LOCAL_LABEL_FLAG & 0xFFFF)
            if hit is None or hit[0].address is None:
                return None
            return hit[0].address + hit[1]
        if target >= len(module.symbols):
            return None
        return self.symbols.get(module.symbols[target])

    @property
    def output_path(self):
        """`NAME.prg`, lower case, beside the main object (D2); in ROM mode the `--out` file or
        `NAME.b81` beside the main object."""
        if self.out is not None:
            return self.out
        return os.path.join(self.main_dir, self.name.lower() + (ROM_SUFFIX if self.rom else '.prg'))

    def overlay_path(self, overlay):
        """`X.ovr`, lower case, beside `NAME.prg`."""
        return os.path.join(self.main_dir, overlay.file_name)

    def report(self):
        """One line for the root (its counts cover the whole link), then one line per overlay."""
        lines = ['blink: %s -> %s, %d bytes, %d sections kept, %d dropped' % (
            self.name, os.path.basename(self.output_path), self.size, len(self.kept), len(self.dropped))]
        return '\n'.join(lines + [overlay.report() for overlay in self.overlays])


# ---------------------------------------------------------------------------------------
# Pass 1
# ---------------------------------------------------------------------------------------
def find_object(module, main_dir, lib_dir):
    """Path of `module`'s object: the main folder first, then the library folder; None if absent."""
    file_name = object_file_name(module)
    for folder in (main_dir, lib_dir):
        path = os.path.join(folder, file_name)
        if os.path.isfile(path):
            return path
    return None


def _add_ref(section, target):
    if target not in section.refs:
        section.refs.append(target)


def read_module(link, module, data):
    """Pass 1 for one object: fill `module` from its bytes. Errors go to `link`; returns False
    when the object can't be used at all."""
    try:
        records = bof.read_records(data)
    except bof.BofError as e:
        link.error('module %s: bad object %s: %s' % (module.name, module.path, e))
        return False
    module.name = records[0].fields['module']
    section = None
    chunk = None
    for r in records[1:]:
        f = r.fields
        tag = r.tag
        if tag in bof.FIX_SPAN:
            if tag in bof.FIX_OFFSET_ONLY:
                entries = [(o, chunk.data[o] << 8 | chunk.data[o + 1]) for o in f['offsets']]
            else:
                entries = f['entries']
            for offset, target in entries:
                chunk.fixes.append(Fix(tag, offset, target))
                _add_ref(section, target)
            continue
        chunk = None
        if tag == bof.TAG_EXTRN:
            module.symbols.append(f['name'])
        elif tag == bof.TAG_NEED:
            module.needs.append(f['name'])
        elif tag == bof.TAG_ADDR:
            module.addrs.append((f['kind'], f['value']))
        elif tag in (bof.TAG_SECTSTAT, bof.TAG_SECTABS):
            absolute = tag == bof.TAG_SECTABS
            section = Section(module, len(module.sections), f['name'], absolute,
                              f['address'] if absolute else None)
            module.sections.append(section)
        elif tag == bof.TAG_ABS:
            module.absolutes.append((f['name'], f['value']))
        elif tag in (bof.TAG_GLOBL, bof.TAG_LABEL, bof.TAG_CODE):
            if section is None:
                link.error('module %s: %s record at offset %d is outside a section'
                           % (module.name, r.name, r.offset))
                return False
            if tag == bof.TAG_GLOBL:
                section.globals.append((f['name'], section.size))
            elif tag == bof.TAG_LABEL:
                if f['n'] in module.labels:
                    link.error('module %s: local label %d is defined twice' % (module.name, f['n']))
                module.labels[f['n']] = (section, section.size)
            else:
                chunk = Chunk(section.size, f['bytes'])
                section.chunks.append(chunk)
                section.size += len(chunk.data)
    return True


def _read_modules(link, name):
    name = name.upper()
    queue = [(FIRST_MODULE, COMMAND_LINE), (name, COMMAND_LINE)]
    if link.rom:
        queue = queue[1:]           # ROM mode: the main object first, no RUNTIME
    listed = set(mod_name for mod_name, _ in queue)
    i = 0
    while i < len(queue):
        mod_name, needed_by = queue[i]
        i += 1
        path = find_object(mod_name, link.main_dir, link.lib_dir)
        if path is None:
            link.incomplete = True
            link.error('module %s not found (%s, needed by %s)'
                       % (mod_name, object_file_name(mod_name), needed_by))
            continue
        with open(path, 'rb') as fh:
            data = fh.read()
        module = Module(mod_name, path, needed_by)
        if not read_module(link, module, data):
            link.incomplete = True
            continue
        link.modules.append(module)
        for need in module.needs:
            if need.upper() not in listed:
                listed.add(need.upper())
                queue.append((need.upper(), 'module %s' % module.name))


def _collect_addrs(link):
    for module in link.modules:
        for kind, value in module.addrs:
            if kind == bof.ADDR_OVERLAY:
                _collect_overlay(link, module, value)
                continue
            seen = link.addrs.get(kind)
            if seen is None:
                link.addrs[kind] = (value, module.name)
            elif seen[0] != value:
                link.error('conflicting %s: %04x in module %s, %04x in module %s'
                           % (bof.ADDR_KINDS[kind], seen[0], seen[1], value, module.name))


def _collect_overlay(link, module, address):
    """One `#overlay` of `module`. A rejected one leaves the module as it is."""
    if link.rom:
        link.error('ROM link: module %s has #overlay %04x' % (module.name, address))
    elif module.list_name == FIRST_MODULE:
        link.error('module %s cannot be an overlay: it has the entry' % module.name)
    elif address < MIN_OVERLAY:
        link.error('module %s: #overlay %04x is below %04x' % (module.name, address, MIN_OVERLAY))
    elif module.overlay is None:
        module.overlay = Overlay(module, address)
    elif module.overlay.address != address:
        link.error('conflicting #overlay in module %s: %04x and %04x'
                   % (module.name, module.overlay.address, address))


def _define(link, definition):
    name = definition.name
    seen = link.globals.get(name)
    if seen is not None:
        if seen.module is definition.module:
            link.error('duplicate symbol %s: defined twice in module %s' % (name, seen.module.name))
        else:
            link.error('duplicate symbol %s: defined by %s and %s'
                       % (name, seen.owner(), definition.owner()))
        return
    link.globals[name] = definition


def _collect_globals(link):
    for name in (ROM_LINKER_SYMBOLS if link.rom else LINKER_SYMBOLS):
        link.globals[name] = Definition(name)
    for module in link.modules:
        for section in module.sections:
            for name, offset in section.globals:
                _define(link, Definition(name, module, section, offset))
        for name, value in module.absolutes:
            _define(link, Definition(name, module, value=value))


# ---------------------------------------------------------------------------------------
# Mark
# ---------------------------------------------------------------------------------------
def _target_section(link, module, target):
    """(section the target lives in or None, undefined-name or None)."""
    if target & bof.LOCAL_LABEL_FLAG:
        hit = module.labels.get(target & ~bof.LOCAL_LABEL_FLAG & 0xFFFF)
        if hit is None:
            return None, module.target_name(target)
        return hit[0], None
    if target >= len(module.symbols):
        return None, module.target_name(target)
    name = module.symbols[target]
    definition = link.globals.get(name)
    if definition is None:
        return None, name
    if definition.module is None and name in ADDR_SYMBOLS and ADDR_SYMBOLS[name] not in link.addrs:
        return None, name           # D12: no #heap, no __heap; no #stack, no __stack
    return definition.section, None


def _mark(link):
    sections = [s for m in link.modules for s in m.sections]
    roots = [s for s in sections if s.absolute]
    first = link.modules[0] if link.modules else None
    if first is not None and first.list_name == FIRST_MODULE:
        if first.sections:
            link.entry = first.sections[0]
            roots.insert(0, link.entry)
        else:
            link.error('module %s has no sections: there is no entry' % first.name)
    main = link.globals.get(MAIN_SYMBOL)
    if main is None:
        link.error('undefined symbol %s' % MAIN_SYMBOL)
    elif main.section is None:
        link.error('symbol %s of %s is not in a section' % (MAIN_SYMBOL, main.owner()))
    else:
        link.main_section = main.section
        roots.append(main.section)
    _mark_reachable(link, roots)
    _report_undefined(link, sections)


def _mark_reachable(link, roots):
    work = []
    for s in roots:
        if not s.kept:
            s.kept = True
            work.append(s)
    while work:
        section = work.pop()
        for target in section.refs:
            dest, _ = _target_section(link, section.module, target)
            if dest is not None and not dest.kept:
                dest.kept = True
                work.append(dest)


def _report_undefined(link, sections):
    """An undefined symbol used by a kept section is an error, once per name and module."""
    reported = set()
    for section in sections:
        if not section.kept:
            continue
        for target in section.refs:
            _, undefined = _target_section(link, section.module, target)
            if undefined is not None and (undefined, section.module.name) not in reported:
                reported.add((undefined, section.module.name))
                link.error('undefined symbol %s (used by module %s)' % (undefined, section.module.name))


def _mark_rom(link, gc):
    """The main object's absolute section is the entry and the only root with --gc."""
    sections = [s for m in link.modules for s in m.sections]
    main = link.modules[0]
    entry = next((s for s in main.sections if s.absolute), None)
    if entry is None:
        link.error('ROM link: the main module %s has no absolute section (.org)' % main.name)
    else:
        link.entry = entry
    for s in sections:
        if s.absolute and s is not link.entry:
            link.error('ROM link: %s at %04x is a second absolute section (only the main object '
                       'has one)' % (s.describe(), s.address))
    if gc:
        _mark_reachable(link, [entry] if entry is not None else [])
    else:
        for s in sections:
            s.kept = True
    _report_undefined(link, sections)


# ---------------------------------------------------------------------------------------
# Layout and size checks
# ---------------------------------------------------------------------------------------
def _check_main_module(link):
    """The rules that need the module of `F_main`: it is no overlay, and only it has `#stack`."""
    if link.main_section is None:
        return                      # reported by _mark
    main = link.main_section.module
    if main.overlay is not None:
        link.error('module %s cannot be an overlay: it defines %s' % (main.name, MAIN_SYMBOL))
        main.overlay = None
    for module in link.modules:
        if module is not main and any(kind == bof.ADDR_STACK for kind, _ in module.addrs):
            link.error('#stack in module %s: only module %s, which defines %s, can have it'
                       % (module.name, main.name, MAIN_SYMBOL))


def _place(sections, address):
    """Give `sections` consecutive addresses from `address`; returns the address after them."""
    for s in sections:
        s.address = address
        address += s.size
    return address


def _layout(link):
    sections = [s for m in link.modules for s in m.sections]
    if bof.ADDR_CODE in link.addrs:
        link.code = link.addrs[bof.ADDR_CODE][0]
    if link.code > DEFAULT_CODE:
        link.error('#code %04x: a program starts at %04x' % (link.code, DEFAULT_CODE))
    order = []
    for first in (link.entry, link.main_section):
        if first is not None and first.kept and not first.absolute and first not in order:
            order.append(first)
    order += [s for s in sections if s.kept and not s.absolute and s.module.overlay is None
              and s not in order]
    link.end = _place(order, link.code)
    link.size = link.end - link.code
    for overlay in link.overlays:
        own = [s for s in overlay.module.sections if s.kept and not s.absolute]
        overlay.size = _place(own, overlay.address) - overlay.address
        order += own
    link.kept = order + [s for s in sections if s.kept and s.absolute]
    link.dropped = [s for s in sections if not s.kept]
    for name, definition in link.globals.items():
        if definition.module is None:
            continue
        if definition.section is None:
            link.symbols[name] = definition.value
        elif definition.section.kept:
            link.symbols[name] = definition.section.address + definition.offset
    link.symbols[END_SYMBOL] = link.end
    for name, kind in ADDR_SYMBOLS.items():
        if kind in link.addrs:
            link.symbols[name] = link.addrs[kind][0]


def _layout_rom(link):
    """ROM mode: the main object's absolute section, then each kept SECTSTAT section in module-list
    order, then section order. `__end` is the address after the last placed byte."""
    sections = [s for m in link.modules for s in m.sections]
    link.code = link.entry.address
    order = [link.entry] + [s for s in sections if s.kept and not s.absolute]
    address = link.code
    for s in order:
        s.address = address
        address += s.size
    link.size = address - link.code
    link.end = address
    link.kept = order + [s for s in sections if s.kept and s.absolute and s is not link.entry]
    link.dropped = [s for s in sections if not s.kept]
    for name, definition in link.globals.items():
        if definition.module is None:
            continue
        if definition.section is None:
            link.symbols[name] = definition.value
        elif definition.section.kept:
            link.symbols[name] = definition.section.address + definition.offset
    link.symbols[END_SYMBOL] = link.end


def _check_rom(link):
    if link.end > 0x10000:
        link.error('image end %05x is beyond the address space' % link.end)


def _check(link):
    if link.size > MAX_IMAGE_SIZE:
        link.error('program too big: %d bytes, at most %d' % (link.size, MAX_IMAGE_SIZE))
    if link.end > 0x10000:
        link.error('image end %05x is beyond the address space' % link.end)
    for kind in (bof.ADDR_HEAP, bof.ADDR_CODELIMIT, bof.ADDR_STACK):
        if kind in link.addrs:
            limit = link.addrs[kind][0]
            if link.end >= limit:
                link.error('image end %04x reaches %s %04x' % (link.end, bof.ADDR_KINDS[kind], limit))
    if bof.ADDR_STACK in link.addrs and bof.ADDR_HEAP in link.addrs:
        stack, heap = link.addrs[bof.ADDR_STACK][0], link.addrs[bof.ADDR_HEAP][0]
        if stack >= heap:
            link.error('#stack %04x is not below #heap %04x' % (stack, heap))
    for overlay in link.overlays:
        if overlay.size:
            _check_overlay(link, overlay)
    spans = [(link.code, link.end, 'the program image')] if link.size else []
    spans += [(s.address, s.address + s.size, s.describe())
              for s in link.kept if s.absolute and s.size]
    for i, (a0, a1, what_a) in enumerate(spans):
        for b0, b1, what_b in spans[i + 1:]:
            if a0 < b1 and b0 < a1:
                link.error('%s (%04x-%04x) overlaps %s (%04x-%04x)'
                           % (what_a, a0, a1 - 1, what_b, b0, b1 - 1))


def _check_overlay(link, overlay):
    if link.end > overlay.address:
        link.error('image end %04x is above overlay %s at %04x'
                   % (link.end, overlay.name, overlay.address))
    if overlay.occupied_end > overlay.area_end:
        link.error('overlay %s too big: %d bytes (%d sectors) at %04x, its area ends at %04x'
                   % (overlay.name, overlay.size, overlay.sectors, overlay.address, overlay.area_end))
        return
    for kind in (bof.ADDR_STACK, bof.ADDR_HEAP):
        if kind in link.addrs:
            value = link.addrs[kind][0]
            if overlay.address <= value < overlay.occupied_end:
                link.error('%s %04x is inside overlay %s (%04x-%04x)'
                           % (bof.ADDR_KINDS[kind], value, overlay.name, overlay.address,
                              overlay.occupied_end - 1))


# ---------------------------------------------------------------------------------------
# Link-time asserts (--assert, --assert-file; G18)
# ---------------------------------------------------------------------------------------
ASSERT_COMPARE = {
    '=': lambda a, b: a == b, '!=': lambda a, b: a != b,
    '<': lambda a, b: a < b, '<=': lambda a, b: a <= b,
    '>': lambda a, b: a > b, '>=': lambda a, b: a >= b}
_NAME = r'[A-Za-z_][A-Za-z0-9_]*'
_OPERAND = r'(?::?%s|0x[0-9a-fA-F]{4}|0x[0-9a-fA-F]{2})' % _NAME
ASSERT_RE = re.compile(r'^\s*(%s)\s*(<=|>=|!=|<|>|=)\s*(%s)\s*$' % (_OPERAND, _OPERAND))
ASSERT_LINE_RE = re.compile(r'^\s*(?:%s:)?\s*\.assert\s+([^;]*?)\s*(?:;.*)?$' % _NAME)
DEF_LINE_RE = re.compile(r'^\s*(?:%s:)?\s*\.def\s+(%s)\s*,\s*(0x[0-9a-fA-F]+)\s*(?:;.*)?$'
                         % (_NAME, _NAME))


class LinkAssert:
    """One link-time assert: `text` in the `.assert` operand syntax (`:a OP :b`, `:a OP 0xHHHH`),
    `where` it comes from (`FILE:LINE` or the command line) and `defs`, the `.def` values of
    its file (a name that is no global of the link is looked up there)."""

    def __init__(self, text, where=COMMAND_LINE, defs=None):
        self.text = text
        self.where = where
        self.defs = defs or {}

    def __repr__(self):
        return 'LinkAssert(%r, %r)' % (self.text, self.where)


def read_assert_file(path):
    """The `.assert` lines of an assembler source as `LinkAssert`s, with the file's `.def` values
    (only `.def name, 0xHHHH` lines of the file itself; `#include`d parts are not read)."""
    with open(path, 'r', encoding='utf8') as fh:
        lines = fh.read().splitlines()
    defs = {}
    for raw in lines:
        m = DEF_LINE_RE.match(raw)
        if m:
            defs[m.group(1)] = int(m.group(2), 16)
    asserts = []
    for number, raw in enumerate(lines, 1):
        m = ASSERT_LINE_RE.match(raw)
        if m:
            asserts.append(LinkAssert(m.group(1), '%s:%d' % (os.path.basename(path), number), defs))
    return asserts


def _assert_value(link, check, operand):
    if operand.startswith('0x'):
        return int(operand, 16)
    name = operand.lstrip(':')
    if name in link.symbols:
        return link.symbols[name]
    return check.defs.get(name)


def check_asserts(link, asserts):
    """Evaluate each `LinkAssert` against the global symbols of the laid-out link (and the `.def`s
    of its file). A failed comparison, an unknown name or a malformed assert is an error."""
    for check in asserts:
        m = ASSERT_RE.match(check.text)
        if m is None:
            link.error('bad assert %r (%s): expected :a OP :b or :a OP 0xHHHH, OP one of '
                       '= != < <= > >=' % (check.text, check.where))
            continue
        left, op, right = m.groups()
        values = []
        for operand in (left, right):
            value = _assert_value(link, check, operand)
            if value is None:
                link.error('assert %s (%s): %s is not a global symbol of the link (make it .global)'
                           % (check.text, check.where, operand))
            values.append(value)
        if None in values:
            continue
        if not ASSERT_COMPARE[op](values[0], values[1]):
            link.error('assertion failed: %s %s %s (0x%04x %s 0x%04x) (%s)'
                       % (left, op, right, values[0], op, values[1], check.where))


# ---------------------------------------------------------------------------------------
# Pass 2
# ---------------------------------------------------------------------------------------
REL7_LIMIT = 0x7F
REL15_LIMIT = 0x7FFF


def rel7_distance(target, placeholder):
    """The `jmr` distance the assembler encodes for a placeholder at `placeholder` ('lorel')."""
    return target - placeholder + 1


def rel15_distance(target, placeholder):
    """The `jrx`/`clr` distance the assembler encodes for a placeholder at `placeholder` ('rel15')."""
    return target - placeholder - 1


def encode_rel7(distance):
    """The 1-byte sign-magnitude (G5) form of `distance`, or None when out of +-127."""
    if distance < -REL7_LIMIT or distance > REL7_LIMIT:
        return None
    return (-distance) | 0x80 if distance < 0 else distance


def encode_rel15(distance):
    """The 2-byte sign-magnitude (G5) form of `distance` as an int, or None when out of +-32767."""
    if distance < -REL15_LIMIT or distance > REL15_LIMIT:
        return None
    return (-distance) | 0x8000 if distance < 0 else distance


def _patch(link, section, data, at, fix):
    """Apply `fix` to `data` (the section's bytes) at section offset `at`. Unresolved targets
    are skipped: mark has reported them already."""
    target = link.target_address(section.module, fix.target)
    if target is None:
        return
    target &= 0xFFFF
    kind = fix.kind
    if kind == bof.FIX_ABS16:
        data[at] = target >> 8
        data[at + 1] = target & 0xFF
    elif kind == bof.FIX_HI8:
        data[at] = target >> 8
    elif kind == bof.FIX_LO8:
        data[at] = target & 0xFF
    elif kind == bof.FIX_HILO:
        data[at] = target >> 8
        data[at + 2] = target & 0xFF
    else:
        placeholder = section.address + at
        if kind == bof.FIX_REL7:
            distance = rel7_distance(target, placeholder)
            value, limit = encode_rel7(distance), REL7_LIMIT
        else:
            distance = rel15_distance(target, placeholder)
            value, limit = encode_rel15(distance), REL15_LIMIT
        if value is None:
            link.error('relative jump to %s out of range: %d bytes, %s reaches at most %d (%s)'
                       % (section.module.target_name(fix.target), distance,
                          bof.RECORD_NAMES[kind], limit, section.describe()))
        elif kind == bof.FIX_REL7:
            data[at] = value
        else:
            data[at] = value >> 8
            data[at + 1] = value & 0xFF


def section_bytes(link, section):
    """The bytes of a placed section with every fix applied (errors go to `link`)."""
    data = bytearray(section.size)
    for chunk in section.chunks:
        data[chunk.offset:chunk.offset + len(chunk.data)] = chunk.data
        for fix in chunk.fixes:
            _patch(link, section, data, chunk.offset + fix.offset, fix)
    return data


def resolve(link):
    """Pass 2: build `link.image` and each `Overlay.image` in memory from the kept sections. Nothing
    is written."""
    if link.incomplete or not link.modules or (link.rom and link.entry is None):
        return link
    image = bytearray(link.size)
    overlay_images = {overlay: bytearray(overlay.size) for overlay in link.overlays}
    for section in link.kept:
        if link.rom and section.absolute and section is not link.entry:
            continue                # a second absolute section: reported by _mark_rom
        data = section_bytes(link, section)
        if not section.absolute and section.module.overlay is not None:
            overlay = section.module.overlay
            start = section.address - overlay.address
            overlay_images[overlay][start:start + len(data)] = data
        elif not section.absolute or (link.rom and section is link.entry):
            start = section.address - link.code
            image[start:start + len(data)] = data
        elif data:
            link.error('%s at %04x has %d bytes: %s holds only the image at #code %04x'
                       % (section.describe(), section.address, len(data),
                          os.path.basename(link.output_path), link.code))
    link.image = bytes(image)
    for overlay, data in overlay_images.items():
        overlay.image = bytes(data)
    return link


def link_program(name, lib_dir=None, rom=False, out=None, asserts=None, gc=False):
    """The whole link in memory: `link_layout` then pass 2. `Link.image` holds the bytes; write
    them (`write_output`) only when `Link.ok`."""
    return resolve(link_layout(name, lib_dir, rom, out, asserts, gc))


class OutputError(OSError):
    """The output file `path` cannot be written."""

    def __init__(self, path, reason):
        super().__init__('%s: %s' % (path, reason))
        self.path = path
        self.reason = reason


def write_files(files):
    """Write every (path, bytes) of `files`, or none: all go to temp files first and are put in
    place only when every temp file is complete. Raises OutputError."""
    written = []
    path = None
    try:
        seen = set()
        for path, data in files:
            key = os.path.normcase(os.path.abspath(path))
            if key in seen:
                raise OutputError(path, 'two output files have this name')
            seen.add(key)
            if os.path.isdir(path):
                raise OutputError(path, 'it is a folder')
            written.append(path + '.tmp')
            with open(path + '.tmp', 'wb') as fh:
                fh.write(data)
        for path, _ in files:
            os.replace(path + '.tmp', path)
    except OSError as e:
        for tmp in written:
            if os.path.isfile(tmp):
                os.remove(tmp)
        if isinstance(e, OutputError):
            raise
        raise OutputError(path, e) from e


def _require_clean(link):
    if not link.ok or link.image is None:
        raise ValueError('the link has errors: nothing is written')


def output_files(link):
    """(path, bytes) of `NAME.prg` and of each overlay file of a clean link."""
    _require_clean(link)
    return [(link.output_path, link.image)] + [
        (link.overlay_path(overlay), overlay.image) for overlay in link.overlays if overlay.size]


def map_files(link, path):
    """(path, bytes) of the root's map `path` and of each overlay's `x.map` beside it."""
    _require_clean(link)
    folder = os.path.dirname(path)
    return [(path, map_text(link).encode('utf8'))] + [
        (os.path.join(folder, overlay.map_name), map_text(link, overlay).encode('utf8'))
        for overlay in link.overlays if overlay.size]


def write_output(link):
    """Write the `output_files` of a clean link, all or none; returns `link.output_path`."""
    write_files(output_files(link))
    return link.output_path


def map_text(link, overlay=None):
    """The symbol map of a clean link in the `bc81asmc --map` format (D9): the globals of the root
    (with the linker's own symbols), or those of `overlay`'s module."""
    if overlay is None:
        file_name, org, end = os.path.basename(link.output_path), link.code, link.end
    else:
        file_name, org, end = overlay.file_name, overlay.address, overlay.end
    lines = ['; bc81asmc map %s (linked by blink)' % file_name,
             '; org 0x%04x end 0x%04x' % (org, end)]
    for name, value in sorted(link.symbols.items(), key=lambda item: (item[1], item[0])):
        module = link.globals[name].module
        if (None if module is None else module.overlay) is overlay:
            lines.append('0x%04x label %s' % (value, name))
    return '\n'.join(lines) + '\n'


def write_map(link, path):
    """Write the `map_files` of a clean link, all or none; returns `path`."""
    write_files(map_files(link, path))
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(prog='blink.py', description='blink - the bc16 reference linker for BOF v1 objects')
    parser.add_argument('name', help='the main module: NAME or path/name (the object is name.o)')
    parser.add_argument('--lib', metavar='DIR', default=None,
                        help='the library folder (default: src/bc/, the folder of runtime.o)')
    parser.add_argument('--map', metavar='FILE', default=None,
                        help='also write the symbol map (bc81asmc --map format) to FILE on a clean link, '
                             'and x.map beside it for each overlay X')
    parser.add_argument('--rom', action='store_true',
                        help='ROM link mode (G18): no RUNTIME, the image starts at the '
                             'main object\'s .org section; writes NAME.b81 (or --out)')
    parser.add_argument('--gc', action='store_true',
                        help='with --rom, keep only sections reachable from the main object')
    parser.add_argument('--out', metavar='FILE', default=None,
                        help='the output file of a ROM link (default: NAME.b81 beside the main object)')
    parser.add_argument('--assert', dest='asserts', metavar='EXPR', action='append', default=[],
                        help='check ":a OP :b" or ":a OP 0xHHHH" against the globals of the link (repeatable)')
    parser.add_argument('--assert-file', dest='assert_files', metavar='FILE', action='append', default=[],
                        help='check every .assert line of the assembler source FILE at link (repeatable)')
    args = parser.parse_args(argv)
    if args.out is not None and not args.rom:
        parser.error('--out needs --rom')
    if args.gc and not args.rom:
        parser.error('--gc needs --rom')
    asserts = [LinkAssert(text) for text in args.asserts]
    for path in args.assert_files:
        try:
            asserts += read_assert_file(path)
        except (OSError, UnicodeDecodeError) as e:
            sys.stderr.write(ERROR_PREFIX + 'cannot read %s: %s\n' % (path, e))
            return 1
    link = link_program(args.name, args.lib, args.rom, args.out, asserts, args.gc)
    if not link.ok:
        for message in link.errors:
            sys.stderr.write(message + '\n')
        return 1
    files = output_files(link)
    if args.map is not None:
        files += map_files(link, args.map)
    try:
        write_files(files)
    except OutputError as e:
        sys.stderr.write(ERROR_PREFIX + 'cannot write %s: %s\n' % (e.path, e.reason))
        return 1
    print(link.report())
    return 0


def link_layout(name, lib_dir=None, rom=False, out=None, asserts=None, gc=False):
    """Pass 1, mark, layout and size checks for main object `name` (a module name or a path,
    with or without `.o`). Returns a `Link`; `Link.errors` holds every error found.
    `rom` selects ROM mode (G18), `gc` trims unreachable ROM sections and `out` selects the ROM
    output file. `asserts` is a list of
    `LinkAssert`, checked against the link's symbols after the layout."""
    if gc and not rom:
        raise ValueError('gc needs rom')
    if name.lower().endswith('.o'):
        name = name[:-2]
    main_dir = os.path.dirname(name) or '.'
    module = os.path.basename(name)
    link = Link(module, main_dir, lib_dir if lib_dir is not None else DEFAULT_LIB_DIR, rom, out)
    _read_modules(link, module)
    if not link.modules:
        return link
    _collect_addrs(link)
    _collect_globals(link)
    if link.incomplete:
        return link                 # undefined symbols and sizes would only be noise
    if rom:
        _mark_rom(link, gc)
        if link.entry is None:
            return link
        _layout_rom(link)
        _check_rom(link)
    else:
        _mark(link)
        _check_main_module(link)
        _layout(link)
        _check(link)
    check_asserts(link, asserts or [])
    return link


if __name__ == '__main__':
    sys.exit(main())
