"""Build-free checks of the stack mark arguments passed to the emulator."""
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import e2e_harness as h


class HarnessStackMarksTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {h.MACHINE_ENV: ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("BC64_E2E_STACK_MARKS", None)
        run = mock.patch.object(h.subprocess, "run")
        self.run_mock = run.start()
        self.addCleanup(run.stop)
        self.run_mock.return_value.returncode = 0

    def test_unset_and_empty_leave_command_unchanged(self):
        for value in (None, ""):
            with self.subTest(value=value):
                if value is not None:
                    os.environ["BC64_E2E_STACK_MARKS"] = value
                h.run_session("demo", "keys", no_floppy=True)
                args, kwargs = self.run_mock.call_args
                self.assertEqual(args[0], [
                    sys.executable, h.BC64_PY, h.ROM, "--input", "keys", "--output",
                    os.path.join(kwargs["cwd"], "out.txt"), "--max-instructions",
                    str(h.DEFAULT_MAX_INSTRUCTIONS), "--no-floppy"])

    def test_parallel_sessions_get_distinct_safe_paths_in_requested_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["BC64_E2E_STACK_MARKS"] = os.path.relpath(tmp)
            with ThreadPoolExecutor(max_workers=2) as pool:
                sessions = [pool.submit(h.run_session, "demo/../a:b *?", "keys", no_floppy=True)
                            for _ in range(2)]
                for session in sessions:
                    session.result()
            paths = []
            for call in self.run_mock.call_args_list:
                cmd = call.args[0]
                self.assertEqual(cmd.count("--stack-marks"), 1)
                path = cmd[cmd.index("--stack-marks") + 1]
                self.assertEqual(os.path.dirname(path), tmp)
                self.assertRegex(os.path.basename(path), r"^demo[A-Za-z0-9_-]+\.json$")
                paths.append(path)
            self.assertEqual(len(set(paths)), 2)

    def run_with_marks(self, directory, content=None, error=None):
        """One session whose fake emulator writes `content` to its mark file, then raises `error`."""
        def emulator(cmd, **_):
            if content is not None:
                with open(cmd[cmd.index("--stack-marks") + 1], "wb") as handle:
                    handle.write(content)
            if error is not None:
                raise error
            return mock.DEFAULT

        self.run_mock.side_effect = emulator
        os.environ["BC64_E2E_STACK_MARKS"] = directory
        h.run_session("demo", "keys", no_floppy=True)

    def test_session_that_never_ran_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_mock.return_value.returncode = 1
            with self.assertRaisesRegex(AssertionError, "exited with 1"):
                self.run_with_marks(tmp)
            self.assertEqual(os.listdir(tmp), [])
            with self.assertRaisesRegex(AssertionError, "wall limit"):
                self.run_with_marks(tmp, error=h.subprocess.TimeoutExpired("bc64", 1))
            self.assertEqual(os.listdir(tmp), [])

    def test_written_marks_stay_even_when_the_session_fails(self):
        for returncode, content in ((0, b"{}"), (1, b"{}"), (1, b"{")):
            with self.subTest(returncode=returncode, content=content), tempfile.TemporaryDirectory() as tmp:
                self.run_mock.return_value.returncode = returncode
                if returncode:
                    with self.assertRaises(AssertionError):
                        self.run_with_marks(tmp, content)
                else:
                    self.run_with_marks(tmp, content)
                name, = os.listdir(tmp)
                self.assertEqual(h.read_bytes(os.path.join(tmp, name)), content)
