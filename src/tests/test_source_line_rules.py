"""The BC64-side sources are TextEd text (D16, #129): every line of every tracked source under src/bdos and src/bcc64,
plus src/bc/runtime.basm and src/bc81asmc/bcOS/bcos.basm, obeys the ftool_text line rules: at most MAX_LINE_LENGTH
characters without the line ending, only tab and printable ASCII, and no line that is exactly one space (#257).
The files are found by pattern (git ls-files, or a directory walk without git), never by a fixed list or count."""
import os
import subprocess
import tempfile
import unittest

import ftool_text

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCOPE_DIRS = ("src/bdos", "src/bcc64")
SCOPE_FILES = ("src/bc/runtime.basm", "src/bc81asmc/bcOS/bcos.basm")
SCOPE_SUFFIXES = (".b", ".h", ".basm")


def in_scope(relative):
    """True for a repo-relative path (forward slashes) the line rules apply to."""
    relative = relative.replace(os.sep, "/")
    return relative.endswith(SCOPE_SUFFIXES) and (
        any(relative.startswith(folder + "/") for folder in SCOPE_DIRS) or relative in SCOPE_FILES)


def tracked_sources():
    """Repo-relative paths of the in-scope sources: tracked ones from git, else every file under the scope."""
    try:
        listed = subprocess.run(["git", "-C", ROOT, "ls-files", "--"] + list(SCOPE_DIRS) + list(SCOPE_FILES),
                                capture_output=True, check=True).stdout.decode("utf-8", "replace").splitlines()
    except (OSError, subprocess.CalledProcessError):
        listed = []
        for folder in SCOPE_DIRS:
            for dirpath, _dirs, names in os.walk(os.path.join(ROOT, folder)):
                for name in names:
                    listed.append(os.path.relpath(os.path.join(dirpath, name), ROOT))
        listed += list(SCOPE_FILES)
    return sorted({path.replace(os.sep, "/") for path in listed if in_scope(path)
                   and os.path.isfile(os.path.join(ROOT, path))})


def line_problems(path):
    """[(line number, length, reason)] for every line of the file at path that breaks a line rule."""
    with open(path, "rb") as handle:
        data = handle.read()
    lines = data.replace(b"\r\n", b"\n").split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    problems = []
    for number, line in enumerate(lines, start=1):
        if len(line) > ftool_text.MAX_LINE_LENGTH:
            problems.append((number, len(line), "over %d characters" % ftool_text.MAX_LINE_LENGTH))
        bad = sorted({byte for byte in line if byte not in ftool_text.ALLOWED_BYTES})
        if bad:
            problems.append((number, len(line), "byte 0x%02x is not tab or printable ASCII" % bad[0]))
        if line == ftool_text.BLANK_TEXT:
            problems.append((number, len(line), "a line of exactly one space"))
    return problems


def format_problems(path, problems):
    relative = os.path.relpath(path, ROOT).replace(os.sep, "/")
    return ["%s:%d: %d characters, %s" % (relative, number, length, reason) for number, length, reason in problems]


class SourceLineRulesTests(unittest.TestCase):
    def test_tracked_sources_follow_line_rules(self):
        report = []
        for relative in tracked_sources():
            path = os.path.join(ROOT, relative)
            report += format_problems(path, line_problems(path))
        if report:
            self.fail("%d line(s) break the source line rules:\n%s" % (len(report), "\n".join(report)))

    def test_checker_reports_an_over_long_line_and_a_lone_space(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "sample.b")
            with open(path, "wb") as handle:
                handle.write(b"ok line\r\n" + b"x" * 81 + b"\r\n" + b" \n" + b"\tfine\tline\n")
            problems = line_problems(path)
        self.assertEqual([(2, 81, "over 80 characters"), (3, 1, "a line of exactly one space")], problems)
        self.assertIn("2: 81 characters", format_problems(path, problems)[0])


if __name__ == "__main__":
    unittest.main()
