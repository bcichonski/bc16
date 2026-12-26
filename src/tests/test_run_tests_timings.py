"""Unit tests of run_tests.py's --timings and --module options (fake runners, no real suites)."""

import contextlib
import io
import os
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import run_tests  # noqa: E402

AREAS = run_tests.E2E_AREAS
E2E_MODULES = ["tests.test_e2e_bcos", "tests.test_e2e_return", "tests.test_e2e_unmapped_new"]
UNIT_MODULES = ["tests.test_a", "tests.test_b"]


def ok(ran):
    output = "Ran %d test%s in 0.1s\n\nOK\n" % (ran, "" if ran == 1 else "s")
    return True, run_tests.summarise(output, 0), output, 0


def failed(ran):
    output = "Ran %d tests in 0.1s\n\nFAILED (failures=1)\n" % ran
    return False, run_tests.summarise(output, 1), output, 1


class TimingsTestBase(unittest.TestCase):
    SUITES = [("emulator", "unit", "src", UNIT_MODULES), ("e2e", "e2e", "src", E2E_MODULES)]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for name in run_tests.BUILT_OUTPUTS:
            path = os.path.join(self.tmp, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        self.manifest = os.path.join(self.tmp, "disc.bddmanifest")
        with open(self.manifest, "w") as handle:
            handle.write("DISC.CAT  -  SR  role=catalog at=0/1\n")
        self.timings = os.path.join(self.tmp, "timings.md")
        self.summary = os.path.join(self.tmp, "summary.md")

    def run_main(self, argv, environ=None, result_for=None, suites=None):
        calls = []
        lock = threading.Lock()

        def runner(name, cwd, args, env=None):
            with lock:
                calls.append((name, list(args)))
            return (result_for or (lambda n, a: ok(len(a))))(name, args)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_tests.main(argv, suites=suites or self.SUITES, runner=runner,
                                  environ={} if environ is None else environ, manifest=self.manifest,
                                  build=lambda: (True, "built", "", 0))
        return code, calls, out.getvalue()

    def table_rows(self):
        with open(self.timings, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        rows = []
        for line in lines:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if line.startswith("|") and len(cells) == 7 and cells[0] not in ("Suite", "---"):
                rows.append(cells)
        return rows


class TimingsTests(TimingsTestBase):
    def test_row_per_run_unit_sorted_slowest_first(self):
        code, _calls, _out = self.run_main(["--tier", "happy", "--jobs", "1", "--timings", self.timings])
        self.assertEqual(code, 0)
        rows = self.table_rows()
        units = [(row[0], row[1], row[2]) for row in rows]
        self.assertIn(("build", "build", "whole"), units)
        self.assertIn(("emulator", "tests.test_a", "whole"), units)
        self.assertIn(("emulator", "tests.test_b", "whole"), units)
        for module in E2E_MODULES:
            ids = ["tests." + i for i in AREAS.happy_ids(module)]
            if ids:
                kind = "whole" if ids == [module] else "happy ids"
                self.assertIn(("e2e", module, kind), units)
        seconds = [float(row[3]) for row in rows]
        self.assertEqual(seconds, sorted(seconds, reverse=True))

    def test_header_fields_and_suite_totals(self):
        self.run_main(["--jobs", "3", "--timings", self.timings])
        with open(self.timings, encoding="utf-8") as handle:
            text = handle.read()
        for field in ("time (UTC)", "commit", "CPUs", "jobs: 3", "command", "total wall"):
            self.assertIn(field, text)
        self.assertIn("--jobs 3", text)
        self.assertIn("| emulator |", text.split("Total seconds")[1])
        self.assertIn("| e2e |", text.split("Total seconds")[1])

    def test_full_tier_e2e_runs_one_process_per_module_even_with_one_job(self):
        _code, calls, _out = self.run_main(["--jobs", "1", "--timings", self.timings])
        self.assertEqual([args for name, args in calls if name == "e2e"], [[m] for m in E2E_MODULES])

    def test_unit_runs_one_process_per_module_only_with_timings(self):
        _code, calls, _out = self.run_main(["--group", "unit", "--timings", self.timings])
        self.assertEqual([args for _n, args in calls], [[m] for m in UNIT_MODULES])
        _code, calls, _out = self.run_main(["--group", "unit"])
        self.assertEqual([args for _n, args in calls], [UNIT_MODULES])

    def test_counts_and_result_lines_match_a_run_without_timings(self):
        _c, _calls, with_timings = self.run_main(["--jobs", "1", "--timings", self.timings])
        _c, _calls, without = self.run_main(["--jobs", "1"])
        strip = lambda text: [line.split(" in ")[0] for line in text.splitlines()]  # noqa: E731
        self.assertEqual(strip(with_timings), strip(without))

    def test_module_failing_alone_fails_the_suite(self):
        def result_for(name, args):
            return failed(1) if args == ["tests.test_b"] else ok(1)

        code, _calls, out = self.run_main(["--group", "unit", "--timings", self.timings],
                                          result_for=result_for)
        self.assertEqual(code, 1)
        self.assertIn("emulator   FAIL", out)
        self.assertIn("FAIL", [row[4] for row in self.table_rows() if row[1] == "tests.test_b"])

    def test_rows_are_appended_while_the_run_goes_on(self):
        seen = []

        def result_for(name, args):
            if args == ["tests.test_b"]:
                seen.append(len(self.table_rows()))
            return ok(1)

        self.run_main(["--group", "unit", "--timings", self.timings], result_for=result_for)
        self.assertEqual(seen, [1])

    def test_job_summary_gets_the_table_only_with_the_env_var(self):
        self.run_main(["--group", "unit", "--timings", self.timings])
        self.assertFalse(os.path.exists(self.summary))
        self.run_main(["--group", "unit", "--timings", self.timings],
                      environ={"GITHUB_STEP_SUMMARY": self.summary})
        with open(self.summary, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("Test timings", text)
        self.assertIn("tests.test_a", text)

    def test_no_timings_file_without_the_option(self):
        self.run_main(["--group", "unit"], environ={"GITHUB_STEP_SUMMARY": self.summary})
        self.assertFalse(os.path.exists(self.timings))
        with open(self.summary, encoding="utf-8") as handle:
            self.assertNotIn("Test timings", handle.read())

    def test_unit_modules_of_a_discover_suite_come_from_its_files(self):
        base = os.path.join(self.tmp, "suite", "tests")
        os.makedirs(base)
        for name in ("x_tests.py", "y_tests.py", "helper.py"):
            open(os.path.join(base, name), "w").close()
        args = ["discover", "-s", "tests", "-t", ".", "-p", "*_tests.py"]
        self.assertEqual(run_tests.unit_modules(self.tmp, "suite", args), ["tests.x_tests", "tests.y_tests"])


class ModuleOptionTests(TimingsTestBase):
    def test_module_runs_only_the_named_modules_whole(self):
        code, calls, _out = self.run_main(["--group", "e2e", "--no-build", "--jobs", "1",
                                           "--module", "test_e2e_return", "--module", "tests.test_e2e_bcos"])
        self.assertEqual(code, 0)
        self.assertEqual([args for name, args in calls if name == "e2e"],
                         [["tests.test_e2e_bcos", "tests.test_e2e_return"]])

    def test_unknown_module_exits_2_naming_the_option(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            self.run_main(["--group", "e2e", "--module", "test_e2e_nope"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--module", err.getvalue())

    def test_module_excludes_area_changed_and_other_tiers(self):
        for extra in (["--area", "bdos"], ["--changed", "HEAD"], ["--tier", "quick"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                self.run_main(["--group", "e2e", "--module", "test_e2e_return"] + extra)
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("--module", err.getvalue())

    def test_module_without_the_e2e_suite_exits_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            self.run_main(["--group", "unit", "--module", "test_e2e_return"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--module", err.getvalue())


if __name__ == "__main__":
    unittest.main()
