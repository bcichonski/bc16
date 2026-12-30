"""Structural test of .github/workflows/tests.yml. The workflow is read as text (no YAML library).
Run from scripts/: python3 -m unittest tests.test_tests_workflow
"""

import os
import re
import unittest

from tests.test_pages_workflow import block, command_index, run_commands, steps

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "tests.yml")


def read_lines():
    """The workflow lines with comments removed (full-line and trailing ' #...')."""
    with open(WORKFLOW, encoding="utf-8", newline="") as handle:
        raw = handle.read().splitlines()
    lines = []
    for line in raw:
        if line.lstrip().startswith("#"):
            continue
        lines.append(re.sub(r"\s+#.*$", "", line).rstrip())
    return lines


def job_lines(lines, job):
    return block(lines, job + ":", 2)


def key_value(step, key):
    """The value of a step key written at the step's own indent (8 spaces), or None."""
    for line in step:
        m = re.match(r"        " + re.escape(key) + r":\s*(.*)$", line)
        if m:
            return m.group(1)
    return None


class TestsWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.lines = read_lines()
        self.happy = steps(job_lines(self.lines, "e2e-happy"))
        self.runs = [run_commands(step) for step in self.happy]

    def makesrcdisc_steps(self):
        return [i for i, text in enumerate(self.runs) if command_index(text, "./makesrcdisc") >= 0]

    def test_pull_request_job_builds_the_source_discs_once_in_src(self):
        hits = self.makesrcdisc_steps()
        self.assertEqual(len(hits), 1, "e2e-happy does not run ./makesrcdisc exactly once")
        self.assertEqual(key_value(self.happy[hits[0]], "working-directory"), "src")

    def test_source_discs_step_runs_after_the_happy_tests_and_the_golden_steps(self):
        hit = self.makesrcdisc_steps()[0]
        e2e = [
            i
            for i, (step, text) in enumerate(zip(self.happy, self.runs))
            if "run_tests.py --group e2e --tier happy" in text
            and "--no-build" not in text
            and key_value(step, "if") is None
        ]
        self.assertTrue(e2e, "e2e-happy does not run the happy-path tests")
        self.assertLess(e2e[0], hit)
        failure_only = [i for i, step in enumerate(self.happy) if key_value(step, "if") == "failure()"]
        self.assertTrue(failure_only, "e2e-happy has no failure-only golden steps")
        for i in failure_only:
            self.assertLess(i, hit)

    def test_source_discs_failure_is_not_ignored(self):
        step = self.happy[self.makesrcdisc_steps()[0]]
        self.assertIsNone(key_value(step, "continue-on-error"))
        self.assertIsNone(key_value(step, "if"), "the step must run only on success, so it fails the job")
        self.assertNotIn("||", self.runs[self.makesrcdisc_steps()[0]])


if __name__ == "__main__":
    unittest.main()
