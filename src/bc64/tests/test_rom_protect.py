"""Optional ROM write protection (--protect-rom[=warn|stop], #36)."""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import bc818x_isa
import blink
import bof
from bc64 import bc64_env
from bc64 import bc64_io
from bc64 import bc64_machine
from bc64 import bc64_mem
from bc64 import bc818x_cpu

SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")
KIL = 0xf0


def load_bc64_module():
    spec = importlib.util.spec_from_file_location("bc64_script_rom_protect", BC64_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def program_write_byte(target_addr, value):
    """Bytes that write `value` to `target_addr` via `mov #csci, a` and halt."""
    return bytes([
        0x18, (target_addr >> 8) & 0xff,  # mov cs, hi
        0x14, target_addr & 0xff,         # mov ci, lo
        0x11, value & 0xff,               # mov a, value
        0x48, 0x10,                       # mov #csci, a
        KIL,                              # kil
    ])


def make_machine(code, start=0x1000, protect_rom=None, rom_ranges=None, machine="bc64+"):
    env = bc64_env.Environment(False)
    computer = bc64_machine.Bc64(
        env, False, no_floppy=True, machine=machine,
        protect_rom=protect_rom, rom_ranges=rom_ranges)
    with computer.mem.bypass_rom_protection():
        for offset, byte in enumerate(code):
            computer.mem.write_byte(start + offset, byte)
    computer.write_top_kil()
    computer.cpu.pc.set(start)
    return computer


def run_capture(computer, max_instructions=100, stop_at=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        halted = computer.run(max_instructions=max_instructions, stop_at=stop_at)
    return halted, out.getvalue(), err.getvalue()


SAMPLE_BCOS_MAP = """\
; bc81asmc map bcos_v1_3_0.b81 (linked by blink)
; org 0x0000 end 0x0d3e
0x0008 label os_metacall
0x000c label os_metatab
0x007a label os_bdiocall_slot
0x007c label os_vartab
0x0094 label data_os
0x0d0d label os_version
0x0d12 label var_param16
0x0d14 label var_user_mem
0x0d16 label var_top_mem
0x0d18 label var_promptbuf
0x0d39 label var_oscall
0x0d3a label var_oscalladdr
0x0d3d label user_mem
0x0d3e label __end
0x0e00 label bdos_bootaddr
"""


class RangeAndMapTests(unittest.TestCase):
    def test_subtract_ranges_handles_multiple_exclusions(self):
        self.assertEqual(
            bc64_mem.subtract_ranges((0x0000, 0x0d12), [(0x007a, 0x007c), (0x0034, 0x0036)]),
            ((0x0000, 0x0034), (0x0036, 0x007a), (0x007c, 0x0d12)),
        )

    def test_subtract_ranges_merges_overlapping_and_out_of_bounds_exclusions(self):
        self.assertEqual(
            bc64_mem.subtract_ranges((0x0010, 0x0050), [(0x0000, 0x0015), (0x0020, 0x0030), (0x0028, 0x0035), (0x0048, 0x0060)]),
            ((0x0015, 0x0020), (0x0035, 0x0048)),
        )

    def test_rom_ranges_from_bcos_map_match_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bcos.map")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(SAMPLE_BCOS_MAP)
            self.assertEqual(bc64_mem.rom_ranges_from_map(path), bc64_mem.DEFAULT_ROM_RANGES)

    def test_rom_ranges_from_map_ignores_def_constants(self):
        map_text = (
            "; bc81asmc map custom.b81\n"
            "; org 0x0000 end 0x0200\n"
            "0x0004 def var_not_a_label\n"
            "0x0180 label var_real\n"
            "0x01ff label user_mem\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "custom.map")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(map_text)
            self.assertEqual(bc64_mem.rom_ranges_from_map(path), ((0x0000, 0x0180),))

    def test_rom_ranges_from_custom_map_without_bcos_symbols(self):
        map_text = (
            "; bc81asmc map custom.b81\n"
            "; org 0x0000 end 0x0050\n"
            "0x0000 label start\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "custom.map")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(map_text)
            self.assertEqual(bc64_mem.rom_ranges_from_map(path), ((0x0000, 0x0050),))

    def test_rom_ranges_from_map_uses_user_mem_if_no_var_labels(self):
        map_text = (
            "; bc81asmc map custom.b81\n"
            "; org 0x0000 end 0x0100\n"
            "0x00f0 label user_mem\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "custom.map")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(map_text)
            self.assertEqual(bc64_mem.rom_ranges_from_map(path), ((0x0000, 0x00f0),))

    def test_rom_ranges_from_map_accepts_blink_full_64k_and_rejects_nonzero_org(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Genuine 64 KiB blink ROM at org 0x0000 with `0x10000 label __end`: accepted and protects full 64 KiB.
            code = program_write_byte(0x0020, 0x42)
            full_bytes = code + bytes(0x10000 - len(code))
            writer = bof.BofWriter("FULL64K")
            writer.sectabs(0x0000, "ROM")
            writer.globl("start")
            writer.code(full_bytes)
            writer.end()
            with open(os.path.join(tmp, blink.object_file_name("full64k")), "wb") as handle:
                handle.write(writer.getvalue())
            rom_path = os.path.join(tmp, "full64k.b81")
            map_path = os.path.join(tmp, "full64k.map")
            link = blink.link_program(os.path.join(tmp, "full64k"), lib_dir=tmp, rom=True, out=rom_path)
            self.assertTrue(link.ok, link.errors)
            blink.write_output(link)
            blink.write_map(link, map_path)
            with open(map_path, "r", encoding="utf-8") as handle:
                self.assertIn("0x10000 label __end", handle.read())
            self.assertEqual(bc64_mem.rom_ranges_from_map(map_path), ((0x0000, 0x10000),))

            res_full = subprocess.run(
                [sys.executable, BC64_PY, rom_path, "--no-floppy", "--protect-rom=stop"],
                cwd=tmp, input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual(res_full.returncode, 0, res_full.stderr)
            self.assertEqual(res_full.stderr.decode().splitlines(),
                             ["MEM at 0008: write of 0x42 to protected ROM at 0x0020, CPU stopped"])
            with open(os.path.join(tmp, "bc64.dmp"), "rb") as handle:
                dump_full = handle.read()
            self.assertEqual(dump_full[0x0020], 0x00)
            self.assertEqual(dump_full[0xffff], bc818x_isa.TOP_OF_MEMORY_KIL)

            # Genuine blink ROM linked at nonzero org (0xff00): parse_map_file parses it,
            # but rom_ranges_from_map rejects it because bc64 always loads ROM images at 0x0000.
            writer2 = bof.BofWriter("TOP256")
            writer2.sectabs(0xff00, "ROM")
            writer2.globl("start")
            writer2.code(code + bytes(0x0100 - len(code)))
            writer2.end()
            with open(os.path.join(tmp, blink.object_file_name("top256")), "wb") as handle:
                handle.write(writer2.getvalue())
            rom2_path = os.path.join(tmp, "top256.b81")
            map2_path = os.path.join(tmp, "top256.map")
            link2 = blink.link_program(os.path.join(tmp, "top256"), lib_dir=tmp, rom=True, out=rom2_path)
            self.assertTrue(link2.ok, link2.errors)
            blink.write_output(link2)
            blink.write_map(link2, map2_path)
            self.assertEqual(bc64_mem.parse_map_file(map2_path)[:2], (0xff00, 0x10000))
            with self.assertRaises(ValueError) as raised:
                bc64_mem.rom_ranges_from_map(map2_path)
            self.assertIn(map2_path, str(raised.exception))
            self.assertIn("0xff00", str(raised.exception))

            # Running bc64.py against that nonzero-org linked ROM exits 2 instead of silently leaving 0x0000 unprotected.
            res = subprocess.run(
                [sys.executable, BC64_PY, rom2_path, "--no-floppy", "--protect-rom=stop"],
                cwd=tmp, input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual(res.returncode, 2)
            self.assertIn(map2_path, res.stderr.decode())
            self.assertNotIn(b"Traceback", res.stderr)

    def test_rom_ranges_from_map_rejects_malformed_maps_and_invalid_bounds(self):
        cases = (
            ("missing header", b"0x0000 label start\n"),
            ("duplicate header", b"; org 0x0000 end 0x0100\n; org 0x0000 end 0x0050\n"),
            ("reversed bounds", b"; org 0x0100 end 0x0000\n"),
            ("empty bounds", b"; org 0x0100 end 0x0100\n"),
            ("past 64 KB", b"; org 0x0000 end 0x10001\n"),
            ("bad header hex", b"; org 0xZZZZ end 0x0100\n"),
            ("negative header hex", b"; org -0x0001 end 0x0100\n"),
            ("bad symbol hex", b"; org 0x0000 end 0x0100\n0xZZZZ label start\n"),
            ("negative label address", b"; org 0x0000 end 0x0100\n-0x08 label os_metatab\n"),
            ("signed after prefix", b"; org 0x0000 end 0x0100\n0x-08 label os_metatab\n"),
            ("plus after prefix", b"; org 0x0000 end 0x0100\n0x+08 label os_metatab\n"),
            ("underscore in hex", b"; org 0x0000 end 0x0100\n0x0_8 label os_metatab\n"),
            ("out of range label address", b"; org 0x0000 end 0x0100\n0x10000 label start\n"),
            ("ordinary label at 0x10000 even for full 64K", b"; org 0x0000 end 0x10000\n0x10000 label start\n"),
            ("mismatched __end sentinel at 0x10000", b"; org 0x0000 end 0x0100\n0x10000 label __end\n"),
            ("mismatched 16-bit __end label", b"; org 0x0000 end 0x0010\n0x0100 label __end\n"),
            ("def __end at 0x10000", b"; org 0x0000 end 0x10000\n0x10000 def __end\n"),
            ("past 0x10000 __end", b"; org 0x0000 end 0x10000\n0x10001 label __end\n"),
            ("nonzero ROM org", b"; org 0xff00 end 0x10000\n0xff00 label start\n0x10000 label __end\n"),
            ("duplicate label", b"; org 0x0000 end 0x0100\n0x0010 label foo\n0x0020 label foo\n"),
            ("bad symbol row", b"; org 0x0000 end 0x0100\n0x0000 nope start\n"),
            ("invalid utf-8", b"\xff\xfe; org 0x0000 end 0x0100\n"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            for label, content in cases:
                with self.subTest(case=label):
                    path = os.path.join(tmp, "bad.map")
                    with open(path, "wb") as handle:
                        handle.write(content)
                    with self.assertRaises(ValueError) as ctx:
                        bc64_mem.rom_ranges_from_map(path)
                    self.assertIn(path, str(ctx.exception))

    def test_find_and_resolve_rom_map_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            rom = os.path.join(tmp, "myrom.b81")
            bcos_map = os.path.join(tmp, "bcos.map")
            stem_map = os.path.join(tmp, "myrom.map")
            self.assertIsNone(bc64_mem.find_rom_map(rom))
            self.assertEqual(bc64_mem.resolve_rom_ranges(rom), bc64_mem.DEFAULT_ROM_RANGES)

            with open(bcos_map, "w", encoding="utf-8") as handle:
                handle.write("; org 0x0000 end 0x0100\n0x00e0 label var_x\n")
            self.assertEqual(bc64_mem.find_rom_map(rom), bcos_map)
            self.assertEqual(bc64_mem.resolve_rom_ranges(rom), ((0x0000, 0x00e0),))

            with open(stem_map, "w", encoding="utf-8") as handle:
                handle.write("; org 0x0000 end 0x0040\n")
            self.assertEqual(bc64_mem.find_rom_map(rom), stem_map)
            self.assertEqual(bc64_mem.resolve_rom_ranges(rom), ((0x0000, 0x0040),))


class MemBusProtectionTests(unittest.TestCase):
    def test_invalid_mode_raises_value_error(self):
        with self.assertRaises(ValueError):
            bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="ignore")

    def test_invalid_range_raises_value_error(self):
        for bad in (((-1, 0x10),), ((0x20, 0x10),)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="stop", rom_ranges=bad)

    def test_off_by_default_keeps_original_write_byte_method(self):
        mem = bc64_mem.MemBus(bc64_env.Environment(False), 0x100)
        self.assertNotIn("write_byte", mem.__dict__)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            mem.write_byte(0x0010, 0xab)
        self.assertEqual(mem.read_byte(0x0010), 0xab)
        self.assertEqual(err.getvalue(), "")

    def test_explicit_empty_ranges_differ_from_none_defaults(self):
        empty = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="stop", rom_ranges=())
        self.assertEqual(empty.rom_ranges, ())
        empty.write_byte(0x0000, 0xaa)
        self.assertEqual(empty.read_byte(0x0000), 0xaa)

        defaulted = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="stop", rom_ranges=None)
        self.assertNotEqual(defaulted.rom_ranges, ())
        with self.assertRaises(bc64_mem.MemoryAccessError):
            defaulted.write_byte(0x0000, 0xaa)

    def test_direct_bus_warn_prints_and_writes(self):
        mem = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="warn", rom_ranges=((0x0000, 0x0020),))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            mem.write_byte(0x0010, 0x42)
        self.assertEqual(mem.read_byte(0x0010), 0x42)
        self.assertEqual(err.getvalue(), "MEM: write of 0x42 to protected ROM at 0x0010\n")

    def test_direct_bus_stop_raises_and_preserves_byte(self):
        mem = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="stop", rom_ranges=((0x0000, 0x0020),))
        with mem.bypass_rom_protection():
            mem.write_byte(0x0010, 0x99)
        with self.assertRaises(bc64_mem.MemoryAccessError) as ctx:
            mem.write_byte(0x0010, 0x42)
        self.assertTrue(ctx.exception.protected)
        self.assertEqual((ctx.exception.kind, ctx.exception.addr, ctx.exception.value), ("write", 0x0010, 0x42))
        self.assertEqual(str(ctx.exception), "write of 0x42 to protected ROM at 0x0010")
        self.assertEqual(mem.read_byte(0x0010), 0x99)

    def test_value_type_and_fault_ordering_match_unprotected_bus(self):
        plain = bc64_mem.MemBus(bc64_env.Environment(False), 0x100)
        prot = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="warn", rom_ranges=((0x0000, 0x0020),))
        for addr, val in (
            (0x10, 1.0),
            (0x100, 1.0),
            (-1, 1.0),
            (0x10, 0x100),
            (0x10, -1),
            (0x100, 0x100),
            (0x10, True),
            (0x10, False),
        ):
            with self.subTest(addr=addr, val=val):
                plain_err = prot_err = None
                try:
                    plain.write_byte(addr, val)
                except Exception as exc:
                    plain_err = (type(exc), str(exc))
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    try:
                        prot.write_byte(addr, val)
                    except Exception as exc:
                        prot_err = (type(exc), str(exc))
                self.assertEqual(prot_err, plain_err)
                if plain_err is not None:
                    self.assertEqual(stderr.getvalue(), "")

    def test_nested_bypass_and_exception_recovery_rearm_protection(self):
        mem = bc64_mem.MemBus(bc64_env.Environment(False), 0x100, rom_protect="stop", rom_ranges=((0x0000, 0x0020),))
        with mem.bypass_rom_protection():
            with mem.bypass_rom_protection():
                mem.write_byte(0x0001, 0x11)
            # Still inside outer bypass: write succeeds.
            mem.write_byte(0x0002, 0x22)
        with self.assertRaises(bc64_mem.MemoryAccessError):
            mem.write_byte(0x0001, 0x33)

        # Exception inside import_rom (ROM larger than bus) must still re-arm protection.
        with tempfile.TemporaryDirectory() as tmp:
            big_rom = os.path.join(tmp, "big.rom")
            with open(big_rom, "wb") as handle:
                handle.write(bytes(0x120))
            env = bc64_env.Environment(False)
            with self.assertRaises(bc64_mem.MemoryAccessError):
                bc64_machine.import_rom(big_rom, env, mem)
            with self.assertRaises(bc64_mem.MemoryAccessError) as ctx:
                mem.write_byte(0x0000, 0x44)
            self.assertTrue(ctx.exception.protected)

    def test_import_rom_and_write_top_kil_bypass_full_64k_protection(self):
        for mode in ("warn", "stop"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                rom_path = os.path.join(tmp, "rom.b81")
                with open(rom_path, "wb") as handle:
                    handle.write(bytes([0x12, 0x34, KIL]))
                env = bc64_env.Environment(False)
                computer = bc64_machine.Bc64(
                    env, False, no_floppy=True, protect_rom=mode, rom_ranges=((0x0000, 0x10000),))
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    bc64_machine.import_rom(rom_path, env, computer.mem)
                    computer.write_top_kil()
                self.assertEqual(err.getvalue(), "")
                self.assertEqual(computer.mem.read_byte(0x0000), 0x12)
                self.assertEqual(computer.mem.read_byte(0xffff), bc818x_isa.TOP_OF_MEMORY_KIL)


class CpuRomProtectionTests(unittest.TestCase):
    def test_off_by_default_allows_rom_write_silently(self):
        computer = make_machine(program_write_byte(0x0010, 0x5a), protect_rom=None)
        halted, out, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual((out, err), ("", ""))
        self.assertEqual(computer.mem.read_byte(0x0010), 0x5a)

    def test_warn_reports_addr_pc_value_and_writes_through_on_both_profiles(self):
        for profile in ("bc64", "bc64+"):
            with self.subTest(profile=profile):
                computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000,
                                        protect_rom="warn", machine=profile)
                halted, out, err = run_capture(computer)
                self.assertTrue(halted)
                self.assertEqual(out, "")
                self.assertEqual(err, "MEM at 1008: write of 0x5a to protected ROM at 0x0010\n")
                self.assertEqual(computer.mem.read_byte(0x0010), 0x5a)
                self.assertEqual(computer.cpu.pc.get(), 0x1008)

    def test_stop_halts_cpu_and_leaves_protected_byte_unchanged_on_both_profiles(self):
        for profile in ("bc64", "bc64+"):
            with self.subTest(profile=profile):
                computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000,
                                        protect_rom="stop", machine=profile)
                with computer.mem.bypass_rom_protection():
                    computer.mem.write_byte(0x0010, 0xaa)
                halted, out, err = run_capture(computer)
                self.assertTrue(halted)
                self.assertTrue(computer.cpu.kill)
                self.assertEqual(out, "")
                self.assertEqual(err, "MEM at 1008: write of 0x5a to protected ROM at 0x0010, CPU stopped\n")
                self.assertEqual(computer.mem.read_byte(0x0010), 0xaa)

    def test_shared_bus_reports_executing_cpu_pc_and_debug_trace(self):
        env = bc64_env.Environment(False)
        mem = bc64_mem.MemBus(env, 0x10000, rom_protect="warn", rom_ranges=((0x0000, 0x0100),))
        code = program_write_byte(0x0010, 0x5a)
        with mem.bypass_rom_protection():
            for offset, byte in enumerate(code):
                mem.write_byte(0x1000 + offset, byte)
        cpu_a = bc818x_cpu.Bc818x(mem, None, True)
        cpu_b = bc818x_cpu.Bc818x(mem, None, True)
        logged_a, logged_b = [], []
        cpu_a.filelog = logged_a.extend
        cpu_b.filelog = logged_b.extend
        cpu_a.pc.set(0x1000)
        cpu_b.pc.set(0x5678)

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cpu_a.run()
        self.assertEqual(err.getvalue(), "MEM at 1008: write of 0x5a to protected ROM at 0x0010\n")
        self.assertIn("MEM at 1008: write of 0x5a to protected ROM at 0x0010\n", logged_a)
        self.assertEqual(logged_b, [])

    def test_concurrent_shared_bus_active_cpu_attribution_is_isolated(self):
        env = bc64_env.Environment(False)
        mem = bc64_mem.MemBus(env, 0x10000, rom_protect="warn", rom_ranges=((0x0000, 0x0100),))
        cpu_a = bc818x_cpu.Bc818x(mem, None, True)
        cpu_b = bc818x_cpu.Bc818x(mem, None, True)
        cpu_a.pc.set(0x1111)
        cpu_b.pc.set(0x2222)
        barrier = threading.Barrier(2)

        def worker(cpu, addr, val):
            with mem.active_cpu(cpu):
                barrier.wait()
                mem.write_byte(addr, val)
                barrier.wait()

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            t1 = threading.Thread(target=worker, args=(cpu_a, 0x0010, 0xaa))
            t2 = threading.Thread(target=worker, args=(cpu_b, 0x0020, 0xbb))
            t1.start()
            t2.start()
            t1.join(timeout=10)
            t2.join(timeout=10)
            # Subsequent host write outside any active_cpu must not inherit either CPU's PC.
            mem.write_byte(0x0030, 0xcc)

        self.assertEqual(cpu_a.mesglog, ["MEM at 1111: write of 0xaa to protected ROM at 0x0010\n"])
        self.assertEqual(cpu_b.mesglog, ["MEM at 2222: write of 0xbb to protected ROM at 0x0020\n"])
        self.assertIn("MEM: write of 0xcc to protected ROM at 0x0030", err.getvalue().splitlines())

    def test_legitimate_bcos_writable_areas_produce_no_warnings_or_stops(self):
        writable_addrs = (0x0034, 0x0035, 0x007a, 0x007b, 0x0d12, 0x0d3a, 0x0d3c, 0x0d3d, 0x6000)
        for mode in ("warn", "stop"):
            for addr in writable_addrs:
                with self.subTest(mode=mode, addr=hex(addr)):
                    computer = make_machine(program_write_byte(addr, 0x33), start=0x2000, protect_rom=mode)
                    halted, out, err = run_capture(computer)
                    self.assertTrue(halted)
                    self.assertEqual((out, err), ("", ""))
                    self.assertEqual(computer.mem.read_byte(addr), 0x33)

    def test_protected_boundaries_catch_adjacent_bytes(self):
        boundary_addrs = (0x0000, 0x0033, 0x0036, 0x0079, 0x007c, 0x0d11)
        for addr in boundary_addrs:
            with self.subTest(addr=hex(addr)):
                computer = make_machine(program_write_byte(addr, 0x77), start=0x2000, protect_rom="stop")
                halted, out, err = run_capture(computer)
                self.assertTrue(halted)
                self.assertEqual(out, "")
                self.assertIn(f"write of 0x77 to protected ROM at 0x{addr:04x}, CPU stopped", err)
                self.assertEqual(computer.mem.read_byte(addr), 0x00)

    def test_stack_instructions_into_protected_rom_stop(self):
        # PSH A with SS:SI = 0x0020 writes tag 0x10 at 0x001f (protected)
        computer = make_machine(bytes([0x11, 0x77, 0x81, KIL]), start=0x2000, protect_rom="stop")
        computer.cpu.ss.set(0x00)
        computer.cpu.si.set(0x20)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 2002: write of 0x10 to protected ROM at 0x001f, CPU stopped\n")
        self.assertEqual(computer.mem.read_byte(0x001f), 0x00)

        # PSH PC (via _PSH) with PC=0x0020 (< 0x100) and SS:SI=0x0015 writes tag at 0x0014
        computer = make_machine(bytes([0x8f, KIL]), start=0x0020, protect_rom="stop")
        computer.cpu.ss.set(0x00)
        computer.cpu.si.set(0x15)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 0020: write of 0x10 to protected ROM at 0x0014, CPU stopped\n")

        # CAL :0x2010 with SS:SI = 0x0020 writes return low byte (0x03) at 0x0020 (protected)
        computer = make_machine(bytes([0xa8, 0x20, 0x10, KIL]), start=0x2000, protect_rom="stop")
        computer.cpu.ss.set(0x00)
        computer.cpu.si.set(0x20)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 2000: write of 0x03 to protected ROM at 0x0020, CPU stopped\n")
        self.assertEqual(computer.mem.read_byte(0x0020), 0x00)

    def test_frame_and_block_stores_are_checked_on_bc64_plus(self):
        # E3 short offset store: mov #[xsxi+0x00], a (writes 0x44 to 0x0010)
        computer = make_machine(bytes([0x11, 0x44, 0xe3, 0x18, 0x00, KIL]), start=0x2000, protect_rom="stop")
        computer.cpu.xs.set(0x00)
        computer.cpu.xi.set(0x10)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 2002: write of 0x44 to protected ROM at 0x0010, CPU stopped\n")
        self.assertEqual(computer.mem.read_byte(0x0010), 0x00)

        # E3 long offset store: mov #[xsxi+0x0010], a (E3 19 00 10, writes 0x45 to 0x0010)
        computer = make_machine(bytes([0x11, 0x45, 0xe3, 0x19, 0x00, 0x10, KIL]), start=0x2000, protect_rom="stop")
        computer.cpu.xs.set(0x00)
        computer.cpu.xi.set(0x00)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 2002: write of 0x45 to protected ROM at 0x0010, CPU stopped\n")
        self.assertEqual(computer.mem.read_byte(0x0010), 0x00)

        # E5 constant store: mov #[xsxi+0x00], 0x66 (E5 00 00 66)
        computer = make_machine(bytes([0xe5, 0x00, 0x00, 0x66, KIL]), start=0x2000, protect_rom="stop")
        computer.cpu.xs.set(0x00)
        computer.cpu.xi.set(0x10)
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 2000: write of 0x66 to protected ROM at 0x0010, CPU stopped\n")
        self.assertEqual(computer.mem.read_byte(0x0010), 0x00)

        # E8 (cpl), E9 (cpr), EA (fil)
        for op_byte, expected_val in ((0xe8, 0xab), (0xe9, 0xab), (0xea, 0x55)):
            with self.subTest(op=hex(op_byte)):
                computer = make_machine(bytes([0x11, 0x55, op_byte, 0x60, KIL]), start=0x2000, protect_rom="stop")
                computer.mem.write_byte(0x3000, 0xab)
                computer.mem.write_byte(0x3002, 0xab)
                computer.cpu.cs.set(0x30)
                computer.cpu.ci.set(0x00)
                computer.cpu.ds.set(0x00)
                computer.cpu.di.set(0x10)
                computer.cpu.es.set(0x00)
                computer.cpu.ei.set(0x03)
                halted, _, err = run_capture(computer)
                self.assertTrue(halted)
                expected_addr = 0x0012 if op_byte == 0xe9 else 0x0010
                self.assertEqual(
                    err, f"MEM at 2002: write of 0x{expected_val:02x} to protected ROM at 0x{expected_addr:04x}, CPU stopped\n")
                self.assertEqual(computer.mem.read_byte(expected_addr), 0x00)
                self.assertEqual((computer.cpu.es.get() << 8) | computer.cpu.ei.get(), 3)

    def test_run_fast_to_traced_and_direct_step_stop_cleanly(self):
        # run_fast_to (stop_at set)
        computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000, protect_rom="stop")
        halted, _, err = run_capture(computer, max_instructions=100, stop_at=0x1008)
        self.assertTrue(halted)
        self.assertTrue(computer.cpu.kill)
        self.assertEqual(err, "MEM at 1008: write of 0x5a to protected ROM at 0x0010, CPU stopped\n")

        # run_traced (debug=True)
        computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000, protect_rom="stop")
        computer.cpu.debug = True
        logged = []
        computer.cpu.filelog = logged.extend
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 1008: write of 0x5a to protected ROM at 0x0010, CPU stopped\n")
        self.assertIn("MEM at 1008: write of 0x5a to protected ROM at 0x0010, CPU stopped\n", logged)

        # Direct run_next_opcode stepping
        computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000, protect_rom="stop")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            computer.cpu.inc_pc(0)
            for _ in range(10):
                if computer.cpu.kill:
                    break
                computer.cpu.run_next_opcode()
        self.assertTrue(computer.cpu.kill)
        self.assertEqual(err.getvalue(), "MEM at 1008: write of 0x5a to protected ROM at 0x0010, CPU stopped\n")

    def test_floppy_dma_into_protected_rom_stop_and_warn(self):
        # Program at 0x2000: configure DMA to 0x0010, read track 0 sector 0
        # 2000: 14 08 | 2002: d4 f1 | 2004: d4 00 | 2006: d4 10 | 2008: d4 f2 | 200a: d4 00 | 200c: d4 00 | 200e: f0
        # During the final `out #ci, 0x00` at 0x200c, PC is on the second byte (0x200d).
        dma_code = bytes([
            0x14, 0x08,  # mov ci, 0x08 (FDD port)
            0xd4, 0xf1,  # out #ci, CMD_CFG
            0xd4, 0x00,  # out #ci, 0x00
            0xd4, 0x10,  # out #ci, 0x10
            0xd4, 0xf2,  # out #ci, CMD_READSECT
            0xd4, 0x00,  # out #ci, track 0
            0xd4, 0x00,  # out #ci, sector 0
            KIL,
        ])
        with tempfile.TemporaryDirectory() as tmp:
            disc = os.path.join(tmp, "a.bdd")
            with open(disc, "wb") as handle:
                handle.write(bytes([0xee] * bc64_io.FloppyDriveV1.SECTOR_SIZE) +
                             bytes(bc64_io.FloppyDriveV1.TRACKS * bc64_io.FloppyDriveV1.SECTORS *
                                   bc64_io.FloppyDriveV1.SECTOR_SIZE - bc64_io.FloppyDriveV1.SECTOR_SIZE))

            # stop mode
            env = bc64_env.ScriptedEnvironment(debug=False, disk_a=disc, input_source=io.BytesIO(b""))
            computer = bc64_machine.Bc64(env, False, no_floppy=False, protect_rom="stop",
                                         rom_ranges=((0x0010, 0x0012),))
            try:
                for offset, byte in enumerate(dma_code):
                    computer.mem.write_byte(0x2000 + offset, byte)
                computer.write_top_kil()
                computer.cpu.pc.set(0x2000)
                halted, _, err = run_capture(computer)
            finally:
                if computer.floppydrive.fileA_handle is not None:
                    env.close_file(computer.floppydrive.fileA_handle)
                env.close()
            self.assertTrue(halted)
            self.assertEqual(err, "MEM at 200d: write of 0xee to protected ROM at 0x0010, CPU stopped\n")
            self.assertEqual(computer.mem.read_byte(0x0010), 0x00)

            # warn mode: warns for both protected bytes (0x0010, 0x0011) with exact PC 200d and writes through.
            env = bc64_env.ScriptedEnvironment(debug=False, disk_a=disc, input_source=io.BytesIO(b""))
            computer = bc64_machine.Bc64(env, False, no_floppy=False, protect_rom="warn",
                                         rom_ranges=((0x0010, 0x0012),))
            try:
                for offset, byte in enumerate(dma_code):
                    computer.mem.write_byte(0x2000 + offset, byte)
                computer.write_top_kil()
                computer.cpu.pc.set(0x2000)
                halted, _, err = run_capture(computer)
            finally:
                if computer.floppydrive.fileA_handle is not None:
                    env.close_file(computer.floppydrive.fileA_handle)
                env.close()
            self.assertTrue(halted)
            self.assertEqual(err.splitlines(), [
                "MEM at 200d: write of 0xee to protected ROM at 0x0010",
                "MEM at 200d: write of 0xee to protected ROM at 0x0011",
            ])
            self.assertEqual(computer.mem.read_byte(0x0010), 0xee)
            self.assertEqual(computer.mem.read_byte(0x0011), 0xee)

    def test_warn_also_logs_to_cpu_debug_trace(self):
        computer = make_machine(program_write_byte(0x0010, 0x5a), start=0x1000, protect_rom="warn")
        computer.cpu.debug = True
        logged = []
        computer.cpu.filelog = logged.extend
        halted, _, err = run_capture(computer)
        self.assertTrue(halted)
        self.assertEqual(err, "MEM at 1008: write of 0x5a to protected ROM at 0x0010\n")
        self.assertIn("MEM at 1008: write of 0x5a to protected ROM at 0x0010\n", logged)


class CliRomProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_bc64_module()

    def parse(self, *args):
        return self.module.parse_args(list(args))

    def test_option_parsing_and_positional_preservation(self):
        self.assertIsNone(self.parse("rom.b81").protect_rom)
        self.assertEqual(self.parse("rom.b81", "--protect-rom").protect_rom, "warn")
        self.assertEqual(self.parse("rom.b81", "--protect-rom=warn").protect_rom, "warn")
        self.assertEqual(self.parse("rom.b81", "--protect-rom=stop").protect_rom, "stop")
        self.assertEqual(self.parse("rom.b81", "--protect-rom", "warn").protect_rom, "warn")
        self.assertEqual(self.parse("rom.b81", "--protect-rom", "stop").protect_rom, "stop")

        # Bare --protect-rom before ROM or before trace word preserves positional args.
        args = self.parse("--protect-rom", "rom.b81")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", None, "warn"))

        args = self.parse("rom.b81", "--protect-rom", "d")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "warn"))

        args = self.parse("rom.b81", "--protect-rom=stop", "d")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "stop"))

        args = self.parse("rom.b81", "d", "--protect-rom")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "warn"))

        args = self.parse("--protect-rom", "stop", "rom.b81", "d")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "stop"))

        # Abbreviated --protect-rom and abbreviated options with values.
        args = self.parse("--protect", "rom.b81")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", None, "warn"))

        args = self.parse("rom.b81", "--protect", "d")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "warn"))

        args = self.parse("rom.b81", "--protect=stop", "d")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", "d", "stop"))

        args = self.parse("--out", "out.txt", "--protect-rom", "rom.b81")
        self.assertEqual((args.output, args.rom, args.protect_rom), ("out.txt", "rom.b81", "warn"))

        args = self.parse("--out=--protect-rom", "rom.b81")
        self.assertEqual((args.output, args.rom, args.protect_rom), ("--protect-rom", "rom.b81", None))

        args = self.parse("--in", "-", "rom.b81", "--protect-rom", "d")
        self.assertEqual((args.input, args.rom, args.trace, args.protect_rom), ("-", "rom.b81", "d", "warn"))

        args = self.parse("--no-fl", "rom.b81", "--protect-rom", "d")
        self.assertEqual((args.no_floppy, args.rom, args.trace, args.protect_rom), (True, "rom.b81", "d", "warn"))

        # Value-taking options (full or abbreviated) missing a value before `--protect-rom`
        # are NOT rewritten to hoist `--protect-rom` and consume a positional (e.g. the ROM path).
        args = self.parse("rom.b81", "--disk-a=--protect-rom")
        self.assertEqual((args.rom, args.disk_a, args.protect_rom), ("rom.b81", "--protect-rom", None))

        for bad in (
            ("--disk-a", "--protect-rom", "rom.b81"),
            ("--disk-a", "--protect-rom=stop", "rom.b81"),
            ("rom.b81", "--disk-a", "--protect-rom"),
            ("--out", "--protect-rom=stop", "rom.b81"),
            ("--out", "--protect-rom", "rom.b81"),
            ("--in", "--protect-rom=stop", "rom.b81"),
            ("--max", "--protect-rom=stop", "rom.b81"),
            ("--disk", "--protect-rom=stop", "rom.b81"),
        ):
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    self.parse(*bad)
                self.assertEqual(raised.exception.code, 2)

        # Preceding -h/--help is not overtaken by a later --protect-rom.
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                self.parse("-h", "--protect-rom=bad")
            self.assertEqual(raised.exception.code, 0)

        args = self.parse("--protect-rom", "--", "rom.b81")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", None, "warn"))

        args = self.parse("--protect-rom=stop", "rom.b81", "--protect-rom")
        self.assertEqual((args.rom, args.trace, args.protect_rom), ("rom.b81", None, "warn"))

        args = self.parse("--", "--protect-rom")
        self.assertEqual((args.rom, args.protect_rom), ("--protect-rom", None))

    def test_bad_mode_is_usage_error(self):
        for bad in (
            ("rom.b81", "--protect-rom=halt"),
            ("rom.b81", "--protect-rom=off"),
            ("rom.b81", "--protect-rom=yes"),
            ("rom.b81", "d", "--protect-rom", "halt"),
        ):
            with self.subTest(bad=bad), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    self.parse(*bad)
                self.assertEqual(raised.exception.code, 2)

    def test_protect_rom_alone_is_not_headless(self):
        with mock.patch.object(self.module, "stdin_is_tty", return_value=True):
            self.assertFalse(self.module.is_headless(self.parse("rom.b81", "--protect-rom=warn")))
            self.assertFalse(self.module.is_headless(self.parse("rom.b81", "--protect-rom=stop")))

    def test_help_lists_protect_rom(self):
        self.assertIn("--protect-rom", self.module.build_parser().format_help())

    def test_abbreviated_output_before_protect_rom_does_not_truncate_rom(self):
        rom_bytes = program_write_byte(0x0020, 0x42)
        with tempfile.TemporaryDirectory(prefix="bc64romabbr") as tmp:
            rom_path = os.path.join(tmp, "keep.rom")
            with open(rom_path, "wb") as handle:
                handle.write(rom_bytes)
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    self.module.main(["bc64.py", "--out", "--protect-rom=stop", rom_path])
            self.assertEqual(raised.exception.code, 2)
            with open(rom_path, "rb") as handle:
                self.assertEqual(handle.read(), rom_bytes)

    def test_cli_end_to_end_off_warn_stop_map_and_bad_map(self):
        rom_bytes = program_write_byte(0x0020, 0x42)
        with tempfile.TemporaryDirectory(prefix="bc64romprot") as tmp:
            rom_path = os.path.join(tmp, "test.rom")
            with open(rom_path, "wb") as handle:
                handle.write(rom_bytes)

            def run_cli(*extra, expect_dump=True):
                dump = os.path.join(tmp, "bc64.dmp")
                if os.path.exists(dump):
                    os.remove(dump)
                res = subprocess.run(
                    [sys.executable, BC64_PY, rom_path, "--no-floppy", *extra],
                    cwd=tmp, input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                mem_dump = None
                if expect_dump:
                    with open(dump, "rb") as handle:
                        mem_dump = handle.read()
                return res, mem_dump

            # Off by default: silent, byte written.
            res, dump = run_cli()
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr, b"")
            self.assertEqual(dump[0x0020], 0x42)

            # Bare --protect-rom defaults to warn: reports and writes through.
            res, dump = run_cli("--protect-rom")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr.decode().splitlines(),
                             ["MEM at 0008: write of 0x42 to protected ROM at 0x0020"])
            self.assertEqual(dump[0x0020], 0x42)

            # --protect-rom=stop: reports, stops cleanly (exit 0), byte unchanged.
            res, dump = run_cli("--protect-rom=stop")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr.decode().splitlines(),
                             ["MEM at 0008: write of 0x42 to protected ROM at 0x0020, CPU stopped"])
            self.assertEqual(dump[0x0020], 0x00)

            # Sibling .map overriding range to [0x0000, 0x0010): 0x0020 is now writable.
            map_path = os.path.join(tmp, "test.map")
            with open(map_path, "w", encoding="utf-8") as handle:
                handle.write("; org 0x0000 end 0x0010\n")
            res, dump = run_cli("--protect-rom=stop")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr, b"")
            self.assertEqual(dump[0x0020], 0x42)

            # Full-64KB blink-style .map (including `0x10000 label __end`): both warn and stop work,
            # and startup write_top_kil() succeeds without crashing or warning.
            with open(map_path, "w", encoding="utf-8") as handle:
                handle.write("; org 0x0000 end 0x10000\n0x0000 label start\n0x10000 label __end\n")
            res, dump = run_cli("--protect-rom=stop")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr.decode().splitlines(),
                             ["MEM at 0008: write of 0x42 to protected ROM at 0x0020, CPU stopped"])
            self.assertEqual(dump[0xffff], bc818x_isa.TOP_OF_MEMORY_KIL)

            res, dump = run_cli("--protect-rom=warn")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr.decode().splitlines(),
                             ["MEM at 0008: write of 0x42 to protected ROM at 0x0020"])
            self.assertEqual(dump[0x0020], 0x42)
            self.assertEqual(dump[0xffff], bc818x_isa.TOP_OF_MEMORY_KIL)

            # Malformed .map: reports offending map path and exits with code 2 (no traceback, no dump).
            with open(map_path, "w", encoding="utf-8") as handle:
                handle.write("; org 0x0100 end 0x0000\n")
            res, _ = run_cli("--protect-rom=stop", expect_dump=False)
            self.assertEqual(res.returncode, 2)
            self.assertIn(map_path, res.stderr.decode())
            self.assertNotIn(b"Traceback", res.stderr)
            self.assertFalse(os.path.exists(os.path.join(tmp, "bc64.dmp")))


if __name__ == "__main__":
    unittest.main()
