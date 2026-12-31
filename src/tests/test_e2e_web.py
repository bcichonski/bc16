"""WebMachine on the booted system: equivalence with the scripted run, hot swap, prompts, rewind guard.

Every disc is a temp copy; the machine is driven in-process (no bc64.py, no bc64.dmp). Marker checks
only, no goldens. The slice sizes are random and the seed is part of every failure message.
"""
import io
import os
import random
import shutil
import tempfile
import unittest

import bc818x_isa
import e2e_harness as h
from bc64 import bc64_env
from bc64 import bc64_machine
from bc64 import bc64_web

BCOS_MAP = os.path.join(os.path.dirname(h.ROM), "bcos.map")
PAGE0_MAP = os.path.join(h.SRC, "build", "bdos128", "bdos7.map")
WORK_DISK = os.path.join(h.SRC, "work.bdd")
BCC_DISK = os.path.join(h.SRC, "bcc.bdd")
RANDOM_SEED = 7
SLICE_SIZES = (1, 2, 3, 7, 100, 1000, 20000, 100000)
MAX_STEPS = 20000
SESSION = b"ls\nb:\ntexted\nq\nexit\n"
CALC_SESSION = b"ls\nb:\ntexted\nq\ncalc\n1+2\nq\nexit\n"


def row(name, ext):
    return ("%-8s.%-3s" % (name, ext)).encode("ascii")


class ScriptedRun(bc64_env.ScriptedEnvironment):
    """The headless layer with the printer bytes kept in memory (no console echo)."""

    def __init__(self, disk_a, disk_b, script):
        super().__init__(False, disk_a, disk_b, None, io.BytesIO(script))
        self.printed = bytearray()

    def log(self, msg):
        pass

    def write_char(self, byte):
        self.printed.append(byte & 0xff)


class RecordingEnvironment(bc64_web.WebEnvironment):
    """Web layer that records get_string calls and the register file at every NeedInput."""

    def __init__(self):
        super().__init__()
        self.machine = None
        self.get_string_calls = []
        self.snapshots = []
        self.before_in = None

    def watch(self, machine):
        """Wire this environment into every device and snapshot the state before each IN."""
        self.machine = machine
        machine.env = self
        comp = machine.computer
        for part in (comp.mem, comp.keyboard, comp.printer, comp.taperecorder,
                     comp.clock, comp.randgen, comp.floppydrive):
            if hasattr(part, "env"):
                part.env = self
        cpu = comp.cpu
        run_next = cpu.run_next_opcode

        def run_next_opcode():
            if cpu.membus.read_byte(cpu.pc.get()) >> 4 == bc818x_isa.OP_IN:
                self.before_in = register_state(cpu)
            return run_next()
        cpu.run_next_opcode = run_next_opcode

    def get_string(self, prompt):
        self.get_string_calls.append(prompt)
        return super().get_string(prompt)

    def get_char(self):
        if not self.keys:
            self.snapshots.append(self.before_in)
        return super().get_char()


def register_state(cpu):
    state = {n: reg.get() for n, reg in cpu.regs.items() if reg is not cpu.pc}
    state["flags"] = {n: reg.get() for n, reg in cpu.f.flags.items()}
    return state


class WebEquivalenceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="e2e_web_")
        self.addCleanup(shutil.rmtree, self.tmp)

    def close_media(self, computer):
        computer.floppydrive.eject("A")
        computer.floppydrive.eject("B")
        computer.taperecorder.eject()

    def copy(self, source, name):
        path = os.path.join(self.tmp, name)
        shutil.copyfile(source, path)
        return path

    def machine(self, disk_a=None, disk_b=None, env=None):
        a = self.copy(h.OS_DISK, "a.bdd") if disk_a is None else disk_a
        b = self.copy(h.UTILS_DISK, "b.bdd") if disk_b is None else disk_b
        readstr_loop, promptbuf = bc64_web.read_map_addresses(BCOS_MAP)
        m = bc64_web.WebMachine(h.ROM, readstr_loop, promptbuf, a, b,
                                random_seed=RANDOM_SEED, machine=h.selected_machine() or bc64_machine.DEFAULT_MACHINE)
        self.addCleanup(self.close_media, m.computer)
        if env is not None:
            env.watch(m)
        return m

    def step(self, m, n, msg):
        """m.step(n); any exception is failed with msg (the seed) in the message."""
        try:
            return m.step(n)
        except Exception as exc:
            self.fail("step(%d) raised %r; %s" % (n, exc, msg))

    def shell_machine(self):
        """A machine that also sees the bc128 shell, which waits in page 0 of bank 7."""
        m = self.machine()
        m.page0_readstr_loop = bc64_web.read_page0_address(PAGE0_MAP)
        return m

    def run_to_wait(self, m, rng, msg=None):
        """Run random slices until the machine waits for a key; returns the output."""
        out = bytearray()
        for _ in range(MAX_STEPS):
            status, data = self.step(m, rng.choice(SLICE_SIZES), msg)
            out += data
            if status == bc64_web.STATUS_WAIT:
                return bytes(out)
            self.assertNotEqual(status, bc64_web.STATUS_HALTED, "halted early; %s" % msg)
        self.fail("no prompt reached; %s" % msg)

    def run_web_session(self, m, script, rng, msg=None):
        """One key per wait until the machine halts; returns all printed bytes."""
        out = bytearray()
        keys = list(script)
        for _ in range(MAX_STEPS):
            status, data = self.step(m, rng.choice(SLICE_SIZES), msg)
            out += data
            if status == bc64_web.STATUS_HALTED:
                return bytes(out)
            if status == bc64_web.STATUS_WAIT:
                self.assertTrue(keys, "machine waits for a key after the script; %s" % msg)
                m.type_keys(bytes([keys.pop(0)]))
        self.fail("session did not finish; %s" % msg)

    def send(self, m, text, rng):
        m.type_keys(text)
        return self.run_to_wait(m, rng)


class WebEquivalenceTests(WebEquivalenceBase):
    def test_scripted_and_sliced_runs_are_identical(self):
        seed = 20261210
        msg = "slice seed %d" % seed
        a1 = self.copy(h.OS_DISK, "a1.bdd")
        b1 = self.copy(h.UTILS_DISK, "b1.bdd")
        env = ScriptedRun(a1, b1, SESSION)
        computer = bc64_machine.Bc64(env, False, False, RANDOM_SEED, h.selected_machine() or bc64_machine.DEFAULT_MACHINE)
        computer.write_top_kil()
        bc64_machine.import_rom(h.ROM, env, computer.mem)
        self.addCleanup(self.close_media, computer)
        self.assertTrue(computer.run(h.DEFAULT_MAX_INSTRUCTIONS))

        a2 = self.copy(h.OS_DISK, "a2.bdd")
        b2 = self.copy(h.UTILS_DISK, "b2.bdd")
        m = self.machine(a2, b2)
        printed = self.run_web_session(m, SESSION, random.Random(seed), msg)

        h.assert_markers(bytes(env.printed), [b"TextEd v1.2", b"Bye!", b"bye!"])
        self.assertEqual(bytes(env.printed), printed, msg)
        self.assertEqual(h.read_bytes(a1), h.read_bytes(a2), msg)
        self.assertEqual(h.read_bytes(b1), h.read_bytes(b2), msg)


class WebHotSwapTests(WebEquivalenceBase):
    def test_swap_discs_without_reset(self):
        rng = random.Random(1)
        m = self.shell_machine()
        boot = self.run_to_wait(m, rng)
        h.assert_markers(boot, [b"bcOS 1.3", b"bDOS 1.5 shell"])
        out = self.send(m, b"ls b:\r", rng)
        h.assert_markers(out, [row("TEXTED", "PRG")])
        outputs = [out]

        m.insert_disc("B", self.copy(WORK_DISK, "work.bdd"))
        out = self.send(m, b"ls -a b:\r", rng)
        h.assert_markers(out, [row("BDOS", "SYS")])
        self.assertNotIn(row("TEXTED", "PRG"), out)
        outputs.append(out)

        m.insert_disc("A", self.copy(BCC_DISK, "bcc.bdd"))
        out = self.send(m, b"ls\r", rng)
        h.assert_markers(out, [row("BCC", "PRG")])
        outputs.append(out)
        # no reset: the boot banner never comes back after the swaps
        for text in outputs:
            self.assertNotIn(b"bcOS 1.3", text)
            self.assertNotIn(b"bDOS 1.5", text)


class WebPromptTests(WebEquivalenceBase):
    def test_at_prompt_states(self):
        rng = random.Random(2)
        m = self.shell_machine()
        self.assertIsNone(m.at_prompt())
        self.run_to_wait(m, rng)
        self.assertEqual(m.at_prompt(), "shell")
        self.send(m, b"ab", rng)
        self.assertEqual(m.at_prompt(), "shell")
        self.send(m, b"\x08\x08", rng)

        m.type_keys(b"ls\r")
        # run until READSTR has returned to the shell: the ls itself is running
        cpu = m.computer.cpu
        readstr_end = m.page0_readstr_loop + 0x80
        started = False
        for _ in range(MAX_STEPS):
            status, _ = m.step(1)
            self.assertEqual(status, bc64_web.STATUS_RUNNING)
            pc = cpu.pc.get()
            if pc < m.page0_readstr_loop - 3 or pc >= readstr_end:
                started = True
                break
        self.assertTrue(started)
        status, _ = m.step(50)
        self.assertEqual(status, bc64_web.STATUS_RUNNING)
        self.assertIsNone(m.at_prompt())
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_disc("B", None)
        self.run_to_wait(m, rng)
        self.assertEqual(m.at_prompt(), "shell")

        self.send(m, b"b:\r", rng)
        out = self.send(m, b"texted\r", rng)
        h.assert_markers(out, [b"TextEd v1.2"])
        self.assertIsNone(m.at_prompt())
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_disc("A", None)
        self.send(m, b"q\r", rng)
        self.assertEqual(m.at_prompt(), "shell")

        out = self.send(m, b"calc\r", rng)
        h.assert_markers(out, [b"calc v1.1"])
        self.assertIsNone(m.at_prompt())
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_tape(None)
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_disc("A", None)
        self.send(m, b"q\r", rng)
        self.assertEqual(m.at_prompt(), "shell")

        self.send(m, b"bcos\r", rng)
        self.assertEqual(m.at_prompt(), "monitor")
        m.insert_disc("B", None)


class WebRewindGuardTests(WebEquivalenceBase):
    def test_only_the_keyboard_defers_and_state_is_untouched(self):
        seed = 424242
        rng = random.Random(seed)
        env = RecordingEnvironment()
        m = self.machine(env=env)
        cpu = m.computer.cpu
        keys = list(CALC_SESSION)
        waits = 0
        for _ in range(MAX_STEPS):
            status, _ = self.step(m, rng.choice(SLICE_SIZES),
                                  "wait %d, slice seed %d" % (waits, seed))
            if status == bc64_web.STATUS_HALTED:
                break
            if status == bc64_web.STATUS_WAIT:
                waits += 1
                msg = "wait %d, slice seed %d" % (waits, seed)
                mem = cpu.membus
                pc = cpu.pc.get()
                self.assertEqual(mem.read_byte(pc) >> 4, bc818x_isa.OP_IN, msg)
                port = mem.read_byte((pc + 1) & 0xffff) & 0xf
                if mem.read_byte(pc) & bc818x_isa.IN_REGISTER == bc818x_isa.IN_REGISTER:
                    port = cpu.regs[port].get()
                self.assertEqual(port, 0, msg)
                self.assertEqual(register_state(cpu), env.snapshots[-1], msg)
                self.assertIsNotNone(env.snapshots[-1], msg)
                self.assertTrue(keys, msg)
                m.type_keys(bytes([keys.pop(0)]))
        else:
            self.fail("session did not finish, slice seed %d" % seed)
        self.assertEqual(env.get_string_calls, [])
        self.assertGreater(waits, len(CALC_SESSION) // 2)
        self.assertEqual(keys, [])


class WebInspectTests(WebEquivalenceBase):
    def test_step_at_shell_prompt_and_run_back_to_keyboard_in(self):
        m = self.shell_machine()
        boot = self.run_to_wait(m, random.Random(RANDOM_SEED))
        self.assertTrue(boot.endswith(b"A>"))
        self.assertEqual(m.at_prompt(), "shell")
        readstr_loop = m.page0_readstr_loop
        prompt = m.inspect_cpu()
        self.assertEqual(prompt["registers"]["pc"], readstr_loop)
        self.assertEqual(prompt["instruction"], {
            "address": readstr_loop, "bytes": [0xc0, 0x10],
            "text": "in a, #0x0", "decoded": True,
        })

        m.type_keys(b"l")
        self.assertEqual(m.step(1)[0], bc64_web.STATUS_RUNNING)
        after = m.inspect_cpu()
        self.assertEqual(after["registers"]["a"], ord("l"))
        self.assertEqual(after["registers"]["pc"], readstr_loop + len(prompt["instruction"]["bytes"]))
        self.assertEqual(after["instruction"]["text"], "mov cs, a")

        status, _ = m.step(MAX_STEPS, stop_at=readstr_loop)
        self.assertEqual(status, bc64_web.STATUS_STOPPED)
        stopped = m.inspect_cpu()
        self.assertEqual(stopped["registers"]["pc"], readstr_loop)
        self.assertEqual(stopped["instruction"], prompt["instruction"])
        self.assertEqual(m.step(1)[0], bc64_web.STATUS_WAIT)


if __name__ == "__main__":
    unittest.main()
