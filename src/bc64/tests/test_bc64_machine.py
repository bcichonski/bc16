import importlib.util
import os
import tempfile
import unittest
from bc64 import bc64_env
from bc64 import bc64_mem
from bc64 import bc64_machine

SRC_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_bc64_script():
    # "bc64" resolves to the package, so the top-level bc64.py is loaded by path.
    spec = importlib.util.spec_from_file_location("bc64_script_machine_test", os.path.join(SRC_DIR, "bc64.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MachineModuleTests(unittest.TestCase):

    def test_machine_names_are_importable_from_the_module(self):
        self.assertTrue(callable(bc64_machine.Bc64))
        self.assertTrue(callable(bc64_machine.import_rom))
        self.assertEqual(bc64_machine.MEMORY_SIZE, 0x10000)
        self.assertEqual(bc64_machine.TOP_ADDRESS, 0xffff)
        self.assertEqual(bc64_machine.STACK_TOP, 0xfffe)

    def test_script_by_path_exposes_the_same_objects(self):
        script = load_bc64_script()
        self.assertIs(script.Bc64, bc64_machine.Bc64)
        self.assertIs(script.import_rom, bc64_machine.import_rom)
        self.assertIs(script.MEMORY_SIZE, bc64_machine.MEMORY_SIZE)
        self.assertIs(script.TOP_ADDRESS, bc64_machine.TOP_ADDRESS)
        self.assertIs(script.STACK_TOP, bc64_machine.STACK_TOP)

    def test_machine_module_has_no_front_end(self):
        self.assertFalse(hasattr(bc64_machine, "main"))
        self.assertFalse(hasattr(bc64_machine, "build_parser"))

    def test_import_rom_loads_file_at_address_zero(self):
        payload = bytes([0x12, 0x34, 0xff, 0x00, 0xa5])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rom.bin")
            with open(path, "wb") as f:
                f.write(payload)
            mem = bc64_mem.MemBus(bc64_env.Environment(False), bc64_machine.MEMORY_SIZE)
            bc64_machine.import_rom(path, bc64_env.Environment(False), mem)
        for address, value in enumerate(payload):
            self.assertEqual(mem.read_byte(address), value)
        self.assertEqual(mem.read_byte(len(payload)), 0)
