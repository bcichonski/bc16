"""BC128 chip ports, guest bank switching and mapped DMA (#305)."""
from pathlib import Path
import tempfile
import unittest

import bc818x_isa
from bc64 import bc64_env, bc64_io, bc64_machine, bc64_mem
from bc64.bc64_web import WebMachine
from bc64.tests import test_machine_profiles as profiles


def bc128(rom=()):
    return profiles.make_machine(rom, machine="bc128")


class ChipTests(unittest.TestCase):
    def test_profile_and_reset(self):
        machine = bc128()
        self.assertEqual(machine.cpu.cpu_name, bc818x_isa.CPU_BC8186)
        self.assertEqual(machine.mem.bank_count, 8)
        self.assertEqual(machine.io.read_byte(0x6), 0x01)
        self.assertEqual(machine.io.read_byte(0x4), 0x23)

    def test_flat_profiles_have_no_chip(self):
        for name in ("bc64", "bc64+"):
            machine = profiles.make_machine((), machine=name)
            self.assertIs(type(machine.mem), bc64_mem.MemBus)
            for port in (0x6, 0x4):
                with self.subTest(machine=name, port=port):
                    with self.assertRaises(KeyError):
                        machine.io.read_byte(port)
                    with self.assertRaises(KeyError):
                        machine.io.write_byte(port, 0x45)

    def test_ports_keep_nibbles_and_restore_read_values(self):
        machine = bc128()
        io = machine.io
        io.write_byte(0x6, 0x45)
        self.assertEqual(machine.mem.mapping, (4, 5, 2, 3))
        io.write_byte(0x4, 0x67)
        self.assertEqual(machine.mem.mapping, (4, 5, 6, 7))
        saved = io.read_byte(0x6), io.read_byte(0x4)
        self.assertEqual(saved, (0x45, 0x67))
        io.write_byte(0x6, 0xf2)
        io.write_byte(0x4, 0x1f)
        io.write_byte(0x6, 0xff)
        self.assertEqual(machine.mem.mapping, (4, 2, 1, 7))
        self.assertEqual((io.read_byte(0x6), io.read_byte(0x4)), (0x42, 0x17))
        io.write_byte(0x6, saved[0])
        io.write_byte(0x4, saved[1])
        self.assertEqual(machine.mem.mapping, (4, 5, 6, 7))

    def test_wrap_and_read_back_both_nibbles(self):
        machine = bc128()
        for n in range(8, 15):
            with self.subTest(n=n):
                machine.io.write_byte(0x4, n * 0x11)
                self.assertEqual(machine.mem.mapping, (0, 1, n - 8, n - 8))
                self.assertEqual(machine.io.read_byte(0x4), (n - 8) * 0x11)

    def test_wrap_uses_fitted_count_after_masking(self):
        bus = bc64_mem.BankedMemBus(bc64_env.Environment(False), 5)
        port = bc64_io.MemoryBusPort(bus, 0x6)
        port.write_byte(0x1e6)
        self.assertEqual(bus.mapping, (4, 1, 2, 3))
        self.assertEqual(port.read_byte(), 0x41)

    def test_top_kil_belongs_to_bank_three(self):
        machine = bc128()
        machine.io.write_byte(0x4, 0xf7)
        self.assertEqual(machine.mem.read_byte(0xffff), 0)
        self.assertEqual(machine.mem.read_bank(3)[-1], bc818x_isa.TOP_OF_MEMORY_KIL)
        machine.io.write_byte(0x4, 0x3f)
        self.assertEqual(machine.mem.read_byte(0xbfff), bc818x_isa.TOP_OF_MEMORY_KIL)

    def test_small_rom_output_and_dump_match_bc64_plus(self):
        run_cli = profiles.RunIdentityTests().run_cli
        flat = run_cli(profiles.PRINT_HI, "--machine", "bc64+")
        banked = run_cli(profiles.PRINT_HI, "--machine", "bc128")
        self.assertEqual((banked[0], banked[1], len(banked[2])), (0, b"Hi", 65536))
        self.assertEqual(banked, flat)


class GuestTests(unittest.TestCase):
    def test_out_pc_keeps_slot_zero_with_high_nibble_f(self):
        # OUT reads PC at the operand byte (0x1f5).
        machine = bc128(bytes(0x1f2) + bytes([0x15, 6, 0xd8, 0x5f, 0xf0]))
        machine.cpu.pc.set(0x1f2)
        self.assertTrue(machine.run(3))
        self.assertEqual(machine.mem.mapping, (0, 5, 2, 3))

    def test_guest_moves_bank_and_reads_its_contents(self):
        machine = bc128([
            0x15, 6,       # mov di, 6
            0xd5, 0xf5,    # out #di, 0xf5 (bank 5 at 0x4000)
            0x18, 0x40, 0x14, 0,  # csci = 0x4000
            0x11, 0xab, 0x48, 0x10,  # mov a, 0xab / mov #csci, a
            0x11, 0,       # clear a before reading back
            0xd5, 0xf1,    # restore slot 1
            0x15, 4, 0xd5, 0x5f,  # bank 5 at 0x8000
            0xc0, 0x34,    # in xi, #4
            0x18, 0x80, 0x31, 0x80,  # mov cs, 0x80 / mov a, #csci
            0xf0,
        ])
        self.assertTrue(machine.run(20))
        self.assertEqual(machine.cpu.xi.get(), 0x53)
        self.assertEqual(machine.cpu.a.get(), 0xab)
        self.assertEqual(machine.mem.read_byte(0x4000), 0)

    def test_switch_running_slot_fetches_next_opcode_from_new_bank(self):
        # mov di, 6 / out #di, 0x1f / kil. Bank 1 continues with mov a, 0x42 / kil.
        machine = bc128([0x15, 6, 0xd5, 0x1f, 0xf0])
        machine.mem.mem[0x4004:0x4007] = bytes([0x11, 0x42, 0xf0])
        self.assertTrue(machine.run(4))
        self.assertEqual(machine.cpu.a.get(), 0x42)

    def test_web_snapshot_decodes_next_instruction_in_mapped_bank(self):
        web = WebMachine(readstr_loop=0x100, promptbuf=0x200, machine="bc128")
        mem = web.computer.mem.mem
        mem[:5] = bytes([0x15, 6, 0xd5, 0x1f, 0xf0])
        mem[0x4004:0x4007] = bytes([0x12, 0x55, 0xf0])
        self.assertEqual(web.step(2)[0], "running")
        self.assertEqual(web.inspect_cpu()["instruction"], {
            "address": 4, "bytes": [0x12, 0x55], "text": "mov ei, 0x55", "decoded": True,
        })
        self.assertEqual(web.step(2)[0], "halted")
        self.assertEqual(web.inspect_cpu()["registers"]["ei"], 0x55)


class DmaTests(unittest.TestCase):
    def test_sector_crosses_from_shared_bank_to_another_mapped_bank(self):
        machine = bc64_machine.Bc64(bc64_env.Environment(False), False, machine="bc128")
        io, mem = machine.io, machine.mem
        data = bytes(range(128))
        with tempfile.TemporaryDirectory() as tmp:
            disk = Path(tmp) / "dma.bdd"
            disk.write_bytes(data + bytes(128))
            machine.floppydrive.insert("A", disk)
            try:
                # Configure 0x7fc0 and start a read before changing the mapping.
                for byte in (0xf1, 0x7f, 0xc0, 0xf2, 0):
                    io.write_byte(8, byte)
                io.write_byte(6, 0xf5)
                io.write_byte(4, 0x65)
                io.write_byte(8, 0)  # sector 0
                self.assertEqual(io.read_byte(8), 0x10)
                self.assertEqual(mem.read_bank(5)[-64:], data[:64])
                self.assertEqual(mem.mem[0xffc0:], data[:64])
                self.assertEqual(mem.read_bank(6)[:64], data[64:])
                self.assertEqual(mem.read_bank(1)[-64:], bytes(64))
                self.assertEqual(mem.read_bank(2)[:64], bytes(64))

                # Change both halves, the first through the other slot of bank 5.
                mem.write_byte(0xffc0, 0xaa)
                mem.write_byte(0x8000, 0xbb)
                for byte in (0xf3, 0, 1):
                    io.write_byte(8, byte)
                self.assertEqual(io.read_byte(8), 0x10)
            finally:
                machine.floppydrive.eject("A")
            self.assertEqual(disk.read_bytes()[128:], b"\xaa" + data[1:64] + b"\xbb" + data[65:])


if __name__ == "__main__":
    unittest.main()
