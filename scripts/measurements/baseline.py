#!/usr/bin/env python3
"""Baseline of the emulator: guest instructions and native seconds of three workloads (#299, D-13).

Usage: python3 scripts/measurements/baseline.py [--machine bc64|bc64+|bc128] [--commit TEXT] [--root PATH]
       [--workload boot|compile|link] ... [--repeat N]

--root measures another built tree (its emulator, discs and sources; default: the tree of this script). --workload
runs only the named workloads (repeatable; default all three). --repeat runs them N times in turn and prints every
value and the median of the seconds and of instructions/s, with the 1-minute load average at the start of each run.
Instructions/s is the instructions a session executed divided by its seconds (not the net count of the table).

Needs a built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc). Takes tens of minutes.
Every session runs alone, in this process, on temp copies of the discs (the tree is never written):
  1. boot to `A>`: ROM, A = os.bdd, B = a blank disc, no keys; the run ends at the end of the input;
  2. `texted.b` compile: A = bcc.bdd, B = work.bdd with TEXTED.B and its headers. `bcc`, `bcc2` and `bcc3` run as three
     sessions, each one pass with the `-s` switch (so the pass does not chain on to the next one and each share
     measures one pass); each starts from the B image the one before left. Each pass's share is its session minus a
     boot-and-`exit` session on the same discs (the #107 D6 difference method); the total is their sum;
  3. `BDOS.SYS` link: A = bcc.bdd, B = work.bdd with the four bdos objects; `b:`, `blink bdos`, `exit`; the share is
     the session minus a boot session with `b:` and `exit`.
A session that did not finish its work (an instruction-limit stop, a missing prompt, `error` in the output, a missing
`ok` or output file, a BDOS.PRG that differs from the built src/bdos/bdos.prg or has another sector count) makes the script exit 1 and print no
table. Output: a Markdown table of the workloads, then the latest src/bc/code_size.csv rows of the main programs.
See docs/01-emulator.md, "bc64 baseline (#299)".
"""
import argparse
import csv
import datetime
import io
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, 'src')
CODE_SIZE_CSV = os.path.join(SRC, 'bc', 'code_size.csv')

BOOT_LIMIT = 200000000           # the e2e default; a boot is a few million instructions
TEXTED_LIMIT = 2000000000        # test_e2e_bcc64_bcc_corpus_texted: the corpus libs' 200 M is below BCC's share alone
LINK_LIMIT = 900000000           # test_e2e_bcc64_blink
RANDOM_SEED = 0
PASSES = (('bcc', 'TEXTED.TOK'), ('bcc2', 'TEXTED.IR'), ('bcc3', 'TEXTED.O'))
BDOS_MODULES = ('bdos', 'bdio', 'bdioa', 'bdosa')
SIZE_PROGRAMS = ('prg/bdos', 'bcc64/bcc', 'bcc64/bcc2', 'bcc64/bcc3', 'bcc64/blink', 'prg/basm', 'prg/basm2',
                 'prg/texted', 'prg/cat', 'prg/cha', 'prg/cp', 'prg/format', 'prg/ls', 'prg/rm', 'prg/calc',
                 'prg/helloworld', 'prg/theodore')
END_HALT, END_INPUT, END_LIMIT = 'halt', 'input', 'limit'
WORKLOADS = ('boot', 'compile', 'link')


class BaselineError(Exception):
    """A session did not finish its work; no number is recorded."""


class SessionResult:
    """What one session left: instructions, wall seconds, how it ended, the printer bytes, B's catalog and path."""

    def __init__(self, instructions, seconds, end, output, names=(), b_path=None):
        self.instructions = instructions
        self.seconds = seconds
        self.end = end
        self.output = output
        self.names = list(names)
        self.b_path = b_path


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return value


def root_argument(argv):
    """The --root of a command line, or None; read before any emulator import, so the right tree is imported."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--root')
    return parser.parse_known_args(argv)[0].root


def parse_args(argv):
    from bc64.bc64_machine import MACHINES, DEFAULT_MACHINE
    parser = argparse.ArgumentParser(prog='baseline.py', description=__doc__.split('\n')[0])
    parser.add_argument('--machine', choices=list(MACHINES), default=DEFAULT_MACHINE,
                        help='machine profile the sessions run on (default %s)' % DEFAULT_MACHINE)
    parser.add_argument('--commit', metavar='TEXT', help='commit text for the table (default: git rev-parse HEAD)')
    parser.add_argument('--root', metavar='PATH', help='built tree to measure (default: the tree of this script)')
    parser.add_argument('--workload', action='append', choices=WORKLOADS,
                        help='workload to run (repeatable; default: all)')
    parser.add_argument('--repeat', metavar='N', type=positive,
                        help='run N times; print every value, the medians, instructions/s and the load average')
    args = parser.parse_args(argv)
    args.workload = [name for name in WORKLOADS if name in (args.workload or WORKLOADS)]
    return args


def pass_keys(command):
    """The typed line of one compiler pass on texted: `-s` stops the chain after it, so each share is one pass."""
    return ('%s b:texted -s\nexit\n' % command).encode('ascii')


def share(session, boot):
    """Guest instructions a session used on top of the boot-and-exit session on the same discs."""
    return session.instructions - boot.instructions


def check_session(label, result, markers=(), files=(), ok_count=0, end=None):
    """Raise BaselineError unless the session finished its work.

    markers: byte strings the output must hold; files: names that must be in B's catalog; ok_count: the number of
    `ok` the output must hold at least (the compiler passes print one). `error` in the output always fails.
    end: how the session must end: END_HALT for a session whose last key is `exit` (the shell stops the machine), END_INPUT
    for the boot with no keys (the shell waits for a key that never comes). Anything else is an unfinished session.
    """
    if result.end == END_LIMIT:
        raise BaselineError('%s: stopped by the instruction limit (%d instructions)' % (label, result.instructions))
    if end is not None and result.end != end:
        raise BaselineError('%s: ended by %s, expected %s' % (label, result.end, end))
    if b'error' in result.output:
        raise BaselineError('%s: `error` in the output' % label)
    for marker in markers:
        if marker not in result.output:
            raise BaselineError('%s: %r missing in the output' % (label, marker))
    if result.output.count(b'ok') < ok_count:
        raise BaselineError('%s: `ok` missing in the output' % label)
    for name in files:
        if name not in result.names:
            raise BaselineError('%s: %s missing on B' % (label, name))


def check_link_image(sectors, data, oracle, sector_size):
    """Raise BaselineError unless BDOS.PRG is the built image: the same prefix and the sector count of the oracle."""
    if data[:len(oracle)] != oracle:
        raise BaselineError('link: BDOS.PRG differs from the built src/bdos/bdos.prg')
    expected = -(-len(oracle) // sector_size)
    if sectors != expected:
        raise BaselineError('link: BDOS.PRG has %d sectors, the built src/bdos/bdos.prg %d' % (sectors, expected))


def format_int(value):
    return format(value, ',')


def format_table(rows, machine, date, commit, python_version):
    """rows: [(label, instructions, seconds)]; returns the Markdown of the workload table."""
    lines = ['Profile `%s`, %s, commit %s, Python %s.' % (machine, date, commit, python_version), '',
             '| Workload | Guest instructions | Native seconds |', '| :--- | ---: | ---: |']
    for label, instructions, seconds in rows:
        lines.append('| %s | %s | %.1f |' % (label, format_int(instructions), seconds))
    return '\n'.join(lines) + '\n'


def load_average():
    """The host's 1-minute load average, or 'n/a'. Under Pyodide (web_baseline.mjs) the call returns a fixed stub."""
    if sys.platform == 'emscripten':
        return 'n/a'
    try:
        return '%.2f' % os.getloadavg()[0]
    except (AttributeError, OSError):
        return 'n/a'


def format_repeats(runs, machine, date, commit, python_version):
    """runs: one list per repeat of (label, net instructions, seconds, executed instructions, load average).

    Raises BaselineError when the instruction counts of a workload differ between repeats.
    """
    lines = ['Profile `%s`, %s, commit %s, Python %s, %d run(s).'
             % (machine, date, commit, python_version, len(runs)), '',
             '| Workload | Guest instructions | Executed instructions | Seconds of each run | Median seconds '
             '| Instructions/s of each run | Median instructions/s | Load (1 min) of each run |',
             '| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for rows in zip(*runs):
        label, net, _, executed, _ = rows[0]
        if any((row[1], row[3]) != (net, executed) for row in rows):
            raise BaselineError('%s: the instruction counts differ between runs' % label)
        seconds = [row[2] for row in rows]
        rates = [executed / value for value in seconds]
        lines.append('| %s | %s | %s | %s | %.2f | %s | %s | %s |' % (
            label, format_int(net), format_int(executed), ' / '.join('%.2f' % value for value in seconds),
            statistics.median(seconds), ' / '.join(format_int(round(value)) for value in rates),
            format_int(round(statistics.median(rates))), ' / '.join(row[4] for row in rows)))
    return '\n'.join(lines) + '\n'


def latest_sizes(csv_path, programs=SIZE_PROGRAMS):
    """{program: (date, bytes)} of the last row of each program in the (append-only) size log; absent = not there."""
    latest = {}
    with open(csv_path, newline='') as handle:
        for row in csv.DictReader(handle):
            latest[row['program']] = (row['date'], int(row['bytes']))
    return {name: latest[name] for name in programs if name in latest}


def size_kind(program):
    """code_size.py measures prg/ ids as linked images (#126), the others as flat builds."""
    return 'linked image' if program.startswith('prg/') else 'flat build'


def format_sizes(sizes, programs=SIZE_PROGRAMS):
    lines = ['| Program | Latest row | Kind | Code bytes |', '| :--- | :--- | :--- | ---: |']
    for name in programs:
        if name in sizes:
            date, size = sizes[name]
            lines.append('| `%s` | %s | %s | %s |' % (name, date, size_kind(name), format_int(size)))
        else:
            lines.append('| `%s` | not recorded | - | not recorded |' % name)
    return '\n'.join(lines) + '\n'


def git_commit(root=ROOT):
    try:
        result = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=root, capture_output=True, timeout=30)
        text = result.stdout.decode().strip()
        return text if result.returncode == 0 and text else 'unknown'
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


class Measure:
    """Runs sessions in this process on temp copies and reads B back."""

    def __init__(self, machine, work, os_disk=None, bcc_disk=None, oracle=None):
        """os_disk / bcc_disk: the boot and compiler discs (default: the built src/os.bdd and src/bcc.bdd); oracle: the
        BDOS.PRG the link must reproduce (default: the built src/bdos/bdos.prg). Experiment A (#215) passes its own."""
        sys.path.insert(0, SRC)
        sys.path.insert(0, os.path.join(SRC, 'tests'))
        import e2e_harness
        import e2e_bcc_corpus_lib
        import ftool_text
        self.h = e2e_harness
        self.lib = e2e_bcc_corpus_lib
        self.ftool_text = ftool_text
        self.machine = machine
        self.work = work
        self.count = 0
        self.os_disk = os_disk or self.h.OS_DISK
        self.bcc_disk = bcc_disk or self.lib.BCC_DISK
        self.oracle = oracle or os.path.join(SRC, 'bdos', 'bdos.prg')

    def fresh(self, name):
        self.count += 1
        return os.path.join(self.work, '%02d_%s' % (self.count, name))

    def run(self, a_path, b_path, keys, limit):
        """One session on copies of the discs; returns a SessionResult whose b_path is the copy B ended as."""
        from bc64 import bc64_env
        from bc64.bc64_machine import Bc64, import_rom
        a_copy = self.fresh('a.bdd')
        b_copy = self.fresh('b.bdd')
        shutil.copyfile(a_path, a_copy)
        shutil.copyfile(b_path, b_copy)
        out_path = self.fresh('out.txt')
        env = bc64_env.ScriptedEnvironment(debug=False, disk_a=a_copy, disk_b=b_copy, input_source=io.BytesIO(keys),
                                           output_path=out_path)
        sink = open(os.devnull, 'w')
        real_stdout = sys.stdout
        sys.stdout = sink
        start = time.perf_counter()
        try:
            computer = Bc64(env, False, False, RANDOM_SEED, self.machine)
            import_rom(self.h.ROM, env, computer.mem)
            computer.write_top_kil()
            try:
                end = END_HALT if computer.run(limit) else END_LIMIT
            except bc64_env.EndOfInput:
                end = END_INPUT
            seconds = time.perf_counter() - start
        finally:
            sys.stdout = real_stdout
            sink.close()
            env.close()
        with open(out_path, 'rb') as handle:
            output = handle.read()
        names = ['%s.%s' % (e.name, e.ext) for e in self.h.read_catalog(b_copy)]
        return SessionResult(computer.instructions_executed, seconds, end, output, names, b_copy)

    def with_files(self, files, attributes):
        """A copy of work.bdd with {NAME.EXT: bytes}."""
        path = self.fresh('work.bdd')
        shutil.copyfile(self.lib.WORK_DISK, path)
        for name, data in files.items():
            self.h.disc_put(path, name, data, attributes=attributes)
        return path

    def blank(self):
        path = self.fresh('blank.bdd')
        self.h.write_blank_disc(path)
        return path

    def read_b(self, result, name):
        return self.h.read_file(result.b_path, name)[1]


def boot_workload(m):
    result = m.run(m.os_disk, m.blank(), b'', BOOT_LIMIT)
    check_session('boot', result, markers=(b'A>',), end=END_INPUT)
    return result


def texted_workload(m, outputs=None, executed=None):
    """The `texted.b` compile rows; with `outputs` (a dict) the three pass outputs (name -> bytes) are put in it,
    with `executed` (a dict) the instructions the sessions of each row executed (label -> count)."""
    lib = m.lib
    sources = {'texted.b': lib.read_source('texted.b')}
    for header in lib.HEADERS:
        sources[header] = lib.read_source(header)
    files = {name.upper(): m.ftool_text.encode_text(data)[0] for name, data in sources.items()}
    b_path = m.with_files(files, lib.ATTR_RW)
    boot = m.run(m.bcc_disk, b_path, b'exit\n', BOOT_LIMIT)
    check_session('texted boot-and-exit', boot, markers=(b'A>',), end=END_HALT)
    rows = []
    total = 0
    total_seconds = 0.0
    total_executed = 0
    for command, output in PASSES:
        result = m.run(m.bcc_disk, b_path, pass_keys(command), TEXTED_LIMIT)
        check_session('texted ' + command, result, markers=(b'A>',), files=(output,), ok_count=1, end=END_HALT)
        b_path = result.b_path
        if outputs is not None:
            outputs[output] = m.read_b(result, output)
        label = '`texted.b` compile, %s' % command.upper()
        rows.append((label, share(result, boot), result.seconds))
        if executed is not None:
            executed[label] = result.instructions
        total_executed += result.instructions
        total += share(result, boot)
        total_seconds += result.seconds
    rows.append(('`texted.b` compile, total', total, total_seconds))
    if executed is not None:
        executed['`texted.b` compile, total'] = total_executed
    return rows


def link_workload(m, executed=None):
    """The link row; `executed` as in texted_workload."""
    lib = m.lib
    bdos = os.path.join(SRC, 'bdos')
    oracle = m.h.read_bytes(m.oracle)
    objects = {name.upper() + '.O': m.h.read_bytes(os.path.join(bdos, name + '.o')) for name in BDOS_MODULES}
    b_path = m.with_files(objects, m.h.ATTR_R)
    boot = m.run(m.bcc_disk, b_path, b'b:\nexit\n', BOOT_LIMIT)
    check_session('link boot-and-exit', boot, markers=(b'A>',), end=END_HALT)
    result = m.run(m.bcc_disk, b_path, b'b:\nblink bdos\nexit\n', LINK_LIMIT)
    check_session('link', result, markers=(b'A>', b'blink: BDOS'), files=('BDOS.PRG',), end=END_HALT)
    entry, data = m.h.read_file(result.b_path, 'BDOS.PRG')
    check_link_image(entry.length, data, oracle, m.h.SECTOR_SIZE)
    if executed is not None:
        executed['`BDOS.SYS` link with BLINK'] = result.instructions
    return [('`BDOS.SYS` link with BLINK', share(result, boot), result.seconds)]


def check_tree(src):
    """Raise BaselineError when the imported emulator is not the one of the measured tree."""
    path = os.path.abspath(sys.modules['bc64'].__file__)
    if not path.startswith(os.path.abspath(src) + os.sep):
        raise BaselineError('the imported emulator %s is not from %s' % (path, src))


def run_workloads(m, workloads):
    """One run of the named workloads: (rows, {label: executed instructions}, {label: load average at its start})."""
    rows, executed, loads = [], {}, {}
    for name in workloads:
        load = load_average()
        if name == 'boot':
            boot = boot_workload(m)
            added = [('Boot to `A>`', boot.instructions, boot.seconds)]
            executed['Boot to `A>`'] = boot.instructions
        elif name == 'compile':
            added = texted_workload(m, executed=executed)
        else:
            added = link_workload(m, executed=executed)
        rows += added
        loads.update((label, load) for label, _, _ in added)
    return rows, executed, loads


def main(argv):
    global SRC, CODE_SIZE_CSV
    args = parse_args(argv)
    root = ROOT
    if args.root is not None:
        root = os.path.abspath(args.root)
        SRC = os.path.join(root, 'src')
        CODE_SIZE_CSV = os.path.join(SRC, 'bc', 'code_size.csv')
        if not os.path.isfile(os.path.join(SRC, 'bc64.py')):
            print('baseline: %s is not a tree of this repository (no src/bc64.py)' % root, file=sys.stderr)
            return 1
    commit = args.commit or git_commit(root)
    runs = []
    with tempfile.TemporaryDirectory(prefix='baseline_') as work:
        try:
            m = Measure(args.machine, work)
            if args.root is not None:
                check_tree(SRC)
            for _ in range(args.repeat or 1):
                rows, executed, loads = run_workloads(m, args.workload)
                if args.repeat:
                    runs.append([(label, instructions, seconds, executed[label], loads[label])
                                 for label, instructions, seconds in rows])
            date = datetime.date.today().isoformat()
            if args.repeat:
                table = format_repeats(runs, args.machine, date, commit, platform.python_version())
            else:
                table = format_table(rows, args.machine, date, commit, platform.python_version())
        except (BaselineError, OSError) as error:
            print('baseline: %s' % error, file=sys.stderr)
            return 1
    print(table)
    if os.path.exists(CODE_SIZE_CSV):
        print(format_sizes(latest_sizes(CODE_SIZE_CSV)))
    return 0


if __name__ == '__main__':
    tree = root_argument(sys.argv[1:])
    if tree is not None:
        sys.dont_write_bytecode = True  # the measured tree is never written
    sys.path.insert(0, SRC)
    if tree is not None and os.path.isfile(os.path.join(tree, 'src', 'bc64.py')):
        sys.path.insert(0, os.path.join(os.path.abspath(tree), 'src'))  # else main() reports the bad --root
    sys.exit(main(sys.argv[1:]))
