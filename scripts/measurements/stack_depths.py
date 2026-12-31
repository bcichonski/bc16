#!/usr/bin/env python3
"""Measure BDOS.SYS and observed bc128 stack depths (#304).

    python3 scripts/measurements/stack_depths.py [--tier quick|full] [--jobs N]
        [--keep DIR | --from DIR | --size-only]

Needs a built tree (ROM, five discs, linked programs, BDOS.SYS, bdos map and
objects) and the normal e2e prerequisites. Never builds. Allow a few minutes on 12 CPUs
for quick (quick tier plus the whole slow corpus modules), much longer for
full. --keep saves marks in a new or empty directory. --from reads saved
marks against the current build without running tests. --size-only skips
sessions and prints just the image split.

Depths in bytes are observed maxima, not worst-case bounds. Total CPU depth
is 0xf9ff minus the lowest SSSI, including shell frames and nested calls.
Own depth starts just after the program entry call, with and without time
inside bdos calls. Shell depth is total depth outside programs after bdos
starts. Call depth starts just after CAL :os_metacall. Variable depth is
the highest bdos head minus __end, excluding arguments past the head for
frameless routines (up to three bytes in the scratch check).
Every column is its own maximum over all runs, so one row can combine
several sessions; the scenario names the run with the deepest total.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zlib import crc32

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'src'
if __name__ == '__main__':
    sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / 'scripts'), str(SRC), str(ROOT)]

import bof
import check_memory_map
import ftool_mkdisc
import run_tests
from bc64.bc64_marks import BDOS, CPU_STACK_TOP, PROGRAM

SYSTEM = 'build/bdos128/bdos128.prg'  # BDOS.SYS as composed by bdos128.py
OTHER = 'other programs'


def symbol_owners(src):
    pending = ['RUNTIME', 'BDOS']
    visited = set()
    owners = defaultdict(set)
    while pending:
        module = pending.pop()
        if module in visited:
            continue
        visited.add(module)
        folder = 'bc' if module == 'RUNTIME' else 'bdos'
        path = src / folder / (module.lower() + '.o')
        for record in bof.read_records(path.read_bytes()):
            if record.tag == bof.TAG_NEED:
                pending.append(record.fields['name'].upper())
            elif record.tag == bof.TAG_GLOBL:
                owners[record.fields['name']].add(module)
    return owners


def split_size(src, image_size):
    start, end, symbols = check_memory_map.read_map(src / 'bdos/bdos.map')
    if start != BDOS or symbols.pop('__end', None) != end:
        raise ValueError('bdos.map: wrong origin or missing/inconsistent __end')
    symbols.pop('__heap', None)
    owners = symbol_owners(src)
    sizes = Counter()
    # Charge the entry stub and cells before the first function to BDOS.
    previous, owner = start, 'BDOS'
    for name, address in sorted(symbols.items(), key=lambda item: item[1]):
        if not start <= address <= end:
            raise ValueError(f'{name} outside BDOS.SYS')
        if len(owners[name]) != 1:
            raise ValueError(f'{name}: expected one owner, got {sorted(owners[name])}')
        sizes[owner] += address - previous
        previous, owner = address, next(iter(owners[name]))
    sizes[owner] += end - previous
    if sum(sizes.values()) != image_size:
        raise ValueError('bdos.map sizes do not sum to the size of BDOS.SYS')
    return sizes


def size_table(sizes, system_size):
    groups = {'shell': {'BDOS', 'BDOSA'}, 'bdio': {'BDIO', 'BDIOH', 'BDIOA'}}
    groups['libraries'] = sizes.keys() - groups['shell'] - groups['bdio']
    rows = ['| Component | Bytes | Objects (bytes) |', '| --- | ---: | --- |']
    for group, modules in groups.items():
        members = sorted(modules & sizes.keys())
        detail = ', '.join(f'{m}.O ({sizes[m]})' for m in members)
        rows.append(f'| {group} | {sum(sizes[m] for m in members)} | {detail} |')
    total = sum(sizes.values())
    free = check_memory_map.KERNEL_LIMIT - BDOS - total
    rows += [f'| kernel | {total} | |',
             f'| installer, common code, page 0 | {system_size - total} | |',
             f'| BDOS.SYS | {system_size} | |',
             f'| Free for the kernel in bank 7 | {free} | |']
    return '\n'.join(rows)


def image_key(data, origin):
    return origin + len(data), crc32(data)


def disc_programs(src):
    images = {}
    discs = defaultdict(list)
    for disc in ('os', 'utils', 'bcc', 'basm', 'work'):
        manifest = 'disc' if disc == 'os' else disc
        for line in ftool_mkdisc.parse_manifest(src / (manifest + '.bddmanifest')):
            if line.ext == 'PRG':
                key = image_key(Path(line.source).read_bytes(), PROGRAM)
                if images.setdefault(key, line.disc_name) != line.disc_name:
                    raise ValueError(f'ambiguous image for {line.disc_name}')
                discs[line.disc_name].append(disc)
    return images, discs


def run_sessions(directory, tier, jobs):
    env = os.environ.copy()
    env.pop('BC64_E2E_MACHINE', None)
    env.pop('BC64_UPDATE_GOLDEN', None)
    env['BC64_E2E_STACK_MARKS'] = str(directory.resolve())
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    command = [sys.executable, 'run_tests.py', '--group', 'e2e', '--no-build']
    selections = [['--tier', tier]]
    if tier == 'quick':
        corpus = [m for m in run_tests.E2E_AREAS.SLOW if '_corpus_' in m]
        if corpus:
            selections.append([arg for m in corpus for arg in ('--module', m)])

    # --module excludes --tier quick. Share one worker budget across both
    # selections and leave machine-wide slot acquisition to run_tests.py.
    workers = min(jobs, len(selections))
    def run(index):
        count = jobs // workers + (index < jobs % workers)
        args = command + ['--jobs', str(count)] + selections[index]
        result = subprocess.run(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode:
            raise ValueError(f'e2e measurement failed (exit {result.returncode})\n{result.stdout}')

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(run, range(len(selections))))


@dataclass
class Depths:
    runs: int = 0
    total: int = 0
    own: int = 0
    without: int = 0
    scenario: str = ''

    def add(self, window, scenario):
        entry = window['entry_sssi']
        low = window['min_sssi']
        total = CPU_STACK_TOP - low
        if not self.runs or total > self.total:
            self.total, self.scenario = total, scenario
        self.runs += 1
        self.own = max(self.own, entry - low)
        self.without = max(self.without, entry - window['min_sssi_without_bdos'])


def mark_key(image):
    return image['end'], image['crc32']


def aggregate(directory, bdos_key, images):
    used = excluded = 0
    depths = defaultdict(Depths)
    maxima = {}
    for path in sorted(directory.glob('*.json')):
        # Strip the random suffix added by the harness's mkstemp.
        scenario = re.sub(r'-[a-z0-9_]{8}$', '', path.stem)
        try:
            marks = json.loads(path.read_text(encoding='utf8'))
            bdos = marks['bdos']
            if bdos is None or mark_key(bdos['image']) != bdos_key:
                excluded += 1
                continue
            used += 1
            values = {'bdos variable stack': bdos['max_head'] - bdos_key[0],
                      'bdos CPU, shell': CPU_STACK_TOP - bdos['min_sssi'],
                      'Session CPU, total': CPU_STACK_TOP - marks['min_sssi']}
            call = marks['calls']['deepest']
            if call is not None:
                values['bdos CPU, in a call'] = call['entry_sssi'] - call['min_sssi']
            for name, value in values.items():
                if name not in maxima or value > maxima[name][0]:
                    maxima[name] = value, scenario
            for window in marks['programs']:
                image = window['image']
                name = images.get(mark_key(image), OTHER) if image is not None else OTHER
                depths[name].add(window, scenario)
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f'unreadable marks in {path}: {error}') from error
    if not used:
        raise ValueError(f'no usable sessions in {directory}')
    return used, excluded, maxima, depths


def stack_tables(maxima, depths, discs):
    rows = ['| Observed maximum | Bytes | Scenario |', '| --- | ---: | --- |']
    for name in ('bdos variable stack', 'bdos CPU, shell', 'bdos CPU, in a call', 'Session CPU, total'):
        value, scenario = maxima.get(name, ('not measured', ''))
        rows.append(f'| {name} | {value} | {scenario} |')
    rows += ['', '| Program | Discs | Runs | Total B | Own B | Own B without bdos | Deepest scenario |',
             '| --- | --- | ---: | ---: | ---: | ---: | --- |']
    for name in sorted(discs) + [OTHER]:
        start = f"| {name} | {', '.join(discs.get(name, []))} |"
        if name in depths:
            d = depths[name]
            rows.append(f'{start} {d.runs} | {d.total} | {d.own} | {d.without} | {d.scenario} |')
        else:
            rows.append(f'{start} 0 | not measured | | | |')
    return '\n'.join(rows)


def report(args):
    data = (SRC / 'bdos/bdos.prg').read_bytes()
    system = (SRC / SYSTEM).read_bytes()
    if not system.endswith(data):
        raise ValueError(f'{SYSTEM} does not end with bdos/bdos.prg: build again')
    sizes = split_size(SRC, len(data))
    title = f"bc128 · {date.today()} · commit {run_tests.git_head(ROOT)[:12]}"
    if args.size_only:
        return title + '\n\n' + size_table(sizes, len(system))
    images, discs = disc_programs(SRC)
    key = image_key(data, BDOS)
    if args.source:
        selection = f'saved marks from {args.source}'
        results = aggregate(args.source, key, images)
    else:
        selection = 'quick tier plus whole slow corpus modules' if args.tier == 'quick' else 'full tier'
        with tempfile.TemporaryDirectory(prefix='stack_depths_') as tmp:
            directory = args.keep or Path(tmp)
            directory.mkdir(parents=True, exist_ok=True)
            if any(directory.glob('*.json')):
                raise ValueError(f'{directory} already contains marks')
            run_sessions(directory, args.tier, args.jobs)
            results = aggregate(directory, key, images)
    used, excluded, maxima, depths = results
    return '\n\n'.join([title, f'{selection}. Sessions used: {used}, left out: {excluded}.',
                        size_table(sizes, len(system)), stack_tables(maxima, depths, discs)])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tier', choices=('quick', 'full'), default='quick')
    parser.add_argument('--jobs', type=run_tests.positive_int, default=os.cpu_count() or 1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--keep', type=Path, metavar='DIR')
    mode.add_argument('--from', dest='source', type=Path, metavar='DIR')
    mode.add_argument('--size-only', action='store_true')
    args = parser.parse_args(argv)
    try:
        print(report(args))
    except (OSError, ValueError, ftool_mkdisc.MkdiscError) as error:
        print(f'stack_depths: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
