"""Read-only CPU snapshots between web machine slices."""
import json
import unittest
from unittest import mock

from bc64.bc64_web import WebMachine
from bc64.tests.test_web import BUF, LOOP, make


def machine_state(m):
    cpu = m.computer.cpu
    return (tuple(cpu.cells), getattr(cpu, "nextbyte", None), cpu.kill, cpu.executed,
            m.computer.instructions_executed, bytes(cpu.membus.mem), bytes(m.env.keys),
            bytes(m.env.output), m.status, m._halted, m._cr_pending)


class WebInspectTests(unittest.TestCase):
    def inspect(self, m):
        before = machine_state(m)
        snapshot = m.inspect_cpu()
        self.assertEqual(machine_state(m), before)
        self.assertEqual(json.loads(json.dumps(snapshot)), snapshot)
        return snapshot

    def test_registers_and_instruction_follow_the_cpu_profile(self):
        base = {"pc", "ss", "si", "f", "a", "ci", "cs", "di", "ds"}
        for profile, cpu, extra in (("bc64", "bc8183", set()),
                                    ("bc64+", "bc8186", {"ei", "es", "xi", "xs"})):
            with self.subTest(profile=profile):
                m = WebMachine(None, LOOP, BUF, machine=profile)
                m.computer.mem.mem[:2] = bytes([0x12, 0x55])  # mov ei, 0x55
                snapshot = self.inspect(m)
                self.assertEqual(snapshot["cpu"], cpu)
                self.assertEqual(set(snapshot["registers"]), base | extra)
                self.assertEqual(snapshot["registers"]["pc"], 0)
                if extra:
                    self.assertEqual(snapshot["instruction"], {
                        "address": 0, "bytes": [0x12, 0x55],
                        "text": "mov ei, 0x55", "decoded": True,
                    })
                    m.step(1)
                    self.assertEqual(self.inspect(m)["registers"]["ei"], 0x55)
                else:
                    self.assertEqual(snapshot["instruction"], {
                        "address": 0, "bytes": [0x12], "text": ".db 0x12", "decoded": False,
                    })

    def test_written_f_does_not_replace_condition_flags(self):
        # mov a, 0x7f; add 1; mov f, 3; add 0x80
        m = make([0x11, 0x7f, 0x50, 1, 0x1b, 3, 0x50, 0x80])
        self.assertEqual(m.step(3)[0], "running")
        snapshot = self.inspect(m)
        self.assertEqual(snapshot["registers"]["a"], 0x80)
        self.assertEqual(snapshot["registers"]["f"], 3)
        self.assertEqual(snapshot["flags"], {"Z": 0, "C": 0, "N": 1, "O": 1})
        self.assertEqual(snapshot["instruction"], {
            "address": 6, "bytes": [0x50, 0x80], "text": "add 0x80", "decoded": True,
        })

    def test_wait_stopped_and_halted_with_pending_io(self):
        m = make([0xc0, 0x10, 0xf0])
        self.assertEqual(m.step(10)[0], "wait")
        m.type_keys(b"x\r")
        m.env.write_char(ord("Y"))
        self.assertEqual(self.inspect(m)["instruction"]["text"], "in a, #0x0")
        self.assertEqual(m.step(10, stop_at=2), ("stopped", b"Y"))
        self.assertEqual(self.inspect(m)["registers"]["a"], ord("x"))
        self.assertEqual(m.step(1)[0], "halted")
        self.assertEqual(self.inspect(m)["instruction"]["text"], "kil")

    def test_error_with_buffered_output_and_stale_prefetch(self):
        m = make([0x00, 0x00])
        m.step(1)
        m.computer.mem.write_byte(1, 0xf0)
        m.env.write_char(ord("!"))
        with mock.patch.object(m.computer, "run", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                m.step(1)
        self.assertIsNone(m.status)
        self.assertEqual(m.computer.cpu.nextbyte, 0)
        self.assertEqual(self.inspect(m)["instruction"]["text"], "kil")
