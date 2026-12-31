import random
import unittest
from bc64 import bc64_env
from bc64 import bc64_web
from bc64.bc64_web import WebMachine, WebEnvironment, NeedInput

# opcodes: IN a,#0 = C0 10 ; IN r,r2 = C8 (r<<4|r2) ; KIL = F0 ; NOP = 00
# register numbers are taken from the CPU, not hard-coded
# synthetic addresses, different from the real bcos.map values
LOOP = 0x0123
BUF = 0x0456


def make(program, at=0):
    m = WebMachine(None, LOOP, BUF)
    for i, b in enumerate(program):
        m.computer.mem.write_byte(at + i, b)
    return m


def all_regs(cpu):
    return {n: r.get() for n, r in cpu.regs.items()}


def regs_but_pc(cpu):
    regs = all_regs(cpu)
    del regs[cpu.PC]  # keyed by register number
    return regs


def run_to_wait(m, n=1000):
    return m.step(n)


class StepTests(unittest.TestCase):
    def test_wait_on_immediate_in_with_pc_on_the_in(self):
        m = make([0x00, 0xc0, 0x10, 0xf0])
        status, out = m.step(100)
        self.assertEqual(status, "wait")
        self.assertEqual(m.computer.cpu.pc.get(), 1)
        m.type_keys(b"x")
        status, _ = m.step(100)
        self.assertEqual(status, "halted")
        self.assertEqual(m.computer.cpu.a.get(), ord("x"))

    def test_registers_other_than_pc_unchanged_on_wait(self):
        m = make([0xc0, 0x10, 0xf0])
        cpu = m.computer.cpu
        cpu.a.set(0x55)
        cpu.di.set(0x12)
        before = (cpu.a.get(), cpu.f.get(), cpu.ss.get(), cpu.si.get(),
                  cpu.ds.get(), cpu.di.get(), cpu.cs.get(), cpu.ci.get())
        self.assertEqual(m.step(10)[0], "wait")
        after = (cpu.a.get(), cpu.f.get(), cpu.ss.get(), cpu.si.get(),
                 cpu.ds.get(), cpu.di.get(), cpu.cs.get(), cpu.ci.get())
        self.assertEqual(before, after)
        self.assertEqual(cpu.pc.get(), 0)

    def _register_form(self, port_reg):
        cpu = None
        m = make([0x00])
        cpu = m.computer.cpu
        # IN a, <port_reg> : C8 (a<<4 | port_reg)
        a = cpu.A
        m.computer.mem.write_byte(0, 0xc8)
        m.computer.mem.write_byte(1, (a << 4) | port_reg)
        m.computer.mem.write_byte(2, 0xf0)
        return m

    def test_wait_on_register_form(self):
        m = self._register_form(0)  # port register chosen below
        cpu = m.computer.cpu
        # use DI (holds 0) as the port register
        m.computer.mem.write_byte(1, (cpu.A << 4) | cpu.DI)
        cpu.di.set(0)
        cpu.ci.set(0x34)
        cpu.ss.set(0x80)
        cpu.si.set(0x10)
        cpu.ds.set(0x21)
        cpu.cs.set(0x22)
        cpu.f.set(0x05)
        cpu.a.set(0x66)
        before = regs_but_pc(cpu)
        self.assertEqual(m.step(10)[0], "wait")
        self.assertEqual(regs_but_pc(cpu), before)
        self.assertEqual(cpu.pc.get(), 0)
        m.type_keys(b"k")
        self.assertEqual(m.step(10)[0], "halted")
        self.assertEqual(cpu.a.get(), ord("k"))

    def test_register_form_with_pc_as_port_register(self):
        # IN a,pc at 0xffff: the IN sees the advanced (wrapped) PC = 0 as its
        # port, so the guard must use that value, not the rewound PC
        m = make([0x00])
        cpu = m.computer.cpu
        mem = m.computer.mem
        mem.write_byte(0xffff, 0xc8)
        mem.write_byte(0x0000, (cpu.A << 4) | cpu.PC)
        cpu.pc.set(0xffff)
        cpu.a.set(0x77)
        cpu.ci.set(0x34)
        cpu.di.set(0x56)
        cpu.ds.set(0x21)
        cpu.f.set(0x05)
        before = regs_but_pc(cpu)
        self.assertEqual(m.step(10)[0], "wait")
        self.assertEqual(regs_but_pc(cpu), before)
        self.assertEqual(cpu.pc.get(), 0xffff)
        m.type_keys(b"q")
        m.step(1)
        self.assertEqual(cpu.a.get(), ord("q"))

    def test_guard_raises_for_other_port(self):
        class Fake:
            io_port = 3
            def read_byte(self):
                raise NeedInput()
            def write_byte(self, b):
                pass
        m = make([0xc0, 0x13, 0xf0])
        m.computer.io.add_device(Fake())
        with self.assertRaises(RuntimeError):
            m.step(10)

    def test_output_drained_per_slice(self):
        # out #1 style: use the printer through OUT immediate: build with register
        m = make([0xf0])
        m.env.write_char(ord("A"))
        self.assertEqual(m.step(1)[1], b"A")
        self.assertEqual(m.step(1)[1], b"")

    def test_halted_on_kil_and_sticky(self):
        m = make([0xf0])
        self.assertEqual(m.step(5)[0], "halted")
        self.assertEqual(m.step(5), ("halted", b""))

    def test_halted_on_empty_stack_ret(self):
        from bc818x_isa import OP_RET
        m = make([OP_RET << 4])
        self.assertEqual(m.step(5)[0], "halted")
        self.assertEqual(m.step(5)[0], "halted")

    def test_running_when_slice_limit_hit(self):
        m = make([0x00] * 20)
        self.assertEqual(m.step(3)[0], "running")

    def test_n_below_one_is_value_error(self):
        m = make([0xf0])
        with self.assertRaises(ValueError):
            m.step(0)

    def test_slice_size_independent(self):
        # prints one letter, then reads one key, three times
        prog = []
        for ch in b"ABC":
            prog += [0xd4, ch, 0xc0, 0x10]
        prog += [0xf0]

        def session(size):
            m = make(prog)
            cpu = m.computer.cpu
            cpu.ci.set(1)  # printer port
            printed = bytearray()
            for ch in b"abc":
                for _ in range(10000):
                    status, out = m.step(size)
                    printed += out
                    self.assertNotEqual(status, "halted")
                    if status == "wait":
                        break
                else:
                    self.fail("no keyboard wait within 10000 slices")
                m.type_keys(bytes([ch]))
            for _ in range(10000):
                status, out = m.step(size)
                printed += out
                if status == "halted":
                    break
            else:
                self.fail("machine did not halt within 10000 slices")
            return bytes(printed), all_regs(cpu)
        printed, regs = session(1)
        self.assertEqual(printed, b"ABC")
        self.assertEqual((printed, regs), session(1000))
        self.assertEqual((printed, regs), session(3))

    def test_failed_slice_clears_the_previous_wait(self):
        m = at_loop(SHELL)
        self.assertEqual(m.at_prompt(), "shell")

        def boom(n):
            raise ValueError("boom")
        m.computer.run = boom
        with self.assertRaises(ValueError):
            m.step(1)
        self.assertIsNone(m.at_prompt())

    def test_rejected_step_clears_the_wait_and_blocks_media(self):
        m = at_loop(SHELL)
        self.assertEqual(m.at_prompt(), "shell")
        with self.assertRaises(ValueError):
            m.step(0)
        self.assertIsNone(m.at_prompt())
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_disc('A', "x.bdd")
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_tape("x.tap")

    def test_exception_propagates_and_keeps_output(self):
        m = make([0xf0])
        m.env.write_char(ord("Z"))
        orig = m.computer.run

        def boom(n):
            raise ValueError("boom")
        m.computer.run = boom
        with self.assertRaises(ValueError):
            m.step(1)
        self.assertEqual(m.drain(), b"Z")
        m.computer.run = orig

    def test_get_string_never_called_and_need_input_is_quiet(self):
        import io
        import contextlib
        m = make([0xc0, 0x10, 0xf0])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(m.step(10)[0], "wait")
        self.assertNotIn("exception at", buf.getvalue())
        self.assertFalse(WebEnvironment.media_prompts)

    def test_host_mode_floppy_access_avoids_get_string(self):
        # select drive A (empty), read track 0 sector 0, then wait for a key;
        # get_string raises AssertionError if the floppy ever prompts
        m = make([0xd5, 0xfa, 0xd5, 0xf2, 0xd5, 0x00, 0xd5, 0x00,
                  0xc0, 0x10, 0xf0])
        m.computer.cpu.di.set(8)  # floppy port
        self.assertEqual(m.step(100)[0], "wait")
        drive = m.computer.floppydrive
        self.assertEqual(drive.state, drive.STATE_READ_FAILURE)
        with self.assertRaises(AssertionError):
            WebEnvironment().get_string("Disk A name:")

    def test_need_input_is_base_exception(self):
        self.assertTrue(issubclass(NeedInput, BaseException))
        self.assertFalse(issubclass(NeedInput, Exception))

    def test_constructor_requires_addresses(self):
        with self.assertRaises(ValueError):
            WebMachine(None, None, None)


SHELL = bc64_web.BDIO_CMDPROMPTADDR


def at_loop(buf, status_steps=True, tag=None, pc=LOOP, depth=0x9000):
    """A machine parked at a READSTR-shaped IN: three pushes (DS, DI, CI) then IN a,#0."""
    m = make([0xc0, 0x10], at=LOOP)
    cpu = m.computer.cpu
    cpu.ss.set(depth >> 8)
    cpu.si.set(depth & 0xff)
    cpu._PSH(buf >> 8)
    cpu._PSH(buf & 0xff)
    cpu._PSH(0x12)
    sp = (cpu.ss.get() << 8) | cpu.si.get()
    if tag is not None:
        m.computer.mem.write_byte(sp + tag, 0x00)
    cpu.pc.set(pc)
    if pc != LOOP:
        m.computer.mem.write_byte(pc, 0xc0)
        m.computer.mem.write_byte(pc + 1, 0x10)
    if status_steps:
        assert m.step(10)[0] == "wait"
    return m


class AtPromptTests(unittest.TestCase):
    def test_shell(self):
        self.assertEqual(at_loop(SHELL).at_prompt(), "shell")

    def test_shell_after_keys_consumed(self):
        # a READSTR-like loop: IN a,#0 ; INC DS:DI ; MOV a,1 ; JMR NZ,loop
        m = at_loop(SHELL)
        cpu = m.computer.cpu
        loop = [0xc0, 0x10, 0x5f, 0xad, 0x90, 0x11, 0x01, 0x74, 0x87]
        for i, b in enumerate(loop):
            m.computer.mem.write_byte(LOOP + i, b)
        cpu.ds.set(SHELL >> 8)
        cpu.di.set(SHELL & 0xff)
        m.type_keys(b"ab")
        status, _ = m.step(1000)  # consumes both keys, then waits again
        self.assertEqual(status, "wait")
        self.assertEqual(cpu.pc.get(), LOOP)
        self.assertEqual((cpu.ds.get() << 8) | cpu.di.get(), SHELL + 2)
        self.assertEqual(m.at_prompt(), "shell")

    def test_monitor(self):
        self.assertEqual(at_loop(BUF).at_prompt(), "monitor")

    def test_other_buffer_is_none(self):
        self.assertIsNone(at_loop(0xa010).at_prompt())

    def test_not_waiting_is_none(self):
        m = make([0xc0, 0x10])
        self.assertIsNone(m.at_prompt())      # before the first step
        m = make([0x00] * 10)
        self.assertEqual(m.step(2)[0], "running")
        self.assertIsNone(m.at_prompt())
        m = make([0xf0])
        self.assertEqual(m.step(2)[0], "halted")
        self.assertIsNone(m.at_prompt())

    def test_a_later_step_clears_the_wait(self):
        m = at_loop(SHELL)
        m.type_keys(b"x")
        m.step(1)
        self.assertIsNone(m.at_prompt())

    def test_pc_elsewhere_is_none(self):
        self.assertIsNone(at_loop(SHELL, pc=LOOP + 0x10).at_prompt())

    def test_damaged_frame_tags_are_none(self):
        for tag in (3, 5):
            with self.subTest(tag=tag):
                self.assertIsNone(at_loop(SHELL, tag=tag).at_prompt())

    def test_stack_near_end_of_memory_is_none(self):
        m = at_loop(SHELL)
        m.computer.cpu.ss.set(0xff)
        m.computer.cpu.si.set(0xfc)
        self.assertIsNone(m.at_prompt())


class Page0PromptTests(unittest.TestCase):
    PAGE0 = 0x00dc
    SHELL128 = bc64_web.BDOS128_CMDPROMPTADDR

    def waiting(self, buf, pc, page0=PAGE0):
        m = at_loop(buf, status_steps=False, pc=pc)
        m.page0_readstr_loop = page0
        self.assertEqual(m.step(10)[0], "wait")
        return m

    def test_both_pairs_are_seen(self):
        self.assertEqual(self.waiting(self.SHELL128, self.PAGE0).at_prompt(), "shell")
        self.assertEqual(self.waiting(SHELL, LOOP).at_prompt(), "shell")
        self.assertEqual(self.waiting(BUF, LOOP).at_prompt(), "monitor")

    def test_pairs_are_not_mixed(self):
        self.assertIsNone(self.waiting(self.SHELL128, LOOP).at_prompt())
        self.assertIsNone(self.waiting(SHELL, self.PAGE0).at_prompt())
        self.assertIsNone(self.waiting(BUF, self.PAGE0).at_prompt())

    def test_without_the_page0_address_the_bc128_shell_is_not_seen(self):
        self.assertIsNone(self.waiting(self.SHELL128, self.PAGE0, page0=None).at_prompt())

    def test_constructor_takes_the_page0_address(self):
        m = WebMachine(readstr_loop=0x100, promptbuf=0x200, page0_readstr_loop=self.PAGE0)
        self.assertEqual(m.page0_readstr_loop, self.PAGE0)


class MediaTests(unittest.TestCase):
    def test_insert_refused_outside_a_prompt(self):
        m = make([0x00] * 4)
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_disc('A', "x.bdd")
        with self.assertRaises(bc64_web.MediaNotAllowed):
            m.insert_tape("x.tap")
        self.assertTrue(issubclass(bc64_web.MediaNotAllowed, RuntimeError))
        self.assertIsNone(m.computer.floppydrive.fileA_name)

    def test_insert_and_eject_at_a_prompt(self):
        m = at_loop(SHELL)
        m.insert_disc('B', "work.bdd")
        self.assertEqual(m.computer.floppydrive.fileB_name, "work.bdd")
        m.insert_disc('B', None)
        self.assertIsNone(m.computer.floppydrive.fileB_name)
        m.insert_tape("t.tap")
        self.assertEqual(m.computer.taperecorder.cassette, "t.tap")
        m.insert_tape(None)
        self.assertIsNone(m.computer.taperecorder.cassette)
        with self.assertRaises(ValueError):
            m.insert_disc('C', "x")

    def test_power_on_media_need_no_prompt(self):
        m = WebMachine(None, LOOP, BUF, disk_a="a.bdd", disk_b="b.bdd", tape="t")
        self.assertEqual(m.computer.floppydrive.fileA_name, "a.bdd")
        self.assertEqual(m.computer.floppydrive.fileB_name, "b.bdd")


class MapReaderTests(unittest.TestCase):
    SAMPLE = ("; bc81asmc map bcos_v1_2_0.b81 (linked by blink)\n"
              "; org 0x0000 end 0x0d39\n"
              "0x0008 label os_metacall\n"
              "0x042e label readstr_loop\n"
              "0x0d13 label var_promptbuf\n")

    def _write(self, text):
        import os
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        path = os.path.join(d, "bcos.map")
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_reads_both_addresses(self):
        self.assertEqual(
            bc64_web.read_map_addresses(self._write(self.SAMPLE)), (0x042e, 0x0d13))

    def test_missing_label_is_named(self):
        text = self.SAMPLE.replace("readstr_loop", "other")
        with self.assertRaises(ValueError) as cm:
            bc64_web.read_map_addresses(self._write(text))
        self.assertIn("readstr_loop", str(cm.exception))
        text = self.SAMPLE.replace("var_promptbuf", "other")
        with self.assertRaises(ValueError) as cm:
            bc64_web.read_map_addresses(self._write(text))
        self.assertIn("var_promptbuf", str(cm.exception))


class Page0MapReaderTests(unittest.TestCase):
    def read(self, text):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bdos7.map")
            with open(path, "w") as f:
                f.write(text)
            return bc64_web.read_page0_address(path)

    def test_address_and_missing_label(self):
        self.assertEqual(self.read("0x00dc label readstr_loop\n"), 0x00dc)
        with self.assertRaisesRegex(ValueError, "readstr_loop.*bdos7.map"):
            self.read("0x00dc label other\n")


class KeyMapTests(unittest.TestCase):
    def keys(self, *chunks):
        m = make([0xf0])
        for c in chunks:
            m.type_keys(c)
        return bytes(m.env.keys)

    def test_printable_unchanged(self):
        self.assertEqual(self.keys(b"Hello, World~ "), b"Hello, World~ ")

    def test_enter_variants(self):
        self.assertEqual(self.keys(b"\r"), b"\r")
        self.assertEqual(self.keys(b"\n"), b"\r")
        self.assertEqual(self.keys(b"\r\n"), b"\r")
        self.assertEqual(self.keys(b"\r", b"\n"), b"\r")
        self.assertEqual(self.keys(b"\r\r"), b"\r\r")
        self.assertEqual(self.keys(b"\n\n"), b"\r\r")

    def test_backspace_and_tab(self):
        self.assertEqual(self.keys(b"\x7f\x08"), b"\x08\x08")
        self.assertEqual(self.keys(b"a\tb"), b"a\tb")

    def test_escape_sequences_dropped(self):
        self.assertEqual(self.keys(b"a\x1b[Ab"), b"ab")
        self.assertEqual(self.keys(b"a\x1b[15~b"), b"ab")
        self.assertEqual(self.keys(b"a\x1bOPb"), b"ab")
        self.assertEqual(self.keys(b"a\x1b]0;title\x07b"), b"ab")
        self.assertEqual(self.keys(b"a\x1bPdata\x1b\\b"), b"ab")
        self.assertEqual(self.keys(b"a\x1bxb"), b"ab")  # Alt+x
        self.assertEqual(self.keys(b"ab\x1b"), b"ab")
        self.assertEqual(self.keys(b"a\x1b]unterminated"), b"a")

    def test_truncated_csi_keeps_the_next_key(self):
        self.assertEqual(self.keys(b"\x1b[\r"), b"\r")
        self.assertEqual(self.keys(b"\x1b[1;2\rx"), b"\rx")
        self.assertEqual(self.keys(b"\x1b[1;\x7f"), b"\x08")

    def test_other_controls_and_high_bytes_dropped(self):
        self.assertEqual(self.keys(b"a\x03\x00\x01b\x80\xffc"), b"abc")


if __name__ == "__main__":
    unittest.main()
