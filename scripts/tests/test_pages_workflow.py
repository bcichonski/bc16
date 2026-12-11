"""Structural test of .github/workflows/pages.yml. The workflow is read as text (no YAML library).
Run from scripts/: python3 -m unittest discover -s tests -t . -p "test_*.py"
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "pages.yml")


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


def indent_of(line):
    return len(line) - len(line.lstrip())


def block(lines, header, indent):
    """The lines under 'header' (a key line at 'indent'), up to the next line at or below 'indent'."""
    start = lines.index(" " * indent + header)
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].strip() and indent_of(lines[i]) <= indent:
            end = i
            break
    return lines[start + 1:end]


def job_lines(lines, job):
    return block(lines, job + ":", 2)


def steps(job):
    """The steps of a job body: each step is the list of its lines."""
    body = block(job, "steps:", 4)
    result = []
    for line in body:
        if re.match(r"      - ", line):
            result.append([line])
        elif result:
            result[-1].append(line)
    return result


def run_commands(step):
    """The text of the step's 'run:' value (inline or block scalar), or ''."""
    for i, line in enumerate(step):
        m = re.match(r"(      - |        )run:\s*(.*)$", line)
        if m:
            if m.group(2) and not m.group(2).startswith(("|", ">")):
                return m.group(2)
            out = []
            for follow in step[i + 1:]:
                if follow.strip() and indent_of(follow) <= 8:
                    break
                out.append(follow.strip())
            return "\n".join(out)
    return ""


def commands(text):
    """The simple commands of a run text, each as its word list, in order. A command starts a line or follows
    '&&', '||', '|' or ';' (so 'cd x && ./buildos' is two commands), so a name that is only an argument of
    another command (echo ./buildos) is not a command."""
    result = []
    for segment in re.split(r"&&|\|\||[;|\n]", text):
        words = segment.split()
        if words:
            result.append(words)
    return result


def command_index(text, script):
    """The index in commands(text) of the command that runs 'script' (the script itself, or an interpreter
    python/python3 whose first argument is the script), or -1."""
    for i, words in enumerate(commands(text)):
        if words[0] == script or (words[0] in ("python", "python3") and len(words) > 1 and words[1] == script):
            return i
    return -1


class PagesWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.lines = read_lines()
        self.text = "\n".join(self.lines)

    def test_triggers_are_bc64_tags_and_dispatch_only(self):
        on = block(self.lines, "on:", 0)
        push = block(on, "push:", 2)
        self.assertIn('    tags: ["bc64-v*"]', push)
        self.assertIn("  workflow_dispatch:", on)
        self.assertNotIn("pull_request", self.text)

    def test_build_runs_the_build_scripts_before_make_web(self):
        build = steps(job_lines(self.lines, "build"))
        runs = [run_commands(step) for step in build]
        first = {}
        for script in ("./buildos", "./buildtools", "./buildapps", "./makedisc", "scripts/make_web.py"):
            hits = [i for i, text in enumerate(runs) if command_index(text, script) >= 0]
            self.assertTrue(hits, "build job does not run " + script)
            first[script] = hits[0]
        for script in ("./buildos", "./buildtools", "./buildapps", "./makedisc"):
            self.assertLessEqual(first[script], first["./makedisc"])
        self.assertLess(first["./makedisc"], first["scripts/make_web.py"])
        # the four scripts run in order inside the step that holds them
        step = runs[first["./makedisc"]]
        positions = [command_index(step, s) for s in ("./buildos", "./buildtools", "./buildapps", "./makedisc")]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(len(set(positions)), 4)

    def test_upload_step_names_the_site_folder(self):
        build = steps(job_lines(self.lines, "build"))
        uploads = [s for s in build if any(re.match(r"(      - |        )uses:\s*actions/upload-pages-artifact@", l) for l in s)]
        self.assertEqual(len(uploads), 1)
        with_block = block(uploads[0], "with:", 8)
        self.assertIn("          path: dist/web", with_block)

    def test_deploy_job_has_pages_permissions_and_environment(self):
        deploy = job_lines(self.lines, "deploy")
        self.assertIn("    needs: build", deploy)
        permissions = block(deploy, "permissions:", 4)
        self.assertIn("      pages: write", permissions)
        self.assertIn("      id-token: write", permissions)
        environment = block(deploy, "environment:", 4)
        self.assertIn("      name: github-pages", environment)
        deploy_steps = steps(deploy)
        self.assertTrue(any(re.match(r"(      - |        )uses:\s*actions/deploy-pages@", l) for s in deploy_steps for l in s))

    def test_build_makes_source_discs_after_release_discs_and_before_the_guard(self):
        build = steps(job_lines(self.lines, "build"))
        runs = [run_commands(step) for step in build]
        hits = [i for i, text in enumerate(runs) if command_index(text, "./makesrcdisc") >= 0]
        self.assertEqual(len(hits), 1, "build job does not run ./makesrcdisc exactly once")
        step = runs[hits[0]]
        words = commands(step)
        makedisc = command_index(step, "./makedisc")
        makesrc = command_index(step, "./makesrcdisc")
        guard = next(i for i, command in enumerate(words) if "status" in command)
        self.assertLess(makedisc, makesrc)
        self.assertLess(makesrc, guard)
        make_web_step = [i for i, text in enumerate(runs) if command_index(text, "scripts/make_web.py") >= 0]
        self.assertTrue(make_web_step)
        self.assertLess(hits[0], make_web_step[0])


if __name__ == "__main__":
    unittest.main()
