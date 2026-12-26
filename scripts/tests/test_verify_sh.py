"""Tests of scripts/verify.sh, the bc16 answer to the shared grind gate: arguments, verdict line, exit codes,
scope routing and grep-file rules. Every command it would run is replaced through its environment overrides by
a stub that records its arguments, so no real build or suite runs.
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "verify.sh")
VERDICT_RE = re.compile(r"^VERDICT: (PASS|FAIL\((?:build|tests|grep)\)|ENV\(.+\)|UNSUPPORTED) — .* — log: (.+)$")

STUB = """#!/bin/bash
echo "$(pwd) $*" >> "$STUB_LOG"
exit "${STUB_RC:-0}"
"""


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                    "-C", repo, *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class VerifyShTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        for relative in ("src/tests/test_e2e_alpha.py", "src/tests/test_unit_beta.py", "src/bc/tests/test_gamma.py",
                         "scripts/tests/test_delta.py", "notes.txt"):
            path = os.path.join(self.repo, relative)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write("X = 1\n")
        os.makedirs(os.path.join(self.repo, "src"), exist_ok=True)
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "update-ref", "refs/remotes/origin/master", "HEAD")
        self.stub = os.path.join(self.tmp, "stub.sh")
        with open(self.stub, "w", encoding="utf-8", newline="") as handle:
            handle.write(STUB)
        os.chmod(self.stub, 0o755)
        self.stub_log = os.path.join(self.tmp, "stub.log")
        self.log = os.path.join(self.tmp, "verify.log")

    def run_verify(self, *args, rc=0, **env_changes):
        env = dict(os.environ)
        env.update({
            "BC16_VERIFY_PYTHON": sys.executable,
            "BC16_VERIFY_BUILD": "echo built >> \"$STUB_LOG\"",
            "BC16_VERIFY_RUN_TESTS": self.stub,
            "BC16_VERIFY_UNITTEST": self.stub,
            "STUB_LOG": self.stub_log,
            "STUB_RC": str(rc),
        })
        env.update(env_changes)
        arguments = ["bash", SCRIPT, "--repo", self.repo, "--log", self.log, "--no-kill", *args]
        done = subprocess.run(arguments, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        lines = done.stdout.splitlines()
        verdicts = [line for line in lines if line.startswith("VERDICT:")]
        self.assertEqual(1, len(verdicts), done.stdout + done.stderr)
        self.assertEqual(lines[-1], verdicts[0], "the verdict must be the last line")
        self.assertRegex(verdicts[0], VERDICT_RE)
        return done.returncode, verdicts[0]

    def stub_calls(self):
        if not os.path.exists(self.stub_log):
            return []
        with open(self.stub_log, encoding="utf-8") as handle:
            return handle.read().splitlines()

    def test_verdict_line_names_the_log_and_the_log_holds_the_transcript(self):
        code, verdict = self.run_verify("--scope", "build")
        self.assertEqual(0, code)
        self.assertTrue(verdict.startswith("VERDICT: PASS — "))
        self.assertTrue(verdict.endswith("— log: " + self.log))
        with open(self.log, encoding="utf-8") as handle:
            self.assertIn("== build:", handle.read())

    def test_default_log_names_are_unique_per_invocation(self):
        env = dict(os.environ, BC16_VERIFY_PYTHON=sys.executable, BC16_VERIFY_BUILD="true", TMPDIR=self.tmp)
        logs = set()
        for _ in range(2):
            done = subprocess.run(["bash", SCRIPT, "--repo", self.repo, "--no-kill", "--scope", "build"], env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True)
            match = VERDICT_RE.match(done.stdout.splitlines()[-1])
            self.assertIsNotNone(match, done.stdout + done.stderr)
            logs.add(match.group(2))
        self.assertEqual(2, len(logs))

    def test_build_scope_builds_and_runs_no_tests(self):
        code, _ = self.run_verify("--scope", "build")
        self.assertEqual(0, code)
        self.assertEqual(["built"], self.stub_calls())

    def test_failing_build_is_fail_build(self):
        code, verdict = self.run_verify("--scope", "build", BC16_VERIFY_BUILD="exit 1")
        self.assertEqual(1, code)
        self.assertIn("FAIL(build)", verdict)

    def test_unparsable_python_file_is_fail_build(self):
        with open(os.path.join(self.repo, "src", "tests", "test_unit_beta.py"), "w", encoding="utf-8") as handle:
            handle.write("def broken(:\n")
        git(self.repo, "add", ".")
        code, verdict = self.run_verify("--scope", "build")
        self.assertEqual(1, code)
        self.assertIn("FAIL(build)", verdict)

    def test_untracked_unparsable_python_file_is_fail_build(self):
        with open(os.path.join(self.repo, "src", "tests", "test_new_untracked.py"), "w", encoding="utf-8") as handle:
            handle.write("def broken(:\n")
        code, verdict = self.run_verify("--scope", "build")
        self.assertEqual(1, code)
        self.assertIn("FAIL(build)", verdict)

    def test_deleted_tracked_python_file_is_not_a_failure(self):
        os.remove(os.path.join(self.repo, "src", "tests", "test_unit_beta.py"))
        code, verdict = self.run_verify("--scope", "build")
        self.assertEqual(0, code)
        self.assertIn("PASS", verdict)

    def test_trailing_option_without_value_is_usage_error(self):
        for option in ("--scope", "--grep-file", "--log", "--step-timeout"):
            process = subprocess.run(["bash", SCRIPT, "--repo", self.repo, option], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, timeout=30)
            self.assertEqual(3, process.returncode)
            self.assertIn("UNSUPPORTED", process.stdout)
        process = subprocess.run(["bash", SCRIPT, "--repo"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, timeout=30)
        self.assertEqual(3, process.returncode)

    def test_default_scope_runs_unit_then_quick_changed_e2e(self):
        for extra in ([], ["--scope", "impacted"], ["--scope", "full"]):
            if os.path.exists(self.stub_log):
                os.remove(self.stub_log)
            code, _ = self.run_verify(*extra)
            self.assertEqual(0, code)
            calls = [call.split(" ", 1)[1] for call in self.stub_calls()]
            self.assertEqual(["--group unit", "--group e2e --changed origin/master --tier quick"], calls)

    def test_failing_tests_are_fail_tests_and_stop_the_run(self):
        code, verdict = self.run_verify(rc=1)
        self.assertEqual(1, code)
        self.assertIn("FAIL(tests)", verdict)
        self.assertEqual(1, len(self.stub_calls()))

    def test_missing_origin_master_is_env(self):
        git(self.repo, "update-ref", "-d", "refs/remotes/origin/master")
        code, verdict = self.run_verify()
        self.assertEqual(2, code)
        self.assertTrue(verdict.startswith("VERDICT: ENV(origin/master missing)"))
        self.assertEqual([], self.stub_calls())

    def test_missing_parsy_is_env(self):
        code, verdict = self.run_verify("--scope", "build", BC16_VERIFY_PYTHON="false")
        self.assertEqual(2, code)
        self.assertTrue(verdict.startswith("VERDICT: ENV(parsy missing)"))

    def test_module_scopes_run_from_their_suite_directory(self):
        code, _ = self.run_verify("--scope", "src/bc/tests/test_gamma.py", "--scope", "tests.test_delta",
                                  "--scope", "test_unit_beta")
        self.assertEqual(0, code)
        calls = self.stub_calls()
        self.assertEqual(3, len(calls))
        self.assertTrue(calls[0].endswith(os.path.join("src", "bc") + " tests.test_gamma"), calls[0])
        self.assertTrue(calls[1].endswith("scripts tests.test_delta"), calls[1])
        self.assertTrue(calls[2].endswith(os.path.join("repo", "src") + " tests.test_unit_beta"), calls[2])

    def test_e2e_module_scope_goes_through_run_tests_module(self):
        code, _ = self.run_verify("--scope", "src/tests/test_e2e_alpha.py", "--scope", "tests.test_e2e_alpha")
        self.assertEqual(0, code)
        calls = [call.split(" ", 1)[1] for call in self.stub_calls()]
        self.assertEqual(["--group e2e --module tests.test_e2e_alpha --module tests.test_e2e_alpha"], calls)

    def test_unknown_scope_is_unsupported(self):
        code, verdict = self.run_verify("--scope", "no_such_module")
        self.assertEqual(3, code)
        self.assertTrue(verdict.startswith("VERDICT: UNSUPPORTED — "))
        self.assertEqual([], self.stub_calls())

    def test_unknown_argument_and_missing_repo_are_unsupported(self):
        done = subprocess.run(["bash", SCRIPT, "--bogus"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(3, done.returncode)
        self.assertRegex(done.stdout.strip(), r"^VERDICT: UNSUPPORTED — .* — log: none$")
        done = subprocess.run(["bash", SCRIPT, "--repo", os.path.join(self.tmp, "nope")], capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(3, done.returncode)
        self.assertRegex(done.stdout.strip(), r"^VERDICT: UNSUPPORTED — .* — log: none$")

    def grep_file(self, *lines):
        path = os.path.join(self.tmp, "patterns.txt")
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write("\n".join(lines) + "\n")
        return path

    def test_grep_file_forbidden_required_and_ignored_lines(self):
        ok = self.grep_file("# a comment", "", "no such text anywhere", "+^X = 1$")
        code, _ = self.run_verify("--scope", "build", "--grep-file", ok)
        self.assertEqual(0, code)
        forbidden = self.grep_file("^X = 1$")
        code, verdict = self.run_verify("--scope", "build", "--grep-file", forbidden)
        self.assertEqual(1, code)
        self.assertIn("FAIL(grep)", verdict)
        required = self.grep_file("+text that is nowhere")
        code, verdict = self.run_verify("--scope", "build", "--grep-file", required)
        self.assertEqual(1, code)
        self.assertIn("FAIL(grep)", verdict)


if __name__ == "__main__":
    unittest.main()
