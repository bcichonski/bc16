import contextlib
import io
import os
import shutil
import tempfile
import unittest
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_mem

FDD = bc64_io.FloppyDriveV1
TR = bc64_io.TapeRecorder


class ScriptedEnvironment(bc64_env.Environment):
    """Real file helpers, silent, with prompts answered from a queue (never reads stdin)."""

    def __init__(self, answers=()):
        super().__init__(False)
        self.answers = list(answers)
        self.prompts = []

    def get_string(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0)


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bc64dev")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def path(self, name):
        return os.path.join(self.tmp, name)


class FloppyDriveTests(TempDirTestCase):
    SECTOR_BYTES = FDD.SECTOR_SIZE
    DISK_SIZE = FDD.TRACKS * FDD.SECTORS * FDD.SECTOR_SIZE

    def create_fdd(self, answers=("diska",)):
        env = ScriptedEnvironment([self.path(a) for a in answers])
        mem = bc64_mem.MemBus(env, 0x1000)
        fdd = FDD(env, mem)
        self.addCleanup(self.close_handles, fdd)
        return fdd, env, mem

    @staticmethod
    def close_handles(fdd):
        for handle in (fdd.fileA_handle, fdd.fileB_handle):
            if handle is not None and not handle.closed:
                handle.close()

    @staticmethod
    def send(fdd, *data):
        for b in data:
            fdd.write_byte(b)

    def configure_dma(self, fdd, addr):
        self.send(fdd, FDD.CMD_CFG, addr >> 8, addr & 0xff)

    def read_sector(self, fdd, track, sector):
        self.send(fdd, FDD.CMD_READSECT, track, sector)

    def write_sector(self, fdd, track, sector):
        self.send(fdd, FDD.CMD_WRITESECT, track, sector)

    def sector_offset(self, track, sector):
        return (track * FDD.SECTORS + sector) * FDD.SECTOR_SIZE

    def fill(self, mem, addr, pattern):
        for i in range(FDD.SECTOR_SIZE):
            mem.write_byte(addr + i, (pattern + i) & 0xff)

    def test_geometry_constants(self):
        self.assertEqual(self.DISK_SIZE, 262144)

    def test_initial_state_is_ready(self):
        fdd, env, mem = self.create_fdd()
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(fdd.io_port, 0x08)
        self.assertEqual(fdd.active_drive, 'A')

    def test_ping_reports_fdd_v1(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_PING)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY | FDD.STATE_FDDV1)

    def test_dma_address_configuration(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_CFG)
        self.assertEqual(fdd.read_byte(), FDD.STATE_CFG1)
        self.send(fdd, 0x12)
        self.assertEqual(fdd.read_byte(), FDD.STATE_CFG2)
        self.send(fdd, 0x34)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(fdd.dmaaddr, 0x1234)

    def test_dma_address_with_high_byte_equal_to_ping_command_is_taken_as_data(self):
        # #61: parameter states take precedence over commands, so a DMA high byte of 0xf0 is data.
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_CFG, FDD.CMD_PING)
        self.assertEqual(fdd.read_byte(), FDD.STATE_CFG2)
        self.send(fdd, 0x12)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(fdd.dmaaddr, 0xf012)

    def test_dma_address_bytes_equal_to_cfg_and_ping_commands_are_data(self):
        for addr in (0xf000, 0xf0ff, 0xf100, 0xf1ff, 0x12f0, 0x12f1, 0xf0f1, 0xf1f0):
            with self.subTest(addr=hex(addr)):
                fdd, env, mem = self.create_fdd()
                self.configure_dma(fdd, addr)
                self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
                self.assertEqual(fdd.dmaaddr, addr)

    def test_read_into_buffer_with_high_byte_f0_lands_there(self):
        name = self.path("diska.bdd")
        image = bytearray(self.DISK_SIZE)
        offset = self.sector_offset(0, 0)
        image[offset:offset + FDD.SECTOR_SIZE] = bytes((i + 1) & 0xff for i in range(FDD.SECTOR_SIZE))
        with open(name, "wb") as f:
            f.write(image)
        fdd, env, _ = self.create_fdd()
        mem = bc64_mem.MemBus(env, 0x10000)
        fdd.mem = mem
        self.configure_dma(fdd, 0xf000)
        self.read_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(bytes(mem.mem[0xf000:0xf000 + FDD.SECTOR_SIZE]),
                         bytes((i + 1) & 0xff for i in range(FDD.SECTOR_SIZE)))

    def test_write_from_buffer_with_high_byte_f0_reads_from_there(self):
        fdd, env, _ = self.create_fdd()
        mem = bc64_mem.MemBus(env, 0x10000)
        fdd.mem = mem
        self.fill(mem, 0xf0f0, 0x33)
        expected = bytes(mem.mem[0xf0f0:0xf0f0 + FDD.SECTOR_SIZE])
        self.configure_dma(fdd, 0xf0f0)
        self.write_sector(fdd, 1, 2)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        fdd.fileA_handle.flush()
        with open(self.path("diska.bdd"), "rb") as f:
            image = f.read()
        offset = self.sector_offset(1, 2)
        self.assertEqual(image[offset:offset + FDD.SECTOR_SIZE], expected)

    def test_command_valued_track_or_sector_is_data_and_out_of_range(self):
        for value in (FDD.CMD_PING, FDD.CMD_CFG, FDD.CMD_READSECT, FDD.CMD_WRITESECT, FDD.CMD_EJECT,
                      FDD.CMD_SETDRVA, FDD.CMD_SETDRVB):
            for command in (FDD.CMD_READSECT, FDD.CMD_WRITESECT):
                for as_track in (True, False):
                    with self.subTest(value=hex(value), command=hex(command), as_track=as_track):
                        fdd, env, mem = self.create_fdd()
                        self.configure_dma(fdd, 0x100)
                        track, sector = (value, 0) if as_track else (0, value)
                        self.send(fdd, command, track, sector)
                        expected = FDD.STATE_WRITE_FAILURE if command == FDD.CMD_WRITESECT else FDD.STATE_READ_FAILURE
                        self.assertEqual(fdd.read_byte(), expected)
                        self.assertEqual(fdd.active_drive, 'A')

    def test_ping_after_completed_sequence_reports_fdd_v1(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0xf0f0)
        self.send(fdd, FDD.CMD_PING)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY | FDD.STATE_FDDV1)
        self.assertEqual(fdd.dmaaddr, 0xf0f0)

    def test_drive_select(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_SETDRVB)
        self.assertEqual(fdd.active_drive, 'B')
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.send(fdd, FDD.CMD_SETDRVA)
        self.assertEqual(fdd.active_drive, 'A')
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)

    def test_command_sequence_states(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.send(fdd, FDD.CMD_READSECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_RD1)
        self.send(fdd, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_RD2)
        self.send(fdd, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.send(fdd, FDD.CMD_WRITESECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WR1)
        self.send(fdd, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WR2)
        self.send(fdd, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)

    def test_disk_is_created_on_first_access_and_named_with_bdd_extension(self):
        fdd, env, mem = self.create_fdd()
        name = self.path("diska.bdd")
        self.assertFalse(os.path.exists(name))
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, 0)
        self.assertTrue(os.path.exists(name))
        self.assertEqual(os.path.getsize(name), self.DISK_SIZE)
        with open(name, "rb") as f:
            self.assertEqual(f.read(), bytes(self.DISK_SIZE))
        self.assertEqual(env.prompts, ["Disk A name:"])
        self.assertEqual(fdd.fileA_name, name)

    def test_name_with_bdd_extension_is_kept(self):
        fdd, env, mem = self.create_fdd(("disk.bdd",))
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, 0)
        self.assertTrue(os.path.exists(self.path("disk.bdd")))
        self.assertFalse(os.path.exists(self.path("disk.bdd.bdd")))

    def test_existing_disk_is_not_recreated_and_prompt_asked_once(self):
        name = self.path("diska.bdd")
        with open(name, "wb") as f:
            f.write(bytes([0x55]) * self.DISK_SIZE)
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 1, 1)
        self.read_sector(fdd, 2, 2)
        self.assertEqual(env.prompts, ["Disk A name:"])
        self.assertEqual(mem.read_byte(0x100), 0x55)
        self.assertEqual(mem.read_byte(0x100 + FDD.SECTOR_SIZE - 1), 0x55)
        with open(name, "rb") as f:
            self.assertEqual(f.read(), bytes([0x55]) * self.DISK_SIZE)

    def test_read_loads_exactly_one_sector_at_dma_address(self):
        name = self.path("diska.bdd")
        image = bytearray(self.DISK_SIZE)
        offset = self.sector_offset(3, 5)
        image[offset:offset + FDD.SECTOR_SIZE] = bytes((i + 1) & 0xff for i in range(FDD.SECTOR_SIZE))
        with open(name, "wb") as f:
            f.write(image)
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x200)
        self.read_sector(fdd, 3, 5)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(bytes(mem.mem[0x200:0x200 + FDD.SECTOR_SIZE]),
                         bytes((i + 1) & 0xff for i in range(FDD.SECTOR_SIZE)))
        self.assertEqual(mem.read_byte(0x1ff), 0)
        self.assertEqual(mem.read_byte(0x200 + FDD.SECTOR_SIZE), 0)

    def test_write_then_read_round_trip(self):
        fdd, env, mem = self.create_fdd()
        self.fill(mem, 0x300, 0x10)
        expected = bytes(mem.mem[0x300:0x300 + FDD.SECTOR_SIZE])
        self.configure_dma(fdd, 0x300)
        self.write_sector(fdd, 7, 9)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        for i in range(FDD.SECTOR_SIZE):
            mem.write_byte(0x300 + i, 0)
        self.configure_dma(fdd, 0x400)
        self.read_sector(fdd, 7, 9)
        self.assertEqual(bytes(mem.mem[0x400:0x400 + FDD.SECTOR_SIZE]), expected)

    def test_write_touches_only_its_own_sector_in_the_file(self):
        fdd, env, mem = self.create_fdd()
        self.fill(mem, 0x300, 0x80)
        self.configure_dma(fdd, 0x300)
        self.write_sector(fdd, 2, 3)
        fdd.fileA_handle.flush()
        with open(self.path("diska.bdd"), "rb") as f:
            image = f.read()
        self.assertEqual(len(image), self.DISK_SIZE)
        offset = self.sector_offset(2, 3)
        self.assertEqual(image[offset:offset + FDD.SECTOR_SIZE], bytes(mem.mem[0x300:0x300 + FDD.SECTOR_SIZE]))
        self.assertEqual(image[:offset], bytes(offset))
        self.assertEqual(image[offset + FDD.SECTOR_SIZE:], bytes(self.DISK_SIZE - offset - FDD.SECTOR_SIZE))

    def test_last_track_and_sector_are_accessible(self):
        fdd, env, mem = self.create_fdd()
        self.fill(mem, 0x300, 0x01)
        self.configure_dma(fdd, 0x300)
        self.write_sector(fdd, FDD.TRACKS - 1, FDD.SECTORS - 1)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        fdd.fileA_handle.flush()
        with open(self.path("diska.bdd"), "rb") as f:
            image = f.read()
        self.assertEqual(len(image), self.DISK_SIZE)
        self.assertEqual(image[-FDD.SECTOR_SIZE:], bytes(mem.mem[0x300:0x300 + FDD.SECTOR_SIZE]))

    def test_track_127_is_the_last_one_and_track_128_is_out_of_range(self):
        fdd, env, mem = self.create_fdd()
        self.assertEqual(FDD.TRACKS, 128)
        self.fill(mem, 0x300, 0x21)
        self.configure_dma(fdd, 0x300)
        self.write_sector(fdd, 127, 15)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        for i in range(FDD.SECTOR_SIZE):
            mem.write_byte(0x300 + i, 0)
        self.read_sector(fdd, 127, 15)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual(bytes(mem.mem[0x300:0x300 + FDD.SECTOR_SIZE]),
                         bytes((0x21 + i) & 0xff for i in range(FDD.SECTOR_SIZE)))
        self.read_sector(fdd, 128, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)

    def test_drives_a_and_b_use_separate_disks(self):
        fdd, env, mem = self.create_fdd(("diska", "diskb"))
        self.fill(mem, 0x300, 0x20)
        self.configure_dma(fdd, 0x300)
        self.write_sector(fdd, 0, 0)
        self.send(fdd, FDD.CMD_SETDRVB)
        self.configure_dma(fdd, 0x400)
        self.read_sector(fdd, 0, 0)
        self.assertEqual(env.prompts, ["Disk A name:", "Disk B name:"])
        self.assertEqual(bytes(mem.mem[0x400:0x400 + FDD.SECTOR_SIZE]), bytes(FDD.SECTOR_SIZE))
        self.assertEqual(fdd.fileB_name, self.path("diskb.bdd"))
        self.assertNotEqual(fdd.fileA_handle, fdd.fileB_handle)

    def test_read_with_track_out_of_range_fails(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, FDD.TRACKS, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)
        self.assertEqual(env.prompts, [])  # failure is detected before any disk is asked for
        self.assertFalse(os.path.exists(self.path("diska.bdd")))

    def test_read_with_sector_out_of_range_fails(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, FDD.SECTORS)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)

    def test_write_with_out_of_range_track_reports_write_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.write_sector(fdd, 0xff, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)
        self.assertEqual(env.prompts, [])  # failure is detected before any disk is asked for
        self.assertFalse(os.path.exists(self.path("diska.bdd")))

    def test_read_with_out_of_range_track_still_reports_read_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0xff, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)

    def test_write_with_out_of_range_sector_reports_write_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.write_sector(fdd, 0, 0xff)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)

    def test_ping_recovers_from_failure(self):
        fdd, env, mem = self.create_fdd()
        self.read_sector(fdd, FDD.TRACKS, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)
        self.send(fdd, FDD.CMD_PING)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY | FDD.STATE_FDDV1)

    def test_read_command_in_failure_state_is_a_drive_failure(self):
        # issue #4 item 4 / D5: READSECT is unhandled outside STATE_READY; the write_byte
        # fall-through now sets STATE_DRIVE_FAILURE instead of ignoring the byte
        fdd, env, mem = self.create_fdd()
        self.read_sector(fdd, FDD.TRACKS, 0)
        self.send(fdd, FDD.CMD_READSECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_write_without_active_drive_is_a_drive_failure(self):
        fdd, env, mem = self.create_fdd()
        fdd.active_drive = None
        self.configure_dma(fdd, 0x100)
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_read_without_active_drive_is_a_drive_failure(self):
        # D7/D5: read has no drive-failure branch of its own; the write_byte fall-through
        # sets STATE_DRIVE_FAILURE instead of leaving the state in RD2.
        fdd, env, mem = self.create_fdd()
        fdd.active_drive = None
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_eject_without_active_drive_is_a_drive_failure(self):
        fdd, env, mem = self.create_fdd()
        fdd.active_drive = None
        self.send(fdd, FDD.CMD_EJECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_eject_with_unknown_drive_is_a_drive_failure(self):
        fdd, env, mem = self.create_fdd()
        fdd.active_drive = 'C'
        self.send(fdd, FDD.CMD_EJECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_eject_closes_disk_and_next_access_prompts_again(self):
        fdd, env, mem = self.create_fdd(("diska", "diskc"))
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, 0)
        handle = fdd.fileA_handle
        self.send(fdd, FDD.CMD_EJECT)
        self.assertTrue(handle.closed)
        self.assertIsNone(fdd.fileA_handle)
        self.assertIsNone(fdd.fileA_name)
        self.read_sector(fdd, 0, 0)
        self.assertEqual(len(env.prompts), 2)
        self.assertEqual(fdd.fileA_name, self.path("diskc.bdd"))

    def test_eject_only_affects_the_active_drive(self):
        fdd, env, mem = self.create_fdd(("diska", "diskb"))
        self.configure_dma(fdd, 0x100)
        self.read_sector(fdd, 0, 0)
        self.send(fdd, FDD.CMD_SETDRVB)
        self.read_sector(fdd, 0, 0)
        handle_a = fdd.fileA_handle
        self.send(fdd, FDD.CMD_EJECT)
        self.assertIsNone(fdd.fileB_handle)
        self.assertIs(fdd.fileA_handle, handle_a)
        self.assertFalse(handle_a.closed)

    def test_eject_without_disk_is_a_no_op(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_EJECT)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertIsNone(fdd.fileA_handle)

    def test_create_disk_writes_zeroed_image(self):
        fdd, env, mem = self.create_fdd()
        fdd.create_disk(self.path("new.bdd"))
        with open(self.path("new.bdd"), "rb") as f:
            self.assertEqual(f.read(), bytes(self.DISK_SIZE))

    def open_tracking(self, env):
        opened = []
        real_open = env.open_file_to_readwrite
        env.open_file_to_readwrite = lambda name: opened.append(real_open(name)) or opened[-1]
        self.addCleanup(lambda: [h.close() for h in opened])

    def test_short_write_sets_write_failure_without_raising(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        env.write_bytes = lambda handle, data: 0
        self.open_tracking(env)
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)

    def test_oserror_on_host_write_sets_write_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.open_tracking(env)
        self.write_sector(fdd, 0, 0)  # creates the disk image
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        def failing_write(handle, data):
            raise OSError("disk full")
        env.write_bytes = failing_write
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)

    def test_oserror_on_host_seek_sets_write_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        def failing_seek(handle, position):
            raise OSError("seek failed")
        env.move_file_handle = failing_seek
        self.open_tracking(env)
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)

    def test_drive_recovers_after_write_failure(self):
        fdd, env, mem = self.create_fdd()
        self.configure_dma(fdd, 0x100)
        self.open_tracking(env)
        self.write_sector(fdd, 0, 0)  # creates the disk image
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        real_write = env.write_bytes
        env.write_bytes = lambda handle, data: 0
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)
        handle, name = fdd.fileA_handle, fdd.fileA_name
        self.assertIsNotNone(handle)
        env.write_bytes = real_write
        self.send(fdd, FDD.CMD_SETDRVA)  # a failure state is left with a drive command, as after a read failure
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.read_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        self.assertEqual((fdd.fileA_handle, fdd.fileA_name), (handle, name))

    def test_drive_b_short_write_sets_write_failure(self):
        fdd, env, mem = self.create_fdd(("diska", "diskb"))
        self.configure_dma(fdd, 0x100)
        self.send(fdd, FDD.CMD_SETDRVB)
        env.write_bytes = lambda handle, data: 0
        self.open_tracking(env)
        self.write_sector(fdd, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)
        self.assertEqual(fdd.active_drive, 'B')

    def test_unknown_command_sets_drive_failure_state(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, 0x99)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)

    def test_ping_after_drive_failure_recovers(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, 0x99)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)
        self.send(fdd, FDD.CMD_PING)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY | FDD.STATE_FDDV1)

    def test_setdrva_after_drive_failure_recovers(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, 0x99)
        self.assertEqual(fdd.read_byte(), FDD.STATE_DRIVE_FAILURE)
        self.send(fdd, FDD.CMD_SETDRVA)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)


class TapeRecorderTests(TempDirTestCase):
    def create_tape(self, answers=("tape",)):
        env = ScriptedEnvironment([self.path(a) for a in answers])
        tape = TR(env)
        self.addCleanup(self.close_handle, tape)
        return tape, env

    @staticmethod
    def close_handle(tape):
        handle = getattr(tape, "file_handle", None)
        if handle is not None and not handle.closed:
            handle.close()

    def make_tape_file(self, name, bits):
        with open(self.path(name + ".btap"), "wb") as f:
            f.write(bytes(bits))

    def test_initial_state_is_ready(self):
        tape, env = self.create_tape()
        self.assertEqual(tape.io_port, 0x02)
        self.assertTrue(tape.read_byte() & TR.READY)
        self.assertFalse(tape.read_byte() & (TR.TAPE4READ | TR.TAPE4WRITE | TR.MOVE | TR.ERROR))

    def test_commands_without_tx_are_ignored(self):
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ)
        self.assertEqual(tape.intstate, TR.READY)
        self.assertEqual(env.prompts, [])

    def test_tape4read_prompts_for_name_and_opens_file(self):
        self.make_tape_file("tape", [1, 0])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(env.prompts, ["Type name of the tape to read: "])
        self.assertEqual(tape.intstate, TR.TAPE4READ)
        state = tape.read_byte()
        self.assertTrue(state & TR.READY)
        self.assertTrue(state & TR.TAPE4READ)
        self.assertFalse(state & TR.ERROR)

    def test_tape4read_of_missing_file_sets_error(self):
        tape, env = self.create_tape(("nothere",))
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(tape.intstate, TR.ERROR)
        self.assertTrue(tape.read_byte() & TR.ERROR)

    def test_move_before_a_tape_is_loaded_sets_error(self):
        tape, env = self.create_tape()
        tape.write_byte(TR.MOVE | TR.TX)
        state = tape.read_byte()
        self.assertTrue(state & TR.ERROR)
        self.assertFalse(state & TR.MOVE)
        self.assertFalse(state & TR.READY)

    def test_tape4read_while_moving_sets_error(self):
        self.make_tape_file("tape", [1])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertTrue(tape.state.get() & TR.ERROR)

    def test_read_path_state_transitions(self):
        self.make_tape_file("tape", [1, 0, 1])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(tape.intstate, TR.TAPE4READ)
        tape.write_byte(TR.MOVE | TR.TX)
        self.assertEqual(tape.intstate, TR.MOVE)
        state = tape.state.get()
        self.assertTrue(state & TR.MOVE)
        self.assertTrue(state & TR.TAPE4READ)
        self.assertFalse(state & TR.READY)
        handle = tape.file_handle
        tape.write_byte(TR.READY | TR.TX)
        self.assertEqual(tape.intstate, TR.READY)
        self.assertTrue(handle.closed)
        self.assertIsNone(tape.file_handle)
        state = tape.read_byte()
        self.assertTrue(state & TR.READY)
        self.assertFalse(state & (TR.MOVE | TR.TAPE4READ))

    def test_moving_tape_delivers_one_bit_per_status_read(self):
        self.make_tape_file("tape", [1, 0, 129, 0])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        bits = []
        for _ in range(4):
            state = tape.read_byte()
            self.assertTrue(state & TR.TX)
            bits.append(int(bool(state & TR.DX)))
        self.assertEqual(bits, [1, 0, 1, 0])

    def test_read_bit_handshake_without_move(self):
        self.make_tape_file("tape", [1, 0])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.TX)  # request a bit
        self.assertTrue(tape.state.get_flag(TR.F_DX))
        self.assertFalse(tape.state.get_flag(TR.F_TX))
        tape.write_byte(TR.TX)
        self.assertFalse(tape.state.get_flag(TR.F_DX))

    EOF_STATUS = TR.TAPE4READ | TR.ERROR

    def start_moving_read(self, bits):
        self.make_tape_file("tape", bits)
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        return tape, env

    def test_end_of_tape_sets_error_status(self):
        tape, env = self.start_moving_read([1])
        self.assertTrue(tape.read_byte() & TR.DX)
        status = tape.read_byte()
        self.assertEqual(status, self.EOF_STATUS)
        self.assertFalse(status & (TR.MOVE | TR.TX | TR.DX))

    def test_end_of_tape_mid_byte_keeps_bits_before_end(self):
        bits = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0]  # not a multiple of 8
        tape, env = self.start_moving_read(bits)
        got = [bool(tape.read_byte() & TR.DX) for _ in bits]
        self.assertEqual(got, [bool(b) for b in bits])
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)

    def test_end_of_tape_is_sticky_and_does_not_read_file_again(self):
        tape, env = self.start_moving_read([1])
        tape.read_byte()
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        reads = []
        tape.env.read_byte = lambda handle: reads.append(handle) or b""
        for _ in range(3):
            self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.MOVE | TR.TX)
        tape.write_byte(TR.TX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        self.assertEqual(reads, [])

    def test_ready_command_after_end_of_tape_recovers(self):
        tape, env = self.start_moving_read([1])
        tape.read_byte()
        tape.read_byte()
        handle = tape.file_handle
        tape.write_byte(TR.READY | TR.TX)
        self.assertIsNone(tape.file_handle)
        self.assertTrue(handle.closed)
        status = tape.read_byte()
        self.assertTrue(status & TR.READY)
        self.assertFalse(status & (TR.ERROR | TR.TAPE4READ | TR.MOVE))
        env.answers.append(self.path("tape2"))
        self.make_tape_file("tape2", [1, 0])
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertTrue(tape.read_byte() & TR.TAPE4READ)
        self.assertFalse(tape.read_byte() & TR.ERROR)
        tape.write_byte(TR.MOVE | TR.TX)
        self.assertTrue(tape.read_byte() & TR.DX)
        self.assertFalse(tape.read_byte() & TR.DX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)

    def test_end_of_tape_in_bit_handshake_sets_error_status(self):
        self.make_tape_file("tape", [1])
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.TX)
        self.assertTrue(tape.read_byte() & TR.DX)
        tape.write_byte(TR.TX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.TX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        self.assertIsNone(tape.file_handle)
        self.assertTrue(tape.read_byte() & TR.READY)

    def test_empty_tape_file_reports_end_of_tape_on_first_read(self):
        tape, env = self.start_moving_read([])
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)

    def test_write_path_creates_tape_file(self):
        tape, env = self.create_tape(("out",))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        self.assertEqual(env.prompts, ["Type name of the tape to write: "])
        tape.write_byte(TR.MOVE | TR.TX)
        for bit in (1, 0, 1, 1):
            tape.write_byte(bit | TR.TX)
        tape.write_byte(TR.READY | TR.TX)
        with open(self.path("out.btap"), "rb") as f:
            self.assertEqual(f.read(), bytes([1, 0, 1, 1]))

    def test_tape4write_into_unwritable_location_sets_error(self):
        env = ScriptedEnvironment([os.path.join(self.tmp, "no_such_dir", "t")])
        tape = TR(env)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):  # production code prints the error text
            tape.write_byte(TR.TAPE4WRITE | TR.TX)
        self.assertIn("no_such_dir", out.getvalue())
        self.assertEqual(tape.intstate, TR.ERROR)
        self.assertTrue(tape.read_byte() & TR.ERROR)


class HostMediaEnvironment(ScriptedEnvironment):
    """Host-managed media: the devices must never prompt."""
    media_prompts = False


class MediaPromptsDefaultTests(unittest.TestCase):
    def test_environment_prompts_by_default(self):
        self.assertTrue(bc64_env.Environment.media_prompts)
        self.assertTrue(bc64_env.ScriptedEnvironment.media_prompts)


class HostManagedFloppyTests(TempDirTestCase):
    def create_fdd(self):
        env = HostMediaEnvironment()
        mem = bc64_mem.MemBus(env, 0x1000)
        fdd = FDD(env, mem)
        self.addCleanup(FloppyDriveTests.close_handles, fdd)
        return fdd, env, mem

    @staticmethod
    def send(fdd, *data):
        for b in data:
            fdd.write_byte(b)

    def make_disc(self, name, marker):
        path = self.path(name)
        data = bytearray(FDD.TRACKS * FDD.SECTORS * FDD.SECTOR_SIZE)
        data[0:FDD.SECTOR_SIZE] = bytes([marker]) * FDD.SECTOR_SIZE
        with open(path, "wb") as f:
            f.write(data)
        return path

    def read0(self, fdd, mem):
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_READSECT, 0, 0)
        return mem.read_byte(0x0100), fdd.read_byte()

    def test_empty_drive_read_fails_without_prompt(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_READSECT, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READ_FAILURE)
        self.assertEqual(env.prompts, [])

    def test_empty_drive_write_fails_without_prompt(self):
        fdd, env, mem = self.create_fdd()
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_WRITESECT, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)
        self.assertEqual(env.prompts, [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_inserted_disc_is_read(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("a.bdd", 0x5a))
        self.assertEqual(self.read0(fdd, mem), (0x5a, FDD.STATE_READY))
        self.assertEqual(env.prompts, [])

    def test_inserted_disc_is_written(self):
        fdd, env, mem = self.create_fdd()
        path = self.make_disc("a.bdd", 0)
        fdd.insert('A', path)
        for i in range(FDD.SECTOR_SIZE):
            mem.write_byte(0x0100 + i, 0x30 + (i & 0x0f))
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_WRITESECT, 0, 1)
        self.assertEqual(fdd.read_byte(), FDD.STATE_READY)
        with open(path, "rb") as f:
            f.seek(FDD.SECTOR_SIZE)
            self.assertEqual(f.read(4), bytes([0x30, 0x31, 0x32, 0x33]))

    def test_path_is_used_as_given_without_suffix(self):
        fdd, env, mem = self.create_fdd()
        path = self.make_disc("plain", 0x11)
        fdd.insert('A', path)
        self.assertEqual(self.read0(fdd, mem), (0x11, FDD.STATE_READY))
        self.assertEqual(fdd.fileA_name, path)

    def test_swap_closes_old_handle_and_reads_new_image(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("one.bdd", 0x01))
        self.assertEqual(self.read0(fdd, mem)[0], 0x01)
        old = fdd.fileA_handle
        self.assertFalse(old.closed)
        fdd.insert('A', self.make_disc("two.bdd", 0x02))
        self.assertTrue(old.closed)
        self.assertIsNone(fdd.fileA_handle)
        self.assertEqual(self.read0(fdd, mem), (0x02, FDD.STATE_READY))
        self.assertEqual(env.prompts, [])

    def test_eject_then_access_fails_without_prompt(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("one.bdd", 0x01))
        self.read0(fdd, mem)
        handle = fdd.fileA_handle
        fdd.eject('A')
        self.assertTrue(handle.closed)
        self.assertIsNone(fdd.fileA_name)
        self.assertEqual(self.read0(fdd, mem)[1], FDD.STATE_READ_FAILURE)
        self.assertEqual(env.prompts, [])

    def test_drives_are_independent(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("a.bdd", 0x0a))
        fdd.insert('B', self.make_disc("b.bdd", 0x0b))
        self.assertEqual(self.read0(fdd, mem)[0], 0x0a)
        self.send(fdd, FDD.CMD_SETDRVB)
        self.assertEqual(self.read0(fdd, mem)[0], 0x0b)
        fdd.eject('A')
        self.assertEqual(self.read0(fdd, mem), (0x0b, FDD.STATE_READY))
        self.send(fdd, FDD.CMD_SETDRVA)
        self.assertEqual(self.read0(fdd, mem)[1], FDD.STATE_READ_FAILURE)

    def test_bad_drive_letter_raises_value_error(self):
        fdd, env, mem = self.create_fdd()
        with self.assertRaises(ValueError):
            fdd.insert('C', "x.bdd")
        with self.assertRaises(ValueError):
            fdd.eject('c')

    def test_software_eject_empties_the_drive(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("a.bdd", 0x77))
        self.send(fdd, FDD.CMD_EJECT)
        self.assertIsNone(fdd.fileA_name)
        self.assertEqual(self.read0(fdd, mem)[1], FDD.STATE_READ_FAILURE)
        self.assertEqual(env.prompts, [])

    def test_software_eject_after_access_closes_and_empties_the_drive(self):
        fdd, env, mem = self.create_fdd()
        fdd.insert('A', self.make_disc("a.bdd", 0x77))
        self.assertEqual(self.read0(fdd, mem)[0], 0x77)
        handle = fdd.fileA_handle
        self.send(fdd, FDD.CMD_EJECT)
        self.assertTrue(handle.closed)
        self.assertEqual(self.read0(fdd, mem)[1], FDD.STATE_READ_FAILURE)
        self.assertEqual(env.prompts, [])

    def test_software_eject_in_prompt_mode_empties_unopened_host_disc(self):
        env = ScriptedEnvironment([self.path("p")])
        mem = bc64_mem.MemBus(env, 0x1000)
        fdd = FDD(env, mem)
        self.addCleanup(FloppyDriveTests.close_handles, fdd)
        fdd.insert('A', self.make_disc("a.bdd", 0x42))
        self.send(fdd, FDD.CMD_EJECT)
        self.assertIsNone(fdd.fileA_name)
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_READSECT, 0, 0)
        self.assertEqual(env.prompts, ["Disk A name:"])

    def test_host_mode_insert_eject_then_write_fails_without_prompt(self):
        fdd, env, mem = self.create_fdd()
        path = self.make_disc("a.bdd", 0)
        fdd.insert('A', path)
        self.send(fdd, FDD.CMD_EJECT)
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_WRITESECT, 0, 0)
        self.assertEqual(fdd.read_byte(), FDD.STATE_WRITE_FAILURE)
        self.assertEqual(env.prompts, [])

    def test_insert_in_prompt_mode_does_not_prompt(self):
        env = ScriptedEnvironment()
        mem = bc64_mem.MemBus(env, 0x1000)
        fdd = FDD(env, mem)
        self.addCleanup(FloppyDriveTests.close_handles, fdd)
        fdd.insert('A', self.make_disc("a.bdd", 0x42))
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_READSECT, 0, 0)
        self.assertEqual(mem.read_byte(0x0100), 0x42)
        self.assertEqual(env.prompts, [])

    def test_empty_drive_in_prompt_mode_still_prompts(self):
        env = ScriptedEnvironment([self.path("p")])
        mem = bc64_mem.MemBus(env, 0x1000)
        fdd = FDD(env, mem)
        self.addCleanup(FloppyDriveTests.close_handles, fdd)
        self.send(fdd, FDD.CMD_CFG, 0x01, 0x00, FDD.CMD_READSECT, 0, 0)
        self.assertEqual(env.prompts, ["Disk A name:"])


class HostManagedTapeTests(TempDirTestCase):
    EOF_STATUS = TR.TAPE4READ | TR.ERROR

    def create_tape(self):
        env = HostMediaEnvironment()
        tape = TR(env)
        self.addCleanup(TapeRecorderTests.close_handle, tape)
        return tape, env

    def make_tape_file(self, name, bits):
        with open(self.path(name), "wb") as f:
            f.write(bytes(bits))

    def start_moving_read(self, bits):
        self.make_tape_file("in.tape", bits)
        tape, env = self.create_tape()
        tape.insert(self.path("in.tape"))
        tape.write_byte(TR.TAPE4READ | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        return tape, env

    def test_inserted_cassette_written_like_prompt_path(self):
        bits = (1, 0, 1, 1, 0, 0, 1)
        tape, env = self.create_tape()
        tape.insert(self.path("host.tape"))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        for bit in bits:
            tape.write_byte(bit | TR.TX)
        tape.write_byte(TR.READY | TR.TX)
        penv = ScriptedEnvironment([self.path("prompt")])
        ptape = TR(penv)
        ptape.write_byte(TR.TAPE4WRITE | TR.TX)
        ptape.write_byte(TR.MOVE | TR.TX)
        for bit in bits:
            ptape.write_byte(bit | TR.TX)
        ptape.write_byte(TR.READY | TR.TX)
        with open(self.path("host.tape"), "rb") as f, open(self.path("prompt.btap"), "rb") as g:
            host_bytes = f.read()
            self.assertEqual(host_bytes, g.read())
        self.assertEqual(host_bytes, bytes(bits))
        self.assertEqual(env.prompts, [])

    def test_inserted_cassette_matches_tape_dir_prompt_run_byte_for_byte(self):
        bits = (1, 0, 1, 1, 0, 0, 1, 0, 1)
        tape_dir = os.path.join(self.tmp, "tapes")
        os.mkdir(tape_dir)
        penv = bc64_env.ScriptedEnvironment(debug=False, tape_dir=tape_dir,
                                            input_source=io.BytesIO(b"cas\n"))
        ptape = TR(penv)
        ptape.write_byte(TR.TAPE4WRITE | TR.TX)
        ptape.write_byte(TR.MOVE | TR.TX)
        for bit in bits:
            ptape.write_byte(bit | TR.TX)
        ptape.write_byte(TR.READY | TR.TX)
        tape, env = self.create_tape()
        tape.insert(self.path("host.tape"))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        for bit in bits:
            tape.write_byte(bit | TR.TX)
        tape.write_byte(TR.READY | TR.TX)
        with open(os.path.join(tape_dir, "cas.btap"), "rb") as f, open(self.path("host.tape"), "rb") as g:
            prompt_bytes = f.read()
            self.assertEqual(prompt_bytes, g.read())
        self.assertEqual(prompt_bytes, bytes(bits))

    def test_eject_while_writing_enters_sticky_end_of_tape(self):
        tape, env = self.create_tape()
        tape.insert(self.path("w.tape"))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        tape.write_byte(1 | TR.TX)
        handle = tape.file_handle
        tape.eject()
        self.assertTrue(handle.closed)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(1 | TR.TX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        status = tape.read_byte()
        self.assertTrue(status & TR.READY)
        self.assertFalse(status & (TR.ERROR | TR.TAPE4READ | TR.TAPE4WRITE | TR.MOVE))
        with open(self.path("w.tape"), "rb") as f:
            self.assertEqual(f.read(), bytes([1]))

    def test_swap_while_writing_enters_end_of_tape(self):
        tape, env = self.create_tape()
        tape.insert(self.path("w.tape"))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        tape.write_byte(TR.MOVE | TR.TX)
        tape.insert(self.path("w2.tape"))
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)

    def test_eject_while_write_armed_enters_end_of_tape(self):
        tape, env = self.create_tape()
        tape.insert(self.path("w.tape"))
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        handle = tape.file_handle
        tape.eject()
        self.assertTrue(handle.closed)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        self.assertTrue(tape.read_byte() & TR.READY)

    def test_inserted_cassette_is_read_back(self):
        tape, env = self.start_moving_read([1, 0, 1])
        self.assertTrue(tape.read_byte() & TR.DX)
        self.assertFalse(tape.read_byte() & TR.DX)
        self.assertTrue(tape.read_byte() & TR.DX)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        self.assertEqual(env.prompts, [])

    def test_no_cassette_read_sets_error_without_prompt(self):
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(tape.intstate, TR.ERROR)
        self.assertTrue(tape.read_byte() & TR.ERROR)
        self.assertEqual(env.prompts, [])

    def test_no_cassette_write_sets_error_without_prompt_or_output(self):
        tape, env = self.create_tape()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tape.write_byte(TR.TAPE4WRITE | TR.TX)
        self.assertEqual(tape.intstate, TR.ERROR)
        self.assertTrue(tape.read_byte() & TR.ERROR)
        self.assertEqual(env.prompts, [])
        self.assertEqual(out.getvalue(), "")

    def test_eject_while_moving_enters_sticky_end_of_tape(self):
        tape, env = self.start_moving_read([1, 1, 1])
        handle = tape.file_handle
        tape.eject()
        self.assertTrue(handle.closed)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        status = tape.read_byte()
        self.assertTrue(status & TR.READY)
        self.assertFalse(status & (TR.ERROR | TR.TAPE4READ | TR.MOVE))
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(tape.intstate, TR.ERROR)

    def test_swap_while_moving_enters_end_of_tape_and_new_cassette_reads(self):
        tape, env = self.start_moving_read([1, 1, 1])
        self.make_tape_file("two.tape", [0, 1])
        tape.insert(self.path("two.tape"))
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertFalse(tape.read_byte() & TR.ERROR)
        tape.write_byte(TR.MOVE | TR.TX)
        self.assertFalse(tape.read_byte() & TR.DX)
        self.assertTrue(tape.read_byte() & TR.DX)

    def test_eject_while_armed_enters_end_of_tape(self):
        self.make_tape_file("in.tape", [1])
        tape, env = self.create_tape()
        tape.insert(self.path("in.tape"))
        tape.write_byte(TR.TAPE4READ | TR.TX)
        handle = tape.file_handle
        tape.eject()
        self.assertTrue(handle.closed)
        self.assertEqual(tape.read_byte(), self.EOF_STATUS)
        tape.write_byte(TR.READY | TR.TX)
        self.assertTrue(tape.read_byte() & TR.READY)

    def test_eject_while_ready_only_changes_cassette(self):
        tape, env = self.create_tape()
        tape.insert(self.path("x.tape"))
        tape.eject()
        status = tape.read_byte()
        self.assertTrue(status & TR.READY)
        self.assertFalse(status & TR.ERROR)

    def test_insert_in_prompt_mode_does_not_suppress_tape_prompt(self):
        self.make_tape_file("in.tape", [1])
        env = ScriptedEnvironment([self.path("in")])
        self.make_tape_file("in.btap", [1])
        tape = TR(env)
        self.addCleanup(TapeRecorderTests.close_handle, tape)
        tape.insert(self.path("other.tape"))
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertEqual(env.prompts, ["Type name of the tape to read: "])
        self.assertEqual(tape.intstate, TR.TAPE4READ)


    def test_no_cassette_write_then_data_commands_do_not_raise(self):
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4WRITE | TR.TX)
        self.assertTrue(tape.state.get_flag(TR.F_ERROR))
        for byte in (TR.TX, TR.TX | TR.DX, TR.TX):
            tape.write_byte(byte)
        tape.read_byte()
        self.assertTrue(tape.state.get_flag(TR.F_ERROR))

    def test_no_cassette_read_then_data_commands_do_not_raise(self):
        tape, env = self.create_tape()
        tape.write_byte(TR.TAPE4READ | TR.TX)
        self.assertTrue(tape.state.get_flag(TR.F_ERROR))
        for byte in (TR.TX, TR.TX | TR.DX, TR.TX):
            tape.write_byte(byte)
            tape.read_byte()
        self.assertTrue(tape.state.get_flag(TR.F_ERROR))


if __name__ == "__main__":
    unittest.main()
