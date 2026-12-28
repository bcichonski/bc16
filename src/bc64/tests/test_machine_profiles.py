"""Machine profiles, --machine and the run's instruction count (#299, T3)."""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import bc818x_isa
from bc64 import bc64_env
from bc64 import bc64_machine

SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BC64_PY = os.path.join(SRC, "bc64.py")

KIL = bytes([0xf0])
ENDLESS_LOOP = bytes([0x6c, 0x0a])
# prints "Hi" and halts: 11 instructions? counted below from the run itself
PRINT_HI = bytes([0x15, 0x01, 0x11, 0x48, 0xd8, 0x51, 0x11, 0x69, 0xd8, 0x51, 0xf0])
# read a key and echo it, forever
ECHO = bytes([0x15, 0x01, 0xc0, 0x10, 0xd8, 0x51, 0x6c, 0x02])


def load_bc64_module():
    spec = importlib.util.spec_from_file_location("bc64_script_profiles", BC64_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_machine(rom, **kwargs):
    env = bc64_env.ScriptedEnvironment(debug=False, input_source=io.BytesIO(b""))
    machine = bc64_machine.Bc64(env, False, True, **kwargs)
    for address, value in enumerate(rom):
        machine.mem.write_byte(address, value)
    machine.write_top_kil()
    return machine


class ProfileTests(unittest.TestCase):
    def test_default_profile_is_bc64_plus_with_bc8186_cpu(self):
        machine = make_machine(KIL)
        self.assertEqual(machine.profile.name, "bc64+")
        self.assertEqual(machine.cpu.cpu_name, bc818x_isa.CPU_BC8186)

    def test_bc64_has_bc8183_cpu(self):
        machine = make_machine(KIL, machine="bc64")
        self.assertEqual(machine.profile.name, "bc64")
        self.assertEqual(machine.cpu.cpu_name, bc818x_isa.CPU_BC8183)

    def test_bc64_plus_has_bc8186_cpu(self):
        machine = make_machine(KIL, machine="bc64+")
        self.assertEqual(machine.profile.name, "bc64+")
        self.assertEqual(machine.cpu.cpu_name, bc818x_isa.CPU_BC8186)

    def test_unknown_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            make_machine(KIL, machine="bc128")

    def test_positional_construction_still_works(self):
        env = bc64_env.ScriptedEnvironment(debug=False, input_source=io.BytesIO(b""))
        machine = bc64_machine.Bc64(env, False, True, 7)
        self.assertEqual(machine.profile.name, "bc64+")


class InstructionCountTests(unittest.TestCase):
    def test_count_after_halt(self):
        machine = make_machine(PRINT_HI)
        self.assertTrue(machine.run(1000))
        # DI=1, A=H, out, A=i, out, KIL: KIL itself is executed too
        self.assertEqual(machine.instructions_executed, 6)

    def test_count_after_limit_stop(self):
        machine = make_machine(ENDLESS_LOOP)
        self.assertFalse(machine.run(25))
        self.assertEqual(machine.instructions_executed, 25)

    def test_count_after_end_of_input(self):
        machine = make_machine(ECHO)
        with self.assertRaises(bc64_env.EndOfInput):
            machine.run(1000)
        # DI=1 first, then the key read raises: only the instructions before it are counted
        self.assertEqual(machine.instructions_executed, 1)

    def test_count_is_per_run(self):
        machine = make_machine(ENDLESS_LOOP)
        machine.run(5)
        machine.run(7)
        self.assertEqual(machine.instructions_executed, 7)


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_bc64_module()

    def parse(self, *args):
        return self.module.build_parser().parse_args(list(args))

    def test_default_and_both_names(self):
        self.assertEqual(self.parse().machine, "bc64+")
        self.assertEqual(self.parse("--machine", "bc64").machine, "bc64")
        self.assertEqual(self.parse("--machine", "bc64+").machine, "bc64+")

    def test_choices_come_from_the_profile_table(self):
        for name in bc64_machine.MACHINES:
            self.assertEqual(self.parse("--machine", name).machine, name)

    def test_bad_name_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            self.parse("--machine", "bc128")
        self.assertEqual(ctx.exception.code, 2)

    def test_machine_alone_is_not_headless(self):
        args = self.parse("--machine", "bc64+")
        original = self.module.stdin_is_tty
        self.module.stdin_is_tty = lambda: True
        try:
            self.assertFalse(self.module.is_headless(args))
        finally:
            self.module.stdin_is_tty = original

    def test_help_lists_machine(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            self.parse("--help")
        self.assertIn("--machine", out.getvalue())


class RunIdentityTests(unittest.TestCase):
    def run_cli(self, rom_bytes, *extra):
        tmp = tempfile.mkdtemp()
        try:
            rom = os.path.join(tmp, "rom.b81")
            with open(rom, "wb") as f:
                f.write(rom_bytes)
            out = os.path.join(tmp, "out.txt")
            proc = subprocess.run([sys.executable, BC64_PY, rom, "--no-floppy", "--output", out, *extra],
                                  cwd=tmp, input=b"", capture_output=True, timeout=60)
            with open(out, "rb") as f:
                printed = f.read()
            with open(os.path.join(tmp, "bc64.dmp"), "rb") as f:
                dump = f.read()
            return proc.returncode, printed, dump
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_same_output_and_memory_on_both_profiles(self):
        a = self.run_cli(PRINT_HI, "--machine", "bc64")
        b = self.run_cli(PRINT_HI, "--machine", "bc64+")
        self.assertEqual(a[0], 0)
        self.assertEqual(a[1], b"Hi")
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
