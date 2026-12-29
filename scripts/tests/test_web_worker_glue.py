"""Release-suite test of the Python glue the web console worker runs in Pyodide (no browser).

src/web/worker.js holds the glue as the PY_GLUE template literal. The test runs it under
CPython against a real bc64_web.WebMachine with no ROM and checks the type-ahead cap and
the drive read-back. Only the standard library is used.
Run from scripts/: python3 -m unittest tests.test_web_worker_glue -v
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
WORKER = os.path.join(ROOT, "src", "web", "worker.js")
GLUE_RE = re.compile(r"const PY_GLUE = `(.*?)`;", re.S)


def load_glue():
    with open(WORKER, encoding="utf-8") as f:
        text = f.read()
    match = GLUE_RE.search(text)
    if match is None:
        raise AssertionError("worker.js holds no PY_GLUE literal")
    # the literal has no ${} substitutions; a JS "\\" is one backslash in the Python source
    source = match.group(1).replace("\\\\", "\\")
    namespace = {"CODE_DIR": SRC}
    exec(compile(source, "PY_GLUE", "exec"), namespace)
    namespace["_machine"] = namespace["bc64_web"].WebMachine(readstr_loop=0x100, promptbuf=0x200)
    return namespace


class TypeAheadCapTests(unittest.TestCase):
    def setUp(self):
        self.glue = load_glue()
        self.keys = self.glue["_machine"].env.keys

    def test_keys_under_the_cap_are_all_queued(self):
        dropped = self.glue["type_keys"]("dir\n", 100)
        self.assertEqual(dropped, 0)
        self.assertEqual(bytes(self.keys), b"dir\r")

    def test_a_long_paste_keeps_the_first_keys_and_counts_the_rest(self):
        cap = 1000
        text = "".join(chr(0x61 + i % 26) for i in range(50000))
        dropped = self.glue["type_keys"](text, cap)
        self.assertEqual(len(self.keys), cap)
        self.assertEqual(bytes(self.keys), text[:cap].encode("ascii"))
        self.assertEqual(dropped, len(text) - cap)

    def test_the_queue_never_grows_past_the_cap(self):
        peak = [0]

        class Queue(bytearray):
            def _seen(self):
                peak[0] = max(peak[0], len(self))

            def append(self, value):
                super().append(value)
                self._seen()

            def extend(self, values):
                super().extend(values)
                self._seen()

            def __iadd__(self, values):
                result = super().__iadd__(values)
                self._seen()
                return result

        machine = self.glue["_machine"]
        machine.env.keys = Queue(b"q" * 900)
        cap = 1000
        dropped = self.glue["type_keys"]("x" * 200000, cap)
        self.assertEqual(len(machine.env.keys), cap)
        self.assertLessEqual(peak[0], cap)
        self.assertEqual(dropped, 200000 - 100)

    def test_the_cap_counts_queued_keys_from_earlier_calls(self):
        self.glue["type_keys"]("abc", 5)
        dropped = self.glue["type_keys"]("defg", 5)
        self.assertEqual(bytes(self.keys), b"abcde")
        self.assertEqual(dropped, 2)

    def test_an_escape_sequence_at_a_chunk_end_is_not_split(self):
        cap = 101
        text = "x" * 100 + "\x1b[A" + "y" * 100
        dropped = self.glue["type_keys"](text, cap)
        self.assertEqual(bytes(self.keys), b"x" * 100 + b"y")
        self.assertEqual(dropped, 99)

    def test_a_long_osc_sequence_past_a_nearly_full_queue_queues_no_payload(self):
        cap = 101
        text = "x" * 100 + "\x1b]0;" + "p" * 200 + "\x07" + "y" * 10
        dropped = self.glue["type_keys"](text, cap)
        self.assertEqual(bytes(self.keys), b"x" * 100 + b"y")
        self.assertEqual(dropped, 9)

    def test_mapped_keys_are_counted_not_host_bytes(self):
        dropped = self.glue["type_keys"]("ab\r\ncd\r\nef", 4)
        self.assertEqual(bytes(self.keys), b"ab\rc")
        self.assertEqual(dropped, 4)


class DrivePathTests(unittest.TestCase):
    def setUp(self):
        self.glue = load_glue()
        self.drive = self.glue["_machine"].computer.floppydrive

    def test_inserted_discs_are_read_back(self):
        self.drive.insert("A", "/discs/os.bdd")
        self.drive.insert("B", "/discs/utils.bdd")
        self.assertEqual(self.glue["drive_paths"](), "/discs/os.bdd\n/discs/utils.bdd")

    def test_a_guest_eject_empties_the_drive_read_back(self):
        self.drive.insert("A", "/discs/os.bdd")
        self.drive.insert("B", "/discs/utils.bdd")
        self.drive.write_byte(self.drive.CMD_SETDRVA)
        self.drive.write_byte(self.drive.CMD_EJECT)
        self.assertEqual(self.glue["drive_paths"](), "\n/discs/utils.bdd")

    def test_no_machine_reads_back_two_empty_drives(self):
        self.glue["_machine"] = None
        self.assertEqual(self.glue["drive_paths"](), "\n")


class SnapshotTests(unittest.TestCase):
    def test_cpu_snapshot_is_inspect_cpu_as_json(self):
        import json

        glue = load_glue()
        glue["_machine"].computer.cpu.a.set(0x5a)
        data = glue["snapshot"]("cpu")
        self.assertIsInstance(data, str)
        self.assertEqual(json.loads(data), glue["_machine"].inspect_cpu())

    def test_unknown_view_is_ignored(self):
        glue = load_glue()
        self.assertIsNone(glue["snapshot"]("unknown"))


class RunToTests(unittest.TestCase):
    def test_stop_keeps_slice_output_for_take_out(self):
        glue = load_glue()
        machine = glue["_machine"]
        machine.computer.mem.write_byte(0, 0x00)  # NOP
        machine.computer.mem.write_byte(1, 0xf0)  # KIL
        machine.env.write_char(ord("Z"))
        self.assertEqual(glue["step"](10, 1), "stopped")
        self.assertEqual(glue["pc"](), 1)
        self.assertEqual(glue["take_out"](), "Z")
        self.assertEqual(glue["take_out"](), "")
        self.assertEqual(glue["step"](1), "halted")


if __name__ == "__main__":
    unittest.main()
