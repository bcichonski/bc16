"""Unit tests of the e2e machine profile mechanism (#299): run_tests.py --machine, the harness variable
BC64_E2E_MACHINE, the golden protection and WebMachine's optional machine. Fake runners, no boots."""

import contextlib
import io
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import run_tests  # noqa: E402
import e2e_harness as h  # noqa: E402
from bc64 import bc64_machine, bc64_web  # noqa: E402

SUITES = [("emulator", "unit", "src", ["tests.test_a"]), ("e2e", "e2e", "src", ["tests.test_bc64_smoke"])]


class RunTestsMachineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for rel in run_tests.BUILT_OUTPUTS:
            path = os.path.join(tmp.name, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        self.manifest = os.path.join(tmp.name, "disc.bddmanifest")
        with open(self.manifest, "w") as handle:
            handle.write("DISC.CAT  -  SR  role=catalog at=0/1\n")

    def run_main(self, argv, environ=None):
        """Returns (exit code, [(suite name, env or None)], stderr)."""
        calls = []
        lock = threading.Lock()

        def runner(name, cwd, args, env=None):
            with lock:
                calls.append((name, env))
            out = "Ran 1 test in 0.1s\n\nOK\n"
            return True, run_tests.summarise(out, 0), out, 0

        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            try:
                code = run_tests.main(argv, suites=SUITES, runner=runner, environ=environ or {},
                                      manifest=self.manifest, build=lambda: (True, "built", "", 0))
            except SystemExit as exit_:
                code = exit_.code
        return code, calls, err.getvalue()

    def test_machine_reaches_the_e2e_environment_only(self):
        code, calls, _err = self.run_main(["--no-build", "--machine", "bc64+", "--jobs", "1"])
        self.assertEqual(code, 0)
        envs = dict(calls)
        self.assertEqual(envs["e2e"]["BC64_E2E_MACHINE"], "bc64+")
        self.assertIsNone(envs["emulator"])

    def test_without_the_option_no_environment_is_built(self):
        _code, calls, _err = self.run_main(["--no-build", "--jobs", "1"])
        self.assertEqual(dict(calls)["e2e"], None)

    def test_unknown_machine_exits_2(self):
        code, calls, err = self.run_main(["--no-build", "--machine", "bc65"])
        self.assertEqual(code, 2)
        self.assertEqual(calls, [])
        self.assertIn("bc65", err)

    def test_golden_update_on_a_non_default_machine_exits_2(self):
        code, calls, err = self.run_main(["--no-build", "--update-golden", "--machine", "bc64"])
        self.assertEqual(code, 2)
        self.assertIn("bc64+", err)
        self.assertEqual(calls, [])

    def test_inherited_variables_are_checked_too(self):
        for argv, environ in (
                (["--no-build", "--update-golden"], {"BC64_E2E_MACHINE": "bc64"}),
                (["--no-build", "--machine", "bc64"], {"BC64_UPDATE_GOLDEN": "1"}),
                (["--no-build"], {"BC64_E2E_MACHINE": "bc64", "BC64_UPDATE_GOLDEN": "1"})):
            code, calls, _err = self.run_main(argv, environ)
            self.assertEqual(code, 2, (argv, environ))
            self.assertEqual(calls, [])

    def test_golden_update_on_a_non_default_machine_is_ignored_for_unit_only_runs(self):
        code, calls, _err = self.run_main(["--no-build", "--group", "unit", "--update-golden", "--machine", "bc64"])
        self.assertEqual(code, 0)
        self.assertNotIn("e2e", dict(calls))

    def test_golden_update_on_bc64_plus_is_allowed(self):
        code, calls, _err = self.run_main(["--no-build", "--update-golden", "--machine", "bc64+"])
        self.assertEqual(code, 0)
        env = dict(calls)["e2e"]
        self.assertEqual((env["BC64_UPDATE_GOLDEN"], env["BC64_E2E_MACHINE"]), ("1", "bc64+"))


class HarnessMachineTests(unittest.TestCase):
    def test_variable_adds_the_option_and_unset_adds_nothing(self):
        with mock.patch.dict(os.environ, {"BC64_E2E_MACHINE": "bc64+"}):
            self.assertEqual(h.machine_args(), ["--machine", "bc64+"])
        env = {k: v for k, v in os.environ.items() if k != "BC64_E2E_MACHINE"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(h.machine_args(), [])

    def test_run_session_command_line_follows_the_variable(self):
        seen = []

        def fake_run(cmd, **_kwargs):
            seen.append(list(cmd))
            raise RuntimeError("stop before any boot")

        for value, expected in (("bc64+", True), (None, False)):
            env = {k: v for k, v in os.environ.items() if k != "BC64_E2E_MACHINE"}
            if value:
                env["BC64_E2E_MACHINE"] = value
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(h.subprocess, "run", fake_run):
                with self.assertRaises(RuntimeError):
                    h.run_session("x", h.os.devnull, no_floppy=True)
            self.assertEqual("--machine" in seen[-1], expected)
            if expected:
                self.assertEqual(seen[-1][seen[-1].index("--machine") + 1], value)

    def test_golden_writer_refuses_on_a_non_default_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            golden = os.path.join(tmp, "g.txt")
            env = {"BC64_UPDATE_GOLDEN": "1", "BC64_E2E_MACHINE": "bc64"}
            with mock.patch.dict(os.environ, env):
                with self.assertRaises(AssertionError) as caught:
                    h.check_golden(golden, b"x")
            self.assertIn("bc64+", str(caught.exception))
            self.assertFalse(os.path.exists(golden))
            env["BC64_E2E_MACHINE"] = "bc64+"
            with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(io.StringIO()):
                h.check_golden(golden, b"x")
            self.assertTrue(os.path.exists(golden))


class WebMachineProfileTests(unittest.TestCase):
    def build(self, **kwargs):
        machine = bc64_web.WebMachine(None, 0x100, 0x200, **kwargs)
        return machine.computer

    def test_default_is_bc64_plus_and_bc64_is_accepted(self):
        self.assertEqual(self.build().cpu.cpu_name, "bc8186")
        self.assertEqual(self.build(machine="bc64").cpu.cpu_name, "bc8183")
        self.assertEqual(self.build(machine="bc64+").cpu.cpu_name, "bc8186")


if __name__ == "__main__":
    unittest.main()
