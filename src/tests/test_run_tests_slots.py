"""Unit tests of run_tests.py's machine-wide test slots (temp slot dir, short sleeps, no real suite)."""

import contextlib
import errno
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import run_tests  # noqa: E402

HOLDER = (
    "import sys, time\n"
    "sys.path.insert(0, %r)\n"
    "import run_tests\n"
    "with run_tests.test_slot():\n"
    "    print('held', flush=True)\n"
    "    time.sleep(60)\n"
) % ROOT


@unittest.skipIf(run_tests.fcntl is None, "no fcntl on this platform")
class TestSlotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.join(tmp.name, "slots")
        self.environ = {run_tests.SLOTS_ENV: "1", run_tests.SLOTS_DIR_ENV: self.dir}
        run_tests._slot_noticed = False
        self.addCleanup(setattr, run_tests, "_slot_noticed", False)

    def test_runs_with_one_slot_never_overlap(self):
        lock = threading.Lock()
        state = {"now": 0, "peak": 0}

        def worker():
            with run_tests.test_slot(self.environ):
                with lock:
                    state["now"] += 1
                    state["peak"] = max(state["peak"], state["now"])
                time.sleep(0.03)
                with lock:
                    state["now"] -= 1

        threads = [threading.Thread(target=worker) for _ in range(4)]
        with contextlib.redirect_stdout(io.StringIO()):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(1, state["peak"])

    def test_two_slots_allow_two_holders_together(self):
        self.environ[run_tests.SLOTS_ENV] = "2"
        with run_tests.test_slot(self.environ):
            with run_tests.test_slot(self.environ):
                self.assertEqual({"slot-0", "slot-1"}, set(os.listdir(self.dir)))

    def test_killed_holder_frees_its_slot(self):
        env = dict(os.environ, **self.environ)
        holder = subprocess.Popen([sys.executable, "-c", HOLDER], env=env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual("held", holder.stdout.readline().strip())
        self.assertIsNone(run_tests._try_slot(self.dir, 1))
        holder.kill()
        holder.wait()
        handle = run_tests._try_slot(self.dir, 1)
        self.assertIsNotNone(handle)
        handle.close()

    def test_child_keeps_slot_after_runner_dies(self):
        runner_code = (
            "import sys, subprocess\n"
            "sys.path.insert(0, %r)\n"
            "import run_tests\n"
            "with run_tests.test_slot() as slot:\n"
            "    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],\n"
            "                             stdout=subprocess.DEVNULL, pass_fds=run_tests._slot_fds(slot))\n"
            "    print(child.pid, flush=True)\n"
            "    sys.stdout.close()\n"
            "    import os; os._exit(0)\n"
        ) % ROOT
        env = dict(os.environ, **self.environ)
        runner = subprocess.run([sys.executable, "-c", runner_code], env=env, stdout=subprocess.PIPE, text=True)
        child_pid = int(runner.stdout.strip())

        def reap():
            try:
                os.kill(child_pid, 9)
            except OSError:
                pass

        self.addCleanup(reap)
        self.assertIsNone(run_tests._try_slot(self.dir, 1))  # runner is gone, its child still holds the slot
        os.kill(child_pid, 9)
        for _ in range(100):
            handle = run_tests._try_slot(self.dir, 1)
            if handle is not None:
                handle.close()
                return
            time.sleep(0.05)
        self.fail("slot not freed after the child died")

    def test_unusable_slot_dir_fails_instead_of_running_unthrottled(self):
        os.makedirs(os.path.dirname(self.dir), exist_ok=True)
        with open(self.dir, "w"):
            pass  # a file where the directory should be
        ran = []
        with self.assertRaises(run_tests.SlotError):
            with run_tests.test_slot(self.environ):
                ran.append(True)
        self.assertEqual([], ran)

    def test_other_flock_errors_are_raised_not_polled(self):
        os.makedirs(self.dir)

        class Broken:
            LOCK_EX, LOCK_NB = 2, 4

            @staticmethod
            def flock(handle, operation):
                raise OSError(errno.EIO, "boom")

        saved = run_tests.fcntl
        run_tests.fcntl = Broken
        self.addCleanup(setattr, run_tests, "fcntl", saved)
        with self.assertRaises(run_tests.SlotError):
            with run_tests.test_slot(self.environ, sleep=lambda s: self.fail("polled")):
                pass

    def test_waiting_prints_one_line_per_run(self):
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 3:
                held.close()

        os.makedirs(self.dir)
        held = run_tests._try_slot(self.dir, 1)
        self.assertIsNotNone(held)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with run_tests.test_slot(self.environ, sleep=sleep):
                pass
        self.assertEqual(3, len(sleeps))
        self.assertEqual(1, out.getvalue().count("waiting for a test slot"))

    def test_free_slot_prints_nothing(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with run_tests.test_slot(self.environ):
                pass
        self.assertEqual("", out.getvalue())

    def test_zero_disables_and_creates_nothing(self):
        self.environ[run_tests.SLOTS_ENV] = "0"
        with run_tests.test_slot(self.environ):
            pass
        self.assertFalse(os.path.exists(self.dir))

    def test_slot_dir_defaults_and_overrides(self):
        self.assertEqual(self.dir, run_tests.slot_dir(self.environ))
        self.assertEqual(os.path.join("/x", "bc16-run-tests"), run_tests.slot_dir({"XDG_CACHE_HOME": "/x"}))
        self.assertEqual(os.cpu_count() or 1, run_tests.slot_count({}))
        self.assertEqual(3, run_tests.slot_count({run_tests.SLOTS_ENV: "3"}))

    def test_no_fcntl_means_no_semaphore(self):
        saved = run_tests.fcntl
        run_tests.fcntl = None
        self.addCleanup(setattr, run_tests, "fcntl", saved)
        with run_tests.test_slot(self.environ):
            pass
        self.assertFalse(os.path.exists(self.dir))


class FakeRunnerTests(unittest.TestCase):
    def test_injected_runner_never_touches_slot_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            slots = os.path.join(tmp, "slots")
            saved = os.environ.get(run_tests.SLOTS_DIR_ENV)
            os.environ[run_tests.SLOTS_DIR_ENV] = slots
            try:
                output = "Ran 1 test in 0.1s\n\nOK\n"
                suites = [("emulator", "unit", "src", ["tests.test_a"])]
                with contextlib.redirect_stdout(io.StringIO()):
                    run_tests.main(["--group", "unit"], suites=suites,
                                   runner=lambda *a, **k: (True, "1 tests", output, 0), environ={})
            except SystemExit:
                pass
            finally:
                if saved is None:
                    del os.environ[run_tests.SLOTS_DIR_ENV]
                else:
                    os.environ[run_tests.SLOTS_DIR_ENV] = saved
            self.assertFalse(os.path.exists(slots))


if __name__ == "__main__":
    unittest.main()
