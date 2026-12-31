"""Exercise the bank library on a bc128 with no ROM or bdos."""
import unittest

from bc64.tests.test_memory_bus_chip import bc128
from tests.test_xsxi_abi import Run, assemble, closure, module_fragments


FRAME = 0x3000


class BankRun(Run):
    def __init__(self, image):
        start, data, self.labels = image
        machine = bc128()
        self.cpu, self.mem = machine.cpu, machine.mem
        # Run the same driver with either bcOS or bdos in slot zero.
        for first in (7, 0):
            self.mem.map_slots((first, 1, 2, 3))
            for offset, byte in enumerate(data):
                self.byte(start + offset, byte)


class BankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        names = ("bank_get", "bank_map", "bank_restore")
        driver = "".join(f"{n}: cal :F_{n}\n{n}_done: kil\n" for n in names)
        routines = closure(["F_" + n for n in names], module_fragments("banka"))
        source = "#include bdioh.h\n.org 0x2000\n"
        cls.image = assemble(source + driver + routines, ("bdioh.h",))

    def setUp(self):
        self.vm = BankRun(self.image)

    def call(self, name, argument=None):
        vm = self.vm
        vm.pair("xsxi", FRAME)
        vm.pair("sssi", 0xf9ff)
        if argument is not None:
            vm.word(FRAME, argument)
        before = vm.mem.mapping
        vm.cpu.fetch_at(vm.labels[name])
        for _ in range(60):
            vm.cpu.run_next_opcode()
            self.assertEqual(vm.mem.mapping[::3], before[::3])
            if vm.cpu.pc.get() == vm.labels[name + "_done"]:
                break
        else:
            self.fail(name + " did not return")
        self.assertEqual(vm.pair("sssi"), 0xf9ff)
        self.assertEqual(vm.pair("xsxi"), FRAME)
        return vm.pair("csci")

    def test_map_changes_only_the_requested_slot(self):
        for slot in (1, 2):
            for bank in (4, 5, 6, slot):
                with self.subTest(slot=slot, bank=bank):
                    # Start with the other slot mapped to a data bank.
                    before = [7, 5, 6, 3]
                    before[slot] = 4 if bank == slot else slot
                    self.vm.mem.map_slots(tuple(before))
                    self.call("bank_map", slot << 8 | bank)
                    expected = before.copy()
                    expected[slot] = bank
                    self.assertEqual(self.vm.mem.mapping, tuple(expected))

    def test_restore_only_inner_slots_from_saved_word(self):
        default = self.call("bank_get")
        self.assertEqual(default, 0x0123)
        self.vm.mem.map_slots((7, 6, 4, 5))
        saved = self.call("bank_get")
        self.assertEqual(saved, 0x7645)
        self.assertEqual(self.vm.mem.mapping, (7, 6, 4, 5))
        self.call("bank_restore", default)
        self.assertEqual(self.vm.mem.mapping, (7, 1, 2, 5))
        self.vm.mem.map_slots((0, 1, 2, 3))
        self.call("bank_restore", saved)
        self.assertEqual(self.vm.mem.mapping, (0, 6, 4, 3))
