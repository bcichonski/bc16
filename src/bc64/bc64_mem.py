import contextlib
import contextvars
import operator
import os
import sys

ROM_PROTECT_MODES = ('warn', 'stop')

# bcOS jump-table slots written legitimately at run time:
# - slot 0x14 (fatal, 0x0034-0x0035): redirected by bdos (bdio_install, D19) and restored by `bcos`
# - slot 0x37 (bdio_call, 0x007a-0x007b): filled by bdos (bdio_install, G1)
BCOS_FATAL_SLOT_INDEX = 0x14
BCOS_BDIO_SLOT_INDEX = 0x37

# Documented default protected ranges (half-open [start, end)) for bcOS 1.3 when no .map file is present:
# 0x0000-0x0033, 0x0036-0x0079, 0x007c-0x0d11 (excludes slots 0x14, 0x37 and var_* up to user_mem at 0x0d3d).
DEFAULT_ROM_RANGES = (
    (0x0000, 0x0034),
    (0x0036, 0x007a),
    (0x007c, 0x0d12),
)


def subtract_ranges(base_range, exclusions):
    """Subtract half-open [start, end) exclusion intervals from base_range, returning sorted non-empty ranges."""
    start, end = base_range
    if end <= start:
        return ()
    merged = []
    for ex_start, ex_end in sorted(exclusions):
        if ex_end <= start or ex_start >= end:
            continue
        clamped_start = max(start, ex_start)
        clamped_end = min(end, ex_end)
        if clamped_end <= clamped_start:
            continue
        if merged and clamped_start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], clamped_end))
        else:
            merged.append((clamped_start, clamped_end))
    result = []
    cursor = start
    for ex_start, ex_end in merged:
        if ex_start > cursor:
            result.append((cursor, ex_start))
        cursor = max(cursor, ex_end)
    if cursor < end:
        result.append((cursor, end))
    return tuple(result)


_HEX_DIGITS = frozenset('0123456789abcdefABCDEF')


def _parse_hex_addr(token):
    """Parse an unsigned `0x...` hex address; rejects signs, underscores, and non-hex tokens."""
    if not (token.startswith('0x') or token.startswith('0X')) or len(token) <= 2:
        raise ValueError(token)
    digits = token[2:]
    if not all(ch in _HEX_DIGITS for ch in digits):
        raise ValueError(token)
    return int(digits, 16)


def parse_map_file(path):
    """Read a bc81asmc/blink .map file and return (org, end, {label: address})."""
    org = end = None
    entries = []
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            text = handle.read()
    except UnicodeDecodeError as error:
        raise ValueError('unreadable UTF-8 in {}: {}'.format(path, error)) from None
    for line_no, raw in enumerate(text.splitlines(), 1):
        row = raw.strip()
        if not row:
            continue
        if row.startswith(';'):
            parts = row[1:].split()
            if len(parts) == 4 and parts[0] == 'org' and parts[2] == 'end':
                if org is not None:
                    raise ValueError('duplicate org/end header at line {} of {}'.format(line_no, path))
                try:
                    org = _parse_hex_addr(parts[1])
                    end = _parse_hex_addr(parts[3])
                except ValueError:
                    raise ValueError('bad org/end header at line {} of {}: {!r}'.format(
                        line_no, path, raw)) from None
            continue
        parts = row.split()
        if len(parts) != 3 or parts[1] not in ('label', 'def'):
            raise ValueError('bad map line {} in {}: {!r}'.format(line_no, path, raw))
        try:
            addr = _parse_hex_addr(parts[0])
        except ValueError:
            raise ValueError('bad address at line {} of {}: {!r}'.format(line_no, path, raw)) from None
        entries.append((line_no, raw, parts[1], addr, parts[2]))
    if org is None or end is None:
        raise ValueError('org/end header missing in {}'.format(path))
    if not (0 <= org < end <= 0x10000):
        raise ValueError('invalid org/end range 0x{:04x}..0x{:04x} in {}'.format(org, end, path))
    labels = {}
    for line_no, raw, kind, addr, name in entries:
        # blink emits `label __end` at the exclusive image end (which may be 0x10000 for a full-64 KB ROM).
        if kind == 'label' and name == '__end':
            if addr != end:
                raise ValueError('__end label 0x{:04x} does not match header end 0x{:04x} at line {} of {}'.format(
                    addr, end, line_no, path))
        elif not (0 <= addr <= 0xffff):
            raise ValueError('address out of range at line {} of {}: {!r}'.format(line_no, path, raw))
        if kind == 'label':
            if name in labels:
                raise ValueError('duplicate label {!r} at line {} of {}'.format(name, line_no, path))
            labels[name] = addr
    return org, end, labels


def rom_ranges_from_map(path):
    """Derive protected half-open [start, end) ROM ranges from a bcOS (or custom ROM) .map file.

    Protects [0x0000, code_end) where code_end is the first `var_*` label inside the image (or `user_mem`,
    else `end`), excluding bcOS jump-table slots 0x14 (fatal hook) and 0x37 (bdio_call) when present.
    Rejects maps with nonzero `org` because bc64 always loads ROM images at 0x0000.
    """
    org, end, symbols = parse_map_file(path)
    if org != 0:
        raise ValueError(
            'ROM map {} starts at 0x{:04x}, expected 0x0000 (bc64 loads ROM images at 0x0000)'.format(
                path, org))
    var_addrs = [addr for name, addr in symbols.items() if name.startswith('var_') and org <= addr < end]
    if var_addrs:
        code_end = min(var_addrs)
    elif 'user_mem' in symbols and org <= symbols['user_mem'] <= end:
        code_end = symbols['user_mem']
    else:
        code_end = end
    exclusions = []
    if 'os_metatab' in symbols:
        fatal_slot = symbols['os_metatab'] + 2 * BCOS_FATAL_SLOT_INDEX
        exclusions.append((fatal_slot, fatal_slot + 2))
    if 'os_bdiocall_slot' in symbols:
        bdio_slot = symbols['os_bdiocall_slot']
        exclusions.append((bdio_slot, bdio_slot + 2))
    elif 'os_metatab' in symbols:
        bdio_slot = symbols['os_metatab'] + 2 * BCOS_BDIO_SLOT_INDEX
        exclusions.append((bdio_slot, bdio_slot + 2))
    return subtract_ranges((org, code_end), exclusions)


def find_rom_map(rom_path):
    """Locate a .map file beside rom_path: `<rom_stem>.map`, then `bcos.map` in the same folder."""
    if not rom_path:
        return None
    stem_map = os.path.splitext(rom_path)[0] + '.map'
    if os.path.isfile(stem_map):
        return stem_map
    sibling_bcos_map = os.path.join(os.path.dirname(rom_path), 'bcos.map')
    if os.path.isfile(sibling_bcos_map):
        return sibling_bcos_map
    return None


def resolve_rom_ranges(rom_path=None):
    """Resolve protected ROM ranges from a map beside rom_path, or fall back to DEFAULT_ROM_RANGES."""
    map_path = find_rom_map(rom_path)
    if map_path is not None:
        return rom_ranges_from_map(map_path)
    return DEFAULT_ROM_RANGES


class MemoryAccessError(Exception):
    # One refusal for every caller of MemBus: the CPU, the DMA, host code and tests.
    # Not an IndexError/ValueError, so the CPU can recognise it without catching unrelated host errors.
    def __init__(self, kind, addr, value=None, value_fault=False, protected=False):
        self.kind = kind
        self.addr = addr
        self.value = value
        self.protected = protected
        if protected:
            text = "write of 0x{:02x} to protected ROM at 0x{:04x}".format(value, addr)
        elif value_fault:
            text = "write of {} at {} is not a byte".format(hex(value), hex(addr))
        else:
            text = "{} outside memory at {}".format(kind, hex(addr))
        super().__init__(text)


class MemBus:
    def __init__(self, env, size, rom_protect=None, rom_ranges=None):
        self.env = env
        self.size = size
        self.mem = bytearray(size)
        if rom_protect is not None and rom_protect not in ROM_PROTECT_MODES:
            raise ValueError("unknown rom protection mode {!r} (known: {})".format(
                rom_protect, ", ".join(ROM_PROTECT_MODES)))
        self.rom_protect = rom_protect
        self.rom_ranges = ()
        self._rom_protected = None
        self._rom_protect_bypass = 0
        self._rom_protect_active = False
        self._active_cpu = None
        if rom_protect is not None:
            ranges = DEFAULT_ROM_RANGES if rom_ranges is None else rom_ranges
            self._build_rom_mask(ranges)
            self._rom_protect_active = True
            self._active_cpu = contextvars.ContextVar('membus_active_cpu_{}'.format(id(self)), default=None)
            self.write_byte = self._write_byte_protected

    def _build_rom_mask(self, ranges):
        mask = bytearray(self.size)
        clamped = []
        for start, end in ranges:
            start = operator.index(start)
            end = operator.index(end)
            if start < 0 or end < start:
                raise ValueError("invalid ROM protection range ({!r}, {!r})".format(start, end))
            lo = min(start, self.size)
            hi = min(end, self.size)
            if hi > lo:
                mask[lo:hi] = b'\x01' * (hi - lo)
                clamped.append((lo, hi))
        self._rom_protected = mask
        self.rom_ranges = tuple(clamped)

    @contextlib.contextmanager
    def active_cpu(self, cpu):
        """Associate indirect bus writes (such as floppy DMA during OUT) with the executing CPU."""
        if self._active_cpu is None:
            yield
            return
        token = self._active_cpu.set(cpu)
        try:
            yield
        finally:
            self._active_cpu.reset(token)

    @contextlib.contextmanager
    def bypass_rom_protection(self):
        """Temporarily suspend ROM write checks (used for start-up ROM load and top KIL)."""
        if self.rom_protect is None:
            yield
            return
        self._rom_protect_bypass += 1
        self._rom_protect_active = False
        self.write_byte = MemBus.write_byte.__get__(self, MemBus)
        try:
            yield
        finally:
            self._rom_protect_bypass -= 1
            if self._rom_protect_bypass == 0:
                self._rom_protect_active = True
                self.write_byte = self._write_byte_protected

    def _handle_rom_write(self, addr, value, cpu):
        if self.rom_protect == 'stop':
            raise MemoryAccessError('write', addr, value, protected=True)
        if cpu is not None:
            mesg = "MEM at {:04x}: write of 0x{:02x} to protected ROM at 0x{:04x}".format(
                cpu.pc.get(), value, addr)
            print(mesg, file=sys.stderr)
            cpu.print_debug(mesg)
        else:
            mesg = "MEM: write of 0x{:02x} to protected ROM at 0x{:04x}".format(value, addr)
            print(mesg, file=sys.stderr)

    def write_byte_for_cpu(self, addr, byte, cpu):
        """Write a byte attributed to a specific CPU (handles shared-bus diagnostics cleanly)."""
        if self._rom_protect_active:
            self._write_byte_protected(addr, byte, cpu)
        else:
            self.write_byte(addr, byte)

    def _write_byte_protected(self, addr, byte, cpu=None):
        # Match unprotected write_byte error ordering: negative address first, then integer conversion,
        # then out-of-range positive address (before value fault when both are bad), then byte range.
        if addr < 0:
            raise MemoryAccessError('write', addr, byte)
        value = operator.index(byte)
        if addr >= self.size:
            raise MemoryAccessError('write', addr, byte)
        if value < 0 or value > 0xff:
            raise MemoryAccessError('write', addr, byte, value_fault=True)
        if self._rom_protected[addr]:
            owner = cpu if cpu is not None else (self._active_cpu.get() if self._active_cpu is not None else None)
            self._handle_rom_write(addr, value, owner)
        self.mem[addr] = value

    def write_byte(self, addr, byte):
        # Never wraps or masks: a bad address or value is refused. The address is reported when both are bad.
        if addr < 0:
            raise MemoryAccessError('write', addr, byte)
        try:
            self.mem[addr] = byte
        except IndexError:
            raise MemoryAccessError('write', addr, byte) from None
        except ValueError:
            if addr >= self.size:
                raise MemoryAccessError('write', addr, byte) from None
            raise MemoryAccessError('write', addr, byte, value_fault=True) from None
        #self.env.log("MEM WRITE AT 0x{0:04x} VAL 0x{1:02x}".format(addr, byte)) 
    def read_byte(self, addr):
        if addr < 0:
            raise MemoryAccessError('read', addr)
        try:
            val = self.mem[addr]
        except IndexError:
            raise MemoryAccessError('read', addr) from None
        #self.env.log("MEM READ AT 0x{0:04x} VAL 0x{1:02x}".format(addr, val))
        return val


SLOT_SIZE = 0x4000
SLOT_COUNT = 4
SLOT_SHIFT = 14
SLOT_MASK = SLOT_SIZE - 1
RESET_MAPPING = (0, 1, 2, 3)

# The unmirrored store of `bytearray`, whatever the type of the window is at the moment.
_store = bytearray.__setitem__


class _Window(bytearray):
    """The 64 KB the CPU sees on a `BankedMemBus`. `peers[slot]`: start addresses of the other slots with its bank."""
    __slots__ = ('peers',)


class _SharedWindow(_Window):
    """The type of the window while a bank is in two or more slots: a store goes into every copy (E3: same object)."""
    __slots__ = ()

    def __setitem__(self, addr, val):
        if type(addr) is slice:
            self._store_slice(addr, val)
            return
        _store(self, addr, val)         # refuses a bad address or value before any copy changes
        for start in self.peers[addr >> SLOT_SHIFT]:
            _store(self, start | addr & SLOT_MASK, val)

    def _store_slice(self, addrs, values):
        addrs = range(*addrs.indices(len(self)))
        values = bytes(iter(values))
        if len(values) != len(addrs):
            raise ValueError("{} bytes do not fit {} addresses".format(len(values), len(addrs)))
        for addr, val in zip(addrs, values):
            self[addr] = val


def _slot_range(slot):
    return slice(slot * SLOT_SIZE, (slot + 1) * SLOT_SIZE)


class BankedMemBus(MemBus):
    """`bank_count` banks of 16 KB behind the 64 KB address space: slot n is CPU addresses n * 0x4000 and up.

    `mem` is a window that always holds what the CPU sees, so loads and fetches are as direct as on `MemBus`; the
    banks are copied when the mapping changes. The window is the live content of a mapped bank and its entry in
    `_banks` may be out of date. Handlers bind the window, so it is never replaced, only filled again.
    """

    def __init__(self, env, bank_count, rom_protect=None, rom_ranges=None):
        if bank_count < 1:
            raise ValueError("a banked memory needs at least one bank, not {}".format(bank_count))
        super().__init__(env, SLOT_COUNT * SLOT_SIZE, rom_protect=rom_protect, rom_ranges=rom_ranges)
        self.bank_count = bank_count
        self.mem = _Window(self.size)
        self._banks = [bytearray(SLOT_SIZE) for _ in range(bank_count)]
        self._mapping = tuple(bank % bank_count for bank in RESET_MAPPING)
        self._bank_protected = None
        if self._rom_protected is not None:
            self._protect_banks()
        self._update_sharing()

    @property
    def mapping(self):
        """The banks in slots 0-3."""
        return self._mapping

    def map_slots(self, mapping):
        """Put the banks `mapping` (four fitted bank numbers) into slots 0-3, all at once."""
        new = tuple(operator.index(bank) for bank in mapping)
        if len(new) != SLOT_COUNT or not all(0 <= bank < self.bank_count for bank in new):
            raise ValueError("bad mapping {!r}: {} banks from 0 to {} expected".format(
                new, SLOT_COUNT, self.bank_count - 1))
        old = self._mapping
        changed = [slot for slot in range(SLOT_COUNT) if old[slot] != new[slot]]
        if not changed:
            return
        # Live content goes back first: of the banks that leave a slot and of the mapped ones that enter another.
        for bank in {old[slot] for slot in changed} | {new[slot] for slot in changed}.intersection(old):
            self._banks[bank][:] = self.mem[_slot_range(old.index(bank))]
        for slot in changed:
            _store(self.mem, _slot_range(slot), self._banks[new[slot]])
            if self._bank_protected is not None:
                self._rom_protected[_slot_range(slot)] = self._bank_protected[new[slot]]
        self._mapping = new
        self._update_sharing()

    def read_bank(self, bank):
        """The present content of a bank, mapped or not."""
        if not 0 <= bank < self.bank_count:
            raise ValueError("no bank {}".format(bank))
        if bank in self._mapping:
            return bytes(self.mem[_slot_range(self._mapping.index(bank))])
        return bytes(self._banks[bank])

    def _update_sharing(self):
        mapping = self._mapping
        self.mem.peers = tuple(
            tuple(other * SLOT_SIZE for other in range(SLOT_COUNT) if other != slot and mapping[other] == mapping[slot])
            for slot in range(SLOT_COUNT))
        self.mem.__class__ = _SharedWindow if any(self.mem.peers) else _Window

    def _protect_banks(self):
        """ROM protection belongs to the banks at the reset mapping. `_rom_protected` stays the mask by CPU address."""
        self._bank_protected = [bytearray(SLOT_SIZE) for _ in range(self.bank_count)]
        for slot, bank in enumerate(self._mapping):
            mask = self._bank_protected[bank]
            mask[:] = bytes(map(operator.or_, mask, self._rom_protected[_slot_range(slot)]))
        for slot, bank in enumerate(self._mapping):
            self._rom_protected[_slot_range(slot)] = self._bank_protected[bank]
