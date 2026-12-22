#!/usr/bin/env python3
"""Experiment A (#215): the bc8186 frame instructions against the bc64 baseline (AC-5).

Usage: python3 scripts/measurements/experiment_a.py [--commit TEXT] [--jobs N]

Needs a built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc). Takes about 25 minutes with the
default --jobs 4 (about 60 with --jobs 1: the workloads of both configurations then run one after the other).
Nothing is written in the tree: the bc8186 build (BDOS.SYS, BCC, BCC2, BCC3, BLINK and the two discs) and every session
copy live in a temp folder that is removed at the end. No code_size.py run, no size-log write.

Two configurations, the three workloads of baseline.py (boot to `A>`, `texted.b` compile per pass, `BDOS.SYS` link):
  bc64          profile `bc64`, the normal discs and programs;
  experiment A  profile `bc64+`, discs whose BDOS.SYS and compiler tools are the bc8186 build (src/tests/bc8186_build_lib.py).
Both run the same input files. Besides baseline.py's completion checks, `TEXTED.TOK`, `TEXTED.IR` and `TEXTED.O` of
experiment A must equal configuration bc64's byte for byte. A failure makes the script exit 1 and print no table.
Output: the workload table (guest instructions, delta, native seconds), the size table of the five linked programs, the
static counts of the bc8186 generated code (frame loads and stores by form, `fhrll8`/`fhroll` call sites and the
constant-store candidate sites), and a note on whether configuration bc64 reproduces the #299 table.
"""
import argparse
import concurrent.futures
import datetime
import os
import platform
import re
import sys
import tempfile

import baseline

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = baseline.SRC
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, 'tests'))

BC64, EXPERIMENT = 'bc64', 'bc64+'
LABELS = {BC64: 'bc64', EXPERIMENT: 'experiment A'}
TEXTED_OUTPUTS = ('TEXTED.TOK', 'TEXTED.IR', 'TEXTED.O')
# the #299 table (docs/01-emulator.md, "bc64 baseline (#299)"): configuration bc64 must reproduce its instruction counts
REFERENCE_299 = {
    'Boot to `A>`': 52742,
    '`texted.b` compile, BCC': 247721574,
    '`texted.b` compile, BCC2': 43615176,
    '`texted.b` compile, BCC3': 77529000,
    '`texted.b` compile, total': 368865750,
    '`BDOS.SYS` link with BLINK': 42028346,
}
# the linked programs of the size table: label, normal build path (relative to src), bc8186 build file name
SIZE_PROGRAMS = (
    ('BDOS.SYS', os.path.join('bdos', 'bdos.prg'), 'bdos.prg'),
    ('BCC', os.path.join('build', 'asm', 'bcc.prg'), 'bcc.prg'),
    ('BCC2', os.path.join('build', 'asm', 'bcc2.prg'), 'bcc2.prg'),
    ('BCC3', os.path.join('build', 'asm', 'bcc3.prg'), 'bcc3.prg'),
    ('BLINK', os.path.join('build', 'asm', 'blink.prg'), 'blink.prg'),
)

FRAME = r'#\[xsxi[+-]0x([0-9a-f]+)\]'
LOAD_RE = re.compile(r'^mov\s+(ci|csci),\s*' + FRAME + r'$')
STORE_RE = re.compile(r'^mov\s+' + FRAME + r',\s*(ci|csci)$')
CONST_CSCI_RE = re.compile(r'^mov\s+(cs|ci),\s*0x[0-9a-f]+$')
CONST_DSDI_RE = re.compile(r'^mov\s+(ds|di),\s*0x[0-9a-f]+$')
CALL_RE = re.compile(r'^cal\s+:(fhrll8|fhroll)$')


class ExperimentError(Exception):
    """A completion check of the experiment failed; no number is recorded."""


def parse_args(argv):
    parser = argparse.ArgumentParser(prog='experiment_a.py', description=__doc__.split('\n')[0])
    parser.add_argument('--commit', metavar='TEXT', help='commit text for the tables (default: git rev-parse HEAD)')
    parser.add_argument('--jobs', type=int, default=4, metavar='N',
                        help='worker processes (default 4; 1 runs everything in this process, one after the other)')
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error('--jobs must be at least 1')
    return args


def delta(base, other):
    """(other - base, percent of base); the percent is None when base is 0."""
    diff = other - base
    return diff, (diff * 100.0 / base if base else None)


def format_delta(base, other):
    diff, percent = delta(base, other)
    return '%+d' % diff if percent is None else '%s (%+.2f %%)' % (format(diff, '+,'), percent)


def check_outputs(base, other):
    """Raise ExperimentError unless every compiler pass output of experiment A equals configuration bc64's."""
    for name in TEXTED_OUTPUTS:
        if name not in base or name not in other:
            raise ExperimentError('%s missing from the recorded outputs' % name)
        if base[name] != other[name]:
            raise ExperimentError('%s of experiment A differs from configuration bc64 (%d and %d bytes)'
                                  % (name, len(other[name]), len(base[name])))


def format_workloads(base_rows, exp_rows, date, commit, python_version):
    """Both row lists are [(label, instructions, seconds)] in the same order."""
    if [row[0] for row in base_rows] != [row[0] for row in exp_rows]:
        raise ExperimentError('the two configurations measured different workloads')
    lines = ['Profiles `%s` (bc64) and `%s` (experiment A), %s, commit %s, Python %s.'
             % (BC64, EXPERIMENT, date, commit, python_version), '',
             '| Workload | bc64 instructions | Experiment A instructions | Delta | bc64 seconds | Experiment A seconds |',
             '| :--- | ---: | ---: | ---: | ---: | ---: |']
    for (label, base, base_seconds), (_, other, other_seconds) in zip(base_rows, exp_rows):
        lines.append('| %s | %s | %s | %s | %.1f | %.1f |' % (label, baseline.format_int(base),
                                                               baseline.format_int(other), format_delta(base, other),
                                                               base_seconds, other_seconds))
    return '\n'.join(lines) + '\n'


def format_sizes(sizes):
    """sizes: [(label, normal bytes, bc8186 bytes)]."""
    lines = ['| Program (linked image) | bc64 bytes | Experiment A bytes | Delta |', '| :--- | ---: | ---: | ---: |']
    for label, base, other in sizes:
        lines.append('| `%s` | %s | %s | %s |' % (label, baseline.format_int(base), baseline.format_int(other),
                                                  format_delta(base, other)))
    return '\n'.join(lines) + '\n'


def code_lines(text):
    """The instruction lines of a generated .basm text: stripped, comments and blanks dropped."""
    lines = []
    for raw in text.split('\n'):
        line = raw.split(';', 1)[0].strip()
        if line:
            lines.append(line)
    return lines


def static_counts(texts):
    """Counts over generated bc8186 .basm texts: frame loads and stores by form (short `0xHH` / long `0xHHHH`),
    `fhrll8` / `fhroll` call sites, and the constant-store candidate sites: a constant load (`LDC`: the `cs`/`ci`
    pair, `LDCD`: the `ds`/`di` pair) directly followed by a frame store. An upper bound: the candidates are
    adjacent instruction lines, not proven constant stores."""
    counts = {'load_short': 0, 'load_long': 0, 'store_short': 0, 'store_long': 0, 'fhrll8': 0, 'fhroll': 0,
              'ldc_store': 0, 'ldcd_store': 0}
    for text in texts:
        lines = code_lines(text)
        for index, line in enumerate(lines):
            match = LOAD_RE.match(line)
            if match:
                counts['load_short' if len(match.group(2)) == 2 else 'load_long'] += 1
            match = STORE_RE.match(line)
            if match:
                counts['store_short' if len(match.group(1)) == 2 else 'store_long'] += 1
                if index >= 2:
                    pair = (lines[index - 2], lines[index - 1])
                    if all(CONST_CSCI_RE.match(item) for item in pair) and pair[0].split()[1] == 'cs,':
                        counts['ldc_store'] += 1
                    elif all(CONST_DSDI_RE.match(item) for item in pair) and pair[0].split()[1] == 'ds,':
                        counts['ldcd_store'] += 1
            match = CALL_RE.match(line)
            if match:
                counts[match.group(1)] += 1
    return counts


def format_counts(counts):
    lines = ['| Static count (bc8186 generated code) | Sites |', '| :--- | ---: |']
    for key, label in (('load_short', 'frame loads, short form'), ('load_long', 'frame loads, long form'),
                       ('store_short', 'frame stores, short form'), ('store_long', 'frame stores, long form'),
                       ('fhrll8', '`cal :fhrll8` call sites'), ('fhroll', '`cal :fhroll` call sites'),
                       ('ldc_store', '`LDC` then frame store (constant-store candidates)'),
                       ('ldcd_store', '`LDCD` then frame store (candidates)')):
        lines.append('| %s | %s |' % (label, baseline.format_int(counts[key])))
    return '\n'.join(lines) + '\n'


def reference_note(rows):
    """One line: configuration bc64's instruction counts against the #299 table (a difference is reported)."""
    differing = []
    for label, instructions, _ in rows:
        expected = REFERENCE_299.get(label)
        if expected is not None and expected != instructions:
            differing.append('%s: %s, the #299 table has %s' % (label, baseline.format_int(instructions),
                                                                baseline.format_int(expected)))
    if differing:
        return 'Configuration bc64 DIFFERS from the #299 table: ' + '; '.join(differing) + '.'
    return 'Configuration bc64 reproduces the instruction counts of the #299 table.'


def file_bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


def run_job(config, workload, work, discs):
    """One workload of one configuration in its own temp folder; returns (rows, outputs). Runs in a worker process."""
    folder = os.path.join(work, '%s_%s' % ('bc64' if config == BC64 else 'expa', workload))
    os.makedirs(folder)
    os_disk, bcc_disk = discs
    m = baseline.Measure(config, folder, os_disk=os_disk, bcc_disk=bcc_disk,
                         oracle=os.path.join(SRC, 'bdos', 'bdos.prg'))
    outputs = {}
    if workload == 'texted':
        rows = baseline.texted_workload(m, outputs)
    else:
        boot = baseline.boot_workload(m)
        rows = [('Boot to `A>`', boot.instructions, boot.seconds)] + baseline.link_workload(m)
    return rows, outputs


def run_job_args(args):
    return run_job(*args)


def measure(work, discs, jobs):
    """{config: rows in baseline.py's order} and {config: texted outputs}. Raises baseline.BaselineError or
    ExperimentError when a session did not finish its work."""
    plan = [(config, workload, work, discs[config]) for config in (BC64, EXPERIMENT) for workload in ('texted', 'link')]
    if jobs == 1:
        done = [run_job_args(item) for item in plan]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
            done = list(pool.map(run_job_args, plan))
    rows, outputs = {}, {}
    for (config, workload, _, _), (job_rows, job_outputs) in zip(plan, done):
        if workload == 'texted':
            outputs[config] = job_outputs
            rows.setdefault(config, {})['texted'] = job_rows
        else:
            rows.setdefault(config, {})['link'] = job_rows
    ordered = {config: rows[config]['link'][:1] + rows[config]['texted'] + rows[config]['link'][1:] for config in rows}
    return ordered, outputs


def build_sizes(experiment):
    sizes = []
    for label, normal, built in SIZE_PROGRAMS:
        if label == 'BDOS.SYS':
            other = experiment.bdos_sys
        else:
            other = experiment.tools[built[:-4]]
        sizes.append((label, os.path.getsize(os.path.join(SRC, normal)), os.path.getsize(other)))
    return sizes


def main(argv):
    args = parse_args(argv)
    commit = args.commit or baseline.git_commit()
    import bc8186_build_lib as build
    with tempfile.TemporaryDirectory(prefix='experiment_a_') as work:
        try:
            experiment = build.build_experiment(os.path.join(work, 'build'))
            import e2e_bcc_corpus_lib
            import e2e_harness
            discs = {BC64: (e2e_harness.OS_DISK, e2e_bcc_corpus_lib.BCC_DISK),
                     EXPERIMENT: (experiment.discs['os'], experiment.discs['bcc'])}
            rows, outputs = measure(work, discs, args.jobs)
            check_outputs(outputs[BC64], outputs[EXPERIMENT])
            sizes = build_sizes(experiment)
            paths = list(experiment.basm_texts.values()) + list(experiment.program_texts.values())
            texts = [file_bytes(path).decode('latin-1') for path in sorted(paths, key=os.path.basename)]
            counts = static_counts(texts)
            report = [format_workloads(rows[BC64], rows[EXPERIMENT], datetime.date.today().isoformat(), commit,
                                       platform.python_version()),
                      reference_note(rows[BC64]) + '\n',
                      format_sizes(sizes), format_counts(counts)]
        except (baseline.BaselineError, ExperimentError, build.BuildError) as error:
            print('experiment_a: %s' % error, file=sys.stderr)
            return 1
    print('\n'.join(report))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
