"""The banked memory bus (#305 T1): 16 KB banks in four slots, a bank in several slots, ROM protection by bank,
and the bc8186 on that bus."""
import contextlib
import io
import random
import unittest

import bc818x_isa
from bc64 import bc64_env
from bc64 import bc64_mem
from bc64 import bc818x_cpu

BANKS = 8
SLOT = 0x4000
STARTS = (0x0000, 0x4000, 0x8000, 0xc000)
RESET = (0, 1, 2, 3)
KIL = 0xf0
CODE = 0x0100


def make_bus(bank_count=BANKS, **options):
    return bc64_mem.BankedMemBus(bc64_env.Environment(False), bank_count, **options)


def put(bus, addr, data):
    for i, byte in enumerate(data):
        bus.write_byte(addr + i, byte)


def make_cpu(bus, code, at=CODE, **pairs):
    """A bc8186 with `code` and a KIL at `at` and the given register pairs."""
    with bus.bypass_rom_protection():
        put(bus, at, list(code) + [KIL])
    cpu = bc818x_cpu.Bc818x(bus, None, False, cpu=bc818x_isa.CPU_BC8186)
    for name, value in pairs.items():
        high, low = bc818x_isa.pairs_of(bc818x_isa.CPU_BC8186)[name]
        cpu.regs[high].set(value >> 8)
        cpu.regs[low].set(value & 0xff)
    cpu.pc.set(at)
    cpu.inc_pc(0)
    return cpu


def run(cpu, limit=100):
    """Run to the KIL; returns the stderr text."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        for _ in range(limit):
            if cpu.kill:
                return err.getvalue()
            cpu.run_next_opcode()
    raise AssertionError('the program did not stop')


class MappingTests(unittest.TestCase):
    def tag_banks(self, bus):
        """Write 0xa0 + n at both ends of every bank n, through slot 1."""
        for bank in range(bus.bank_count):
            bus.map_slots((0, bank, 2, 3))
            bus.write_byte(0x4000, 0xa0 + bank)
            bus.write_byte(0x7fff, 0xa0 + bank)
        bus.map_slots(RESET)

    def test_reset_mapping_and_zeroed_banks(self):
        bus = make_bus()
        self.assertEqual((bus.mapping, bus.size, bus.bank_count), (RESET, 0x10000, BANKS))
        for bank in range(BANKS):
            self.assertEqual(bus.read_bank(bank), bytes(SLOT))
        for slot, start in enumerate(STARTS):
            bus.write_byte(start, 0x10 + slot)
            self.assertEqual(bus.read_bank(slot)[0], 0x10 + slot)

    def test_every_bank_in_every_slot(self):
        bus = make_bus()
        self.tag_banks(bus)
        for slot, start in enumerate(STARTS):
            for bank in range(BANKS):
                with self.subTest(slot=slot, bank=bank):
                    mapping = list(RESET)
                    mapping[slot] = bank
                    bus.map_slots(mapping)
                    self.assertEqual(bus.mapping, tuple(mapping))
                    self.assertEqual(bus.read_byte(start), 0xa0 + bank)
                    self.assertEqual(bus.read_byte(start + SLOT - 1), 0xa0 + bank)

    def test_content_survives_unmapping(self):
        bus = make_bus()
        bus.write_byte(0x4123, 0x11)
        bus.map_slots((0, 5, 2, 3))
        self.assertEqual(bus.read_byte(0x4123), 0)
        bus.write_byte(0x4123, 0x55)
        self.assertEqual((bus.read_bank(1)[0x123], bus.read_bank(5)[0x123]), (0x11, 0x55))
        bus.map_slots(RESET)
        self.assertEqual(bus.read_byte(0x4123), 0x11)
        bus.map_slots((0, 1, 2, 5))
        self.assertEqual(bus.read_byte(0xc123), 0x55)

    def test_swap_in_one_change(self):
        bus = make_bus()
        bus.write_byte(0x0010, 0x01)
        bus.write_byte(0x4010, 0x02)
        bus.map_slots((1, 0, 2, 3))
        self.assertEqual((bus.read_byte(0x0010), bus.read_byte(0x4010)), (0x02, 0x01))
        self.assertEqual((bus.read_bank(0)[0x10], bus.read_bank(1)[0x10]), (0x01, 0x02))

    def test_bank_moves_to_another_slot(self):
        bus = make_bus()
        bus.map_slots((0, 6, 2, 3))
        bus.write_byte(0x4020, 0x66)
        bus.map_slots((0, 1, 6, 3))
        self.assertEqual((bus.read_byte(0x4020), bus.read_byte(0x8020)), (0, 0x66))
        bus.write_byte(0x8020, 0x67)
        bus.map_slots((0, 1, 2, 3))
        bus.map_slots((6, 1, 2, 3))
        self.assertEqual(bus.read_byte(0x0020), 0x67)

    def test_window_is_never_replaced(self):
        bus = make_bus()
        window = bus.mem
        for mapping in ((0, 0, 2, 3), (4, 5, 6, 7), (7, 7, 7, 7), RESET):
            bus.map_slots(mapping)
            self.assertIs(bus.mem, window)
            self.assertEqual(len(window), 0x10000)

    def test_bad_mapping_is_refused_and_changes_nothing(self):
        bus = make_bus()
        bus.write_byte(0x4000, 0x42)
        for mapping in ((0, 1, 2), (0, 1, 2, 3, 4), (0, BANKS, 2, 3), (0, -1, 2, 3)):
            with self.subTest(mapping=mapping):
                with self.assertRaises(ValueError):
                    bus.map_slots(mapping)
                self.assertEqual((bus.mapping, bus.read_byte(0x4000)), (RESET, 0x42))
        for bank in (-1, BANKS):
            with self.assertRaises(ValueError):
                bus.read_bank(bank)

    def test_other_bank_counts(self):
        with self.assertRaises(ValueError):
            make_bus(0)
        self.assertEqual(make_bus(5).mapping, RESET)
        bus = make_bus(2)               # too few for the reset mapping: it wraps, so banks are shared from the start
        self.assertEqual(bus.mapping, (0, 1, 0, 1))
        bus.write_byte(0x8001, 0x77)
        self.assertEqual(bus.read_byte(0x0001), 0x77)

    def test_random_changes_and_stores_agree_with_translation_on_every_access(self):
        rnd = random.Random(305)
        bus = make_bus()
        banks = [bytearray(SLOT) for _ in range(BANKS)]
        offsets = (0, 1, 0x1234, SLOT - 1)
        for step in range(3000):
            if rnd.random() < 0.3:
                bus.map_slots([rnd.randrange(BANKS) if rnd.random() < 0.5 else bank for bank in bus.mapping])
            slot, offset, value = rnd.randrange(4), rnd.choice(offsets), rnd.randrange(0x100)
            bus.write_byte(STARTS[slot] + offset, value)
            banks[bus.mapping[slot]][offset] = value
            for slot, start in enumerate(STARTS):
                for offset in offsets:
                    self.assertEqual(bus.read_byte(start + offset), banks[bus.mapping[slot]][offset], step)
        self.assertEqual([bus.read_bank(bank) for bank in range(BANKS)], [bytes(bank) for bank in banks])


class SharedBankTests(unittest.TestCase):
    MAPPINGS = ((5, 1, 5, 3), (5, 5, 5, 3), (5, 5, 5, 5), (5, 6, 6, 5))

    def test_store_through_each_slot_is_seen_in_the_others(self):
        for mapping in self.MAPPINGS:
            bus = make_bus()
            bus.map_slots(mapping)
            for slot, start in enumerate(STARTS):
                for offset in (0, SLOT - 1):
                    with self.subTest(mapping=mapping, slot=slot, offset=offset):
                        value = 0x11 + slot
                        before = [bus.read_byte(other + offset) for other in STARTS]
                        bus.write_byte(start + offset, value)
                        self.assertEqual(
                            [bus.read_byte(other + offset) for other in STARTS],
                            [value if mapping[i] == mapping[slot] else before[i] for i in range(4)])

    def test_sharing_starts_with_live_content(self):
        bus = make_bus()
        bus.write_byte(0x4030, 0x31)    # bank 1 stays in slot 1, only its window copy is up to date
        bus.map_slots((0, 1, 1, 3))
        self.assertEqual((bus.read_byte(0x4030), bus.read_byte(0x8030)), (0x31, 0x31))

    def test_sharing_ends_without_loss(self):
        for left in ((0, 1, 2, 3), (0, 2, 1, 3), (0, 2, 4, 3)):
            with self.subTest(left=left):
                bus = make_bus()
                bus.map_slots((0, 1, 1, 3))
                bus.write_byte(0x4040, 0x41)
                bus.write_byte(0x8041, 0x42)
                bus.map_slots(left)
                self.assertEqual(bus.read_bank(1)[0x40:0x42], b'\x41\x42')
                self.assertEqual(bus.read_bank(2), bytes(SLOT))
                bus.write_byte(0x4040, 0x99)        # no longer mirrored
                self.assertEqual(bus.read_byte(0x8040), 0x41 if left[2] == 1 else 0)

    def test_host_store_into_the_window_is_mirrored(self):
        bus = make_bus()
        bus.map_slots((0, 1, 2, 0))
        bus.mem[0xc000:0xc003] = b'\x01\x02\x03'
        bus.mem[-1] = 0x7e
        self.assertEqual(bytes(bus.mem[0:3]), b'\x01\x02\x03')
        self.assertEqual(bus.read_byte(0x3fff), 0x7e)
        with self.assertRaises(ValueError):
            bus.mem[0:2] = b'\x09'
        self.assertEqual((len(bus.mem), bus.read_byte(0)), (0x10000, 0x01))


class RefusalTests(unittest.TestCase):
    def test_same_refusals_as_membus_also_with_a_shared_bank(self):
        flat = bc64_mem.MemBus(bc64_env.Environment(False), 0x10000)
        for mapping in (RESET, (0, 1, 1, 3)):
            bus = make_bus()
            bus.map_slots(mapping)
            bus.write_byte(0x4020, 0x33)
            before = bytes(bus.mem)
            for addr, value in ((-1, 1), (0x10000, 1), (0x4020, 0x100), (0x4020, -1), (0x10003, 0x100)):
                with self.subTest(mapping=mapping, addr=addr, value=value):
                    texts = []
                    for memory in (flat, bus):
                        with self.assertRaises(bc64_mem.MemoryAccessError) as ctx:
                            memory.write_byte(addr, value)
                        texts.append(str(ctx.exception))
                    self.assertEqual(texts[0], texts[1])
                    self.assertEqual(bytes(bus.mem), before)
            for addr in (-1, 0x10000):
                with self.assertRaises(bc64_mem.MemoryAccessError):
                    bus.read_byte(addr)


class CpuTests(unittest.TestCase):
    SHARED = (0, 5, 5, 3)

    def shared_bus(self):
        bus = make_bus()
        bus.map_slots(self.SHARED)
        return bus

    def assert_both(self, bus, offset, data):
        for start in (0x4000, 0x8000):
            self.assertEqual(bytes(bus.read_byte(start + offset + i) for i in range(len(data))), bytes(data))
        self.assertEqual(bus.read_bank(5)[offset:offset + len(data)], bytes(data))

    def test_stores_into_a_shared_bank(self):
        cases = (
            # name, code, pairs, offset in the bank, bytes there afterwards
            ('mov', [0x11, 0x42, 0x48, 0x10], dict(csci=0x4010), 0x10, [0x42]),
            ('psh', [0x11, 0x42, 0x81], dict(sssi=0x8021), 0x20, [0x10, 0x42]),
            ('cal', [0xa8, 0x02, 0x00], dict(sssi=0x4032), 0x30, [0xc0, 0x01, 0x03]),
            ('frame byte', [0x11, 0x42, 0xe3, 0x18, 0x02], dict(xsxi=0x8040), 0x42, [0x42]),
            ('frame word', [0xe3, 0x8c, 0x02], dict(xsxi=0x4040, csci=0xbeef), 0x42, [0xbe, 0xef]),
            ('cpl', [0xe8, 0x60], dict(csci=0x0300, dsdi=0x8050, esei=3), 0x50, [1, 2, 3]),
            ('fil', [0x11, 0x42, 0xea, 0x60], dict(dsdi=0x4060, esei=3), 0x60, [0x42] * 3),
        )
        for name, code, pairs, offset, expected in cases:
            with self.subTest(name):
                bus = self.shared_bus()
                put(bus, 0x0200, [KIL])
                put(bus, 0x0300, [1, 2, 3])
                cpu = make_cpu(bus, code, **pairs)
                self.assertEqual(run(cpu), '')
                self.assert_both(bus, offset, expected)

    def test_a_byte_just_stored_is_fetched_from_the_other_slot(self):
        bus = self.shared_bus()
        put(bus, 0x8100, [0x11, 0x01, KIL])         # mov a, 0x01
        cpu = make_cpu(bus, [0x11, 0x42, 0x48, 0x10,    # mov #csci, a: the operand of the mov at 0x8100
                             0xa8, 0x81, 0x00], csci=0x4101, sssi=0xfffe)
        self.assertEqual(run(cpu), '')
        self.assertEqual((cpu.a.get(), cpu.pc.get()), (0x42, 0x8102))

    def test_a_stack_that_crosses_a_slot_border(self):
        bus = make_bus()
        bus.map_slots((0, 4, 6, 3))
        cpu = make_cpu(bus, [0x11, 0x42, 0x81, 0x11, 0x00, 0x91], sssi=0x8000)      # psh a, mov a 0, pop a
        self.assertEqual(run(cpu), '')
        self.assertEqual(cpu.a.get(), 0x42)
        self.assertEqual((bus.read_bank(4)[-1], bus.read_bank(6)[0]), (0x10, 0x42))

    def test_a_mapping_change_is_seen_by_a_cpu_made_before(self):
        bus = make_bus()
        bus.map_slots((0, 7, 2, 3))
        bus.write_byte(0x4000, 0x77)
        bus.map_slots(RESET)
        cpu = make_cpu(bus, [0x31, 0x80], csci=0x4000)      # mov a, #csci
        bus.map_slots((0, 7, 2, 3))
        run(cpu)
        self.assertEqual(cpu.a.get(), 0x77)

    def test_the_cpu_uses_the_window_directly(self):
        def refuse(*args):
            raise AssertionError('called')
        for mapping in (RESET, self.SHARED):
            with self.subTest(mapping=mapping):
                bus = make_bus()
                bus.map_slots(mapping)
                cpu = make_cpu(bus, [0x11, 0x42, 0x48, 0x10, 0x81, 0x91, 0x31, 0x80], csci=0x4010, sssi=0xfffe)
                self.assertIs(cpu.mem, bus.mem)
                self.assertIs(cpu.code, bus.mem)
                self.assertFalse(cpu.fetch_can_fault)
                bus.read_byte = bus.write_byte = refuse
                self.assertEqual(run(cpu), '')
                self.assertEqual(cpu.a.get(), 0x42)

    def test_with_rom_protection_only_stores_use_an_adapter(self):
        bus = make_bus(rom_protect='warn')
        cpu = make_cpu(bus, [])
        self.assertIs(cpu.code, bus.mem)
        self.assertIsInstance(cpu.mem, bc818x_cpu.BusWriteData)


class RomProtectionTests(unittest.TestCase):
    RANGES = ((0x0100, 0x0200),)
    # mapping, address, protected?
    CASES = (
        (RESET, 0x0100, True),
        (RESET, 0x0200, False),
        (RESET, 0x8100, False),
        ((7, 1, 2, 3), 0x0100, False),
        ((7, 1, 0, 3), 0x8100, True),
        ((7, 1, 0, 3), 0x8200, False),
        ((0, 1, 0, 3), 0x0100, True),
        ((0, 1, 0, 3), 0x8100, True),
    )

    def make(self, mode, mapping):
        bus = make_bus(rom_protect=mode, rom_ranges=self.RANGES)
        bus.map_slots(mapping)
        return bus

    def test_direct_write_follows_the_bank(self):
        for mode in bc64_mem.ROM_PROTECT_MODES:
            for mapping, addr, protected in self.CASES:
                with self.subTest(mode=mode, mapping=mapping, addr=hex(addr)):
                    bus = self.make(mode, mapping)
                    before = bytes(bus.mem)
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        if mode == 'stop' and protected:
                            with self.assertRaises(bc64_mem.MemoryAccessError) as ctx:
                                bus.write_byte(addr, 0x42)
                            self.assertTrue(ctx.exception.protected)
                            self.assertEqual(ctx.exception.addr, addr)
                            self.assertEqual(bytes(bus.mem), before)
                            continue
                        bus.write_byte(addr, 0x42)
                    self.assertEqual('protected ROM at 0x{:04x}'.format(addr) in err.getvalue(), protected)
                    for slot, start in enumerate(STARTS):
                        if mapping[slot] == mapping[addr // SLOT]:
                            self.assertEqual(bus.read_byte(start + addr % SLOT), 0x42)

    def test_cpu_store_follows_the_bank(self):
        for mode in bc64_mem.ROM_PROTECT_MODES:
            for mapping, addr, protected in self.CASES:
                with self.subTest(mode=mode, mapping=mapping, addr=hex(addr)):
                    bus = self.make(mode, mapping)
                    cpu = make_cpu(bus, [0x11, 0x42, 0x48, 0x10], at=0x5000, csci=addr)
                    text = run(cpu)
                    self.assertEqual('protected ROM at 0x{:04x}'.format(addr) in text, protected)
                    stored = not (mode == 'stop' and protected)
                    self.assertEqual(bus.read_byte(addr), 0x42 if stored else 0)

    def test_protection_returns_with_the_bank_and_can_be_bypassed(self):
        bus = self.make('stop', (7, 1, 2, 3))
        bus.write_byte(0x0100, 0x01)
        bus.map_slots(RESET)
        with self.assertRaises(bc64_mem.MemoryAccessError):
            bus.write_byte(0x0100, 0x02)
        bus.map_slots((0, 0, 2, 3))
        with bus.bypass_rom_protection():
            bus.write_byte(0x0100, 0x03)
        self.assertEqual((bus.read_byte(0x4100), bus.read_bank(7)[0x100]), (0x03, 0x01))
        with self.assertRaises(bc64_mem.MemoryAccessError):
            bus.write_byte(0x4100, 0x04)


if __name__ == '__main__':
    unittest.main()
