"""Check the stack observer against the built bdos and ls images."""
import json
import os
import tempfile
import unittest
from unittest import mock
from zlib import crc32

import e2e_harness as h


def built_image(filename, start):
    data = h.read_bytes(os.path.join(h.SRC, "bdos", filename))
    return {"end": start + len(data), "crc32": crc32(data)}


class StackMarksTests(unittest.TestCase):
    def test_ls_images_calls_and_stack_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "keys.txt")
            with open(script, "wb") as handle:
                handle.write(b"ls\nexit\n")
            # Leave this session in the measurement run's directory when collecting.
            directory = os.environ.get(h.STACK_MARKS_ENV) or tmp
            paths = {}
            with mock.patch.dict(os.environ, {h.STACK_MARKS_ENV: directory}):
                output = h.run_session("stack_marks_ls", script, disks={"a": h.OS_DISK},
                                       inspect=paths.update)
            h.assert_markers(output, [b"A>ls", b"catalog entries free", b"bye!"])
            marks = json.loads(h.read_bytes(paths["stack_marks"]))

        bdos = marks["bdos"]
        self.assertEqual(bdos["image"], built_image("bdos.prg", 0x0f00))
        self.assertGreater(bdos["max_head"], bdos["image"]["end"])
        self.assertLess(bdos["max_head"], 0x5c00)
        self.assertGreater(marks["calls"]["count"], 0)
        self.assertEqual(len(marks["programs"]), 1)
        program = marks["programs"][0]
        self.assertEqual(program["image"], built_image("ls.prg", 0x6000))
        # The CPU stack grows down, so a deeper stack has a smaller pointer.
        self.assertLessEqual(program["min_sssi"], program["min_sssi_without_bdos"])
        self.assertLessEqual(program["min_sssi_without_bdos"], program["entry_sssi"])
