"""CPU digest checks on synthetic programs only. No build required."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS / 'measurements'))
sys.path.insert(0, str(SCRIPTS.parent / 'src'))
import bc818x_isa as isa
import cpu_digest as digest


def run_tool(*args):
    return subprocess.run([sys.executable, '-B', digest.__file__, *args],
                          capture_output=True, text=True, timeout=60)


class DigestTests(unittest.TestCase):
    def test_build_check_uses_selected_harness_rom_even_with_old_rom_present(self):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root) / 'src'
            rom = src / 'bc81asmc/bcOS/bcos_v42_5_7.b81'
            rom.parent.mkdir(parents=True)
            rom.with_name('bcos_v41_0_0.b81').touch()
            (src / 'tests').mkdir()
            (src / 'tests/e2e_harness.py').write_text(f'ROM = {str(rom)!r}\n')
            for disc in ('os.bdd', 'utils.bdd', 'bcc.bdd', 'work.bdd'):
                (src / disc).touch()
            self.assertEqual([str(rom.relative_to(src))], digest.missing_session_files(src))
            rom.touch()
            self.assertEqual([], digest.missing_session_files(src))

    def test_unbuilt_tree_warns_only_for_implicit_sessions(self):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root) / 'src'
            (src / 'bc64').mkdir(parents=True)
            (src / 'bc64/bc818x_cpu.py').touch()
            (src / 'bc818x_isa.py').touch()
            (src / 'tests').mkdir()
            rom = src / 'bc81asmc/bcOS/bcos_v99_0_0.b81'
            (src / 'tests/e2e_harness.py').write_text(f'ROM = {str(rom)!r}\n')
            args = ('--root', root, '--programs', '0')
            result = run_tool(*args)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual('', result.stdout)
            self.assertIn('Skipping sessions', result.stderr)
            for name in (rom.name, 'os.bdd', 'utils.bdd', 'bcc.bdd', 'work.bdd'):
                self.assertIn(name, result.stderr)
            quiet = run_tool(*args, '--no-sessions')
            self.assertEqual(0, quiet.returncode, quiet.stderr)
            self.assertEqual('', quiet.stderr)
            self.assertEqual('', quiet.stdout)

    def test_seed_repeats_in_order_and_replays_one_line(self):
        args = ('--seed', '734', '--no-sessions', '--programs', '150')
        first = run_tool(*args)
        second = run_tool(*args)
        self.assertEqual(0, first.returncode, first.stderr)
        self.assertEqual(0, second.returncode, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        lines = first.stdout.splitlines()
        self.assertEqual(list(range(150)), [int(line.split()[0]) for line in lines])
        replay = run_tool(*args, '--steps', '4')
        self.assertEqual(0, replay.returncode, replay.stderr)
        self.assertEqual(lines[4], replay.stdout.splitlines()[0])
        self.assertIn("('step', 1,", replay.stdout)
        self.assertIn("('slice',", replay.stdout)

    def test_one_transient_register_change_alters_line(self):
        program = digest.generate(12, 0)
        program.code = bytes.fromhex('00 14 42 f0')  # nop, mov ci, 42, kil
        program.trace = False
        program.slices = [3, digest.BUDGET - 3]
        expected = digest.program_line(program)
        original = digest.machine

        def stub_machine(program, events):
            m = original(program, events)
            step = m.cpu.run_next_opcode

            def changed_step():
                step()
                if m.cpu.pc.get() == 1:
                    m.cpu.ci.inc(1)  # overwritten on the next step
            m.cpu.run_next_opcode = changed_step
            return m

        with patch.object(digest, 'machine', stub_machine):
            self.assertNotEqual(expected, digest.program_line(program))

    def test_every_form_starts_a_program_on_each_supported_cpu_and_bus(self):
        seen = {}
        for n in range(4 * (len(isa.FORMS) + len(digest.PREFIXES) + 1)):
            program = digest.generate(91, n)
            form = isa.form_for_bytes(program.code)
            if form:
                seen.setdefault((program.cpu, program.size), set()).add(form.key)
        for cpu in isa.CPU_NAMES:
            expected = {f.key for f in isa.FORMS if f.cpu in isa.cpu_features(cpu)}
            for size in digest.SIZES:
                self.assertFalse(expected - seen[cpu, size], (cpu, size, expected - seen[cpu, size]))

    def test_port_events_trace_and_interrupted_slice_count(self):
        program = digest.generate(7, 0)
        program.code = bytes.fromhex('c0 11 14 01 d8 41 c0 10')
        program.trace = True
        events = []
        digest.execute(digest.machine(program, events), [9], events)
        self.assertIn(('in', 1, 1), events)
        self.assertIn(('out', 5, 1, 0xa5), events)
        self.assertIn(('in', 7, 0), events)
        self.assertIn(('exception', 'NeedInput', ()), events)
        self.assertTrue(any(event[:3] == ('slice', 9, 3) for event in events))
        self.assertTrue(any(event[0] == 'trace' and event[1] for event in events))

    def test_store_over_next_opcode_depends_on_slice_boundary(self):
        program = digest.generate(1, 0)
        program.code = bytes.fromhex(digest.SELF_MODIFY)
        for limits, expected in ((None, 0xf1), ([4, 3], 0xf0), ([7], 0xf1)):
            events = []
            machine = digest.machine(program, events)
            digest.execute(machine, limits, events)
            self.assertEqual(expected, machine.cpu.a.get())

    def test_missing_tree_and_requested_unbuilt_sessions(self):
        with tempfile.TemporaryDirectory() as root:
            result = run_tool('--root', root)
            self.assertNotEqual(0, result.returncode)
            self.assertIn('missing emulator tree', result.stderr)
            src = Path(root) / 'src'
            (src / 'bc64').mkdir(parents=True)
            (src / 'bc64/bc818x_cpu.py').touch()
            (src / 'bc818x_isa.py').touch()
            result = run_tool('--root', root, '--sessions')
            self.assertNotEqual(0, result.returncode)
            self.assertIn('unbuilt tree', result.stderr)
            self.assertIn('os.bdd', result.stderr)
