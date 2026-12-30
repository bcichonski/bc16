#!/usr/bin/env python3
"""Sizes and pass speeds of BASM and BASM2 (#300 T6): the same method for "before" (master) and "after" (a branch).

Usage: python3 scripts/measurements/basm_passes.py [--root PATH] [--machine bc64|bc64+|bc128] [--commit TEXT]

Needs a built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc; PATH is the repo root, default:
the repo this script is in). It reports
  1. the linked `BASM.PRG` and `BASM2.PRG` of src/build/asm: their sizes and the room to 32,640 bytes (one PRG);
  2. the guest instructions and native seconds of `basm` and `basm2` on the tree's own src/bc/runtime.basm: A = basm.bdd,
     B = a copy of utils.bdd with RUNTIME.BAS; `basm b:runtime` is pass 1, `basm2 b:runtime` is pass 2 and runs on the B
     pass 1 left. Both metrics (instructions and seconds) are net of boot-and-`exit`: each share is its session minus
     a boot-and-`exit` session on the same discs (the #107 D6 difference method, as in baseline.py).
Everything runs in this process on temp copies; the tree is never written. A session that did not finish its work (an
instruction-limit stop, a missing prompt, `error` in the output, a missing RUNTIME.BAI / RUNTIME.O on B, a RUNTIME.BAI
left after pass 2) makes the script exit 1 and print no table. Output: a Markdown table.
The numbers are recorded in docs/06-bcc64.md (sizes, room, pass 1 and pass 2 instructions and seconds).
"""
import argparse
import datetime
import os
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import baseline  # noqa: E402
from baseline import BaselineError, END_HALT  # noqa: E402

PRG_LIMIT = 32640                # a PRG is at most 255 sectors
BOOT_LIMIT = baseline.BOOT_LIMIT
PASS_LIMIT = 2000000000          # test_e2e_basm_obj_runtime uses 900 M for one pass
PROGRAMS = (('BASM.PRG', 'basm'), ('BASM2.PRG', 'basm2'))


def room(size, limit=PRG_LIMIT):
    return limit - size


def size_rows(sizes):
    """sizes: [(name, bytes)] -> [(name, bytes, room)]."""
    return [(name, size, room(size)) for name, size in sizes]


def format_report(sizes, passes, machine, date, commit, python_version):
    """sizes: [(name, bytes)]; passes: [(label, instructions, seconds)]; returns the Markdown of both tables."""
    lines = ['Profile `%s`, %s, commit %s, Python %s.' % (machine, date, commit, python_version), '',
             '| Program | Linked size (bytes) | Left below 32,640 |', '| :--- | ---: | ---: |']
    for name, size, left in size_rows(sizes):
        lines.append('| `%s` | %s | %s |' % (name, baseline.format_int(size), baseline.format_int(left)))
    lines += ['', '| Workload | Guest instructions (net of boot-and-exit) | Native seconds (net of boot-and-exit) |', '| :--- | ---: | ---: |']
    for label, instructions, seconds in passes:
        lines.append('| %s | %s | %.1f |' % (label, baseline.format_int(instructions), seconds))
    return '\n'.join(lines) + '\n'


def seconds_share(session, boot):
    """Native seconds a session used on top of the boot-and-exit session on the same discs."""
    return session.seconds - boot.seconds


def program_size(path):
    if not os.path.isfile(path):
        raise BaselineError('%s is missing (build the tree first)' % path)
    return os.path.getsize(path)


def pass_workload(m, root):
    """Rows for `basm` and `basm2` on the tree's runtime.basm. Raises BaselineError on an unfinished session."""
    asm_disk = os.path.join(root, 'src', 'basm.bdd')
    utils_disk = m.h.UTILS_DISK
    for path in (asm_disk, utils_disk):
        if not os.path.isfile(path):
            raise BaselineError('%s is missing (build the tree first)' % path)
    with open(os.path.join(root, 'src', 'bc', 'runtime.basm'), 'rb') as handle:
        source = handle.read()
    b_path = m.fresh('work.bdd')
    shutil.copyfile(utils_disk, b_path)
    m.h.disc_put(b_path, 'RUNTIME.BAS', source)
    rows = []
    for command, output in (('basm', 'RUNTIME.BAI'), ('basm2', 'RUNTIME.O')):
        boot = m.run(asm_disk, b_path, b'exit\n', BOOT_LIMIT)
        baseline.check_session(command + ' boot-and-exit', boot, markers=(b'A>',), end=END_HALT)
        result = m.run(asm_disk, b_path, ('%s b:runtime\nexit\n' % command).encode('ascii'), PASS_LIMIT)
        baseline.check_session(command, result, markers=(b'A>',), files=(output,), end=END_HALT)
        if command == 'basm2' and 'RUNTIME.BAI' in result.names:
            raise BaselineError('basm2: RUNTIME.BAI left on B')
        rows.append(('`%s` on `runtime.basm`' % command, baseline.share(result, boot), seconds_share(result, boot)))
        b_path = result.b_path
    return rows


def git_commit(root):
    try:
        result = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=root, capture_output=True, timeout=30)
        text = result.stdout.decode().strip()
        return text if result.returncode == 0 and text else 'unknown'
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


def parse_args(argv):
    from bc64.bc64_machine import MACHINES, DEFAULT_MACHINE
    parser = argparse.ArgumentParser(prog='basm_passes.py', description=__doc__.split('\n')[0])
    parser.add_argument('--root', default=baseline.ROOT, help='built repo tree to measure (default: this repo)')
    parser.add_argument('--machine', choices=list(MACHINES), default=DEFAULT_MACHINE,
                        help='machine profile the sessions run on (default %s)' % DEFAULT_MACHINE)
    parser.add_argument('--commit', metavar='TEXT', help='commit text for the table (default: git rev-parse HEAD)')
    return parser.parse_args(argv)


def main(argv):
    args = parse_args(argv)
    root = os.path.abspath(args.root)
    commit = args.commit or git_commit(root)
    # baseline.Measure takes the emulator and the harness from baseline.SRC: point it at the measured tree.
    baseline.SRC = os.path.join(root, 'src')
    with tempfile.TemporaryDirectory(prefix='basm_passes_') as work:
        try:
            sizes = [(name, program_size(os.path.join(root, 'src', 'build', 'asm', name.lower())))
                     for name, _ in PROGRAMS]
            m = baseline.Measure(args.machine, work)
            passes = pass_workload(m, root)
        except BaselineError as error:
            print('basm_passes: %s' % error, file=sys.stderr)
            return 1
    print(format_report(sizes, passes, args.machine, datetime.date.today().isoformat(), commit,
                        platform.python_version()))
    return 0


if __name__ == '__main__':
    sys.path.insert(0, baseline.SRC)
    sys.exit(main(sys.argv[1:]))
