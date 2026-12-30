#!/usr/bin/env python3
"""Run the component test suites and report one line per suite.

Suites: emulator, ftool, assembler, compiler, release (group "unit") and e2e (group "e2e").

Usage (from any directory):
    python3 run_tests.py [--group unit|e2e|all] [--no-build] [--update-golden]
                         [--machine NAME]
                         [--tier full|quick|happy] [--area NAME ...] [--jobs N] [--changed REF]
                         [--module NAME ...] [--timings FILE]

Each suite runs as a subprocess with the interpreter that started this script and
with its own working directory, because the suites use flat imports.
The src suites are chosen by rule (see select_src_modules), not by a fixed file list.
When the environment variable GITHUB_STEP_SUMMARY names a file, a Markdown table
of the results is appended to it.
Before the e2e suite (--group e2e or all) the runner builds the ROM and the discs from source
(the pipeline below, run once in src/); --group unit never builds. --no-build skips the build; the
e2e suite then needs the ROM, src/os.bdd and the sources named in src/disc.bddmanifest to exist, and
when one is missing it is reported as FAIL with the missing path and the build command, and is not run.
If the build fails, e2e is reported FAIL (not run) and the other suites still run.
--update-golden sets BC64_UPDATE_GOLDEN=1 in the environment of the e2e suite only (never the unit
suites, and never this process's own environment), so the e2e tests rewrite their goldens instead of
comparing against them. It still builds first unless --no-build is given.
--machine NAME (bc64, bc64+, bc128) sets BC64_E2E_MACHINE=NAME in the environment of the e2e suite only: every
e2e emulator launch then adds --machine NAME (the unit suites are never affected). Goldens belong to the default
profile, so a golden update (--update-golden or BC64_UPDATE_GOLDEN=1) on a non-default profile
(--machine, or an inherited BC64_E2E_MACHINE) exits with 2.
The e2e suite can be narrowed and parallelised (unit suites are never affected):
--tier happy runs only the happy-path tests listed in src/tests/e2e_areas.py (HAPPY);
--tier quick runs every e2e module except the slow ones (SLOW in the same file), of which it runs
only the happy-path tests (with --changed, a slow module whose source pin or test file changed runs
whole); it prints how many slow modules it left out. Quick includes happy.
--tier full (the default) runs every e2e test.
--area NAME (repeatable; emulator, assembler, compiler, bcos, bdos, bcc64) runs only the e2e modules of
those areas (the map is src/tests/e2e_areas.py); without it every e2e module runs, including one
the map doesn't know yet.
--jobs N (default: the number of CPUs) runs the e2e suite as one unittest process per module, up
to N at a time, and merges the results into one e2e line and table row with the same counts and
wording as a single-process run; the output of failing modules is printed. --jobs 1 runs the e2e
suite in one process, and --update-golden always does (goldens are shared between modules).
--changed REF runs only the e2e modules the change since REF selects (module level, see
src/tests/e2e_areas.py; a changed path selects the modules that exercise it, not its whole area): the files of
`git diff --name-only $(git merge-base REF HEAD)` (committed and uncommitted changes of tracked
files) plus untracked, not-ignored files, mapped to modules by src/tests/e2e_areas.py. A slow module
runs whole in the quick tier when its test file, a data pin or a helper it imports changed; a selection
the quick tier trims to nothing passes without building. It combines with --tier and excludes --area (exit 2). When no area is
affected e2e is reported PASS ("not run, no e2e area affected since REF") and nothing is built; an
unknown REF exits with 2. The selected areas and the number of modules are printed before the e2e suite runs.
--module NAME (repeatable; the "tests." prefix is optional) runs those e2e modules whole, in one process
each, and nothing else of the e2e suite. It is how an agent runs its own e2e modules through the runner.
It excludes --area, --changed and a tier other than full, and needs the e2e suite (exit 2, with a message
naming --module, also for an unknown module).
Every subprocess the runner starts holds one test slot (machine-wide flock files; BC16_TEST_SLOTS = count, default the
CPU count, 0 disables; BC16_TEST_SLOTS_DIR = directory, default ~/.cache/bc16-run-tests), so concurrent runs never run
more than that many test processes together; a run that has to wait prints one line.
--timings FILE times every run unit and writes a Markdown table to FILE: one row per unit test module
(the emulator, ftool, assembler, compiler and release suites then run one process per module instead of
one discover; a module that fails alone fails its suite), per e2e run unit (a module, or a slow module's
happy ids; every unit is then its own process, also with --jobs 1) and for the build. Each row has the
suite, the unit, its kind (whole / happy ids), the wall seconds, the result and the 1-minute load average
at its start and end (blank without /proc/loadavg). The header records the UTC time, the commit, the CPU
count, --jobs, the command line and the total wall time; a totals row per suite follows. Rows are appended
as units finish; at the end the file is rewritten sorted by seconds, slowest first. When
GITHUB_STEP_SUMMARY names a file, the table is appended to it too. Without --timings nothing changes.
Exit code is 0 only if every selected suite passes. Standard library only.
"""

import argparse
import concurrent.futures
import contextlib
import fnmatch
import glob
import importlib.util
import os
import re
import subprocess
import sys
import threading
import time

try:
    import fcntl
except ImportError:  # Windows Git Bash: no semaphore, same behaviour as before slots
    fcntl = None

ROOT = os.path.dirname(os.path.abspath(__file__))

GROUPS = ("unit", "e2e", "all")

MANIFEST = os.path.join(ROOT, "src", "disc.bddmanifest")
BUILD_COMMAND = "./buildos && ./buildtools && ./buildapps && ./makedisc"
PIPELINE = "cd src && " + BUILD_COMMAND
# Built outputs the e2e suite needs besides the manifest sources, relative to src/.
BUILT_OUTPUTS = ("bc81asmc/bcOS/bcos_v1_3_0.b81", "os.bdd", "utils.bdd",
                  "bcc.bdd", "basm.bdd", "work.bdd")

E2E_AREAS_PATH = os.path.join(ROOT, "src", "tests", "e2e_areas.py")


def load_e2e_areas(path=E2E_AREAS_PATH):
    """Load the e2e area map by file path (never as a package: src/ may be on sys.path)."""
    spec = importlib.util.spec_from_file_location("run_tests_e2e_areas", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


E2E_AREAS = load_e2e_areas()
TIERS = ("full", "quick", "happy")


def missing_disc_source(manifest_path=MANIFEST):
    """Return the first SOURCE file named in the disc manifest that doesn't exist, or None.

    The e2e tests read the build outputs that the manifest names (the linked .prg images and boot.sector);
    they are not committed, so a fresh clone has to build them first. Paths in the manifest
    are relative to its own folder; "-" (the generated catalog) has no source.
    """
    base = os.path.dirname(manifest_path)
    with open(manifest_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            columns = line.split()
            if len(columns) < 2 or columns[1] == "-":
                continue
            if not os.path.exists(os.path.join(base, columns[1])):
                return columns[1]
    return None


def missing_build_output(manifest_path=MANIFEST):
    """Return the first built file the e2e suite needs that doesn't exist, or None.

    Checks the manifest sources first, then those of utils.bddmanifest next to it (if any),
    then the boot ROM, os.bdd and utils.bdd (paths relative to src/,
    which is the manifest's folder).
    """
    missing = missing_disc_source(manifest_path)
    if missing:
        return missing
    utils_manifest = os.path.join(os.path.dirname(manifest_path), "utils.bddmanifest")
    if os.path.exists(utils_manifest):
        missing = missing_disc_source(utils_manifest)
        if missing:
            return missing
    base = os.path.dirname(manifest_path)
    for name in BUILT_OUTPUTS:
        if not os.path.exists(os.path.join(base, name)):
            return name
    return None


# Test slots: a machine-wide semaphore (N flock'ed files) so concurrent runs never run more than N test
# processes together. Held by the real subprocess path only (run_build, run_suite), never by injected runners.
SLOTS_ENV = "BC16_TEST_SLOTS"
SLOTS_DIR_ENV = "BC16_TEST_SLOTS_DIR"
SLOT_POLL_SECONDS = 0.2
_slot_notice = threading.Lock()
_slot_noticed = False


class SlotError(OSError):
    """The slot directory or a slot file cannot be used; the run fails rather than go unthrottled."""


def slot_count(environ=None):
    """Number of test slots: BC16_TEST_SLOTS (0 disables), else the CPU count."""
    value = (os.environ if environ is None else environ).get(SLOTS_ENV, "").strip()
    if value:
        try:
            return max(0, int(value))
        except ValueError:
            pass
    return os.cpu_count() or 1


def slot_dir(environ=None):
    environ = os.environ if environ is None else environ
    if environ.get(SLOTS_DIR_ENV):
        return environ[SLOTS_DIR_ENV]
    cache = environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache, "bc16-run-tests")


def _try_slot(directory, count):
    """Lock the first free slot file; returns its open file or None."""
    for number in range(count):
        handle = open(os.path.join(directory, "slot-%d" % number), "a+")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:  # EWOULDBLOCK/EAGAIN: slot held by someone else, try the next
            handle.close()
        except BaseException:  # any other flock error is real: surface it, never spin on it
            handle.close()
            raise
    return None


@contextlib.contextmanager
def test_slot(environ=None, sleep=time.sleep):
    """Hold one test slot for the body; waits (printing one line per run) when none is free.

    Yields the locked file (None when slots are disabled or unsupported): pass its fileno() to the
    child as pass_fds so the lock lives until the child exits, even when this process dies first.
    An unusable slot directory raises SlotError (an OSError) instead of running unthrottled."""
    global _slot_noticed
    count = slot_count(environ)
    if fcntl is None or count <= 0:
        yield None
        return
    directory = slot_dir(environ)
    try:
        os.makedirs(directory, exist_ok=True)
        handle = _try_slot(directory, count)
    except OSError as error:
        raise SlotError("test slot directory %s is unusable (%s); fix it or set %s/%s=0"
                        % (directory, error, SLOTS_DIR_ENV, SLOTS_ENV)) from error
    while handle is None:
        with _slot_notice:
            if not _slot_noticed:
                _slot_noticed = True
                print("waiting for a test slot (%d slots in %s)" % (count, directory), flush=True)
        sleep(SLOT_POLL_SECONDS)
        handle = _try_slot(directory, count)
    try:
        yield handle
    finally:
        handle.close()  # closing releases the flock; a dead holder releases it too


def _slot_fds(slot):
    """The descriptors the child inherits: the locked slot file, so the lock outlives a dead runner."""
    return () if slot is None else (slot.fileno(),)


def run_build(root=ROOT):
    """Build the ROM and the discs from source. Returns (passed, summary, output, returncode)."""
    try:
        with test_slot() as slot:
            completed = subprocess.run(
                ["bash", "-c", BUILD_COMMAND],
                pass_fds=_slot_fds(slot),
                cwd=os.path.join(root, "src"),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
            )
    except OSError as error:
        return False, "could not start bash (%s)" % error, "", -1
    summary = "built" if completed.returncode == 0 else "exit code %d" % completed.returncode
    return completed.returncode == 0, summary, completed.stdout or "", completed.returncode


def select_src_modules(src_dir):
    """Partition the test modules under src_dir into {suite name: [module names]}.

    Tests live in a tests/ package of their tool:
    e2e:      tests/test_e2e_*.py and tests/test_bc64_smoke.py
    ftool:    tests/test_ftool.py
    emulator: bc64/tests/test_*.py and every other tests/test_*.py
    Module names are importable with src_dir as the working directory.
    """
    e2e, ftool, emulator = [], [], []
    for path in sorted(glob.glob(os.path.join(src_dir, "tests", "test_*.py"))):
        module = "tests." + os.path.splitext(os.path.basename(path))[0]
        if module.startswith("tests.test_e2e_") or module == "tests.test_bc64_smoke":
            e2e.append(module)
        elif module == "tests.test_ftool":
            ftool.append(module)
        else:
            emulator.append(module)
    bc64 = [
        "bc64.tests." + os.path.splitext(os.path.basename(path))[0]
        for path in sorted(glob.glob(os.path.join(src_dir, "bc64", "tests", "test_*.py")))
    ]
    return {"emulator": bc64 + emulator, "ftool": ftool, "e2e": e2e}


def build_suites(root=ROOT):
    """Return [(name, group, cwd relative to root, unittest arguments)] in report order."""
    modules = select_src_modules(os.path.join(root, "src"))
    discover = ["discover", "-s", "tests", "-t", ".", "-p", "*_tests.py"]
    return [
        ("emulator", "unit", "src", modules["emulator"]),
        ("ftool", "unit", "src", modules["ftool"]),
        ("assembler", "unit", os.path.join("src", "bc81asmc"), discover),
        ("compiler", "unit", os.path.join("src", "bc"), discover),
        ("release", "unit", "scripts", ["discover", "-s", "tests", "-t", ".", "-p", "test_*.py"]),
        ("e2e", "e2e", "src", modules["e2e"]),
    ]


def filter_suites(suites, group):
    """Keep the suites belonging to group ("all" keeps every suite)."""
    if group == "all":
        return list(suites)
    return [suite for suite in suites if suite[1] == group]


RAN_RE = re.compile(r"^Ran (\d+) tests?\b", re.MULTILINE)
STATUS_RE = re.compile(r"^(OK|FAILED)\b.*$", re.MULTILINE)


def check_parsy():
    """Return True if parsy can be imported by this interpreter (without importing it)."""
    return importlib.util.find_spec("parsy") is not None


def summarise(output, returncode):
    """Build the human-readable summary from unittest's output."""
    ran = RAN_RE.findall(output)
    statuses = STATUS_RE.findall(output)
    status_line = ""
    matches = list(STATUS_RE.finditer(output))
    if matches:
        status_line = matches[-1].group(0).strip()
    parts = []
    if ran:
        parts.append("Ran %s tests" % ran[-1])
    if status_line:
        parts.append(status_line)
    if not parts or (returncode != 0 and not statuses):
        parts.append("exit code %d" % returncode)
    return ", ".join(parts)


COUNT_RE = re.compile(r"(failures|errors|skipped|expected failures|unexpected successes)=(\d+)")


def parse_counts(output, returncode):
    """Parse unittest output into a dict of counts, or None if no "Ran" line (crash)."""
    ran = RAN_RE.findall(output)
    if not ran:
        return None
    counts = {"ran": int(ran[-1]), "failures": 0, "errors": 0, "skipped": 0,
              "expected failures": 0, "unexpected successes": 0}
    matches = list(STATUS_RE.finditer(output))
    if matches:
        for key, value in COUNT_RE.findall(matches[-1].group(0)):
            counts[key] = int(value)
    return counts


def run_suite(name, rel_cwd, args, env=None):
    """Run one suite; env, when given, is the child's full environment. Returns (passed, summary, captured_output, returncode)."""
    cwd = os.path.join(ROOT, rel_cwd)
    command = [sys.executable, "-m", "unittest"] + list(args)
    try:
        with test_slot() as slot:
            completed = subprocess.run(
                command,
                pass_fds=_slot_fds(slot),
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
            )
    except OSError as error:
        return False, "could not start (%s)" % error, "", -1
    output = completed.stdout or ""
    passed = completed.returncode == 0
    return passed, summarise(output, completed.returncode), output, completed.returncode


def select_e2e(modules, tier="full", areas=None, area_map=E2E_AREAS, pinned=()):
    """Return the e2e run units [(module, unittest ids)] for a tier and an optional area filter.

    areas (None = no filter) keeps the modules of those areas only; without it every module is
    kept, unmapped ones too. tier "happy" replaces each module by its happy-path ids (modules
    without any are dropped); tier "quick" runs each module whole except those in SLOW, which
    run their happy-path ids only (dropped when they have none) unless pinned (a changed source
    pin or test file, see area_map.pinned_modules), which run whole; tier "full" runs each module whole.
    """
    units = []
    for module in modules:
        if areas and area_map.area_of_module(module) not in areas:
            continue
        if tier == "happy":
            ids = ["tests." + test_id for test_id in area_map.happy_ids(module)]
            if ids:
                units.append((module, ids))
        elif (tier == "quick" and area_map.is_slow(module)
              and module.removeprefix("tests.") not in pinned):
            ids = ["tests." + test_id for test_id in area_map.happy_ids(module)]
            if ids:
                units.append((module, ids))
        else:
            units.append((module, [module]))
    return units


class BadRef(Exception):
    """The --changed REF is not a revision with a merge base with HEAD."""


def _git_lines(args, cwd):
    completed = subprocess.run(["git"] + args, cwd=cwd, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        raise BadRef((completed.stderr or "").strip() or "git %s failed" % args[0])
    return [line for line in completed.stdout.splitlines() if line.strip()]


def git_changed_paths(ref, cwd=ROOT):
    """Repo-relative paths changed since the merge base of ref and HEAD.

    Committed and uncommitted changes of tracked files, plus untracked files that are not
    ignored. Raises BadRef when ref is not a revision (or shares no history with HEAD).
    """
    try:
        base = _git_lines(["merge-base", ref, "HEAD"], cwd)
    except OSError as error:
        raise BadRef("could not run git (%s)" % error)
    if not base:
        raise BadRef("no merge base with HEAD")
    paths = _git_lines(["diff", "--name-only", base[0]], cwd)
    paths += _git_lines(["ls-files", "--others", "--exclude-standard"], cwd)
    return sorted(set(paths))


def changed_e2e_areas(paths, modules, area_map=E2E_AREAS):
    """Sorted areas affected by the paths that own at least one of the e2e modules."""
    triggered = area_map.areas_for_paths(paths)
    return [area for area in area_map.areas_with_modules(modules) if area in triggered]


def changed_e2e_modules(paths, modules, area_map=E2E_AREAS):
    """The e2e modules (of the list, in its order) that the changed paths select (module level)."""
    selected = set(area_map.modules_for_paths(paths, modules))
    return [m for m in modules if m.removeprefix("tests.") in selected]


def changed_pinned_modules(paths, modules, area_map=E2E_AREAS):
    """Bare names of the modules a change pins whole in the quick tier: a slow module whose own test
    file or source pin changed, whose declared data pin (MODULE_USES) matches a changed path, or that
    imports (transitively) a changed non-global helper in src/tests. A global path (the harness, e2e_areas.py,
    the runner) selects every module but pins none: slow modules keep the quick-tier trimming."""
    pinned = set(area_map.pinned_modules(paths))
    bare = [m.removeprefix("tests.") for m in modules]
    for path in paths:
        path = path.replace("\\", "/")
        for module in bare:
            pins = area_map.MODULE_USES.get(module, {}).get("pins", ())
            if area_map.is_slow(module) and any(fnmatch.fnmatchcase(path, pin) for pin in pins):
                pinned.add(module)
        directory, _, name = path.rpartition("/")
        if (directory == "src/tests" and name.endswith(".py")
                and area_map._rule_areas(path) is None):
            pinned |= {m for m in area_map.importers(name[:-3], bare) if area_map.is_slow(m)}
    return pinned


def format_status(counts, passed):
    """unittest's final status line ("OK (...)" / "FAILED (...)") for merged counts."""
    keys = ("skipped", "expected failures", "unexpected successes")
    if not passed:
        keys = ("failures", "errors") + keys
    infos = ["%s=%d" % (key, counts[key]) for key in keys if counts[key]]
    status = "OK" if passed else "FAILED"
    return status + (" (%s)" % ", ".join(infos) if infos else "")


def merge_results(units, results, seconds=0.0):
    """Merge per-module results [(passed, summary, output, returncode)] into one suite result.

    Returns (passed, summary, output, returncode) like run_suite: output holds the failing
    modules' own output followed by one unittest-style "Ran N tests" / status footer, so
    summarise and parse_counts read the merged totals. A module without a "Ran" line (a crash)
    counts as one error.
    """
    total = {"ran": 0, "failures": 0, "errors": 0, "skipped": 0,
             "expected failures": 0, "unexpected successes": 0}
    passed = True
    failing = []
    for (module, _ids), (unit_passed, _summary, output, returncode) in zip(units, results):
        counts = parse_counts(output, returncode)
        if counts is None:
            total["errors"] += 1
        else:
            for key in total:
                total[key] += counts[key]
        if not unit_passed:
            passed = False
            failing.append("=== %s (exit code %d) ===\n%s%s" % (
                module, returncode, output, "" if output.endswith("\n") else "\n"))
    returncode = 0 if passed else 1
    footer = "-" * 70 + "\nRan %d test%s in %.3fs\n\n%s\n" % (
        total["ran"], "" if total["ran"] == 1 else "s", seconds, format_status(total, passed))
    output = "".join(failing) + footer
    return passed, summarise(output, returncode), output, returncode


def read_loadavg(path="/proc/loadavg"):
    """The 1-minute load average as text, or "" where it is not available."""
    try:
        with open(path, encoding="ascii") as handle:
            return handle.read().split()[0]
    except (OSError, IndexError):
        return ""


def git_head(cwd=ROOT):
    """The commit hash of HEAD, or "unknown"."""
    try:
        completed = subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   encoding="utf-8", errors="replace")
    except OSError:
        return "unknown"
    return completed.stdout.strip() or "unknown" if completed.returncode == 0 else "unknown"


TIMINGS_COLUMNS = "| Suite | Run unit | Kind | Seconds | Result | Load at start | Load at end |"
TIMINGS_RULE = "|---|---|---|---|---|---|---|"


class Timings:
    """The --timings table: rows appended to the file as run units finish, sorted at finish()."""

    def __init__(self, path, command, jobs, clock=time.monotonic, loadavg=read_loadavg):
        self.path = path
        self.command = command
        self.jobs = jobs
        self.clock = clock
        self.loadavg = loadavg
        self.lock = threading.Lock()
        self.rows = []     # (seconds, line)
        self.totals = []   # (suite, seconds, passed)
        self.started = clock()
        self.utc = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        self.commit = git_head()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.header("running") + TIMINGS_COLUMNS + "\n" + TIMINGS_RULE + "\n")

    def header(self, wall):
        return ("# Test timings\n\n- time (UTC): %s\n- commit: %s\n- CPUs: %s\n- jobs: %d\n"
                "- command: %s\n- total wall: %s\n\n" % (
                    self.utc, self.commit, os.cpu_count(), self.jobs, self.command, wall))

    def timed(self, suite, unit, kind, call):
        """Run call() -> (passed, ...) and record a row for it."""
        load_start = self.loadavg()
        started = self.clock()
        result = call()
        seconds = self.clock() - started
        line = "| %s | %s | %s | %.1f | %s | %s | %s |" % (
            suite, unit, kind, seconds, "PASS" if result[0] else "FAIL", load_start, self.loadavg())
        with self.lock:
            self.rows.append((seconds, line))
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        return result

    def suite_total(self, suite, seconds, passed):
        with self.lock:
            self.totals.append((suite, seconds, passed))

    def render(self):
        wall = "%.1f s" % (self.clock() - self.started)
        lines = [self.header(wall) + TIMINGS_COLUMNS, TIMINGS_RULE]
        lines += [line for _seconds, line in sorted(self.rows, key=lambda row: -row[0])]
        lines += ["", "| Suite | Total seconds | Result |", "|---|---|---|"]
        lines += ["| %s | %.1f | %s |" % (suite, seconds, "PASS" if passed else "FAIL")
                  for suite, seconds, passed in self.totals]
        return "\n".join(lines) + "\n"

    def finish(self, summary_path=None):
        """Rewrite the file sorted, slowest first; append the table to the job summary if given."""
        text = self.render()
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(text)
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as handle:
                handle.write(text.replace("# Test timings", "### Test timings", 1) + "\n")


def unit_modules(root, rel_cwd, args):
    """The unit test modules a suite runs: its own module list, or the files its discover finds."""
    if not args or args[0] != "discover":
        return list(args)
    start = args[args.index("-s") + 1]
    pattern = args[args.index("-p") + 1]
    prefix = start.replace(os.sep, ".").replace("/", ".")
    return ["%s.%s" % (prefix, os.path.splitext(os.path.basename(path))[0])
            for path in sorted(glob.glob(os.path.join(root, rel_cwd, start, pattern)))]


def run_unit_modules(name, rel_cwd, args, runner, timings, root=ROOT):
    """Run a unit suite one process per module (for --timings); a failing module fails the suite."""
    modules = unit_modules(root, rel_cwd, args)
    started = time.monotonic()
    results = [timings.timed(name, module, "whole", lambda module=module: runner(name, rel_cwd, [module]))
               for module in modules]
    return merge_results([(module, [module]) for module in modules], results,
                         time.monotonic() - started)


def select_modules(modules, wanted):
    """The e2e run units [(module, [module])] for the --module names, in suite order."""
    return [(module, [module]) for module in modules if module in wanted]


def run_e2e(name, rel_cwd, units, runner, env=None, jobs=1, timings=None):
    """Run the e2e units: one call with every id when jobs is 1 (or one unit), else one call per
    unit with up to jobs at a time, merged by merge_results. With timings every unit is its own call."""
    def call(args):
        if env is None:
            return runner(name, rel_cwd, args)
        return runner(name, rel_cwd, args, env=env)

    if timings is None and (jobs <= 1 or len(units) <= 1):
        return call([test_id for _module, ids in units for test_id in ids])

    def run_unit(module, ids):
        if timings is None:
            return call(ids)
        kind = "whole" if ids == [module] else "happy ids"
        return timings.timed(name, module, kind, lambda: call(ids))

    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(run_unit, module, ids) for module, ids in units]
        results = [future.result() for future in futures]
    return merge_results(units, results, time.monotonic() - started)


def positive_int(text):
    """argparse type: an integer >= 1."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not an integer: %r" % text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1: %r" % text)
    return value


def render_table(results):
    """Render results [(name, passed, counts_or_None, returncode)] as a Markdown table."""
    lines = [
        "| Suite | Result | Tests | Failures | Errors | Skipped | Expected failures |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, passed, counts, returncode in results:
        result = "PASS" if passed else "FAIL"
        if counts is None:
            lines.append("| %s | %s | exit code %d | - | - | - | - |"
                         % (name, result, returncode))
        else:
            lines.append("| %s | %s | %d | %d | %d | %d | %d |" % (
                name, result, counts["ran"], counts["failures"], counts["errors"],
                counts["skipped"], counts["expected failures"]))
    return "\n".join(lines) + "\n"


def write_summary(results, path):
    """Append the Markdown table to path; do nothing if path is empty or None."""
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("### Test results\n\n" + render_table(results) + "\n")


def machine_profiles():
    """The emulator's machine profile names and default."""
    src = os.path.join(ROOT, "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from bc64 import bc64_machine
    return list(bc64_machine.MACHINES), bc64_machine.DEFAULT_MACHINE


def main(argv=None, suites=None, runner=run_suite, environ=None, manifest=MANIFEST, build=run_build,
         changed_paths=git_changed_paths):
    machine_names, default_machine = machine_profiles()
    parser = argparse.ArgumentParser(description="Run the component test suites.")
    parser.add_argument("--group", choices=GROUPS, default="all",
                        help="unit = emulator/ftool/assembler/compiler/release, e2e = end-to-end, all = both")
    parser.add_argument("--no-build", action="store_true",
                        help="don't build the ROM and discs before the e2e suite (they must already exist)")
    parser.add_argument("--update-golden", action="store_true",
                        help="rewrite the e2e goldens: sets BC64_UPDATE_GOLDEN=1 for the e2e suite only "
                             "(still builds first unless --no-build); implies --jobs 1")
    parser.add_argument("--machine", metavar="NAME", default=None,
                        help="run the e2e suite on this machine profile (%s): sets BC64_E2E_MACHINE for the "
                             "e2e suite only; golden updates require the default profile (%s)"
                             % (", ".join(machine_names), default_machine))
    parser.add_argument("--tier", choices=TIERS, default="full",
                        help="e2e tier: full = every e2e test (default), quick = full without the slow "
                             "modules (their happy-path tests only), happy = only the happy-path "
                             "tests listed in src/tests/e2e_areas.py")
    parser.add_argument("--area", action="append", choices=E2E_AREAS.AREAS, metavar="NAME",
                        help="run only the e2e modules of this area (repeatable; one of %s); "
                             "default: every e2e module" % ", ".join(E2E_AREAS.AREAS))
    parser.add_argument("--jobs", type=positive_int, default=max(1, os.cpu_count() or 1),
                        metavar="N",
                        help="run up to N e2e modules at once, one process each, results merged "
                             "(default: the number of CPUs, %(default)s); --update-golden forces 1")
    parser.add_argument("--changed", metavar="REF",
                        help="run only the e2e modules the change since REF selects (merge base "
                             "with HEAD, uncommitted and untracked files included; a path selects "
                             "the modules that exercise it, not its whole area); combines with --tier, excludes --area; "
                             "nothing affected = e2e passes without building")
    parser.add_argument("--module", action="append", metavar="NAME",
                        help="run only this e2e module, whole (repeatable; the tests. prefix is optional); "
                             "excludes --area, --changed and a tier other than full")
    parser.add_argument("--timings", metavar="FILE",
                        help="write a Markdown table of the wall time of every run unit (unit module, e2e "
                             "module or happy ids, build) to FILE; every unit then runs as its own process")
    options = parser.parse_args(argv)
    if options.changed is not None and options.area:
        parser.error("--changed and --area are mutually exclusive")
    wanted_modules = None
    if options.module:
        if options.area or options.changed is not None or options.tier != "full":
            parser.error("--module excludes --area, --changed and a --tier other than full")
        if options.group == "unit":
            parser.error("--module needs the e2e suite (--group e2e or all)")
        wanted_modules = {m if m.startswith("tests.") else "tests." + m for m in options.module}
    changed_list = None
    if options.changed is not None:
        try:
            changed_list = changed_paths(options.changed)
        except BadRef as error:
            parser.error("--changed %s: not a usable revision (%s)" % (options.changed, error))
    jobs = 1 if options.update_golden else options.jobs
    environ = os.environ if environ is None else environ
    if options.machine is not None and options.machine not in machine_names:
        parser.error("--machine %s: unknown machine (known: %s)" % (options.machine, ", ".join(machine_names)))

    if not check_parsy():
        sys.stderr.write(
            "parsy is not installed for %s.\n"
            "Install it with: pip install -e .\n" % sys.executable)
        return 1

    if suites is None:
        suites = build_suites()
    selected = filter_suites(suites, options.group)
    if wanted_modules is not None:
        known = {m for entry in selected if entry[0] == "e2e" for m in entry[3]}
        unknown = sorted(wanted_modules - known)
        if unknown:
            parser.error("--module %s: unknown e2e module (known: %s)" % (
                ", ".join(unknown), ", ".join(sorted(m.removeprefix("tests.") for m in known))))
    timings = None
    if options.timings:
        timings = Timings(options.timings, "run_tests.py " + " ".join(sys.argv[1:] if argv is None else argv),
                          jobs)
    # The golden-protection refusal only matters when the e2e suite is selected (the option is e2e-only).
    if any(entry[0] == "e2e" for entry in selected):
        effective_machine = options.machine if options.machine is not None else environ.get("BC64_E2E_MACHINE")
        effective_update = options.update_golden or environ.get("BC64_UPDATE_GOLDEN") == "1"
        if effective_update and effective_machine not in (None, "", default_machine):
            parser.error(f"a golden update on machine {effective_machine} is refused: "
                         f"golden updates require the default profile {default_machine}")
    # The e2e suite's run units after the tier and area filters; its args become their ids.
    e2e_units = {}
    unaffected = set()  # e2e suite index when --changed selects no module
    trimmed = set()  # e2e suite index when the quick tier trims the --changed selection to nothing (quick only)
    for index, (name, group, rel_cwd, args) in enumerate(selected):
        if name == "e2e" and args:
            areas = options.area
            chosen = None
            if changed_list is not None:
                chosen = changed_e2e_modules(changed_list, args)
                areas = sorted({E2E_AREAS.area_of_module(m) for m in chosen} - {None})
                print("%-10s changed since %s: %s" % ("e2e", options.changed, ", ".join(areas) or "no area"))
                if chosen:
                    print("%-10s changed since %s: %d module(s) selected" % (
                        "e2e", options.changed, len(chosen)))
                sys.stdout.flush()
            if wanted_modules is not None:
                units = select_modules(args, wanted_modules)
            elif changed_list is not None and not chosen:
                unaffected.add(index)
                units = []
            else:
                pinned = (changed_pinned_modules(changed_list, args)
                          if changed_list is not None else ())
                if chosen is None:
                    units = select_e2e(args, options.tier, areas, pinned=pinned)
                else:
                    units = select_e2e(chosen, options.tier, None, pinned=pinned)
                if chosen is not None and not units and options.tier == "quick":
                    trimmed.add(index)
            e2e_units[index] = units
            if options.tier == "quick" and index not in unaffected:
                left_out = sum(1 for m in (chosen if chosen is not None else args)
                               if E2E_AREAS.is_slow(m)
                               and m.removeprefix("tests.") not in pinned
                               and (chosen is not None or not areas
                                    or E2E_AREAS.area_of_module(m) in areas))
                if left_out:
                    print("%-10s quick tier: %d slow module(s) left out or cut to happy tests; "
                          "--tier full runs them" % ("e2e", left_out))
                    sys.stdout.flush()
            selected[index] = (name, group, rel_cwd, [i for _m, ids in units for i in ids])

    all_passed = True
    results = []
    build_failed = False
    if not options.no_build and any(suite[0] == "e2e" and suite[3] for suite in selected):
        print("%-10s ..." % "build")
        sys.stdout.flush()
        if timings is None:
            passed, summary, output, returncode = build()
        else:
            passed, summary, output, returncode = timings.timed("build", "build", "whole", build)
        build_failed = not passed
        print("%-10s %s: %s" % ("build", "PASS" if passed else "FAIL", summary))
        if not passed and output:
            sys.stdout.write(output)
            if not output.endswith("\n"):
                sys.stdout.write("\n")
        sys.stdout.flush()
        all_passed = passed
    for index, (name, _group, rel_cwd, args) in enumerate(selected):
        suite_started = time.monotonic()
        is_e2e = name == "e2e" and bool(args)
        missing = missing_build_output(manifest) if is_e2e and not build_failed else None
        if index in unaffected:
            passed, summary, output, returncode = True, "not run, no e2e area affected since %s" % (
                options.changed), "", 0
        elif index in trimmed:
            passed, summary, output, returncode = True, (
                "not run, the selected modules have no quick-tier tests (--tier full runs them)"), "", 0
        elif not args and index in e2e_units:
            passed, summary, output, returncode = False, "no e2e tests selected (tier %s, area %s)" % (
                options.tier, ", ".join(options.area or ["any"])), "", -1
        elif not args:
            passed, summary, output, returncode = False, "no test modules found", "", -1
        elif is_e2e and build_failed:
            passed, output, returncode = False, "", -1
            summary = "not run, the build failed"
        elif missing:
            passed, output, returncode = False, "", -1
            summary = "not run, %s is missing; build it first with: %s" % (missing, PIPELINE)
        elif index in e2e_units:
            golden_env = None
            if options.update_golden or options.machine is not None:
                golden_env = dict(os.environ)
                if options.update_golden:
                    golden_env["BC64_UPDATE_GOLDEN"] = "1"
                if options.machine is not None:
                    golden_env["BC64_E2E_MACHINE"] = options.machine
            passed, summary, output, returncode = run_e2e(
                name, rel_cwd, e2e_units[index], runner, env=golden_env, jobs=jobs, timings=timings)
        elif timings is not None:
            passed, summary, output, returncode = run_unit_modules(name, rel_cwd, args, runner, timings)
        else:
            passed, summary, output, returncode = runner(name, rel_cwd, args)
        if timings is not None:
            timings.suite_total(name, time.monotonic() - suite_started, passed)
        all_passed = all_passed and passed
        results.append((name, passed, parse_counts(output, returncode), returncode))
        label = "PASS" if passed else "FAIL"
        print("%-10s %s: %s" % (name, label, summary))
        if not passed and output:
            # Show the failing suite's own output so the failures are visible.
            sys.stdout.write(output)
            if not output.endswith("\n"):
                sys.stdout.write("\n")
        sys.stdout.flush()

    write_summary(results, environ.get("GITHUB_STEP_SUMMARY"))
    if timings is not None:
        timings.finish(environ.get("GITHUB_STEP_SUMMARY"))
    print("ALL PASSED" if all_passed else "SOME SUITES FAILED")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
